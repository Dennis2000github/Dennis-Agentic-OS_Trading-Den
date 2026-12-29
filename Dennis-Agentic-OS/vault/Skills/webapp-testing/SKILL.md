---
name: webapp-testing
description: "Validate Vite and Three.js video-production web apps using headless Google Chrome (via Playwright) before rendering: checks WebGL2 availability, JavaScript console errors, uncaught page errors, failed requests, scene readiness, visual beat rendering variance, and captures debug screenshots."
version: 1.0.0
license: Apache-2.0
source: https://github.com/anthropics/skills
tags: [video-production, webapp-testing, playwright, webgl, vite, qa, youtube, genesis, cosmos]
---

# Webapp Testing Skill (COSMOS YouTube Division)

Pre-render gate for Three.js and Vite scene applications before spending CPU time on full frame rendering.

## Version & Source Information

- **Version:** `1.0.0` (DENNIS Agent OS local integration)
- **Upstream Reference:** `https://github.com/anthropics/skills` (`skills/webapp-testing`, verified 2026-12-26)
- **Local Script:** `youtube_video/tools/webapp_test.py`

## Purpose & Capabilities

- Verify `index.html` and scene entry assets exist.
- Optionally verify `npx vite build` completes cleanly.
- Launch a single headless Google Chrome instance (`channel="chrome"`, SwiftShader WebGL 2.0 flags) — no second browser download required.
- Verify `window.ready === true` and `window.err === null`.
- Validate WebGL2 context initialization and inspect renderer string and canvas dimensions.
- Capture JavaScript `console` errors/warnings, uncaught `pageerror` exceptions, and failed network requests.
- Render representative beat frames and measure pixel luminance/variance to detect blank or frozen scenes.
- Save beat screenshots for visual debugging.

## Required Dependencies

- **Mandatory:** Google Chrome (`/Applications/Google Chrome.app`), Playwright Python package, `numpy`, `Pillow`.
- **Optional:** Node.js + Vite (`youtube_video/node_modules/.bin/vite`) when `--check-vite-dir` is enabled.

## Execution Instructions

```bash
"/Users/macbookpro/PycharmProjects/DENNIS AGENTIC OS_Trading Den/.venv/bin/python3" \
  youtube_video/tools/webapp_test.py \
  --web-dir youtube_video/templates/threejs_scene \
  --screenshots-dir data/cosmos/youtube_production/qa/webapp \
  --width 1920 --height 1080 --fps 30 --beats 0,30,60
```

## Input Schema

```json
{
  "web_dir": "path containing index.html",
  "screenshots_dir": "optional output directory for beat PNGs",
  "width": 1920,
  "height": 1080,
  "fps": 30,
  "beats": "0,30,60",
  "check_vite_dir": "optional Vite project root"
}
```

## Output Schema

```json
{
  "ok": true,
  "verdict": "pass | warn | fail",
  "web_dir": "abs path",
  "width": 1920,
  "height": 1080,
  "webgl": { "ok": true, "version": "WebGL 2.0 ...", "renderer": "..." },
  "checks": [{ "name": "scene_ready", "status": "pass", "detail": "window.ready === true" }],
  "screenshots": [{ "frame": 0, "path": ".../beat_f0000.png", "mean_luma": 32.1, "std_luma": 41.2, "is_blank": false }],
  "console_errors": [],
  "page_errors": [],
  "failed_requests": []
}
```

## Testing Instructions

Run `webapp_test.py` on `youtube_video/templates/threejs_scene` for both `1920x1080` and `1080x1920`. Confirm `ok == true`, `verdict == "pass"`, `webgl.ok == true`, zero console/page errors, and non-blank beat screenshots with visual variation.
