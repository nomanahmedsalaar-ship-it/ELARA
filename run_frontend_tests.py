#!/usr/bin/env python3
"""ELARA Frontend Reliability Test Suite — Playwright sync API"""
import json
import os
import re
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir('/home/salaar/ELARA')

os.makedirs('ui/screenshots', exist_ok=True)

from playwright.sync_api import sync_playwright, TimeoutError as PWT

RESULTS = {"timestamp": datetime.now().isoformat(), "passed": 0, "failed": 0, "details": []}

def log(name, passed, msg, screenshot=None):
    RESULTS["details"].append({"test": name, "passed": passed, "message": msg, "screenshot": screenshot})
    if passed:
        RESULTS["passed"] += 1
        print(f"  PASS: {name}")
    else:
        RESULTS["failed"] += 1
        print(f"  FAIL: {name}")
        print(f"        {msg}")

# ---- Helper ----
def page_console_errors(page):
    """Collect console messages for this page from now on."""
    msgs = []
    def collector(msg):
        msgs.append(msg.type)
    page.on("console", collector)
    return msgs

# ================================================================
# 1. Browser compatibility: 1920x1080
# ================================================================
def test_1920x1080(page):
    msgs = page_console_errors(page)
    page.set_viewport_size({"width": 1920, "height": 1080})
    page.goto("http://127.0.0.1:8000/ui/")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1500)

    path = "ui/screenshots/browser_1920x1080.png"
    page.screenshot(path=path)

    nav_items = page.locator(".nav-item[data-page]").count()
    panels = page.locator(".panel").count()
    errors = [m for m in msgs if m == "error"]

    scroll_width = page.evaluate("document.body.scrollWidth")
    overflow = scroll_width > 1920
    overflow_px = max(0, scroll_width - 1920)

    ok = (nav_items == 7 and panels == 7 and not errors and not overflow)
    log("1a. Browser 1920x1080", ok,
        f"nav_items={nav_items}/7, panels={panels}/7, "
        f"console_errors={len(errors)}, "
        f"body_width={scroll_width}, overflow={'YES ' + str(overflow_px) + 'px' if overflow else 'NO'}",
        path)

# ================================================================
# 1b. Browser compatibility: 1366x768
# ================================================================
def test_1366x768(page):
    msgs = page_console_errors(page)
    page.set_viewport_size({"width": 1366, "height": 768})
    page.goto("http://127.0.0.1:8000/ui/")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1500)

    path = "ui/screenshots/browser_1366x768.png"
    page.screenshot(path=path)

    nav_items = page.locator(".nav-item[data-page]").count()
    panels = page.locator(".panel").count()
    errors = [m for m in msgs if m == "error"]

    ok = (nav_items == 7 and panels == 7 and not errors)
    log("1b. Browser 1366x768", ok,
        f"nav_items={nav_items}/7, panels={panels}/7, console_errors={len(errors)}",
        path)

# ================================================================
# 1c. Browser compatibility: 360x640 (mobile)
# ================================================================
def test_360x640(page):
    msgs = page_console_errors(page)
    page.set_viewport_size({"width": 360, "height": 640})
    page.goto("http://127.0.0.1:8000/ui/")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1500)

    path = "ui/screenshots/browser_360x640.png"
    page.screenshot(path=path)

    mobile_items = page.locator(".mobile-nav-item").count()
    errors = [m for m in msgs if m == "error"]

    # Touch target check: get bounding box heights
    heights = []
    for i in range(mobile_items):
        h = page.locator(".mobile-nav-item").nth(i).evaluate("el => el.getBoundingClientRect().height")
        heights.append(h)

    min_height = min(heights) if heights else 0
    ok = (mobile_items == 7 and min_height >= 48 and not errors)
    log("1c. Browser 360x640 (mobile)", ok,
        f"mobile_nav={mobile_items}/7, min_height={min_height}px (req>=48), console_errors={len(errors)}",
        path)

# ================================================================
# 2a. Keyboard: Meta+K opens #commandPalette
# ================================================================
def test_meta_k(page):
    page.set_viewport_size({"width": 1920, "height": 1080})
    page.goto("http://127.0.0.1:8000/ui/")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)

    # Check palette is hidden initially
    initial_hidden = page.locator("#commandPalette").is_hidden()

    # Press Meta+K
    page.keyboard.press("Meta+k")
    page.wait_for_timeout(800)

    palette_visible = page.locator("#commandPalette").is_visible()
    has_show_class = "show" in page.locator("#commandPalette").get_attribute("class") or False
    palette_hidden = page.locator("#commandPalette").evaluate("el => !el.hasAttribute('hidden') && !el.getAttribute('hidden')")

    ok = palette_visible or has_show_class
    log("2a. Meta+K command palette", ok,
        f"initial_hidden={initial_hidden}, visible_after={palette_visible}, has_show_class={has_show_class}")

# ================================================================
# 2b. Keyboard: Digits 1-7 switch active panel
# ================================================================
def test_digits_1_7(page):
    page.set_viewport_size({"width": 1920, "height": 1080})
    page.goto("http://127.0.0.1:8000/ui/")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)

    initial_active_nav = page.locator(".nav-item.active").count()
    initial_active_panel = page.locator(".panel.active").count()
    initial_route = page.locator(".nav-item.active").first.get_attribute("data-page") if initial_active_nav else "none"

    results_detail = []
    all_ok = True
    for digit in ["1", "2", "3", "4", "5", "6", "7"]:
        page.keyboard.press(digit)
        page.wait_for_timeout(300)
        active_nav = page.locator(".nav-item.active").count()
        active_panel = page.locator(".panel.active").count()
        route = page.locator(".nav-item.active").first.get_attribute("data-page") if active_nav else "none"
        ok = (active_nav == 1 and active_panel == 1)
        results_detail.append(f"Key{digit}={route}(nav={active_nav},panel={active_panel})" + (" OK" if ok else " FAIL"))
        if not ok:
            all_ok = False

    # Reset to 1
    page.keyboard.press("1")
    page.wait_for_timeout(200)

    log("2b. Digits 1-7 panel switch", all_ok,
        f"initial={initial_route}({initial_active_nav}/{initial_active_panel}), " + " | ".join(results_detail))

# ================================================================
# 2c. Keyboard: Meta+S toggles sidebar-collapsed on .app
# ================================================================
def test_meta_s(page):
    page.set_viewport_size({"width": 1920, "height": 1080})
    page.goto("http://127.0.0.1:8000/ui/")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)

    app_classes = page.locator(".app").get_attribute("class")
    initial_has_collapsed = "sidebar-collapsed" in app_classes
    initial_sidebar_width = page.locator(".sidebar").evaluate("el => el.getBoundingClientRect().width")

    page.keyboard.press("Meta+s")
    page.wait_for_timeout(800)

    after_classes = page.locator(".app").get_attribute("class")
    after_has_collapsed = "sidebar-collapsed" in after_classes
    after_sidebar_width = page.locator(".sidebar").evaluate("el => el.getBoundingClientRect().width")

    ok = (initial_has_collapsed != after_has_collapsed)
    log("2c. Meta+S sidebar toggle", ok,
        f"initial_collapsed={initial_has_collapsed}(w={initial_sidebar_width}), "
        f"after_collapsed={after_has_collapsed}(w={after_sidebar_width}), "
        f"class='{after_classes}'")

# ================================================================
# 3. Galaxy: canvas present, no console errors, no 404s
# ================================================================
def test_galaxy(page):
    msgs = page_console_errors(page)
    page.set_viewport_size({"width": 1920, "height": 1080})

    # Track network responses for 404s
    responses = []
    page.on("response", lambda r: responses.append((r.url, r.status)))

    page.goto("http://127.0.0.1:8000/ui/galaxy/index.html")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(3000)

    canvas_count = page.locator("canvas").count()
    errors = [m for m in msgs if m == "error"]
    not_found = [(u, s) for u, s in responses if s == 404]

    ok = (canvas_count >= 1 and not errors and not not_found)
    log("3. Galaxy loading", ok,
        f"canvas={canvas_count}, console_errors={len(errors)}, 404s={len(not_found)}" +
        (f" [{','.join(u for u,s in not_found)}]" if not_found else ""))

# ================================================================
# 4. WS live: connect with auth token
# ================================================================
def test_ws_live(page):
    import subprocess
    # Get auth token: register + login
    token = None
    test_email = f"test_{int(time.time())}@local.test"

    # Register
    reg = page.evaluate(f"""
    (async () => {{
        try {{
            const r = await fetch('/v1/auth/register', {{
                method: 'POST',
                headers: {{ 'Content-Type': 'application/json' }},
                body: JSON.stringify({{
                    email: '{test_email}',
                    password: 'password123',
                    name: 'TestUser',
                    role: 'editor'
                }})
            }});
            return {{ ok: r.ok, status: r.status, text: await r.text() }};
        }} catch(e) {{ return {{ ok: false, error: e.message }}; }}
    }})()
    """)

    # Login
    login = page.evaluate(f"""
    (async () => {{
        try {{
            const r = await fetch('/v1/auth/login', {{
                method: 'POST',
                headers: {{ 'Content-Type': 'application/json' }},
                body: JSON.stringify({{
                    email: '{test_email}',
                    password: 'password123'
                }})
            }});
            return {{ ok: r.ok, status: r.status, text: await r.text() }};
        }} catch(e) {{ return {{ ok: false, error: e.message }}; }}
    }})()
    """)

    if login.get("ok") and login.get("status") == 200:
        token = json.loads(login["text"]).get("access_token")

    log("4. WS live auth token", token is not None,
        f"register={reg}, login={login}, token={token is not None}")

    if token:
        # Now connect WS with token
        ws_result = page.evaluate(f"""
        (async () => {{
            try {{
                const ws = new WebSocket('ws://127.0.0.1:8000/v1/visuals/live?token={token}');
                ws.onopen = () => {{}};
                return new Promise(resolve => {{
                    let timeout = setTimeout(() => resolve({{ timeout: true }}), 5000);
                    ws.onmessage = (evt) => {{
                        clearTimeout(timeout);
                        try {{ resolve({{ connected: true, data: JSON.parse(evt.data) }}); }}
                        catch(e) {{ resolve({{ connected: true, raw: evt.data }}); }}
                    }};
                    ws.onerror = (e) => {{
                        clearTimeout(timeout);
                        resolve({{ connected: false, error: 'WS error' }});
                    }};
                }});
            }} catch(e) {{ return {{ error: e.message }}; }}
        }})()
        """)
        has_snapshot = ws_result.get("data", {}).get("type") == "town_snapshot" if "data" in str(ws_result) else False
        log("4b. WS live connection", ws_result.get("connected", False),
            f"response={ws_result}")
    else:
        log("4b. WS live connection", False, "No auth token available — skipped WS connect")

# ================================================================
# 5. WS fallback: no auth / invalid JWT
# ================================================================
def test_ws_fallback(page):
    # Test 1: No token at all
    no_token = page.evaluate("""
    (async () => {
        try {
            const ws = new WebSocket('ws://127.0.0.1:8000/v1/visuals/live');
            return new Promise(resolve => {
                let timeout = setTimeout(() => resolve({ timeout: true }), 5000);
                ws.onclose = (evt) => {
                    clearTimeout(timeout);
                    resolve({ closed: true, code: evt.code, reason: evt.reason, wasClean: evt.wasClean });
                };
                ws.onerror = (e) => {
                    clearTimeout(timeout);
                    resolve({ error: true });
                };
            });
        } catch(e) { return { exception: e.message }; }
    })()
    """)

    # Test 2: Invalid token
    invalid_token = page.evaluate("""
    (async () => {
        try {
            const ws = new WebSocket('ws://127.0.0.1:8000/v1/visuals/live?token=invalidjwt123');
            return new Promise(resolve => {
                let timeout = setTimeout(() => resolve({ timeout: true }), 5000);
                ws.onclose = (evt) => {
                    clearTimeout(timeout);
                    resolve({ closed: true, code: evt.code, reason: evt.reason, wasClean: evt.wasClean });
                };
                ws.onerror = (e) => {
                    clearTimeout(timeout);
                    resolve({ error: true });
                };
            });
        } catch(e) { return { exception: e.message }; }
    })()
    """)

    # Close codes expected: 4401 (no token), 4403 (no editor perm)
    no_token_ok = no_token.get("closed") and no_token.get("code") in [4401, 4403, 1000, 1006]
    invalid_ok = invalid_token.get("closed") and invalid_token.get("code") in [4401, 4403, 1000, 1006]

    log("5a. WS no auth fallback", no_token_ok,
        f"no_token={no_token}")
    log("5b. WS invalid JWT fallback", invalid_ok,
        f"invalid_token={invalid_token}")

    # Check UI galaxy.js for read-only polling fallback on these codes
    galaxy_js_has_fallback = False
    try:
        with open("ui/galaxy/galaxy.js") as f:
            content = f.read()
            galaxy_js_has_fallback = "4403" in content or "403" in content or "4401" in content or "read-only" in content.lower() or "fallback" in content.lower()
    except:
        pass
    log("5c. galaxy.js WS fallback handler", galaxy_js_has_fallback,
        f"galaxy.js contains 403/4403/4401 + fallback handling: {galaxy_js_has_fallback}")

# ================================================================
# 6. API contract gaps: 3 known-missing endpoints
# ================================================================
def test_api_gaps(page):
    page.goto("http://127.0.0.1:8000/ui/")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)

    # 6a. executeTool -> POST /v1/tools/{name}
    gap1 = page.evaluate("""
    (async () => {
        try {
            const r = await fetch('/v1/tools/nonexistent_tool', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({})
            });
            return { status: r.status, text: await r.text() };
        } catch(e) { return { exception: e.message }; }
    })()
    """)

    # 6b. deleteMemoryEntry -> DELETE /v1/memory/{kind}/{id}
    gap2 = page.evaluate("""
    (async () => {
        try {
            const r = await fetch('/v1/memory/working/99999', { method: 'DELETE' });
            return { status: r.status, text: await r.text() };
        } catch(e) { return { exception: e.message }; }
    })()
    """)

    # 6c. markNotificationRead -> POST /v1/notifications/{id}/read
    gap3 = page.evaluate("""
    (async () => {
        try {
            const r = await fetch('/v1/notifications/99999/read', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({})
            });
            return { status: r.status, text: await r.text() };
        } catch(e) { return { exception: e.message }; }
    })()
    """)

    # Check UI still works after these calls
    panels_after = page.locator(".panel").count()
    nav_after = page.locator(".nav-item").count()
    ui_alive = (panels_after == 7 and nav_after == 7)

    log("6a. API gap: executeTool (POST /v1/tools/{name})",
        gap1.get("status") in [404, 405, 400, 403],
        f"response={gap1}, UI_after={ui_alive}")
    log("6b. API gap: deleteMemoryEntry (DELETE /v1/memory/{kind}/{id})",
        gap2.get("status") in [404, 405, 400, 403],
        f"response={gap2}, UI_after={ui_alive}")
    log("6c. API gap: markNotificationRead (POST /v1/notifications/{id}/read)",
        gap3.get("status") in [404, 405, 400, 403],
        f"response={gap3}, UI_after={ui_alive}")

    # Also verify UI doesn't crash after hitting these
    try:
        # Navigate between panels to verify UI is still responsive
        page.keyboard.press("1")
        page.wait_for_timeout(300)
        page.keyboard.press("2")
        page.wait_for_timeout(300)
        page.keyboard.press("1")
        page.wait_for_timeout(300)
        still_working = page.locator(".panel.active").count() == 1
        log("6d. UI still responsive after API gap calls", still_working,
            "UI navigation works after hitting missing endpoints")
    except Exception as e:
        log("6d. UI still responsive after API gap calls", False, str(e))

# ================================================================
# Main
# ================================================================
def main():
    print("=" * 60)
    print("ELARA Frontend Reliability Test Suite")
    print(f"Timestamp: {datetime.now().isoformat()}")
    print("=" * 60)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context()
        page = context.new_page()

        try:
            print("\n--- 1. Browser Compatibility ---")
            test_1920x1080(page)
            test_1366x768(page)
            test_360x640(page)

            print("\n--- 2. Keyboard Shortcuts ---")
            test_meta_k(page)
            test_digits_1_7(page)
            test_meta_s(page)

            print("\n--- 3. Galaxy ---")
            test_galaxy(page)

            print("\n--- 4. WebSocket Live ---")
            test_ws_live(page)

            print("\n--- 5. WS Fallback ---")
            test_ws_fallback(page)

            print("\n--- 6. API Contract Gaps ---")
            test_api_gaps(page)

        except Exception as e:
            print(f"ERROR: {e}")
            import traceback
            traceback.print_exc()
        finally:
            browser.close()

    # Save results
    with open("/home/salaar/ELARA/test_reliability_results.json", "w") as f:
        json.dump(RESULTS, f, indent=2)

    print("\n" + "=" * 60)
    print(f"Results: {RESULTS['passed']} passed, {RESULTS['failed']} failed")
    print("=" * 60)

if __name__ == "__main__":
    main()
