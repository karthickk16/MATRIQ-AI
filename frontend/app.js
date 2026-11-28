/* The API is on the same origin as this page; no CORS setup or API keys needed. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const number = new Intl.NumberFormat();
  const state = { materials: [], stats: null, normalizationStats: null, page: 1, size: 20, comparisonPage: 1, file: null, uploading: false, refreshing: false, normalizing: false, loaded: false, drawerRequest: 0, drawerOpener: null };
  const planned = {};

  // Always create text nodes for API values. Imported content is never HTML.
  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = String(text);
    return node;
  }
  function showNotice(id, message) {
    $(id).textContent = message;
    $(id).hidden = !message;
  }
  function errorText(detail) {
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) return detail.map((error) => error.msg || 'Invalid request.').join(' ');
    return 'The request could not be completed. Please try again.';
  }
  async function api(path, options = {}) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), options.method === 'POST' ? 120000 : 30000);
    try {
      const response = await fetch(path, { ...options, signal: controller.signal });
      let body;
      try { body = await response.json(); }
      catch { throw new Error(`The backend returned an unreadable response (HTTP ${response.status}). Refresh the data before retrying.`); }
      if (!response.ok) throw new Error(errorText(body.detail));
      return body;
    } catch (error) {
      if (error.name === 'AbortError') throw new Error('The request timed out. Check the backend connection. Processing may still finish; refresh the data before retrying.');
      if (error instanceof TypeError) throw new Error('Cannot reach the backend. Check that the local server is running.');
      throw error;
    } finally { clearTimeout(timeout); }
  }
  async function loadMaterials() {
    const rows = [];
    // The backend caps individual pages at 1,000 rows. Load each page so filters
    // and search operate across the entire registry, not just its first page.
    for (let offset = 0; ; offset += 1000) {
      const batch = await api(`/api/materials?limit=1000&offset=${offset}&include_normalization=true`);
      if (!Array.isArray(batch)) throw new Error('Unexpected registry response from the backend.');
      if (batch.some((row) => !['pending', 'successful', 'failed'].includes(row.normalization_status) || !Array.isArray(row.normalization_warnings))) throw new Error('Normalization summaries are unavailable. Restart the backend with the updated code.');
      rows.push(...batch);
      if (batch.length < 1000) return rows;
    }
  }
  function connection(ok) {
    $('connection').className = `connection ${ok ? 'online' : 'offline'}`;
    $('connection-text').textContent = ok ? 'Backend connected' : 'Backend unavailable';
  }
  function setSelect(id, values, label) {
    const select = $(id), previous = select.value;
    select.replaceChildren(new Option(label, ''));
    [...new Set(values)].filter((value) => value !== null && value !== undefined && value !== '').sort().forEach((value) => select.add(new Option(value, value)));
    if ([...select.options].some((option) => option.value === previous)) select.value = previous;
  }
  function setCategorySelect() {
    const select = $('category-filter'), previous = select.value;
    const categories = [...new Set(state.materials.map((row) => row.category))];
    categories.sort((a, b) => String(a ?? '').localeCompare(String(b ?? '')));
    // JSON distinguishes a real category string from SQL NULL. A magic string
    // sentinel can collide with imported data and select the wrong records.
    select.replaceChildren(new Option('All categories', ''), ...categories.map((value) =>
      new Option(value === null ? 'Uncategorized' : value, JSON.stringify(value))));
    if ([...select.options].some((option) => option.value === previous)) select.value = previous;
  }
  function statusCell(value) {
    const cell = element('td');
    const text = value === 'imported' ? 'Imported' : (value || '—');
    cell.append(element('span', value === 'imported' ? 'status-tag' : 'source-tag', text));
    return cell;
  }
  function materialRow(row, recent = false) {
    const tr = element('tr');
    const description = element('td', 'description');
    const preview = element('div', 'registry-description', row.description);
    if (row.description.length > 250) { preview.tabIndex = 0; preview.setAttribute('aria-label', 'Scrollable original material description'); }
    description.append(preview);
    tr.append(element('td', 'material-code', row.source_material_code), description);
    const source = element('td');
    source.append(element('span', 'source-tag', row.source_cpse));
    tr.append(source, element('td', '', row.category || 'Uncategorized'));
    if (!recent) tr.append(element('td', '', row.uom || '—'));
    tr.append(statusCell(row.status));
    if (!recent) {
      const normalized = element('td', 'normalization-state-cell');
      normalized.append(stateBadge(row));
      const details = element('td');
      details.append(attributesButton(row));
      tr.append(normalized, details);
    }
    return tr;
  }
  function renderDashboard() {
    $('total-materials').textContent = state.stats ? number.format(state.stats.total_materials) : '—';
    $('total-sources').textContent = state.stats ? number.format(state.stats.total_cpses) : '—';
    $('nav-count').textContent = state.loaded ? number.format(state.materials.length) : '—';
    renderNormalizationMetrics();
    $('category-chart').replaceChildren();
    const categories = state.stats ? [...state.stats.by_category].sort((a, b) => b.count - a.count) : [];
    $('category-count').textContent = state.stats ? `${categories.length} ${categories.length === 1 ? 'category' : 'categories'}` : 'Unavailable';
    if (!categories.length) $('category-chart').append(element('p', 'empty-copy', state.stats ? 'Category composition will appear after your first import.' : 'Category data is unavailable. Refresh to reconnect.'));
    const max = Math.max(1, ...categories.map((item) => item.count));
    categories.forEach((item) => {
      const row = element('div', 'category-row');
      const name = element('span', 'category-name', item.category || 'Uncategorized');
      name.title = item.category || 'Uncategorized';
      const track = element('div', 'category-track');
      const fill = element('div', 'category-fill');
      fill.style.width = `${Math.max(0, Math.min(100, item.count / max * 100))}%`;
      track.append(fill);
      row.append(name, track, element('span', 'category-number', number.format(item.count)));
      $('category-chart').append(row);
    });
    $('source-list').replaceChildren();
    const sources = new Map();
    state.materials.forEach((row) => sources.set(row.source_cpse, (sources.get(row.source_cpse) || 0) + 1));
    [...sources].sort((a, b) => b[1] - a[1]).forEach(([name, count]) => {
      const row = element('div', 'source-item');
      const total = element('span', 'source-total', number.format(count));
      total.append(element('small', '', count === 1 ? 'material' : 'materials'));
      row.append(element('span', 'source-avatar', name.slice(0, 2).toUpperCase()), element('span', 'source-name', name), total);
      $('source-list').append(row);
    });
    if (!sources.size) $('source-list').append(element('p', 'empty-copy', state.loaded ? 'Your imported sources will appear here.' : 'Source data is unavailable.'));
    $('recent-body').replaceChildren(...state.materials.slice(-5).reverse().map((row) => materialRow(row, true)));
    $('recent-empty').hidden = !state.loaded || state.materials.length > 0;
  }
  function renderRegistry() {
    const search = $('registry-search').value.trim().toLocaleLowerCase();
    const cpse = $('cpse-filter').value, category = $('category-filter').value;
    const normalizedState = $('normalization-filter').value;
    const rows = state.materials.filter((row) => (!cpse || row.source_cpse === cpse) && (!category || JSON.stringify(row.category) === category) && (!normalizedState || materialState(row) === normalizedState) && matchesSearch(row, search));
    const pages = Math.max(1, Math.ceil(rows.length / state.size));
    state.page = Math.max(1, Math.min(state.page, pages));
    const start = (state.page - 1) * state.size;
    $('registry-body').replaceChildren(...rows.slice(start, start + state.size).map((row) => materialRow(row)));
    $('registry-title-count').textContent = state.loaded ? number.format(state.materials.length) : '—';
    $('registry-empty').hidden = rows.length > 0 || state.refreshing;
    $('registry-empty-title').textContent = !state.loaded ? 'Registry unavailable' : state.materials.length ? 'No matching materials' : 'No materials yet';
    $('registry-empty-copy').textContent = !state.loaded ? 'Refresh the dashboard to try loading your data again.' : state.materials.length ? 'Try another search or reset your source and category filters.' : 'Import a catalogue to populate your registry.';
    $('pagination-info').textContent = state.loaded ? rows.length ? `Showing ${number.format(start + 1)}–${number.format(Math.min(start + state.size, rows.length))} of ${number.format(rows.length)} materials` : '0 materials' : 'No records loaded';
    $('page-info').textContent = `Page ${state.page} of ${pages}`;
    $('previous-page').disabled = state.page <= 1;
    $('next-page').disabled = state.page >= pages;
  }
  async function refresh() {
    if (state.refreshing) return false;
    state.refreshing = true;
    $('upload-button').disabled = true;
    $('refresh-button').disabled = true;
    $('refresh-button').classList.add('spinning');
    $('registry-loading').hidden = false;
    showNotice('global-error', '');
    syncBusyControls();
    const results = await Promise.allSettled([api('/api/health'), api('/api/stats'), loadMaterials(), api('/api/normalization/stats'), api('/api/runtime')]);
    const storageNotice = $('storage-warning');
    const runtime = results[4].status === 'fulfilled' ? results[4].value : null;
    storageNotice.hidden = !runtime?.ephemeral_storage;
    storageNotice.textContent = runtime?.ephemeral_storage ? runtime.message : '';
    connection(results[0].status === 'fulfilled' && results[0].value.status === 'ok');
    state.stats = results[1].status === 'fulfilled' ? results[1].value : null;
    state.loaded = results[2].status === 'fulfilled';
    state.materials = state.loaded ? results[2].value : [];
    state.normalizationStats = results[3].status === 'fulfilled' ? results[3].value : null;
    setSelect('cpse-filter', state.materials.map((row) => row.source_cpse), 'All CPSE sources');
    setCategorySelect();
    const errors = results.filter((result) => result.status === 'rejected');
    if (errors.length) showNotice('global-error', `Some workspace data could not be loaded. ${errors[0].reason.message}`);
    const ok = errors.length === 0;
    $('last-updated').textContent = ok ? `Updated ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}` : 'Refresh incomplete';
    state.refreshing = false;
    $('refresh-button').disabled = state.uploading;
    $('upload-button').disabled = state.uploading || !state.file;
    $('refresh-button').classList.remove('spinning');
    $('registry-loading').hidden = true;
    renderDashboard();
    renderRegistry();
    renderComparisons();
    syncBusyControls();
    window.dispatchEvent(new CustomEvent('matriq:workspace-refreshed'));
    return ok;
  }
  function closeMenu() {
    const wasOpen = $('sidebar').classList.contains('open');
    $('sidebar').classList.remove('open');
    $('sidebar').inert = window.innerWidth <= 760;
    $('sidebar-overlay').hidden = true;
    $('menu-toggle').setAttribute('aria-expanded', 'false');
    if (wasOpen) $('menu-toggle').focus();
  }
  function route() {
    let page = location.hash.slice(1) || 'dashboard';
    if (!['dashboard', 'import', 'registry', 'normalization', 'matching', 'conflicts', 'approvals', 'unified', 'analytics', 'audit', 'exports', ...Object.keys(planned)].includes(page)) page = 'dashboard';
    ['dashboard', 'import', 'registry', 'normalization', 'matching', 'conflicts', 'approvals', 'unified', 'analytics', 'audit', 'exports', 'planned'].forEach((name) => $(`page-${name}`).hidden = true);
    const isPlanned = Boolean(planned[page]);
    $(`page-${isPlanned ? 'planned' : page}`).hidden = false;
    const title = isPlanned ? planned[page][0] : { dashboard: 'Dashboard', import: 'Import Materials', registry: 'Material Registry', normalization: 'Data Normalization', matching: 'AI Matching', conflicts: 'Conflict Detection', approvals: 'Approval Queue', unified: 'Unified Materials', analytics: 'Analytics & Reports', audit: 'Audit History', exports: 'Export Center' }[page];
    $('breadcrumb-current').textContent = title;
    document.title = `${title} · MATRIQ AI`;
    if (isPlanned) {
      $('planned-title').textContent = title;
      $('planned-heading').textContent = planned[page][1];
      $('planned-description').textContent = planned[page][2];
    }
    document.querySelectorAll('.nav-item').forEach((link) => {
      const active = link.dataset.page === page;
      link.classList.toggle('active', active);
      if (active) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
    });
    closeMenu();
    $('main-content').focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: 'instant' });
  }
  function selectFile(file) {
    if (state.uploading) return;
    showNotice('upload-error', '');
    showNotice('upload-success', '');
    state.file = null;
    if (file && !/\.(csv|xlsx)$/i.test(file.name)) showNotice('upload-error', 'Choose a CSV or XLSX file. Other formats are not supported.');
    else if (file && file.size > 5 * 1024 * 1024) showNotice('upload-error', 'This file exceeds the 5 MB upload limit.');
    else if (file && file.size === 0) showNotice('upload-error', 'This file is empty. Choose a catalogue with a header and data rows.');
    else state.file = file || null;
    $('selected-file').hidden = !state.file;
    $('upload-button').disabled = !state.file || state.refreshing || state.normalizing;
    if (state.file) {
      $('file-name').textContent = state.file.name;
      $('file-size').textContent = `${state.file.size < 1024 * 1024 ? `${(state.file.size / 1024).toFixed(1)} KB` : `${(state.file.size / 1024 / 1024).toFixed(2)} MB`} · Ready to validate`;
    }
  }
  async function importFile(event) {
    event.preventDefault();
    if (!state.file || state.uploading || state.refreshing || state.normalizing || state.matching) return;
    state.uploading = true;
    syncBusyControls();
    $('refresh-button').disabled = true;
    $('upload-button').disabled = true;
    $('remove-file').disabled = true;
    $('drop-zone').classList.add('busy');
    $('upload-button-text').textContent = 'Validating & importing…';
    $('upload-button').classList.add('spinning');
    showNotice('upload-error', '');
    showNotice('upload-success', '');
    const form = new FormData();
    form.append('file', state.file);
    try {
      const result = await api('/api/import', { method: 'POST', body: form });
      connection(true);
      // Report the actual server count, then refresh both views from SQLite.
      const message = `Successfully imported ${number.format(result.imported_count)} ${result.imported_count === 1 ? 'record' : 'records'} from ${result.source_filename}.`;
      state.file = null;
      $('file-input').value = '';
      $('selected-file').hidden = true;
      showNotice('upload-success', message);
      const refreshed = await refresh();
      if (!refreshed) showNotice('upload-success', `${message} The import is saved, but workspace refresh was incomplete. Use Refresh on the dashboard; do not re-import to refresh.`);
    } catch (error) { showNotice('upload-error', error.message); }
    finally {
      state.uploading = false;
      $('refresh-button').disabled = state.refreshing;
      $('upload-button').disabled = !state.file;
      $('remove-file').disabled = false;
      $('drop-zone').classList.remove('busy');
      $('upload-button').classList.remove('spinning');
      $('upload-button-text').textContent = 'Import catalogue';
      syncBusyControls();
    }
  }

  // Day 2 summaries are loaded in pages; detailed evidence is fetched on demand.
  function materialState(row) {
    if (row.normalization_status === 'failed') return 'failed';
    if (row.normalization_status === 'pending') return 'raw';
    if ((row.normalization_warnings || []).length) return 'warning';
    return 'normalized';
  }
  function stateBadge(row) {
    const key = materialState(row);
    return element('span', `state-badge state-${key}`, { raw: 'Raw · Pending', normalized: 'Normalized', warning: 'Warning', failed: 'Failed' }[key]);
  }
  function matchesSearch(row, search) {
    return !search || [row.source_material_code, row.description, row.normalized_description, row.source_cpse, row.category, row.normalized_category, row.uom, row.normalized_uom, row.status].some((value) => String(value || '').toLocaleLowerCase().includes(search));
  }
  function attributesButton(row) {
    const button = element('button', 'details-button', 'View Attributes');
    button.type = 'button';
    button.disabled = row.normalization_status === 'pending';
    button.setAttribute('aria-label', `View attributes for ${row.source_material_code} from ${row.source_cpse}`);
    button.title = button.disabled ? 'Process this material to view extracted attributes.' : 'Open original values, attributes and source evidence';
    button.addEventListener('click', () => openAttributes(row.id, button));
    return button;
  }
  function renderNormalizationMetrics() {
    const stats = state.normalizationStats;
    const mapping = { normalized: 'successful', pending: 'pending', warnings: 'records_with_warnings', failed: 'failed' };
    Object.entries(mapping).forEach(([id, key]) => {
      $(`dashboard-${id}`).textContent = stats ? number.format(stats[key]) : '—';
      $(`normalization-${id === 'normalized' ? 'successful' : id}`).textContent = stats ? number.format(stats[key]) : '—';
    });
  }
  function selectedNormalizationRows() {
    return $('reprocess-option').checked ? state.materials : state.materials.filter((row) => row.normalization_status === 'pending');
  }
  function syncBusyControls() {
    const busy = state.uploading || state.refreshing || state.normalizing || state.matching || $('reprocess-dialog').open;
    $('refresh-button').disabled = busy;
    $('normalization-refresh').disabled = busy;
    $('upload-button').disabled = busy || !state.file;
    $('run-normalization').disabled = busy || !state.loaded || !state.normalizationStats || selectedNormalizationRows().length === 0;
    $('reprocess-option').disabled = busy || !state.loaded || !state.normalizationStats;
    if (!state.normalizing) {
      $('normalization-scope').textContent = !state.loaded || !state.normalizationStats ? 'Normalization data is unavailable. Refresh to reconnect.' : $('reprocess-option').checked ? `${number.format(state.materials.length)} loaded records will be reprocessed after confirmation.` : `${number.format(selectedNormalizationRows().length)} pending records are ready. Previously processed and failed records are left unchanged.`;
    }
    $('run-normalization').setAttribute('aria-busy', String(state.normalizing));
    window.dispatchEvent(new CustomEvent('matriq:workspace-busy', { detail: { busy: Boolean(state.uploading || state.refreshing || state.normalizing || $('reprocess-dialog').open) } }));
  }
  function changedDescription(original, normalized) {
    const text = element('p', 'comparison-description');
    if (normalized === null || normalized === undefined) {
      text.append(element('span', 'unknown-value', 'Not available — no successful normalization result'));
      return text;
    }
    const originalWords = new Set(original.split(/\s+/));
    normalized.split(/(\s+)/).forEach((token) => {
      text.append(element(token.trim() && !originalWords.has(token) ? 'mark' : 'span', '', token));
    });
    return text;
  }
  function comparisonColumn(label, description, uom, category, normalized = false, original = '') {
    const column = element('div', `comparison-column${normalized ? ' normalized-column' : ''}`);
    column.append(element('span', 'field-label', label));
    column.append(normalized ? changedDescription(original, description) : element('p', 'comparison-description', description));
    const meta = element('div', 'comparison-meta');
    for (const [name, value] of [['UOM', uom], ['Category', category]]) {
      const item = element('span', '', `${name}: `);
      item.append(element('strong', value ? '' : 'unknown-value', value || (normalized ? 'Unknown' : 'Not supplied')));
      meta.append(item);
    }
    column.append(meta);
    return column;
  }
  function renderComparisons() {
    const search = $('normalization-search').value.trim().toLocaleLowerCase();
    const filter = $('comparison-status').value;
    const rows = state.materials.filter((row) => matchesSearch(row, search) && (!filter || materialState(row) === filter));
    const size = 5, pages = Math.max(1, Math.ceil(rows.length / size));
    state.comparisonPage = Math.max(1, Math.min(state.comparisonPage, pages));
    const start = (state.comparisonPage - 1) * size;
    const cards = rows.slice(start, start + size).map((row) => {
      const card = element('article', 'comparison-card');
      const heading = element('div', 'comparison-top');
      const identity = element('div', 'comparison-identity');
      identity.append(element('span', 'material-code', row.source_material_code), element('span', 'source-tag', row.source_cpse));
      const actions = element('div', 'comparison-actions');
      actions.append(stateBadge(row), attributesButton(row));
      heading.append(identity, actions);
      const columns = element('div', 'comparison-columns');
      columns.append(comparisonColumn('Original source', row.description, row.uom, row.category), comparisonColumn('Normalized', row.normalized_description, row.normalized_uom, row.normalized_category, true, row.description));
      card.append(heading, columns);
      if ((row.normalization_warnings || []).length) card.append(element('p', 'comparison-warning', `${row.normalization_warnings.length} review ${row.normalization_warnings.length === 1 ? 'warning' : 'warnings'} · Open attributes for source evidence and details.`));
      return card;
    });
    $('comparison-list').replaceChildren(...cards);
    $('comparison-total').textContent = state.loaded ? `${number.format(state.materials.length)} records` : 'Unavailable';
    $('comparison-empty').hidden = rows.length > 0 || state.refreshing;
    $('comparison-empty-copy').textContent = !state.loaded ? 'Comparison data is unavailable. Refresh to reconnect.' : state.materials.length ? 'No records match this search and state filter.' : 'Import a catalogue to start normalization.';
    $('comparison-info').textContent = rows.length ? `Showing ${start + 1}–${Math.min(start + size, rows.length)} of ${number.format(rows.length)} records` : '0 records';
    $('comparison-page-info').textContent = `Page ${state.comparisonPage} of ${pages}`;
    $('comparison-previous').disabled = state.comparisonPage <= 1;
    $('comparison-next').disabled = state.comparisonPage >= pages;
  }
  function requestNormalization() {
    if (state.normalizing || state.uploading || state.refreshing || state.matching || $('reprocess-dialog').open || !state.loaded || !state.normalizationStats || !selectedNormalizationRows().length) return;
    if ($('reprocess-option').checked) {
      $('reprocess-description').textContent = `You are about to reprocess ${number.format(state.materials.length)} loaded records, including successful and failed attempts.`;
      $('reprocess-dialog').showModal();
      document.body.classList.add('modal-open');
      syncBusyControls();
    } else runNormalization(false);
  }
  async function runNormalization(reprocess) {
    if (state.normalizing || state.uploading || state.refreshing || state.matching) return;
    const ids = (reprocess ? state.materials : state.materials.filter((row) => row.normalization_status === 'pending')).map((row) => row.id);
    if (!ids.length) return;
    state.normalizing = true;
    syncBusyControls();
    $('run-normalization').classList.add('spinning');
    $('run-normalization-text').textContent = 'Processing records…';
    showNotice('normalization-error', '');
    showNotice('normalization-result', '');
    const totals = { processed: 0, successful: 0, failed: 0, warning_count: 0, records_with_warnings: 0 };
    let completed = false;
    try {
      for (let offset = 0; offset < ids.length; offset += 1000) {
        showNotice('normalization-progress', `Processing batch ${Math.floor(offset / 1000) + 1} of ${Math.ceil(ids.length / 1000)} · ${number.format(totals.processed)} records processed so far.`);
        const result = await api('/api/normalize', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ reprocess, material_ids: ids.slice(offset, offset + 1000), limit: 1000 }) });
        const keys = Object.keys(totals);
        if (keys.some((key) => !Number.isInteger(result[key]) || result[key] < 0) || result.processed !== result.successful + result.failed) throw new Error('The backend returned incomplete processing counts. Refresh the data before retrying.');
        keys.forEach((key) => { totals[key] += result[key]; });
      }
      completed = true;
    } catch (error) {
      showNotice('normalization-error', `${error.message} ${totals.processed ? 'Earlier completed batches remain saved. Refresh results before retrying.' : 'Refresh results before retrying; a timed-out request may still complete.'}`);
    } finally {
      const refreshed = await refresh();
      if (completed || totals.processed) showNotice('normalization-result', `${completed ? 'Normalization complete' : 'Completed batches'}: ${number.format(totals.processed)} processed · ${number.format(totals.successful)} successful · ${number.format(totals.failed)} failed · ${number.format(totals.records_with_warnings)} records with warnings (${number.format(totals.warning_count)} warnings).${refreshed ? '' : ' Results are saved, but the workspace refresh was incomplete.'}`);
      state.normalizing = false;
      $('normalization-progress').hidden = true;
      $('run-normalization').classList.remove('spinning');
      $('run-normalization-text').textContent = 'Run Normalization';
      syncBusyControls();
    }
  }
  function readable(name) { return String(name).replace(/_/g, ' ').replace(/^./, (letter) => letter.toUpperCase()); }
  function valueText(value) {
    return value === null || value === undefined ? 'Unknown' : Array.isArray(value) ? value.join(' × ') : typeof value === 'object' ? JSON.stringify(value) : String(value);
  }
  function evidenceNodes(evidence) {
    const block = element('div', 'evidence-block');
    if (!evidence || !evidence.length) { block.append(element('span', 'evidence-label', 'No source evidence available.')); return block; }
    evidence.forEach((entry) => {
      block.append(element('span', 'evidence-label', `${readable(entry.field || 'source')} · characters ${entry.start ?? '?'}–${entry.end ?? '?'}`), element('code', 'source-evidence', entry.text ?? 'Unknown'));
    });
    return block;
  }
  function candidateNodes(candidate) {
    const block = element('div');
    const value = element('div', 'attribute-value', valueText(candidate.value));
    if (candidate.unit) value.append(element('span', 'attribute-unit', candidate.unit));
    block.append(value);
    const qualifiers = Object.entries(candidate).filter(([key]) => !['value', 'unit', 'evidence', 'ambiguous', 'candidates'].includes(key));
    if (qualifiers.length) block.append(element('p', 'attribute-qualifiers', qualifiers.map(([key, item]) => `${readable(key)}: ${valueText(item)}`).join(' · ')));
    block.append(evidenceNodes(candidate.evidence));
    return block;
  }
  function renderAttributes(record) {
    const content = $('attributes-content');
    const stateLine = element('div', 'drawer-state');
    stateLine.append(stateBadge(record), element('span', '', `Processing status: ${record.normalization_status}`));
    const source = element('section', 'drawer-section');
    source.append(element('h3', '', 'Original and normalized record'));
    const grid = element('dl', 'detail-grid');
    const timestamp = record.normalized_at ? new Date(record.normalized_at).toLocaleString() : 'Not processed';
    for (const [label, value, wide] of [
      ['Original material code', record.source_material_code], ['Original CPSE', record.source_cpse],
      ['Original description', record.description, true], ['Normalized description', record.normalized_description, true],
      ['Original UOM', record.uom], ['Normalized UOM', record.normalized_uom], ['Original category', record.category], ['Normalized category', record.normalized_category],
      ['Last processing attempt', timestamp], ['Rule version', record.normalization_version],
    ]) {
      const item = element('div', `detail-item${wide ? ' wide' : ''}`);
      item.append(element('dt', '', label), element('dd', value === null || value === undefined ? 'unknown-value' : '', valueText(value)));
      grid.append(item);
    }
    source.append(grid);
    content.append(stateLine, source);
    const extracted = element('section', 'drawer-section');
    extracted.append(element('h3', '', 'Technical attributes'));
    const expected = {
      Bolts: ['product_type', 'material_grade', 'thread_diameter', 'length', 'thread_pitch'], Nuts: ['product_type', 'material_grade', 'thread_diameter', 'length', 'thread_pitch'], Fasteners: ['product_type', 'material_grade', 'thread_diameter', 'length', 'thread_pitch'],
      Pipes: ['product_type', 'material_type', 'nominal_size', 'schedule', 'material_grade'], Valves: ['valve_type', 'nominal_size', 'pressure_class', 'material_grade'],
      Bearings: ['bearing_type', 'model_number', 'dimensions', 'seal_suffix', 'clearance_suffix'], Motors: ['power_rating', 'voltage', 'frequency', 'rpm', 'phase'],
      Pumps: ['pump_type', 'flow_rate', 'head', 'power_rating'], 'Electrical components': ['component_type', 'voltage', 'current', 'power_rating', 'model_number'],
    };
    const attributes = record.extracted_attributes || {};
    const keys = [...new Set([...(expected[record.normalized_category || record.category] || []), ...Object.keys(attributes)])];
    keys.forEach((key) => {
      const attribute = attributes[key], card = element('article', 'attribute-card');
      const heading = element('h4', '', readable(key));
      if (attribute?.ambiguous) heading.append(element('span', 'state-badge state-warning', 'Ambiguous'));
      card.append(heading);
      if (!attribute) card.append(element('p', 'unknown-value', 'Unknown — not stated or not reliably extracted.'));
      else if (attribute.ambiguous) {
        card.append(element('p', 'unknown-value', 'Unknown — no single value selected.'));
        (attribute.candidates || []).forEach((candidate, index) => { card.append(element('p', 'candidate-label', `Source candidate ${index + 1}`), candidateNodes(candidate)); });
      } else card.append(candidateNodes(attribute));
      extracted.append(card);
    });
    if (!keys.length) extracted.append(element('p', 'unknown-value', 'No supported attributes were extracted. Unknown specifications are not filled in.'));
    const warnings = element('section', 'drawer-section');
    warnings.append(element('h3', '', 'Ambiguity and processing warnings'));
    if (record.normalization_warnings?.length) {
      const list = element('ul', 'warning-list');
      record.normalization_warnings.forEach((warning) => list.append(element('li', '', readable(warning))));
      warnings.append(list);
    } else warnings.append(element('p', 'drawer-explanation', 'No processing warnings were reported. This does not certify engineering equivalence or completeness.'));
    content.append(extracted, warnings, element('p', 'drawer-explanation', 'Values come from source-backed rules. Unknown values stay unknown. Nominal designations and pressure classes are not measured diameters or pressures.'));
  }
  async function openAttributes(id, opener) {
    const request = ++state.drawerRequest;
    state.drawerOpener = opener;
    $('attributes-content').replaceChildren();
    $('attributes-content').setAttribute('aria-busy', 'true');
    showNotice('attributes-error', '');
    $('attributes-loading').hidden = false;
    $('attributes-dialog').showModal();
    document.body.classList.add('modal-open');
    try {
      const record = await api(`/api/materials/${id}/attributes`);
      if (state.drawerRequest === request && $('attributes-dialog').open) renderAttributes(record);
    } catch (error) {
      if (state.drawerRequest === request && $('attributes-dialog').open) showNotice('attributes-error', error.message);
    } finally { if (state.drawerRequest === request) { $('attributes-loading').hidden = true; $('attributes-content').setAttribute('aria-busy', 'false'); } }
  }

  window.addEventListener('matriq:matching-busy', (event) => { state.matching = event.detail.busy; syncBusyControls(); });
  $('normalization-refresh').addEventListener('click', refresh);
  $('reprocess-option').addEventListener('change', syncBusyControls);
  $('run-normalization').addEventListener('click', requestNormalization);
  $('cancel-reprocess').addEventListener('click', () => $('reprocess-dialog').close());
  $('confirm-reprocess').addEventListener('click', () => { $('reprocess-dialog').close(); runNormalization(true); });
  $('reprocess-dialog').addEventListener('close', () => { if ($('reprocess-dialog').open) return; document.body.classList.remove('modal-open'); syncBusyControls(); $('run-normalization').focus(); });
  $('close-attributes').addEventListener('click', () => $('attributes-dialog').close());
  $('attributes-dialog').addEventListener('close', () => {
    if ($('attributes-dialog').open) return;
    state.drawerRequest++;
    document.body.classList.remove('modal-open');
    if (state.drawerOpener?.isConnected) state.drawerOpener.focus(); else $('main-content').focus({ preventScroll: true });
  });
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Tab') return;
    const dialog = [$('attributes-dialog'), $('reprocess-dialog')].find((item) => item.open);
    if (!dialog) return;
    const controls = [...dialog.querySelectorAll('button:not(:disabled), input:not(:disabled), select:not(:disabled), a[href], [tabindex="0"]')].filter((item) => item.getClientRects().length);
    const first = controls[0], last = controls[controls.length - 1];
    if (!first) { event.preventDefault(); dialog.focus(); return; }
    if (!dialog.contains(document.activeElement) || event.shiftKey && document.activeElement === first || !event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus();
    }
  });
  ['normalization-search', 'comparison-status'].forEach((id) => $(id).addEventListener(id === 'normalization-search' ? 'input' : 'change', () => { state.comparisonPage = 1; renderComparisons(); }));
  $('comparison-previous').addEventListener('click', () => { state.comparisonPage--; renderComparisons(); });
  $('comparison-next').addEventListener('click', () => { state.comparisonPage++; renderComparisons(); });
  $('refresh-button').addEventListener('click', refresh);
  $('menu-toggle').addEventListener('click', () => {
    const open = !$('sidebar').classList.contains('open');
    $('sidebar').classList.toggle('open', open);
    $('sidebar').inert = !open;
    $('sidebar-overlay').hidden = !open;
    $('menu-toggle').setAttribute('aria-expanded', String(open));
    if (open) $('sidebar').querySelector('[aria-current="page"]')?.focus();
  });
  window.addEventListener('resize', () => { $('sidebar').inert = window.innerWidth <= 760 && !$('sidebar').classList.contains('open'); });
  $('sidebar-overlay').addEventListener('click', closeMenu);
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') closeMenu(); });
  window.addEventListener('hashchange', route);
  ['registry-search', 'cpse-filter', 'category-filter', 'normalization-filter'].forEach((id) => $(id).addEventListener(id === 'registry-search' ? 'input' : 'change', () => { state.page = 1; renderRegistry(); }));
  $('page-size').addEventListener('change', () => { state.size = Number($('page-size').value); state.page = 1; renderRegistry(); });
  $('previous-page').addEventListener('click', () => { state.page--; renderRegistry(); });
  $('next-page').addEventListener('click', () => { state.page++; renderRegistry(); });
  $('clear-filters').addEventListener('click', () => { ['registry-search', 'cpse-filter', 'category-filter', 'normalization-filter'].forEach((id) => $(id).value = ''); state.page = 1; renderRegistry(); });
  $('drop-zone').addEventListener('click', () => { if (!state.uploading) $('file-input').click(); });
  $('drop-zone').addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); if (!state.uploading) $('file-input').click(); } });
  $('file-input').addEventListener('change', (event) => { selectFile(event.target.files[0]); event.target.value = ''; });
  $('remove-file').addEventListener('click', () => { selectFile(null); $('file-input').value = ''; });
  ['dragenter', 'dragover'].forEach((type) => $('drop-zone').addEventListener(type, (event) => { event.preventDefault(); if (!state.uploading) $('drop-zone').classList.add('dragover'); }));
  ['dragleave', 'drop'].forEach((type) => $('drop-zone').addEventListener(type, (event) => { event.preventDefault(); $('drop-zone').classList.remove('dragover'); }));
  $('drop-zone').addEventListener('drop', (event) => {
    if (event.dataTransfer.files.length !== 1) { showNotice('upload-error', 'Choose one catalogue at a time.'); return; }
    selectFile(event.dataTransfer.files[0]);
  });
  $('upload-form').addEventListener('submit', importFile);
  route();
  refresh();
})();
