// The "Find a rollout" page. It only appears when server.py is behind the site.
'use strict';

(() => {
  let status = null, timer = 0, form = { artist: '', album: '', mode: 'web' }, problem = '', shown = '';

  // The passcode stays in this page's memory only. Reloading or closing the page forgets it.
  let passcode = '';

  async function call(path, body, extra) {
    const reply = await fetch(`/api/${path}`, body ? {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    } : extra);
    if (!(reply.headers.get('Content-Type') || '').startsWith('application/json')) throw new Error('No server');
    const data = await reply.json();
    if (!reply.ok) throw Object.assign(new Error(data.error || 'Something went wrong.'), { said: true });
    return data;
  }
  const said = error => error.said ? error.message : 'Couldn’t reach the server. Check that it’s still running.';

  const albums = async () => { window.ROLLOUTS = await call('albums'); };
  const running = () => status?.job?.state === 'running';
  const clock = s => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;

  function step(s) {
    if (s.kind === 'search') return `<b>Searched</b> ${esc(s.text)}`;
    const link = s.url && `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.text || s.url.replace(/^https?:\/\/(www\.)?/, ''))}</a>`;
    if (s.kind === 'read') return `<b>${esc(s.outlet)}</b> ${link}`;
    if (s.kind === 'shut') return `<b>${esc(s.outlet)}</b> wouldn’t open`;
    return `<b>${esc(s.text)}</b>`;
  }

  function progress(job) {
    const read = job.steps.filter(s => s.kind === 'read').length;
    const now = { running: `Mapping ${job.album}`, done: `${job.album} is mapped`, failed: `${job.album} didn’t finish` }[job.state];
    const under = job.state === 'failed' ? job.error
      : job.state === 'done' ? `It read ${plural(read, 'article')} in ${clock(job.seconds)}.`
      : 'This usually takes a minute or two. You can leave and come back, and it keeps going.';
    return `<section class="trip ${job.state}">
      <div class="trip-head"><h2>${esc(now)}</h2><p>${esc(under)}</p>
        ${job.state === 'running' ? `<p class="clock"><b id="clock">${clock(job.seconds)}</b> <span>${plural(read, 'article')} read so far</span></p><button class="plain" id="halt">Stop this run</button>` : ''}
        ${job.state === 'done' ? `<a class="go" href="#${esc(job.id)}">See the map</a>` : ''}</div>
      <ol class="steps-done">${job.steps.map(s => `<li class="${s.kind}">${step(s)}</li>`).join('')}
        ${job.state === 'running' ? `<li class="now">${job.steps.length ? 'Working' : 'Starting'}</li>` : ''}</ol></section>`;
  }

  function ticket() {
    const busy = running(), full = !status.left;
    return `<form class="ticket" id="ticket">
      <div class="ends"><label for="artist">Artist</label><input id="artist" maxlength="80" autocomplete="off" required value="${esc(form.artist)}">
      <label for="title-in">Album</label><input id="title-in" maxlength="80" autocomplete="off" required value="${esc(form.album)}"></div>
      <fieldset><legend>Where to look</legend>
        <label><input type="radio" name="mode" value="web"${form.mode === 'web' ? ' checked' : ''}> Anywhere on the web</label>
        <label><input type="radio" name="mode" value="press"${form.mode === 'press' ? ' checked' : ''}> Music press only</label></fieldset>
      ${status.needs_code ? `<label class="code" for="code">Passcode<input id="code" type="password" autocomplete="off" required></label>` : ''}
      <div class="buy"><button class="go"${busy || full ? ' disabled' : ''}>Map the rollout</button>
      <p>${full ? `All ${status.daily} runs for the last 24 hours are used.` : `${plural(status.left, 'run')} left today. Each one costs about $0.50 to $1.`}</p></div>
      <p class="problem" role="alert">${esc(problem)}</p></form>`;
  }

  function list() {
    const found = window.ROLLOUTS.filter(a => a.checked === false);
    return found.length ? `<section class="coverage"><h2>Found so far</h2><ul class="finished">${found.map(a =>
      `<li><a href="#${esc(a.id)}"><b>${esc(a.album)}</b><span>${esc(a.artist)}</span></a></li>`).join('')}</ul></section>` : '';
  }

  function render() {
    const job = status.job, focus = document.activeElement?.id;
    $('run').innerHTML = `<div class="head"><h1>Find a rollout</h1>
      <p class="lede">Name an album. An AI agent reads up on how it was rolled out, then draws the campaign as a transit map.${status.needs_code ? ' Starting one takes a passcode.' : ''} <a href="#examples">See three it was tested on</a>.</p></div>
      ${job && job.state !== 'done' || job && shown === job.id ? progress(job) : ''}${running() ? '' : ticket()}${list()}`;
    if ($('code')) $('code').value = passcode;
    if (focus && focus !== 'halt') document.getElementById(focus)?.focus({ preventScroll: true });
  }

  async function poll() {
    clearTimeout(timer);
    if ($('run').hidden) return;
    try {
      const before = status.job, wasRunning = running();
      status = await call('status');
      const job = status.job;
      if (running()) shown = job.id;
      if (wasRunning && job?.state === 'done') await albums();
      if (wasRunning && !job) problem = 'The server restarted, so that run was lost.';
      if (wasRunning || running() || before?.state !== job?.state) {
        // Only redraw when something changed, so links and text stay put while you read.
        if (before && job && before.steps.length === job.steps.length && before.state === job.state && $('clock')) $('clock').textContent = clock(job.seconds);
        else render();
      }
    } catch (error) { /* a dropped request: the next one will do */ }
    timer = setTimeout(poll, running() ? 1500 : 8000);
  }

  window.showRun = () => {
    document.title = 'Find a rollout: Rollout Map';
    show('run');
    if (running()) shown = status.job.id;
    render();
    poll();
  };

  document.addEventListener('input', e => {
    if (e.target.id === 'artist') form.artist = e.target.value;
    if (e.target.id === 'title-in') form.album = e.target.value;
    if (e.target.name === 'mode') form.mode = e.target.value;
    if (e.target.id === 'code') passcode = e.target.value;
  });
  document.addEventListener('submit', async e => {
    if (e.target.id !== 'ticket') return;
    e.preventDefault();
    e.target.querySelector('.go').disabled = true;
    problem = '';
    try {
      const reply = await call('run', { ...form, code: passcode });
      if (reply.saved) { await albums(); location.hash = reply.saved; return; }
      form = { ...form, artist: '', album: '' };
      status = await call('status');
      shown = reply.started;
    } catch (error) { problem = said(error); }
    render();
    poll();
  });
  document.addEventListener('click', async e => {
    if (e.target.id !== 'halt') return;
    e.target.disabled = true;
    e.target.textContent = 'Stopping';
    try { await call('stop', { code: passcode }); } catch (error) { e.target.textContent = said(error); }
  });

  // The site also runs with no server, showing only the maps it shipped with.
  (async () => {
    try {
      status = await call('status', null, { signal: AbortSignal.timeout(8000) });
      await albums();
      window.CAN_RUN = status.can_run || window.ROLLOUTS.some(a => a.checked === false);
    } catch { window.CAN_RUN = false; }
    await document.fonts.load('800 16px Overpass').catch(() => {});
    // Redraw unless the page already shows something that didn't depend on the server.
    const page = ['album', 'examples', 'compare'].find(id => !$(id).hidden);
    if (page === 'compare') window.showCompare();   // there may be more albums to pick from now
    else if (page) show(page); else go();
  })();
})();
