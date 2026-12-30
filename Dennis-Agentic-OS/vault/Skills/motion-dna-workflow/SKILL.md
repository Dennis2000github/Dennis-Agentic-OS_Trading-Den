---
name: motion-dna-workflow
description: >-
  MOTION DNA — Ads Studio reference-video reconstruction workflow: deconstruct a reference video's presentation, map in a user-selected character and product, translate actions semantically, guardrail-validate, and hand off to GENESIS. Use when a reconstruction should mirror a reference video's choreography with different clothing, accessories or presenter.
---

# SKILL: MOTION DNA RECONSTRUCTION WORKFLOW

## Purpose
Reconstruct a reference video's presentation with a REPLACEMENT character,
clothing, accessories or promoted product — preserving the original
choreography, timing, camera behaviour and presentation structure while
adapting product-specific actions to the replacement product.

## Pipeline (each stage validates its own output before the next opens)
1. **Intake** — upload or platform link; ffprobe + stream check; reject
   unreadable/audio-only/over-long media with a clear reason.
2. **Deconstruction** — bounded keyframes + hard-cut transition frames →
   one vision pass → structured JSON (character, clothing, accessories,
   camera, environment, ordered timeline with per-action confidence).
   Without vision: structural analysis only, gaps stay explicit.
3. **Mapping** — Subject Mode + character library resolution, supplied
   product images (source of truth), explicit entity table
   (replace | preserve | remove | introduce).
4. **Semantic translation** — PRESERVE body choreography/walking/turning/
   head movement/camera/presentation timing; RETARGET hand positioning,
   object handling, product orientation, wearing/removal, product gestures.
   Never force an original product's interaction onto an incompatible
   replacement — propose an alternative or ask the owner.
5. **Compilation** — model-independent 11-section package + ten guardrails
   + blocking approvals (incompatible actions, low confidence, structural-
   only analysis, camera unknown, baseline change).
6. **Production** — explicit confirmation → GENESIS project + render through
   the existing production pipeline. Never auto-publish.

## Guardrails (mandatory, per-stage)
Reference integrity · Character consistency · Product fidelity (supplied
images only — never invent unseen details) · Clothing consistency ·
Accessory consistency · Motion continuity · Semantic correctness ·
Temporal consistency · Camera consistency · Model compatibility.
Confidence handling: high → proceed; medium → cross-check; low → mark and
ask when it affects an important decision. Never fabricate observations.

## Learning loop
Evaluate the render per dimension (character identity, product fidelity,
motion similarity, clothing/accessory consistency, action translation,
temporal/camera consistency). A critical product/character failure fails the
WHOLE evaluation regardless of other scores. Diagnose defects to a stage,
compile an improvement version (baseline frozen, never overwritten), classify
verified | experimental | failed | model_specific — only validated
improvements become recommended techniques.

## API
`/api/studio/ads/motion` (CRUD + analyze/mapping/translate/compile/production/
evaluate/improve/versions/revert/feedback) and `/api/studio/ads/motion-skills`.
Per-reconstruction skills live at `motion-dna-<slug>` in the Vault.

## Non-negotiables
- The supplied product images are the ONLY source of truth for the product.
- Reconstruction ≠ publishing: production starts only on explicit owner
  confirmation; nothing is distributed automatically.
- Keep reusable knowledge separate from project-specific identity: a
  validated pants-showcase technique may transfer; a video's character or
  product details must not.
