'use strict';
const runs = JSON.parse(document.querySelector('#runs').textContent);
const $ = id => document.getElementById(id);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => '&#'+c.charCodeAt(0)+';');
const num = n => n == null ? '—' : n.toFixed(4);
const pct = n => n == null ? '—' : +(n*100).toFixed(2)+'%';
const pad = n => String(n).padStart(2,'0');
const clock = n => n == null ? '—' : pad(Math.floor(n/60))+':'+pad(Math.floor(n%60));
const when = v => (v || '').replace('T',' ').replace(/\.\d+/, '').replace(/Z$|[+]00:00$/,' UTC');
const available = c => !!c.trace?.steps?.length;
const paths = {
  judge:'M12 3v17M4 6h16M4 6l-3 8h6L4 6m16 0-3 8h6l-3-8M7 21h10',
  overview:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  review:'M4 5h16v14H4z M4 10h16 M10 10v9',
  trace:'M2 12h5l3-9 4 18 3-9h5',
  info:'M12 22a10 10 0 1 0 0-20 10 10 0 1 0 0 20 M12 11v5 M12 7v.4',
  export:'M12 3v12 M7 10l5 5 5-5 M4 15v5h16v-5',
  time:'M12 22a10 10 0 1 0 0-20 10 10 0 1 0 0 20 M12 6v6l4 2',
  stack:'M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5',
  trophy:'M6 3h12v5c0 5-3 7-6 7s-6-2-6-7z M6 5H2c0 5 2 7 5 7 M18 5h4c0 5-2 7-5 7 M12 15v5 M7 21h10',
  right:'M9 5l7 7-7 7', left:'M15 5l-7 7 7 7', down:'M5 9l7 7 7-7', close:'M5 5l14 14 M5 19 19 5',
  sortable:'M8 9l4-4 4 4M8 15l4 4 4-4', check:'M4 12l5 5L20 6', sort:'M12 3v18 M5 14l7 7 7-7', user:'M12 13a5 5 0 1 0 0-10 5 5 0 1 0 0 10 M3 21q2-6 9-6t9 6',
  search:'M17 10a7 7 0 1 0-14 0 7 7 0 1 0 14 0 M16 16l5 5',
  copy:'M9 9h12v12H9z M15 6V3H3v12h3', play:'M6 3l14 9-14 9z',
  bars:'M4 20v-6h3v6z M10.5 20V4h3v16z M17 20V9h3v11z',
  cmd:'M4 6l6 6-6 6 M12 18h8', code:'M7 6l-6 6 6 6 M17 6l6 6-6 6 M14 4l-4 16',
  read:'M4 3h11l5 5v13H4z M14 3v6h6 M8 13h8 M8 17h6'
};
const icon = (k,n=16) => `<svg aria-hidden="true" width="${n}" height="${n}" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none"><path d="${paths[k]}"/></svg>`;
const tags = {'KT Rolster':'KT',"Anyone's Legend":'AL','CTBC Flying Oyster':'CFO','Gen.G':'GEN','G2 Esports':'G2','LNG Esports':'LNG','Weibo Gaming':'WBG','Hanwha Life Esports':'HLE','FlyQuest':'FLY','Bilibili Gaming':'BLG','Dplus KIA':'DK','Gen.G Esports':'GEN','Karmine Corp':'KC','Invictus Gaming':'IG','Top Esports':'TES'};
const short = name => tags[name] || name || '—';
const colors = {BLG:'#71b1ff',DK:'#64e1bc',GEN:'#efc575',LYON:'#b294ff',IG:'#e7ecf2',TES:'#fa986a',T1:'#ff7683',KC:'#76d6fa'};
const team = name => `<span class="team" title="${esc(name)}"><i style="--team:${colors[short(name)] || '#91a3b9'}"></i>${esc(short(name))}</span>`;
const options = c => c.probabilities ? Object.entries(c.probabilities) : c.options.map(k=>[k,null]);
const ranked = c => options(c).sort((a,b)=>b[1]-a[1]);
const duel = c => options(c).length === 2;
const matchName = c => classics ? c.event : duel(c) ? options(c).map(([k])=>short(k)).join(' vs ') : c.domain==='tournament' ? '八强夺冠' : c.event;
const model = r => r.model==='deepseek-flash' ? 'DeepSeek Flash' : (r.model || '均匀概率');
const toolName = r => r.model ? ({mcode:'MiniMax Code',dsh:'dsh',kimi:'Kimi Code',claude:'Claude Code'})[r.harness]||r.harness.charAt(0).toUpperCase()+r.harness.slice(1) : 'Oracle';
const harness = r => [toolName(r),r.version].filter(Boolean).join(' ');
const identity = r => model(r)+' · '+harness(r);
const pairs = {overview:'评测总览',review:'单题复盘',trace:'ATIF 轨迹',judge:'裁判轨迹'};
const fields=metricLabels(runs);
const score=(field,v)=>field==='accuracy'?pct(v):field==='rubric'&&v!=null?+v.toFixed(1)+'/100':num(v);
const count=v=>v==null?'—':v.toLocaleString();
if(!fields.rubric)board.y=fields.token_efficiency?'token_efficiency':fields.turn_efficiency?'turn_efficiency':'accuracy';
const t0 = runs[0], year = t0.dataset.match(/^worlds-(\d{4})-pickems$/);
const classics = t0.dataset==='worlds-classics';
const event = classics ? '全球总决赛 · 经典对局' : year ? year[1]+' 全球总决赛' : t0.dataset;
const state = {page:'overview',run:0,q:0,tab:'task',step:0,tool:0,search:'',filter:'all',source:false,vote:0,
  common:runs.filter(r=>r.model).length>1,category:''};
const run = ()=>runs[state.run], question = ()=>run().cases[state.q];
const select = (id,label,items,current,axis='') => `<label class="choice">${icon('down',14)}<select id="${id}" data-axis="${axis}" aria-label="${label}">${items.map(([k,v])=>`<option value="${k}" ${k===current?'selected':''}>${esc(v)}</option>`).join('')}</select></label>`;
const agentSelect = () => select('agent','选择模型与 Harness',runs.map((r,i)=>[i,identity(r)]),state.run);
function status(c) {
  if(c.payment_required)return '<span class="badge">计费中断</span>';
  if(c.failure)return '<span class="badge miss">未交卷</span>';
  const a=c.rewards.accuracy;
  return a==null?'<span class="badge">待结算</span>':a===1?'<span class="badge hit">命中</span>':a>0?'<span class="badge">并列</span>':'<span class="badge miss">未命中</span>';
}
function versus(c,i) {
  const [[a,p],[b,q]]=options(c);
  const side=(name,chance,rev)=>`<div class="side ${rev?'reverse':''}">${team(name)}<span class="percent ${chance>.5?'fav':''}">${pct(chance)}</span></div>`;
  return `<button data-case="${i}" class="duel" aria-label="复盘 ${esc(matchName(c))}">
    ${classics?`<span class="caseTitle">${esc(c.event)}</span>`:''}
    <div class="matchup">${side(a,p,false)}
      <span class="splitbar"><i class="${p>q?'pick':''}" style="width:${p*100}%"></i><i class="${q>p?'pick':''}" style="width:${q*100}%"></i></span>
    ${side(b,q,true)}</div><div class="end"><b>${esc(short(c.winner))}</b>${status(c)}${icon('right',15)}</div></button>`;
}
function distribution(c) {
  if(c.payment_required)return '<p class="empty">未计分 · 模型服务返回 HTTP 402。计费中断，不计为预测错误。</p>';
  if(c.failure)return `<p class="empty">未计分 · ${esc(c.failure)}<br>${c.call_limit?`已用完本题 ${c.call_limit} 次模型调用额度，后续请求返回 429。`:'本次运行未交回有效答卷。'}</p>`;
  const largest=ranked(c)[0][1]||1;
  return `<div class="distribution">${ranked(c).map(([name,v])=>`<div class="dist">${team(name)}<span class="track"><i class="${v===largest?'pick':''}" style="width:${100*v/largest}%"></i></span><b>${pct(v)}</b><span class="winner">${name===c.winner?icon('trophy',15):''}</span></div>`).join('')}</div>`;
}
function categoryFilter(){
  const labels={series_winner:'系列赛胜者',game_winner:'单局胜者',series_length:'是否打满五局'};
  if(!classics||!t0.cases.every(c=>Object.hasOwn(labels,c.category)))return '';
  const items=[['','全部题型'],...Object.entries(labels)]
    .map(([k,label])=>[k,label,t0.cases.filter(c=>!k||c.category===k).length])
    .filter(([, ,count])=>count>0).map(([k,label,count])=>[k,label+' · '+count+' 题']);
  return items.length>2?select('category','按题型比较',items,state.category):'';
}
function reruns(scope){
  const rows=runs.flatMap((r,j)=>scope.filter(({i})=>r.cases[i].rerun).map(({i})=>({r,j,i,c:r.cases[i]})));
  if(!rows.length)return '';
  const items=rows.map(({r,j,i,c})=>`<button data-case="${i}" data-compare="${j}">
    <b>${esc(toolName(r))}</b><span>${esc(matchName(c))}</span>
    <span class="muted">${count(c.calls)} 次请求</span>${status(c)}${icon('right',14)}</button>`).join('');
  return `<details class="panel reruns"><summary>补跑记录 · ${rows.length} 份　<span class="muted">仅计入补跑后的成绩与用量</span></summary>${items}</details>`;
}
function overview(){
  const r=run(), all=r.cases.map((c,i)=>({c,i})).filter(x=>!state.category||x.c.category===state.category);
  const matches=all.filter(x=>duel(x.c)), multi=all.filter(x=>!duel(x.c));
  const interrupted=all.reduce((n,{i})=>n+runs.filter(row=>row.cases[i].payment_required).length,0);
  const settled=all.filter(({i})=>runs.some(row=>row.cases[i].winner!=null)).length, cutoff=new Set(all.map(x=>x.c.as_of));
  const matchCards=matches.length?`<section class="panel matches"><div class="row"><h3>${classics?'对局与局数':'系列赛胜负'}</h3><span class="muted">实际结果　 /　 命中情况</span></div>${matches.map(({c,i})=>versus(c,i)).join('')}</section>`:'';
  const fieldsMulti=multi.map(({c,i})=>`<button data-case="${i}" class="panel field"><span class="row"><strong>${esc(matchName(c))}概率</strong><span class="muted">${icon('trophy',14)} 实际结果 ${icon('right',14)}</span></span>${distribution(c)}</button>`).join('');
  return `<div class="hero wrap">
    <div><div class="eyebrow">${classics?'WORLDS　/　2024 + 2025':year?'WORLDS  '+year[1]+'　/　PICK’EM':'LEAGUE OF LEGENDS'}</div>
      <h1>${esc(event)}</h1></div><div class="facts"><span>${icon("user")}${runs.length} 个 Agent</span><span>${icon('stack')}${all.length} 道题 · ${settled} 题有评分</span>
      <span>${icon('time')}${cutoff.size===1?'资料截至 '+esc(when(all[0].c.as_of)):'多个预测时点'}</span></div>
    </div>
    <div class="wrap dashboard"><div class="row heading"><h2>Agent 表现</h2><span class="muted">${r.reconstructed?'历史回放，仅供诊断':'按实际交卷时间记录'} </span></div>
    <div class="row scope">
      ${runs.length>1?`<div class="toggle"><button id="scopeAll" data-scope="all" class="${!state.common?'on':''}">所有有效答卷</button><button id="scopeCommon" data-scope="common" class="${state.common?'on':''}">同题比较</button></div>
      <span class="muted">${state.common?'每项仅比较所有配置都有分数的题':'未交卷不计入均值，逐项显示覆盖题数'}</span>`:''}
      ${categoryFilter()}
    </div>
    ${interrupted?`<p class="billingNote">当前范围有 ${interrupted} 次作答遇到模型服务计费中断（HTTP 402）。这些记录不计分，交卷数受影响。</p>`:''}
    ${leaderboard()}
    ${reruns(all)}
    <div class="row heading"><h2>逐题预测</h2>${agentSelect()}</div>
    <div class="panels ${matches.length&&multi.length?'both':''}">${matchCards}${fieldsMulti}</div>
    <div class="foot">${classics?"同一场比赛的多道题彼此相关，汇总按题平均。":""}首选概率以亮色显示。并列命中按选项数平分，缺失参考的题目不计 Hybrid Log。</div></div>`;
}

function disagreements(review){
  return review?.criteria.map((_,n)=>new Set(review.samples.map(row=>row[n].pass_check)).size>1) || [];
}
function toolbar(c){
  const controls=select('question','选择题目',run().cases.map((x,i)=>{
    const n=state.page==='judge'?disagreements(x.review).filter(Boolean).length:0;
    const suffix=state.page==='judge'&&x.review?' · 已盲审':'';
    return [i,matchName(x)+(x.rerun?' · 补跑':'')+(n?' · '+n+' 项有分歧':suffix)];
  }),state.q)+agentSelect();
  return `<div class="toolbar row"><div class="crumb"><a href="#overview">${esc(event)}</a>${icon('right',14)}<h1>${esc(matchName(c))}</h1>${status(c)}</div><div class="controls">${controls}</div></div>`;
}
const textView=(html,raw)=>state.source?`<pre class="raw">${esc(raw)}</pre>`:`<div class="prose">${html}</div>`;
const sourceToggle=()=>`<button class="quiet" data-action="source">${icon(state.source?'read':'code')}${state.source?'阅读模式':'查看原文'}</button>`;
const judgeName=v=>(v.harness==='pi'?'Pi '+v.version+' · ':'')+(v.simulated?'模拟模型':v.model);
function verdict(v){
  if(!v)return '<p class="empty">还没有盲审结果</p>';
  return `<div class="judgehead"><div><strong>${esc(judgeName(v))}</strong><p class="muted">每项取 ${v.samples.length} 次盲审多数票 · ${v.calibrated?'已校准':'尚未校准'}</p></div>
    <button class="quiet" data-action="judge">裁判轨迹 ${icon("right")}</button><b>${v.rubric} / 100</b></div>
    ${v.criteria.map((criterion,i)=>`<details class="criterion" ${i===0?'open':''}><summary>
      <span class="ordinal">${pad(i+1)}</span><b>${esc(criterion)}</b><strong>${v.points[i]} 分</strong>${icon('down',15)}</summary>
      ${v.samples.map((row,j)=>`<div class="vote"><span class="badge ${row[i].pass_check?'hit':'miss'}">第 ${j+1} 票 · ${row[i].pass_check?'通过':'未通过'}</span>
        ${textView(row[i].html,row[i].reason)}</div>`).join('')}</details>`).join('')}`;
}
function review(){
  const c=question();
  const tabs=[['task','赛前任务说明'],...(c.needs_brief&&!c.failure?[['brief','分析简报'],['votes','盲审记录']]:[]),...(c.failure?[]:[['json','预测文件']])];
  if(!tabs.some(t=>t[0]===state.tab))state.tab='task';
  const article=()=>({
    task:()=>textView(c.instruction_html,c.instruction),
    brief:()=>textView(c.brief_html,c.brief),
    votes:()=>verdict(c.review),
    json:()=>`<pre class="raw">${esc(JSON.stringify({probabilities:c.probabilities},null,2))}</pre>`
  })[state.tab]();
  const compare=runs.map((other,i)=>{
    const x=other.cases[state.q], v=ranked(x), tied=v.filter(z=>z[1]===v[0][1]).length;
    return `<button data-run="${i}" class="agentChoice ${state.run===i?'selected':''}"><span>${esc(model(other))}<small>${esc(harness(other))}</small></span>
      <b>${x.payment_required?'计费中断':x.failure?'未交卷':tied>1?'并列':esc(short(v[0][0]))}　${pct(v[0][1])}</b></button>`;
  }).join('');
  return `<div class="wrap">${toolbar(c)}<div class="columns">
    <aside class="panel prediction"><div class="row"><h3>提交概率</h3><span class="muted">${icon('trophy',15)} 实际结果</span></div>
      ${distribution(c)}
      <div class="points">${Object.entries(fields).map(([k,v])=>{
        const unit=resources[k]?.unit;
        return `<div><small>${v}</small><b>${score(k,valueFor(c,k))}</b>${unit?`<small>${count(c.usage?.[unit])} ${unit}</small>`:''}</div>`;
      }).join('')}
      ${c.usage?.tokens!=null?`<small class="caseUsage">输入 ${count(c.usage.input_tokens)} · 输出 ${count(c.usage.output_tokens)} tokens${c.usage.atif_turns?` · 其中 ${count(c.usage.atif_turns)} 次用量由 ATIF 补齐`:''}</small>`:''}</div>
      <h3>各配置首选</h3>${compare}
      <div class="meta">${c.failure?'结束时间':'交卷时间'}<br>${esc(when(c.submitted))} · ${c.before_cutoff?'窗口内':'窗口外'}</div>
      <button class="primary" data-action="trace" ${available(c)?'':'disabled'}>${icon('trace',18)} ${available(c)?'查看 ATIF 轨迹':'暂无 ATIF 轨迹'}</button>
    </aside>
    <article class="panel reading"><div class="row paperHead"><div class="tabs" id="tabs">
      ${tabs.map(([key,name])=>`<button class="${key===state.tab?'on':''}" data-tab="${key}">${name}</button>`).join('')}</div>
      ${state.tab==='json'?'':sourceToggle()}</div>
    <section id="detail">${article()}</section></article>
  </div></div>`;
}

const failed=s=>s.tools.some(t=>t.code!=null&&t.code!==0);
const toolText=t=>typeof t.args?.cmd==='string'?t.args.cmd:JSON.stringify(t.args,null,2);
function stepName(s,last){
  if(s.caption)return s.caption;
  if(s.source==='user')return '赛前任务说明';
  if(!s.tools.length)return last?'最终答复':'Agent 消息';
  const cmd=s.tools.map(toolText).join('\n');
  if(failed(s))return '命令执行失败';
  if(/apply_patch|>\s*\/app|write_text\(/.test(cmd))return '写入交付文件';
  if(/prediction\.json|brief\.md/.test(cmd))return '检查交付文件';
  if(/question\.json|README\.md/.test(cmd))return '读取题面与证据';
  if(/import (scipy|numpy|sklearn)/.test(cmd))return '检查分析环境';
  if(/math\.comb|\bbo5\b/i.test(cmd))return '换算系列赛概率';
  if(/simulate|champion|finalist/i.test(cmd))return '模拟淘汰赛';
  if(/blue_gd15/.test(cmd))return '分析前期经济差';
  if(/games\.jsonl/.test(cmd))return '统计历史对局';
  if(/^python/.test(cmd))return '运行 Python 分析';
  return cmd.split('\n')[0].slice(0,36) || s.tools[0].name;
}
function rowsFor(t){
  const q=state.search.trim().toLowerCase();
  return t.steps.filter(s=>{
    if(state.filter==='fail'&&!failed(s)||state.filter==='tools'&&!s.tools.length)return false;
    if(!q)return true;
    return [s.id,stepName(s,s===t.steps.at(-1)),s.message,...s.tools.flatMap(a=>[toolText(a),a.output])].join('\n').toLowerCase().includes(q);
  });
}
function codeLines(value){
  const syntax=/("[^"\n]*"|'[^'\n]*'|#.*$|\b(?:from|import|as|if|else|for|in|with|def|return|try|except|python3?|print|assert|open|cat|head|wc)\b|\b\d+(?:\.\d+)?\b)/g;
  const color=line=>line.split(syntax).map((part,i)=>{
    if(i%2===0)return esc(part);
    const tone=/^['"]/.test(part)?'string':/^\d/.test(part)?'digit':part.startsWith('#')?'comment':'keyword';
    return '<i class="'+tone+'">'+esc(part)+'</i>';
  }).join('');
  return value.split('\n').map(line=>`<span>${color(line)}</span>`).join('');
}
function toolCard(s){
  const t=s.tools[state.tool],cmd=toolText(t),output=t.output;
  const exit=t.code==null?'':`<span class="badge ${t.code?'miss':'hit'}">exit ${t.code}</span>`;
  return `${s.tools.length>1?`<div class="toggle tools">${s.tools.map((a,j)=>`<button class="${j===state.tool?'on':''}" data-tool="${j}">调用 ${j+1}${a.code?' · 失败':''}</button>`).join('')}</div>`:''}
    <div class="terminal">
      <div class="row"><span>${icon('cmd')} ${esc(t.name)}</span><button class="quiet" id="copy" data-action="copy">${icon('copy',14)} 复制命令</button></div>
      <pre class="code" id="code">${codeLines(cmd)}</pre>
      <div class="row"><b>工具返回</b>${exit}</div>
      <pre class="out">${esc(output.split(/^(?:Output:)\n/m).slice(-1)[0].trimEnd() || '无标准输出')}</pre>
    </div>
    <details class="more"><summary>调用参数与原始返回</summary><pre class="raw">${esc(JSON.stringify({tool_call_id:t.ref,arguments:t.args},null,2))}\n\n${esc(output)}</pre></details>`;
}
function tracePanels(){
  const t=question().trace,rows=rowsFor(t);
  if(!rows.length){
    $('steps').innerHTML='<p class="empty">没有符合条件的步骤</p>';
    $('inspector').innerHTML='<div class="empty">试试其他关键词或筛选条件<br><button data-filter="all" class="quiet">清除筛选</button></div>';
    return;
  }
  let idx=rows.findIndex(s=>s.id===state.step);
  if(idx<0){idx=0;state.step=rows[0].id;state.tool=0}
  const s=rows[idx],name=x=>stepName(x,x===t.steps.at(-1));
  if(state.filter==='fail'&&!s.tools[state.tool]?.code)state.tool=s.tools.findIndex(z=>z.code);
  $('steps').innerHTML=rows.map(x=>`<button class="step ${x.id===s.id?'active':''}" data-step="${x.id}"><span class="idx ${failed(x)?'error':''}">${pad(x.id)}</span><span>${esc(name(x))}</span><time>${clock(x.elapsed)}</time></button>`).join('');
  const item=$('steps').querySelector('.active'),list=$('steps');
  const b=item.getBoundingClientRect(),a=list.getBoundingClientRect();
  if(b.top<a.top||b.bottom>a.bottom)list.scrollTop+=b.top-a.top-(a.height-b.height)/2;
  if(b.left<a.left||b.right>a.right)list.scrollLeft+=b.left-a.left-(a.width-b.width)/2;
  const tok=s.tokens, hasMsg=!!s.message;
  $('inspector').innerHTML=`<div class="row paperHead">
    <div class="stepTitle"><span class="badge">#${pad(s.id)}</span><h2>${esc(name(s))}</h2></div>
    ${hasMsg?sourceToggle():''}</div>
    <div class="inspectBody"><div class="inspectTime">${esc(when(s.time))} ${tok.completion_tokens!=null?' · 输入 '+Number(tok.prompt_tokens||0).toLocaleString()+' / 输出 '+Number(tok.completion_tokens).toLocaleString()+' tokens':''}</div>
    ${hasMsg?textView(s.html,s.message):''}
    ${s.tools.length?toolCard(s):''}
    ${(s.observations||[]).map(o=>`<pre class="raw">${esc(o)}</pre>`).join('')}</div>
    <div class="row stepNav"><button class="quiet" data-move="-1" ${idx?'':'disabled'}>${icon('left')} 上一步</button>
    <span>${idx+1} / ${rows.length}</span>
    <button class="quiet" data-move="1" ${idx<rows.length-1?'':'disabled'}>下一步 ${icon('right')}</button></div>`;
}
function trace(){
  const c=question(),t=c.trace;
  if(!available(c))return `<div class="wrap">${toolbar(c)}<section class="panel empty">本次配置没有记录 ATIF 轨迹。<br><button class="quiet" data-action="review">查看单题复盘</button></section></div>`;
  const calls=t.steps.flatMap(s=>s.tools),duration=t.steps.at(-1).elapsed;
  return `<div class="wrap">${toolbar(c)}
    <div class="traceInfo row"><div class="facts">
      <span>${icon('time')} ${duration==null?'—':duration.toFixed(1)+' s'}</span>
      <span>模型请求 <b>${c.calls}</b></span><span>工具调用 <b>${calls.length}</b></span>
      ${c.usage?`<span>Token <b>${count(c.usage.tokens)}</b></span><span>Turn <b>${count(c.usage.turns)}</b></span>`:''}
      <span>非零退出 <b>${calls.filter(x=>x.code).length}</b></span>
    </div><button data-action="result" class="quiet">查看最终交付 ${icon('right')}</button></div>
    <div class="columns"><aside class="panel timeline">
      <div class="search">${icon('search',17)}<input id="search" type="search" value="${esc(state.search)}" placeholder="搜索消息、命令或返回值" aria-label="搜索轨迹"></div>
      <div id="filters" class="toggle">${[['all','全部'],['tools','工具调用'],['fail','只看失败']].map(([k,v])=>`<button data-filter="${k}" class="${state.filter===k?'on':''}">${v}</button>`).join('')}</div>
      <div id="steps"></div>
      ${t.highlight?'<button data-action="highlight" class="quiet highlight">定位关键步骤 '+icon('right')+'</button>':''}
      <div class="meta">${esc(t.schema)} · ${esc(t.origin||"Harbor")} · ↑ ↓ 切换步骤<br>${esc(t.session)}</div>
    </aside>
    <article class="panel reading" id="inspector"></article></div>
    <div class="foot">步骤标题为导读。以非零退出码标记工具报错，保留原始步骤号和调用记录。已省略系统提示、运行环境消息和私有推理。</div>
  </div>`;
}

function judge(){
  const c=question(), review=c.review, t=c.judge_trace;
  if(!review||!t) return `<div class="wrap">${toolbar(c)}<section class="panel empty">${c.failure?'没有有效答卷，本次未发起盲审。':!c.needs_brief?'本题只提交概率，无需盲审。':!review?'当前配置暂无已完成的盲审。':'历史评审保留了各项判定，未记录原始模型调用。'}<br><button class="quiet" data-action="review">查看单题复盘</button></section></div>`;
  const i=state.vote, call=t.calls[i], votes=review.samples[i];
  const pi=t.harness==='pi', request=t.request, [sys,user]=request?.messages||[];
  const packet=pi?null:JSON.parse(user.content);
  const format=n=>n==null?'—':n.toLocaleString();
  const details=(label,body,open=false)=>`<details class="jblock" ${open?'open':''}><summary>${esc(label)}${icon('down')}</summary>${body}</details>`;
  const raw=s=>`<pre class="raw">${esc(s)}</pre>`;
  const passed=r=>r.filter(x=>x.pass_check).length;
  const split=disagreements(review);
  const timeline=t.calls.map((x,j)=>`<button class="agentChoice ${i===j?'selected':''}" data-vote="${j}">
    <span>第 ${j+1} 票<small>${x?esc(when(x.started)):'缺少原始记录'}</small></span><b>${passed(review.samples[j])} / ${votes.length} 通过</b></button>`).join('');
  const decisions=votes.map((v,n)=>`<div class="jdecision">
    <span class="badge ${v.pass_check?'hit':'miss'}">${v.pass_check?'通过':'未通过'}</span>${split[n]?'<span class="badge">有分歧</span>':''}<b>${esc(review.criteria[n])}</b>
    ${v.quote?`<blockquote class="quoted">${esc(v.quote)}</blockquote>`:''}
    ${textView(v.html,v.reason)}</div>`).join('');
  function piContent(){
    const {trace}=call, steps=trace.steps;
    const actions=steps.flatMap(s=>s.tools);
    const events=steps.filter(s=>s.source!=='user').map(s=>{
      const label=s.tools.map(tool=>tool.name).join(' · ')||'裁判消息';
      const tools=s.tools.map(tool=>`<div class="meta">调用参数</div>${raw(toolText(tool))}<div class="meta">工具返回</div>${raw(tool.output)}`).join('');
      const body=(s.message?textView(s.html,s.message):'')+tools+(s.observations||[]).map(raw).join('');
      return details('#'+s.id+'　'+label,body);
    }).join('');
    return `<div class="jstats">
       <span>Trial 耗时 <b>${(call.elapsed_ms/1000).toFixed(1)} s</b></span>
       <span>模型请求 <b>${format(call.calls)}</b></span>
       <span>工具调用 <b>${actions.length}</b></span>
       <span>可查对局 <b>${format(review.games)}</b></span></div>
       ${details('01　评审任务与匿名答卷',raw(steps.find(s=>s.source==='user')?.message)+raw(c.instruction)+raw(JSON.stringify({probabilities:c.probabilities},null,2))+textView(c.brief_html,c.brief))}
       ${details('02　Pi 执行轨迹 · '+trace.schema,'<p class="meta">会话 '+esc(trace.session)+'</p>'+events,true)}
       ${details('03　裁判逐项判定 · 第 '+(i+1)+' 票',decisions,true)}
       ${details('04　grade.json 原文',raw(call.content))}`;
  }
  const content=pi?piContent():call?`<div class="jstats">
    <span>耗时 <b>${(call.elapsed_ms/1000).toFixed(1)} s</b></span>
    <span>输入 tokens <b>${format(call.usage.prompt_tokens)}</b></span>
    <span>输出 tokens <b>${format(call.usage.completion_tokens)}</b></span>
    <span>结束原因 <b>${esc(call.finish)}</b></span></div>
    ${details('01　系统提示与评分标准',raw(sys.content))}
    ${details('02　匿名答卷和证据 · '+packet.games.length+' 局',raw(packet.task)+raw(JSON.stringify(packet.submission,null,2))+textView(c.brief_html,packet.brief)+
       details('查看材料字段与全部对局',raw(packet.fields)+raw(JSON.stringify(packet.games,null,2))))}
    ${details('03　裁判逐项判定 · 第 '+(i+1)+' 票',decisions,true)}
    ${details('04　模型调用原文',raw('POST /chat/completions\n'+JSON.stringify(request,null,2))+raw(call.content)+raw('时间  '+when(call.started)+'\n模型  '+call.model+'\nID  '+(call.id||'—')+'\nSHA-256  '+call.request_sha256))}
  `:'<p class="empty">这一票没有保存模型调用。可在单题复盘查看判定。</p>';
  return `<div class="wrap">${toolbar(c)}
    <div class="columns">
      <aside class="panel prediction votes">
        <h3>盲审投票</h3><div class="meta">${pi?'同一份资料 · 三个独立 Pi 会话':'相同输入 · 三次独立请求 · 无工具调用'}</div>
        <div class="vote-list">${timeline}</div>
        <div class="row jtotal"><h3>逐项多数票</h3><strong>${review.rubric} / 100</strong></div>
        <div class="meta">${split.some(Boolean)?'三票在 '+split.filter(Boolean).length+' 项上有分歧。':'三票判定完全一致。'}每项 20 分。${(review.min_game_ids??2)===2?'引用不足两局时首项为零。':''}</div>
        <button class="primary" data-action="allvotes">对照三票判定 ${icon('right')}</button>
      </aside>
      <article class="panel reading"><div class="row paperHead"><h3>${esc(judgeName(review))} · 第 ${i+1} 票</h3>${sourceToggle()}</div>
        <section id="detail">${content}</section>
      </article>
    </div></div>`;
}

function draw(){
  $('nav').innerHTML=Object.entries(pairs).map(([k,v])=>`<a href="#${k}" ${state.page===k?'aria-current="page"':''}>${icon(k,17)}${v}</a>`).join('');
  $('app').innerHTML=({overview,review,trace,judge})[state.page]();
  if(state.page==='trace'&&available(question()))tracePanels();
  if(state.page==='judge'){
    const target=new URLSearchParams({run:state.run,case:question().id,vote:state.vote+1});
    history.replaceState(null,'','#judge?'+target);
  }
  document.title=pairs[state.page]+' · '+(state.page==='overview'?event:matchName(question()))+' · LoL Bench';
}
function reset(){
  Object.assign(state,{vote:0,step:0,tool:0,filter:'all',search:'',source:false});
}
function go(page,params){
  state.page=page;
  reset();
  if(page==='judge'&&!params.has('case')&&!location.hash&&!question().judge_trace){
    const first=run().cases.findIndex(c=>c.judge_trace);
    if(first>=0)state.q=first;
  }
  if(page==='judge'&&params.has('case')){
    const runIndex=Number(params.get('run')), vote=Number(params.get('vote'))-1;
    const q=runs[runIndex]?.cases.findIndex(c=>c.id===params.get('case'));
    if(q>=0){
      state.run=runIndex;
      state.q=q;
      if(Number.isInteger(vote)&&vote>=0&&vote<question().review?.samples.length)state.vote=vote;
    }
  }
  if(page==='trace'&&!available(question())){
    const withTrace=runs.findIndex(x=>available(x.cases[state.q]));
    if(withTrace>=0)state.run=withTrace;
  }
  draw();window.scrollTo(0,0);
}
function move(by){
  const rows=rowsFor(question().trace), next=rows[rows.findIndex(s=>s.id===state.step)+by];
  if(next){state.step=next.id;state.tool=0;tracePanels()}
}
function describeCell(e){
  if(e.target.dataset.owner!=null)$('cellHint').textContent=e.target.getAttribute('aria-label');
}
$('app').addEventListener('mouseover',describeCell);
$('app').addEventListener('focusin',describeCell);
$('app').addEventListener('change',e=>{
  if(e.target.id==='category'){
    state.category=e.target.value;
    if(state.category&&question().category!==state.category)state.q=run().cases.findIndex(c=>c.category===state.category);
    return refreshBoard('category');
  }
  if(e.target.id==='sortBy')return sortBoard(e.target.value,e.target.id);
  if(e.target.dataset.axis){
    const axis=e.target.dataset.axis, other=axis==='x'?'y':'x';
    if(axis!=='heat' && board[other]===e.target.value)board[other]=board[axis];
    board[axis]=e.target.value;
    return refreshBoard(e.target.id);
  }
  if(e.target.id==='agent')state.run=+e.target.value;
  else if(e.target.id==='question')state.q=+e.target.value;
  else return;
  reset();draw();
});
$('app').addEventListener('input',e=>{
  if(e.target.id==='search'){state.search=e.target.value;state.step=state.tool=0;tracePanels()}
});
$('app').addEventListener('click',async e=>{
  const el=e.target.closest('button, tr[data-agent]');
  if(!el)return;
  const d=el.closest('tr[data-agent]')?.dataset||el.dataset;
  if(d.agent!=null||d.run!=null){state.run=Number(d.agent??d.run);reset();draw()}
  if(d.sort)return sortBoard(d.sort,el.id);
  if(d.case!=null){
    if(d.owner!=null)state.run=+d.owner;
    if(d.compare!=null)state.run=+d.compare;
    state.q=+d.case;
    state.tab=d.owner!=null&&board.heat==='rubric'&&question().review?'votes':'task';
    location.hash='review';
  }
  if(d.vote!=null){state.vote=+d.vote;draw()}
  if(d.scope){state.common=d.scope==='common';refreshBoard(el.id)}
  if(d.action==='allvotes'){state.tab='votes';location.hash='review'}
  if(d.tab){state.tab=d.tab;state.source=false;draw()}
  if(d.action==='highlight'){reset();state.step=question().trace.highlight;draw()}
  if(d.action==='source'){state.source=!state.source;draw()}
  if(d.action==='result'){state.tab=question().brief?'brief':'json';location.hash='review'}
  if(['review','trace','judge'].includes(d.action))location.hash=d.action;
  if(d.step){state.step=+d.step;state.tool=0;tracePanels()}
  if(d.tool!=null){state.tool=+d.tool;tracePanels()}
  if(d.filter){
    if(!$('filters').contains(el))state.search='';
    state.filter=d.filter;state.tool=state.step=0;draw();
  }
  if(d.move)move(+d.move);
  if(d.action==='copy'){
    const s=question().trace.steps.find(x=>x.id===state.step);
    try{await navigator.clipboard.writeText(toolText(s.tools[state.tool]));el.textContent='已复制'}
    catch{const selection=window.getSelection();selection.selectAllChildren($('code'));el.textContent='已选中，请复制'}
  }
});
document.addEventListener('keydown',e=>{
  if(state.page!=='trace'||!available(question())||$('help').open||e.target.closest('input,select,button,summary')||e.ctrlKey||e.metaKey||e.altKey)return;
  if(['ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();move(e.key==='ArrowDown'?1:-1)}
});
$('rules').innerHTML=icon('info')+'<span>评分说明</span>';
$('close').innerHTML=icon('close',20);
$('close').onclick=()=>$('help').close();
$('rules').onclick=()=>{
  $('explain').innerHTML=`<p>数据集 <code>${esc(t0.dataset)}</code> · ${esc(t0.snapshot)}</p>
  <p>${t0.reconstructed?'这批数据是赛后重建的历史回放，模型可能记得结果。仅用于诊断，不能据此给出正式排名。':'按实际交卷时间记录，尚未结算的题不计入赛果指标。'}</p>
  <h3>首选命中率</h3><p>实际结果是概率最高的选项时得 1 分。若有 k 个选项并列第一且包含胜者，得 1/k 分。均匀概率基线每题平分概率。</p>
  <h3>Brier Reward</h3><p>衡量预测概率与实际赛果的接近程度，越高越好。计算方式为 1 − ½ Σ (pᵢ − yᵢ)²。</p>
  ${document.querySelector('.observations')?`<h3>同题观察</h3>
  <p>固定比较所有 Agent 共同结算的有效答卷，排除均匀概率基线。任一 Agent 的首选出现并列时，该题单列为「含并列」。其他题按首选是否相同和是否命中分类。</p>
  <p>最大概率差按同一题、同一选项的最高与最低预测概率计算。若有比赛分组，每次移除一场的全部题目，按剩余题目的平均 Brier Reward 重排。并列第一各记一次，结果仅反映这批题目的排名波动。</p>`:''}
  <h3>Hybrid Log</h3><p>真实赛果占 ${pct(t0.policy.lambda)}，隐藏的赛前市场分布占 ${pct(1-t0.policy.lambda)}。对数分数越接近零越好，没有可靠参考的题目留空。</p>
  <h3>Token 与 Turn 效率</h3><p>只统计已结算且对应推理用量为正的题。将这些题的 Brier Reward 相加，除以总用量，再按每百万 Token 或每 10 Turn 换算，越高越好。各题用量不同，因此先汇总再计算比值。</p>
  <p>一次成功的模型响应计为一个 Turn。Token 合计包含缓存读写、其他输入和输出，不含裁判用量。网关日志被截断时，仅在封存的 ATIF 轨迹轮次、已有用量和汇总均匹配后补齐。无法核实的项留空。</p>
  <h3>Rubric</h3><p>只评任务要求的匿名简报。五项各 20 分，按三次盲审的逐项多数票计分。未经人工校准的裁判结果仅用于诊断。</p>
  <h3>ATIF</h3><p>展示可观测的操作、工具结果和时间。ATIF 步数不计入 Turn。切换到同题比较时，每个指标只统计所有配置均有该项分数的题。</p>`;
  $('help').showModal();
};
$('export').innerHTML=icon('export')+'<span>导出结果</span>';
$('export').onclick=()=>{
  const clean=JSON.stringify(runs,(key,v)=>['trace','judge_trace','html','instruction_html','brief_html'].includes(key)?undefined:v,2);
  const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([clean],{type:'application/json'}));
  link.download='summary.json';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
};
function route(){
  const [page,query]=(location.hash.slice(1)||document.body.dataset.start).split('?');
  go(Object.hasOwn(pairs,page)?page:'overview',new URLSearchParams(query));
}
window.addEventListener('hashchange',route);
route();
