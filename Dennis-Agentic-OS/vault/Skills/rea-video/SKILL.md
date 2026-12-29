---
name: rea-video
description: "Reverse-engineer a reference video (local file or public URL) into a structured Video DNA JSON profile containing technical specs, detected shot boundaries, pacing, lighting hints, dominant color palette, transcript segments, and GENESIS production requirements. Respects copyright and DRM safeguards."
version: 1.0.0
license: Apache-2.0
source: https://github.com/JuneYaooo/rea-video
tags: [video-production, reverse-engineering, video-dna, reference-analysis, youtube, genesis, cosmos]
---

# REA Video — Reverse Engineering Analysis (COSMOS YouTube Division)

Breaks down a reference video into a structured **Video DNA JSON** profile usable by COSMOS YouTube Intelligence (ANDROMEDA, POLARIS, QUASAR, PLEIADES) and GENESIS to design an **original** video inspired by pacing, lighting, and structure.

## Version & Source Information

- **Version:** `1.0.0` (DENNIS Agent OS local adapter)
- **Upstream Reference:** `https://github.com/JuneYaooo/rea-video` (Apache-2.0, verified 2026-12-26)
- **Local Script:** `youtube_video/tools/rea_analyze.py`
- **Companion Local Skill:** `vault/Skills/reference-video-recreation` and `backend/skill_media.py`.

## Purpose & Capabilities

- Analyze reference video structure and detect hard cuts / scene boundaries via FFmpeg `showinfo`.
- Extract representative mid-shot keyframes for visual review.
- Compute pacing metrics (scene count, average shot duration, cuts per minute, rhythm class).
- Extract dominant hex color palette and mean luminance lighting hints via Pillow + numpy.
- Retrieve public subtitles/transcripts and metadata via bundled `yt-dlp` when given a permitted public URL.
- Emit a structured `cosmos.video_dna.v1` JSON profile for GENESIS.
- Label every field honestly (`observed_technical_only`, `inferred`, `unknown`) — never invents camera movements or framing when no vision model inspected the frames.

## Safeguards

- Respects copyright and platform terms; refuses private, subscriber-only, auth-gated, or DRM-protected videos.
- Never bypasses access controls or downloads cookies automatically.
- Keeps downloaded reference assets strictly inside an isolated `work_dir` under `data/cosmos/youtube_production/references/`.
- Never auto-publishes or redistributes reference material.

## Required Dependencies

- **Mandatory:** Bundled `agent-skill-builder/bin/{ffmpeg,ffprobe,yt-dlp}`, Python 3 with `numpy` and `Pillow` (`youtube_video/.venv`).
- **Optional:** Multimodal vision provider (via existing COSMOS/Studio router) for deeper shot-level camera/framing descriptions.

## Execution Instructions

Run `youtube_video/tools/rea_analyze.py` via `backend/youtube_production.py` (`analyze_reference`) or directly:

```bash
youtube_video/.venv/bin/python3 youtube_video/tools/rea_analyze.py \
  --input /path/to/reference.mp4 \
  --work-dir data/cosmos/youtube_production/references/sample \
  --scene-threshold 0.32
```

For a public URL (metadata + subtitles only by default; add `--download --max-seconds 90` only when explicitly permitted):

```bash
youtube_video/.venv/bin/python3 youtube_video/tools/rea_analyze.py \
  --input "https://www.youtube.com/watch?v=VIDEO_ID" \
  --work-dir data/cosmos/youtube_production/references/sample
```

## Input Schema

```json
{
  "input": "local video file path or public URL",
  "work_dir": "isolated directory path",
  "download": false,
  "max_seconds": 120,
  "scene_threshold": 0.32
}
```

## Output Schema (`cosmos.video_dna.v1`)

```json
{
  "schema": "cosmos.video_dna.v1",
  "ok": true,
  "source": { "input": "string", "is_url": false, "metadata": {} },
  "technical": { "width": 1920, "height": 1080, "aspect_ratio": "16:9", "duration_s": 12.0, "video_codec": "h264", "audio_codec": "aac" },
  "scenes": [{ "scene_index": 0, "start_s": 0.0, "end_s": 4.0, "duration_s": 4.0, "transition_in": "open", "color_palette": ["#0b1428"], "mean_luma": 45.2, "camera_movement": "unknown", "evidence_status": "observed_technical_only" }],
  "pacing": { "scene_count": 3, "avg_shot_duration_s": 4.0, "cuts_per_minute": 10.0, "rhythm": "moderate" },
  "lighting": { "mean_luma": 45.2, "hint": "low_key_moody", "evidence_status": "inferred" },
  "color_palette": ["#0b1428"],
  "transcript": [],
  "production_profile": { "recommended_aspect": "16:9", "recommended_fps": 30, "target_lufs": -14.0, "camera_direction_skill": "cinematic-skills", "renderer_skill": "threejs-skills" },
  "safeguards": { "usage": "reference_analysis_only_do_not_redistribute", "drm_bypass": false, "private_access": false, "auto_publish": false }
}
```

## Testing Instructions

Pass any locally generated MP4 (such as the GENESIS test render) to `rea_analyze.py` and confirm `schema == "cosmos.video_dna.v1"`, `ok == true`, valid `technical` metrics, extracted scene keyframes, and `safeguards.usage == "reference_analysis_only_do_not_redistribute"`.
