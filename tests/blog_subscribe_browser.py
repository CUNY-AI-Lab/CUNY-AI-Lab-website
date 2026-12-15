"""Browser contract tests for the blog email sign-up form.

The form is on (`enabled: true` in src/data/blog-subscribe.json); the default
build in dist/ must render it exactly when it is enabled, and never load
Turnstile in the page as built. The interactive tests run against a separate
preview build made with CAIL_BLOG_SUBSCRIBE_PREVIEW=1 (which forces the form on
whatever the setting) and served at CAIL_TEST_BASE. Turnstile and the subscription endpoints are mocked;
nothing leaves the browser.

Run (as CI does):
    bun run build
    CAIL_BLOG_SUBSCRIBE_PREVIEW=1 bun run build --outDir dist-subscribe
    python3 -m http.server 4322 --bind 127.0.0.1 --directory dist-subscribe &
    CAIL_TEST_BASE=http://127.0.0.1:4322 uv run --with playwright python tests/blog_subscribe_browser.py

The /subscribe/confirm/ and /subscribe/unsubscribe/ pages, which emailed links
open with the id and token in the fragment, are in both builds.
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


def mock_endpoint(page: Page, status: int, body: dict[str, Any] | None, url: str = SUBSCRIBE_URL) -> list[dict[str, Any]]:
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

    page.route(url, respond)
    return payloads


def status(page: Page):
    return page.locator("#blog-subscribe-status")


def email_field(page: Page):
    return page.get_by_label("Email address", exact=True)


def open_button(page: Page):
    return page.get_by_role("button", name="Subscribe by email", exact=True)


def dialog(page: Page):
    return page.locator("#blog-subscribe-dialog")


def open_dialog(page: Page) -> None:
    expect(dialog(page)).to_be_hidden()
    open_button(page).click()
    expect(page.get_by_role("dialog", name=SETTINGS["heading"])).to_be_visible()
    expect(email_field(page)).to_be_focused()
    page.wait_for_function("window.testTurnstile !== undefined")


def open_form(page: Page, path: str = "/blog/") -> None:
    page.goto(BASE_URL + path, wait_until="domcontentloaded")
    open_dialog(page)


def solve(page: Page, token: str = "test-turnstile-token") -> None:
    page.evaluate("token => window.testTurnstile.solve(token)", token)


def submit(page: Page, address: str = "reader@example.edu") -> None:
    email_field(page).fill(address)
    solve(page)
    page.get_by_role("button", name="Subscribe", exact=True).click()


def test_default_build_follows_setting() -> None:
    enabled = SETTINGS["enabled"] is True
    for built in (ROOT / "dist/blog/index.html", ROOT / f"dist{POST_PATH}index.html"):
        html = built.read_text()
        assert ("blog-subscribe" in html) is enabled, f"{built} does not match enabled={enabled}"
        assert '<script src="https://challenges.cloudflare.com' not in html, f"{built} loads Turnstile up front"
    # The link pages ship in every build; without an emailed link they only explain themselves.
    for path in ("subscribe/confirm", "subscribe/unsubscribe"):
        html = (ROOT / "dist" / path / "index.html").read_text()
        assert 'name="robots" content="noindex"' in html, f"{path} must be noindex"
        assert "googletagmanager" not in html, f"{path} must not load analytics"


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
    open_dialog(page)
    email_field(page).fill("reader@example.edu")
    email_field(page).press("Enter")
    expect(status(page)).to_have_text(re.compile("Verification is still running"))
    assert_equal(payloads, [])


def test_keyboard_only_submit(page: Page) -> None:
    payloads = mock_endpoint(page, 202, {"status": "pending"})
    page.goto(BASE_URL + POST_PATH, wait_until="domcontentloaded")
    tab_to_open_button(page)
    page.keyboard.press("Enter")
    assert_equal(page.evaluate("document.activeElement?.id"), "blog-subscribe-email")
    page.wait_for_function("window.testTurnstile !== undefined")
    page.keyboard.type("keyboard@example.edu")
    solve(page)
    page.keyboard.press("Tab")
    assert_equal(page.evaluate("document.activeElement?.id"), "blog-subscribe-submit")
    page.keyboard.press("Enter")
    expect(status(page)).to_have_text(re.compile("Check your inbox"))
    assert_equal([payload["email"] for payload in payloads], ["keyboard@example.edu"])


def tab_to_open_button(page: Page) -> None:
    for _ in range(200):
        page.keyboard.press("Tab")
        if page.evaluate("document.activeElement?.id") == "blog-subscribe-open":
            return
    raise AssertionError("Tab never reached the Subscribe by email button")


def test_dialog_opens_and_closes(page: Page) -> None:
    for path in ("/blog/", POST_PATH):
        page.goto(BASE_URL + path, wait_until="domcontentloaded")
        expect(open_button(page)).to_have_attribute("aria-haspopup", "dialog")
        expect(page.get_by_role("link", name="Subscribe via RSS")).to_have_attribute("href", "/rss.xml")
        # Escape closes it and returns focus to the button that opened it.
        tab_to_open_button(page)
        page.keyboard.press("Enter")
        expect(dialog(page)).to_be_visible()
        page.keyboard.press("Escape")
        expect(dialog(page)).to_be_hidden()
        expect(open_button(page)).to_be_focused()
        # The close button and a click on the backdrop close it too.
        open_button(page).click()
        page.get_by_role("button", name="Close", exact=True).click()
        expect(dialog(page)).to_be_hidden()
        open_button(page).click()
        expect(dialog(page)).to_be_visible()
        page.mouse.click(5, 5)
        expect(dialog(page)).to_be_hidden()


def test_privacy_details_by_keyboard(page: Page) -> None:
    page.goto(BASE_URL + POST_PATH, wait_until="domcontentloaded")
    tab_to_open_button(page)
    page.keyboard.press("Enter")
    details = page.locator("#blog-subscribe-privacy-details")
    summary = details.locator("summary")
    expect(summary).to_have_text(SETTINGS["privacy_summary"])
    expect(details.locator("li").first).to_be_hidden()
    for _ in range(200):
        page.keyboard.press("Tab")
        if page.evaluate("document.activeElement?.tagName") == "SUMMARY":
            break
    else:
        raise AssertionError("Tab never reached the privacy disclosure")
    page.keyboard.press("Enter")
    expect(details).to_have_attribute("open", "")
    items = details.locator("li")
    assert_equal(items.all_inner_texts(), [*SETTINGS["privacy_details"], f"Questions: {SETTINGS['privacy_contact']}"])
    expect(details.get_by_role("link", name=SETTINGS["privacy_contact"])).to_have_attribute(
        "href", f"mailto:{SETTINGS['privacy_contact']}")
    page.keyboard.press("Tab")
    assert_equal(page.evaluate("document.activeElement?.getAttribute('href')"), f"mailto:{SETTINGS['privacy_contact']}")
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Space")
    expect(details).not_to_have_attribute("open", "")
    check_accessibility(page, "post page with the privacy disclosure")


LINK_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"
LINK_TOKEN = "Ab3_-" + "x" * 38
LINK_PAGES = {
    "confirm": ("/subscribe/confirm/", SETTINGS["confirm_url"], "Confirm subscription"),
    "unsubscribe": ("/subscribe/unsubscribe/", SETTINGS["unsubscribe_url"], "Unsubscribe"),
}


def open_link(page: Page, action: str, fragment: str | None = None) -> None:
    path = LINK_PAGES[action][0]
    suffix = f"#id={LINK_ID}&token={LINK_TOKEN}" if fragment is None else fragment
    page.goto(BASE_URL + path + suffix, wait_until="domcontentloaded")


def link_button(page: Page, action: str):
    return page.get_by_role("button", name=LINK_PAGES[action][2], exact=True)


def link_status(page: Page):
    return page.locator("#subscribe-link-status")


def test_link_pages_do_nothing_until_asked(page: Page) -> None:
    requests: list[str] = []
    page.on("request", lambda request: requests.append(request.url))
    for action, (path, url, _) in LINK_PAGES.items():
        payloads = mock_endpoint(page, 200, {"status": "x"}, url)
        open_link(page, action)
        page.wait_for_load_state("networkidle")
        expect(link_button(page, action)).to_be_visible()
        expect(page.locator("#subscribe-link-missing")).to_be_hidden()
        assert_equal(payloads, [])
        assert page.locator('meta[name="robots"][content="noindex"]').count() == 1, f"{path} is indexable"
    assert not [url for url in requests if "googletagmanager" in url or "workers.dev" in url], requests


def test_link_pages_succeed(page: Page) -> None:
    messages = {"confirm": "You are subscribed", "unsubscribe": "You are unsubscribed"}
    for action, (_, url, _) in LINK_PAGES.items():
        payloads = mock_endpoint(page, 200, {"status": "confirmed" if action == "confirm" else "unsubscribed"}, url)
        open_link(page, action)
        expect(link_status(page)).to_have_attribute("role", "status")
        link_button(page, action).click()
        expect(link_status(page)).to_have_text(re.compile(messages[action]))
        assert_equal(payloads, [{"id": LINK_ID, "token": LINK_TOKEN}])
        expect(link_button(page, action)).to_be_hidden()
        assert_equal(page.evaluate("document.activeElement?.id"), "subscribe-link-status")
        check_accessibility(page, f"{action} page after success")


def test_link_pages_invalid_link(page: Page) -> None:
    mock_endpoint(page, 404, {"error": {"code": "invalid_link"}}, SETTINGS["confirm_url"])
    open_link(page, "confirm")
    link_button(page, "confirm").click()
    expect(link_status(page)).to_have_text(re.compile("no longer valid"))
    expect(link_button(page, "confirm")).to_be_hidden()


def test_link_pages_network_failure_can_retry(page: Page) -> None:
    payloads = mock_endpoint(page, 0, None, SETTINGS["unsubscribe_url"])
    open_link(page, "unsubscribe")
    link_button(page, "unsubscribe").click()
    expect(link_status(page)).to_have_text(re.compile("could not be reached"))
    expect(link_button(page, "unsubscribe")).to_be_enabled()
    page.unroute(SETTINGS["unsubscribe_url"])
    retried = mock_endpoint(page, 200, {"status": "unsubscribed"}, SETTINGS["unsubscribe_url"])
    link_button(page, "unsubscribe").click()
    expect(link_status(page)).to_have_text(re.compile("You are unsubscribed"))
    assert_equal(len(payloads) + len(retried), 2)


def test_link_pages_missing_or_malformed_fragment(page: Page) -> None:
    for fragment in ("", "#id=abc", f"#id={LINK_ID}&token=has%20space", "#token=only"):
        payloads = mock_endpoint(page, 200, {"status": "confirmed"}, SETTINGS["confirm_url"])
        open_link(page, "confirm", fragment)
        expect(page.locator("#subscribe-link-missing")).to_be_visible()
        expect(page.locator("#subscribe-link-missing").get_by_role("link", name=SETTINGS["privacy_contact"])).to_be_visible()
        expect(link_button(page, "confirm")).to_be_hidden()
        assert_equal(payloads, [])
    check_accessibility(page, "confirm page without a link")


def test_link_pages_by_keyboard(page: Page) -> None:
    payloads = mock_endpoint(page, 200, {"status": "confirmed"}, SETTINGS["confirm_url"])
    open_link(page, "confirm")
    for _ in range(200):
        page.keyboard.press("Tab")
        if page.evaluate("document.activeElement?.id") == "subscribe-link-button":
            break
    else:
        raise AssertionError("Tab never reached the confirm button")
    page.keyboard.press("Enter")
    expect(link_status(page)).to_have_text(re.compile("You are subscribed"))
    assert_equal(len(payloads), 1)


def test_link_pages_accessibility(page: Page) -> None:
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 1000})
        for action, (path, url, _) in LINK_PAGES.items():
            mock_endpoint(page, 503, {"error": {"code": "unavailable"}}, url)
            open_link(page, action)
            check_accessibility(page, f"{width}px {path}")
            link_button(page, action).click()
            expect(link_status(page)).to_have_text(re.compile("unavailable"))
            check_accessibility(page, f"{width}px {path} after a failure")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), f"{path} overflows at {width}px"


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
    test_default_build_follows_setting()
    print("PASS test_default_build_follows_setting")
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
                test_dialog_opens_and_closes,
                test_privacy_details_by_keyboard,
                test_accessibility,
                test_link_pages_do_nothing_until_asked,
                test_link_pages_succeed,
                test_link_pages_invalid_link,
                test_link_pages_network_failure_can_retry,
                test_link_pages_missing_or_malformed_fragment,
                test_link_pages_by_keyboard,
                test_link_pages_accessibility,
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
