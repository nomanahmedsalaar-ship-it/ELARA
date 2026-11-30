#!/usr/bin/env python3
"""Simple UI test - dump page content."""
from playwright.sync_api import sync_playwright
import time

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 1920, "height": 1080})

    page.goto("http://127.0.0.1:8123/ui/", wait_until="networkidle", timeout=10000)
    time.sleep(3)

    # Get title
    title = page.title()
    print(f"Title: [{title}]")

    # Get body HTML
    body_html = page.evaluate("() => document.body.innerHTML")
    print(f"Body HTML length: {len(body_html)}")

    # Find key elements
    elements = page.evaluate(
        """() => {
            const elements = [];
            document.querySelectorAll('*').forEach(el => {
                const tag = el.tagName;
                const id = el.id || '';
                const cls = (el.className || '').toString().slice(0, 30);
                if (tag !== 'SCRIPT' && tag !== 'STYLE' && el.children.length === 0) {
                    elements.push({tag, id, cls});
                }
            });
            return elements.slice(0, 50);
        }"""
    )
    print(f"Non-empty elements (first 50): {len(elements)}")
    for e in elements[:20]:
        print(f"  {e['tag']:8s} id='{e['id']}' cls='{e['cls']}'")

    # Check for script errors
    errors = page.evaluate("""() => {
        const errors = [];
        const originalError = console.error;
        console.error = (...args) => {
            errors.push(args.map(a => String(a)).join(' '));
            originalError.apply(console, args);
        };
        // Re-load page to capture errors
        const w = window.open('about:blank');
        w.location.href = window.location.href;
        setTimeout(() => {
            console.error = originalError;
            return errors;
        }, 500);
        return errors;
    }""")
    if errors:
        print(f"Console errors: {len(errors)}")
        for e in errors[:5]:
            print(f"  {e}")

    browser.close()
