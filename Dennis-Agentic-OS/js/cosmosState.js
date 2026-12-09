/* =====================================================================
   COSMOS · pure state helpers for the five agent dashboards.

   Every intelligence agent owns its own independent state: two permanent
   divisions (Ads Intelligence on the left, YouTube Intelligence on the
   right), a composer per division, its own loading flags and its own loaded
   history. This module is dependency-free and node-testable; the DOM lives
   in js/cosmosDashboard.js.
   ===================================================================== */
(function (root, factory) {
  var api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.CosmosState = api;
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  var AGENT_ORDER = ["andromeda", "polaris", "pleiades", "quasar", "helios"];
  var DIVISIONS = ["ads", "youtube"];

  // GENESIS is a system-level production dashboard, not a sixth agent. It
  // lives alongside the agent tabs in the COSMOS rail and owns production,
  // rendering, quality review and publishing.
  var GENESIS_ID = "genesis";

  // ADS_CRAFT is the Ads division's product-to-creative workspace (affiliate
  // link intake, craft queue, Recommendations, Ads Styles, Characters). It
  // sits in the COSMOS rail next to GENESIS and renders through its own
  // module, exactly like GENESIS does.
  var CRAFT_ID = "ads-craft";

  var DIVISION_TITLES = {
    ads: "Ads Intelligence",
    youtube: "YouTube Intelligence"
  };

  function isGenesis(value) {
    return String(value || "").trim().toLowerCase() === GENESIS_ID;
  }

  function isCraft(value) {
    return String(value || "").trim().toLowerCase() === CRAFT_ID;
  }

  function normalizeAgent(value, fallback) {
    var text = String(value || "").trim().toLowerCase();
    if (isGenesis(text)) return GENESIS_ID;
    if (isCraft(text)) return CRAFT_ID;
    if (AGENT_ORDER.indexOf(text) !== -1) return text;
    return fallback == null ? AGENT_ORDER[0] : fallback;
  }

  function normalizeDivision(value, fallback) {
    var text = String(value || "").trim().toLowerCase();
    if (DIVISIONS.indexOf(text) !== -1) return text;
    return fallback == null ? "ads" : fallback;
  }

  function divisionTitle(division) {
    return DIVISION_TITLES[normalizeDivision(division)] || DIVISION_TITLES.ads;
  }

  function emptyDivision() {
    return {
      task: "",
      notes: "",
      templateId: "",
      busy: false,
      error: null,
      loaded: false,
      recommendations: [],
      executions: []
    };
  }

  function emptyAgent(id) {
    return {
      id: normalizeAgent(id),
      detail: null,
      ads: emptyDivision(),
      youtube: emptyDivision(),
      activity: [],
      recommendationCounts: {}
    };
  }

  function emptyYoutubeChannel() {
    return {
      status: "unknown",
      id: null,
      name: null,
      handle: null,
      avatar_url: null,
      connection_id: null,
      checked_at: null,
      source: null,
      error: null
    };
  }

  function emptyState() {
    var state = {
      agents: [],
      config: {
        adsTemplates: [],
        youtubeTemplates: [],
        channels: [],
        activeAdsTemplateId: null,
        activeYoutubeTemplateId: null,
        activeChannelId: null,
        adsPlatforms: {},
        autonomy: {}
      },
      youtubeChannel: emptyYoutubeChannel(),
      llm: { configured: false, agent_id: null, model: null },
      llmAgents: [],
      llmSelections: {},
      counts: {},
      activeAgent: AGENT_ORDER[0],
      byAgent: {},
      initialized: false,
      loading: false,
      error: null,
      notice: null
    };
    AGENT_ORDER.forEach(function (id) { state.byAgent[id] = emptyAgent(id); });
    return state;
  }

  function agentState(state, agentId) {
    var id = normalizeAgent(agentId, state.activeAgent || AGENT_ORDER[0]);
    if (!state.byAgent[id]) state.byAgent[id] = emptyAgent(id);
    return state.byAgent[id];
  }

  function divisionState(state, agentId, division) {
    return agentState(state, agentId)[normalizeDivision(division)];
  }

  function setActiveAgent(state, agentId) {
    state.activeAgent = normalizeAgent(agentId, state.activeAgent);
    if (state.activeAgent !== GENESIS_ID && state.activeAgent !== CRAFT_ID) {
      agentState(state, state.activeAgent);
    }
    return state.activeAgent;
  }

  function setTask(state, agentId, division, value) {
    divisionState(state, agentId, division).task = String(value == null ? "" : value);
  }

  function setNotes(state, agentId, division, value) {
    divisionState(state, agentId, division).notes = String(value == null ? "" : value);
  }

  function setTemplateChoice(state, agentId, division, templateId) {
    divisionState(state, agentId, division).templateId = String(templateId || "");
  }

  function setBusy(state, agentId, division, busy) {
    divisionState(state, agentId, division).busy = !!busy;
  }

  function setDivisionError(state, agentId, division, message) {
    divisionState(state, agentId, division).error = message || null;
  }

  function setDivisionData(state, agentId, division, data) {
    var target = divisionState(state, agentId, division);
    var payload = data || {};
    target.recommendations = Array.isArray(payload.recommendations) ? payload.recommendations.slice() : [];
    target.executions = Array.isArray(payload.executions) ? payload.executions.slice() : [];
    target.loaded = true;
    return target;
  }

  /* Per-intelligence LLM choices. A division with no stored selection
     inherits the shared Studio Agent/Model choice. */
  function llmSelection(state, intelligence, division) {
    var id = normalizeAgent(intelligence);
    var part = normalizeDivision(division);
    var store = (state && state.llmSelections) || {};
    var entry = store[id] || {};
    var own = entry[part];
    if (own && own.agent_id) {
      return { agent_id: own.agent_id, model: own.model || "", inherited: false };
    }
    var fallback = (state && state.llm) || {};
    return {
      agent_id: fallback.agent_id || "",
      model: fallback.model || "",
      inherited: true
    };
  }

  function setLLMSelection(state, intelligence, division, selection) {
    var id = normalizeAgent(intelligence);
    var part = normalizeDivision(division);
    var store = state.llmSelections || (state.llmSelections = {});
    var entry = store[id] || (store[id] = {});
    var value = selection || {};
    entry[part] = {
      agent_id: value.agent_id || "",
      model: value.model || ""
    };
    return entry[part];
  }

  function mergeOverview(state, overview) {
    var data = overview || {};
    state.agents = Array.isArray(data.agents) ? data.agents.slice() : [];
    if (!state.agents.length) state.agents = AGENT_ORDER.map(function (id) { return { id: id, name: id.toUpperCase() }; });
    var config = data.config || {};
    state.config.adsTemplates = Array.isArray(config.ads_templates) ? config.ads_templates.slice() : [];
    state.config.youtubeTemplates = Array.isArray(config.youtube_templates) ? config.youtube_templates.slice() : [];
    state.config.activeAdsTemplateId = config.active_ads_template_id || state.config.activeAdsTemplateId;
    state.config.activeYoutubeTemplateId = config.active_youtube_template_id || state.config.activeYoutubeTemplateId;
    state.config.activeYoutubeChannelId = config.active_youtube_channel_id || state.config.activeYoutubeChannelId;
    state.config.channels = Array.isArray(data.channels) ? data.channels.slice() : [];
    state.config.adsPlatforms = (config.ads_platforms && typeof config.ads_platforms === "object")
      ? config.ads_platforms : (state.config.adsPlatforms || {});
    state.config.autonomy = (data.autonomy && typeof data.autonomy === "object")
      ? data.autonomy : (state.config.autonomy || {});
    mergeYoutubeChannel(state, data.youtube_channel);
    state.llm = data.llm || state.llm;
    state.llmSelections = (data.llm_selections && typeof data.llm_selections === "object")
      ? data.llm_selections : {};
    state.counts = data.counts || state.counts;
    // GENESIS and the Ads Craft workspace stay selected across refreshes;
    // only unknown agent ids fall back.
    if (state.activeAgent !== GENESIS_ID && state.activeAgent !== CRAFT_ID &&
        AGENT_ORDER.indexOf(state.activeAgent) === -1) state.activeAgent = AGENT_ORDER[0];
    AGENT_ORDER.concat(state.agents.map(function (agent) { return agent.id; })).forEach(function (id) {
      if (id) agentState(state, id);
    });
    state.agents.forEach(function (agent) {
      var local = agentState(state, agent.id);
      local.detail = agent;
    });
    state.initialized = true;
    return state;
  }

  function applyConfig(state, config) {
    var data = config || {};
    if (data.ads_templates) state.config.adsTemplates = data.ads_templates.slice();
    if (data.youtube_templates) state.config.youtubeTemplates = data.youtube_templates.slice();
    if (data.active_ads_template_id) state.config.activeAdsTemplateId = data.active_ads_template_id;
    if (data.active_youtube_template_id) state.config.activeYoutubeTemplateId = data.active_youtube_template_id;
    if (data.active_youtube_channel_id !== undefined) state.config.activeYoutubeChannelId = data.active_youtube_channel_id;
    return state;
  }

  function templatesFor(state, division) {
    return normalizeDivision(division) === "youtube"
      ? state.config.youtubeTemplates
      : state.config.adsTemplates;
  }

  function activeTemplateId(state, division) {
    return normalizeDivision(division) === "youtube"
      ? state.config.activeYoutubeTemplateId
      : state.config.activeAdsTemplateId;
  }

  function templateById(state, division, templateId) {
    var wanted = String(templateId || "");
    var found = null;
    templatesFor(state, division).forEach(function (template) {
      if (template && template.id === wanted) found = template;
    });
    return found;
  }

  function agentById(state, agentId) {
    if (!state) return null;
    return agentState(state, agentId).detail || null;
  }

  function agentName(state, agentId) {
    var agent = agentById(state, agentId);
    return (agent && agent.name) || normalizeAgent(agentId).toUpperCase();
  }

  function recommendationActions(status) {
    var text = String(status || "proposed");
    return {
      draft: text === "proposed",
      reject: text === "proposed" || text === "refined",
      refine: text === "proposed",
      validateAffiliate: text !== "rejected"
    };
  }

  function filterDivision(items, division) {
    var wanted = normalizeDivision(division);
    return (Array.isArray(items) ? items : []).filter(function (item) {
      return !!item && normalizeDivision(item.division, "ads") === wanted;
    });
  }

  /* The live board: only live proposal cards, newest first. Drafted cards are
     gone (they shipped to GENESIS), rejected/refined/archived cards leave the
     board and stay in history. */
  function boardCards(state, agentId, division) {
    var local = divisionState(state, agentId, division);
    return filterDivision(local.recommendations, division)
      .filter(function (item) { return item.status === "proposed" && !item.archived; })
      .sort(function (a, b) { return (b.created_at || 0) - (a.created_at || 0); });
  }

  /* Autonomy mode per intelligence/division. Missing entries default to
     "autonomous" — the scheduler owns the six-hour cadence until the owner
     switches the division to Override. */
  function autonomyMode(state, agentId, division) {
    var id = normalizeAgent(agentId);
    var part = normalizeDivision(division);
    var store = (state && state.config && state.config.autonomy) || {};
    var entry = store[id] || {};
    var value = entry[part];
    return value && (value.mode === "override" || value.mode === "autonomous")
      ? value.mode : "autonomous";
  }

  function autonomyInfo(state, agentId, division) {
    var id = normalizeAgent(agentId);
    var part = normalizeDivision(division);
    var store = (state && state.config && state.config.autonomy) || {};
    var entry = store[id] || {};
    return (entry[part] && typeof entry[part] === "object") ? entry[part] : {};
  }

  function setAutonomy(state, agentId, division, info) {
    var id = normalizeAgent(agentId);
    var part = normalizeDivision(division);
    var store = state.config.autonomy || (state.config.autonomy = {});
    var entry = store[id] || (store[id] = {});
    entry[part] = info && typeof info === "object" ? info : {};
    return entry[part];
  }

  function adsPlatform(state, platformId) {
    var platforms = (state && state.config && state.config.adsPlatforms) || {};
    return platforms[platformId] || null;
  }

  /* The connected YouTube channel is shared identity data, not editorial
     channel configuration. Every agent reads the same projection. */
  function mergeYoutubeChannel(state, payload) {
    var target = state.youtubeChannel || (state.youtubeChannel = emptyYoutubeChannel());
    var source = (payload && typeof payload === "object") ? payload : {};
    var fallback = emptyYoutubeChannel();
    // A saved-channel directory row carries identity only (name, handle,
    // avatar, connection id) and has no live `status`. Merging it must never
    // reset the last known connection state to "unknown", which the UI shows
    // as an endless "Checking". Status/error/checked_at/source are only
    // replaced by a real live projection that actually reports a status.
    var hasLiveStatus = source.status !== undefined && source.status !== null && source.status !== "";
    Object.keys(fallback).forEach(function (key) {
      if (!hasLiveStatus && (key === "status" || key === "error"
        || key === "checked_at" || key === "source")) {
        return;
      }
      target[key] = (source[key] === undefined || source[key] === null)
        ? fallback[key] : source[key];
    });
    target.status = String(target.status || "unknown").toLowerCase();
    return target;
  }

  function youtubeChannel(state) {
    return (state && state.youtubeChannel) || emptyYoutubeChannel();
  }

  function youtubeChannelConnected(state) {
    var channel = youtubeChannel(state);
    return channel.status === "connected" && !!channel.name;
  }

  function youtubeChannelStatusLabel(state) {
    var status = youtubeChannel(state).status;
    if (status === "connected") return "Connected";
    if (status === "not_connected") return "Not connected";
    if (status === "unavailable") return "Unavailable";
    return "Checking";
  }

  function divisionDisplayTitle(state, division, agent) {
    if (normalizeDivision(division) !== "youtube") return divisionTitle(division);
    if (youtubeChannelConnected(state)) return youtubeChannel(state).name;
    var meta = (agent && agent.divisions && agent.divisions.youtube) || {};
    return meta.title || divisionTitle("youtube");
  }

  function countsByDivision(recommendations) {
    var result = { ads: 0, youtube: 0 };
    (Array.isArray(recommendations) ? recommendations : []).forEach(function (item) {
      if (!item) return;
      var division = normalizeDivision(item.division, "ads");
      result[division] += 1;
    });
    return result;
  }

  function mergeAgentDetail(state, detail) {
    if (!detail || !detail.id) return null;
    var local = agentState(state, detail.id);
    local.detail = detail;
    local.activity = Array.isArray(detail.activity && detail.activity.executions)
      ? detail.activity.executions.slice()
      : [];
    local.recommendationCounts = detail.recommendation_counts || {};
    return local;
  }

  function pendingByDivision(state, agentId) {
    var local = agentState(state, agentId);
    return {
      ads: !!local.ads.busy,
      youtube: !!local.youtube.busy
    };
  }

  function parseHash(hash) {
    var text = String(hash || "").replace(/^#/, "");
    var parts = text.split("/").filter(function (part) { return part; });
    if (parts[0] !== "cosmos") return { view: null, agent: null };
    if (parts[1] && isGenesis(parts[1])) return { view: "cosmos", agent: GENESIS_ID };
    if (parts[1] && isCraft(parts[1])) return { view: "cosmos", agent: CRAFT_ID };
    return { view: "cosmos", agent: parts[1] ? normalizeAgent(parts[1]) : null };
  }

  function hashForAgent(agentId) {
    if (isGenesis(agentId)) return "#cosmos/" + GENESIS_ID;
    if (isCraft(agentId)) return "#cosmos/" + CRAFT_ID;
    return "#cosmos/" + normalizeAgent(agentId);
  }

  function formatDuration(ms) {
    if (ms === null || ms === undefined || ms === "") return "—";
    var value = Number(ms);
    if (!isFinite(value) || value < 0) return "—";
    if (value < 1000) return Math.round(value) + " ms";
    if (value < 60000) return (value / 1000).toFixed(value < 10000 ? 1 : 0) + " s";
    return Math.round(value / 60000) + " min";
  }

  function formatWhen(iso) {
    if (!iso) return "—";
    var date = new Date(iso);
    if (isNaN(date.getTime())) return String(iso);
    try {
      return date.toLocaleString(undefined, {
        month: "short", day: "numeric", hour: "2-digit", minute: "2-digit"
      });
    } catch (err) {
      return String(iso);
    }
  }

  function statusTone(status) {
    var key = String(status || "").toLowerCase();
    if (key === "succeeded" || key === "drafted" || key === "approved" || key === "validated" || key === "published") return "ok";
    if (key === "running" || key === "proposed" || key === "requested") return "info";
    if (key === "failed" || key === "rejected") return "danger";
    if (key === "insufficient" || key === "refined" || key === "unvalidated") return "warn";
    return "muted";
  }

  // GENESIS production statuses extend the shared tone map.
  var GENESIS_TONES = {
    complete: "ok",
    in_production: "info",
    rendering: "info",
    quality_review: "info",
    awaiting_approval: "warn",
    scheduled: "info",
    publishing: "info",
    cancelled: "muted",
    preparing: "info",
    waiting_media: "info",
    assembling: "info",
    queued: "muted"
  };

  function statusToneExtended(status) {
    var key = String(status || "").toLowerCase();
    if (GENESIS_TONES[key]) return GENESIS_TONES[key];
    return statusTone(status);
  }

  function evidenceLabel(value) {
    var key = String(value || "hypothesis").toLowerCase();
    var labels = {
      verified: "Verified",
      third_party_claim: "Third-party claim",
      estimate: "Estimate",
      hypothesis: "AI hypothesis",
      sourced: "Sourced"
    };
    return labels[key] || key;
  }

  return {
    AGENT_ORDER: AGENT_ORDER,
    DIVISIONS: DIVISIONS,
    GENESIS_ID: GENESIS_ID,
    CRAFT_ID: CRAFT_ID,
    isGenesis: isGenesis,
    isCraft: isCraft,
    normalizeAgent: normalizeAgent,
    normalizeDivision: normalizeDivision,
    divisionTitle: divisionTitle,
    divisionDisplayTitle: divisionDisplayTitle,
    emptyState: emptyState,
    emptyDivision: emptyDivision,
    emptyYoutubeChannel: emptyYoutubeChannel,
    agentState: agentState,
    divisionState: divisionState,
    setActiveAgent: setActiveAgent,
    setTask: setTask,
    setNotes: setNotes,
    setTemplateChoice: setTemplateChoice,
    setBusy: setBusy,
    setDivisionError: setDivisionError,
    setDivisionData: setDivisionData,
    llmSelection: llmSelection,
    setLLMSelection: setLLMSelection,
    mergeOverview: mergeOverview,
    applyConfig: applyConfig,
    templatesFor: templatesFor,
    activeTemplateId: activeTemplateId,
    templateById: templateById,
    agentById: agentById,
    agentName: agentName,
    recommendationActions: recommendationActions,
    filterDivision: filterDivision,
    boardCards: boardCards,
    autonomyMode: autonomyMode,
    autonomyInfo: autonomyInfo,
    setAutonomy: setAutonomy,
    adsPlatform: adsPlatform,
    mergeYoutubeChannel: mergeYoutubeChannel,
    youtubeChannel: youtubeChannel,
    youtubeChannelConnected: youtubeChannelConnected,
    youtubeChannelStatusLabel: youtubeChannelStatusLabel,
    countsByDivision: countsByDivision,
    mergeAgentDetail: mergeAgentDetail,
    pendingByDivision: pendingByDivision,
    parseHash: parseHash,
    hashForAgent: hashForAgent,
    formatDuration: formatDuration,
    formatWhen: formatWhen,
    statusTone: statusTone,
    statusToneExtended: statusToneExtended,
    evidenceLabel: evidenceLabel
  };
});
