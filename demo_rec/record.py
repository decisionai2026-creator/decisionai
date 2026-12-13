"""Records a walkthrough of the running app for the presentation video: screenshots at ~10 fps with a visible cursor,
plus a log of when each step starts (used for the captions)."""
import asyncio, json, time, os
from playwright.async_api import async_playwright

BASE = 'http://localhost:5173/#'
FILE = os.path.abspath('data/messy_test_files/pos_sales_report_sep-nov-2025.xlsx')
os.makedirs('demo_rec/frames', exist_ok=True)
T0 = time.time(); times = []; events = []

CURSOR = """
window.addEventListener('DOMContentLoaded', () => {
  const c = document.createElement('div'); c.id = '__cur';
  c.style.cssText = 'position:fixed;left:-50px;top:-50px;width:22px;height:22px;z-index:2147483647;pointer-events:none;'
    + 'background:url("data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%2222%22 height=%2222%22><path d=%22M2 2 L2 18 L6.5 13.5 L9.5 20 L12 19 L9 12.5 L15 12.5 Z%22 fill=%22white%22 stroke=%22black%22 stroke-width=%221.5%22/></svg>") no-repeat;';
  document.body.appendChild(c);
  document.addEventListener('mousemove', e => { c.style.left = e.clientX - 2 + 'px'; c.style.top = e.clientY - 2 + 'px'; }, true);
  document.addEventListener('mousedown', e => {
    const r = document.createElement('div');
    r.style.cssText = `position:fixed;left:${e.clientX-18}px;top:${e.clientY-18}px;width:36px;height:36px;border-radius:50%;`
      + 'border:3px solid rgba(240,163,58,.95);z-index:2147483646;pointer-events:none;transition:all .45s ease-out;';
    document.body.appendChild(r);
    requestAnimationFrame(() => { r.style.transform = 'scale(1.8)'; r.style.opacity = '0'; });
    setTimeout(() => r.remove(), 600);
  }, true);
});
"""

PAGE = None
def mark(name):
    events.append({'name': name, 't': round(time.time() - T0, 2)}); print('MARK', name, events[-1]['t'], PAGE.url if PAGE else '', flush=True)

async def capture(page, stop):
    i = 0
    while not stop.is_set():
        t = time.time() - T0
        try:
            await page.screenshot(path=f'demo_rec/frames/{i:05d}.jpg', type='jpeg', quality=88, timeout=5000)
            times.append(round(t, 3)); i += 1
        except Exception:
            pass
        await asyncio.sleep(max(0.0, 0.1 - (time.time() - T0 - t)))

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={'width': 1536, 'height': 864}, device_scale_factor=1.25, locale='en-US')
        await ctx.add_init_script(CURSOR)
        page = await ctx.new_page()
        global PAGE; PAGE = page
        page.on('console', lambda m: print('CONSOLE', m.type, m.text[:200]) if m.type in ('error','warning') else None)
        stop = asyncio.Event()
        await page.goto(BASE + '/welcome'); await page.wait_for_load_state('networkidle')
        await page.mouse.move(760, 430)
        cap = asyncio.create_task(capture(page, stop))

        async def go(locator, pause=0.6):
            el = page.locator(locator).first if isinstance(locator, str) else locator
            await el.scroll_into_view_if_needed()
            bb = await el.bounding_box()
            await page.mouse.move(bb['x'] + bb['width'] / 2, bb['y'] + bb['height'] / 2, steps=28)
            await page.wait_for_timeout(int(pause * 1000)); await page.mouse.down(); await page.mouse.up()
        async def wheel(total, steps=14, wait=1.2):
            for _ in range(steps):
                await page.mouse.wheel(0, total / steps); await page.wait_for_timeout(55)
            await page.wait_for_timeout(int(wait * 1000))
        async def nav(path, name):
            await go(f'nav.sidebar a[href="#/{path}"]'); mark(name)
            await page.wait_for_load_state('networkidle'); await page.wait_for_timeout(2500)

        try:
          await walk(page, go, wheel, nav)
        except Exception as e:
          import traceback; traceback.print_exc()
          await page.screenshot(path='demo_rec/fail.png')
          open('demo_rec/fail.txt','w').write(page.url + '\n' + (await page.inner_text('body'))[:3000])
        mark('end'); await page.wait_for_timeout(1500)
        stop.set(); await cap
        await b.close()
    save()

async def walk(page, go, wheel, nav):
        mark('welcome'); await page.wait_for_timeout(3500); await wheel(700, wait=2.0); await wheel(-700, wait=1.0)
        await go('a[href="#/login"]'); mark('login'); await page.wait_for_timeout(1200)
        await go('#email'); await page.locator('#email').press_sequentially('owner@decisionai.app', delay=45)
        await go('#password'); await page.locator('#password').press_sequentially(os.environ.get('DEMO_PASSWORD', 'Decisionai2026!'), delay=45)
        await go('button[type=submit]'); 
        try:
            await page.locator('.guide-skip').first.wait_for(timeout=20000); mark('guide')
            await page.wait_for_timeout(3500)
            for _ in range(2):
                nxt = page.get_by_role('button', name='Next')
                if await nxt.count(): await go(nxt.first); await page.wait_for_timeout(3000)
            await go('.guide-skip')
        except Exception as e:
            print('no guide', e)
        mark('overview'); await page.wait_for_load_state('networkidle'); await page.wait_for_timeout(3500)
        await wheel(900, wait=2.5); await wheel(900, wait=2.5); await wheel(-1800, steps=18, wait=1.0)

        await nav('upload', 'upload')
        await page.locator('input[type=file]').first.set_input_files(FILE, timeout=15000); mark('upload_file')
        try:
            await page.wait_for_function("() => /rows|clean|saved|analys|تنظيف/i.test(document.querySelector('main')?.innerText || '')", timeout=90000)
        except Exception as e:
            print('upload wait', e)
        await page.wait_for_timeout(4000); mark('upload_done'); await wheel(700, wait=3.0); await wheel(-700, wait=1.0)

        await nav('forecasts', 'forecasts'); await page.wait_for_timeout(2000); await wheel(800, wait=2.5); await wheel(-800, wait=0.8)
        await nav('inventory', 'inventory'); await page.wait_for_timeout(1500); await wheel(800, wait=2.5); await wheel(-800, wait=0.8)
        await nav('customers', 'customers'); await page.wait_for_timeout(1500); await wheel(800, wait=2.5); await wheel(-800, wait=0.8)
        await nav('leaks', 'leaks'); await page.wait_for_timeout(1500); await wheel(700, wait=2.0); await wheel(-700, wait=0.8)

        await nav('assistant', 'assistant')
        box = 'main input.input'
        await go(box); await page.locator(box).first.press_sequentially('What should I restock before Eid?', delay=40)
        await page.keyboard.press('Enter'); mark('assistant_ask'); await page.wait_for_timeout(9000)

        await nav('settings', 'settings')
        await go(page.get_by_role('tab', name='العربية')); mark('arabic'); await page.wait_for_timeout(2500)
        await nav('overview', 'overview_ar'); await page.wait_for_timeout(1500); await wheel(900, wait=2.5); await wheel(-900, wait=0.8)
        await nav('assistant', 'assistant_ar')
        await go(box); await page.locator(box).first.press_sequentially('إيه المنتجات اللي لازم أطلبها قبل العيد؟', delay=45)
        await page.keyboard.press('Enter'); mark('assistant_ar_ask'); await page.wait_for_timeout(9000)

def save():
    json.dump({'events': events, 'times': times}, open('demo_rec/log.json', 'w'), indent=1)
    with open('demo_rec/frames.txt', 'w') as f:
        for i, t in enumerate(times):
            d = (times[i + 1] - t) if i + 1 < len(times) else 0.1
            f.write(f"file 'frames/{i:05d}.jpg'\nduration {d:.3f}\n")
        f.write(f"file 'frames/{len(times)-1:05d}.jpg'\n")

asyncio.run(main())
