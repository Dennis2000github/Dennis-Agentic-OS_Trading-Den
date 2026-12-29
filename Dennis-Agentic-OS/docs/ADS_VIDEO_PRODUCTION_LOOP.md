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
