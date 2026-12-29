---
name: video-zelva-25d-parallax-story
description: >-
  End-to-end Zelva-style 2.5D hand-drawn parallax storytelling pipeline (Vite + Three.js WebGL multi-plane Z-depth staging, retro ink-wash illustrated cutouts, still-to-film 3D camera moves, neural TTS with word-level sync, headless Chrome WebGL capture, and -14 LUFS FFmpeg MP4 muxing). Use when the user asks to make a Zelva-style 2.5D true-story or historical animated video.
---

# ZelvaStudio — 2.5D Hand-Drawn Ink-Wash Parallax Storytelling

End-to-end autonomous video production workflow for **ZelvaStudio — 2.5D Hand-Drawn Ink-Wash Parallax Storytelling** (Vite + Three.js / WebGL Multi-Plane 2.5D Depth Staging + Illustrated Cutout/Ink-Wash Assets + Neural TTS (`edge-tts` with `WordBoundary` timestamps) + Headless Chrome/Playwright WebGL capture + FFmpeg MP4 muxing).

Run this skill in **3 strict phases** (Environment Check → Reference Style Bible → 5-Stage Production). Never skip QA, and always pause at **Stage 1** to let the user confirm Aspect Ratio and Topic/Custom Script before rendering.

---

## Phase 0: Environment & Required Skills Audit (Auto-Run First)

Before building anything, detect the user's OS (macOS / Windows / Linux) and verify all **Core Runtime Tools** and **5 Video Production Skills** are ready:

1. **Core Runtime Tools:**
   - **Node.js (v18+) & npm** (Vite, rendering engine, and Playwright/Puppeteer capture scripts)
   - **Python 3 & pip** (voiceover generation, word-timestamp extraction, and DSP SFX/audio mixing)
   - **`edge-tts`** Python package (verify `python3 -c "import edge_tts"` works for `WordBoundary` millisecond timestamps)
   - **FFmpeg** (system `ffmpeg` on PATH, or `ffmpeg-static` via npm fallback for `-14 LUFS` mastering and H.264/AAC MP4 muxing)
   - **Google Chrome or Chromium** (system browser binary or Playwright/Puppeteer Chromium for headless 1080p/vertical capture)
   - **`yt-dlp`** (for downloading reference YouTube keyframes and metadata in Phase 1)

2. **5 Companion Video Production Skills** (check active skills directory; auto-install any missing):
   - **`rea-video`** (`https://github.com/JuneYaooo/rea-video`) — Shot-by-shot reference reverse-engineering
   - **`claude-video`** (`https://github.com/bradautomates/claude-video`, `skills/watch`) — Keyframe + transcript extraction & final MP4 spot-check
   - **`threejs-skills`** (`https://github.com/CloudAI-X/threejs-skills`) — Modern Three.js / WebGL shaders, lighting, and post-processing
   - **`cinematic-skills`** (`https://github.com/AustinZ21/cinematic-skills`) — `shot-director` & `still-to-film` camera choreography
   - **`webapp-testing`** (`https://github.com/anthropics/skills/tree/main/skills/webapp-testing`) — Headless browser console-error checks & multi-beat screenshot QA

3. **Auto-Install & Readiness Check:**
   - Silently verify what is already installed; auto-install only missing tools cleanly for the detected OS (or report the exact one-line command if admin rights are required).
   - Output a brief **Environment Readiness Summary** (`✅ Ready` / `⚠️ Fallback` / `❌ Needs Action`), then proceed directly to Phase 1 (or straight to Phase 2 Stage 1 if the Style Bible below is already sufficient and the user asked to start producing immediately).

---

## Phase 1: Reference Inspection & Style Bible Lock

Using **`rea-video`** and **`claude-video` (`/watch`)** (or `yt-dlp` + `ffmpeg` keyframe contact sheets), inspect actual keyframes and pacing from the canonical reference videos below to ground every design decision in real visual evidence:

**Canonical Reference Links:**
- https://www.youtube.com/shorts/bWVInx31YCc
- https://www.youtube.com/shorts/VgjOg5IciqE
- https://www.youtube.com/shorts/u3DRph6VJGo
- https://www.youtube.com/shorts/06zjd6N_3b4
- https://www.youtube.com/shorts/nS2rfO9gUKY
- https://www.youtube.com/shorts/IigjG_pH2vM

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **True-Story Script & Retention Formula:** Instant high-stakes hook (0–3s), rapid-fire narrative escalation (1.5–2.5s visual cuts), character consistency across scenes, turning-point tension beat, and punchy ironic/triumphant payoff.
2. **Retro Hand-Drawn / Ink-Wash Art Direction:** Bold ink-outline caricature proportions, expressive facial acting, warm earthy/vintage color palette (sepia, muted teal, burnt ochre, crimson accents), watercolor/gouache paper texture, and character-sheet consistency rules.
3. **"2D World, 3D Camera" Multi-Plane Parallax Architecture:** Split every shot into **Foreground (occluders/soft blur) → Midground (characters/props) → Background (painted environment/sky)** on separate Z-depth planes in WebGL/Three.js so virtual camera sweeps create real parallax without flat Ken Burns slides.
4. **Atmospheric Lighting, Grain & Film Finish:** Warm-vs-cool dramatic rim lighting, subtle vignette, fine paper/film grain overlay, ambient motion inside the frame (drifting snow, rain, flickering lantern/torchlight, dust motes, subtle character breathing/head tilts).
5. **Camera Choreography, Captions & Sound Design:** Continuous 3D camera language informed by **`cinematic-skills`** (`shot-director` + `still-to-film`: dolly push-ins, parallax trucks, dramatic close-up cuts, whip-pan transitions), bold readable word-by-word captions in safe zones, and cinematic risers/foley hits/moody documentary underscore.

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Vertical `9:16` (`1080×1920`) *(Default)* — YouTube Shorts / Reels / TikTok
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 gripping 50–75s true-story / historical / survival / con-artist / folklore topic ideas** tailor-made for high-retention 2.5D illustrated storytelling. For each idea, provide: **Title**, **1-line Hook**, **Key Visual Set-Pieces (Foreground/Midground/Background moments)**, and **Final Twist or Payoff**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Rapid-Fire Shot List & Beat Map:** Write a tight, gripping 50–75s narrative script (or segment the user's custom script) into **2–3.5s visual shots** with explicit Foreground/Midground/Background layer notes, character expressions, and 3D camera moves.
2. **Voiceover & Word-Level Timing:** Generate dramatic storytelling narration via **`edge-tts`** and extract word-level `WordBoundary` timestamps (`timings.json`) to drive shot cuts, expression changes, camera whips, and burned-in captions.
3. **Cinematic Score & Foley SFX:** Synthesize and mix a moody documentary underscore (tense low strings/pulse → emotional swell) plus sharp transition SFX (whooshes, risers, impacts, ambient wind/rain/paper texture) beneath the voiceover, mastered to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- Apply **`threejs-skills`** to stage every shot across true **3D Z-depth planes** (blurred foreground occluders, bold ink-outlined midground characters/props with subtle breathing/head-tilt/blink motion, richly shaded painted backgrounds, atmospheric particles, warm vintage color grading, vignette, and fine paper/film grain).
- Apply **`cinematic-skills`** (`shot-director` + `still-to-film`) for continuous, motivated 3D virtual camera choreography (parallax trucks, slow tension push-ins, whip cuts, Dutch tilts) with zero static slides and clean aspect-aware safe zones.
- Build a deterministic, beat-driven **`DirectorTimeline`** (`setTime(t)`) synced to `timings.json` with punchy word-by-word captions and verified forward/reverse seeking.

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/WebGL errors**, zero layer-edge clipping during 3D camera pans, consistent character silhouette/palette across shots, crisp contrast & vintage film finish, safe-zone caption clearance, and tight audio-to-caption sync.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
