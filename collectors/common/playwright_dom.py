"""Read synthetic pages in an isolated browser context with no network requests."""

from contextlib import contextmanager


@contextmanager
def offline_page(channel=None):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel)
        try:
            context = browser.new_context(java_script_enabled=False, service_workers="block")
            try:
                context.route("**/*", lambda route: route.abort())
                page = context.new_page()
                page.set_default_timeout(5000)
                yield page
            finally:
                context.close()
        finally:
            browser.close()
