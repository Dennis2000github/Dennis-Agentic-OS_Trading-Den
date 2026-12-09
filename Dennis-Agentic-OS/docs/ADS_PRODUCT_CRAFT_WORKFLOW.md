# Ads Studio — Product Craft Workflow (Ads Style, Product Intelligence & Character-Driven Creative)

_Implemented: 2026-12-10_

The Ads Studio workspace gained a complete **product-to-creative-recommendation**
workflow. The user pastes Shopee Affiliate links, agents analyze the products,
original product assets are retrieved and preserved, AI-crafted advertising
images are generated against an Ads Style, and the result is published as a
**Recommendation** — the handoff package into manual video production.

## The central workflow rule (non-negotiable)

```
Craft                 = Product Intelligence + Original Asset Retrieval
                        + AI Image Crafting + Creative Recommendation
Start Video Production = Explicit Owner Approval + GENESIS Production
```

Craft NEVER starts video generation. Only `POST /api/studio/ads/recommendations/
<id>/production` with `confirmed: true` (after the production review modal)
creates a GENESIS project. The backend enforces this in
`ads_recommendations.start_production`; the UI mirrors it.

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

New Ads workspace sidebar section **Product Craft** (`data-studio-tab="products"`,
`#studio-panel-products`, `js/studioAdsFlow.js`) with five sub-tabs: Products
(link input + craft controls + live queue), Recommendations (cards + detail
modal + production review), Ads Styles (library, filters, AI recommend, custom
styles), Characters (Subject Mode + Character Library), Storage (Drive status
+ local mirror). Polling only while craft is active.

## Tests

`tests/test_ads_studio.py` (34 tests) + `tests/studioAdsFlow.test.js` +
updated `tests/test_integrations_registry.py`. All pass; no regressions in
the suites touched by this feature (genesis, integrations registry, studio
routes, cosmos).
