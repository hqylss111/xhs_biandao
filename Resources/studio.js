(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const esc = val => String(val ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const symbols = {
    pen:'M4 16l-1 5 5-1L21 7l-4-4L4 16zM14 6l4 4M13 21h8',
    search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
    plus:'M12 5v14M5 12h14', check:'M4 12l5 5 11-11',close:'M6 6l12 12M6 18L18 6',
    chart:'M3 3v18h18M8 16v-5m5 5V6m5 10V9',
    book:'M12 6Q6 3 2 5v14q4-2 10 1 6-3 10-1V5q-4-2-10 1v14',
    journal:'M5 3h13q2 0 2 2v14q0 2-2 2H5V3M3 7h4m-4 5h4m-4 5h4m3-9h6m-6 4h4',
    calendar:'M3 5h18v16H3zM7 3v4m10-4v4M3 10h18m-7 5 2 2 3-4',
    copy:'M9 9h12v12H9zM4 15H3V3h12v2',
    arrow:'M3 12h17m-7-7 7 7-7 7',chevron:'M9 5l7 7-7 7',
    link:'M11 4H4v16h16v-7M14 3h7v7m0-7L10 14',
    filter:'M3 6h18M6 12h12M9 18h6',spark:'M10 4q1 9 8 9-7 1-8 9-1-8-8-9 7-1 8-9zM19 2v6m-3-3h6',
    idea:'M9 18v-2a7 7 0 1 1 6 0v2H9zm1 3h4',
    settings:'M3 6h6m4 0h8M3 12h10m4 0h4M3 18h4m4 0h10M9 4h4v4H9zm4 6h4v4h-4zm-6 6h4v4H7z',
    save:'M4 3h12l4 4v14H4V3m4 0v6h7V3M8 21v-7h8v7',
    tray:'M12 3v12m-5-5 5 5 5-5M3 14v6h18v-6',
    globe:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M3 12h18M12 3q-8 9 0 18 8-9 0-18',
  };
  const icon = (name, size=18) => `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7" fill="none"><path d="${symbols[name] || symbols.book}"/></svg>`;
  const tabs = [['edit','写脚本','pen'],['cases','案例拆解','book'],['rules','创作规律','idea'],['metrics','商业数据','chart'],['experience','体验日记','journal'],['review','发布复盘','calendar'],['skills','技能箱','spark']];
  const keys = ['项目编号','选题与产品','封面','笔记标题','口播草稿','怎么拍','BF 必讲内容','真实体验和待核对的体验','参考案例','创作目标'];
  const expKey = keys[7], goal = '外溢进店';
  let draft = {}, original = '', mode = 'edit', saving = false, timer, scroll = 0, query = '';
  const modal = $('modal');
  async function request(action,payload={}) {
    const value=await window.webkit.messageHandlers.studio.postMessage({action,payload});
    if(['draft','experience','review'].includes(action)) window.baseSync?.update();
    return value;
  }
  function toast(message) {
    const el=$('toast'); el.textContent=String(message); el.classList.add('on');
    clearTimeout(timer); timer=setTimeout(()=>el.classList.remove('on'),3100);
  }
  const copy = async text => { await request('copy',{text}); toast('已复制到剪贴板'); };
  function dialog(title, html, buttons=[]) {
    if (modal.open) modal.close();
    modal.innerHTML=`<div class="lineup spread"><h2>${esc(title)}</h2><button id="closeDlg" aria-label="关闭">${icon('close',22)}</button></div>${html}<div class="lineup end"></div>`;
    $('closeDlg').onclick=()=>modal.close();
    for(const [label,fn,primary] of buttons) {
      const b=document.createElement('button'); b.className='btn'+(primary?' primary':''); b.textContent=label;
      b.onclick=()=>{ modal.close(); fn?.(); }; modal.lastElementChild.append(b);
    }
    modal.showModal();
  }
  function settings() {
    const d=app.data;
    dialog('本机知识库',`<p>${esc(d.root)}</p><p class="subtle">${d.cases.length} 个案例　${d.decisions.length} 篇深拆　${d.rules.length} 条规律　${d.metrics.length} 条商业记录</p>
    <p class="subtle">${d.drafts.length} 份脚本版本　${d.experiences.length} 条体验　${d.reviews.length} 条复盘　${d.skills.length} 个本机技能</p>
    ${d.warnings.map(w=>`<p class="tag clay">${esc(w)}</p>`).join('')}
    <p>新记录先存本机，点击右上角飞书按钮后可确认同步。更换知识库时，选择包含「outputs」或「交付」的上级文件夹。</p>
    <div class="lineup"><button class="quiet" id="choose">更换知识库…</button><button class="quiet" id="openRoot">在访达中打开</button></div>`,
    [['导入蒲公英 Excel',()=>request('xlsx')],['刷新资料  ⌘R',()=>app.refresh(),true]]);
    $('openRoot').onclick=()=>request('folder');
    $('choose').onclick=()=>{
      modal.close();
      if(window.baseSync?.busy)return toast('同步期间请稍候');
      if(app.dirty()) return toast('请先保存正在编辑的脚本、技能指令或日记，再切换知识库');
      request('choose');
    };
  }
  const payload = () => Object.fromEntries(keys.map(k=>[k, draft[k] || '']));
  const changed = () => JSON.stringify(payload())!==original;
  const references = () => (draft.参考案例||'').split(/[,，、\s]+/).filter(Boolean);
  function openDraft(item={}) {
    draft=Object.fromEntries(keys.map(k=>[k,item[k]||'']));
    draft.版本=item.版本||0; draft.保存时间=item.保存时间||'';
    draft.创作目标 ||= goal;
    for(const [k,re] of [['封面',/封面大字\s*([^\n]+)/],['笔记标题',/笔记标题\s*([^\n]+)/]]) {
      if(!draft[k]) draft[k]=(item.笔记配文 || '').match(re)?.[1]?.trim()||'';
    }
    original=JSON.stringify(payload()); scroll=0;
  }
  function switchDraft(item) {
    if(saving) return toast('正在保存，请稍候');
    const proceed=()=>{ openDraft(item); go('edit'); if(!item) $('scriptName')?.focus(); };
    if(!changed()) return proceed();
    dialog('保存当前脚本？','<p>切换后未保存的改动会丢失。保存会追加一个新版本。</p>',
      [['取消'],['放弃改动',proceed],['保存并切换',async()=>{if(await save()) proceed();},true]]);
  }
  async function save() {
    if(!app.data||saving) return false;
    if(!draft.选题与产品.trim()) { go('edit'); $('scriptName').focus(); toast('先写下产品或选题');return false; }
    if(!changed() && draft.版本) { toast('当前版本没有新改动'); return true; }
    const before=JSON.stringify(payload()); saving=true; update();
    try {
      const record=await request('draft',payload());
      app.data.drafts.unshift(record);
      if(JSON.stringify(payload())===before) {
        let y=$('paperText')?.scrollTop || scroll;
        openDraft(record);scroll=y;
      } else {
        draft.项目编号=record.项目编号;draft.版本=record.版本;draft.保存时间=record.保存时间;
        original=JSON.stringify({...JSON.parse(before),项目编号:record.项目编号});
      }
      if(mode==='edit') editor();
      toast('已保存在本机 · V'+record.版本+(changed()?'，仍有新修改':''));
      return !changed();
    } catch(e){toast(e.message);return false;}
    finally {saving=false;update();}
  }
  function go(target,code='',extra='') {
    if(!app.data) return;
    if(modal.open) modal.close();
    if($('paperText')) scroll=$('paperText').scrollTop;
    mode=target;
    document.querySelectorAll('#tabs button').forEach(btn=>{
      btn.classList.toggle('current',btn.dataset.mode===mode);
      if(btn.dataset.mode===mode) btn.setAttribute('aria-current','page'); else btn.removeAttribute('aria-current');
    });
    if(mode==='edit') editor();
    else if(mode==='skills') window.showSkills(code,extra);
    else if(['experience','review'].includes(mode)) window.showJournal(mode,code);
    else window.showLibrary(mode,code);
  }
  function useExperience(record) {
    const text=[record.产品+' · '+(record.记录日期||''),'本人原话　'+record.本人原话,
        record.待核对?'待核对　'+record.待核对:''].filter(Boolean).join('\n');
    if(!draft[expKey].includes(text)) draft[expKey]=[draft[expKey],text].filter(Boolean).join('\n\n');
    draft.选题与产品 ||= record.产品;
    go('edit'); toast('已带入本人素材，正文保留原样');
  }
  function attach(code) {
    const set=new Set(references()); set.add(code); draft.参考案例=[...set].join(',');
    go('edit'); toast('已加入参考案例 · '+code);
    $('refList')?.scrollIntoView({block:'nearest'});
  }
  function renderProjects() {
    const unique=new Map();
    for(const item of app.data.drafts) if(!unique.has(item.项目编号))unique.set(item.项目编号,item);
    const filtered=[...unique.values()].filter(v=>[v.选题与产品,v.笔记标题,v.口播草稿].join(' ').toLowerCase().includes(query.toLowerCase()));
    $('projects').innerHTML=filtered.map((v,i)=>{
      const name=v.选题与产品.split(/[｜|]/);
      return `<button class="eItem ${v.项目编号===draft.项目编号?'is-active':''}" data-num="${i}" title="${esc(v.选题与产品)}"><b>${esc(name[0])}</b><span class="desc">${esc(name.slice(1).join(' ')||v.笔记标题||v.口播草稿||'选题阶段')}</span><small>${v.保存时间?esc(v.保存时间.slice(0,10)):'知识库原稿'}　·　V${v.版本}</small></button>`;
    }).join('') || `<p class="empty">${query?'没有匹配的脚本':'开始写第一篇脚本'}</p>`;
    $('projects').querySelectorAll('button').forEach(btn=>btn.onclick=()=>switchDraft(filtered[+btn.dataset.num]));
  }
  function grow(node) { node.style.height='auto';node.style.height=(node.scrollHeight+2)+'px'; }
  function update() {
    if(!$('eState')) return;
    $('eState').textContent=saving?'保存中…':changed()?'未保存':draft.版本?(draft.保存时间?'已保存':'原稿副本'):'新稿';
    $('save').disabled=saving;
    const count=(draft.口播草稿.match(/[\u3400-\u9fff]|[a-zA-Z]+|\d+/g)||[]).length;
    $('chars').textContent=count+' 字　约 '+Math.ceil(count/4.5)+' 秒';
  }
  function editor() {
    const versions=app.data.drafts.filter(d=>d.项目编号===draft.项目编号).sort((a,b)=>b.版本-a.版本);
    const field=(key,caption,hint)=>`<label><span>${caption}</span><input data-field="${key}" placeholder="${hint}" value="${esc(draft[key])}"></label>`;
    const matches=app.data.experiences.filter(row=>row.产品 && (draft.选题与产品.includes(row.产品)||row.产品===draft.选题与产品.split('｜')[0]));
    $('view').innerHTML=`<div class="editorGrid"><aside class="eRail">
      <div class="lineup spread"><h2>我的脚本</h2><button class="btn primary new" id="add" title="新建脚本 ⌘N" aria-label="新建脚本">${icon('plus')}</button></div>
      <label class="lineup finder">${icon('search',16)}<input id="find" type="search" placeholder="搜索脚本" value="${esc(query)}"></label>
      <div id="projects"></div><div class="under subtle">${app.data.cases.length} 条可检索案例<br>${app.data.metrics.length} 条蒲公英商业记录<br>
      <button class="quiet" data-go="cases">去找参考 ${icon('arrow',15)}</button></div></aside>
      <section class="scriptPaper"><div class="eHead"><div class="lineup">
      ${versions.length?`<select aria-label="选择历史版本" id="versions">${versions.map((d,i)=>`<option value="${i}" ${d.版本===draft.版本?'selected':''}>V${d.版本}${i===0?' · 最新':''}</option>`).join('')}</select>`:''}
      <span class="subtle" id="eState"></span></div><div class="lineup"><button id="copyNote" class="btn">${icon('copy',15)}复制笔记</button><button class="btn primary" id="save" title="保留历史版本 ⌘S">${icon('save',15)}保存新版本</button></div></div>
      <div class="eContent" id="paperText"><input aria-label="选题与产品" id="scriptName" class="eName" data-field="选题与产品" value="${esc(draft.选题与产品)}" placeholder="产品名｜这次想讲什么？">
      ${field('封面','封面大字','让人停下来的那一句')}${field('笔记标题','笔记标题','给她一个点进来的理由')}
      <div class="lineup spread bodyLabel"><span>口播正文</span><span title="按每秒 4.5 字粗估，实际以试录为准" id="chars" class="subtle"></span></div>
      <textarea class="eText" id="script" data-field="口播草稿" aria-label="口播正文" placeholder="从你今天用它的那个瞬间开始写…">${esc(draft.口播草稿)}</textarea></div>
      <div class="eFoot"><button class="quiet" id="check">${icon('check',17)}交稿前核对</button><div class="lineup"><button class="btn" data-go="review" data-code="draft">发布复盘</button><button class="btn" data-skill="xhs-po-create">${icon('spark',16)}带稿去创作</button></div></div></section>
      <aside class="eMaterials"><div class="lineup spread"><h3>本篇素材</h3><select class="field" data-field="创作目标" aria-label="创作目标">${[...new Set([goal,'曝光','互动','信任','成交','个人分享',draft.创作目标])].map(x=>`<option ${x===draft.创作目标?'selected':''}>${esc(x)}</option>`).join('')}</select></div>
      <div class="eCard eFacts">${[['怎么拍','拍摄限制','可拍什么，想拍多长'],['BF 必讲内容','品牌必讲','写下简报要求和数字出处'],[expKey,'本人体验与待核对','保留原话，没试过的留空']].map(([k,label,hint])=>`<label><h4>${label}</h4><textarea rows="2" placeholder="${hint}" data-field="${k}">${esc(draft[k])}</textarea></label>`).join('')}</div>
      <div class="lineup spread cardTitle"><h4>体验日记</h4><button class="quiet" data-go="experience">选取体验 ${icon('chevron',14)}</button></div>
      ${matches.slice(0,2).map((r,i)=>`<div class="eCard mini"><span class="subtle">${esc(r.记录日期)}</span><p>${esc(r.一句话体验)}</p><button class="quiet" data-exp="${i}">${icon('plus',14)} 带入本人原话</button></div>`).join('')}
      <div id="refList"><div class="lineup spread cardTitle"><h4>参考案例 · ${references().length}</h4><button class="quiet" data-go="cases">${icon('plus',15)} 添加参考</button></div>
      ${references().map(code=>`<div class="eCard mini"><div class="lineup spread"><button class="quiet" data-go="cases" data-code="${esc(code)}">${esc(code)} ${icon('arrow',14)}</button><button aria-label="移除参考" data-remove="${esc(code)}">${icon('close',14)}</button></div><p>${esc(app.data.decisions.find(r=>r.案例编号===code)?.核心质疑||app.data.cases.find(r=>r.编号===code)?.观众在等什么)}</p></div>`).join('')}</div>
      <div class="eShortcut"><b>${icon('spark',16)}　常用技能</b>${[['xhs-po-flow','接新商单，先定选题'],['xhs-po-create','沿用选题，写口播'],['xhs-script-feedback','对比我的改稿']].map(([id,t])=>`<button class="lineup spread" data-skill="${id}">${t} ${icon('arrow',15)}</button>`).join('')}</div>
      </aside></div>`;
    renderProjects(); update();
    $('paperText').scrollTop=scroll;
    $('find').oninput=e=>{query=e.target.value; renderProjects();};
    $('add').onclick=app.newScript;
    if($('versions')) $('versions').onchange=e=>{const i=+e.target.value; e.target.value=versions.findIndex(v=>v.版本===draft.版本);switchDraft(versions[i]);};
    $('save').onclick=save; $('check').onclick=checkDraft;
    $('copyNote').onclick=()=>copy([draft.封面&&'封面大字\n'+draft.封面,draft.笔记标题&&'笔记标题\n'+draft.笔记标题,draft.口播草稿&&'口播正文\n'+draft.口播草稿].filter(Boolean).join('\n\n'));
    const grid=document.querySelector('.editorGrid');
    grid.querySelectorAll('[data-field]').forEach(node=>{
      node.oninput=()=>{draft[node.dataset.field]=node.value; if(node.tagName==='TEXTAREA')grow(node);update();};
      if(node.tagName==='TEXTAREA')grow(node);
    });
    $('paperText').scrollTop=scroll;
    grid.addEventListener('click',e=>{
      const b=e.target.closest('button')?.dataset; if(!b)return;
      if(b.go)go(b.go,b.code||'');
      else if(b.skill)app.skill(b.skill);
      else if(b.exp!==undefined)useExperience(matches[+b.exp]);
      else if(b.remove){draft.参考案例=references().filter(x=>x!==b.remove).join(',');go('edit');}
    });
  }
  async function checkDraft() {
    const d=draft;
    if(!d.口播草稿.trim())return toast('先写一段口播，再核对');
    const result=await request('check',{稿件:d.口播草稿,目标:d.创作目标,产品:d.选题与产品.split('｜')[0]});
    const rows=[['创作目标',d.创作目标],['品牌要求',d['BF 必讲内容']||'未填写'],['数字与单位',result.数字核对['未列明或写法有别'].join('、')||'未发现数字'],['体验待比对',result.体验片段需对照原话.join('\n')||'请对照本人原话'],['待补标记',result.稿内待补标记.join('、')],['承诺或强推',result.强推或承诺待复查.join('、')],['本次重点',result.人工核对.at(-1)]];
    dialog('交稿前核对','<p class="subtle">本机只做文字筛查。请逐项核对品牌原文、实测和数字适用条件。</p>'+rows.filter(x=>x[1]).map(([k,v])=>`<div class="dialogRow"><strong>${k}</strong><span>${esc(v)}</span></div>`).join(''),[['返回修改'],['用技能精查',()=>app.skill('xhs-po-flow','只执行交稿前核查。'),true]]);
  }
  async function refresh(target,message) {
    try {
      if(saving) return toast('请等当前版本保存完再刷新');
      const data=await request('load');
      if(!app.data)openDraft(data.drafts[0]);
      else if(!changed() && draft.项目编号) {
        const saved=data.drafts.find(d=>d.项目编号===draft.项目编号 && d.版本===draft.版本);
        if(saved)openDraft(saved);
      }
      app.data=data;
      window.baseSync?.paint();
      go(target||mode);
      if(data.warnings.length) toast(data.warnings.length+' 项资料需核对，点击右上角设置查看');
      else if(message)toast(message);
    } catch(e) {
      if(!app.data) {
        $('view').innerHTML=`<div class="empty"><h2>本机资料读取失败</h2><p>${esc(e.message)}</p><br><button id="retry" class="btn">重试</button> <button id="chooseAgain" class="btn">选择知识库</button></div>`;
        $('retry').onclick=()=>refresh();$('chooseAgain').onclick=()=>request('choose');
      } else toast(e.message);
    }
  }
  const app=window.studio={request,esc,icon,copy,go,toast,dialog,attach,useExperience,save,refresh,
    get draft(){return draft;}, data:null,
    dirty:()=>saving||changed()||window.journalDirty?.()||window.skillDirty?.(),
    skill:(id,context)=>go('skills',id,context),newScript:()=>switchDraft(),tab:i=>go(tabs[i][0])};
  $('tabs').innerHTML=tabs.map(([m,label,symbol],i)=>`<button data-mode="${m}" title="${label}  ⌘${i+1}">${icon(symbol,16)}${label}</button>`).join('');
  $('tabs').querySelectorAll('button').forEach(b=>b.onclick=()=>go(b.dataset.mode));
  $('capture').innerHTML=icon('globe',16)+'蒲公英采集';
  $('capture').onclick=()=>request('collector');
  $('settings').innerHTML=icon('settings');$('settings').onclick=()=>{if(app.data)settings();};
  window.addEventListener('resize',()=>{if($('script'))grow($('script'));});
  window.addEventListener('unhandledrejection',e=>{toast(e.reason?.message||e.reason);});
  app.acceptCloud=async(force)=>{
    const data=await request('load');
    const editing=document.activeElement?.matches('input,textarea,select');
    if(!changed()&&!saving && (force || !editing)){
      const saved=data.drafts.find(d=>d.项目编号===draft.项目编号 && d.版本===draft.版本);
      if(force || saved)openDraft(saved||data.drafts[0]);
    }
    app.data=data;
    if(force || ((!editing && !modal.open) && (mode!=='edit'||!changed())))go(mode);
  };
  app.ready=refresh().then(()=>{ if(app.data) window.baseSync.start(); });
})();
