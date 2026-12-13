(() => {
  'use strict';

  const basic = ['曝光', '阅读', '播放', '点赞', '收藏', '评论', '分享'];
  const business = ['外溢进店量', '外溢进店人数', '成交订单数', '退款订单数', '原表外溢'];
  const counts = [...basic, ...business];
  const experienceFields = ['使用场景', '原来困扰', '刚用感受', '随后感受', '揭后或后续', '喜欢的细节', '不足'];
  const ideaFields = ['本人联想', '创作提议', '可拍动作', '品牌必讲', '待核对', '下次只问'];
  const reviewFields = ['选题理由', '原判断', '参考案例', '成片要点', '观众反馈', '替代解释', '判断结果'];
  const dates = ['发布时间', '采集时间'];
  const states = new Map();
  // Older imported records may have no persistent ID. Keep those keys local to this view.
  const oldKeys = new WeakMap();
  let serial = 0;
  function rowKey(s, row) {
    if (!row) return '';
    if (row[s.id]) return row[s.id];
    if (!oldKeys.has(row)) oldKeys.set(row, 'old-' + ++serial);
    return oldKeys.get(row);
  }

  const esc = value => window.studio.esc(String(value ?? ''));
  const icon = (name, size = 16) => window.studio.icon(name, size);
  const today = () => new Intl.DateTimeFormat('sv-SE', {timeZone: 'Asia/Shanghai'}).format(new Date());
  const stamp = row => (row.记录日期 || row.采集时间 || row.发布时间 || '').slice(0, 10);
  const title = row => row.作品 || row.产品;
  const teaser = row => row.观察 || row.一句话体验 || row.本人原话 || '';
  const slot = value => /^\d+[dh]$/.test(value) ?
    '发布后 ' + value.replace('h', ' 小时').replace('d', ' 天') : (value || '').replace('T', ' ');
  const metric = value => Number.isSafeInteger(value) && value >= 0;
  const chip = label => label ? `<span class="j-chip">${esc(label)}</span>` : '';
  const button = (action, label, symbol, style = '') =>
    `<button type="button" data-j="${action}" class="btn ${style}">${symbol ? icon(symbol) : ''}${label}</button>`;

  function field(s, key, placeholder = '', kind = 'text', required = false, label = key) {
    const value = s.form[key] ?? '';
    const attr = `name="${key}" class="field" ${required ? 'required' : ''} placeholder="${esc(placeholder)}"`;
    let input;
    if (Array.isArray(kind)) {
      input = `<select ${attr}>${kind.map(v =>
        `<option value="${esc(v)}" ${v === value ? 'selected' : ''}>${esc(v || '暂不判断')}</option>`).join('')}</select>`;
    } else if (typeof kind === 'number') {
      input = `<textarea ${attr} rows="${kind}" maxlength="20000">${esc(value)}</textarea>`;
    } else {
      const extra = counts.includes(key) ? 'inputmode="numeric" maxlength="15"' :
        key === '产品' ? 'list="journal-products"' : 'maxlength="20000"';
      input = `<input ${attr} type="${kind}" value="${esc(value)}" ${extra}>`;
    }
    return `<label class="j-field"><span>${esc(label)}${required ? '<b aria-hidden="true">*</b>' : ''}</span>${input}</label>`;
  }

  const pair = (...fields) => `<div class="j-cols">${fields.join('')}</div>`;
  const note = text => `<p class="j-note">${text}</p>`;
  function fold(s, label, body) {
    return `<details data-fold="${label}" ${s.folds.has(label) ? 'open' : ''}>
      <summary>${label}</summary><div class="j-stack">${body}</div></details>`;
  }

  function experienceForm(s) {
    const f = (...args) => field(s, ...args);
    return pair(f('产品', '品牌、产品名或色号', 'text', true), f('记录日期', '', 'date', true)) +
      f('本人原话', '刚用完，最想跟朋友说的那句话是什么？', 5, true) +
      f('一句话体验', '留空时直接用你的原话') +
      pair(f('品类', '如面霜、唇釉'), f('使用场景', '当时在哪儿，怎么用的？')) +
      fold(s, '使用前后与细节', pair(...experienceFields.slice(1).map(k => f(k, '', 2)))) +
      fold(s, '创作想法与待核对项', pair(...ideaFields.map(k => f(k, '', 2))));
  }

  function reviewForm(s) {
    const f = (...args) => field(s, ...args);
    const metrics = keys => `<div class="j-numbers">${keys.map(k => f(k, '—')).join('')}</div>`;
    return pair(f('作品', '实际发布的笔记标题', 'text', true), f('产品', '关联的产品名', 'text', true)) +
      pair(f('作品标识', '笔记 ID 或自定唯一编号，同一作品请沿用', 'text', true), f('版本', '如 V1', 'text', true)) +
      pair(f('统计时点', '如 24h、72h、7d', 'text', true),
        f('投流状态', '', ['未知', '未投流', '已投流'], true)) +
      `<div class="j-data"><h3>发布表现</h3>${note('至少记录一项数据、观众反馈或成片要点。未知留空，实际为零填 0。')}${metrics(basic)}</div>` +
      pair(f('观众反馈', '记录一句真实评论', 2), f('成片要点', '开头、关键画面或收尾', 2)) +
      pair(f('观察', '哪些表现值得注意？', 3, true), f('下次验证', '下一条只试一个改动', 3, true)) +
      fold(s, '时间与商业数据', pair(...dates.map(k => f(k, '', 'datetime-local'))) +
        note('时间均为北京时间。旧表外溢未区分单位时，只填「原表外溢」。') + metrics(business) +
        f('归因窗口', '按后台显示的口径填写')) +
      fold(s, '选题与判断', pair(f('选题理由', '', 2), f('原判断', '', 2), f('参考案例', '案例编号或名称'),
        f('判断结果', '', ['', '支持', '相反', '未能判断'])) + f('替代解释', '还有哪些可能影响结果的因素？', 2));
  }

  function composer(s) {
    const products = new Set([...window.studio.data.experiences, ...window.studio.data.reviews].map(r => r.产品).filter(Boolean));
    return `<form class="j-entry" autocomplete="off" novalidate>
      <div class="j-scroll"><div class="j-page">
        <div class="j-header"><h2>${s.review ? '记录发布表现' : '记一次体验'}</h2>
          ${s.review ? button('draft', '从当前稿件带入', 'pen') : ''}</div>
        ${note(s.review ? '每个统计时点单独保存，累计数据不相加。' : '先记下亲身感受，创作想法可以单独写在下方。')}
        <datalist id="journal-products">${[...products].map(p => `<option value="${esc(p)}"></option>`).join('')}</datalist>
        <div class="j-stack">${s.review ? reviewForm(s) : experienceForm(s)}</div>
      </div></div>
      <div class="j-foot"><div class="j-bar">
        <span class="j-status" role="status"></span>
        ${button('reset', '清空', '', 'j-reset')}
        <button type="submit" class="btn primary">${icon('check')}保存${s.review ? '复盘' : '体验'}</button>
      </div></div></form>`;
  }

  function group(r, keys, label) {
    const entries = keys.filter(k => r[k]);
    return entries.length ? `<section><h3>${label}</h3><dl>${entries.map(k =>
      `<dt>${k}</dt><dd class="${k === '待核对' ? 'j-warning' : ''}">${esc(r[k])}</dd>`).join('')}</dl></section>` : '';
  }

  function detail(s, r) {
    const tags = s.review ? [r.产品, r.版本, slot(r.统计时点), r.投流状态] : [r.品类 || '亲身体验', r.记录日期];
    const data = counts.filter(k => metric(r[k]));
    const stats = data.length ? `<section><h3>发布表现</h3><div class="j-stats">${data.map(k =>
      `<div>${k}<strong>${r[k].toLocaleString('zh-CN')}</strong></div>`).join('')}</div>
      ${note('仅显示本次记录的数据，不与其他时点相加。')}</section>` : '';
    const body = s.review ?
      stats + group(r, [...dates, '归因窗口'], '统计信息') + group(r, reviewFields, '作品与反馈') +
        group(r, ['下次验证'], '下一条怎么拍') :
      group(r, r.本人原话 === teaser(r) ? experienceFields : ['本人原话', ...experienceFields], '使用体验') +
        group(r, ideaFields.slice(0, 3), '创作想法') + group(r, ideaFields.slice(3), '拍摄前确认');
    return `<div class="j-scroll"><article class="j-page">
      <div class="j-tags">${tags.map(chip).join('')}</div>
      <h2>${esc(title(r))}</h2>
      <div class="j-quote"><small>${s.review ? '这次观察' : '我的体验'}</small><p>${esc(teaser(r))}</p></div>${body}
      </article></div>
      <div class="j-foot"><div class="j-bar">
        ${button('copy', '复制记录', 'copy')}
        <span class="j-space"></span>
        ${button('skill', s.review ? '用技能复盘' : '用技能整理', s.review ? 'chart' : 'journal', s.review ? 'primary' : '')}
        ${s.review ? '' : button('use', '带入写稿', 'pen', 'primary')}
      </div></div>`;
  }

  function newForm(s) {
    s.form = s.review ? {投流状态: '未知'} : {记录日期: today()};
    s.folds = new Set();
    s.dirty = false;
    s.error = '';
    s.confirmReset = false;
    s.scroll = 0;
  }

  function fillDraft(s) {
    const d = window.studio.draft || {};
    let filled = 0;
    for (const [key, value] of Object.entries({作品: d.笔记标题, 产品: (d.选题与产品||'').split('｜')[0], 版本: d.版本?'V'+d.版本:'', 参考案例: d.参考案例})) {
      if (String(value ?? '').trim() && !s.form[key]?.trim()) {
        s.form[key] = String(value).trim();
        filled++;
        if (key === '参考案例') s.folds.add('选题与判断');
      }
    }
    if (filled) s.dirty = true;
    window.studio.toast(filled ? `已填入 ${filled} 项，请核对实际发布内容` : '暂无可带入的空白项，已保留填写内容');
  }

  function paintList(s) {
    const query = s.query.trim().toLowerCase().split(/\s+/);
    const list = s.root.querySelector('.j-list');
    const rows = s.rows.filter(row => {
      const text = Object.values(row).join(' ').toLowerCase();
      return query.every(q => text.includes(q));
    });
    s.root.querySelector('.j-count').textContent = rows.length;
    list.innerHTML = rows.map(row => `<button type="button" class="j-item" data-row="${esc(rowKey(s, row))}"
      aria-pressed="${rowKey(s, row) === s.active}">
      <span class="j-meta"><span>${esc(s.review ? [row.版本, slot(row.统计时点)].filter(Boolean).join(' · ') : row.品类 || '亲身体验')}</span>
        <time>${esc(stamp(row))}</time></span>
      <strong>${esc(title(row))}</strong><span class="j-teaser">${esc(teaser(row))}</span></button>`).join('') ||
      `<div class="j-empty">${icon(s.review ? 'chart' : 'journal', 30)}
        <strong>${s.rows.length ? '没有匹配的记录' : '还没有' + s.label}</strong>
        ${s.rows.length ? button('clear', '清除搜索') : note('保存后，可以在这里回看。')}</div>`;
  }

  function status(s) {
    const $ = sel => s.root.querySelector(sel);
    $('[data-j="new"]').innerHTML = icon(s.dirty ? 'pen' : 'plus', 15) + (s.dirty ? '继续写' : '新建');
    if (s.active) return;
    const line = $('.j-status');
    line.textContent = s.saving ? '正在保存…' : s.error || (s.confirmReset ? '再点一次将清空本次填写' :
      s.dirty ? '尚未保存 · 切换页面会保留输入' : '带 * 项必填 · 保存到本机');
    line.classList.toggle('j-warning', Boolean(s.error || s.confirmReset));
    $('.j-reset').textContent = s.confirmReset ? '确认清空' : '清空';
    $('.j-reset').disabled = !s.dirty || s.saving;
  }

  function paint(s) {
    const r = s.rows.find(row => rowKey(s, row) === s.active);
    if (!r) s.active = '';
    paintList(s);
    const pane = s.root.querySelector('.j-pane');
    pane.innerHTML = r ? detail(s, r) : composer(s);
    if (!r) pane.querySelector('.j-scroll').scrollTop = s.scroll;
    s.root.querySelectorAll('button,input,textarea,select').forEach(node => { node.disabled = s.saving; });
    status(s);
    if (r) s.root.querySelector('.j-item[aria-pressed="true"]')?.scrollIntoView({block: 'nearest'});
  }

  async function save(s, form) {
    if (s.saving) return;
    const fail = (name, error) => {
      s.error = error;
      status(s);
      const input = form.elements.namedItem(name);
      if (input) {
        const parent = input.closest('details');
        if (parent) parent.open = true;
        input.focus();
        input.scrollIntoView({block: 'center'});
      }
    };
    const payload = {};
    for (const input of form.querySelectorAll('[name]')) {
      const k = input.name, value = input.value.trim();
      if (!value && input.required) return fail(k, '请填写' + k);
      if (!value) continue;
      if (counts.includes(k)) {
        if (!/^\d{1,15}$/.test(value)) return fail(k, k + '请填非负整数，未知留空');
        payload[k] = Number(value);
      } else payload[k] = value;
    }
    if (s.review) {
      if (!counts.some(k => metric(payload[k])) && !payload.观众反馈 && !payload.成片要点)
        return fail('曝光', '请补充一项数据、观众反馈或成片要点');
      if (metric(payload.原表外溢) && (metric(payload.外溢进店量) || metric(payload.外溢进店人数)))
        return fail('原表外溢', '原表外溢与分单位的外溢数据不能混填');
    } else {
      payload.一句话体验 ||= payload.本人原话;
    }

    s.saving = true;
    paint(s);
    try {
      const row = await window.studio.request(s.mode, payload);
      const exists = s.rows.some(r => rowKey(s, r) === rowKey(s, row));
      if (!exists) s.rows.unshift(row);
      newForm(s);
      s.active = rowKey(s, row);
      s.query = '';
      s.root.querySelector('.j-query').value = '';
      window.studio.toast(exists ? '记录已存在，已打开原记录' : s.label + '已保存到本机');
    } catch (err) {
      s.error = err.message || String(err);
    } finally {
      s.saving = false;
      paint(s);
    }
  }

  function setup(mode) {
    const review = mode === 'review';
    const root = document.createElement('div');
    const s = {mode, review, root, id: review ? '复盘编号' : '体验编号', label: review ? '发布复盘' : '体验日记',
      rows: [], active: null, query: '', saving: false};
    newForm(s);
    root.className = 'studio-journal';
    root.innerHTML = `<aside class="j-side"><div class="j-sidehead">
      <div class="j-header"><h2>${s.label}<span class="j-count"></span></h2>${button('new', '新建', 'plus')}</div>
      <label class="j-search">${icon('search')}<input class="j-query" type="search" placeholder="${review ? '搜索作品、产品或反馈' : '搜索产品、品类或感受'}" aria-label="搜索${s.label}"></label>
      </div><div class="j-list"></div></aside><div class="j-pane"></div>`;
    root.addEventListener('input', event => {
      const input = event.target;
      if (input.matches('.j-query')) {
        s.query = input.value;
        paintList(s);
        root.querySelector('.j-list').scrollTop = 0;
      } else if (input.name) {
        s.form[input.name] = input.value;
        s.dirty = true;
        s.error = '';
        s.confirmReset = false;
        status(s);
      }
    });
    root.addEventListener('toggle', ({target}) => {
      const key = target.dataset.fold;
      if (key) target.open ? s.folds.add(key) : s.folds.delete(key);
    }, true);
    root.addEventListener('scroll', event => {
      if (event.target.matches('.j-entry .j-scroll')) s.scroll = event.target.scrollTop;
    }, true);
    root.addEventListener('submit', event => {
      event.preventDefault();
      save(s, event.target);
    });
    root.addEventListener('click', event => {
      const b = event.target.closest('button');
      if (!b || s.saving || b.type === 'submit') return;
      const r = s.rows.find(row => rowKey(s, row) === s.active);
      const app = window.studio;
      if (b.dataset.row) {
        s.active = b.dataset.row;
        s.confirmReset = false;
      } else switch (b.dataset.j) {
        case 'new': s.active = ''; break;
        case 'clear':
          s.query = '';
          root.querySelector('.j-query').value = '';
          paintList(s);
          return;
        case 'reset':
          if (!s.confirmReset) {s.error = ''; s.confirmReset = true; status(s); return;}
          newForm(s);
          break;
        case 'draft': fillDraft(s); break;
        case 'use': return app.useExperience(r);
        case 'skill': return app.skill(review ? 'xhs-post-review' : 'xhs-daily', JSON.stringify(r, null, 2));
        case 'copy': return app.copy(Object.entries(r).filter(([key]) => key !== s.id)
          .map(([key, value]) => key + '｜' + value).join('\n'));
        default: return;
      }
      paint(s);
      if (b.dataset.j === 'new' && !s.dirty) root.querySelector('form input')?.focus();
    });
    return s;
  }

  window.journalDirty = () => [...states.values()].some(s => s.dirty || s.saving);
  window.resetJournal = () => states.clear();
  window.showJournal = (mode, code = '') => {
    if (!states.has(mode)) states.set(mode, setup(mode));
    const s = states.get(mode);
    s.rows = window.studio.data[s.review ? 'reviews' : 'experiences'];
    if (!s.saving) {
      if (code === 'new' || code === 'draft') {
        s.active = '';
        if (s.review && code === 'draft') fillDraft(s);
      } else if (code && s.rows.some(row => row[s.id] === code)) {
        s.active = code;
        s.query = '';
        s.root.querySelector('.j-query').value = '';
      } else if (s.active === null) s.active = rowKey(s, s.rows[0]);
      if (!s.active && !s.dirty && !s.review) s.form.记录日期 = today();
    }
    document.getElementById('view').replaceChildren(s.root);
    paint(s);
  };
})();
