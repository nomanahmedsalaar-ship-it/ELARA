#!/home/salaar/ELARA/.venv/bin/python
"""Headless browser tests for ELARA UI at multiple resolutions."""

import json
import os
import sys
from playwright.sync_api import sync_playwright

BASE_URL = "http://localhost:8000/ui"
SCREENSHOTS_DIR = "/home/salaar/ELARA/ui_tests_shots"

os.makedirs(SCREENSHOTS_DIR, exist_ok=True)

def run_browser_test(width, height, label):
    results = {
        "resolution": f"{width}x{height}",
        "label": label,
        "passed": False,
        "errors": [],
        "page_title": "",
        "screenshot": ""
    }

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": width, "height": height})

            # Test main UI
            page.goto(BASE_URL, wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(2000)

            results["page_title"] = page.title()
            results["url"] = page.url

            # Check for console errors
            console_errors = []
            page.on("console", lambda msg: console_errors.append(f"{msg.type}: {msg.text}"))

            # Screenshot
            screenshot_path = f"{SCREENSHOTS_DIR}/main_ui_{width}x{height}.png"
            page.screenshot(path=screenshot_path, full_page=True)
            results["screenshot"] = screenshot_path

            # Check Galaxy nav
            try:
                galaxy_btn = page.query_selector('button[data-page="galaxy"]')
                if galaxy_btn:
                    galaxy_btn.click()
                    page.wait_for_timeout(3000)
                    galaxy_screenshot = f"{SCREENSHOTS_DIR}/galaxy_{width}x{height}.png"
                    page.screenshot(path=galaxy_screenshot, full_page=True)
                    results["galaxy_screenshot"] = galaxy_screenshot
            except Exception as e:
                results["errors"].append(f"Galaxy nav: {str(e)}")

            results["console_errors"] = console_errors[:10]
            browser.close()
    except Exception as e:
        results["errors"].append(f"Test error: {str(e)}")

    return results

# Run tests at all three resolutions
results = []
for w, h, label in [(1920, 1080, "Desktop"), (1366, 768, "Laptop"), (360, 640, "Mobile")]:
    print(f"\n=== Testing at {w}x{h} ({label}) ===")
    r = run_browser_test(w, h, label)
    results.append(r)
    print(f"Page title: {r['page_title']}")
    print(f"URL: {r['url']}")
    if r["errors"]:
        print(f"Errors: {r['errors']}")
    if r["console_errors"]:
        print(f"Console errors (first 10): {r['console_errors']}")

print("\n\n=== SUMMARY ===")
for r in results:
    print(f"\n{r['resolution']} ({r['label']}):")
    print(f"  Title: {r['page_title']}")
    print(f"  Errors: {r['errors']}")
    print(f"  Console errors: {len(r['console_errors'])}")
