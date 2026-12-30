import {prepare, filterDay, clock, fold} from './programmes.mjs';
const $=id=>document.getElementById(id), fmt=n=>n.toLocaleString('en-CA');
const el=(tag,value,cls)=>{const n=document.createElement(tag);if(value!==undefined)n.textContent=value;if(cls)n.className=cls;return n};
const get=async p=>{const r=await fetch(p);if(!r.ok)throw Error('Unavailable');return r.json()};
const option=(select,value,label)=>select.append(new Option(label,value));
const safeLink=(a,url)=>{try{const u=new URL(url);if(u.protocol==='https:'&&!u.username&&!u.password){a.href=u.href;return true}}catch{}return false};
const noun=(n,label)=>fmt(n)+' '+label+(n===1?'':'s');
const dates=iso=>new Date(iso+'T12:00:00Z').toLocaleDateString('en-CA',{weekday:'short',day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});
let archiveReady=false,liveReady=false;
const initial=new URLSearchParams(location.hash.split('?')[1]);
let selection=initial.toString();
function tab(archive){
  $('now').hidden=archive;
  $('archive').hidden=!archive;
  $('now-tab').setAttribute('aria-pressed',String(!archive));
  $('archive-tab').setAttribute('aria-pressed',String(archive));
  history.replaceState(null,'',archive?'#trends'+(selection?'?'+selection:''):'#now');
  if(archive && !archiveReady){archiveReady=true;openArchive()}
  if(!archive && !liveReady){liveReady=true;live()}
}
$('now-tab').onclick=()=>tab(false);
$('archive-tab').onclick=()=>tab(true);
function cinemaCard(block,open){
  const card=el('details',undefined,'cinema');
  card.open=open;
  const heading=el('summary');
  heading.append(el('strong',block.name),el('span',noun(block.count,'screening')));
  card.append(heading);
  for(const row of block.shows){
    const line=el('div',undefined,'film-row'), times=el('div',undefined,'times');
    for(const time of row.times) times.append(el('span',clock(time)));
    line.append(el('b',row.title),times);
    card.append(line);
  }
  return card;
}
const day=$('archive-day'),venue=$('archive-venue'),film=$('archive-film'),query=$('archive-search');
const perPage=12;
let current=[],groups=[],page=0;
function showPage(focus){
  const begin=page*perPage, visible=groups.slice(begin,begin+perPage);
  const past=$('past');
  past.replaceChildren(...visible.map((block,i)=>cinemaCard(block, i===0 || groups.length<=3 || !!film.value || !!query.value.trim())));
  if(!groups.length) past.append(el('p','No matching screenings for this date. Try a different date or clear the filters.','empty'));
  $('pager').hidden=groups.length<=perPage;
  $('prev').disabled=!page;
  $('next').disabled=begin+perPage>=groups.length;
  $('page-number').textContent=(page+1)+' / '+Math.ceil(groups.length/perPage);
  if(focus){past.focus({preventScroll:true});past.scrollIntoView({block:'start'})}
}
function filter(){
  const match=filterDay(current,query.value,venue.value,film.value);
  groups=match.groups;
  $('archive-count').textContent=[noun(match.count,'screening'),noun(groups.length,'cinema'),noun(match.films,'film')].join(' · ');
  const params=new URLSearchParams({date:day.value});
  if(venue.value)params.set('cinema',venue.value);
  if(film.value)params.set('film',film.value);
  if(query.value.trim())params.set('q',query.value.trim());
  selection=params.toString();
  $('permalink').href='#trends?'+selection;
  if(!$('archive').hidden)history.replaceState(null,'',$('permalink').href);
  page=0;
  showPage(false);
}
function resetFilters(){
  venue.value='';film.value='';query.value='';
}
function fill(select, rows, key, keep){
  select.length=1;
  for(const row of [...rows].sort((a,b)=>a[key].localeCompare(b[key],'en-CA'))){
    option(select,row.id,row[key]+(row.year?' ('+row.year+')':''));
  }
  if(keep && !rows.some(r=>r.id===keep))option(select,keep,'No listings on this date');
  select.value=keep||'';
}
function ranked(id,rows,key,select){
  const host=$(id);host.replaceChildren();
  const max=rows[0]?.count||1;
  const list=el('div');
  const draw=n=>{
    list.replaceChildren();
    for(const r of rows.slice(0,n)){
      const btn=el('button',undefined,'rank');
      btn.append(el('span',r[key]+(r.year?' ('+r.year+')':'')),el('b',fmt(r.count)));
      btn.style.setProperty('--pct',100*r.count/max+'%');
      btn.onclick=()=>{
        resetFilters();select.value=r.id;filter();$('breakdown').open=false;
        select.focus();select.scrollIntoView({block:'center'});
      };
      list.append(btn);
    }
  };
  draw(10);host.append(list);
  if(rows.length>10){
    const toggle=el('button','Show all '+fmt(rows.length),'all');
    let expanded=false;
    toggle.onclick=()=>{
      expanded=!expanded;draw(expanded?rows.length:10);
      toggle.textContent=expanded?'Show top 10':'Show all '+fmt(rows.length);
      if(!expanded)host.scrollIntoView({block:'start'});
    };
    host.append(toggle);
  }
}
function bar(host,label,value,max,click,active){
  const b=el(click?'button':'div',undefined,'day-cell');
  if(click){
    b.type='button';b.onclick=click;b.setAttribute('aria-pressed',String(active));
    b.setAttribute('aria-label',dates(label)+', '+noun(value,'screening'));
  }
  const col=el('div',undefined,'column');
  col.style.height=65*value/Math.max(1,max)+'px';
  b.append(el('span',fmt(value)),col,el('small',click?label.slice(5):label));
  host.append(b);
}
function trends(d,days){
  $('stats').replaceChildren();
  for(const [label,n] of [['Screenings',d.screenings],['Cinemas',d.cinemas],['Films',d.films]]){
    const a=el('article');a.append(el('strong',fmt(n)),el('span',label));$('stats').append(a);
  }
  const recent=days.slice(-28);
  $('daily-chart').replaceChildren();
  const max=Math.max(...recent.map(d=>d.screenings));
  for(const v of recent) bar($('daily-chart'),v.date,v.screenings,max,()=>{
    day.value=v.date;day.onchange();day.focus();day.scrollIntoView({block:'center'});
  },v.date===d.date);
  ranked('films',d.titles,'title',film);
  ranked('venues',d.venues,'name',venue);
  $('hours').replaceChildren();
  const peak=Math.max(...Object.values(d.hourCounts));
  for(let h=0;h<24;h++)bar($('hours'),clock(String(h).padStart(2,'0')+':00'),d.hourCounts[h]||0,peak);
}
async function openArchive(){
  try{
    const {days}=await get('./archive-index.json');
    const summary=noun(days.length,'day')+' · '+fmt(days.reduce((n,d)=>n+d.screenings,0))+' archived screenings · '+days[0].date+' to '+days.at(-1).date;
    for(const d of [...days].reverse())option(day,d.date,dates(d.date));
    if(days.some(d=>d.date===initial.get('date')))day.value=initial.get('date');
    query.value=(initial.get('q')||'').slice(0,100);
    let seq=0;
    async function load(keepVenue,keepFilm){
      const request=++seq, stamp=day.value;
      $('archive-status').textContent='Opening '+dates(stamp)+'…';
      $('archive-error').hidden=true;$('edition').hidden=true;
      for(const input of [venue,film,query,$('clear')])input.disabled=true;
      try{
        const d=await get('./archive/'+stamp+'.json');
        if(request!==seq)return;
        if(d.date!==stamp)throw Error('Mismatched date');
        current=prepare(d);
        fill(venue,d.venues,'name',keepVenue);
        fill(film,d.titles,'title',keepFilm);
        trends(d,days);
        safeLink($('source-file'),d.source);
        $('archive-status').textContent=summary;
        $('edition').hidden=false;
        for(const input of [venue,film,query,$('clear')])input.disabled=false;
        filter();
      }catch{
        if(request!==seq)return;
        $('archive-status').textContent=summary;
        $('archive-error').hidden=false;
        $('archive-error').textContent='This day could not be loaded. Try another date or reload this page.';
      }
    }
    day.onchange=()=>load(venue.value,film.value);
    for(const input of [query,venue,film])input.oninput=filter;
    $('clear').onclick=()=>{resetFilters();filter();query.focus()};
    $('prev').onclick=()=>{page--;showPage(true)};
    $('next').onclick=()=>{page++;showPage(true)};
    await load(initial.get('cinema'),initial.get('film'));
  }catch{$('archive-status').textContent='The archive could not be loaded. Try reloading the page.'}
}
async function live(){
  try{
    const x=await get('./live.json');
    const stale=x.captured_at && Date.now()-Date.parse(x.captured_at)>5*86400000;
    const future=x.showtimes.filter(s=>Date.parse(s.startsAt)>Date.now());
    const when=x.captured_at && new Date(x.captured_at).toLocaleString('en-CA',{timeZone:'America/Toronto'});
    $('live-status').textContent=when?'Saved '+when+' Ottawa time · '+x.from+' to '+x.through+(stale?' · Older capture. Check the cinema’s site.':''):'The first capture has not arrived yet.';
    if (!future.length) {
      // A gap in coverage cannot establish that there are no screenings in Ottawa.
      $('live-count').textContent='Upcoming listings are unavailable.';
      $('live-help').textContent='Check the cinema’s calendar for upcoming times. Choose Canada · Archive to see past screenings.';
      const status=await get('./pilot-status.json').catch(()=>null);
      const retry=Date.parse(status?.retry_after);
      if (retry>Date.now() && Date.parse(status.attempted_at)>Date.parse(x.captured_at)
          && ['insufficient_weekly_allowance','provider_rate_limited'].includes(status.state)) {
        const earliest=new Date(retry).toLocaleString('en-CA',{timeZone:'America/Toronto',dateStyle:'medium',timeStyle:'short'});
        $('live-status').textContent+=' The provider limits updates. The next check can run after '+earliest+' Ottawa time.';
      }
      return;
    }
    document.querySelector('.live-filters').hidden=false;
    const day=$('live-day'),venue=$('live-venue'),query=$('live-search'),more=$('more-live');
    option(day,'','All upcoming dates');
    for(const d of new Set(future.map(s=>s.startsAt.slice(0,10))))option(day,d,dates(d));
    const cinemas=new Map(future.map(s=>[s.cinemaId,s.cinema]));
    for(const [id,name] of [...cinemas].sort((a,b)=>a[1].localeCompare(b[1])))option(venue,id,name);
    const render=()=>{
      const q=fold(query.value);
      const chosen=future.filter(s=>Date.parse(s.startsAt)>Date.now() && s.startsAt.startsWith(day.value) && (!venue.value||s.cinemaId===venue.value) && fold([s.cinema,...s.titles].join(' ')).includes(q));
      const host=$('listings');
      host.replaceChildren();
      let shown=0;
      function draw(){
        for(const s of chosen.slice(shown,shown+40)){
          const a=el('article',undefined,'listing');
          a.append(el('h3',s.titles.join(' + ')),el('p',s.cinema),el('strong',dates(s.startsAt.slice(0,10))+' · '+clock(s.startsAt.slice(11,16))));
          const link=el('a','Check cinema / tickets →');
          if(safeLink(link,s.booking))a.append(link);
          host.append(a);
          shown++;
        }
        more.hidden=shown>=chosen.length;
        $('live-count').textContent=noun(chosen.length,'screening')+(more.hidden?' · '+fmt(shown)+' shown':'');
      }
      more.onclick=draw;
      draw();
      if(!chosen.length)host.append(el('p','No upcoming matches in this saved capture. Try another date or check the cinema’s calendar.'));
    };
    for(const input of [day,query,venue])input.oninput=render;
    render();
  }catch{$('live-status').textContent='The listings could not be loaded. Try the archive or the venue calendar.'}
}
tab(location.hash!=='#now');
