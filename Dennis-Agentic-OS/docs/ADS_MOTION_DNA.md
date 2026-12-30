# MOTION DNA — Reference-Video Reconstruction Workflow

*A workflow skill inside the existing Ads Intelligence — not a new platform.*

MOTION DNA analyses a reference product video's **presentation** (choreography,
timing, camera behaviour), then reconstructs that same presentation with a
**user-selected character, clothing, accessories or promoted product**. It
understands the *purpose* of each original action and translates it — a blouse
reference becomes a pants reconstruction that still holds the product up,
displays its full design, highlights its details, transitions into wearing it
and showcases the final look.

The pipeline reuses the existing Ads Studio stack end-to-end:

```
Reference video ─▶ Stage 1 Intake ─▶ Stage 2 Deconstruction ─▶ Stage 3 Mapping
    ─▶ Stage 4 Semantic translation ─▶ Stage 5 Package + guardrails + approvals
    ─▶ Stage 6 GENESIS production ─▶ Evaluation ─▶ Diagnosis ─▶ Improvement versions
```

## Where it lives

| Layer | Location | Role |
|---|---|---|
| Workflow engine | `backend/ads_motion_dna.py` | All six stages + learning loop |
| API routes | `backend/ads_studio_api.py` → `/api/studio/ads/motion/*` | Pure `(method, path, query, body) → (status, payload)` dispatcher |
| GENESIS intake | `backend/genesis.py` → `_source_ads_motion_dna` | New additive source kind `ads_motion_dna` |
| Reusable intelligence skill | `backend/ads_skills.py` → `motion-dna-workflow` | Published to `vault/Skills/motion-dna-workflow/` at startup |
| Per-reconstruction skill | `vault/Skills/motion-dna-<slug>/SKILL.md` | Deconstruction + mapping + validated techniques + versions + feedback |
| Overlay UI | `js/cosmosMotionDna.js` + button in `js/cosmosAdsCraft.js` Details modal | Staged workflow overlay, no new dashboard |
| Styles | `css/studio-ads.css` (`.cosmos-mdna-*`) | Overlay skin |
| Store | `data/studio/ads_motion_dna.json` | Atomic 0600 writes (store convention) |
| Tests | `tests/test_ads_motion_dna.py` (28) + `tests/cosmosMotionDna.test.js` (5) | Acceptance scenarios A–H + module degradation |

## Stage contracts

### Stage 1 — Intake
Upload (Studio media library) or TikTok/YouTube/Facebook link (yt-dlp →
transcode → media library). ffprobe validates the file up front: audio-only,
corrupt or over-long media is **rejected with a clear reason**, never silently
accepted. Captures duration, resolution, aspect, fps, audio presence.

### Stage 2 — Deconstruction
Bounded keyframes (≤ 10 dense samples + hard-cut transition frames) → **one**
Gemini vision call → structured JSON: character (position/movements/expression),
clothing (category/color/pattern/fit/presentation), accessories
(type/handling/interaction), camera (framing/angle/movement/zoom), environment,
and an ordered **movement timeline** with per-action semantic intent + confidence.
No vision model → honest structural analysis (scene boundaries only, explicit
gaps, blocking approval at compile time). Frame evidence is extracted with the
shared `skill_media` primitives; no per-frame full-video vision spend.

### Stage 3 — Replacement mapping
Character selection through the existing `ads_characters` Subject-Mode
hierarchy (resolved-and-frozen snapshot). Product images are the **authoritative
source of truth** — at least one is required; none are invented. Explicit entity
table: `replace | preserve | remove | introduce` per detected entity, reviewable
in the UI before production.

### Stage 4 — Semantic action translation
Every timeline action is classified:
- **Preserve** — body choreography, walking/turning, head movements, camera
  framing/movement, presentation timing, scene transitions.
- **Retarget** — hand positioning, object handling, product orientation,
  wearing/removal, product-specific gestures → translated to the replacement
  product ("Highlight the waistband and pockets — the details visible in the
  supplied images").

Text model first (strict-JSON contract via `studio_llm`); deterministic intent
library fallback (offline, hermetic). Actions that cannot physically apply to
the replacement become **incompatibilities** with a concrete proposal — never
silently forced.

### Stage 5 — Compilation + guardrails
The package is model-independent with 11 sections: reference summary, character
replacement, product replacement, accessory instructions, motion timeline,
semantic action sequence, preserved movement, retargeted interactions,
camera/scene, consistency constraints, model compatibility. Ten mandatory
guardrails validate it (reference integrity, character/product/accessory
consistency, motion/temporal/camera consistency, semantic correctness, model
compatibility, product fidelity, clothing consistency). Confidence handling:
high → proceed · medium → cross-check · low → **blocking approval**.
Blocking approvals: incompatible actions, low-confidence/structural-only
analysis, unknown camera. Production refuses to start until resolved.

### Stage 6 — Production handoff
Builds the GENESIS intake payload (scenes from the translated sequence,
character reference media as `model_media_ids`, supplied product images as
`product_media_ids`) → `genesis.create_project` + `genesis_render.create_render`
through the **existing** production pipeline. Explicit confirmation required
(`confirmed=True`), superseding previous projects. Nothing auto-publishes.

## Learning loop

`evaluate` → per-dimension verdicts (character identity, product fidelity,
motion similarity, clothing/accessory consistency, action translation, temporal
+ camera consistency). Structural dimensions are always honest; vision
dimensions need Gemini and degrade to `unavailable`, never fabricated. A
critical failure in a **mandatory** dimension (product fidelity always;
character identity in character mode) fails the whole evaluation regardless of
other scores.

`apply_improvement` diagnoses each defect to a pipeline stage and compiles a new
package version with hardening constraints. The **baseline (v1) is frozen and
never overwritten**; improvements start `experimental` until the owner validates
them (`verified | experimental | failed | model_specific`). `revert_version(1)`
rolls back to the baseline. Owner reject/refine feedback bumps the Vault skill
version (the `ads_references` pattern).

Reusable knowledge (validated improvement techniques) is kept separate from
project-specific identity in the per-reconstruction skill, so a validated
pants-showcase technique transfers while the original video's character and
product never leak.

## API

```
GET    /api/studio/ads/motion                     list projects
POST   /api/studio/ads/motion                     create (upload media_id | link)
GET    /api/studio/ads/motion/<id>                project detail
PATCH  /api/studio/ads/motion/<id>                rename
DELETE /api/studio/ads/motion/<id>                delete
POST   /api/studio/ads/motion/<id>/analyze        Stage 2 (background; poll status)
POST   /api/studio/ads/motion/<id>/mapping        Stage 3
POST   /api/studio/ads/motion/<id>/translate      Stage 4
POST   /api/studio/ads/motion/<id>/compile        Stage 5 (+ guardrails, approvals)
GET    /api/studio/ads/motion/<id>/package        current package + guardrails
POST   /api/studio/ads/motion/<id>/approvals      resolve blocking approval
GET    /api/studio/ads/motion/<id>/production     review payload (nothing runs)
POST   /api/studio/ads/motion/<id>/production     start (confirmed: true)
POST   /api/studio/ads/motion/<id>/evaluate       learning-loop evaluation
POST   /api/studio/ads/motion/<id>/improve        compile improvement version
POST   /api/studio/ads/motion/<id>/versions       validate a version (verdict)
POST   /api/studio/ads/motion/<id>/revert         roll back (default: baseline)
POST   /api/studio/ads/motion/<id>/feedback       owner reject/refine (version bump)
GET    /api/studio/ads/motion-skills              Vault skill list
```

## Usage

1. Open a Recommendation's **Details** modal in the Ads division.
2. Click **Motion DNA** → upload/paste the reference video.
3. Wait for deconstruction; review detected character, clothing, accessories
   and the movement timeline.
4. Map the replacement: character (or Faceless) + product images + entity table.
5. Translate actions; review preserve/retarget sequence.
6. Compile → check guardrails → resolve any blocking approvals.
7. Review production payload → **Start production** (GENESIS renders).
8. Review the render; the evaluation report runs automatically when the render
   completes; compile improvements, validate versions, send feedback.

## Model compatibility (honest)

Free-tier video engines (Veo, Hugging Face Wan) are prompt+image conditioned:
they cannot accept the reference video as a driving input. MOTION DNA therefore
compiles the reference motion **into the prompts** (the translated timeline IS
the driving signal) and conditions the first scene on the supplied product and
character images. Fidelity expectation is stated in package section 11 — a
driving-video-capable provider would raise motion fidelity; none is assumed.

## Known limitations

- Motion fidelity is bounded by prompt-conditioned engines (see above).
- Deconstruction rests on keyframes + transition frames, not every frame —
  fast micro-gestures can be missed (confidence labels flag them).
- Deterministic translation (no text model configured) is conservative and
  flags every retargeted action for review.
- Evaluation's vision dimensions require `GEMINI_API_KEY`; without it they
  report `unavailable` rather than guessed scores.
- One reference video per reconstruction project; re-analysing replaces the
  deconstruction (the compiled package keeps provenance and the guardrail
  catches divergence).

## Rollback

- The workflow is additive: delete `backend/ads_motion_dna.py`, the
  `/motion` routes in `ads_studio_api.py`, `js/cosmosMotionDna.js` + the script
  tag in `index.html`, the Motion DNA button in `cosmosAdsCraft.js`, the
  `.cosmos-mdna-*` styles, and revert the `ads_motion_dna` source-kind +
  `_source_ads_motion_dna` additions in `genesis.py` and the
  `motion-dna-workflow` entry in `ads_skills.py`.
- Per-reconstruction Vault skills live under `vault/Skills/motion-dna-*` and
  can be removed without touching anything else.
- No existing table/schema is migrated; `data/studio/ads_motion_dna.json` is
  standalone.
