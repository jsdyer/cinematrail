import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {choose, update, matches, pairLink, filmingLink, observation} from '../web/model.mjs';

const data = JSON.parse(readFileSync(new URL('../web/venues.json', import.meta.url)));
const row = id => data.venues.find(v => v.id === id);
const ids = filters => matches(data.venues, filters).map(v => v.id);

test('season notices stay separate from former drive-ins', () => {
  assert.deepEqual(ids({kind:'Drive-in', province:'BC', status:'former'}), ['twilight']);
  assert.ok(!row('twilight').schedule);
  assert.ok(ids({kind:'Drive-in', status:'seasonal'}).includes('starlight'));
  assert.equal(row('twilight').history.at(-1)[0], 2024);
  assert.match(row('oxford').record, /cineplex\.com.+PDF$/);
  assert.equal(row('oxford').history.at(-1)[0], 2017);
  for (const venue of data.venues) assert.equal(Boolean(venue.schedule), venue.status !== 'former');
});

test('case, accent, apostrophe and hyphen folding across fields', () => {
  assert.ok(ids({search:'MONTREAL    cinema'}).includes('beaubien'));
  assert.ok(ids({search:"Kings Annapolis"}).includes('kings'));
  assert.ok(ids({search:"Drive in Shediac"}).includes('neptune'));
  assert.ok(ids({search:'Titanic 1937'}).includes('oxford'));
  assert.equal(ids({search:'Titanic',status:'seasonal'}).length, 0);
});

test('every configured pair can be shared, swapped and reopened without search text', () => {
  for (const [,a,b] of data.pairs) {
    const query = new URL(pairLink({a,b,search:'Toronto'}), 'https://coolcode.ca/cinematrail/').searchParams;
    assert.equal(query.has('search'), false);
    assert.deepEqual(choose(query, data), {a,b});
    assert.deepEqual(update({a,b},'a',b), {a:b,b:a});
    assert.deepEqual(update({a,b},'b',a), {a:b,b:a});
  }
  assert.match(observation(row('beaubien'),row('oxford')), /1937/);
});

test('invalid links are flagged and recover without echoing URL values', () => {
  const preset = choose(new URLSearchParams(), data);
  for (const pair of ['a=broken&b=valley','a=fox&b=fox','a=revue','b=']) {
    assert.deepEqual(choose(new URLSearchParams(pair),data), {...preset,warning:true});
  }
});

test('Screen Places links carry public region and optional record only', () => {
  assert.equal(filmingLink(row('twilight').related),
    'https://coolcode.ca/screenplaces/?region=vancouver&record=Q117210102%40Q923243');
  assert.equal(filmingLink(row('starlight').related), 'https://coolcode.ca/screenplaces/?region=okanagan');
});

test('an additional venue is searchable without changing defaults', () => {
  const added = {...row('barber'), id:'sample', city:'Example Bay',province:'YT'};
  const extended = {...data,venues:[...data.venues,added]};
  assert.deepEqual(matches(extended.venues,{search:'Example',province:'YT'}), [added]);
  assert.deepEqual(choose(new URLSearchParams('a=sample&b=barber'),extended), {a:'sample', b:'barber'});
});
