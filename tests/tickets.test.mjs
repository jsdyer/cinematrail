import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pair, change, comparison} from '../web/box-office/model.mjs';
const data=JSON.parse(readFileSync(new URL('../web/box-office/survey.json',import.meta.url)));
test('nominal cents produce exact change and preserve the gap',()=>{
  const y=data['2003/2004'];
  assert.equal(change(1500,y.indoor),10);
  assert.equal(change(1500,y.outdoor),-8);
  assert.equal(change(1508,y.outdoor),0);
  assert.equal(change(1500,data['2001/2002'].indoor),null);
  assert.equal(pair(data['2004/2005'].outdoor),1404);
  assert.equal(comparison(data,'people').max,123815000);
});
