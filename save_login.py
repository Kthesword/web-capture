"""Log in once by hand and save a reusable Playwright session."""

import argparse
import os
import uuid
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


def validate_url(url):
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise argparse.ArgumentTypeError("URL must be an absolute http:// or https:// URL")
    return url


def main():
    ap = argparse.ArgumentParser(
        description="Log in manually and save a Playwright session."
    )
    ap.add_argument("login_url", type=validate_url)
    ap.add_argument("-o", "--output", default="auth.json")
    ap.add_argument(
        "--timeout",
        type=int,
        default=90000,
        help="page navigation timeout in milliseconds",
    )
    args = ap.parse_args()

    if args.timeout < 1000 or args.timeout > 600000:
        ap.error("timeout must be between 1000 and 600000 milliseconds")

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp_path = output.with_name(
        f".{output.stem}.{uuid.uuid4().hex}.tmp.json"
    )

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False)
            try:
                context = browser.new_context()
                page = context.new_page()
                try:
                    page.goto(
                        args.login_url,
                        wait_until="domcontentloaded",
                        timeout=args.timeout,
                    )
                except PlaywrightTimeoutError as exc:
                    raise RuntimeError("the login page did not load in time") from exc

                input("Log in in the browser window, then press Enter here... ")
                context.storage_state(path=str(temp_path))
                os.replace(temp_path, output)
            finally:
                browser.close()
    except KeyboardInterrupt:
        ap.exit(130, "\nCancelled.\n")
    except (RuntimeError, OSError) as exc:
        ap.exit(1, f"Error: {exc}\n")
    finally:
        if temp_path.exists():
            temp_path.unlink()

    print(f"Session saved to {output}")
    print("Keep this file private: anyone with it can act as you on that site.")


if __name__ == "__main__":
    main()