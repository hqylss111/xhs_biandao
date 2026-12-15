function readProfile(uid) {
  const blocked = { notes: [], end: false, blocked: true };
  const identifier = (value) => typeof value === "string" && /^[0-9a-fA-F]{24}$/u.test(value)
    ? value.toLowerCase() : null;
  const profile = /^\/user\/profile\/([0-9a-fA-F]{24})\/?$/u.exec(location.pathname);
  const site = (url) => url.protocol === "https:" && !url.port &&
    (url.hostname === "www.xiaohongshu.com" || url.hostname === "xiaohongshu.com");
  const author = identifier(uid);
  if (!author || !site(location) || identifier(profile?.[1]) !== author) return blocked;

  const visible = (node) => node.getClientRects().length > 0 &&
    getComputedStyle(node).visibility === "visible";
  const shown = (root, selector) => Array.from(root.querySelectorAll(selector)).filter(visible);
  const text = (node) => (node?.innerText || node?.textContent || "").trim();
  const cards = "section.note-item, article.note-item, .note-card";
  // Stop before touching the profile feed if an access prompt covers it.
  const gates = ".login-container, .login-mask, .login-modal, .login-dialog, .login-popup, " +
    ".login-box, .login-view, [class*=captcha i], iframe[src*=captcha i], .verify-container";
  if (shown(document, gates).length) return blocked;
  const notices = '[role="dialog"], [aria-modal="true"], dialog[open], .modal, .error-container, ' +
    '.empty-container, .error-page, .not-found, .login-prompt, h1, h2';
  const denied = /(?:请先登录|登录后|登录小红书|扫码登录|验证码登录|安全验证|完成验证|访问过于频繁|操作频繁|无权查看|暂无权限|私密账号|无法查看|用户不存在|账号已注销)/u;
  if (shown(document, notices).some((node) => !node.closest(cards) && denied.test(text(node)))) return blocked;

  // Profile timestamps are milliseconds. Modern Shanghai calendar days use UTC+8.
  const day = (ms) => Number.isSafeInteger(ms) && ms >= 1e12 && ms < 1e13
    ? new Date(ms + 8 * 3600000).toISOString().slice(0, 10) : null;
  const records = new Map();
  const rejected = new Set();
  function add(id, rawTitle, date) {
    const title = typeof rawTitle === "string" ? rawTitle.trim() : "";
    if (!id || !title || !date || /(?:\.{2,}|…|⋯)$/u.test(title)) return;
    const prior = records.get(id);
    if (prior && (prior.title !== title || prior.date !== date)) rejected.add(id);
    else records.set(id, { id, title, date });
  }

  const un = (value) => value?.__v_isRef ? value.value : value;
  const feed = un(window.__INITIAL_STATE__?.user?.notes);
  for (const item of Array.isArray(feed) ? feed.flat(3) : []) {
    const card = item?.noteCard;
    if (!card) continue;
    const id = identifier(card.noteId || item.id);
    if (!id) continue;
    if (identifier(card.user?.userId) !== author) {
      if (card.user?.userId) rejected.add(id);
      continue;
    }
    add(id, card.displayTitle, day(card.time));
  }

  function displayedDay(node) {
    const raw = node.getAttribute("datetime") || text(node);
    const parts = /^(?:发布于\s*)?(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?(?:[ T]\d\d?:\d\d(?::\d\d(?:\.\d+)?)?(Z|[+-]\d\d:\d\d)?)?$/u.exec(raw);
    if (!parts) return null;
    const date = parts[1] + "-" + parts[2].padStart(2, "0") + "-" + parts[3].padStart(2, "0");
    if (day(Date.UTC(+parts[1], +parts[2] - 1, +parts[3])) !== date) return null;
    return parts[4] ? day(Date.parse(raw)) : date;
  }
  const items = shown(document, cards);
  for (const item of items) {
    const dates = shown(item, "time, .date, .publish-date, .publish-time").map(displayedDay).filter(Boolean);
    if (new Set(dates).size !== 1) continue;
    const ids = new Set(), authors = new Set();
    for (const anchor of shown(item, "a[href]")) {
      try {
        const href = anchor.getAttribute("href")?.trim();
        if (!href || !/^(?:https:\/\/|\/{1,2})[^/]/iu.test(href)) continue;
        const url = new URL(href, location.href);
        if (!site(url) || url.username || url.password) continue;
        const match = /^\/user\/profile\/([a-fA-F0-9]{24})(?:\/([a-fA-F0-9]{24}))?\/?$/u.exec(url.pathname);
        if (match) authors.add(identifier(match[1]));
        const id = identifier(match?.[2] || /^\/(?:explore|discovery\/item)\/([^/]+)\/?$/u.exec(url.pathname)?.[1]);
        if (id) ids.add(id);
      } catch {}
    }
    if (ids.size !== 1 || authors.size !== 1 || !authors.has(author)) continue;
    const id = ids.values().next().value;
    if (records.has(id)) continue;
    const title = shown(item, ".title, .note-title")[0];
    if (title) add(id, title.getAttribute("title") || text(title), dates[0]);
  }
  for (const id of rejected) records.delete(id);

  const markers = '.end-container, .end-text, .no-more, .feeds-bottom, .empty-container, [role="status"]';
  const end = shown(document, markers).some((node) => !node.closest(cards) &&
    /^(?:没有更多(?:内容)?了?|你已经看完了|THE\s*END|暂无笔记|还没有发布笔记)[。!！~～\s]*$/iu.test(text(node)));
  if (!end) {
    let root = items.at(-1)?.parentElement;
    while (root && root !== document.body &&
      (!/auto|scroll/u.test(getComputedStyle(root).overflowY) || root.scrollHeight <= root.clientHeight)) {
      root = root.parentElement;
    }
    if (root && root !== document.body) root.scrollTop = root.scrollHeight;
    else window.scrollTo(0, document.documentElement.scrollHeight);
  }
  return { notes: [...records.values()], end, blocked: false };
}
