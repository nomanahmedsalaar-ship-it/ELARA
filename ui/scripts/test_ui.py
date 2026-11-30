#!/usr/bin/env python3
"""Test the ELARA UI at different viewport sizes."""
import sys
import time

def test_viewport(width, height, label):
    from playwright.sync_api import sync_playwright
    
    print(f"\n{'='*60}")
    print(f"Testing viewport: {width}x{height}  ({label})")
    print(f"{'='*60}")
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": width, "height": height})
        
        try:
            page.goto("http://127.0.0.1:8123/ui/", wait_until="networkidle", timeout=10000)
            time.sleep(2)
            
            # Check console errors
            errors = []
            page.on("console", lambda msg: errors.append(f"[{msg.type}] {msg.text}") if msg.type == "error" else None)
            
            title = page.title()
            print(f"Title: {title}")
            
            vp = page.viewport_size
            print(f"Viewport: {vp}")
            
            # Check for horizontal overflow
            overflow = page.evaluate(
                "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
            )
            print(f"Horizontal overflow: {overflow}px")
            
            v_overflow = page.evaluate(
                "() => document.documentElement.scrollHeight - window.innerHeight"
            )
            print(f"Vertical overflow: {v_overflow}px")
            
            # Find potentially overflowing elements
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
            
            print(f"Console errors: {len(errors)}")
            for e in errors[:5]:
                print(f"  {e}")
            
        except Exception as e:
            print(f"Test error: {e}")
        finally:
            browser.close()
        
        time.sleep(1)


if __name__ == "__main__":
    test_viewport(1366, 768, "1366x768 (desktop widescreen)")
    test_viewport(1920, 1080, "1920x1080 (FHD)")
    test_viewport(360, 640, "360x640 (mobile portrait)")
    print("\nAll tests completed.")
