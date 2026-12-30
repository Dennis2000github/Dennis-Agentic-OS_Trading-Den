---
name: ads-style-templates
description: >-
  Unified Ads Style skill. Gives any agent (Ads Studio, COSMOS Ads
  division, CLI agents) the complete creative-direction presets for
  affiliate product ads: pick a style id, compose image and video
  instructions from its recipe, and respect its Subject-Mode
  compatibility (faceless vs character sheet).
---

# Ads Styles (complete creative presets)

One style parameter shared by every agent. Product CATEGORY templates
(COSMOS Ads) classify WHAT is being sold; a STYLE from this catalog
decides HOW the ad is shot. The Video Format Library
(``backend/video_formats.py``) holds the format vocabulary a style
builds on.

## How to use

1. Read the product from the shared product intelligence layer
   (`GET /api/studio/ads/products/<id>` or the Affiliate Library).
2. Recommend a style with `POST /api/studio/ads/styles/recommend`
   (product context in; explained winner + alternates out). Never
   pick randomly; always tell the owner WHY.
3. Compose image prompts from `image_instructions` and video prompts
   from `video_instructions`, adding the product's verified details
   only. Respect `subject_modes`: in Faceless mode avoid persistent
   human characters; in Character Sheet mode carry the selected
   character references into every generation.
4. Freeze the exact style id + version into any recommendation you
   create. Never auto-generate or auto-publish: style + prompt are
   suggestions until the owner acts.

## API surface

- `GET /api/studio/ads/styles` — full catalog (curated + custom).
- `GET /api/studio/ads/formats` — Video Format Library (11 categories).
- `POST /api/studio/ads/styles/recommend` — explained style pick.
- `POST /api/studio/ads/styles` — add a custom style.
- `PATCH /api/studio/ads/styles/<id>` — tune a style (bumps version).
- Affiliate Library: `GET/POST /api/studio/affiliate/library`,
  `PATCH/DELETE /api/studio/affiliate/library/<id>`,
  `POST /api/studio/affiliate/resolve` for paste-link resolution.

## Style catalog

### Zack D. Films 3D Animation (`zack-d-3d-animation` v1)
Stylized 3D animated product story — clean cutaway, physics-driven motion, ultra-tight hook. The default animation style; the video model stays switchable.

- Format: `hero-reveal`
- Platforms: TikTok, Reels, Shorts
- Subject modes: faceless, character
- Best for: gadgets, electronics, beauty, skincare, grooming, home, kitchen, tools
- Hook: Open on the product mid-action with its most surprising feature already visible — first frame is the thumbnail.
- Image instructions: Stylized 3D render of the product on a soft studio backdrop: matte PBR materials, three-point lighting with cool rim, subtle depth of field, candy-clean color grade. Product shape, color and proportions exactly as the supplied reference images.
- Video instructions: Stylized 3D animated product story, 9:16 vertical: slow push-in onto the product as its boldest feature is already in view (hook), a clean cutaway or exploded beat showing how it works (only parts the reference images support), one satisfying physics moment (snap/click/pour), then a centered hero payoff. Smooth motivated camera moves, cuts on motion, no text subtitles, no dialogue.

### Mirror Shot (`mirror-shot` v1)
Full-body try-on filmed through a mirror; outfit flip and pose transitions.

- Format: `mirror-selfie-showcase`
- Platforms: TikTok, Reels
- Subject modes: faceless, character
- Best for: womens apparel, mens apparel, shoes, bags, jewelry, dresses, jeans
- Hook: Open mid-turn already in the outfit: 'wait for the flip' energy in the first second.
- Image instructions: Full-body mirror-photo of the outfit on the character: phone-in-hand framing, warm ring-light glow, garment drape and fit perfectly readable, bedroom corner background softly blurred. Preserve the product's exact color, print, cut and proportions from the reference.
- Video instructions: Vertical mirror-shot try-on: the model steps into frame checking their reflection, does a slow 360 turn, cinches the waist, then a jump-cut outfit flip into a second pose with the garment's drape and fit clearly readable. Phone-filmed realism with slight handheld sway, warm ring-light glow, 9:16.

### Unboxing (`unboxing` v1)
Satisfying package opening: sealed box, peel, reveal, first-use moment.

- Format: `hero-reveal`
- Platforms: TikTok, Reels, Shorts
- Subject modes: faceless, character
- Best for: gadgets, electronics, beauty, skincare, toys, collectibles, subscription boxes
- Hook: Start on the sealed box with the knife already at the tape — motion before attention fades.
- Image instructions: Top-down hero photo of the product just unboxed on a clean matte desk, lid ajar, protective film half peeled, soft key light with crisp specular highlights. Preserve the product's exact shape, color, materials, logos and port/button layout from the reference.
- Video instructions: Top-down macro unboxing on a clean matte desk. Manicured hands slide a sealed package into frame, tap it twice, slice the tape in one motion, and lift the lid toward camera; slow push-in on the product as protective film peels away in a single satisfying pull. Crisp crinkle sounds, soft key light, 9:16 vertical.

### Product Review (`product-review` v1)
Honest hands-on demo: close-ups, feature callouts, verdict moment.

- Format: `ugc-talking-review`
- Platforms: TikTok, YouTube Shorts
- Subject modes: faceless, character
- Best for: gadgets, home, kitchen, beauty, health, tools
- Hook: Open on the claim being tested: 'I used this for a week — here's the truth'.
- Image instructions: UGC-style photo of the presenter seated at a warm desk holding the product to camera, ring-light glow, shallow depth of field. Preserve the product's exact identity from the reference and the character's established visual identity from the character sheet.
- Video instructions: UGC-style seated review at a warm desk setup. The presenter holds the product to camera, demonstrates its two key features with tight cutaway close-ups, taps the text-space above it, and ends on a confident nod with the product placed center frame. Natural window light, shallow depth of field, 9:16.

### Car POV (`car-pov` v1)
Dashcam / passenger POV inside a car; product shown in the cabin or during a drive.

- Format: `car-pov`
- Platforms: TikTok, Reels, Shorts
- Subject modes: faceless, character
- Best for: automotive, gadgets, phone accessories, audio, mens apparel, unisex accessories
- Hook: Open mid-drive with the product already glinting in the window light.
- Image instructions: Passenger-POV photo inside a car at golden hour: hand holding the product in warm window light, dashboard and blurred road bokeh behind. Preserve the product's exact form, color and materials from the reference.
- Video instructions: Handheld passenger-POV video shot inside a moving car during golden hour. Open on the steering wheel and dashboard, then the hand lifts the product into frame, rotating it slowly in natural window light; a quick cut to the product buckled into the passenger seat, then a closing close-up against the blurred windshield view. Shallow depth of field, soft engine ambience, 9:16 vertical.

### GRWM (Get Ready With Me) (`grwm` v1)
Talking-to-mirror routine where the product slots into a getting-ready sequence.

- Format: `beauty-routine`
- Platforms: TikTok, Reels
- Subject modes: character
- Best for: beauty, skincare, haircare, fragrance, watches, accessories
- Hook: Open mid-routine: 'the step nobody skips' energy on the first frame.
- Image instructions: Bright bathroom mirror photo mid-routine: the character applying the product, dewy skin, product label legible toward camera. Preserve both the product identity and the character's established features from the references.
- Video instructions: Get-Ready-With-Me sequence filmed mirror-style in a bright bathroom. The routine unfolds in three quick beats — prep, the featured product clicked into frame with a satisfying pump or click, and a finished look reveal with a small smile to the mirror. Speed-ramped cuts, morning daylight, 9:16.

### Haul Showcase (`haul` v1)
Multiple items fanned out and styled one after another in quick rhythm.

- Format: `catalogue-spotlight`
- Platforms: TikTok, Reels, Shorts
- Subject modes: faceless, character
- Best for: womens apparel, bags, shoes, kids, budget finds, sale events
- Hook: Open on the cascade itself — bags tipping, items fanning out.
- Image instructions: Bright flat-lay or staged photo of the product(s) fanned out on a neutral bedspread, true-to-life colors, price-tag space above. Preserve each product's exact appearance from the references.
- Video instructions: Fast-cut haul showcase on a bed or sofa. Shopping bags tip over and items fan out in a satisfying cascade; each product gets a two-second styled beat — held up, worn, or placed — before a snap transition to the next. Bright even lighting, punchy speed ramps, on-beat cuts, 9:16 vertical.

### Before / After (`before-after` v1)
Split or wipe transition from problem state to solved state using the product.

- Format: `before-after-wipe`
- Platforms: TikTok, Reels, Shorts
- Subject modes: faceless, character
- Best for: home, cleaning, organisation, skincare, tools, car care
- Hook: Open on the honest problem for a full second — no fake messes.
- Image instructions: Split-frame before/after photo: left shows the honest problem state, right the solved end state, identical framing, the product resting in the after frame. Preserve the product's exact identity from the reference.
- Video instructions: Before/after transformation clip. Open on the honest problem state for a full second, then the product enters and works in one continuous take — a vertical wipe transition splits the frame and reveals the solved, satisfying end state held for two beats. Realistic home lighting, 9:16 vertical.

### Trending Now (`trending` v1)
Auto-refreshed from the live trend scan — the style moving hardest on platforms right now.

- Format: `trend-remix`
- Platforms: Live scan
- Subject modes: faceless, character
- Hook: Quick-zoom on the product within the first 0.5s.
- Image instructions: Native-platform photo of the product mid-use with energetic framing and clean text space. Preserve the product's exact identity from the reference.
- Video instructions: Trend-following short: quick-zoom intro on the product, a confident three-beat demonstration, and a satisfying end-card hold. Clean commercial lighting, punchy transitions, 9:16 vertical. Refresh this direction with the live trend scan to match what is currently moving on TikTok, Reels and Shorts.

### Hands POV Demo (`hands-pov-demo` v1)
First-person hands using the product at a desk or table to a real result.

- Format: `hands-pov`
- Platforms: TikTok, Reels, Shorts
- Subject modes: faceless
- Best for: electronics, kitchen, tools, office, crafts, storage
- Hook: Start with the end result visible, then reset: 'watch it happen'.
- Image instructions: First-person POV photo of hands using the product at a tidy desk, task lighting, result visible in frame. Preserve the product's exact identity from the reference.
- Video instructions: First-person hands POV at a desk: the hands set up the task, bring the product in, use it for real, and present the finished result with a brief hold. Slight natural shake, task lighting, 9:16 vertical.

### Cinematic Hero (`cinematic-hero` v1)
Dramatic low-key product film: atmospheric reveal, slow orbit, signature end frame.

- Format: `cinematic-product-film`
- Platforms: TikTok, Reels, Meta Ads
- Subject modes: faceless
- Best for: premium goods, audio, watches, perfume, tech, jewelry
- Hook: Open in near-darkness with one glint moving across the product.
- Image instructions: Dramatic low-key hero photo: the product on a dark set, single hard key with rim light, atmospheric haze, reflection floor. Preserve the product's exact geometry, materials and branding from the reference.
- Video instructions: Cinematic product film: near-dark opening with a single glint crossing the product, slow orbit as the key light builds, macro passes on edges, ending on a signature hero frame with wordmark space. Deep falloff, atmospheric haze, 9:16 vertical.

_Regenerated by backend.ads_styles.ensure_vault_skill() — edits to
styles happen through the API so this file stays in sync._
