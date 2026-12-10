"""Rebuilds the demo page, the stills, the animated demo and the social image from made-up sessions.

Needs Playwright with Chrome and Pillow (``pip install playwright pillow``), plus ffmpeg and gifski on PATH;
the tool itself needs none of them. README media stays light: stills are 880 px WebP, the poster is one static
frame, the GIF is about 0.7 MB; the mp4 is 1280x720 at 60 fps, a continuous 21 s camera that ends where it starts. Reads only ``examples/``: nothing here touches a real session.
"""

import base64
import io
import bisect
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from front_page import front_page
from PIL import Image
from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "skills" / "diagnosis" / "diagnosis.py"
SHOWCASE = ROOT / "examples" / "showcase"
SESSION = SHOWCASE / "5a1c9e02.jsonl"
DOCS = ROOT / "docs"
ASSETS = DOCS / "assets"
VIEW_W = 1100
FPS = 60  # the video; the GIF takes every 6th frame
VIDEO_W, VIDEO_H, CRF = 1280, 720, 27  # the mp4 stays under 3 MB
OUT_W = 880
GIF_FPS, GIF_W, GIF_QUALITY = 6, 520, 12  # gifski; GIF_FPS must divide FPS. About 0.7 MB for the README
SHOT_W, WEBP_QUALITY = 880, 80  # README column width; shots are taken at 2x and downsized
def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def lerp(a: float, b: float, x: float) -> float:
    return a + (b - a) * x


def build_pages() -> Path:
    subprocess.run([sys.executable, str(ROOT / "scripts" / "make_showcase.py"), str(SHOWCASE)], check=True)
    subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample.py"), str(ROOT / "examples" / "sample-session.jsonl")], check=True)
    subprocess.run([sys.executable, str(TOOL), str(SESSION), "--out", str(DOCS / "demo.html")], check=True)
    (DOCS / "index.html").write_text(front_page((DOCS / "demo.html").read_text()), encoding="utf-8")
    return DOCS / "demo.html"


def save_webp(png: bytes, path: Path, width: int = SHOT_W) -> None:
    img = Image.open(io.BytesIO(png)).convert("RGB")
    img = img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
    img.save(path, "WEBP", quality=WEBP_QUALITY, method=6)


def open_page(browser, url: str, scheme: str = "dark", height: int = 820, scale: float = 1, width: int = VIEW_W):
    ctx = browser.new_context(viewport={"width": width, "height": height}, timezone_id="America/New_York",
                              locale="en-US", color_scheme=scheme, device_scale_factor=scale)
    page = ctx.new_page()
    page.goto(url)
    page.wait_for_selector("#main rect")
    return ctx, page


def facts(page: Page) -> dict:
    return page.evaluate("""() => {
      const sdk = SUBS.findIndex(s => /SDK/.test(s.desc));
      const attempt = SUBS[sdk].segs.findIndex(g => /attempt 3/.test(g[4] || ''));
      const items = [...document.querySelectorAll('#sug li')].map(li => {
        const m = /about ([\\d.]+) (min|h|s)/.exec(li.innerText.split('\\n')[0]);
        return m ? parseFloat(m[1]) * {h: 3600, min: 60, s: 1}[m[2]] : 0;
      });
      const total = document.getElementById('savebig').textContent;
      const tm = /([\\d.]+) (min|h|s)/.exec(total);
      const totalSec = parseFloat(tm[1]) * {h: 3600, min: 60, s: 1}[tm[2]];
      const att = SUBS[sdk].segs.map((g, k) => [toDisp(g[0]), toDisp(g[0] + g[1]), k, g[4] || '']).filter(g => /attempt \\d/.test(g[3]));
      const as = D.rows.filter(r => r[3] === 'async wait');
      return {att, asyncA: as[0][0], asyncB: as[as.length - 1][0] + as[as.length - 1][1], span: D.span, real: D.real_span, sdk, attempt, a: toDisp(SUBS[sdk].start), b: toDisp(SUBS[sdk].end), items,
              total, totalSec, top: M.getBoundingClientRect().top + scrollY,
              sug: document.getElementById('sug').getBoundingClientRect().top + scrollY};
    }""")


def set_view(page: Page, v0: float, v1: float) -> None:
    page.evaluate("([a, b]) => { v0 = a; v1 = b; clamp(); draw(); }", [v0, v1])


def zoom_window(f: dict) -> tuple[float, float]:
    width = (f["b"] - f["a"]) * 1.3
    centre = (f["a"] + f["b"]) / 2
    return centre - width / 2, centre + width / 2


def stills(browser, url: str) -> None:
    for scheme in ("light", "dark"):
        ctx, page = open_page(browser, url, scheme, height=1180, scale=2)
        f = facts(page)
        page.mouse.move(2, 2)
        save_webp(page.screenshot(clip={"x": 0, "y": 0, "width": VIEW_W, "height": 1150}), ASSETS / f"hero-{scheme}.webp")
        set_view(page, *zoom_window(f))
        page.evaluate("([i, k]) => { pinned = -1; showSub(i, k); }", [f["sdk"], f["attempt"]])
        save_webp(page.screenshot(clip={"x": 0, "y": f["top"] - 40, "width": VIEW_W, "height": 680}), ASSETS / f"zoom-{scheme}.webp")
        page.evaluate("() => { reset(); pinned = null; }")
        save_webp(page.locator("#critcard").screenshot(), ASSETS / f"critical-path-{scheme}.webp")
        ctx.close()


def social(browser, total: str, wall: str) -> None:
    ctx, page = open_page(browser, (DOCS / "demo.html").resolve().as_uri(), "dark", height=900, scale=1)
    chart = ASSETS / "_chart.png"
    page.locator("#main").screenshot(path=str(chart))
    ctx.close()
    ctx = browser.new_context(viewport={"width": 1280, "height": 640})
    page = ctx.new_page()
    page.set_content(f"""<style>*{{box-sizing:border-box;margin:0}}body{{width:1280px;height:640px;background:#0c0d0f;color:#ecece8;
      font-family:Menlo,"SF Mono",Consolas,monospace;position:relative;overflow:hidden}}
      .n{{position:absolute;left:44px;top:24px;font:700 100px/1 Menlo,monospace;letter-spacing:-6px;color:#d4ff3a}}
      p{{position:absolute;left:52px;top:150px;width:540px;font-size:23px;line-height:1.4}}
      small{{position:absolute;left:52px;top:250px;color:#8d9097;font-size:15px}}
      .c{{position:absolute;left:640px;top:40px;width:600px;height:560px;overflow:hidden;border:1px solid #3a3d42;background:#0c0d0f}}
      .c img{{height:560px;display:block}}
      h2{{position:absolute;left:52px;bottom:44px;font:700 30px/1.25 Menlo,monospace;letter-spacing:-1px;width:560px}}</style>
      <div class="n">{total}</div>
      <p>of a {wall} agent session could have been saved.</p><small>an estimate, read from the session's own log</small>
      <div class="c"><img src="data:image/png;base64,{base64.b64encode(chart.read_bytes()).decode()}"></div>
      <h2>micromanage-agents<br>Find the time your agent wasted.</h2>""")
    page.wait_for_load_state("load")
    page.screenshot(path=str(ASSETS / "social-preview.png"))
    ctx.close()
    chart.unlink()


def pchip(keys: list[tuple[float, float]]):
    """Monotone cubic through (t, value) keys: C1, no overshoot, flat where two keys share a value."""
    ts, ys = [k[0] for k in keys], [k[1] for k in keys]
    d = [(ys[i + 1] - ys[i]) / (ts[i + 1] - ts[i]) for i in range(len(ts) - 1)]
    m = [0.0] + [0.0 if d[i - 1] * d[i] <= 0 else 2 * d[i - 1] * d[i] / (d[i - 1] + d[i]) for i in range(1, len(d))] + [0.0]  # at rest at both ends: the loop point is still

    def at(t: float) -> float:
        t = min(max(t, ts[0]), ts[-1])
        i = min(max(bisect.bisect_right(ts, t) - 1, 0), len(ts) - 2)
        h, u = ts[i + 1] - ts[i], (t - ts[i]) / (ts[i + 1] - ts[i])
        return ((2 * u**3 - 3 * u**2 + 1) * ys[i] + (u**3 - 2 * u**2 + u) * h * m[i]
                + (-2 * u**3 + 3 * u**2) * ys[i + 1] + (u**3 - u**2) * h * m[i + 1])
    return at


class Story:
    """One continuous camera over the demo page; ``at(t)`` returns what to draw at second ``t``. Ends where it starts, so it loops."""

    END, FIRST_ATTEMPT = 21.0, 9.8  # attempts are shown one per second from FIRST_ATTEMPT

    def __init__(self, f: dict) -> None:
        self.f = f
        a, b = zoom_window(f)
        sw, sc = b - a, (a + b) / 2
        lw = math.log
        chart, sug = f["top"] + 30, f["sug"] - 110
        self.scroll = pchip([(0, 0), (1.6, 0), (4.0, chart), (15.0, chart), (18.0, sug), (18.6, sug), (21.0, 0)])
        self.width = pchip([(0, lw(f["span"])), (6.0, lw(f["span"])), (9.0, lw(sw)), (14.0, lw(sw * 0.8)), (16.5, lw(f["span"])), (21.0, lw(f["span"]))])
        self.centre = pchip([(0, f["span"] / 2), (6.0, f["span"] / 2), (9.0, sc), (14.0, sc), (16.5, f["span"] / 2), (21.0, f["span"] / 2)])

    def caption(self, t: float) -> tuple[str, float]:
        beats = [(0.4, 3.4, f"<b>{self.f['total']}</b> of this {self.f['wall']} session could have been saved"),
                 (4.4, 8.4, "one lane per phase; <b>lime</b> = the lead waiting on a subagent"),
                 (9.4, 14.4, "the worst offender: the same command, <b>five times</b>"),
                 (18.1, 20.2, "the fixes it suggests, biggest first <b>(estimates)</b>")]
        for a, b, text in beats:
            if a <= t < b:
                return text, min(1, (t - a) / 0.4, (b - t) / 0.4)
        return "", 0.0

    def at(self, t: float) -> dict:
        f = self.f
        w, c = math.exp(self.width(t)), self.centre(t)
        k = int((t - self.FIRST_ATTEMPT) // 1.0)
        cur = k if 0 <= k < len(f["att"]) else -1
        tip = ("sub", f["sdk"], f["att"][cur][2]) if cur >= 0 else ("sub", f["sdk"], -1) if 9.0 <= t < 14.4 else None
        started = [t >= 18.2 + i * 0.35 for i in range(5)]
        applied = sum(x * ease((t - (18.2 + i * 0.35)) / 0.3) for i, x in enumerate(f["items"][:5]))
        left = f["totalSec"] - applied * f["totalSec"] / sum(f["items"])  # the findings overlap: scale them to the headline
        cap, cap_a = self.caption(t)
        return dict(v0=c - w / 2, v1=c + w / 2, scroll=self.scroll(t), tip=tip, cur=cur, hit=sum(started) - 1, left=left,
                    hl=ease((t - 4.2) / 0.5) * ease((8.6 - t) / 0.5), hs=ease((t - 9.2) / 0.5) * ease((14.2 - t) / 0.5),
                    tick_a=ease((t - 18.0) / 0.4) * ease((20.6 - t) / 0.4), cap=cap, cap_a=cap_a)


STORY_CSS = """
html{overflow:hidden}body{will-change:transform}
#tip{min-height:3.4em}
#cap{position:fixed;left:24px;bottom:24px;z-index:50;background:#0c0d0f;color:#ecece8;border:1px solid #3a3d42;
 font:700 18px/1.3 "JBM",ui-monospace,monospace;padding:10px 16px;opacity:0;white-space:nowrap}
#cap b{color:#d4ff3a}
#tick{position:fixed;right:24px;bottom:24px;z-index:45;background:#0c0d0f;border:1px solid #3a3d42;padding:10px 16px;font:400 14px "JBM",monospace;color:#8d9097;opacity:0;text-align:right}
#tick b{display:block;font:700 44px/1 "JBM",monospace;color:#d4ff3a;letter-spacing:-2px}
#sug li.hit{outline:1px solid #d4ff3a;outline-offset:6px}
"""

# The camera is a body transform (sub-pixel, so no 1 px stepping); highlights are drawn over the redrawn chart.
APPLY = """(s) => {
  v0 = s.v0; v1 = s.v1; clamp(); draw();
  if (s.tip) { pinned = -1; showSub(s.tip[1], s.tip[2] >= 0 ? s.tip[2] : undefined); }
  else { pinned = null; document.getElementById('tip').textContent = 'Hover a block to see what was happening. Click to pin it; click empty space to unpin.'; }
  document.body.style.transform = 'translate3d(0,' + (-s.scroll) + 'px,0)';
  const box = (a, b, y, h, o) => { if (o <= 0.001 || b < v0 || a > v1) return; const x1 = Math.max(X0, xs(a)), x2 = Math.min(W - 8, xs(b)), w = Math.max(2, x2 - x1);
    mk(M, 'rect', {x: x1, y, width: w, height: h, fill: '#d4ff3a', opacity: o * .14});
    mk(M, 'rect', {x: x1, y, width: w, height: h, fill: 'none', stroke: '#d4ff3a', 'stroke-width': 2, opacity: o}); };
  box(HL.a, HL.b, TOP + laneOf['async wait'] * LH - 1, LH, s.hl);
  const sub = SUBS[HL.sdk];
  box(toDisp(sub.start), toDisp(sub.end), SUBTOP + HL.sdk * SL - 1, SL, s.hs);
  if (s.cur >= 0) { const g = sub.segs[HL.att[s.cur][2]]; box(toDisp(g[0]), toDisp(g[0] + g[1]), SUBTOP + HL.sdk * SL - 1, SL, 1); }
  const k = document.getElementById('cap'); k.innerHTML = s.cap; k.style.opacity = s.cap_a;
  const tk = document.getElementById('tick'); tk.style.opacity = s.tick_a;
  tk.innerHTML = '<b>' + fmt(Math.max(0, s.left)) + '</b>left to fix';
  document.querySelectorAll('#sug li').forEach((li, i) => li.classList.toggle('hit', i === s.hit));
}"""


def story(browser, url: str, workdir: Path) -> Path:
    ctx, page = open_page(browser, url, "dark", width=VIDEO_W, height=VIDEO_H)
    page.add_style_tag(content=STORY_CSS)
    f = facts(page)
    f["wall"] = page.evaluate("fmt(D.real_span)")
    page.evaluate("""(h) => { window.HL = h;
      for (const id of ['cap', 'tick']) { const e = document.createElement('div'); e.id = id; document.documentElement.appendChild(e); } }""",
                  {"a": f["asyncA"], "b": f["asyncB"], "sdk": f["sdk"], "att": f["att"]})
    st = Story(f)
    frames = workdir / "frames"
    frames.mkdir()
    for i in range(round(st.END * FPS)):
        page.evaluate(APPLY, st.at(i / FPS))
        page.screenshot(path=str(frames / f"f{i:04d}.png"))
    ctx.close()
    return frames


def page_numbers(browser, url: str) -> tuple[str, str]:
    ctx, page = open_page(browser, url, "dark")
    out = (facts(page)["total"], page.evaluate("fmt(D.real_span)"))
    ctx.close()
    return out


def encode(frames: Path) -> None:
    gif = ASSETS / "demo.gif"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(frames / "f%04d.png"),
                    "-c:v", "libx264", "-preset", "veryslow", "-crf", str(CRF), "-pix_fmt", "yuv420p", "-r", str(FPS), "-movflags", "+faststart",
                    str(ASSETS / "demo.mp4")], check=True)
    sampled = frames.parent / "gif_frames"
    sampled.mkdir()
    for n, src in enumerate(sorted(frames.glob("f*.png"))[:: FPS // GIF_FPS]):
        shutil.copy(src, sampled / f"g{n:04d}.png")
    subprocess.run(["gifski", "--quiet", "--fps", str(GIF_FPS), "--width", str(GIF_W), "--quality", str(GIF_QUALITY), "-o", str(gif),
                    *map(str, sorted(sampled.glob("g*.png")))], check=True)
    poster = sorted(frames.glob("f*.png"))[round(12.0 * FPS)]
    save_webp(poster.read_bytes(), ASSETS / "poster.webp")
    print(f"gif {gif.stat().st_size / 1e3:.0f} KB, mp4 {(ASSETS / 'demo.mp4').stat().st_size / 1e6:.2f} MB")


def main() -> None:
    page_path = build_pages()
    ASSETS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        url = page_path.resolve().as_uri()
        if "--video-only" not in sys.argv:
            stills(browser, url)
            social(browser, *page_numbers(browser, url))
        with tempfile.TemporaryDirectory() as d:
            args = [a for a in sys.argv[1:] if not a.startswith("--")]
            work = Path(args[0]) if args else Path(d)  # keep the frames to inspect them
            shutil.rmtree(work, ignore_errors=True)
            work.mkdir(parents=True)
            frames = story(browser, url, work)
            encode(frames)
        browser.close()


if __name__ == "__main__":
    main()
