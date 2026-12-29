#!/usr/bin/env python3
"""Deterministic headless Chrome Three.js frame renderer (8 GB RAM optimized).

Uses the already-installed Google Chrome via Playwright ``channel="chrome"``
with a SINGLE browser instance, sequential frame stepping, resumability, and
optional SwiftShader WebGL 2.0 software rendering (works on Intel macOS).
"""

from __future__ import annotations

import argparse
import base64
import functools
import http.server
import json
import mimetypes
import os
import shutil
import socketserver
import sys
import threading
import time
import urllib.parse
from pathlib import Path

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("application/json", ".json")


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):  # noqa: A002
        pass


class _ReusableServer(socketserver.TCPServer):
    allow_reuse_address = True


def start_static_server(root: str):
    handler = functools.partial(_QuietHandler, directory=os.path.abspath(root))
    server = _ReusableServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def parse_frame_spec(spec: str, step: int = 1) -> list[int]:
    frames: list[int] = []
    for part in str(spec).split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            frames.extend(range(int(a), int(b) + 1, max(1, int(step))))
        else:
            frames.append(int(part))
    return frames


def main() -> int:
    parser = argparse.ArgumentParser(description="Headless Chrome Three.js frame renderer")
    parser.add_argument("--web-dir", required=True, help="Directory containing index.html")
    parser.add_argument("--out-dir", required=True, help="Output directory for f0000.jpg frames")
    parser.add_argument("--frames", default="0-59", help='Frame list/range, e.g. "0-89" or "0,30,60"')
    parser.add_argument("--step", type=int, default=1)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--quality", type=float, default=0.92, help="JPEG quality 0.1-1.0")
    parser.add_argument("--mode", choices=("canvas", "screenshot"), default="canvas")
    parser.add_argument("--query", default="", help="Extra query string passed to index.html")
    parser.add_argument("--resume", action="store_true", help="Skip already rendered frames")
    parser.add_argument("--timeout-ms", type=int, default=120000)
    args = parser.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        print(json.dumps({"ok": False, "error": f"playwright unavailable: {exc}"}), file=sys.stderr)
        return 2

    web_dir = os.path.abspath(args.web_dir)
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)
    frames = parse_frame_spec(args.frames, args.step)
    if not frames:
        print(json.dumps({"ok": False, "error": "No frames specified"}), file=sys.stderr)
        return 2

    server, port = start_static_server(web_dir)
    console_errors: list[str] = []
    page_errors: list[str] = []
    rendered = 0
    skipped = 0
    t0 = time.time()

    params = {
        "w": str(args.width),
        "h": str(args.height),
        "fps": str(args.fps),
    }
    qs = urllib.parse.urlencode(params)
    if args.query:
        qs = qs + "&" + args.query.lstrip("?&")
    url = f"http://127.0.0.1:{port}/index.html?{qs}"

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                channel="chrome",
                headless=True,
                args=[
                    "--use-angle=swiftshader",
                    "--enable-unsafe-swiftshader",
                    "--ignore-gpu-blocklist",
                    "--disable-dev-shm-usage",
                    "--no-first-run",
                    "--disable-extensions",
                ],
            )
            try:
                page = browser.new_page(viewport={"width": args.width, "height": args.height})
                page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: page_errors.append(str(e)))
                page.goto(url, wait_until="domcontentloaded", timeout=args.timeout_ms)
                page.wait_for_function("() => window.ready === true || Boolean(window.err)", timeout=args.timeout_ms)
                err = page.evaluate("() => window.err || null")
                if err:
                    raise RuntimeError(f"Scene initialization error: {err}")

                webgl_info = page.evaluate("""() => {
                    const c = document.getElementById('c') || document.querySelector('canvas');
                    if (!c) return {ok: false, reason: 'no canvas'};
                    const gl = c.getContext('webgl2') || c.getContext('webgl');
                    if (!gl) return {ok: false, reason: 'no webgl context'};
                    const dbg = gl.getExtension('WEBGL_debug_renderer_info');
                    return {
                        ok: true,
                        width: c.width,
                        height: c.height,
                        version: gl.getParameter(gl.VERSION),
                        renderer: dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
                    };
                }""")

                for idx in frames:
                    target = os.path.join(out_dir, f"f{idx:04d}.jpg")
                    if args.resume and os.path.isfile(target) and os.path.getsize(target) > 0:
                        skipped += 1
                        continue
                    if args.mode == "canvas":
                        data_url = page.evaluate(
                            """([f, q]) => {
                                window.renderFrame(f);
                                const c = document.getElementById('c') || document.querySelector('canvas');
                                return c.toDataURL('image/jpeg', q);
                            }""",
                            [idx, max(0.1, min(1.0, float(args.quality)))],
                        )
                        raw = base64.b64decode(data_url.split(",", 1)[1])
                        with open(target, "wb") as fh:
                            fh.write(raw)
                    else:
                        page.evaluate("(f) => window.renderFrame(f)", idx)
                        page.screenshot(
                            path=target,
                            type="jpeg",
                            quality=int(round(max(10, min(100, args.quality * 100)))),
                        )
                    rendered += 1
            finally:
                browser.close()
    except Exception as exc:
        print(json.dumps({
            "ok": False,
            "error": str(exc),
            "console_errors": console_errors[:20],
            "page_errors": page_errors[:20],
        }, indent=2), file=sys.stderr)
        return 1
    finally:
        server.shutdown()
        server.server_close()

    elapsed = time.time() - t0
    report = {
        "ok": True,
        "web_dir": web_dir,
        "out_dir": out_dir,
        "width": args.width,
        "height": args.height,
        "fps": args.fps,
        "mode": args.mode,
        "requested_frames": len(frames),
        "rendered_frames": rendered,
        "skipped_frames": skipped,
        "elapsed_s": round(elapsed, 3),
        "sec_per_frame": round(elapsed / max(1, rendered), 3),
        "webgl": webgl_info,
        "console_errors": console_errors[:20],
        "page_errors": page_errors[:20],
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
