---
name: video-rick-clips-3d-stickman
description: >-
  End-to-end Three.js 3D animated video pipeline producing Rick Clips-style hybrid videos (2D ink-outlined comic stickmen in painted, ink-outlined 3D worlds) with neural TTS, word-level sync, headless Chrome capture, and -14 LUFS FFmpeg MP4 muxing. Use when the user asks to make a Rick Clips-style video or 2D-in-3D stickman explainer.
---

# Rick Clips — 2D Comic Stickmen in Painted 3D Worlds

End-to-end autonomous video production workflow for **Rick Clips — 2D Comic Stickmen in Painted 3D Worlds** (Three.js + Vite + 2D-in-3D StickmanRig + Neural TTS (`edge-tts` with `WordBoundary` timestamps) + Headless Chrome/Playwright WebGL capture + FFmpeg MP4 muxing).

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
- https://www.youtube.com/shorts/7xS87iActkU
- https://www.youtube.com/shorts/Mz72MuPgnGY
- https://www.youtube.com/shorts/eQR3pgMiUF0

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **Storytelling & Script Formula:** Hook structure (0–5s), beat duration (2–5s), deadpan pacing, narration tone, visual metaphors, and ironic payoff.
2. **2D Stickman Design & Animation:** Proportions, head/outline/shading rules, expression library, outfit/prop readability, noodle-limb motion, squash-and-stretch, and 2D gag overlays.
3. **3D Painted World & Shaders (Three.js-ready):** Geometry style, ink contour/crease lines, procedural/painted textures, and stylized VFX (smoke, sparks, water/heat shaders).
4. **Lighting, Shadows & Post-Processing:** Warm-vs-cool color contrast, directional shadow setup, practical glows, atmospheric fog, bloom thresholds, macro DOF, and ACES tone mapping.
5. **Framing, Camera Choreography & Captions:** Aspect-ratio safe-zone layout, camera angles/moves informed by **`cinematic-skills`** (push-ins, Dutch tilts, macro shots, whip zooms), transitions, and burned-in word-by-word pop-in caption styling.

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Vertical `9:16` (`1080×1920`) *(Default)* — YouTube Shorts / Reels / TikTok
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 viral 45–60s topic ideas** that fit the exact hook-and-payoff storytelling formula (weird historical engineering, hidden loopholes, or counterintuitive physics). For each idea, provide: **Title**, **1-line Hook**, and **Visual Payoff**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Script & Beat Map:** Write a tight, deadpan 45–60s script (or segment the user's custom script verbatim) into **2–5s visual beats** with explicit 3D scene, stickman pose, and camera-move cues.
2. **Voiceover & Word-Level Timing:** Generate clean narration via **`edge-tts`** and extract word-level `WordBoundary` timestamps (`timings.json`) to drive beat cuts, stickman poses, camera whips, and burned-in word-by-word captions.
3. **Micro-SFX & Bed:** Add crisp, subtle timing SFX (whooshes, pops, ambient room tone/bed) mixed cleanly under the voiceover and mastered to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- Apply **`threejs-skills`** for modern WebGL architecture: 2D ink-outlined `StickmanRig` characters (outfits, props, expressions, noodle-limb poses), painted ink-outlined 3D environments, warm-vs-cool directional lighting/shadows, atmospheric fog, bloom, macro DOF, and ACES tone mapping.
- Apply **`cinematic-skills`** for expressive 3D camera choreography (push-ins, Dutch tilts, macro shots, whip zooms) with aspect-aware safe zones (e.g., Shorts/Reels UI margins on `9:16`).
- Build a deterministic, beat-driven **`DirectorTimeline`** (`setTime(t)`) synced to `timings.json` with lower-middle pop-in captions and clean state resets across every beat (verified for forward and reverse seeking).

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/WebGL errors**, safe-zone cropping, stickman character/limb alignment, clean state resets, lighting/bloom/DOF balance, and audio-caption timing sync.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
