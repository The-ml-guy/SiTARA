import os
from contextlib import ExitStack
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from .config import PROFILE


def isolated_profile():
    if os.name != "nt" or PROFILE.resolve() != PROFILE:
        raise RuntimeError("Expected a dedicated Windows profile without links or junctions")
    PROFILE.mkdir(exist_ok=True)
    return str(PROFILE)


class Browser:
    def __init__(self, *, login=False):
        self.login = login

    def __enter__(self):
        self.stack = ExitStack()
        try:
            profile = isolated_profile()
            pw = self.stack.enter_context(sync_playwright())
            self.context = pw.chromium.launch_persistent_context(
                user_data_dir=profile, headless=False, args=["--enable-automation"],
                viewport={"width": 1280, "height": 800}, accept_downloads=False)
            self.stack.callback(self.context.close)
            self._activate(self.context.pages[0] if self.context.pages else self.context.new_page())
            self.context.on("page", self._activate)
            self.context.set_default_timeout(15000)
            return self
        except BaseException:
            self.stack.close()
            raise

    def _activate(self, page):
        self._page = page

    @property
    def page(self):
        if self._page.is_closed():
            if not self.context.pages:
                raise RuntimeError("All pages closed")
            self._page = self.context.pages[-1]
        return self._page

    def __exit__(self, *args):
        self.stack.close()

    def navigate(self, url):
        if urlsplit(url).scheme not in ("https", "http"):
            raise ValueError("Use an HTTP or HTTPS URL")
        self.page.goto(url, wait_until="domcontentloaded")

    def wait(self, selector):
        self.page.locator(selector).first.wait_for(state="visible")

    def click(self, selector):
        self.page.locator(selector).click()

    def extract_text(self, selector="body"):
        return self.page.locator(selector).inner_text()

    def screenshot(self, path=None):
        return self.page.screenshot(type="png", path=path)

    def analyze_screen(self, prompt):
        from .llm_client import ask
        return ask(prompt, self.screenshot())

