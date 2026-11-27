// Actual HTTP/SQLite matching workflow; only explicit error paths are fault-injected.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import { chromium, expect } from 'playwright/test';

const base = process.argv[2], output = process.env.MATRIQ_TEST_OUTPUT;
if (!base || base === 'http://127.0.0.1:8000' || !output) throw new Error('Use the isolated Python --matching test runner.');
await fs.mkdir(output, { recursive: true });
// Use bundled Chromium on Linux; retain the installed Chrome default on Windows.
const browserChannel = process.env.MATRIQ_BROWSER_CHANNEL || (process.platform === 'win32' ? 'chrome' : undefined);
const browser = await chromium.launch({ channel: browserChannel, headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 1050 } });
const checks = [], errors = [];
page.on('pageerror', (error) => errors.push(error.message));
const json = async (path) => { const response = await fetch(base + path); assert.equal(response.status, 200); return response.json(); };
const visit = async (name) => {
  if (await page.locator('#menu-toggle').isVisible() && await page.locator('#menu-toggle').getAttribute('aria-expanded') === 'false') await page.locator('#menu-toggle').click();
  await page.locator(`nav [data-page="${name}"]`).click();
};
const noOverflow = async () => assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
const post = async (path, value) => { const response = await fetch(base + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(value) }); assert.equal(response.status, 200); return response.json(); };
try {
  await page.goto(base);
  await expect(page.locator('#connection-text')).toHaveText('Backend connected');
  await expect(page.locator('#dashboard-matches')).toHaveText('Not analyzed');
  await visit('matching');
  await expect(page.locator('#matching-empty')).toBeVisible();
  await expect(page.locator('#matching-analyzed')).toHaveText('Not analyzed');
  await expect(page.locator('#page-planned')).toBeHidden();
  await visit('conflicts');
  await expect(page.locator('#conflicts-empty')).toBeVisible();
  checks.push('Empty pages and dashboard use Not analyzed until an actual completed run exists.');

  const bolt = 'HEX BOLT M12 X 1.75 X 50 MM SS304';
  const hostile = '<img src=x onerror=window.__day3Xss=1> CONTACTOR 18 A MODEL AX-12.5/4';
  const rows = [
    ['A','000001',bolt,'Bolts','PCS'], ['B','000002','SS304 HEX BLT M12X1.75X50MM','Bolts','NOS'],
    ['C','000003',bolt.replace('304','316'),'Bolts','EA'], ['A','000004',bolt,'Bolts','PCS'],
    ['D','000005',bolt,'Bolts','PCS'], ['E','000006',bolt,'Bolts','PCS'],
    ['PIPE-A','000007','PIPE SS304 NPS 2 SCH40','Pipes','M'], ['PIPE-B','000008','PIPE SS304 NPS 2 SCH80','Pipes','M'],
    ['ELEC-A','000009',hostile,'Electrical components','EA'], ['ELEC-B','000010',hostile,'Electrical components','EA'],
    ['RAW','000011','MOTOR 7.5 KW','Motors','EA'], ['FAILED','000012','x'.repeat(100001),'Bolts','EA'],
  ];
  const csv = 'source_cpse,source_material_code,description,category,uom\n' + rows.map((r) => r.map((v) => `"${v.replaceAll('"','""')}"`).join(',')).join('\n');
  await visit('import');
  await page.locator('#file-input').setInputFiles({ name: 'synthetic-matching.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) });
  await page.locator('#upload-button').click();
  await expect(page.locator('#upload-success')).toContainText('Successfully imported 12 records');
  const normalized = await post('/api/normalize', { material_ids: [1,2,3,4,5,6,7,8,9,10,12] });
  assert.equal(normalized.successful, 10); assert.equal(normalized.failed, 1);
  const originals = await json('/api/materials?limit=1000');
  await visit('dashboard'); await page.locator('#refresh-button').click();
  await expect(page.locator('#dashboard-normalized')).toHaveText('10');
  await visit('matching'); await expect(page.locator('#run-matching')).toBeEnabled();

  let requests = 0, release;
  await page.route('**/api/matching/run', async (route) => {
    requests++;
    const config = route.request().postDataJSON();
    assert.equal(config.cosine_weight, 0.5); assert.equal(config.rapidfuzz_weight, 0.5);
    await new Promise((resolve) => { release = resolve; });
    await route.continue();
  });
  await page.locator('#run-matching').click();
  await expect.poll(() => requests).toBe(1);
  await expect(page.locator('#run-matching')).toBeDisabled();
  await expect(page.locator('#matching-progress')).toBeVisible();
  await expect(page.locator('#run-normalization')).toBeDisabled();
  await page.locator('#matching-form').evaluate((form) => form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  assert.equal(requests, 1); release();
  await expect(page.locator('#matching-success')).toContainText('completed');
  await expect(page.locator('#run-matching')).toBeEnabled();
  await page.unroute('**/api/matching/run');
  let stats = await json('/api/matching/stats');
  await expect(page.locator('#matching-analyzed')).toHaveText(String(stats.run.summary.eligible_records));
  await expect(page.locator('#matching-duplicates')).toHaveText(String(stats.classification_counts.POTENTIAL_DUPLICATE));
  await expect(page.locator('#matching-review')).toHaveText(String(stats.classification_counts.REVIEW_REQUIRED));
  await expect(page.locator('#matching-conflicts')).toHaveText(String(stats.classification_counts.SPECIFICATION_CONFLICT));
  await expect(page.locator('#dashboard-matches')).toHaveText(String(stats.classification_counts.POTENTIAL_DUPLICATE));
  await expect(page.locator('#dashboard-conflicts')).toHaveText(String(stats.classification_counts.SPECIFICATION_CONFLICT));
  await page.locator('#matching-excluded').evaluate((n) => { n.open = true; });
  await expect(page.locator('#matching-excluded-count')).toContainText('2 excluded records');
  await expect(page.locator('#matching-excluded-list')).toContainText('Pending: 1');
  await expect(page.locator('#matching-excluded-list')).toContainText('Failed: 1');
  assert.deepEqual(await json('/api/materials?limit=1000'), originals);
  checks.push('A single guarded real run persists results, refreshes actual dashboard/run metrics and reports pending/failed exclusions without changing source records.');

  await page.locator('#matching-page-size').selectOption('10');
  await expect(page.locator('#matching-body tr')).toHaveCount(10);
  const firstIds = await page.locator('#matching-body tr').evaluateAll((r) => r.map((n) => n.dataset.candidateId));
  await page.locator('#matching-next').click();
  await expect(page.locator('#matching-page-info')).toHaveText('Page 2 of 2');
  await expect(page.locator('#matching-loading')).toBeHidden();
  const secondIds = await page.locator('#matching-body tr').evaluateAll((r) => r.map((n) => n.dataset.candidateId));
  assert(secondIds.every((id) => !firstIds.includes(id)));
  await page.locator('#matching-search').fill('000001');
  const expectedSearch = await json('/api/matches?search=000001');
  await expect(page.locator('#matching-body tr')).toHaveCount(expectedSearch.total);
  await page.locator('#matching-classification').selectOption('POTENTIAL_DUPLICATE');
  await page.locator('#matching-category').selectOption('Bolts');
  await page.locator('#matching-source').selectOption('A');
  const expectedFiltered = await json('/api/matches?search=000001&classification=POTENTIAL_DUPLICATE&category=Bolts&source=A');
  await expect(page.locator('#matching-body tr')).toHaveCount(expectedFiltered.total);
  await page.locator('#matching-sort').selectOption('score_asc');
  await expect(page.locator('#matching-loading')).toBeHidden();
  const ids = await page.locator('#matching-body tr').evaluateAll((r) => r.map((n) => Number(n.dataset.candidateId)));
  const sorted = await json('/api/matches?search=000001&classification=POTENTIAL_DUPLICATE&category=Bolts&source=A&sort=score_asc');
  assert.deepEqual(ids, sorted.items.map((r) => r.id));
  await page.locator('#matching-search').fill('NO SUCH SYNTHETIC MATERIAL');
  await expect(page.locator('#matching-empty')).toBeVisible();
  await expect(page.locator('#matching-empty-title')).toHaveText('No results for this view');
  await page.locator('#matching-reset').click();
  await expect(page.locator('#matching-body tr')).toHaveCount(10);
  checks.push('Server-side search, combined classification/category/source filters, sorting, pagination, reset and empty-filter states match actual API results.');

  const candidateId = await page.locator('#matching-body tr').first().getAttribute('data-candidate-id');
  const expectedDetail = await json(`/api/matches/${candidateId}`);
  const firstButton = page.locator('#matching-body .details-button').first();
  await firstButton.click();
  const drawer = page.locator('#match-dialog');
  await expect(drawer).toBeVisible();
  await expect(page.locator('#match-content')).toContainText(expectedDetail.left_snapshot.source_material_code);
  await expect(page.locator('#match-content')).toContainText(expectedDetail.right_snapshot.description);
  await expect(page.locator('.pair-score-card').nth(0)).toContainText(expectedDetail.cosine_similarity.toFixed(2));
  await expect(page.locator('.pair-score-card').nth(1)).toContainText(expectedDetail.rapidfuzz_similarity.toFixed(2));
  await expect(page.locator('.pair-score-card').nth(2)).toContainText(expectedDetail.combined_score.toFixed(2));
  await expect(page.locator('#match-content')).toContainText(`Algorithm ${expectedDetail.run.algorithm_version}`);
  await expect(page.locator('#match-content')).toContainText('Matching technical attributes');
  await expect(page.locator('#match-content .source-evidence').first()).toBeVisible();
  await page.keyboard.press('Tab'); await expect(page.locator('#close-match')).toBeFocused();
  await page.keyboard.press('Escape'); await expect(drawer).toBeHidden(); await expect(firstButton).toBeFocused();
  checks.push('Accessible comparison drawer shows actual snapshots, score breakdown, algorithm, matching attributes and source evidence; keyboard close restores focus.');

  await page.locator('#matching-classification').selectOption('REVIEW_REQUIRED');
  await expect(page.locator('#matching-body tr')).toHaveCount(stats.classification_counts.REVIEW_REQUIRED);
  await page.locator('#matching-body .details-button').first().click();
  await expect(page.locator('#match-content')).toContainText('Missing or ambiguous specifications');
  await expect(page.locator('#match-content')).toContainText('Unknown — no reliable value');
  await expect(page.locator('#match-content')).toContainText(hostile);
  assert.equal(await page.locator('#match-content img').count(), 0);
  assert.equal(await page.evaluate(() => window.__day3Xss), undefined);
  await page.locator('#close-match').click();
  checks.push('Incomplete specifications remain unknown; hostile source markup is literal in tables/drawer and never executes.');

  await visit('conflicts');
  await page.locator('#conflicts-type').selectOption('schedule');
  await expect(page.locator('#conflicts-body tr')).toHaveCount(1);
  await expect(page.locator('#conflicts-body')).toContainText('SCH40');
  await expect(page.locator('#conflicts-body')).toContainText('SCH80');
  await expect(page.locator('#conflicts-body .source-evidence').first()).toBeVisible();
  await page.locator('#conflicts-category').selectOption('Pipes');
  await page.locator('#conflicts-source').selectOption('PIPE-A');
  await expect(page.locator('#conflicts-body tr')).toHaveCount(1);
  await page.locator('#conflicts-body .details-button').click();
  await expect(page.locator('#match-content .has-conflict')).toContainText('Schedule');
  await expect(page.locator('#match-content')).toContainText('prevent a duplicate recommendation');
  await page.screenshot({ path: `${output}/matching-conflict-detail-desktop.png` });
  await page.locator('#close-match').click();
  await page.locator('#conflicts-type').selectOption('material_grade');
  await expect(page.locator('#conflicts-empty')).toBeVisible();
  await page.locator('#conflicts-reset').click();
  await expect(page.locator('#conflicts-body tr')).toHaveCount(stats.classification_counts.SPECIFICATION_CONFLICT);
  checks.push('Conflict page filters actual attribute types/categories/sources and highlights conflicting values, units and source evidence; conflicts remain disqualifying.');

  await visit('matching');
  await page.locator('#matching-reset').click();
  await expect(page.locator('#matching-body tr')).toHaveCount(10);
  await page.route('**/api/matches?**', async (route) => route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'Injected list failure' }) }));
  await page.locator('#matching-sort').selectOption('newest');
  await expect(page.locator('#matching-list-error')).toContainText('Injected list failure');
  await expect(page.locator('#matching-body tr')).toHaveCount(0);
  await page.unroute('**/api/matches?**');
  await page.locator('#matching-reset').click();
  await expect(page.locator('#matching-body tr')).toHaveCount(10);
  await page.route('**/api/matches/*', async (route) => route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'Injected detail failure' }) }));
  await page.locator('#matching-body .details-button').first().click();
  await expect(page.locator('#match-error')).toContainText('Injected detail failure');
  await expect(page.locator('#match-loading')).toBeHidden();
  await page.locator('#close-match').click();
  await page.unroute('**/api/matches/*');
  checks.push('List/detail failure states are explicit, clear old rows, recover controls and reload actual data.');

  await page.locator('#matching-options').evaluate((n) => { n.open = true; });
  await page.locator('#matching-top-k').fill('0');
  await page.locator('#matching-options').evaluate((n) => { n.open = false; });
  const beforeInvalid = (await json('/api/matching/stats')).latest_run.id;
  await page.locator('#run-matching').click();
  await expect(page.locator('#matching-options')).toHaveAttribute('open', '');
  assert.equal(await page.locator('#matching-top-k').evaluate((input) => input.validity.rangeUnderflow), true);
  assert.equal((await json('/api/matching/stats')).latest_run.id, beforeInvalid);
  await page.locator('#matching-top-k').fill('10');
  await page.locator('#matching-cosine-weight').fill('0.7');
  const runsBefore = (await json('/api/matching/stats')).latest_run.id;
  await page.locator('#run-matching').click();
  await expect(page.locator('#matching-error')).toContainText('Weights must sum to 1');
  assert.equal((await json('/api/matching/stats')).latest_run.id, runsBefore);
  await page.locator('#matching-cosine-weight').fill('0.5');
  await page.locator('#matching-max-pairs').fill('1');
  await page.locator('#run-matching').click();
  await expect(page.locator('#matching-error')).toContainText('pair limit exceeded');
  await expect(page.locator('#matching-attempt')).toContainText('failed');
  await expect(page.locator('#run-matching')).toBeEnabled();
  await expect(page.locator('#matching-duplicates')).toHaveText(String(stats.classification_counts.POTENTIAL_DUPLICATE));
  await page.locator('#matching-max-pairs').fill('20000');
  checks.push('Heuristic controls reject invalid weight sums before submission; a genuine limited run fails safely and preserves clearly scoped earlier results.');

  const crossSourceCount = stats.candidate_count;
  await page.locator('#matching-within-source').check();
  await page.locator('#run-matching').click();
  await expect(page.locator('#matching-success')).toContainText('completed');
  await expect(page.locator('#run-matching')).toBeEnabled();
  stats = await json('/api/matching/stats');
  assert.equal(stats.run.configuration.include_within_source, true);
  assert.equal(stats.candidate_count, crossSourceCount + 1);
  await expect(page.locator('#matching-scope')).toContainText('Includes same-source pairs');
  checks.push('Explicit same-source configuration produces a new real run with its additional candidate and updated stored scope.');

  await page.route('**/api/matching/stats', async (route) => route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'Injected statistics failure' }) }));
  await page.locator('#matching-refresh').click();
  await expect(page.locator('#dashboard-matches')).toHaveText('Unavailable');
  await expect(page.locator('#matching-error')).toContainText('Injected statistics failure');
  await page.unroute('**/api/matching/stats');
  await page.locator('#matching-refresh').click();
  await expect(page.locator('#dashboard-matches')).toHaveText(String(stats.classification_counts.POTENTIAL_DUPLICATE));
  await expect(page.locator('#matching-error')).toBeHidden();
  checks.push('Unavailable matching statistics clear dashboard analysis metrics; a successful refresh restores actual counts and clears the connection error.');

  const form = new FormData(); form.append('file', new Blob(['source_cpse,source_material_code,description\nNEW,000013,MOTOR 7.5 KW\n']), 'new-synthetic.csv');
  assert.equal((await fetch(base + '/api/import', { method: 'POST', body: form })).status, 201);
  await page.locator('#matching-refresh').click();
  await expect(page.locator('#matching-stale')).toBeVisible();
  await expect(page.locator('#dashboard-matching-scope')).toContainText('STALE SNAPSHOT');
  await page.locator('#matching-body .details-button').first().click();
  await expect(page.locator('#match-content')).toContainText('Stale historical snapshot');
  await page.locator('#close-match').click();
  checks.push('Actual imports make run/dashboard results stale while immutable original descriptions and evidence remain inspectable.');

  await page.locator('#matching-options').evaluate((n) => { n.open = false; });
  await page.evaluate(() => { document.activeElement?.blur(); window.scrollTo(0, 0); });
  await page.screenshot({ path: `${output}/matching-desktop.png`, fullPage: true }); await noOverflow();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => page.locator('#sidebar').evaluate((n) => n.getBoundingClientRect().right)).toBeLessThanOrEqual(1);
  await noOverflow();
  await page.screenshot({ path: `${output}/matching-mobile.png` });
  await page.locator('#matching-body .details-button').first().click();
  await expect(page.locator('#match-content')).toContainText('Algorithm');
  assert.equal(await drawer.evaluate((n) => n.scrollWidth <= n.clientWidth + 1), true);
  await page.screenshot({ path: `${output}/matching-detail-mobile.png` });
  await page.locator('#close-match').click();
  await visit('conflicts'); await noOverflow();
  await page.screenshot({ path: `${output}/conflicts-mobile.png`, fullPage: true });
  await visit('approvals');
  await expect(page.locator('#page-approvals')).toBeVisible();
  await expect(page.locator('#page-planned')).toBeHidden();
  await expect(page.locator('#approvals-scope')).toContainText('Run #');
  await noOverflow();
  checks.push('Desktop and 390px mobile matching, conflicts, detail drawer and functional Day 4 approval page fit the viewport.');
  assert.deepEqual(errors, []); checks.push('No uncaught JavaScript errors across the matching workflow.');
  console.log(checks.map((check, i) => `${i+1}. PASS ${check}`).join('\n'));
  await fs.writeFile(`${output}/matching-browser-results.json`, JSON.stringify({ passed: checks.length, checks, browserErrors: errors, actualRun: stats }, null, 2));
} finally { await browser.close(); }
