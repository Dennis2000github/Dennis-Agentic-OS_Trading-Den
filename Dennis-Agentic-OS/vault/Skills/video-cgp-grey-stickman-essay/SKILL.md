---
name: video-cgp-grey-stickman-essay
description: >-
  End-to-end CGP Grey-style stick-figure infotainment video essay pipeline (Vite + crisp SVG/Canvas stick-figure host with glasses, flag-wearing personified nations, pull-down lecture screens, vector maps/charts/clipboards, brisk deadpan voice-first neural TTS with word-level sync, headless Chrome capture, and -14 LUFS FFmpeg MP4 muxing). Use when the user asks to make a CGP Grey-style stick-figure explainer.
---

# CGP Grey — Stick-Figure Deadpan Infotainment Essay

End-to-end autonomous video production workflow for **CGP Grey — Stick-Figure Deadpan Infotainment Essay** (Vite + Crisp SVG / HTML5 Canvas Stick-Figure Rigging, Vector Maps, Charts & Lecture-Screen Props + Optional Three.js Globe/Map Projections + Fast-Paced Neural TTS (`edge-tts`) + Headless Chrome/Playwright capture + FFmpeg MP4 muxing).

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
- https://www.youtube.com/watch?v=m4O0Z6B08Ow
- https://www.youtube.com/watch?v=HSRmfNDk87s
- https://www.youtube.com/watch?v=58SrtQNt4YE
- https://www.youtube.com/watch?v=n1KgxqEQn0A
- https://www.youtube.com/watch?v=xfPKwJ7Qukc

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **Deadpan Infotainment Storytelling Formula:** Direct, curiosity-provoking premise hook (0–5s), structured logical escalation (*"Why this weird system exists → why the obvious fix breaks → Option 1 / Option 2"*), rapid-fire 1–3s visual beats, dry visual irony & running gags (tombstones, exasperated sighs, literalized metaphors), and punchy verdict.
2. **Signature Stick-Figure & Neutral-Stage Visual Language:** Clean flat mid-grey (`#A8A8A8`–`#B8B8B8`) or minimalist lecture-room canvas; bold black-outlined stick-figure host (circular head, rectangular glasses, snappy mouth/brow/arm pose swaps, desk + steaming mug + pull-down projection screen); personified nations/states wearing miniature flag tunics, crowns, or hats; crisp flat-shaded vector maps, coins, flags, clipboards, and chalkboards.
3. **Visual Proof, Charts & Comedic Prop Mechanics:** Instant-read bar charts & red/green trend arrows (crimson = loss/broken, emerald = profit/fix), full-width crimson editorial chapter bars (`OPTION 1 | KILL THE QUARTER`), handwritten-style clipboard checklists, pull-down screen slide swaps, and literal visual props landing on exact spoken words.
4. **Typography, Snappy Cuts & Minimalist Motion:** Editorial small-caps serif (`Georgia` / `EB Garamond`) for chapter headers paired with bold sans / handwritten marker for clipboards and chart labels; crisp snap-cuts, pop-in transforms, and snappy ease-out slides.
5. **Camera Framing & Voice-First Sound Design:** Clean static lecture framing punctuated by motivated punch-in zooms, map pans, and hard comedic cuts informed by **`cinematic-skills`**; ultra-clean **voice-first audio mix (`-14 LUFS`, ~175–195 WPM articulate deadpan pacing)** with little to no constant background music, accented only by sparse razor-sharp micro-SFX (projector click, coin clink, chalk scratch, stamp thud, crisp whoosh).

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Horizontal `16:9` (`1920×1080`) *(Default)* — Classic YouTube infotainment essay
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 viral 60–120s CGP Grey-style explainer topic ideas** (weird geography borders, broken everyday systems, hidden aviation/infrastructure rules, absurd laws, or voting/economics paradoxes — e.g., *Why Airport Codes Make No Sense*, *Why Daylight Saving Time Won't Die*, *Why Paper Sizes (A4) Beat US Letter*). For each idea, provide: **Title**, **Deadpan 0–5s Hook**, **Signature Stick-Figure Gags & Vector Diagrams**, and **Punchy Closing Payoff**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Rapid-Fire Visual Gag & Diagram Beat Sheet:** Write a tight, zero-fluff, dryly witty 60–120s script (or map the user's custom script) into **2–4s visual beats** (Hook → Why It Exists → The Absurd Complication → Option 1 / Option 2 → Punchy Verdict) with explicit stick-figure expressions, lecture-screen swaps, chart cues, and visual gags.
2. **Voiceover & Word-Level Timing:** Generate articulate, brisk (~180 WPM) explainer narration via **`edge-tts`** and extract word-level `WordBoundary` timestamps (`timings.json`) so every prop pop, pose swap, and punchline hits on the exact millisecond.
3. **Voice-First Sound Design:** Synthesize and mix sparse tactile micro-SFX (projector click, coin clink, stamp thud, chalk/pen scratch, comic ding, subtle whoosh) with dry voice dominance (minimal or zero music bed), mastered to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- Build a reusable **Stick-Figure Character System** (glasses-wearing host with swappable eyes/brows/mouths/arm gestures + personified characters wearing miniature flags, hats, or badges).
- Build crisp **Lecture-Stage & Explainer Modules**: desk + steaming mug + pull-down projection screen, crimson editorial chapter banners (`OPTION 1 | ...`), animated red/green bar & trend charts, vector maps, and handwritten-style clipboard lists.
- Apply **`cinematic-skills`** for motivated punch-in cuts, map pans, Frame 0 clean thumbnail composition, and aspect-aware safe zones.
- Build a deterministic, beat-driven **`DirectorTimeline`** (`setTime(t)`) synced to `timings.json` and verified for forward/reverse seeking.

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/runtime errors**, clean stick-figure proportions & expression readability, zero overlapping chart labels or clipped props, high contrast against the neutral grey/white canvas, and exact word-to-gag sync.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
