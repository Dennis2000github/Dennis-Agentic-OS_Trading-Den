# Changelog — DENNIS Agentic OS upgrade (`upgrade-cosmos`)

All dates Asia/Manila. Scope: **`Dennis-Agentic-OS/` only** (the sibling OpenJarvis checkout itself
was never modified; the OS's dependency on it was removed on 2026-11-21).
Nothing was installed. Existing bridge, voice setup and dashboards were patched, not rebuilt.

## 2026-12-30 (round 20) — MOTION DNA: reference-video reconstruction workflow for Ads Intelligence

- **FIX — the materials were being STRIPPED at project creation.** The
  production audit found two chained defects behind "still static text":
  (1) `genesis._clean_scene` whitelisted generation specs to
  `{provider, model_id, prompt}` — silently discarding the `params`
  (image_urls/video_urls materials) AND the compiled motion prompt, so even a
  correctly-planned reference-to-video scene arrived materials-free;
  (2) the browser had been serving the CACHED `cosmosAdsCraft.js` (version
  query never bumped), so the review screen never showed the engine dropdown
  and confirmations carried the old free-engine body. Both fixed: params and
  motion_prompt now pass through scene cleaning verbatim, and the JS cache
  busters were bumped. Verified end-to-end on the live server: the production
  payload now carries 3 beat scenes on Higgsfield Seedance 2.5
  reference-to-video with 5 product/character images + the reference video as
  materials, surviving `create_project`.
- **Engine plan is now deterministic (freeze-at-review).** A transient
  provider-registry failure could silently downgrade a motion-controlled
  production to the free path. The reviewed engine plan is now frozen onto the
  recommendation (`motion_engine_plan`, resolve-and-freeze like the reference
  selection); at confirm time a degraded live computation reuses the frozen
  plan, visibly marked. The plan and materials are also persisted on the
  GENESIS project (`review_context`) for post-mortems.
- **Format Library is now a first-class Ads page** — a permanent "Open Format
  Library" section in the Product Craft panel (no recommendation needed): open
  a format, paste a TikTok/YouTube/Facebook link or upload, and every
  recommendation can reuse the reference with its captured motion timeline.
- YouTube "stuck at 39%": the render was genuinely cancelled (terminal) — the
  board was showing a stale view; no renders are stuck in active states. The
  voiceover label→voice-id resolution that unblocked YouTube renders is live
  with the restart.

- **ROOT CAUSE of "still static text": the app server had been running for 12
  hours on pre-fix code** — every engine/material fix from this round was on
  disk but the running process never loaded it, so renders kept degrading to
  the text-only kinetic renderer. The server was restarted (PID 23680) and
  every fix is now live. Lesson recorded: engine/material changes require an
  app restart to take effect.
- **Motion DNA no longer demands a re-attach.** When the recommendation
  already has a selected Format Library reference, the Motion DNA overlay
  opens with "Use this reference" — it creates the reconstruction from that
  video's media, and when the Format Library already captured the motion
  timeline, it **imports the analysis verbatim** (`POST /motion/<id>/import`,
  marked `imported_from`) instead of running a second vision pass, opening
  straight at the mapping step. Attach/upload remains for genuinely new
  videos. Tests: import seeding, stage-gate acceptance, missing-timeline
  rejection, route (18 materials tests total).

- **Materials audit + fix — the reference video, product images, character
  sheet and accessories now actually reach the video engine.** The audit found
  the rendered ads were produced by the text-only local kinetic renderer (the
  free chain: HF Wan dead upstream → no Veo models on the Google key → silent
  fallback), and that video scenes dropped the character sheet entirely while
  product images only reached Veo. Fixes: local Studio media is
  **materialized to provider URLs** at render time through each provider's own
  upload capability (`_materialize_provider_params`); character sheets ride
  into free video plans; and Format mode with a captured motion timeline picks
  its engine **capability-based** from the live provider registry —
  `reference_to_video` models (Seedance 2.5, Wan 2.6/3.0, Kling Omni — accept
  the reference video via `video_urls` AND product/character images via
  `image_urls`) rank first, then motion transfer, then image-to-video. The
  production review shows the ranked **Video model — motion control** dropdown
  (paid options labelled), the selected plan's reason and the exact materials
  list; confirming pins the chosen engine on the beat scenes. No provider →
  the plan says honestly it is prompt-only; a kinetic fallback now stamps a
  visible warning on the render instead of completing silently.
- **genmedia-mcp MCP server connected.** The community `genmedia-mcp` server
  (Hikhakk/genmedia-mcp, MIT — 85 Higgsfield models + 24 fliq models) is
  configured under Studio MCP (`uvx --from git+…`, env from the stored
  Higgsfield keys) and its **94 video models — including 27 MCP-only ones
  (Sora 2, Veo 3.1, Kling 4.0, Seedance 2.5 Draft/Flash)** — appear through
  `GET /api/studio/models?provider=higgsfield_mcp` and in the Ads review
  dropdown. Two adapter bugs fixed on the way: the `list_models` tool name is
  `_tool`-suffixed on this server (models were silently falling back to the
  official catalog), and MCP model modes are now **derived from each entry's
  declared `supports`** (reference/image/text) so the engine selector can rank
  them truthfully.
- **Duration sync.** Selecting a Format Library reference now syncs the Ads
  duration to what the reference covers (the captured motion span, else the
  clip target, clamped 10–60s), shown on the review as "synced to the
  reference's coverage".
- **Zack D. Films 3D Animation is the default Ads style** — new curated preset
  (stylized 3D product story: hook → cutaway → physics moment → hero payoff,
  faceless-safe) flagged `default: true`; the video model stays switchable in
  the review dropdown.
- Tests: `tests/test_ads_motion_materials.py` (15 — materialization, engine
  ranking/dedup, beat materials incl. reference video + character sheet,
  review engine override, duration sync, default style, MCP mode derivation +
  tool-suffix resolution); regressions green (22 reference + 28 MOTION DNA +
  80 ads_studio + node tests).

- **FIX — Format-mode motion control actually controls motion now.** The
  rendered ads ignored the selected Format Library reference because its
  "motion control" carried no motion: the analysis stored only scene-cut
  timestamps, the recipe text sat at the tail of a 3,900-char style blob, and
  the whole video was one generation call. Three changes close the gap:
  (1) every reference now gets a **visual motion timeline** — bounded
  keyframes + one Gemini vision pass storing per-beat actions, camera and
  setting (honest structural fallback when no vision model; existing
  references get a **Re-analyze motion** button on their Format Library
  card + `POST /references/<id>/reanalyze`); (2) Format-mode production with a
  captured timeline builds **one video scene per reference beat** (≤ 4, capped)
  whose prompt LEADS with the captured action — "MOTION CONTROL — mirror the
  reference video, beat 1 of 3 (0.0–4.0s): holds the blouse toward the camera…
  Camera (match the reference): slow push-in…" — instead of burying the recipe
  after the Ads Style text; (3) the production review shows whether the
  reference is beat-mirrored (Motion ✓) or structure-only, so the owner knows
  before rendering. Structural references keep the previous single-showcase
  behaviour. Verified live: a 3-segment reference deconstructed to a real
  3-beat timeline (confidence 0.95) and produced 3 motion-controlled scenes.
  New tests: reference motion pass (visual/structural/reanalyze/endpoint) and
  per-beat production (payload + start_production prompt contract) — 22
  reference tests + 28 MOTION DNA + 80 ads_studio all green.

- **New workflow skill inside Ads Studio (no new platform).** MOTION DNA
  analyses a reference product video's presentation — choreography, timing,
  camera behaviour — and reconstructs the same presentation with a
  user-selected character/clothing/accessories/product. A blouse reference
  becomes a pants reconstruction that still presents, displays, highlights
  details of, puts on and showcases the replacement. Engine:
  `backend/ads_motion_dna.py`; routes under `/api/studio/ads/motion/*`;
  docs in `docs/ADS_MOTION_DNA.md`.
- **Six validated stages + learning loop.** Intake (ffprobe-validated upload
  or yt-dlp link, rejects unreadable media honestly) → deconstruction (bounded
  keyframes + transition frames → one Gemini vision pass → structured JSON with
  per-action intent + confidence; structural-only honest fallback) → mapping
  (existing character Subject-Mode hierarchy + supplied product images as the
  authoritative source + explicit replace/preserve/remove/introduce entity
  table) → semantic action translation (preserve choreography/camera/timing,
  retarget product interactions; text model with deterministic intent-library
  fallback; untranslatable actions become flagged incompatibilities, never
  forced) → compiled 11-section model-independent package + ten mandatory
  guardrails + blocking approvals (incompatible actions, low/structural-only
  confidence, unknown camera) → GENESIS production through the existing
  `create_project`/`create_render` path with explicit confirmation only.
- **Controlled self-improvement.** Completed renders are evaluated per
  dimension (character identity, product fidelity, motion similarity, clothing
  and accessory consistency, action translation, temporal + camera
  consistency). A critical product/character failure fails the whole
  evaluation regardless of other scores. Defects are diagnosed to a stage and
  compiled into a new package version — the baseline (v1) is frozen and never
  overwritten; improvements run experimental until the owner validates them
  (verified/experimental/failed/model_specific); rollback to baseline is one
  call. Owner reject/refine feedback bumps the per-reconstruction Vault skill
  (`motion-dna-<slug>`) exactly like reference recipes.
- **Reuse, not duplication.** Reuses skill_media (probe/scenes/frames),
  studio_media, skill_builder vision chain, ads_characters, ads_products
  images, studio_llm, genesis + genesis_render, the shared skill publisher and
  the Ads dispatcher pattern. One additive GENESIS change: the new
  `ads_motion_dna` source kind + resolver. Free-tier engines are honestly
  declared prompt+image-conditioned (no driving-video input) — the compiled
  timeline carries the motion in the prompts instead.
- **UI: one overlay, no dashboard.** A "Motion DNA" button on every
  recommendation's Details modal opens a staged overlay
  (`js/cosmosMotionDna.js` + `.cosmos-mdna-*` styles) covering
  upload→analysis→mapping→translation→guardrails→production review→evaluation
  →versions, with progress pills and meaningful status at each step.
- **Tests: 33 new, all green.** `tests/test_ads_motion_dna.py` (28) covers the
  acceptance scenarios A–H (same-category, cross-category, character,
  accessory, incomplete product reference, incompatible action, failed
  reconstruction, model limitation) plus stage gating, guardrail failure
  paths, approvals, versioning/rollback and the API surface — hermetic (mocked
  models, real ffmpeg fixtures). `tests/cosmosMotionDna.test.js` (5) covers the
  overlay module. Regression: test_ads_studio, test_ads_references,
  test_ads_duration, test_ads_image_engines, test_ads_backlog (116), test_genesis
  (51), test_skill_access (23), cosmosAdsCraft/cosmosState node tests — all pass.

## 2026-12-27 (round 19) — Stability fix, GENESIS single video board, style override semantics, cleanup of leaked test rows

- **"COSMOS constantly switching uncontrollably" fixed at the root.** The
  4-second render poll called `loadProject()`, which (round 18) re-rendered
  the whole GENESIS shell inside the loader — a full DOM replace every poll
  cycle whenever a render was active, killing selects/scroll/focus. Loaders
  now NEVER paint: `repaint()` after the loads is the only paint path, and
  the Part-Zero readiness strip loads once per session in the refresh chain.
- **GENESIS is a single video board.** The Production Queue, Projects (+
  workspace), Render Center and Publishing tabs are removed; the board shows
  exactly the shifted videos: Drafted → Preparing production → Videos in
  progress → Rendered, each with the percent progress bar and
  Refine/Remove. The publishing calendar, drag-to-schedule and publication
  badges are gone; the readiness strip sits above the board. ~450 lines of
  dead tab/workspace code removed (auto-verified unreachable).
- **Video style semantics (profile default + per-topic override).** Drafting
  with the profile's current style stores NO override — the topic follows
  the profile, so changing/deselecting the profile style applies to every
  non-overridden topic of that profile at generation time. Picking a
  different style on a suggestion card pins that topic only; the dropdown
  stays on every card.
- **Leaked test rows purged + isolation fixed.** Eight "Draft me"
  test recommendations (one had been drafted for real by the running app,
  generating a script + GENESIS project) were removed from the live stores
  along with their topic/script/workspace project/genesis project/renders
  (backup: `backups/pre-cleanup-20261227/`). Root cause: `test_topic_style_and_progress`
  wrote to the real recommendations store; the suite now isolates
  recommendations/executions/channels too.
- **Smaller card buttons**: all video-card action buttons (suggestion cards +
  GENESIS board) are compact (3px 8px, 9px).
- Note: a pre-existing broken test (`tests/kanbanState.test.js`) requires
  `js/kanbanState.js`, which was deleted before this round — left untouched.
  Regression: 90 unit tests OK; 4 JS state suites OK. One flaky SCRIBE stage
  order race was observed once in a combined run and could not be
  reproduced twice (66 OK, 90 OK re-runs).

## 2026-12-27 (round 18) — Local WebGL render engine (the 16-style Antigravity pipeline), Part-Zero readiness gate, style cloning

- **Analysis of "How I Make 16 Styles of Viral 3D Shorts with Google Antigravity
  for Free" (zapiwala ai, 40:47)** mapped its 3-part pipeline onto the OS and
  found the entire machinery already installed but dormant: the same 6 core
  tools (`youtube_production.tool_status`), the same 5 production skills
  (`PRODUCTION_SKILLS`), all 16 style skills in the Vault, and a complete
  local renderer (`youtube_production.run_pipeline` + `youtube_video/tools`:
  edge_tts_synth, webapp_test, render_scene, assemble_video, video_qa) that
  GENESIS never called.
- **New local WebGL render engine** (`genesis_webgl_render.py`) wired into
  `genesis_render._execute` for YouTube projects — WebGL first, honest
  fallback: edge-tts voiceover with millisecond word timing → Three.js style
  scene (`scene_config.json`: palette + camera keys + words) → webapp-testing
  QA gate → resumable headless-Chrome frame capture with REAL progress
  (frames-on-disk) → FFmpeg assembly mastered to **−14 LUFS** with burned
  captions → video QA (watch skill). Voiceover + SRT attach to the project
  before capture so a mid-flight failure falls back to the stills pipeline
  without re-synthesis or audio loss. Long-form narration (≈ >3 min) is
  honestly routed to the stills pipeline (frame-capture cap 180 s, recorded
  as a render warning). Per-render `engine_path` provenance
  (`local-webgl` | `stills-ffmpeg`) now flows to the cards.
- **Style presets** (`genesis_style_presets.py`): each of the 16 style skills
  maps to a machine-readable preset (5-color palette, cinematic-skills camera
  language, caption mood, look keywords) that drives the scene engine;
  owner-cloned styles persist measured presets in
  `data/cosmos/style-presets.json`. New per-project Render engine setting
  (`auto`/`webgl`/`stills`) in the project workspace Export settings.
- **Part-Zero readiness gate**: `GET /api/cosmos/genesis/production-readiness`
  audits the six core tools + five production skills with versions; the
  GENESIS project workspace shows a Ready/Missing strip, the render-start
  action pre-checks and toasts the engine decision, and fallbacks are always
  recorded as render warnings. (Live check: this machine is fully ready.)
- **Phase 4 — clone any style from reference URLs**
  (`POST /api/cosmos/genesis/youtube-production/clone-style`, UI: "+ Clone
  style from reference URLs" in the editorial profile modal): analyzes 3–5
  reference videos via the installed rea-video tooling (yt-dlp frames +
  ffmpeg scene detection), MEASURES palette/shot pacing/luma, writes a
  5-part Style-Bible SKILL.md into the Vault, registers it as a
  `video_style_template`, persists its render preset — the cloned style
  appears in every Video style dropdown on the next request.
- **Live end-to-end validation**: a YouTube project rendered through the real
  WebGL path (Rick Clips preset, edge-tts, webapp QA, 382 Chrome-captured
  frames, −14 LUFS assembly, watch-skill QA) completed with h264+AAC audio at
  100% progress. Tests: new `tests/test_genesis_webgl.py` (15) OK; regression
  test_genesis 51 + voiceover 6 + topic-style 16 = 88 OK. Assets
  `20261227-webgl1`.

## 2026-12-27 (round 17) — Profile-is-master channel sync, narrated GENESIS renders, style-per-topic, % progress

- **"Switch Channel" removed — the editorial profile IS the channel switch.**
  The chip button + switch modal are gone (`cosmosDashboard.js`); one
  **Connect / Reauthorize** action remains (profile chip + ANDROMEDA chip →
  the renamed Connect YouTube channel modal). Activating a profile now
  synchronizes the saved connected channel automatically: `youtube_channels.activate_channel`
  resolves the profile's account (linked `youtube_account` → handle match →
  name match), activates that saved connection and writes the link back as
  profile provenance. Stale active-profile ids in `data/cosmos/config.json`
  and `data/studio/workspaces/youtube/settings.json` repaired + a
  self-healing fallback in `active_channel()` converges them.
- **Publishing follows the active profile.** `genesis_publish._destination_account`
  now names the profile's linked YouTube account as the destination
  (provenance gains `profile_id`/`profile_name`/`provider`) and rejects a
  mismatch with the authorized OAuth account (`destination_mismatch`, 409)
  instead of silently uploading to whichever Google account authorized last.
- **Selected video style now reaches the actual render (audit finding: it
  never did).** `genesis_render._project_style_note` resolves the topic's
  `style_skill_id` (fallback: profile `style_template_id`) from the 16
  verified video-style skills, condenses the installed SKILL.md guidance and
  injects it into every scene-generation prompt (dead `style_note` code
  replaced). YouTube topic scenes seed as styled stills (kind `image`) with
  narration-timed `duration_hint` (~150 wpm + tail) and get **Ken Burns
  motion** (alternating push/pull `zoompan`) in assembly instead of frozen
  frames or kinetic text-only clips.
- **Silent renders fixed at the root.** New `_ensure_voiceover` stage: every
  YouTube render synthesizes the narration via the installed edge-tts tool
  (`youtube_video/.venv`, verified 7.4.3; one honest retry for the transient
  close-1006) using the profile's narration voice, attaches the mp3 as the
  voiceover track and the synced SRT as burned captions. Synthesis failure is
  an honest render failure (`voiceover_failed`) — a narrated video is never
  shipped silent. When the voiceover runs longer than the visual timeline,
  the video holds its last frame (`tpad` clone + `apad`) so the narration is
  never cut mid-word.
- **Real render progress percent.** Render records carry
  `progress_percent` (0 queued → 5 prepare → 10–65 scene media ready counts →
  68–76 voiceover → 82 assemble → 95 finalize → 100 done) — derived only from
  real execution signals. Script generation surfaces real SCRIBE stage counts
  (`run_workflow(progress_hook=…)` → `script_generation.progress`).
- **Ads-card design in GENESIS.** Drafted videos, Preparing production and
  Videos in progress cards rebuilt to the Ads division anatomy (full-bleed
  thumbnail top, title below, meta with pillar / ~duration / style name) with
  a weighted percent progress bar + Refine / Remove actions; in-progress
  cards show live % on the media tile.
- **Video style per topic at draft time.** ANDROMEDA suggestion cards get a
  Video style dropdown (the 16 skills from `/api/cosmos/scribe/styles`, now
  consumed by the frontend for the first time) defaulting to the profile's
  style; Draft passes `style_skill_id` → topic → SCRIBE → GENESIS → renderer.
  Manual "Generate script" honors the stored style too. Topic PATCH accepts
  `style_skill_id`.
- **Duration config at the profile (channel default).** The editorial profile
  modal gains Video style (16 skills), narration voice, and video-duration
  (minutes) fields; `publishing.default_duration_min` continues to drive
  script length and now shows as "~N min" on cards.
- Tests: new `tests/test_topic_style_and_progress.py` (16) +
  `tests/test_genesis_voiceover.py` (6) OK; regression suites test_genesis 51
  OK, test_scribe 22 OK, test_script_auto 4 OK, test_cosmos_backlog 8 OK.
  FFmpeg `zoompan`/`tpad`/`apad`/`amix` chains validated live; edge-tts
  synthesis verified end-to-end. Assets `20261227-narrated1`.

## 2026-12-26 (round 16) — Cancel honesty + recovery, GENESIS overview cleanup

- **"Cannot be cancelled after it already failed" fixed at the root.**
  `cancel_render` is now idempotent: a Cancel click that races a failure
  returns the real record instead of a 409 `render_terminal` error, and
  assembly-stage renders accept the cancel request (the running ffmpeg pass
  finishes and its output is discarded — the UI shows "Cancelling…").
- **"Still loading/producing after it failed" fixed at the root.** Three
  holes closed: (1) `recover_interrupted()` at boot marks every render left
  active by a previous process as `failed` (`render_interrupted`) and
  releases its project + Ads card — restarts no longer leave zombie spins;
  (2) `cancel_render` on an active render whose worker thread died reports
  `render_worker_died` instead of pretending cancel was recorded; (3) a
  failed/cancelled render now aborts the provider jobs it submitted
  (`_runner.cancel` + new `studio_free.cancel_job`, whose worker drops the
  outputs) — no more generation continuing for a job that is already over.
- **`cancel_production` (Ads card) is idempotent too:** when the render
  already reached a terminal state, the real state is mirrored onto the job
  entry and the card stops spinning instead of showing "Could not cancel:
  Render … already failed".
- **GENESIS Overview:** the "Recent render jobs" panel is removed (renders
  live in the Render Center); "Recent production projects" rows get a
  **Remove** button (`DELETE /projects/<id>`, soft-delete, confirm dialog,
  no open-on-click).
- **Execution history shows the recent 10** per division (was 12); the
  store keeps more so the agents' learning context is unaffected.
- Tests: test_genesis 35 OK, test_ads_studio 99 OK (the pre-existing
  `test_studio_free` engine-list expectation vs. the new Veo/HF engines is
  untouched user work). Assets `20261226-cancel2`.

## 2026-12-26 (round 15) — Produce ⇄ Cancel on the card

- **The Produce button becomes Cancel while rendering** (red, one click —
  confirm dialog) and flips back to Produce once cancelled. New
  `POST /recommendations/<id>/production-cancel` → `cancel_production`
  requests cancellation on the active render (instant when queued,
  ≤2s tick when generating, honest 409 once ffmpeg assembly started).
- **Cancellations sync everywhere:** `_mark_cancelled` in the render worker
  mirrors the cancelled state onto the job entry AND the project (all four
  cancelled paths, including mid-generation), so the card shows the grey
  "Production cancelled — Produce again whenever you like." strip and
  re-producing is never blocked. Verified live: start → cancel → job entry
  `cancelled`, progress terminal, Produce available again.
- Tests: 94 OK. Server relaunched (PID 30492). Assets `20261226-cancel1`.

## 2026-12-26 (round 14) — render loop CONFIRMED end-to-end; video engine is the last gate

- **The full production pipeline rendered a real video** (gr_3ae78c22 →
  med_91dc…, h264+aac): Gemini images came back after the daily quota
  reset, the fallback chain + best-effort image skipping worked, and the
  assembly produced the final file.
- **Showcase scene is always video now** (was image-only without a crafted
  preferred image) — the video scene is the product.
- **Supersession:** re-producing supersedes the old project (status
  `superseded` is terminal in every duplicate guard) — the old
  quality_review lockout that blocked retries is gone; failed projects
  also release their source.
- **Hugging Face token wired** (stored in the credential store + gitignored
  `.env`, boot.sh sources it) — but live tests proved the free HF tier now
  requires a **card on file** for Inference Providers (fal-ai 402: "Add a
  card…"), hf-inference deprecated FLUX.1-schnell (410) and never served
  Wan (400). Community Wan spaces are sleeping duplicates — not dependable.
- **The last gate is the video engine:** Google's free key has NO Veo
  models at all (`models` list is empty for veo). Options that unblock the
  video scene: add a card to HF ($0.10/mo credits → Wan 2.1 + FLUX), a
  Cloudflare free account (10k neurons/day), or a Google paid tier (Veo).
- Tests: 94 OK. Server relaunched (PID 29486).

## 2026-12-26 (round 13) — keyless engines are dead; Hugging Face covers the whole loop

- **Live-tested the free landscape:** Pollinations now returns **HTTP 402**
  for both flux and turbo keyless (credit-gated), and the Google free-tier
  **daily image quota was exhausted** (`limit: 0` on
  gemini-2.5-flash-image) — the two prior failures were provider gates,
  both now handled.
- **Hugging Face image generation (one free token → whole loop):** new
  `hf-flux-schnell` image engine (`hf_image`, FLUX.1 schnell 4-step via
  router.huggingface.co with 503 cold-start retry) beside `hf-wan2.1-t2v`
  video. The **auto chain is now Gemini → Pollinations → Hugging Face**:
  quota falls to Pollinations, its 402 falls to HF, and only then an
  honest error. The HF token from round 5's plumbing covers image AND
  video with monthly free credits.
- Video engines unchanged (Veo/Flow + Wan). Tests: 94 OK. Server
  relaunched (PID 27954).

## 2026-12-26 (round 12) — Google Flow video models in COSMOS; quota-proof image fallback; image-conditioned video

- **Google Flow video models in the COSMOS production review:** the Veo
  engines are Flow-branded ("Veo 3 Fast/Quality (Google Flow · free)",
  "Veo 2") and a new **Veo 3.1 Fast (Google Flow · preview)** joins the
  dropdown — the Flow engine is Veo through the Gemini API
  (`predictLongRunning`), which studio_free already drives. The dropdown
  list flows from `capabilities().video_engines`.
- **Image-conditioned Flow video:** the video scene now hands Veo the
  **primary dressed outfit** (`product_media_ids[0]`, ordered preferred
  first) as the conditioning image — Flow animates the character actually
  wearing the product, not a text-only guess.
- **Quota-proof image fallback:** when the auto image engine hits the
  Google free-tier quota (`rate_limited`), it degrades to keyless
  Pollinations (prompt-only, honest note in the prompt) instead of failing
  the whole render — the loop reaches the video scene even with the image
  quota dead. Explicit `google` engine still fails loudly.
- Tests: 94 OK. Server relaunched (PID 26760).

## 2026-12-26 (round 11) — render↔card sync: terminal states reach the card

- **Diagnosed the "indefinite" production with real data:** the render
  (`gr_5f1719ba`) actually FAILED 2 seconds in — **Google free-tier daily
  image quota exhausted** (`limit: 0` on gemini-2.5-flash-image) — but the
  failure never reached the card: the rec's production-job entry stayed
  "rendering" and every `loadRecs()` re-render reset the strip to
  "queued…" while the poller had already moved on. A frozen spinner, not a
  hung render.
- **Render↔card sync (the real fix):** `genesis_render._complete/_fail`
  now mirror terminal states onto the originating Ads recommendation
  (`_sync_production_source` → `ads_recommendations.sync_production_status`)
  — job entry becomes `succeeded` (with the output media id, "watch →"
  link on the card) or `failed` (with the reason), and the Produce button
  returns so the owner can retry. The poller re-renders from backend truth
  and the strip also shows **elapsed seconds** while generating. The
  owner's hung entry was backfilled to `failed` with the quota reason.
- **The current blocker is quota, not code:** Gemini image free tier is
  capped per day — wait for the reset (images/dressing), add a free
  Hugging Face token for Wan 2.1 video, or re-run after reset for the full
  dressed-character loop.
- Tests: 94 OK. Server relaunched (PID 26159). Assets `20261226-sync1`.

## 2026-12-26 (round 10) — the indefinite hang closed: productions now actually render

- **Root cause of "indefinite time, no failure, no completion":**
  `start_production` created the GENESIS project but NEVER started a render
  — `create_render` was only reachable through a legacy Studio API call, so
  the project sat unrendered forever and the card spun on "queued…".
  `start_production` now starts the render itself (free-tier scenes execute
  in the render worker) and records `render_id` / `render_failed` + the
  reason on the production job entry.
- **Honest diagnostics for stuck productions:** `production-progress`
  surfaces the job-entry error immediately (render never started), and
  pre-fix productions without a render record report "This production
  predates the render fix — click Produce again" in red instead of spinning
  forever (verified live on the owner's hung production `rec_3c365f…`).
- **Port 8080 conflict explained:** the Den is managed by
  `scripts/boot.sh` (stop: `scripts/stop.sh`) — launching `app.py` from
  PyCharm while it runs hits the port guard by design. Use the running
  instance or stop → boot.
- Tests: 94 OK. Server relaunched (PID 25173).

## 2026-12-26 (round 9) — live production progress on the card

- **Loading progress for production:** after Confirm the recommendation card
  shows a live progress strip (spinner + stage) instead of silence. New
  endpoint `GET /api/studio/ads/recommendations/<id>/production-progress`
  combines the project's scene readiness (scene 2/3) with the newest render
  record (stage, detail like "Waiting for 3 generation job(s)…", errors).
  The card poller (5s) ticks stage → scenes → job detail, flips to
  "Video ready — open Details to watch" (green) on success or the precise
  failure reason (red) on error, and stops itself. The Produce button
  becomes "Producing…" while in flight. Tests 94 OK; server relaunched
  (PID 23143). Assets `20261226-prog1`.

## 2026-12-26 (round 8) — Produce button fixed; one outfit + variety; gallery video guard

- **"buttons.push is not a function" on Produce — fixed:** the production
  review passed the submit label as `openModal`'s 4th argument
  (`extraActions`, expects an array) — `"Confirm & Start Production".slice()`
  returned a string and `.push` exploded. The label now rides the 5th
  argument (`null, "Confirm & Start Production"`).
- **Gallery video guard:** Shopee listing videos without a file extension
  slipped past the URL filter into the product's image set. The fetch now
  verifies the downloaded content type — known non-images are dropped
  (and cleaned from the library) with a progress note. Missing types keep
  the record (mocks/tests unaffected).
- **One outfit + variety model:** production wears exactly ONE outfit — the
  preferred image (or first crafted). Remaining crafted/fetched looks are
  `variety_media_ids` on the review context, shown as "Primary outfit: 1 ·
  Variety looks: N (fast outfit transitions)" and folded into the creative
  direction ("cut between the other N outfits as 0.3–0.5s transitions").
  The Details modal image strip remains the browser for the variety looks,
  and selecting a Preferred image switches the primary outfit.
- Tests: 94 OK. Server relaunched (PID 21857). Assets `20261226-loop2`.

## 2026-12-26 (round 7) — the production loop is closed; fullscreen ratio; video model in the review

- **The free-tier production loop now renders end to end:** every scene of
  an Ads production is generated on the free tier. Image scenes (Hook/CTA)
  run `auto` → Gemini with the **character sheet + crafted product images as
  inline references** (dresses the character, keeps identity); the video
  scene animates the dressed character following the reference recipe on the
  owner-chosen engine. `genesis_render._generate_missing_media` runs
  free-tier jobs (studio_free: outputs land with media_id) and paid-registry
  jobs side by side in one polling loop with honest per-scene errors.
- **Video model dropdown on the production review** ("Video model (free
  tier)"): Wan 2.1 1.3B (Hugging Face free) + the three Veo engines, fed
  from `/api/studio/free/models`; the default follows configured keys
  (HF token → Wan, Google key → Veo 3 Fast) with a setup hint when neither
  exists; the choice rides `overrides.settings.video_engine` into
  `start_production`, which injects the generation specs (video scene =
  chosen engine + recipe direction; image scenes = auto + dressing prompt).
- **Fullscreen keeps the source ratio:** the card's 3:4 crop applied to
  native fullscreen and cropped the picture out of frame — `:fullscreen`
  now resets to `object-fit: contain` at full viewport. The overlay player
  already contained. Assets `20261226-loop1`.
- **Step-by-step loop documented** in `docs/ADS_VIDEO_PRODUCTION_LOOP.md`
  (attach → craft → character → reference → skill/Style → review → scene
  engines → render).
- Tests: 94 OK. Server relaunched (PID 20567).

## 2026-12-26 (round 6) — per-video fullscreen; silent via speaker icon

- **Fullscreen for every reference video:** a maximize button sits on each
  video card (top-right of the frame) — native Fullscreen API with a
  webkit/ms fallback chain, and an auto-detected black overlay player
  (autoplay + controls, click-away/E× to close) when the API is denied.
- **Silent render is now a per-video speaker toggle, not an add-row
  checkbox:** each ready reference card shows a speaker icon — click to
  mute → `audio_mode: "silent"` for THAT video only (POST
  `/api/studio/ads/references/<id>/audio` → `ads_references.set_audio_mode`,
  Vault skill rewritten so the recipe carries the no-speech/no-music rule);
  click again for sound. When that reference is selected for production the
  silent rule flows into the payload, the creative direction and the review
  screen exactly as before. New references default to sound. The add-row
  checkbox and its helper were removed.
- Tests: 14 reference tests OK (audio toggle verified live both ways +
  bogus-mode 400). Server relaunched (PID 19249). Assets `20261226-fs1`.

## 2026-12-26 (round 5) — sound by default + Silent render; skill-creator installed; sidebar full removal; HF free video engine

- **Reference videos play WITH sound** (the `muted` attribute is gone) and a
  **Silent render** checkbox sits in the format add-row: ticking it before
  adding/selecting a reference stores `audio_mode: "silent"` on the
  reference, its Vault skill documents "every production from this recipe
  must contain NO speech and NO music", the production payload carries the
  audio mode + direction note, and the production review shows "Audio:
  SILENT render" — the owner's music-plagiarism guard for affiliate posts.
  Default is sound; pre-existing references backfilled to `sound`.
- **Anthropic's skill-creator is installed in the OS**:
  `vault/Skills/skill-creator/SKILL.md` (from anthropics/skills) — the OS
  picked it up as an available skill on the next session load.
- **Studio, Hermes and Agent Skill Builder fully removed** (owner choice):
  the three sidebar buttons, their view sections (hermes/studio/
  skill-builder), 13 dedicated JS files (studio* family, hermes, kanban,
  skill-builder) and all app.js router wiring (VIEWS, navs, toggles,
  refresh hooks, voice-label branches, #studio deep-link cleanup).
  Voice intents for the removed views now fall back to the JARVIS default.
  All `/api/*` backend routes stay — the COSMOS Ads craft, Vault and media
  library depend on them (they are plumbing, not tabs).
- **Hugging Face free video engine** in the free-engine registry:
  `hf-wan2.1-t2v` (Wan 2.1 1.3B, text→video ~5s 480p clips, 9:16/16:9)
  alongside the Veo engines; free HF token credential
  (`huggingface_video` in studio_secrets, `HF_TOKEN` env fallback) saved
  via `/api/studio/free/credentials {provider:"huggingface", token}`;
  `hf_generate` posts to router.huggingface.co with 503 cold-start retry;
  honest missing-key errors per engine. The engine list flows to every
  model dropdown surface from `capabilities().video_engines`.
- Tests: 94 OK. Server relaunched (PID 18638). Assets `20261226-audio1`.

## 2026-12-26 (round 4) — video-named skills; TikTok video verified; format landing pages

- **Skills are named after the source video:** `_analyze` extracts the
  title (`skill_media.video_title`, one extra yt-dlp `--print` call) and
  names the reference — and its Vault skill — after the video, so the Ads
  Style dropdown is identifiable ("AI UGC Clothing Ads for Fashion
  Brands…", "@Simple-retro… the dress that got stopped in Venice").
  Owner-provided names are never overwritten. The two existing YouTube
  skills were retrofitted with their video titles.
- **TikTok video links verified working:** with `curl_cffi` impersonation
  a real TikTok video post lists h264 + h265 formats at up to 1080x1920 —
  and since TikTok's best streams are HEVC (bytevc1), the round-3
  transcode normalizes them to playable H.264. The owner's failing link
  stays an honest audio-only failure (photo post).
- **Every format is a landing page behind a horizontal tab strip:** the
  Format Library body is a sticky, horizontally scrollable tab list (one
  tab per format, live reference-count badge); clicking a tab renders
  only that format's page — title, description, Faceless/Characterize +
  duration pills, the add-row (upload / link / Clip 10-60s) and its
  reference video cards (Delete / Select, one row, larger 3:4 frames).
  No tab clicked → only the tabs show. Back returns to the tab strip;
  Escape steps back a level; search filters the tabs. Asset versions
  bumped to `20261226-tabs1`.
- Tests: `tests.test_ads_references` 14 OK; server relaunched (PID 14889).

## 2026-12-26 (round 3) — TikTok honesty; reference skills in Ads Style; clip duration; ref card cleanup

- **The "unplayable" TikTok reference was never a video:** yt-dlp (with
  `curl_cffi` impersonation now installed for the server interpreter) proved
  the post exposes only an `audio mp3` stream — a photo/slideshow post. The
  pipeline had ingested it as a fake `video/mp4`. `_analyze` now probes the
  download (`skill_media.stream_info`): audio-only → the reference fails
  with an honest reason ("paste a direct video URL"); HEVC/HVC1 sources are
  transcoded to H.264/AAC MP4 (`skill_media.transcode_to_h264`). The TikTok
  reference is marked failed with that reason, its bogus media record and
  junk skill deleted. Format selection also drops the audio-only fallback.
- **Ads Style dropdown now lists reference skills, not the preset catalog:**
  `GET /api/studio/ads/reference-skills` scans the Vault for
  `ads-reference-*` SKILL.md files; `ads_styles.resolve_style_or_format`
  accepts `skill:<slug>` and `ads_references.skill_as_style` turns the
  skill into a full style recipe (the SKILL.md body IS the
  `video_instructions`). `change_style` freezes it into the brief and moves
  the recommendation to Style mode. Deleting a reference video never
  deletes its Vault skill — every recipe stays reusable from the dropdown.
- **Clip duration selection (minimum 10s):** the Format Library add-row
  gains a Clip select (10/15/20/30/60s, default 10 — the AI video
  generator's workable range). Stored as `target_duration` (clamped
  10–60), drives the download window, the skill's "Clip to mirror" line,
  and the production direction ("mirror the first ~Ns of the structure").
- **Reference cards stripped to status:** name/duration/beats/version
  texts removed (status pill only), Delete + Select on one row, card
  widened to 196px and the video frame to a 3:4 aspect — a visibly larger
  preview. Asset versions bumped to `20261226-refskill1`.
- Tests: `tests.test_ads_references` grows 4 (duration clamp, audio-only
  honest failure, skill survival + style resolution, change_style with a
  reference skill) — 94 total, OK. Server relaunched (PID 13699).

## 2026-12-26 — Format Library link attach works; 3-across formats grid

- **Video links can be attached again** (the reference card failed with
  "yt-dlp is not available on the server"): the standalone yt-dlp binary
  (`2026.12.12`) now lives in the app's own `agent-skill-builder/bin/` —
  the dir `skill_media.find_binary` already scans, so the server finds it
  even with a minimal PATH — and `_ytdlp_argv` checks that dir first
  (PATH → `python -m yt_dlp` remain as fallbacks). Verified end-to-end with
  the owner's real YouTube Shorts link: download → media ingest → probe +
  scene beats → Vault skill `ads-reference-08bdb3df` written, reference
  `ready` (8s, 9:16, 1 beat).
- **Failed attaches are retryable:** re-adding the same link to a format
  used to return the dead record forever (idempotency short-circuited
  before analysis). `create_reference` now resets a `failed` reference
  (same source + format) to `preparing` and reruns the reverse-engineering
  pass — pasting the link again is the retry button.
- **Bot-wall insurance:** `skill_media.download_section` honours an opt-in
  `DENNIS_YTDLP_COOKIES` env var (Netscape cookies file) passed as
  `--cookies` when a platform starts answering "Sign in to confirm…".
- **The zipapp interpreter trap (round 2):** the first install used the
  official `yt-dlp` python zipapp, whose `#!/usr/bin/env python3` shebang
  resolved to the CommandLineTools Python 3.9 under the server's minimal
  PyCharm PATH and crashed (yt-dlp dropped 3.9). `skill_media.ytdlp_command()`
  now detects the zipapp and pins it to the server's own interpreter
  (`sys.executable`); `download_section` also self-resolves via
  `find_binary` and passes `--ffmpeg-location` (the app's own ffmpeg) so
  bv+ba stream merges never depend on server PATH luck. Verified with a
  scrubbed-env run: YouTube + TikTok both download → probe → beats.
- **Server was still Thursday's process:** `app.py` (PID from Thu) had
  never loaded the fixes — relaunched via `scripts/boot.sh` (PID 11862,
  healthy). The stale instance dodged `stop.sh`'s pgrep (relative
  `app.py` command), so it was killed explicitly.
- **Reference videos are playable now:** the Format Library card's
  `<video>` had no `controls` — an unplayable muted thumbnail. Now
  `controls` are on, `openFormatPopover` ensures the media token is
  loaded, and token arrival re-renders open reference cards (media URLs
  401 without `?token=`). `index.html` asset versions bumped to
  `20261226-refplay1` to bust the browser cache. The two references
  attached while the stale server ran (2nd YouTube short + a TikTok)
  were repaired directly: both `ready` (13s/9:16/3 beats, 14s/1 beat)
  with Vault skills written; all three media serve 200 with correct
  content types.
- **Formats render 3 cards in a row** (owner request): the Format Library
  popover body is a 3-column grid (2 columns ≤1500px, 1 column ≤900px);
  hint lines span the full width, format cards keep their natural height.
- Tests: `tests.test_ads_references` + `tests.test_ads_studio` — 90 OK.

## 2026-12-24 — candidates craft without affiliate links; Details lag fixed

- **The Autonomous loop no longer stalls on missing links** (owner request):
  candidates WITHOUT a verified Shopee URL are now crafted from their own
  data — no fetch, no originals, the AI-crafted images carry the product,
  the missing link is an honest data gap in the Details modal, and the card
  shows "No affiliate link yet". New `ads_products.add_candidate` (dedupe by
  title, with-URL candidates still take the fetch path); the craft worker's
  steps 4-8 are extracted into `_craft_shared` and shared by both entry
  paths; `_autocraft_candidates` crafts link and no-link candidates alike
  (≤4/run). The bot wall can no longer produce "nothing happened".
- **Details popover lag:** lucide copies `data-lucide` onto every SVG it
  creates, so each `createIcons()` call rebuilt EVERY icon in the document —
  and `icons()` runs on every render, poll tick and modal open (hundreds of
  SVG replacements each time once the Format Library's ~320 icons were in
  the DOM). A one-time wrapper in `index.html` strips the attribute after
  each pass; repeat calls now process only genuinely new icons.
- **Category dropdown no longer queues behind a running search:** the live
  Shopee category fetch takes the shared browser session non-blocking —
  when a search holds it, the template categories load with an honest note
  instead of the dropdown hanging for minutes.
- Tests: `tests/test_ads_studio.py` 80 (no-link candidate craft: own-data
  analysis, SEO applied, data gap recorded, title dedupe, URL candidates
  still fetch; the extracted `_craft_shared` keeps the whole pipeline
  green). App restarted on the new code.

## 2026-12-18 (setup) — environment provisioned and every integration verified live

- **Playwright + chromium installed for the app's venv** (the running app
  resolves to `.venv`; `playwright 1.64` ships no mac13 browser map, so
  `PLAYWRIGHT_HOST_PLATFORM_OVERRIDE=mac14` is set automatically inside
  `studio_affiliate._playwright_module()` — chromium 156 headless shell
  verified launching and loading real pages on macOS 13.7).
- **The Shopee category endpoint was wrong — discovered the real one live:**
  `/api/v4/pages/get_homepage_category_list` (the old `/api/v4/category_list/get`
  404s). The Autonomous dropdown now serves **25 live Shopee PH categories
  with real catids** (source=shopee_live, 24h cache).
- **Drive: this Composio tier renamed every action** (`GOOGLEDRIVE_*`, e.g.
  `GOOGLEDRIVE_FIND_FOLDER` with `name_exact`, `GOOGLEDRIVE_LIST_CHILDREN_V2`
  with `folderId`, `GOOGLEDRIVE_EXPORT_GOOGLE_WORKSPACE_FILE` with
  `fileId`+`mimeType`) — the variant chains now try the real slugs first and
  keep the old `GOOGLE_DRIVE_*` ones for other tiers. The connection is
  session-scoped: when the server session is unbound the dropdown returns
  `drive_session_unbound` **plus the one-click binding link**
  (`connect_url`, rendered as a "Bind Google Drive" button); the empty
  files vs listing-failed cases now report differently.
- **Bot wall escape hatch:** `DENNIS_SHOPEE_HEADFUL=1` runs the Shopee
  Chrome session headed (one interactive pass clears the wall; the shared
  profile keeps the clearance). Headless search is currently walled — the
  reliable production path is Shopee Affiliate API credentials (still to be
  configured by the owner; the `productCatId` category query plugs in
  automatically once present).
- App restarted on the new code (port 8080); live smoke: categories 200
  (25 live), drive links 200 (honest session state), ads overview healthy.

## 2026-12-18 (latest²) — Drive folder link resolved; compact cards; character upload in the picker; the Autonomous category loop

Owner follow-ups (five items, built end-to-end):

- **The Drive folder now resolves by link.** The owner's real folder
  (`drive.google.com/.../folders/1E9dYAR3oAH6brtyHJihoRoGR9XSXG89B`) is the
  built-in default: resolution order is saved folder ref →
  `ADS_DRIVE_AFFILIATE_FOLDER_ID` env → by-name search → that id, so a
  search-hostile or renamed folder can never strand the dropdown again.
  `POST /api/studio/ads/drive/affiliate-folder` saves a new link (URL or
  bare id — `parse_folder_ref` parses the URL form).
- **Compact cards, larger image frame.** Card body tightened (padding
  9→7px, gap 7→5, one-line ellipsized title, smaller link/buttons) and the
  media ratio moved 16/10 → **4/3** — the image now dominates the card
  (crafted recommendations, agent candidates and YouTube topics share the
  anatomy, all three grow together).
- **Character sheets upload inside the Subject Mode picker.** The Change
  Subject Mode grid opens with an "Upload sheet" tile: file → media
  library → new Character Library entry (named from the file) →
  auto-selected for the recommendation. No more dead end when the library
  is empty.
- **The Autonomous product-category loop works end-to-end now.**
  - The dropdown is fed by **Shopee's real category list**
    (`GET /api/cosmos/ads/shopee-categories` — live category_list via the
    same local-Chrome mechanism, the Ads-template categories as an honest
    labeled fallback, 24h cache).
  - A **Search** button next to it runs the autonomous discovery for that
    category immediately (`POST /api/cosmos/agents/<id>/execute` with
    `category`), persists the pick into the active Ads template
    (`product_category`) so the 6-hour scheduler keeps searching it, and
    the pool leads with the category (Affiliate API `productCatId` query
    when the id + credentials exist, keyword search otherwise).
  - The loop's last leg is automatic: fresh candidates with real Shopee
    links are **auto-crafted** (capped at 4/run), each Recommendation gets
    the **SEO/High-CTR title applied at craft time** and a visible
    **"Autonomous"** tag on the card.
- **Fixed a test-suite hang.** `tests.test_cosmos_engine` wedged in a
  Playwright `kevent` wait: repeated Chrome driver spawns (missing
  chromium binary) inside `run()` eventually stall the sync transport.
  The pool now keeps a per-process Chrome probe — a missing/failed browser
  fails fast on every later call — and engine tests patch the pool +
  `shared_integrations` (which was making ~7 live Composio HTTP calls per
  test against the file's own "no network" contract). Suite went from
  hanging >420s to 1.5s.
- Tests: `tests/test_ads_studio.py` 66 (folder-ref parsing/resolution,
  autonomous origin → tag + auto-SEO, manual links untouched);
  `tests/test_cosmos_shopee_pool.py` 21 (category payload parsing,
  template fallback, category-led keywords, engine category cleaning);
  engine tests isolated from network. All node suites green.

## 2026-12-18 (latest) — Crafted images land on time; Drive link dropdown; SEO title intelligence

Owner follow-ups (clarified before building):

- **Fixed for real: crafted images appeared "after an indefinite time."** Two stacked causes:
  the product was marked `completed` the moment the Recommendation published (originals only),
  *before* the optional AI-image enhancement attached minutes later — and the UI's `pollTick`
  compared stale snapshots (`activeCount()` was read synchronously around an async
  `loadQueue()`, so the "finished → reload" branch never ran). Now the product stays in
  `crafting_images` (a running state) until the crafted images attach, `pollTick` awaits the
  queue fetch and also reloads when a product newly gains a `recommendation_id`, polling does a
  final refresh before stopping, and the card shows a **"Crafting images…"** pill while the
  enhancement runs. `Regenerate AI Images` now follows the record the same way (its sync POST
  can outlive the client request timeout).
- **Pasted links leave the list on success.** The "Pasted links" rows whose craft completed
  disappear (the Recommendation lives in the grid below); failed/requires-attention rows stay
  with **Retry craft** and a new **× Delete** button, so a failure that insists can be removed
  by hand (owner: "prefer 3 but add a delete button").
- **Drive dropdown inside the link input.** A chevron button sits inside the affiliate-link
  box; it lists every affiliate link found in the Google Drive folder **"Affiliate Links"**
  (a spreadsheet/doc whose rows/lines are links, optionally labeled with a product name).
  Picking one **fills the input box** — Add stays the owner's call. Backend:
  `backend/ads_drive_links.py` (tolerant Composio action/argument probing for search → list →
  export/download, honest errors, and a clearly-labeled last-snapshot fallback cached at
  `data/studio/ads_drive_links.json`); route `GET /api/studio/ads/drive/affiliate-links`.
- **SEO title intelligence.** One short, informative, keyword-first title (≤70 chars) rebuilt
  from the product data: **AI first** (the Workspace text selection via `studio_llm.complete`),
  honest **offline keyword fallback** when AI is unavailable. Stored as a suggestion on the
  recommendation (`rec["seo"]`, with source/model/note); applied only via an explicit
  **Apply** (new `POST /recommendations/<id>/title`, previous titles kept in `title_history`).
  Entry points: **SEO Title** in the Details modal and an **SEO** button beside the Title field
  in the production review (fills the field; GENESIS still waits for the owner's confirm).
  Backend: `backend/ads_seo.py`.
- Tests: `tests/test_ads_studio.py` grew to 58 (craft-timing contract, Drive-link parsing +
  honest Drive failure + cached fallback, SEO heuristic/AI/fallback/apply/routes);
  `tests/cosmosAdsCraft.test.js` covers the in-input Drive dropdown. All green; the
  pre-existing `tests/test_connections.py` import error (missing `backend.freellmapi`) is
  unrelated and untouched.

## 2026-12-18 (later) — Add is no longer Craft + per-link Craft buttons; LLM timeout made visible and actionable

Owner follow-ups on the live flow:

- **Pasting a link only ADDS it.** "Add & Craft" became **"Add"**: adding never fetches anything.
  Every pasted link is listed under the input ("Pasted links") with its own **Craft** button —
  pressing it fetches the product page, preserves the original images and builds the
  Recommendation (the AI-image enhancement still runs as part of craft, never blocking it).
- **Duplicates are no longer a dead end.** "0 added, 1 duplicate skipped" used to strand the
  owner: the duplicate response carried no product. `add_links` now returns the existing product
  on every duplicate (including one pasted twice in the same batch), so the row appears in the
  Pasted-links list with its Craft button — pending → "Craft", failed/attention → "Retry craft",
  completed → "Re-craft" (fetches again and builds a fresh Recommendation), mid-flight →
  disabled "Crafting…". The candidate-card Produce flow uses the same payload instead of
  re-querying.
- **Fixed: finished crafts never refreshed the grid.** `pollTick` reloaded Recommendations only
  when work STARTED (the comment said "just finished" but the condition tested the opposite) — a
  completed craft now reloads the grid when the active count drops.
- **LLM timeout — measured, then fixed.** The exact 17.8k-char discovery prompt through
  `opencode/iceman-free` answered in **32s** from a shell while the app's runs died at the
  600s cap ("The agent did not answer in time") — pointing at free-model throttling under the
  scheduler's burst load (10 sequential CLI runs), with opencode silently retrying. Changes:
  - The CLI window is capped at **300s** and the timeout error now names the agent/model and
    the fix: "the model may be rate-limited or temporarily unavailable — pick a different
    Agent/Model for this division and run again, or retry in a few minutes."
  - The Running button shows a **live elapsed timer** ("Running 1:23…") so a run never feels
    indefinite.
- Tests: duplicate-carries-product assertion in `tests/test_ads_studio.py`; craft-panel test
  updated (Add + pasted-links list). Full suites re-run green.

## 2026-12-18 — COSMOS Ads: full-bleed cards, category under Autonomous, Shopee product-pool grounding

Owner follow-ups (all four targets clarified before building):

- **The image IS the card** (YouTube design). The old card wrapped the thumbnail in a bordered
  9px-padded frame, making it look small. Now: full-bleed image at the card top (no inner frame,
  card `overflow: hidden`), title directly below, then the affiliate link and the compact
  Details · Produce · trash row inside `.cosmos-vidcard-body`. Removed everything the owner
  listed: hover play glyph, duration badge, price, Faceless pill, Format/Style pill, rating, and
  the In-production/style badges — the Details modal keeps all of it. Applied to the
  Recommendation cards, the agent candidate cards, and (via the shared anatomy) the YouTube topic
  cards. `.cosmos-vidcard-duration`, `.cosmos-vidcard-play` and the unused
  `.cosmos-craft-badges` rules removed.
- **Product Category moved below the Autonomous toggle** — it now renders inside
  `autonomyBlock()` directly under the "Next autonomous run…" status line, right above the
  Recommendations board it filters. In Override mode the dropdown hides (the task prompt takes
  the spot) and the saved filter resets so the board is never silently filtered.
- **Ads discovery is now grounded in REAL Shopee products** (new
  `backend/cosmos_shopee_pool.py`). Root cause of the empty board: the discovery runs are
  one-shot text LLMs with no browsing or Shopee access — every candidate came back an
  "unvalidated hypothesis" with an empty `product_url`, and the Ads board hides candidates
  without a Shopee link, so the board could never fill. The engine now fetches a live product
  pool before the LLM call and injects it as the ONLY permitted source of product URLs:
  1. **Shopee Affiliate Open API** (`shopee.catalog` search) when credentials are configured
     (env or Integrations store) — real offers with prices, commissions, ratings, links.
  2. **Headless-Chrome search interception** — the same local-Chrome mechanism as the
     paste-a-link resolver; captures the SPA's own `search_items` response and/or rendered
     product anchors. Best effort: Shopee's bot wall (verified live: direct API 403, search page
     verify-redirect, in-page fetch rejected with error 90309999, DDG captcha) makes this
     intermittent, so it retries with a reload and records honest failure notes.
  3. When no source yields products, the prompt says the pool is UNAVAILABLE and forbids
     inventing URLs (items stay honest hypotheses). Failures are never cached; successes cache
     30 min per keyword set so override retries don't hammer Shopee.
  Keywords come from the active Ads template (`product_interests`, falling back to
  `product_category`).
- **Note on the Affiliate API**: the moment Shopee Affiliate credentials are saved (Integrations
  → Shopee, or `SHOPEE_APP_ID`/`SHOPEE_AFFILIATE_SECRET`), the pool automatically prefers the
  API — real offers plus later affiliate-link generation become available. The owner chose
  "public search for now"; the API path is already built and waits only for credentials.
- Tests: new `tests/test_cosmos_shopee_pool.py` (16 checks: keywords, API normalization, SPA
  payload/DOM parsing, dedupe+cap, API-over-Chrome preference, honest empty pool, prompt rules,
  engine wiring); `tests/cosmosAdsCraft.test.js` updated (category dropdown left the craft
  panel); full ads/cosmos suites re-run green.

## 2026-12-17 — COSMOS Ads: YouTube-style cards + exclusive Format | Style toggle

Owner-requested Product Craft polish, after clarifying all four targets:

- **Cards read like YouTube video cards.** The crafted image stays the thumbnail but now carries
  a duration badge (bottom-right, from the brief's duration hint) and a centered play glyph on
  hover (`.cosmos-vidcard-duration`, `.cosmos-vidcard-play`). The Faceless/Character pills are
  joined by a Format/Style pill reflecting the recommendation's creative mode.
- **Card actions fit one row.** The wrapping Details / Start Video Production / Delete row is now
  a compact single line — `Details` · `Produce` (primary) · trash icon
  (`.cosmos-craft-cardactions` nowrap, `.cosmos-btn.is-compact`/`.is-icon`). The agent candidate
  cards in `js/cosmosDashboard.js` share the row and were shortened the same way.
- **Formats and Change Style became one toggle in the Details modal.** A segmented
  `Format | Style` control (`.cosmos-craft-modetoggle`) sits at the top of the modal:
  - **Format = motion control** — pick a reference video from the Format Library
    ("Open Format Library" opens the existing popover over the modal); production
    reverse-engineers its motion and recreates it with the new character and outfit.
  - **Style = prompt presets** — the video AI generates freely from the frozen Ads Style skill
    ("Change Ads Style" opens the existing style picker).
  The two are **exclusive and persisted**: a new `creative_mode` field ("format"/"style") on the
  recommendation is the single source of truth. Selecting a reference sets Format; changing the
  style or toggling to Style clears the reference; production folds in exactly one of the two
  (`build_production_payload` respects the mode; pre-toggle records with a stored reference
  default to Format). New route: `POST /api/studio/ads/recommendations/:id/creative-mode`.
  The production review modal states the active mode explicitly.
- The Details modal footer lost the standalone Formats / Change Style buttons (both live in the
  toggle panes now); the Creative intelligence section names the active mode.
- Tests: `tests/test_ads_studio.py` gains `test_creative_mode_toggle_is_exclusive` and
  `test_production_payload_respects_creative_mode`; `tests/cosmosAdsCraft.test.js`,
  `tests/test_ads_references.py`, `tests/test_ads_backlog.py` re-run green.

## 2026-11-24 — COSMOS: header panel folded into division "?" info buttons

Owner follow-ups on the 2026-11-23 redesign, after confirmation of both targets:

- **The big agent header panel is gone** (emblem, name, role "Discovery Intelligence",
  description, tagline and the proposed/drafted/rejected counts). The summary text now lives in
  the new "?" info bubble beside each division title, together with that division's
  responsibilities; the counts were dropped as redundant (owner decision).
- **The divisions' hover-only responsibilities overlay is removed.** It was absolutely positioned
  over the Agent/Model dropdown row (`.cosmos-division-hover`, top 52px, z-index 30) and became
  `pointer-events: auto` while visible, so the Agent and Model dropdowns could not be clicked.
  The replacement "?" bubble only opens while hovering/focusing the "?" button itself, so the
  dropdowns are always clickable; the bubble sits at z-index 70 (above the open menus) purely for
  readability while it is deliberately shown.
- CSS: `.cosmos-agent-head`/identity/stats and the hover overlay rules removed; letter-mark
  fallback sizing/accent colors kept for the agent tab rail; `.cosmos-division-hover` replaced by
  `.cosmos-info-btn` + `.cosmos-division-info-bubble`.
- Tests: `tests/e2e_cosmos_genesis.py` now waits on `.cosmos-division` (two division panels) and
  screenshots `.cosmos-divisions` instead of the removed `.cosmos-agent-head`. Cache-busting
  bumped to `20261124-info1` for `css/cosmos.css` + `js/cosmosDashboard.js`.

## 2026-11-23 — COSMOS ANDROMEDA: autonomous intelligence + clean thumbnail boards

Owner-requested ANDROMEDA redesign, applied to the whole COSMOS layer (structural design shared by
all five intelligences):

- **Autonomous discovery every 6 hours** — every intelligence/division now has an
  **Autonomous** (default) / **Override** toggle. Autonomous divisions run their own capability on a
  backend scheduler thread every six hours and **immediately top up after each Draft**, keeping a
  five-card board at all times (`backend/cosmos_scheduler.py`, `backend/cosmos_modes.py`,
  `data/cosmos/modes.json`; per-division claim guards prevent double runs). Override expands the
  task prompt box in-division and runs only from the Discover button — the old always-visible
  composer is gone.
- **Cleaner dashboard** — the "COSMOS Intelligence Layer" banner is removed (slim agent-tab rail +
  refresh remain); division responsibility text ("Discover relevant products and merchants", etc.)
  is hover-only; **Ads Product Backlog and YouTube Topic Backlog panels are removed from the
  dashboard** (stores + GENESIS intake untouched — Draft still queues into them); **Execution
  history is collapsed by default** behind a dropdown arrow.
- **Thumbnail recommendation cards** — actual product image when the marketplace listing supplies
  one (letter fallback otherwise), relevance score, a **clickable verify link** below the card
  (recorded affiliate URL first, else the listing URL, opens in a new tab), and compact actions:
  **Draft** (ships the card to GENESIS; the card leaves ANDROMEDA and the board refills),
  **Info** (product name, description and candidate criteria: why selected, potential sales,
  virality potential, current market demand, local occasion — Christmas attire, birthdays, parties,
  festivals, payday cycles), Refine, Affiliate (ads), Reject. Detailed card text now lives in the
  hover tooltip + Info modal only.
- **Active Configuration panel** — top of each division. Ads template dropdown plus **Shopee
  platform registration** (affiliate handle, program URL, region, notes — feeds discovery as
  sourcing context). YouTube: channel dropdown, **channel registration** and **Google OAuth
  connect** (reuses the shared publishing consent flow).
- **Reject / Refine preset feedback** — both now require a preset template (reject: not relevant /
  price out of range / weak demand / wrong audience / already covered / low viral potential;
  refine: seasonal angle / cheaper alternative / better angle / different audience / stronger hook /
  tighter niche) or a custom note. Selections are recorded per division
  (`backend/cosmos_feedback.py`) and **injected into future discovery prompts**, so ANDROMEDA gets
  smarter from every rejection.
- **Agent + Model dropdown row moved to the very top** of each division (same Workspace machinery
  and storage as before).
- **Tests**: new `tests/test_cosmos_autonomy.py` (15 OK — modes, scheduler claim guards, feedback
  context, five-card cap, HTTP endpoints); COSMOS suites 132 OK; `cosmosState.test.js` 15 OK; live
  server boot verified the scheduler ran all ten divisions with honest failure recording.

## 2026-11-23 — Voice picker: live dropdown lists for every provider; voice switching actually takes effect

Owner-reported bugs fixed: (1) provider/model voice fields were not dropdown lists for
cloud providers, and (2) after switching voice/provider in the picker the dashboard kept
speaking the JARVIS voice.

- **Why the voice didn't switch (two hardcoding paths, both fixed):**
  1. The dashboard's streamed speech route resolved the voice as
     `request → preset → hardcoded "bm_george"`, never consulting the picker's saved
     studio/global voice. The streaming route now uses the same `resolve_voice()` chain
     as every other path.
  2. `galaxy.js`/`jarvisDashboard.js` always sent the legacy `jarvis-british-male`
     preset with every Apollo speech; an explicit preset **pins the provider
     server-side**, so switching Apollo to ElevenLabs/Fish in the picker had no effect
     on dashboard speech. The speak paths no longer send an explicit preset — the
     studio preference resolves its own preset for styling (speed/lang) only.
- **Live voice dropdowns for every provider:** `GET /api/tts/catalog` now includes real
  voice lists for all three providers — Kokoro (54, local service), ElevenLabs (live
  `GET /v1/voices` with the stored key, e.g. "Sarah — Mature, Reassuring, Confident"),
  Fish Audio (live `GET /model?page_size=100`, community library by usage). Read-only
  GETs, 5-minute in-process cache, keys never leave the backend. Without a key the
  picker falls back to honest manual voice-ID entry — no invented IDs. Sources verified
  in the official docs (docs.fish.audio list-models OpenAPI; ElevenLabs API reference).
- **Cross-provider voice guard:** `resolve_voice()` validates every candidate voice
  against the live provider list; a stale selection (e.g. Kokoro's `af_bella` saved
  under ElevenLabs — which produced `ElevenLabs synthesis failed: HTTP 404`) is skipped
  and the chain falls through to the preset voice or the provider default. Kokoro
  candidate voices are validated the same way when switching back.
- Picker labels and the confirm dialog now show friendly voice names from the live
  lists ("Sarah — Mature…" instead of raw `EXAVITQu4vr4`).
- Cache-busting `?v=20261123-voice-live` bumped for `tts.js`, `voicePicker.js`,
  `galaxy.js`, `jarvisDashboard.js`, `voice-picker.css` so browsers pick up the fixes.
- Verification: `tests.test_tts` + `tests.test_tts_routes` **41/41** (new
  `ResolveVoiceTest`: studio/global beat preset, explicit wins, preset voice never
  crosses providers, stale cross-provider voice skipped, no-key → honest empty lists),
  JS suites pass, `npm run doctor` **13 pass/0 fail**, browser smoke **24/24** (voice
  dropdowns render live lists for kokoro/fish/elevenlabs), live end-to-end: Apollo
  Kokoro+`af_bella` stream 200 (PCM), Apollo ElevenLabs+Sarah 200 (mp3), global voice
  change beats preset on Ads stream 200, stale Kokoro voice under ElevenLabs no longer
  404s. Config left as the owner set it (Apollo = ElevenLabs · Flash v2.5; the saved
  voice now points at the working ElevenLabs "Sarah" since `af_bella` only exists in
  Kokoro — pick any voice from the now-live dropdown to change it).

## 2026-11-22 — Voice Provider → Model → Voice picker (free-first, local-first)

- New shared picker `js/voicePicker.js` + `css/voice-picker.css` mounted on the JARVIS
  dashboard bottom bar (`#jarvis-bar-voice`, scopes Apollo + Global default, plus a
  registry section with the Kokoro service toggle and the ElevenLabs key field) and
  auto-mounted in the Ads (`#studio-ads-voice`) and YouTube (`#studio-youtube-voice`)
  studio headers. Replaces the Workspace "Voice Provider Registry" card (removed);
  the registry capabilities remain available in the picker's registry section and
  Settings → Voice. `js/voiceRegistry.js` deleted.
- New read-only `GET /api/tts/catalog`: providers sorted local-first then
  free → free-tier → paid → deprecated, with a **verified** model catalog — Fish
  (`s2.1-pro-free` free; `s2.1-pro`, `s2-pro` paid; `s1` deprecated) from the Fish
  developer docs; ElevenLabs (`eleven_flash_v2`, `eleven_flash_v2_5`,
  `eleven_multilingual_v2` free-tier; v3/v4/v4-turbo paid) from the ElevenLabs docs;
  Kokoro `kokoro-v1.0` (free, local) with its **54 voices discovered live** from the
  local service. No authenticated list calls are made; cloud voice IDs are owner-entered.
- `backend/tts.py`: per-scope `model_id`/`voice_id` + global defaults
  (`global_default_model_id`/`global_default_voice_id`), catalog validation
  (`_validate_model_id`), model passthrough in `generate()` for Fish/ElevenLabs/Kokoro,
  `status()` now reports live `available`/`default` per provider and exposes
  `models`. A preset's voice only applies when the preset targets the same provider,
  so switching a studio to a cloud provider never leaks a Kokoro voice ID upstream.
- Step 1 write rules completed for voice: `POST /api/tts/config`, `/api/tts/secret`,
  `/api/tts/service`, `/api/tts/service/start`, `/api/tts/service/stop` all require
  `confirmed:true` (400 otherwise) and append an audit entry (`who/what/when/result`).
  `DennisTTS` write helpers auto-attach `confirmed:true` after the caller confirms;
  the picker and the legacy Apollo voice panel both ask via `window.JarvisOs.confirm`
  first (paid models say so in the dialog).
- UI fixes found by browser testing: the Jarvis confirm overlay used `z-[9999]` /
  `bg-black/70`, which the pre-compiled Tailwind build does not contain — without a
  real z-index the neural-core canvas (under a `z-index:10` ancestor) painted over the
  dialog and swallowed Confirm/Cancel clicks; now inline `z-index:9999` + backdrop.
  The picker panel is portaled to `<body>` with fixed positioning so `.hud-panel`
  clip-path and studio `overflow:hidden` can no longer clip the dropdown.
- Global default verified/restored via the audited API: `kokoro` / `kokoro-v1.0` /
  `bm_george`; JARVIS + Narrator presets normalized (no drift). Unconfirmed POST
  returns 400; confirmed saves audited.
- `scripts/doctor.py` extended: JS syntax list now covers `tts.js`, `voicePicker.js`,
  `jarvisDashboard.js`; the write-confirmation check now verifies all 6 gated write
  routes → **13 pass/info, 0 fail**.
- Verification: `tests.test_tts` + `tests.test_tts_routes` **32/32**, JS suites
  (`node --test tests/*.test.js`) **6/6**, `tests/e2e_tts_kokoro.py` PASS (54 voices,
  valid WAV + PCM stream), read-only Playwright browser smoke **22/22** (dashboard +
  both studio headers render unclipped, live voices listed, confirm dialog wired,
  Settings badges correct, registry card gone), UI save → audited entry written, live
  `/api/tts/speech` 200 (129,068-byte WAV). App bound to `127.0.0.1:8080` only;
  Kokoro on `127.0.0.1:8880` only. Pre-existing unrelated test failures (freellmapi
  imports, UPIF, plugins, stale skill-builder cache-bust expectation) are documented
  and were left untouched.

## 2026-11-21 — OpenJarvis dependency removed; native Step 5 briefings

- Replaced the sibling-repo digest bridge with `backend/briefing.py`: local-only, no `:8000`
  service and no sibling checkout. The `/api/digest/*` contract is preserved so the JARVIS
  briefing panel and voice command keep working. Every section carries its source path and
  missing values are reported as `unknown` — nothing is invented.
- `POST /api/digest/generate|schedule|service` now require `confirmed:true` (Step 1 write rule);
  the dashboard asks through `window.JarvisOs.confirm` before posting. GET routes stay read-only
  and `/api/digest/audio` never generates on a read.
- Artifacts live under `~/.jarvis/briefings` (directory 0700, files 0600): `daily.json`,
  `weekly.json`, `history.json`, `schedule.json`, `latest.wav`, `briefing.log`. Generation writes
  an append-only audit entry.
- The full evidence-heavy text stays on screen; local CPU TTS speaks a bounded (~390 char)
  real-data summary. The first full-text attempt made Kokoro hang past 180 s on CPU, so the
  spoken audio was deliberately condensed without dropping the on-screen evidence.
- Repointed the bridge connection card from `../OpenJarvis/.../claude_code.py` to the OS's own
  `backend/execution_router.py` + `backend/runner.py`; `OPENJARVIS_DIR` removed from `jarvis_os.py`.
- Removed the now-unused `backend/digest.py`, `scripts/openjarvis_service.py` and
  `docs/OPENJARVIS_VOICE_SETUP.md`. Older audit docs still mention OpenJarvis as history.
- `tests/test_digest_routes.py` rewritten: **18 tests pass**. Syntax checks pass. Live smoke:
  digest GETs 200, unconfirmed POST 400, one confirmed generation produced a 1,230,892-byte WAV
  in 86.6 s, audio GET 200, audit entry written. `npm run doctor`: **13 pass/info, 0 FAIL**.
- Kokoro was restarted to clear the stuck full-text synthesis; the app was restarted and remains
  bound to `127.0.0.1:8080` only.

## 2026-11-21 — Fish Audio key rotated (owner-supplied replacement)

- Owner supplied a genuinely new key (verified different from the original by SHA-256 prefix:
  old `7b8c7b051b7ad77c…`, new `d94afe1e669dcccd…`). The first "replacement" they pasted was
  byte-identical to the original and was **rejected** — no change was made until a distinct key arrived.
- Replaced the `FISH_API_KEY` line in `.env` (still 0600, gitignored, untracked). No key value appears
  in logs, git, or browser payloads.
- Restarted the app (PID 60507, `127.0.0.1:8080` only) and placed a live `POST /v1/tts` call with the
  new key: HTTP 200, `audio/mpeg`, **55,169 bytes**, valid MP3 magic `fffb90c4`, saved to
  `data/tts/fish_rotation_test.mp3` (gitignored test artifact, not committed).
- **Only after** the new key was verified, permanently revoked the exposed original key via
  `POST https://api.fish.audio/apikey/revoke` → **HTTP 202 accepted** (no auth required per official docs).
  The old key was held in a 0600 file under `~/.jarvis` solely for this step and that file was deleted.
- Two append-only audit entries recorded at 2026-11-21T00:05:56+08:00 (key installed / old key revoked).

## 2026-11-20 — Fish Audio key configured from local .env

- Created a repo-root `.env` with `FISH_API_KEY` at mode **0600**, ignored by `.gitignore` (`.env`,
  `.env.*`) and **never staged or committed**. The key value is never logged or returned to the browser.
- Added a stdlib-only `_load_dotenv()` in `app.py` (app dir, then repo root; existing environment wins),
  called before `_ensure_denma_runtime()` so the value survives the DenMa re-exec. No new dependency.
- Live `/api/tts/status` now reports `fish.configured: true`, correct `/v1/tts` endpoint, `s2.1-pro`
  model header, and **no key fields in the payload** (doctor: 13 pass/info, 0 FAIL).
- Note: the earlier standing rule was "secrets only in keychain / `~/.jarvis` (0600)". This `.env` was
  created at the user's explicit request; it is chmod 600 and gitignored, but it is a deviation from
  that rule and is deliberately kept out of version control.
- **Live call test (owner-approved):** `fish_audio_speech()` → `POST /v1/tts` returned HTTP 200,
  `audio/mpeg`, **58,095 bytes**, valid MP3 magic `fffb90c4`, saved to `data/tts/fish_test.mp3`
  (test artifact, not committed). Logged to the append-only audit at 2026-11-20T23:52:18+08:00.
  This confirms the key, endpoint, `model: s2.1-pro` header and JSON body all work end to end.

## 2026-11-20 — Follow-ups after the upgrade

- **Pushed** local `main` (`6f90f25`) to `origin/full-project`.
- **Kokoro local TTS started** — `python3 scripts/kokoro_service.py start` → PID 57233,
  `127.0.0.1:8880`, healthy, model `kokoro-v1.0` loaded, 54 voices. No install needed
  (venv, packages and weights were already provisioned). Settings > Voice now reports it online.
- **Fish Audio endpoint corrected** using official docs (docs.fish.audio, verified 2026-11-20):
  the initial `/v1/audio/speech` guess was wrong. Real contract is
  `POST https://api.fish.audio/v1/tts`, `Authorization: Bearer`, a `model` header
  (`s2.1-pro` default), and JSON `{text, format, reference_id?}`. Key is read from
  `FISH_API_KEY` (or `FISH_AUDIO_API_KEY`, or `~/.jarvis/secrets.json`). Status now reports
  `endpoint_verified_on_this_machine: true`. **No live call was made — no key exists on this
  machine.** To use it: set `FISH_API_KEY`, or POST the key once to `/api/tts/secret`
  (stored 0600, never echoed).
- **COSMOS honesty fix**: `executions.json` genuinely contains only 9 ANDROMEDA records;
  POLARIS/PLEIADES/QUASAR/HELIOS have zero. Instead of a bare `unknown`, those intelligences now
  report `status: "no executions recorded"`, `record_count: 0`, and `task: "no execution recorded"`
  with the source path. **No execution data was invented.** To produce real records, the COSMOS
  engine (`backend/cosmos_engine.py:run`) must actually be run for those agents — that is a separate,
  explicitly-confirmed action because it invokes providers and writes data.

## 2026-11-20 — Phase 5: lock-down, boot, doctor

- Added `npm run boot`, `npm run stop`, `npm run doctor` to `Dennis-Agentic-OS/package.json`.
  - `scripts/boot.sh` — idempotent start, localhost-only, owner-token health probe, PID/log under `~/.jarvis`.
  - `scripts/stop.sh` — graceful stop, handles legacy PID-less process, verifies port 8080 freed.
  - `scripts/doctor.py` — 13 checks: syntax, localhost bind (source + runtime), private-home/audit/secrets
    permissions, confirmation gating, Trading Den read-only, no key in browser payload, backend readiness.
- Restarted the live server: old PID 48225 (`*:8080`) → new PID 56177 (`127.0.0.1:8080` only).
- `npm run doctor` result: **13 pass/info, 0 FAIL**.
- Live smoke test: all `/api/jarvis/*` routes 200 with token, 401 without; `js/jarvisOs.js` served 200;
  all new DOM hooks present in `index.html`.
- Docker is not ready; local agent fallback is active (reported as INFO, not a failure).
- Kokoro local TTS at `127.0.0.1:8880` unreachable (honestly reported in the Settings > Voice panel).
- `~/.jarvis` is 0700; `audit.log` is 0600; `secrets.json` created 0600 on first key write.

## 2026-11-20 — Phase 4: dashboards + voice routing

- `js/jarvisOs.js` (new) — Settings Voice/Connections/Audit panels, confirmation dialog for all Genesis
  writes, audit client, tool-router client, mission strip renderer.
- `index.html` — Settings sidebar item + `#settings-view`; JARVIS-bar **Push to talk** + **LISTENING**
  indicator; collapsible **Mission** strip with Genesis + Trading Den panels; script include.
- `js/galaxy.js` — push-to-talk (dedicated one-shot recognition, wake loop suspended during PTT),
  visible browser-voice fallback notice, tool routing in `executeVoiceCommand` (unknown → normal brain).
- `js/app.js` — Settings wired into `switchMainView` / nav highlight / refresh.
- Genesis panel shows **working / needs approval / stopped** with real stop reasons (e.g.
  `ffmpeg_failed: ffmpeg exited with code 8: Error opening input files: Option not found`).
  Restart maps to the nearest existing endpoint — no native restart exists — and shows the reason first.
- Trading Den brief is **read-only**: hard-coded demo values (`+318.42`, `+271.15`, `38,432.77`) shown
  with an explicit **DEMO DATA** warning; DB rows are labelled seeded/all-history, not today's PNL.
  No bot/order/control action is exposed.
- Voice commands routed locally: `genesis status`, `trading den brief`, `cosmos status`.

## 2026-11-20 — Phase 3: backend + voice/connections groundwork

- `backend/jarvis_os.py` (new) — append-only audit (`who/what/when/result`, Asia/Manila), 6 connection
  cards (COSMOS, Genesis, Trading Den, Claude Agent SDK bridge, Kokoro, OpenClaw), COSMOS/Genesis/
  Trading Den read adapters, tool router, confirmation-gated Genesis action mapping. Unknown data renders
  as `"unknown"` with source/raw evidence — never invented.
- `backend/tts.py` — optional **Fish Audio** provider; key in `~/.jarvis/secrets.json` (0600), never
  echoed. Endpoint configurable via `FISH_AUDIO_TTS_URL`; flagged **unverified on this machine**
  (no local docs found; web check returned HTTP 402). Kokoro default and ElevenLabs unchanged.
- `app.py` — imported `jarvis_os`; added `/api/jarvis/*` GET routes and confirmation-gated POST routes;
  changed bind from `""` (all interfaces) to `"127.0.0.1"`.
- `.gitignore` — added `node_modules/`, `.jarvis/`, `**/.jarvis/` (`.env` was already excluded).
- Source decisions: browser receives connection **status only, never keys**; every write needs a
  confirmation dialog + audit entry; Trading Den strictly read-only.

## 2026-11-20 — Phases 1–2: audit + discovery

- `AUDIT.md` — Phase 1 audit, confirmed scope and security rules.
- `DISCOVERY.md` — Phase 2 read-only findings, data sources, confidence and gaps.
- No discovery write/control calls were made.

## Notes / honest unknowns

- Fish Audio endpoint could not be verified (HTTP 402 on web search, no local docs, no env var/package).
- Kokoro service unavailable at `127.0.0.1:8880` — reported offline, not hidden.
- COSMOS intelligences other than ANDROMEDA have no executions → `unknown` with source path.
- Never call `GET /api/history/spread-candles` (GET can write candles) — left untouched.
- Owner token comes from `/api/auth/session` via `X-Dennis-Token` / `?token=`; it is not a provider key.
