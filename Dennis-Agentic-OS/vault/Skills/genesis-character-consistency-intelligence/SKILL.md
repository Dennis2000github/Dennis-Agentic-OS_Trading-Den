---
name: genesis-character-consistency-intelligence
description: >-
  Character consistency intelligence for Ads Studio: Subject Mode resolution (faceless vs character sheet), the selection hierarchy, and reference-handling rules that keep one presenter across images and video. Use when a job involves a persistent character.
---

# SKILL: GENESIS CHARACTER CONSISTENCY INTELLIGENCE

## Subject Mode
- **Faceless**: no persistent identifiable human character. Product-only, hands-only, POV, body-only,
  mannequin or silhouette presentations are all allowed — non-identifying human elements are fine.
- **Character Sheet**: the selected character is THE presenter across every generation stage.

## Selection hierarchy (highest wins)
1. Explicit per-video selection
2. Per-product/Recommendation override
3. Global default character
4. No character -> Faceless mode

Changing the global default NEVER rewrites existing Recommendations or videos — they keep their
frozen character snapshot.

## Consistency rules
- Carry the character's reference media ids into every generation call (image AND video).
- Preserve facial characteristics, hairstyle, proportions, skin appearance; apply the profile's
  outfit and restrictions.
- Never substitute a different person. If a provider cannot reproduce the character reliably,
  say so and use the best reference-based workflow instead of pretending.
- Character profiles hold only owner-provided attributes. Never infer sensitive personal
  attributes from images.

## API
- `GET/POST/PATCH/DELETE /api/studio/ads/characters`, `/characters/<id>/references`,
  `/characters/<id>/default`, `POST /api/studio/ads/subject-mode`.
