# Changelog — DENNIS Agentic OS upgrade (`upgrade-cosmos`)

All dates Asia/Manila. Scope: **`Dennis-Agentic-OS/` only** (the sibling OpenJarvis checkout itself
was never modified; the OS's dependency on it was removed on 2026-11-21).
Nothing was installed. Existing bridge, voice setup and dashboards were patched, not rebuilt.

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
