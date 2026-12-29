---
name: video-aimkid-rubber-hose-cartoon
description: >-
  End-to-end aimkid-style kinetic rubber-hose 2D cartoon animation pipeline (Vite + SVG/Canvas Bezier bendy noodle limbs, extreme squash-and-stretch smear frames, flat pop-candy cel fills, curved fisheye backgrounds, BPM-locked synth/cartoon foley + optional voiceover, headless Chrome capture, and -14 LUFS FFmpeg MP4 muxing). Use when the user asks to make a rubber-hose, retro-bouncy, or aimkid-style kinetic 2D cartoon.
---

# aimkid — Kinetic Rubber-Hose 2D Cartoon Animation

End-to-end autonomous video production workflow for **aimkid — Kinetic Rubber-Hose 2D Cartoon Animation** (Vite + Crisp SVG / HTML5 Canvas Bezier Rubber-Hose Limb Rigging, Squash-and-Stretch Smear Frames & Fisheye 2D Perspective Engine + BPM-Synced Music/Cartoon Foley Synthesis (+ Optional `edge-tts`) + Headless Chrome/Playwright capture + FFmpeg MP4 muxing).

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
- https://www.youtube.com/watch?v=u3k294XXgR8
- https://www.youtube.com/watch?v=pIbGTG9NCg4
- https://www.youtube.com/watch?v=hsKV_jdd5PM
- https://www.youtube.com/watch?v=WZvfTyS1qb8
- https://www.youtube.com/watch?v=hR6Wg-TFLV4

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **Beat-Locked Visual Comedy & Storytelling Formula:** Supports both **Music-Driven Beat-Synced Kinetic Shorts** (high-energy 128–150 BPM groove where every pose, jump, smash cut, and color flip lands strictly on musical beats) AND **Narrated Bouncy Rubber-Hose Comedy / Micro-Stories** (0–3s chaotic hook → escalating slapstick physical gags every 1.5–3s → punchy payoff).
2. **Bold Ink-Outline & Flat Pop-Candy Character Language:** Spiky-furred or geometric stylized cartoon mascots with bold uniform black outlines (`3–4px`), oversized oval cartoon eyes (white sclera + expressive pupils, pie-cut/arc blinks, rosy cheeks), Bezier rubber-hose noodle arms/legs with oversized cartoon mitts, and pure flat cel-color fills.
3. **Hyper-Elastic Motion, Smear Frames & Impact VFX:** Extreme squash-and-stretch volume preservation, multi-limb/spinning-wheel smear frames on fast turns, foreshortened foreground hands, radial comic speed lines, 1–2 frame high-contrast **impact frames** on hard beats, and playful `12–15fps` stepped snap blended with smooth Bezier arcs.
4. **Pop-Candy Palettes & Curved Fisheye-Perspective Sets:** Neon-pastel palettes (electric canary `#FFE047`, cherry red `#EF3E4A`, hot magenta `#FF6BCE`, cyan sky `#7CE8FF`, acid lime `#5CFF6A`, deep royal purple `#3A1F6E`) with instant beat-drop palette swaps; tilted curved-horizon backgrounds and bold hand-lettered comic title bursts.
5. **Dynamic Cartoon Camera & Bouncy Audio Design:** Whip pans, extreme Dutch tilts, kinetic punch-in zooms, and screen-shake hits informed by **`cinematic-skills`**; upbeat synth-pop/swing-electro groove + classic bouncy cartoon foley (rubber stretches, boings, zip whooshes, pop hits) mastered to **`-14 LUFS`**.

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Horizontal `16:9` (`1920×1080`) *(Default)* — Classic widescreen kinetic cartoon
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Audio & Storytelling Mode:**
   - **Music-Driven Beat-Synced Kinetic Cartoon** *(Classic aimkid pure rhythm + bouncy visual storytelling)*
   - **Narrated Bouncy Rubber-Hose Comedy / Explainer** *(Energetic `edge-tts` narration + word-synced comic captions + cartoon SFX)*
3. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 viral 35–60s kinetic rubber-hose cartoon ideas** (e.g., *Cat vs. Red Laser Dot at 140 BPM*, *Late for Work: The Rubber-Hose Sprint*, *Tiny Ghost Haunting a Neon House*, *The Impossible Pancake Race*, or *Caffeine Turning Your Brain Into a Pinball Machine*). For each idea, provide: **Title**, **0–3s Chaotic Hook**, **Signature Squash/Smear Gags & Palette Swaps**, and **Explosive Payoff or Seamless Loop**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Beat-Locked Cartoon Storyboard:** Write a tight 35–60s kinetic storyboard broken into **1.5–3s high-energy beats** specifying character poses, squash-and-stretch extremes, smear/impact frames, fisheye camera tilts, and color-palette flips.
2. **Audio & Timing (`timings.json`):** Generate an upbeat **132–144 BPM synth-pop / swing-electro groove** + bouncy cartoon foley SFX locked to a deterministic beat grid (`timings.json`); if Narrated Mode, also generate high-energy **`edge-tts`** narration with `WordBoundary` timestamps cleanly mixed above the groove, mastered to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- Build a reusable **Rubber-Hose Character Rig** (quadratic/cubic Bezier bendy noodle limbs, squash-and-stretch body deformer, oversized oval eyes with 6+ wild expressions, smear-frame generator, and flat pop-candy cel fills with bold `3–4px` black outlines).
- Build dynamic **Curved-Horizon / Fisheye 2D Sets**, radial comic speed lines, 1–2 frame high-contrast impact flashes, and beat-triggered neon palette swaps.
- Apply **`cinematic-skills`** for whip pans, extreme Dutch tilts, kinetic screen shakes, Frame 0 punchy poster composition, and aspect-aware safe zones.
- Build a deterministic, beat-driven **`DirectorTimeline`** (`setTime(t)`) synced to `timings.json` and verified for forward/reverse seeking.

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/runtime errors**, unmistakable bold character silhouettes against vibrant backgrounds, smooth rubber-hose Bezier limb attachment (zero detached joints), crisp safe-zone framing, and tight beat/audio sync.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
