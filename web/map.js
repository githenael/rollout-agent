// Draws a rollout as a transit map: one line per part of the campaign, stops at their real dates.
'use strict';

const LINES = { news: 'Announcements', music: 'Songs and videos', live: 'Shows', press: 'Press and posts' };
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const DAY = 86400000;
const NARROW = matchMedia('(max-width: 47.99rem)');
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const time = d => Date.UTC(+d.slice(0, 4), +d.slice(5, 7) - 1, +d.slice(8, 10) || 1);
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth';
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

let album, stops, chosen, article;

function longDate(d) {
  const month = MONTHS[+d.slice(5, 7) - 1];
  return d.length === 7 ? `Some time in ${month} ${d.slice(0, 4)}` : `${month} ${+d.slice(8)}, ${d.slice(0, 4)}`;
}
const shortDate = d => d.length === 7 ? `in ${MONTHS[+d.slice(5, 7) - 1].slice(0, 3)}` : `${MONTHS[+d.slice(5, 7) - 1].slice(0, 3)} ${+d.slice(8)}`;

// A stop with only a month sits in the middle of the part of it that came before release.
function place(stop, a = album) {
  if (stop.line === 'album') return time(a.date);
  if (stop.date.length === 10) return time(stop.date);
  const first = time(stop.date);
  const next = Date.UTC(+stop.date.slice(0, 4), +stop.date.slice(5, 7), 1);
  return (first + Math.min(next, time(a.date))) / 2;
}

function open(id) {
  album = window.ROLLOUTS.find(a => a.id === id);
  stops = album.stops.map(s => ({ ...s, at: place(s) }))
    .sort((a, b) => (a.line === 'album') - (b.line === 'album') || a.at - b.at)
    .map((s, i) => ({ ...s, i }));
  article = null;
  chosen = NARROW.matches ? -1 : 0;
  document.title = `${album.album} by ${album.artist}: Rollout Map`;
  show('album');
  $('title').textContent = album.album;
  $('lede').textContent = summary();
  const missed = stops.filter(s => s.missed).length;
  const vague = stops.some(s => s.date.length === 7 && s.line !== 'album');
  $('key').innerHTML = [
    vague && '<b>Dashed stops:</b> the articles give the month but not the day.',
    stops.some(s => s.kind === 'teaser') && '<b>Small dots:</b> teasers for something about to come out.',
    album.checked === false && '<b>Not checked:</b> this map hasn’t been scored against an answer key, so expect gaps.',
    missed && `<b>Gray stops:</b> the agent missed these. They come from the answer key it was scored against.`,
  ].filter(Boolean).join(' ');
  $('assumed').hidden = !album.assumption;
  $('assumed').innerHTML = `<b>The agent’s guess:</b> ${esc(album.assumption || '')}`;
  $('notes').hidden = !album.notes;
  $('notes').open = false;
  $('notes').lastElementChild.textContent = album.notes || '';
  draw();
  coverage();
}

// The scored albums live under Examples. Anything mapped since then lives on the front page.
function show(page) {
  for (const id of ['run', 'examples', 'compare', 'album']) $(id).hidden = id !== page;
  const on = page === 'album' ? (album.checked === false ? 'run' : 'examples') : page;
  const tab = (id, hash, name) => `<a href="#${hash}"${on === id ? ' aria-current="page"' : ''}>${name}</a>`;
  $('tabs').innerHTML = (window.CAN_RUN === false ? '' : tab('run', '', 'Find a rollout')) + tab('examples', 'examples', 'Examples') + tab('compare', 'compare', 'Compare');
}

// A map small enough for a card: the same lines and dates, with no names.
function mini(a) {
  const end = time(a.date), all = a.stops.filter(s => s.line !== 'album').map(s => ({ ...s, at: place(s, a) }));
  const start = Math.min(...all.map(s => s.at), end - 7 * DAY), x = t => 46 + (t - start) / (end - start) * 494;
  const rows = Object.keys(LINES).map(line => all.filter(s => s.line === line).sort((p, q) => p.at - q.at)).filter(r => r.length).sort((p, q) => p[0].at - q[0].at);
  const y = i => 45 + i * 210 / Math.max(rows.length - 1, 1), from = r => Math.min(x(r[0].at), 508 - 17 * (r.length - 1)) - 24;
  const line = rows.map((r, i) => `<path class="line" data-line="${r[0].line}" d="M${from(r)} ${i ? y(i - 1) : y(i)}V${y(i)}H540"/>`).reverse().join('');
  const dots = rows.map((r, i) => {
    const spots = spread(r.map(s => x(s.at)), 17, 508);   // side by side, and clear of release day
    return r.map((s, n) => `<circle class="ring${s.missed ? ' missed' : ''}" cx="${spots[n]}" cy="${y(i)}" r="7.5"/>`).join('');
  }).join('');
  return `<svg viewBox="0 0 600 300" aria-hidden="true">${line}${dots}<rect class="end" x="523" y="22" width="34" height="${y(rows.length - 1) - 45 + 46}" rx="17"/></svg>`;
}

function showExamples() {
  document.title = 'Examples: Rollout Map';
  show('examples');
  $('examples').innerHTML = `<div class="head"><h1>Examples</h1>
    <p class="lede">Three albums used to test the agent. Each one’s real timeline was written down first, to see how much the agent would find.</p></div>
    <div class="cards">${window.ROLLOUTS.filter(a => a.checked !== false).map(a => {
    const missed = a.stops.filter(s => s.missed).length;
    return `<a class="card" href="#${esc(a.id)}">${mini(a)}<h2>${esc(a.album)}</h2><p class="by">${esc(a.artist)}</p>
      <p>${missed ? `Found ${a.key - missed} of ${a.key} key events` : `Found all ${a.key} key events`} across two runs.</p></a>`;
  }).join('')}</div>`;
}

function summary() {
  const out = time(album.date);
  const ago = t => { const d = Math.round((out - t) / DAY); return d < 21 ? plural(d, 'day') : plural(Math.round(d / 7), 'week'); };
  const song = stops.find(s => s.kind === 'single' && !s.missed);
  const news = stops.find(s => s.reveal);
  let text = `${album.artist} released it on ${longDate(album.date)}.`;
  if (song && news) {
    text += song.at < news.at
      ? ` The first song came out ${ago(song.at)} earlier, before the album was even announced. The announcement came ${ago(news.at)} ahead.`
      : ` It was announced ${ago(news.at)} earlier, and the first song came out ${ago(song.at)} ahead.`;
  }
  return text;
}

// ---------- the map ----------

const draw = () => { NARROW.matches ? drawDown() : drawAcross(); showStop(); };

const pen = document.createElement('canvas').getContext('2d');
function width(text, size = 15.5, weight = 800) {
  pen.font = `${weight} ${size}px Overpass, sans-serif`;
  return pen.measureText(text).width;
}

// Keep stops on a line at least `gap` apart, moving each group as little as possible.
// The gap can differ: gap[i] is the room needed between a stop and the one before it.
function spread(points, gap, max) {
  const blocks = [], off = [];
  points.forEach((x, i) => { off.push(i ? off[i - 1] + (gap[i] ?? gap) : 0); });
  points.forEach((x, i) => {
    const free = Math.min(x, max - (off.at(-1) - off[i])) - off[i];
    blocks.push({ sum: free, n: 1 });
    while (blocks.length > 1 && blocks.at(-2).sum / blocks.at(-2).n > blocks.at(-1).sum / blocks.at(-1).n) {
      const last = blocks.pop();
      blocks.at(-1).sum += last.sum;
      blocks.at(-1).n += last.n;
    }
  });
  let i = 0;
  return blocks.flatMap(b => Array.from({ length: b.n }, () => b.sum / b.n + off[i++]));
}

// Places the stops of one line. Names go above it, and below when the one above has no room, so
// crowded stops can sit close together and stay near their real dates.
function settle(list, x, right, GAP) {
  const same = (a, b) => a.kind === 'teaser' && b?.kind === 'teaser' && plain(a.about) === plain(b.about);
  list.forEach((s, i) => {
    s.small = s.kind === 'teaser';
    s.follows = same(s, list[i - 1]);                  // a run of teasers for one song shares a name
    let n = 1;
    if (!s.follows) while (list[i + n] && same(s, list[i + n])) n++;
    s.tag = s.follows ? '' : n > 1 ? `${s.about} teasers (${n})` : s.name;
    s.reach = s.tag ? width(s.tag) * Math.SQRT1_2 + 16 : 0;
  });
  const gaps = list.map((s, i) => !i ? 0 : s.follows ? 14 : s.small || list[i - 1].small ? 18 : 21);
  for (let tries = 0; tries < 60; tries++) {
    const spots = spread(list.map(s => x(s.at)), gaps, right - 32);
    let over = -Infinity, under = -Infinity, tight = 0;
    list.forEach((s, i) => {
      s.x = spots[i];
      if (!s.tag) return;
      const fits = s.x + s.reach <= right - 16;        // or it would run into release day
      s.under = !fits || s.x - over < GAP && s.x - under >= GAP;
      const near = s.x - (s.under ? under : over);
      if (near < GAP - 0.01 && !tight) tight = i;
      if (s.under) under = s.x; else over = s.x;
    });
    if (!tight) break;
    gaps[tight] += 2;
  }
}
const plain = s => String(s || '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();

function drawAcross() {
  const title = album.album.length > 22 ? album.album.slice(0, 21).trimEnd() + '…' : album.album;
  const W = Math.max($('map').clientWidth, 720), GAP = 25, SLOPE = Math.SQRT1_2;
  const left = 184, right = W - Math.max(width(title, 21, 900), 90) - 62;
  const end = time(album.date), start = Math.min(...stops.map(s => s.at), end - 7 * DAY);
  const x = t => left + (t - start) / (end - start) * (right - left);

  const rows = Object.keys(LINES).map(line => ({ line, stops: stops.filter(s => s.line === line) }))
    .filter(r => r.stops.length).sort((a, b) => a.stops[0].at - b.stops[0].at);
  if (!rows.length) {
    $('map').innerHTML = '<p class="empty">The agent only found the release date for this one.</p>';
    return;
  }
  for (const row of rows) {
    const before = row.stops.filter(s => s.at < end), onDay = row.stops.filter(s => s.at >= end);
    settle(before, x, right, GAP);
    onDay.forEach(s => { s.x = right; s.tag = s.name; s.under = true; s.reach = width(s.name) * SLOPE + 31; });
    row.up = 0; row.down = 0;
    for (const s of row.stops) {
      if (!s.tag) continue;
      if (s.under) row.down = Math.max(row.down, s.reach + 12); else row.up = Math.max(row.up, s.reach + 12);
    }
    row.tagW = width(LINES[row.line], 15) + 22;
    row.tagX = row.stops[0].x - 26 - row.tagW;
  }

  // Rows sit as close as they can. Labels all run at 45 degrees, so two of them meet
  // only when they're on nearly the same diagonal and overlap in height.
  const meet = (u, v, d) => Math.abs(v.x - u.x + d - 19) < GAP && u.reach + v.reach + 14 > d;
  let y = 44;
  rows.forEach((row, i) => {
    const above = rows[i - 1];
    if (!above) y += Math.max(row.up, 24);
    else {
      let d = Math.max(above.down, row.up, 40) + 24;
      const under = above.stops.filter(s => s.tag && s.under), over = row.stops.filter(s => s.tag && !s.under);
      while (under.some(u => over.some(v => meet(u, v, d)))) d += 2;
      y += d;
    }
    row.y = y;
  });
  const bottom = y + Math.max(rows.at(-1).down, 30) + 16, H = bottom + 8;

  let svg = '', clear = -Infinity;
  for (let d = new Date(start); ;) {
    d = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1));
    if (+d >= end) break;
    const said = x(+d), name = MONTHS[d.getUTCMonth()];
    if (said > clear) {                    // long campaigns only mark every second or third month
      clear = said + width(name, 15, 700) + 14;
      svg += `<line class="month-line" x1="${said}" x2="${said}" y1="0" y2="${H}"/><text class="month" x="${said + 8}" y="26">${name}</text>`;
    }
  }
  const first = new Date(start), next = Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 1);
  svg += next < end ? `<text class="month" x="${x(next) - 8}" y="26" text-anchor="end">${MONTHS[first.getUTCMonth()]}</text>`
    : `<text class="month" x="${left - 8}" y="26">${MONTHS[first.getUTCMonth()]}</text>`;

  // Each line branches off the one above, at a point both have reached and that doesn't cut
  // through labels. With no such point, both start a little earlier, left of the labels.
  // From the bottom up, so a line that moves is settled before its own branch is placed.
  for (let i = rows.length - 1; i > 0; i--) {
    const row = rows[i], above = rows[i - 1], under = above.stops.filter(s => s.tag && s.under);
    const clear = from => under.every(s => from < s.x - s.reach - 12 || from > s.x + 14);
    const low = Math.max(row.tagX, above.tagX) + 10, high = row.tagX + row.tagW - 10;
    row.from = low > high ? undefined : [0.5, 0.3, 0.15, 0, 0.7, 0.85, 1].map(part => low + (high - low) * part).find(clear);
    if (row.from === undefined) {
      row.from = Math.min(high, ...under.map(s => s.x - s.reach - 14));
      above.tagX = Math.min(above.tagX, row.from - 14);
      row.tagX = Math.min(row.tagX, row.from - 14);
    }
  }
  rows.slice(1).forEach((row, i) => {
    svg += `<path class="line branch" data-line="${row.line}" d="M${row.from} ${rows[i].y}V${row.y}"/>`;
  });
  rows.forEach(row => { svg += `<path class="line" data-line="${row.line}" d="M${row.tagX + row.tagW} ${row.y}H${right}"/>`; });
  rows.forEach(row => {
    svg += `<g class="name-tag" data-line="${row.line}"><rect x="${row.tagX}" y="${row.y - 15}" width="${row.tagW}" height="30" rx="3"/><text x="${row.tagX + 11}" y="${row.y + 6}">${LINES[row.line]}</text></g>`;
  });

  const last = stops.find(s => s.line === 'album') || { i: -1, name: album.album };
  const top = rows[0].y - 24, tall = rows.at(-1).y - rows[0].y + 48;
  svg += `<g class="dot" data-i="${last.i}" role="button" tabindex="0" aria-label="${esc(album.album)}, release day, ${longDate(album.date)}">
    <rect class="end" x="${right - 20}" y="${top}" width="40" height="${tall}" rx="20"/>
    <text class="end-name" x="${right + 34}" y="${top + tall / 2 - 2}">${esc(title)}</text>
    <text class="end-date" x="${right + 34}" y="${top + tall / 2 + 20}">${shortDate(album.date)}</text></g>`;

  for (const row of rows) {
    // Stops a few days apart at this scale share one interchange.
    let group = [];
    const close = () => {
      if (group.length > 1) {
        const [a, b] = [group[0].x, group.at(-1).x];
        svg += `<path class="pill" d="M${a} ${row.y}H${b}"/><path class="pill-in" d="M${a} ${row.y}H${b}"/>`;
      }
      group = [];
    };
    row.stops.forEach(s => {
      if (group.length && s.x - group.at(-1).x > GAP + 0.5) close();
      if (s.missed || s.small) { close(); return; }
      group.push(s);
    });
    close();
    for (const s of row.stops) {
      const w = width(s.tag), away = s.x === right ? 30 : 15;
      const [tx, ty] = s.under ? [s.x - away, row.y + away + 6] : [s.x + 4, row.y - 17];
      const names = ['dot', s.missed && 'missed', s.small && 'small', s.date.length === 7 && 'vague'].filter(Boolean).join(' ');
      svg += `<g class="${names}" data-i="${s.i}" role="button" tabindex="0" aria-label="${esc(s.name)}, ${longDate(s.date)}${s.missed ? ', missed by the agent' : ''}">
        <circle class="hit" cx="${s.x}" cy="${row.y}" r="${s.small ? 7 : 13}"/><circle class="gap" cx="${s.x}" cy="${row.y}" r="10.5"/><circle class="ring" cx="${s.x}" cy="${row.y}" r="${s.small ? 5.5 : 8.5}"/>
        ${s.tag && `<g transform="translate(${tx} ${ty}) rotate(-45)"><rect class="flag" x="${s.under ? -w - 6 : -6}" y="-15" width="${w + 12}" height="21" rx="2"/>
        <text${s.under ? ' text-anchor="end"' : ''}>${esc(s.tag)}</text></g>`}</g>`;
    }
  }
  $('map').innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="group" aria-label="Map of ${stops.length} stops">${svg}</svg>`;
}

// On a phone, time runs down the page and each stop opens in place.
function drawDown() {
  if (stops.length < 2) { $('map').innerHTML = '<p class="empty">The agent only found the release date for this one.</p>'; return; }
  const lines = Object.keys(LINES).filter(l => stops.some(s => s.line === l))
    .sort((a, b) => stops.find(s => s.line === a).at - stops.find(s => s.line === b).at);
  let html = '', month = '';
  stops.forEach((s, i) => {
    const d = new Date(s.at), now = MONTHS[d.getUTCMonth()];
    const wait = i ? Math.min(46, (s.at - stops[i - 1].at) / DAY * 1.6) : 0;
    if (now !== month && s.line !== 'album') html += `<li class="m" style="margin:${wait}px 0 0;padding-left:6.4rem">${month = now}</li>`;
    else if (wait > 6) html += `<li aria-hidden="true" style="height:${wait}px"></li>`;
    html += `<li class="${s.missed ? 'missed' : ''} ${s.kind === 'teaser' ? 'small' : ''} ${s.line === 'album' ? 'last' : ''}" data-row="${i}"><button class="s" data-i="${i}" aria-expanded="${i === chosen}"><b>${esc(s.line === 'album' ? album.album + ' out' : s.name)}</b><em>${shortDate(s.line === 'album' ? album.date : s.date)}</em></button>${i === chosen ? `<div class="more"><p>${esc(s.what)} ${lead(s)}</p>${proof(s)}</div>` : ''}</li>`;
  });
  $('map').innerHTML = `<div class="legend">${lines.map(l => `<span data-line="${l}">${LINES[l]}</span>`).join('')}</div><ol class="ride">${html}<svg aria-hidden="true"></svg></ol>`;
  trackDown(lines);
}

function trackDown(lines) {
  const ride = document.querySelector('.ride');
  if (!ride) return;
  const box = ride.getBoundingClientRect(), col = l => 22 + lines.indexOf(l) * 19;
  const at = {};
  ride.querySelectorAll('.s').forEach(b => { const r = b.getBoundingClientRect(); at[b.dataset.i] = r.top + Math.min(r.height / 2, 19) - box.top; });
  const endY = at[stops.length - 1];
  let svg = '';
  lines.forEach((l, i) => {
    const first = at[stops.find(s => s.line === l).i], c = col(l);
    svg += i ? `<path class="line" data-line="${l}" d="M${col(lines[i - 1])} ${first - 32}L${c} ${first - 13}V${endY}"/>`
      : `<path class="line" data-line="${l}" d="M${c} ${first}V${endY}"/>`;
  });
  for (const s of stops) {
    if (s.line === 'album') svg += `<rect class="end" x="${col(lines[0]) - 13}" y="${endY - 13}" width="${(lines.length - 1) * 19 + 26}" height="26" rx="13"/>`;
    else svg += `<g class="dot ${s.missed ? 'missed' : ''} ${s.kind === 'teaser' ? 'small' : ''} ${s.date.length === 7 ? 'vague' : ''}"${s.i === chosen ? ' aria-pressed="true"' : ''}><circle class="gap" cx="${col(s.line)}" cy="${at[s.i]}" r="9.6"/><circle class="ring" cx="${col(s.line)}" cy="${at[s.i]}" r="${s.kind === 'teaser' ? 4.5 : 7.5}"/></g>`;
  }
  ride.querySelector('svg').innerHTML = svg;
}

// ---------- the chosen stop and the articles ----------

function proof(s) {
  if (!s.sources.length) return '<div class="proof"><p>No article was quoted for this date, so check it.</p></div>';
  return `<div class="proof"><ul>${s.sources.map(src => {
    const a = album.articles[src.url];
    const quote = src.quote ? `<blockquote><mark>${esc(src.quote.replace(/^["“]([^"“”]*)["”]$/, '$1'))}</mark></blockquote>` : '';
    const link = `<a href="${esc(src.url)}" target="_blank" rel="noopener">${esc(a.headline || `${a.outlet === 'YouTube' ? 'Watch' : 'Read'} it on ${a.outlet}`)}</a>`;
    return `<li><p class="outlet">${esc(a.outlet)}</p>${quote}<p>${link}</p></li>`;
  }).join('')}</ul>${s.missed ? '<p class="warn">The agent didn’t find this one.</p>'
    : s.sources.some(x => x.dated) ? '' : '<p class="warn">The page doesn’t show this date, so check it.</p>'}</div>`;
}

// How something was teased, from the teasers on the map.
function lead(s) {
  if (!s.about || !['single', 'video', 'teaser'].includes(s.kind)) return '';
  const all = stops.filter(t => t.kind === 'teaser' && plain(t.about) === plain(s.about));
  const out = stops.find(t => t.kind === 'single' && plain(t.about) === plain(s.about)) || stops.find(t => t.kind === 'video' && plain(t.about) === plain(s.about));
  if (!out || !all.length || all.some(t => t.date.length === 7) || out.date.length === 7) return '';
  const before = all.filter(t => t.at < out.at), days = t => plural(Math.round((out.at - t.at) / DAY), 'day');
  if (s.kind === 'teaser') return s.at < out.at ? `${before.length > 1 ? `Teaser ${before.indexOf(s) + 1} of ${before.length}, ` : 'It went up '}${days(s)} before ${esc(out.about)} came out.` : '';
  return s === out && before.length ? `It was teased ${before.length === 1 ? 'once' : before.length === 2 ? 'twice' : `${before.length} times`}, starting ${days(before[0])} earlier.` : '';
}

function showStop() {
  const s = stops[chosen];
  document.querySelectorAll('.map g.dot[data-i]').forEach(d => d.setAttribute('aria-pressed', +d.dataset.i === chosen));
  if (!s) { $('stop').innerHTML = ''; return; }
  const date = s.line === 'album' ? album.date : s.date;
  $('stop').innerHTML = `<div class="stop-what${s.missed ? ' missed' : ''}" data-line="${s.line}"><p class="stop-date">${longDate(date)}</p>
    <h2>${esc(s.name)}</h2>${s.what === s.name ? '' : `<p class="story">${esc(s.what)}</p>`}${lead(s) && `<p class="story">${lead(s)}</p>`}
    <div class="steps"><button data-step="-1"${chosen ? '' : ' disabled'}>Previous stop</button><button data-step="1"${chosen < stops.length - 1 ? '' : ' disabled'}>Next stop</button></div></div>${proof(s)}`;
}

function coverage() {
  const used = Object.entries(album.articles)
    .map(([url, a]) => ({ url, ...a, stops: stops.filter(s => !s.missed && s.sources.some(x => x.url === url)) }))
    .filter(a => a.stops.length).sort((a, b) => b.stops.length - a.stops.length || !!b.headline - !!a.headline);
  $('coverage-title').textContent = `The ${used.length === 1 ? 'article' : plural(used.length, 'article')} behind this map`;
  $('clips').innerHTML = used.map(a => {
    const n = a.stops.length, size = n >= 6 ? 'big' : n >= 3 ? 'mid' : '';
    const link = `<a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.headline || a.outlet)}</a>`;
    return `<article class="clip ${size}">${a.headline ? `<p class="outlet">${esc(a.outlet)}</p>` : ''}<h3>${link}</h3>
      <button class="on-map" data-article="${esc(a.url)}" aria-pressed="false">${a.stops.map(s => `<i data-line="${s.line}"></i>`).join('')}<span>Backs ${plural(n, 'stop')}. Show on the map</span></button></article>`;
  }).join('');
}

function pick(url) {
  article = article === url ? null : url;
  const on = s => s.sources.some(x => x.url === article);
  $('map').classList.toggle('picking', !!article);
  document.querySelectorAll('.map g.dot[data-i]').forEach(d => d.classList.toggle('on', !!article && +d.dataset.i >= 0 && on(stops[d.dataset.i])));
  document.querySelectorAll('.ride [data-row]').forEach(r => r.classList.toggle('dim', !!article && !on(stops[r.dataset.row])));
  document.querySelectorAll('.on-map').forEach(b => {
    const mine = b.dataset.article === article;
    b.setAttribute('aria-pressed', mine);
    b.closest('.clip').classList.toggle('on', mine);
    b.lastElementChild.textContent = b.lastElementChild.textContent.replace(/(Show|Shown) on the map.*/, mine ? 'Shown on the map' : 'Show on the map');
  });
  if (article) $('map').scrollIntoView({ block: 'start', behavior: calm() });
}

function choose(i) {
  if (article) pick(article);
  if (NARROW.matches) {
    const y = document.querySelector(`.s[data-i="${i}"]`).getBoundingClientRect().top;
    chosen = chosen === i ? -1 : i;
    drawDown();
    const now = document.querySelector(`.s[data-i="${i}"]`);
    scrollBy(0, now.getBoundingClientRect().top - y);    // keep the tapped stop where it was
    now.focus({ preventScroll: true });
  } else {
    chosen = i;
    showStop();
    $('stop').scrollIntoView({ block: 'nearest', behavior: calm() });
  }
}

document.addEventListener('click', e => {
  const stop = e.target.closest('[data-i]'), step = e.target.closest('[data-step]'), clip = e.target.closest('[data-article]');
  if (stop && +stop.dataset.i >= 0) choose(+stop.dataset.i);
  else if (step) { choose(chosen + +step.dataset.step); document.querySelector(`[data-step="${step.dataset.step}"]:not(:disabled)`)?.focus(); }
  else if (clip) pick(clip.dataset.article);
});
document.addEventListener('keydown', e => {
  const dot = e.target.closest?.('g.dot[data-i]');
  if (dot && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); choose(+dot.dataset.i); }
});
let wide = innerWidth;
addEventListener('resize', () => {
  if (innerWidth === wide) return;       // phones resize when the address bar hides
  wide = innerWidth;
  if (!$('compare').hidden) window.redrawCompare();
  if ($('album').hidden) return;
  if (!NARROW.matches && chosen < 0) chosen = 0;
  draw();
});
const go = () => {
  const id = decodeURIComponent(location.hash.slice(1));
  if (id === 'examples') showExamples();
  else if (id === 'compare') window.showCompare?.();
  else if (window.ROLLOUTS.some(a => a.id === id)) open(id);
  else if (window.CAN_RUN) window.showRun();
  else if (window.CAN_RUN === false) showExamples();   // no server, so there's nothing to run
  else show('run');                                    // still waiting to hear from it
};
addEventListener('hashchange', () => { go(); scrollTo(0, 0); });
document.fonts.load('800 16px Overpass').finally(go);
