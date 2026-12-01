"""Exercise the three documentation sets on a local static Worker only.

External requests are blocked. These checks open no application sessions and
send no forms, reports, credentials or model requests.
"""

import json
import os
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from playwright.sync_api import expect, sync_playwright
from accessibility_browser import check_accessibility

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = os.environ.get("CAIL_TEST_BASE", "http://127.0.0.1:4321")
GUIDES = ("sandbox", "stem-splitter", "systems-mapping")
APP_URLS = {
    "stem-splitter": "https://stem-splitter.ailab-452.workers.dev/",
    "systems-mapping": "https://systems-mapping.ailab-452.workers.dev/",
}
SOURCES = {
    "sandbox": (ROOT / "src/content/sandbox-docs", "*.md"),
    "stem-splitter": (ROOT / "src/content/tool-guides/stem-splitter", "*.html"),
    "systems-mapping": (ROOT / "src/content/tool-guides/systems-mapping", "*.html"),
}


class BuiltPage(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.ids = set()
        self.links = []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if "id" in attr:
            assert attr["id"] not in self.ids, f"Duplicate ID: {attr['id']}"
            self.ids.add(attr["id"])
        if tag == "a" and attr.get("href"):
            self.links.append(attr["href"])
        if tag == "img" and attr.get("src"):
            self.links.append(attr["src"])


def check_built_links(routes):
    pages = {}
    checked = set()
    for path in routes:
        document = BuiltPage((ROOT / "dist" / path.lstrip("/") / "index.html").read_text())
        for link in document.links:
            url = urlsplit(urljoin(BASE_URL + path, link))
            if url.netloc != urlsplit(BASE_URL).netloc:
                continue
            target = ROOT / "dist" / unquote(url.path).lstrip("/")
            if target.is_dir():
                target /= "index.html"
            assert target.is_file(), f"{path}: missing local target {link}"
            if url.fragment:
                target_page = pages.setdefault(target, BuiltPage(target.read_text()))
                # The Sandbox index redirects legacy article hashes.
                legacy = ROOT / "dist/docs/sandbox" / url.fragment / "index.html"
                legacy_redirect = url.path == "/docs/sandbox/" and legacy.is_file()
                assert unquote(url.fragment) in target_page.ids or legacy_redirect, f"{path}: missing fragment {link}"
            checked.add(url.geturl())
    print(f"PASS local documentation targets: {len(checked)} links and images", flush=True)


def check_source_articles(routes):
    # Each guide builds exactly the articles its source content defines, whatever their number.
    expected = set()
    for guide in GUIDES:
        folder, pattern = SOURCES[guide]
        articles = {file.stem for file in folder.glob(pattern)}
        assert "index" in articles, f"{guide}: no source landing article in {folder}"
        expected.update(f"/docs/{guide}/" if article == "index" else f"/docs/{guide}/{article}/"
                        for article in articles)
    assert set(routes) == expected, (
        f"Built articles differ from source: missing {sorted(expected - set(routes))}, "
        f"unexpected {sorted(set(routes) - expected)}")
    print(f"PASS every source article is built: {len(routes)} articles in {len(GUIDES)} guides", flush=True)


def check_docs_hub(page, width):
    page.set_viewport_size({"width": width, "height": 1000})
    response = page.goto(BASE_URL + "/resources/", wait_until="networkidle")
    assert response.status == 200
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    main = page.locator("main")
    docs_card = main.locator('a[href="/docs/"]')
    expect(docs_card).to_have_count(1)
    for destination in ("/sandbox-docs", "/docs/sandbox", "/docs/cail-pi", "/docs/api-keys"):
        expect(main.locator(f'a[href="{destination}"], a[href="{destination}/"]')).to_have_count(0)
    # Every card in the Resources data renders as a visible link to its address.
    cards = json.loads((ROOT / "src/data/resources.json").read_text())["cards"]
    assert any(card["url"] == "/docs/" for card in cards), "Resources data has no Docs card"
    for card in cards:
        link = main.locator(f'a[href="{card["url"]}"]')
        expect(link).to_have_count(1)
        expect(link.get_by_role("heading", name=card["title"], exact=True)).to_be_visible()

    docs_card.press("Enter")
    expect(page).to_have_url(BASE_URL + "/docs/")
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    check_accessibility(page, f"{width}px /docs/")
    for destination in ("/docs/sandbox/", "/docs/cail-pi/", "/docs/stem-splitter/",
                        "/docs/systems-mapping/", "/docs/api-keys/", "/models/guide/"):
        expect(main.locator(f'a[href="{destination}"]')).to_have_count(1)
        main.locator(f'a[href="{destination}"]').press("Enter")
        expect(page).to_have_url(BASE_URL + destination)
        main.locator('a[href="/docs/"]').press("Enter")
        expect(page).to_have_url(BASE_URL + "/docs/")
    print(f"PASS Resources Docs card, keyboard access and 6 hub links: {width}px", flush=True)


def check_moved_pages(routes):
    # Every article's old /<guide>-docs/ address has a page that forwards to it.
    for path in routes:
        guide, _, rest = path.removeprefix("/docs/").partition("/")
        moved = (ROOT / "dist" / f"{guide}-docs" / rest / "index.html").read_text()
        assert f'content="0;url={path}"' in moved, f"{guide}-docs/{rest}: does not forward to {path}"
        assert '<meta name="robots" content="noindex">' in moved, f"{guide}-docs/{rest}: indexable"
    sitemap = "".join(file.read_text() for file in (ROOT / "dist").glob("sitemap-*.xml"))
    for guide in GUIDES:
        assert f"/{guide}-docs/" not in sitemap, f"Sitemap lists the old {guide}-docs addresses"
    print(f"PASS moved pages: {len(routes)} old addresses forward to /docs/ and stay out of the sitemap", flush=True)


def main():
    assert urlsplit(BASE_URL).hostname in {"127.0.0.1", "localhost"}, "Docs tests require a local fixture server"
    routes = sorted("/" + str(file.relative_to(ROOT / "dist")).removesuffix("index.html")
                    for guide in GUIDES for file in (ROOT / "dist/docs" / guide).rglob("index.html"))
    check_source_articles(routes)
    check_built_links([*routes, "/resources/", "/docs/"])
    check_moved_pages(routes)
    screenshot_dir = os.environ.get("CAIL_DOCS_SCREENSHOTS")
    if screenshot_dir:
        Path(screenshot_dir).mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            context = browser.new_context(reduced_motion="reduce")
            origin = urlsplit(BASE_URL).netloc
            context.route("**/*", lambda route: route.continue_()
                          if urlsplit(route.request.url).netloc == origin else route.abort())
            page = context.new_page()
            page_errors = []
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            for width in (1440, 390):
                check_docs_hub(page, width)
            for width in (1440, 390):
                page.set_viewport_size({"width": width, "height": 1000})
                for path in routes:
                    response = page.goto(BASE_URL + path, wait_until="networkidle")
                    assert response.status == 200, f"{path}: HTTP {response.status}"
                    page.evaluate("document.fonts.ready")
                    expect(page.locator("h1")).to_have_count(1)
                    expect(page.locator("main")).to_have_count(1)
                    expect(page.locator('.docs-sidebar [aria-current="page"]')).to_have_attribute("href", path)
                    assert page.locator("#docs-menu").evaluate("element => element.open") == (width >= 768)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"{width}px overflow: {path}"
                    images = page.locator('.sandbox-content img')
                    for image in images.all():
                        image.evaluate("async element => { element.loading = 'eager'; await element.decode(); }")
                        assert image.evaluate("element => element.naturalWidth > 0"), f"Undecodable image: {path}"
                    check_accessibility(page, f"{width}px {path}")
                    if screenshot_dir and path in {f"/docs/{guide}/" for guide in GUIDES}:
                        page.screenshot(path=str(Path(screenshot_dir) / f"{path.strip('/').replace('/', '-')}-{width}.png"), full_page=True)
                    assert not page_errors, f"{path}: {json.dumps(page_errors)}"
                print(f"PASS rendered docs, images, navigation state and axe WCAG A/AA: {len(routes)} routes at {width}px", flush=True)

                page.goto(BASE_URL + "/docs/cail-pi/#install-heading")
                commands = page.locator("main [data-copy-code]")
                assert commands.count() > 0, "The Pi guide has no copyable commands"
                for step in commands.all():
                    copy = step.get_by_role("button", name="Copy code:")
                    expect(copy).to_be_visible()
                    button = copy.bounding_box()
                    command = step.locator("pre").bounding_box()
                    assert button and command
                    button_center = button["y"] + button["height"] / 2
                    command_center = command["y"] + command["height"] / 2
                    assert abs(button_center - command_center) <= 1, f"{width}px: Copy is outside the command row"
                    assert command["x"] + command["width"] <= button["x"] + 1, f"{width}px: Copy overlaps the command"
                print(f"PASS {commands.count()} Pi copy buttons beside their commands at {width}px", flush=True)

            for width in (1440, 390):
                page.set_viewport_size({"width": width, "height": 1000})
                for guide in GUIDES:
                    home = f"/docs/{guide}/"
                    page.goto(BASE_URL + home, wait_until="networkidle")
                    menu = page.locator("#docs-menu")
                    if width < 768:
                        menu.locator("summary").press("Enter")
                        expect(menu.locator("nav")).to_be_visible()
                    menu.get_by_role("link", name="Getting Started", exact=True).press("Enter")
                    expect(page).to_have_url(BASE_URL + home + "getting-started/")
                    if width < 768:
                        assert not menu.evaluate("element => element.open")
                        menu.locator("summary").press("Space")
                    if guide in APP_URLS:
                        expect(menu.get_by_role("link", name="Open the app", exact=True)).to_have_attribute("href", APP_URLS[guide])
                    destination = "stem-splitter" if guide == "sandbox" else "sandbox"
                    menu.locator(f'a[href="/docs/{destination}/"]').press("Enter")
                    expect(page).to_have_url(f"{BASE_URL}/docs/{destination}/")
                print(f"PASS keyboard article and cross-guide navigation: 3 guides at {width}px", flush=True)

            for path in routes:
                guide, _, rest = path.removeprefix("/docs/").partition("/")
                # "docs-menu" is a real anchor in all three document sets.
                suffix = "?source=course%20site#docs-menu"
                page.goto(f"{BASE_URL}/{guide}-docs/{rest}{suffix}", wait_until="commit")
                expect(page).to_have_url(BASE_URL + path + suffix)
            print(f"PASS browser redirects with query + anchor: {len(routes)} legacy URLs", flush=True)

            # Old addresses, including the original single-page app's hashes, still arrive.
            for old, new in (
                ("/sandbox-docs/?from=old#student-onboarding", "/docs/sandbox/student-onboarding/?from=old"),
                ("/sandbox-docs/?from=old#index", "/docs/sandbox/?from=old"),
                ("/sandbox-docs/?from=old#start-with-a-chat", "/docs/sandbox/?from=old#start-with-a-chat"),
                ("/sandbox-docs/models/", "/docs/sandbox/models/"),
                ("/stem-splitter-docs/mixer/", "/docs/stem-splitter/mixer/"),
                ("/systems-mapping-docs/", "/docs/systems-mapping/"),
                ("/systems-mapping-docs/levels/?from=old#top", "/docs/systems-mapping/levels/?from=old#top"),
            ):
                page.goto(BASE_URL + old)
                expect(page).to_have_url(BASE_URL + new)
            for missing_path in (f"{prefix}/not-a-guide/" for guide in GUIDES
                                 for prefix in (f"/docs/{guide}", f"/{guide}-docs")):
                missing = context.request.get(BASE_URL + missing_path)
                assert missing.status == 404, f"{missing_path} returned {missing.status}"
            print("PASS old docs addresses forward with their hash and query, and missing guides 404", flush=True)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
