"""Still screenshots of the new features for the chapters and the slides (1600x900 at 2x)."""
import asyncio, json, os, urllib.request
from playwright.async_api import async_playwright
OUT = 'demo_rec/shots'; os.makedirs(OUT, exist_ok=True)
BASE = 'http://localhost:5173/#'
PW = os.environ.get('DEMO_PASSWORD', 'Decisionai2026!')

def api(path, token=None, method='GET', body=None):
    req = urllib.request.Request('http://localhost:8000' + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json', **({'Authorization': f'Bearer {token}'} if token else {})})
    return json.loads(urllib.request.urlopen(req, timeout=120).read())

async def login(b, email, lang='en'):
    ctx = await b.new_context(viewport={'width': 1600, 'height': 900}, device_scale_factor=2)
    page = await ctx.new_page()
    await page.goto(BASE + '/login'); await page.wait_for_load_state('networkidle')
    await page.fill('#email', email); await page.fill('#password', PW)
    await page.click('button[type=submit]'); await page.wait_for_timeout(4000)
    skip = page.get_by_role('button', name='Skip', exact=True)
    if await skip.count(): await skip.click(); await page.wait_for_timeout(800)
    await page.goto(BASE + '/settings'); await page.wait_for_timeout(1500)       # the language is saved per user: set it
    await page.get_by_role('button', name='العربية' if lang == 'ar' else 'English', exact=True).click(); await page.wait_for_timeout(1500)
    return ctx, page

def card(page, text):
    return page.get_by_text(text, exact=True).first.locator('xpath=ancestor-or-self::*[contains(concat(" ",normalize-space(@class)," ")," card ")][1]')

async def snap(loc, name):
    await loc.scroll_into_view_if_needed(); await loc.page.wait_for_timeout(700)
    await loc.screenshot(path=f'{OUT}/{name}.png'); print('shot', name)

async def main():
    admin = api('/api/auth/login', body={'email': 'admin@decisionai.app', 'password': PW}, method='POST')['token']
    print('SYNC', api('/api/admin/market/sync', admin, 'POST')['results'])
    async with async_playwright() as p:
        b = await p.chromium.launch()
        # sign-up: business field and specialisation
        ctx = await b.new_context(viewport={'width': 1600, 'height': 900}, device_scale_factor=2)
        page = await ctx.new_page()
        await page.goto(BASE + '/signup'); await page.wait_for_load_state('networkidle'); await page.wait_for_timeout(1200)
        await page.select_option('#bfield', 'Electronics'); await page.wait_for_timeout(500)
        await page.screenshot(path=f'{OUT}/signup.png'); print('shot signup')
        await ctx.close()
        for lang in ('en', 'ar'):
            ctx, page = await login(b, 'owner@decisionai.app', lang)
            await page.goto(BASE + '/overview'); await page.wait_for_load_state('networkidle'); await page.wait_for_timeout(2500)
            await snap(card(page, 'Market today' if lang == 'en' else 'السوق اليوم'), f'market_{lang}')
            imp = page.locator('section.card', has=page.locator('.impact-list')).first
            await snap(imp, f'impact_{lang}')
            await page.goto(BASE + '/forecasts'); await page.wait_for_load_state('networkidle'); await page.wait_for_timeout(2500)
            await page.screenshot(path=f'{OUT}/forecasts_{lang}.png'); print('shot forecasts', lang)
            await ctx.close()
        ctx, page = await login(b, 'admin@decisionai.app')
        await page.goto(BASE + '/admin'); await page.wait_for_load_state('networkidle'); await page.wait_for_timeout(2500)
        await page.screenshot(path=f'{OUT}/admin_models.png'); print('shot admin top')
        await snap(card(page, 'Market data'), 'admin_market')
        await ctx.close()
        await b.close()
    owner = api('/api/auth/login', body={'email': 'owner@decisionai.app', 'password': PW}, method='POST')['token']
    json.dump({'impact': api('/api/market/impact', owner), 'admin': api('/api/admin/overview', admin)}, open(f'{OUT}/data.json', 'w'), indent=1, default=str)

asyncio.run(main())
