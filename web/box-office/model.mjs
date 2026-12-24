export const dollars = cents => (cents/100).toLocaleString('en-CA',{style:'currency', currency:'CAD'});
export const season = year => year.slice(0,4)+'–'+year.slice(-2);
export const pair = item => item.cents[0] === null ? null : item.cents[0]*2;
export const change = (cash,item) => pair(item)===null ? null : cash-pair(item);
export function comparison(data, metric) {
  const series=Object.entries(data).map(([year,record])=>[year,...['indoor','outdoor'].map(k=>metric==='cents'? pair(record[k]):record[k].people[0])]);
  return {series,max: Math.max(...series.flatMap(s=>s.slice(1)))};
}
