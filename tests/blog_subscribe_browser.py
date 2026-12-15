"""Browser contract tests for the blog email sign-up form.

The form ships disabled (`enabled: false` in src/data/blog-subscribe.json), so
the default build in dist/ must not contain it. The interactive tests run
against a separate preview build made with CAIL_BLOG_SUBSCRIBE_PREVIEW=1 and
served at CAIL_TEST_BASE. Turnstile and the subscription endpoint are mocked;
nothing leaves the browser.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, Route, expect, sync_playwright

from accessibility_browser import check_accessibility

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = os.environ.get("CAIL_TEST_BASE", "http://127.0.0.1:4322")
SETTINGS = json.loads((ROOT / "src/data/blog-subscribe.json").read_text())
SUBSCRIBE_URL = SETTINGS["subscribe_url"]
POST_PATH = "/blog/cuny-login-sso/"

# Records the render options and lets tests deliver a token explicitly.
TURNSTILE_SCRIPT = """
window.testTurnstileResets = 0;
window.turnstile = {
  render(container, options) {
    window.testTurnstileOptions = { sitekey: options.sitekey, action: options.action };
    window.testTurnstile = { solve(token) { options.callback(token); } };
    return 'test-widget';
  },
  reset() { window.testTurnstileResets += 1; }
};
"""


def assert_equal(actual: Any, expected: Any) -> None:
    assert actual == expected, f"expected {expected!r}, got {actual!r}"


def cors_headers() -> dict[str, str]:
    return {"access-control-allow-origin": BASE_URL, "vary": "Origin", "cache-control": "no-store"}


def mock_turnstile(page: Page) -> None:
    page.route(
        "https://challenges.cloudflare.com/**",
        lambda route: route.fulfill(status=200, content_type="application/javascript", body=TURNSTILE_SCRIPT),
    )


def mock_endpoint(page: Page, status: int, body: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Answer the endpoint; a None body aborts the request like a network failure."""
    payloads: list[dict[str, Any]] = []

    def respond(route: Route) -> None:
        if route.request.method == "OPTIONS":
            route.fulfill(status=204, headers={**cors_headers(), "access-control-allow-methods": "POST, OPTIONS",
                                               "access-control-allow-headers": "content-type"})
            return
        payloads.append(json.loads(route.request.post_data or "{}"))
        if body is None:
            route.abort()
            return
        route.fulfill(status=status, headers=cors_headers(), content_type="application/json", body=json.dumps(body))

    page.route(SUBSCRIBE_URL, respond)
    return payloads


def status(page: Page):
    return page.locator("#blog-subscribe-status")


def email_field(page: Page):
    return page.get_by_label("Email address", exact=True)


def open_form(page: Page, path: str = "/blog/") -> None:
    page.goto(BASE_URL + path, wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name=SETTINGS["heading"])).to_be_visible()
    email_field(page).focus()
    page.wait_for_function("window.testTurnstile !== undefined")


def solve(page: Page, token: str = "test-turnstile-token") -> None:
    page.evaluate("token => window.testTurnstile.solve(token)", token)


def submit(page: Page, address: str = "reader@example.edu") -> None:
    email_field(page).fill(address)
    solve(page)
    page.get_by_role("button", name="Subscribe", exact=True).click()


def test_default_build_ships_no_form() -> None:
    assert SETTINGS["enabled"] is False, "The form must stay disabled until email go-live"
    for built in (ROOT / "dist/blog/index.html", ROOT / f"dist{POST_PATH}index.html"):
        html = built.read_text()
        assert "blog-subscribe" not in html, f"{built} renders the disabled form"
        assert "challenges.cloudflare.com" not in html, f"{built} loads Turnstile"


def test_reading_does_not_load_turnstile(page: Page) -> None:
    requests: list[str] = []
    page.on("request", lambda request: requests.append(request.url))
    page.goto(BASE_URL + "/blog/", wait_until="networkidle")
    assert not [url for url in requests if "challenges.cloudflare.com" in url], requests


def test_success_sends_action_and_announces(page: Page) -> None:
    payloads = mock_endpoint(page, 202, {"status": "pending"})
    open_form(page)
    assert_equal(page.evaluate("window.testTurnstileOptions"),
                 {"sitekey": SETTINGS["turnstile_site_key"], "action": "blog_subscribe"})
    expect(status(page)).to_have_attribute("role", "status")
    expect(status(page)).to_have_attribute("aria-live", "polite")
    expect(email_field(page)).to_have_attribute("aria-describedby", "blog-subscribe-privacy")
    expect(page.locator("#blog-subscribe-privacy")).to_have_text(SETTINGS["privacy_note"])
    submit(page, "  Reader@Example.edu ")
    expect(status(page)).to_have_text(re.compile("Check your inbox"))
    assert_equal(payloads, [{"email": "Reader@Example.edu", "turnstileToken": "test-turnstile-token"}])
    expect(email_field(page)).to_have_value("")
    assert_equal(page.evaluate("window.testTurnstileResets"), 1)


def test_turnstile_rejection(page: Page) -> None:
    mock_endpoint(page, 403, {"error": {"code": "turnstile_failed"}})
    open_form(page)
    submit(page)
    expect(status(page)).to_have_text(re.compile("verification expired", re.I))
    expect(email_field(page)).to_have_value("reader@example.edu")
    assert_equal(page.evaluate("window.testTurnstileResets"), 1)


def test_rate_limited(page: Page) -> None:
    mock_endpoint(page, 429, {"error": {"code": "rate_limited"}})
    open_form(page)
    submit(page)
    expect(status(page)).to_have_text(re.compile("Too many sign-up attempts"))


def test_network_failure(page: Page) -> None:
    mock_endpoint(page, 0, None)
    open_form(page)
    submit(page)
    expect(status(page)).to_have_text(re.compile("could not be reached"))
    expect(page.get_by_role("button", name="Subscribe", exact=True)).to_be_enabled()


def test_unverified_or_invalid_submissions_do_not_post(page: Page) -> None:
    payloads = mock_endpoint(page, 202, {"status": "pending"})
    open_form(page)
    email_field(page).fill("not-an-email")
    solve(page)
    email_field(page).press("Enter")
    assert page.evaluate("document.querySelector('#blog-subscribe-email').matches(':invalid')")
    page.reload(wait_until="domcontentloaded")
    email_field(page).focus()
    page.wait_for_function("window.testTurnstile !== undefined")
    email_field(page).fill("reader@example.edu")
    email_field(page).press("Enter")
    expect(status(page)).to_have_text(re.compile("Verification is still running"))
    assert_equal(payloads, [])


def test_keyboard_only_submit(page: Page) -> None:
    payloads = mock_endpoint(page, 202, {"status": "pending"})
    page.goto(BASE_URL + POST_PATH, wait_until="domcontentloaded")
    for _ in range(200):
        page.keyboard.press("Tab")
        if page.evaluate("document.activeElement?.id") == "blog-subscribe-email":
            break
    else:
        raise AssertionError("Tab never reached the email field")
    page.wait_for_function("window.testTurnstile !== undefined")
    page.keyboard.type("keyboard@example.edu")
    solve(page)
    page.keyboard.press("Tab")
    assert_equal(page.evaluate("document.activeElement?.id"), "blog-subscribe-submit")
    page.keyboard.press("Enter")
    expect(status(page)).to_have_text(re.compile("Check your inbox"))
    assert_equal([payload["email"] for payload in payloads], ["keyboard@example.edu"])


def test_accessibility(page: Page) -> None:
    mock_endpoint(page, 429, {"error": {"code": "rate_limited"}})
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 1000})
        for path in ("/blog/", POST_PATH):
            open_form(page, path)
            check_accessibility(page, f"{width}px {path} sign-up form")
            submit(page)
            expect(status(page)).not_to_be_empty()
            check_accessibility(page, f"{width}px {path} sign-up status")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), f"{path} overflows at {width}px"


def main() -> None:
    test_default_build_ships_no_form()
    print("PASS test_default_build_ships_no_form")
    with sync_playwright() as playwright:
        browser = getattr(playwright, os.environ.get("CAIL_TEST_BROWSER", "chromium")).launch()
        try:
            for test in (
                test_reading_does_not_load_turnstile,
                test_success_sends_action_and_announces,
                test_turnstile_rejection,
                test_rate_limited,
                test_network_failure,
                test_unverified_or_invalid_submissions_do_not_post,
                test_keyboard_only_submit,
                test_accessibility,
            ):
                context = browser.new_context(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
                context.route("https://www.googletagmanager.com/**", lambda route: route.abort())
                page = context.new_page()
                mock_turnstile(page)
                errors: list[str] = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                test(page)
                assert_equal(errors, [])
                context.close()
                print(f"PASS {test.__name__}")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
