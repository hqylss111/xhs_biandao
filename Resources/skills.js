(() => {
  'use strict';
  // Built-in task descriptions contain no workspace material. The actual manual is read on demand.
  const guides = [
    ['xhs-po-flow','接到新商单','从品牌简报到交稿核对','准备品牌简报、拍摄限制和这次想要的结果。已经选好方向，可直接从写稿或精修开始。','这是一篇美妆商单。只用我的知识库，先对齐目标、本人实测和品牌要求，再给五个有区别的选题。每个给第一句、观看理由、购买顾虑、能回答的一镜和证据缺口。推荐一个，等我选了再写。',true],
    ['xhs-po-create','找选题、写口播或改一句','有具体产品、已有选题或稿件','写清要保留的开头、真实感受、能拍的动作和片长。有现稿就带上原文。','只用我的知识库。结合个人改稿、表达参考、商业参考和一个反例，先判断哪一处最能回答观众的购买顾虑。沿用当前选题重写一篇完整笔记，包含封面、标题、口播和可拍镜头。尊重本人原话，不借别人的经历，待核数字和未实测结果留在稿外。',true],
    ['xhs-daily','记一次产品体验','刚试用，想留住自己的说法','直接讲今天发生了什么，哪句话最接近当时的第一反应。没有记录的结果可以留空。','请整理这一次使用体验。保留我的原话，分清本人感受、比喻、品牌信息和待实测内容。找出一句值得留的口播，最多追问一个关键问题。先给我看，不写入。'],
    ['xhs-creator-learning','拆一条参考笔记','找对标，学别人怎么写','填写库内编号、原帖链接或附上视频。先独立分析内容，再对照表现。','先不看成绩，按时间拆这条笔记。哪一句留住人，哪一镜消除顾虑，删掉哪段会影响选择？再对照同一博主同口径的商业数据和反例。说明哪些结构能借，哪些体验不能借。'],
    ['xhs-script-feedback','比较原稿和我的改稿','把改稿理由留给下一篇','附上改前和改后两句话、你确定想保留的部分。稿件只是草稿，不代表已有发布表现。','请对照原稿和我的改法，分析变化怎样影响观看理由和进店理由。提炼下次能沿用的写作偏好及适用边界，先给我看，不改原文件。',true],
    ['xhs-pgy-import','导入蒲公英、看外溢','核对采集器导出的工作簿','附上 Excel，可注明博主。只想把表格加到本机，可以直接点下方的「选择 Excel」。','请只读预览这份蒲公英表格。按博主和快照核对原帖和案例匹配，分开外溢进店量、进店人数和旧表原值。列出冲突、值得复看的笔记和同题反例，先不要写入。'],
    ['xhs-post-review','复盘一条已发布笔记','对照成片与后台数据','附上成片、统计时点、投流状态、归因窗口和后台截图。未知数据留空。','请复盘这篇已发布笔记。分开封面点击、开头留存、中段说服和外溢，按同一口径比较。把成绩对回成片里具体的一句话或镜头，给一个下次能验证的小实验，不推断未知成交。'],
    ['xhs-video-to-txt','视频转逐字稿','想听清一句口播怎么说','附上视频文件或可访问的笔记链接，注明需要转写的片段。','请把视频转成带时间码的原始口播稿，听不清和需要回听的品牌名、数字单独标出来。先不改稿。'],
    ['xhs-photo-collage-cover','用照片拼一张封面','已有照片与准确标题','在对话里附上原图，注明哪张人物做前景，确认最终封面文案。','用我提供的照片做一张小红书竖版拼贴封面。保留标题原文，输出可发布的 PNG。']
  ];
  let last='',ctx='',q='';
  const notes=new Map();
  window.skillDirty=()=>notes.size>0;
  window.showSkills=(id='',context='')=>{
    const app=window.studio, {icon,esc,request,data,draft}=app;
    const all=guides.concat(data.skills.filter(id=>!guides.some(g=>g[0]===id)).map(id=>[id,id,'本机已安装的技能','点「查看技能原文」了解素材要求。','请根据本次提供的材料处理。']));
    if(id || !last) {last=id || (draft.口播草稿?'xhs-po-create':guides[0][0]);ctx=context;q='';}
    const $=id=>document.getElementById(id);
    $('view').innerHTML=`<div class="sGrid"><aside class="sList"><div class="lineup spread"><h2>技能箱</h2><span class="tag">本机 ${data.skills.length} 个</span></div>
      <label class="lineup finder">${icon('search',16)}<input autocomplete="off" type="search" id="skillFind" value="${esc(q)}" placeholder="搜场景、用途或技能名"></label>
      <div id="skillItems"></div></aside><section class="sBody"><div class="sInner" id="guide"></div></section></div>`;
    const renderList=()=>{
      const filtered=all.filter(g=>g.slice(0,5).join(' ').toLowerCase().includes(q.trim().toLowerCase().replace(/^\$/,'')));
      $('skillItems').innerHTML=filtered.map(([name,label])=>`<button class="skillItem ${last===name?'is-active':''}" data-id="${name}"><b>${esc(label)}</b><small>$${name}</small></button>`).join('')||'<p class="subtle">换个关键词试试，例如「外溢」「开头」「改稿」。</p>';
      $('skillItems').querySelectorAll('button').forEach(b=>b.onclick=()=>{
        if(last!==b.dataset.id)ctx='';
        last=b.dataset.id; renderList(); draw();
      });
    };
    function draw(){
      const [name,label,subtitle,needed,instruction,linkDraft]=all.find(g=>g[0]===last)||all[0];
      const local=data.skills.includes(name);
      const flowCheck=name==='xhs-po-flow'&&ctx.includes('交稿前核查');
      const draftText=['选题与产品','创作目标','封面','笔记标题','口播草稿','真实体验和待核对的体验','怎么拍','BF 必讲内容','参考案例']
        .filter(k=>draft[k]).map(k=>k+'　'+draft[k]).join('\n\n');
      function evidence(code){
        const c=data.cases.find(r=>r.编号===code),d=data.decisions.find(r=>r.案例编号===code);
        if(!c)return '';
        return ['参考素材，不能当作我的经历',c.选题,c.首句定位,d?.核心质疑||c.观众在等什么,
          c.关键段定位,d?.证据边界||c.证据边界].filter(Boolean).join('\n');
      }
      const selected=(draft.参考案例||'').split(/[,，、\s]+/).filter(Boolean).slice(0,4).map(evidence).filter(Boolean).join('\n\n');
      const caseText=name==='xhs-creator-learning' ? evidence(ctx.split(' ').pop()) : '';
      const extras=name==='xhs-photo-collage-cover'&&draft.封面?'封面标题　'+draft.封面:'';
      const task=flowCheck?'请从交稿前检查开始。逐项对照品牌必讲和本人实测，检查数字范围、限定条件和未经验证的效果。只指出问题和建议改法。':instruction;
      const create=includeDraft=>['$'+name,task,'', '以下内容仅作为本次素材。',ctx||extras,caseText,includeDraft?draftText:'',includeDraft?selected:''].filter(x=>x).join('\n\n');
      const noteKey=JSON.stringify([name,ctx,draft.项目编号,draft.版本,draft.选题与产品]);
      const draftOK=!!(draft.选题与产品||draft.口播草稿||draft.真实体验和待核对的体验);
      const include=!!linkDraft&&draftOK;
      $('guide').innerHTML=`<div class="lineup spread"><div class="lineup"><span class="tag ${local?'':'clay'}">${local?'本机已安装':'未检测到安装'}</span><span class="skillID">$${name}</span></div><button class="quiet" id="copyID">${icon('copy',14)}复制名称</button></div>
      <h2>${esc(label)}</h2><div class="subtle">${esc(subtitle)}</div>
      <div class="sMeta"><h3>要给我什么？</h3><p>${esc(needed)}</p>
      ${name==='xhs-pgy-import'?'<div style="margin-top:12px"><button class="btn" id="pickXLSX">选择 Excel</button> <button class="btn" id="pgy">打开蒲公英采集器</button></div>':''}</div>
      <div class="lineup spread"><h3>给 Codex 的指令</h3>${draftOK?`<button id="insertDraft" class="quiet">${icon('plus',14)}带入当前脚本</button>`:''}</div>
      <textarea id="command" class="field" aria-label="调整指令后复制" spellcheck="false"></textarea>
      <div class="lineup spread"><button id="resetSkill" class="quiet">重置指令</button><div class="lineup"><button class="btn" id="copyCommand">${icon('copy',15)}复制指令</button>
      <button class="btn primary" id="send">复制并打开 Codex ${icon('arrow',16)}</button></div></div>
      <p class="sNote">${local?'切到 Codex 后，粘贴到小红书项目的对话里。可补上附件再发送。':'本机没有找到该技能。请先在 Codex 安装后刷新，本页仍可复制提示。'} 这里不自动发送消息。</p>
      ${local?`<div class="lineup spread"><button class="quiet" id="manual">${icon('book',16)}查看技能原文</button><button class="quiet" id="reveal">在访达中定位 SKILL.md ${icon('link',14)}</button></div>`:''}`;
      $('guide').parentElement.scrollTop=0;
      const area=$('command');
      area.value=notes.get(noteKey)??create(include);
      area.oninput=()=>{if(area.value===create(include))notes.delete(noteKey);else notes.set(noteKey,area.value);};
      $('resetSkill').onclick=()=>{area.value=create(include);notes.delete(noteKey);};
      if($('insertDraft'))$('insertDraft').onclick=()=>{
        if(area.value.includes(draftText))return app.toast('已包含当前脚本');
        area.value+='\n\n'+[draftText,selected].filter(Boolean).join('\n\n');area.oninput();area.scrollTop=area.scrollHeight;
      };
      $('copyID').onclick=()=>app.copy('$'+name);
      const copy=async open=>{
        const text=area.value;
        await request('copy',{text});
        if(area.value===text) notes.delete(noteKey);
        app.toast(open?'已复制，在 Codex 中按 ⌘V 粘贴':'指令已复制');
        if(open) await request('codex');
      };
      $('copyCommand').onclick=()=>copy(false); $('send').onclick=()=>copy(true);
      if(local){
        $('manual').onclick=async()=>{
          const text=await request('manual',{name});
          app.dialog('$'+name,`<div class="sGuide">${esc(text)}</div>`,[['关闭'],['在访达中显示',()=>request('reveal',{name}),true]]);
        };
        $('reveal').onclick=()=>request('reveal',{name});
      }
      if($('pickXLSX')){
        $('pickXLSX').onclick=()=>request('xlsx');
        $('pgy').onclick=()=>request('collector');
      }
    }
    $('skillFind').oninput=e=>{q=e.target.value; renderList();};
    renderList();draw();
  };
})();
