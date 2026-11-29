"""Copy every rendered API example, including clipboard denial and keyboard use."""

import os
import re
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


BASE_URL = os.environ.get("CAIL_TEST_BASE", "http://127.0.0.1:4321")
SCREENSHOTS = os.environ.get("CAIL_UI_SCREENSHOT_DIR")
ANNOUNCED = re.compile(r"\S")
COPY_BUTTON = "Copy code:"


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        examples = page.locator("article pre")
        blocks = page.locator("article [data-copy-code]")
        for width in [1280, 375]:
            page.set_viewport_size({"width": width, "height": 900})
            page.goto(f"{BASE_URL}/docs/api-keys/")
            expect(page.get_by_role("heading", level=1)).to_be_visible()
            count = examples.count()
            assert count > 0, "The API guide rendered no examples"
            # Every example sits in a copy block, so none is left without a button.
            expect(blocks.locator("pre")).to_have_count(count)
            for index in range(count):
                block = blocks.nth(index)
                expected = block.locator("pre code").text_content()
                assert expected and expected.strip(), f"Example {index} is empty"
                copy = block.get_by_role("button", name=COPY_BUTTON)
                expect(copy).to_be_visible()
                copy.press("Enter")
                expect(block.get_by_role("status")).to_have_text(ANNOUNCED)
                assert page.evaluate("navigator.clipboard.readText()") == expected, f"Example {index} copied the wrong text"
            copied = blocks.first.get_by_role("status").inner_text()
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            if SCREENSHOTS:
                page.locator('#setup-heading').scroll_into_view_if_needed()
                page.screenshot(path=str(Path(SCREENSHOTS) / f"api-docs-copy-{width}.png"))

        block = blocks.first
        status = block.get_by_role("status")
        code = block.locator("pre code").text_content()
        for unavailable in [False, True]:
            page.evaluate("""unavailable => {
                window.getSelection().removeAllRanges();
                if (unavailable) {
                    // Insecure contexts expose no Clipboard API at all.
                    delete Navigator.prototype.clipboard;
                } else {
                    Object.defineProperty(navigator.clipboard, 'writeText', {
                        value: () => Promise.reject(new DOMException('Blocked for test', 'NotAllowedError')),
                        configurable: true
                    });
                }
            }""", unavailable)
            block.get_by_role("button", name=COPY_BUTTON).click()
            # The fallback selects the code so the reader can copy it by hand.
            page.wait_for_function("code => window.getSelection().toString() === code", arg=code)
            expect(status).to_have_text(ANNOUNCED)
            expect(status).not_to_have_text(copied)
            assert page.evaluate("document.documentElement.scrollWidth") <= 375
        assert not errors, errors
        context.close()
        context = browser.new_context(java_script_enabled=False)
        page = context.new_page()
        page.goto(f"{BASE_URL}/docs/api-keys/")
        examples = page.locator("article pre")
        expect(examples).to_have_count(count)
        for index in range(count):
            expect(examples.nth(index)).to_be_visible()
            expect(examples.nth(index)).to_have_text(ANNOUNCED)
        expect(page.get_by_role("button", name=COPY_BUTTON)).to_have_count(0)
        browser.close()
    print(f"API documentation copy checks passed: {count} examples, keyboard, desktop/mobile, denial, unavailable clipboard, no JavaScript.")


if __name__ == "__main__":
    main()
