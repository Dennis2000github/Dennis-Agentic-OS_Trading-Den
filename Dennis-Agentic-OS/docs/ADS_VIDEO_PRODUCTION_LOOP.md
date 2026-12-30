# The Ads Video Production Loop — character + product + reference motion

_Implemented: 2026-12-26. This is the end-to-end loop from product link to a
generated video where the character wears the product and follows the
reference video's motion._

## The loop, step by step

1. **Attach a product** — COSMOS → Ads division → paste the affiliate link →
   **Craft**. The agent fetches the product, verifies the URL, downloads
   originals and crafts product images (the craft prompt already includes the
   character block when a character is selected, so crafted images can show
   the product worn/styled).

2. **Select the character** — Details modal → **Change Subject Mode** →
   Character Sheet → pick (or upload) a sheet. The recommendation stores
   `subject_mode: "character"` + the character's reference media ids.

3. **Attach the reference video (motion control)** — Details modal →
   **Format** → the Format Library opens as a horizontal tab list → click the
   format tab → paste the TikTok / YouTube / Facebook link (or upload) →
   **Add link** with a Clip duration (10–60s). The agent:
   - downloads the clip (yt-dlp, impersonation-aware, HEVC→H.264 normalized),
   - probes it, detects the scene beats,
   - names the reference after the video title,
   - writes the recipe as a **Vault skill** (`ads-reference-*`),
   - the video plays with sound; the **speaker icon** on the card toggles
     this reference to **Silent render** (no speech, no music downstream).

4. **Or pick the skill as the Ads Style** — Details → Change Ads Style: the
   dropdown lists every Vault reference skill (they survive deleting the
   video). Selecting one freezes the recipe into the brief.

5. **Produce** — card → **Produce** → the production review shows:
   - Title (+ SEO suggest), creative direction (Ads Style/recipe + beats +
     silent rule),
   - **Video model (free tier)** dropdown — Wan 2.1 (Hugging Face free) or a
     Veo model (Google AI free key); the default follows what's configured,
   - aspect ratio, subject mode, crafted/original references.
   **Confirm** → `start_production` builds the GENESIS project.

## What each scene becomes (the free-tier render)

| Scene | Engine | What it does |
|---|---|---|
| Hook (image) | free `auto` → Gemini w/ key (Pollinations fallback) | Uses the **character sheet + crafted product images as inline references** — dresses the character in the product, keeps identity |
| Product showcase (video) | chosen video engine (HF Wan 2.1 / Veo) | Animates the dressed character following the reference recipe ("first ~Ns of the structure") + the silent rule |
| CTA (image) | free `auto` | Closing frame, character + product, identity preserved |

The render loop (`genesis_render._generate_missing_media`) runs free jobs and
paid-registry jobs side by side, polls both, attaches each output to its
scene, assembles the final video with ffmpeg, and lands it in the project.

## Setup required per engine

- **Gemini image edits / Veo video** — free Google AI key
  (aistudio.google.com) in Provider Setup (`google_veo`).
- **Wan 2.1 video** — free Hugging Face token
  (huggingface.co/settings/tokens) → `/api/studio/free/credentials`
  with `{"provider": "huggingface", "token": "..."}` (or `HF_TOKEN` env).
- Neither configured → the render fails with an honest, actionable error.

## Fallback contract (unchanged)

If the character can't be used (format doesn't support Character mode, no
sheet) or the reference isn't ready, production degrades to **Faceless with
the format's seeded prompt** and writes the fallback note on the render.

---

# Motion control + materials engines (2026-12-30 update)

## What "motion control" now means in Format mode

A Format Library reference carries a **visual motion timeline** (bounded
keyframes + one vision pass): per-beat actions with semantic intent, camera
direction and confidence. Production mirrors the reference **beat by beat**:

- each timeline beat becomes its own video scene (≤ 4, capped), prompted
  **motion-first** — "MOTION CONTROL — mirror the reference video, beat 1 of 3
  (0.0–4.0s): holds the blouse toward the camera…" — with the camera
  direction, product-fidelity constraint and preserved accessories following.
- the recommendation's **duration syncs to the reference's coverage** when the
  reference is selected (and at production build time), so the configured Ads
  duration always matches what the mirrored structure covers.
- structural-only references (no vision pass) keep the single-showcase
  behaviour; the reference card shows **Motion ✓** vs **Structure only** with a
  **Re-analyze motion** button.

## Materials reach the engine

| Material | Image scenes | Motion-controlled video scenes |
|---|---|---|
| Reference motion (timeline) | — | prompt (per beat) |
| Reference video file | — | `video_urls` param (reference-driven engines) |
| Product images | ✓ | `image_urls[0]` (free) / `image_urls` (reference-driven) |
| Character sheet | ✓ | free: rides in the video plan; reference-driven: `image_urls` |
| Accessories (detected) | — | prompt (kept consistent with the reference) |

## Engine selection (capability-based, never hardcoded)

At production build time the workflow ranks **every configured provider's**
live video models — the official Higgsfield API and the **genmedia-mcp MCP
server** (`uvx --from git+https://github.com/Hikhakk/genmedia-mcp
genmedia-mcp`, configured under Studio → MCP with the stored Higgsfield keys):

1. `reference_to_video` models (accept the reference video **and** reference
   images — Seedance 2.5, Wan 2.6/2.7/3.0, Kling Omni…),
2. `motion_transfer`, then
3. `image_to_video` (one conditioning image).

The production review shows the ranked **Video model — motion control**
dropdown (paid options labelled), the selected plan's reason, the exact
materials list, and the synced duration. Confirming pins the chosen
`video_provider`/`video_model` onto the beat scenes. Without any configured
provider the plan says honestly that it falls back to prompt-only free
engines — and if a render still degrades to the text-only kinetic renderer, the
render record carries a visible warning saying the materials cannot be applied.

Local Studio media (product images, character sheets, the reference video) are
**materialized to provider URLs** at render time through each provider's own
upload capability — the owner never handles URLs.
