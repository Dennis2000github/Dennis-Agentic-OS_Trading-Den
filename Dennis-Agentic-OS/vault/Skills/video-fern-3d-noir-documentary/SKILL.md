---
name: video-fern-3d-noir-documentary
description: >-
  End-to-end Fern-style 3D investigative documentary pipeline (Three.js + Vite + atmospheric 3D noir dioramas, minimalist stylized figures, dark-mode 3D tactical maps, investigative HUD overlays, neural TTS with word-level sync, headless Chrome WebGL capture, and -14 LUFS FFmpeg MP4 muxing). Use when the user asks to make a Fern-style 3D thriller documentary.
---

# Fern — 3D Noir Investigative Documentary

End-to-end autonomous video production workflow for **Fern — 3D Noir Investigative Documentary** (Three.js + Vite + Atmospheric 3D Noir Dioramas & Tactical 3D Maps + Neural TTS (`edge-tts` with `WordBoundary` timestamps) + Headless Chrome/Playwright WebGL capture + FFmpeg MP4 muxing).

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
- https://www.youtube.com/watch?v=xV82vkJ5Pjw
- https://www.youtube.com/watch?v=a4EcjsnM6ro
- https://www.youtube.com/watch?v=_SH-lINJoZQ
- https://www.youtube.com/watch?v=aVA7aXOH1pk
- https://www.youtube.com/watch?v=PmtFtWVrxFE

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **Thriller Documentary Storytelling & Pacing:** Cold-open mystery/stakes hook (0–15s), calm deadpan investigative narration tone, chaptered act escalation, 4–7s deliberate cinematic beats, evidence reveals, and haunting/thought-provoking closing synthesis.
2. **Stylized 3D Diorama & Character Language (Three.js-ready):** Minimalist stylized/faceless 3D human figures (clean silhouette posture, subtle gestures, matte clay/cloth materials) inside moody, uncluttered architectural sets (offices, server rooms, shipping ports, city blocks, covert facilities).
3. **3D Tactical Maps, Satellites & Investigative HUD Overlays:** Dark-mode 3D terrain/globe flyovers, glowing route arcs, target rings, red/amber alert highlights, minimal monospace dossier tags (`DATE // LOCATION // FILE`), timeline bars, and evidence/document callout cards.
4. **Noir Chiaroscuro Lighting, Atmosphere & Post-Processing:** Deep midnight-blue/slate shadows vs. warm amber/sodium-vapor/crimson practical accents (desk lamps, glowing screens, headlights, red warning lights), dense atmospheric fog, rain/dust particles, selective bloom, shallow DOF, subtle film grain, vignette, and ACES filmic tone mapping.
5. **Camera Choreography, Captions & Sound Design:** Deliberate cinematic camera language informed by **`cinematic-skills`** (slow creeping push-ins, crane pull-backs, overhead surveillance shots, map-to-street match cuts), clean minimal documentary subtitles, and brooding synth-drone / ticking-pulse / sub-bass hit audio pacing.

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Horizontal `16:9` (`1920×1080`) *(Default)* — YouTube widescreen documentary
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 compelling 90–120s investigative mini-documentary topic ideas** (high-stakes cyber heists, bizarre corporate/supply-chain mysteries, covert espionage operations, financial frauds, or geopolitical chokepoints). For each idea, provide: **Title**, **1-line Suspense Hook**, **Signature 3D Diorama & Tactical Map Set-Pieces**, and **Closing Reveal**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Chaptered Investigative Script & Shot Sheet:** Write a tight, suspenseful 90–120s documentary script structured into **3–4 chapters** and **4–7s visual shots** (or segment the user's custom script) with explicit 3D diorama staging, map flyover, lighting mood, and HUD overlay cues.
2. **Voiceover & Word-Level Timing:** Generate calm, authoritative investigative narration via **`edge-tts`** and extract word-level `WordBoundary` timestamps (`timings.json`) to drive scene cuts, HUD dossier reveals, map trajectory arcs, and clean subtitles.
3. **Thriller Underscore & Atmospheric SFX:** Synthesize and mix a brooding documentary underscore (deep ambient synth drone, subtle rhythmic tension pulse, muted sub-bass hits on reveals) + subtle foley SFX (computer hums, telemetry pings, distant rain/whooshes) beneath the voiceover, mastered to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- Apply **`threejs-skills`** to build moody 3D architectural dioramas, stylized minimalist 3D figures, dark-mode 3D tactical maps with animated glowing trajectory arcs and target pins, chiaroscuro practical lighting + shadows, volumetric-feel fog, rain/dust particles, selective bloom, shallow DOF, subtle film grain, and ACES tone mapping.
- Apply **`cinematic-skills`** for deliberate thriller camera choreography (slow creeping dolly push-ins, crane scale pull-backs, overhead surveillance angles, map-to-street transitions) paired with crisp monospace investigative HUD tags (`LOCATION // DATE // FILE`) and aspect-aware safe zones.
- Build a deterministic, beat-driven **`DirectorTimeline`** (`setTime(t)`) synced to `timings.json` with clean editorial captions and verified forward/reverse seeking.

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/WebGL errors**, readable shadow/highlight contrast (moody but never crushed into muddy black), clean 3D geometry with zero clipping, legible HUD/map labels, safe-zone subtitle clearance, and tight audio-visual sync.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
