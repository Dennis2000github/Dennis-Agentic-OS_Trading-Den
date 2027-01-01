#!/usr/bin/env python3
"""Deterministic headless Chrome Three.js frame renderer (8 GB RAM optimized).

Uses the already-installed Google Chrome via Playwright ``channel="chrome"``
with a SINGLE browser instance, sequential frame stepping, resumability, and
hardware-accelerated WebGL when available. On macOS the Metal ANGLE backend is
tried first (~0.07s/frame at 1080p) and SwiftShader software rendering is kept
as an explicit fallback (~4s/frame) for machines without usable GPU access.
"""

from __future__ import annotations

import argparse
import base64
import functools
import http.server
import json
import mimetypes
import os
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


def launch_args(backend: str) -> list[str]:
    """Chrome launch flags for the requested WebGL backend."""
    common = [
        "--ignore-gpu-blocklist",
        "--disable-dev-shm-usage",
        "--no-first-run",
        "--disable-extensions",
    ]
    if backend == "swiftshader":
        return [
            "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader",
        ] + common
    # Hardware path: Metal ANGLE on macOS (verified headless GPU WebGL2),
    # default ANGLE/D3D/GL backend elsewhere.
    if sys.platform == "darwin":
        return ["--use-angle=metal"] + common
    return list(common)


class _CaptureFailure(RuntimeError):
    """A capture attempt failed; carries enough detail to decide on fallback."""

    def __init__(self, message: str, *, webgl: dict | None = None):
        super().__init__(message)
        self.webgl = webgl or {}


def _capture_frames(
    playwright,
    *,
    backend: str,
    url: str,
    frames: list[int],
    out_dir: str,
    width: int,
    height: int,
    fps: int,
    quality: float,
    mode: str,
    timeout_ms: int,
    skip_existing: bool,
    written: set[str],
) -> dict:
    """Run one capture attempt with a fresh browser; returns stats + webgl."""
    console_errors: list[str] = []
    page_errors: list[str] = []
    rendered = 0
    webgl_info: dict = {}
    browser = playwright.chromium.launch(
        channel="chrome",
        headless=True,
        args=launch_args(backend),
    )
    try:
        page = browser.new_page(viewport={"width": width, "height": height})
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            page.wait_for_function(
                "() => window.ready === true || Boolean(window.err)", timeout=timeout_ms)
            err = page.evaluate("() => window.err || null")
            if err:
                raise _CaptureFailure(f"Scene initialization error: {err}")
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
            if not webgl_info or not webgl_info.get("ok"):
                raise _CaptureFailure(
                    "WebGL unavailable (%s)" % ((webgl_info or {}).get("reason") or "unknown"),
                    webgl=webgl_info,
                )
            for idx in frames:
                target = os.path.join(out_dir, f"f{idx:04d}.jpg")
                if target in written:
                    continue
                if skip_existing and os.path.isfile(target) and os.path.getsize(target) > 0:
                    continue
                if mode == "canvas":
                    data_url = page.evaluate(
                        """([f, q]) => {
                            window.renderFrame(f);
                            const c = document.getElementById('c') || document.querySelector('canvas');
                            return c.toDataURL('image/jpeg', q);
                        }""",
                        [idx, max(0.1, min(1.0, float(quality)))],
                    )
                    raw = base64.b64decode(data_url.split(",", 1)[1])
                    tmp = os.path.join(out_dir, f".f{idx:04d}.part.jpg")
                    with open(tmp, "wb") as fh:
                        fh.write(raw)
                    os.replace(tmp, target)
                else:
                    page.evaluate("(f) => window.renderFrame(f)", idx)
                    tmp = os.path.join(out_dir, f".f{idx:04d}.part.jpg")
                    page.screenshot(
                        path=tmp,
                        type="jpeg",
                        quality=int(round(max(10, min(100, quality * 100)))),
                    )
                    os.replace(tmp, target)
                written.add(target)
                rendered += 1
        except _CaptureFailure as exc:
            exc.webgl = exc.webgl or webgl_info
            raise
        except Exception as exc:
            raise _CaptureFailure(str(exc), webgl=webgl_info) from exc
    finally:
        try:
            browser.close()
        except Exception:
            pass
    return {
        "rendered": rendered,
        "webgl": webgl_info,
        "console_errors": console_errors[:20],
        "page_errors": page_errors[:20],
    }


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
    parser.add_argument("--webgl-backend", choices=("auto", "hardware", "swiftshader"), default="auto",
                        help="WebGL backend: hardware-first auto (default), hardware only, or SwiftShader software.")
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

    # Backend order: auto = hardware first, SwiftShader only as fallback.
    if args.webgl_backend == "hardware":
        backends = ["hardware"]
    elif args.webgl_backend == "swiftshader":
        backends = ["swiftshader"]
    else:
        backends = ["hardware", "swiftshader"]

    written: set[str] = set()
    rendered_total = 0
    backend_used = None
    webgl_info: dict = {}
    console_errors: list[str] = []
    page_errors: list[str] = []
    attempts: list[dict] = []
    last_error = None

    try:
        with sync_playwright() as p:
            for backend in backends:
                try:
                    outcome = _capture_frames(
                        p,
                        backend=backend,
                        url=url,
                        frames=frames,
                        out_dir=out_dir,
                        width=args.width,
                        height=args.height,
                        fps=args.fps,
                        quality=float(args.quality),
                        mode=args.mode,
                        timeout_ms=args.timeout_ms,
                        skip_existing=bool(args.resume),
                        written=written,
                    )
                    rendered_total += int(outcome.get("rendered") or 0)
                    backend_used = backend
                    webgl_info = outcome.get("webgl") or {}
                    console_errors = outcome.get("console_errors") or []
                    page_errors = outcome.get("page_errors") or []
                    break
                except _CaptureFailure as exc:
                    last_error = exc
                    attempts.append({
                        "backend": backend,
                        "error": str(exc)[:300],
                        "webgl": getattr(exc, "webgl", None) or {},
                    })
                    # Clean any partial temp frame from the failed attempt.
                    continue
            if backend_used is None:
                detail = str(last_error) if last_error else "No WebGL backend available."
                print(json.dumps({
                    "ok": False,
                    "error": detail,
                    "attempts": attempts,
                    "console_errors": console_errors[:20],
                    "page_errors": page_errors[:20],
                }, indent=2), file=sys.stderr)
                return 1
    finally:
        server.shutdown()
        server.server_close()

    elapsed = time.time() - t0
    skipped = max(0, len(frames) - rendered_total)
    report = {
        "ok": True,
        "web_dir": web_dir,
        "out_dir": out_dir,
        "width": args.width,
        "height": args.height,
        "fps": args.fps,
        "mode": args.mode,
        "webgl_backend": backend_used,
        "requested_webgl_backend": args.webgl_backend,
        "fallback_reason": (
            attempts[0].get("error") if attempts and backend_used != attempts[0].get("backend") else None
        ),
        "attempts": attempts,
        "requested_frames": len(frames),
        "rendered_frames": rendered_total,
        "skipped_frames": skipped,
        "elapsed_s": round(elapsed, 3),
        "sec_per_frame": round(elapsed / max(1, rendered_total), 3),
        "webgl": webgl_info,
        "console_errors": console_errors[:20],
        "page_errors": page_errors[:20],
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
