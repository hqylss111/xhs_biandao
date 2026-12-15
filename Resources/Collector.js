async function collectPgy(phase, input = {}) {
  const text = (node) => (node?.innerText || node?.textContent || "").trim();
  const clean = (value) => value.replace(/[\s：:]+$/u, "").trim();
  const elements = (root, selector = "*") => Array.from(root.querySelectorAll(selector));
  const showing = (node) => !!node?.getClientRects().length &&
    getComputedStyle(node).visibility === "visible";
  const labels = (root, value) => elements(root).filter((node) =>
    node.childElementCount < 4 && clean(text(node)) === value && showing(node) &&
    !Array.from(node.children).some((child) => clean(text(child)) === value)
  );
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  let phaseDeadline = Date.now() + 90000;
  const isSearch = phase.startsWith("search");
  const detail = /^\/solar\/pre-trade\/blogger-detail\/([^/]+)\/?$/u.exec(location.pathname);
  const square = location.pathname.replace(/\/$/u, "") === "/solar/pre-trade/note/kol";
  if (location.hostname !== "pgy.xiaohongshu.com" || (isSearch ? !square : !detail)) {
    if (isSearch) throw new Error("请在蒲公英的博主广场设置筛选条件。");
    throw new Error("请在蒲公英内打开一位博主的详情页。");
  }
  const detailPath = location.pathname;
  function accessBlocked() {
    const prompt = /^(?:安全验证|请完成安全验证|请先登录|登录后查看|操作频繁，请稍后再试|访问过于频繁[，,]请稍后再试)[。！!]?$/u;
    return elements(document, "[role=dialog], [class*=captcha i], [class*=modal i], [class*=login i], h1, h2")
      .some((root) => showing(root) && text(root).split(/\n+/u).some((line) => prompt.test(line.trim())));
  }
  const checkPage = () => {
    if (window.__pgyCaptureStopped || location.pathname !== detailPath) {
      throw new Error("采集已停止或页面已切换。");
    }
    if (accessBlocked()) throw new Error("蒲公英要求登录或验证，采集已暂停。");
    if (Date.now() > phaseDeadline) throw new Error("笔记页面读取超时，已保留得到的记录。");
  };
  async function until(read, message, timeout = 12000) {
    const deadline = Date.now() + timeout;
    do {
      checkPage();
      const result = read();
      if (result) return result;
      await wait(220);
    } while (Date.now() < deadline);
    throw new Error(message);
  }
  function field(root, label) {
    const pattern = /^(?:[\d,，]+(?:\.\d+)?\s*[wWkK万亿]?\s*(?:\+|＋)?|[-—–]{1,3}|暂无(?:数据)?|未公开|不可见)$/u;
    for (const node of labels(root, label)) {
      for (const value of [node.nextElementSibling, node.parentElement?.nextElementSibling]) {
        if (!value || !root.contains(value) || !showing(value)) continue;
        const raw = text(value);
        if (pattern.test(raw)) return raw;
      }
      let container = node.parentElement;
      for (let depth = 0; container && depth < 3 && root.contains(container); depth++, container = container.parentElement) {
        const lines = text(container).split(/\n+/u).map((line) => line.trim()).filter(Boolean);
        const index = lines.findIndex((line) => clean(line) === label);
        if (index >= 0 && lines[index + 1] && pattern.test(lines[index + 1])) return lines[index + 1];
        const inline = lines.find((line) => line.startsWith(label) && line !== label);
        if (inline) {
          const raw = inline.slice(label.length).replace(/^[\s：:]+/u, "");
          if (pattern.test(raw)) return raw;
        }
      }
    }
    // Some label/value pairs share one visible line within the card.
    for (const line of text(root).split(/\n+/u)) {
      const current = line.trim();
      if (!current.startsWith(label)) continue;
      const raw = current.slice(label.length).replace(/^[\s：:]+/u, "");
      if (pattern.test(raw)) return raw;
    }
    return null;
  }
  const click = (label, root = document) => {
    const node = labels(root, label)[0];
    if (!node) throw new Error("页面上找不到「" + label + "」。");
    (node.closest("button, [role=tab], [role=button]") || node).click();
  };
  function tabInGroup(label, companions) {
    for (const node of labels(document, label)) {
      for (let group = node.parentElement, depth = 0; group && depth < 4; group = group.parentElement, depth++) {
        if (companions.every((part) => text(group).includes(part))) {
          return node.closest("button, [role=tab]") || node;
        }
      }
    }
    return null;
  }
  function isSelected(node) {
    return node?.getAttribute("aria-selected") === "true" ||
      /(?:^|[-_\s])(?:active|selected|checked)(?:$|[-_\s])/iu.test(node?.getAttribute("class") || "");
  }
  function profileURL(raw) {
    try {
      const url = new URL(raw, location.href);
      if (url.protocol === "https:" && /(^|\.)xiaohongshu\.com$/u.test(url.hostname) &&
          /^\/user\/profile\/[^/]+/u.test(url.pathname)) return url.origin + url.pathname;
      if (url.protocol === "https:" && /(^|\.)xhslink\.com$/u.test(url.hostname)) return url.origin + url.pathname;
    } catch {}
    return null;
  }
  async function profileLink(card, idRow, id) {
    const direct = elements(card, "a[href]").map((node) => profileURL(node.href)).find(Boolean);
    if (direct) return direct;
    const controls = elements(idRow, "a, button, [role=link], [role=button], [title], [aria-label], span");
    const idLink = controls.find((node) => showing(node) && text(node) === id);
    const copyIcon = controls.find((node) => showing(node) &&
      /复制|copy/iu.test([node.title, node.getAttribute("aria-label"), node.getAttribute("class")].join(" ")));
    const candidates = [...new Set([idLink, copyIcon].filter(Boolean))];
    if (!candidates.length) return null;
    let captured = null;
    const check = (value) => {
      captured ||= profileURL(String(value ?? "").match(/https:\/\/[^\s，；]+/u)?.[0]);
    };
    const originalOpen = window.open;
    const clipboard = navigator.clipboard;
    const originalClipboard = clipboard?.writeText;
    const originalCopy = document.execCommand;
    const popup = { focus() {}, close() {} };
    Object.defineProperty(popup, "location", {
      get: () => ({ replace: check, assign: check, set href(value) { check(value); } }),
      set: check
    });
    try {
      window.open = (url) => { check(url); return popup; };
      if (clipboard) {
        try { clipboard.writeText = async (value) => check(value); } catch {}
      }
      document.execCommand = function (command, ...args) {
        if (String(command).toLowerCase() !== "copy") return originalCopy.call(this, command, ...args);
        const field = document.activeElement;
        check(field?.value || document.getSelection()?.toString());
        return true;
      };
      for (const node of candidates) {
        if (captured) break;
        node.click();
        await wait(350);
      }
      return captured;
    } finally {
      window.open = originalOpen;
      document.execCommand = originalCopy;
      if (clipboard && originalClipboard) {
        try { clipboard.writeText = originalClipboard; } catch {}
      }
    }
  }
  const medianLabels = ["曝光中位数", "阅读中位数", "互动中位数"];
  // Never infer a unit from an unlabeled median. Both labels may coexist on the same card.
  function overflowFields(root, median = false) {
    const count = median ? "外溢进店量中位数" : "外溢进店量";
    const people = median ? "外溢进店人数中位数" : "外溢进店人数";
    const unknown = "外溢进店中位数";
    const names = median ? [count, people, unknown] : [count, people];
    const displayed = names.filter((name) => text(root).includes(name) &&
      (labels(root, name).length || field(root, name) !== null));
    const value = (name) => displayed.includes(name) ? field(root, name) : null;
    return {
      overflowLabel: displayed.join("|") || null,
      overflowCount: value(count),
      overflowPeople: value(people),
      ...(median ? {overflowUnknown: value(unknown)} : {})
    };
  }

  function overviewBlock() {
    for (const daily of labels(document, "日常笔记")) {
      for (let root = daily.parentElement, depth = 0; root && depth < 7; depth++, root = root.parentElement) {
        const copy = text(root);
        if (copy.includes("笔记案例") || copy.length > 1600) break;
        if (!["按规模", "按成本", "合作笔记"].every((name) => copy.includes(name))) continue;
        if (!medianLabels.every((name) => copy.includes(name)) && !copy.includes("笔记数据")) continue;
        const cooperation = labels(root, "合作笔记")[0];
        const scale = labels(root, "按规模")[0];
        if (!cooperation || !scale) continue;
        const overflow = overflowFields(root, true);
        return { root, daily, cooperation, scale, overflow };
      }
    }
    return null;
  }

  const active = (tab) => isSelected(tab) || isSelected(tab?.parentElement);
  const activate = (tab) => (tab.closest("button, [role=tab], [role=button]") || tab).click();
  const noRecentCooperation = (root) => text(root).includes("暂无合作笔记数据");
  const showsCooperation = (block) => Boolean(block.overflow.overflowLabel) || noRecentCooperation(block.root);
  const hasCount = (value) => typeof value === "string" && /^\d/u.test(value);
  const countKey = (values) => values?.slice(0, 3).every(hasCount)
    ? values.slice(0, 3).map((value) => value.replace(/[\s,，]/gu, "")).join("/")
    : null;

  async function overviewMedians(cooperation, priorValues) {
    try {
      const block = await until(overviewBlock, "数据概览的笔记数据未显示。", 8000);
      const cost = labels(block.root, "按成本")[0];
      if (active(cost) || !noRecentCooperation(block.root) &&
                         !medianLabels.every((name) => text(block.root).includes(name))) {
        activate(block.scale);
        await until(() => {
          const current = overviewBlock();
          return current && (noRecentCooperation(current.root) ||
            medianLabels.every((name) => labels(current.root, name).length));
        }, "切换到「按规模」后未读到中位数。", 8000);
      }
      const ready = overviewBlock();
      const tab = cooperation ? ready.cooperation : ready.daily;
      const other = cooperation ? ready.daily : ready.cooperation;
      const switched = showsCooperation(ready) !== cooperation || active(other) && !active(tab);
      if (switched) activate(tab);
      const started = Date.now();
      const priorKey = countKey(priorValues);
      let last = "";
      let lastChange = started;
      return await until(() => {
        const current = overviewBlock();
        if (!current || showsCooperation(current) !== cooperation) return null;
        if (/加载中[，,\s]*(?:请稍等|请稍候)?/u.test(text(current.root))) {
          last = "";
          return null;
        }
        const selected = cooperation ? current.cooperation : current.daily;
        const sibling = cooperation ? current.daily : current.cooperation;
        if (active(sibling) && !active(selected)) return null;
        let values = medianLabels.map((name) => field(current.root, name));
        const explicitlyEmpty = cooperation && noRecentCooperation(current.root);
        if (explicitlyEmpty && !values.some(hasCount)) values = ["-", "-", "-"];
        if (values.some((value) => value === null)) return null;
        const sameAsPreviousMode = priorKey !== null && countKey(values) === priorKey;
        const metrics = current.overflow;
        const hasOverflow = cooperation && [metrics.overflowCount, metrics.overflowPeople, metrics.overflowUnknown].some(hasCount);
        if (cooperation) values.push({ ...metrics, explicitlyEmpty });
        // The overflow column may appear before the other three cells refresh.
        if (sameAsPreviousMode && !hasOverflow) return null;
        const now = Date.now();
        const signature = JSON.stringify(values);
        if (signature !== last) {
          last = signature;
          lastChange = now;
          return null;
        }
        const minimumAge = switched && cooperation && !hasOverflow && !explicitlyEmpty ? 4500 :
          sameAsPreviousMode || (switched && explicitlyEmpty) ? 2700 : 550;
        return now - started >= minimumAge && now - lastChange >= 500 ? values : null;
      }, cooperation ? "合作笔记中位数未稳定显示。" : "日常笔记中位数未稳定显示。", 14000);
    } catch {
      checkPage();
      return null;
    }
  }

  async function overview() {
    const idPattern = /小红书号\s*[：:]?\s*([a-z\d_.-]{2,40})(?![a-z\d_.-])/iu;
    const nameHint = /nickname|nick-name|blogger.?name|author.?name|user.?name|creator.?name/iu;
    const excluded = /^(?:笔记主页|直播主页|数据概览|已选博主.*|优质博主|优质|小红书号|邀约|加入清单)$/u;
    const { name, id, card, idRow } = await until(() => {
      const idRows = elements(document, "div, p, span, a").filter((node) =>
        showing(node) && text(node).length < 100 && idPattern.test(text(node)) &&
        !Array.from(node.children).some((child) => idPattern.test(text(child)))
      );
      for (const idRow of idRows) {
        const id = text(idRow).match(idPattern)[1];
        for (let card = idRow.parentElement, depth = 0; card && depth < 7; depth++, card = card.parentElement) {
          if (input.name && labels(card, input.name).length) return { name: input.name, id, card, idRow };
          const beforeID = text(card).split("小红书号")[0].trim();
          if (!beforeID || beforeID.length > 300) continue;
          const hints = elements(card, "[class], [title], h1, h2, h3").filter((node) =>
            showing(node) && node !== idRow &&
            (node.compareDocumentPosition(idRow) & Node.DOCUMENT_POSITION_FOLLOWING) &&
            (nameHint.test(node.getAttribute("class") || "") || node.title || /^H[123]$/u.test(node.tagName))
          );
          let name = hints.map((node) => (node.title || text(node)).trim())
            .find((value) => value && value.length <= 60 && !excluded.test(value) && beforeID.includes(value));
          name ||= beforeID.split(/\n+/u).map((line) => line.trim())
            .filter((line) => line.length > 0 && line.length <= 60 && !excluded.test(line)).at(-1);
          if (name && (!input.name || name === input.name)) return { name, id, card, idRow };
        }
      }
      return null;
    }, "详情页未能确认博主名称和小红书号。", 22000);
    const homepage = await profileLink(card, idRow, id);
    if (!overviewBlock()) {
      tabInGroup("数据概览", ["笔记数据", "粉丝分析"])?.click();
    }
    const initial = overviewBlock();
    const startsWithCooperation = initial && showsCooperation(initial);
    let daily, business;
    if (startsWithCooperation) {
      business = await overviewMedians(true, null);
      daily = await overviewMedians(false, business);
      if (!daily) daily = await overviewMedians(false, null);
      if (business && countKey(daily) !== null && countKey(daily) === countKey(business) && ![business[3].overflowCount, business[3].overflowPeople, business[3].overflowUnknown].some(hasCount)) {
        business = await overviewMedians(true, daily);
      }
    } else {
      daily = await overviewMedians(false, null);
      business = await overviewMedians(true, daily);
    }
    const [exposure, reads, interactions] = daily ?? [null, null, null];
    return {
      name, id, homepage, pgy: location.origin + detailPath,
      exposure, reads, interactions,
      cooperation: business ? {
        exposure: business[0], reads: business[1], interactions: business[2], ...business[3], verified: true
      } : null
    };
  }
  function noteIdentity(value) {
    if (typeof value !== "string" || !/^[a-fA-F0-9]{24}$/u.test(value)) return null;
    const id = value.toLowerCase();
    return { id, href: "https://www.xiaohongshu.com/explore/" + id };
  }
  function noteURL(raw) {
    if (typeof raw !== "string") return null;
    const value = raw.trim();
    // Only direct note routes. Never derive an ID from a redirect, a profile or a query string.
    if (!/^(?:https:\/\/|\/{1,2})[^/]/iu.test(value) || /[\\\s]/u.test(value)) return null;
    try {
      const url = new URL(value, location.href);
      if (url.protocol !== "https:" || url.username || url.password || url.port) return null;
      const pgy = url.hostname === "pgy.xiaohongshu.com";
      if (!pgy && url.hostname !== "www.xiaohongshu.com" && url.hostname !== "xiaohongshu.com") return null;
      const path = pgy ? url.pathname.replace(/^\/solar\/pre-trade\//u, "/") : url.pathname;
      const match = /^\/(?:explore|discovery\/item|note(?:-detail)?|user\/profile\/[a-zA-Z0-9_-]+)\/([^/]+)\/?$/u.exec(path);
      return noteIdentity(match?.[1]);
    } catch { return null; }
  }
  const noteAttributes = ["data-note-id", "data-noteid", "data-note_id"];
  const linkAttributes = ["href", "data-href", "data-url", "data-link", "data-note-url",
    "data-noteurl", "data-note-link", "data-notelink", "data-note-href", "data-notehref"];
  const identitySelector = [...noteAttributes, ...linkAttributes].map((name) => "[" + name + "]")
    .concat("article", "img", "video", "h2", "h3", "h4", "[class*=title i]", "[class*=cover i]",
      "[class*=note-card i]", "[class*=note-item i]", "[class*=noteCard i]", "[class*=noteItem i]").join(",");
  function renderedNoteIDs(part, add) {
    // Look only at this element's own rendered props. Skip getters, state, parent trees and generic IDs.
    const own = (obj, name) => obj && typeof obj === "object" ?
      Object.getOwnPropertyDescriptor(obj, name)?.value : undefined;
    function inspect(props) {
      if (!props) return;
      add(noteIdentity(own(props, "noteId")));
      for (const name of ["note", "noteInfo", "noteData", "noteCard", "item", "data"]) {
        add(noteIdentity(own(own(props, name), "noteId")));
      }
    }
    try {
      inspect(own(own(part, "__vnode"), "props"));
      const component = own(part, "__vueParentComponent");
      const owner = own(own(component, "vnode"), "el");
      if (!owner || owner === part) inspect(own(component, "props"));
      inspect(own(own(own(part, "__vue__"), "$options"), "propsData"));
      const key = Object.keys(part).find((name) => name.startsWith("__reactProps$"));
      if (key) inspect(own(part, key));
    } catch {} // A disconnected component must not prevent reading the rest of the card.
  }
  function cardIdentity(card) {
    const ids = new Set();
    const add = (note) => { if (note) ids.add(note.id); };
    const parts = [card, ...elements(card, identitySelector)];
    const wrapper = card.parentElement;
    if (wrapper?.matches(identitySelector) && text(wrapper) === text(card)) parts.push(wrapper);
    for (const part of parts) {
      if (!showing(part)) continue;
      for (const name of noteAttributes) add(noteIdentity(part.getAttribute(name)));
      for (const name of linkAttributes) {
        const raw = part.getAttribute(name);
        if (raw) add(noteURL(raw));
      }
      renderedNoteIDs(part, add);
      if (ids.size > 1) return { id: null, link: null, idConflict: true };
    }
    const note = noteIdentity(ids.values().next().value);
    return { id: note?.id ?? null, link: note?.href ?? null, idConflict: false };
  }
  function cardFrom(node) {
    for (let el = node.parentElement, depth = 0; el && depth < 8; el = el.parentElement, depth++) {
      const value = text(el);
      if (value.length > 650 || (value.match(/发布时间/gu) || []).length !== 1) break;
      if (!/(?:^|\n)阅读(?:[\s：:]|$)/u.test(value) &&
          !/(?:^|\n)外溢进店(?:量|人数)(?:[\s：:]|$)/u.test(value)) continue;
      const date = value.match(/发布时间[\s：:]*?(\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2})/u)?.[1]
        ?.replace(/[/.年月]/gu, "-");
      if (!date) continue;
      let card = el;
      // Include the title and cover above the metric block, without entering the next card.
      while (card.parentElement && (text(card.parentElement).match(/发布时间/gu) || []).length === 1 &&
             text(card.parentElement).length < 650 &&
             !text(card.parentElement).includes("仅展示跨域合作笔记")) {
        const parent = card.parentElement;
        const added = text(parent).length > text(card).length;
        if (added && text(parent).length - text(card).length > 160) break;
        card = parent;
        if (elements(card, "img, video").length) break;
      }
      const media = elements(card, "img, video").find(showing);
      let cover = null;
      if (media) {
        const src = media.currentSrc || media.getAttribute("src") || media.getAttribute("poster");
        if (src && !src.startsWith("data:")) {
          try {
            const asset = new URL(src, location.href);
            if (asset.protocol === "https:") cover = asset.origin + asset.pathname.split("!")[0];
          } catch {}
        }
      }
      const reserved = /^(?:含推广流量|跨域合作笔记|合作笔记|图文笔记|视频笔记|阅读|点赞|收藏|外溢进店量|外溢进店人数|发布时间|暂无数据|—|-|[\d,.]+)$/u;
      const titleNodes = elements(card, "[title], [class*=title i], h2, h3, h4");
      let title = titleNodes.map((part) => (part.title || text(part)).trim())
        .find((part) => part.length >= 2 && part.length < 250 &&
          !reserved.test(part) && !part.includes("\n"));
      const displayLines = text(card).split(/\n+/u).map((part) => part.trim()).filter(Boolean);
      const firstMetric = displayLines.findIndex((part) => /^(?:阅读|点赞|收藏|外溢进店量|外溢进店人数|发布时间)(?:[\s：:]|$)/u.test(part));
      if (!title && firstMetric > 0) {
        title = displayLines.slice(0, firstMetric).filter((part) => !reserved.test(part)).at(-1);
      }
      const tags = ["视频笔记", "图文笔记"].filter((name) => labels(card, name).length);
      const badge = labels(card, "含推广流量").length > 0;
      return { element: card, data: {
        ...cardIdentity(card), cover, date,
        title: title || null, reads: field(card, "阅读"), likes: field(card, "点赞"),
        contentType: tags.length === 1 ? tags[0] : null, promotion: badge ? "含推广流量" : null,
        saves: field(card, "收藏"), ...overflowFields(card)
      }};
    }
    return null;
  }
  function noteCards() {
    const dateNodes = labels(document, "发布时间");
    dateNodes.push(...elements(document, "div, span, p").filter((node) =>
      node.childElementCount === 0 && /^发布时间\s*[：:]?\s*\d{4}/u.test(text(node)) && showing(node)
    ));
    const result = new Map();
    for (const node of dateNodes) {
      const card = cardFrom(node);
      if (card) result.set(card.element, card);
    }
    return [...result.values()];
  }
  function switchControl() {
    for (const label of labels(document, "仅展示跨域合作笔记")) {
      const associated = label.closest("label")?.control;
      if (associated?.matches("input[type=checkbox]")) return associated;
      // Some sites hide the native input and style a separate switch track.
      for (let group = label.parentElement, depth = 0; group && depth < 5; depth++, group = group.parentElement) {
        const inputs = elements(group, "input[type=checkbox]");
        if (inputs.length === 1) return inputs[0];
        const semantic = elements(group, "[role=switch], [role=checkbox], [aria-checked]").filter(showing);
        if (semantic.length === 1) return semantic[0];
        if (inputs.length > 1 || semantic.length > 1) break;
      }
      for (let group = label.parentElement, depth = 0; group && depth < 4; depth++, group = group.parentElement) {
        const wrapper = elements(group, "button[class*=switch i], [class$=switch i]").find(showing);
        if (wrapper && switchState(wrapper) !== null) return wrapper;
      }
    }
    return null;
  }
  function switchState(control) {
    if (!control) return null;
    if (control instanceof HTMLInputElement && control.type === "checkbox") return control.checked;
    const aria = control.getAttribute("aria-checked");
    if (aria === "true" || aria === "false") return aria === "true";
    if (isSelected(control) || /(?:^|[-_\s])on(?:$|[-_\s])/iu.test(control.className)) return true;
    const color = getComputedStyle(control).backgroundColor.match(/\d+/gu)?.map(Number);
    if (color?.length >= 3) {
      const [red, green, blue] = color;
      if (red > 155 && red - green > 70 && red - blue > 55) return true;
      if (Math.max(red, green, blue) - Math.min(red, green, blue) < 25 && (color.length < 4 || color[3] > 0)) return false;
    }
    return null;
  }
  const key = (data) => JSON.stringify([data.id, data.date, data.cover, data.title, data.reads, data.likes, data.saves]);
  const visibleKeys = (cards) => JSON.stringify(cards.map(({data}) => [key(data), data.overflowLabel,
    data.overflowCount, data.overflowPeople]));
  function noteArea() {
    const copy = text(document.body);
    const busy = /加载中[，,\s]*(?:请稍等|请稍候)?/u.test(copy);
    const cards = noteCards();
    const empty = /(?:暂无(?:跨域)?合作笔记|暂无(?:相关)?笔记|没有符合条件的笔记)/u.test(copy) ||
      labels(document, "暂无数据").some((node) => {
        const panel = node.closest("main, section, [role=tabpanel]");
        return panel && panel.contains(switchControl());
      });
    return { cards, empty: empty && !cards.length, busy };
  }
  async function setNotePage(cross) {
    const noteType = () => tabInGroup("合作笔记", ["全部类型", "图文笔记", "视频笔记"]);
    if (!noteType()) {
      const navigation = tabInGroup("笔记数据", ["数据概览", "粉丝分析"]);
      if (navigation) navigation.click();
      else click("笔记数据");
    }
    const cooperation = await until(noteType, "找不到笔记案例里的「合作笔记」。");
    if (!switchControl() || !isSelected(cooperation) && !isSelected(cooperation.parentElement)) {
      cooperation.click();
    }
    const [control, initial] = await until(() => {
      const input = switchControl();
      const state = input && switchState(input);
      return typeof state === "boolean" ? [input, state] : null;
    }, "无法确认「仅展示跨域合作笔记」开关的状态。");
    if (initial !== cross) {
      const previous = noteArea();
      const oldKeys = visibleKeys(previous.cards);
      let loaded = false;
      control.click();
      await until(() => {
        const current = switchControl();
        const area = noteArea();
        loaded ||= area.busy;
        const changed = visibleKeys(area.cards) !== oldKeys ||
          area.cards.some(({ element }) => !previous.cards.some((card) => card.element === element));
        return current && switchState(current) === cross && !area.busy &&
          (area.empty || area.cards.length) && (changed || loaded || area.empty ||
          (cross && area.cards.some(({data}) => data.overflowLabel !== null)));
      }, "跨域开关切换后，页面没有返回可确认的笔记结果。", 16000);
    } else {
      await until(() => {
        const area = noteArea();
        return !area.busy && (area.cards.length || area.empty);
      }, "合作笔记没有加载出可读取的卡片。", 16000);
    }
  }
  function scrollContainer(card) {
    for (let el = card?.parentElement; el && el !== document.body; el = el.parentElement) {
      if (/(auto|scroll)/u.test(getComputedStyle(el).overflowY) &&
          el.clientHeight > 0 && el.scrollHeight > el.clientHeight + 2) return el;
    }
    return document.scrollingElement;
  }
  const disabled = (node) => node.closest('[disabled], [aria-disabled="true"], [class*=pagination-disabled i], [class*=is-disabled i]');
  const nextSelector = '[aria-label="下一页"], [title="下一页"], [aria-label="Next page" i], [class*=pagination-next i], [class*=pager-next i], button[class=next i]';
  function pageNumber(node) {
    const contents = text(node);
    const number = node.title || contents;
    return /^\d{1,4}$/u.test(number) && /^\s*(?:\d{1,4})?\s*$/u.test(contents) ? Number(number) : null;
  }
  function pager(scope = document, includeSingle = false) {
    const roots = new Set(elements(scope, "nav, ul, [class*=pagination i], [class*=pager i]"));
    let singlePage = null;
    for (const first of labels(scope, "1")) {
      for (let parent = first.parentElement, depth = 0; parent && depth < 5; depth++, parent = parent.parentElement) {
        if (/^[0-9\s.·…<>‹›]+$/u.test(text(parent))) roots.add(parent);
      }
    }
    for (const root of roots) {
      if (text(root).length > 200 || !showing(root)) continue;
      const candidates = elements(root, "button, a, li, [tabindex], [role=button], [title], span, div");
      const pages = new Map();
      let active = null;
      for (const node of candidates) {
        const number = pageNumber(node);
        if (!number || !showing(node)) continue;
        if (!pages.has(number) || node.matches("button, a, [role=button]")) pages.set(number, node);
        const state = node.closest('[aria-current="page"], [aria-selected="true"], [class*=item-active i], .is-active, .active, .selected');
        if (state && state !== root && root.contains(state)) active = number;
      }
      if ((!pages.has(1) || pages.size < 2) && !(includeSingle && pages.size &&
          (active !== null || root.matches('[class*=pagination i], [class*=pager i]')))) continue;
      const nextControl = elements(root, nextSelector).find((node) => showing(node));
      const next = nextControl && !disabled(nextControl) ? nextControl : null;
      const result = { pages, active, next, nextControl, last: Math.max(...pages.keys()) };
      if (pages.size > 1 || nextControl) return result;
      singlePage ||= result;
    }
    return singlePage || {
      pages: new Map(), active: null, last: null, nextControl: null,
      next: [...elements(document, nextSelector), ...labels(document, "下一页")].find((node) => showing(node) && !disabled(node))
    };
  }
  async function startAtFirstPage() {
    const paginator = pager();
    const first = paginator.pages.get(1);
    if (!first && paginator.active > 1) throw new Error("未能切回第 1 页，列表待核实。");
    if (!first || paginator.active === 1) return;
    const previous = visibleKeys(noteArea().cards);
    first.click();
    await wait(260);
    await until(() => {
      const area = noteArea();
      const active = pager().active;
      return !area.busy && (area.cards.length || area.empty) &&
        (active === 1 || active === null) &&
        (paginator.active === null || visibleKeys(area.cards) !== previous);
    }, "切回第 1 页时没有读到结果。");
  }
  // Detail drawers render a copy control with no href on many PGY builds.
  // Capture only the specific button's outgoing note URL, never read the user's clipboard.
  const plain = value => String(value ?? "").normalize("NFC").replace(/\s+/gu,"").trim();
  const fullTitle = value => String(value ?? "").normalize("NFC").trim().replace(/\s+/gu," ");
  const copyLabel = /^复制(?:小红书)?笔记链接$/u;
  const visible = n => !!n?.isConnected && showing(n) && getComputedStyle(n).display !== "none";
  const noteCopyControl = () => elements(document,
    "button,a,span,div,[role=button],[title],[aria-label],[data-clipboard-text]").find(n =>
      n.childElementCount < 6 && visible(n) &&
      [n.getAttribute("title"), n.getAttribute("aria-label"), text(n)].some(s=>copyLabel.test(plain(s))) &&
      !elements(n,"span,div,button,a").some(x => copyLabel.test(plain(text(x))) && visible(x)));
  function notePanel(control) {
    for (let p = control; p && p !== document.body; p=p.parentElement) {
      if (!text(p).includes("笔记详情")) continue;
      if (p.matches("[role=dialog],aside,[class*=drawer i],[class*=modal i],[class*=dialog i]") &&
          !/header|title|head\b/iu.test(p.className) && !text(p).includes("仅展示跨域合作笔记") &&
          (p.getBoundingClientRect().height > 130 || text(p).includes("本篇笔记数据"))) return p;
      if ((text(p).includes("本篇笔记数据") || text(p).includes("发布于")) &&
          !text(p).includes("仅展示跨域合作笔记")) return p;
    }
    return null;
  }
  async function closeNotePanel(control) {
    if (!visible(control)) return true;
    const root = notePanel(control);
    const closeSelector = '[aria-label*="关闭"],[aria-label="Close" i],[title="关闭"],[title="Close" i],[class*="close" i],[data-icon="close" i],button';
    for(let header=control.parentElement; header && header!==document.body; header=header.parentElement){
      if (text(header).includes("仅展示跨域合作笔记")) break;
      if (text(header).includes("笔记详情")) {
        const close=elements(header,closeSelector).find(x=>{
          const detail = [x.getAttribute("title"),x.getAttribute("aria-label"),x.getAttribute("data-icon"),
                          x.getAttribute("class"),plain(text(x))].join(" ");
          return visible(x) && !x.contains(control) && !/邀约|投放|合作|加[入到]|清单|分享|关注|私信|购买|复制/iu.test(detail)
            && /close|关闭|[×✕✖]/iu.test(detail) && plain(text(x)).length<=8;
        });
        if(close){
          (close.closest("button,[role=button]") || close).dispatchEvent(new MouseEvent("click",{bubbles:true,cancelable:true,view:window}));
          break;
        }
      }
      if (header===root) break;
    }
    const deadline = Date.now() + 1200;
    while (visible(control) && Date.now() < deadline) await wait(65);
    return !visible(control);
  }
  async function copyFromNote(control) {
    const button=control.closest("button,a,[role=button],[data-clipboard-text]") || control;
    let link=null, different=false;
    function take(raw){
      if(typeof raw !== "string") return;
      for (const item of [raw.trim(),...(raw.match(/https?:\/\/[^\s，。；"'<>]+/gu) || [])]){
        // Some copy controls emit the legacy HTTP form. Never open it, only parse an
        // allowlisted path and construct the HTTPS permalink from the verified note ID.
        const next=noteURL(item.replace(/^http:\/\//iu,"https://"));
        if (!next) continue;
        if (link && next.id!==link.id) different=true;
        else link=next;
      }
    }
    for (const n of [control,button,control.parentElement]){
      for (const a of ["href","data-clipboard-text","data-copy-text","data-note-url"]) take(n?.getAttribute(a));
    }
    if(!link){
      const cb=navigator.clipboard, restores=[];
      function replace(object, key, fn) {
        if (!object) return;
        const old=Object.getOwnPropertyDescriptor(object,key);
        try {
          Object.defineProperty(object,key,{configurable:true,writable:true,value:fn});
          restores.push(()=>{if(old) Object.defineProperty(object,key,old);else delete object[key];});
        } catch {}
      }
      // Some clipboard libraries use a temporary selection instead of Clipboard.writeText.
      function selected(){
        const el=document.activeElement;
        if (el?.matches('input:not([type=password]),textarea') && el.selectionStart!==null &&
            el.selectionEnd>el.selectionStart) take(el.value.slice(el.selectionStart,el.selectionEnd));
        take(document.getSelection()?.toString());
      }
      function copyEvent(e) { selected(); take(e.clipboardData?.getData("text/plain")); e.preventDefault(); }
      const oldCommand=document.execCommand;
      try {
        replace(cb,"writeText",async value=>take(value));
        replace(cb,"write",async items=>{
          for(const item of items) if(item.types?.includes("text/plain"))take(await (await item.getType("text/plain")).text());
        });
        replace(document,"execCommand",function(action,...args){
          if(String(action).toLowerCase()!=="copy") return oldCommand?.call(this,action,...args);
          selected();
          return true;
        });
        document.addEventListener("copy",copyEvent,true);
        control.click();
        const deadline = Date.now() + 1200;
        while (!link && Date.now() < deadline) { checkPage(); await wait(60); }
      } finally {
        document.removeEventListener("copy",copyEvent,true);
        for(const restore of restores.reverse()) restore();
      }
    }
    return different ? {conflict:true} : link;
  }
  const detailCache=new Map();
  let missedPanels=0;
  async function readDrawer(card,data) {
    if(data.id || data.idConflict || !input.noteDetails || !data.title || !data.date) return;
    const ident=key(data);
    if(detailCache.has(ident)) { Object.assign(data,detailCache.get(ident));return; }
    if(missedPanels>=3 || !card.isConnected) return;
    if(noteCopyControl()) { missedPanels=3; return; }
    const before=Date.now();
    let control=null;
    try {
      checkPage();
      const title=fullTitle(data.title);
      const named=elements(card,"[title],[class*=title i],h1,h2,h3,h4,p,span,a,div")
        .filter(x=>visible(x)&&(!x.children.length || x.childElementCount<3))
        .find(x=>fullTitle(x.getAttribute("title"))===title || fullTitle(text(x))===title);
      const cover=elements(card,"[class*=cover i],img,video,[class*=poster i]").find(visible);
      const targets=[...new Set([named,cover,card].filter(n=>visible(n)&&
        !n.closest("a[href],input,button,[role=button][aria-label*=邀约]") &&
        !/邀约|加入清单|添加合作|立即购买/u.test(plain(n.getAttribute("aria-label")))))];
      if(!targets.length){detailCache.set(ident,{});return;}
      const seq=detailCache.size+1;
      window.__pgyLinkProgress=seq;
      for (const node of targets.slice(0,2)) {
        if(!card.isConnected || !visible(node) ||
           (!fullTitle(text(card)).includes(title) && fullTitle(named?.getAttribute("title"))!==title))break;
        node.click();
        const end=Date.now()+1900;
        do{checkPage();control=noteCopyControl();if(control)break;await wait(90);}while(Date.now()<end);
        if(control)break;
        if(labels(document,"笔记详情").length)break;
      }
      if(!control){missedPanels++;detailCache.set(ident,{});return;}
      missedPanels=0;
      let matched=false;
      const deadline = Date.now() + 2600;
      while (Date.now() < deadline) {
        checkPage();
        const panel=notePanel(control);
        if(panel){
          const body=text(panel);
          const heading=elements(panel,"h1,h2,h3,h4,[class*=title i],[title],p,span,div").some(n=>
            n.childElementCount<4 && (fullTitle(text(n))===title||fullTitle(n.getAttribute("title"))===title));
          const date=body.match(/(?:发布于|发布时间)[\s：:]*(\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2})/u)?.[1]?.replace(/[/.年月]/gu,"-");
          const day=s=>s.split("-").map(Number).join("-");
          if (heading && date && day(date) !== day(data.date)) break;
          if (heading) { matched=true; break; }
        }
        await wait(85);
      }
      let result={};
      if(matched && visible(control)){
        const value=await copyFromNote(control);
        checkPage();
        if(value?.conflict)result={idConflict:true};
        else if(value?.id)result={id:value.id,link:value.href,linkSource:"详情复制"};
      }
      detailCache.set(ident,result);
      Object.assign(data,result);
    } catch (error) {
      checkPage(); // Keep access gates, cancellation and navigation fatal for the current pass.
      missedPanels++;
      detailCache.set(ident, {});
    } finally {
      if(control && !(await closeNotePanel(control))) missedPanels=3;
      // Keep the list's timeout independent of time spent opening individual notes.
      phaseDeadline+=Math.min(Date.now()-before,12000);
    }
  }

  async function scanNotes(cross) {
    const rows = new Map();
    const warnings = [];
    try {
      await setNotePage(cross);
      await startAtFirstPage();
      let area = noteArea();
      if (area.empty) return { notes: [], complete: true, warnings };
      const scroller = scrollContainer(area.cards[0]?.element);
      if (!scroller) throw new Error("无法识别笔记滚动区。");
      if (scroller !== document.scrollingElement) scroller.scrollTop = 0;
      let stable = 0;
      let lastState = "";
      let page = 1;
      const seenPages = new Set();
      for (let step = 0; step < 260; step++) {
        checkPage();
        area = noteArea();
        if (area.busy) {
          await until(() => !noteArea().busy, "笔记列表继续加载时超时。");
          area = noteArea();
        }
        if (switchState(switchControl()) !== cross) throw new Error("列表筛选状态发生变化，已保留已读记录。");
        if (cross && area.cards.some(({data}) => !data.overflowLabel)) {
          // Metric cells may mount after the card. A blank remains unknown, never numeric zero.
          await wait(400);
          checkPage();
          area = noteArea();
          if (area.busy || (!area.cards.length && !area.empty)) continue;
        }
        const paginator = pager();
        const current = paginator.active ?? page;
        if (paginator.pages.size > 1 || paginator.next) {
          const signature = visibleKeys(area.cards);
          if (seenPages.has(signature)) throw new Error("翻页后重复出现同一组笔记。");
          if (current !== page) throw new Error("页码跳跃，列表待核实。");
          seenPages.add(signature);
        }
        const pageKeys = new Set();
        const originalPage = visibleKeys(area.cards);
        for (const { element, data } of area.cards) {
          if (!cross && input.noteDetails) await readDrawer(element, data);
          const rowKey = data.id ? "id:" + data.id : key(data);
          const prior = rows.get(rowKey);
          if (prior && (pageKeys.has(rowKey) || (data.id &&
              (prior.date !== data.date || (prior.title && data.title && prior.title !== data.title))))) {
            prior.idConflict = true;
            data.idConflict = true;
            rows.set(rowKey + ":conflict:" + key(data), data);
            if (!warnings.includes("存在重复或冲突的笔记标识，请复核。")) warnings.push("存在重复或冲突的笔记标识，请复核。");
          } else {
            if (prior?.idConflict) data.idConflict = true;
            rows.set(rowKey, data);
          }
          pageKeys.add(rowKey);
        }
        if (paginator.pages.size > 1 || paginator.next) {
          const next = paginator.pages.get(current + 1) ?? paginator.next;
          if (!next) {
            if (paginator.last !== null && current < paginator.last) {
              throw new Error("只读到第 " + current + " 页，下一页入口不可用。");
            }
            return { notes: [...rows.values()], complete: true, warnings };
          }
          const previous = originalPage;
          next.click();
          await until(() => {
            const updated = noteArea();
            const active = pager().active;
            return !updated.busy && updated.cards.length && (active === null || active === current + 1) &&
              visibleKeys(updated.cards) !== previous;
          }, "第 " + (current + 1) + " 页未返回可以确认的新笔记。");
          page = current + 1;
          continue;
        }
        const bottom = scroller.scrollTop + scroller.clientHeight >= scroller.scrollHeight - 8;
        const state = [scroller.scrollHeight, scroller.scrollTop, area.cards.length, rows.size].join("/");
        stable = bottom && state === lastState ? stable + 1 : 0;
        lastState = state;
        if (stable >= 3) return { notes: [...rows.values()], complete: true, warnings };
        if (!bottom) scroller.scrollBy(0, Math.max(280, scroller.clientHeight * 0.78));
        await wait(bottom ? 375 : 175);
      }
      throw new Error("笔记列表持续加载，已保留读取到的部分。");
    } catch (error) {
      warnings.push(error.message);
      return { notes: [...rows.values()], complete: false, warnings };
    }
  }
  function detailLink(raw) {
    try {
      const url = new URL(raw, location.href);
      if (url.origin === location.origin && /^\/solar\/pre-trade\/blogger-detail\/[^/]+\/?$/u.test(url.pathname)) {
        return url.origin + url.pathname;
      }
    } catch {}
    return null;
  }
  function searchArea() {
    const tableSelector = 'table, [role="table"], [role="grid"]';
    const headers = elements(document, 'th, [role="columnheader"]').filter((node) => clean(text(node)) === "博主信息");
    const resultTables = headers.map((node) => node.closest(tableSelector)).filter(Boolean);
    const hasDataRows = (node) => elements(node, 'tbody td, [role="cell"], [role="gridcell"]').some(showing);
    let table = resultTables.find(hasDataRows);
    if (!table) {
      for (const headerTable of resultTables) {
        for (let region = headerTable.parentElement, depth = 0; region && depth < 4; region = region.parentElement, depth++) {
          table = elements(region, tableSelector).find(hasDataRows);
          if (table) break;
        }
        if (table) break;
      }
    }
    table ||= resultTables.at(-1);
    const totalBanner = elements(document, "div, span, p").find((node) =>
      node.childElementCount <= 4 && /^(?:推荐|共|找到|搜索到)\s*[\d,，]+\s*位博主$/u.test(text(node)) && showing(node));
    const count = text(totalBanner).match(/[\d,，]+/u)?.[0].replace(/[,，]/gu, "");
    const total = count === undefined ? null : Number(count);
    if (!table) return total === 0 && !labels(document, "加载中，请稍等").length
      ? { rows: [], total, signature: "empty", paging: null, busy: false } : null;

    let region = table.parentElement;
    for (let depth = 0; region.parentElement && depth < 7; depth++, region = region.parentElement) {
      if (labels(region, "跳至").length || region.querySelector(nextSelector)) break;
    }
    const rows = [];
    for (const row of elements(table, 'tbody tr, [role="row"]')) {
      if (!showing(row)) continue;
      const cell = row.querySelector('td, [role="cell"], [role="gridcell"]');
      if (!cell || !text(cell)) continue;
      const allText = text(cell).split(/\n+/u).map((line) => line.trim()).filter(Boolean);
      const detailAnchor = elements(cell, "a[href]").find((anchor) => detailLink(anchor.href));
      const hint = elements(cell, "[title], [class]").find((node) => showing(node) && text(node) &&
        (node.title === text(node) || /nickname|nick-name|blogger.?name|author.?name|user.?name|creator.?name/iu.test(node.className)) &&
        !text(node).includes("\n") && !/^(?:优质博主|优质)$/u.test(text(node)));
      const name = text(hint || detailAnchor) || allText.find((line) => !/^(?:优质博主|优质)$/u.test(line));
      if (!name || /^(?:暂无|暂无数据|没有找到相关博主|无数据)$/u.test(name)) continue;
      const leaf = labels(cell, name)[0];
      const target = detailAnchor || leaf || hint;
      const link = detailAnchor ? detailLink(detailAnchor.href) : null;
      const avatar = cell.querySelector("img");
      rows.push({ name, target, cell, link, identity: link?.split(/[?#]/u)[0] || [name, avatar?.getAttribute("src"), allText.join("|")] });
    }
    const loading = region.getAttribute("aria-busy") === "true" ||
      elements(region, '[aria-busy="true"], [class*=loading-spinner i], [class*=spin-spinning i]')
      .some(showing) || ["加载中，请稍等", "加载中"].some((label) => labels(region, label).length);
    const empty = total === 0 || ["暂无数据", "没有找到相关博主", "暂无博主"].some((label) => labels(region, label).length);
    if (!rows.length && !empty && !loading) return null;
    return { rows, total, signature: JSON.stringify(rows.map((row) => row.identity)), paging: pager(region, true), busy: loading };
  }
  function searchSnapshot(area, page) {
    const paging = area.paging;
    const number = paging?.active ?? page;
    return {
      names: area.rows.map((row) => row.name), total: area.total, signature: area.signature, number,
      hasNext: !!(paging?.pages.get(number + 1) || paging?.next),
      endConfirmed: !!paging?.nextControl && !!disabled(paging.nextControl)
    };
  }
  async function searchReady(page, accept, initialDelay = 0) {
    const started = Date.now();
    let stableSignature = null, changed = started;
    return await until(() => {
      const current = searchArea();
      if (!current || current.busy) {
        stableSignature = null;
        return null;
      }
      const snapshot = searchSnapshot(current, page);
      if (!accept(snapshot)) return null;
      const key = JSON.stringify(snapshot);
      const now = Date.now();
      if (key !== stableSignature) { stableSignature = key; changed = now; }
      return now - started >= initialDelay && now - changed >= 400 ? snapshot : null;
    }, "第 " + page + " 页筛选结果尚未加载或无法确认。", 16000);
  }
  async function searchResults() {
    if (phase === "searchFirst") {
      window.__pgyCaptureStopped = false;
      await searchReady(1, () => true);
      const area = searchArea();
      const first = area.paging?.pages.get(1);
      if (!first || area.paging.active === 1 || (area.paging.pages.size === 1 && !area.paging.next)) {
        return searchSnapshot(area, 1);
      }
      first.click();
      return await searchReady(1, (snapshot) => snapshot.number === 1 &&
        (area.paging.active === null || snapshot.signature !== area.signature), 650);
    }
    checkPage();
    const area = searchArea();
    if (!area || area.busy || area.signature !== input.signature) {
      throw new Error("筛选结果已变化，请重新开始采集。");
    }
    if (phase === "searchNext") {
      const next = area.paging?.pages.get(input.number + 1) || area.paging?.next;
      if (!next) throw new Error("找不到下一页入口。");
      next.click();
      return await searchReady(input.number + 1, (snapshot) =>
        snapshot.number === input.number + 1 && snapshot.signature !== area.signature, 650);
    }

    const row = area.rows[input.index];
    if (!row) throw new Error("找不到该博主的结果行。");
    if (row.link) return { url: row.link };
    let url = null;
    const save = (value) => { url ||= detailLink(value); };
    const popup = { focus() {}, close() {}, closed: false };
    Object.defineProperty(popup, "location", {
      get: () => ({ replace: save, assign: save, set href(value) { save(value); } }),
      set: save
    });
    const open = window.open;
    try {
      window.open = (value) => { save(value); return popup; };
      (row.target || row.cell).click();
      await wait(250);
      if (!url && row.target && row.target !== row.cell) {
        // A click on the label bubbles through the normal card handler.
        await wait(300);
      }
      checkPage();
      return { url };
    } finally {
      window.open = open;
    }
  }
  if (isSearch) return await searchResults();
  if (phase === "overview") {
    window.__pgyCaptureStopped = false;
    window.__pgyLinkProgress = 0;
    const existing = noteCopyControl();
    if (existing && !(await closeNotePanel(existing))) throw new Error("请先关闭已打开的笔记详情，再重新采集。");
    return await overview();
  }
  try {
    return await scanNotes(phase === "cross");
  } finally {
    const top = scrollContainer(noteCards()[0]?.element);
    if (top) top.scrollTop = 0;
  }
}
