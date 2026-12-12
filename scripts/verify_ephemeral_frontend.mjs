// This checker is launched only by the disposable authenticated browser runner.
import assert from 'node:assert/strict';
import {chromium, expect} from 'playwright/test';
const base=process.argv[2];
if(!base || base==='http://127.0.0.1:8000' || !process.env.MATRIQ_TEST_PASSWORD)
  throw Error('Use the isolated --ephemeral runner.');
const browser=await chromium.launch({channel:process.env.MATRIQ_BROWSER_CHANNEL || (process.platform==='win32'?'chrome':undefined),headless:true});
try {
  const page=await browser.newPage({viewport:{width:1440,height:1000},httpCredentials:{
    username:process.env.MATRIQ_TEST_USER,password:process.env.MATRIQ_TEST_PASSWORD}});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto(base);
  await expect(page.locator('#total-materials')).toHaveText('100');
  await expect(page.locator('#storage-warning')).toBeVisible();
  await expect(page.locator('#storage-warning')).toContainText('may reset');
  await page.locator('[data-page="registry"]').click();
  await expect(page.locator('#storage-warning')).toBeVisible();
  await page.reload();
  await expect(page.locator('#total-materials')).toHaveText('100');
  await expect(page.locator('#storage-warning')).toBeVisible();
  await page.setViewportSize({width:390,height:844});
  await expect(page.locator('#storage-warning')).toBeVisible();
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
  assert.deepEqual(errors,[]);
  console.log('PASS authenticated seeded dashboard, persistent reset notice, page navigation/reload, 390px mobile layout and no browser errors.');
} finally {await browser.close();}
