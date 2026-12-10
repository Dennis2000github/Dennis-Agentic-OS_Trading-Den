---
name: genesis-creative-preset-intelligence
description: >-
  Creative preset intelligence for Ads Studio and COSMOS: the Video Format Library, Ads Style presets, product-to-format suitability, and platform adaptation rules. Use when recommending creative directions or building ad presets.
---

# SKILL: GENESIS CREATIVE PRESET INTELLIGENCE

## Purpose
Turn product context into an actionable creative direction — never a random pick.
The owner-facing workflow lives in the COSMOS Ads division (Product Craft rail tab).

## Sources of truth (read, don't copy)
- Video Format Library: `GET /api/studio/ads/formats` (11 categories, hierarchical formats/subformats).
- Ads Styles: `GET /api/studio/ads/styles` — complete recipes (camera, lighting, story, hook, CTA, audio,
  image + video instructions, duration, aspect ratio, platforms, subject-mode compatibility).
- Recommendation: `POST /api/studio/ads/styles/recommend` with `{product, subject_mode}` — returns the
  explained winner + alternates. ALWAYS surface the reason to the owner and let them override.

## Selection rules
1. Score by product category, appearance, function, audience, motivation — never randomize.
2. Respect `subject_modes` on the style: a Character-only style cannot serve a Faceless job silently.
3. Check `platforms` and `aspect_ratio` fit the target surface.
4. Freeze `style_id` + `style_version` into anything you create.

## Non-negotiables
- Craft produces Recommendations only. Video production starts ONLY after the owner explicitly confirms
  Start Video Production on the review screen.
- Never invent product facts to fit a style.
