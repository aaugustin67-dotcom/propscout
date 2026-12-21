/* PropScout NBA: basketball config + overrides on top of the shared app.js (loaded first). */
'use strict';
S.SPORT='nba'; S.POS_LIST=['G','F','C']; S.SKILL=null;
S.slateLabel = () => { const d=[...new Set(S.slate.map(g=>g.date))]; return d.length>1?'Today & tomorrow':'Today'; };
for(const k of Object.keys(MK)) delete MK[k];
Object.assign(MK, {
  points:   {label:'Points', short:'PTS', pos:['G','F','C'], dvp:null, f:g=>g.pts, alt:[-3,-1,1,3], book:true},
  two_pm:   {label:'2-Pointers Made', short:'2PM', pos:['G','F','C'], dvp:null, f:g=>g.two_pm, alt:[-1,1], book:true},
  pra:      {label:'Pts+Reb+Ast', short:'PRA', pos:['G','F','C'], dvp:null, f:g=>g.pra, alt:[-3,-1,1,3]},
  pr:       {label:'Pts+Reb', short:'PR', pos:['G','F','C'], dvp:null, f:g=>g.pr, alt:[-3,-1,1,3]},
  pa:       {label:'Pts+Ast', short:'PA', pos:['G','F','C'], dvp:null, f:g=>g.pa, alt:[-3,-1,1,3]},
  rebounds: {label:'Rebounds', short:'REB', pos:['G','F','C'], dvp:null, f:g=>g.reb, alt:[-2,-1,1,2], book:true},
  assists:  {label:'Assists', short:'AST', pos:['G','F','C'], dvp:null, f:g=>g.ast, alt:[-2,-1,1,2], book:true},
  three_pm: {label:'3-Pointers Made', short:'3PM', pos:['G','F','C'], dvp:null, f:g=>g.tpm, alt:[-1,1]},
});
BOARD_MK.splice(0, BOARD_MK.length, 'points','two_pm','rebounds','assists','pra','pr','pa','three_pm');
for(const k of Object.keys(VOL)) delete VOL[k];
Object.assign(VOL, {points:p=>p.min>=20, two_pm:p=>p.min>=20&&p.two_pm>=1, pra:p=>p.min>=20, pr:p=>p.min>=20, pa:p=>p.min>=20,
  rebounds:p=>p.min>=18&&p.reb>=2, assists:p=>p.min>=18&&p.ast>=1.5, three_pm:p=>p.min>=18&&p.tpm>=.8});
for(const k of Object.keys(PK_STAT)) delete PK_STAT[k];
Object.assign(PK_STAT, {points:'Points', two_pm:'2-Pointers Made', pra:'Pts+Reb+Ast', pr:'Pts+Reb', pa:'Pts+Ast',
  rebounds:'Rebounds', assists:'Assists', three_pm:'3-Pointers Made'});
LEAGUE_TT.nba = 112.5;
for(const k of Object.keys(KI_OWN)) delete KI_OWN[k]; for(const k of Object.keys(KI_OPP)) delete KI_OPP[k];
Object.assign(KI_OWN, {G:['G'], F:['F','C'], C:['C','F']});
Object.assign(KI_OPP, {G:['G'], F:['F','C'], C:['C','F']});

/* No key-injury score adjustment for NBA: the free ESPN injury feed has no role or usage
   weighting. Own injuries (Out / Day-To-Day) still show as pills, and Out players are excluded. */
function keyInj(pid){ return (_ki[pid] ??= {own:[], opp:[], pts:0, notes:[], self:0}); }
function kiPanel(){ return ''; }

async function load(){
  const [stats, games, inj, props, hist, status, picks] = await Promise.all([
    getJSON('stats.json'), getJSON('games.json'), getJSON('injuries.json',{items:[]}),
    getJSON('props.json',{lines:[]}), getJSON('line_history.json',{}), getJSON('status.json',{}),
    getJSON('picks.json',{entries:[],summary:{}})]);
  Object.assign(S,{stats,games,inj,props,hist,status,picks});
  S.cats = await getJSON('results.json',{cats:{}}); S.snaps = {};
  S.splits = await getJSON('splits.json',{games:[]}); S.splitBy={}; for(const g of S.splits.games||[]) S.splitBy[g.away+'@'+g.home] ??= g;
  S.players = stats.players;
  for(const g of games.games) S.gamesById[g.id]=g;
  const cols = stats.cols;
  for(const [pid, rows] of Object.entries(stats.logs)){
    S.logs[pid] = rows.map(r => { const o={}; cols.forEach((c,i)=>o[c]=r[i]); o.game=String(o.game); return o; });
  }
  for(const i of inj.items||[]){ S.injByName[norm(i.name)+'|'+i.team]=i; S.injByName[norm(i.name)] ??= i; (S.injByTeam[i.team] ??= []).push(i); }
  S.slate = games.upcoming || [];
  for(const g of S.slate){ if(S.slateTeam[g.home]) continue; S.slateTeam[g.home]={g,opp:g.away,home:true}; S.slateTeam[g.away]={g,opp:g.home,home:false}; }
  buildDvP(); buildLines(); buildBoard();
  S.ready = true;
}

function volume(pid){
  const season=S.stats.season, rows=(S.logs[pid]||[]).filter(g=>g.season===season), n=rows.length||1;
  const s=k=>rows.reduce((a,g)=>a+(g[k]||0),0)/n;
  return {gp:rows.length, min:s('min'), pts:s('pts'), two_pm:s('two_pm'), pra:s('pra'), pr:s('pr'), pa:s('pa'),
    reb:s('reb'), ast:s('ast'), tpm:s('tpm'), att:0, car:0, tgt:0};
}

function banner(){
  const el=$('#banner'), st=S.status||{}; let h='';
  const age = st.updated ? (Date.now()-new Date(st.updated))/3600000 : 99;
  if(age>14) h+=`<div class="banner err">NBA data is ${Math.round(age)}h old — the scheduled refresh may be failing. See the Data page.</div>`;
  if(!sessionStorage.ps_nba_nob) h+=`<div class="banner">This site has no Dabble NBA feed and no free NBA player-prop feed, so every NBA line is a <b>model line</b> (the .5 line that splits his last 10 games ~50/50) and no book odds are shown. NFL is the only sport with Dabble props here. Recent form, matchup and minutes drive the ranking. <button class="btn" style="margin-left:6px" onclick="this.parentNode.remove();sessionStorage.ps_nba_nob=1">Dismiss</button></div>`;
  el.innerHTML=h;
}

function booksPanel(pid, m){
  return `<h2>Sportsbook odds</h2><div class="card small mut">This site has no Dabble NBA feed and no free NBA player-prop feed, so this prop has no book odds. The line is a <b>model line</b>: the .5 line closest to a 50/50 split of his last 10 games (${modelLine(pid, m)}).</div>`;
}

function teammatePanel(pid){
  const p=S.players[pid], season=S.stats.season;
  const mates=Object.values(S.players).filter(t=>t.team===p.team && t.id!==pid).map(t=>({t, v:volume(t.id), inj:injuryOf(t)}))
    .filter(x=>x.v.gp>=2).sort((a,b)=>b.v.min-a.v.min).slice(0,12);
  if(!mates.length) return '';
  return `<h2>Teammate out filter</h2><div class="card"><p class="small mut" style="margin-top:0">Recalculate hit rates using only games where the selected teammate(s) did not play. Sorted by minutes per game. Uses ${season-1}-${String(season).slice(2)} games.</p>
   <div class="chips">${mates.map(x=>`<button class="btn ${PS.without.includes(x.t.id)?'on':''}" data-without="${x.t.id}">${esc(x.t.name)} <span class="mut">${x.t.pos} ${r1(x.v.min)} mpg</span>${x.inj?` <span class="pill ${BAD_STATUS.test(x.inj.status)?'r':'a'}">${esc(x.inj.status)}</span>`:''}</button>`).join('')}</div></div>`;
}

function gameLog(a,p){
  const f=MK[a.m].f, season=S.stats.season;
  const cols=[['min','MIN'],['pts','PTS'],['two_pm','2PM'],['reb','REB'],['ast','AST'],['pra','PRA'],
    ['fgm','FGM'],['fga','FGA'],['tpm','3PM'],['tpa','3PA'],['ftm','FTM'],['fta','FTA'],['stl','STL'],['blk','BLK'],['to','TO']];
  const seasons=[...new Set(a.games.map(g=>g.season))].sort((x,y)=>y-x);
  const G=[...a.games].reverse().filter(g=>GL.season==='all'||g.season===+GL.season);
  let hits=0,n=0;
  const rows=G.map(g=>{const v=f(g), hit=a.side>0?v>a.line:v<a.line, push=v===a.line, gm=S.gamesById[g.game];
    if(!push){n++; if(hit) hits++;}
    let res=''; if(gm&&gm.hs!=null){const my=g.team===gm.home?gm.hs:gm.as, th=g.team===gm.home?gm.as:gm.hs; res=`<span class="${my>th?'wl-w':my<th?'wl-l':''}">${my>th?'W':my<th?'L':'T'}</span> ${my}-${th}`;}
    const dt=g.date?new Date(g.date+'T12:00:00').toLocaleDateString('en-US',{month:'numeric',day:'numeric'}):'';
    return `<tr class="${push?'push':hit?'hit':'miss'}"><td>${dt}</td>
      <td>${g.home===1?'vs':'@'} <b>${g.opp}</b>${g.team!==p.team?`<div class="small mut">w/ ${g.team}</div>`:''}</td><td>${res}</td>
      ${cols.map(([c])=>`<td>${g[c]??'–'}</td>`).join('')}<td class="res"><b>${v}</b> ${push?'P':hit?'✓':'✗'}</td></tr>`;}).join('');
  return `<h2 id="gamelog">Game log — every game</h2>
   <div class="row small" style="flex-wrap:wrap;gap:8px;margin-bottom:8px"><div class="seg" id="glseason">${[['all','All'],...seasons.map(x=>[String(x),`${x-1}-${String(x).slice(2)}`])].map(([k,l])=>`<button data-gl="${k}" class="${String(GL.season)===k?'on':''}">${l}</button>`).join('')}</div>
    <span class="mut">${MK[a.m].label} ${a.side>0?'over':'under'} ${a.line}: <b style="color:var(--text)">${hits}/${n}</b> (${n?Math.round(hits/n*100):0}%) in ${G.length} games · green = hit, red = miss · 2PM = 2-pointers made</span></div>
   <div class="tbl"><table class="glog"><tr><th>Date</th><th>Opp</th><th>Result</th>${cols.map(c=>`<th>${c[1]}</th>`).join('')}<th>${MK[a.m].short} vs ${a.line}</th></tr>${rows||'<tr><td colspan="20" class="mut">No games</td></tr>'}</table></div>`;
}

function statLine(g, p, m){
  const n=x=>x??0;
  return [['Box score', `${n(g.min)} MIN · ${n(g.pts)} PTS · ${n(g.reb)} REB · ${n(g.ast)} AST · ${n(g.stl)} STL · ${n(g.blk)} BLK · ${n(g.to)} TO`],
          ['Shooting', `${n(g.fgm)}/${n(g.fga)} FG · ${n(g.tpm)}/${n(g.tpa)} 3PT · ${n(g.ftm)}/${n(g.fta)} FT · ${n(g.pf)} PF`]];
}

function viewData(){
  const st=S.status||{};
  return `<h1>Data status · NBA</h1>
  <div class="kv"><div><span>Last refresh</span><b style="font-size:14px">${fmtDT(st.updated)}</b><span>${ago(st.updated)}</span></div>
  <div><span>Season</span><b>${st.seasonLabel||'–'}</b></div><div><span>Players</span><b>${st.players||'–'}</b></div><div><span>Game rows</span><b>${st.rows||'–'}</b></div>
  <div><span>Games on slate</span><b>${st.upcoming??'–'}</b></div><div><span>Games stored</span><b>${st.games||'–'}</b></div></div>
  <h2>Last run log</h2><div class="tbl"><table><tr><th>Source</th><th>Status</th><th>Message</th></tr>${(st.log||[]).map(l=>`<tr><td>${esc(l.source)}</td><td><span class="pill ${l.status==='ok'?'g':l.status==='error'?'r':'a'}">${esc(l.status)}</span></td><td style="text-align:left;white-space:normal">${esc(l.message)}</td></tr>`).join('')}</table></div>
  <h2>Sources</h2><div class="card small">
   <p><b>Stats, schedule, injuries</b> — ESPN public NBA API (scoreboard, summary?event=, teams, schedule, injuries): points, 2-pointers made (FGM − 3PM), rebounds, assists, PRA/PR/PA for ${(st.season||2027)-1}-${String(st.season||2027).slice(2)}, plus every team's schedule and injury report.</p>
   <p><b>Prop lines</b> — no Dabble NBA feed and no free NBA player-prop feed is loaded, so every NBA line is a <b>model line</b> (the .5 line closest to a 50/50 split of his last 10 games). No book odds are shown for NBA. Dabble props are loaded for NFL only.</p>
   <p><b>Top 10 &amp; tracker</b> — <code>scripts/fetch_slates.py</code> ranks the NBA categories (2-Pointers Made, Points, Combo Unders; combo overs and assists are excluded) from recent form and ESPN box scores, and <code>scripts/grade_suggestions.py</code> grades them from final box scores. Game-total over/under money share comes from Action Network's public betting feed.</p>
   <p><b>Refresh schedule</b> — 7 AM, 1 PM and 6 PM ET daily, plus the 6 AM ET grading run.</p></div>`;
}

function viewCategories(){
  return `<h1>Category hit rates</h1>
  <p class="sub">NBA · no graded NBA market lines are stored yet, because no free NBA player-prop feed is used.</p>
  <div class="empty card">NBA picks are graded from final box scores in the <a href="#/tracker">Suggestion Tracker</a>, and the NBA Top 10 sits on the <a href="#/top-picks">Top 10</a> page.</div>`;
}

Object.assign(DS, {pos:'G', sort:'points', dir:-1, mode:'def'});

/* Rest: NBA back-to-backs (own −0.06, opponent +0.05). */
S.matchRest = (a,p) => {
  const st=S.slateTeam[p.team]; if(!st) return null;
  if(!S._bdays){ S._bdays={}; for(const g of S.games.games){ (S._bdays[g.home]??=new Set()).add(g.date); (S._bdays[g.away]??=new Set()).add(g.date); } }
  const prev=date=>{ const d=new Date(date+'T12:00:00Z'); d.setUTCDate(d.getUTCDate()-1); return d.toISOString().slice(0,10); };
  const own=S._bdays[p.team]?.has(prev(st.g.date)), opp=S._bdays[st.opp]?.has(prev(st.g.date));
  if(!own && !opp) return null;
  let adj=0, t=[]; if(own){ adj-=.06; t.push(`${p.team} on a back-to-back`); }
  if(opp){ adj+=.05; t.push(`${st.opp} on a back-to-back`); }
  return {adj, txt:t.join(', ')};
};

const _viewHome = viewHome;
viewHome = () => _viewHome().replace(/(<details class="card small" style="margin-bottom:14px">)[\s\S]*?(<\/details>)/,
  `$1<summary style="cursor:pointer;font-weight:700">How the score works</summary>
   <p class="mut">Score (0–100) = 18% last-10 hit rate + 14% last-5 + 11% season + 6% head-to-head vs this opponent (season rate if fewer than 2 meetings) + 11% cushion (last-10 average vs the line) + 30% matchup (graded A–F: defense vs position season 35% and recent 20%, pace / volume 10%, plus rest for back-to-backs) + 10% category base rate. Every input is listed in each pick's reasons. No injury adjustment is applied because the free ESPN injury report has no role or usage weighting. Players listed Out and games already started are excluded. Every line is a <b>model line</b> (the .5 line closest to a 50/50 split of his last 10 games): this site has no Dabble NBA feed and no free NBA player-prop feed, so no book odds are shown. Max two props per player.</p>$2`);
