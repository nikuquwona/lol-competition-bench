'use strict';

// Row IDs always refer to the original run. Reordering runs would break replay links.
const board={sort:'brier_reward',ascending:false,x:'brier_reward',y:'rubric',heat:'accuracy'};
const valueFor=(c,k)=>k==='rubric'?c.review?.rubric:c.rewards[k];
const mean=xs=>xs.length?xs.reduce((a,b)=>a+b,0)/xs.length:null;
function boardData(runs,common,sort,ascending){
  const rows=runs.map((r,i)=>({r,i,metrics:{...r.metrics},model:model(r),harness:harness(r),atif:r.cases.filter(available).length}));
  const indices={}, comparable={};
  for(const k of Object.keys(fields)){
    // The common set can differ across metrics. Reuse the same indices for the charts.
    const shared=j=>runs.every(r=>valueFor(r.cases[j],k)!=null);
    indices[k]=runs[0].cases.map((_,j)=>j).filter(j=>!common||shared(j));
    if(common)for(const row of rows){
      const xs=indices[k].map(j=>valueFor(row.r.cases[j],k));
      row.metrics[k]={mean:mean(xs),n:xs.length};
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
  return {rows,indices,comparable};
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
  const {rows,indices,comparable}=boardData(runs,state.common,board.sort,board.ascending);
  const columns={model:'模型',harness:'Harness',...fields,atif:'ATIF'};
  const notes={accuracy:'已结算',brier_reward:'已结算',hybrid_log:'含市场参考',rubric:'分析简报',atif:'轨迹覆盖'};
  const direction=board.ascending?'ascending':'descending';
  const headers=Object.entries(columns).map(([k,name])=>{
    const active=k===board.sort && rows.length>1;
    const label=name+(notes[k]?`<small>${notes[k]}</small>`:'');
    if(rows.length===1)return `<th scope="col">${label}</th>`;
    return `<th scope="col" ${active?'aria-sort="'+direction+'"':''}><button data-sort="${k}" id="sort-${k}">
      ${icon(active?'sort':'sortable',14)}<span>${label}</span></button></th>`;
  }).join('');
  const mobile=rows.length>1?`<div class="phoneSort">排序 ${select('sortBy','排序依据',Object.entries(columns),board.sort)}
    <button data-sort="${board.sort}" id="reverseSort" aria-label="切换排序方向" class="${direction}">${icon('sort',15)}${board.ascending?'升序':'降序'}</button></div>`:'';
  const body=rows.map(({r,i,model,harness,metrics,atif,position})=>{
    const n=r.cases.length, baseline=!r.model;
    const cells=Object.entries(fields).map(([k,label])=>{
      const m=metrics[k];
      const lead=k!=='rubric' && m.n && comparable[k] && rows.length>1 && rows.every(other=>other.r===r||other.metrics[k].mean<m.mean);
      return `<td data-label="${k==='brier_reward'?'Brier':label}" class="number ${lead?'lead':''}">${score(k,m.mean)}<span class="tiny">${m.n} 题${k==='rubric'?' · 未校准':''}</span></td>`;
    }).join('');
    return `<tr data-agent="${i}" class="${state.run===i?'active':''}">
      <td><button class="identity" aria-pressed="${state.run===i}"><span class="mark" style="--ink:${palette[i%palette.length]}">${position}</span><b>${esc(model)}</b>${baseline?'<span class="badge">基线</span>':''}</button></td>
      <td class="engine">${esc(harness)}<div class="muted">交卷 ${r.cases.filter(c=>!c.failure).length} / ${n}</div></td>${cells}<td>${atif} / ${n}</td></tr>`;
  }).join('');
  const current=rows.find(row=>row.i===state.run);
  return `<section class="panel board ${board.sort==='atif'?'showAtif':''}">${mobile}<div class="scroll">
    <table><thead><tr>${headers}</tr></thead><tbody>${body}</tbody></table></div></section>
    <div class="plots">${rows.length>1?scatter(rows):''}${calibration(current,indices.accuracy)}</div>
    ${heatmap(rows,indices[board.heat])}`;
}

const metricSelect=(axis,label)=>select('axis-'+axis,label,Object.entries(fields),board[axis],axis);
const palette=['#0f837a','#595bb3','#b56a24','#326dba','#bc5271','#53823b'];
function shortAgent(row){
  return esc(runs.some(r=>r!==row.r && toolName(r)===toolName(row.r))?identity(row.r):toolName(row.r));
}
function scale(values,key){
  let lo=Math.min(...values),hi=Math.max(...values);
  const pad=hi===lo?(key==='rubric'?5:0.05):(hi-lo)*0.13;
  lo-=pad;hi+=pad;
  if(key==='hybrid_log')hi=Math.min(0,hi);
  else {lo=Math.max(0,lo);hi=Math.min(key==='rubric'?100:1,hi)}
  return {position:v=>100*(v-lo)/(hi-lo),tick:i=>{
    const v=lo+(hi-lo)*i/4;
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
  const low=k==='hybrid_log'?Math.min(...values):0, high=k==='rubric'?100:k==='hybrid_log'?Math.max(...values):1;
  const binary=k==='accuracy';
  const key=binary?'<i class="yes"></i>命中<i class="no"></i>未命中<i class="tie"></i>并列':
    `${score(k,low)} <i class="ramp"></i> ${score(k,high)}`;
  const cells=rows.map(row=>{
    const label=`<button data-run="${row.i}" class="rowLabel" aria-pressed="${row.i===state.run}" title="${esc(identity(row.r))}">${shortAgent(row)}</button>`;
    return label+indices.map(j=>{
      const c=row.r.cases[j],v=valueFor(c,k);
      const title=esc(`${identity(row.r)} · #${j+1} ${matchName(c)} · ${fields[k]} ${score(k,v)}`);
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
