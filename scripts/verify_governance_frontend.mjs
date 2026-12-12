// Real Day 4 HTTP/SQLite/browser workflow. Only explicit failures are injected.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {chromium, expect} from 'playwright/test';
const base=process.argv[2], output=process.env.MATRIQ_TEST_OUTPUT;
if(!base || base==='http://127.0.0.1:8000' || !output)throw Error('Use the isolated --governance runner.');
const credentials=process.env.MATRIQ_TEST_USER && process.env.MATRIQ_TEST_PASSWORD ? {
  username:process.env.MATRIQ_TEST_USER,password:process.env.MATRIQ_TEST_PASSWORD,origin:base,
} : undefined;
// Test credentials exist only in the disposable runner's environment. Never add
// them to URLs, source fixtures, exported data or verification reports.
const fetch=(url,options={})=>{
  const headers=new Headers(options.headers);
  if(credentials && new URL(url).origin===new URL(base).origin)
    headers.set('Authorization','Basic '+Buffer.from(credentials.username+':'+credentials.password).toString('base64'));
  return globalThis.fetch(url,{...options,headers});
};
await fs.mkdir(output,{recursive:true});
// Use bundled Chromium on Linux; retain the installed Chrome default on Windows.
const browserChannel = process.env.MATRIQ_BROWSER_CHANNEL || (process.platform === 'win32' ? 'chrome' : undefined);
const browser = await chromium.launch({ channel: browserChannel, headless: true });
const page=await browser.newPage({viewport:{width:1440,height:1050},httpCredentials:credentials}), checks=[], errors=[];
page.on('pageerror',error=>errors.push(error.message));
const get=async path=>{const r=await fetch(base+path);assert.equal(r.status,200);return r.json();};
const post=async(path,body)=>{const r=await fetch(base+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});assert.equal(r.status,200);return r.json();};
const visit=async key=>{if(await page.locator('#menu-toggle').isVisible() && await page.locator('#menu-toggle').getAttribute('aria-expanded')==='false')await page.locator('#menu-toggle').click();await page.locator(`nav [data-page="${key}"]`).click();};
const pair=async(a,b)=>(await get('/api/matches?limit=1000')).items.find(row=>row.left_material_id===a && row.right_material_id===b);
const open=async(a,b)=>{const row=await pair(a,b);await visit('approvals');await page.locator('#approvals-search').fill('');await page.locator('#approvals-status').selectOption('');await page.locator('#approvals-size').selectOption('50');await page.locator(`#approvals-body tr[data-candidate-id="${row.id}"] button`).click();await expect(page.locator('#reviewer')).toBeVisible();return row;};
const reviewer='<img src=x onerror=window.__day4Xss=1>';
const fillReview=async reason=>{await page.locator('#reviewer').fill(reviewer);await page.locator('#review-reason').fill(reason);};
const close=async()=>page.locator('#governance-close').click();
const noOverflow=async()=>assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
try {
  await page.goto(base,{waitUntil:'domcontentloaded'});
  await expect(page.locator('#connection-text')).toHaveText('Backend connected');
  await visit('approvals');await expect(page.locator('#approvals-empty')).toBeVisible();await expect(page.locator('#approval-pending')).toHaveText('0');
  await visit('unified');await expect(page.locator('#unified-empty')).toContainText('first approved');
  await visit('audit');await expect(page.locator('#audit-empty')).toBeVisible();
  await visit('analytics');await expect(page.locator('#analytics-coverage')).toHaveText('Not available');
  checks.push('All Day 4 empty pages use actual zero counts and unavailable empty coverage.');
  const bolt='HEX BOLT M12 X 1.75 X 50 MM SS304', missing=bolt.replace(' X 1.75','');
  const rows=[['CPSE-A','000001',bolt],['CPSE-B','000002',bolt],[reviewer,'000003',bolt],['CPSE-D','000004',bolt.replace('304','316')],['CPSE-E','000005',missing],['CPSE-F','000006',missing]];
  const csv='source_cpse,source_material_code,description,category,uom\n'+rows.map(row=>[...row,'Bolts','EA'].map(v=>`"${v.replaceAll('"','""')}"`).join(',')).join('\n');
  const form=new FormData();form.append('file',new Blob([csv],{type:'text/csv'}),'synthetic-day4.csv');const imported=await fetch(base+'/api/import',{method:'POST',body:form});assert.equal(imported.status,201);
  await post('/api/normalize',{});await post('/api/matching/run',{});
  await visit('dashboard');await page.locator('#refresh-button').click();
  await expect(page.locator('#dashboard-approvals')).toHaveText('15');
  await visit('approvals');await expect(page.locator('#approvals-body tr')).toHaveCount(15);
  await page.locator('#approvals-size').selectOption('10');await expect(page.locator('#approvals-body tr')).toHaveCount(10);await page.locator('#approvals-next').click();await expect(page.locator('#approvals-info')).toContainText('Page 2 of 2');
  await page.locator('#approvals-search').fill('000001');await expect(page.locator('#approvals-body tr')).toHaveCount(5);
  await page.locator('#approvals-sort').selectOption('score_asc');await expect.poll(async()=>{const values=await page.locator('#approvals-body tr td:nth-child(3)').allTextContents();return values.map(parseFloat).every((v,i,a)=>!i||v>=a[i-1]);}).toBe(true);
  await page.locator('#approvals-search').fill('');const duplicates=(await get('/api/approvals?classification=POTENTIAL_DUPLICATE')).total;assert.ok(duplicates>0);
  await page.locator('#approvals-classification').selectOption('POTENTIAL_DUPLICATE');await expect(page.locator('#approvals-body tr')).toHaveCount(Math.min(duplicates,10));await expect(page.locator('#approvals-body')).not.toContainText('Specification conflict');await page.locator('#approvals-classification').selectOption('');
  checks.push('Approval search, match-type filter, server-side sorting and pagination cover real candidate pairs.');
  await open(1,4);await expect(page.locator('#review-approve')).toBeDisabled();await expect(page.locator('#approval-blocked')).toContainText('known technical');await expect(page.locator('#governance-detail')).toContainText('SS316');
  await fillReview('Synthetic known grade conflict');await page.locator('#review-reject').click();await expect(page.locator('#review-feedback')).toContainText('rejected');await close();
  await page.locator('#approvals-status').selectOption('rejected');await expect(page.locator('#approvals-body tr')).toHaveCount(1);
  checks.push('Known conflicts display source evidence, disable approval, and permit a real stored rejection.');
  await open(5,6);await expect(page.locator('#review-approve')).toBeDisabled();await expect(page.locator('#approval-blocked')).toContainText('missing or ambiguous');await fillReview('Await independently verified pitch');await page.locator('#review-defer').click();await expect(page.locator('#review-feedback')).toContainText('deferred');await close();
  await open(1,2);await page.locator('#review-approve').click();await expect(page.locator('#review-confirmation')).toBeHidden();await fillReview('Synthetic complete supported specifications');
  await page.locator('#review-approve').click();await expect(page.locator('#review-confirmation')).toBeVisible();assert.equal((await get('/api/unified-materials')).total,0);
  let writes=0,release;
  await page.route('**/api/approvals/*/decision',async route=>{writes++;await new Promise(resolve=>release=resolve);await route.continue();});
  await page.locator('#review-confirm').click();await expect.poll(()=>writes).toBe(1);await expect(page.locator('#review-approve')).toBeDisabled();await expect(page.locator('#governance-close')).toBeDisabled();release();
  await expect(page.locator('#review-feedback')).toContainText('approved');await page.unroute('**/api/approvals/*/decision');assert.equal(writes,1);await close();
  await expect(page.locator('#dashboard-unified')).toHaveText('1');await expect(page.locator('#dashboard-coverage')).toHaveText('33.3%');
  await open(2,3);await fillReview('Verify third source against all existing members');await page.locator('#review-approve').click();await page.locator('#review-confirm').click();await expect(page.locator('#review-feedback')).toContainText('approved');await close();
  checks.push('Mandatory attribution/reason and explicit confirmation precede approval; loading prevents repeated writes, metrics refresh and compatible additions reuse the group.');
  await open(5,6);await fillReview('Synthetic externally verified pitch');await page.locator('details').filter({has:page.locator('#review-evidence')}).locator('summary').click();
  await page.locator('#review-evidence').fill('{bad');await page.locator('#review-approve').click();await expect(page.locator('#review-feedback')).toContainText('valid JSON array');
  const evidence=[5,6].map(id=>({material_id:id,verified_by:'Independent synthetic inspector',verified_at:'2026-01-01T00:00:00Z',reference:'SYNTHETIC-CERT-ONLY',source_quote:'Verified pitch 1.75 mm',verification_reason:'Independently authored synthetic fixture',attributes:{thread_pitch:{value:'1.75',unit:'mm',source_quote:'Verified pitch 1.75 mm'}}}));
  await page.locator('#review-evidence').fill(JSON.stringify(evidence));
  await page.route('**/api/approvals/*/decision',route=>route.fulfill({status:409,contentType:'application/json',body:JSON.stringify({detail:{message:'Synthetic backend compatibility rejection'}})}));
  await page.locator('#review-approve').click();await page.locator('#review-confirm').click();await expect(page.locator('#review-feedback')).toContainText('Synthetic backend compatibility rejection');await expect(page.locator('#review-approve')).toBeEnabled();await page.unroute('**/api/approvals/*/decision');
  await page.locator('#review-approve').click();await page.locator('#review-confirm').click();await expect(page.locator('#review-feedback')).toContainText('approved');await close();
  checks.push('Missing specifications can be deferred; actual verified-evidence API bundles resolve them without changing originals; malformed evidence is rejected.');
  await visit('unified');await expect(page.locator('#unified-body tr')).toHaveCount(2);await page.locator('#unified-search').fill('000003');await expect(page.locator('#unified-body tr')).toHaveCount(1);await expect(page.locator('#unified-body')).toContainText('MAT-FST-000001');
  await page.locator('#unified-category').selectOption('Bolts');await page.locator('#unified-source').selectOption('CPSE-B');await expect(page.locator('#unified-body tr')).toHaveCount(1);await page.locator('#unified-body button').click();await expect(page.locator('#governance-detail')).toContainText('000003');await expect(page.locator('#governance-detail')).toContainText('Mapping decision');
  assert.equal(await page.locator('#governance-detail img').count(),0);assert.equal(await page.evaluate(()=>window.__day4Xss),undefined);
  await page.getByRole('link',{name:'View all associated approval events'}).click();await expect(page.locator('#audit-body tr')).toHaveCount(2);await expect(page.locator('#audit-body')).toContainText('MAT-FST-000001');await expect(page.locator('#audit-body')).toContainText(reviewer);
  checks.push('Unified registry searches source codes, filters category/CPSE, lists every mapping with provenance and links associated immutable audit events; hostile text stays literal.');
  await visit('analytics');const analytics=await get('/api/analytics');await expect(page.locator('#analytics-mapped')).toHaveText(String(analytics.mapped_source_records));await expect(page.locator('#analytics-groups')).toHaveText(String(analytics.unified_material_groups));await expect(page.locator('#analytics-charts article')).toHaveCount(5);await expect(page.locator('#analytics-charts')).toContainText('Candidate pairs');await noOverflow();
  checks.push('Five accessible chart summaries and coverage use database records, clearly separating record/pair/attribute counts.');
  await visit('exports');
  for(const dataset of ['materials','normalized','matches','conflicts','unified','mappings','audit'])for(const format of ['csv','xlsx']) {
    const waiting=page.waitForEvent('download');await page.locator(`#export-${dataset}-${format}`).click();const download=await waiting;assert.match(download.suggestedFilename(),new RegExp(`matriq-${dataset}-.*\\.${format}$`));const content=await fs.readFile(await download.path());assert.ok(content.length>20);if(format==='xlsx')assert.equal(content.subarray(0,2).toString(),'PK');else assert.ok(content.toString('utf8').includes('exported_at'));
    await expect(page.locator('#exports-feedback')).toContainText('Downloaded');
  }
  await page.route('**/api/export?*',route=>route.fulfill({status:413,contentType:'application/json',body:JSON.stringify({detail:{message:'Synthetic export limit fault'}})}));await page.locator('#export-materials-csv').click();await expect(page.locator('#exports-error')).toContainText('Synthetic export limit fault');await expect(page.locator('#export-materials-csv')).toBeEnabled();await page.unroute('**/api/export?*');
  await page.locator('#exports-current-run').check();
  await page.route('**/api/analytics',route=>route.abort());await page.locator('#exports-refresh').click();
  await expect(page.locator('#exports-scope')).toContainText('Matching run is unavailable');
  let unexpectedExport=0;const countExport=request=>{if(request.url().includes('/api/export?'))unexpectedExport++;};page.on('request',countExport);
  await page.locator('#export-matches-csv').click();await expect(page.locator('#exports-error')).toContainText('No file was requested');assert.equal(unexpectedExport,0);page.off('request',countExport);
  await page.unroute('**/api/analytics');await page.locator('#exports-refresh').click();await expect(page.locator('#exports-current-run')).toBeEnabled();
  await expect(page.locator('#exports-error')).toBeHidden();
  await expect(page.locator('#exports-current-run')).toBeChecked();await page.locator('#exports-current-run').uncheck();
  checks.push('All fourteen CSV/XLSX buttons deliver actual nonempty server files with valid filenames; export failures remain visible and retryable.');
  await page.route('**/api/approvals?*',route=>route.abort());await visit('approvals');await expect(page.locator('#approvals-error')).toContainText('Cannot reach');await expect(page.locator('#approvals-body tr')).toHaveCount(0);await page.unroute('**/api/approvals?*');await page.locator('#approvals-refresh').click();await expect(page.locator('#approvals-error')).toBeHidden();
  // A new import invalidates matching; the browser must display the real stale flag.
  const extra=new FormData();extra.append('file',new Blob(['source_cpse,source_material_code,description\nG,000007,NUT M12 SS304']),'synthetic-extra.csv');assert.equal((await fetch(base+'/api/import',{method:'POST',body:extra})).status,201);
  await open(1,3);await expect(page.locator('#review-approve')).toBeDisabled();await expect(page.locator('#approval-blocked')).toContainText('stale');await close();
  checks.push('Read failures clear obsolete rows and recover; actual changed-source snapshots block approval.');
  await page.evaluate(()=>{document.activeElement.blur();window.scrollTo(0,0);});await page.screenshot({path:`${output}/governance-desktop.png`});
  await visit('analytics');await page.screenshot({path:`${output}/analytics-desktop.png`,fullPage:true});await page.setViewportSize({width:390,height:844});
  for(const key of ['approvals','unified','analytics','audit','exports']){await visit(key);await noOverflow();}
  await open(1,4);await noOverflow();await page.screenshot({path:`${output}/review-mobile.png`});await page.locator('#governance-close').focus();await page.keyboard.press('Escape');await expect(page.locator('#governance-dialog')).not.toBeVisible();
  await expect(page.locator('#approvals-body tr').first().locator('td').first()).toBeVisible();await page.evaluate(()=>{document.activeElement.blur();window.scrollTo(0,0);});
  await page.screenshot({path:`${output}/governance-mobile.png`});checks.push('Desktop and 390px mobile pages/drawers fit the viewport; mobile tables stack as cards; native dialog Escape and keyboard focus work.');
  assert.deepEqual(errors,[]);checks.push('No uncaught JavaScript errors.');
  console.log(checks.map((check,i)=>`${i+1}. PASS ${check}`).join('\n'));
  await fs.writeFile(`${output}/governance-browser-results.json`,JSON.stringify({passed:checks.length,checks,browserErrors:errors},null,2));
} finally {await browser.close();}
