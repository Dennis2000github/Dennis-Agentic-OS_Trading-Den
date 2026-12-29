---
name: video-minutephysics-whiteboard-doodle
description: >-
  End-to-end MinutePhysics-style 2D whiteboard & hand-drawn marker doodle explainer pipeline (Vite + SVG stroke-dashoffset live felt-tip drawing with organic ink wobble, warm physical paper texture, sparse Sharpie color-coding, enthusiastic neural TTS with word-level sync, headless Chrome capture, and -14 LUFS FFmpeg MP4 muxing). Use when the user asks to make a MinutePhysics, AsapSCIENCE, or whiteboard doodle explainer video.
---

# MinutePhysics — 2D Whiteboard Hand-Drawn Marker Doodle

End-to-end autonomous video production workflow for **MinutePhysics — 2D Whiteboard Hand-Drawn Marker Doodle** (Vite + Crisp SVG `stroke-dashoffset` Live Marker-Drawing Engine with Organic Ink Wobble & Optional Animated Marker Nib + Neural TTS (`edge-tts` with `WordBoundary` timestamps) + Headless Chrome/Playwright capture + FFmpeg MP4 muxing).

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
- https://www.youtube.com/watch?v=tmNXKqeUtJM
- https://www.youtube.com/watch?v=xgFKxFX3IwY
- https://www.youtube.com/watch?v=5qYRfCnIITk
- https://www.youtube.com/watch?v=8wDha-G35KA
- https://www.youtube.com/watch?v=QXXqSh5qAuA

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **Curiosity-First Science Storytelling Formula:** Direct intriguing question/paradox hook (0–5s), step-by-step intuitive setup (`The Setup`), competing hypotheses or decision-matrix breakdown (`Argument for A` vs. `Argument for B`), clear visual *"aha!"* proof, and concise conceptual punchline.
2. **Physical Paper Canvas & Felt-Tip Ink Aesthetic:** Warm off-white physical paper/whiteboard surface (`#F5F4EF`–`#EFEFE9`) with subtle paper grain and soft vignette; generous **60–75% clean whitespace**; chunky charcoal-black felt-tip marker ink (`#1C1C1C`) with subtle organic hand-drawn wobble (`feTurbulence`) and rounded stroke caps.
3. **Sparse Sharpie Color-Coding & Mixed-Media Cutouts:** Royal Blue (`#2563EB`) vs. Tangerine Orange (`#EA580C`) for contrasting choices/forces, Emerald Green (`#16A34A`) for checkmarks/valid zones, Crimson Red (`#DC2626`) for X-marks/contradictions, Sun Yellow (`#FACC15`) for energy/stars; occasional drop-shadowed paper-cutout definition/chart strips.
4. **Live Stroke-Drawing Mechanics & Handwritten Typography:** Real-time progressive `stroke-dashoffset` line drawing (optionally traced by a subtle felt-tip marker tip) synced directly to spoken phrases; clean handwritten marker headers with hand-drawn underlines, minimalist stick figures, thought bubbles, 2×2 payoff grids, and orbital/force arrows.
5. **Infinite-Whiteboard Framing & Tactile Sound Design:** Overhead tabletop framing with smooth infinite-canvas pans to fresh paper informed by **`cinematic-skills`**; crisp marker-scratch & paper-slide micro-SFX over a light cheerful acoustic-pluck/piano underscore mixed under **`-14 LUFS`** enthusiastic science narration.

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Horizontal `16:9` (`1920×1080`) *(Default)* — Classic YouTube whiteboard science explainer
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 viral 60–95s MinutePhysics-style whiteboard explainer topic ideas** (counterintuitive physics, decision-theory paradoxes like Newcomb's Problem, astronomy quirks, optics, or everyday math puzzles). For each idea, provide: **Title**, **0–5s Question Hook**, **Key Hand-Drawn Whiteboard Diagrams / Matrices**, and **Crisp 'Aha!' Payoff**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Stroke-by-Stroke Whiteboard Beat Sheet:** Write a clear, enthusiastic 60–95s script (or map the user's custom script) into **3–5s sketch-note beats** specifying each handwritten heading, live-drawn stickman/diagram/matrix, Sharpie color-coding, and paper-cutout callout.
2. **Voiceover & Word-Level Timing:** Generate warm, curious science narration via **`edge-tts`** and extract word-level `WordBoundary` timestamps (`timings.json`) so every marker stroke, underline, arrow, and checkmark draws live on the exact spoken words.
3. **Tactile Whiteboard Sound Design:** Synthesize and mix subtle felt-tip marker-scratch / paper-wipe SFX and a light upbeat acoustic-pluck/piano underscore beneath the voiceover, mastered to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- Build reusable **Hand-Drawn Whiteboard Modules**: progressive `drawPath(d, progress)` strokes with optional moving marker nib, handwritten underlined headers, minimalist stick figures, thought bubbles, 2×2 comparison matrices, force/orbit arrows, Sharpie color accents, and drop-shadowed paper-cutout strips.
- Apply **`cinematic-skills`** for smooth infinite-whiteboard pans/wipes to fresh paper, motivated zoom-ins onto key sketches, Frame 0 clean poster title, and aspect-aware safe zones.
- Build a deterministic, beat-driven **`DirectorTimeline`** (`setTime(t)`) synced to `timings.json` and verified for forward/reverse seeking.

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/runtime errors**, authentic hand-drawn ink contrast on warm paper, generous uncluttered whitespace, zero overlapping handwritten labels or clipped diagrams, and tight word-to-stroke drawing sync.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
