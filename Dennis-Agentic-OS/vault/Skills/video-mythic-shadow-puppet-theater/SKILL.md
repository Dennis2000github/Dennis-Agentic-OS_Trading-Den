---
name: video-mythic-shadow-puppet-theater
description: >-
  End-to-end mythic shadow-puppet & 2.5D folk puppet theater storytelling pipeline (Vite + articulated SVG/Canvas Tholu Bommalata/Kathputli brass-pinned puppet rigs, visible wooden control rods, backlit oil-lamp parchment glow, English/Indian-English/Hindi neural TTS with word-level sync, headless Chrome capture, and -14 LUFS FFmpeg MP4 muxing). Use when the user asks to make a mythology, folklore, or shadow-puppet storytelling video.
---

# Maya Effects — Mythic Shadow-Puppet & 2.5D Folk Theater

End-to-end autonomous video production workflow for **Maya Effects — Mythic Shadow-Puppet & 2.5D Folk Theater** (Vite + Articulated SVG / HTML5 Canvas 2.5D Puppet Rigging Engine + Optional Three.js Backlit Stage Lighting & Particles + Neural TTS (English / Indian-English / Hindi) + Headless Chrome/Playwright capture + FFmpeg MP4 muxing).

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
- https://www.youtube.com/shorts/3nSA6cCnwqY
- https://www.youtube.com/shorts/1SX68MS6bHc
- https://www.youtube.com/shorts/0u2_fzJv3j4
- https://www.youtube.com/shorts/VQZ-E-O6ImQ
- https://www.youtube.com/shorts/u19ge4Ot1WE
- https://www.youtube.com/shorts/hdmlZRUlWC0
- https://www.youtube.com/shorts/iWySH5Urmdc

**Locked Style Bible Pillars (ground & refine from inspected frames):**
1. **Mythic Irony & Sacred Tale Storytelling Formula:** Paradoxical or emotionally striking hook (0–5s: impossible curse, hidden sacrifice, or cosmic irony), theatrical stage setup, escalating mythic conflict/dialogue beats (3–6s), divine twist/climax, and resonant cosmic-origin or timeless-moral closing beat.
2. **2.5D Shadow-Puppet & Articulated Folk-Art Visual Language:** Backlit oil-lamp/parchment theater canvas (deep sepia-umber vignette `#18120B` glowing to warm amber-parchment `#D6A65C` center), `Tholu Bommalata` / `Kathputli` flat-vector puppets with bold dark outlines, visible circular brass-pin joints (shoulders, elbows, wrists, hips, knees, jaws/wings), translucent wooden control rods & overhead strings, layered temple arches/curtains/scalloped clouds, silhouette-to-lit transitions, and folk pigment palette (gold/ochre, vermilion/crimson, jade/teal, charcoal shadow).
3. **Puppet Rigging, Stagecraft & Atmospheric FX:** Hierarchical articulated SVG/Canvas limb rotation, pendulum sway on string-hung clouds/moons/stars, flickering diya lamps & fire pyres, rising golden ember/dust particles, glowing divine artifacts/auras (chakras, nectar pots, sun rays), plus optional Hindi/bilingual chapter-pill headers & speech bubbles.
4. **Typography, Bilingual Captions & Organic Motion:** Classic small-caps mythic serif (`Cinzel` / `Cormorant Garamond` for English; `Noto Serif Devanagari` / `Tiro Devanagari Hindi` for Hindi) with dark drop-shadow, celestial-teal or gold active-word highlighting in safe zones, and tactile puppet-bob motion curves.
5. **Theatrical Camera Framing & Sacred Sound Design:** Motivated 2.5D dolly-ins, slow stage pans, and silhouette-to-close-up cuts informed by **`cinematic-skills`**, paired with tanpura/bansuri drone, subtle tabla/damaru tension pulses, wooden puppet-rod clacks, fire crackle, temple bells/conch swells, and warm storyteller narration mastered to **`-14 LUFS`**.

---

## Phase 2: End-to-End 5-Stage Video Production Pipeline

### Stage 1: Format, Topic Pitch & Custom Script Option *(WAIT FOR USER APPROVAL)*
Before creating any project files, ask the user to confirm:
1. **Aspect Ratio & Resolution:**
   - Vertical `9:16` (`1080×1920`) *(Default)* — YouTube Shorts / Reels / TikTok
   - Alternate ratios: `9:16` (`1080×1920`), `16:9` (`1920×1080`), or `1:1` (`1080×1080`)
2. **Narration Language & Voice Tone:**
   - **English (Warm Mythic Storyteller)** *(Default)*
   - **Indian-English (Classic Folk Narrator)**
   - **Hindi / Hinglish (Devanagari captions + expressive Hindi narration)**
3. **Content Source — Pick a Pitch OR Enter Your Own Script:**
   - Propose **5 viral 60–110s mythology, ancient folklore, or sacred-paradox puppet story ideas** (e.g., *Why Ganesha Broke His Own Tusk*, *How Hanuman Mistook the Sun for a Mango*, *Why the Moon Waxes and Wanes — Daksha's Curse*, *How Savitri Outwitted Yama*, or *Narasimha's Dusk Riddle*). For each idea, provide: **Title**, **Paradoxical 0–5s Hook**, **Key Puppet Stage Scenes & Props**, and **Timeless Moral / Cosmic Origin Payoff**.
   - Explicitly invite the user to **either select one of the 5 pitches OR paste their own custom script/concept** (verbatim or rough draft).

**STOP and wait for the user's choices before proceeding to Stage 2.**

---

### Stage 2: Beat Sheet, Voiceover/Audio & Word-Level Timing
Once the user confirms their choices:
1. **Theatrical Puppet Beat Sheet:** Write a vivid, lyrical 60–110s narration script (or map the user's custom script) into **4–7s theatrical beats** (Mythic Hook → Shadow Setup → Rising Conflict/Dialogue → Divine Twist → Cosmic Origin/Moral) with explicit puppet rigs, poses, prop entrances, lighting cues, and silhouette transitions.
2. **Voiceover & Word-Level Timing:** Generate expressive storyteller narration via **`edge-tts`** (matched to chosen language/accent) and extract word-level `WordBoundary` timestamps (`timings.json`) to drive puppet gestures, jaw/arm swings, stage lighting shifts, and synced captions.
3. **Sacred & Theatrical Sound Design:** Synthesize and mix tanpura/flute bed, subtle tabla/percussion tension beats, wooden puppet-rod clacks, fire/diya crackle, divine shimmer/temple-bell swells, and dramatic silence drops beneath the voiceover, mastered to **`-14 LUFS`**.

---

### Stage 3: Modular Visual Engine Build (Matched to Chosen Aspect Ratio)
Build a complete, self-contained Vite project framed specifically for the chosen canvas (`1080×1920`, `1920×1080`, or `1080×1080`):
- Build genuinely **articulated puppet rigs** with hierarchical brass-pin joints (head tilt, torso lean, upper/lower arm & weapon/prop rotation, flapping wings/jaws) and visible translucent wooden control rods.
- Build layered 2.5D puppet-theater scenery: backlit parchment glow, foreground silhouette curtains/temple arches, string-hung swaying moons/stars/clouds, flickering diya lamps, and rising golden embers.
- Apply **`cinematic-skills`** for smooth dolly-ins, theatrical stage pans, silhouette-to-lit reveals, Frame 0 theater poster composition, and aspect-aware safe zones.
- Build a deterministic, beat-driven **`DirectorTimeline`** (`setTime(t)`) synced to `timings.json` with mythic small-caps serif (or Devanagari) pop-in captions and verified forward/reverse seeking.

---

### Stage 4: Visual, Technical & Sync QA (Self-Check & Fix)
- Using **`webapp-testing`** (or a dedicated headless Chrome/Puppeteer QA harness), build (`vite build`), serve `dist/`, and capture exact target-resolution PNG screenshots of **every single beat/shot** (plus a contact sheet) while verifying **forward and reverse seeking** on `window.DirectorTimeline.setTime(t)`.
- Verify **0 console/runtime errors**, clean puppet joint alignment (no detached limbs or awkwardly clipped rods), rich backlit contrast, zero caption overlap or clipping in safe zones, and tight word-to-gesture sync.
- Visually inspect the captured frames with your image-reading tool. Fix every visual, layout, contrast, or console error found, rebuild, and re-verify cleanly before final render.

---

### Stage 5: Final Render, Verification & Show Result
- Capture all frames at **30fps** (or **60fps** if requested) and pipe cleanly into FFmpeg to mux the final **MP4** (`libx264`, `-crf 18`, `-pix_fmt yuv420p`, `aac 192k`, `-movflags +faststart`) with the mastered **`-14 LUFS`** audio mix.
- Run a final verification (FFmpeg stream/codec/resolution/loudness check + encoded MP4 spot-check frame strip).
- **Show the final result:** automatically open/reveal the rendered MP4 on the user's machine (`open` on macOS, `start` on Windows, `xdg-open` on Linux) and deliver the clickable file path plus a concise summary of what was rendered.
