---
name: threejs-skills
description: "Create production-ready Three.js and WebGL scenes for COSMOS YouTube and GENESIS: stylized toon shading, inverted-hull ink outlines, three-point lighting and shadows, lightweight glow/bloom effects, materials, camera rigs, and deterministic frame stepping for headless Chrome rendering."
version: 1.0.0
license: MIT
source: https://github.com/CloudAI-X/threejs-skills
tags: [video-production, threejs, webgl, youtube, genesis, cosmos]
---

# Three.js Skills (COSMOS YouTube Division)

Provides YouTube production agents (PLEIADES, GENESIS) with verified, deterministic Three.js / WebGL scene creation optimized for Intel macOS (8 GB RAM, SwiftShader WebGL 2.0).

## Version & Source Information

- **Version:** `1.0.0` (DENNIS Agent OS local integration)
- **Upstream Reference:** `https://github.com/CloudAI-X/threejs-skills` (MIT, verified 2026-12-26)
- **Companion Local Assets:** `youtube_video/templates/threejs_scene/` (`three.module.js` r160 vendored locally from `vault/Skills/cartoon-audio-short/kit/vendor/three.module.js`), `vault/Skills/img2threejs`, and `vault/Skills/cartoon-audio-short`.
- **Target Runtime:** Node.js `v24.21.0`, Vite `^5.4.11`, Three.js `0.160.0`, Google Chrome WebGL 2.0 (SwiftShader).

## Purpose & Capabilities

- 3D scene creation with deterministic `window.renderFrame(frameIndex)` stepping (no `requestAnimationFrame` drift).
- Inverted-hull ink outlines and toon/cel shading (`MeshToonMaterial` + `BackSide` outline pass).
- Three-point stylized lighting (hemisphere + shadow-casting key + colored rim) with soft PCF shadows.
- Lightweight additive glow sprite bloom substitute tuned for CPU SwiftShader rendering (avoids heavy multi-pass GPU shaders on 8 GB Intel Macs).
- Reusable textures (`CanvasTexture` skies, radial glows, crisp HUD/title overlays).
- Dual-aspect framing: `16:9` (`1920x1080`) YouTube landscape and `9:16` (`1080x1920`) YouTube Shorts.
- Proper cleanup and single-instance rendering contracts.

## Required Dependencies

- **Mandatory:** Node.js + npm, local `three.module.js` (vendored in `youtube_video/templates/threejs_scene/vendor/`), Google Chrome (via Playwright `channel="chrome"`).
- **Optional:** Vite (`youtube_video/node_modules/.bin/vite`) for bundling and dev preview.

## Execution Instructions

1. Copy or configure `youtube_video/templates/threejs_scene/` into a project scene directory.
2. Update `scene_config.json` with `title`, `subtitle`, `palette`, `duration_s`, `camera_keys`, and optional `words` timing data.
3. Validate with `webapp-testing` (`youtube_video/tools/webapp_test.py`) before rendering.
4. Render sequentially with `youtube_video/tools/render_scene.py` (`--resume` supported).
5. Assemble frames + Edge TTS narration + captions via `youtube_video/tools/assemble_video.py`.

## Input Schema

```json
{
  "title": "string (display title)",
  "subtitle": "string (tagline)",
  "palette": {
    "bgTop": "#hex",
    "bgBottom": "#hex",
    "primary": "#hex",
    "accent": "#hex",
    "ink": "#hex"
  },
  "duration_s": 4.0,
  "camera_keys": [
    { "t": 0.0, "pos": [0, 2.2, 8.2], "look": [0, 1.1, 0], "fov": 42, "roll": 0, "move": "push_in" }
  ],
  "words": [{ "word": "string", "start": 0.0, "end": 0.2 }]
}
```

## Output Schema

- Deterministically rendered JPEG frame sequence (`f0000.jpg` … `fNNNN.jpg`) at exact requested resolution (`1920x1080` or `1080x1920`).
- Scene contract on `window`: `window.ready === true`, `window.err === null`, `window.renderFrame(frameIndex)`.
- Reusable `scene_config.json` stored in project workspace.

## Example Usage

```bash
python3 youtube_video/tools/render_scene.py \
  --web-dir youtube_video/templates/threejs_scene \
  --out-dir data/cosmos/youtube_production/demo/frames \
  --frames 0-89 --width 1920 --height 1080 --fps 30
```

## Testing Instructions

```bash
python3 youtube_video/tools/webapp_test.py \
  --web-dir youtube_video/templates/threejs_scene \
  --width 1920 --height 1080 --beats 0,30,60
```

Verify `verdict` is `"pass"`, `webgl.ok === true`, `console_errors` is empty, and `beat_f*` frames are non-blank.
