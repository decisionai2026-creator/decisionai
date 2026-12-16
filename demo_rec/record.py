"""Records a smooth walkthrough of the app for the presentation video.
Frames come from Chrome's screencast (every repaint, with its time), the cursor moves with easing and pages scroll
smoothly. log.json lists chapter starts and 'focus' boxes (parts of the screen the video zooms into)."""
import asyncio, base64, json, math, os, time
from playwright.async_api import async_playwright

BASE = 'http://localhost:5173/#'
FILE = os.path.abspath('data/messy_test_files/pos_sales_report_sep-nov-2025.xlsx')
os.makedirs('demo_rec/frames', exist_ok=True)
T0 = time.time(); frames = []; events = []
CURSOR = open('demo_rec/cursor.js').read()

def mark(name, **kw):
    e = {'name': name, 't': round(time.time() - T0, 3), **kw}; events.append(e); print('MARK', e, flush=True)

class Rec:
    def __init__(s, page): s.page = page; s.x, s.y = 760, 430
    async def wait(s, sec): await s.page.wait_for_timeout(int(sec * 1000))
    async def move(s, x, y, dur=None):
        d = math.hypot(x - s.x, y - s.y); dur = dur or min(1.1, 0.35 + d / 1400)
        n = max(2, int(dur * 60)); x0, y0 = s.x, s.y
        for i in range(1, n + 1):
            k = i / n; k = k * k * (3 - 2 * k)
            await s.page.mouse.move(x0 + (x - x0) * k, y0 + (y - y0) * k); await s.page.wait_for_timeout(16)
        s.x, s.y = x, y
    async def click(s, loc, pause=0.35):
        loc = s.page.locator(loc).first if isinstance(loc, str) else loc
        bb = await loc.bounding_box()
        if bb is None or bb['y'] < 0 or bb['y'] + bb['height'] > 864:
            await s.scroll_to(loc, top=300); bb = await loc.bounding_box()
        await s.move(bb['x'] + bb['width'] / 2, bb['y'] + bb['height'] / 2); await s.wait(pause)
        await s.page.mouse.down(); await s.page.wait_for_timeout(70); await s.page.mouse.up()
    async def scroll_y(s, y, dur=1.4):
        await s.page.evaluate("""([y, dur]) => new Promise(res => {
            const el = document.scrollingElement, y0 = el.scrollTop, y1 = Math.max(0, Math.min(y, el.scrollHeight - innerHeight));
            const t0 = performance.now();
            const step = now => { let k = Math.min(1, (now - t0) / dur); k = k < .5 ? 4*k*k*k : 1 - Math.pow(-2*k + 2, 3) / 2;
              el.scrollTop = y0 + (y1 - y0) * k; k < 1 ? requestAnimationFrame(step) : res(); };
            requestAnimationFrame(step); })""", [y, dur * 1000])
    async def scroll_to(s, loc, top=110, dur=1.4):
        loc = s.page.locator(loc).first if isinstance(loc, str) else loc
        y = await loc.evaluate("(e, top) => e.getBoundingClientRect().top + document.scrollingElement.scrollTop - top", top)
        await s.scroll_y(y, dur)
    async def focus(s, name, loc, hold, scroll=True, top=110):
        loc = s.page.locator(loc).first if isinstance(loc, str) else loc
        if scroll: await s.scroll_to(loc, top); await s.wait(0.3)
        bb = await loc.bounding_box()
        mark('focus', id=name, box=[bb['x'], bb['y'], bb['width'], bb['height']], hold=hold)
        await s.wait(hold)
    async def nav(s, path):
        await s.click(f'nav.sidebar a[href="#/{path}"]'); await s.page.wait_for_load_state('networkidle'); await s.wait(1.6)
        await s.page.evaluate("document.scrollingElement.scrollTop = 0")
    async def type(s, loc, text, delay=55):
        await s.click(loc); await s.page.locator(loc).first.press_sequentially(text, delay=delay)

def card_of(page, text):
    return page.get_by_text(text, exact=True).first.locator('xpath=ancestor-or-self::*[contains(concat(" ",normalize-space(@class)," ")," card ")][1]')

async def walk(page, r):
    mark('chap', id='login'); await r.wait(3.5)
    await r.scroll_y(650, 2.2); await r.wait(2.5); await r.scroll_y(0, 1.6); await r.wait(0.6)
    await r.click('a[href="#/login"]'); await r.wait(1.5)
    await r.type('#email', 'owner@decisionai.app'); await r.wait(0.3)
    await r.type('#password', os.environ.get('DEMO_PASSWORD', 'Decisionai2026!')); await r.wait(0.5)
    await r.click('button[type=submit]')
    try:
        skip = page.get_by_role('button', name='Skip', exact=True); await skip.wait_for(timeout=20000)
        await r.wait(3.5); await r.click(skip); await r.wait(0.8)
    except Exception as e: print('no popup', e)

    mark('chap', id='overview'); await page.wait_for_load_state('networkidle'); await r.wait(2.5)
    await r.focus('health', card_of(page, 'Business health score'), 6.5, top=40)
    await r.focus('actions', page.locator('.action-card').first.locator('xpath=..'), 5.0, top=60)
    await r.focus('chart', card_of(page, 'Units sold per week and forecast'), 4.5, top=60)

    mark('chap', id='market')
    await r.focus('mk_card', card_of(page, 'Market today'), 6.0, top=60)
    await r.focus('mk_impact', card_of(page, 'What this means for your shop'), 7.0, top=60)
    await r.scroll_y(0, 1.4); await r.wait(0.8)

    mark('chap', id='upload'); await r.nav('upload'); await r.wait(1.5)
    await r.move(1000, 260); await r.wait(0.4)
    await page.locator('input[type=file]').first.set_input_files(FILE, timeout=15000)
    await r.focus('pipeline', page.locator('.drop').first, 4.0, scroll=False)
    try:
        await page.get_by_text('What we fixed', exact=False).first.wait_for(timeout=90000)
    except Exception as e: print('upload wait', e)
    await r.wait(1.5)
    res = page.get_by_text('pos_sales_report_sep-nov-2025.xlsx', exact=True).first.locator('xpath=ancestor::*[contains(@class,"card")][1]')
    await r.focus('result', res, 5.5, top=90)
    try:
        await r.click(page.get_by_text('What we fixed', exact=False).first); await r.wait(1.0)
        await r.focus('fixes', res, 5.5, top=90)
    except Exception as e: print('fixes', e)

    mark('chap', id='forecasts'); await r.nav('forecasts')
    await r.focus('fc_chart', card_of(page, 'Units sold per week: actual and forecast'), 5.5, top=60)
    await r.focus('fc_cat', card_of(page, 'By category'), 5.0, top=60)
    await r.focus('fc_seasons', card_of(page, 'Coming seasons'), 4.5, scroll=False)
    await r.scroll_y(0, 1.2)

    mark('chap', id='inventory'); await r.nav('inventory')
    await r.focus('inv_table', page.locator('main .table-wrap').first, 6.0, top=60)
    try: await r.focus('inv_plan', card_of(page, 'Purchase plan by supplier'), 5.0, top=60)
    except Exception as e: print('plan', e)
    await r.scroll_y(0, 1.2)

    mark('chap', id='customers'); await r.nav('customers')
    await r.focus('cu_seg', page.locator('main .grid-5').first, 6.0, scroll=False)
    try: await r.focus('cu_contact', card_of(page, 'Contact this week'), 5.0, top=60)
    except Exception as e: print('contact', e)
    await r.scroll_y(0, 1.2)

    mark('chap', id='leaks'); await r.nav('leaks')
    lk = page.locator('main section.card')
    await r.focus('lk_1', lk.nth(0), 6.0, top=60)
    try: await r.focus('lk_2', lk.nth(1), 4.5, top=60)
    except Exception as e: print('leak2', e)
    await r.scroll_y(0, 1.2)

    mark('chap', id='assistant'); await r.nav('assistant')
    await r.type('main input.input', 'What should I restock before Eid?'); await r.wait(0.4)
    await page.keyboard.press('Enter'); await page.locator('.msg-ai').first.wait_for(timeout=60000); await r.wait(1.5)
    await r.focus('answer', page.locator('.msg-ai').last, 6.5, scroll=False)

    mark('chap', id='arabic'); await r.nav('settings')
    await r.focus('lang', page.locator('.tabs').first, 1.8, scroll=False)
    await r.click(page.get_by_role('button', name='العربية', exact=True)); await r.wait(2.5)
    await r.nav('overview'); await r.wait(1.5); await r.scroll_y(700, 2.0); await r.wait(2.5); await r.scroll_y(0, 1.4); await r.wait(0.5)
    await r.nav('assistant')
    await r.type('main input.input', 'إيه المنتجات اللي لازم أطلبها قبل العيد؟', 60); await r.wait(0.4)
    await page.keyboard.press('Enter'); await r.wait(4.0)
    await r.focus('answer_ar', page.locator('.msg-ai').last, 6.0, scroll=False)
    mark('end'); await r.wait(1.0)

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={'width': 1536, 'height': 864}, device_scale_factor=1.25, locale='en-US')
        await ctx.add_init_script(CURSOR)
        page = await ctx.new_page()
        await page.goto(BASE + '/welcome'); await page.wait_for_load_state('networkidle'); await page.wait_for_timeout(800)
        cdp = await ctx.new_cdp_session(page)
        async def on_frame(ev):
            i = len(frames)
            with open(f'demo_rec/frames/{i:05d}.jpg', 'wb') as f: f.write(base64.b64decode(ev['data']))
            frames.append(round(ev['metadata']['timestamp'] - T0, 4))
            try: await cdp.send('Page.screencastFrameAck', {'sessionId': ev['sessionId']})
            except Exception: pass
        cdp.on('Page.screencastFrame', lambda ev: asyncio.ensure_future(on_frame(ev)))
        await cdp.send('Page.startScreencast', {'format': 'jpeg', 'quality': 92, 'maxWidth': 1920, 'maxHeight': 1080, 'everyNthFrame': 1})
        await page.mouse.move(760, 430); r = Rec(page)
        try:
            await walk(page, r)
        except Exception:
            import traceback; traceback.print_exc()
            await page.screenshot(path='demo_rec/fail.png')
            open('demo_rec/fail.txt', 'w').write(page.url + '\n' + (await page.inner_text('body'))[:3000])
            mark('end')
        await page.wait_for_timeout(500)
        await cdp.send('Page.stopScreencast'); await page.wait_for_timeout(500)
        await b.close()
    json.dump({'events': events, 'frames': frames}, open('demo_rec/log.json', 'w'))
    # constant 30 fps list: each output frame shows the latest screencast frame
    order = sorted(range(len(frames)), key=lambda i: frames[i])
    with open('demo_rec/frames.txt', 'w') as f:
        for j, i in enumerate(order):
            nxt = frames[order[j + 1]] if j + 1 < len(order) else frames[i] + 0.1
            f.write(f"file 'frames/{i:05d}.jpg'\nduration {max(0.001, nxt - frames[i]):.4f}\n")
        f.write(f"file 'frames/{order[-1]:05d}.jpg'\n")
    print('frames', len(frames), 'first', frames[order[0]], 'last', frames[order[-1]])

asyncio.run(main())
