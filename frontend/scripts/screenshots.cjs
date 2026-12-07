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
    await shot(p, '/signup', `signup_${theme}`);
    await shot(p, '/forgot-password', `forgot_${theme}`);
    await p.fill('#email', 'owner@decisionai.app'); await p.click('button[type=submit]'); await wait(p, 800);
    await p.screenshot({ path: `${out}/forgot_sent_${theme}.png` });
    await shot(p, '/reset-password?token=demo-token-from-the-email-link', `reset_${theme}`);
    await p.goto(`${base}/#/login`); await wait(p); await login(p);
    for (const r of ['overview', 'sales', 'reports', 'forecasts', 'customers', 'upload', 'settings', 'admin', 'notifications', 'profile', 'billing'])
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
  for (const r of ['overview', 'reports', 'customers', 'inventory', 'notifications', 'billing']) await shot(ar, `/${r}`, `${r}_ar`);
  await ar.goto(`${base}/#/assistant`); await wait(ar);
  await ar.click('.chat .card'); await wait(ar, 1500);
  await ar.screenshot({ path: `${out}/assistant_ar.png` });
  await ar.context().close();
  const m = await session(browser, { viewport: { width: 390, height: 844 } });
  await login(m);
  await shot(m, '/overview', 'mobile_overview', true);
  await browser.close();
})();
