# COSMOS YouTube Video Production Runtime

Isolated production environment integrated into **DENNIS Agent OS → COSMOS → YouTube Division → GENESIS**.

## Hardware Optimization (Intel Core i5, 8 GB RAM, macOS 13.7.8 x86_64)
- No Docker containers or local LLM models required.
- Single headless Google Chrome instance per render job (`channel="chrome"` via Playwright, WebGL 2.0 SwiftShader).
- Sequential, resumable frame rendering (`--resume`) with automatic temp-frame cleanup (`--cleanup-frames`).
- Reuses existing bundled `agent-skill-builder/bin/{ffmpeg,ffprobe,yt-dlp}` binaries.
- Dedicated isolated Python venv (`youtube_video/.venv`) and Node workspace (`youtube_video/node_modules`) so the main OS runtime stays untouched.

## Components
- `tools/edge_tts_synth.py` — Edge TTS voiceover synthesis, voice discovery, real `WordBoundary` JSON timings + SRT export + safe fallback.
- `tools/render_scene.py` — Deterministic Three.js frame capture via Playwright + Google Chrome (16:9 `1920x1080` and 9:16 `1080x1920`).
- `tools/assemble_video.py` — FFmpeg H.264/AAC assembly, narration + SFX/music mixing, `-14 LUFS` loudness normalization, burned SRT captions.
- `tools/webapp_test.py` — Pre-render Vite + WebGL2 + JS console/error + visual beat QA.
- `tools/video_qa.py` — Post-render MP4 inspection (probe, freeze/black detect, loudness, keyframes, contact sheet, caption sync).
- `tools/rea_analyze.py` — Local reference-video reverse engineering (Video DNA JSON) with copyright/DRM safeguards.
- `templates/threejs_scene/` — Reusable Vite + Three.js stylized scene template with ink outlines, cinematic camera rigs, and beat-synced captions.
