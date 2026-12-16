import asyncio, json, os, urllib.request
from playwright.async_api import async_playwright
os.makedirs('check/out', exist_ok=True)
def api(path, token=None, method='GET', body=None):
    req = urllib.request.Request('http://localhost:8000' + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json', **({'Authorization': f'Bearer {token}'} if token else {})})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())
pw = os.environ.get('DEMO_PASSWORD', 'Decisionai2026!')
admin = api('/api/auth/login', body={'email': 'admin@decisionai.app', 'password': pw}, method='POST')['token']
res = api('/api/admin/market/sync', admin, 'POST')
json.dump(res, open('check/out/market.json', 'w'), indent=1)
print('SYNC', res['results'])
for i in res['indicators']:
    print('IND', i['key'], i['value'], i['as_of'], i['source'], i['note'], i['change_pct'])
print('RUN4'); print('AUTO', res.get('auto_check'), res.get('every_minutes'))
owner = api('/api/auth/login', body={'email': 'owner@decisionai.app', 'password': pw}, method='POST')['token']
mk = api('/api/market', owner)
for i in mk['indicators']:
    print('CHG', i['key'], i['change_pct'], i['change_pts'], i['change_since'])
imp = {}
for t in ('Home and kitchen', 'Mobiles and accessories', 'Gold and jewellery', 'Pharmacy', 'Grocery', 'Building materials'):
    api('/api/settings/store', owner, 'PUT', {'business_type': t})
    imp[t] = api('/api/market/impact', owner)
    print('IMPACT', t, json.dumps([x['en'] for x in imp[t]['items']]))
json.dump(imp, open('check/out/impact.json', 'w'), indent=1, ensure_ascii=False)
api('/api/settings/store', owner, 'PUT', {'business_type': 'Mobiles and accessories'})
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for lang in ('en', 'ar'):
            ctx = await b.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1)
            page = await ctx.new_page()
            await page.goto('http://localhost:5173/#/login'); await page.wait_for_load_state('networkidle')
            await page.fill('#email', 'owner@decisionai.app'); await page.fill('#password', pw)
            await page.click('button[type=submit]'); await page.wait_for_timeout(4000)
            skip = page.get_by_role('button', name='Skip', exact=True)
            if await skip.count(): await skip.click(); await page.wait_for_timeout(800)
            if lang == 'ar':
                await page.goto('http://localhost:5173/#/settings'); await page.wait_for_timeout(1500)
                await page.get_by_role('button', name='العربية', exact=True).click(); await page.wait_for_timeout(1500)
            await page.goto('http://localhost:5173/#/overview'); await page.wait_for_load_state('networkidle'); await page.wait_for_timeout(2500)
            card = page.locator('.market-grid').first
            await card.scroll_into_view_if_needed(); await page.wait_for_timeout(600)
            box = await page.locator('section.card', has=card).first.bounding_box()
            await page.screenshot(path=f'check/out/overview_{lang}.png', clip={'x': 0, 'y': max(0, box['y'] - 20), 'width': 1440, 'height': min(900, box['height'] + 40)} if box else None)
            imp = page.locator('section.card', has=page.locator('.impact-list')).first
            if not await imp.count():
                imp = page.locator('section.card', has_text='What this means' if lang == 'en' else 'ده معناه').first
            if await imp.count():
                await imp.scroll_into_view_if_needed(); await page.wait_for_timeout(500)
                await imp.screenshot(path=f'check/out/impact_{lang}.png')
            await ctx.close()
        ctx = await b.new_context(viewport={'width': 1440, 'height': 900})
        page = await ctx.new_page()
        await page.goto('http://localhost:5173/#/login'); await page.wait_for_load_state('networkidle')
        await page.fill('#email', 'admin@decisionai.app'); await page.fill('#password', pw)
        await page.click('button[type=submit]'); await page.wait_for_timeout(4000)
        skip = page.get_by_role('button', name='Skip', exact=True)
        if await skip.count(): await skip.click(); await page.wait_for_timeout(800)
        await page.goto('http://localhost:5173/#/admin'); await page.wait_for_load_state('networkidle'); await page.wait_for_timeout(2500)
        sec = page.locator('section.card', has_text='Market data').first
        await sec.scroll_into_view_if_needed(); await page.wait_for_timeout(500)
        await sec.screenshot(path='check/out/admin.png')
        await b.close()
asyncio.run(main())
# rerun
