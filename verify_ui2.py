from playwright.sync_api import sync_playwright
import time

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    
    print('=== TEST 1: Panel rendering at multiple viewports ===')
    for w, h, label in [(1920, 1080, 'Desktop HD'), (1366, 768, 'Laptop'), (360, 640, 'Mobile')]:
        page = browser.new_page(viewport={'width': w, 'height': h})
        page.goto('http://127.0.0.1:8000/ui/', wait_until='networkidle', timeout=15000)
        time.sleep(3)
        
        errors = []
        page.on('console', lambda msg: errors.append(f'[{msg.type}]{msg.text}'))
        
        overflow = page.evaluate('() => document.documentElement.scrollWidth - document.documentElement.clientWidth')
        v_overflow = page.evaluate('() => document.documentElement.scrollHeight - window.innerHeight')
        
        nav_items = page.locator('.nav-item').count()
        panels = page.locator('.panel').count()
        print(f'{label}: nav_items={nav_items}, panels={panels}, overflow={overflow}, v_overflow={v_overflow}, console_errors={len(errors)}')
        for e in errors[:3]:
            print(f'  ERROR: {e}')
        page.close()
    
    print('\n=== TEST 2: Keyboard shortcuts ===')
    page = browser.new_page(viewport={'width': 1920, 'height': 1080})
    page.goto('http://127.0.0.1:8000/ui/', wait_until='networkidle', timeout=15000)
    time.sleep(2)
    
    page.keyboard.press('Meta+K')
    time.sleep(1)
    cmd_palette_visible = page.locator('#commandPalette').count() > 0
    print(f'Cmd+K: palette visible={cmd_palette_visible}')
    page.keyboard.press('Escape')
    time.sleep(0.5)
    
    for key in ['1','2','3','4','5','6','7']:
        page.keyboard.press(f'Digit{key}')
        time.sleep(0.4)
    
    page.keyboard.press('Meta+S')
    time.sleep(1)
    sidebar_collapsed = page.evaluate('() => document.documentElement.classList.contains("sidebar-collapsed")')
    print(f'Cmd+S: sidebar collapsed={sidebar_collapsed}')
    page.close()
    
    print('\n=== TEST 3: Galaxy ===')
    page = browser.new_page(viewport={'width': 1920, 'height': 1080})
    page.goto('http://127.0.0.1:8000/ui/galaxy/index.html', wait_until='networkidle', timeout=15000)
    time.sleep(2)
    
    canvases = page.locator('canvas').count()
    galaxy_scripts = page.locator('script[src*="galaxy"]').count()
    print(f'Canvas count={canvases}, galaxy script tags={galaxy_scripts}')
    
    # Check for fallback code via source inspection from server
    galaxy_src = page.eval_on_selector_all('script[src*="galaxy"], script[src*="three"]', '''
        els => els.map(e => ({src: e.src, len: e.textContent.length}))
    ''')
    for s in galaxy_src:
        print(f'  script src={s["src"]}, length={s["len"]}')
    
    browser.close()

print('\nCOMPLETE')
