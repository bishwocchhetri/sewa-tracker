"""Playwright end-to-end happy-path tests.

Requires:
  * a running, seeded Sewa Tracker server (default http://127.0.0.1:8000, override E2E_BASE_URL);
  * Playwright Chromium installed (`backend/.venv/bin/playwright install chromium`) plus OS libraries.

Run:
    E2E_BASE_URL=http://127.0.0.1:8000 backend/.venv/bin/pytest backend/tests/e2e -m e2e -v

Scope: public landing and tracking page, citizen login -> dashboard -> start a new
application (choose service and ward -> dynamic form appears), logout, staff login ->
dashboard and queue. Full workflow, payments and certificate issuance are covered by
the API test-suite (tests/test_workflow.py, test_payments_certificates.py).
"""
from __future__ import annotations

import os
import re

import pytest
from playwright.sync_api import Page, expect, sync_playwright

BASE_URL = os.environ.get("E2E_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
DEMO_PASSWORD = "SewaDemo#2026"

pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        except Exception as exc:  # noqa: BLE001
            pytest.skip(f"Chromium could not start (install browser + OS libraries): {str(exc)[:300]}")
        yield browser
        browser.close()


@pytest.fixture()
def page(browser):
    context = browser.new_context(locale="ne-NP", viewport={"width": 1280, "height": 900})
    page = context.new_page()
    page.set_default_timeout(15000)
    yield page
    context.close()


def login(page: Page, email: str) -> None:
    page.goto(f"{BASE_URL}/login")
    page.fill("#login-email", email)
    page.fill("#login-password", DEMO_PASSWORD)
    page.click("main form button[type=submit]")


def logout(page: Page) -> None:
    page.evaluate(
        """async () => {
            const csrf = (document.cookie.match(/sewa_csrf=([^;]+)/) || [])[1] || '';
            await fetch('/api/v1/auth/logout', {method: 'POST', credentials: 'include', headers: {'X-CSRF-Token': csrf}});
        }"""
    )
    page.goto(f"{BASE_URL}/login")
    page.wait_for_selector("#login-email")


def test_public_landing_and_track_page(page: Page) -> None:
    page.goto(f"{BASE_URL}/")
    expect(page.locator(".site-header")).to_be_visible()
    expect(page.locator("main h1")).to_be_visible()
    expect(page.locator(".service-card").first).to_be_visible()

    page.goto(f"{BASE_URL}/track")
    expect(page.locator("main h1")).to_be_visible()
    page.fill("main input[name=code], main #track-code, main input[type=text]", "W1-2083-999999-EN")
    page.click("main form button[type=submit]")
    expect(page.locator("main")).to_contain_text(re.compile("भेटिएन|not found|मिलेन", re.IGNORECASE))


def test_citizen_login_and_start_application(page: Page) -> None:
    login(page, "citizen@example.com")
    page.wait_for_url("**/dashboard")
    expect(page.locator("main h1")).to_be_visible()

    page.goto(f"{BASE_URL}/requests/new?service=1")
    page.wait_for_selector("[data-pick-service]")
    page.locator("[data-pick-service]").first.click()
    page.wait_for_function("() => { const s = document.querySelector('#wiz-ward'); return s && !s.disabled; }")
    ward = page.locator("#wiz-ward")
    if ward.locator("option").count() > 1:
        ward.select_option(index=1)
    page.click("[data-wizard-next]")
    # Dynamically rendered form fields for the service appear on the details step.
    page.wait_for_selector("[data-wizard-content] [data-field]", timeout=15000)
    expect(page.locator("[data-wizard-content] [data-field]").first).to_be_visible()


def test_staff_login_dashboard_and_queue(page: Page) -> None:
    login(page, "clerk@shivrajmun.gov.np")
    page.wait_for_url("**/staff")
    expect(page.locator("main h1")).to_be_visible()

    page.goto(f"{BASE_URL}/staff/queue")
    page.wait_for_selector("main .table-toolbar, main .data-table, main .empty", timeout=15000)
    expect(page.locator("main h1")).to_be_visible()


def test_citizen_logout_then_staff_login(page: Page) -> None:
    login(page, "citizen@example.com")
    page.wait_for_url("**/dashboard")
    logout(page)
    login(page, "clerk@shivrajmun.gov.np")
    page.wait_for_url("**/staff")
    expect(page.locator("main h1")).to_be_visible()
