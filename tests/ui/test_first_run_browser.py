from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright


@pytest.fixture
def page():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        browser_page = browser.new_page()
        yield browser_page
        browser.close()


ROOT = Path(__file__).resolve().parents[2]
AUTH_SCRIPT = ROOT / "ui" / "scripts" / "auth.js"


def _open_auth_page(page, *, auth_ok: bool, readiness: dict | None = None):
    page.set_content('<main class="app" hidden><h1>ELARA Dashboard</h1></main>')
    page.evaluate(
        """({authOk, readiness}) => {
          window.__calls = [];
          window.ELARA_API = {
            authCheck: async () => {
              window.__calls.push("auth");
              if (!authOk) throw new Error("Google sign-in is required");
              return {email: "owner@example.com", role: readiness?.role || "reader"};
            },
            getSetupReadiness: async () => {
              window.__calls.push("readiness");
              if (!readiness) throw new Error("No readiness fixture");
              return readiness;
            },
            saveCentralProvider: async (provider, config) => {
              window.__calls.push(["save", provider, config]);
              return {configured: true};
            },
            testCentralProvider: async (provider) => {
              window.__calls.push(["test", provider]);
              throw new Error("Provider connection test failed. Verify the configuration and try again.");
            },
            setAccessToken: () => {}
          };
        }""",
        {"authOk": auth_ok, "readiness": readiness},
    )
    page.add_script_tag(path=str(AUTH_SCRIPT))


def test_fresh_browser_shows_google_signin_and_keeps_dashboard_hidden(page):
    _open_auth_page(page, auth_ok=False)

    assert page.get_by_role("heading", name="Welcome to ELARA").is_visible()
    assert page.get_by_role("button", name="Sign up with Google").is_visible()
    assert page.get_by_role("button", name="Continue with Google").is_visible()
    assert page.locator(".app").evaluate("(node) => node.hidden") is True
    assert page.get_by_text("Guest access will only be available after the owner completes ELARA setup.").is_visible()
    assert "guest" not in page.evaluate("JSON.stringify(window.__calls)")


def test_first_admin_provider_failure_keeps_dashboard_locked(page):
    _open_auth_page(
        page,
        auth_ok=True,
        readiness={
            "ready": False,
            "role": "admin",
            "next_step": "configure_provider",
            "verified_providers": [],
        },
    )

    assert page.get_by_role("heading", name="Set up ELARA's AI").is_visible()
    page.locator("#elara-api-key").fill("browser-test-secret")
    page.get_by_role("button", name="Save and test connection").click()

    page.get_by_role("alert").get_by_text("Provider connection test failed").wait_for()
    calls = page.evaluate("window.__calls")
    assert calls[0] == "auth"
    assert calls[1] == "readiness"
    assert calls[2][0:2] == ["save", "gemini"]
    assert calls[2][2]["api_key"] == "browser-test-secret"
    assert calls[3] == ["test", "gemini"]
    assert page.locator(".app").evaluate("(node) => node.hidden") is True
    assert page.get_by_role("button", name="Save and test connection").is_enabled()


def test_signed_in_member_waits_for_admin_setup(page):
    _open_auth_page(
        page,
        auth_ok=True,
        readiness={
            "ready": False,
            "role": "reader",
            "next_step": "waiting_for_admin",
            "verified_providers": [],
        },
    )

    assert page.get_by_role("heading", name="Waiting for owner setup").is_visible()
    assert page.get_by_text("Please ask the ELARA administrator to finish provider setup.").is_visible()
    assert page.locator(".app").evaluate("(node) => node.hidden") is True
    assert page.get_by_role("button", name="Check again").is_visible()

def test_verified_provider_readiness_unlocks_dashboard(page):
    _open_auth_page(
        page,
        auth_ok=True,
        readiness={
            "ready": True,
            "role": "admin",
            "next_step": "ready",
            "verified_providers": ["gemini"],
        },
    )

    assert page.locator(".app").is_visible()
    assert page.locator("#elara-auth-gate").count() == 0
