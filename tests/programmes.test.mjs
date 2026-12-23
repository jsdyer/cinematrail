import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {clock, filterDay, prepare} from '../web/showtimes/programmes.mjs';

const edition = {
  venues: [{id:'a', name:'Cinéma de l’Est'}, {id:'b', name:'West Theatre'}],
  titles: [{id:'1', title:'Dune'}, {id:'2', title:'A short film'}],
  screenings: 4,
  programmes: [['a',['2','1'],['23:10']], ['a',['1'],['10:00','10:00']], ['b',['2'],['12:00']]]
};

test('preserve repeated times, local hours and double bills', () => {
  const rows = prepare(edition);
  const daily = filterDay(rows);
  assert.deepEqual([daily.count,daily.films,daily.groups.length], [4,2,2]);
  assert.deepEqual(daily.groups[0].shows[0].times, ['10:00','10:00']);
  assert.equal(daily.groups[0].shows[1].title, 'A short film + Dune');
  assert.deepEqual(['00:00','12:01','23:10'].map(clock), ['12:00 am','12:01 pm','11:10 pm']);
  assert.throws(() => prepare({...edition,screenings:5}), /Incomplete/);
});

test('match all search words, accents, venue and either film in a double bill', () => {
  const rows = prepare(edition);
  assert.equal(filterDay(rows, 'EST cinema dune').count, 3);
  assert.equal(filterDay(rows, 'est', 'a', '2').count, 1);
  assert.equal(filterDay(rows, 'cinema', 'b').count, 0);
  assert.equal(filterDay(rows, '', '', '2').count, 2);
  assert.equal(filterDay(rows, '', 'a', '1').count, 3);
});

test('Langley and Halifax show the published local starts in the December 21 edition', () => {
  const data = JSON.parse(readFileSync(new URL('../web/showtimes/archive/2026-12-21.json', import.meta.url)));
  const rows = prepare(data);
  for (const [place,id,count,time] of [['Langley','1003806',72,'18:50'],['Halifax','1003775',74,'18:30']]) {
    const selected = filterDay(rows,place,id);
    assert.equal(selected.count,count);
    assert.ok(selected.groups[0].shows.some(s => s.title.includes('Dune') && s.times.includes(time)));
  }
});
