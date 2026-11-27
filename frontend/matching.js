/* Day 3 UI: server-side pair queries and immutable run snapshots. No HTML from data. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const count = new Intl.NumberFormat();
  const labels = { POTENTIAL_DUPLICATE: 'Potential duplicate', REVIEW_REQUIRED: 'Review required', SPECIFICATION_CONFLICT: 'Specification conflict', LOW_SIMILARITY: 'Low similarity' };
  const styles = { POTENTIAL_DUPLICATE: 'normalized', REVIEW_REQUIRED: 'warning', SPECIFICATION_CONFLICT: 'failed', LOW_SIMILARITY: 'raw' };
  const views = Object.fromEntries(['matching', 'conflicts'].map((name) => [name, { page: 1, size: 20, total: 0, loaded: false, request: 0, controller: null }]));
  let stats = null, available = false, statsRequest = 0, statsLoading = false, running = false, workspaceBusy = false, notifiedBusy = false, poll;
  let drawerRequest = 0, opener = null;
  const node = (tag, className = '', text) => { const n = document.createElement(tag); n.className = className; if (text !== undefined) n.textContent = String(text); return n; };
  const notice = (id, text) => { $(id).textContent = text; $(id).hidden = !text; };
  const readable = (value) => String(value).replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase());
  const valueText = (value) => value === null || value === undefined ? 'Unknown — no reliable value' : Array.isArray(value) ? value.map(valueText).join(' · ') : typeof value === 'object' ? Object.entries(value).map(([k, v]) => `${readable(k)}: ${valueText(v)}`).join('; ') : String(value);
  const score = (value) => Number.isFinite(value) ? value.toFixed(2) : 'Unavailable';
  const time = (value) => value ? new Date(value).toLocaleString() : 'Not available';
  const run = () => stats?.run;
  const busy = () => running || stats?.latest_run?.status === 'running';
  function errorText(detail) {
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) return detail.map((item) => item.msg || 'Invalid request').join(' ');
    if (detail?.message) return `${detail.message}${detail.run_id ? ` (run #${detail.run_id})` : ''}`;
    return 'The request failed. Refresh before trying again.';
  }
  async function api(path, options = {}) {
    const controller = new AbortController();
    const abort = () => controller.abort();
    options.signal?.addEventListener('abort', abort, { once: true });
    const timeout = setTimeout(abort, options.method === 'POST' ? 120000 : 30000);
    try {
      const response = await fetch(path, { ...options, signal: controller.signal });
      let body;
      try { body = await response.json(); } catch { throw new Error(`Unreadable backend response (HTTP ${response.status}).`); }
      if (!response.ok) throw new Error(errorText(body.detail));
      return body;
    } catch (error) {
      if (error.name === 'AbortError' && !options.signal?.aborted) throw new Error('Request timed out. A matching run may still finish; refresh its status before retrying.');
      if (error instanceof TypeError) throw new Error('Cannot reach the matching backend. Refresh when the server is available.');
      throw error;
    } finally { clearTimeout(timeout); options.signal?.removeEventListener('abort', abort); }
  }
  function syncControls() {
    const processing = busy();
    $('run-matching').disabled = processing || workspaceBusy || statsLoading || !available;
    $('run-matching').setAttribute('aria-busy', String(processing));
    $('run-matching').classList.toggle('spinning', processing);
    $('run-matching-text').textContent = processing ? 'Matching in progress…' : 'Run AI Matching';
    $('matching-fields').disabled = processing || workspaceBusy;
    $('matching-refresh').disabled = statsLoading || running;
    $('conflicts-refresh').disabled = statsLoading || running;
    if (notifiedBusy !== processing) {
      notifiedBusy = processing;
      window.dispatchEvent(new CustomEvent('matriq:matching-busy', { detail: { busy: processing } }));
    }
  }
  function badge(classification) { return node('span', `state-badge state-${styles[classification] || 'raw'}`, labels[classification] || classification); }
  function setOptions(id, values, all) {
    const select = $(id), current = select.value;
    select.replaceChildren(new Option(all, ''), ...values.map((value) => new Option(id.endsWith('-type') ? readable(value) : value, value)));
    if ([...select.options].some((option) => option.value === current)) select.value = current;
  }
  function scopeText(selected) {
    if (!available) return 'Matching results are unavailable. Refresh to reconnect.';
    if (!selected) return 'No completed matching run. Normalize materials, then run AI Matching.';
    const s = selected.summary, c = selected.configuration;
    return `${selected.stale ? 'STALE SNAPSHOT · ' : ''}Run #${selected.id} · ${count.format(s.eligible_records)} analyzed of ${count.format(s.total_records)} snapshot records · ${count.format(s.excluded_records)} excluded · ${c.include_within_source ? 'Includes same-source pairs' : 'Cross-CPSE pairs only'} · ${time(selected.created_at)}. Counts describe this run, not the current registry.`;
  }
  function renderMetrics() {
    const selected = run(), counts = stats?.classification_counts;
    const noData = available ? 'Not analyzed' : 'Unavailable';
    for (const [id, value] of [
      ['matching-analyzed', selected?.summary.eligible_records], ['matching-duplicates', counts?.POTENTIAL_DUPLICATE],
      ['matching-review', counts?.REVIEW_REQUIRED], ['matching-conflicts', counts?.SPECIFICATION_CONFLICT],
      ['conflicts-count', counts?.SPECIFICATION_CONFLICT], ['dashboard-matches', counts?.POTENTIAL_DUPLICATE], ['dashboard-conflicts', counts?.SPECIFICATION_CONFLICT],
    ]) {
      $(id).textContent = selected ? count.format(value) : noData;
      if (id.startsWith('dashboard')) {
        $(id).classList.toggle('pending-value', !selected);
        $(id).closest('article').querySelector('.stat-foot').textContent = selected ? `Candidate pairs · run #${selected.id}${selected.stale ? ' · stale' : ''}` : available ? 'No completed matching run' : 'Matching data unavailable';
      }
    }
    const scope = scopeText(selected);
    $('matching-scope').textContent = scope;
    $('conflicts-scope').textContent = scope;
    $('dashboard-matching-scope').textContent = scope;
    $('dashboard-matching-scope').classList.toggle('is-stale', Boolean(selected?.stale));
    $('matching-last-run').textContent = selected ? `#${selected.id} · ${time(selected.created_at)}` : noData;
    notice('matching-stale', selected?.stale ? 'These results are stale: registry data or processing rules changed after this run. Inspect the historical evidence or run matching again. Stale results are not current recommendations.' : '');
    const latest = stats?.latest_run;
    $('matching-attempt').hidden = !latest || latest.id === selected?.id;
    $('matching-attempt').textContent = latest && latest.id !== selected?.id ? `Latest attempt #${latest.id}: ${latest.status} · ${time(latest.created_at)}. ${latest.error || ''} ${selected ? `Displayed results remain from completed run #${selected.id}.` : 'No completed results are available.'}` : '';
    const summary = selected?.summary;
    $('matching-excluded').hidden = !selected;
    $('matching-excluded-count').textContent = selected ? `${count.format(summary.excluded_records)} excluded records · view reasons and run configuration` : 'Excluded records';
    const items = Object.entries(summary?.excluded_reasons || {}).map(([reason, total]) => node('li', '', `${readable(reason)}: ${count.format(total)}`));
    if (selected && !items.length) items.push(node('li', '', 'No records were excluded from this run.'));
    if (selected) {
      const c = selected.configuration;
      items.push(node('li', '', `Stored run configuration: cosine ${c.cosine_weight}, RapidFuzz ${c.rapidfuzz_weight}; high ${c.high_threshold}, candidate ${c.candidate_threshold}; top-k ${c.top_k}; record cap ${c.max_records}; pair cap ${c.max_pairs}. Algorithm ${selected.algorithm_version}. Form edits apply to the next run only.`));
    }
    $('matching-excluded-list').replaceChildren(...items);
    for (const name of Object.keys(views)) {
      setOptions(`${name}-category`, stats?.facets?.categories || [], 'All categories');
      setOptions(`${name}-source`, stats?.facets?.sources || [], 'All sources');
    }
    setOptions('conflicts-type', stats?.facets?.conflict_types || [], 'All conflict types');
    syncControls();
  }
  async function refreshStats({ preserveError = false } = {}) {
    const request = ++statsRequest;
    statsLoading = true; syncControls(); clearTimeout(poll);
    try {
      const result = await api('/api/matching/stats');
      if (request !== statsRequest) return;
      if (!result.classification_counts || !Object.hasOwn(result, 'run')) throw new Error('Matching API contract is unavailable. Restart the updated backend.');
      const previous = run()?.id;
      stats = result; available = true;
      if (!preserveError) notice('matching-error', '');
      if (previous !== run()?.id) Object.values(views).forEach((view) => { view.page = 1; view.loaded = false; });
      renderMetrics();
      if (stats.latest_run?.status === 'running') {
        notice('matching-progress', `Matching run #${stats.latest_run.id} is processing on the backend. Refresh status before submitting another run.`);
        poll = setTimeout(refreshStats, 3000);
      } else if (!running) notice('matching-progress', '');
      await Promise.all(Object.keys(views).map(loadList));
    } catch (error) {
      if (request !== statsRequest) return;
      stats = null; available = false; renderMetrics();
      notice('matching-error', error.message);
      Object.keys(views).forEach((name) => { views[name].controller?.abort(); views[name].request++; renderList(name, [], 0, error.message); });
    } finally { if (request === statsRequest) { statsLoading = false; syncControls(); } }
  }
  function materialCell(material, label) {
    const cell = node('td', 'pair-material'); cell.dataset.label = label;
    cell.append(node('strong', 'material-code', material?.source_material_code ?? 'Unavailable'), node('span', 'source-tag', material?.source_cpse ?? 'Unavailable'), node('p', 'pair-description', material?.description ?? 'Snapshot description unavailable'));
    return cell;
  }
  function evidence(entries) {
    const block = node('div', 'pair-evidence');
    if (!entries?.length) block.append(node('p', 'unknown-value', 'No source evidence supplied.'));
    for (const e of entries || []) block.append(node('span', 'evidence-label', `${readable(e.field || 'source')} · characters ${e.start ?? '?'}–${e.end ?? '?'}`), node('code', 'source-evidence', e.text ?? 'Unknown'));
    return block;
  }
  function attribute(item) {
    const block = node('div', 'pair-attribute');
    if (!item || typeof item !== 'object' || Array.isArray(item)) {
      block.append(node('p', item == null ? 'unknown-value' : '', valueText(item))); return block;
    }
    if (item.ambiguous) {
      block.append(node('p', 'unknown-value', 'Ambiguous — no single value selected.'));
      for (const candidate of item.candidates || []) block.append(attribute(candidate));
      return block;
    }
    const v = node('strong', 'attribute-value', valueText(item.value));
    if (item.unit) v.append(node('span', 'attribute-unit', item.unit));
    block.append(v);
    for (const key of ['system', 'meaning', 'order']) if (item[key]) block.append(node('p', 'attribute-qualifiers', `${readable(key)}: ${readable(item[key])}`));
    block.append(evidence(item.evidence));
    return block;
  }
  function specification(entry, conflict = false) {
    const card = node('article', `pair-specification${conflict ? ' has-conflict' : ''}`);
    card.append(node('h4', '', readable(entry.attribute)), node('p', 'spec-reason', readable(entry.reason)));
    const columns = node('div', 'pair-columns');
    for (const side of ['left', 'right']) {
      const col = node('div', `spec-side spec-${side}`);
      col.append(node('span', 'field-label', `${side} source`), attribute(entry[side])); columns.append(col);
    }
    card.append(columns); return card;
  }
  function detailsButton(row) {
    const button = node('button', 'details-button', 'View Details');
    button.type = 'button';
    button.setAttribute('aria-label', `View details for ${row.left_material?.source_material_code || row.left_material_id} and ${row.right_material?.source_material_code || row.right_material_id}, candidate ${row.id}`);
    button.addEventListener('click', () => openDetails(row.id, button)); return button;
  }
  function renderList(name, rows, total, error = '') {
    const view = views[name]; view.total = total; view.loaded = !error;
    $(`${name}-body`).replaceChildren(...rows.map((row) => {
      const tr = node('tr'); tr.dataset.candidateId = row.id;
      tr.append(materialCell(row.left_material, 'Left material · original'), materialCell(row.right_material, 'Right material · original'));
      if (name === 'matching') {
        const similarity = node('td', 'pair-score', `${score(row.combined_score)} / 100`); similarity.dataset.label = 'Similarity';
        const classification = node('td'); classification.dataset.label = 'Classification'; classification.append(badge(row.classification));
        const review = node('td', '', readable(row.review_status)); review.dataset.label = 'Review status';
        tr.append(similarity, classification, review);
      } else {
        const specs = node('td', 'conflict-specs'); specs.dataset.label = 'Conflicting specifications';
        specs.append(...(row.conflicting_attributes || []).map((entry) => specification(entry, true))); tr.append(specs);
      }
      const action = node('td'); action.dataset.label = 'Details'; action.append(detailsButton(row)); tr.append(action); return tr;
    }));
    notice(`${name}-list-error`, error);
    $(`${name}-loading`).hidden = true;
    $(`${name}-results`).setAttribute('aria-busy', 'false');
    $(`${name}-empty`).hidden = rows.length > 0 || Boolean(error);
    $(`${name}-empty-title`).textContent = !run() ? 'No matching run yet' : total === 0 ? 'No results for this view' : 'No candidates on this page';
    $(`${name}-empty-copy`).textContent = !run() ? 'Normalize your imported records, then run AI Matching. No predictions have been invented.' : 'This run returned no candidates for the current filters. Reset filters or inspect the run scope and exclusions.';
    const pages = Math.max(1, Math.ceil(total / view.size)), start = (view.page - 1) * view.size;
    $(`${name}-info`).textContent = error ? 'Results unavailable' : rows.length ? `Showing ${start + 1}–${Math.min(start + view.size, total)} of ${count.format(total)} candidate pairs · run #${run()?.id}` : '0 candidate pairs';
    $(`${name}-page-info`).textContent = `Page ${view.page} of ${pages}`;
    $(`${name}-previous`).disabled = Boolean(error) || view.page <= 1;
    $(`${name}-next`).disabled = Boolean(error) || view.page >= pages;
  }
  async function loadList(name) {
    const view = views[name], request = ++view.request;
    view.controller?.abort();
    if (!run()) { renderList(name, [], 0, available ? '' : 'Matching results unavailable. Refresh to reconnect.'); return; }
    view.controller = new AbortController();
    const query = new URLSearchParams({ run_id: run().id, include_materials: 'true', limit: view.size, offset: (view.page - 1) * view.size, sort: $(`${name}-sort`).value });
    for (const [param, id] of [['search', `${name}-search`], ['category', `${name}-category`], ['source', `${name}-source`], ...(name === 'matching' ? [['classification', 'matching-classification']] : [['conflict_type', 'conflicts-type']])]) if ($(id).value) query.set(param, $(id).value);
    $(`${name}-results`).setAttribute('aria-busy', 'true'); $(`${name}-loading`).hidden = false;
    $(`${name}-body`).replaceChildren(); $(`${name}-empty`).hidden = true; notice(`${name}-list-error`, '');
    $(`${name}-previous`).disabled = $(`${name}-next`).disabled = true;
    try {
      const result = await api(`/api/${name === 'matching' ? 'matches' : 'conflicts'}?${query}`, { signal: view.controller.signal });
      if (request !== view.request) return;
      if (!Array.isArray(result.items) || result.items.some((r) => !r.left_material || !r.right_material)) throw new Error('Snapshot list data is unavailable. Restart the updated backend.');
      // The response carries a fresh staleness check for this pinned run.
      if (result.run?.id === run()?.id) { stats.run = result.run; renderMetrics(); }
      renderList(name, result.items, result.total);
    } catch (error) { if (request === view.request && error.name !== 'AbortError') renderList(name, [], 0, error.message); }
  }
  async function submitMatching(event) {
    event.preventDefault();
    if (busy() || workspaceBusy || statsLoading || !available) return;
    const config = { cosine_weight: Number($('matching-cosine-weight').value), rapidfuzz_weight: Number($('matching-fuzzy-weight').value),
      high_threshold: Number($('matching-high').value), candidate_threshold: Number($('matching-threshold').value),
      top_k: Number($('matching-top-k').value), max_records: Number($('matching-max-records').value), max_pairs: Number($('matching-max-pairs').value), include_within_source: $('matching-within-source').checked };
    notice('matching-error', ''); notice('matching-success', '');
    if (Math.abs(config.cosine_weight + config.rapidfuzz_weight - 1) > 1e-9 || config.high_threshold < config.candidate_threshold) {
      notice('matching-error', 'Weights must sum to 1, and the high threshold must be at least the candidate threshold. These are heuristic settings, not validated accuracy estimates.'); return;
    }
    running = true; syncControls();
    notice('matching-progress', 'Processing a matching snapshot. Candidate retrieval is bounded; no material is merged or approved.');
    try {
      const result = await api('/api/matching/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(config) });
      if (result.run?.status !== 'completed') throw new Error('No completed run was returned. Refresh its status before retrying.');
      const s = result.run.summary;
      notice('matching-success', `Run #${result.run.id} completed: ${count.format(s.eligible_records)} analyzed materials, ${count.format(result.candidate_count)} candidate pairs, ${count.format(s.excluded_records)} excluded records. Results require human review.`);
      views.matching.page = views.conflicts.page = 1;
    } catch (error) { notice('matching-error', `${error.message} Check run status before retrying. Previous completed results remain available.`); }
    finally { running = false; notice('matching-progress', ''); await refreshStats({ preserveError: true }); syncControls(); }
  }
  function renderDetails(detail) {
    const content = $('match-content');
    content.append(badge(detail.classification), node('p', 'drawer-explanation', `${detail.explanation.summary} Review status: ${detail.review_status}. Algorithm ${detail.run.algorithm_version}. Run #${detail.run.id} · ${time(detail.created_at)}.`));
    if (detail.run.stale) content.append(node('p', 'notice review-notice', 'Stale historical snapshot: source data or processing rules changed. Run matching again for current results.'));
    if (detail.classification === 'SPECIFICATION_CONFLICT') content.append(node('p', 'notice error', 'Known specification conflicts prevent a duplicate recommendation, regardless of text similarity.'));
    const scores = node('div', 'pair-score-grid');
    for (const [label, key] of [['TF-IDF cosine similarity', 'cosine_similarity'], ['RapidFuzz token-sort score', 'rapidfuzz_similarity'], ['Combined similarity', 'combined_score']]) {
      const card = node('article', 'pair-score-card'); card.append(node('span', '', label), node('strong', '', `${score(detail[key])} / 100`)); card.title = String(detail[key]); scores.append(card);
    }
    content.append(scores, node('p', 'drawer-explanation', `Similarity, not calibrated confidence. Display rounded to two decimals. Formula: ${detail.run.configuration.cosine_weight} × cosine + ${detail.run.configuration.rapidfuzz_weight} × RapidFuzz. High threshold ${detail.run.configuration.high_threshold}; candidate threshold ${detail.run.configuration.candidate_threshold}.`));
    const columns = node('div', 'pair-columns pair-originals');
    for (const side of ['left', 'right']) {
      const record = detail[`${side}_snapshot`], col = node('section', 'comparison-column');
      col.append(node('h3', '', `${readable(side)} source`), node('strong', 'material-code', record.source_material_code), node('span', 'source-tag', record.source_cpse), node('span', 'field-label', 'Original description'), node('p', 'comparison-description', record.description), node('span', 'field-label', 'Normalized description'), node('p', 'comparison-description', record.normalized_description)); columns.append(col);
    }
    content.append(columns);
    for (const [title, key, conflict] of [['Conflicting technical attributes', 'conflicting_attributes', true], ['Matching technical attributes', 'matching_attributes', false], ['Missing or ambiguous specifications', 'missing_or_ambiguous_attributes', false]]) {
      const section = node('section', 'drawer-section'); section.append(node('h3', '', title));
      if (!detail[key]?.length) section.append(node('p', 'drawer-explanation', `No ${title.toLowerCase()} were reported for this pair.`));
      else section.append(...detail[key].map((entry) => specification(entry, conflict)));
      content.append(section);
    }
  }
  async function openDetails(id, button) {
    const request = ++drawerRequest; opener = button;
    $('match-content').replaceChildren(); $('match-content').setAttribute('aria-busy', 'true'); notice('match-error', ''); $('match-loading').hidden = false;
    $('match-dialog').showModal(); document.body.classList.add('modal-open');
    try { const detail = await api(`/api/matches/${id}`); if (request === drawerRequest && $('match-dialog').open) renderDetails(detail); }
    catch (error) { if (request === drawerRequest && $('match-dialog').open) notice('match-error', error.message); }
    finally { if (request === drawerRequest) { $('match-loading').hidden = true; $('match-content').setAttribute('aria-busy', 'false'); } }
  }
  $('matching-form').addEventListener('submit', submitMatching);
  $('matching-form').addEventListener('invalid', () => { $('matching-options').open = true; }, true);
  $('matching-refresh').addEventListener('click', refreshStats); $('conflicts-refresh').addEventListener('click', refreshStats);
  $('close-match').addEventListener('click', () => $('match-dialog').close());
  $('match-dialog').addEventListener('close', () => { if ($('match-dialog').open) return; drawerRequest++; document.body.classList.remove('modal-open'); if (opener?.isConnected) opener.focus(); else $('main-content').focus({ preventScroll: true }); });
  $('match-dialog').addEventListener('keydown', (event) => {
    if (event.key === 'Tab') { event.preventDefault(); $('close-match').focus(); }
  });
  for (const name of Object.keys(views)) {
    let debounce;
    $(`${name}-search`).addEventListener('input', () => { clearTimeout(debounce); views[name].page = 1; debounce = setTimeout(() => loadList(name), 180); });
    for (const field of ['category', 'source', 'sort', name === 'matching' ? 'classification' : 'type']) $(`${name}-${field}`).addEventListener('change', () => { views[name].page = 1; loadList(name); });
    $(`${name}-page-size`).addEventListener('change', () => { views[name].page = 1; views[name].size = Number($(`${name}-page-size`).value); loadList(name); });
    $(`${name}-previous`).addEventListener('click', () => { views[name].page--; loadList(name); });
    $(`${name}-next`).addEventListener('click', () => { views[name].page++; loadList(name); });
    $(`${name}-reset`).addEventListener('click', () => {
      $(`${name}-search`).value = ''; for (const field of ['category', 'source', name === 'matching' ? 'classification' : 'type']) $(`${name}-${field}`).value = '';
      $(`${name}-sort`).value = 'score_desc'; views[name].page = 1; loadList(name);
    });
  }
  window.addEventListener('matriq:workspace-busy', (event) => { workspaceBusy = event.detail.busy; syncControls(); });
  window.addEventListener('matriq:workspace-refreshed', refreshStats);
  window.addEventListener('hashchange', () => { const name = location.hash.slice(1); if (Object.hasOwn(views, name) && !views[name].loaded) loadList(name); });
  refreshStats();
})();
