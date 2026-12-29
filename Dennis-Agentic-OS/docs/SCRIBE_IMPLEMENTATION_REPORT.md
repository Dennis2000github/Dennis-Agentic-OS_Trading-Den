# SCRIBE — Scriptwriting Intelligence: Implementation Report

**Date:** 2026-12-27 (revision 3 — video render + handoff + sync round)
**Scope:** Model-independent SCRIBE service, verified 16-skill integration, free-model
benchmark, Free-first Framework Router wired to the **existing** Agent/Model dropdown,
automatic script + thumbnail generation AND GENESIS handoff after drafting, video
rendering through free/local engines, editorial-profile switch synchronization, short
editable profiles, sticky intelligence cards.

Every result below is from code that exists and tests that were actually run in this
workspace. Nothing is aspirational; known gaps are listed honestly.

## Revision 3 — owner decisions applied

1. **Video rendering fixed — the pipeline works with installed tools, free.**
   Root causes found and fixed:
   * the hardcoded Veo engine `veo-3.0-fast-generate-001` is **retired** (Google
     returns "is not found for API version") and the stored Google key lists **zero
     Veo models** — every render died before generating a frame;
   * Hugging Face serverless (`hf-inference`) **no longer serves text-to-video**, and
     the fal-ai/wavespeed provider routes require a billing card (HTTP 402).
   The video chain (`studio_free._run_video`) now resolves free-first: requested live
   engine → newest **live** Veo from the real model list → **local kinetic renderer**
   (`backend/kinetic_render.py`: headless Chrome via Playwright *or* raw DevTools
   Protocol — whichever the running venv provides — plus ffmpeg; both installed) →
   Hugging Face Wan. Every attempt is recorded and the honest error lists them all.
   **Live proof:** project `gp_28bf81d9315142d6` rendered end-to-end — 7 scenes
   rendered locally, assembled into a 35-second 1.86 MB MP4
   (`med_b2854796e71a495f`), status complete. Zero external APIs, zero cost.
2. **Auto-handoff to GENESIS.** When auto-generation completes, `script_auto` creates
   the production project automatically (`created_via: script_auto`), carrying the
   generated design thumbnail in `provenance` — the topic moves to `in_production`
   with no manual step. Spec-less scenes default to the free pipeline instead of
   blocking the render; long narration beats split on sentence boundaries instead of
   failing on the 2000-char description cap.
3. **GENESIS cards show the design thumbnail (video-card design).** Draft cards and a
   new "Preparing production" panel render the generated thumbnail image in the same
   media-card layout, with a one-click "Render video" action.
4. **Profile-switch synchronization.** Switching the editorial profile (a) syncs the
   selected video style onto the new profile, (b) enqueues its script-less drafted
   topics for auto-generation, and (c) GENESIS drafts now follow the active profile,
   so the visible topic set switches with it.
5. **Short, editable profiles — never a niche copy.** Suggestions now produce a
   ≤220-char description that adds editorial direction (no niche verbatim), three
   crisp guideline rules (≤320 chars) and a short niche — all editable in the modal.
6. **Sticky intelligence cards.** The COSMOS header with the six agent cards is
   `position: sticky` (blurred backdrop) — cards stay pinned while scrolling.
7. **Router limit-switching everywhere.** A pinned/dropdown model that hits its limit
   now falls through to the free-first chain (never a silent paid substitute), and a
   **circuit breaker** skips models that just returned 404/retired (30 min) or 429
   (2 min) so 16-stage workflows stop burning dead attempts per stage.
8. **Test isolation hardening.** `test_script_auto` now patches `genesis_store` paths;
   9 test-polluted projects were removed from the live store (backup kept).

**Live end-to-end proof for this revision:** topic `[E2E check 5] Pay yourself first
without cash-flow panic` drafted 17:10 → script completed 17:11:59 (free tier) →
thumbnail generated through the 3-engine image chain → auto-handed off to GENESIS
(`gp_28bf81d9315142d6`) → **video rendered complete at 18:08** (35 s, local kinetic
engine). Earlier the same day, a pinned retired model and a truncated thumbnail JSON
both failed honestly and were fixed (token budget 6000 + one repair attempt).

## Honest gaps / notes

* The rendered video is silent motion graphics (narration text + styled background).
  Voiceover/TTS and model-generated footage remain optional upgrades; the assembly
  pipeline (scenes → ffmpeg → MP4) is what this revision guarantees.
* Antigravity Helium/Hydrogen remains quota-exhausted until 2027-01-02; Claude stays
  unavailable in all three forms (entries visible with real reasons).
* HF Wan stays in the chain but currently 400s upstream; it recovers automatically if
  HF restores serverless text-to-video or the owner adds a card for provider credits.

## Revision 2 — owner decisions applied

1. **One model selector only.** The separate "Models" registry modal was removed
   (header button, modal UI, CSS and the `/api/cosmos/models*` + `/router*`
   endpoints). The single selector is the existing per-division Agent/Model
   dropdown (501 models live, **43 free models badged FREE / FREE TIER** in-place).
2. **Router resolution is now**: explicit pin (owner's pick — free or paid) → the
   owner's saved dropdown selection for that intelligence+division → free-first
   default chain with automatic switching when a model hits its limit. Paid models
   are never started by auto flows; only an explicit owner pin uses them.
3. **ChatGPT / Claude / Grok script providers removed.** The GENESIS script provider
   is now exactly one entry: `SCRIBE — Free-first auto` (16-stage workflow through
   the router). Legacy provider ids are rejected with an honest message.
4. **Automatic generation after drafting.** `backend/script_auto.py` runs one
   background worker: drafting a topic enqueues it, the worker runs the full SCRIBE
   workflow plus the `youtube-thumbnail-strategist` skill and renders the top
   thumbnail concept as a **real 1280×720 image** via the free image engines
   (Gemini image key when present, otherwise Pollinations; honest `concept_only`
   fallback). Progress is persisted on the topic (`script_generation: queued →
   running → completed | failed`) and shown live on the GENESIS draft card.
5. **Profile ↔ video-style sync.** Selecting a video style updates the active
   editorial profile (`style_template_id`), and SCRIBE runs apply that style's
   skill hook automatically.
6. **Channel profile name ≠ content niche.** Creating a profile from a niche
   suggestion now requires an explicit channel-profile name
   (`profile_name_required`); updates never rename the profile.
7. **The "indefinite generation" failure is fixed at the root**: the old flow made
   one blocking CLI call to a pinned paid OpenRouter model that could hang forever.
   The router now uses fast free-tier API candidates with per-attempt timeouts and
   bounded fallback chains; a full live run takes ~100 s.

**Live end-to-end proof (real data, real free-tier completions, ~102 s total):**
topic `ytt_89d968871d0440db` drafted 13:20:14 → auto-enqueued → SCRIBE completed
13:21:56 on `gemini-3.1-flash-lite` (google / free_tier; 16 stage records; the router
history shows it failed over from three retired/limited Gemini models before settling)
→ topic `scripted`, Studio project created, script saved, and the top thumbnail
concept rendered to a 61 KB PNG in the Studio media library. The earlier pinned-model
run (`gemini-2.5-flash-lite`) had failed honestly with Google's 404 "no longer
available to new users" — the router refused to substitute anything on a hard pin.

---

## Phase 0 — Audit (completed earlier, approved)

* No `All Skills.zip` exists. `/Applications/All Skils.zip` contains 16 **video-style
  production skills**, byte-identical to `vault/Skills/<name>/SKILL.md`, all registered
  `v1.0.0` / enabled / `validated` (source `local:///Applications/All Skils.zip`), plus a
  17th skill (`video-watch-qa`) from GitHub. None of the 16 contains an executable
  command (zero fenced code blocks / scripts).
* **Decision (Option A, approved):** the 16 verified skills are exposed as
  *instructions-only style hooks*; the 16 scriptwriting stages are SCRIBE-owned,
  explicitly versioned stage contracts. The 16 command names were **not** fabricated.

## Phase 1 — SCRIBE service (`backend/scribe.py`, new)

* 16 stage contracts, fixed order: `brief_intake → audience_research →
  niche_positioning → evidence_research → angle_selection → structure_outline →
  hook_writing → narrative_draft → proof_and_examples → offer_and_cta →
  script_formatting → style_adaptation → platform_optimization → fact_check →
  compliance_review → final_validation`.
* Modes: `youtube` (editorial-profile + video-template snapshot, incl. `content_cycle`)
  and `ads` (Ads template + product snapshot). Runs, stages, artifacts
  (`data/cosmos/scribe/artifacts/<run>/<NN-stage>.md`) and records persist under
  `data/cosmos/scribe/`.
* Model-independent: every stage routes through the central framework router
  (`task="scribe.<stage>"`, `role="scribe"`) or an injected `complete_fn` (tests).
  Per-run and per-stage model pinning supported (body override > stage_models > run).
* Deterministic artifact validation: non-empty, minimum words, secret scan
  (`skill_execution.scan_for_secrets`), advisory required-sections check. Invalid or
  failed stages are persisted as failures — text alone is never treated as completion.
* SCRIBE is a **shared capability, not a sixth agent**: `cosmos_registry.AGENT_ORDER`
  still has exactly 5 intelligences; `tests/test_cosmos_registry` still passes.

## Phase 2 — Verified 16-skill integration records

* Style hooks come only from `cosmos_video_templates.list_templates(category=
  "video_style_template")` — the 16 canonical registry skills. Applying a hook runs the
  canonical pipeline `resolve_skill → check_dependencies → load_skill → execute_skill`
  (no command → `instructions_only`) `→ validate_output → release_skill_context`.
* Every stage and hook writes a record with all required Phase 2 fields: `skill_id`,
  `skill_version`, `command`, `inputs`, `output_artifact`, `status`, `model`,
  `dependencies`, `validation_result`, `timestamp`.
* Verified live: `video-vox-editorial-explainer` hook applied to a completed run —
  `command: instruction_only`, `status: completed`, `skill_context.released: true`.

## Phase 3 — Benchmark (`backend/scribe_benchmark.py`, new)

* 3 identical fixed tasks (2 YouTube, 1 Ads); every model runs the same tasks through
  the real 16-stage workflow.
* 5 deterministic rubric dimensions (1–10, weights sum to 1) + weighted overall, each
  with explicit `scoring_method` and concrete `evidence`: instruction following,
  structure & formatting, evidence honesty (label discipline, invented-URL/citation
  detection), narrative depth, reliability.
* Failures are recorded as failures with the real error; not-run tasks are marked
  `not_run`. No score is ever estimated. Store: `data/cosmos/scribe/benchmarks.json`.
* **Live verification (real free-tier completions through the router):**
  * `sbm_e0f3af…` — pinned `gemini-2.5-flash-lite`: **failed honestly** — Google
    returned `404 This model … is no longer available to new users`; the router refused
    to substitute anything and the benchmark recorded `free_options_exhausted`.
  * `sbm_3be0b4…` / `sbm_f91b2e…` — `gemini-3.5-flash-lite`: **completed** all 15
    selected stages in ~40 s, provider `google`, billing `free_tier`, all dimensions
    scored 10/10 by the deterministic rubric.

## Phases 4–6 — Model sources (`backend/cosmos_model_sources.py`, new)

* **Antigravity** — official CLI only (`agy`): models from `agy models`, quota parsed
  from `agy usage`. Live: 8 Helium/Hydrogen models; **weekly quota 0% remaining, resets
  2027-01-02T13:30:13Z** — reported unavailable until reset. Kept strictly separate from
  the Gemini API key.
* **Claude** — three distinct, always-visible entries:
  `Claude Free — Web Access Only` (web-only, never machine-usable, no browser/cookie
  bypass), `Claude API — Billing required` (no verified Anthropic credential →
  unavailable), `Claude via Antigravity — entitlement-dependent` (unavailable — `agy
  models` lists only Gemini models). Disabled entries remain visible with reasons.
* **Free providers** — Gemini API (stored `google_veo` key; live `/models` list returns
  real metadata incl. input-token limits → 54 models), Groq (7), NVIDIA (16),
  OpenRouter (356, 12 free) — all reusing existing credentials (Studio secrets store,
  OpenCode CLI auth presence-only; secrets never leave the backend). Short-TTL caches
  keep CLI status calls off the hot path (cold ~7 s, warm ~0.05 s).
* **Ollama / local inference is excluded** from every list, the router and benchmarks.

## Phase 7 — Central text-model registry (`backend/text_model_registry.py`, new)

* Provider-grouped catalog (534 models across google, google-deepmind, anthropic,
  opencode, groq, nvidia, openrouter, openai) with billing labels `free` / `free_tier`
  / `paid` / `web_only` / `entitlement_dependent`, access type `api`/`cli`/`web`,
  availability, capabilities (real only where a source reports them — Gemini context
  windows; everything else `not_probed`), quota notes where a real quota source exists.
* Preference hierarchy **task > role > agent > intelligence > global** stored in
  `data/cosmos/models/preferences.json`; unknown models rejected; `allow_paid` is an
  explicit boolean per scope, false by default.
* Existing selections are preserved and reflected: `data/cosmos/llm.json` (per-
  intelligence/division) and the Studio workspace selection remain the runtime paths
  the router builds on.

## Phase 8 — Universal access

* HTTP: `GET /api/cosmos/models` (catalog + router + sources; no secrets),
  `GET/POST /api/cosmos/models/preferences`, `POST /api/cosmos/models/probe`,
  `GET /api/cosmos/router(/history)`, SCRIBE routes (`/api/cosmos/scribe…`) and
  benchmark routes (`/api/cosmos/scribe/benchmarks…`).
* Every intelligence sees SCRIBE: `/api/cosmos/agents/<id>` includes
  `shared_capabilities.scribe`; `/api/cosmos/integrations` includes SCRIBE capabilities
  for the requesting agent.
* UI: new header **Models** button opens the central registry modal — provider-grouped
  list with FREE / FREE-TIER / PAID / WEB-ONLY badges, availability dots, real context
  windows, quota notes, search filter, default free-first chain, preference editor
  (scope select incl. `role: scribe`, explicit paid opt-in checkbox, clear-scope).
* **Live Playwright check (`tests/ui_scribe_check.py`): 26/26 passed** — six tabs fit
  with zero horizontal/vertical overflow, models modal renders groups/badges/policy,
  niche suggestion flow renders pillars + 12-week cycle + checkpoints.

## Phase 9 — Free-first Framework Router (`backend/framework_router.py`, new)

* `complete(...)` resolution: explicit pin → preference chain → free-first default
  (Gemini API → OpenCode `-free` → Groq/NVIDIA/OpenRouter `:free`). Fallbacks are
  context-preserving (identical messages to every candidate); every attempt is logged
  to `data/cosmos/router/history.json`.
* **No silent paid fallback**: paid models are refused (`paid_not_allowed`) without
  explicit `allow_paid`; web-only models are refused (`web_only_model`); when free
  options fail, the router raises `free_options_exhausted` with the real per-attempt
  errors and stops.
* Live verification: real completions succeeded on the third candidate after two
  rate-limited Gemini attempts (context preserved); retired-model pin produced an
  honest `free_options_exhausted`.

## Phase 10 — Additive migration (`backend/youtube_script_projects.py`)

* New `scribe` provider (`kind: workflow`) joins ChatGPT/Claude/Grok in the GENESIS
  script-project picker. It runs the full SCRIBE 16-stage workflow through the router,
  maps the validated artifacts (hook, formatted sections, platform description,
  fact-check claims, compliance disclosures) onto the existing JSON contract, and gets
  thumbnail concepts via one strategist-skill completion.
* Existing providers, routes, skills, MCP, memory, workflows, web integrations, Trading
  Den, COSMOS, GENESIS, YouTube Studio and Ads Studio are unchanged. `tests/test_genesis`
  updated only to expect the additional provider (labels/models of the original three
  verified unchanged).

## Phase 11 — Testing

* New test files: `tests/test_scribe.py` (16), `tests/test_editorial_niches.py` (13),
  `tests/test_scribe_benchmark.py` (9), `tests/test_model_registry.py` (19),
  `tests/ui_scribe_check.py` (26 live Playwright checks).
* Full targeted run: **154 Python tests + 17 cosmosState + 8 agentDashboards JS checks —
  all pass.** Static syntax checks pass for every modified backend file and
  `node --check` for the dashboard JS.
* Known pre-existing environment failures (unchanged by this work, verified separately):
  `tests/test_llm_ui_contracts.py` fails at setUpClass because `js/studioYoutube.js` is
  deleted in the git tree; `tests/test_cosmos_llm.py` and one Ads-discovery workflow
  test can hang in this environment (live Playwright/network probes).

## Phase 12 — This report

Written from the verified state above. Live stores after the session: 3 SCRIBE runs
(+2 benchmark-created), 33 execution records, 3 benchmark runs, 33 router history
entries, `data/cosmos/models/{preferences,state}.json` created.

## UI requests delivered

1. **Intelligence cards fit without scrolling** — `.cosmos-agent-tabs` is now a 6-column
   CSS grid (3 columns ≤1180px, 2 ≤720px) with min-width 0, ellipsized labels and
   name+role tooltips; verified in-browser at 1440×900 with zero overflow.
2. **Editorial niche from a raw prompt** — the editorial-profile modal has a
   "Suggest a niche" flow: deterministic prompt analysis returns profile name, niche,
   audience, tagline, description, guidelines, 4–5 pillars summing to exactly 100 and a
   repeatable 12-week / 3-phase content cycle with cadence, weekly themes, formats,
   success signals and week-6/week-12 review checkpoints. One click creates a new
   profile or updates the existing one and activates it — **the connected YouTube
   channel, its identity and OAuth connection are never touched** (verified by tests
   that assert the integration is never called).

## Honest gaps / notes

* Antigravity Helium/Hydrogen cannot be exercised until the weekly quota resets
  (2027-01-02); status, quota parsing and one-shot execution method are implemented and
  unit-tested with parsed CLI output.
* Claude remains unavailable in all three forms (no verified API credential; Antigravity
  exposes no Claude models). Entries stay visible with real reasons.
* Benchmark rubric dimensions are deterministic heuristics over artifacts and validation
  reports — they measure contract compliance, honesty labelling, structure, depth and
  reliability, not subjective prose quality; `scoring_method` strings say exactly that.
* The owner's per-division dropdown selections (`data/cosmos/llm.json`) are the router's
  pin layer; free-first applies whenever nothing is pinned, which is the default for the
  automatic script flow.
* The live profile "The Business Money Blueprint" was synced to the active style
  (`video-rick-clips-3d-stickman`) during verification; the completed `[E2E check]`
  demo topic remains in the backlog as proof and can be removed like any topic.
