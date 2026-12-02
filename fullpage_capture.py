"""Capture a full webpage, including dashboards that scroll in containers."""

import argparse
import json
import os
import re
import sys
import uuid
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

MAX_HEIGHT = 16000  # Chromium can't reliably render images taller than ~16k px

# Finds whichever element actually scrolls (the document OR an inner
# container like <main> in an admin/dashboard layout) and returns it tagged.
FIND_SCROLLER_JS = """
() => {
  document.querySelectorAll('[data-fp-scroller]').forEach(e => e.removeAttribute('data-fp-scroller'));
  let best = document.scrollingElement || document.documentElement;
  let bestH = best.scrollHeight;
  for (const el of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(el);
    if (!/(auto|scroll|overlay)/.test(cs.overflowY)) continue;
    if (el.scrollHeight <= el.clientHeight + 20) continue;
    if (el.scrollHeight > bestH) { best = el; bestH = el.scrollHeight; }
  }
  best.setAttribute('data-fp-scroller', '1');
  return {tag: best.tagName, cls: String(best.className).slice(0, 60),
          scrollHeight: best.scrollHeight, clientHeight: best.clientHeight};
}
"""

SCROLL_STEP_JS = """
(step) => {
  const el = document.querySelector('[data-fp-scroller]');
  el.scrollTop += step;
  return {top: el.scrollTop, height: el.scrollHeight, view: el.clientHeight};
}
"""

# Last resort: let the scroll container and its parents grow to full height.
UNLOCK_JS = """
() => {
  let el = document.querySelector('[data-fp-scroller]');
  while (el && el !== document.documentElement) {
    el.style.setProperty('height', 'auto', 'important');
    el.style.setProperty('max-height', 'none', 'important');
    el.style.setProperty('overflow', 'visible', 'important');
    el = el.parentElement;
  }
  document.documentElement.style.setProperty('height', 'auto', 'important');
  document.documentElement.style.setProperty('overflow', 'visible', 'important');
  document.body.style.setProperty('height', 'auto', 'important');
  document.body.style.setProperty('overflow', 'visible', 'important');
}
"""


def settle(page, ms=10000):
    try:
        page.wait_for_load_state("networkidle", timeout=ms)
    except PlaywrightTimeoutError:
        return False
    return True


def scroll_through(page, step=500, pause_ms=150, max_steps=400, debug=False):
    """Scroll the real scroller top-to-bottom so lazy content loads."""
    info = page.evaluate(FIND_SCROLLER_JS)
    if debug:
        print("Scroller found:", info)
    for _ in range(max_steps):
        pos = page.evaluate(SCROLL_STEP_JS, step)
        page.wait_for_timeout(pause_ms)
        if pos["top"] + pos["view"] >= pos["height"] - 2:
            break
    page.wait_for_timeout(400)
    page.evaluate(
        "() => { document.querySelector('[data-fp-scroller]').scrollTop = 0; window.scrollTo(0, 0); }"
    )
    return page.evaluate(FIND_SCROLLER_JS)  # re-measure: lazy content may have grown it


def expand_to_full_height(page, width, debug=False):
    """Make the whole content visible at once; return the final page height."""
    info = page.evaluate(FIND_SCROLLER_JS)
    content_h = min(info["scrollHeight"], MAX_HEIGHT)

    # Step 1: grow the viewport. Fixes layouts built on 100vh.
    page.set_viewport_size({"width": width, "height": content_h})
    page.wait_for_timeout(800)

    # Step 2: if the container STILL scrolls internally, unlock it with CSS.
    info = page.evaluate(FIND_SCROLLER_JS)
    if info["scrollHeight"] > info["clientHeight"] + 20:
        if debug:
            print("Still scrolling internally, unlocking with CSS:", info)
        page.evaluate(UNLOCK_JS)
        page.wait_for_timeout(800)

    final_h = page.evaluate(
        "() => Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)"
    )
    if debug:
        print("Final page height:", final_h)
    return min(final_h, MAX_HEIGHT)


def default_name(url, fmt):
    slug = re.sub(r"^https?://", "", url)
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", slug).strip("_")[:80]
    return f"{slug}.{'jpg' if fmt == 'jpeg' else fmt}"


def validate_url(url):
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise argparse.ArgumentTypeError("URL must be an absolute http:// or https:// URL")
    return url


def positive_int(name, minimum, maximum):
    def parser(value):
        try:
            result = int(value)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(f"{name} must be an integer") from exc
        if not minimum <= result <= maximum:
            raise argparse.ArgumentTypeError(
                f"{name} must be between {minimum} and {maximum}"
            )
        return result

    return parser


def validate_auth(path):
    path = Path(path)
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"auth file does not exist: {path}")
    try:
        with path.open("r", encoding="utf-8") as handle:
            state = json.load(handle)
    except json.JSONDecodeError as exc:
        raise argparse.ArgumentTypeError(f"auth file is not valid JSON: {path}") from exc
    except OSError as exc:
        raise argparse.ArgumentTypeError(f"cannot read auth file: {exc}") from exc
    if not isinstance(state, dict):
        raise argparse.ArgumentTypeError("auth file must contain a Playwright storage-state object")
    return path


def capture(url, out, fmt="png", width=1280, height=800, timeout=90000,
            auth=None, debug=False):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    temp_suffix = ".jpg" if fmt == "jpeg" else f".{fmt}"
    temp_path = out.with_name(f".{out.stem}.{uuid.uuid4().hex}{temp_suffix}")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": width, "height": height},
                storage_state=str(auth) if auth else None,
            )
            page = context.new_page()
            response = page.goto(url, wait_until="domcontentloaded", timeout=timeout)
            if response is not None and response.status >= 400:
                raise RuntimeError(
                    f"page returned HTTP {response.status}: {url}"
                )

            settle(page, 15000)

            if page.url.rstrip("/") != url.rstrip("/"):
                print(
                    f"WARNING: asked for {url}\n"
                    f"         but ended up on {page.url}",
                    file=sys.stderr,
                )

            scroll_through(page, debug=debug)
            settle(page)
            total_h = expand_to_full_height(page, width, debug=debug)

            if fmt == "pdf":
                page.emulate_media(media="screen")
                page.pdf(
                    path=str(temp_path),
                    width=f"{width}px",
                    height=f"{total_h + 1}px",
                    print_background=True,
                )
            else:
                kwargs = {"path": str(temp_path), "full_page": True}
                if fmt == "jpeg":
                    kwargs.update(type="jpeg", quality=85)
                page.screenshot(**kwargs)

            os.replace(temp_path, out)
        finally:
            browser.close()
            if temp_path.exists():
                temp_path.unlink()
    return str(out)


def main():
    ap = argparse.ArgumentParser(description="Capture a full webpage as one file.")
    ap.add_argument("url", type=validate_url)
    ap.add_argument("-o", "--output")
    ap.add_argument("-f", "--format", choices=["png", "jpeg", "pdf"], default="png")
    ap.add_argument(
        "--width",
        type=positive_int("width", 320, 7680),
        default=1280,
        help="viewport width in px (320-7680)",
    )
    ap.add_argument(
        "--height",
        type=positive_int("height", 200, 16000),
        default=800,
        help="initial viewport height in px (200-16000)",
    )
    ap.add_argument(
        "--timeout",
        type=positive_int("timeout", 1000, 600000),
        default=90000,
        help="navigation timeout in milliseconds (1000-600000)",
    )
    ap.add_argument(
        "--auth",
        type=validate_auth,
        help="session file made by save_login.py",
    )
    ap.add_argument("--debug", action="store_true", help="print what the script detects")
    args = ap.parse_args()

    out = args.output or default_name(args.url, args.format)
    try:
        saved = capture(
            args.url,
            out,
            args.format,
            args.width,
            args.height,
            args.timeout,
            args.auth,
            args.debug,
        )
    except (RuntimeError, PlaywrightTimeoutError, OSError) as exc:
        ap.exit(1, f"Error: {exc}\n")
    print("Saved:", saved)


if __name__ == "__main__":
    main()