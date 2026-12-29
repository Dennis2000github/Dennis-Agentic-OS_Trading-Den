"""Local kinetic-text video renderer — the always-available free engine.

When no hosted video model is reachable (Veo retired, HF serverless dropped
text-to-video, provider routes need a billing card), the render pipeline must
still work with the tools installed on this machine: **headless Chrome**
(Playwright) draws each scene as a clean motion-graphics clip and **ffmpeg**
assembles the frames into an MP4. No API, no credits, no network.

A clip is deterministic: the scene's narration summary becomes kinetic text
beats over a styled background that follows the channel's visual style. This
is intentionally honest motion graphics — not model-generated footage — and
the engine label on every output says exactly that.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile

FPS = 24

_STYLE_PRESETS = (
    {"bg": "linear-gradient(160deg, #0b1220 0%, #101b33 55%, #0b1220 100%)",
     "accent": "#7dd3fc", "text": "#eaf1fb"},
    {"bg": "linear-gradient(160deg, #0f1a14 0%, #14261d 55%, #0f1a14 100%)",
     "accent": "#6ee7b7", "text": "#eafbf2"},
    {"bg": "linear-gradient(160deg, #17121f 0%, #241a33 55%, #17121f 100%)",
     "accent": "#c4b5fd", "text": "#f3eefc"},
)


def _beats(text, max_beats=4):
    """Split the scene description into short kinetic text beats."""
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean:
        return ["Scene"]
    sentences = re.split(r"(?<=[.!?])\s+", clean)
    beats, current = [], ""
    for sentence in sentences:
        candidate = ("%s %s" % (current, sentence)).strip()
        if len(candidate) > 110 and current:
            beats.append(current)
            current = sentence
        else:
            current = candidate
        if len(beats) >= max_beats:
            break
    if current and len(beats) < max_beats:
        beats.append(current)
    return [beat[:150] for beat in beats if beat.strip()][:max_beats] or [clean[:150]]


def _html(prompt, style, width, height, total_beats):
    beats = _beats(prompt)
    style_js = json_escape = beats
    cards = ""
    for index, beat in enumerate(beats):
        cards += (
            "<div class='beat' id='beat-%d'><p>%s</p>"
            "<div class='bar'><i style='animation-duration:%dms'></i></div></div>"
            % (index, _escape(beat), int(1000 * len(beat) / 14) + 600)
        )
    return """<!doctype html><html><head><meta charset="utf-8"><style>
    html,body{margin:0;padding:0;width:%(w)dpx;height:%(h)dpx;overflow:hidden;
      font-family:'Inter','Helvetica Neue',Arial,sans-serif;background:%(bg)s;}
    .stage{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;}
    .beat{position:absolute;inset:0;display:none;flex-direction:column;align-items:center;
      justify-content:center;gap:26px;padding:0 9%%;text-align:center;}
    .beat p{margin:0;font-size:%(fs)dpx;line-height:1.35;font-weight:700;color:%(text)s;
      text-wrap:balance;text-shadow:0 4px 22px rgba(0,0,0,.45);}
    .bar{width:%(barw)dpx;height:5px;border-radius:999px;background:rgba(255,255,255,.12);overflow:hidden;}
    .bar i{display:block;height:100%%;width:0;background:%(accent)s;border-radius:999px;}
    .beat.active{display:flex;}
    .beat.active p{animation:rise %(in)dms cubic-bezier(.2,.9,.2,1) both;}
    @keyframes rise{from{opacity:0;transform:translateY(22px) scale(.985);}
      to{opacity:1;transform:translateY(0) scale(1);}}
    .kicker{position:absolute;top:%(pad)dpx;left:0;right:0;text-align:center;
      font:600 %(ks)dpx/1 'JetBrains Mono',monospace;letter-spacing:.28em;color:%(accent)s;
      text-transform:uppercase;opacity:.85;}
    </style></head><body>
    <div class="stage">%(cards)s</div>
    <div class="kicker">%(kicker)s</div>
    <script>
    const beats = Array.from(document.querySelectorAll('.beat'));
    const per = Math.ceil(%(total_ms)d / beats.length);
    let current = -1;
    function show(i){
      if(i === current) return;
      beats.forEach((b,idx)=>b.classList.toggle('active', idx===i));
      current = i;
    }
    window.__tick = function(ms){
      const i = Math.min(beats.length - 1, Math.floor(ms / per));
      show(i);
      const bar = beats[i].querySelector('.bar i');
      if(bar){ const start = i*per;
        bar.style.width = Math.max(0, Math.min(100, ((ms-start)/per)*100)) + '%%'; }
    };
    </script></body></html>""" % {
        "w": width, "h": height, "bg": style["bg"], "text": style["text"],
        "accent": style["accent"], "fs": max(30, int(height / 14)),
        "barw": int(width * 0.5), "pad": int(height * 0.07),
        "ks": max(11, int(height / 62)), "in": 420,
        "cards": cards, "kicker": "SCRIBE · local render",
        "total_ms": total_beats,
    }


def _escape(text):
    return (
        str(text).replace("&", "&amp;").replace("<", "&lt;")
        .replace(">", "&gt;").replace('"', "&quot;")
    )


def render_kinetic_clip(prompt, aspect="16:9", seconds=5, style_index=0):
    """Render one scene as an MP4 clip. Returns ``(bytes, content_type)``.

    Deterministic headless-Chrome frame stepping (no wall-clock dependence),
    assembled by the local ffmpeg binary. Two interchangeable browser
    backends, whichever the running venv provides:

    * Playwright (channel="chrome") when installed;
    * raw Chrome DevTools Protocol over ``websocket-client`` otherwise —
      no extra dependency beyond the installed Chrome.
    """
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401

        return _render_with_playwright(prompt, aspect, seconds, style_index)
    except ImportError:
        return _render_with_cdp(prompt, aspect, seconds, style_index)


def _render_with_playwright(prompt, aspect, seconds, style_index):
    from playwright.sync_api import sync_playwright

    width, height = _dimensions(aspect)
    total_frames, total_ms, style, html = _scene_setup(prompt, aspect, seconds, style_index)

    with tempfile.TemporaryDirectory(prefix="kinetic-") as tmp:
        html_path = os.path.join(tmp, "scene.html")
        with open(html_path, "w", encoding="utf-8") as fh:
            fh.write(html)
        frames_dir = os.path.join(tmp, "frames")
        os.makedirs(frames_dir, exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": width, "height": height})
            page.goto("file://" + html_path)
            page.evaluate("window.__tick && window.__tick(0)")
            for frame in range(total_frames):
                ms = int(frame * (total_ms / total_frames))
                page.evaluate("ms => window.__tick && window.__tick(ms)", ms)
                page.screenshot(
                    path=os.path.join(frames_dir, "%05d.png" % frame),
                    clip={"x": 0, "y": 0, "width": width, "height": height},
                )
            browser.close()
        return _assemble(frames_dir, total_frames, tmp)


def _dimensions(aspect):
    return (1344, 768) if str(aspect).startswith("16:9") else (768, 1344)


def _scene_setup(prompt, aspect, seconds, style_index):
    width, height = _dimensions(aspect)
    seconds = max(2, min(12, int(seconds or 5)))
    total_frames = seconds * FPS
    total_ms = seconds * 1000
    style = _STYLE_PRESETS[style_index % len(_STYLE_PRESETS)]
    return total_frames, total_ms, style, _html(prompt, style, width, height, total_ms)


def _assemble(frames_dir, total_frames, tmp):
    out_path = os.path.join(tmp, "clip.mp4")
    result = subprocess.run(
        ["ffmpeg", "-y", "-framerate", str(FPS), "-i",
         os.path.join(frames_dir, "%05d.png"),
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
         out_path],
        capture_output=True, text=True, timeout=900,
    )
    if result.returncode != 0 or not os.path.isfile(out_path):
        raise RuntimeError("ffmpeg failed: %s" % (result.stderr or "")[-300:])
    with open(out_path, "rb") as fh:
        return fh.read(), "video/mp4"


# ---------------------------------------------------------------------------
# CDP backend: headless Chrome over the DevTools protocol (websocket-client).
# ---------------------------------------------------------------------------
def _chrome_binary():
    candidates = (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        os.path.expanduser("/Applications/Chromium.app/Contents/MacOS/Chromium"),
        shutil.which("chrome"),
        shutil.which("google-chrome"),
        shutil.which("chromium"),
    )
    for path in candidates:
        if path and os.path.exists(path):
            return path
    raise RuntimeError("Google Chrome is not installed — the local render engine needs it.")


class _Cdp:
    """Minimal DevTools-protocol client over websocket-client."""

    def __init__(self, ws_url):
        import websocket

        self._ws = websocket.create_connection(ws_url, timeout=120, max_size=None)
        self._id = 0

    def call(self, method, params=None):
        self._id += 1
        import json

        self._ws.send(json.dumps({"id": self._id, "method": method, "params": params or {}}))
        while True:
            message = json.loads(self._ws.recv())
            if message.get("id") == self._id:
                if "error" in message:
                    raise RuntimeError("CDP %s failed: %s" % (method, message["error"]))
                return message.get("result") or {}

    def close(self):
        try:
            self._ws.close()
        except Exception:
            pass


def _render_with_cdp(prompt, aspect, seconds, style_index):
    import base64
    import json
    import time as _time
    import urllib.request

    width, height = _dimensions(aspect)
    total_frames, total_ms, style, html = _scene_setup(prompt, aspect, seconds, style_index)
    binary = _chrome_binary()

    with tempfile.TemporaryDirectory(prefix="kinetic-") as tmp:
        profile_dir = os.path.join(tmp, "profile")
        html_path = os.path.join(tmp, "scene.html")
        with open(html_path, "w", encoding="utf-8") as fh:
            fh.write(html)
        frames_dir = os.path.join(tmp, "frames")
        os.makedirs(frames_dir, exist_ok=True)

        proc = subprocess.Popen(
            [binary,
             "--headless=new",
             "--remote-debugging-port=0",
             "--user-data-dir=" + profile_dir,
             "--no-first-run",
             "--disable-gpu",
             "--window-size=%d,%d" % (width, height),
             "about:blank"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        ws_url = None
        deadline = _time.time() + 30
        browser_ws = None
        import re

        while _time.time() < deadline:
            line = proc.stderr.readline()
            match = re.search(r"ws://[^\s]+", line or "")
            if match:
                browser_ws = match.group(0)
                break
            if proc.poll() is not None:
                break
        if not browser_ws:
            proc.kill()
            raise RuntimeError("Chrome DevTools endpoint did not start.")

        # The stderr endpoint is the BROWSER target; Page lives on the PAGE
        # target, so resolve it via the DevTools HTTP discovery endpoint.
        port = re.search(r":(\d+)/", browser_ws).group(1)
        page_ws = None
        while _time.time() < deadline and not page_ws:
            try:
                with urllib.request.urlopen(
                        "http://127.0.0.1:%s/json/list" % port, timeout=5) as resp:
                    targets = json.loads(resp.read().decode())
                for target in targets:
                    if target.get("type") == "page" and target.get("webSocketDebuggerUrl"):
                        page_ws = target["webSocketDebuggerUrl"]
                        break
            except Exception:
                pass
            if not page_ws:
                _time.sleep(0.2)
        if not page_ws:
            proc.kill()
            raise RuntimeError("Chrome page target not found.")
        ws_url = page_ws

        cdp = _Cdp(ws_url)
        try:
            cdp.call("Page.enable")
            cdp.call("Emulation.setDeviceMetricsOverride",
                     {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})
            cdp.call("Page.navigate", {"url": "file://" + html_path})
            for _ in range(60):
                ready = (cdp.call("Runtime.evaluate", {
                    "expression": "document.readyState",
                    "returnByValue": True}) or {}).get("result", {}).get("value")
                if ready == "complete":
                    break
                _time.sleep(0.1)
            for frame in range(total_frames):
                ms = int(frame * (total_ms / total_frames))
                cdp.call("Runtime.evaluate", {
                    "expression": "window.__tick && window.__tick(%d)" % ms,
                    "returnByValue": True})
                shot = cdp.call("Page.captureScreenshot", {"format": "png"})
                with open(os.path.join(frames_dir, "%05d.png" % frame), "wb") as fh:
                    fh.write(base64.b64decode(shot["data"]))
        finally:
            cdp.close()
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        return _assemble(frames_dir, total_frames, tmp)
