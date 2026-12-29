---
name: video-engineered-within-3d-cutaway
description: >-
  End-to-end Three.js 3D mechanical engineering cutaway & exploded-view explainer pipeline (procedural mechanisms, meshed gears, X-ray shells, glowing energy/fluid flows, neural TTS with word-level sync, headless Chrome WebGL capture, and -14 LUFS FFmpeg MP4 muxing). Use when the user asks to make a 3D mechanical cutaway or how-machines-work explainer.
---

# EngineeredWithin — 3D Mechanical Engineering Cutaway

End-to-end autonomous video production workflow for **EngineeredWithin — 3D Mechanical Engineering Cutaway** (Three.js + Vite + Procedural 3D Mechanisms & Cutaway Shaders + Neural TTS (`edge-tts` with `WordBoundary` timestamps) + Headless Chrome/Playwright WebGL capture + FFmpeg MP4 muxing).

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
- https://www.youtube.com/shorts/vwdqP2WA7QI
- https://www.youtube.com/shorts/ZMKY7DHjnvI
- https://www.youtube.com/shorts/oxcE3Id2pts
- https://www.youtube.com/shorts/XgBsw_r1nY8
- https://www.youtube.com/shorts/bR8jcgHzDVI
- https://www.youtube.com/shorts/3xoC_6DCePQ

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **Storytelling & Cause-and-Effect Formula:** Cold-open hook (0–4s: familiar everyday device), step-by-step mechanical causality chain (Input → Energy Conversion → Internal Mechanism → Final Output), 3–5s beats, clear curious narration, and "aha" closing payoff.
2. **3D Model Style, Voxel/CAD Aesthetic & Cutaway Grammar:** Geometry language (chunky tactile voxel/pixel-art vs. clean stylized CAD), functional part color-coding (copper coils, brushed steel gears, matte colored shells, rubber grips), shell-slide / X-ray ghosting / exploded-view reveal rules.
3. **Kinematics, Physics & Energy-Flow VFX (Three.js-ready):** Meshed gear ratios, rotary-to-reciprocating linkages/pistons, spring compression, switch clicks, and visual flow indicators (glowing electric current pulses, steam/heat/pressure particles, directional force arrows).
4. **Studio Lighting, Materials & Post-Processing:** Clean neutral/dark studio cyclorama backdrop, three-point studio + rim lighting, soft contact shadows/AO, selective bloom on glowing circuits/heat/steam, subtle vignette, and ACES tone mapping.
5. **Framing, Camera Moves, Callouts & Sound Design:** Safe-zone framing, smooth orbital camera moves & macro mechanism dives informed by **`cinematic-skills`**, crisp component callout tags/leader lines, burned-in word-by-word captions, and satisfying mechanical foley SFX (clicks, whirs, gear hums, steam hisses).

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Vertical `9:16` (`1080×1920`) *(Default)* — YouTube Shorts / Reels / TikTok
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 compelling 45–60s 'How Everyday Machines Actually Work' topic ideas** suited to 3D cutaway & exploded-view visualization (e.g., mechanical watches, retractable ballpoint pens, pin-tumbler locks, washing machine transmissions, noise-canceling headphones, jet engines, or espresso machines). For each idea, provide: **Title**, **1-line Hook**, **Core Internal Mechanism Shown**, and **Satisfying Visual Payoff**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Cause-and-Effect Script & Beat Map:** Write a tight, crystal-clear 45–60s script (or map the user's custom script) into **3–5s mechanical beats** tracing user trigger → power source → internal gears/linkages/circuits → final motion.
2. **Voiceover & Word-Level Timing:** Generate engaging narration via **`edge-tts`** and extract word-level `WordBoundary` timestamps (`timings.json`) to drive cutaway reveals, component callouts, energy pulses, and burned-in captions.
3. **Mechanical Sound Design:** Synthesize and mix satisfying mechanical foley SFX (switch clicks, motor hum, gear ticks, pressure/energy whooshes) + minimalist clean underscore beneath the voiceover, mastered to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- Apply **`threejs-skills`** to build an authentic, multi-part 3D mechanical assembly with accurate kinematics (meshed gears, cams, pistons, springs, coils, and outer casing that smoothly slides away, explodes, or ghosts into X-ray cutaway mode), plus glowing energy/current/fluid particle flows, studio lighting, shadows, bloom, and ACES tone mapping.
- Apply **`cinematic-skills`** for smooth 3D camera choreography (hero orbit → shell cutaway push-in → macro close-up → reassembly pull-back) with aspect-aware safe zones and clean floating component labels.
- Build a deterministic, beat-driven **`DirectorTimeline`** (`setTime(t)`) synced to `timings.json` with lower-middle word-by-word captions and verified forward/reverse seeking.

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/WebGL errors**, zero mesh clipping or detached mechanical parts, clear cutaway visibility, readable component callouts, balanced studio lighting/bloom, safe-zone caption clearance, and tight audio-caption sync.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
