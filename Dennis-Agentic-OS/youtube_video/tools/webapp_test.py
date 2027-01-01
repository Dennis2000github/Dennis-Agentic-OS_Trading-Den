#!/usr/bin/env python3
"""Webapp Testing skill helper — validates Vite / Three.js production apps.

Runs headless Google Chrome (via Playwright ``channel="chrome"``) to verify:
  - HTML/JS loads without console errors or uncaught page errors
  - WebGL2 context initializes cleanly
  - Deterministic ``window.renderFrame(f)`` renders non-blank visual beats
  - Captures beat screenshots for debugging
  - Optionally checks ``npx vite build`` succeeds
"""

from __future__ import annotations

import argparse
import base64
import functools
import http.server
import io
import json
import mimetypes
import os
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse

import numpy as np
from PIL import Image

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/javascript", ".mjs")


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):  # noqa: A002
        pass


class _ReusableServer(socketserver.TCPServer):
    allow_reuse_address = True


def _start_server(root: str):
    handler = functools.partial(_QuietHandler, directory=os.path.abspath(root))
    server = _ReusableServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def _chrome_args(backend: str) -> list[str]:
    common = ["--ignore-gpu-blocklist", "--disable-dev-shm-usage"]
    if backend == "swiftshader":
        return ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] + common
    if sys.platform == "darwin":
        return ["--use-angle=metal"] + common
    return list(common)


def _frame_stats(png_bytes: bytes) -> dict:
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    arr = np.asarray(img, dtype=np.float32)
    return {
        "width": img.width,
        "height": img.height,
        "mean_luma": round(float(arr.mean()), 2),
        "std_luma": round(float(arr.std()), 2),
        "is_blank": bool(arr.std() < 2.0),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a Three.js / Vite production webapp")
    parser.add_argument("--web-dir", required=True)
    parser.add_argument("--screenshots-dir", default="")
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--beats", default="0,30,60", help="Comma-separated frame numbers to inspect")
    parser.add_argument("--check-vite-dir", default="", help="Optional Vite project dir to run `vite build`")
    parser.add_argument("--out-report", default="")
    parser.add_argument("--webgl-backend", choices=("auto", "hardware", "swiftshader"), default="auto")
    args = parser.parse_args()

    from playwright.sync_api import sync_playwright

    checks: list[dict] = []
    console_errors: list[str] = []
    console_warnings: list[str] = []
    page_errors: list[str] = []
    failed_requests: list[str] = []
    screenshots: list[dict] = []

    web_dir = os.path.abspath(args.web_dir)
    if args.screenshots_dir:
        os.makedirs(args.screenshots_dir, exist_ok=True)

    # Check index.html presence
    index_ok = os.path.isfile(os.path.join(web_dir, "index.html"))
    checks.append({"name": "index_html", "status": "pass" if index_ok else "fail", "detail": web_dir})

    # Optional Vite build check
    if args.check_vite_dir:
        vite_dir = os.path.abspath(args.check_vite_dir)
        proc = subprocess.run(
            ["npx", "vite", "build"],
            cwd=vite_dir, capture_output=True, text=True, timeout=120,
        )
        checks.append({
            "name": "vite_build",
            "status": "pass" if proc.returncode == 0 else "fail",
            "detail": (proc.stdout + "\n" + proc.stderr).strip()[-300:],
        })

    if not index_ok:
        report = {"ok": False, "verdict": "fail", "checks": checks}
        print(json.dumps(report, indent=2))
        return 1

    server, port = _start_server(web_dir)
    beats = [int(x.strip()) for x in args.beats.split(",") if x.strip()]
    qs = urllib.parse.urlencode({"w": str(args.width), "h": str(args.height), "fps": str(args.fps)})
    url = f"http://127.0.0.1:{port}/index.html?{qs}"
    webgl_info: dict = {}
    webgl_backend = None
    attempts: list[dict] = []
    browser = None
    fatal_error = None
    t0 = time.time()

    if args.webgl_backend == "hardware":
        backends = ["hardware"]
    elif args.webgl_backend == "swiftshader":
        backends = ["swiftshader"]
    else:
        backends = ["hardware", "swiftshader"]

    try:
        with sync_playwright() as p:
            page = None
            init_err = None
            for backend in backends:
                console_errors.clear()
                console_warnings.clear()
                page_errors.clear()
                failed_requests.clear()
                try:
                    candidate = p.chromium.launch(
                        channel="chrome", headless=True, args=_chrome_args(backend))
                except Exception as exc:  # browser launch failed
                    attempts.append({"backend": backend, "error": str(exc)[:300]})
                    fatal_error = str(exc)[:300]
                    continue
                try:
                    candidate_page = candidate.new_page(viewport={"width": args.width, "height": args.height})
                    candidate_page.on("console", lambda m: (
                        console_errors.append(m.text) if m.type == "error"
                        else console_warnings.append(m.text) if m.type == "warning"
                        else None
                    ))
                    candidate_page.on("pageerror", lambda e: page_errors.append(str(e)))
                    candidate_page.on("requestfailed", lambda r: failed_requests.append(f"{r.url}: {r.failure}"))
                    candidate_page.goto(url, wait_until="domcontentloaded", timeout=120000)
                    candidate_page.wait_for_function("() => window.ready === true || Boolean(window.err)", timeout=120000)
                    err = candidate_page.evaluate("() => window.err || null")
                    info = candidate_page.evaluate("""() => {
                        const c = document.getElementById('c') || document.querySelector('canvas');
                        if (!c) return {ok: false, reason: 'no canvas'};
                        const gl = c.getContext('webgl2') || c.getContext('webgl');
                        if (!gl) return {ok: false, reason: 'no webgl'};
                        const dbg = gl.getExtension('WEBGL_debug_renderer_info');
                        return {
                            ok: true,
                            version: gl.getParameter(gl.VERSION),
                            renderer: dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
                            width: c.width,
                            height: c.height,
                        };
                    }""")
                except Exception as exc:
                    attempts.append({"backend": backend, "error": str(exc)[:300]})
                    fatal_error = str(exc)[:300]
                    try:
                        candidate.close()
                    except Exception:
                        pass
                    continue
                # Hardware success = scene ready AND WebGL context live.
                if (err or not info.get("ok")) and backend != backends[-1]:
                    attempts.append({
                        "backend": backend,
                        "error": str(err or info.get("reason") or "WebGL unavailable")[:300],
                        "webgl": info,
                    })
                    try:
                        candidate.close()
                    except Exception:
                        pass
                    continue
                browser, page, webgl_info, init_err, webgl_backend = (
                    candidate, candidate_page, info, err, backend)
                break

            if browser is not None and page is not None:
                checks.append({
                    "name": "scene_ready",
                    "status": "fail" if init_err else "pass",
                    "detail": str(init_err) if init_err else "window.ready === true",
                })
                checks.append({
                    "name": "webgl",
                    "status": "pass" if webgl_info.get("ok") else "fail",
                    "detail": f"{webgl_info.get('version')} ({webgl_info.get('width')}x{webgl_info.get('height')}) "
                              f"· {webgl_info.get('renderer') or 'unknown renderer'} · {webgl_backend}",
                })

                for f in beats:
                    if init_err:
                        break
                    data_url = page.evaluate(
                        """(frame) => {
                            window.renderFrame(frame);
                            const c = document.getElementById('c') || document.querySelector('canvas');
                            return c.toDataURL('image/png');
                        }""",
                        f,
                    )
                    png = base64.b64decode(data_url.split(",", 1)[1])
                    stats = _frame_stats(png)
                    shot_path = None
                    if args.screenshots_dir:
                        shot_path = os.path.abspath(os.path.join(args.screenshots_dir, f"beat_f{f:04d}.png"))
                        with open(shot_path, "wb") as fh:
                            fh.write(png)
                    screenshots.append({"frame": f, "path": shot_path, **stats})
                    checks.append({
                        "name": f"beat_f{f:04d}",
                        "status": "fail" if stats["is_blank"] else "pass",
                        "detail": f"mean={stats['mean_luma']} std={stats['std_luma']}",
                    })

                if len(screenshots) >= 2:
                    lumas = [s["mean_luma"] for s in screenshots]
                    stds = [s["std_luma"] for s in screenshots]
                    static = (max(lumas) - min(lumas) < 0.05) and (max(stds) - min(stds) < 0.05)
                    checks.append({
                        "name": "motion_variance",
                        "status": "warn" if static else "pass",
                        "detail": "Beats appear visually identical" if static else "Visual variation detected across beats",
                    })
            else:
                checks.append({
                    "name": "webgl",
                    "status": "fail",
                    "detail": fatal_error or "No WebGL backend available",
                })
            if browser is not None:
                try:
                    browser.close()
                except Exception:
                    pass
    finally:
        server.shutdown()
        server.server_close()

    checks.append({
        "name": "console_errors",
        "status": "fail" if console_errors else "pass",
        "detail": f"{len(console_errors)} error(s)",
    })
    checks.append({
        "name": "page_errors",
        "status": "fail" if page_errors else "pass",
        "detail": f"{len(page_errors)} error(s)",
    })
    checks.append({
        "name": "failed_requests",
        "status": "warn" if failed_requests else "pass",
        "detail": f"{len(failed_requests)} failed request(s)",
    })

    has_fail = any(c["status"] == "fail" for c in checks)
    has_warn = any(c["status"] == "warn" for c in checks)
    verdict = "fail" if has_fail else ("warn" if has_warn else "pass")

    report = {
        "ok": not has_fail,
        "verdict": verdict,
        "web_dir": web_dir,
        "width": args.width,
        "height": args.height,
        "elapsed_s": round(time.time() - t0, 3),
        "webgl_backend": webgl_backend,
        "attempts": attempts,
        "webgl": webgl_info,
        "checks": checks,
        "screenshots": screenshots,
        "console_errors": console_errors[:20],
        "console_warnings": console_warnings[:20],
        "page_errors": page_errors[:20],
        "failed_requests": failed_requests[:20],
    }
    if args.out_report:
        os.makedirs(os.path.dirname(os.path.abspath(args.out_report)), exist_ok=True)
        with open(args.out_report, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
    print(json.dumps(report, indent=2))
    return 1 if has_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
