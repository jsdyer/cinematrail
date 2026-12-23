export const fold = value => value.normalize('NFD').replace(/\p{M}/gu,'').toLowerCase().replace(/[^\p{L}\p{N}]+/gu,' ').trim();
export function clock(hm) {
  const h = Number(hm.slice(0,2));
  return String(h%12 || 12) + hm.slice(2) + (h<12?' am':' pm');
}
export function prepare(d) {
  const venues = new Map(d.venues.map(v=>[v.id,v]));
  const films = new Map(d.titles.map(t=>[t.id,t]));
  let total=0;
  const rows = d.programmes.map(([venueId, ids, times])=>{
    const venue=venues.get(venueId);
    const title=ids.map(id=>films.get(id).title).join(' + ');
    total+=times.length;
    return {venue,ids,title,times,search:fold(venue.name+' '+title)};
  });
  if (total!==d.screenings) throw Error('Incomplete day');
  return rows;
}
export function filterDay(rows, query='', cinema='', film='') {
  const words=fold(query).split(' ').filter(Boolean);
  const venues=new Map(), films=new Set();
  let count=0;
  for (const row of rows) {
    if (cinema && row.venue.id!==cinema) continue;
    if (film && !row.ids.includes(film)) continue;
    if (!words.every(q=>row.search.includes(q))) continue;
    const v=row.venue;
    if (!venues.has(v.id)) venues.set(v.id,{...v,shows:[],count:0});
    const block=venues.get(v.id);
    block.shows.push(row);
    block.count+=row.times.length;
    for(const id of row.ids)films.add(id);
    count+=row.times.length;
  }
  const groups=[...venues.values()].sort((a,b)=>b.count-a.count || a.name.localeCompare(b.name,'en-CA'));
  for (const group of groups) group.shows.sort((a,b)=>a.times[0].localeCompare(b.times[0]) || a.title.localeCompare(b.title,'en-CA'));
  return {groups, films:films.size, count};
}
