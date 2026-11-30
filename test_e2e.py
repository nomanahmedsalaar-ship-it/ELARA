#!/usr/bin/env python3
"""
ELARA frontend verification script (Playwright + xvfb).
- Runs headless Playwright tests on /ui and /ui/galaxy
- Checks title, nav items, console errors, horizontal overflow, mobile touch targets
- Saves screenshots
"""
import json, os, sys, time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8000"
UI_URL = f"{BASE}/ui/"
GALAXY_URL = f"{BASE}/ui/galaxy/index.html"
OUT = "/home/salaar/ELARA/test_shots"
os.makedirs(OUT, exist_ok=True)

def get_console_messages(page):
    """Collect console and pageerror messages after page load."""
    msgs = []
    console_handler = lambda msg: msgs.append({"type": msg.type, "text": msg.text[:300]})
    page_error_handler = lambda err: msgs.append({"type": "pageerror", "text": str(err)[:300]})
    page.on("console", console_handler)
    page.on("pageerror", page_error_handler)
    # give a short moment for any logs to fire
    time.sleep(0.5)
    # detach listeners
    page.remove_listener("console", console_handler)
    page.remove_listener("pageerror", page_error_handler)
    return msgs

def run_ui_tests():
    results = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for w, h in [(1920,1080), (1366,768), (360,640)]:
            page = browser.new_page(viewport={"width": w, "height": h})
            page.goto(UI_URL, wait_until="networkidle")
            title = page.title()
            nav_items = page.eval_on_selector_all("nav .nav-item", "els => els.length")
            overflow = page.evaluate("document.body.scrollWidth > document.body.clientWidth")
            mobile_nav = page.evaluate("!!document.querySelector('.mobile-nav')")
            touch_targets_ok = False
            touch_sizes = []
            if mobile_nav:
                info = page.evaluate("""() => {
                    const items = document.querySelectorAll('.mobile-nav .mobile-nav-item');
                    let minH = Infinity, minW = Infinity;
                    for (const el of items) {
                        const h = el.clientHeight;
                        const w = el.clientWidth;
                        if (h < minH) minH = h;
                        if (w < minW) minW = w;
                    }
                    return {minH, minW, count: items.length};
                }""")
                touch_sizes = [info['minH'], info['minW']]
                touch_targets_ok = (info['count'] > 0) and (info['minH'] >= 48 and info['minW'] >= 48)
            console_msgs = get_console_messages(page)
            img = f"{OUT}/ui_{w}x{h}.png"
            page.screenshot(path=img, full_page=False)
            results[f"{w}x{h}"] = {
                "title": title,
                "nav_items": nav_items,
                "horizontal_overflow": overflow,
                "mobile_nav": mobile_nav,
                "touch_targets_ok": touch_targets_ok,
                "touch_sizes": touch_sizes,
                "console_errors": console_msgs,
                "screenshot": img,
            }
            page.close()
        # galaxy page test
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto(GALAXY_URL, wait_until="networkidle")
        canvas_count = page.evaluate("document.querySelectorAll('canvas').length")
        canvas_ok = canvas_count > 0
        console_msgs = get_console_messages(page)
        img = f"{OUT}/galaxy_1920x1080.png"
        page.screenshot(path=img, full_page=False)
        results["galaxy"] = {
            "canvas_present": canvas_ok,
            "canvas_count": canvas_count,
            "console_errors": console_msgs,
            "screenshot": img,
        }
        page.close()
        browser.close()
    return results

if __name__ == "__main__":
    out = run_ui_tests()
    print(json.dumps(out, indent=2, default=str))
