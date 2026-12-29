---
name: video-watch-qa
description: "Local video inspection and QA skill (equivalent workflow inspired by bradautomates/claude-video, implemented locally for DENNIS Agent OS). Extracts representative keyframes, builds a contact sheet, audits codecs/resolution/fps/AV-sync/loudness, detects freeze and black spans, checks SRT timing, and outputs a timestamped QA report."
version: 1.0.0
license: MIT
source: https://github.com/bradautomates/claude-video
tags: [video-production, video-qa, inspection, watch, keyframes, youtube, genesis, cosmos]
---

# Video Watch & QA Skill (Local COSMOS Equivalent)

Inspects reference videos and rendered MP4 outputs produced by GENESIS.

> **Attribution note:** This is a **local DENNIS Agent OS skill** inspired by the workflow of `bradautomates/claude-video` (`/watch`, MIT). It is not an official Anthropic or Claude-bundled plugin, and executes locally via FFmpeg/FFprobe + Pillow with zero paid services required.

## Version & Source Information

- **Version:** `1.0.0` (DENNIS Agent OS local implementation)
- **Inspired By:** `https://github.com/bradautomates/claude-video` (MIT, verified 2026-12-26)
- **Local Script:** `youtube_video/tools/video_qa.py`

## Purpose & Capabilities

- Audit video and audio streams with `ffprobe` (codec, pixel format, width, height, fps, sample rate, channels).
- Verify expected resolution (`1920x1080` or `1080x1920`) and frame rate.
- Check audio/video duration synchronization (`av_sync` delta).
- Run FFmpeg `freezedetect` and `blackdetect` to catch stalled or blank shots.
- Measure EBU R128 integrated loudness (`ebur128`) against the YouTube target (`-14 LUFS`).
- Validate optional SRT caption timings against real rendered duration.
- Extract representative keyframes and assemble a timestamped contact sheet (`qa_sheet.jpg`).
- Output both machine-readable JSON (`qa_report.json`) and human-readable Markdown (`qa_report.md`) with concrete suggested fixes.

## Required Dependencies

- **Mandatory:** Bundled `agent-skill-builder/bin/{ffmpeg,ffprobe}`, Python 3 with `Pillow` (`youtube_video/.venv`).
- **Optional:** Multimodal vision provider (via existing COSMOS router) to review the extracted contact sheet visually.

## Execution Instructions

```bash
youtube_video/.venv/bin/python3 youtube_video/tools/video_qa.py \
  --video path/to/output.mp4 \
  --out-dir path/to/qa \
  --expected-width 1920 --expected-height 1080 --expected-fps 30 \
  --target-lufs -14 --srt path/to/captions.srt --keyframes 6
```

## Input Schema

```json
{
  "video": "path to MP4 file",
  "out_dir": "directory for keyframes, contact sheet, and reports",
  "expected_width": 1920,
  "expected_height": 1080,
  "expected_fps": 30,
  "target_lufs": -14.0,
  "srt": "optional path to captions.srt",
  "keyframes": 6
}
```

## Output Schema

```json
{
  "ok": true,
  "verdict": "pass | warn | fail",
  "video": "abs path",
  "technical": { "width": 1920, "height": 1080, "fps": 30.0, "duration_s": 4.0, "video_codec": "h264", "audio_codec": "aac", "lufs": -14.0 },
  "checks": [{ "name": "av_sync", "status": "pass", "detail": "delta=0.01s" }],
  "freezes_at_s": [],
  "blacks_at_s": [],
  "keyframes": [{ "t": 0.33, "path": ".../kf_00.jpg" }],
  "contact_sheet": ".../qa_sheet.jpg",
  "suggestions": [],
  "report_json": ".../qa_report.json",
  "report_md": ".../qa_report.md"
}
```

## Testing Instructions

Run `video_qa.py` against both landscape (`1920x1080`) and vertical (`1080x1920`) test MP4s. Confirm `ok == true`, `qa_sheet.jpg` is generated and readable, `video_stream == pass`, `audio_stream == pass`, and `av_sync` delta is under `0.5s`.
