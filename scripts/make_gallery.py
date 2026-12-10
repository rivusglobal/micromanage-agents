"""Builds the Pages gallery: docs/index.html, docs/examples/*.html and docs/assets/gallery/*.webp from made-up sessions.

``build_gallery(browser)`` takes a Playwright browser (see make_assets.py). Reads only ``examples/``.
"""

import html
import io
import re
import subprocess
import sys
from pathlib import Path

from make_gallery_sessions import build as build_sessions
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
TOOL = ROOT / "skills" / "diagnosis" / "diagnosis.py"
LIGHT = re.compile(r"@media\(prefers-color-scheme:light\)\{:root\{.*?\}\}", re.S)  # the gallery is dark-only, so are the pages in it
THUMB_W = 600

STORIES = {
    "billing-migration": ("Billing migration", "A lead farms a service migration out to nine subagents. One of them reruns the same codegen command five times."),
    "ci-watcher": ("The CI watcher", "One agent pushes a fix, then sleeps 90 seconds and asks CI again. Thirty-six times."),
    "one-at-a-time": ("One at a time", "Six unrelated validation jobs, six subagents, each waited for before the next one starts."),
    "asks-and-waits": ("Asks and waits", "Short bursts of work, each ending in a question the human answers 9 to 28 minutes later."),
}


def report(session: Path, slug: str) -> Path:
    out = DOCS / "examples" / f"{slug}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, str(TOOL), str(session), "--out", str(out)], check=True, capture_output=True)
    page = out.read_text(encoding="utf-8")
    assert len(LIGHT.findall(page)) == 1
    out.write_text(LIGHT.sub("", page), encoding="utf-8")
    return out


def measure(browser, page_path: Path, slug: str) -> tuple[str, str]:
    """Headline number and wall clock as the page itself shows them; also writes the thumbnail."""
    ctx = browser.new_context(viewport={"width": 1100, "height": 820}, timezone_id="America/New_York", locale="en-US", color_scheme="dark")
    page = ctx.new_page()
    page.goto(page_path.resolve().as_uri())
    page.wait_for_selector("#main rect")
    big, wall = page.evaluate("[document.getElementById('savebig').textContent, fmt(D.real_span)]")
    img = Image.open(io.BytesIO(page.locator("#main").screenshot())).convert("RGB")
    img = img.resize((THUMB_W, round(img.height * THUMB_W / img.width)), Image.LANCZOS)
    (DOCS / "assets" / "gallery").mkdir(parents=True, exist_ok=True)
    img.save(DOCS / "assets" / "gallery" / f"{slug}.webp", "WEBP", quality=78, method=6)
    ctx.close()
    return big, wall


def build_gallery(browser) -> None:
    sessions = [(ROOT / "examples" / "showcase" / "5a1c9e02.jsonl", "billing-migration")] + build_sessions(ROOT / "examples" / "gallery")
    tabs, rows = [], []
    for n, (session, slug) in enumerate(sessions, 1):
        title, story = STORIES[slug]
        big, wall = measure(browser, report(session, slug), slug)
        tabs.append(f'<a href="#{slug}" data-slug="{slug}" role="tab"><i>{n:02d}</i>{html.escape(title)}</a>')
        rows.append(f'<li><a href="#{slug}" data-slug="{slug}"><span class="no">{n:02d}</span>'
                    f'<span class="what"><b>{html.escape(title)}</b><span>{html.escape(story)}</span></span>'
                    f'<span class="fig"><b>{html.escape(big)}</b><small>could be saved, of a {html.escape(wall)} session</small></span>'
                    f'<img class="thumb" src="assets/gallery/{slug}.webp" alt="The timeline of {html.escape(title)}: one lane per phase." loading="lazy"></a></li>')
    page = (Path(__file__).parent / "gallery_template.html").read_text(encoding="utf-8")
    page = page.replace("__TABS__", "".join(tabs)).replace("__ROWS__", "".join(rows)).replace("__FIRST__", sessions[0][1])
    (DOCS / "index.html").write_text(page, encoding="utf-8")
    fonts = DOCS / "assets" / "fonts"
    fonts.mkdir(parents=True, exist_ok=True)
    for f in (ROOT / "skills" / "diagnosis" / "fonts").iterdir():
        (fonts / f.name).write_bytes(f.read_bytes())


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        build_gallery(b)
        b.close()
