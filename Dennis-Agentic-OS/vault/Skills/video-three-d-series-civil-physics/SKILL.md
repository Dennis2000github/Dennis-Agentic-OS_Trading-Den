---
name: video-three-d-series-civil-physics
description: >-
  End-to-end Three D Series-style 3D civil infrastructure & industrial physics explainer pipeline (Three.js + Vite + daylight 3D construction/terrain dioramas & pitch-black #000000 electromagnetic/kinematic cutaway lab, glowing cyan/red field arrows, English/Indian-English/Hindi neural TTS, headless Chrome WebGL capture, and -14 LUFS FFmpeg MP4 muxing). Use when the user asks to make a Three D Series-style civil engineering, construction, or industrial physics 3D video.
---

# Three D Series — 3D Civil Infrastructure & Industrial Physics Lab

End-to-end autonomous video production workflow for **Three D Series — 3D Civil Infrastructure & Industrial Physics Lab** (Three.js + Vite + Daylight 3D Terrain/Construction Dioramas & Pitch-Black `#000000` Electromagnetic/Kinematic Cutaway Lab + Neural TTS (English / Indian-English / Hindi) + Headless Chrome/Playwright WebGL capture + FFmpeg MP4 muxing).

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
- https://www.youtube.com/shorts/ZqzT6CfwVq4
- https://www.youtube.com/shorts/MM2DzKk_hoQ
- https://www.youtube.com/shorts/mx2jWELyuaI
- https://www.youtube.com/watch?v=qKncGd4pCds
- https://www.youtube.com/watch?v=l8dCxCMEXtg

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **Engineering-Evolution Storytelling Formula:** Direct functional hook (0–4s: *"How does X actually work?"* or *"X vs Y"*), **Naive First Design → Visible Failure Mode → Iterative Engineering Upgrade → Final Optimized System**, 3–5s causality beats, clear instructive narration tone, and clean summary comparison.
2. **Dual 3D Environment Grammar (Three.js-ready):**
   - **Mode A — Bright Daylight Civil/Infrastructure Diorama:** Crisp sunny blue sky, vibrant green terrain, animated flowing water/traffic/trains, concrete viaducts/dams/bridges assembled chronologically piece by piece.
   - **Mode B — Pitch-Black `#000000` Industrial Physics Lab:** Pure black void isolating metallic locomotives, copper induction coils, PCBs, batteries, or spacecraft so glowing physics overlays command 100% focus.
3. **3D Physics, Field & Energy-Flow Overlays:** Glowing **cyan (`#00F0FF`)** electric current pulses & velocity vectors, **crimson red (`#FF3B30`)** magnetic-field arrows / rising 3D `ENERGY` arrows / heat glows, translucent casing lift-offs exposing internal coils & circuits, and clean side-profile kinematic labels.
4. **Materials, Lighting & Post-Processing:** PBR copper coils, brushed steel linkages, matte concrete, asphalt markings, and animated water shaders; bright directional daylight shadows in Mode A vs. high-contrast metallic rim-lights + selective bloom on glowing current/energy paths in Mode B, finished with ACES tone mapping.
5. **Camera Choreography, Captions & Industrial Foley:** Aerial isometric sweeps for civil builds, locked side-profile tracking shots for trains/vehicles, and macro orbit dives into coils/mechanisms informed by **`cinematic-skills`**; clean sans-serif labels & safe-zone captions paired with grounded foley (rushing water, concrete thuds, train/traffic hum, electric buzz/pulse) mastered to **`-14 LUFS`**.

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Vertical `9:16` (`1080×1920`) *(Default)* — YouTube Shorts / Reels / TikTok 3D engineering explainer
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Narration Language:**
   - **English** *(Default)* / **Indian-English** / **Hindi (Devanagari captions)**
3. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 viral 45–75s 3D civil infrastructure or industrial physics explainer ideas** (e.g., *Why Train Overhead Wires Zigzag*, *How a Hydroelectric Dam Works*, *Flyover vs. Overbridge vs. Interchange*, *How Induction Stoves Heat Only the Pan*, or *How Underwater Tunnels Are Built*). For each idea, provide: **Title**, **0–4s Hook**, **Visual Mode (Daylight Civil Diorama vs. Pitch-Black Physics Lab + 3D Overlays)**, and **'Naive Failure → Engineering Fix' Payoff**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Problem-to-Fix Engineering Beat Sheet:** Write a crisp, instructive 45–75s script (or map the user's custom script) into **3–5s engineering beats** (Hook → Naive Design & Failure → Core Physics/Structural Principle → Optimized Final System).
2. **Voiceover & Word-Level Timing:** Generate articulate engineering narration via **`edge-tts`** (in chosen language) and extract word-level `WordBoundary` timestamps (`timings.json`) to drive construction drop-ins, cutaway reveals, current pulses, and captions.
3. **Industrial Foley & Clean Underscore:** Synthesize and mix grounded mechanical/environmental foley (rushing water, stone/concrete drop, electric current hum, metallic click, vehicle pass-by) + understated tech underscore beneath the voiceover, mastered to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- Apply **`threejs-skills`** to build either a **Daylight Civil Infrastructure Diorama** (animated water/traffic/step-by-step concrete & stone construction) OR a **Pitch-Black `#000000` Industrial Physics Lab** (metallic PBR coils/locomotives/cutaways + glowing cyan electric pulses & red 3D magnetic/energy arrows + selective bloom & ACES tone mapping).
- Apply **`cinematic-skills`** for aerial isometric sweeps, side-profile tracking shots, and macro cutaway dives with clean 3D/2D labels and aspect-aware safe zones.
- Build a deterministic, beat-driven **`DirectorTimeline`** (`setTime(t)`) synced to `timings.json` with clean pop-in captions and verified forward/reverse seeking.

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/WebGL errors**, physically plausible construction/kinematic alignment (zero floating pillars or misaligned linkages), unmistakable glowing force/current arrows, high readability in both daylight and pitch-black modes, safe-zone caption clearance, and tight audio-visual sync.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
