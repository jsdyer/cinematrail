import {choose, update, pairLink, filmingLink, matches, statuses, observation} from './model.mjs';

const $ = id => document.getElementById(id);
const node = (tag, text = '', className = '') => {
  const element = document.createElement(tag);
  element.textContent = text;
  element.className = className;
  return element;
};
function link(text, href, className = '') {
  const element = node('a', text, className);
  element.href = href;
  return element;
}
function action(text, fn) {
  const button = node('button', text);
  button.type = 'button';
  button.addEventListener('click', fn);
  return button;
}
function badge(row) {
  return node('span', statuses[row.status], 'badge ' + row.status);
}
function details(target, row, date) {
  const {name, city, province, kind, site, history, record, source, status, note, schedule, related} = row;
  const heading = node('div', '', 'context');
  heading.append(node('strong', city + ', ' + province), node('span', kind));
  const timeline = node('ol');
  for (const [year, event] of history) {
    const item = node('li');
    const mark = link(String(year), record);
    mark.setAttribute('aria-label', year + ' source for ' + name);
    item.append(mark, node('span', event));
    timeline.append(item);
  }
  const info = node('div', '', 'info');
  const statusLine = node('div', '', 'review');
  statusLine.append(badge(row), node('small', 'Reviewed ' + date));
  info.append(statusLine, node('p', note));
  const primary = status === 'seasonal' ? 'Check season' : 'See programme';
  if (schedule) info.append(link(primary + ' ↗︎', schedule, 'schedule'));
  const sourceLine = node('div', '', 'sources');
  sourceLine.append(link(source + ' ↗︎', record));
  if (related) sourceLine.append(link(related[0] + ' →', filmingLink(related)));
  target.replaceChildren(heading, node('h3', name), node('p', site, 'site'), info, timeline, sourceLine);
}

function start(data) {
  const {venues, reviewed, pairs} = data;
  const date = new Date(reviewed + 'T00:00:00Z').toLocaleDateString('en-GB', {
    year:'numeric', month:'short', day:'numeric', timeZone:'UTC'
  });
  const byId = new Map(venues.map(v => [v.id, v]));
  let selection = choose(new URLSearchParams(location.search), data);
  const examples = pairs.map(([label, a, b]) => {
    const button = action(label, () => {
      selection = {a,b};
      showPair();
    });
    $('examples').append(button);
    return {button,a,b};
  });
  function showPair() {
    const {a, b} = selection;
    $('feedback').textContent = '';
    $('warning').hidden = !selection.warning;
    $('a').value = a;
    $('b').value = b;
    details($('left'), byId.get(a), date);
    details($('right'), byId.get(b), date);
    $('bookmark').href = pairLink(selection);
    $('caption').textContent = observation(byId.get(a), byId.get(b));
    for (const item of examples) {
      item.button.setAttribute('aria-pressed', item.a === a && item.b === b);
    }
  }
  function pick(slot, id) {
    selection = update(selection, slot, id);
    showPair();
  }
  const catalogue = [...venues].sort((a,b) => a.name.localeCompare(b.name, 'en-CA'));
  for (const slot of ['a','b']) {
    const select = $(slot);
    for (const row of catalogue) select.add(new Option(row.name + ' · ' + row.province, row.id));
    select.addEventListener('change', () => pick(slot, select.value));
  }
  $('copy').addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText($('bookmark').href);
      $('feedback').textContent = 'Pair link copied.';
    } catch {
      $('feedback').textContent = 'Use Open pair link and copy its address.';
      $('bookmark').focus();
    }
  });
  $('print').addEventListener('click', () => window.print());
  $('scope').textContent = 'Search ' + catalogue.length + ' selected venues. Set either side of the comparison with A or B. Choosing the other side’s venue swaps them.';
  const fields = ['province', 'kind', 'status'];
  function filter() {
    const choices = Object.fromEntries([...fields, 'search'].map(id => [id, $(id).value]));
    const found = matches(catalogue, choices);
    $('count').textContent = found.length
      ? found.length + ' of ' + catalogue.length + ' venues · Reviewed ' + date
      : 'No matches in this selection. Try another term or reset the filters.';
    const list = $('list');
    list.replaceChildren();
    for (const row of found) {
      const wrap = node('div', '', 'row');
      const title = node('div');
      title.append(node('strong', row.name), node('small', row.city + ', ' + row.province + ' · ' + row.kind));
      const controls = node('div', '', 'slots');
      for (const slot of ['a','b']) {
        const button = action(slot.toUpperCase(), () => {
          pick(slot, row.id);
          $(slot).focus({preventScroll:true});
          $(slot).closest('article').scrollIntoView({block:'start'});
        });
        button.setAttribute('aria-label', 'Show ' + row.name + ' in slot ' + slot.toUpperCase());
        controls.append(button);
      }
      const path = row.schedule ? link(row.status === 'seasonal' ? 'Season ↗︎' : 'Programme ↗︎', row.schedule)
        : link('History ↗︎', row.record);
      wrap.append(title, badge(row), path, controls);
      list.append(wrap);
    }
  }
  for (const key of fields) {
    for (const value of [...new Set(venues.map(v => v[key]))].sort()) {
      $(key).add(new Option(key === 'status' ? statuses[value] : value, value));
    }
    $(key).addEventListener('change', filter);
  }
  $('search').addEventListener('input', filter);
  $('reset').addEventListener('click', () => {
    for (const id of [...fields, 'search']) $(id).value = '';
    filter();
    $('search').focus();
  });
  filter();
  showPair();
  $('pair').hidden = false;
  $('trail').hidden = false;
  $('loading').hidden = true;
  if (['#pair', '#trail', '#sources'].includes(location.hash)) $(location.hash.slice(1)).scrollIntoView();
}

$('loading').hidden = false;
fetch('./venues.json').then(response => {
  if (!response.ok) throw new Error('Venue records unavailable');
  return response.json();
}).then(start).catch(() => {
  $('loading').textContent = 'Couldn’t load the comparison. Reload the page or use the source directory below.';
  $('directory').open = true;
});
