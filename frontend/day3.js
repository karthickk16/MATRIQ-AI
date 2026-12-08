/* MATRIQ AI Day 3 UI: matching, conflicts, approvals, CNMC & procurement, plus
   the dashboard HUD. Every value comes from the API and is written with
   textContent; imported text is never treated as HTML. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  // Empty when FastAPI serves the page; the backend URL when opened via Live Server.
  const API_BASE = (document.querySelector('meta[name="matriq-api-base"]') || {}).content || '';
  const num = new Intl.NumberFormat('en-IN');
  const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', notation: 'compact', maximumFractionDigits: 1 });
  const inrFull = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 });
  const pct = (v) => `${(v * 100).toFixed(1)}%`;
  const PAGE = 20;
  const state = { matchFilter: '', matchOffset: 0, conflictOffset: 0, queueRoute: 'manual', queueOffset: 0, queueItems: [], busy: false, page: 'dashboard' };

  function el(tag, cls, text, ...children) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    children.flat().forEach((c) => c && node.append(c));
    return node;
  }
  function icon(name) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'icon');
    const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
    use.setAttribute('href', `#i-${name}`);
    svg.append(use);
    return svg;
  }
  async function api(path, options = {}) {
    const response = await fetch(API_BASE + path, options);
    let body = null;
    try { body = await response.json(); } catch { /* handled below */ }
    if (!response.ok) {
      const detail = body && body.detail;
      throw new Error(typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map((d) => d.msg).join(' ') : `Request failed (HTTP ${response.status}).`);
    }
    return body;
  }
  const post = (path, payload) => api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload ?? {}) });
  function notice(id, message) { const n = $(id); n.textContent = message || ''; n.hidden = !message; }
  function routeClass(c) { return c.status === 'blocked' ? 'blocked' : c.route; }
  function routeLabel(c) { return c.status === 'blocked' ? 'Blocked' : { auto: 'Auto', manual: 'Manual', expert: 'Expert' }[c.route]; }
  function scoreColor(c) { return c.status === 'blocked' ? 'c-red' : c.route === 'auto' ? 'c-lime' : c.route === 'expert' ? 'c-amber' : 'c-ink'; }
  function scoreCell(c) {
    const bar = el('span', 'score-bar'); const fill = el('span'); fill.style.width = `${Math.round(c.final_score * 100)}%`; bar.append(fill);
    return el('div', `score ${scoreColor(c)}`, null, el('strong', '', pct(c.final_score)), bar);
  }
  function record(m) { return el('div', 'rec', null, el('small', '', `${m.source_cpse} · ${m.source_material_code}`), el('span', '', m.description)); }
  function pager(prefix, offset, total, onMove) {
    const pages = Math.max(1, Math.ceil(total / PAGE)), current = Math.floor(offset / PAGE) + 1;
    $(`${prefix}-page`).textContent = `Page ${current} of ${pages}`;
    $(`${prefix}-info`).textContent = total ? `${num.format(offset + 1)}–${num.format(Math.min(offset + PAGE, total))} of ${num.format(total)}` : '';
    $(`${prefix}-prev`).disabled = current <= 1;
    $(`${prefix}-next`).disabled = current >= pages;
    $(`${prefix}-prev`).onclick = () => onMove(Math.max(0, offset - PAGE));
    $(`${prefix}-next`).onclick = () => onMove(offset + PAGE);
  }
  function clashChips(c, { includeMissing = true, includeOk = false } = {}) {
    const box = el('div', 'clash');
    c.conflicts.forEach((x) => box.append(el('span', '', `${x.label}: ${x.left} ≠ ${x.right}`)));
    if (includeMissing) c.missing.forEach((x) => box.append(el('span', 'miss', `${x.label}: ${x.left ?? '—'} / ${x.right ?? '—'} (${x.reason})`)));
    if (includeOk) c.supporting.slice(0, 4).forEach((x) => box.append(el('span', 'ok', `${x.label} = ${x.value}`)));
    return box;
  }

  /* ---------------- SYS_TIME + hero canvas ---------------- */
  function clock() {
    const now = new Date();
    $('sys-clock').textContent = now.toLocaleTimeString('en-GB', { hour12: false });
    const zone = Intl.DateTimeFormat('en-US', { timeZoneName: 'short' }).formatToParts(now).find((p) => p.type === 'timeZoneName');
    $('sys-zone').textContent = zone ? zone.value : '';
  }
  clock(); setInterval(clock, 1000);

  function hero() {
    const canvas = $('hero-canvas');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const W = 200, H = 160;
    const buffer = document.createElement('canvas'); buffer.width = W; buffer.height = H;
    const b = buffer.getContext('2d');
    const bayer = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5].map((v) => (v + 0.5) / 16);
    // A 4x4x4 lattice of nodes: the "codes" being linked into one national master.
    const nodes = [];
    for (let x = -1.5; x <= 1.5; x++) for (let y = -1.5; y <= 1.5; y++) for (let z = -1.5; z <= 1.5; z++) nodes.push([x, y, z]);
    const edges = [];
    nodes.forEach((a, i) => nodes.forEach((c, j) => { if (j > i && Math.abs(a[0] - c[0]) + Math.abs(a[1] - c[1]) + Math.abs(a[2] - c[2]) === 1) edges.push([i, j]); }));
    const glitches = Array.from({ length: 7 }, () => ({ x: Math.random() * W, y: Math.random() * H, w: 4 + Math.random() * 18, h: 3 + Math.random() * 8, t: Math.random() * 100 }));
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    let t = 0, pctValue = 0;
    function project(p, ax, ay) {
      let [x, y, z] = p;
      [x, z] = [x * Math.cos(ay) - z * Math.sin(ay), x * Math.sin(ay) + z * Math.cos(ay)];
      [y, z] = [y * Math.cos(ax) - z * Math.sin(ax), y * Math.sin(ax) + z * Math.cos(ax)];
      const s = 34 / (z + 6);
      return [W * 0.5 + x * s * 3.1, H * 0.5 + y * s * 3.1, z];
    }
    function frame() {
      t += 0.012;
      const ax = 0.55 + Math.sin(t * 0.7) * 0.25, ay = t;
      b.fillStyle = '#000'; b.fillRect(0, 0, W, H);
      const pts = nodes.map((p) => project(p, ax, ay));
      b.lineWidth = 0.8;
      edges.forEach(([i, j]) => {
        const depth = 1 - (pts[i][2] + pts[j][2] + 5) / 10;
        b.strokeStyle = `rgba(255,255,255,${0.25 + depth * 0.6})`;
        b.beginPath(); b.moveTo(pts[i][0], pts[i][1]); b.lineTo(pts[j][0], pts[j][1]); b.stroke();
      });
      pts.forEach((p, i) => {
        const r = 1.2 + (2.6 - p[2]) * 0.55;
        b.fillStyle = i % 9 === Math.floor(t * 3) % 9 ? '#d4ff1a' : '#fff';
        b.fillRect(p[0] - r / 2, p[1] - r / 2, r, r);
      });
      const img = b.getImageData(0, 0, W, H), d = img.data;
      for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
        const k = (y * W + x) * 4, lum = (d[k] * 0.3 + d[k + 1] * 0.59 + d[k + 2] * 0.11) / 255;
        const lime = d[k + 2] < 80 && d[k] > 150;
        const on = lum > bayer[(y % 4) * 4 + (x % 4)];
        d[k] = on ? (lime ? 212 : 232) : 7; d[k + 1] = on ? (lime ? 255 : 236) : 8; d[k + 2] = on ? (lime ? 26 : 224) : 6; d[k + 3] = 255;
      }
      b.putImageData(img, 0, 0);
      glitches.forEach((g) => {
        if (Math.sin(t * 6 + g.t) > 0.55) { b.fillStyle = 'rgba(212,255,26,.85)'; b.fillRect(Math.round(g.x), Math.round(g.y), Math.round(g.w), Math.round(g.h)); }
        if (Math.random() < 0.01) { g.x = Math.random() * W; g.y = Math.random() * H; }
      });
      // scanline barcode strip on the left
      for (let y = 40; y < 130; y += 2) { if ((y * 7 + Math.floor(t * 20)) % 5 > 1) { b.fillStyle = '#e8ecdf'; b.fillRect(16, y, 10, 1); } }
      ctx.imageSmoothingEnabled = false;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(buffer, 0, 0, canvas.width, canvas.height);
      if (pctValue < 100) pctValue = Math.min(100, pctValue + 1.3);
      $('render-pct').textContent = `${String(Math.floor(pctValue)).padStart(2, '0')}%`;
      $('hud-x').textContent = (Math.cos(ay) * 36.1749).toFixed(4);
      $('hud-y').textContent = (Math.sin(ax) * -86.7676).toFixed(4);
      $('hud-z').textContent = (Math.sin(ay) * 46.6827).toFixed(4);
      if (!reduce && !document.hidden) requestAnimationFrame(frame);
    }
    frame();
    document.addEventListener('visibilitychange', () => { if (!document.hidden && !reduce) requestAnimationFrame(frame); });
  }
  hero();

  /* ---------------- dashboard HUD + nav counts ---------------- */
  async function dashboard(detail) {
    const stats = detail?.stats;
    try {
      const [overview, config] = await Promise.all([api('/api/overview'), api('/api/matching/config')]);
      const analysed = stats && stats.ai_matches !== null && stats.ai_matches !== undefined;
      $('dashboard-matches').textContent = analysed ? num.format(stats.ai_matches) : 'Not analyzed';
      $('dashboard-matches').classList.toggle('pending-value', !analysed);
      $('dashboard-matches-foot').textContent = analysed ? `${num.format(overview.auto_approved)} auto-mapped · ${num.format(overview.review_queue.manual + overview.review_queue.expert)} in review` : 'Run matching to score pairs';
      $('dashboard-conflicts').textContent = analysed ? num.format(stats.conflicts) : 'Not analyzed';
      $('dashboard-conflicts').classList.toggle('pending-value', !analysed);
      $('nav-conflicts').textContent = analysed ? num.format(overview.blocked_conflicts) : '—';
      $('nav-approvals').textContent = analysed ? num.format(overview.review_queue.manual + overview.review_queue.expert) : '—';
      const norm = detail?.normalization;
      const normalizedShare = norm && norm.total ? norm.successful / norm.total : 0;
      const mappedShare = stats && stats.total_materials ? overview.materials_mapped / stats.total_materials : 0;
      $('meter-normalized').style.width = `${normalizedShare * 100}%`;
      $('meter-normalized-text').textContent = norm && norm.total ? `${Math.round(normalizedShare * 100)}%` : '—';
      $('meter-mapped').style.width = `${mappedShare * 100}%`;
      $('meter-mapped-text').textContent = stats && stats.total_materials ? `${num.format(overview.materials_mapped)} / ${num.format(stats.total_materials)}` : '—';
      $('meter-queue-text').textContent = analysed ? `${num.format(overview.review_queue.manual)} MANUAL · ${num.format(overview.review_queue.expert)} EXPERT` : 'NOT ANALYZED';
      $('meter-engine-text').textContent = `${config.embeddings.toUpperCase()} · v${config.version}`;
      const line = $('system-line');
      line.classList.toggle('bad', !detail?.connected);
      line.textContent = detail?.connected ? (analysed && overview.blocked_conflicts ? `${num.format(overview.blocked_conflicts)} UNSAFE MERGES BLOCKED` : 'ALL SYSTEMS OPERATIONAL') : 'BACKEND UNAVAILABLE';
    } catch {
      $('system-line').classList.add('bad');
      $('system-line').textContent = 'DAY 3 API UNAVAILABLE';
    }
  }
  window.addEventListener('matriq:refreshed', (event) => { dashboard(event.detail); if (state.page !== 'dashboard') load(state.page); });

  async function lookup(event, cpseId, codeId, outId) {
    event.preventDefault();
    const out = $(outId); out.replaceChildren();
    const cpse = $(cpseId).value.trim(), code = $(codeId).value.trim();
    if (!cpse || !code) { out.textContent = 'Enter a CPSE and a material code.'; return; }
    try {
      const r = await api(`/api/lookup?cpse=${encodeURIComponent(cpse)}&code=${encodeURIComponent(code)}`);
      if (!r.cnmc_code) { out.textContent = 'Found, but not mapped to a CNMC yet.'; return; }
      const chip = el('button', 'code-chip solid', r.cnmc_code); chip.type = 'button'; chip.onclick = () => openCnmc(r.cnmc_code);
      out.append(chip, el('span', '', r.equivalents.length ? ` ≡ ${r.equivalents.map((e) => `${e.source_cpse}:${e.source_material_code}`).join('  ')}` : ' No equivalents in other CPSEs yet.'));
    } catch (error) { out.textContent = error.message; }
  }
  $('dash-lookup').addEventListener('submit', (e) => lookup(e, 'dash-lookup-cpse', 'dash-lookup-code', 'dash-lookup-result'));

  /* ---------------- matching page ---------------- */
  async function loadConfig() {
    const c = await api('/api/matching/config');
    $('w-sem').textContent = c.weights.semantic.toFixed(2);
    $('w-att').textContent = c.weights.attribute.toFixed(2);
    $('w-evi').textContent = c.weights.evidence.toFixed(2);
    $('t-auto').textContent = `≥ ${Math.round(c.thresholds.auto * 100)}%`;
    $('t-manual').textContent = `${Math.round(c.thresholds.manual * 100)}–${Math.round(c.thresholds.auto * 100)}%`;
    $('engine-meta').textContent = `ENGINE v${c.version} · EMBEDDINGS ${c.embeddings.toUpperCase()} · TOP-K ${c.top_k} PER RECORD · BLOCKED BY CATEGORY`;
  }
  async function loadMatchCounts() {
    const o = await api('/api/overview');
    const s = o.candidates_by_status;
    const total = Object.values(s).reduce((a, b) => a + b, 0);
    $('m-total').textContent = total ? num.format(total) : '—';
    $('m-auto').textContent = total ? num.format(s.auto_approved || 0) : '—';
    $('m-manual').textContent = total ? num.format(o.review_queue.manual) : '—';
    $('m-expert').textContent = total ? num.format(o.review_queue.expert) : '—';
    $('m-blocked').textContent = total ? num.format(o.blocked_conflicts) : '—';
  }
  async function loadCandidates() {
    const f = state.matchFilter;
    const q = new URLSearchParams({ limit: PAGE, offset: state.matchOffset });
    if (f === 'blocked') q.set('status', 'blocked'); else if (f) q.set('route', f);
    const r = await api(`/api/matching/candidates?${q}`);
    $('match-count').textContent = `${num.format(r.total)} pairs`;
    $('match-body').replaceChildren(...r.items.map((c) => {
      const open = el('button', 'details-button', 'Explain'); open.onclick = () => openCandidate(c.id, open);
      return el('tr', '', null, el('td', '', null, scoreCell(c)), el('td', '', null, record(c.left)), el('td', '', null, record(c.right)),
        el('td', '', null, el('span', `route ${routeClass(c)}`, routeLabel(c))), el('td', '', null, el('span', `status-text ${c.status}`, c.status.replace('_', ' '))), el('td', '', null, open));
    }));
    $('match-empty').hidden = r.total > 0;
    pager('match', state.matchOffset, r.total, (o) => { state.matchOffset = o; loadCandidates(); });
  }
  $('match-filter').addEventListener('click', (e) => {
    const b = e.target.closest('button'); if (!b) return;
    state.matchFilter = b.dataset.filter; state.matchOffset = 0;
    $('match-filter').querySelectorAll('button').forEach((x) => x.classList.toggle('on', x === b));
    loadCandidates().catch((err) => notice('matching-error', err.message));
  });
  $('run-matching').addEventListener('click', async () => {
    if (state.busy) return;
    state.busy = true; $('run-matching').disabled = true; $('run-matching-text').textContent = 'Running…';
    notice('matching-error', ''); notice('matching-progress', '> EMBEDDING RECORDS · SEARCHING NEIGHBOURS · SCORING PAIRS…');
    try {
      const pending = await api('/api/normalization/stats');
      if (pending.pending) await post('/api/normalize', { limit: 10000 });
      const r = await post('/api/matching/run', {});
      notice('matching-progress', `> DONE · ${num.format(r.materials)} records · ${num.format(r.candidates)} candidates · ${num.format(r.auto_approved)} auto-mapped · ${num.format(r.manual)} manual · ${num.format(r.expert)} expert · ${num.format(r.blocked_conflicts)} blocked`);
      state.matchOffset = 0;
      await window.MATRIQ.refresh();
    } catch (error) { notice('matching-progress', ''); notice('matching-error', error.message); }
    finally { state.busy = false; $('run-matching').disabled = false; $('run-matching-text').textContent = 'Run matching'; }
  });

  /* ---------------- candidate drawer ---------------- */
  let opener = null;
  async function openCandidate(id, from) {
    opener = from || null;
    const dialog = $('candidate-dialog'); notice('candidate-error', '');
    $('candidate-content').replaceChildren(el('div', 'loading-line', 'Loading candidate…'));
    if (!dialog.open) dialog.showModal();
    try { renderCandidate(await api(`/api/matching/candidates/${id}`)); }
    catch (error) { $('candidate-content').replaceChildren(); notice('candidate-error', error.message); }
  }
  function renderCandidate(c) {
    $('candidate-title').textContent = `Pair #${c.id} · ${pct(c.final_score)}`;
    $('candidate-subtitle').textContent = `${routeLabel(c)} route · ${c.relation} · status ${c.status.replace('_', ' ')}`;
    const breakdown = el('div', 'score-break', null,
      ...[['Semantic', c.semantic_score], ['Attribute', c.attribute_score], ['Evidence', c.evidence_score], ['Final', c.final_score]]
        .map(([k, v]) => el('div', '', null, el('small', '', k), el('strong', k === 'Final' ? scoreColor(c) : '', pct(v)))));
    const rows = [
      ...c.conflicts.map((x) => el('tr', 'bad', null, el('td', '', x.label), el('td', '', x.left), el('td', '', x.right))),
      ...c.missing.map((x) => el('tr', 'miss', null, el('td', '', x.label), el('td', '', x.left ?? '— not stated'), el('td', '', x.right ?? '— not stated'))),
      ...c.supporting.map((x) => el('tr', 'ok', null, el('td', '', x.label), el('td', '', x.value), el('td', '', x.value))),
    ];
    const table = el('div', 'table-scroll', null, el('table', 'attr-table', null, el('thead', '', null, el('tr', '', null, el('th', '', 'Attribute'), el('th', '', 'Left'), el('th', '', 'Right'))), el('tbody', '', null, rows)));
    const why = c.status === 'blocked' ? 'A critical specification differs. These records describe different materials, however similar the wording.'
      : c.route === 'auto' ? 'Every stated attribute agrees and nothing is left open, so this pair was mapped automatically.'
        : c.missing.length ? 'One record states a specification the other does not. An expert has to confirm it from the source documents.'
          : 'All compared attributes agree. An engineer confirms before the codes are linked.';
    const parts = [
      el('section', 'drawer-section', null, el('h3', '', 'Records'), el('div', 'pair', null, el('div', '', null, record(c.left)), el('div', '', null, record(c.right)))),
      el('section', 'drawer-section', null, el('h3', '', 'Score breakdown'), breakdown, el('p', 'drawer-explanation', why)),
      el('section', 'drawer-section', null, el('h3', '', 'Attribute check'), rows.length ? table : el('p', 'empty-copy', 'No structured attributes were extracted for this pair.')),
    ];
    if (c.status === 'pending' || c.status === 'blocked') {
      const comment = el('textarea'); comment.placeholder = c.status === 'blocked' ? 'Justification required to override a critical conflict' : 'Comment (optional)'; comment.maxLength = 2000; comment.setAttribute('aria-label', 'Decision comment');
      const approve = el('button', `button ${c.status === 'blocked' ? 'danger' : 'primary'}`, c.status === 'blocked' ? 'Override & approve' : 'Approve match');
      const reject = el('button', 'button ghost', c.status === 'blocked' ? 'Confirm different' : 'Reject');
      const act = async (action) => {
        approve.disabled = reject.disabled = true; notice('candidate-error', '');
        try {
          const r = await post(`/api/matching/candidates/${c.id}/decision`, { action, reviewer: $('reviewer-name').value.trim() || 'data.steward', comment: comment.value.trim() || null });
          renderCandidate(await api(`/api/matching/candidates/${c.id}`));
          if (r.cnmc_code) notice('candidate-error', '');
          window.MATRIQ.refresh();
        } catch (error) { notice('candidate-error', error.message); approve.disabled = reject.disabled = false; }
      };
      approve.onclick = () => act('approve'); reject.onclick = () => act('reject');
      parts.push(el('section', 'drawer-section', null, el('h3', '', 'Decision'), el('div', 'decision-form', null, comment, el('div', 'decision-actions', null, approve, reject))));
    } else {
      parts.push(el('section', 'drawer-section', null, el('h3', '', 'Decision'), el('p', '', `${c.status.replace('_', ' ').toUpperCase()} by ${c.reviewer || '—'}${c.comment ? ` · “${c.comment}”` : ''}`),
        c.left.cnmc_code ? (() => { const b = el('button', 'code-chip solid', c.left.cnmc_code); b.type = 'button'; b.onclick = () => openCnmc(c.left.cnmc_code); return b; })() : null));
    }
    $('candidate-content').replaceChildren(...parts);
  }
  $('close-candidate').addEventListener('click', () => $('candidate-dialog').close());
  $('candidate-dialog').addEventListener('close', () => { if (opener?.isConnected) opener.focus(); });

  /* ---------------- conflicts page ---------------- */
  async function loadConflicts() {
    const all = await api('/api/matching/candidates?status=blocked&limit=500');
    const counts = new Map();
    all.items.forEach((c) => c.conflicts.forEach((x) => counts.set(x.label, (counts.get(x.label) || 0) + 1)));
    $('conflict-total').textContent = `${num.format(all.total)} blocked`;
    const max = Math.max(1, ...counts.values());
    $('conflict-chart').replaceChildren(...[...counts].sort((a, b) => b[1] - a[1]).map(([name, n]) => {
      const track = el('div', 'category-track'), fill = el('div', 'category-fill red'); fill.style.width = `${n / max * 100}%`; track.append(fill);
      return el('div', 'category-row', null, el('span', 'category-name', name), track, el('span', 'category-number c-red', num.format(n)));
    }));
    if (!counts.size) $('conflict-chart').append(el('p', 'empty-copy', 'No conflicts recorded yet.'));
    const page = await api(`/api/matching/candidates?status=blocked&limit=${PAGE}&offset=${state.conflictOffset}`);
    $('conflict-list').replaceChildren(...page.items.map((c) => {
      const explain = el('button', 'button ghost small', 'Explain'); explain.onclick = () => openCandidate(c.id, explain);
      const reject = el('button', 'button small primary', 'Confirm different');
      reject.onclick = async () => { reject.disabled = true; try { await post(`/api/matching/candidates/${c.id}/decision`, { action: 'reject', reviewer: $('reviewer-name').value.trim() || 'data.steward' }); loadConflicts(); window.MATRIQ.refresh(); } catch (error) { reject.disabled = false; alertInline(c, error); } };
      return el('article', 'pair-card conflict', null,
        el('div', 'pair-card-top', null, el('div', 'left', null, el('span', 'route blocked', 'Blocked'), el('span', 'status-text', `text match ${pct(c.semantic_score)} · specs agree ${pct(c.attribute_score)}`))),
        el('div', 'pair', null, el('div', '', null, record(c.left)), el('div', '', null, record(c.right))),
        clashChips(c, { includeMissing: false }), el('div', 'pair-actions', null, explain, reject));
    }));
    $('conflict-empty').hidden = page.total > 0;
    pager('conflict', state.conflictOffset, page.total, (o) => { state.conflictOffset = o; loadConflicts(); });
  }
  function alertInline(_c, error) { notice('global-error', error.message); }

  /* ---------------- approvals page ---------------- */
  async function loadQueue() {
    const o = await api('/api/overview');
    $('q-manual').textContent = num.format(o.review_queue.manual);
    $('q-expert').textContent = num.format(o.review_queue.expert);
    const r = await api(`/api/matching/candidates?status=pending&route=${state.queueRoute}&limit=${PAGE}&offset=${state.queueOffset}`);
    state.queueItems = r.items;
    $('select-all').checked = false;
    $('queue-list').replaceChildren(...r.items.map((c) => {
      const box = el('input'); box.type = 'checkbox'; box.value = c.id; box.setAttribute('aria-label', `Select pair ${c.id}`); box.onchange = syncBulk;
      const explain = el('button', 'button ghost small', 'Explain'); explain.onclick = () => openCandidate(c.id, explain);
      const approve = el('button', 'button primary small', 'Approve'), reject = el('button', 'button ghost small', 'Reject');
      const decide = async (action) => {
        approve.disabled = reject.disabled = true;
        try {
          const res = await post(`/api/matching/candidates/${c.id}/decision`, { action, reviewer: $('reviewer-name').value.trim() || 'data.steward' });
          notice('approval-notice', action === 'approve' ? `Pair #${c.id} approved → ${res.cnmc_code}` : `Pair #${c.id} rejected. Both records keep separate codes.`);
          notice('approval-error', '');
          await loadQueue(); window.MATRIQ.refresh();
        } catch (error) { notice('approval-error', error.message); approve.disabled = reject.disabled = false; }
      };
      approve.onclick = () => decide('approve'); reject.onclick = () => decide('reject');
      const label = el('label', 'check', null, box, el('span', '', `#${c.id}`));
      return el('article', `pair-card ${c.route}`, null,
        el('div', 'pair-card-top', null, el('div', 'left', null, scoreCell(c), el('span', `route ${c.route}`, routeLabel(c)))),
        el('div', 'pair', null, el('div', '', null, record(c.left)), el('div', '', null, record(c.right))),
        clashChips(c, { includeOk: true }), el('div', 'pair-actions', null, label, explain, reject, approve));
    }));
    $('queue-empty').hidden = r.total > 0;
    pager('queue', state.queueOffset, r.total, (off) => { state.queueOffset = off; loadQueue(); });
    syncBulk();
  }
  function selectedIds() { return [...$('queue-list').querySelectorAll('input[type=checkbox]:checked')].map((b) => Number(b.value)); }
  function syncBulk() { const n = selectedIds().length; $('bulk-approve').disabled = $('bulk-reject').disabled = n === 0; $('bulk-approve').textContent = n ? `Approve ${n}` : 'Approve selected'; }
  $('select-all').addEventListener('change', (e) => { $('queue-list').querySelectorAll('input[type=checkbox]').forEach((b) => { b.checked = e.target.checked; }); syncBulk(); });
  async function bulk(action) {
    const ids = selectedIds(); if (!ids.length) return;
    $('bulk-approve').disabled = $('bulk-reject').disabled = true;
    try {
      const r = await post('/api/matching/candidates/bulk', { ids, action, reviewer: $('reviewer-name').value.trim() || 'data.steward' });
      notice('approval-notice', `${r.done.length} pair${r.done.length === 1 ? '' : 's'} ${action === 'approve' ? 'approved' : 'rejected'}.`);
      notice('approval-error', r.errors.length ? `${r.errors.length} could not be decided: ${r.errors[0].detail}` : '');
      await loadQueue(); window.MATRIQ.refresh();
    } catch (error) { notice('approval-error', error.message); syncBulk(); }
  }
  $('bulk-approve').addEventListener('click', () => bulk('approve'));
  $('bulk-reject').addEventListener('click', () => bulk('reject'));
  $('queue-filter').addEventListener('click', (e) => {
    const b = e.target.closest('button'); if (!b) return;
    state.queueRoute = b.dataset.route; state.queueOffset = 0;
    $('queue-filter').querySelectorAll('button').forEach((x) => x.classList.toggle('on', x === b));
    loadQueue().catch((err) => notice('approval-error', err.message));
  });
  $('finalize-cnmc').addEventListener('click', async () => {
    $('finalize-cnmc').disabled = true;
    try { const r = await post('/api/cnmc/finalize', {}); notice('approval-notice', `${num.format(r.created)} unique item${r.created === 1 ? '' : 's'} received their own national code.`); window.MATRIQ.refresh(); }
    catch (error) { notice('approval-error', error.message); }
    finally { $('finalize-cnmc').disabled = false; }
  });

  /* ---------------- CNMC & procurement page ---------------- */
  let cnmcTimer = null;
  async function loadCnmcList() {
    const q = $('cnmc-search').value.trim();
    const r = await api(`/api/cnmc?limit=100${q ? `&q=${encodeURIComponent(q)}` : ''}`);
    $('cnmc-body').replaceChildren(...r.items.map((c) => {
      const tr = el('tr', '', null, el('td', 'mono-code', c.code), el('td', '', c.standard_description), el('td', '', num.format(c.member_count)), el('td', '', num.format(c.cpse_count)), el('td', '', `v${c.version}`));
      tr.tabIndex = 0; tr.onclick = () => openCnmc(c.code); tr.onkeydown = (e) => { if (e.key === 'Enter') openCnmc(c.code); };
      return tr;
    }));
    $('cnmc-empty').hidden = r.total > 0;
  }
  $('cnmc-search').addEventListener('input', () => { clearTimeout(cnmcTimer); cnmcTimer = setTimeout(loadCnmcList, 250); });
  async function loadAnalytics() {
    const [o, ins, audit] = await Promise.all([api('/api/overview'), api('/api/procurement/insights'), api('/api/audit?limit=60')]);
    $('a-cnmc').textContent = o.active_cnmcs ? num.format(o.active_cnmcs) : '—';
    $('a-cnmc-foot').textContent = o.records_per_cnmc ? `${o.records_per_cnmc} records per code` : 'National codes issued';
    $('a-shared').textContent = o.active_cnmcs ? num.format(o.cross_cpse_cnmcs) : '—';
    const t = ins.totals;
    $('a-savings').textContent = t.potential_savings === null ? '—' : inr.format(t.potential_savings);
    $('a-savings').title = t.potential_savings === null ? '' : inrFull.format(t.potential_savings);
    $('a-dead').textContent = t.dead_stock_value === null ? '—' : inr.format(t.dead_stock_value);
    $('inventory-status').textContent = ins.inventory_loaded ? `Snapshot loaded. ${num.format(t.shared_cnmcs)} national codes have prices from 2+ CPSEs.` : 'No inventory snapshot yet: procurement figures stay empty instead of being estimated. Upload a CSV with source_cpse, source_material_code, plant, unit_price, stock_qty, annual_demand, last_issue_date.';
    $('joint-body').replaceChildren(...ins.joint_procurement.slice(0, 25).map((j) => el('tr', '', null,
      el('td', 'mono-code', j.cnmc_code), el('td', '', j.standard_description), el('td', '', j.cpses.join(' · ')), el('td', '', num.format(j.annual_demand)),
      el('td', 'c-lime', inrFull.format(j.best_price)), el('td', '', inrFull.format(j.worst_price)), el('td', 'c-amber', j.price_spread_pct === null ? '—' : `${j.price_spread_pct}%`), el('td', 'c-lime', inrFull.format(j.savings)))));
    if (!ins.joint_procurement.length) $('joint-body').append(el('tr', '', null, el('td', 'empty-copy', ins.inventory_loaded ? 'No CNMC is bought by two or more CPSEs yet. Approve more matches.' : 'Upload an inventory snapshot to compare prices.')));
    $('transfer-list').replaceChildren(...ins.stock_transfers.slice(0, 8).map((x) => el('div', 'transfer', null,
      el('div', 'transfer-route', null, el('span', 'code-chip', x.from_cpse), el('span', '', x.from_plant || ''), icon('arrow'), el('span', 'code-chip solid', x.to_cpse), el('span', '', x.to_plant || '')),
      el('span', '', x.standard_description), el('small', '', `${num.format(x.qty)} units idle for ${num.format(x.idle_days)} days · worth ${inrFull.format(x.value)}`))));
    if (!ins.stock_transfers.length) $('transfer-list').append(el('p', 'empty-copy', ins.inventory_loaded ? 'No idle stock matches another CPSE\'s demand.' : 'Needs an inventory snapshot.'));
    $('audit-list').replaceChildren(...audit.map((a) => el('li', '', null, el('time', '', a.ts.replace('T', ' ').slice(0, 19)), el('b', '', `${a.action.replace(/_/g, ' ')}`),
      el('span', '', `${a.actor} · ${a.entity}${a.entity_id ? ` ${a.entity_id}` : ''}${a.details && a.details.cnmc_code ? ` → ${a.details.cnmc_code}` : ''}${a.details && a.details.comment ? ` · “${a.details.comment}”` : ''}`))));
    await loadCnmcList();
  }
  $('inventory-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const file = $('inventory-file').files[0];
    if (!file) { notice('inventory-msg', 'Choose a CSV file first.'); return; }
    const form = new FormData(); form.append('file', file);
    $('inventory-button').disabled = true;
    try { const r = await api('/api/inventory/import', { method: 'POST', body: form }); $('inventory-msg').className = 'notice success'; notice('inventory-msg', `Imported ${num.format(r.imported_count)} inventory rows from ${r.source_filename}.`); await loadAnalytics(); }
    catch (error) { $('inventory-msg').className = 'notice error'; notice('inventory-msg', error.message); }
    finally { $('inventory-button').disabled = false; }
  });

  async function openCnmc(code) {
    const dialog = $('cnmc-dialog');
    $('cnmc-content').replaceChildren(el('div', 'loading-line', 'Loading…'));
    if ($('candidate-dialog').open) $('candidate-dialog').close();
    if (!dialog.open) dialog.showModal();
    try {
      const c = await api(`/api/cnmc/${encodeURIComponent(code)}`);
      $('cnmc-title').textContent = c.code;
      $('cnmc-subtitle').textContent = `${c.standard_description} · version ${c.version}${c.status !== 'active' ? ` · ${c.status} into ${c.merged_into}` : ''}`;
      const attrs = Object.entries(c.attributes);
      $('cnmc-content').replaceChildren(
        el('section', 'drawer-section', null, el('h3', '', 'Standard attributes'), attrs.length ? el('dl', 'detail-grid', null, attrs.map(([k, v]) => el('div', '', null, el('dt', '', k), el('dd', '', v)))) : el('p', 'empty-copy', 'No structured attributes.')),
        el('section', 'drawer-section', null, el('h3', '', `Legacy codes (${c.members.length})`), el('p', 'drawer-explanation', 'Each CPSE keeps its own code. The CNMC links them; nothing is deleted.'),
          el('div', 'members', null, c.members.map((m) => el('div', 'member', null, el('span', 'code-chip', m.source_cpse), el('span', 'mono-code', m.source_material_code), el('span', '', m.description))))),
        el('section', 'drawer-section', null, el('h3', '', 'History'), el('ol', 'audit-list', null, c.history.map((h) => el('li', '', null, el('time', '', h.ts.replace('T', ' ').slice(0, 19)), el('b', '', h.action.replace(/_/g, ' ')), el('span', '', `${h.actor}${h.details && h.details.comment ? ` · “${h.details.comment}”` : ''}`))))));
    } catch (error) { $('cnmc-content').replaceChildren(el('div', 'notice error', error.message)); }
  }
  $('close-cnmc').addEventListener('click', () => $('cnmc-dialog').close());

  /* ---------------- page loading ---------------- */
  function load(page) {
    const run = { matching: () => Promise.all([loadConfig(), loadMatchCounts(), loadCandidates()]), conflicts: loadConflicts, approvals: loadQueue, analytics: loadAnalytics }[page];
    if (run) run().catch((error) => notice('global-error', `Could not load this page. ${error.message}`));
  }
  window.addEventListener('matriq:route', (event) => { state.page = event.detail.page; load(state.page); });
  // app.js routes before this file loads, so pick up the initial page here.
  state.page = location.hash.slice(1) || 'dashboard';
  load(state.page);
})();
