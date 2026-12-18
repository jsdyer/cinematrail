export const statuses = {
  programme: 'Film programme', seasonal: 'Seasonal', former: 'Former cinema'
};

function words(text) {
  return text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()
    .replace(/['’]/g, '').replace(/[^a-z0-9]+/g, ' ').trim();
}

export function matches(venues, filters) {
  const terms = words(filters.search || '').split(' ');
  return venues.filter(venue => {
    if (['status', 'kind', 'province'].some(key => filters[key] && venue[key] !== filters[key])) return false;
    const {name, city, province, site, kind, history, note, status} = venue;
    const fields = words([name, city, province, site, kind, statuses[status], ...history.flat(), note].join(' '));
    return terms.every(term => fields.includes(term));
  });
}

export function choose(params, data) {
  const {venues, pairs} = data;
  const a = params.get('a'), b = params.get('b');
  const [, first, second] = pairs[0];
  if (a == null && b == null) return {a:first, b:second};
  if (a !== b && [a, b].every(id => venues.some(v => v.id === id))) return {a, b};
  return {a:first, b:second, warning:true};
}

export function update(pair, slot, id) {
  const other = slot === 'a' ? 'b' : 'a';
  return {[slot]:id, [other]:pair[other] === id ? pair[slot] : pair[other]};
}

export function pairLink({a, b}) {
  return './?' + new URLSearchParams({a, b});
}

export function filmingLink([, region, record]) {
  const url = new URL('https://coolcode.ca/screenplaces/');
  url.searchParams.set('region', region);
  if (record) url.searchParams.set('record', record);
  return url.href;
}

export function observation(first, second) {
  const years = second.history.map(([year]) => year);
  const shared = [...new Set(first.history.map(([year]) => year).filter(year => years.includes(year)))];
  return shared.length ? 'Both timelines have entries in ' + shared.join(' and ') + '.'
    : 'Dates mark selected events. Each timeline links to its source.';
}
