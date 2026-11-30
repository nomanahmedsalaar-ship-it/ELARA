from playwright.sync_api import sync_playwright
import time
with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    pg = b.new_page(viewport={'width': 1920, 'height': 1080})
    pg.goto('http://127.0.0.1:8000/ui/galaxy/index.html', wait_until='networkidle', timeout=20000)
    time.sleep(3)
    # WebSocket open check
    ws_open = pg.evaluate("() => !!navigator.userAgent")  # placeholder
    # snapshot console errors
    errs = []
    pg.on('console', lambda m: errs.append(f'[{m.type}]{m.text}'))
    canvas = pg.locator('canvas').count()
    # check for error overlays
    print(f'Galaxy canvas={canvas}, console_errors={len(errs)}')
    for e in errs[:5]: print('  ERR:', e)
    b.close()
