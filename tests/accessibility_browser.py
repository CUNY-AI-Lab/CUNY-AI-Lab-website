"""Check rendered WCAG A/AA rules; keyboard journeys live in the page suites.

This is not a WCAG certification. Identity, analytics and Turnstile are outside
the static-site boundary and are disabled here; no live application is sent.
"""

import json
import os
import re
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright
from models_page_browser import CATALOG, CATALOG_URL, expect_checked
from site_routes_test import Page as BuiltPage

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = os.environ.get("CAIL_TEST_BASE", "http://127.0.0.1:4321")


def check_accessibility(page: Page, label: str) -> None:
    page.add_script_tag(path=str(ROOT / "node_modules/axe-core/axe.min.js"))
    violations = page.evaluate("""async () => {
        const result = await axe.run({runOnly: {type: 'tag', values:
            ['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']}});
        return result.violations.map(v => ({rule: v.id, help: v.helpUrl,
            nodes: v.nodes.map(n => ({target: n.target, reason: n.failureSummary}))}));
    }""")
    assert not violations, f"{label}: {json.dumps(violations, indent=2)}"


def main() -> None:
    # The redirect checks cover forwarding pages. Scan the content this site serves.
    dist = ROOT / "dist"
    routes = []
    for path in sorted(dist.rglob("index.html")):
        document = BuiltPage(path)
        if document.noindex and document.refresh:
            continue
        routes.append("/" + path.relative_to(dist).as_posix().removesuffix("index.html"))
    assert routes, "Build the website before running browser checks"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            # Reduced motion also keeps scans out of intermediate fade-in frames.
            context = browser.new_context(reduced_motion="reduce")
            context.route("https://tools.ailab.gc.cuny.edu/**", lambda route: route.fulfill(status=401, body=""))
            context.route("https://www.googletagmanager.com/**", lambda route: route.abort())
            context.route("https://challenges.cloudflare.com/**", lambda route: route.abort())
            page = context.new_page()
            for width, paths in ((1440, routes), (390, ["/", "/tools/", "/models/", "/models/guide/", "/request-access/?kind=class", "/docs/api-keys/", "/research/", "/docs/sandbox/", "/docs/sandbox/system-prompts/", "/blog/", "/blog/cuny-login-sso/", "/subscribe/confirm/", "/subscribe/unsubscribe/"])):
                page.set_viewport_size({"width": width, "height": 1000})
                for path in paths:
                    page.goto(BASE_URL + path, wait_until="networkidle")
                    check_accessibility(page, f"{width}px {path}")
                print(f"PASS axe WCAG A/AA: {len(paths)} routes at {width}px", flush=True)
            for width in (1440, 390):
                page.set_viewport_size({"width": width, "height": 1000})
                page.goto(BASE_URL + "/", wait_until="domcontentloaded")
                if width < 1024:
                    page.get_by_role("button", name="Toggle navigation menu", exact=True).press("Enter")
                    page.get_by_role("button", name="Toggle About submenu", exact=True).press("Enter")
                else:
                    page.get_by_role("button", name="Show About submenu", exact=True).press("Enter")
                page.get_by_role("link", name="Research", exact=True).filter(visible=True).press("Enter")
                expect(page).to_have_url(BASE_URL + "/research/")
                expect(page.get_by_role("heading", level=1)).to_be_visible()
                expect(page.locator('main a[href="https://doi.org/10.1353/pla.2026.a994555"]')).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Research page overflows horizontally"
            print("PASS desktop/mobile keyboard navigation to Research and article link")
            context.route(CATALOG_URL, lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps(CATALOG)))
            page.goto(BASE_URL + "/models/", wait_until="domcontentloaded")
            expect_checked(page)
            for width in (1440, 390):
                page.set_viewport_size({"width": width, "height": 1000})
                check_accessibility(page, f"{width}px loaded model catalog")
                page.get_by_label("Model type", exact=True).select_option("text-generation")
                page.get_by_role("searchbox", name="Search models", exact=True).fill("deepseek")
                check_accessibility(page, f"{width}px filtered model catalog")
                page.get_by_role("searchbox", name="Search models", exact=True).fill("no-such-model")
                check_accessibility(page, f"{width}px no matching models")
                page.get_by_role("button", name="Clear filters", exact=True).click()
            page.goto(BASE_URL + "/models/?compare=deepseek-v3.2&compare=gpt-oss-120b&compare=whisper", wait_until="domcontentloaded")
            expect_checked(page)
            expect(page.locator("#compare-panel")).to_be_visible()
            for width in (1440, 390):
                page.set_viewport_size({"width": width, "height": 1000})
                check_accessibility(page, f"{width}px model comparison")
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Model comparison overflows horizontally"
            page.goto(BASE_URL + "/tools/", wait_until="networkidle")
            picker = page.get_by_label("Category", exact=True)
            # The default category was scanned with the route; scan every other one.
            categories = [value for value in picker.evaluate("select => Array.from(select.options, option => option.value)")
                          if value != picker.input_value()]
            assert categories, "The tools page has no other categories to scan"
            for category in categories:
                picker.select_option(category)
                check_accessibility(page, f"tools: {category}")
            print("PASS axe WCAG A/AA: loaded/filtered models and tool categories")
            page.goto(BASE_URL + "/docs/api-keys/", wait_until="networkidle")
            header_height = page.locator("header").bounding_box()["height"]
            # Every in-page link lands its target below the sticky header.
            anchors = page.locator('main a[href^="#"]')
            assert anchors.count() > 0, "The API guide has no in-page links"
            for anchor in anchors.all():
                fragment = anchor.get_attribute("href")
                anchor.press("Enter")
                expect(page).to_have_url(re.compile(re.escape(fragment) + "$"))
                target = page.locator(fragment).bounding_box()
                assert target and target["y"] >= header_height, f"{fragment} lands under the header"
            # Every example too wide for the screen scrolls from the keyboard.
            scrollable = [example for example in page.locator("article pre").all()
                          if example.evaluate("element => element.scrollWidth > element.clientWidth")]
            for example in scrollable:
                example.focus()
                example.press("ArrowRight")
                page.wait_for_function("document.activeElement.scrollLeft > 0")
            print(f"PASS unobscured navigation for {anchors.count()} in-page links and keyboard scroll for {len(scrollable)} wide API examples")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
