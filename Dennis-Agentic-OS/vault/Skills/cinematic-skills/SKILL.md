---
name: cinematic-skills
description: "Translate cinematic camera direction (push-ins, pull-outs, Dutch angles, macro shots, whip zooms, tracking shots, dolly arcs, holds, and dynamic transitions) into executable Three.js camera keyframe JSON for COSMOS YouTube and GENESIS."
version: 1.0.0
license: MIT
source: https://github.com/AustinZ21/cinematic-skills
tags: [video-production, cinematography, camera-direction, threejs, youtube, genesis, cosmos]
---

# Cinematic Skills — Camera Direction (COSMOS YouTube Division)

Translates vague creative adjectives ("make it cinematic") into concrete, executable camera keyframes compatible with `youtube_video/templates/threejs_scene/scene.js` and `vault/Skills/cartoon-audio-short/kit/engine/motion.js`.

## Version & Source Information

- **Version:** `1.0.0` (DENNIS Agent OS local adaptation)
- **Upstream Reference:** `https://github.com/AustinZ21/cinematic-skills` (MIT, verified 2026-12-26)
- **Integration Target:** `backend/youtube_production.py` (`build_camera_plan()`), `scene_config.json` (`camera_keys`).

## Purpose & Capabilities

Standard camera moves converted to normalized Three.js keyframes (`t` in `[0.0, 1.0]`):

- **Push-in (`push_in`):** Slow forward dolly to build focus or tension (fov tightens slightly).
- **Pull-out (`pull_out`):** Reveal wide environment from a tight opening hook.
- **Dutch angle (`dutch_angle`):** Controlled roll (`±5°` to `±8°`) for unease, reveal, or twist beats.
- **Macro shot (`macro`):** Close distance, narrow FOV (`28°–32°`) highlighting texture or hero detail.
- **Whip zoom (`whip_zoom`):** Fast FOV snap for energetic Shorts transitions and hook pivots.
- **Tracking shot (`tracking`):** Lateral truck keeping hero centered while parallax slides background.
- **Dolly arc (`dolly_arc`):** Smooth curved orbit around the subject showing 3D depth.
- **Creeping hold (`hold_creep`):** Subtle push-in so no shot ever freezes for `>= 0.6s` (passes Video QA `freezedetect`).
- **Dual-aspect compensation:** Automatically scales camera distance and FOV for `9:16` vertical framing.

## Required Dependencies

- **Mandatory:** None (pure JSON/data contract consumed by `threejs-skills`).
- **Optional:** `backend/youtube_production.py` (`build_camera_plan`) to generate keyframe arrays from move names.

## Execution Instructions

1. Pick one primary move per beat (avoid stacking conflicting moves).
2. Map each narration beat (from Edge TTS `timing.json`) to a camera move preset.
3. Call `youtube_production.build_camera_plan(moves, aspect_ratio="16:9"|"9:16")` to emit `camera_keys`.
4. Inject `camera_keys` into `scene_config.json` for `threejs-skills` rendering.

## Input Schema

```json
{
  "moves": ["push_in", "dolly_arc", "macro"],
  "aspect_ratio": "16:9"
}
```

## Output Schema

```json
[
  { "t": 0.0, "pos": [0.0, 2.2, 8.8], "look": [0.0, 1.1, 0.0], "fov": 44, "roll": 0.0, "move": "push_in" },
  { "t": 0.5, "pos": [2.8, 2.5, 6.2], "look": [0.0, 1.15, 0.0], "fov": 39, "roll": -2.0, "move": "dolly_arc" },
  { "t": 1.0, "pos": [-0.8, 1.65, 4.6], "look": [0.0, 1.2, 0.0], "fov": 31, "roll": 1.2, "move": "macro" }
]
```

## Example Usage

```python
from backend import youtube_production
keys = youtube_production.build_camera_plan(["push_in", "dutch_angle", "pull_out"], aspect_ratio="9:16")
```

## Testing Instructions

Generate camera plans for both `16:9` and `9:16`, verify `t` spans `[0.0, 1.0]` monotonically, every key includes `pos`, `look`, `fov`, `roll`, and `move`, and confirm rendered beat frames visibly shift framing without black/frozen spans.
