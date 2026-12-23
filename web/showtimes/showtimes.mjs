const $=id=>document.getElementById(id), fmt=n=>n.toLocaleString('en-CA');
const el=(tag,value,cls)=>{const n=document.createElement(tag);if(value!==undefined)n.textContent=value;if(cls)n.className=cls;return n};
const get=async p=>{const r=await fetch(p);if(!r.ok)throw Error('Unavailable');return r.json()};
const option=(select,value,label)=>select.append(new Option(label,value));
const safeLink=(a,url)=>{try{const u=new URL(url);if(u.protocol==='https:'&&!u.username&&!u.password){a.href=u.href;return true}}catch{}return false};
function tab(archive){$('now').hidden=archive;$('archive').hidden=!archive;$('now-tab').setAttribute('aria-pressed',!archive);$('archive-tab').setAttribute('aria-pressed',archive);history.replaceState(null,'',archive?'#trends':'#now')}
$('now-tab').onclick=()=>tab(false);$('archive-tab').onclick=()=>tab(true);tab(location.hash==='#trends');
async function live(){
 try{
 const x=await get('./live.json');
 const stale=x.captured_at && Date.now()-Date.parse(x.captured_at)>5*86400000;
 const future=x.showtimes.filter(s=>Date.parse(s.startsAt)>Date.now());
 $('live-status').textContent=x.captured_at?`Saved ${new Date(x.captured_at).toLocaleString('en-CA',{timeZone:'America/Toronto'})} Ottawa time · ${x.from} to ${x.through}${stale?' · Older capture; double-check all listings.':''}`:'The first scheduled capture has not arrived yet. The Canadian archive is available separately.';
 for(const d of [...new Set(future.map(s=>s.startsAt.slice(0,10)))].sort())option($('live-day'),d,d);
 for(const [id,name] of [...new Map(future.map(s=>[s.cinemaId,s.cinema])).entries()].sort((a,b)=>a[1].localeCompare(b[1])))option($('live-venue'),id,name);
 const render=()=>{
 const q=$('live-search').value.trim().toLocaleLowerCase(), d=$('live-day').value,v=$('live-venue').value;
 const chosen=future.filter(s=>(!d||s.startsAt.startsWith(d))&&(!v||s.cinemaId===v)&&[s.cinema,...s.titles].join(' ').toLocaleLowerCase().includes(q));
 $('live-count').textContent=`${fmt(chosen.length)} listed screenings${chosen.length>200?' · first 200 shown; narrow the search':''}`;
 $('listings').replaceChildren();
 for(const s of chosen.slice(0,200)){const a=el('article',undefined,'listing');a.append(el('h3',s.titles.join(' + ')),el('p',s.cinema),el('p',new Date(s.startsAt).toLocaleTimeString('en-CA',{timeZone:'America/Toronto',hour:'numeric',minute:'2-digit'})));
 const link=el('a','Check cinema / tickets →');if(safeLink(link,s.booking))a.append(link);$('listings').append(a)}
 if(!chosen.length)$('listings').append(el('p',x.captured_at?'No upcoming matches in this saved capture. Try another date or the cinema’s own website.':'Check back after a successful refresh.'));
 };for(const id of ['live-day','live-search','live-venue'])$(id).addEventListener('input',render);render()
 }catch{$('live-status').textContent='The listing snapshot could not be loaded. Try the archive or the venue calendar.'}
}
function ranked(id,rows,key){const host=$(id);host.replaceChildren();const max=rows[0]?.count||1;for(const r of rows.slice(0,12)){const a=el('div',undefined,'rank'),b=el('span');b.append(el('b',r[key]+(r.year?' ('+r.year+')':'')),el('span',fmt(r.count)));const bar=el('div',undefined,'track'),i=el('i');i.style.width=100*r.count/max+'%';bar.append(i);a.append(b,bar);host.append(a)}}
function bar(host,label,value,max,click,active){const b=el(click?'button':'div',undefined,'day-cell');if(click){b.type='button';b.onclick=click;b.setAttribute('aria-pressed',active)}const col=el('div',undefined,'column');col.style.height=65*value/Math.max(1,max)+'px';b.append(el('span',fmt(value)),col,el('small',label));host.append(b)}
async function archive(){
 try{
 const x=await get('./archive-index.json'), days=x.days;
 $('archive-status').textContent=`${days.length} available daily editions · ${days[0].date} to ${days.at(-1).date}`;
 for(const d of [...days].reverse())option($('archive-day'),d.date,d.date);
 let sequence=0;
 async function render(){const seq=++sequence,day=$('archive-day').value;try{const d=await get('./archive/'+day+'.json');if(seq!==sequence)return;
 $('stats').replaceChildren();for(const [label,n] of [['Unique screenings',d.screenings],['Listed cinemas',d.cinemas],['Distinct films',d.films]]){const a=el('article');a.append(el('strong',fmt(n)),el('span',label));$('stats').append(a)}
 const recent=days.slice(-28);$('daily-chart').replaceChildren();const max=Math.max(...recent.map(d=>d.screenings));for(const v of recent)bar($('daily-chart'),v.date.slice(5),v.screenings,max,()=>{$('archive-day').value=v.date;render()},v.date===day);
 ranked('films',d.titles,'title');ranked('venues',d.venues,'name');$('hours').replaceChildren();
 const hours=Array.from({length:24},(_,h)=>[String(h).padStart(2,'0'),d.hourCounts[String(h).padStart(2,'0')]||0]);for(const [h,n] of hours)bar($('hours'),h+':00',n,Math.max(...hours.map(a=>a[1])));
 safeLink($('source-file'),d.source)
 }catch{if(seq===sequence)$('archive-status').textContent='This daily edition could not be loaded.'}}
 $('archive-day').onchange=render;await render()
 }catch{$('archive-status').textContent='Archive currently unavailable.'}
}
live();archive();
