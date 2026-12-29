---
name: video-pixelatepast-blocky-storytime
description: >-
  End-to-end Three.js blocky 3D character storytime pipeline (Roblox-style articulated blocky character rigs, swappable expressive 2D faces, stylized 3D town sets, dramatic faction conflicts, neural TTS with word-level sync, headless Chrome WebGL capture, and -14 LUFS FFmpeg MP4 muxing). Use when the user asks to make a PixelatePast or Roblox-style blocky 3D storytime video.
---

# PixelatePast — Blocky 3D Character Storytime (Roblox Style)

End-to-end autonomous video production workflow for **PixelatePast — Blocky 3D Character Storytime (Roblox Style)** (Three.js + Vite + Articulated Blocky 3D Character Rigs & Stylized 3D Town Sets + Neural TTS (`edge-tts` with `WordBoundary` timestamps) + Headless Chrome/Playwright WebGL capture + FFmpeg MP4 muxing).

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
- https://www.youtube.com/shorts/3PxOkfXCuKs
- https://www.youtube.com/shorts/UCxyQyPFwgE
- https://www.youtube.com/shorts/nZkoFTS4JTw
- https://www.youtube.com/shorts/WYVArFXXFEM
- https://www.youtube.com/shorts/rcPgz3t-D5M

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **Viral Storytime Script Formula:** Cold-open world-rule hook (0–4s, e.g., *"In this town, you're either X or Y..."*), escalating conflict beats (2–4s per shot), character stakes, dramatic turning point, and twist/cliffhanger ending.
2. **Blocky 3D Character Design & Animation (Three.js-ready):** Roblox/blocky stylized torso, pivoted arms/legs, beveled head, faction color-coding & outfits/accessories, swappable expressive 2D face decals (shocked, determined, sad, smirking), walk/sprint cycles, and dramatic acting poses.
3. **Stylized 3D World & Set Design:** Modular low-poly/blocky town architecture, faction banners/signage, clear visual contrast between opposing zones/colors (e.g., Blue vs. Orange), props, and atmospheric particles (rain, dust, glowing embers, speed lines).
4. **Lighting, Mood & Post-Processing:** Dramatic sunset/night/overcast sky lighting, directional shadows, warm-vs-cool rim lighting for hero silhouettes, atmospheric fog, subtle bloom on practical lights/eyes/banners, and ACES tone mapping.
5. **Camera Choreography, Captions & Audio Pacing:** Fast cinematic cuts informed by **`cinematic-skills`** (establishing wide → over-the-shoulder dialogue → tight face push-in → sprint tracking shot → climactic low-angle reveal), bold pop-in word-by-word storytime captions, and dramatic audio risers/hits/emotional underscore.

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Vertical `9:16` (`1080×1920`) *(Default)* — YouTube Shorts / Reels / TikTok
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 viral 45–60s Blocky 3D Storytime ideas** built around high-stakes fictional rules, divided towns/factions, secret friendships, or absurd-yet-emotional twists. For each idea, provide: **Title**, **1-line Hook**, **Core Visual Conflict (Faction A vs. Faction B)**, and **Climactic Twist / Cliffhanger**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Dramatic Beat Sheet:** Write a tight, gripping 45–60s storytime script (or segment the user's custom script) into **2–4s visual shots** with explicit character poses, facial expressions, and camera-cut cues.
2. **Voiceover & Word-Level Timing:** Generate expressive storytime narration via **`edge-tts`** and extract word-level `WordBoundary` timestamps (`timings.json`) to drive shot cuts, expression swaps, dramatic camera zooms, and pop-in captions.
3. **Cinematic Underscore & SFX:** Synthesize and mix a dramatic mood underscore (tense pulse → emotional swell) plus punchy transition SFX (whooshes, bass hits, footsteps/risers) beneath the voiceover, mastered to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- Apply **`threejs-skills`** to build articulated `BlockyCharRig` characters (torso, pivoted arms/legs, beveled head, faction color outfits/props, and dynamic Canvas-rendered 2D expressive faces), stylized modular 3D town environments, dramatic lighting/shadows, fog, bloom, and ACES tone mapping.
- Apply **`cinematic-skills`** for dynamic 3D storytelling camera work (establishing town wide, over-the-shoulder confrontations, tight dramatic face push-ins, tracking sprint shots, and climactic low-angle reveals) with aspect-aware safe zones.
- Build a deterministic, beat-driven **`DirectorTimeline`** (`setTime(t)`) synced to `timings.json` with bold pop-in word-by-word captions and verified forward/reverse seeking.

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/WebGL errors**, clean character grounding (no floating feet or limb clipping), readable facial expressions, strong faction color contrast, safe-zone caption clearance, and exact audio-to-caption timing sync.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
