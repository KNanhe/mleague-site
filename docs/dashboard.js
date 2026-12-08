'use strict';

const get = id => document.getElementById(id);
const isNumber = value => value !== '' && value != null && Number.isFinite(Number(value));
const scoreText = value => {
  if (!isNumber(value)) return '—';
  const points = Number(value);
  return (points > 0 ? '+' : points < 0 ? '−' : '') + Math.abs(points).toFixed(1);
};
const teamLabels = ['排名', '战队', '场次', '总积分', '顺位分布', '平均顺位', '素点', '近 5 节战绩', '月度变动', '变化'];
const playerLabels = ['排名', '选手', '场次', '总积分', '顺位分布', '平均顺位', '素点', '头衔', '月度变动', '年龄', '所属组织', '战队', '变化'];
const teamView = { sort: 0, direction: 1, full: false };
const playerView = { sort: 0, direction: 1, full: false };
let snapshot;
let archive = [];
let currentPlayers = [];

function element(tag, value, className) {
  const item = document.createElement(tag);
  if (value != null) item.textContent = value;
  if (className) item.className = className;
  return item;
}

function sorted(rows, view) {
  return [...rows].sort((a, b) => {
    const x = a[view.sort], y = b[view.sort];
    if (!x || x === '—') return !y || y === '—' ? 0 : 1;
    if (!y || y === '—') return -1;
    return view.direction * (isNumber(x) && isNumber(y)
      ? Number(x) - Number(y)
      : String(x).localeCompare(String(y), 'zh-CN', { numeric: true }));
  });
}

function buildTable(id, rows, columns, options = {}) {
  const container = get(id);
  if (!rows.length) {
    container.replaceChildren(element('p', options.empty || '没有符合条件的记录。', 'empty'));
    return;
  }

  const table = element('table');
  const header = table.createTHead().insertRow();
  const body = table.createTBody();
  for (const col of columns) {
    const th = element('th', null, col.className);
    th.scope = 'col';
    if (col.sort && options.view) {
      const { view, redraw } = options;
      const active = view.sort === col.key;
      const button = element('button', col.label + (active ? (view.direction > 0 ? ' ↑' : ' ↓') : ''));
      button.type = 'button';
      if (active) th.setAttribute('aria-sort', view.direction > 0 ? 'ascending' : 'descending');
      button.dataset.column = col.key;
      button.onclick = () => {
        view.direction = active ? -view.direction : (col.points ? -1 : 1);
        view.sort = col.key;
        redraw();
        container.querySelector(`button[data-column="${col.key}"]`)?.focus();
      };
      th.append(button);
    } else {
      th.textContent = col.label;
    }
    header.append(th);
  }

  for (const row of rows) {
    const tr = body.insertRow();
    for (const col of columns) {
      const td = tr.insertCell();
      const value = row[col.key];
      td.className = col.className || '';
      if (col.bar) {
        const scale = options.scale || 1;
        const sign = Number(row[3]) < 0 ? 'negative' : 'positive';
        const line = element('span', null, 'score-line ' + sign);
        line.setAttribute('aria-hidden', 'true');
        line.style.setProperty('--bar-width', 50 * Math.abs(Number(row[3])) / scale + '%');
        line.append(element('i'));
        td.append(line);
      } else if (col.points) {
        td.textContent = scoreText(value);
        if (isNumber(value) && Number(value) !== 0) td.classList.add(Number(value) < 0 ? 'negative' : 'positive');
      } else {
        td.textContent = value || '—';
      }
    }
    if (options.boundary && Number(row[0]) === 6) {
      const boundary = body.insertRow();
      boundary.className = 'boundary';
      const label = boundary.insertCell();
      label.colSpan = columns.length;
      label.textContent = '半决赛晋级线 · 前 6 名';
    }
  }
  container.replaceChildren(table);
}

function rankings(labels, keys) {
  return keys.map(key => ({
    key, label: labels[key], sort: true, points: [3, 6, 8].includes(key),
    className: key === 0 ? 'rank' : key === 3 ? 'points' : key === 1 ? 'left' : ''
  }));
}

function renderTeams() {
  const keys = teamView.full ? [0, 1, 3, 9, 2, 4, 5, 6, 7, 8] : [0, 1, 3, 9];
  const columns = rankings(teamLabels, keys);
  if (!teamView.full) columns.splice(3, 0, { label: '积分分布', bar: true, className: 'bar-cell left' });
  buildTable('team-table', sorted(snapshot.T, teamView), columns, {
    view: teamView,
    redraw: renderTeams,
    boundary: teamView.sort === 0 && teamView.direction === 1,
    scale: Math.max(...snapshot.T.map(row => Math.abs(Number(row[3]))))
  });
}

const searchKey = text => text.normalize('NFKC').replace(/\s/g, '').toLocaleLowerCase();

function renderPlayers() {
  const query = searchKey(get('query').value);
  const team = get('team-filter').value, org = get('org-filter').value;
  currentPlayers = sorted(snapshot.P.filter(row => searchKey(row[1]).includes(query)
    && (!team || row[11] === team) && (!org || row[10] === org)), playerView);
  get('count').textContent = `${currentPlayers.length} / ${snapshot.P.length} 名选手`;
  const keys = playerView.full ? [0, 1, 11, 3, 12, 2, 4, 5, 6, 8, 10, 7, 9] : [0, 1, 11, 3];
  buildTable('player-table', currentPlayers, rankings(playerLabels, keys), {
    view: playerView, redraw: renderPlayers
  });
}

function options(id, values, label) {
  const field = get(id);
  const previous = field.value;
  const list = values.map(value => new Option(value, value));
  if (label) list.unshift(new Option(label, ''));
  field.replaceChildren(...list);
  if ([...field.options].some(option => option.value === previous)) field.value = previous;
}

function renderArchive() {
  const index = get('archive-date').value;
  const kind = get('archive-kind').value;
  const values = archive.find(entry => entry.date === index)?.[kind];
  const rows = Object.entries(values || {}).sort((a, b) => b[1] - a[1]);
  buildTable('archive-table', rows, [
    { key: 0, label: kind === 'teams' ? '战队' : '选手', className: 'left' },
    { key: 1, label: '总积分', points: true }
  ], { empty: '该日期暂无此榜单归档。' });
}

function renderSnapshot(data) {
  if (!Array.isArray(data.T) || !Array.isArray(data.P) || !data.T.length || !data.P.length) {
    throw new Error('积分榜为空');
  }
  snapshot = data;
  get('season').textContent = (data.season || '2026–27').replace('-', '–') + ' / 常规赛';
  const source = data.mode === 'seed' ? '初始截图快照' : (data.verification ? 'Jankaku · 官网已交叉核对' : 'Jankaku 赛后数据');
  get('status').textContent = `${data.date} · ${source}`;
  for (const [id, row] of [['team-lead', data.T[0]], ['player-lead', data.P[0]]]) {
    get(id).replaceChildren(element('strong', row[1]), element('span', scoreText(row[3])));
  }
  const gap = data.T.length > 6 ? (Number(data.T[5][3]) - Number(data.T[6][3])).toFixed(1) : '—';
  get('gap').replaceChildren(element('strong', gap), element('span', 'PT'));
  get('progress').textContent = [
    data.games == null ? '' : `${data.games}${data.gamesTotal ? ' / ' + data.gamesTotal : ''} 场`,
    data.sessions == null ? '' : `${data.sessions} / ${data.sessionsTotal} 节`
  ].filter(Boolean).join(' · ');
  options('team-filter', data.T.map(row => row[1]), '全部战队');
  options('org-filter', [...new Set(data.P.map(row => row[10]).filter(Boolean))], '全部组织');
  renderTeams();
  renderPlayers();

  const matchLabels = ['战队', '首场选手', '首场积分', '顺位', '次场选手', '次场积分', '合计'];
  buildTable('match-table', data.R || [], matchLabels.map((label, key) => ({
    key, label, className: [0, 1, 4].includes(key) ? 'left' : '', points: [2, 5, 6].includes(key)
  })));

  get('highlights').replaceChildren(...(data.H || []).map(([label, ...facts]) => {
    const item = element('div');
    item.append(element('dt', label), ...facts.map(fact => element('dd', fact)));
    return item;
  }));
  get('dashboard').hidden = false;
}

async function readJSON(path) {
  const response = await fetch(path, { cache: 'no-store' });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

async function refresh() {
  get('refresh').disabled = true;
  const [latest, history] = await Promise.allSettled([readJSON('data/latest.json'), readJSON('data/history.json')]);
  try {
    if (latest.status === 'rejected') throw latest.reason;
    renderSnapshot(latest.value);
  } catch {
    get('status').textContent = snapshot
      ? `${snapshot.date} · 刷新失败，继续显示已加载数据`
      : '无法读取积分榜，请刷新重试。';
  }
  if (history.status === 'fulfilled' && Array.isArray(history.value)) {
    archive = [...history.value].sort((a, b) => b.date.localeCompare(a.date));
    get('history-count').textContent = `${archive.length} 个比赛日`;
    options('archive-date', archive.map(entry => entry.date));
    renderArchive();
  } else {
    get('history-count').textContent = '暂时无法刷新';
  }
  get('refresh').disabled = false;
}

for (const [button, state, draw] of [
  ['team-detail', teamView, renderTeams], ['player-detail', playerView, renderPlayers]
]) {
  get(button).onclick = () => {
    state.full = !state.full;
    state.sort = 0;
    state.direction = 1;
    get(button).setAttribute('aria-pressed', String(state.full));
    get(button).textContent = state.full ? '收起详情' : '更多数据';
    draw();
  };
}

for (const id of ['query', 'team-filter', 'org-filter']) get(id).oninput = renderPlayers;
for (const id of ['archive-date', 'archive-kind']) get(id).onchange = renderArchive;
get('reset').onclick = () => {
  for (const id of ['query', 'team-filter', 'org-filter']) get(id).value = '';
  Object.assign(playerView, { sort: 0, direction: 1 });
  renderPlayers();
};
get('csv').onclick = () => {
  const contents = [playerLabels, ...currentPlayers].map(row => row.map(value => {
    let field = String(value ?? '');
    if (!isNumber(field) && /^[\s]*[=+\-@]/.test(field)) field = "'" + field;
    return '"' + field.replaceAll('"', '""') + '"';
  }).join(',')).join('\r\n');
  const url = URL.createObjectURL(new Blob(['\ufeff', contents], { type: 'text/csv;charset=utf-8' }));
  const link = element('a');
  link.href = url;
  link.download = `MLeague_players_${snapshot.date}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
get('refresh').onclick = refresh;
get('history').ontoggle = () => { if (get('history').open) renderArchive(); };
document.querySelector('a[href="#history"]').onclick = () => { get('history').open = true; };
refresh();
setInterval(() => { if (!document.hidden && !get('refresh').disabled) refresh(); }, 300000);
