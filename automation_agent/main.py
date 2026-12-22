"""From the repository root run python -m automation_agent.main --help."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .budget import Budget, BudgetExceeded
from .config import PROFILE, INPUT_RATE


def test_budget():
    with TemporaryDirectory() as tmp:
        ledger = Budget(Path(tmp) / "test.db", INPUT_RATE * 2)
        hold = ledger.reserve(2, 0)
        ledger.settle(hold, 1, 0)
        ledger.reserve(1, 0)
        try:
            ledger.reserve(1, 0)
        except BudgetExceeded:
            return
        raise AssertionError("Limit was not enforced")


def test_browser():
    from .browser import Browser
    with Browser() as browser:
        # Query our own Playwright child over its private pipe, never a TCP port.
        session = browser.context.new_cdp_session(browser.page)
        try:
            flags = session.send("Browser.getBrowserCommandLine")["arguments"]
        finally:
            session.detach()
        if any(arg.startswith("--headless") for arg in flags):
            raise RuntimeError("Expected a visible Chromium window")
        profiles = [arg for arg in flags if arg.startswith("--user-data-dir=")]
        if profiles != [f"--user-data-dir={PROFILE}"]:
            raise RuntimeError("Wrong browser profile")
        if any(arg.startswith("--remote-debugging-port") for arg in flags):
            raise RuntimeError("Unexpected remote debugging port")
        browser.page.set_content("<button onclick='this.textContent=42'>test</button>")
        browser.wait("button")
        browser.click("button")
        if browser.extract_text("button") != "42" or not browser.screenshot().startswith(b"\x89PNG"):
            raise RuntimeError("Browser action test failed")
        if not (PROFILE / "Default").is_dir():
            raise RuntimeError("Expected profile was not created")


def test_adc():
    from .llm_client import vertex, count
    with vertex() as client:
        count(client, "ADC verification")


def dry_run():
    failed = False
    for name, test in [("Budget", test_budget), ("Playwright Chromium", test_browser), ("Vertex ADC", test_adc)]:
        try:
            test()
            print("PASS", name)
        except Exception as exc:
            failed = True
            print("FAIL", name, type(exc).__name__, getattr(exc, "code", ""))
            if test is test_adc:
                print("Check ADC login, GOOGLE_CLOUD_PROJECT and Vertex AI permissions.")
            if test is test_browser:
                print("Install Playwright Chromium and ensure the dedicated profile is writable and idle.")
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description="Isolated Chromium and NSE assistant")
    mode = parser.add_mutually_exclusive_group(required=True)
    for name in ("login", "dry-run", "usage"):
        mode.add_argument("--" + name, action="store_true")
    mode.add_argument("--stock", metavar="SYMBOL")
    mode.add_argument("--url")
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--analyze", metavar="PROMPT")
    parser.add_argument("--wait", metavar="SELECTOR")
    parser.add_argument("--click", metavar="SELECTOR")
    parser.add_argument("--screenshot", metavar="FILE")
    args = parser.parse_args()
    if args.summary and not args.stock:
        parser.error("--summary requires --stock")
    if any((args.analyze, args.wait, args.click, args.screenshot)) and not args.url:
        parser.error("Page actions require --url")
    if args.dry_run:
        return dry_run()
    if args.usage:
        print(json.dumps(Budget().today(), indent=2))
    elif args.stock:
        from .stock_check import check_stock, summarize
        data = check_stock(args.stock)
        print(json.dumps(data, indent=2, allow_nan=False))
        if args.summary:
            print(summarize(data))
    else:
        from .browser import Browser
        with Browser(login=args.login) as browser:
            if args.login:
                input("Sign in manually in Chromium. Press Enter here to save and close. ")
                return
            browser.navigate(args.url)
            if args.wait:
                browser.wait(args.wait)
            if args.click:
                browser.click(args.click)
            if args.screenshot:
                browser.screenshot(args.screenshot)
            if args.analyze:
                print(browser.analyze_screen(args.analyze))
            elif not args.screenshot:
                print(browser.extract_text()[:4000])


if __name__ == "__main__":
    raise SystemExit(main())
