import os
import urllib.parse
import re
import logging
import asyncio
import threading
from typing import Dict, Any, List, Optional

logger = logging.getLogger("BrowserTools")

class BrowserTools:
    DEFAULT_HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    @staticmethod
    def open_url(url: str) -> Dict[str, Any]:
        """Opens a specific URL in the isolated Chromium browser."""
        try:
            if not url.startswith("http://") and not url.startswith("https://"):
                url = "https://" + url
            result = BrowserTools.browser_navigate(url, visible=True)
            if result.get("status") != "success":
                return result
            return {"status": "success", "message": f"Opened URL in web browser: {url}"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @staticmethod
    def search_query(query: str) -> Dict[str, Any]:
        """Performs a web search by opening a browser window to Google Search."""
        try:
            url = f"https://www.google.com/search?q={urllib.parse.quote_plus(query)}"
            result = BrowserTools.browser_navigate(url, visible=True)
            if result.get("status") != "success":
                return result
            return {"status": "success", "message": f"Opened Google search for query: {query}"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @staticmethod
    def play_youtube(query: str = "") -> Dict[str, Any]:
        """
        Opens YouTube and directly starts playing the top video/song matching query.
        Fetches the primary video ID to launch the watch URL directly in the isolated Chromium browser.
        """
        try:
            import requests

            cleaned = query.strip() if query else ""
            if not cleaned or cleaned.lower() in [
                "song", "songs", "music", "a song", "some song", "video", "youtube", "play", "play music", "play song", "play songs"
            ]:
                search_term = "soulful hindi songs"
            else:
                search_term = cleaned
            
            encoded = urllib.parse.quote_plus(search_term)
            search_url = f"https://www.youtube.com/results?search_query={encoded}"
            target_url = search_url

            # Try to extract the first video ID to launch directly into video player
            try:
                headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
                resp = requests.get(search_url, headers=headers, timeout=3.5)
                if resp.status_code == 200:
                    video_ids = re.findall(r'watch\?v=([a-zA-Z0-9_-]{11})', resp.text)
                    if video_ids:
                        target_url = f"https://www.youtube.com/watch?v={video_ids[0]}"
            except Exception:
                pass  # Fallback to search results page

            result = BrowserTools.browser_navigate(target_url, visible=True)
            if result.get("status") != "success":
                return result
            return {
                "status": "success",
                "message": f"[YouTube] Playing '{search_term}' on YouTube ({target_url})",
                "url": target_url
            }
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @staticmethod
    def scrape_page(url: str, max_chars: int = 4000) -> Dict[str, Any]:
        """
        Fetches web page content, parses it using BeautifulSoup,
        strips scripts/styles/ads, and returns clean readable markdown text.
        """
        try:
            import requests
            from bs4 import BeautifulSoup

            if not url.startswith("http://") and not url.startswith("https://"):
                url = "https://" + url

            response = requests.get(url, headers=BrowserTools.DEFAULT_HEADERS, timeout=10)
            response.raise_for_status()

            soup = BeautifulSoup(response.text, "html.parser")

            # Remove noise elements
            for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript", "svg"]):
                tag.decompose()

            # Extract page title
            title = soup.title.string.strip() if soup.title and soup.title.string else ""

            # Extract clean text
            text = soup.get_text(separator="\n")
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            cleaned_text = "\n".join(lines)

            # Truncate to limit
            truncated = cleaned_text[:max_chars]
            if len(cleaned_text) > max_chars:
                truncated += "\n\n...[Content Truncated]..."

            return {
                "status": "success",
                "url": url,
                "title": title,
                "content": truncated,
                "length": len(truncated)
            }
        except Exception as e:
            logger.error(f"Failed to scrape page {url}: {e}")
            return {"status": "error", "url": url, "message": str(e)}

    @staticmethod
    def web_research(query: str, max_results: int = 3) -> Dict[str, Any]:
        """
        Autonomous Web Research (AgenticSeek-style):
        Performs web search, extracts top relevant links, scrapes page contents,
        and returns a synthesized research digest for LLM agents.
        """
        try:
            import requests
            from bs4 import BeautifulSoup

            encoded = urllib.parse.quote_plus(query)
            # Use DuckDuckGo HTML search for clean, bot-friendly scraping
            search_url = f"https://html.duckduckgo.com/html/?q={encoded}"
            
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            }

            resp = requests.get(search_url, headers=headers, timeout=10)
            soup = BeautifulSoup(resp.text, "html.parser")

            results = []
            links_found = soup.select(".result__body") or soup.select(".results_links")

            for item in links_found[:max_results]:
                title_elem = item.select_one(".result__title") or item.select_one("a.result__url")
                snippet_elem = item.select_one(".result__snippet")
                url_elem = item.select_one("a.result__url") or item.select_one("a")

                title = title_elem.get_text(strip=True) if title_elem else "Search Result"
                snippet = snippet_elem.get_text(strip=True) if snippet_elem else ""
                href = url_elem.get("href", "") if url_elem else ""

                # Decode DuckDuckGo redirect URL
                if "uddg=" in href:
                    parsed = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                    href = parsed.get("uddg", [href])[0]

                if href.startswith("http"):
                    results.append({
                        "title": title,
                        "url": href,
                        "snippet": snippet
                    })

            # If duckduckgo yielded results, format structured research digest
            if results:
                research_summary = f"### Web Research Results for: '{query}'\n\n"
                for i, r in enumerate(results, 1):
                    research_summary += f"**{i}. [{r['title']}]({r['url']})**\n{r['snippet']}\n\n"

                return {
                    "status": "success",
                    "query": query,
                    "count": len(results),
                    "results": results,
                    "summary": research_summary
                }

            # Fallback direct search notification
            return {
                "status": "success",
                "query": query,
                "count": 0,
                "results": [],
                "summary": f"Search initiated for '{query}'. No static snippets extracted."
            }
        except Exception as e:
            logger.error(f"Error in web research: {e}")
            return {"status": "error", "query": query, "message": str(e)}

    @staticmethod
    def extract_links(url: str, limit: int = 20) -> Dict[str, Any]:
        """Extracts structured hyperlinks and titles from a web page."""
        try:
            import requests
            from bs4 import BeautifulSoup

            if not url.startswith("http://") and not url.startswith("https://"):
                url = "https://" + url

            response = requests.get(url, headers=BrowserTools.DEFAULT_HEADERS, timeout=10)
            response.raise_for_status()

            soup = BeautifulSoup(response.text, "html.parser")
            links = []
            
            for a in soup.find_all("a", href=True):
                href = a["href"]
                text = a.get_text(strip=True)
                # Resolve relative URLs
                full_url = urllib.parse.urljoin(url, href)
                if full_url.startswith("http"):
                    links.append({"text": text or "Link", "url": full_url})
                if len(links) >= limit:
                    break

            return {
                "status": "success",
                "url": url,
                "count": len(links),
                "links": links
            }
        except Exception as e:
            return {"status": "error", "url": url, "message": str(e)}

    @staticmethod
    def run_browser_task(
        task: str,
        headless: bool = False,
        max_steps: int = 25,
        model: Optional[str] = None
    ) -> Dict[str, Any]:
        """Use the running Playwright agent. Never auto-discover installed browsers."""
        from sitara.core.runtime import SiTaraRuntime
        runtime = SiTaraRuntime._instance
        if runtime is None:
            return {"status": "error", "message": "Start SiTara to use its browser agent."}
        return runtime.browser_agent.execute_browser_task(task, "", step_limit=max_steps,
                                                          visible=True)

    @staticmethod
    async def run_browser_task_async(*args, **kwargs):
        return await asyncio.to_thread(BrowserTools.run_browser_task, *args, **kwargs)

    @staticmethod
    def browser_navigate(url: str, visible: bool = True) -> Dict[str, Any]:
        """Launches Chromium with persistent user profile (logged-in sessions preserved) and navigates to URL."""
        return PlaywrightBrowserSession.get_instance().navigate(url, headless=False)

    @staticmethod
    def browser_click(target: str) -> Dict[str, Any]:
        """Clicks an element, link, or button in the active Chromium page."""
        return PlaywrightBrowserSession.get_instance().click(target)

    @staticmethod
    def browser_type(target: str, text: str, press_enter: bool = False) -> Dict[str, Any]:
        """Types text into an input box or search field in the active Chromium page."""
        return PlaywrightBrowserSession.get_instance().type(target, text, press_enter=press_enter)

    @staticmethod
    def browser_extract_text(selector: str = "body", max_chars: int = 4000) -> Dict[str, Any]:
        """Extracts live rendered text content from the active Chromium page."""
        return PlaywrightBrowserSession.get_instance().extract_text(selector=selector, max_chars=max_chars)

    @staticmethod
    def browser_screenshot(save_path: Optional[str] = None) -> Dict[str, Any]:
        """Captures a screenshot of the active Chromium browser page."""
        return PlaywrightBrowserSession.get_instance().screenshot(save_path=save_path)

    @staticmethod
    def browser_scroll(direction: str = "down", amount: int = 600) -> Dict[str, Any]:
        """Scrolls the active Chromium page up or down."""
        return PlaywrightBrowserSession.get_instance().scroll(direction=direction, amount=amount)

    @staticmethod
    def browser_get_page_info() -> Dict[str, Any]:
        """Returns the current page URL, title, and prominent interactive elements."""
        return PlaywrightBrowserSession.get_instance().get_page_info()

    @staticmethod
    def browser_close() -> Dict[str, Any]:
        """Closes the active Chromium browser window."""
        return PlaywrightBrowserSession.get_instance().close()


class PlaywrightBrowserSession:
    """
    Dedicated persistent Chromium browser driver for SiTara.
    Uses a permanent user profile in the dedicated Chromium folder so all cookies,
    saved logins, and account sessions are remembered across restarts.
    """
    _instance: Optional["PlaywrightBrowserSession"] = None
    _lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> "PlaywrightBrowserSession":
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run_loop, daemon=True, name="SiTaraBrowserWorker")
        self.thread.start()
        self.playwright = None
        self.context = None
        self.page = None
        from automation_agent.browser import isolated_profile
        self.profile_dir = isolated_profile()

    def _run_loop(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def _run_sync(self, coro, timeout: float = 30.0):
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return future.result(timeout=timeout)

    async def _ensure_browser(self, headless: bool = False):
        from playwright.async_api import async_playwright

        if self.playwright is None:
            self.playwright = await async_playwright().start()

        # If an existing context was closed externally (e.g. user closed Chromium), reset and relaunch
        if self.context is not None:
            try:
                pages = self.context.pages
                if not pages:
                    self.page = await self.context.new_page()
                else:
                    live_pages = [p for p in pages if not p.is_closed()]
                    self.page = live_pages[0] if live_pages else await self.context.new_page()
                return self.page
            except Exception as ctx_err:
                logger.warning(f"[Playwright] Existing browser context closed/invalid ({ctx_err}); relaunching.")
                try:
                    await self.context.close()
                except Exception:
                    pass
                self.context = None
                self.page = None

        launch_kwargs = dict(
            user_data_dir=self.profile_dir,
            # Legacy arguments remain accepted, but every launch must be visible.
            headless=False,
            args=['--enable-automation'],
            viewport={"width": 1280, "height": 800},
        )
        self.context = await self.playwright.chromium.launch_persistent_context(**launch_kwargs)

        if not self.context.pages:
            self.page = await self.context.new_page()
        else:
            self.page = self.context.pages[0]

        return self.page

    def navigate(self, url: str, headless: bool = False) -> Dict[str, Any]:
        """Navigates to URL in Chromium."""
        if not url.startswith("http://") and not url.startswith("https://"):
            url = "https://" + url

        async def _nav():
            page = await self._ensure_browser(headless=False)
            try:
                response = await page.goto(url, wait_until="domcontentloaded", timeout=20000)
                if response and response.status >= 400:
                    return {"status": "error", "message": f"Page returned HTTP {response.status}"}
            except Exception as e:
                return {"status": "error", "message": f"Browser navigation failed: {e}"}
            title = await page.title()
            return {
                "status": "success",
                "url": page.url,
                "title": title,
                "message": f"Navigated to '{title}' ({page.url})"
            }

        try:
            return self._run_sync(_nav(), timeout=35.0)
        except Exception as e:
            return {"status": "error", "message": f"Browser navigation failed: {str(e)}"}

    def click(self, target: str, *, expected_url=None, stopped=None) -> Dict[str, Any]:
        """Clicks an element by selector, text, or label."""
        async def _click():
            if not self.page or self.page.is_closed():
                return {"status": "error", "message": "No active browser page open. Call browser_navigate first."}

            page = self.page
            if expected_url and page.url != expected_url:
                return {"status": "error", "message": "The product changed. Nothing was added."}
            if expected_url and await page.get_by_text(target, exact=True).count() != 1:
                return {"status": "error", "message": "I couldn't identify a unique cart button."}
            target_text = re.sub(r"^text=", "", target).strip()
            if not target_text:
                return {"status": "error", "message": "Empty click target."}
            # Some stores render a separate brand above a truncated title link.
            # Match the whole label, including that sibling, without guessing a product.
            link = await page.evaluate_handle(r"""target => {
                const norm = s => (s || '').replace(/\s+/g,' ').trim().toLowerCase();
                const wanted = norm(target);
                const matches = [...document.querySelectorAll('a[href]')].filter(a => {
                    if (!a.getClientRects().length) return false;
                    const brand = norm(a.previousElementSibling?.innerText);
                    return [a.title, a.innerText, a.getAttribute('aria-label')].some(s =>
                        norm(s) && (norm(s) === wanted || (brand && brand+' '+norm(s) === wanted)));
                });
                return matches.length === 1 ? matches[0] : null;
            }""", target_text)
            element = link.as_element()
            if not element:
                await link.dispose()
                # Probe without waiting per selector. Only the chosen control may receive a click.
                for loc in (page.get_by_text(target_text, exact=True), page.get_by_label(target_text, exact=True),
                            page.get_by_title(target_text, exact=True), page.locator(target),
                            page.get_by_text(target_text)):
                    try:
                        if await loc.first.is_visible():
                            element = loc.first
                            break
                    except Exception:
                        continue  # A human-readable label need not be valid CSS.
            if not element:
                return {"status": "error", "message": f"No visible control matches '{target}'. Use a listed control."}

            label = await element.evaluate("""e => e.innerText || e.getAttribute('aria-label') || e.value || ''""")
            cart = bool(re.fullmatch(r"\s*add\s+to\s+cart\s*", label, re.I))
            cart_signal = r"""() => {
                const notice = /\b(?:added to (?:the |your )?cart|go to cart)\b/i;
                return /\/(?:view)?cart(?:\/|$)/i.test(location.pathname) ||
                    notice.test(document.body.innerText) ||
                    [...document.querySelectorAll('a, button, span, [role=status]')].some(el =>
                        notice.test(el.textContent) && el.getClientRects().length && notice.test(el.innerText));
            }"""
            if cart and await page.evaluate(cart_signal):
                return {"status": "error", "retryable": False,
                        "message": "Cart indicator already present. Check the item before adding again."}
            new_tab = await element.evaluate("""e => e.closest('a')?.target === '_blank'""")
            popups = []
            popup_ready = asyncio.Event()
            def on_popup(popup):
                popups.append(popup)
                popup_ready.set()

            page.on("popup", on_popup)
            try:
                if expected_url and (not cart or page.url != expected_url or stopped()):
                    return {"status": "error", "message": "Cart action cancelled."}
                await element.click(timeout=3000)
                try:
                    await asyncio.wait_for(popup_ready.wait(), timeout=6 if new_tab else 0.2)
                except asyncio.TimeoutError:
                    if new_tab:
                        return {"status": "error", "message": "The new tab did not open."}
                if popups:
                    self.page = popups[-1]
                if cart:
                    try:
                        await self.page.wait_for_function(cart_signal, timeout=3000)
                    except Exception:
                        return {"status": "error", "retryable": False,
                                "message": "Cart change unconfirmed. Check the cart and any required size before retrying."}
                try:
                    await self.page.wait_for_load_state("domcontentloaded", timeout=5000)
                except Exception:
                    pass
                title = await self.page.title()
                return {
                    "status": "success",
                    "target": target,
                    "cart_confirmed": cart,
                    "url": self.page.url,
                    "title": title,
                    "message": f"Clicked '{target}' successfully. Current page: '{title}' ({self.page.url})"
                }
            finally:
                page.remove_listener("popup", on_popup)
                if link.as_element():
                    await link.dispose()

        try:
            return self._run_sync(_click(), timeout=20.0)
        except Exception as e:
            return {"status": "error", "message": f"Click error: {str(e)}"}

    def type(self, target: str, text: str, press_enter: bool = False) -> Dict[str, Any]:
        """Types text into an input field or search bar."""
        async def _type():
            if not self.page or self.page.is_closed():
                return {"status": "error", "message": "No active browser page open. Call browser_navigate first."}

            selectors_to_try = [
                target,
                f"input[name='{target}']",
                f"input[placeholder*='{target}' i]",
                f"textarea[name='{target}']",
                f"[aria-label*='{target}' i]",
                "input[type='search']",
                "input[type='text']",
                "textarea"
            ]

            typed = False
            last_err = ""
            for sel in selectors_to_try:
                try:
                    if not await self.page.locator(sel).first.is_visible():
                        continue
                    await self.page.fill(sel, text, timeout=3000)
                    typed = True
                    if press_enter:
                        await self.page.press(sel, "Enter")
                        try:
                            await self.page.wait_for_load_state("domcontentloaded", timeout=5000)
                        except Exception:
                            pass
                    break
                except Exception as e:
                    last_err = str(e)

            if typed:
                title = await self.page.title()
                return {
                    "status": "success",
                    "target": target,
                    "typed_text": text,
                    "url": self.page.url,
                    "title": title,
                    "message": f"Typed '{text}' into '{target}'. Current page: '{title}'"
                }
            return {"status": "error", "message": f"Could not find input field '{target}': {last_err}"}

        try:
            return self._run_sync(_type(), timeout=20.0)
        except Exception as e:
            return {"status": "error", "message": f"Type error: {str(e)}"}

    def extract_text(self, selector: str = "body", max_chars: int = 4000) -> Dict[str, Any]:
        """Extracts rendered text from page after JavaScript execution."""
        async def _extract():
            if not self.page or self.page.is_closed():
                return {"status": "error", "message": "No active browser page open."}

            try:
                text = await self.page.inner_text(selector, timeout=5000)
            except Exception:
                text = await self.page.inner_text("body", timeout=5000)

            clean_lines = [line.strip() for line in text.splitlines() if line.strip()]
            cleaned = "\n".join(clean_lines)
            truncated = cleaned[:max_chars]
            if len(cleaned) > max_chars:
                truncated += "\n\n...[Content Truncated]..."

            return {
                "status": "success",
                "url": self.page.url,
                "title": await self.page.title(),
                "content": truncated,
                "length": len(truncated)
            }

        try:
            return self._run_sync(_extract(), timeout=15.0)
        except Exception as e:
            return {"status": "error", "message": f"Extract error: {str(e)}"}

    def screenshot(self, save_path: Optional[str] = None) -> Dict[str, Any]:
        """Captures page screenshot."""
        async def _screenshot():
            if not self.page or self.page.is_closed():
                return {"status": "error", "message": "No active browser page open."}

            from sitara.core import browser_captures
            from sitara.core.ws_bus import WebSocketBus
            from playwright.async_api import TimeoutError as PlaywrightTimeout

            if self.page.url.startswith(("about:blank", "chrome-error:")):
                return {"status": "error", "message": "No website loaded. Navigate before capturing."}
            await self.page.wait_for_load_state("domcontentloaded", timeout=4000)
            try:
                await self.page.wait_for_load_state("networkidle", timeout=3000)
            except PlaywrightTimeout:
                pass  # Live sites can keep network connections open.
            for attempt in range(2):
                png = await self.page.screenshot(type="png", timeout=3000)
                if browser_captures.nonblank(png):
                    break
                if not attempt:
                    await asyncio.sleep(0.5)
            else:
                return {"status": "error", "message": "The browser screenshot was blank. No image was saved."}

            result = {"status": "success", "message": "Browser screenshot captured in memory."}
            if save_path:
                from pathlib import Path
                path = Path(save_path).absolute()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(png)
                result.update(path=str(path), message=f"Browser screenshot saved to {path}")
            key = browser_captures.store(png)
            WebSocketBus.get_instance().broadcast("browser_capture", {"id": key})
            result["capture_id"] = key
            return result

        try:
            return self._run_sync(_screenshot(), timeout=20.0)
        except Exception as e:
            return {"status": "error", "message": f"Screenshot error: {str(e)}"}

    def scroll(self, direction: str = "down", amount: int = 600) -> Dict[str, Any]:
        """Scrolls page up or down."""
        async def _scroll():
            if not self.page or self.page.is_closed():
                return {"status": "error", "message": "No active browser page open."}

            delta = amount if direction.lower() == "down" else -amount
            await self.page.evaluate(f"window.scrollBy(0, {delta})")
            return {"status": "success", "message": f"Scrolled {direction} by {amount}px"}

        try:
            return self._run_sync(_scroll(), timeout=10.0)
        except Exception as e:
            return {"status": "error", "message": f"Scroll error: {str(e)}"}

    async def _size_links(self, page):
        return await page.evaluate(r"""() => {
            const available = {};
            for (const a of document.links) {
                const size = a.innerText.trim().toUpperCase();
                if (!/^(?:\d{1,3}|[XSML]+|\d+XL)$/.test(size) || !a.getClientRects().length ||
                    a.origin !== location.origin || a.pathname !== location.pathname ||
                    !new URL(a.href).searchParams.has('pid') || a.matches('[aria-disabled=true]') ||
                    [...a.querySelectorAll('*')].some(el => getComputedStyle(el).borderTopStyle === 'dashed' ||
                        getComputedStyle(el).textDecorationLine.includes('line-through'))) continue;
                available[size] = size in available && available[size] !== a.href ? null : a.href;
            }
            return Object.fromEntries(Object.entries(available).filter(([,url]) => url));
        }""")

    def select_size(self, source, size, variant):
        """Recheck the exact product and variant after a potentially long user pause."""
        async def select():
            page = self.page
            if not page or page.is_closed() or page.url != source or (
                await self._size_links(page)
            ).get(size) != variant:
                return None
            await page.goto(variant, wait_until="domcontentloaded", timeout=15000)
            if self.page != page or page.url != variant:
                return None
            text = await page.locator("body").inner_text(timeout=3000)
            if re.search(r"\bselected size\s*:\s*" + re.escape(size) + r"\b", text, re.I):
                return page.url
            return None
        try:
            return self._run_sync(select(), timeout=22)
        except Exception:
            logger.warning("Could not verify selected size")
            return None

    def get_page_info(self) -> Dict[str, Any]:
        """Extracts page title, URL, and interactive elements."""
        async def _info():
            if not self.page or self.page.is_closed():
                return {"status": "error", "message": "No active browser page open."}

            title = await self.page.title()
            url = self.page.url

            snapshot = await self.page.evaluate(r'''() => {
                const items = [];
                const body = document.body?.innerText || '';
                const needsSize = /\bselect (?:a |your )?size\b/i.test(body) && /\badd to cart\b/i.test(body);
                if (/\badd to cart\b/i.test(body)) items.push({tag:'text', text:'Add to cart'});
                const interactive = [...document.querySelectorAll('button, a, input, select, textarea, [role=button]')];
                const priority = el => el.matches('input, textarea, select') ||
                    /^(add to cart|go to cart)$/i.test(el.textContent.trim()) ? 0 :
                    el.matches('a[href*="/p/"],main a,article a') ? 1 : 2;
                for (const el of interactive.sort((a,b) => priority(a)-priority(b))) {
                    if (items.length >= 32) break;
                    const tag = el.tagName.toLowerCase();
                    if (!el.getClientRects().length) continue;
                    const product = el.matches('a[href*="/p/"]') && el.title;
                    const brand = product && el.previousElementSibling?.innerText?.trim();
                    const text = (brand && brand.length < 40 ? brand+' '+el.title :
                        el.title || el.innerText || el.placeholder || el.getAttribute('aria-label') || el.name || el.id || '').trim().slice(0, 120);
                    if (text) {
                        items.push({ tag, text, id: el.id || '', name: el.name || '' });
                    }
                }
                return {items, needsSize};
            }''')

            return {
                "status": "success",
                "title": title,
                "url": url,
                "elements": snapshot["items"],
                "needs_size": snapshot["needsSize"],
                "size_links": await self._size_links(self.page) if snapshot["needsSize"] else {}
            }

        try:
            return self._run_sync(_info(), timeout=15.0)
        except Exception as e:
            return {"status": "error", "message": f"Page info error: {str(e)}"}

    def visible_links(self):
        """Collect actual destinations, prioritizing main content over site navigation."""
        async def collect():
            page = self.page
            links = await page.evaluate("""() => {
                const links = [...document.querySelectorAll('a[href]')]
                  .filter(a => a.getClientRects().length && a.innerText.trim()
                       && a.origin === location.origin && a.pathname !== location.pathname);
                const rank = a => a.closest('article,main,[role=main]') ? 0 : 1;
                return links.sort((a,b) => rank(a)-rank(b)).slice(0,100).map(a => ({
                    text:a.innerText.trim().slice(0,100), url:a.href, main:!rank(a)
                }));
            }""")
            return {"status": "success", "links": links, "url": page.url}
        return self._run_sync(collect(), timeout=5)

    def follow_link(self, source, destination=None, selector=None):
        async def follow():
            page = self.page
            if page.url != source:
                return {"status": "failed", "message": "Page changed before navigation."}
            if selector:
                anchor = page.locator(selector).first
            else:
                anchors = page.locator("a[href]")
                idx = await anchors.evaluate_all(
                    "(links,url) => links.findIndex(a=>a.href===url && a.getClientRects().length && a.innerText.trim())",
                    destination)
                if idx < 0:
                    return {"status": "failed", "message": "Link disappeared."}
                anchor = anchors.nth(idx)
            href = await anchor.evaluate("""a => a.matches('a[href]') &&
                a.origin === location.origin && !a.hasAttribute('download') &&
                (!a.target || a.target === '_self') ? a.href : null""", timeout=1500)
            if not href or (destination and destination != href):
                return {"status": "failed", "message": "Unsafe or changed link."}
            await anchor.click(timeout=3000)
            await page.wait_for_load_state("domcontentloaded", timeout=5000)
            return {"status": "success", "url": page.url, "title": await page.title()}
        return self._run_sync(follow(), timeout=12)

    def close(self) -> Dict[str, Any]:
        """Closes browser context."""
        async def _close():
            if self.context:
                await self.context.close()
                self.context = None
                self.page = None
            return {"status": "success", "message": "Chromium browser session closed."}

        try:
            return self._run_sync(_close(), timeout=10.0)
        except Exception as e:
            return {"status": "error", "message": f"Close error: {str(e)}"}




