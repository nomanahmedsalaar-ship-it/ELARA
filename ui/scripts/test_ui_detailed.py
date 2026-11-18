#!/usr/bin/env python3
"""Detailed UI test at 1920x1080."""
import sys
from playwright.sync_api import sync_playwright

# Allow overriding viewport via command line arguments: python test_ui_detailed.py [width height]
width = int(sys.argv[1]) if len(sys.argv) > 1 else 1920
height = int(sys.argv[2]) if len(sys.argv) > 2 else 1080
import time

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 1920, "height": 1080})

    page.goto("http://127.0.0.1:8123/ui/", wait_until="networkidle", timeout=10000)
    time.sleep(3)

    # Check title after more time
    title = page.title()
    print(f"Title after 3s: {title}")

    # Check sidebar state
    sidebar = page.query_selector(".sidebar")
    if sidebar:
        print(f"Sidebar class: {sidebar.get_attribute('class')}")

    # Check active panel
    active_panel = page.query_selector(".panel.active")
    if active_panel:
        pid = active_panel.get_attribute("id") or active_panel.get_attribute("data-page")
        print(f"Active panel: {pid}")

    # Check panels
    panels = page.query_selector_all(".panel")
    print(f"Total panels: {len(panels)}")
    for panel in panels:
        pid = panel.get_attribute("id") or panel.get_attribute("data-page")
        cls = panel.get_attribute("class") or ""
        hidden = panel.get_attribute("hidden")
        active = "active" in cls.split()
        print(f"  Panel: {pid} active={active} hidden={hidden}")

    # Check mobile nav
    mobile_nav = page.query_selector(".mobile-nav")
    if mobile_nav:
        print(f"Mobile nav display: {mobile_nav.get_attribute('style')}")

    # Check for elements that might overflow
    overflow_elements = page.evaluate(
        """() => {
            const results = [];
            document.querySelectorAll('*').forEach(el => {
                const rect = el.getBoundingClientRect();
                const winWidth = window.innerWidth;
                const winHeight = window.innerHeight;
                if (rect.right > winWidth + 2 || rect.bottom > winHeight + 2 || rect.left < -2 || rect.top < -2) {
                    results.push({
                        tag: el.tagName,
                        id: el.id,
                        right: Math.round(rect.right),
                        bottom: Math.round(rect.bottom),
                        left: Math.round(rect.left),
                        top: Math.round(rect.top),
                        cls: (el.className || '').toString().slice(0, 40)
                    });
                }
            });
            return results.slice(0, 15);
        }"""
    )
    if overflow_elements:
        print(f"Potential overflow elements ({len(overflow_elements)}):")
        for e in overflow_elements:
            print(f"  {e['tag']}{e['id'] or ''} ({e['left']},{e['top']}->{e['right']},{e['bottom']}) clr={e['cls']}")
    else:
        print("No obvious overflow elements found")

    # Check network requests
    requests = page.evaluate(
        """() => JSON.parse(localStorage.getItem('network_requests')) || []"""
    )
    print(f"Network requests tracked: {requests}")

    # Collect console messages
    console_errors = []
    page.on("console", lambda msg: console_errors.append((msg.type, msg.text)) if msg.type == "error" else None)

    browser.close()

    if console_errors:
        print(f"Console errors ({len(console_errors)}):")
        for typ, text in console_errors:
            print(f"  [{typ}] {text}")
        sys.exit(1)
    else:
        print("No console errors.")
