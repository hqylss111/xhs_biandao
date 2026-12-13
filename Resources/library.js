(() => {
  'use strict';

  // Preserve the reader's place across visits to the script editor.
  const preferences = { cases: {}, rules: {}, metrics: {} };
  const text = value => Array.isArray(value) ? value.join('、') : String(value ?? '');
  const tags = value => text(value).split('、').map(v => v.trim()).filter(Boolean);
  const unique = list => [...new Set(list.filter(Boolean))];
  const esc = value => window.studio.esc(text(value));
  const icon = name => window.studio.icon(name, 15);
  const num = value => Number.isFinite(value) ? value.toLocaleString('zh-CN', { maximumFractionDigits: 4 }) : '—';
  const originalValue = (r, field) => esc(r[field + '原文'] || num(r[field]));
  const ratio = n => Number.isFinite(n) ? num(n) + '×' : '—';
  const pill = value => value ? '<span class="lib-pill">' + esc(value) + '</span>' : '';
  const join = items => items.map(text).filter(Boolean).map(esc).join('　·　');
  const source = url => /^https:\/\/www\.xiaohongshu\.com\/explore\/[a-fA-F0-9]{24}$/.test(url)
    ? `<a class="lib-link" href="${esc(url)}" rel="noopener noreferrer" target="_blank">${icon('link')} 原帖</a>` : '';
  const title = c => {
    const value = text(c.选题).trim();
    return (c.编号 && value.startsWith(c.编号) ? value.slice(c.编号.length).trim() : value) || '未命名案例';
  };
  const norm = value => text(value).normalize('NFKC').toLowerCase();
  const words = query => norm(query).trim().split(/\s+/);
  const fields = (record, keys) => {
    const rows = keys.split(' ').filter(key => record[key]).map(key =>
      `<div><dt>${esc(key)}</dt><dd>${esc(record[key])}</dd></div>`).join('');
    return rows ? '<dl class="lib-list">' + rows + '</dl>' : '';
  };
  function search(state, hint) {
    return `<label class="lib-query">${icon('search')}<input class="field" type="search" aria-label="${hint}"
      placeholder="${hint}" value="${esc(state.q)}" data-key="q"></label>`;
  }
  function select(state, key, label, options) {
    return `<select class="field" data-key="${key}" aria-label="${label}"><option value="">${label}</option>${
      options.map(o => {
        const [value, name] = Array.isArray(o) ? o : [o, o];
        return `<option value="${esc(value)}"${state[key] === value ? ' selected' : ''}>${esc(name)}</option>`;
      }).join('')}</select>`;
  }
  function empty(hasData) {
    return `<div class="lib-empty">${hasData
      ? '没有匹配结果<br><button class="lib-link" data-act="clear">清除筛选</button>'
      : '还没有记录'}</div>`;
  }

  // One note can supply two independently ranked units. Historical totals have an unknown unit.
  function units(row) {
    if (row.旧表) return [['原表', '原表外溢', '旧表 · 未分']];
    const found = [['量', '外溢进店量'], ['人数', '外溢进店人数']].filter(([, key]) =>
      row[key] != null || row[key + '原文'] || text(row.外溢原标签).includes(key));
    return found.length ? found.map(([k, v]) => [k, v, v]) : [['', '', '未显示']];
  }
  function measurements(rows, state) {
    const batches = [...new Map(rows.filter(r => r.批 != null).map(r =>
      [text(r.批), joinPlain(['第 ' + r.批 + ' 批', r.博主昵称])])).entries()];
    function joinPlain(parts) { return parts.filter(Boolean).join(' · '); }
    const records = rows.map(r => ({r, query: norm(Object.values(r).join(' ')), units: units(r)}));
    const groups = unique(rows.map(r => r.研究分组));
    const choices = [...new Map(records.flatMap(item => item.units.map(([key,, name]) =>
      [key || 'unknown', key === '原表' ? '旧表（未分单位）' : name]))).entries()];
    const count = rows.filter(r => r.案例编号 && state.byCase.has(r.案例编号)).length;
    return {
      records,
      frame: `<section class="lib-market">
        <div class="lib-between"><div class="lib-heading"><h2>商业数据</h2>
        <span>${rows.length} 条记录　${count} 条已关联案例　${rows.length - count} 条待配对</span></div>
        <div class="lineup"><button class="quiet" data-act="import">用技能分析</button><button class="btn" data-act="xlsx">${icon('plus')} 导入蒲公英表格</button></div></div>
        <details class="lib-guide"><summary>如何看外溢、排名和相对倍数</summary>
          <p>外溢进店量和进店人数分别统计。旧表没有区分这两种单位，只在原表内比较。排名限同一博主、同一批次、同一单位的有效跨域记录，允许并列。</p>
          <p>同批次内，取其他阅读量在本条 80% 至 120% 之间的笔记作对照。双方阅读须为正，外溢高于阅读的记录不进入对照。对照不足 5 条或中位数为零时不算倍数。横线代表缺失，0 代表读到零。</p>
          <p>相对倍数是本条外溢与对照中位数的比值。达到 2 倍且排名在前四分之一时优先复看，低于 0.5 倍时可观察反例。价格、推广和发布时间也可能影响表现。外溢无法证明成交或单句效果。</p>
        </details>
        <div class="lib-tools">${search(state, '搜标题、案例、博主或标记')}
          ${select(state, 'group', '全部分组', groups)}
          ${select(state, 'batch', '全部批次', batches)}
          ${select(state, 'unit', '全部口径', choices)}
          ${select(state, 'sort', '原表顺序', ['倍数从高到低', '阅读从高到低'])}
        </div>
        <div class="lib-between lib-meta"><span data-count aria-live="polite"></span>
          <button class="lib-link" data-act="clear">清除筛选</button></div>
        <div class="lib-grid" tabindex="0" aria-label="商业数据">
          <table><thead><tr>${['笔记标题 / 博主','案例','研究分组','阅读','外溢口径','外溢值','本批排名','对照数','对照中位数','相对倍数'].map(s =>
            '<th scope="col">' + s + '</th>').join('')}</tr></thead><tbody></tbody></table>
        </div></section>`
    };
  }
  function renderTable(root, state, records) {
    const keys = words(state.q);
    const result = [];
    let total = 0;
    for (const {r, query, units} of records) {
      if (state.group && r.研究分组 !== state.group || state.batch && text(r.批) !== state.batch ||
          !keys.every(key => query.includes(key))) continue;
      const matching = units.filter(([key]) => !state.unit || (key || 'unknown') === state.unit);
      if (matching.length) total++;
      matching.forEach(([key, column, label]) => result.push({r, key, column, label, mult: r[key + '相对倍数']}));
    }
    if (state.sort) {
      const value = item => (state.sort.startsWith('倍数') ? item.mult : item.r.阅读) ?? -1;
      result.sort((a,b) => value(b) - value(a));
    }
    root.querySelector('[data-count]').textContent = `显示 ${total} 条记录 · ${result.length} 行口径数据　点击标题查看互动与核验信息`;
    root.querySelector('tbody').innerHTML = result.map(({r, key, column, label, mult}) => {
      const code = r.案例编号;
      const link = state.byCase.has(code) ?
        `<button class="lib-link" data-case="${esc(code)}">${esc(code)} ${icon('arrow')}</button>` : esc(code || '待配对');
      const rank = r[key + '排名'];
      const author = join([r.博主昵称, r.发布时间, r.批 && '第 ' + r.批 + ' 批']);
      return `<tr><td><button class="lib-note" data-act="expand" aria-expanded="false">
          ${icon('chevron')}<span>${esc(r.笔记标题 || '未读取标题')}<small>${author}</small></span></button></td>
        <td>${link}</td><td>${pill(r.研究分组)}</td><td>${originalValue(r, '阅读')}</td>
        <td>${esc(label)}</td><td>${column ? originalValue(r, column) : '—'}</td>
        <td>${rank ? num(rank) + ' / ' + num(r[key + '样本数']) : '—'}</td>
        <td>${num(r[key + '对照数'])}</td><td>${num(r[key + '对照中位数'])}</td>
        <td class="${mult >= 2 ? 'lib-high' : ''}">${ratio(mult)}</td></tr>
        <tr class="lib-extra" hidden><td colspan="10">
          <div class="lib-between"><b>${esc(r.笔记标题)}</b>${source(r.原帖)}</div>
          <div>点赞 ${originalValue(r, '点赞')}　收藏 ${originalValue(r, '收藏')}　跨域 ${esc(r.是否跨域 || '未知')}　推广 ${esc(r.推广标记 || '未知')}　${join([r.产品标签, r[key + '分组']])}</div>
          <div>${join([r.采集时间, r.匹配方式, r.质量标记])}</div>
        </td></tr>`;
    }).join('') || '<tr><td colspan="10">' + empty(records.length) + '</td></tr>';
    root.querySelector('.lib-grid').scrollTop = 0;
  }

  function timeline(value) {
    if (!value) return '';
    const lines = text(value).replace(/。(?=\s*\d+:\d{2})/g,'。\n').split(/\n+/).filter(Boolean);
    return '<ol class="lib-timeline">' + lines.map(line => {
      const match = line.trim().match(/^(\d+:\d{2}(?:\s*[-–—~至～]\s*\d+:\d{2})?)\s*(.*)$/);
      return `<li><span>${match ? esc(match[1]) : ''}</span><p>${esc(match ? match[2] : line)}</p></li>`;
    }).join('') + '</ol>';
  }
  function references(value, map, type) {
    const list = unique(text(value).match(/[a-z][a-z0-9_-]*\d/ig) || []).filter(key => map.has(key));
    return !list.length ? '' : `<div class="lib-refs">${list.map(key =>
      `<button data-${type}="${esc(key)}"><b>${esc(key)}</b><span>${esc(type === 'case' ? title(map.get(key)) : map.get(key).方法)}</span>${icon('arrow')}</button>`).join('')}</div>`;
  }
  const hero = (label, value) => !value ? '' :
    `<div class="lib-hero"><strong>${label}</strong><p>${esc(value)}</p></div>`;
  function ruleBody(r, state) {
    return `<div class="lib-row"><b>${esc(r.规律编号)}</b> ${pill(r.证据状态)}</div>
      <h1>${esc(r.方法)}</h1>${hero('适用条件', r.适用条件)}
      ${['支持案例','反例与限制','验证方法'].map(key => r[key] ?
        `<h3>${key}</h3><p>${esc(r[key])}</p>${references(r[key], state.byCase, 'case')}` : '').join('')}`;
  }
  function caseBody(c, state) {
    const code = c.编号, d = state.byDecision.get(code), linked = state.byMetric.get(code) || [];
    const tabs = ['开头拆解', '全片结构', ...(d ? ['购买决策'] : []), '换品试拍', ...(linked.length ? ['商业表现'] : [])];
    const active = tabs.includes(state.tab) ? state.tab : d ? '购买决策' : tabs[0];
    let body = '';
    if (active === '开头拆解') {
      body = hero('听完首句会问什么', c.听完首句会问什么 || c.观众在等什么) +
        fields(c, '首句定位 首屏与场景 主要观看动机 次要观看动机 为什么现在分享 标题透露了什么 开头还没说什么 和我有什么关系 观众能得到什么 第一次回应');
    } else if (active === '全片结构') {
      body = hero('观众在等什么', c.观众在等什么) +
        fields(c, '全片人群与困扰 从好奇到在意 为什么放在这里 关键段定位 下一步追问 后文依据 表达摘录 收尾定位 逻辑删改试验 声音回听点 画面核对点 证据边界');
    } else if (active === '购买决策') {
      body = hero('核心质疑', d.核心质疑) + fields(d, '证明动作 决策转折') + timeline(d.分段解读) +
        fields(d, '需求场景 想解决的问题 原有办法 旧办法的不足 购买阻碍 购买理由 差异化 信任依据 生活变化 替代解释 下次验证 证据边界');
    } else if (active === '换品试拍') {
      body = (d?.示例开头 ? hero('示例开头 · 待试读', d.示例开头) +
        `<button class="lib-link" data-act="copy">${icon('copy')} 复制示例开头</button>` : '') +
        fields(c, '换品成立条件 复用要准备什么 适用条件 可迁移方向 换品练习 试录建议') +
        (d ? fields(d, '换品创作 不能照搬 下次验证 证据边界') : '');
    } else {
      body = linked.map(r => `<h3>${esc(r.笔记标题)}</h3>
        <p>${join([r.博主昵称, r.发布时间, r.研究分组])}</p>
        <div class="lib-stats">${['阅读','点赞','收藏'].map(k => `<span>${k}<b>${originalValue(r,k)}</b></span>`).join('')}</div>
        ${units(r).map(([k,col,name]) => `<div class="lib-stats">
          <span>${esc(name)}<b>${col ? originalValue(r,col) : '—'}</b></span>
          <span>本批排名<b>${num(r[k+'排名'])} / ${num(r[k+'样本数'])}</b></span>
          <span>对照笔记<b>${num(r[k+'对照数'])}</b></span>
          <span>对照中位数<b>${num(r[k+'对照中位数'])}</b></span>
          <span>相对倍数<b>${ratio(r[k+'相对倍数'])}</b></span></div>`).join('')}
        ${fields(r, '采集时间 匹配方式 推广标记 质量标记')}`).join('') +
        `<button class="lib-link" data-act="metrics">到商业数据核对 ${icon('arrow')}</button>`;
    }
    return `<div class="lib-between"><div class="lib-row"><b>${esc(code)}</b>${pill(c.想学的写法)}
      ${d ? pill('深度拆解') : ''}</div><div class="lib-row">
      ${source(c.原帖)}<button class="btn" data-act="learn">跟着拆这条</button>
      <button class="btn primary" data-act="attach">${icon('plus')} 引用到脚本</button></div></div>
      <h1>${esc(title(c))}</h1>
      <div class="lib-meta">${join([c.博主, c.产品标签, c.点赞记录 != null && '点赞 ' + num(c.点赞记录),c.资料层级].filter(Boolean))}</div>
      <div class="lib-tabs" role="group" aria-label="拆解视角">${tabs.map(tab =>
        `<button data-tab="${tab}" aria-pressed="${active === tab}">${tab}</button>`).join('')}</div>
      ${body}
      ${d?.关联规律 ? '<h3>关联规律</h3>' + references(d.关联规律, state.byRule, 'rule') : ''}
      ${c.分段全文 ? `<details class="lib-transcript"><summary>查看分段全文</summary><p>${esc(c.分段全文)}</p></details>` : ''}`;
  }

  window.showLibrary = (mode, code = '') => {
    const studio = window.studio;
    const {cases = [], decisions = [], rules = [], metrics = []} = studio.data;
    const root = document.createElement('div');
    root.className = 'lib';
    document.getElementById('view').replaceChildren(root);
    const isCase = mode === 'cases', isTable = mode === 'metrics';
    if (code) preferences[mode] = isTable ? {q: code} : {selected: code};
    const prefs = preferences[mode];
    const byCase = new Map(cases.map(c => [c.编号, c]));
    const byDecision = new Map(decisions.map(d => [d.案例编号, d]));
    const byRule = new Map(rules.map(r => [r.规律编号, r]));
    const byMetric = new Map();
    for (const row of metrics) {
      if (!row.案例编号) continue;
      if (!byMetric.has(row.案例编号)) byMetric.set(row.案例编号, []);
      byMetric.get(row.案例编号).push(row);
    }
    const state = {...prefs, byCase, byDecision, byRule, byMetric};
    const update = (key, value) => { state[key] = prefs[key] = value; };
    let refresh;
    if (isTable) {
      const {frame, records} = measurements(metrics, state);
      root.innerHTML = frame;
      refresh = () => renderTable(root, state, records);
    } else {
      const items = [...(isCase ? byCase : byRule)].map(([id, row]) => {
        const deep = isCase && byDecision.has(id);
        const query = norm([id, ...Object.values(row), ...Object.values(byDecision.get(id) || {}),
          ...(byMetric.get(id) || []).map(r => r.笔记标题)].join(' '));
        return {id, row, deep, query};
      });
      if (isCase) items.sort((a,b) => Number(b.deep) - Number(a.deep));
      const filter = (name, key) => select(state, key, '全部' + name, unique(cases.flatMap(c => tags(c[key]))));
      root.innerHTML = `<aside class="lib-side">
        <div class="lib-between"><h2>${isCase ? '案例库' : '创作规律'}</h2><div class="lib-row">
          <button data-act="clear" class="lib-link" hidden>重置</button>
          <span class="lib-meta" aria-live="polite" data-count></span></div></div>
        ${search(state, isCase ? '搜编号、选题或全文' : '搜方法或案例编号')}
        ${isCase ? `<div class="lib-filters">
          ${select(state,'kind','全部案例',[['deep','深度拆解'],['metric','有商业数据']])}
          ${filter('品类','产品标签')}${filter('写法','想学的写法')}${filter('博主','博主')}</div>` : ''}
        <div class="lib-catalog"></div></aside>
        <div class="lib-reader"><article></article></div>`;
      const catalog = root.querySelector('.lib-catalog');
      const reader = root.querySelector('.lib-reader');
      refresh = () => {
        const keys = words(state.q);
        const matches = items.filter(({id, query, row, deep}) => keys.every(key => query.includes(key)) &&
          (!state.kind || (state.kind === 'deep' ? deep : byMetric.has(id))) &&
          ['产品标签','想学的写法','博主'].every(key => !state[key] || tags(row[key]).includes(state[key])));
        root.querySelector('[data-count]').textContent = matches.length + ' / ' + items.length;
        root.querySelector('[data-act=clear]').hidden = matches.length === items.length;
        if (!matches.some(x => x.id === state.selected)) update('selected', matches[0]?.id);
        catalog.innerHTML = matches.map(({id, row, deep}) =>
          `<button class="lib-entry" data-item="${esc(id)}" aria-current="${state.selected === id}">
          <span><b>${esc(id)}</b> ${isCase ? esc(tags(row.产品标签)[0]) : esc(row.证据状态)}${deep ? pill('深拆') : ''}</span>
          <strong>${esc(isCase ? title(row) : row.方法)}</strong></button>`).join('') || empty(items.length);
        const selected = catalog.querySelector('[aria-current=true]');
        if (selected) selected.scrollIntoView({block:'nearest'});
        reader.querySelector('article').innerHTML = !selected ? '' : isCase
          ? caseBody(byCase.get(state.selected), state) : ruleBody(byRule.get(state.selected), state);
        reader.scrollTop = 0;
      };
    }
    root.addEventListener('input', e => {
      if (!e.target.dataset.key) return;
      update(e.target.dataset.key, e.target.value);
      if (!isTable) root.querySelector('.lib-catalog').scrollTop = 0;
      refresh();
    });
    root.addEventListener('click', e => {
      const button = e.target.closest('button');
      if (!button) return;
      const data = button.dataset;
      if (data.case) return studio.go('cases', data.case);
      if (data.rule) return studio.go('rules', data.rule);
      if (data.item || data.tab) {
        if (data.item) update('selected', data.item);
        update('tab', data.tab);
        refresh();
        root.querySelector(data.tab ? '[aria-pressed=true]' : '[aria-current=true]')?.focus({preventScroll:true});
        return;
      }
      switch (data.act) {
        case 'learn': return studio.skill('xhs-creator-learning', '参考案例编号 ' + state.selected);
        case 'xlsx': return studio.request('xlsx');
        case 'import': return studio.skill('xhs-pgy-import');
        case 'attach': return studio.attach(state.selected);
        case 'metrics': return studio.go('metrics', state.selected);
        case 'copy': return studio.copy(byDecision.get(state.selected).示例开头);
        case 'clear':
          preferences[mode] = {};
          window.showLibrary(mode);
          return;
        case 'expand': {
          const extra = button.closest('tr').nextElementSibling;
          extra.hidden = !extra.hidden;
          button.setAttribute('aria-expanded', String(!extra.hidden));
        }
      }
    });
    refresh();
  };
})();
