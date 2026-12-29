---
name: video-paint-explainer-comic-listicle
description: >-
  End-to-end Paint-Explainer-style MS-Paint comic & meme-face stickman listicle pipeline (Vite + SVG/Canvas oversized hand-drawn Wojak-adjacent heads on stick bodies, persistent white top entry banner, crude flat-painted MS-Paint backdrops, bold outlined red/yellow stat callouts, brisk conversational neural TTS, headless Chrome capture, and -14 LUFS FFmpeg MP4 muxing). Use when the user asks to make a Paint Explainer or Wojak/MS-Paint comic listicle video.
---

# The Paint Explainer — MS-Paint Comic & Meme-Face Listicle

End-to-end autonomous video production workflow for **The Paint Explainer — MS-Paint Comic & Meme-Face Listicle** (Vite + Crisp SVG / HTML5 Canvas Hand-Drawn Comic Character Rig, Crude MS-Paint Scenes & Top-Banner Listicle Engine + Neural TTS (`edge-tts` with `WordBoundary` timestamps) + Headless Chrome/Playwright capture + FFmpeg MP4 muxing).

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
- https://www.youtube.com/watch?v=4cjR90xjd3o
- https://www.youtube.com/watch?v=G_Nhqv2A-vk
- https://www.youtube.com/watch?v=JEmJ2JF3UQo
- https://www.youtube.com/watch?v=ZIl4S9piTEw
- https://www.youtube.com/watch?v=UPsfiEAm3vE

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **Rapid-Fire Listicle & Escalation Storytelling Formula:** Immediate curiosity hook (0–4s), rapid anthology/listicle structure (*"Entry 1 → Entry 2 → Entry 3"*, 15–30s each), brisk 1.5–3s visual gags, incredulous conversational narration tone, and punchy ironic twist at the end of every entry.
2. **Signature MS-Paint & Meme-Face Character Language:** Thin black stickman bodies topped with **oversized round hand-drawn / Wojak-adjacent expressive heads** with soft radial grey edge-shading, exaggerated eyes/brows/mouth swaps (smug, horrified, confused, scheming, unimpressed), crude hats/wigs/helmets, cloned crowd walls (`86,000 people`), and optional framed portrait cutouts on stick bodies.
3. **Stark White Canvas & Crude Flat-Painted Backdrops:** Clean pure-white (`#FFFFFF`) background for exposition and stark divider cards (`THE PROOF`), alternating with charmingly crude MS-Paint flat-shaded night streets, courtrooms, oceans, rockets, and scrolls beneath a **persistent white top entry banner** (`PROJECT ORION`, `THE BAT BOMB`).
4. **Typography, Outlined Callouts & Snappy Motion:** Rounded comic/marker typography (`Comic Neue` / `Comic Sans MS` / `Chalkboard SE` / `Patrick Hand`)—bold black all-caps in the top entry strip, plus **crimson-red (`#E53935`) or bright-yellow (`#FFD54F`) text with thick black outlines** for dates, names, and shocking stats; instant snap-cuts and sudden face-zoom pops.
5. **Camera Framing & Voice-First Comic Sound Design:** Hard cuts and sudden close-up punch-ins on expressive faces informed by **`cinematic-skills`**; clean brisk **voice-first audio mix (`-14 LUFS`, ~170–190 WPM)** with a light unobtrusive loop and crisp comic micro-SFX (pops, scribbles, dramatic thuds, entry whooshes).

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Horizontal `16:9` (`1920×1080`) *(Default)* — Classic YouTube listicle explainer
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 viral 60–110s Paint-Explainer-style listicle / mini-anthology topic ideas** (e.g., *3 Insane Engineering Projects That Almost Happened*, *3 Historical Heists Ruined by One Tiny Mistake*, *3 Bizarre Cold War Plans That Were Actually Real*, *3 Wild Survival Stories*, or *3 Everyday Inventions Created By Accident*). For each idea, provide: **Title**, **0–4s Hook**, **The 3–4 Rapid-Fire Entries & Comic Visual Gags**, and **Ironic Closing Punchline**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Listicle Script & Expression Beat Map:** Write a tight, conversational, darkly funny 60–110s script structured into **3–4 rapid-fire entries** and **2–3.5s visual beats** (or map the user's custom script) specifying the top banner title, character face expression, MS-Paint prop/scene, and bold red/yellow outlined stat callouts.
2. **Voiceover & Word-Level Timing:** Generate brisk conversational narration via **`edge-tts`** and extract word-level `WordBoundary` timestamps (`timings.json`) to drive entry-banner swaps, expression pops, crowd-clone reveals, and outlined callouts.
3. **Comic Micro-SFX & Clean Audio Mix:** Synthesize and mix crisp comic SFX (pops, whooshes, dramatic thuds, scroll flicks, stingers) with a light unobtrusive underscore beneath clear narration, mastered to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- Build a reusable **Meme-Face Stickman Rig** (thin stickman limbs + oversized round hand-drawn heads with soft radial grey shading + 8+ swappable comic expressions + crude hats/props + instant crowd-cloner).
- Build the **Persistent Top White Entry Banner**, stark white exposition cards, crude flat-shaded MS-Paint backdrops, and bold black-outlined red/yellow comic stat callouts.
- Apply **`cinematic-skills`** for snappy comedic cuts, sudden shocked-face punch-in zooms, Frame 0 clean thumbnail composition, and aspect-aware safe zones.
- Build a deterministic, beat-driven **`DirectorTimeline`** (`setTime(t)`) synced to `timings.json` and verified for forward/reverse seeking.

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/runtime errors**, unmistakable comedic facial expressions, crisp top-banner clearance, zero overlapping outlined callouts, clean white/painted scene contrast, and tight word-to-gag sync.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
