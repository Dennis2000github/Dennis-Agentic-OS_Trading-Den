---
name: video-vox-editorial-explainer
description: >-
  End-to-end Vox-style editorial explainer video pipeline (Vite + HTML5/SVG/Canvas/Three.js mixed-media collage, yellow highlighter swipes, animated charts/maps, neural TTS with word-level sync, headless Chrome capture, and -14 LUFS FFmpeg MP4 muxing). Use when the user asks to make a Vox-style journalism or editorial explainer video.
---

# Vox — Editorial Mixed-Media & Data Explainer

End-to-end autonomous video production workflow for **Vox — Editorial Mixed-Media & Data Explainer** (Vite + HTML5/SVG/Canvas/Three.js WebGL motion graphics + Neural TTS (`edge-tts` with `WordBoundary` timestamps) + Headless Chrome/Playwright capture + FFmpeg MP4 muxing).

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
- https://www.youtube.com/watch?v=uK_1UiwTANw
- https://www.youtube.com/watch?v=OPInvKC5zRc
- https://www.youtube.com/watch?v=r0750q5e-Us

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **Journalistic Storytelling & Script Formula:** Cold-open hook structure (0–15s), thesis statement, chapter/act pacing, average shot/beat duration (4–7s), evidence-stacking cadence, narration tone (curious, authoritative, conversational), and closing synthesis.
2. **Editorial Typography & Highlighting System:** Headline serif vs. data sans-serif vs. monospace pairings, Vox yellow highlighter swipes/underlines (`#FFF200` / `#F5D800`), animated article/study quote callout cards, lower-third source citations, and keyword emphasis rules.
3. **Mixed-Media Collage & Visual Language:** Tactile paper/newsprint backgrounds, subtle film/halftone grain, cutout silhouettes with soft drop shadows, split-screen comparisons, archival document overlays, and concrete hex palette (warm off-white/cream paper, dark-mode data slate, charcoal ink, Vox yellow accents, muted editorial reds/teals).
4. **Data Viz, Maps, 3D & Motion Graphics:** Animated bar/line/timeline charts, map zoom-ins with pins & dotted route paths (2D SVG vs. Three.js 3D parallax), scale/percentage callouts, step-by-step diagram builds, and snappy editorial ease-out + subtle `8–12fps` posterize-time tactile texture.
5. **Composition, Camera Language & Sound Design:** Grid-aligned framing (`80px` safe margins on 16:9), camera pan/zoom choreography across infinite paper canvases informed by **`cinematic-skills`**, paper-rip/slide/match-cut transitions, subtle UI/paper-rustle/highlighter SFX, and `-14 LUFS` documentary audio pacing.

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Horizontal `16:9` (`1920×1080`) *(Default)* — YouTube / widescreen editorial explainer
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 compelling 90–120s Vox-style explainer topic ideas** (debunked everyday science, hidden economics behind consumer products, surprising urban/design history, or geopolitical/policy explainers). For each idea, provide: **Title**, **1-line Cold-Open Hook**, **Core Data/Visual Proof** (chart, map, 3D spatial diagram, timeline, or headline breakdown), and **Closing Insight**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Script & Beat Map:** Write a tight, journalistic 90–120s script structured into **3–4 mini-chapters** and **4–7s visual beats** (or segment the user's custom script verbatim) with explicit visual & camera cues (headline highlight, chart build, map pan/flyover, cutout collage, quote card).
2. **Voiceover & Word-Level Timing:** Generate documentary narration via **`edge-tts`** and extract word-level `WordBoundary` timestamps (`timings.json`) to drive beat cuts, yellow highlighter swipes, chart reveals, and synced editorial captions.
3. **Editorial Underscore & Micro-SFX:** Synthesize and mix a subtle documentary underscore (soft rhythmic marimba/pizzicato + low pad) and tactile micro-SFX (paper slides, ticks, pin pops) cleanly beneath the voiceover, mastered to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- **Aspect-Aware Layout & Safe Zones:** Adapt the editorial grid, card stacking (side-by-side for `16:9`, vertical stacked cards & larger bold typography for `9:16`, centered grid for `1:1`), and safe margins.
- **Editorial Design System:** Tactile paper/film grain canvas, Vox yellow highlighter wipe animations synced to exact spoken words, serif/sans/mono typography hierarchy, source-citation lower-thirds, and archival study/article callout cards.
- **Data Viz, Maps & 3D Components:** Animated charts/timelines, map/diagram builds, layered cutout cards with drop shadows; apply **`threejs-skills`** for 3D maps/globes/parallax and **`cinematic-skills`** for intentional camera pans, push-ins, and transitions.
- **Deterministic `DirectorTimeline`:** Synced directly to `timings.json` with `setTime(t)` verified for forward and reverse seeking.

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/runtime errors**, zero typography overflow or clipping, crisp chart/badge legibility, fine grain quality (no blocky artifacts on dark frames), highlighter-to-word timing sync, caption safe-zone clearance, and clean state resets.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
