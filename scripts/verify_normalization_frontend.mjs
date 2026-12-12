// Real Day 2 browser workflow. The Python runner creates a disposable database.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import { chromium, expect } from 'playwright/test';

const base = process.argv[2];
if (!base || base === 'http://127.0.0.1:8000') throw new Error('Use the isolated Python test runner.');
const output = process.env.MATRIQ_TEST_OUTPUT;
if (!output) throw new Error('A test artifact directory is required.');
await fs.mkdir(output, { recursive: true });
// Use bundled Chromium on Linux; retain the installed Chrome default on Windows.
const browserChannel = process.env.MATRIQ_BROWSER_CHANNEL || (process.platform === 'win32' ? 'chrome' : undefined);
const browser = await chromium.launch({ channel: browserChannel, headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 1050 } });
const errors = [], checks = [];
page.on('pageerror', (error) => errors.push(error.message));
const json = async (path) => (await fetch(`${base}${path}`)).json();
const summaryRows = () => json('/api/materials?include_normalization=true&limit=1000');
const visit = async (name) => {
  if (await page.locator('#menu-toggle').isVisible() && await page.locator('#menu-toggle').getAttribute('aria-expanded') === 'false') await page.locator('#menu-toggle').click();
  await page.locator(`nav [data-page="${name}"]`).click();
};
const detail = (dialog, label) => dialog.locator('dt').filter({ hasText: new RegExp(`^${label}$`) }).locator('..').locator('dd');
try {
  assert.equal((await json('/api/stats')).total_materials, 0);
  await page.goto(base);
  await expect(page.locator('#connection-text')).toHaveText('Backend connected');
  await expect(page.locator('#dashboard-normalized')).toHaveText('0');
  const order = await page.locator('nav .nav-item').evaluateAll((links) => links.map((link) => link.dataset.page));
  assert.equal(order[order.indexOf('registry') + 1], 'normalization');
  assert.equal(order[order.indexOf('normalization') + 1], 'matching');
  await visit('normalization');
  await expect(page.locator('#run-normalization')).toBeDisabled();
  await expect(page.locator('#comparison-empty')).toBeVisible();
  checks.push('Normalization navigation is correctly placed; empty metrics and empty state use actual backend data.');

  const hostile = '<img src=x onerror=window.__day2Xss=1> CONTACTOR 18A MODEL AX-12.5/4';
  const csv = 'source_cpse,source_material_code,description,category,uom\n' + [
    'CPSE-UI,000001,HEX BLT M12 X 50 mm SS 304,Bolts,NOS',
    'CPSE-UI,000002,BALL VLV SS304 / SS316 DN25 CLASS150,Valves,ea',
    'CPSE-UI,000003,IND MTR 7.5KW 415V 50HZ 3PH,Motors,PCS',
    `CPSE-UI,000004,${hostile},Electrical components,EA`,
    'CPSE-UI,000005,PIPE NPS 2 SCH 40,Pipes,MM',
    `CPSE-UI,000006,${'x'.repeat(100001)},Bolts,ea`,
  ].join('\n');
  await visit('import');
  await page.locator('#file-input').setInputFiles({ name: 'synthetic-ui.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) });
  await page.locator('#upload-button').click();
  await expect(page.locator('#upload-success')).toContainText('Successfully imported 6 records');
  await expect(page.locator('#dashboard-pending')).toHaveText('6');
  const originals = await json('/api/materials?limit=1000');
  await visit('registry');
  await page.locator('#normalization-filter').selectOption('raw');
  await expect(page.locator('#registry-body tr')).toHaveCount(6);
  await expect(page.locator('#registry-body .details-button').first()).toBeDisabled();
  checks.push('Day 1 file import still works; imported rows are Raw/Pending and have no invented attributes.');

  await visit('normalization');
  await expect(page.locator('#normalization-pending')).toHaveText('6');
  await expect(page.locator('#reprocess-option')).not.toBeChecked();
  let requests = 0, release;
  await page.route('**/api/normalize', async (route) => {
    requests++;
    assert.equal(route.request().postDataJSON().reprocess, false);
    await new Promise((resolve) => { release = resolve; });
    await route.continue();
  });
  const responseWait = page.waitForResponse((response) => response.url() === `${base}/api/normalize` && response.request().method() === 'POST');
  await page.locator('#run-normalization').click();
  await expect.poll(() => requests).toBe(1);
  await expect(page.locator('#run-normalization')).toBeDisabled();
  await expect(page.locator('#normalization-progress')).toBeVisible();
  await expect(page.locator('#run-normalization')).toHaveAttribute('aria-busy', 'true');
  await page.locator('#run-normalization').dispatchEvent('click');
  assert.equal(requests, 1);
  release();
  const counts = await (await responseWait).json();
  assert.equal(counts.processed, 6);
  assert.equal(counts.successful, 5);
  assert.equal(counts.failed, 1);
  await expect(page.locator('#normalization-result')).toContainText('6 processed · 5 successful · 1 failed');
  await expect(page.locator('#normalization-progress')).toBeHidden();
  await page.unroute('**/api/normalize');
  const stats = await json('/api/normalization/stats');
  for (const [id, key] of [['normalized', 'successful'], ['pending', 'pending'], ['warnings', 'records_with_warnings'], ['failed', 'failed']]) {
    await expect(page.locator(`#dashboard-${id}`)).toHaveText(String(stats[key]));
  }
  await expect(page.locator('#total-materials')).toHaveText('6');
  await expect(page.locator('#run-normalization')).toBeDisabled();
  assert.deepEqual(await json('/api/materials?limit=1000'), originals);
  checks.push('Pending processing is real, guarded against concurrent clicks, and reports actual successes/failures; all metrics refresh and originals remain unchanged.');

  const card = page.locator('.comparison-card').filter({ has: page.locator('.material-code', { hasText: '000001' }) });
  await expect(card.locator('.comparison-column').first()).toContainText('HEX BLT M12 X 50 mm SS 304');
  await expect(card.locator('.normalized-column')).toContainText('HEX BOLT M12 X 50 MM SS304');
  await expect(card.locator('.normalized-column mark').first()).toBeVisible();
  await expect(card.locator('.comparison-column').first().locator('.comparison-meta')).toContainText('NOS');
  await expect(card.locator('.normalized-column .comparison-meta')).toContainText('ea');
  await page.locator('#comparison-next').click();
  await expect(page.locator('#comparison-page-info')).toHaveText('Page 2 of 2');
  await page.locator('#comparison-previous').click();
  await page.locator('#normalization-search').fill('INDUCTION MOTOR');
  await expect(page.locator('.comparison-card')).toHaveCount(1);
  await page.locator('#normalization-search').fill('');
  checks.push('Before/after values, changed wording, UOM/category, normalized search and comparison pagination work.');

  await visit('registry');
  await page.locator('#clear-filters').click();
  const allRows = await summaryRows();
  const expectedStates = {
    raw: allRows.filter((r) => r.normalization_status === 'pending').length,
    normalized: allRows.filter((r) => r.normalization_status === 'successful' && !r.normalization_warnings.length).length,
    warning: allRows.filter((r) => r.normalization_status === 'successful' && r.normalization_warnings.length).length,
    failed: allRows.filter((r) => r.normalization_status === 'failed').length,
  };
  for (const [name, count] of Object.entries(expectedStates)) {
    await page.locator('#normalization-filter').selectOption(name);
    await expect(page.locator('#registry-body tr')).toHaveCount(count);
  }
  await page.locator('#clear-filters').click();
  await page.locator('#registry-search').fill('INDUCTION MOTOR');
  await expect(page.locator('#registry-body tr')).toHaveCount(1);
  await expect(page.locator('#registry-body .material-code')).toHaveText('000003');
  await page.locator('#clear-filters').click();
  checks.push('Registry search includes normalized text; Raw, Normalized, Warning and Failed filters match actual persisted states.');

  const opener = page.getByRole('button', { name: 'View attributes for 000001 from CPSE-UI', exact: true });
  await opener.click();
  const drawer = page.getByRole('dialog', { name: 'Technical attributes', exact: true });
  await expect(drawer).toBeVisible();
  await expect(page.locator('#attributes-loading')).toBeHidden();
  await expect(detail(drawer, 'Original material code')).toHaveText('000001');
  await expect(detail(drawer, 'Original CPSE')).toHaveText('CPSE-UI');
  await expect(detail(drawer, 'Normalized UOM')).toHaveText('ea');
  await expect(detail(drawer, 'Original description')).toHaveText(originals[0].description);
  await expect(detail(drawer, 'Last processing attempt')).not.toHaveText('Not processed');
  await expect(drawer.locator('.source-evidence', { hasText: 'SS 304' }).first()).toBeVisible();
  await expect(drawer.locator('.attribute-card').filter({ has: page.getByRole('heading', { name: 'Thread pitch', exact: true }) })).toContainText('Unknown');
  await page.keyboard.press('Tab');
  assert.equal(await page.evaluate(() => document.getElementById('attributes-dialog').contains(document.activeElement)), true);
  await page.keyboard.press('Escape');
  await expect(drawer).not.toBeVisible();
  await expect(opener).toBeFocused();
  await page.getByRole('button', { name: 'View attributes for 000002 from CPSE-UI', exact: true }).click();
  const grade = drawer.locator('.attribute-card').filter({ has: page.getByRole('heading', { name: /^Material grade/ }) });
  await expect(grade).toContainText('SS304');
  await expect(grade).toContainText('SS316');
  await expect(grade).toContainText('Unknown — no single value selected');
  await expect(drawer.locator('.warning-list')).toContainText('Ambiguous attribute:material grade');
  await page.locator('#close-attributes').click();
  checks.push('Accessible drawer shows originals, units, evidence, timestamp, unknowns and ambiguous candidates; Escape closes and restores focus.');

  await page.getByRole('button', { name: 'View attributes for 000004 from CPSE-UI', exact: true }).click();
  await expect(detail(drawer, 'Original description')).toHaveText(hostile);
  assert.equal(await drawer.locator('img').count(), 0);
  assert.equal(await page.evaluate(() => window.__day2Xss), undefined);
  await page.locator('#close-attributes').click();
  checks.push('Imported markup stays literal in the drawer and comparison; no HTML event handler executes.');

  await visit('normalization');
  await page.locator('#reprocess-option').check();
  let reprocessRequests = 0;
  const listener = (request) => { if (request.url() === `${base}/api/normalize` && request.method() === 'POST') reprocessRequests++; };
  page.on('request', listener);
  await page.locator('#run-normalization').click();
  const confirmation = page.getByRole('dialog', { name: 'Reprocess material records?', exact: true });
  await expect(confirmation).toBeVisible();
  await expect(confirmation).toContainText('6 loaded records');
  await page.locator('#cancel-reprocess').click();
  await expect(confirmation).not.toBeVisible();
  assert.equal(reprocessRequests, 0);
  await page.locator('#run-normalization').click();
  const reprocessResponse = page.waitForResponse((response) => response.url() === `${base}/api/normalize` && response.request().method() === 'POST');
  await page.locator('#confirm-reprocess').click();
  assert.equal((await reprocessResponse).request().postDataJSON().reprocess, true);
  await expect(page.locator('#normalization-result')).toContainText('6 processed');
  await expect(page.locator('#run-normalization')).toBeEnabled();
  assert.equal(reprocessRequests, 1);
  page.off('request', listener);
  assert.deepEqual(await json('/api/materials?limit=1000'), originals);
  checks.push('Reprocessing requires confirmation; Cancel sends no request; Confirm uses explicit reprocess and preserves source records.');

  await page.route('**/api/normalize', (route) => route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'Normalization is temporarily unavailable.' }) }));
  await page.locator('#run-normalization').click();
  await page.locator('#confirm-reprocess').click();
  await expect(page.locator('#normalization-error')).toContainText('temporarily unavailable');
  await expect(page.locator('#run-normalization')).toBeEnabled();
  await page.unroute('**/api/normalize');
  await page.locator('#run-normalization').click();
  await page.locator('#confirm-reprocess').click();
  await expect(page.locator('#normalization-result')).toContainText('6 processed');
  await expect(page.locator('#run-normalization')).toBeEnabled();
  await expect(page.locator('#normalization-error')).toBeHidden();
  checks.push('A normalization API failure is surfaced safely; controls recover and the next real run clears the error.');

  await page.locator('#reprocess-option').uncheck();
  await page.locator('#comparison-status').selectOption('normalized');
  await page.screenshot({ path: `${output}/normalization-desktop.png`, fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator('#sidebar')).toHaveCSS('transform', 'matrix(1, 0, 0, 1, -256, 0)');
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.screenshot({ path: `${output}/normalization-mobile.png`, fullPage: true });
  await visit('registry');
  await page.locator('#normalization-filter').selectOption('normalized');
  await expect(page.locator('#registry-body tr')).toHaveCount(expectedStates.normalized);
  await page.getByRole('button', { name: 'View attributes for 000001 from CPSE-UI', exact: true }).click();
  await expect(drawer).toBeVisible();
  await expect(page.locator('#attributes-loading')).toBeHidden();
  assert.equal(await drawer.evaluate((node) => node.scrollWidth <= node.clientWidth), true);
  await page.screenshot({ path: `${output}/attributes-mobile.png` });
  await page.locator('#close-attributes').click();
  await visit('matching');
  await expect(page.locator('#page-matching')).toBeVisible();
  await expect(page.locator('#matching-empty')).toBeVisible();
  await visit('conflicts');
  await expect(page.locator('#page-conflicts')).toBeVisible();
  await expect(page.locator('#conflicts-empty')).toBeVisible();
  checks.push('390px normalization page, registry and attribute drawer fit the viewport; Day 3 matching/conflict navigation opens functional empty pages.');
  const bulkForm = new FormData();
  const bulkCsv = 'source_cpse,source_material_code,description\n' + Array.from({ length: 1001 }, (_, index) => `CPSE-BULK,${String(index).padStart(6, '0')},IND MTR 7.5KW 415V\n`).join('');
  bulkForm.append('file', new Blob([bulkCsv], { type: 'text/csv' }), 'synthetic-bulk.csv');
  assert.equal((await fetch(`${base}/api/import`, { method: 'POST', body: bulkForm })).status, 201);
  await visit('normalization');
  await page.locator('#normalization-refresh').click();
  await expect(page.locator('#normalization-pending')).toHaveText('1,001');
  const batches = [];
  const batchListener = (request) => { if (request.url() === `${base}/api/normalize` && request.method() === 'POST') batches.push(request.postDataJSON()); };
  page.on('request', batchListener);
  await page.locator('#run-normalization').click();
  await expect(page.locator('#normalization-result')).toContainText('1,001 processed · 1,001 successful · 0 failed', { timeout: 30000 });
  await expect(page.locator('#normalization-pending')).toHaveText('0');
  page.off('request', batchListener);
  assert.deepEqual(batches.map((batch) => batch.material_ids.length), [1000, 1]);
  assert.equal(batches.every((batch) => batch.reprocess === false), true);
  assert.deepEqual((await json('/api/materials?limit=6')).slice(0, 6), originals);
  checks.push('More than 1,000 pending records are processed in two real bounded batches; completed/failed original records are not reprocessed by default.');
  assert.deepEqual(errors, []);
  checks.push('No uncaught browser JavaScript errors.');
  console.log(checks.map((check, index) => `${index + 1}. PASS ${check}`).join('\n'));
  await fs.writeFile(`${output}/normalization-browser-results.json`, JSON.stringify({ passed: checks.length, checks, browserErrors: errors }, null, 2));
} finally { await browser.close(); }
