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
| `backend/ads_studio_api.py` | Pure dispatcher for `/api/studio/ads/*` (overview, styles, formats, characters, subject-mode, products, craft, recommendations, drive) — forwarded from `app.py` |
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
embeds in the ads division panel: a collapsible **Product Craft** block with
the link input, Craft controls, the live queue, Recommendations, and modal
access to the Ads Styles library, the Character Library (Subject Mode) and
Drive storage. Document-level event delegation survives panel re-renders;
polling only runs while craft is active. Legacy `#studio/ads/products` deep
links redirect to the COSMOS Ads division.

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

`tests/test_ads_studio.py` (34), `tests/test_ads_image_engines.py` (8),
`tests/cosmosAdsCraft.test.js` + updated `tests/test_integrations_registry.py`.
All pass; no regressions in the suites touched by this feature (genesis,
integrations registry, studio routes, cosmos).
