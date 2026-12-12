/* Core workspace: navigation, dashboard, import, registry, normalization and the attribute drawer.
   The API is served from the same origin. API values are always rendered as text, never as HTML. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const number = new Intl.NumberFormat();
  const MOBILE_BREAKPOINT = 960;
  const PAGES = {
    dashboard: 'Dashboard', import: 'Import', registry: 'Registry', normalization: 'Normalization',
    matching: 'AI Matching', conflicts: 'Conflicts', approvals: 'Approvals', unified: 'Unified Materials',
    analytics: 'Analytics', audit: 'Audit History', exports: 'Exports',
  };
  const STATE_LABELS = { raw: 'Pending', normalized: 'Normalized', warning: 'Warning', failed: 'Failed' };
  const state = {
    materials: [], stats: null, normalizationStats: null, page: 1, size: 20, comparisonPage: 1, file: null,
    uploading: false, refreshing: false, normalizing: false, matching: false, loaded: false, drawerRequest: 0, drawerOpener: null,
  };

  // ---------- Small DOM helpers ----------
  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = String(text);
    return node;
  }
  function icon(name) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'icon');
    svg.setAttribute('aria-hidden', 'true');
    const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
    use.setAttribute('href', `#i-${name}`);
    svg.append(use);
    return svg;
  }
  function cell(label, className = '', text) {
    const td = element('td', className, text);
    if (label) td.dataset.label = label;
    return td;
  }
  function showNotice(id, message) {
    $(id).textContent = message;
    $(id).hidden = !message;
  }
  function readable(name) { return String(name).replace(/_/g, ' ').replace(/^./, (letter) => letter.toUpperCase()); }
  function plural(count, word) { return `${number.format(count)} ${word}${count === 1 ? '' : 's'}`; }

  // ---------- API ----------
  function errorText(detail) {
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) return detail.map((error) => error.msg || 'Invalid request.').join(' ');
    if (detail?.message) return detail.message;
    return 'The request could not be completed. Please try again.';
  }
  async function api(path, options = {}) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), options.method === 'POST' ? 120000 : 30000);
    try {
      const response = await fetch(path, { ...options, signal: controller.signal });
      let body;
      try { body = await response.json(); }
      catch { throw new Error(`The server returned an unreadable response (HTTP ${response.status}). Refresh and try again.`); }
      if (!response.ok) throw new Error(errorText(body.detail));
      return body;
    } catch (error) {
      if (error.name === 'AbortError') throw new Error('The request timed out. Processing may still finish — refresh before retrying.');
      if (error instanceof TypeError) throw new Error('Cannot reach the backend. Check that the server is running.');
      throw error;
    } finally { clearTimeout(timeout); }
  }
  async function loadMaterials() {
    const rows = [];
    // The backend caps pages at 1,000 rows; load every page so search covers the whole registry.
    for (let offset = 0; ; offset += 1000) {
      const batch = await api(`/api/materials?limit=1000&offset=${offset}&include_normalization=true`);
      if (!Array.isArray(batch)) throw new Error('Unexpected registry response from the backend.');
      if (batch.some((row) => !['pending', 'successful', 'failed'].includes(row.normalization_status) || !Array.isArray(row.normalization_warnings))) {
        throw new Error('Normalization summaries are unavailable. Restart the backend with the updated code.');
      }
      rows.push(...batch);
      if (batch.length < 1000) return rows;
    }
  }
  function connection(ok) {
    $('connection').className = `connection ${ok ? 'online' : 'offline'}`;
    $('connection-text').textContent = ok ? 'Backend connected' : 'Backend unavailable';
  }

  // ---------- Filters ----------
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
    // JSON keeps a real category string distinct from SQL NULL, so no sentinel can collide with data.
    select.replaceChildren(new Option('All categories', ''), ...categories.map((value) =>
      new Option(value === null ? 'Uncategorized' : value, JSON.stringify(value))));
    if ([...select.options].some((option) => option.value === previous)) select.value = previous;
  }

  // ---------- Normalization state ----------
  function materialState(row) {
    if (row.normalization_status === 'failed') return 'failed';
    if (row.normalization_status === 'pending') return 'raw';
    if ((row.normalization_warnings || []).length) return 'warning';
    return 'normalized';
  }
  function stateBadge(row) {
    const key = materialState(row);
    return element('span', `state-badge state-${key}`, STATE_LABELS[key]);
  }
  function matchesSearch(row, search) {
    return !search || [row.source_material_code, row.description, row.normalized_description, row.source_cpse, row.category,
      row.normalized_category, row.uom, row.normalized_uom, row.status].some((value) => String(value || '').toLocaleLowerCase().includes(search));
  }
  function attributesButton(row) {
    const button = element('button', 'details-button', 'View Attributes');
    button.type = 'button';
    button.disabled = row.normalization_status === 'pending';
    button.setAttribute('aria-label', `View attributes for ${row.source_material_code} from ${row.source_cpse}`);
    button.title = button.disabled ? 'Normalize this record to view its attributes.' : 'Open values, attributes and source evidence';
    button.addEventListener('click', () => openAttributes(row.id, button));
    return button;
  }

  // ---------- Tables ----------
  function materialRow(row, recent = false) {
    const tr = element('tr');
    const description = cell('Description', 'description');
    const preview = element('div', 'registry-description', row.description);
    if (row.description.length > 250) { preview.tabIndex = 0; preview.setAttribute('aria-label', 'Scrollable original material description'); }
    description.append(preview);
    const source = cell('Source');
    source.append(element('span', 'source-tag', row.source_cpse));
    tr.append(cell('Material code', 'material-code', row.source_material_code), description, source, cell('Category', '', row.category || 'Uncategorized'));
    if (!recent) tr.append(cell('UOM', '', row.uom || '—'));
    const status = cell(recent ? 'Status' : 'Import');
    status.append(element('span', row.status === 'imported' ? 'status-tag' : 'source-tag', row.status === 'imported' ? 'Imported' : (row.status || '—')));
    tr.append(status);
    if (!recent) {
      const normalized = cell('Normalization');
      normalized.append(stateBadge(row));
      const details = cell('', 'actions');
      details.append(attributesButton(row));
      tr.append(normalized, details);
    }
    return tr;
  }

  // ---------- Dashboard ----------
  function renderNormalizationMetrics() {
    const stats = state.normalizationStats;
    const mapping = { normalized: 'successful', pending: 'pending', warnings: 'records_with_warnings', failed: 'failed' };
    Object.entries(mapping).forEach(([id, key]) => {
      $(`dashboard-${id}`).textContent = stats ? number.format(stats[key]) : '—';
      $(`normalization-${id === 'normalized' ? 'successful' : id}`).textContent = stats ? number.format(stats[key]) : '—';
    });
    const bar = $('dashboard-normalization-bar');
    bar.replaceChildren();
    if (!stats) return;
    const parts = [['success', stats.successful - stats.records_with_warnings], ['warning', stats.records_with_warnings], ['danger', stats.failed], ['neutral', stats.pending]];
    const total = parts.reduce((sum, [, value]) => sum + Math.max(0, value), 0);
    if (!total) return;
    parts.forEach(([kind, value]) => {
      if (value <= 0) return;
      const segment = element('span', kind);
      segment.style.width = `${(value / total) * 100}%`;
      bar.append(segment);
    });
  }
  function renderDashboard() {
    $('total-materials').textContent = state.stats ? number.format(state.stats.total_materials) : '—';
    $('total-sources').textContent = state.stats ? number.format(state.stats.total_cpses) : '—';
    $('nav-count').textContent = state.loaded ? number.format(state.materials.length) : '—';
    renderNormalizationMetrics();

    const chart = $('category-chart');
    chart.replaceChildren();
    const categories = state.stats ? [...state.stats.by_category].sort((a, b) => b.count - a.count) : [];
    $('category-count').textContent = state.stats ? `${number.format(categories.length)} ${categories.length === 1 ? 'category' : 'categories'}` : 'Unavailable';
    if (!categories.length) chart.append(element('p', 'empty-copy', state.stats ? 'Categories appear after your first import.' : 'Category data is unavailable. Refresh to reconnect.'));
    const max = Math.max(1, ...categories.map((item) => item.count));
    categories.slice(0, 10).forEach((item) => {
      const row = element('div', 'bar-row');
      const name = element('span', 'bar-name', item.category || 'Uncategorized');
      name.title = item.category || 'Uncategorized';
      const track = element('div', 'bar-track');
      const fill = element('div', 'bar-fill');
      fill.style.width = `${Math.max(2, Math.min(100, (item.count / max) * 100))}%`;
      track.append(fill);
      row.append(name, track, element('span', 'bar-value', number.format(item.count)));
      chart.append(row);
    });
    if (categories.length > 10) chart.append(element('p', 'empty-copy', `+ ${number.format(categories.length - 10)} more categories`));

    const sourceList = $('source-list');
    sourceList.replaceChildren();
    const sources = new Map();
    state.materials.forEach((row) => sources.set(row.source_cpse, (sources.get(row.source_cpse) || 0) + 1));
    [...sources].sort((a, b) => b[1] - a[1]).slice(0, 8).forEach(([name, count]) => {
      const row = element('div', 'source-item');
      const total = element('span', 'source-total', number.format(count));
      total.append(element('small', '', count === 1 ? 'record' : 'records'));
      const label = element('span', 'source-name', name);
      label.title = name;
      row.append(element('span', 'avatar', name.slice(0, 2).toUpperCase()), label, total);
      sourceList.append(row);
    });
    if (sources.size > 8) sourceList.append(element('p', 'empty-copy', `+ ${number.format(sources.size - 8)} more sources`));
    if (!sources.size) sourceList.append(element('p', 'empty-copy', state.loaded ? 'Imported sources appear here.' : 'Source data is unavailable.'));

    $('recent-body').replaceChildren(...state.materials.slice(-5).reverse().map((row) => materialRow(row, true)));
    $('recent-empty').hidden = !state.loaded || state.materials.length > 0;
  }

  // ---------- Registry ----------
  function renderRegistry() {
    const search = $('registry-search').value.trim().toLocaleLowerCase();
    const cpse = $('cpse-filter').value, category = $('category-filter').value;
    const normalizedState = $('normalization-filter').value;
    const rows = state.materials.filter((row) => (!cpse || row.source_cpse === cpse) && (!category || JSON.stringify(row.category) === category)
      && (!normalizedState || materialState(row) === normalizedState) && matchesSearch(row, search));
    const pages = Math.max(1, Math.ceil(rows.length / state.size));
    state.page = Math.max(1, Math.min(state.page, pages));
    const start = (state.page - 1) * state.size;
    $('registry-body').replaceChildren(...rows.slice(start, start + state.size).map((row) => materialRow(row)));
    $('registry-title-count').textContent = state.loaded ? number.format(state.materials.length) : '—';
    $('registry-empty').hidden = rows.length > 0 || state.refreshing;
    $('registry-empty-title').textContent = !state.loaded ? 'Registry unavailable' : state.materials.length ? 'No matching materials' : 'No materials yet';
    $('registry-empty-copy').textContent = !state.loaded ? 'Refresh the dashboard to try again.' : state.materials.length ? 'Try a different search or reset the filters.' : 'Import a catalogue to populate your registry.';
    $('pagination-info').textContent = state.loaded ? rows.length ? `${number.format(start + 1)}–${number.format(Math.min(start + state.size, rows.length))} of ${plural(rows.length, 'material')}` : '0 materials' : 'No records loaded';
    $('page-info').textContent = `Page ${state.page} of ${pages}`;
    $('previous-page').disabled = state.page <= 1;
    $('next-page').disabled = state.page >= pages;
  }

  // ---------- Refresh ----------
  async function refresh() {
    if (state.refreshing) return false;
    state.refreshing = true;
    $('refresh-button').classList.add('spinning');
    $('registry-loading').hidden = false;
    showNotice('global-error', '');
    syncBusyControls();
    const results = await Promise.allSettled([api('/api/health'), api('/api/stats'), loadMaterials(), api('/api/normalization/stats'), api('/api/runtime')]);
    const runtime = results[4].status === 'fulfilled' ? results[4].value : null;
    $('storage-warning').hidden = !runtime?.ephemeral_storage;
    $('storage-warning').textContent = runtime?.ephemeral_storage ? runtime.message : '';
    connection(results[0].status === 'fulfilled' && results[0].value.status === 'ok');
    state.stats = results[1].status === 'fulfilled' ? results[1].value : null;
    state.loaded = results[2].status === 'fulfilled';
    state.materials = state.loaded ? results[2].value : [];
    state.normalizationStats = results[3].status === 'fulfilled' ? results[3].value : null;
    setSelect('cpse-filter', state.materials.map((row) => row.source_cpse), 'All sources');
    setCategorySelect();
    const errors = results.filter((result) => result.status === 'rejected');
    if (errors.length) showNotice('global-error', `Some workspace data could not be loaded. ${errors[0].reason.message}`);
    const ok = errors.length === 0;
    $('last-updated').textContent = ok ? `updated ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}` : 'refresh incomplete';
    state.refreshing = false;
    $('refresh-button').classList.remove('spinning');
    $('registry-loading').hidden = true;
    renderDashboard();
    renderRegistry();
    renderComparisons();
    syncBusyControls();
    window.dispatchEvent(new CustomEvent('matriq:workspace-refreshed'));
    return ok;
  }

  // ---------- Navigation ----------
  function isMobile() { return window.innerWidth <= MOBILE_BREAKPOINT; }
  function closeMenu() {
    const wasOpen = $('sidebar').classList.contains('open');
    $('sidebar').classList.remove('open');
    $('sidebar').inert = isMobile();
    $('sidebar-overlay').hidden = true;
    $('menu-toggle').setAttribute('aria-expanded', 'false');
    if (wasOpen) $('menu-toggle').focus();
  }
  function route() {
    let page = location.hash.slice(1) || 'dashboard';
    if (!Object.hasOwn(PAGES, page)) page = 'dashboard';
    Object.keys(PAGES).forEach((name) => { $(`page-${name}`).hidden = name !== page; });
    $('breadcrumb-current').textContent = PAGES[page];
    document.title = `${PAGES[page]} · MATRIQ AI`;
    document.querySelectorAll('.nav-item').forEach((link) => {
      const active = link.dataset.page === page;
      link.classList.toggle('active', active);
      if (active) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
    });
    closeMenu();
    $('main-content').focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: 'instant' });
  }

  // ---------- Import ----------
  function formatSize(bytes) { return bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1024 / 1024).toFixed(2)} MB`; }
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
    if (state.file) {
      $('file-name').textContent = state.file.name;
      $('file-size').textContent = `${formatSize(state.file.size)} · ready to import`;
    }
    syncBusyControls();
  }
  async function importFile(event) {
    event.preventDefault();
    if (!state.file || state.uploading || state.refreshing || state.normalizing || state.matching) return;
    state.uploading = true;
    syncBusyControls();
    $('remove-file').disabled = true;
    $('drop-zone').classList.add('busy');
    $('upload-button-text').textContent = 'Importing…';
    $('upload-button').classList.add('spinning');
    showNotice('upload-error', '');
    showNotice('upload-success', '');
    const form = new FormData();
    form.append('file', state.file);
    try {
      const result = await api('/api/import', { method: 'POST', body: form });
      connection(true);
      // Report the server's own count, then reload every view from the database.
      const message = `Successfully imported ${number.format(result.imported_count)} ${result.imported_count === 1 ? 'record' : 'records'} from ${result.source_filename}.`;
      state.file = null;
      $('file-input').value = '';
      $('selected-file').hidden = true;
      showNotice('upload-success', message);
      const refreshed = await refresh();
      if (!refreshed) showNotice('upload-success', `${message} The import is saved, but the workspace refresh was incomplete. Use Refresh on the dashboard — do not import again.`);
    } catch (error) { showNotice('upload-error', error.message); }
    finally {
      state.uploading = false;
      $('remove-file').disabled = false;
      $('drop-zone').classList.remove('busy');
      $('upload-button').classList.remove('spinning');
      $('upload-button-text').textContent = 'Import catalogue';
      syncBusyControls();
    }
  }

  // ---------- Normalization ----------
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
      const pending = selectedNormalizationRows().length;
      $('normalization-scope').textContent = !state.loaded || !state.normalizationStats ? 'Normalization data is unavailable. Refresh to reconnect.'
        : $('reprocess-option').checked ? `${plural(state.materials.length, 'loaded record')} will be reprocessed after confirmation.`
        : pending ? `${plural(pending, 'pending record')} ready to process. Processed records are left unchanged.` : 'All records are processed. Import more data or choose reprocess.';
    }
    $('run-normalization').setAttribute('aria-busy', String(state.normalizing));
    window.dispatchEvent(new CustomEvent('matriq:workspace-busy', { detail: { busy: Boolean(state.uploading || state.refreshing || state.normalizing || $('reprocess-dialog').open) } }));
  }
  function changedDescription(original, normalized) {
    const text = element('p', 'comparison-description');
    if (normalized === null || normalized === undefined) {
      text.append(element('span', 'unknown-value', 'Not available — no successful normalization yet'));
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
      columns.append(comparisonColumn('Original', row.description, row.uom, row.category),
        comparisonColumn('Normalized', row.normalized_description, row.normalized_uom, row.normalized_category, true, row.description));
      card.append(heading, columns);
      const warnings = (row.normalization_warnings || []).length;
      if (warnings) card.append(element('p', 'comparison-warning', `${plural(warnings, 'review warning')} — open attributes for details.`));
      return card;
    });
    $('comparison-list').replaceChildren(...cards);
    $('comparison-total').textContent = state.loaded ? plural(state.materials.length, 'record') : 'Unavailable';
    $('comparison-empty').hidden = rows.length > 0 || state.refreshing;
    $('comparison-empty-copy').textContent = !state.loaded ? 'Comparison data is unavailable. Refresh to reconnect.' : state.materials.length ? 'No records match this search and filter.' : 'Import a catalogue to start normalization.';
    $('comparison-info').textContent = rows.length ? `${number.format(start + 1)}–${number.format(Math.min(start + size, rows.length))} of ${plural(rows.length, 'record')}` : '0 records';
    $('comparison-page-info').textContent = `Page ${state.comparisonPage} of ${pages}`;
    $('comparison-previous').disabled = state.comparisonPage <= 1;
    $('comparison-next').disabled = state.comparisonPage >= pages;
  }
  function requestNormalization() {
    if (state.normalizing || state.uploading || state.refreshing || state.matching || $('reprocess-dialog').open || !state.loaded || !state.normalizationStats || !selectedNormalizationRows().length) return;
    if ($('reprocess-option').checked) {
      $('reprocess-description').textContent = `This will reprocess ${number.format(state.materials.length)} loaded records, including ones that already succeeded or failed.`;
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
    $('run-normalization-text').textContent = 'Processing…';
    showNotice('normalization-error', '');
    showNotice('normalization-result', '');
    const totals = { processed: 0, successful: 0, failed: 0, warning_count: 0, records_with_warnings: 0 };
    let completed = false;
    try {
      for (let offset = 0; offset < ids.length; offset += 1000) {
        showNotice('normalization-progress', `Processing batch ${Math.floor(offset / 1000) + 1} of ${Math.ceil(ids.length / 1000)} · ${number.format(totals.processed)} records done so far.`);
        const result = await api('/api/normalize', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ reprocess, material_ids: ids.slice(offset, offset + 1000), limit: 1000 }) });
        const keys = Object.keys(totals);
        if (keys.some((key) => !Number.isInteger(result[key]) || result[key] < 0) || result.processed !== result.successful + result.failed) {
          throw new Error('The backend returned incomplete processing counts. Refresh before retrying.');
        }
        keys.forEach((key) => { totals[key] += result[key]; });
      }
      completed = true;
    } catch (error) {
      showNotice('normalization-error', `${error.message} ${totals.processed ? 'Earlier batches are saved. Refresh before retrying.' : 'Refresh before retrying; a timed-out request may still complete.'}`);
    } finally {
      state.normalizing = false;
      const refreshed = await refresh();
      if (completed || totals.processed) {
        showNotice('normalization-result', `${completed ? 'Normalization complete' : 'Completed batches'}: ${number.format(totals.processed)} processed · ${number.format(totals.successful)} successful · ${number.format(totals.failed)} failed · ${plural(totals.records_with_warnings, 'record')} with warnings.${refreshed ? '' : ' Results are saved, but the refresh was incomplete.'}`);
      }
      $('normalization-progress').hidden = true;
      $('run-normalization').classList.remove('spinning');
      $('run-normalization-text').textContent = 'Run Normalization';
      syncBusyControls();
    }
  }

  // ---------- Attribute drawer ----------
  function valueText(value) {
    return value === null || value === undefined ? 'Unknown' : Array.isArray(value) ? value.join(' × ') : typeof value === 'object' ? JSON.stringify(value) : String(value);
  }
  function evidenceNodes(evidence) {
    const block = element('div', 'evidence-block');
    if (!evidence || !evidence.length) { block.append(element('span', 'evidence-label', 'No source evidence available.')); return block; }
    evidence.forEach((entry) => {
      block.append(element('span', 'evidence-label', `${readable(entry.field || 'source')} · chars ${entry.start ?? '?'}–${entry.end ?? '?'}`), element('code', 'source-evidence', entry.text ?? 'Unknown'));
    });
    return block;
  }
  function candidateNodes(candidate) {
    const block = element('div', 'pair-attribute');
    const value = element('div', 'attribute-value', valueText(candidate.value));
    if (candidate.unit) value.append(element('span', 'attribute-unit', candidate.unit));
    block.append(value);
    const qualifiers = Object.entries(candidate).filter(([key]) => !['value', 'unit', 'evidence', 'ambiguous', 'candidates'].includes(key));
    if (qualifiers.length) block.append(element('p', 'attribute-qualifiers', qualifiers.map(([key, item]) => `${readable(key)}: ${valueText(item)}`).join(' · ')));
    block.append(evidenceNodes(candidate.evidence));
    return block;
  }
  const EXPECTED_ATTRIBUTES = {
    Bolts: ['product_type', 'material_grade', 'thread_diameter', 'length', 'thread_pitch'], Nuts: ['product_type', 'material_grade', 'thread_diameter', 'length', 'thread_pitch'],
    Fasteners: ['product_type', 'material_grade', 'thread_diameter', 'length', 'thread_pitch'], Pipes: ['product_type', 'material_type', 'nominal_size', 'schedule', 'material_grade'],
    Valves: ['valve_type', 'nominal_size', 'pressure_class', 'material_grade'], Bearings: ['bearing_type', 'model_number', 'dimensions', 'seal_suffix', 'clearance_suffix'],
    Motors: ['power_rating', 'voltage', 'frequency', 'rpm', 'phase'], Pumps: ['pump_type', 'flow_rate', 'head', 'power_rating'],
    'Electrical components': ['component_type', 'voltage', 'current', 'power_rating', 'model_number'],
  };
  function renderAttributes(record) {
    const content = $('attributes-content');
    const stateLine = element('div', 'drawer-state');
    stateLine.append(element('span', 'material-code', record.source_material_code), element('span', 'source-tag', record.source_cpse), stateBadge(record));
    const source = element('section', 'drawer-section');
    source.append(element('h3', '', 'Record'));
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

    const extracted = element('section', 'drawer-section');
    extracted.append(element('h3', '', 'Technical attributes'));
    const attributes = record.extracted_attributes || {};
    const keys = [...new Set([...(EXPECTED_ATTRIBUTES[record.normalized_category || record.category] || []), ...Object.keys(attributes)])];
    const cards = element('div', 'attribute-grid');
    keys.forEach((key) => {
      const attribute = attributes[key], card = element('article', 'attribute-card');
      const heading = element('h4', '', readable(key));
      if (attribute?.ambiguous) heading.append(element('span', 'state-badge state-warning', 'Ambiguous'));
      card.append(heading);
      if (!attribute) card.append(element('p', 'unknown-value', 'Unknown — not stated or not reliably extracted.'));
      else if (attribute.ambiguous) {
        card.append(element('p', 'unknown-value', 'Unknown — no single value selected.'));
        (attribute.candidates || []).forEach((candidate, index) => { card.append(element('p', 'candidate-label', `Candidate ${index + 1}`), candidateNodes(candidate)); });
      } else card.append(candidateNodes(attribute));
      cards.append(card);
    });
    if (keys.length) extracted.append(cards);
    else extracted.append(element('p', 'unknown-value', 'No supported attributes were extracted. Unknown specifications are left blank.'));

    const warnings = element('section', 'drawer-section');
    warnings.append(element('h3', '', 'Warnings'));
    if (record.normalization_warnings?.length) {
      const list = element('ul', 'warning-list');
      record.normalization_warnings.forEach((warning) => list.append(element('li', '', readable(warning))));
      warnings.append(list);
    } else warnings.append(element('p', 'drawer-explanation', 'No processing warnings.'));
    content.append(stateLine, source, extracted, warnings,
      element('p', 'drawer-explanation', 'Values come from source-backed rules; unknown values stay unknown. Nominal sizes and pressure classes are designations, not measurements.'));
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
    } finally {
      if (state.drawerRequest === request) { $('attributes-loading').hidden = true; $('attributes-content').setAttribute('aria-busy', 'false'); }
    }
  }
  // Close a dialog when its backdrop (outside the panel) is clicked.
  function closeOnBackdrop(dialog, allowed = () => true) {
    dialog.addEventListener('click', (event) => {
      if (event.target !== dialog || !allowed()) return;
      const box = dialog.getBoundingClientRect();
      if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) dialog.close();
    });
  }
  window.MatriqUI = { closeOnBackdrop };

  // ---------- Events ----------
  window.addEventListener('matriq:matching-busy', (event) => { state.matching = event.detail.busy; syncBusyControls(); });
  $('normalization-refresh').addEventListener('click', refresh);
  $('reprocess-option').addEventListener('change', syncBusyControls);
  $('run-normalization').addEventListener('click', requestNormalization);
  $('cancel-reprocess').addEventListener('click', () => $('reprocess-dialog').close());
  $('confirm-reprocess').addEventListener('click', () => { $('reprocess-dialog').close(); runNormalization(true); });
  $('reprocess-dialog').addEventListener('close', () => {
    if ($('reprocess-dialog').open) return;
    document.body.classList.remove('modal-open');
    syncBusyControls();
    $('run-normalization').focus();
  });
  closeOnBackdrop($('reprocess-dialog'));
  closeOnBackdrop($('attributes-dialog'));
  $('close-attributes').addEventListener('click', () => $('attributes-dialog').close());
  $('attributes-dialog').addEventListener('close', () => {
    if ($('attributes-dialog').open) return;
    state.drawerRequest++;
    document.body.classList.remove('modal-open');
    if (state.drawerOpener?.isConnected) state.drawerOpener.focus(); else $('main-content').focus({ preventScroll: true });
  });
  // Keep keyboard focus inside the attribute drawer and confirmation dialog while they are open.
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Tab') return;
    const dialog = [$('attributes-dialog'), $('reprocess-dialog')].find((item) => item.open);
    if (!dialog) return;
    const controls = [...dialog.querySelectorAll('button:not(:disabled), input:not(:disabled), select:not(:disabled), a[href], [tabindex="0"]')].filter((item) => item.getClientRects().length);
    const first = controls[0], last = controls[controls.length - 1];
    if (!first) { event.preventDefault(); dialog.focus(); return; }
    if (!dialog.contains(document.activeElement) || (event.shiftKey && document.activeElement === first) || (!event.shiftKey && document.activeElement === last)) {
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
    $('sidebar').inert = !open && isMobile();
    $('sidebar-overlay').hidden = !open;
    $('menu-toggle').setAttribute('aria-expanded', String(open));
    if (open) $('sidebar').querySelector('[aria-current="page"]')?.focus();
  });
  window.addEventListener('resize', () => {
    if (!isMobile() && $('sidebar').classList.contains('open')) closeMenu();
    $('sidebar').inert = isMobile() && !$('sidebar').classList.contains('open');
  });
  $('sidebar-overlay').addEventListener('click', closeMenu);
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape' && $('sidebar').classList.contains('open')) closeMenu(); });
  // The skip link moves focus without changing the page route.
  document.querySelector('.skip-link').addEventListener('click', (event) => { event.preventDefault(); $('main-content').focus(); });
  window.addEventListener('hashchange', route);
  ['registry-search', 'cpse-filter', 'category-filter', 'normalization-filter'].forEach((id) => $(id).addEventListener(id === 'registry-search' ? 'input' : 'change', () => { state.page = 1; renderRegistry(); }));
  $('page-size').addEventListener('change', () => { state.size = Number($('page-size').value); state.page = 1; renderRegistry(); });
  $('previous-page').addEventListener('click', () => { state.page--; renderRegistry(); });
  $('next-page').addEventListener('click', () => { state.page++; renderRegistry(); });
  $('clear-filters').addEventListener('click', () => { ['registry-search', 'cpse-filter', 'category-filter', 'normalization-filter'].forEach((id) => { $(id).value = ''; }); state.page = 1; renderRegistry(); });
  $('drop-zone').addEventListener('click', () => { if (!state.uploading) $('file-input').click(); });
  $('drop-zone').addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); if (!state.uploading) $('file-input').click(); } });
  $('file-input').addEventListener('change', (event) => { selectFile(event.target.files[0]); event.target.value = ''; });
  $('remove-file').addEventListener('click', () => { selectFile(null); $('file-input').value = ''; });
  ['dragenter', 'dragover'].forEach((type) => $('drop-zone').addEventListener(type, (event) => { event.preventDefault(); if (!state.uploading) $('drop-zone').classList.add('dragover'); }));
  ['dragleave', 'drop'].forEach((type) => $('drop-zone').addEventListener(type, (event) => { event.preventDefault(); $('drop-zone').classList.remove('dragover'); }));
  $('drop-zone').addEventListener('drop', (event) => {
    if (event.dataTransfer.files.length !== 1) { showNotice('upload-error', 'Drop one catalogue at a time.'); return; }
    selectFile(event.dataTransfer.files[0]);
  });
  $('upload-form').addEventListener('submit', importFile);
  route();
  // Deferred scripts all run before DOMContentLoaded, so matching.js and governance.js
  // are listening for the 'matriq:workspace-refreshed' event this first refresh sends.
  document.addEventListener('DOMContentLoaded', () => refresh(), { once: true });
})();
