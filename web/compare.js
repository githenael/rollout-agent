// Several rollouts on one map, lined up by days before release. Your own can be one of them.
'use strict';

(() => {
  const KINDS = { announcement: 'news', single: 'music', song: 'music', video: 'music', teaser: 'music', show: 'live', press: 'press', post: 'press' };
  const EXAMPLE = `2027-01-15 announcement Album announced
2027-01-22 single First song
2027-02-12 single Second song
2027-02-12 video Second song video
2027-02-20 show Listening party
2027-03-05 album Album name`;
  const MOST = 6;
  let chosen = null, only = null, picked = null, problem = '', editing = false;

  // Your plan stays in this browser. It's never sent anywhere.
  const saved = {
    get text() { try { return localStorage.getItem('plan') || ''; } catch { return saved.now || ''; } },
    set text(v) { saved.now = v; try { v ? localStorage.setItem('plan', v) : localStorage.removeItem('plan'); } catch { /* kept until the page closes */ } },
  };

  function readPlan(text) {
    const stops = [];
    let album = null;
    text.split('\n').forEach((line, i) => {
      if (!line.trim()) return;
      const m = line.trim().match(/^(\d{4}-\d\d-\d\d)\s+([a-z]+)\s+(.+)$/i), kind = m?.[2].toLowerCase();
      if (!m || new Date(`${m[1]}T00:00Z`).toJSON()?.slice(0, 10) !== m[1]) throw new Error(`Line ${i + 1} should look like: 2027-01-22 single First song`);
      if (kind === 'album') {
        if (album) throw new Error('Use only one album line.');
        album = { album: m[3], date: m[1] };
      } else if (KINDS[kind]) stops.push({ name: m[3], date: m[1], kind: kind === 'song' ? 'single' : kind, line: KINDS[kind], what: m[3], sources: [] });
      else throw new Error(`Line ${i + 1}: use announcement, single, teaser, video, show, press, post or album.`);
    });
    if (!album) throw new Error('Add a line for the album’s release day, like: 2027-03-05 album Album name');
    const late = stops.find(s => s.date > album.date);
    if (late) throw new Error(`${late.name} is after the album comes out, so leave it out.`);
    if (!stops.length) throw new Error('Add at least one thing that happens before release day.');
    return { id: 'your-plan', artist: 'Your plan', mine: true, ...album, stops, articles: {} };
  }

  const mine = () => { try { return saved.text ? readPlan(saved.text) : null; } catch { return null; } };
  const everyone = () => [mine(), ...window.ROLLOUTS].filter(Boolean);
  const before = (s, a) => Math.round((time(a.date) - place(s, a)) / DAY);
  const inAdvance = a => a.stops.filter(s => s.line !== 'album').map(s => ({ ...s, days: before(s, a) })).sort((p, q) => q.days - p.days);

  // Crowded dots are stacked upward, never pushed sideways, so where a dot sits is always its real date.
  function stack(xs, size) {
    const levels = [];
    return xs.map(x => {
      let up = levels.findIndex(last => Math.abs(x - last) >= size);
      if (up < 0) up = levels.length;
      levels[up] = x;
      return up;
    });
  }

  function chart(albums) {
    const W = Math.max($('lineup').clientWidth, 300), small = W < 640, left = 22, right = W - (small ? 30 : 118), end = right - 27;
    const r = small ? 6.5 : 7.5, size = r * 2 + 1.5, top = 46;
    const far = Math.max(...albums.flatMap(a => inAdvance(a).map(s => s.days)), 14), x = d => end - d / far * (end - left);
    const rows = [];
    let y = top;
    for (const a of albums) {
      const all = inAdvance(a), xs = all.filter(s => s.days > 0).map(s => x(s.days));
      // Worked out before anything is hidden, so dots don't jump around.
      const up = [...stack(xs, size), ...all.slice(xs.length).map((_, i) => i)], name = y + 22;
      y = name + 24 + Math.max(0, ...up) * size;
      const base = y;
      rows.push({ a, all, name, y, at: all.map((s, i) => [i < xs.length ? xs[i] : right, base - up[i] * size]), start: xs.length ? xs[0] : end });
      y += 22;
    }
    const H = y + 14, first = Math.min(rows[0].y - 24, ...rows[0].at.map(([, cy]) => cy - 24)), last = rows.at(-1).y + 24;
    let svg = '', edge = end - 6;
    for (const [d, name] of [[7, '1 week'], [14, '2 weeks'], [30, '1 month'], [60, '2 months'], [90, '3 months'], [120, '4 months'], [180, '6 months'], [270, '9 months'], [365, '1 year']]) {
      if (d > far || x(d) + width(name, 15, 700) + 14 > edge) continue;
      edge = x(d);
      svg += `<line class="month-line" x1="${edge}" x2="${edge}" y1="0" y2="${H}"/><text class="month" x="${edge + 8}" y="26">${name}</text>`;
    }
    for (const { a, name, y, start } of rows) svg += `<text class="who" x="${left - 8}" y="${name}">${esc(a.album.length > 24 ? a.album.slice(0, 23).trimEnd() + '…' : a.album)}<tspan class="by" dx="9">${esc(a.artist)}</tspan></text>
      <path class="track${a.mine ? ' mine' : ''}" d="M${start} ${y}H${right}"/>`;
    svg += `<rect class="end" x="${right - 17}" y="${first}" width="34" height="${last - first}" rx="17"/>`;
    if (!small) svg += `<text class="end-name" x="${right + 28}" y="${(first + last) / 2 - 1}">Release</text><text class="end-name" x="${right + 28}" y="${(first + last) / 2 + 21}">day</text>`;
    for (const { a, all, at } of rows) all.forEach((s, i) => {
      if (only && s.line !== only) return;
      const [cx, cy] = at[i], on = picked && picked.album === a.id && picked.at === i;
      svg += `<g class="mark${s.missed ? ' missed' : ''}" data-line="${s.line}" data-album="${esc(a.id)}" data-at="${i}" role="button" tabindex="0" aria-pressed="${!!on}" aria-label="${esc(s.name)}, ${when(s)}, ${esc(a.album)}"><circle class="hit" cx="${cx}" cy="${cy}" r="${size / 2}"/><circle class="ring" cx="${cx}" cy="${cy}" r="${s.kind === 'teaser' ? r - 2.5 : r}"/></g>`;
    });
    return `<svg viewBox="0 0 ${W} ${H}" role="group" aria-label="${albums.length} rollouts lined up by release day">${svg}</svg>`;
  }

  const when = s => s.days <= 0 ? 'on release day' : `${s.date.length === 7 ? 'about ' : ''}${plural(s.days, 'day')} before release`;

  function detail(albums) {
    const a = picked && albums.find(b => b.id === picked.album), s = a && inAdvance(a)[picked.at];
    if (!s) return '<p class="hint">Pick a stop to see what it was.</p>';
    return `<div class="picked" data-line="${s.line}"><p><b>${esc(s.name)}</b> ${when(s)}</p><p>${s.what === s.name ? '' : esc(s.what) + ' '}${a.mine ? '' : `<a href="#${esc(a.id)}">See the ${esc(a.album)} map</a>`}</p>
      <div class="plan-do"><button class="plain" data-walk="-1">Earlier</button><button class="plain" data-walk="1">Later</button></div></div>`;
  }

  function numbers(albums) {
    const cell = (s, a) => s ? (s.days > 0 ? `${s.date.length === 7 ? 'About ' : ''}${plural(s.days, 'day')} before` : 'Release day') : a.mine ? 'Not planned' : 'None found';
    const head = ['Album announced', 'First song', 'Last song', 'Songs before release', 'Teasers', 'Videos', 'Shows'];
    const body = albums.map(a => {
      const all = inAdvance(a), early = all.filter(s => s.days > 0), of = kind => early.filter(s => s.kind === kind);
      const songs = of('single'), news = all.find(s => s.kind === 'announcement' && (s.reveal || a.mine));
      return `<tr${a.mine ? ' class="mine"' : ''}><th scope="row">${esc(a.album)}<span>${esc(a.artist)}</span></th>${
        [cell(news, a), cell(songs[0], a), cell(songs.at(-1), a), songs.length, of('teaser').length, of('video').length, of('show').length].map(v => `<td>${v}</td>`).join('')}</tr>`;
    }).join('');
    return `<div class="table"><table><thead><tr><th scope="col">Album</th>${head.map(h => `<th scope="col">${h}</th>`).join('')}</tr></thead><tbody>${body}</tbody></table></div>
      <p class="key">These count what the agent found, so treat them as a minimum. Double singles can count as one song or two.</p>`;
  }

  function planner() {
    const has = !!saved.text;
    if (!editing) return `<button class="plain" id="plan-open">${has ? 'Change your plan' : 'Add your own rollout'}</button>`;
    return `<form class="ticket plan" id="plan"><label for="plan-text">Your rollout, one line each</label>
      <p>Date, then announcement, single, teaser, video, show, press, post or album, then a name. It’s saved only in this browser and never sent anywhere.</p>
      <textarea id="plan-text" rows="8" spellcheck="false" placeholder="${esc(EXAMPLE)}">${esc(saved.draft ?? saved.text)}</textarea>
      <p class="problem" role="alert">${esc(problem)}</p>
      <div class="plan-do"><button class="go">Put it on the map</button>${has ? '<button type="button" class="plain" id="plan-gone">Remove it</button>' : ''}<button type="button" class="plain" id="plan-shut">Cancel</button></div></form>`;
  }

  function render() {
    const all = everyone();
    chosen = (chosen || all.slice(0, 4).map(a => a.id)).filter(id => all.some(a => a.id === id));
    const albums = all.filter(a => chosen.includes(a.id));
    $('compare').innerHTML = `<div class="head"><h1>Compare</h1>
      <p class="lede">Every album ends at the same release day, so you can see who started early, who held back and who went quiet.</p></div>
      <div class="pickers" role="group" aria-label="Albums to compare">${all.map(a => `<button data-pick="${esc(a.id)}" aria-pressed="${chosen.includes(a.id)}">${esc(a.album)}</button>`).join('')}</div>
      <section class="map" id="lineup"></section>
      <div class="pickers lines" role="group" aria-label="What to show">${Object.entries(LINES).map(([id, name]) => `<button data-only="${id}" data-line="${id}" aria-pressed="${only === id}">${name}</button>`).join('')}</div>
      <section id="picked" aria-live="polite"></section>
      ${albums.length ? numbers(albums) : ''}${planner()}`;
    draw(albums);
  }

  function draw(albums = everyone().filter(a => chosen.includes(a.id))) {
    $('lineup').innerHTML = albums.length ? chart(albums) : '<p class="empty">Pick an album above.</p>';
    $('picked').innerHTML = albums.length ? detail(albums) : '';
  }

  window.showCompare = () => {
    document.title = 'Compare: Rollout Map';
    show('compare');
    render();
  };
  window.redrawCompare = () => draw();

  const again = selector => { render(); document.querySelector(selector)?.focus({ preventScroll: true }); };
  function pickMark(g) {
    picked = { album: g.dataset.album, at: +g.dataset.at };
    draw();
    document.querySelector('.mark[aria-pressed="true"]')?.focus({ preventScroll: true });
  }

  $('compare').addEventListener('click', e => {
    const g = e.target.closest('.mark'), b = e.target.closest('button');
    if (g) return pickMark(g);
    if (!b) return;
    if (b.dataset.pick) {
      const id = b.dataset.pick;
      if (chosen.includes(id)) chosen = chosen.filter(c => c !== id);
      else chosen = [...chosen, id].slice(-MOST);
      picked = null;
      again(`[data-pick="${CSS.escape(id)}"]`);
    } else if (b.dataset.only) {
      only = only === b.dataset.only ? null : b.dataset.only;
      picked = null;
      again(`[data-only="${b.dataset.only}"]`);
    } else if (b.dataset.walk) {
      const stops = inAdvance(everyone().find(a => a.id === picked.album)), step = +b.dataset.walk;
      let at = picked.at + step;
      while (only && stops[at] && stops[at].line !== only) at += step;
      if (stops[at]) picked = { ...picked, at };
      draw();
      document.querySelector(`[data-walk="${step}"]`).focus({ preventScroll: true });
    } else if (b.id === 'plan-open') { editing = true; problem = ''; delete saved.draft; again('#plan-text'); }
    else if (b.id === 'plan-shut') { editing = false; again('#plan-open'); }
    else if (b.id === 'plan-gone') { saved.text = ''; editing = false; again('#plan-open'); }
  });
  $('compare').addEventListener('keydown', e => {
    const g = e.target.closest('.mark');
    if (g && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); pickMark(g); }
  });
  $('compare').addEventListener('submit', e => {
    e.preventDefault();
    const text = $('plan-text').value.trim();
    try {
      readPlan(text);
      saved.text = text;
      delete saved.draft;
      editing = false;
      problem = '';
      picked = null;
      chosen = ['your-plan', ...chosen.filter(id => id !== 'your-plan')].slice(0, MOST);
      again('#plan-open');
      $('lineup').scrollIntoView({ block: 'center', behavior: calm() });
    } catch (error) { problem = error.message; saved.draft = text; again('#plan-text'); }
  });

  if (location.hash === '#compare') window.showCompare();
})();
