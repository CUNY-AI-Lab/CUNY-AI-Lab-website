"""Browser contract tests for the public tools page.

These checks exercise the rendered page so deep links, keyboard interaction,
and the basic tab-panel accessibility contract stay stable together.
"""

from __future__ import annotations

import os
import re
from typing import Any

from playwright.sync_api import Page, expect, sync_playwright


BASE_URL = os.environ.get("CAIL_TEST_BASE", "http://127.0.0.1:4321")
EXPECTED_PANELS = ["sandbox", "research", "media", "citations", "teaching"]


def assert_equal(actual: Any, expected: Any) -> None:
    assert actual == expected, f"expected {expected!r}, got {actual!r}"


def load_tools(page: Page, suffix: str = "") -> None:
    page.goto(f"{BASE_URL}/tools/{suffix}", wait_until="domcontentloaded")


def assert_selected_panel(page: Page, panel_id: str) -> None:
    # A hash-only goto is a same-document navigation; the page switches panels
    # in its hashchange handler, so wait for the state instead of sampling it.
    for candidate in EXPECTED_PANELS:
        panel = page.locator(f"#panel-{candidate}")
        if candidate == panel_id:
            expect(panel).to_be_visible()
        else:
            expect(panel).to_be_hidden()

    selected = page.locator(
        f'[role="tab"][aria-controls="panel-{panel_id}"][aria-selected="true"]'
    )
    expect(selected).to_have_count(1)
    expect(page.locator("#tool-category")).to_have_value(panel_id)


def test_navigation_is_deterministic(page: Page) -> None:
    load_tools(page)
    assert_selected_panel(page, "sandbox")

    load_tools(page, "#media")
    assert_selected_panel(page, "media")

    page.locator('.sidebar-row[data-panel="research"]').click()
    assert page.url.endswith("/tools/#research")
    assert_selected_panel(page, "research")

    # Sidebar order follows the deep-link inventory; tab names are checked against their panels below.
    sidebar_tabs = page.locator('.tools-sidebar [role="tab"]')
    assert_equal([tab.get_attribute("aria-controls") for tab in sidebar_tabs.all()],
                 [f"panel-{panel}" for panel in EXPECTED_PANELS])
    page.locator('.sidebar-row[data-panel="teaching"]').click()
    assert page.url.endswith("/tools/#teaching")
    assert_selected_panel(page, "teaching")

    load_tools(page, "#research")
    assert_selected_panel(page, "research")
    panel = page.locator("#panel-research")
    notebook = panel.get_by_role("link").filter(has=page.get_by_role("heading", name="CAIL Notebook", exact=True))
    expect(notebook).to_have_attribute("href", "https://tools.ailab.gc.cuny.edu/notebook/")
    expect(notebook).to_contain_text("Beta")
    expect(notebook).to_contain_text("CUNY Login")
    studio = panel.get_by_role("link").filter(has=page.get_by_role("heading", name="Agent Studio", exact=True))
    expect(studio).to_have_attribute("href", "https://tools.ailab.gc.cuny.edu/agent-studio/")

    load_tools(page, "#teaching")
    assert_selected_panel(page, "teaching")
    panel = page.locator("#panel-teaching")
    tools = (
        ("Stem Splitter", "https://tools.ailab.gc.cuny.edu/stem-splitter/"),
        ("Systems Mapping", "https://tools.ailab.gc.cuny.edu/systems-mapping/"),
    )
    for title, url in tools:
        card = panel.get_by_role("link").filter(has=page.get_by_role("heading", name=title, exact=True))
        expect(card).to_have_attribute("href", url)
        expect(card.locator("p")).to_have_text(re.compile(r"\S"))

    load_tools(page, "#citations")
    assert_selected_panel(page, "citations")
    panel = page.locator("#panel-citations")
    converter = panel.get_by_role("link").filter(has=page.get_by_role("heading", name="Bibliography Converter", exact=True))
    expect(converter).to_have_attribute("href", "https://tools.ailab.gc.cuny.edu/bibliography/")
    expect(converter).to_contain_text("CUNY Login")
    # The card and its download button name the same tagged release, whatever the version.
    plugin = panel.get_by_role("link").filter(has=page.get_by_role("heading", name="Zotero Metadata Assistant", exact=True))
    release = plugin.get_attribute("href") or ""
    tag = re.fullmatch(r"https://github\.com/CUNY-AI-Lab/zotero-autofill/releases/tag/(v\d+(?:\.\d+)*)", release)
    assert tag, f"Zotero Metadata Assistant links to {release!r}, not a tagged release"
    expect(panel.get_by_role("link", name=f"Download {tag.group(1)}", exact=True)).to_have_attribute("href", release)
    expect(panel.get_by_role("link", name="Installation guide", exact=True)).to_have_attribute(
        "href", "https://github.com/CUNY-AI-Lab/zotero-autofill#install"
    )
    disclosure = panel.get_by_role("link").filter(has=page.get_by_role("heading", name="AI Use Disclosure", exact=True))
    expect(disclosure).to_have_attribute("href", "https://tools.ailab.gc.cuny.edu/ai-disclosure/")
    site_studio = panel.get_by_role("link").filter(has=page.get_by_role("heading", name="Site Studio", exact=True))
    expect(site_studio).to_have_attribute("href", "https://tools.ailab.gc.cuny.edu/site-studio/")

    # Hashes of retired categories open the panel that now holds their tools.
    load_tools(page, "#working-with-ai")
    assert_selected_panel(page, "citations")

    load_tools(page, "#assistants")
    assert_selected_panel(page, "research")

    load_tools(page, "#arcade")
    assert_selected_panel(page, "teaching")
    panel = page.locator("#panel-teaching")
    arcade = panel.get_by_role("link", name="Inference Arcade", exact=True)
    expect(arcade).to_have_attribute("href", "/games/")
    expect(arcade).to_be_in_viewport()

    # The Dashboard left the tabs for the access band, so a fresh load of its old hash opens the Sandbox.
    page.goto("about:blank")
    load_tools(page, "#model-access")
    assert_selected_panel(page, "sandbox")
    keys = page.locator("#model-access")
    expect(keys).to_have_accessible_name("API keys and usage")
    expect(keys).to_have_attribute("href", "https://tools.ailab.gc.cuny.edu/model-access")
    expect(keys).to_be_in_viewport()
    expect(page.get_by_role("region", name="Access and account")).to_contain_text("API keys and usage")

    page.set_viewport_size({"width": 390, "height": 844})
    assert not page.locator(".tools-sidebar").is_visible()
    picker = page.locator("#tool-category")
    assert picker.is_visible()
    picker.select_option("teaching")
    assert page.url.endswith("/tools/#teaching")
    assert_selected_panel(page, "teaching")
    picker.select_option("citations")
    assert page.url.endswith("/tools/#citations")
    assert_selected_panel(page, "citations")


def test_arcade_gallery_matches_sandbox(page: Page) -> None:
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 900})
        frames = []
        for panel in ("sandbox", "arcade"):
            load_tools(page, f"#{panel}")
            # #arcade is an alias: the Arcade feature sits in the Teaching & Games panel.
            image = page.locator(f"#panel-{'teaching' if panel == 'arcade' else panel}").get_by_role("img")
            image.scroll_into_view_if_needed()
            expect(image).to_be_visible()
            if panel == "arcade":
                # The declared size reserves the right box: it must match the file served.
                expect(image).to_have_js_property("complete", True)
                expect(image).to_have_js_property("naturalWidth", int(image.get_attribute("width") or 0))
                expect(image).to_have_js_property("naturalHeight", int(image.get_attribute("height") or 0))
            frames.append(image.evaluate("""img => {
                const frame = img.parentElement;
                const bounds = frame.getBoundingClientRect();
                const actions = frame.previousElementSibling.getBoundingClientRect();
                const style = getComputedStyle(frame);
                return [bounds.left, bounds.width, bounds.top - actions.bottom,
                        style.border, style.borderRadius, style.boxShadow];
            }"""))
        assert frames[1][2] > 0
        assert_equal(frames[1], frames[0])


def test_games_redirect(page: Page) -> None:
    arcade = "https://tools.ailab.gc.cuny.edu/games/"
    for path in ("/games", "/games/"):
        response = page.request.get(f"{BASE_URL}{path}", max_redirects=0)
        assert_equal(response.status, 301)
        assert_equal(response.headers.get("location"), arcade)


def test_tabs_and_accessibility_contract(page: Page) -> None:
    load_tools(page)

    tablists = page.locator('[role="tablist"]')
    assert_equal(tablists.count(), 1)
    for index in range(tablists.count()):
        tablist = tablists.nth(index)
        tabs = tablist.locator('[role="tab"]')
        assert_equal(tabs.count(), len(EXPECTED_PANELS))
        assert_equal(tablist.locator('[role="tab"][aria-selected="true"]').count(), 1)
        assert_equal(tablist.locator('[role="tab"][tabindex="0"]').count(), 1)
        for tab_index in range(tabs.count()):
            tab = tabs.nth(tab_index)
            panel_id = tab.get_attribute("aria-controls")
            assert panel_id in {f"panel-{panel}" for panel in EXPECTED_PANELS}
            assert_equal(page.locator(f"#{panel_id}").get_attribute("role"), "tabpanel")
            # Each tab is named like the panel it opens.
            expect(tab).to_have_accessible_name(page.locator(f"#{panel_id}").get_attribute("aria-label") or "")

    panels = page.locator('[role="tabpanel"]')
    assert_equal(panels.count(), len(EXPECTED_PANELS))
    for index in range(panels.count()):
        panel = panels.nth(index)
        assert panel.get_attribute("aria-label")

    for svg_index in range(page.locator("svg").count()):
        assert_equal(page.locator("svg").nth(svg_index).get_attribute("aria-hidden"), "true")


def test_media_slider_accessibility(page: Page) -> None:
    load_tools(page, "#media")

    slides = page.locator('#panel-media img[id^="slide-"]')
    dots = page.locator(".slider-dot")
    count = slides.count()
    assert count > 1, "The media slider has no slides to move between"
    expect(dots).to_have_count(count)

    def assert_active_slide(active_index: int) -> None:
        for index in range(count):
            slide = page.locator(f"#slide-{index}")
            is_active = index == active_index
            assert_equal(slide.get_attribute("aria-hidden"), "false" if is_active else "true")
            opacity = slide.evaluate(
                "element => element.style.opacity || getComputedStyle(element).opacity"
            )
            assert_equal(opacity, "1" if is_active else "0")
            assert_equal(dots.nth(index).get_attribute("aria-pressed"), "true" if is_active else "false")

    assert_active_slide(0)
    for index in [*range(1, count), 0]:
        page.locator(f'.slider-dot[data-slide="{index}"]').click()
        assert_active_slide(index)


def test_mobile_initial_load_does_not_scroll(page: Page) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    load_tools(page)
    page.wait_for_load_state("networkidle")
    assert_equal(page.evaluate("window.scrollY"), 0)

    page.goto("about:blank")
    load_tools(page, "#media")
    page.wait_for_load_state("networkidle")
    assert_equal(page.evaluate("window.scrollY"), 0)

    # The picker sits directly above the panel, so choosing a category must not scroll either.
    picker = page.locator("#tool-category")
    picker.scroll_into_view_if_needed()
    position = page.evaluate("window.scrollY")
    picker.select_option("research")
    assert_selected_panel(page, "research")
    # Let a browser-initiated smooth scroll advance before measuring the viewport.
    page.evaluate(
        "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
    )
    assert_equal(page.evaluate("window.scrollY"), position)


def test_keyboard_tab_navigation(page: Page) -> None:
    load_tools(page)
    sidebar_tabs = page.locator('.tools-sidebar [role="tab"]')
    sidebar_tabs.nth(0).focus()
    sidebar_tabs.nth(0).press("ArrowDown")
    assert_equal(page.evaluate("document.activeElement?.dataset.panel"), EXPECTED_PANELS[1])
    assert_selected_panel(page, EXPECTED_PANELS[1])

    sidebar_tabs.nth(1).press("End")
    assert_equal(page.evaluate("document.activeElement?.dataset.panel"), EXPECTED_PANELS[-1])
    assert_selected_panel(page, EXPECTED_PANELS[-1])


def test_header_sign_in_link(page: Page) -> None:
    sign_in_url = "https://tools.ailab.gc.cuny.edu/welcome"
    load_tools(page)
    desktop_link = page.locator("header").get_by_role("link", name="Sign in")
    assert_equal(desktop_link.count(), 1)
    assert desktop_link.is_visible()
    assert_equal(desktop_link.get_attribute("href"), sign_in_url)
    assert desktop_link.get_attribute("target") is None

    page.set_viewport_size({"width": 390, "height": 844})
    page.locator("#mobile-menu-button").click()
    mobile_link = page.locator("#mobile-menu").get_by_role("link", name="Sign in")
    assert mobile_link.is_visible()
    assert_equal(mobile_link.get_attribute("href"), sign_in_url)


def test_navigation_disclosures_close_with_escape(page: Page) -> None:
    load_tools(page)
    toggle = page.get_by_role("button", name="Show About submenu")
    toggle.focus()
    toggle.press("Enter")
    team = page.locator("header").get_by_role("link", name="Team", exact=True)
    expect(team).to_be_visible()
    toggle.press("Tab")
    expect(team).to_be_focused()
    team.press("Escape")
    expect(team).to_be_hidden()
    expect(toggle).to_be_focused()
    expect(toggle).to_have_attribute("aria-expanded", "false")

    page.set_viewport_size({"width": 390, "height": 844})
    menu = page.get_by_role("button", name="Toggle navigation menu")
    menu.focus()
    indicator = menu.evaluate("e => ({style: getComputedStyle(e).outlineStyle, width: getComputedStyle(e).outlineWidth})")
    assert indicator["style"] != "none" and float(indicator["width"].removesuffix("px")) >= 2
    menu.press("Enter")
    home = page.get_by_role("navigation", name="Mobile navigation").get_by_role("link", name="Home", exact=True)
    menu.press("Tab")
    expect(home).to_be_focused()
    home.press("Escape")
    expect(home).to_be_hidden()
    expect(menu).to_be_focused()


def main() -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            tests = (
                test_navigation_is_deterministic,
                test_games_redirect,
                test_arcade_gallery_matches_sandbox,
                test_tabs_and_accessibility_contract,
                test_media_slider_accessibility,
                test_mobile_initial_load_does_not_scroll,
                test_keyboard_tab_navigation,
                test_header_sign_in_link,
                test_navigation_disclosures_close_with_escape,
            )
            for test in tests:
                context = browser.new_context(viewport={"width": 1440, "height": 1000})
                page = context.new_page()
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
