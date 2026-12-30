/*
 * Node test for js/cosmosState.js.
 * Run with:  node tests/cosmosState.test.js
 *
 * Proves per-agent / per-division isolation, configuration merging, deep
 * links, recommendation action gating and formatting helpers.
 */
const assert = require("assert");
const Cosmos = require("../js/cosmosState.js");

let passed = 0;
function ok(name, fn) {
  try {
    fn();
    passed++;
    console.log("  ok - " + name);
  } catch (err) {
    console.error("  FAIL - " + name);
    console.error("    " + err.message);
    process.exitCode = 1;
  }
}

ok("normalizes unknown agents and divisions", () => {
  assert.strictEqual(Cosmos.normalizeAgent("POLARIS"), "polaris");
  assert.strictEqual(Cosmos.normalizeAgent("nope"), "andromeda");
  assert.strictEqual(Cosmos.normalizeAgent("", "helios"), "helios");
  assert.strictEqual(Cosmos.normalizeDivision("YouTube"), "youtube");
  assert.strictEqual(Cosmos.normalizeDivision("email"), "ads");
});

ok("starts with five canonical agents and two divisions each", () => {
  const state = Cosmos.emptyState();
  assert.deepStrictEqual(Cosmos.AGENT_ORDER, ["andromeda", "polaris", "pleiades", "quasar", "helios"]);
  assert.strictEqual(state.activeAgent, "andromeda");
  assert.strictEqual(state.byAgent.andromeda.ads.task, "");
  assert.strictEqual(state.byAgent.andromeda.youtube.task, "");
  assert.strictEqual(Cosmos.divisionTitle("ads"), "Ads Intelligence");
  assert.strictEqual(Cosmos.divisionTitle("youtube"), "YouTube Intelligence");
});

ok("composer state is isolated per agent and per division", () => {
  const state = Cosmos.emptyState();
  Cosmos.setTask(state, "andromeda", "ads", "Find dresses");
  Cosmos.setTask(state, "andromeda", "youtube", "Find tax topics");
  Cosmos.setTask(state, "polaris", "ads", "Evaluate dresses");
  assert.strictEqual(Cosmos.divisionState(state, "andromeda", "ads").task, "Find dresses");
  assert.strictEqual(Cosmos.divisionState(state, "andromeda", "youtube").task, "Find tax topics");
  assert.strictEqual(Cosmos.divisionState(state, "polaris", "ads").task, "Evaluate dresses");
  assert.strictEqual(Cosmos.divisionState(state, "polaris", "youtube").task, "");
  Cosmos.setNotes(state, "andromeda", "ads", "owner notes");
  assert.strictEqual(Cosmos.divisionState(state, "andromeda", "ads").notes, "owner notes");
  assert.strictEqual(Cosmos.divisionState(state, "andromeda", "youtube").notes, "");
});

ok("result data replaces only the addressed division", () => {
  const state = Cosmos.emptyState();
  Cosmos.setDivisionData(state, "andromeda", "ads", {
    recommendations: [{ id: "rec_1", division: "ads" }],
    executions: [{ id: "exe_1", division: "ads" }]
  });
  Cosmos.setDivisionData(state, "andromeda", "youtube", {
    recommendations: [{ id: "rec_2", division: "youtube" }],
    executions: []
  });
  assert.strictEqual(Cosmos.divisionState(state, "andromeda", "ads").recommendations.length, 1);
  assert.strictEqual(Cosmos.divisionState(state, "andromeda", "youtube").recommendations.length, 1);
  assert.strictEqual(Cosmos.divisionState(state, "andromeda", "ads").recommendations[0].id, "rec_1");
  assert.strictEqual(Cosmos.divisionState(state, "andromeda", "youtube").executions.length, 0);
  assert.strictEqual(Cosmos.divisionState(state, "andromeda", "ads").loaded, true);
});

ok("merges overview without losing agent-local composer state", () => {
  const state = Cosmos.emptyState();
  Cosmos.setTask(state, "pleiades", "ads", "Concept for a dress");
  Cosmos.mergeOverview(state, {
    agents: [{ id: "andromeda", name: "ANDROMEDA" }, { id: "polaris", name: "POLARIS" }],
    config: {
      ads_templates: [{ id: "womens-apparel", name: "Women's Apparel" }],
      youtube_templates: [{ id: "video-vox-editorial-explainer", name: "Vox — Editorial Mixed-Media & Data Explainer" }],
      active_ads_template_id: "womens-apparel",
      active_youtube_template_id: "video-vox-editorial-explainer",
      active_youtube_channel_id: "ytch_1"
    },
    channels: [{ id: "ytch_1", name: "Test Channel" }],
    llm: { configured: true, provider: "opencode", model: "glm" },
    counts: { ads_backlog: { total: 2 } }
  });
  assert.strictEqual(state.initialized, true);
  assert.strictEqual(state.config.adsTemplates.length, 1);
  assert.strictEqual(state.config.activeYoutubeChannelId, "ytch_1");
  assert.strictEqual(state.llm.configured, true);
  assert.strictEqual(Cosmos.divisionState(state, "pleiades", "ads").task, "Concept for a dress");
  assert.strictEqual(state.byAgent.pleiades.detail, null);
  assert.strictEqual(Cosmos.agentName(state, "polaris"), "POLARIS");
});

ok("projects live YouTube channel identity for every agent", () => {
  const state = Cosmos.emptyState();
  assert.strictEqual(Cosmos.youtubeChannelStatusLabel(state), "Checking");
  Cosmos.mergeOverview(state, {
    agents: [{ id: "andromeda", name: "ANDROMEDA" }],
    youtube_channel: {
      status: "connected",
      id: "UCLive",
      name: "Dennis Channel",
      handle: "@dennis",
      avatar_url: "https://yt3.example/live.jpg",
      error: null
    }
  });
  const agent = { id: "polaris", divisions: { youtube: { title: "YouTube Intelligence" } } };
  // The division title mirrors the selected editorial profile, not the live
  // identity. With no saved profile the header asks for a selection.
  assert.strictEqual(Cosmos.divisionDisplayTitle(state, "youtube", agent), "Select a profile");
  assert.strictEqual(Cosmos.divisionDisplayTitle(state, "ads", agent), "Ads Intelligence");
  Cosmos.mergeYoutubeChannel(state, { status: "not_connected", error: "session not linked" });
  assert.strictEqual(Cosmos.divisionDisplayTitle(state, "youtube", agent), "Select a profile");
  assert.strictEqual(Cosmos.youtubeChannelStatusLabel(state), "Not connected");
  assert.strictEqual(Cosmos.youtubeChannel(state).avatar_url, null);
});

ok("the YouTube division title mirrors the selected editorial profile", () => {
  const state = Cosmos.emptyState();
  Cosmos.mergeOverview(state, {
    agents: [{ id: "andromeda", name: "ANDROMEDA" }],
    config: { active_youtube_channel_id: "ytch_2" },
    channels: [
      { id: "ytch_1", name: "First Channel", content_niche: "Tech" },
      { id: "ytch_2", name: "MANOSA, DENNIS M.", content_niche: "Finance" }
    ],
    youtube_channel: {
      status: "connected",
      id: "UCnnEJ6CejkxDS0hxZHGFcvQ",
      name: "Live OAuth Name",
      handle: "@manosadennism.8883"
    }
  });
  const agent = { id: "andromeda", divisions: { youtube: { title: "YouTube Intelligence" } } };
  // The active profile (ytch_2) wins — not channels[0] and not the live name.
  assert.strictEqual(Cosmos.activeEditorialProfile(state).id, "ytch_2");
  assert.strictEqual(Cosmos.divisionDisplayTitle(state, "youtube", agent), "MANOSA, DENNIS M.");

  // Without an active id the first saved profile is shown.
  state.config.activeYoutubeChannelId = null;
  assert.strictEqual(Cosmos.divisionDisplayTitle(state, "youtube", agent), "First Channel");

  // With no profiles at all the header asks for a selection.
  state.config.channels = [];
  assert.strictEqual(Cosmos.divisionDisplayTitle(state, "youtube", agent), "Select a profile");
});

ok("configuration helpers pick the right template list", () => {
  const state = Cosmos.emptyState();
  Cosmos.mergeOverview(state, {
    agents: [],
    config: {
      ads_templates: [{ id: "home-living", name: "Home & Living" }],
      youtube_templates: [{ id: "video-fern-3d-noir-documentary", name: "Fern — 3D Noir Investigative Documentary" }],
      active_ads_template_id: "home-living",
      active_youtube_template_id: "video-fern-3d-noir-documentary"
    }
  });
  assert.strictEqual(Cosmos.activeTemplateId(state, "ads"), "home-living");
  assert.strictEqual(Cosmos.activeTemplateId(state, "youtube"), "video-fern-3d-noir-documentary");
  assert.strictEqual(Cosmos.templatesFor(state, "youtube")[0].id, "video-fern-3d-noir-documentary");
  assert.strictEqual(Cosmos.templateById(state, "ads", "home-living").name, "Home & Living");
  assert.strictEqual(Cosmos.templateById(state, "ads", "missing"), null);
  Cosmos.applyConfig(state, { active_ads_template_id: "home-living" });
  assert.strictEqual(Cosmos.templateById(state, "ads", "home-living").id, "home-living");
});

ok("recommended topics keep a per-topic video style that syncs globally", () => {
  const state = Cosmos.emptyState();
  Cosmos.mergeOverview(state, {
    agents: [{ id: "andromeda", name: "ANDROMEDA" }],
    config: {
      ads_templates: [{ id: "home-living", name: "Home & Living" }],
      youtube_templates: [
        { id: "video-vox-editorial-explainer", name: "Vox", video_style: "Vox — Editorial Explainer" },
        { id: "video-zack-d-3d-explainer", name: "Zack", video_style: "Zack D. — 3D Explainer" }
      ],
      active_ads_template_id: "home-living",
      active_youtube_template_id: "video-zack-d-3d-explainer"
    }
  });
  const legacy = { id: "rec_legacy", division: "youtube", status: "proposed", payload: {} };
  const chosen = {
    id: "rec_chosen", division: "youtube", status: "proposed",
    style_skill_id: "video-vox-editorial-explainer", payload: {}
  };
  const drafted = {
    id: "rec_drafted", division: "youtube", status: "drafted",
    style_skill_id: "video-vox-editorial-explainer", payload: {}
  };
  Cosmos.setDivisionData(state, "andromeda", "youtube", {
    recommendations: [legacy, chosen, drafted],
    executions: []
  });

  // Legacy cards without a stored style fall back to the active global style.
  assert.strictEqual(Cosmos.recommendationStyleId(state, legacy), "video-zack-d-3d-explainer");
  assert.strictEqual(Cosmos.recommendationStyleId(state, chosen), "video-vox-editorial-explainer");
  assert.strictEqual(Cosmos.recommendationStyleId(state, { id: "rec_bare" }), "video-zack-d-3d-explainer");
  assert.strictEqual(Cosmos.recommendationStyleLabel(state, "video-vox-editorial-explainer"), "Vox — Editorial Explainer");

  // Owner overrides one topic independently from the global config.
  const updated = Cosmos.applyRecommendationStyle(state, "rec_legacy", "video-vox-editorial-explainer");
  assert.strictEqual(updated.style_skill_id, "video-vox-editorial-explainer");
  assert.strictEqual(updated.payload.video_style, "Vox — Editorial Explainer");

  // Switching the global style synchronizes active proposed YouTube topics only.
  const synced = Cosmos.syncYoutubeRecommendationStyles(state, "video-zack-d-3d-explainer");
  assert.strictEqual(synced, 2);
  assert.strictEqual(legacy.style_skill_id, "video-zack-d-3d-explainer");
  assert.strictEqual(legacy.payload.video_style, "Zack D. — 3D Explainer");
  assert.strictEqual(chosen.style_skill_id, "video-zack-d-3d-explainer");
  assert.strictEqual(drafted.style_skill_id, "video-vox-editorial-explainer");
  assert.strictEqual(Cosmos.syncYoutubeRecommendationStyles(state, "missing-style"), 0);
});

ok("recommended topics carry their own duration with global fallback", () => {
  const state = Cosmos.emptyState();
  Cosmos.mergeOverview(state, {
    channels: [{
      id: "ytch_1", name: "Test Channel",
      publishing: { preferred_format: "longform", default_duration_min: 9, shorts_duration_sec: 45 }
    }],
    config: { active_youtube_channel_id: "ytch_1" }
  });
  const cardMin = { id: "rec_min", division: "youtube", status: "proposed", target_duration_min: 20 };
  const cardSec = { id: "rec_sec", division: "youtube", status: "proposed", target_duration_sec: 45 };
  const legacy = { id: "rec_legacy", division: "youtube", status: "proposed" };
  Cosmos.setDivisionData(state, "andromeda", "youtube", {
    recommendations: [cardMin, cardSec, legacy], executions: []
  });

  // A stored per-topic duration wins; legacy cards fall back to the global
  // Duration config (a longform preset in minutes, a shorts preset in secs).
  assert.deepStrictEqual(Cosmos.recommendationDuration(state, cardMin), { min: 20, sec: null });
  assert.deepStrictEqual(Cosmos.recommendationDuration(state, cardSec), { min: null, sec: 45 });
  assert.deepStrictEqual(Cosmos.recommendationDuration(state, legacy), { min: 9, sec: null });
  assert.strictEqual(Cosmos.recommendationDurationPreset(Cosmos.recommendationDuration(state, cardSec)), "45s");
  assert.strictEqual(Cosmos.recommendationDurationPreset(Cosmos.recommendationDuration(state, legacy)), "9m");

  // Owner overrides one topic's duration independently.
  const updated = Cosmos.applyRecommendationDuration(state, "rec_legacy", null, 30);
  assert.strictEqual(updated.target_duration_sec, 30);
  assert.strictEqual(updated.target_duration_min, null);

  // Switching the global Duration synchronizes active proposed topics only.
  const state2 = Cosmos.emptyState();
  const proposed = { id: "rec_p", division: "youtube", status: "proposed", target_duration_min: 9 };
  const drafted = { id: "rec_d", division: "youtube", status: "drafted", target_duration_min: 9 };
  const ads = { id: "rec_a", division: "ads", status: "proposed", target_duration_min: 9 };
  Cosmos.setDivisionData(state2, "andromeda", "youtube", {
    recommendations: [proposed, drafted], executions: []
  });
  Cosmos.setDivisionData(state2, "andromeda", "ads", {
    recommendations: [ads], executions: []
  });
  assert.strictEqual(Cosmos.syncYoutubeRecommendationDurations(state2, null, 30), 1);
  assert.strictEqual(proposed.target_duration_sec, 30);
  assert.strictEqual(proposed.target_duration_min, null);
  assert.strictEqual(drafted.target_duration_min, 9); // drafted keeps its shipped duration
  assert.strictEqual(ads.target_duration_min, 9);     // ads cards are untouched
  assert.strictEqual(Cosmos.syncYoutubeRecommendationDurations(state2, null, null), 0);
});

ok("recommendation actions respect the lifecycle", () => {
  assert.deepStrictEqual(Cosmos.recommendationActions("proposed"), {
    draft: true, reject: true, refine: true, validateAffiliate: true
  });
  assert.strictEqual(Cosmos.recommendationActions("drafted").draft, false);
  assert.strictEqual(Cosmos.recommendationActions("drafted").reject, false);
  assert.strictEqual(Cosmos.recommendationActions("drafted").refine, false);
  assert.strictEqual(Cosmos.recommendationActions("rejected").draft, false);
  assert.strictEqual(Cosmos.recommendationActions("rejected").validateAffiliate, false);
  assert.strictEqual(Cosmos.recommendationActions("refined").reject, true);
});

ok("filters and counts recommendations by division", () => {
  const rows = [
    { division: "ads" }, { division: "youtube" }, { division: "ads" }, null
  ];
  assert.strictEqual(Cosmos.filterDivision(rows, "ads").length, 2);
  assert.strictEqual(Cosmos.filterDivision(rows, "youtube").length, 1);
  assert.deepStrictEqual(Cosmos.countsByDivision(rows), { ads: 2, youtube: 1 });
});

ok("mergeAgentDetail stores activity for that agent only", () => {
  const state = Cosmos.emptyState();
  Cosmos.mergeAgentDetail(state, {
    id: "quasar",
    name: "QUASAR",
    activity: { executions: [{ id: "exe_1", division: "ads" }] },
    recommendation_counts: { proposed: 2 }
  });
  assert.strictEqual(Cosmos.agentById(state, "quasar").name, "QUASAR");
  assert.strictEqual(state.byAgent.quasar.activity.length, 1);
  assert.strictEqual(state.byAgent.quasar.recommendationCounts.proposed, 2);
  assert.strictEqual(state.byAgent.andromeda.activity.length, 0);
});

ok("busy flags are per agent and per division", () => {
  const state = Cosmos.emptyState();
  Cosmos.setBusy(state, "helios", "ads", true);
  assert.deepStrictEqual(Cosmos.pendingByDivision(state, "helios"), { ads: true, youtube: false });
  assert.deepStrictEqual(Cosmos.pendingByDivision(state, "andromeda"), { ads: false, youtube: false });
});

ok("deep links round-trip and reject non-cosmos hashes", () => {
  assert.deepStrictEqual(Cosmos.parseHash("#cosmos/pleiades"), { view: "cosmos", agent: "pleiades" });
  assert.deepStrictEqual(Cosmos.parseHash("#cosmos"), { view: "cosmos", agent: null });
  assert.deepStrictEqual(Cosmos.parseHash("#studio/ads/fashion"), { view: null, agent: null });
  assert.strictEqual(Cosmos.hashForAgent("quasar"), "#cosmos/quasar");
});

ok("GENESIS is a first-class view route, not a sixth agent", () => {
  assert.strictEqual(Cosmos.GENESIS_ID, "genesis");
  assert.strictEqual(Cosmos.AGENT_ORDER.length, 5);
  assert.deepStrictEqual(Cosmos.parseHash("#cosmos/genesis"), { view: "cosmos", agent: "genesis" });
  assert.strictEqual(Cosmos.hashForAgent("genesis"), "#cosmos/genesis");
  assert.strictEqual(Cosmos.hashForAgent("GENESIS"), "#cosmos/genesis");
});

ok("the GENESIS view survives overview refreshes", () => {
  const state = Cosmos.emptyState();
  Cosmos.setActiveAgent(state, "genesis");
  assert.strictEqual(state.activeAgent, "genesis");
  Cosmos.mergeOverview(state, { agents: [], counts: {} });
  assert.strictEqual(state.activeAgent, "genesis", "mergeOverview must not reset GENESIS to andromeda");
  assert.ok(!state.byAgent.genesis, "GENESIS never gets an agent dashboard state");
  // Unknown values keep the current selection (pre-existing normalizeAgent
  // semantics); mergeOverview itself resets a truly unknown stored agent.
  Cosmos.setActiveAgent(state, "bogus");
  assert.strictEqual(state.activeAgent, "genesis");
  state.activeAgent = "bogus";
  Cosmos.mergeOverview(state, { agents: [], counts: {} });
  assert.strictEqual(state.activeAgent, "andromeda");
});

ok("an intelligence tab remains selected after a later overview merge", () => {
  const state = Cosmos.emptyState();
  Cosmos.setActiveAgent(state, "andromeda");
  state.initialized = true;
  Cosmos.mergeOverview(state, {
    agents: [{ id: "andromeda", name: "ANDROMEDA" }]
  });
  assert.strictEqual(state.activeAgent, "andromeda");
});

ok("formatting and status helpers stay deterministic", () => {
  assert.strictEqual(Cosmos.formatDuration(850), "850 ms");
  assert.strictEqual(Cosmos.formatDuration(4200), "4.2 s");
  assert.strictEqual(Cosmos.formatDuration(null), "—");
  assert.strictEqual(Cosmos.formatWhen(null), "—");
  assert.strictEqual(Cosmos.statusTone("succeeded"), "ok");
  assert.strictEqual(Cosmos.statusTone("failed"), "danger");
  assert.strictEqual(Cosmos.statusTone("proposed"), "info");
  assert.strictEqual(Cosmos.evidenceLabel("third_party_claim"), "Third-party claim");
  assert.strictEqual(Cosmos.evidenceLabel("hypothesis"), "AI hypothesis");
});

ok("GENESIS production statuses get honest tones", () => {
  assert.strictEqual(Cosmos.statusToneExtended("complete"), "ok");
  assert.strictEqual(Cosmos.statusToneExtended("succeeded"), "ok");
  assert.strictEqual(Cosmos.statusToneExtended("awaiting_approval"), "warn");
  assert.strictEqual(Cosmos.statusToneExtended("failed"), "danger");
  assert.strictEqual(Cosmos.statusToneExtended("assembling"), "info");
  assert.strictEqual(Cosmos.statusToneExtended("queued"), "muted");
  assert.strictEqual(Cosmos.statusToneExtended("published"), "ok");
});

console.log("\n" + passed + " COSMOS state tests passed.");
