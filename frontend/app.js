/* The API is on the same origin as this page; no CORS setup or API keys needed. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const number = new Intl.NumberFormat();
  const state = { materials: [], stats: null, page: 1, size: 20, file: null, uploading: false, refreshing: false, loaded: false };
  const planned = {
    matching: ['AI Matching', 'Find the same material, across catalogues.', 'A future matching workflow will compare material descriptions and specifications across sources.'],
    conflicts: ['Conflict Detection', 'Keep specification differences in view.', 'A future detection workflow will surface differences in grades, sizes, pressure ratings and other technical attributes.'],
    approvals: ['Approval Queue', 'Give every decision a human review.', 'A future approval workflow will let reviewers assess material suggestions and record their decisions.'],
    analytics: ['Analytics & Reports', 'Turn your catalogue into a clearer picture.', 'Extended analytics and downloadable reports are planned. Current material and source counts are available on the dashboard.'],
  };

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
      const body = await response.json();
      if (!response.ok) throw new Error(errorText(body.detail));
      return body;
    } catch (error) {
      if (error.name === 'AbortError') throw new Error('The request timed out. Check the backend connection. An import may still finish; refresh the registry before retrying.');
      if (error instanceof TypeError) throw new Error('Cannot reach the backend. Check that the local server is running.');
      throw error;
    } finally { clearTimeout(timeout); }
  }
  async function loadMaterials() {
    const rows = [];
    // The backend caps individual pages at 1,000 rows. Load each page so filters
    // and search operate across the entire registry, not just its first page.
    for (let offset = 0; ; offset += 1000) {
      const batch = await api(`/api/materials?limit=1000&offset=${offset}`);
      if (!Array.isArray(batch)) throw new Error('Unexpected registry response from the backend.');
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
    tr.append(element('td', 'material-code', row.source_material_code), element('td', 'description', row.description));
    const source = element('td');
    source.append(element('span', 'source-tag', row.source_cpse));
    tr.append(source, element('td', '', row.category || 'Uncategorized'));
    if (!recent) tr.append(element('td', '', row.uom || '—'));
    tr.append(statusCell(row.status));
    return tr;
  }
  function renderDashboard() {
    $('total-materials').textContent = state.stats ? number.format(state.stats.total_materials) : '—';
    $('total-sources').textContent = state.stats ? number.format(state.stats.total_cpses) : '—';
    $('nav-count').textContent = state.loaded ? number.format(state.materials.length) : '—';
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
    const rows = state.materials.filter((row) => (!cpse || row.source_cpse === cpse) && (!category || JSON.stringify(row.category) === category) && (!search || [row.source_material_code, row.description, row.source_cpse, row.category, row.uom, row.status].some((value) => String(value || '').toLocaleLowerCase().includes(search))));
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
    const results = await Promise.allSettled([api('/api/health'), api('/api/stats'), loadMaterials()]);
    connection(results[0].status === 'fulfilled' && results[0].value.status === 'ok');
    state.stats = results[1].status === 'fulfilled' ? results[1].value : null;
    state.loaded = results[2].status === 'fulfilled';
    state.materials = state.loaded ? results[2].value : [];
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
    return ok;
  }
  function closeMenu() {
    $('sidebar').classList.remove('open');
    $('sidebar-overlay').hidden = true;
    $('menu-toggle').setAttribute('aria-expanded', 'false');
  }
  function route() {
    let page = location.hash.slice(1) || 'dashboard';
    if (!['dashboard', 'import', 'registry', ...Object.keys(planned)].includes(page)) page = 'dashboard';
    ['dashboard', 'import', 'registry', 'planned'].forEach((name) => $(`page-${name}`).hidden = true);
    const isPlanned = Boolean(planned[page]);
    $(`page-${isPlanned ? 'planned' : page}`).hidden = false;
    const title = isPlanned ? planned[page][0] : { dashboard: 'Dashboard', import: 'Import Materials', registry: 'Material Registry' }[page];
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
    $('upload-button').disabled = !state.file || state.refreshing;
    if (state.file) {
      $('file-name').textContent = state.file.name;
      $('file-size').textContent = `${state.file.size < 1024 * 1024 ? `${(state.file.size / 1024).toFixed(1)} KB` : `${(state.file.size / 1024 / 1024).toFixed(2)} MB`} · Ready to validate`;
    }
  }
  async function importFile(event) {
    event.preventDefault();
    if (!state.file || state.uploading || state.refreshing) return;
    state.uploading = true;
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
    }
  }
  $('refresh-button').addEventListener('click', refresh);
  $('menu-toggle').addEventListener('click', () => {
    const open = !$('sidebar').classList.contains('open');
    $('sidebar').classList.toggle('open', open);
    $('sidebar-overlay').hidden = !open;
    $('menu-toggle').setAttribute('aria-expanded', String(open));
  });
  $('sidebar-overlay').addEventListener('click', closeMenu);
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') closeMenu(); });
  window.addEventListener('hashchange', route);
  ['registry-search', 'cpse-filter', 'category-filter'].forEach((id) => $(id).addEventListener(id === 'registry-search' ? 'input' : 'change', () => { state.page = 1; renderRegistry(); }));
  $('page-size').addEventListener('change', () => { state.size = Number($('page-size').value); state.page = 1; renderRegistry(); });
  $('previous-page').addEventListener('click', () => { state.page--; renderRegistry(); });
  $('next-page').addEventListener('click', () => { state.page++; renderRegistry(); });
  $('clear-filters').addEventListener('click', () => { ['registry-search', 'cpse-filter', 'category-filter'].forEach((id) => $(id).value = ''); state.page = 1; renderRegistry(); });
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
