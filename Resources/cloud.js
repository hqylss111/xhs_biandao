(() => {
  'use strict';
  let busy=false, warning='', live=false;
  const btn=()=>document.getElementById('cloud');
  const total=o=>Object.values(o?.pending||{}).reduce((n,v)=>n+v,0);
  const names={cases:'案例',decisions:'深拆',rules:'规律',metrics:'商业记录',drafts:'脚本版本',experiences:'体验',reviews:'复盘'};
  function paint(){
    const status=studio.data?.cloud || {};
    const bad=warning||status.conflicts?.length;
    const msg=busy?'飞书同步中':!status.connected?'连接飞书':bad?'飞书待核对':total(status)?'待同步 '+total(status):live?'飞书已连接':'飞书副本';
    btn().innerHTML='<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.75"><path d="M6 19a5 5 0 0 1-.4-10 7 7 0 0 1 13.6 1A4.5 4.5 0 0 1 19 19z"/></svg>'+msg;
    btn().classList.toggle('pending',!!(total(status)||bad));
    btn().title=warning||'连接飞书、下载或同步本机新增';
  }
  async function update(){
    if(!studio.data.cloud?.connected)return;
    try{studio.data.cloud=await studio.request('status');}catch(e){warning=e.message;}
    paint();
  }
  function panel(){
    const {data,dialog,esc}=studio, state=data.cloud;
    if(busy){studio.toast('正在核对飞书七张表，仍可编辑脚本');return;}
    const err=warning?`<p style="color:var(--accent)">${esc(warning)}</p>`:'';
    if(!state?.connected) {
      dialog('连接飞书知识库',`<p>换电脑时，先用同一个飞书账号授权本机的 lark-cli，再粘贴原多维表格的分享链接。</p>
        <input class="field" id="baseURL" aria-label="飞书多维表格链接" placeholder="https://…feishu.cn/wiki/… 或 /base/…" style="width:100%;margin:12px 0">
        ${err}<p class="subtle">首次连接只从飞书读取七张表并创建离线副本。不会上传这台电脑上的资料。</p>`,
        [['取消'],['连接并读取',()=>run('connect',{url:document.getElementById('baseURL').value.trim()}),true]]);
      document.getElementById('baseURL').focus();return;
    }
    const describe=map=>Object.entries(map).map(([k,v])=>names[k]+' '+v).join('　');
    const n=total(state);
    const actions=[['复制换机链接',()=>studio.copy(state.url)],['从飞书刷新',()=>run('pull'),!n]];
    if(n&&!state.conflicts.length&&!warning) actions.push(['确认追加 '+n+' 条',()=>run('push',{revision:state.revision}),true]);
    dialog('飞书 · '+state.title,`<p>上次读取　${esc(state.updated.replace('T',' ').slice(0,19))}</p>
      <p class="subtle">${esc(describe(state.counts))}</p>
      <p class="subtle">${esc(state.url)}</p>
      <div class="dialogRow"><strong>本机待同步</strong><span>${n?esc(describe(state.pending)):'暂无待追加的记录'}</span></div>
      ${state.conflicts.map(x=>`<p style="color:var(--accent)">${esc(x)}</p>`).join('')}${err}
      <p>只追加已保存的脚本、体验、复盘和已入库的商业记录。同编号内容不一致时停止，不覆盖飞书。</p>
      <p class="subtle">换机前先确认没有待同步或冲突。采集名单、登录状态、附件和技能文件留在本机。新电脑可用同一链接连接。</p>`,actions);
  }
  async function run(action,payload={},quiet=false){
    if(busy)return;
    busy=true;warning='';paint();
    let success=false;
    try{
      await studio.request(action,payload);
      await studio.acceptCloud(action==='connect');
      live=true;success=true;
      if(!quiet)studio.toast(action==='push'?'已追加并回读核对飞书记录':'七张表已从飞书刷新');
    }catch(e){
      live=false;
      warning=e.message+(action==='push'?' 请先从飞书刷新再重试。':'');
      if(quiet)studio.toast('未能刷新飞书，正在使用上次的离线副本');
    }finally{
      busy=false;paint();
      if(!success&&!quiet)panel();
    }
  }
  window.baseSync={get busy(){return busy;},paint,update,panel,
    start(){
      btn().onclick=panel;paint();
      if(studio.data.cloud?.connected && !window.__testStudio) run('pull',{},true);
      else if(!studio.data.cloud?.connected&&!studio.data.drafts.length&&!studio.data.cases.length&&!window.__testStudio)panel();
    }};
})();
