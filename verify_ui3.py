from playwright.sync_api import sync_playwright
import time
with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    pg = b.new_page(viewport={'width': 1920, 'height': 1080})
    pg.goto('http://127.0.0.1:8000/ui/', wait_until='networkidle', timeout=15000)
    time.sleep(2)
    pg.keyboard.press('Meta+S')
    time.sleep(1)
    collapsed = pg.evaluate('() => !!document.querySelector(".app").classList.contains("sidebar-collapsed")')
    open_class = pg.evaluate('() => !!document.querySelector(".app").classList.contains("sidebar-open")')
    # toggle back to original state
    pg.keyboard.press('Meta+S')
    time.sleep(0.5)
    restored = pg.evaluate('() => !!document.querySelector(".app").classList.contains("sidebar-collapsed")')
    print(f'Cmd+S toggled: collapsed after press={collapsed}, restored after 2nd press={restored}')
    b.close()
