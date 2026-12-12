/* Governance: approval queue, unified materials, analytics, audit history and exports.
   Every value from the API is rendered as text. Reviewer names are demo attribution, not authenticated identities. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const n = (tag, cls = '', text) => { const item = document.createElement(tag); if (cls) item.className = cls; if (text !== undefined) item.textContent = String(text); return item; };
  const named = (tag, id, cls = '', text) => { const item = n(tag, cls, text); item.id = id; return item; };
  const fmt = (value) => value === null || value === undefined ? 'Unavailable' : new Intl.NumberFormat().format(value);
  const time = (value) => value ? new Date(value).toLocaleString() : 'Unknown';
  const readable = (value) => String(value ?? 'Unknown').replaceAll('_', ' ');
  const title = (value) => readable(value).replace(/^./, (c) => c.toUpperCase());
  const types = { POTENTIAL_DUPLICATE: 'Potential duplicate', REVIEW_REQUIRED: 'Review required', SPECIFICATION_CONFLICT: 'Specification conflict', LOW_SIMILARITY: 'Low similarity' };
  const typeStyles = { POTENTIAL_DUPLICATE: 'normalized', REVIEW_REQUIRED: 'warning', SPECIFICATION_CONFLICT: 'failed', LOW_SIMILARITY: 'raw' };
  const statusStyles = { approved: 'normalized', rejected: 'failed', deferred: 'warning', pending: 'raw' };
  const views = Object.fromEntries(['approvals', 'unified', 'audit'].map((key) => [key, { page: 1, size: 20, token: 0, loaded: false, total: 0 }]));
  const dialog = $('governance-dialog');
  let metrics = null, metricsToken = 0, drawerToken = 0, opener, detail = null, busy = false, workspaceBusy = false, matchingBusy = false, confirmation = null, retry = null, exportBusy = false;

  const status = (id, message, error = false) => { const item = $(id); item.textContent = message; item.hidden = !message; item.className = error ? 'notice error' : 'notice success'; };
  function svgIcon(name) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); svg.setAttribute('class', 'icon'); svg.setAttribute('aria-hidden', 'true');
    const use = document.createElementNS(svg.namespaceURI, 'use'); use.setAttribute('href', `#i-${name}`); svg.append(use); return svg;
  }
  function button(label, action, cls = 'secondary', id) { const item = n('button', `button ${cls}`, label); item.type = 'button'; if (id) item.id = id; item.addEventListener('click', action); return item; }
  function linkButton(label, action) { const item = n('button', 'link-button', label); item.type = 'button'; item.addEventListener('click', action); return item; }
  function stateBadge(kind, text) { return n('span', `state-badge state-${kind}`, text); }
  function typeBadge(classification) { return stateBadge(typeStyles[classification] || 'raw', types[classification] || classification); }
  function statusBadge(value) { return stateBadge(statusStyles[value] || 'raw', title(value)); }

  // Readable key/value rendering for stored JSON (instead of raw JSON dumps).
  function kv(value, depth = 0) {
    if (value === null || value === undefined || value === '') return n('span', 'unknown-value', 'Unknown');
    if (depth > 5) return n('span', '', JSON.stringify(value));
    if (Array.isArray(value)) {
      if (!value.length) return n('span', 'muted', 'None');
      if (value.every((item) => item === null || typeof item !== 'object')) return n('span', '', value.map((item) => String(item ?? 'Unknown')).join(', '));
      const stack = n('div', 'kv-stack'); value.forEach((item) => stack.append(kv(item, depth + 1))); return stack;
    }
    if (typeof value === 'object') {
      const list = n('dl', 'kv-list');
      for (const [key, item] of Object.entries(value)) { const row = n('div'), dd = n('dd'); dd.append(kv(item, depth + 1)); row.append(n('dt', '', title(key)), dd); list.append(row); }
      return list.children.length ? list : n('span', 'muted', 'None');
    }
    return n('span', '', String(value));
  }
  function disclosure(label, value, parent) { const box = n('details', 'disclosure'); box.append(n('summary', '', label), kv(value)); parent.append(box); return box; }

  async function api(path, options = {}, download = false) {
    const controller = new AbortController(), timer = setTimeout(() => controller.abort(), options.method === 'POST' ? 120000 : 45000);
    try {
      const response = await fetch(path, { ...options, signal: controller.signal });
      if (!response.ok) {
        const data = await response.json().catch(() => ({})), d = data.detail;
        const message = typeof d === 'string' ? d : Array.isArray(d) ? d.map((item) => item.msg).join('; ') : d?.message || `Request failed (HTTP ${response.status}).`;
        const reasons = [...(d?.conflicting_attributes || []), ...(d?.missing_or_ambiguous_attributes || [])].map((item) => `${readable(item.attribute)}: ${readable(item.reason)}`).join('; ');
        throw new Error(message + (reasons ? ` ${reasons}` : ''));
      }
      return download ? response : await response.json();
    } catch (error) {
      if (error.name === 'AbortError') throw new Error('Request timed out. A decision may have been saved — refresh before retrying.');
      if (error instanceof TypeError) throw new Error('Cannot reach the backend. Check the connection and refresh.');
      throw error;
    } finally { clearTimeout(timer); }
  }
  function fillSelect(id, values, caption) {
    const item = $(id), before = item.value;
    item.replaceChildren(new Option(caption, ''));
    [...new Set(values.filter((value) => value !== null && value !== undefined && value !== ''))].sort().forEach((value) => item.add(new Option(value, value)));
    if ([...item.options].some((option) => option.value === before)) item.value = before;
  }
  function scope(run) {
    if (!run) return 'No completed matching run yet. Normalize materials and run AI Matching first.';
    return `Run #${run.id} · ${time(run.completed_at || run.created_at)} · algorithm ${run.algorithm_version}${run.stale ? ' · STALE: data or rules changed — run matching again before approving.' : ''}`;
  }

  // ---------- Export cards ----------
  const DATASETS = [
    ['materials', 'Original materials', 'Codes, descriptions and import provenance.'],
    ['normalized', 'Normalized materials', 'Derived descriptions, attributes and warnings.'],
    ['matches', 'Matching results', 'Similarity scores, classification and review state.'],
    ['conflicts', 'Specification conflicts', 'Conflicting specifications with source evidence.'],
    ['unified', 'Unified material master', 'Canonical records and their provenance.'],
    ['mappings', 'Source-to-unified mappings', 'Each mapped source record and its evidence.'],
    ['audit', 'Approval audit history', 'Every decision with reviewer, reason and time.'],
  ];
  for (const [dataset, heading, copy] of DATASETS) {
    const card = n('article', 'panel export-card');
    const iconBox = n('span', 'export-icon'); iconBox.append(svgIcon('file'));
    const actions = n('div', 'export-actions');
    for (const format of ['csv', 'xlsx']) {
      const trigger = button('', (event) => download(dataset, format, event.currentTarget), 'secondary small', `export-${dataset}-${format}`);
      trigger.append(svgIcon('download'), n('span', 'label', format.toUpperCase()));
      trigger.setAttribute('aria-label', `Download ${heading} as ${format.toUpperCase()}`);
      actions.append(trigger);
    }
    card.append(iconBox, n('h2', '', heading), n('p', '', copy), actions);
    $('export-grid').append(card);
  }

  // ---------- Metrics, scopes and charts ----------
  async function loadMetrics() {
    const token = ++metricsToken;
    $('analytics-loading').hidden = false; $('analytics-refresh').disabled = true; $('exports-refresh').disabled = true;
    try {
      const value = await api('/api/analytics'); if (token !== metricsToken) return; metrics = value;
      for (const key of ['pending', 'approved', 'rejected', 'deferred']) $(`approval-${key}`).textContent = fmt(value.decisions_current_run[key]);
      $('dashboard-approvals').textContent = fmt(value.decisions_current_run.pending);
      $('dashboard-unified').textContent = fmt(value.unified_material_groups);
      const coverage = value.harmonization_coverage_pct === null ? 'Not available' : `${value.harmonization_coverage_pct.toFixed(1)}%`;
      $('dashboard-coverage').textContent = coverage; $('analytics-coverage').textContent = coverage;
      for (const [id, key] of [['mapped', 'mapped_source_records'], ['groups', 'unified_material_groups'], ['total', 'total_imported_source_records']]) $(`analytics-${id}`).textContent = fmt(value[key]);
      const run = value.matching.run;
      $('dashboard-governance-scope').textContent = run ? `Pending count from run #${run.id}${run.stale ? ' (stale)' : ''}. Coverage counts all saved mappings.` : 'No completed matching run yet.';
      $('approvals-scope').textContent = scope(run);
      $('approvals-scope').classList.toggle('is-stale', Boolean(run?.stale));
      $('analytics-scope').textContent = `${scope(run)} Record, pair and attribute counts are shown separately; coverage is not a validation score.`;
      $('exports-scope').textContent = run ? `Match and conflict exports use the latest completed run (#${run.id}${run.stale ? ', stale' : ''}). Other datasets export their current tables.` : 'No completed matching run yet — match and conflict exports will be empty.';
      $('exports-current-run').disabled = !run;
      fillSelect('approvals-category', value.matching.facets.categories, 'All categories');
      fillSelect('approvals-source', value.matching.facets.sources, 'All sources');
      fillSelect('unified-category', value.unified_category_distribution.map((item) => item.normalized_category), 'All categories');
      fillSelect('unified-source', value.cpse_source_distribution.map((item) => item.source_cpse), 'All sources');
      renderCharts(value); status('analytics-error', ''); status('exports-error', '');
    } catch (error) {
      if (token !== metricsToken) return; metrics = null;
      for (const id of ['dashboard-approvals', 'dashboard-unified', 'dashboard-coverage', 'analytics-coverage', 'analytics-mapped', 'analytics-groups', 'analytics-total', ...['pending', 'approved', 'rejected', 'deferred'].map((s) => `approval-${s}`)]) $(id).textContent = 'Unavailable';
      $('dashboard-governance-scope').textContent = error.message; $('analytics-charts').replaceChildren(); status('analytics-error', error.message, true);
      $('approvals-scope').textContent = 'Review metrics are unavailable. Refresh to reconnect.';
      $('analytics-scope').textContent = 'Run scope is unavailable. Refresh to reconnect.';
      $('exports-scope').textContent = 'Matching run is unavailable. Refresh before exporting a pinned run.';
      $('exports-current-run').disabled = true;
      if (location.hash === '#exports') status('exports-error', error.message, true);
    } finally { if (token === metricsToken) { $('analytics-loading').hidden = true; $('analytics-refresh').disabled = false; $('exports-refresh').disabled = false; } }
  }
  function renderCharts(value) {
    const container = $('analytics-charts'); container.replaceChildren();
    const datasets = [
      ['Categories', 'Source records', value.material_category_distribution.map((item) => [item.category || 'Uncategorized', item.source_records]), 'accent'],
      ['CPSE sources', 'Source records', value.cpse_source_distribution.map((item) => [item.source_cpse, item.source_records]), 'violet'],
      ['Match classifications', 'Candidate pairs · displayed run', Object.entries(value.matching.classification_counts).map(([k, v]) => [types[k] || k, v]), 'accent'],
      ['Review decisions', 'Candidate pairs · displayed run', Object.entries(value.decisions_current_run).map(([k, v]) => [title(k), v]), 'success'],
      ['Conflicting attributes', 'Attribute occurrences · a pair may count more than once', value.conflict_attribute_distribution.map((item) => [title(item.attribute), item.conflicting_attribute_occurrences]), 'danger'],
    ];
    const colors = { accent: 'var(--accent)', violet: 'var(--violet)', success: 'var(--success)', danger: 'var(--danger)' };
    datasets.forEach(([heading, unit, rows, color]) => {
      const card = n('article', 'panel chart-card'); card.append(n('h2', '', heading), n('p', '', unit));
      const list = n('ul', 'chart-bars'), max = Math.max(1, ...rows.map((row) => row[1]));
      rows.forEach(([label, total]) => {
        const li = n('li'), summary = n('div', 'chart-label'); summary.append(n('span', '', label), n('strong', '', fmt(total)));
        const track = n('div', 'bar-track'), fill = n('div', 'bar-fill'); track.setAttribute('aria-hidden', 'true');
        fill.style.width = `${total ? Math.max(2, (total / max) * 100) : 0}%`; fill.style.background = colors[color];
        track.append(fill); li.append(summary, track); li.title = `${label}: ${fmt(total)} ${unit}`; list.append(li);
      });
      if (!rows.length) card.append(n('p', 'empty-copy', 'No data yet.')); else card.append(list);
      container.append(card);
    });
  }

  // ---------- Lists ----------
  const ENDPOINTS = { approvals: 'approvals', unified: 'unified-materials', audit: 'audit-log' };
  const FIELDS = { approvals: ['search', 'classification', 'status', 'category', 'source', 'sort'], unified: ['search', 'category', 'source'], audit: ['reviewer', 'action', 'unified_id'] };
  const NOUNS = { approvals: 'candidate pairs', unified: 'unified groups', audit: 'decision events' };
  const EMPTY = {
    approvals: 'No candidate pairs for these filters. Run AI Matching if no completed run exists.',
    unified: 'No unified materials yet — the first approved pair creates one.',
    audit: 'No audit events for these filters.',
  };
  async function loadList(key) {
    const view = views[key], token = ++view.token;
    $(`${key}-loading`).hidden = false; status(`${key}-error`, ''); $(`${key}-previous`).disabled = true; $(`${key}-next`).disabled = true;
    const params = new URLSearchParams({ limit: view.size, offset: (view.page - 1) * view.size });
    FIELDS[key].forEach((field) => { const value = $(`${key}-${field}`).value.trim(); if (value) params.set(field, value); });
    try {
      const result = await api(`/api/${ENDPOINTS[key]}?${params}`); if (token !== view.token) return;
      view.total = result.total; view.loaded = true;
      if (view.page > 1 && (view.page - 1) * view.size >= result.total) { view.page = 1; return loadList(key); }
      if (key === 'approvals') $('approvals-scope').textContent = scope(result.run);
      const rows = result.items.map((row) => renderRow(key, row)); $(`${key}-body`).replaceChildren(...rows);
      $(`${key}-empty`).hidden = rows.length > 0; $(`${key}-empty`).textContent = EMPTY[key];
      const pages = Math.max(1, Math.ceil(result.total / view.size));
      $(`${key}-info`).textContent = `${fmt(result.total)} ${NOUNS[key]} · Page ${view.page} of ${pages}`;
      $(`${key}-previous`).disabled = view.page === 1; $(`${key}-next`).disabled = view.page >= pages;
    } catch (error) {
      if (token !== view.token) return;
      view.loaded = false; $(`${key}-body`).replaceChildren(); $(`${key}-empty`).hidden = true; $(`${key}-info`).textContent = 'Records unavailable'; status(`${key}-error`, error.message, true);
    } finally { if (token === view.token) $(`${key}-loading`).hidden = true; }
  }
  function sourceCell(record) {
    const cell = n('td', 'pair-material'), description = n('p', 'pair-description', record.description);
    description.title = record.description;
    cell.append(n('span', 'material-code', record.source_material_code), n('span', 'source-tag', record.source_cpse), description); return cell;
  }
  function textCell(value, cls = '') { return n('td', cls, value ?? 'Unknown'); }
  function badgeCell(badge) { const cell = n('td'); cell.append(badge); return cell; }
  function actionCell(label, action) { const cell = n('td', 'actions'); const trigger = n('button', 'details-button', label); trigger.type = 'button'; trigger.addEventListener('click', (event) => action(event.currentTarget)); cell.append(trigger); return cell; }
  function renderRow(key, row) {
    const tr = n('tr');
    if (key === 'approvals') {
      tr.dataset.candidateId = row.id;
      const scoreCell = textCell(`${row.combined_score.toFixed(2)} / 100`, 'pair-score');
      const meter = n('span', 'score-meter'), fill = n('span'); fill.style.width = `${Math.max(0, Math.min(100, row.combined_score))}%`; meter.append(fill); scoreCell.append(meter);
      tr.append(sourceCell(row.left_snapshot), sourceCell(row.right_snapshot), scoreCell, badgeCell(typeBadge(row.classification)), badgeCell(statusBadge(row.review_status)),
        actionCell('Review', (trigger) => openReview(row.id, trigger)));
    } else if (key === 'unified') {
      tr.append(textCell(row.unified_code, 'material-code'), textCell(row.canonical_description), textCell(row.normalized_category), textCell(fmt(row.mapped_source_records), 'numeric'),
        textCell(`${fmt(row.distinct_cpse_sources)} CPSEs`, 'numeric'), textCell(time(row.created_at)), actionCell('View', (trigger) => openGroup(row.id, trigger)));
    } else {
      const candidate = n('td'); candidate.append(linkButton(`#${row.candidate_id}`, (event) => openReview(row.candidate_id, event.currentTarget)), n('p', 'muted', `Sources ${row.left_material_id} / ${row.right_material_id}`));
      const code = n('td');
      if (row.unified_code) code.append(linkButton(row.unified_code, (event) => openGroup(row.unified_material_id, event.currentTarget))); else code.append(n('span', 'muted', 'No mapping'));
      tr.append(textCell(row.reviewer), badgeCell(statusBadge(row.action)), textCell(row.reason), candidate, code, textCell(row.created_at));
    }
    const headings = [...document.querySelectorAll(`#page-${key} thead th`)];
    [...tr.children].forEach((cell, index) => { if (headings[index]) cell.dataset.label = headings[index].textContent; });
    return tr;
  }

  // ---------- Review drawer ----------
  function openDrawer(heading, trigger) {
    opener = trigger; const token = ++drawerToken; detail = null; confirmation = null; retry = null;
    $('governance-dialog-title').textContent = heading; $('governance-detail').replaceChildren(n('p', 'loading-bar', 'Loading stored details…')); status('governance-dialog-error', '');
    if (!dialog.open) dialog.showModal(); document.body.classList.add('modal-open'); return token;
  }
  function attribute(value) {
    if (value === null || value === undefined) return n('p', 'unknown-value', 'Unknown / not supplied');
    if (Array.isArray(value)) return n('p', '', value.map(readable).join('; ') || 'None');
    if (typeof value !== 'object') return n('p', '', value);
    const wrap = n('div', 'pair-attribute');
    wrap.append(n('strong', 'attribute-value', `${Array.isArray(value.value) ? value.value.join(' × ') : value.value ?? 'Unknown'}${value.unit ? ` ${value.unit}` : ''}`));
    if (value.system || value.meaning) wrap.append(n('p', 'attribute-qualifiers', `${value.system || ''} ${readable(value.meaning || '')}`.trim()));
    if (value.ambiguous) wrap.append(n('p', 'attribute-qualifiers', 'Ambiguous specification'));
    for (const evidence of value.evidence || []) wrap.append(n('code', 'source-evidence', `${evidence.text ?? 'Unknown evidence'}${evidence.reference ? ` · ${evidence.reference}` : ''}`));
    return wrap;
  }
  function comparison(entry) {
    const box = n('article', `pair-specification${entry.reason?.includes('different') ? ' has-conflict' : ''}`);
    box.append(n('h4', '', title(entry.attribute)), n('p', 'spec-reason', title(entry.reason)));
    const sides = n('div', 'pair-columns');
    ['left', 'right'].forEach((side) => { const col = n('div', 'spec-side'); col.append(n('span', 'field-label', side), attribute(entry[side])); sides.append(col); });
    box.append(sides); return box;
  }
  function renderReviewState() {
    const line = $('governance-review-state'); if (!line || !detail) return;
    line.replaceChildren(typeBadge(detail.classification), statusBadge(detail.review_status), n('span', 'muted', `Algorithm ${detail.run.algorithm_version}`));
  }
  async function openReview(id, trigger) {
    const token = openDrawer(`Candidate #${id}`, trigger);
    try {
      const [candidate, stats] = await Promise.all([api(`/api/matches/${id}`), api('/api/matching/stats')]); if (token !== drawerToken || !dialog.open) return;
      detail = candidate; detail.historical = candidate.run.id !== stats.run?.id;
      const content = $('governance-detail');
      content.replaceChildren(named('div', 'governance-review-state', 'review-state'), n('p', 'drawer-explanation', scope(candidate.run)));
      renderReviewState();
      const scores = n('div', 'pair-score-grid');
      for (const [label, key] of [['TF-IDF cosine', 'cosine_similarity'], ['RapidFuzz', 'rapidfuzz_similarity'], ['Combined similarity', 'combined_score']]) {
        const card = n('article', `pair-score-card${key === 'combined_score' ? ' highlight' : ''}`); card.append(n('span', '', label), n('strong', '', `${candidate[key].toFixed(2)} / 100`)); scores.append(card);
      }
      content.append(scores);
      const pair = n('div', 'pair-columns');
      for (const side of ['left', 'right']) {
        const record = candidate[`${side}_snapshot`], col = n('section', 'side-card');
        col.append(n('h3', '', `${side} source`), n('span', 'material-code', record.source_material_code), n('span', 'source-tag', record.source_cpse),
          n('span', 'field-label', 'Original description'), n('p', '', record.description), n('span', 'field-label', 'Normalized description'), n('p', '', record.normalized_description ?? 'Not available'),
          n('p', 'meta', `${record.normalized_category ?? 'Unknown category'} · UOM ${record.normalized_uom ?? 'unknown'} · source ID ${record.id}`));
        const attrs = n('details', 'disclosure'); attrs.append(n('summary', '', 'All extracted attributes'));
        const entries = Object.entries(record.extracted_attributes || {});
        if (!entries.length) attrs.append(n('p', 'muted', 'None extracted.'));
        for (const [name, value] of entries) { const item = n('div', 'attribute-card'); item.append(n('h4', '', title(name)), attribute(value)); attrs.append(item); }
        col.append(attrs); pair.append(col);
      }
      content.append(pair);
      for (const [heading, key] of [['Conflicting values', 'conflicting_attributes'], ['Matching attributes', 'matching_attributes'], ['Missing or ambiguous specifications', 'missing_or_ambiguous_attributes']]) {
        const block = n('section', 'drawer-section'); block.append(n('h3', '', heading));
        block.append(...(candidate[key].length ? candidate[key].map(comparison) : [n('p', 'drawer-explanation', 'None reported for this pair.')])); content.append(block);
      }
      content.append(n('p', 'drawer-explanation', candidate.explanation.summary));
      if (candidate.review_decision) disclosure('Stored decision and evidence', candidate.review_decision, content);
      reviewForm(content); syncDecision();
    } catch (error) { if (token === drawerToken) { $('governance-detail').replaceChildren(); status('governance-dialog-error', error.message, true); } }
  }
  function reviewForm(content) {
    const form = named('form', 'review-form', 'review-form'); form.addEventListener('submit', (event) => event.preventDefault());
    form.append(n('h3', '', 'Record a decision'), n('p', 'hint', 'Reviewer names are demo attribution. Verify evidence outside this app; original records are never changed.'));
    const reviewerLabel = n('label', 'field'); reviewerLabel.append(n('span', '', 'Reviewer'));
    const reviewer = named('input', 'reviewer'); reviewer.type = 'text'; reviewer.maxLength = 200; reviewer.required = true; reviewer.autocomplete = 'name'; reviewerLabel.append(reviewer);
    const reasonLabel = n('label', 'field'); reasonLabel.append(n('span', '', 'Reason'));
    const reason = named('textarea', 'review-reason'); reason.maxLength = 2000; reason.required = true; reason.rows = 3; reasonLabel.append(reason);
    form.append(reviewerLabel, reasonLabel);
    const evidence = n('details', 'disclosure'); evidence.append(n('summary', '', 'Add independently verified evidence (advanced)'),
      n('p', 'hint', 'Only for evidence already verified outside this app. Never invent values. Known conflicts cannot be overridden.'));
    const docs = n('a', 'text-link', 'Evidence schema in the API docs'); docs.href = '/docs#/Day%204%20governance/decision_api_approvals__candidate_id__decision_post'; docs.target = '_blank'; docs.rel = 'noopener'; evidence.append(docs);
    const evidenceLabel = n('label', 'field'); evidenceLabel.append(n('span', '', 'Evidence bundles (JSON array)'));
    const area = named('textarea', 'review-evidence', 'evidence-json'); area.placeholder = 'Leave empty unless verified evidence is available.'; area.maxLength = 60000; area.rows = 5; evidenceLabel.append(area);
    evidence.append(evidenceLabel); form.append(evidence);
    const blocked = named('p', 'approval-blocked', 'notice'); blocked.setAttribute('role', 'status'); form.append(blocked);
    const actions = n('div', 'governance-actions');
    actions.append(button('Approve', () => prepare('approved'), 'primary', 'review-approve'), button('Reject', () => prepare('rejected'), 'danger', 'review-reject'), button('Defer', () => prepare('deferred'), 'secondary', 'review-defer'));
    form.append(actions);
    const confirm = named('div', 'review-confirmation', 'governance-confirm'); confirm.hidden = true;
    const confirmActions = n('div', 'governance-actions');
    confirmActions.append(button('Confirm approval', submitDecision, 'primary', 'review-confirm'), button('Cancel', () => { confirmation = null; confirm.hidden = true; $('review-approve').focus(); }, 'secondary'));
    confirm.append(named('p', 'review-confirmation-copy'), confirmActions); form.append(confirm);
    const feedback = named('p', 'review-feedback'); feedback.setAttribute('role', 'status'); feedback.hidden = true; form.append(feedback);
    content.append(form);
    ['reviewer', 'review-reason', 'review-evidence'].forEach((id) => $(id).addEventListener('input', () => { confirmation = null; $('review-confirmation').hidden = true; syncDecision(); }));
  }
  function syncDecision() {
    if (!detail || !$('review-approve')) return;
    const conflict = detail.classification === 'SPECIFICATION_CONFLICT', outdated = detail.run.stale || detail.historical;
    const hard = conflict || outdated, missing = detail.missing_or_ambiguous_attributes.length > 0, supplied = $('review-evidence').value.trim();
    const blocked = $('approval-blocked');
    blocked.textContent = conflict ? 'Approval blocked: known technical specification conflict. Reject or defer this pair.'
      : outdated ? 'Approval blocked: these results are stale or from an older run. Normalize and run matching again.'
      : missing ? 'Critical specifications are missing or ambiguous. Approval needs independently verified evidence; otherwise reject or defer.'
      : 'Ready for a decision. The backend re-checks both records and the whole group before approving.';
    blocked.className = `notice ${hard ? 'error' : missing ? 'warning' : 'info'}`;
    $('review-approve').disabled = busy || workspaceBusy || matchingBusy || hard || (missing && !supplied);
    const terminal = detail.review_status === 'approved';
    for (const action of ['reject', 'defer']) $(`review-${action}`).disabled = busy || terminal;
    $('governance-close').disabled = busy;
    for (const id of ['reviewer', 'review-reason', 'review-evidence']) $(id).disabled = busy;
    $('review-confirm').disabled = busy || hard || workspaceBusy || matchingBusy;
  }
  function prepare(action) {
    if (busy || !$('review-form').reportValidity()) return;
    if (!$('reviewer').value.trim() || !$('review-reason').value.trim()) { status('review-feedback', 'Enter a reviewer name and a reason.', true); return; }
    let evidence = [];
    try { if (action === 'approved' && $('review-evidence').value.trim()) { evidence = JSON.parse($('review-evidence').value); if (!Array.isArray(evidence)) throw new Error(); } }
    catch { status('review-feedback', 'Evidence must be a valid JSON array matching the API schema.', true); return; }
    status('review-feedback', '');
    const payload = { action, reviewer: $('reviewer').value.trim(), reason: $('review-reason').value.trim(), technical_evidence: evidence };
    confirmation = { id: detail.id, payload };
    if (action === 'approved') {
      $('review-confirmation-copy').textContent = `Approve candidate #${detail.id} as ${payload.reviewer}? This may create or extend a unified material group. Reason: ${payload.reason}`;
      $('review-confirmation').hidden = false; $('review-confirm').focus();
    } else submitDecision();
  }
  async function submitDecision() {
    if (busy || !confirmation) return;
    const selected = confirmation, signature = JSON.stringify(selected);
    if (!retry || retry.signature !== signature) retry = { signature, key: crypto.randomUUID() };
    busy = true; syncDecision(); status('review-feedback', 'Saving decision…');
    try {
      const result = await api(`/api/approvals/${selected.id}/decision`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...selected.payload, idempotency_key: retry.key }) });
      detail.review_status = result.decision.action; confirmation = null; retry = null; $('review-confirmation').hidden = true;
      renderReviewState();
      status('review-feedback', `Decision saved: ${readable(result.decision.action)} (#${result.decision.id}).${result.decision.unified_material_id ? ` Unified group #${result.decision.unified_material_id}.` : ''} ${time(result.decision.created_at)}.`);
      Object.values(views).forEach((view) => { view.loaded = false; }); await Promise.all([loadMetrics(), loadList('approvals')]);
      // Let the matching pages refresh their review projection too.
      window.dispatchEvent(new CustomEvent('matriq:workspace-refreshed'));
    } catch (error) { status('review-feedback', error.message, true); }
    finally { busy = false; syncDecision(); }
  }
  async function openGroup(id, trigger) {
    const token = openDrawer(`Unified material #${id}`, trigger);
    try {
      const group = await api(`/api/unified-materials/${id}`); if (token !== drawerToken || !dialog.open) return;
      const content = $('governance-detail');
      const header = n('section', 'side-card');
      header.append(n('span', 'material-code', group.unified_code), n('p', '', group.canonical_description),
        n('p', 'meta', `${group.normalized_category} · ${fmt(group.mapped_source_records)} source records · ${fmt(group.distinct_cpse_sources)} CPSEs · created ${time(group.created_at)} by ${group.created_by}`));
      content.replaceChildren(header);
      if (group.needs_revalidation) content.append(n('p', 'notice warning', 'Source or normalization details changed since approval. This mapping needs revalidation.'));
      disclosure('Canonical specifications', group.canonical_specifications, content);
      disclosure('Canonical source provenance', group.canonical_provenance, content);
      const members = n('section', 'drawer-section'); members.append(n('h3', '', `Mapped source records (${group.members.length})`));
      for (const member of group.members) {
        const raw = member.member_snapshot.source, card = n('article', 'side-card member-card');
        card.append(n('span', 'material-code', raw.source_material_code), n('span', 'source-tag', raw.source_cpse), n('p', '', raw.description),
          n('p', 'meta', `Source ID ${member.material_id} · Mapping decision #${member.approval_decision_id} · ${time(member.created_at)} · ${raw.source_filename}`));
        disclosure('Approved source and interpretation', member.member_snapshot, card);
        if (member.technical_evidence) disclosure('Independently supplied evidence', member.technical_evidence, card);
        members.append(card);
      }
      content.append(members);
      const history = n('a', 'text-link', 'View all associated approval events'); history.href = '#audit';
      history.addEventListener('click', () => { $('audit-unified_id').value = String(id); views.audit.page = 1; views.audit.loaded = false; dialog.close(); if (location.hash === '#audit') loadList('audit'); });
      content.append(history);
    } catch (error) { if (token === drawerToken) { $('governance-detail').replaceChildren(); status('governance-dialog-error', error.message, true); } }
  }

  // ---------- Exports ----------
  async function download(dataset, format, trigger) {
    if (exportBusy) return;
    exportBusy = true; const label = trigger.querySelector('.label'), original = label.textContent; label.textContent = 'Preparing…';
    document.querySelectorAll('.export-card button').forEach((item) => { item.disabled = true; });
    status('exports-error', ''); $('exports-feedback').textContent = 'Generating file…';
    try {
      const params = new URLSearchParams({ dataset, format });
      if (['matches', 'conflicts'].includes(dataset) && $('exports-current-run').checked) {
        if (!metrics?.matching.run) throw new Error('Refresh matching run details before exporting a pinned run. No file was requested.');
        params.set('run_id', metrics.matching.run.id);
      }
      const response = await api(`/api/export?${params}`, {}, true), blob = await response.blob();
      const filename = response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1] || `matriq-${dataset}.${format}`;
      const url = URL.createObjectURL(blob), anchor = n('a'); anchor.href = url; anchor.download = filename; document.body.append(anchor); anchor.click(); anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
      $('exports-feedback').textContent = `Downloaded ${filename} (${fmt(blob.size)} bytes).`;
    } catch (error) { $('exports-feedback').textContent = ''; status('exports-error', error.message, true); }
    finally { exportBusy = false; label.textContent = original; document.querySelectorAll('.export-card button').forEach((item) => { item.disabled = false; }); }
  }

  // ---------- Events ----------
  async function refreshPage(key) { if (key === 'analytics' || key === 'exports') return loadMetrics(); if (views[key]) await Promise.all([loadMetrics(), loadList(key)]); }
  for (const key of ['approvals', 'unified', 'analytics', 'audit', 'exports']) $(`${key}-refresh`).addEventListener('click', () => refreshPage(key));
  for (const key of Object.keys(views)) {
    let debounce;
    for (const control of $(`${key}-toolbar`).querySelectorAll('input,select')) {
      control.addEventListener(control.tagName === 'INPUT' ? 'input' : 'change', () => { clearTimeout(debounce); views[key].page = 1; debounce = setTimeout(() => loadList(key), control.tagName === 'INPUT' ? 180 : 0); });
    }
    $(`${key}-size`).addEventListener('change', () => { views[key].size = Number($(`${key}-size`).value); views[key].page = 1; loadList(key); });
    $(`${key}-previous`).addEventListener('click', () => { views[key].page--; loadList(key); });
    $(`${key}-next`).addEventListener('click', () => { views[key].page++; loadList(key); });
  }
  $('governance-close').addEventListener('click', () => { if (!busy) dialog.close(); });
  window.MatriqUI?.closeOnBackdrop(dialog, () => !busy);
  dialog.addEventListener('cancel', (event) => { if (busy) event.preventDefault(); });
  dialog.addEventListener('close', () => { drawerToken++; detail = null; document.body.classList.remove('modal-open'); if (opener?.isConnected) opener.focus(); else $('main-content').focus({ preventScroll: true }); });
  dialog.addEventListener('keydown', (event) => {
    if (event.key !== 'Tab') return;
    const controls = [...dialog.querySelectorAll('button,input,textarea,select,a[href],summary')].filter((item) => !item.disabled && item.getClientRects().length);
    const first = controls[0], last = controls.at(-1);
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  });
  window.addEventListener('hashchange', () => { const key = location.hash.slice(1); if (views[key]) loadList(key); if (key === 'analytics' || key === 'exports') loadMetrics(); });
  // app.js refreshes the workspace on load and after every import/normalization, then fires this event.
  window.addEventListener('matriq:workspace-refreshed', () => { Object.values(views).forEach((view) => { view.loaded = false; }); loadMetrics(); const key = location.hash.slice(1); if (views[key]) loadList(key); });
  window.addEventListener('matriq:workspace-busy', (event) => { workspaceBusy = event.detail.busy; syncDecision(); });
  window.addEventListener('matriq:matching-busy', (event) => { matchingBusy = event.detail.busy; syncDecision(); if (!matchingBusy) loadMetrics(); });
})();
