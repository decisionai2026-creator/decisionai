// Takes screenshots of every screen from the demo build (npm run build:demo, then serve dist-demo on :4173).
//   node scripts/screenshots.cjs http://localhost:4173 ../docs/screenshots
const { chromium } = require('playwright');
const [base = 'http://localhost:4173', out = '../docs/screenshots'] = process.argv.slice(2);
const fs = require('fs');
fs.mkdirSync(out, { recursive: true });
const wait = (p, ms = 1200) => p.waitForTimeout(ms);

async function session(browser, { theme = 'light', lang = 'en', viewport = { width: 1440, height: 900 } } = {}) {
  const ctx = await browser.newContext({ viewport, deviceScaleFactor: 1.5 });
  await ctx.addInitScript(([t, l]) => {
    localStorage.setItem('decisionai.theme', t); localStorage.setItem('decisionai.lang', l);
    localStorage.setItem('decisionai.guide_off', '1');   // the first-login guide would cover the screens
  }, [theme, lang]);
  const p = await ctx.newPage();
  await p.goto(`${base}/#/login`); await wait(p);
  return p;
}
async function login(p) { await p.click('button[type=submit]'); await wait(p); }
async function shot(p, route, name, full = false) {
  await p.goto(`${base}/#${route}`); await wait(p, 1500);
  await p.screenshot({ path: `${out}/${name}.png`, fullPage: full });
  console.log('saved', name);
}

(async () => {
  const browser = await chromium.launch();
  for (const theme of ['light', 'dark']) {
    const p = await session(browser, { theme });
    await p.screenshot({ path: `${out}/login_${theme}.png` });
    await p.goto(`${base}/#/welcome`); await wait(p, 3600);
    await p.screenshot({ path: `${out}/welcome_${theme}.png` }); console.log('saved welcome', theme);
    if (theme === 'light') { await p.screenshot({ path: `${out}/welcome_full.png`, fullPage: true }); }
    await p.goto(`${base}/#/login`); await wait(p);
    await shot(p, '/signup', `signup_${theme}`);
    await shot(p, '/forgot-password', `forgot_${theme}`);
    await p.fill('#email', 'owner@decisionai.app'); await p.click('button[type=submit]'); await wait(p, 800);
    await p.screenshot({ path: `${out}/forgot_sent_${theme}.png` });
    await shot(p, '/reset-password?token=demo-token-from-the-email-link', `reset_${theme}`);
    await p.goto(`${base}/#/login`); await wait(p); await login(p);
    for (const r of ['overview', 'sales', 'reports', 'whatif', 'leaks', 'credit', 'forecasts', 'customers', 'upload', 'settings', 'admin', 'notifications', 'profile', 'billing'])
      await shot(p, `/${r}`, `${r}_${theme}`);
    await shot(p, '/inventory?action=urgent', `inventory_${theme}`);
    await shot(p, '/inventory?action=discount', `inventory_discount_${theme}`);
    await p.goto(`${base}/#/assistant`); await wait(p);
    await p.click('.chat .card'); await wait(p, 1500);
    await p.screenshot({ path: `${out}/assistant_${theme}.png` }); console.log('saved assistant');
    if (theme === 'light') {
      await p.goto(`${base}/#/inventory?action=urgent`); await wait(p, 1500);
      const plan = p.locator('section.card').last();
      await plan.screenshot({ path: `${out}/purchase_plan.png` }); console.log('saved plan');
      await p.goto(`${base}/#/forecasts`); await wait(p, 1500);
      await p.selectOption('select', { index: 1 }); await wait(p, 1500);
      await p.screenshot({ path: `${out}/forecasts_category.png` }); console.log('saved category');
    }
    await p.context().close();
  }
  const ar = await session(browser, { lang: 'ar' });
  await login(ar);
  for (const r of ['overview', 'reports', 'whatif', 'leaks', 'credit', 'customers', 'inventory', 'notifications', 'billing']) await shot(ar, `/${r}`, `${r}_ar`);
  await ar.goto(`${base}/#/assistant`); await wait(ar);
  await ar.click('.chat .card'); await wait(ar, 1500);
  await ar.screenshot({ path: `${out}/assistant_ar.png` });
  await ar.context().close();
  // Extra screens for the chapters: online payment, the voice guide, the weekly and annual reports
  const x = await session(browser);
  await x.context().route('**/demo/billing.json', async (route) => {
    const res = await route.fetch(); const b = await res.json();
    b.online_payment = { enabled: true, test_mode: true };
    b.invoices.unshift({ id: 2, number: 'DA-2026-00031', plan: 'Business', billing_cycle: 'monthly', months: 1, amount_egp: 1999,
      status: 'awaiting_payment', payment_method: '', payment_reference: '', period_start: null, period_end: null,
      created_at: '2026-12-07T10:00:00', paid_at: null });
    await route.fulfill({ response: res, json: b });
  });
  await login(x);
  await shot(x, '/billing', 'billing_online', true);
  await shot(x, '/reports', 'reports_month_full', true);
  await x.goto(`${base}/#/reports`); await wait(x, 1500);
  await x.click('.tabs .tab >> nth=0'); await wait(x, 1500);
  await x.screenshot({ path: `${out}/reports_week.png` }); console.log('saved reports_week');
  await x.click('.tabs .tab >> nth=2'); await wait(x, 1500);
  await x.screenshot({ path: `${out}/reports_year.png` }); console.log('saved reports_year');
  await x.goto(`${base}/#/credit`); await wait(x, 1500);
  await x.click('.credit-side .tab >> nth=1'); await wait(x, 1500);
  await x.screenshot({ path: `${out}/credit_payable.png` }); console.log('saved credit_payable');
  await shot(x, '/inventory?tab=plan', 'inventory_plan');
  await x.goto(`${base}/#/overview`); await wait(x, 1500);
  await x.click('.store-panel .guide-btn'); await wait(x, 800);
  await x.screenshot({ path: `${out}/guide_start.png` }); console.log('saved guide_start');
  await x.click('.guide-actions .btn-primary'); await wait(x, 1200);
  await x.click('.guide-actions .btn-primary >> nth=-1'); await wait(x, 1500);
  await x.screenshot({ path: `${out}/guide_step.png` }); console.log('saved guide_step');
  for (let k = 0; k < 2; k++) { await x.click('.guide-actions .btn-primary >> nth=-1'); await wait(x, 1200); }
  await wait(x, 1200);
  await x.screenshot({ path: `${out}/guide_health.png` }); console.log('saved guide_health');
  for (let k = 0; k < 2; k++) { await x.click('.guide-actions .btn-primary >> nth=-1'); await wait(x, 1200); }
  await x.screenshot({ path: `${out}/guide_reports.png` }); console.log('saved guide_reports');
  await x.context().close();
  const xa = await session(browser, { lang: 'ar' });
  await login(xa);
  await xa.click('.store-panel .guide-btn'); await wait(xa, 800);
  await xa.click('.guide-actions .btn-primary'); await wait(xa, 1200);
  await xa.click('.guide-actions .btn-primary >> nth=-1'); await wait(xa, 1500);
  await xa.screenshot({ path: `${out}/guide_step_ar.png` }); console.log('saved guide_step_ar');
  await xa.context().close();
  const wa = await session(browser, { lang: 'ar' });
  await wa.goto(`${base}/#/welcome`); await wait(wa, 3600);
  await wa.screenshot({ path: `${out}/welcome_ar.png` }); console.log('saved welcome_ar');
  await wa.context().close();
  const wm = await session(browser, { viewport: { width: 390, height: 844 } });
  await wm.goto(`${base}/#/welcome`); await wait(wm, 3600);
  await wm.screenshot({ path: `${out}/mobile_welcome.png` }); console.log('saved mobile_welcome');
  await wm.context().close();
  const m = await session(browser, { viewport: { width: 390, height: 844 } });
  await login(m);
  await shot(m, '/overview', 'mobile_overview', true);
  await shot(m, '/reports', 'mobile_reports');
  await browser.close();
})();
