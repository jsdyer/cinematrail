import {dollars, season, pair, change, comparison} from './model.mjs';
const $=id=>document.getElementById(id);
const tag=(name,text)=>{
  const node=document.createElement(name);
  if(text!==undefined)node.textContent=text;
  return node;
};
const params=new URLSearchParams(location.hash.slice(1));
let venue=params.get('venue')==='indoor'?'indoor':'outdoor';
let metric=params.get('metric')==='people'?'people':'cents';
let torn=params.get('torn')==='yes';
const labels={indoor:'Movie theatres',outdoor:'Drive-ins'};
let data;
const count=n=>n.toLocaleString('en-CA');
const valid=()=>$('cash').value!=='' && $('cash').validity.valid;

function render() {
  const y=$('season').value, record=data[y], current=record[venue], cost=pair(current);
  const cash=Math.round($('cash').valueAsNumber*100);
  const unavailable=cost===null;
  if(unavailable || !valid()) torn=false;
  for(const id in labels) $(id).setAttribute('aria-pressed',String(venue===id));
  $('prices').setAttribute('aria-pressed',String(metric==='cents'));
  $('attendance').setAttribute('aria-pressed',String(metric==='people'));
  document.querySelector('.tickets').classList.toggle('torn',torn);
  for(const el of document.querySelectorAll('.tickets b')) el.textContent=torn?dollars(current.cents[0]):unavailable?'—':'?';
  $('tear').disabled=unavailable||!valid();
  $('tear').textContent=torn?'Play another season ↻':'Tear off two tickets ↓';
  const verdict=$('verdict');
  verdict.replaceChildren();
  if(unavailable) verdict.textContent='Box office closed for this round. The survey has a gap in '+season(y)+'. Pick another season.';
  else if(!valid()) verdict.textContent='Enter a budget from $0 to $99,999 with up to two decimals.';
  else if(torn){
    const balance=change(cash,current);
    const other=venue==='indoor'?'outdoor':'indoor';
    verdict.append(tag('strong',balance===0?'Exact change!':balance>0?dollars(balance)+' left over':dollars(-balance)+' short'),
      tag('p',labels[venue]+' · '+season(y)+' · '+dollars(current.cents[0])+' × 2 = '+dollars(cost)+'. '+labels[other]+' averaged '+dollars(pair(record[other]))+' for two.'));
  }
  drawHistory(y);
  $('evidence').textContent='21100142.csv · Canada · '+y+' · '+Object.entries(record).map(([id,r])=>{
    const notes=['cents','people'].map(k=>{
      const [v,vector,row]=r[k];
      const text=v===null?'unavailable':k==='cents'?dollars(v):count(v/1000)+' thousand';
      return (k==='cents'?'Average ticket prices':'Paid admissions')+' '+text+' ('+vector+', row '+row+')';
    });
    return labels[id]+' — '+notes.join(', ')+'.';
  }).join(' ');
  history.replaceState(null,'','#'+new URLSearchParams({season:y,venue,cash:valid()?cash:1500,metric,torn:torn?'yes':'no'}));
}
function drawHistory(y){
  const {series,max}=comparison(data,metric);
  const attendance=metric==='people';
  $('history').replaceChildren();
  $('legend').replaceChildren(tag('b','Movie theatres above'),' · ',tag('b','Drive-ins below'),
    attendance?' · paid admissions. We multiply the published thousands by 1,000.':' · total price for two, CAD.',' Choose a season for its records.');
  for(const [year,a,b] of series){
    const btn=tag('button');
    btn.append(tag('strong',season(year)));
    btn.setAttribute('aria-pressed',String(y===year));
    if(a===null)btn.append('Survey gap');
    else for(const n of [a,b]){
      const bar=tag('i'), line=tag('span');
      const text=attendance?count(n):dollars(n);
      bar.style.width=(100*n/max)+'%';
      line.append(bar,text);
      btn.append(line);
    }
    btn.onclick=()=>{ $('season').value=year; torn=true; render(); $('season').focus(); };
    $('history').append(btn);
  }
}
function next(){
  const years=Object.keys(data).filter(y=>y!==$('season').value&&pair(data[y][venue])!==null);
  $('season').value=years[Math.floor(Math.random()*years.length)];
  torn=false;render();
}
fetch('./survey.json').then(r=>r.json()).then(db=>{
  data=db;
  for(const y of Object.keys(data)) $('season').add(new Option(season(y),y));
  $('season').value=Object.hasOwn(data,params.get('season'))?params.get('season'):'2003/2004';
  const budget=Number(params.get('cash'));
  if(params.has('cash')&&Number.isInteger(budget)&&budget>=0&&budget<=9999900) $('cash').value=(budget/100).toFixed(2);
  for(const id in labels) $(id).onclick=()=>{venue=id;torn=false;render();};
  $('season').onchange=$('cash').oninput=()=>{torn=false;render();};
  $('prices').onclick=()=>{metric='cents';render();};
  $('attendance').onclick=()=>{metric='people';render();};
  $('random').onclick=next;
  $('tear').onclick=()=>{if(torn)return next();torn=true;render();};
  render();
  $('game').disabled=false;
  $('game').setAttribute('aria-busy','false');
}).catch(()=>{$('game').setAttribute('aria-busy','false');$('error').textContent='Could not load the archived survey. Try the linked source below.';});
