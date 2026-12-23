'use strict';

// Row IDs always refer to the original run. Reordering runs would break replay links.
const board={sort:'brier_reward',ascending:false,x:'brier_reward',y:'rubric',heat:'accuracy'};
const resources={
  token_efficiency:{unit:'tokens',factor:1e6,label:'Token 效率',basis:'每百万 Token'},
  turn_efficiency:{unit:'turns',factor:10,label:'Turn 效率',basis:'每 10 Turn'}
};
function metricLabels(runs){
  const labels={accuracy:'首选命中率',brier_reward:'Brier Reward',hybrid_log:'Hybrid Log'};
  if(runs.some(r=>r.metrics.rubric?.n))labels.rubric='Rubric';
  for(const [k,{unit,label}] of Object.entries(resources)){
    if(runs.some(r=>r.cases.some(c=>c.usage?.[unit]>0)))labels[k]=label;
  }
  return labels;
}
function valueFor(c,k){
  if(k==='rubric')return c.review?.rubric;
  if(!resources[k])return c.rewards[k];
  const {unit,factor}=resources[k], cost=c.usage?.[unit], reward=c.rewards.brier_reward;
  return reward!=null && cost>0?factor*reward/cost:null;
}
function efficiency(cases,k){
  // Pool reward and usage over exactly the same eligible questions.
  const {unit,factor}=resources[k];
  let total=0,reward=0,n=0;
  for(const c of cases){
    if(valueFor(c,k)==null)continue;
    total+=c.usage[unit];
    reward+=c.rewards.brier_reward;
    n++;
  }
  return {mean:n?factor*reward/total:null,n,total,per_case:n?total/n:null};
}
const mean=xs=>xs.length?xs.reduce((a,b)=>a+b,0)/xs.length:null;
function boardData(runs,common,sort,ascending,category=''){
  // Keep the original indices for the heatmap and all replay links.
  const scope=runs[0].cases.map((_,j)=>j).filter(j=>!category||runs[0].cases[j].category===category);
  const rows=runs.map((r,i)=>({r,i,metrics:{},model:model(r),harness:harness(r),
    submitted:scope.filter(j=>!r.cases[j].failure).length,atif:scope.filter(j=>available(r.cases[j])).length}));
  const indices={}, comparable={};
  for(const k of Object.keys(fields)){
    // The common set can differ across metrics. Reuse the same indices for the charts.
    const shared=j=>runs.every(r=>valueFor(r.cases[j],k)!=null);
    indices[k]=scope.filter(j=>!common||shared(j));
    for(const row of rows){
      if(resources[k]){
        row.metrics[k]=efficiency(indices[k].map(j=>row.r.cases[j]),k);
      }else{
        const xs=indices[k].map(j=>valueFor(row.r.cases[j],k)).filter(v=>v!=null);
        row.metrics[k]={mean:mean(xs),n:xs.length};
      }
    }
    comparable[k]=common||indices[k].every(j=>shared(j)||runs.every(r=>valueFor(r.cases[j],k)==null));
  }
  const value=row=>row.metrics[sort]?row.metrics[sort].mean:row[sort];
  rows.sort((a,b)=>{
    const x=value(a), y=value(b);
    if(x==null||y==null)return Number(x==null)-Number(y==null);
    const diff=typeof x==='string'?x.localeCompare(y,'zh-CN',{numeric:true}):x-y;
    return ascending?diff:-diff;
  });
  rows.forEach((row,j)=>row.position=j+1);
  return {rows,indices,comparable,scope};
}

function refreshBoard(id){
  draw();
  $(id)?.focus({preventScroll:true});
}
function sortBoard(key,id){
  board.ascending=board.sort===key?!board.ascending:['model','harness'].includes(key);
  board.sort=key;
  refreshBoard(id);
}
function leaderboard(){
  const {rows,indices,comparable,scope}=boardData(runs,state.common,board.sort,board.ascending,state.category);
  const metered=fields.token_efficiency||fields.turn_efficiency;
  const columns={model:'模型',harness:'Harness',...fields,atif:'ATIF'};
  const notes={accuracy:'已结算',brier_reward:'已结算',hybrid_log:'含市场参考',rubric:'分析简报',atif:'轨迹覆盖'};
  const direction=board.ascending?'ascending':'descending';
  const headers=Object.entries(columns).map(([k,name])=>{
    const active=k===board.sort && rows.length>1;
    const note=resources[k]?.basis||notes[k];
    const label=name+(note?`<small>${note}</small>`:'');
    if(rows.length===1)return `<th scope="col">${label}</th>`;
    return `<th scope="col" ${active?'aria-sort="'+direction+'"':''}><button data-sort="${k}" id="sort-${k}">
      ${icon(active?'sort':'sortable',14)}<span>${label}</span></button></th>`;
  }).join('');
  const mobile=rows.length>1?`<div class="phoneSort">排序 ${select('sortBy','排序依据',Object.entries(columns),board.sort)}
    <button data-sort="${board.sort}" id="reverseSort" aria-label="切换排序方向" class="${direction}">${icon('sort',15)}${board.ascending?'升序':'降序'}</button></div>`:'';
  const body=rows.map(({r,i,model,harness,metrics,atif,submitted,position})=>{
    const n=scope.length, baseline=!r.model;
    const cells=Object.entries(fields).map(([k,label])=>{
      const m=metrics[k], resource=resources[k];
      const lead=k!=='rubric' && m.n && comparable[k] && rows.length>1 && rows.every(other=>other.r===r||other.metrics[k].mean<m.mean);
      const extra=resource && m.n?' · 均 '+compactCost(m.per_case):k==='rubric'?' · 未校准':'';
      const title=resource && m.n?` title="合计 ${m.total.toLocaleString()} ${resource.unit} · 每题 ${m.per_case.toLocaleString(undefined,{maximumFractionDigits:2})}"`:'';
      return `<td data-label="${k==='brier_reward'?'Brier':label}" class="number ${lead?'lead':''}"${title}>${score(k,m.mean)}<span class="tiny">${m.n} 题${extra}</span></td>`;
    }).join('');
    return `<tr data-agent="${i}" class="${state.run===i?'active':''}">
      <td><button class="identity" aria-pressed="${state.run===i}"><span class="mark" style="--ink:${palette[i%palette.length]}">${position}</span><b>${esc(model)}</b>${baseline?'<span class="badge">基线</span>':''}</button></td>
      <td class="engine">${esc(harness)}<div class="muted">交卷 ${submitted} / ${n}</div></td>${cells}<td>${atif} / ${n}</td></tr>`;
  }).join('');
  const current=rows.find(row=>row.i===state.run);
  return `<section class="panel board ${metered?'metered':''} ${board.sort==='atif'?'showAtif':''}" data-scores="${Object.keys(fields).length}">${mobile}<div class="scroll">
    <table><thead><tr>${headers}</tr></thead><tbody>${body}</tbody></table></div></section>
    ${metered?'<p class="usageNote">效率越高，单位用量获得的 Brier Reward 越多。「均」为每题平均用量，缺失记录不计入该项。</p>':''}
    ${observations(runs,state.category)}
    <div class="plots">${rows.length>1?scatter(rows):''}${calibration(current,indices.accuracy)}</div>
    ${heatmap(rows,indices[board.heat])}`;
}

const metricSelect=(axis,label)=>select('axis-'+axis,label,Object.entries(fields),board[axis],axis);
const compactCost=v=>v>=1e6?+(v/1e6).toFixed(2)+'M':v>=1e3?+(v/1e3).toFixed(1)+'k':+v.toFixed(1);
const palette=['#0f837a','#595bb3','#b56a24','#326dba','#bc5271','#53823b'];
function shortAgent(row){
  return esc(runs.some(r=>r!==row.r && toolName(r)===toolName(row.r))?identity(row.r):toolName(row.r));
}

// Drop all questions about the same match together. Keep the remaining questions equally weighted.
function rankStability(agents,shared){
  const groups=new Map(), totals=agents.map(()=>0), wins=agents.map(()=>0);
  for(const j of shared){
    const id=agents[0].r.cases[j].task_group;
    if(!id||agents.some(({r})=>r.cases[j].task_group!==id))return null;
    if(!groups.has(id))groups.set(id,{n:0,sums:agents.map(()=>0)});
    const group=groups.get(id);
    group.n++;
    agents.forEach(({r},k)=>{
      const reward=r.cases[j].rewards.brier_reward;
      totals[k]+=reward;
      group.sums[k]+=reward;
    });
  }
  if(groups.size<2)return null;
  for(const {n,sums} of groups.values()){
    const scores=totals.map((sum,k)=>(sum-sums[k])/(shared.length-n));
    const best=Math.max(...scores);
    scores.forEach((score,k)=>{if(best-score<=1e-12)wins[k]++});
  }
  const leaders=agents.map(({i},k)=>({i,n:wins[k]})).filter(a=>a.n).sort((a,b)=>b.n-a.n);
  return {n:groups.size,leaders};
}

function sameQuestions(runs,category=''){
  // The uniform baseline would turn every question into a tied pick.
  const agents=runs.map((r,i)=>({r,i})).filter(({r})=>r.model);
  if(agents.length<2)return null;
  const first=agents[0].r;
  const policy=r=>JSON.stringify(Object.entries(r.policy||{}).sort());
  if(!first.dataset||!first.snapshot||!first.policy||agents.some(({r})=>
    r.dataset!==first.dataset||r.snapshot!==first.snapshot||!r.policy||policy(r)!==policy(first)))return null;
  const shared=[], counts={right:0,wrong:0,split:0,tied:0};
  let widest=null;
  first.cases.forEach((c,j)=>{
    if(category&&c.category!==category)return;
    const cases=agents.map(({r})=>r.cases[j]);
    if(!c.id||!c.options?.includes(c.winner)||cases.some(x=>!x||x.id!==c.id||x.winner!==c.winner||
      x.failure||!x.rewards?.valid||!x.rewards.settled||!Number.isFinite(x.rewards.brier_reward)||
      x.options?.length!==c.options.length||c.options.some(o=>!Number.isFinite(x.probabilities?.[o]))))return;
    shared.push(j);
    const picks=cases.map(x=>{
      const top=Math.max(...c.options.map(o=>x.probabilities[o]));
      return c.options.filter(o=>x.probabilities[o]===top);
    });
    if(picks.some(p=>p.length>1))counts.tied++;
    else if(picks.some(p=>p[0]!==picks[0][0]))counts.split++;
    else if(picks[0][0]===c.winner)counts.right++;
    else counts.wrong++;
    for(const option of c.options){
      const ps=cases.map(x=>x.probabilities[option]), lo=Math.min(...ps), hi=Math.max(...ps);
      const gap=hi-lo;
      if(gap>(widest?.gap||0)+1e-12)widest={j,option,lo,hi,gap,i:agents[ps.indexOf(hi)].i};
    }
  });
  if(!shared.length)return null;
  return {n:shared.length,agents:agents.length,counts,widest,stability:rankStability(agents,shared)};
}

function observations(runs,category){
  const data=sameQuestions(runs,category);
  if(!data)return '';
  const {n,agents,counts,widest:w,stability:s}=data;
  const labels={right:'全对',wrong:'同选全错',split:'首选分歧',tied:'含并列'};
  const keys=Object.keys(counts).filter(k=>k!=='tied'||counts[k]);
  const result=keys.map(k=>`<span class="${k}">${labels[k]} <b>${counts[k]}</b></span>`).join('');
  const strip=keys.map(k=>`<i class="${k}" style="flex:${counts[k]}"></i>`).join('');
  const spread=w?`<button class="spread" data-case="${w.j}" data-compare="${w.i}">
    <span>最大概率差　<b>${+(w.gap*100).toFixed(2)} 个百分点</b></span>
    <strong>${esc(short(w.option))}　${pct(w.lo)} – ${pct(w.hi)}</strong>
    <span class="muted">${esc(matchName(runs[w.i].cases[w.j]))} ${icon('right',14)}</span>
    </button>`:'<div class="muted">各组在这些题上的预测概率完全一致。</div>';
  const stability=s?`<div class="stability">逐场移除后的 Brier Reward 居首次数
    <div>${s.leaders.map(({i,n})=>`<span>${shortAgent({r:runs[i]})} <b>${n}/${s.n}</b></span>`).join('')}</div>
    <span class="muted">每次移除同一场的全部题目。并列各计一次，仅供参考。</span></div>`:'';
  return `<section class="panel observations" aria-label="同题观察">
    <div><div class="row"><h3>同题观察</h3><span class="muted">${agents} 个 Agent · 共同结算 ${n} 题</span></div>
    <div class="outcomeStrip" aria-hidden="true">${strip}</div><div class="outcomeKey">${result}</div></div>
    ${spread}${stability}</section>`;
}
function scale(values,key){
  let lo=Math.min(...values),hi=Math.max(...values);
  const pad=hi===lo?(key==='rubric'?5:0.05):(hi-lo)*0.13;
  lo-=pad;hi+=pad;
  if(key==='hybrid_log')hi=Math.min(0,hi);
  else {
    lo=Math.max(0,lo);
    if(!resources[key])hi=Math.min(key==='rubric'?100:1,hi);
  }
  return {position:v=>100*(v-lo)/(hi-lo),tick:i=>{
    const v=lo+(hi-lo)*i/4;
    if(resources[key])return v>=1e3?compactCost(v):+v.toFixed(3);
    return key==='accuracy'?+(v*100).toFixed(1)+'%':+v.toFixed(key==='rubric'?1:4);
  }};
}
function scatter(rows){
  const {x,y}=board, data=rows.filter(row=>row.metrics[x].n && row.metrics[y].n);
  const controls=`<div class="axes">X ${metricSelect('x','横轴指标')} Y ${metricSelect('y','纵轴指标')}</div>`;
  const start=`<section class="panel plot"><div class="row"><h3>指标对比</h3>${controls}</div>`;
  if(!data.length)return start+'<p class="empty">没有同时具备两项分数的 Agent，请切换指标。</p></section>';
  const sx=scale(data.map(d=>d.metrics[x].mean),x), sy=scale(data.map(d=>d.metrics[y].mean),y);
  const ticks=[0,1,2,3,4].map(t=>`<span class="xt" style="left:${25*t}%">${sx.tick(t)}</span><span class="yt" style="bottom:${25*t}%">${sy.tick(t)}</span>`).join('');
  const legend=[],dots=[];
  for(const row of data){
    const {r,i,position,metrics:m}=row, active=i===state.run;
    const details=k=>`${fields[k]} ${score(k,m[k].mean)} · ${m[k].n} 题`;
    const title=esc([identity(r),details(x),details(y)].join('　'));
    const attrs=`data-run="${i}" aria-pressed="${active}" aria-label="${title}" title="${title}"`;
    const color=`--ink:${palette[i%palette.length]}`;
    dots.push(`<button ${attrs} class="dot" style="${color};left:${sx.position(m[x].mean)}%;bottom:${sy.position(m[y].mean)}%">${position}</button>`);
    legend.push(`<button ${attrs} style="${color}"><b>${position}</b>${shortAgent(row)}</button>`);
  }
  return start+`<div class="plane">${ticks}${dots.join('')}</div><div class="legend">${legend.join('')}</div>
    <p class="plotNote">每点一个 Agent，越靠右上两项得分越高。点图例可选中重叠的点。${data.length<rows.length?'缺分项已略过。':''}</p></section>`;
}

function confidenceBins(cases){
  const bins=Array.from({length:10},(_,i)=>({lo:i*10,ps:[],hits:[]}));
  for(const c of cases){
    if(c.rewards.accuracy==null||!c.probabilities)continue;
    const p=Math.max(...Object.values(c.probabilities));
    const b=bins[Math.min(9,Math.floor(p*10))];
    b.ps.push(p);b.hits.push(c.rewards.accuracy);
  }
  return bins.slice(bins.slice(0,5).some(b=>b.ps.length)?0:5).map(b=>({
    lo:b.lo,n:b.ps.length,confidence:mean(b.ps),accuracy:mean(b.hits)
  }));
}
function calibration(row,indices){
  const bins=confidenceBins(indices.map(i=>row.r.cases[i]));
  const n=bins.reduce((s,b)=>s+b.n,0);
  const head=`<section class="panel plot calibration"><div class="row"><h3>置信度与命中率</h3><span class="muted">${shortAgent(row)} · ${n} 题</span></div>`;
  if(!n)return head+'<p class="empty">暂无已结算的有效预测。</p></section>';
  const bars=bins.map(b=>{
    const label=`${b.lo}–${b.lo+10}%`;
    const title=b.n?`平均置信度 ${pct(b.confidence)} · 命中率 ${pct(b.accuracy)}`:'没有样本';
    const bar=v=>`<span style="height:${v*100}%"><b>${Math.round(v*100)}%</b></span>`;
    return `<div class="bucket" title="${title}">${b.n?bar(b.confidence)+bar(b.accuracy):'—'}
      <div>${label}<small>${b.n} 题</small></div></div>`;
  }).join('');
  return head+`<div class="barKey"><span>平均置信度</span><span>实际命中率</span></div>
    <div class="scroll"><div class="bars" style="min-width:${bins.length*64}px">${bars}</div></div>
    <p class="plotNote">按首选概率分组。绿柱低于蓝柱时，实际命中率低于预测。小样本波动较大。</p></section>`;
}

function heatmap(rows,indices){
  const k=board.heat;
  const head=`<section class="panel matrix"><div class="row"><h3>逐题热力图</h3>${metricSelect('heat','热力图指标')}</div>`;
  const values=rows.flatMap(row=>indices.map(j=>valueFor(row.r.cases[j],k))).filter(v=>v!=null);
  if(!values.length)return head+'<p class="empty">暂无该项分数，请切换指标。</p></section>';
  const ranged=k==='hybrid_log'||resources[k];
  const low=ranged?Math.min(...values):0, high=ranged?Math.max(...values):k==='rubric'?100:1;
  const binary=k==='accuracy';
  const key=binary?'<i class="yes"></i>命中<i class="no"></i>未命中<i class="tie"></i>并列':
    `${score(k,low)} <i class="ramp"></i> ${score(k,high)}`;
  const cells=rows.map(row=>{
    const label=`<button data-run="${row.i}" class="rowLabel" aria-pressed="${row.i===state.run}" title="${esc(identity(row.r))}">${shortAgent(row)}</button>`;
    return label+indices.map(j=>{
      const c=row.r.cases[j],v=valueFor(c,k);
      const unit=resources[k]?.unit, cost=c.usage?.[unit];
      const title=esc(`${identity(row.r)} · #${j+1} ${matchName(c)} · ${fields[k]} ${score(k,v)}`+(cost!=null?` · ${cost.toLocaleString()} ${unit}`:''));
      const level=v==null||high===low?0.5:(v-low)/(high-low);
      const cls=v==null?'absent':!binary?'shade':v===1?'yes':v===0?'no':'tie';
      return `<button data-owner="${row.i}" data-case="${j}" aria-label="${title}" class="${cls}" style="--level:${100*level}%">${binary&&v!=null?v===1?'✓':v===0?'×':'=':''}</button>`;
    }).join('');
  }).join('');
  return head+`<div class="matrixKey">${key}<i class="absent"></i>无分数</div>
    <div class="scroll"><div class="tiles" style="--count:${indices.length}"><span class="rowLabel">题号</span>
      ${indices.map(j=>`<span title="${esc(matchName(t0.cases[j]))}">${j+1}</span>`).join('')}${cells}</div></div>
    <p class="plotNote" id="cellHint" aria-live="polite">每列一道题。选择格子查看对应 Agent 的答卷。</p></section>`;
}
