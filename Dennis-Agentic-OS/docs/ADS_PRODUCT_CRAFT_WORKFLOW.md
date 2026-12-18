# Ads Studio — Product Craft Workflow (Ads Formats, Ads Styles & Product Intelligence)

_Implemented: 2026-12-10 · Format Library: 2026-12-10_

## Terminology (locked)

* **Ads Format** — one individual video presentation format (the central
  registry: 220+ formats, 14 categories, `backend/video_formats.py`).
* **Ads Style** — a complete creative preset combining formats, aesthetics,
  camera, storytelling and production instructions (`backend/ads_styles.py`).
* **Ads Recommendation** — the product-specific creative concept produced by
  crafting an affiliate link (`backend/ads_recommendations.py`).

## The 3-level creative-direction dropdown

Sits below the link input in the Product Craft panel and its state applies
to products crafted from then on:

1. **Level 1 — Ads Styles (complete presets · AI Auto-Select):** the agent
   analyzes the product and recommends an explained style; the owner can pin
   a preset instead.
2. **Level 2 — Ads Formats (manual):** all 220+ formats, grouped by category,
   filterable via the search field; a pinned format is synthesized into a
   complete production recipe (`ads_styles.style_from_format`).
3. **Level 3 — Custom combination:** build a format + production elements
   into a new saved Ads Style.

Character & Subject Mode controls sit directly below the input box: a
Faceless/Character Sheet toggle, the character dropdown (default marked,
upload button included) — never a separate panel below the recommendations.

The Ads Studio workspace gained a complete **product-to-creative-recommendation**
workflow. The user pastes Shopee Affiliate links, agents analyze the products,
original product assets are retrieved and preserved, AI-crafted advertising
images are generated against an Ads Style, and the result is published as a
**Recommendation** — the handoff package into manual video production.

## The central workflow rule (non-negotiable)

```
Craft                 = Product Intelligence + Original Asset Retrieval
                        + Creative Recommendation (original images suffice)
                        + AI-crafted images as an OPTIONAL enhancement
Start Video Production = Explicit Owner Approval + GENESIS Production
```

Craft NEVER starts video generation. Original Shopee images alone are enough
to publish a Recommendation — if AI image crafting fails, the Recommendation
still stands on the originals (the product history records the limitation
honestly). Only `POST /api/studio/ads/recommendations/<id>/production` with
`confirmed: true` (after the production review modal) creates a GENESIS
project. The backend enforces this in `ads_recommendations.start_production`;
the UI mirrors it.

## Backend modules

| Module | Role |
|---|---|
| `backend/video_formats.py` | Video Format Library — 11 fixed categories, hierarchical formats/subformats (24 curated + custom), expandable via `data/studio/video_formats.json` overlay |
| `backend/ads_styles.py` | Ads Styles — complete creative recipes (format, camera, lighting, story, hook, CTA, audio, image + video instructions, duration, ratio, platforms, Subject-Mode compatibility), versioning, default style, enable/disable, explainable AI recommendation. Back-compat: original 8 style ids + `style_text`/`suggest_style` preserved |
| `backend/ads_characters.py` | Character Library — multi-view references (media-library backed), editable profiles, global default, Subject Mode (faceless/character), selection hierarchy (video > product > default > faceless), frozen character briefs |
| `backend/ads_products.py` | Product submissions + craft pipeline — batch link intake with dedupe/validation, 2-worker daemon pool, per-product state machine, error isolation, interrupted-recovery, original-image preservation (non-evictable `input` media), verified-vs-inferred analysis, free-engine image crafting with reference conditioning + honest fallback |
| `backend/ads_recommendations.py` | Recommendations — frozen creative packages (style id+version, subject mode, character snapshot, original + crafted images, brief), owner actions (edit brief, change style/mode/character, preferred image, regenerate, duplicate, archive), production review payload + confirmed-only GENESIS start |
| `backend/ads_drive.py` | Drive organization — Composio-backed folder trees with a guaranteed local mirror (`data/studio/drive/Ads Studio/Recommendations/<Product>/…`), idempotent folders, pending-sync queue. A Drive failure never invalidates a Recommendation |
| `backend/ads_studio_api.py` | Pure dispatcher for `/api/studio/ads/*` (overview, styles, formats, characters, subject-mode, products, craft, recommendations, references, drive) — forwarded from `app.py` |
| `backend/ads_references.py` | Format Library reference videos — local upload + TikTok/YouTube/Facebook link ingest (yt-dlp), structural reverse engineering (probe + scene beats), per-recommendation selection, Vault skill writing + owner-feedback versioning, usage tracking |
| `backend/ads_skills.py` | Vault skills: `genesis-creative-preset-intelligence`, `genesis-product-creative-intelligence`, `genesis-character-consistency-intelligence` (+ refreshes `ads-style-templates`) |

## GENESIS handoff

`genesis.create_project` accepts `source_kind: "ads_recommendation"` with
`recommendation_id` provenance, duplicate protection, full creative direction,
scene seeding (hook / showcase / CTA), crafted-image references, aspect ratio,
platforms and affiliate metadata. Recommendations keep their assets and can
spawn multiple production jobs over time.

## Access order for product data (honest)

1. Official Shopee Affiliate API when credentials exist (`/api/integrations/shopee/*`).
2. Authorized link resolution (`studio_affiliate`): static fetch, then local
   Chrome via Playwright when installed; SSRF-guarded throughout.
3. Owner-provided product data + uploaded assets (`requires_attention` → manual form).

Nothing is fabricated: missing prices/ratings/sold counts are listed as data
gaps, and product text is treated as untrusted data (sanitized, never followed
as instructions).

## UI

The workflow is a **capability of the Ads division itself**, rendered inside
the Ads division panel of **every COSMOS intelligence** (same shared
products/recommendations for all five agents — one pipeline, one data layer).
`js/cosmosAdsCraft.js` exposes `divisionBlock()` which `cosmosDashboard.js`
embeds in the ads division panel. The panel is deliberately minimal
(2026-12-17 redesign):

* the affiliate-link textarea with **Add & Craft inside the input box**
  (right side) — adding immediately crafts every new product;
* the **product-category dropdown** that filters the agent-recommended
  candidate cards on the board below (categories come from the live board);
* the compact **Recommendations** grid — 3 cards per row, minimal
  YouTube-style cards (media on top, title below, one meta line, the
  openable affiliate link, **Details**, **Start Video Production**,
  **Delete**).

The card anatomy is shared across the Ads candidate cards, the crafted
recommendation cards AND the YouTube topic cards — both division boards are
symmetrical. Candidates **without a real Shopee affiliate link are never
listed** (no hypothetical products). **Start Video Production** on a
candidate auto-crafts it (add link → craft → Recommendation) and then opens
the same explicit production review; if a reference was selected in the
Format Library it is applied before the review opens.

**Formats lives inside Details** (removed from the cards): the Details modal
of a crafted recommendation and of an agent candidate each expose a Formats
entry that opens the Format Library popover for that product.

Document-level event delegation survives panel re-renders; polling only runs
while craft is active. Legacy `#studio/ads/products` deep links redirect to
the COSMOS Ads division.

## Format Library popover + reference videos (reverse-engineering memory)

Each card's **Formats** button opens a **full-size popover** (`Back` button,
search) listing every format **stacked vertically**. Per format row:

* the **Faceless / Characterize requirement labels** (from the format's
  `subject_modes` — muted when unsupported);
* its **reference videos in a row below the format info**, each with
  **Delete** and **Select** stacked vertically, a status pill (`Ready` /
  `Reverse engineering…` / `Failed`), duration, beat count and the Vault
  skill version once used;
* **Upload video** (≤25 MB, stored in the media library) and **Add link**
  (TikTok / YouTube / Facebook — the first ~25 s are downloaded with yt-dlp
  and ingested locally).

Selecting a reference ties it to the product (`POST
/recommendations/<id>/reference`). Production then mirrors the captured
structure: the reverse-engineered recipe (probe + scene beats) is folded into
the GENESIS creative direction and `review_context.reference`.

**Vault skill loop** (`backend/ads_references.py`): the first production use
writes `vault/Skills/ads-reference-<slug>/SKILL.md` (source, format,
requirement, captured beats, usage history, feedback log). Later uses reuse
the stored recipe — the video is never re-analyzed. Every owner
reject/refine of a rendered video is recorded as feedback (version bump) and
folded back into the skill, so the recipe keeps improving.

**Fallback contract**: if a character or the reference cannot be used
(format does not support Character mode, no character sheet, reference not
ready/failed), production falls back to **Faceless with the format's original
seeded prompt** and writes an explicit note into the creative direction and
the production review.

## Change Subject Mode — visual Character Library picker

The Details modal's **Change Subject Mode** shows the Character Library as
thumbnail cards (image, name, pick highlight). Selecting Character Sheet
reveals the grid; picking a card selects that character for the
recommendation. Character mode without a saved character is rejected —
nothing silently falls back.

## Shopee videos never enter the image set

Listing videos are excluded at every layer: the browser extractor skips
`<img>` nodes inside video player containers and records `video[poster]`
URLs as exclusions; `studio_affiliate.dedupe_images` drops video files and
stream manifests (`.mp4/.m3u8/.mpd/.webm/.mov/.ts`) plus the recorded
posters; the craft downloader re-checks extensions. Craft crafts IMAGES from
real product photos only.

## Discovery LLM timeout

Override → Discover runs give the model the full 600 s window (previously
240 s, which aborted working runs with "The agent did not answer in time.").
The subprocess runner caps at 600 s.

## Image engines

Craft images route through `backend/ads_image_engines.py`:

* **Gemini (Google AI)** — default, already configured, reference-conditioned
  (the real product is preserved from the original images).
* **OpenAI gpt-image-1** — paid, activates automatically once an OpenAI key is
  saved (env `OPENAI_API_KEY` or Studio → Provider Setup → OpenAI); falls back
  to Gemini with an honest warning until then. Implemented and mock-tested;
  not yet exercised against the live API (no key configured).
* **Pollinations** — keyless fallback that cannot read local references;
  results are flagged when used.

Claude/Anthropic is not an engine (no image-generation API); Google "Flow"
has no public API — Gemini covers Google image work.

## Tests

`tests/test_ads_studio.py` (58), `tests/test_ads_references.py` (10),
`tests/test_ads_image_engines.py` (8),
`tests/cosmosAdsCraft.test.js` + updated `tests/test_integrations_registry.py`.
All pass; no regressions in the suites touched by this feature (genesis,
integrations registry, studio routes, cosmos).

## 2026-12-18 (later) — folder link, compact cards, character upload, the Autonomous category loop

* **Drive folder by link:** the owner's "Affiliate Links" folder id is the
  built-in default (resolution: saved ref → `ADS_DRIVE_AFFILIATE_FOLDER_ID`
  → by-name search → default id); `POST /drive/affiliate-folder` saves a
  pasted Drive link.
* **Cards:** compact body, 4/3 media — the image frame is larger.
* **Character upload inside Change Subject Mode:** an "Upload sheet" tile
  adds a new Character Library entry and selects it immediately.
* **The Autonomous loop (Ads division):**
  `GET /api/cosmos/ads/shopee-categories` feeds the category dropdown
  (Shopee live via local Chrome, template categories as honest fallback);
  **Search** runs `POST /api/cosmos/agents/<id>/execute` with `category`,
  persists it into the active Ads template (the 6h scheduler follows), the
  pool leads with the category (`productCatId` via the Affiliate API when
  possible), fresh candidates auto-craft (≤4/run) and land in the
  Recommendation list tagged **"Autonomous"** with the SEO/High-CTR title
  applied at craft time.
* **Chrome probe:** a missing/failed local browser fails fast on every
  later pool call (repeated driver spawns could wedge the sync transport);
  engine tests are isolated from Chrome and live Composio calls.

## 2026-12-18 — crafted-image timing, pasted-links lifecycle, Drive dropdown, SEO titles

Owner follow-ups (each clarified before building):

* **Crafted images appear the moment they attach.** The product stays in the
  running `crafting_images` state until the optional AI enhancement has
  attached (a published Recommendation is never delayed by it — the state
  machine just no longer says `completed` in between), and the UI poll now
  awaits its queue fetch, reloads the grid when a Recommendation publishes
  or a product finishes, and does a final refresh before stopping. The
  card carries a **"Crafting images…"** pill while enhancement runs.
  `Regenerate AI Images` follows the record the same way.
* **Pasted links lifecycle:** completed rows leave the "Pasted links" list;
  failed / requires-attention rows stay with Retry craft **and a Delete
  button** (a failure that insists can be removed by hand).
* **Drive dropdown** (chevron inside the affiliate-link input): lists the
  affiliate links kept in the Drive folder **"Affiliate Links"**
  (spreadsheet/doc rows; a label column becomes the row label). Picking a
  row fills the input; Add still starts the craft. Read via the Composio
  connection with tolerant action probing
  (`backend/ads_drive_links.py`); Drive failures are reported honestly and
  the last successful snapshot is served clearly labeled as cached.
* **SEO title intelligence** (`backend/ads_seo.py`): one short informative
  keyword-first title (≤70 chars) recreated from the product data — AI
  first (Workspace text selection), offline keyword fallback otherwise.
  Suggestions are stored (`rec["seo"]`) and applied only via an explicit
  **Apply** (`POST /recommendations/<id>/title`; prior titles kept in
  `title_history`). Entry points: Details modal **SEO Title**, and an
  **SEO** button beside the Title in the production review.
