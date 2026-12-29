---
name: video-all-answers-science-paradox
description: >-
  End-to-end All Answers-style visual science, paradox & logic puzzle explainer pipeline (Vite + crisp blueprint SVG/Canvas/optional Three.js diagrams, live tabular-nums counters, naive-trap vs winning-proof comparisons, neural TTS with word-level sync, headless Chrome capture, and -14 LUFS FFmpeg MP4 muxing). Use when the user asks to make an All Answers-style paradox, math, or logic riddle video.
---

# All Answers — Visual Science, Paradox & Logic Puzzle Explainer

End-to-end autonomous video production workflow for **All Answers — Visual Science, Paradox & Logic Puzzle Explainer** (Vite + Crisp Blueprint SVG / HTML5 Canvas / Optional Three.js Physics & Logic Diagrams + Neural TTS (`edge-tts` with `WordBoundary` timestamps) + Headless Chrome/Playwright capture + FFmpeg MP4 muxing).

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
- https://www.youtube.com/watch?v=iuJF3pib56U
- https://www.youtube.com/shorts/xAFDEoCjark
- https://www.youtube.com/shorts/SNTF4ooQAn4
- https://www.youtube.com/shorts/jBK_XXa9Rqg
- https://www.youtube.com/shorts/eH5pvtImnUI

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **Paradox & Riddle Storytelling Formula:** Impossible-sounding question hook on Frame 0 (0–4s), visual setup of constraints, the *"intuitive trap"* (playing out why the obvious guess fails live), step-by-step visual proof (2–5s beats), and crisp *"aha!"* resolution.
2. **Minimalist Blueprint Vector Visual Language:** Deep blueprint navy radial canvas (`#080B1E` corners → `#17244B` center) with faint square drafting grid & 45° diagonal blueprint hatching for solid masses; crisp white monoline geometric silhouettes & wireframe globes; strict semantic color coding: Warm Amber (`#EDA355`) for active insight/numbers/light, Coral Red (`#E5555B`) for failed attempts/limits exceeded, Mint/Teal (`#5EEAD4`) for verified truths & winning solutions.
3. **Live Visual Proof Mechanics:** Animated `tabular-nums` step counters & running clocks/timers (`19 / 17` vs `17 / 17`), dotted orbital/crossing/photon trails, split-screen *"Attempt 1 vs. Solution"* comparisons, and rounded pill callout badges (`10 MIN, NOT 15`, `SAME SPEED, LONGER PATH`).
4. **Typography, Motion & Easing:** Technical monospace with slashed/dotted zeros and mandatory `font-variant-numeric: tabular-nums` so counters never jitter; snappy ease-out / spring-pop motion; zero paragraph clutter; 2–4 word center-bottom karaoke captions with active amber word in safe zones.
5. **Camera Framing & Sound Design:** Smooth 2D/2.5D zoom-ins onto active variables informed by **`cinematic-skills`**, crisp UI/clock-tick/fail-thud/aha-chime micro-SFX, and a light curious rhythmic underscore with a pre-reveal drop mixed under **`-14 LUFS`** narration.

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Vertical `9:16` (`1080×1920`) *(Default)* — YouTube Shorts / Reels / TikTok
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 viral 45–65s science paradox, counterintuitive math, or classic logic puzzle topic ideas** (e.g., Rope Around the Earth, Two-Fuse 45-Minute Timer, Monty Hall 100-Door Proof, Birthday Paradox 253 Pairs, or 100 Prisoners Loop Strategy). For each idea, provide: **Title**, **Impossible-Sounding Hook**, **Visual Proof / Interactive Diagram Shown**, and **Mind-Blowing 'Aha!' Payoff**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Step-by-Step Visual Proof Beat Sheet:** Write a crystal-clear, curiosity-driven 45–65s script (or segment the user's custom script) into **3–5s logical beats** (Hook → Rules → Naive Trap → Winning Insight → Verified Proof) with explicit counter, animation, and visual-state cues.
2. **Voiceover & Word-Level Timing:** Generate crisp explainer narration via **`edge-tts`** and extract word-level `WordBoundary` timestamps (`timings.json`) to drive diagram transitions, live counters, timer ticks, and burned-in captions.
3. **Curious Sound Design:** Synthesize and mix crisp micro-SFX (clock ticks, step pops, gentle fail-thud vs. aha-chime, slide whooshes) + a subtle minimalist curious underscore beneath the voiceover, mastered to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- Build genuinely animated, mathematically accurate visual proofs (moving travelers/planets/light pulses, live `tabular-nums` clocks & counters, *"Wrong Guess"* vs. *"Winning Trick"* comparisons, animated rule badges, and clean vector arrows/paths).
- Apply **`cinematic-skills`** for purposeful zoom-ins, reframing pans, Frame 0 poster composition, and aspect-aware safe zones (Shorts/Reels UI margins on `9:16`).
- Build a deterministic, beat-driven **`DirectorTimeline`** (`setTime(t)`) synced to `timings.json` with high-contrast pop-in captions and verified forward/reverse seeking.

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/runtime errors**, mathematically accurate counters/timers/labels on every step, zero typography overlap or clipping, crisp blueprint contrast, safe-zone caption clearance, and tight word-to-diagram sync.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
