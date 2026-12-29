---
name: video-ghibli-anime-cooking-asmr
description: >-
  End-to-end Cozy Ghibli-style anime cooking ASMR video pipeline (Vite + still-to-film 2.5D depth-parallax gouache watercolor anime plates + Three.js WebGL falling monsoon rain, curling volumetric steam, lantern flicker & sizzle shaders + layered culinary/rain ASMR soundscape, headless Chrome WebGL capture, and -14 LUFS FFmpeg MP4 muxing). Use when the user asks to make a cozy anime cooking, Ghibli food, or rainy monsoon kitchen ASMR video.
---

# Desi Ghibli Kitchen — Cozy Ghibli-Style Anime Cooking ASMR

End-to-end autonomous video production workflow for **Desi Ghibli Kitchen — Cozy Ghibli-Style Anime Cooking ASMR** (Vite + `still-to-film` 2.5D Depth-Parallax Illustrated Plates + Three.js / WebGL Atmospheric Rain, Rising Steam, Lantern Flicker & Sizzle Shaders + Layered Culinary/Monsoon ASMR Soundscape (+ Optional Soft `edge-tts`) + Headless Chrome/Playwright WebGL capture + FFmpeg MP4 muxing).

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
- https://www.youtube.com/watch?v=lujyaZ5Gqhg
- https://www.youtube.com/watch?v=l6FCkbk5wug
- https://www.youtube.com/watch?v=VVaBZSUobu4
- https://www.youtube.com/watch?v=lSdUWamdal0
- https://www.youtube.com/watch?v=WR1QRYAuHk4

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **Meditative Culinary Storytelling Arc:** Unhurried, cozy 5–8s visual beats with zero rushed jump cuts: *Atmospheric Weather Establishing Shot (rainy veranda / village lane / railway tea stall) → Gathering & Prepping Ingredients → Close-Up Cooking Action → Sizzling Macro Food Hero Shot (bubbling gravy, melting butter, rising steam) → Pouring Hot Tea & Warm Sharing Finale*.
2. **1990s Gouache / Watercolor Anime Art Direction:** Soft hand-inked linework, lush hand-painted gouache textures (weathered wood, corrugated tin roofs, brass pots, steel masala boxes, woven fabrics), consistent character design across shots, and glossy highlights on hot oil, butter, and broth.
3. **Warm-vs-Cool Atmospheric Color & Lighting Contrast:** Cool misty monsoon blues, rain-slicked slate teal, and wet foliage (`#2E5B6B`, `#4A808D`, `#588B5D`) outside vs. glowing amber kerosene lanterns, warm chulha/gas flames, and rich golden-crimson simmering dishes (`#F6A93B`, `#E05328`, `#FFD875`) inside.
4. **2.5D Depth-Parallax & Live Procedural Atmospheric FX (Three.js / WebGL):** Illustrated plates animated via **`still-to-film`** depth parallax + living motion inside every frame: angled falling monsoon rain streaks, puddle ripples, curling volumetric white steam plumes, sizzling heat shimmer, drifting warm dust motes, and flickering lantern glow.
5. **Camera Choreography & Layered Culinary ASMR Sound Design:** Slow gentle dolly push-ins, subtle pans, and silky cross-dissolves informed by **`cinematic-skills`**; rich **No-Talking Culinary ASMR Soundscape** (rain on tin roof, distant thunder, crisp chopping, sizzling butter & simmering curry, steel/brass utensil clinks, pouring hot chai) mastered gently to **`-14 LUFS`**.

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Horizontal `16:9` (`1920×1080`) *(Default)* — Classic widescreen Ghibli cooking ambience
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Audio Mode:**
   - **Pure Culinary & Rain ASMR (No Talking)** *(Default — authentic Desi Ghibli Kitchen vibe)*
   - **Cozy ASMR + Soft Lo-Fi Acoustic Bed**
   - **Soft Cozy Story Narration + ASMR** *(Gentle `edge-tts` narration + minimal poetic subtitles)*
3. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 atmospheric 45–75s Ghibli-style anime cooking scenes** (e.g., *Monsoon Night Masala Chai & Hot Pakoras at a 1990s Railway Stall*, *Midnight Ramen in a Rainy Tokyo Alley*, *Butter-Sizzling Street Pav Bhaji Under a Blue Monsoon Tarp*, *Wood-Fired Mountain Cabin Winter Stew*, or *Morning South Indian Filter Coffee & Crispy Dosa on a Misty Veranda*). For each idea, provide: **Title**, **Weather & Setting Mood**, **5 Key Illustrated Cooking Shots (including Macro Food Hero Shot)**, and **Signature ASMR Audio Layers**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Meditative Shot List & Visual Continuity Sheet:** Design **6–8 cohesive 5–8s shots** (Establishing Weather → Ingredient Prep → Stove/Tawa Action → Macro Sizzling Food Close-Up → Pouring/Plating → Cozy Final Serve) with locked character appearance, warm-vs-cool palette, and cross-dissolve cues.
2. **Ghibli-Style Illustrated Plates:** Generate/craft high-resolution, consistent **1990s gouache watercolor anime plates** for every shot so every pot, shelf, character, and dish looks hand-painted and cohesive.
3. **Immersive Culinary & Weather ASMR Mix (`timings.json` + `-14 LUFS`):** Synthesize and layer steady monsoon rain on tin roof, distant soft thunder, rhythmic chopping, sizzling butter/tawa bubbles, simmering pot boil, utensil clinks, and hot tea pouring (plus optional lo-fi bed or soft `edge-tts` narration), mastered gently to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- Apply **`threejs-skills`** to render each illustrated plate with subtle depth-parallax camera drift and living foreground/midground atmospheric FX: angled falling rain streaks, volumetric curling white steam plumes rising above hot dishes/cups, flickering warm amber lantern & stove glow, subtle heat shimmer, soft vignette, and ACES filmic grading.
- Apply **`cinematic-skills`** (`still-to-film` + `shot-director`) for slow meditative dolly push-ins, gentle pans, and silky cross-dissolves (zero jarring cuts or cluttered UI).
- Build a deterministic, beat-driven **`DirectorTimeline`** (`setTime(t)`) synced to `timings.json` and verified for forward/reverse seeking.

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/WebGL errors**, zero parallax border-edge gaps, natural steam placement above hot dishes/cups, balanced warm-vs-cool lighting without blown-out highlights, clean cross-dissolves, and tight ASMR-to-action sync.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
