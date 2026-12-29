---
name: video-zack-d-3d-explainer
description: >-
  End-to-end Zack D. Films-style 3D visual explainer pipeline (Three.js + Vite + clean stylized PBR/cutaway 3D models & physics simulations, ultra-tight 35–55s hooks, neural TTS with word-level sync, headless Chrome WebGL capture, and -14 LUFS FFmpeg MP4 muxing). Use when the user asks to make a Zack D. Films-style 3D explainer or 'what happens if' simulation.
---

# Zack D. Films — 3D PBR Visual & Physics Explainer

End-to-end autonomous video production workflow for **Zack D. Films — 3D PBR Visual & Physics Explainer** (Three.js + Vite + Clean Stylized PBR/Cutaway 3D Models & Physics Animations + Neural TTS (`edge-tts` with `WordBoundary` timestamps) + Headless Chrome/Playwright WebGL capture + FFmpeg MP4 muxing).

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
- https://www.youtube.com/shorts/BOQ7bYmEjIw
- https://www.youtube.com/shorts/55s4jBuVNFA
- https://www.youtube.com/shorts/ePPFoLQn_wo
- https://www.youtube.com/shorts/yFg_CkJnUAU
- https://www.youtube.com/shorts/y5AxNh-KsiE
- https://www.youtube.com/shorts/j4-TjOXh9mU
- https://www.youtube.com/shorts/v0iSrGWmJ3M
- https://www.youtube.com/shorts/7MJxHk4iv5E
- https://www.youtube.com/shorts/vHE_9gQSU1U

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **Ultra-Tight Script & Retention Formula:** Zero-fluff frame-1 hook (0–3s, often second-person *"you"* or an immediate visual question), 2–4s cause-and-effect beats, clear step-by-step escalation, calm-yet-gripping narration tone, and a crisp closing insight or loopable payoff (35–55s total).
2. **Stylized 3D PBR & Minimalist Set Language:** Clean, readable, slightly stylized 3D geometry (smooth bevels, tactile matte-plastic/wood/metal/organic PBR shaders, zero visual clutter—only the hero subject and 2–3 essential props in frame so every beat reads in under 0.5s).
3. **Visual Proof, Physics & Cutaway Grammar (Three.js-ready):** Translucent X-ray shells, glowing force/center-of-mass/signal indicators, interlocking parts, chemical/physical transformations, and smooth step-by-step demonstrations.
4. **Lighting, Depth of Field & Post-Processing:** Clean studio or softly blurred contextual environments, strong soft key light + crisp rim separation, grounded contact shadows, shallow macro DOF, selective glow/bloom on active highlights, and ACES filmic tone mapping.
5. **Camera Choreography, Captions & Sound Design:** Macro camera moves informed by **`cinematic-skills`** (tight push-ins, smooth hero orbits, overhead physics views, rapid beat cuts), high-contrast 1–3 word pop-in captions in safe zones, and crisp tactile foley SFX (clicks, clinks, whooshes, pops) over a subtle tension/curiosity bed.

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Vertical `9:16` (`1080×1920`) *(Default)* — YouTube Shorts / Reels / TikTok
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 viral 35–55s 3D visual explainer topic ideas** spanning counterintuitive physics, clever ancient/historical mechanisms, surprising human psychology/biology, or everyday science tricks. For each idea, provide: **Title**, **Frame-1 Visual Hook**, **Core 3D Demonstration / Physics Visual**, and **Satisfying Payoff**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Zero-Fluff Script & Visual Beat Sheet:** Write a razor-tight 35–55s script (or segment the user's custom script) into **2–4s visual beats** with explicit 3D action, physics/cutaway state, and camera cues.
2. **Voiceover & Word-Level Timing:** Generate crisp, fast-paced narration via **`edge-tts`** and extract word-level `WordBoundary` timestamps (`timings.json`) to drive beat cuts, physical actions, highlight glows, and 1–3 word pop-in captions.
3. **Tactile Foley SFX & Underscore:** Synthesize and mix crisp kinetic SFX (wood/metal clicks, sliding blocks, whooshes, signal pulses) + understated curiosity underscore beneath the voiceover, mastered to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- Apply **`threejs-skills`** for clean, tactile PBR 3D modeling, accurate physical/mechanical motion, translucent cutaway/X-ray highlights, force/indicator overlays, soft studio lighting with grounded shadows, shallow macro DOF, subtle bloom, and ACES tone mapping.
- Apply **`cinematic-skills`** for smooth, purposeful 3D camera choreography (macro push-ins, orbital inspection sweeps, top-down/profile physics angles, crisp beat cuts) with aspect-aware safe zones.
- Build a deterministic, beat-driven **`DirectorTimeline`** (`setTime(t)`) synced to `timings.json` with bold 1–3 word pop-in captions and verified forward/reverse seeking.

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/WebGL errors**, zero mesh interpenetration or floating geometry, unmistakable visual clarity on every beat, balanced studio lighting/shadows/DOF, safe-zone caption clearance, and tight audio-to-caption sync.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
