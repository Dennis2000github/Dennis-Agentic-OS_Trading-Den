---
name: video-guldies-claymation-stopmotion
description: >-
  End-to-end Three.js stop-motion claymation video pipeline (procedural matte plasticine/fingerprint PBR clay shaders, stepped 12–15fps stop-motion quantization with clay boiling, squash-and-stretch morphs, pastel tabletop sets or miniature clay dioramas, tactile ASMR clay foley + optional voiceover, headless Chrome WebGL capture, and -14 LUFS FFmpeg MP4 muxing). Use when the user asks to make a Guldies-style claymation or stop-motion video.
---

# Guldies — Stop-Motion Claymation & ASMR Foley

End-to-end autonomous video production workflow for **Guldies — Stop-Motion Claymation & ASMR Foley** (Three.js + Vite + Procedural Plasticine/Fingerprint Clay Shaders, Morph-Target Clay Deformation & Stepped 12–15fps Quantization + Tactile ASMR/Clay Foley Synthesis (+ Optional `edge-tts`) + Headless Chrome/Playwright WebGL capture + FFmpeg MP4 muxing).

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
- https://www.youtube.com/watch?v=tZqIQmdSa1E
- https://www.youtube.com/watch?v=-5Wv3ih-0LM
- https://www.youtube.com/watch?v=Yg0BMSPkWp4
- https://www.youtube.com/watch?v=araFF9plBHQ&t=8s

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **Visual Storytelling & Transformation Formula:** Supports both **Dialogue-Free Satisfying Clay Morphs / Slapstick Comedy** (0–3s visual curiosity hook → surprising clay physics/metamorphosis beats every 2–4s → clever payoff/loop) AND **Narrated Claymation Storytime / Micro-Explainers**.
2. **Tactile Plasticine Clay Shader & Surface Imperfection (Three.js-ready):** Matte clay PBR (`roughness 0.75–0.88`, warm wrap feel), procedural thumbprint/fingerprint micro-bump maps, hand-pinched beveled silhouettes, pastel/earthy plasticine palettes (dusty rose `#B97D95`, pale sage-mint `#9AC5BA`, terracotta coral `#D97E6A`, periwinkle blue `#6E83B7`, warm peach `#E0B49B`), and subtle per-frame vertex displacement (*"clay boiling"*).
3. **Stepped Stop-Motion Kinematics & Morph Mechanics:** Quantized **`12fps` or `15fps`** stepped animation inside a `30fps` container; exaggerated squash-and-stretch bounces, clay puddle melts, mitosis splitting/merging, ribbon extrusions, and chunky blobby clay characters (wide slit mouth, stubby limbs, tiny handmade hats/props).
4. **Miniature Tabletop Sets, Lighting & Macro DOF:** Pastel tabletop studio cycloramas OR cozy miniature clay dioramas (pine forest, tiny cottage, kitchen counter, pool) lit by diffused overhead studio softboxes, soft grounded contact shadows, shallow macro DOF, vignette, and ACES tone mapping.
5. **Camera Discipline & Tactile ASMR Foley Sound Design:** Locked-off tripod tabletop shots or stepped miniature push-ins informed by **`cinematic-skills`**; hyper-satisfying frame-locked clay foley SFX (wet plops, rubbery pops, squishy stretches, soft thuds, wooden clacks) — standalone ASMR or tucked under `-14 LUFS` narration.

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Vertical `9:16` (`1080×1920`) *(Default)* — YouTube Shorts / Reels / TikTok
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Audio & Storytelling Mode:**
   - **Dialogue-Free Satisfying Claymation + ASMR Foley** *(Classic Guldies pure visual/sound-effects mode)*
   - **Narrated Claymation Story / Explainer** *(Warm `edge-tts` voiceover + word-synced captions + clay foley)*
3. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 viral 35–60s stop-motion claymation ideas** spanning satisfying clay morph loops, *Clay Boi* slapstick miniature comedy, and surreal clay-world stories. For each idea, provide: **Title**, **0–3s Visual Hook**, **Signature Clay Morphs / Miniature Props**, and **Satisfying Twist or Loop Payoff**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Stop-Motion Beat Sheet:** Write a tight 35–60s choreography sheet broken into **2–4s tactile beats** (specifying clay color palette, squash/stretch/morph targets, character poses, camera framing, and exact foley impact timestamps).
2. **Audio & Timing (`timings.json`):** Generate a deterministic foley/beat timeline (`timings.json`)—plus expressive **`edge-tts`** narration with `WordBoundary` timestamps if Narrated Mode is chosen.
3. **Hyper-Satisfying Clay Foley & Sound Design:** Synthesize and mix frame-locked tactile ASMR clay foley (squishy stretches, wet plops, rubbery pops, hollow wooden knocks, soft landings, gentle room tone) mastered to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- Apply **`threejs-skills`** to build custom **Plasticine Clay PBR Materials** (procedural fingerprint bump map, matte roughness, warm wrap lighting), **Stepped `12fps`/`15fps` Stop-Motion Quantization** with per-frame vertex *"clay boiling"*, squash-and-stretch/morph deformations, pastel tabletop cyclorama or miniature clay set, softbox lighting with grounded shadows, shallow macro DOF, and ACES tone mapping.
- Apply **`cinematic-skills`** for authentic miniature tabletop camera framing with aspect-aware safe zones.
- Build a deterministic, beat-driven **`DirectorTimeline`** (`setTime(t)`) synced to `timings.json` and verified for forward/reverse seeking.

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/WebGL errors**, authentic tactile clay look (never shiny plastic), grounded shadows (zero unintended floating), readable miniature framing & DOF, clean stepped stop-motion feel, and exact foley/caption sync.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
