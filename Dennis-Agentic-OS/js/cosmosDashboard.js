/* =====================================================================
   COSMOS · agent dashboard UI.

   One independent dashboard per intelligence agent. Every agent shows the
   same two permanent divisions: Ads Intelligence (left) and YouTube
   Intelligence (right). The two divisions share services but never share
   data or history.

   Rendering is driven by js/cosmosState.js. This module owns the DOM and the
   HTTP calls only. It never executes a capability client-side: discovery,
   strategy, creative, research and performance runs all go through the
   backend engine and the configured model.
   ===================================================================== */
(function () {
  "use strict";

  var C = window.CosmosState;
  if (!C) return;

  var S = {
    state: C.emptyState(),
    research: null,
    competitors: null,
    modalSubmit: null,
    toastTimer: null,
    // Unified Switch Channel directory (saved channels from every connector).
    savedChannels: [],
    // Owner preset choices for the open Refine/Reject modal (learning loop).
    presetChoice: null,
    // Poll timer that follows an autonomous top-up after a draft.
    topupTimer: null,
    topupTries: 0,
    // Per-division Agent/Model dropdowns (same Workspace pattern as Studio).
    llmAgents: [],
    llmAgentsLoading: null,
    llmModels: {},
    llmProviders: {},
    llmModelsLoading: {},
    llmExpanded: {},
    llmOpenMenu: null,
    llmBusy: false,
    // Product-category filter for the agent-recommended candidate cards.
    candidateCategory: "",
    // Global Ads creative selection (duration default) for the per-candidate
    // Duration config on Ads board cards. Style lives in the Details modal.
    adsCreative: null,
    adsCreativeLoading: null,
    // Per-candidate Ads duration overrides, applied to the crafted
    // recommendation at production time.
    candidateCreative: {},
    // Shopee's real category list for the Autonomous dropdown (lazy-loaded).
    shopeeCategories: null,
    shopeeCategoriesLoading: false,
    authToken: null,
    authTokenPromise: null,
    editorialSuggestion: null,
    // Monotonic tab-selection token. Background responses may finish in any
    // order, but only the latest selected agent may complete its UI refresh.
    agentSwitchSeq: 0
  };

  // Preset feedback templates: selecting one records why the card missed and
  // is injected into future discovery prompts (the agent learns the owner).
  var REJECT_PRESETS = [
    { id: "not_relevant", label: "Not relevant to my template" },
    { id: "price_out_of_range", label: "Price outside my range" },
    { id: "weak_demand", label: "Weak demand evidence" },
    { id: "wrong_audience", label: "Wrong audience" },
    { id: "already_covered", label: "Already covered / duplicated" },
    { id: "low_viral_risk", label: "Little viral potential" }
  ];
  var REFINE_PRESETS = [
    { id: "seasonal_angle", label: "Seasonal angle (Christmas, birthdays, festivals)" },
    { id: "cheaper_alternative", label: "Find a cheaper alternative" },
    { id: "better_angle", label: "Better product/topic angle" },
    { id: "different_audience", label: "Aim at a different audience" },
    { id: "stronger_hook", label: "Stronger viral hook" },
    { id: "tighter_niche", label: "Tighten to a narrower niche" }
  ];
  var BOARD_SIZE = 5;

  var STATUS_LABELS = {
    proposed: "Proposed",
    drafted: "Drafted",
    rejected: "Rejected",
    refined: "Refined",
    running: "Running",
    succeeded: "Succeeded",
    failed: "Failed",
    discovered: "Discovered",
    reviewing: "Reviewing",
    approved: "Approved",
    ready_for_creation: "Ready for creation",
    in_production: "In production",
    published: "Published",
    archived: "Archived"
  };

  var ADS_STATUS_ORDER = [
    "discovered", "drafted", "reviewing", "approved",
    "ready_for_creation", "in_production", "published", "archived"
  ];

  function $(id) { return document.getElementById(id); }

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function attr(value) { return esc(value); }

  function authToken() {
    if (S.authToken) return Promise.resolve(S.authToken);
    if (!S.authTokenPromise) {
      S.authTokenPromise = fetch("/api/auth/session", { cache: "no-store" })
        .then(function (response) { return response.json(); })
        .then(function (data) {
          S.authToken = (data && data.token) || "";
          return S.authToken;
        })
        .catch(function () {
          S.authToken = "";
          return "";
        });
    }
    return S.authTokenPromise;
  }

  function icons() {
    if (window.lucide && window.lucide.createIcons) {
      try { window.lucide.createIcons(); } catch (err) { /* icons are optional */ }
    }
  }

  function api(path, options) {
    var opts = options || {};
    var init = {
      method: opts.method || "GET",
      cache: "no-store",
      headers: new Headers(opts.headers || {})
    };
    if (opts.body !== undefined) {
      init.headers.set("Content-Type", "application/json");
      init.body = JSON.stringify(opts.body);
    }
    return authToken().then(function (token) {
      if (token) init.headers.set("X-Dennis-Token", token);
      return fetch(path, init).then(function (response) {
        return response.json().catch(function () { return {}; }).then(function (data) {
          if (!response.ok) {
            var message = (data && (data.error || data.message)) || ("Request failed (" + response.status + ")");
            var error = new Error(message);
            error.status = response.status;
            error.code = data && data.code;
            throw error;
          }
          return data || {};
        });
      });
    });
  }

  function toast(message, tone) {
    if (window.Studio && window.Studio.toast) {
      window.Studio.toast(message);
      return;
    }
    var el = $("cosmos-toast");
    if (!el) return;
    el.textContent = message;
    el.className = "cosmos-toast" + (tone ? " is-" + tone : "");
    if (S.toastTimer) clearTimeout(S.toastTimer);
    S.toastTimer = setTimeout(function () {
      el.className = "cosmos-toast hidden";
    }, 5200);
  }

  // -----------------------------------------------------------------------
  // QUASAR research workflows (its YouTube domain hosts the migrated screens)
  // -----------------------------------------------------------------------
  function fetchResearch() {
    return Promise.all([
      api("/api/studio/youtube/research").catch(function () { return { validations: [] }; }),
      api("/api/studio/youtube/competitors").catch(function () { return { competitors: [] }; })
    ]).then(function (results) {
      S.research = results[0] || { validations: [] };
      S.competitors = results[1] || { competitors: [] };
    });
  }

  // -----------------------------------------------------------------------
  // Data loading
  // -----------------------------------------------------------------------
  function loadAgent(agentId) {
    var id = C.normalizeAgent(agentId);
    // GENESIS is a system-level production dashboard, not one of the five
    // intelligence agents. Never let a delayed refresh or a stale event
    // request /api/cosmos/agents/genesis/*.
    if (C.isGenesis && C.isGenesis(id)) return Promise.resolve();
    var base = "/api/cosmos/agents/" + encodeURIComponent(id);
    var youtubeQuery = base + "/recommendations?division=youtube&limit=60";
    if (S.state.config.activeYoutubeChannelId) {
      youtubeQuery += "&channel_id=" + encodeURIComponent(S.state.config.activeYoutubeChannelId);
    }
    return Promise.all([
      api(base),
      api(base + "/recommendations?division=ads&limit=60"),
      api(youtubeQuery),
      api(base + "/executions?division=ads&limit=12"),
      api(base + "/executions?division=youtube&limit=12")
    ]).then(function (results) {
      C.mergeAgentDetail(S.state, results[0].agent);
      var ads = C.divisionState(S.state, id, "ads");
      ads.recommendations = results[1].recommendations || [];
      ads.loaded = true;
      var youtube = C.divisionState(S.state, id, "youtube");
      youtube.recommendations = results[2].recommendations || [];
      youtube.loaded = true;
      C.divisionState(S.state, id, "ads").executions = results[3].executions || [];
      C.divisionState(S.state, id, "youtube").executions = results[4].executions || [];
    });
  }

  function refresh(options) {
    var opts = options || {};
    // Apply the deep-link agent only during the first load. Re-reading the
    // hash on every overview refresh lets a stale GENESIS route win a newer
    // tab click while the initial request is still in flight.
    var initialLoad = !S.state.initialized;
    S.state.error = null;
    S.state.notice = null;
    S.state.loading = !S.state.initialized;
    renderChrome();
    loadLLMAgents(false); // Workspace agent registry for the division dropdowns
    loadAdsCreative(); // global Ads creative selection (duration default)
    return api("/api/cosmos/overview").then(function (overview) {
      C.mergeOverview(S.state, overview);
      if (!opts.keepAgent && initialLoad) {
        var route = C.parseHash(window.location.hash);
        if (route.agent) C.setActiveAgent(S.state, route.agent);
      }
      if (S.state.activeAgent === C.GENESIS_ID) {
        // GENESIS loads its own production data through its own module.
        return null;
      }
      return loadAgent(S.state.activeAgent);
    }).then(function () {
      // The saved active channel wins (Switch Channel is "set active only").
      // Without one, fall back to the Direct Google OAuth live identity.
      return loadSavedChannels().then(function (data) {
        if (data && data.active) {
          C.mergeYoutubeChannel(S.state, data.active);
          return data.active;
        }
        return api(liveChannelEndpoint(false)).then(function (live) {
          C.mergeYoutubeChannel(S.state, live);
          return live;
        }).catch(function () { return null; });
      }).catch(function () { return null; });
    }).then(function () {
      // QUASAR's YouTube domain hosts the migrated research workflows.
      if (S.state.activeAgent === "quasar") return fetchResearch();
      return null;
    }).catch(function (err) {
      S.state.error = err.message || String(err);
    }).then(function () {
      S.state.loading = false;
      render();
    });
  }

  function selectAgent(agentId) {
    var id = C.setActiveAgent(S.state, agentId);
    var switchSeq = ++S.agentSwitchSeq;
    try {
      window.history.replaceState(null, "", C.hashForAgent(id));
    } catch (err) { /* hash is cosmetic */ }
    S.state.error = null;
    S.state.notice = null;
    render();
    if (id === C.GENESIS_ID) {
      // render() above already kicks the initial GENESIS load when nothing is
      // cached; only refresh here when the dashboard was previously loaded.
      if (window.CosmosGenesis && !window.CosmosGenesis.state().loading) {
        window.CosmosGenesis.refresh();
      }
      return;
    }
    loadAgent(id).catch(function (err) {
      if (switchSeq !== S.agentSwitchSeq) return;
      S.state.error = err.message || String(err);
    }).then(function () {
      if (switchSeq !== S.agentSwitchSeq || S.state.activeAgent !== id) return null;
      if (id === "quasar") {
        // QUASAR's YouTube domain hosts the migrated research workflows.
        return fetchResearch().catch(function () { /* shown as empty state */ });
      }
      return null;
    }).then(function () {
      if (switchSeq === S.agentSwitchSeq) render();
    });
  }

  function reloadCurrentAgent() {
    // Refresh the overview too: drafting and status changes move counts that
    // other agents' headers and the backlog blocks display.
    if (S.state.activeAgent === C.GENESIS_ID) {
      if (window.CosmosGenesis) window.CosmosGenesis.refresh();
      return Promise.resolve();
    }
    return api("/api/cosmos/overview").then(function (overview) {
      C.mergeOverview(S.state, overview);
      return loadAgent(S.state.activeAgent);
    }).then(render).catch(function (err) {
      S.state.error = err.message || String(err);
      render();
    });
  }

  // -----------------------------------------------------------------------
  // Render helpers
  // -----------------------------------------------------------------------
  function badge(status) {
    var tone = C.statusTone(status);
    return '<span class="cosmos-badge is-' + tone + '">' + esc(STATUS_LABELS[status] || status || "—") + "</span>";
  }

  function evidenceBadge(value) {
    return '<span class="cosmos-evidence">' + esc(C.evidenceLabel(value)) + "</span>";
  }

  function sourceList(sources) {
    var rows = Array.isArray(sources) ? sources.filter(function (source) {
      return source && (source.url || source.label);
    }) : [];
    if (!rows.length) return '<p class="cosmos-muted">No sources supplied — treated as an AI hypothesis.</p>';
    return '<ul class="cosmos-sources">' + rows.map(function (source) {
      var label = esc(source.label || source.url || "Source");
      if (source.url && /^https?:\/\//i.test(source.url)) {
        return '<li><a href="' + attr(source.url) + '" target="_blank" rel="noopener noreferrer">' + label + "</a></li>";
      }
      return "<li>" + label + "</li>";
    }).join("") + "</ul>";
  }

  function formatPrice(price, fallbackCurrency) {
    if (!price) return "—";
    if (typeof price === "object") {
      if (price.amount === null || price.amount === undefined) return "—";
      return String(price.currency || fallbackCurrency || "") + " " + esc(price.amount) + (price.verified ? " · verified" : " · unverified");
    }
    return esc(price);
  }

  function payloadRows(item, division) {
    var payload = item || {};
    var rows = [];
    function push(label, value) {
      if (value === null || value === undefined || value === "") return;
      rows.push('<div class="cosmos-kv"><span>' + esc(label) + "</span><b>" + esc(value) + "</b></div>");
    }
    if (division === "ads") {
      push("Merchant", payload.merchant);
      push("Category", payload.category);
      push("Price", formatPrice(payload.price, payload.currency));
      push("Target audience", payload.target_audience);
      push("Creative format", payload.creative_format);
      push("Affiliate", payload.affiliate_status || "unvalidated");
    } else {
      push("Pillar", payload.pillar);
      push("Audience question", payload.audience_question);
      push("Format", payload.suggested_format);
      push("Search intent", payload.search_intent);
      push("Commercial relevance", payload.commercial_relevance);
      push("Video style", payload.video_style);
    }
    if (!rows.length) return "";
    return '<div class="cosmos-kv-grid">' + rows.join("") + "</div>";
  }

  // Product/topic candidate criteria — why the agent selected this card,
  // what it could earn, how viral it could be, the demand behind it and the
  // local occasion it fits (Christmas, birthdays, festivals, evergreen…).
  function criteriaRows(payload) {
    var rows = [];
    function push(label, value) {
      if (value === null || value === undefined || value === "") return;
      rows.push('<div class="cosmos-kv"><span>' + esc(label) + "</span><b>" + esc(value) + "</b></div>");
    }
    push("Why selected", payload.why_selected);
    push("Potential sales", payload.sales_potential);
    push("Virality potential", payload.virality_potential);
    push("Market demand", payload.market_demand);
    push("Local occasion", payload.local_occasion);
    if (!rows.length) return "";
    return '<div class="cosmos-kv-grid cosmos-criteria">' + rows.join("") + "</div>";
  }

  // The verifiable link below a card: a recorded affiliate URL first, then
  // the marketplace listing URL. Opens in a new tab for the owner to check.
  function cardVerifyUrl(item, payload) {
    if (item.affiliate_validation && item.affiliate_validation.url) {
      return item.affiliate_validation.url;
    }
    return payload.product_url || payload.url || null;
  }

  // Product-category filter (the dropdown in the Product Craft panel):
  // toggles the agent-recommended candidate cards in place, no re-render.
  function applyCategoryFilter() {
    var wanted = S.candidateCategory || "";
    var cards = document.querySelectorAll("#cosmos-view .cosmos-candcard");
    var visible = 0;
    Array.prototype.forEach.call(cards, function (card) {
      var show = !wanted || card.getAttribute("data-category") === wanted;
      card.classList.toggle("hidden", !show);
      if (show) visible += 1;
    });
    var count = document.querySelector('[data-division="ads"] .cosmos-results .cosmos-count');
    if (count) count.textContent = String(visible);
  }

  // Shopee's real category list feeds the Autonomous dropdown (the
  // "Shopee product category tool"): fetched once from
  // /api/cosmos/ads/shopee-categories, cached in S, merged with the
  // categories already seen on the live board.
  function loadShopeeCategories(force) {
    if (S.shopeeCategoriesLoading) return;
    if (!force && S.shopeeCategories) { renderCategoryOptions(); return; }
    S.shopeeCategoriesLoading = true;
    api("/api/cosmos/ads/shopee-categories" + (force ? "?refresh=1" : "")).then(function (data) {
      S.shopeeCategories = data || { categories: [], source: "unavailable" };
    }).catch(function () {
      S.shopeeCategories = { categories: [], source: "unavailable", notes: ["The Shopee category list could not be loaded."] };
    }).then(function () {
      S.shopeeCategoriesLoading = false;
      renderCategoryOptions();
    });
  }

  function renderCategoryOptions() {
    var select = $("cosmos-craft-candcat");
    if (!select) return;
    var rows = (S.shopeeCategories && S.shopeeCategories.categories) || [];
    var options = ['<option value="">All categories</option>'];
    rows.forEach(function (row) {
      var name = String(row.name || "").trim();
      if (!name) return;
      options.push('<option value="' + attr(name) + '" data-cat-id="' + attr(row.id == null ? "" : row.id) + '"' +
        (name === S.candidateCategory ? " selected" : "") + ">" + esc(name) + "</option>");
    });
    var source = S.shopeeCategories && S.shopeeCategories.source;
    if (rows.length && source && source !== "shopee_live") {
      // honest provenance on the dropdown itself
      select.title = "Categories from your Ads templates (Shopee's live list was unreachable)";
    } else if (rows.length) {
      select.title = "Shopee PH categories — pick one and press Search";
    }
    select.innerHTML = options.join("");
  }

  function populateCategoryFilter(agent) {
    var select = $("cosmos-craft-candcat");
    if (!select) return;
    // Board categories still seed the filter while the Shopee list loads
    // (and remain as fallback options when the live list is unavailable).
    var categories = [];
    C.boardCards(S.state, agent.id, "ads").filter(hasShopeeLink).forEach(function (item) {
      var cat = String((item.payload || {}).category || "").trim();
      if (cat && categories.indexOf(cat) === -1) categories.push(cat);
    });
    categories.sort(function (a, b) { return a.localeCompare(b); });
    if (S.candidateCategory && categories.indexOf(S.candidateCategory) === -1 &&
        !(S.shopeeCategories || { categories: [] }).categories.some(function (row) {
          return row.name === S.candidateCategory;
        })) {
      S.candidateCategory = "";
    }
    if (!S.shopeeCategories) {
      select.innerHTML = '<option value="">All categories</option>' + categories.map(function (cat) {
        return '<option value="' + attr(cat) + '"' + (cat === S.candidateCategory ? " selected" : "") + ">" + esc(cat) + "</option>";
      }).join("");
      loadShopeeCategories(false); // Shopee's real list replaces these when it lands
    } else {
      renderCategoryOptions();
    }
  }

  // Start Video Production on a candidate card: the candidate is not crafted
  // yet, so the shared craft module adds its affiliate link, crafts it, and
  // opens the production review when the Recommendation is ready.
  function produceCandidate(id) {
    var item = C.boardCards(S.state, S.state.activeAgent, "ads")
      .filter(function (card) { return card.id === id; })[0];
    if (!item) return;
    if (!window.CosmosAdsCraft) { toast("The Product Craft module is not loaded."); return; }
    CosmosAdsCraft.produceFromCandidate(item);
  }

  function thumbFallback(division, payload) {
    var initial = ((payload && (payload.category || payload.pillar)) || "").trim().charAt(0);
    return '<span class="cosmos-thumb-fallback is-' + division + '">' +
      esc(initial || (division === "ads" ? "P" : "T")) + "</span>";
  }

  // The Ads board lists ONLY candidates with a real Shopee affiliate link —
  // hypothetical candidates (no verified link) are never listed.
  function candidateAffiliateUrl(item) {
    if (window.CosmosAdsCraft) return CosmosAdsCraft.candidateAffiliateUrl(item);
    var payload = item.payload || {};
    if (item.affiliate_validation && item.affiliate_validation.url) return item.affiliate_validation.url;
    return payload.product_url || payload.url || null;
  }

  function hasShopeeLink(item) {
    var url = candidateAffiliateUrl(item);
    return !!url && String(url).toLowerCase().indexOf("shopee") !== -1;
  }

  // Agent-recommended product candidate — minimal YouTube-style card: the
  // image IS the card top (full-bleed), title directly below, then the
  // affiliate link and the compact action row. No pills, score or price —
  // all of that lives in the Details modal.
  function adsCandidateCard(item) {
    var payload = item.payload || {};
    var url = candidateAffiliateUrl(item);
    var initial = ((payload.category) || "").trim().charAt(0) || "P";
    // Per-candidate Duration: preselect the candidate's own override, else
    // the global Ads creative selection (10s by default).
    var creative = S.candidateCreative[item.id] || {};
    var durationSelected = creative.duration_seconds ||
      ((S.adsCreative && S.adsCreative.duration_seconds) || 10);
    return '<article class="cosmos-card is-thumb cosmos-vidcard cosmos-candcard" data-status="' + attr(item.status) +
      '" data-cosmos-id="' + attr(item.id) + '" data-category="' + attr(String(payload.category || "").trim()) + '">' +
      '<div class="cosmos-vidcard-media">' +
      '<span class="cosmos-vidcard-fallback">' + esc(initial) + "</span>" +
      (payload.image_url
        ? '<img src="' + attr(payload.image_url) + '" alt="" loading="lazy" onerror="this.remove()">'
        : "") +
      "</div>" +
      '<div class="cosmos-vidcard-body">' +
      '<div class="cosmos-vidcard-title" title="' + attr(item.title) + '">' + esc(item.title) + "</div>" +
      (url
        ? '<a class="cosmos-craft-cardlink" href="' + attr(url) + '" target="_blank" rel="noopener noreferrer" title="Open and verify">' +
          '<i data-lucide="external-link" class="w-3 h-3"></i> Affiliate link</a>'
        : '<span class="cosmos-card-link is-none">No affiliate link</span>') +
      '<div class="cosmos-craft-recconfig">' +
      '<label class="cosmos-field cosmos-topic-style"><span>Duration</span>' +
      '<select data-cosmos-cand-duration="' + attr(item.id) + '" aria-label="Duration for ' + attr(item.title || "candidate") + '">' +
      adsDurationOptions(durationSelected) + "</select></label>" +
      "</div>" +
      '<div class="cosmos-craft-cardactions">' +
      '<button type="button" class="cosmos-btn is-compact" data-cosmos-action="info" data-cosmos-id="' + attr(item.id) + '">Details</button>' +
      '<button type="button" class="cosmos-btn is-primary is-compact" data-cosmos-action="produce" data-cosmos-id="' + attr(item.id) + '">Produce</button>' +
      '<button type="button" class="cosmos-btn is-icon cosmos-craft-danger" data-cosmos-action="reject" data-cosmos-id="' + attr(item.id) + '" aria-label="Delete" title="Delete"><i data-lucide="trash-2" class="w-3.5 h-3.5"></i></button>' +
      "</div>" +
      "</div></article>";
  }

  /* Duration preset options shared by the global Andromeda config and every
     per-topic card select: Shorts presets in seconds, Longform presets in
     minutes, plus an honest "Custom" option for off-preset stored values. */
  function youtubeDurationOptions(currentValue) {
    var shorts = [15, 30, 45, 60];
    var longform = [5, 8, 10, 12, 15, 20, 30];
    var text = String(currentValue || "");
    var isSec = !text || text.slice(-1) === "s";
    var sec = isSec ? parseInt(text, 10) : null;
    var min = isSec ? null : parseInt(text, 10);
    var hasCustom = (isSec && sec && shorts.indexOf(sec) === -1) ||
      (!isSec && min && longform.indexOf(min) === -1);
    var option = function (value, label, selected) {
      return '<option value="' + attr(value) + '"' + (selected ? " selected" : "") + ">" + esc(label) + "</option>";
    };
    return '<optgroup label="YouTube Shorts">' +
      shorts.map(function (value) {
        return option(value + "s", "Shorts · " + value + "s", text === value + "s");
      }).join("") +
      "</optgroup>" +
      '<optgroup label="Longform">' +
      longform.map(function (value) {
        return option(value + "m", "Longform · " + value + " min", text === value + "m");
      }).join("") +
      "</optgroup>" +
      (hasCustom ? option(text, "Custom · " + text, true) : "");
  }

  function stylePresetForTemplate(tpl) {
    var fallback = {
      palette: { bgTop: "#101a30", bgBottom: "#050814", primary: "#38bdf8", accent: "#f59e0b", ink: "#060912" },
      look: tpl && tpl.description ? tpl.description : "Style-driven animated explainer look",
      camera_moves: ["push_in", "tracking"]
    };
    var preset = tpl && tpl.style_preset;
    if (!preset || typeof preset !== "object") return fallback;
    return {
      palette: Object.assign({}, fallback.palette, preset.palette || {}),
      look: preset.look || fallback.look,
      camera_moves: preset.camera_moves || fallback.camera_moves
    };
  }

  function stylePreviewSvg(tpl) {
    var p = stylePresetForTemplate(tpl).palette;
    var id = String((tpl && tpl.id) || "style");
    var key = id.replace(/^video-/, "").replace(/-video$/, "");
    var uid = "g" + Math.abs(id.split("").reduce(function (a, ch) { return (a * 31 + ch.charCodeAt(0)) | 0; }, 7));
    var bg = '<defs><linearGradient id="' + uid + '" x1="0" y1="0" x2="1" y2="1">' +
      '<stop offset="0" stop-color="' + p.bgTop + '"/><stop offset="1" stop-color="' + p.bgBottom + '"/>' +
      '</linearGradient><pattern id="' + uid + 'grid" width="28" height="28" patternUnits="userSpaceOnUse">' +
      '<path d="M28 0H0V28" fill="none" stroke="' + p.primary + '" stroke-opacity=".16" stroke-width="1.2"/>' +
      '</pattern></defs>';
    var base = '<rect width="640" height="360" fill="url(#' + uid + ')"/><rect width="640" height="360" fill="url(#' + uid + 'grid)"/>';
    var motif = "";
    var line = "stroke-linecap='round' stroke-linejoin='round'";
    if (key.indexOf("all-answers") !== -1) {
      motif =
        '<rect x="70" y="72" width="220" height="170" rx="18" fill="#06172b" fill-opacity=".76" stroke="#e5555b" stroke-width="4"/>' +
        '<rect x="350" y="72" width="220" height="170" rx="18" fill="#06172b" fill-opacity=".76" stroke="#5eead4" stroke-width="4"/>' +
        '<circle cx="180" cy="150" r="42" fill="none" stroke="#e5555b" stroke-width="6"/><path d="M158 150l16 16 31-38" fill="none" stroke="#e5555b" stroke-width="7" ' + line + '/>' +
        '<circle cx="460" cy="150" r="42" fill="none" stroke="#5eead4" stroke-width="6"/><path d="M438 151l15 15 31-35" fill="none" stroke="#5eead4" stroke-width="7" ' + line + '/>' +
        '<path d="M292 157h56" stroke="' + p.accent + '" stroke-width="8" ' + line + '/><path d="M334 140l18 17-18 17" fill="none" stroke="' + p.accent + '" stroke-width="8" ' + line + '/>' +
        '<text x="180" y="224" text-anchor="middle" font-family="monospace" font-size="24" fill="#f8fafc">17 / 17</text>' +
        '<text x="460" y="224" text-anchor="middle" font-family="monospace" font-size="24" fill="#f8fafc">19 / 17</text>';
    } else if (key.indexOf("zack") !== -1) {
      motif =
        '<path d="M320 70l145 78-145 82-145-82z" fill="' + p.primary + '" fill-opacity=".28" stroke="#172033" stroke-width="5"/>' +
        '<path d="M175 148v92l145 80v-90z" fill="' + p.accent + '" fill-opacity=".32" stroke="#172033" stroke-width="5"/>' +
        '<path d="M465 148v92l-145 80v-90z" fill="' + p.primary + '" fill-opacity=".38" stroke="#172033" stroke-width="5"/>' +
        '<circle cx="320" cy="166" r="34" fill="#fff" stroke="' + p.primary + '" stroke-width="8"/>' +
        '<path d="M250 82l-28-34M390 82l28-34M320 54V24" stroke="' + p.accent + '" stroke-width="8" ' + line + '/>';
    } else if (key.indexOf("engineered") !== -1 || key.indexOf("three-d") !== -1) {
      motif =
        '<g transform="translate(235 165)"><circle r="78" fill="' + p.primary + '" fill-opacity=".2" stroke="' + p.primary + '" stroke-width="8"/><circle r="28" fill="' + p.primary + '"/>' +
        Array.from({ length: 12 }).map(function (_, i) { var a = i * Math.PI / 6; return '<path d="M' + (Math.cos(a) * 78) + ' ' + (Math.sin(a) * 78) + 'L' + (Math.cos(a) * 98) + ' ' + (Math.sin(a) * 98) + '" stroke="' + p.primary + '" stroke-width="10" ' + line + '/>'; }).join("") + '</g>' +
        '<g transform="translate(420 185)"><circle r="105" fill="' + p.accent + '" fill-opacity=".18" stroke="' + p.accent + '" stroke-width="8"/><circle r="34" fill="' + p.accent + '"/></g>' +
        '<path d="M110 285c120-90 260 70 420-35" fill="none" stroke="' + p.primary + '" stroke-width="7" ' + line + '/><circle cx="170" cy="250" r="10" fill="' + p.accent + '"/><circle cx="330" cy="252" r="10" fill="' + p.accent + '"/><circle cx="485" cy="225" r="10" fill="' + p.accent + '"/>';
    } else if (key.indexOf("fern") !== -1) {
      motif =
        '<rect x="120" y="72" width="400" height="210" rx="8" fill="#e5e7eb" stroke="#c2273d" stroke-width="5"/>' +
        '<text x="150" y="118" font-family="monospace" font-size="28" font-weight="800" fill="#7f1d1d">CASE FILE</text>' +
        '<path d="M150 145h310M150 178h250M150 211h285" stroke="#374151" stroke-width="10" stroke-linecap="round"/>' +
        '<path d="M180 282l140 42 145-42" fill="none" stroke="#c2273d" stroke-width="5"/><circle cx="320" cy="324" r="12" fill="#c2273d"/>' +
        '<rect x="0" y="286" width="640" height="74" fill="#02040a" fill-opacity=".55"/>';
    } else if (key.indexOf("pixelate") !== -1) {
      motif =
        '<rect x="80" y="190" width="110" height="105" fill="' + p.primary + '" stroke="#0b0e14" stroke-width="5"/><rect x="205" y="145" width="130" height="150" fill="' + p.accent + '" stroke="#0b0e14" stroke-width="5"/><rect x="350" y="175" width="105" height="120" fill="#f4a261" stroke="#0b0e14" stroke-width="5"/>' +
        '<rect x="235" y="82" width="42" height="42" fill="#d8a06f"/><rect x="226" y="124" width="60" height="70" fill="#e76f51"/><rect x="226" y="194" width="24" height="55" fill="#263449"/><rect x="262" y="194" width="24" height="55" fill="#263449"/>' +
        '<path d="M475 92l24 48 53 8-38 37 9 53-48-25-48 25 9-53-38-37 53-8z" fill="#facc15" stroke="#111" stroke-width="4"/>';
    } else if (key.indexOf("rick") !== -1) {
      motif =
        '<ellipse cx="250" cy="235" rx="170" ry="72" fill="' + p.primary + '" fill-opacity=".22"/>' +
        '<circle cx="210" cy="145" r="28" fill="none" stroke="#111827" stroke-width="8"/><path d="M210 173v72M210 195l-55 30M210 195l58-34M210 245l-38 58M210 245l42 58" stroke="#111827" stroke-width="9" ' + line + '/>' +
        '<rect x="315" y="92" width="220" height="105" rx="24" fill="#fff7ed" stroke="#111827" stroke-width="6"/><path d="M350 195l-20 42 58-42" fill="#fff7ed" stroke="#111827" stroke-width="6"/>' +
        '<text x="425" y="157" text-anchor="middle" font-family="Arial" font-size="25" font-weight="800" fill="#111">DEADPAN</text>';
    } else if (key.indexOf("cgp") !== -1) {
      motif =
        '<rect x="105" y="62" width="430" height="210" rx="10" fill="#fff" stroke="#1f2937" stroke-width="5"/>' +
        '<path d="M150 230h340" stroke="#9ca3af" stroke-width="4"/>' +
        [0, 1, 2, 3, 4].map(function (i) { return '<rect x="' + (165 + i * 62) + '" y="' + (190 - (i % 3) * 34) + '" width="38" height="' + (40 + (i % 3) * 34) + '" fill="' + (i === 3 ? p.accent : p.primary) + '"/>'; }).join("") +
        '<circle cx="210" cy="300" r="20" fill="none" stroke="#1f2937" stroke-width="7"/><path d="M210 320v45M210 338l-38 22M210 338l38 22M210 365l-25 35M210 365l25 35" stroke="#1f2937" stroke-width="7" ' + line + '/>';
    } else if (key.indexOf("minutephysics") !== -1) {
      motif =
        '<rect x="0" y="0" width="640" height="360" fill="#faf8f2"/>' +
        '<path d="M210 170c0-70 110-70 110 0s-110 70-110 0z" fill="none" stroke="#2b6cb0" stroke-width="7"/>' +
        '<path d="M320 170c70-55 145-20 150 45" fill="none" stroke="#dd6b20" stroke-width="7" ' + line + '/><path d="M455 205l22 18-28 8" fill="none" stroke="#dd6b20" stroke-width="7" ' + line + '/>' +
        '<path d="M120 275c90-35 180 35 285-5" fill="none" stroke="#2b6cb0" stroke-width="6" ' + line + '/>' +
        '<text x="320" y="105" text-anchor="middle" font-family="Comic Sans MS, cursive" font-size="34" font-weight="700" fill="#1a1a1a">why?</text>';
    } else if (key.indexOf("paint") !== -1) {
      motif =
        '<rect x="58" y="52" width="524" height="250" fill="#fff" stroke="#111" stroke-width="8"/>' +
        '<circle cx="235" cy="155" r="58" fill="#fde68a" stroke="#111" stroke-width="6"/><circle cx="215" cy="145" r="7" fill="#111"/><circle cx="255" cy="145" r="7" fill="#111"/><path d="M214 174q21 22 43 0" fill="none" stroke="#111" stroke-width="6"/>' +
        '<path d="M235 213v55M235 235l-48 28M235 235l48 28M235 268l-32 35M235 268l32 35" stroke="#111" stroke-width="8" ' + line + '/>' +
        '<circle cx="430" cy="145" r="58" fill="#ef4444" stroke="#111" stroke-width="6"/><text x="430" y="168" text-anchor="middle" font-family="Arial" font-size="72" font-weight="900" fill="#fff">3</text>' +
        '<rect x="350" y="230" width="160" height="42" rx="8" fill="#facc15" stroke="#111" stroke-width="4"/>';
    } else if (key.indexOf("vox") !== -1) {
      motif =
        '<rect x="82" y="82" width="210" height="150" rx="8" fill="#fffdf5" stroke="#29506d" stroke-opacity=".45" stroke-width="4"/><path d="M105 195c45-80 95 55 160-70" fill="none" stroke="' + p.primary + '" stroke-width="12"/>' +
        '<rect x="348" y="82" width="210" height="150" rx="8" fill="#fffdf5" stroke="#29506d" stroke-opacity=".45" stroke-width="4"/>' +
        [0, 1, 2, 3].map(function (i) { return '<rect x="375" y="' + (110 + i * 28) + '" width="' + (70 + i * 28) + '" height="13" rx="6" fill="' + (i === 1 ? "#e6b93f" : "#29506d") + '" fill-opacity=".55"/>'; }).join("") +
        '<rect x="170" y="260" width="300" height="34" fill="#facc15" fill-opacity=".75"/><text x="320" y="286" text-anchor="middle" font-family="Arial" font-size="25" font-weight="900" fill="#1a1a1a">THE EXPLAINER</text>';
    } else if (key.indexOf("zelva") !== -1) {
      motif =
        '<path d="M0 230c90-55 150 35 240-10s170-55 400 5v135H0z" fill="#263257"/><path d="M0 270c130-45 220 35 340 0s210-25 300 10v80H0z" fill="#111827"/>' +
        '<circle cx="492" cy="92" r="38" fill="#f4e4bc"/><path d="M285 170v95M285 200l-55 45M285 200l58 38M285 265l-38 62M285 265l42 62" stroke="#07060b" stroke-width="10" ' + line + '/>';
    } else if (key.indexOf("mythic") !== -1) {
      motif =
        '<rect x="105" y="55" width="430" height="250" rx="18" fill="#f0c75e" fill-opacity=".16" stroke="#f0c75e" stroke-width="6"/>' +
        '<circle cx="320" cy="145" r="38" fill="#120804"/><path d="M320 183v82M320 205l-82 42M320 205l86 34M320 265l-55 55M320 265l62 48" stroke="#120804" stroke-width="17" ' + line + '/>' +
        '<path d="M250 247L180 330M390 239l75 91" stroke="#f0c75e" stroke-opacity=".45" stroke-width="5"/>';
    } else if (key.indexOf("guldies") !== -1) {
      motif =
        '<rect x="0" y="255" width="640" height="105" fill="#a58f7d" fill-opacity=".45"/>' +
        '<path d="M170 245c-55-10-70-95-15-125 55-30 125 10 115 70-8 50-55 65-100 55z" fill="#e2725b" stroke="#3f2f25" stroke-opacity=".25" stroke-width="5"/>' +
        '<path d="M360 250c-45-20-45-90 5-110 55-22 110 25 92 75-15 42-55 50-97 35z" fill="#7fb069" stroke="#3f2f25" stroke-opacity=".25" stroke-width="5"/>' +
        '<path d="M285 170c-25-12-20-55 10-62 35-8 58 25 42 50-12 20-32 20-52 12z" fill="#d8c7b8" stroke="#3f2f25" stroke-opacity=".2" stroke-width="4"/>';
    } else if (key.indexOf("aimkid") !== -1) {
      motif =
        '<ellipse cx="320" cy="180" rx="210" ry="115" fill="none" stroke="#7c4dff" stroke-opacity=".22" stroke-width="8"/><ellipse cx="320" cy="180" rx="145" ry="75" fill="none" stroke="#ff5c8a" stroke-opacity=".22" stroke-width="8"/>' +
        '<path d="M270 185c-90-10-120-95-55-125M370 185c95-5 135-90 70-125" fill="none" stroke="#241430" stroke-width="18" ' + line + '/>' +
        '<circle cx="320" cy="165" r="62" fill="#7c4dff"/><circle cx="298" cy="150" r="13" fill="#fff"/><circle cx="342" cy="150" r="13" fill="#fff"/><circle cx="302" cy="153" r="5" fill="#111"/><circle cx="346" cy="153" r="5" fill="#111"/>' +
        '<path d="M292 185q28 28 58 0" fill="none" stroke="#fff" stroke-width="8" ' + line + '/>' +
        '<path d="M120 90l12 25 28 4-20 20 5 28-25-13-25 13 5-28-20-20 28-4z" fill="#ffd166"/>';
    } else if (key.indexOf("ghibli") !== -1) {
      motif =
        '<rect x="170" y="55" width="300" height="145" rx="18" fill="#9fb8c8" fill-opacity=".35" stroke="#6b8f71" stroke-width="7"/>' +
        [0, 1, 2, 3, 4, 5].map(function (i) { return '<path d="M' + (205 + i * 45) + ' 75l-18 55" stroke="#eaf6ff" stroke-opacity=".55" stroke-width="4" ' + line + '/>'; }).join("") +
        '<rect x="210" y="235" width="220" height="70" rx="28" fill="#5b6470" stroke="#2b2118" stroke-width="6"/><rect x="195" y="220" width="250" height="28" rx="12" fill="#3f4854"/>' +
        '<path d="M260 215c-35-45 35-65 0-110M320 215c-35-55 40-75 5-130M380 215c-30-42 30-62 0-100" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width="10" ' + line + '/>';
    } else {
      motif =
        '<circle cx="320" cy="170" r="82" fill="' + p.primary + '" fill-opacity=".24" stroke="' + p.primary + '" stroke-width="7"/>' +
        '<path d="M320 70v200M220 170h200" stroke="' + p.accent + '" stroke-width="7" ' + line + '/>' +
        '<circle cx="320" cy="170" r="28" fill="' + p.accent + '"/><path d="M150 285h340" stroke="' + p.primary + '" stroke-width="8" ' + line + '/>';
    }
    var dots = [p.bgTop, p.primary, p.accent, p.ink].map(function (c, i) {
      return '<circle cx="' + (250 + i * 34) + '" cy="326" r="10" fill="' + c + '" stroke="#fff" stroke-opacity=".5" stroke-width="2"/>';
    }).join("");
    return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(
      '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360" viewBox="0 0 640 360" role="img" aria-label="' + attr(tpl.video_style || tpl.name || id) + '">' +
      bg + base + motif + dots + "</svg>"
    );
  }

  function styleGridSelection(context) {
    if (context === "global") return C.activeTemplateId(S.state, "youtube");
    if (context === "draft") {
      var draftSelect = document.querySelector("[data-draft-style]");
      return draftSelect ? draftSelect.value : C.activeTemplateId(S.state, "youtube");
    }
    if (context.indexOf("rec:") === 0) {
      var id = context.slice(4);
      var card = findRecommendation(id);
      return card ? C.recommendationStyleId(S.state, card) : C.activeTemplateId(S.state, "youtube");
    }
    return C.activeTemplateId(S.state, "youtube");
  }

  function applyStyleGridSelection(context, styleId) {
    if (!styleId) return;
    if (context === "global") return setActiveTemplate("youtube", styleId);
    if (context === "draft") {
      var select = document.querySelector("[data-draft-style]");
      if (select) {
        select.value = styleId;
        select.dispatchEvent(new Event("change", { bubbles: true }));
      }
      return Promise.resolve();
    }
    if (context.indexOf("rec:") === 0) return setRecommendationStyle(context.slice(4), styleId);
    return Promise.resolve();
  }

  function openStyleGridPicker(context) {
    var templates = C.templatesFor(S.state, "youtube").filter(function (tpl) { return tpl && tpl.id; });
    if (!templates.length) {
      toast("No video styles are available yet.", "warn");
      return;
    }
    var chosen = styleGridSelection(context);
    var overlay = document.createElement("div");
    overlay.className = "cosmos-style-overlay";
    overlay.innerHTML =
      '<section class="cosmos-style-modal" role="dialog" aria-modal="true" aria-label="Video style visual grid">' +
      '  <header class="cosmos-style-modal-head"><div><h3>Video style library</h3><p>Each tile is a deterministic style frame built from the selected skill’s palette, motifs and camera language.</p></div>' +
      '    <button type="button" class="cosmos-btn is-icon cosmos-style-close" aria-label="Close style grid"><i data-lucide="x"></i></button></header>' +
      '  <div class="cosmos-style-grid">' + templates.map(function (tpl) {
        var selected = tpl.id === chosen;
        var preset = stylePresetForTemplate(tpl);
        var label = tpl.video_style || tpl.name || tpl.id;
        var description = tpl.description || preset.look || "";
        return '<button type="button" class="cosmos-style-card' + (selected ? " is-selected" : "") + '" data-style-id="' + attr(tpl.id) + '" aria-pressed="' + selected + '">' +
          '<span class="cosmos-style-preview"><img src="' + stylePreviewSvg(tpl) + '" alt="' + attr(label) + ' style preview" loading="lazy"></span>' +
          '<span class="cosmos-style-card-body"><b>' + esc(label) + '</b><small>' + esc(description.length > 150 ? description.slice(0, 149) + "…" : description) + '</small>' +
          '<span class="cosmos-style-card-meta">' + esc((preset.camera_moves || []).slice(0, 3).join(" · ")) + '</span></span>' +
          '<span class="cosmos-style-check"><i data-lucide="check"></i></span>' +
        "</button>";
      }).join("") + "</div>" +
      '  <footer class="cosmos-style-modal-foot"><span class="cosmos-style-selected-name">Selected: <b data-style-selected-name></b></span>' +
      '    <div><button type="button" class="cosmos-btn is-ghost cosmos-style-cancel">Cancel</button>' +
      '    <button type="button" class="cosmos-btn is-primary cosmos-style-apply">Use this style</button></div></footer>' +
      "</section>";
    document.body.appendChild(overlay);
    if (window.lucide && window.lucide.createIcons) window.lucide.createIcons();
    function selectedTemplate() {
      return templates.filter(function (tpl) { return tpl.id === chosen; })[0] || templates[0];
    }
    function syncSelectedName() {
      var tpl = selectedTemplate();
      var name = overlay.querySelector("[data-style-selected-name]");
      if (name && tpl) name.textContent = tpl.video_style || tpl.name || tpl.id;
    }
    function close() {
      document.removeEventListener("keydown", onKey, true);
      if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
    }
    function onKey(event) {
      if (event.key === "Escape") { event.stopPropagation(); close(); }
    }
    syncSelectedName();
    overlay.addEventListener("click", function (event) {
      if (event.target === overlay) return close();
      if (event.target.closest(".cosmos-style-close") || event.target.closest(".cosmos-style-cancel")) return close();
      var card = event.target.closest(".cosmos-style-card");
      if (card) {
        chosen = card.getAttribute("data-style-id");
        overlay.querySelectorAll(".cosmos-style-card").forEach(function (el) {
          var on = el.getAttribute("data-style-id") === chosen;
          el.classList.toggle("is-selected", on);
          el.setAttribute("aria-pressed", on ? "true" : "false");
        });
        syncSelectedName();
        return;
      }
      if (event.target.closest(".cosmos-style-apply")) {
        var styleId = chosen;
        close();
        Promise.resolve(applyStyleGridSelection(context, styleId)).catch(function (err) {
          toast(err.message || String(err), "warn");
        });
      }
    });
    document.addEventListener("keydown", onKey, true);
  }

  function recommendationCard(item, division, cardIndex) {
    if (division === "ads") return adsCandidateCard(item); // compact product card
    // YouTube topic card — the SAME minimal anatomy as the Ads cards so the
    // two division boards are symmetrical: media on top, title below.
    var actions = C.recommendationActions(item.status);
    var payload = item.payload || {};
    var score = Number(item.relevance_score);
    var verifyUrl = cardVerifyUrl(item, payload);
    var initial = ((payload.pillar) || "").trim().charAt(0) || "T";
    var quickInfo = item.summary || payload.why_selected || payload.description || payload.reason || "";
    var thumbnailReady = payload.thumbnail_status === "generated" && !!payload.image_url;
    var topicNumber = item.topic_number || (division === "youtube" && cardIndex !== undefined ? cardIndex + 1 : "");
    var thumbnailGate = thumbnailReady ? "" : '<span class="cosmos-thumb-gate">Thumbnail required before selection</span>';
    // Per-topic Video Style — independent from the global config on top, and
    // synchronized to it whenever the owner switches the global style.
    var styleId = C.recommendationStyleId(S.state, item);
    var styleOptions = C.templatesFor(S.state, "youtube").map(function (tpl) {
      var selected = tpl.id === styleId ? " selected" : "";
      return '<option value="' + attr(tpl.id) + '"' + selected + ">" + esc(tpl.video_style || tpl.name) + "</option>";
    }).join("");
    // Per-topic Duration — independent from the global config on top, and
    // synchronized to it whenever the owner switches the global duration.
    var durationPreset = C.recommendationDurationPreset(C.recommendationDuration(S.state, item));
    var html = [
      '<article class="cosmos-card is-thumb cosmos-vidcard' + (thumbnailReady ? "" : " is-thumbnail-pending") + '" data-status="' + attr(item.status) + '" data-cosmos-id="' + attr(item.id) + '">',
      '  <div class="cosmos-vidcard-media">' + thumbFallback(division, payload) +
        (payload.image_url
          ? '<img src="' + attr(payload.image_url) + '" alt="" loading="lazy" onerror="this.remove()">'
          : "") + thumbnailGate + "</div>",
      '  <div class="cosmos-vidcard-body">',
      '  <div class="cosmos-vidcard-title" title="' + attr(item.title) + '">' + (topicNumber ? '<span class="cosmos-topic-number">Topic ' + esc(topicNumber) + '</span> ' : "") + esc(item.title) + "</div>",
      '  <div class="cosmos-vidcard-meta"><span class="cosmos-score" title="Relevance score">' +
        (isFinite(score) ? esc(score) : "—") + "/100</span>" +
        (payload.pillar ? "<span>" + esc(payload.pillar) + "</span>" : "") +
        (payload.suggested_format ? "<span>" + esc(payload.suggested_format) + "</span>" : "") + "</div>",
      '  <label class="cosmos-field cosmos-topic-style"><span>Video Style</span>' +
        '<select data-cosmos-rec-style="' + attr(item.id) + '" aria-label="Video style for ' + attr(item.title || "recommended topic") + '">' +
        styleOptions + "</select>" +
        '<button type="button" class="cosmos-style-grid-icon" data-cosmos-style-grid="rec:' + attr(item.id) + '" title="Open visual style grid" aria-label="Open visual style grid for ' + attr(item.title || "topic") + '"><i data-lucide="layout-grid"></i></button></label>',
      '  <label class="cosmos-field cosmos-topic-style"><span>Duration</span>' +
        '<select data-cosmos-rec-duration="' + attr(item.id) + '" aria-label="Duration for ' + attr(item.title || "recommended topic") + '">' +
        youtubeDurationOptions(durationPreset) + "</select></label>",
      verifyUrl
        ? '<a class="cosmos-craft-cardlink" href="' + attr(verifyUrl) + '" target="_blank" rel="noopener noreferrer" title="Open and verify">' +
          '<i data-lucide="external-link" class="w-3 h-3"></i> ' + esc(item.affiliate_validation && item.affiliate_validation.url ? "Affiliate link" : "Verify on " + (payload.merchant || "merchant")) + "</a>"
        : "",
      '  <footer class="cosmos-card-actions">',
      actions.draft && thumbnailReady ? '<button type="button" class="cosmos-btn is-primary" data-cosmos-action="draft" data-cosmos-id="' + attr(item.id) + '">Choose topic</button>' : "",
      !thumbnailReady && item.status === "proposed" ? '<button type="button" class="cosmos-btn is-primary" data-cosmos-action="thumbnail" data-cosmos-id="' + attr(item.id) + '">Prepare thumbnail</button>' : "",
      '<button type="button" class="cosmos-btn" data-cosmos-action="info" data-cosmos-id="' + attr(item.id) + '">Details</button>',
      actions.refine ? '<button type="button" class="cosmos-btn" data-cosmos-action="refine" data-cosmos-id="' + attr(item.id) + '">Refine</button>' : "",
      actions.reject ? '<button type="button" class="cosmos-btn is-danger is-ghost" data-cosmos-action="reject" data-cosmos-id="' + attr(item.id) + '">Delete</button>' : "",
      "  </footer>",
      "  </div>",
      "</article>"
    ];
    return html.filter(Boolean).join("\n");
  }

  function executionRow(item) {
    var tone = C.statusTone(item.status);
    var error = item.error ? '<p class="cosmos-run-error">' + esc(item.error.code) + ": " + esc(item.error.message) + "</p>" : "";
    var meta = [];
    if (item.duration_ms !== null && item.duration_ms !== undefined) meta.push(C.formatDuration(item.duration_ms));
    if (item.model) meta.push(item.model);
    if (item.duplicates_skipped) meta.push(item.duplicates_skipped + " duplicate(s) skipped");
    if (item.filtered_out) meta.push(item.filtered_out + " filtered");
    return [
      '<article class="cosmos-run">',
      '  <div class="cosmos-run-head"><span class="cosmos-badge is-' + tone + '">' + esc(STATUS_LABELS[item.status] || item.status) + "</span>",
      "    <b>" + esc(item.capability || "run") + "</b>",
      '    <span class="cosmos-card-when">' + esc(C.formatWhen(item.finished_iso || item.started_iso)) + "</span></div>",
      '  <p class="cosmos-run-task">' + esc(item.task) + "</p>",
      meta.length ? '<p class="cosmos-muted">' + esc(meta.join(" · ")) + "</p>" : "",
      error,
      "  <details><summary>Result</summary>",
      item.result && item.result.summary ? "<p>" + esc(item.result.summary) + "</p>" : '<p class="cosmos-muted">No result stored.</p>',
      item.result && item.result.insufficient_results ? '<p class="cosmos-muted">Fewer qualified items than required; no filler was added.</p>' : "",
      item.result && item.result.filtered && item.result.filtered.length
        ? '<ul class="cosmos-filtered">' + item.result.filtered.slice(0, 8).map(function (entry) {
            return "<li><b>" + esc(entry.title) + "</b> — " + esc(entry.reason) + "</li>";
          }).join("") + "</ul>"
        : "",
      "  </details>",
      "</article>"
    ].filter(Boolean).join("\n");
  }

  function emptyBlock(title, body) {
    return '<div class="cosmos-empty"><b>' + esc(title) + "</b>" +
      (body ? "<p>" + esc(body) + "</p>" : "") + "</div>";
  }

  function platformChip(division) {
    // Ads division: registered commerce platform (Shopee) the agent sources
    // product candidates from. Registration captures the owner's affiliate
    // program context; the chip reflects its status.
    var platform = C.adsPlatform(S.state, "shopee");
    var connected = !!(platform && platform.connected);
    var detail = connected
      ? (platform.handle || platform.region || "registered")
      : "not registered";
    return [
      '<div class="cosmos-platform-chip' + (connected ? " is-on" : "") + '" title="' +
        attr(connected ? ("Shopee registered — " + detail) : "Register the Shopee affiliate program this division sources from") + '">',
      '  <span class="cosmos-platform-dot"></span>',
      "  <span class=\"cosmos-platform-copy\"><b>Shopee</b><em>" + esc(detail) + "</em></span>",
      '  <button type="button" class="cosmos-btn is-ghost" data-cosmos-platform-shopee>' + (connected ? "Manage" : "Connect") + "</button>",
      "</div>"
    ].join("\n");
  }

  function youtubeStateChip(live) {
    var status = live.status;
    var tone = status === "connected" ? "is-on"
      : (status === "unavailable" ? "is-warn" : "");
    var label = C.youtubeChannelStatusLabel(S.state);
    return [
      '<span class="cosmos-youtube-state-chip ' + tone + '" title="' +
        attr(live.error || "Live channel identity from the shared YouTube integration") + '">',
      '  <span class="cosmos-platform-dot"></span>',
      "  " + esc(label),
      "</span>"
    ].join("");
  }

  function youtubeActionChip(agent, live) {
    // ANDROMEDA owns the compact channel action; every other agent only reads
    // the shared identity. The flow is Direct Google OAuth, not Composio.
    if (C.normalizeAgent(agent.id) !== "andromeda") return youtubeStateChip(live);
    var connected = live.status === "connected";
    return [
      '<button type="button" class="cosmos-youtube-link-chip' + (connected ? " is-on" : "") +
        '" data-cosmos-youtube-link title="' +
        attr(connected ? "Switch or refresh the active YouTube channel" : "Switch Channel — pick a saved channel or connect a new one") + '">',
      '  <span class="cosmos-platform-dot"></span>',
      "  " + (connected ? "Switch Channel" : "Connect"),
      "</button>"
    ].join("");
  }

  function youtubeAvatarMarkup(live) {
    if (!live.avatar_url) {
      return '<span class="cosmos-division-mark">' +
        esc((live.name || "Y").trim().charAt(0).toUpperCase()) + "</span>";
    }
    return [
      '<span class="cosmos-division-mark cosmos-division-avatar">',
      '  <span class="cosmos-avatar-fallback">Y</span>',
      '  <img src="' + attr(live.avatar_url) + '" alt="">',
      "</span>"
    ].join("");
  }

  function configBlock(division, agent) {
    var state = S.state;
    var templates = C.templatesFor(state, division);
    var active = C.activeTemplateId(state, division);
    var template = C.templateById(state, division, active);
    if (division === "youtube") {
      // Switch Profile directly replaces the duplicate Editorial Profile field.
      // Andromeda owns Thumbnail & Duration configuration; other COSMOS agents
      // read those saved settings without editing them.
      var isAndromeda = C.normalizeAgent(agent.id) === "andromeda";
      var profile = C.activeEditorialProfile(state);
      var style = template ? (template.video_style || "") : "";
      var pub = (profile && profile.publishing) || {};
      var preferredFormat = pub.preferred_format === "shorts" ? "shorts" : "longform";
      var aspectRatio = ["16:9", "9:16", "1:1", "4:5"].indexOf(pub.aspect_ratio) !== -1
        ? pub.aspect_ratio : (preferredFormat === "shorts" ? "9:16" : "16:9");
      var longformMin = Number(pub.default_duration_min || (template && template.default_duration_min) || 12);
      var shortsSec = Number(pub.shorts_duration_sec || 60);
      var durationPreset = preferredFormat === "shorts" ? (shortsSec + "s") : (longformMin + "m");
      var durationLabel = preferredFormat === "shorts"
        ? ("YouTube Shorts · " + shortsSec + "s")
        : ("Longform · " + longformMin + " min");
      var thumbMode = pub.thumbnail_mode || "strategist_style";
      var styleLabel = style || "Selected Video Style";
      var thumbLabels = {
        strategist_style: "Thumbnail Strategist · " + styleLabel,
        strategist_channel: "Thumbnail Strategist · Channel Style",
        disabled: "Off (No auto-thumbnail)"
      };
      var thumbLabel = thumbLabels[thumbMode] || thumbLabels.strategist_style;
      var durationControl = isAndromeda
        ? ('<label class="cosmos-field"><span>Duration</span><select data-cosmos-duration>' +
            youtubeDurationOptions(durationPreset) + "</select></label>")
        : ('<label class="cosmos-field"><span>Duration</span><input value="' + attr(durationLabel) + '" readonly></label>');
      var thumbControl = isAndromeda
        ? ('<label class="cosmos-field"><span>Thumbnail</span><select data-cosmos-thumbnail>' +
            '<option value="strategist_style"' + (thumbMode === "strategist_style" ? " selected" : "") + ">" + esc("Thumbnail Strategist · " + styleLabel) + "</option>" +
            '<option value="strategist_channel"' + (thumbMode === "strategist_channel" ? " selected" : "") + ">Thumbnail Strategist · Channel Style</option>" +
            "</select></label>")
        : ('<label class="cosmos-field"><span>Thumbnail</span><input value="' + attr(thumbLabel) + '" readonly></label>');
      var aspectControl = isAndromeda
        ? ('<label class="cosmos-field"><span>Step 1 · Aspect ratio</span><select data-cosmos-aspect>' +
            ["9:16", "16:9", "1:1", "4:5"].map(function (ratio) {
              return '<option value="' + attr(ratio) + '"' + (aspectRatio === ratio ? " selected" : "") + ">" + esc(ratio) + "</option>";
            }).join("") +
            "</select></label>")
        : ('<label class="cosmos-field"><span>Step 1 · Aspect ratio</span><input value="' + attr(aspectRatio) + '" readonly></label>');
      var videoStyleControl = isAndromeda
        ? ('<label class="cosmos-field"><span>Video Style</span><select data-cosmos-config="youtube">' +
            templates.map(function (tpl) {
              var selected = tpl.id === active ? " selected" : "";
              return '<option value="' + attr(tpl.id) + '"' + selected + ">" + esc(tpl.video_style || tpl.name) + "</option>";
            }).join("") + "</select>" +
            '<button type="button" class="cosmos-btn is-ghost cosmos-style-grid-btn" data-cosmos-style-grid="global" title="Preview every video style as a visual grid">' +
            '<i data-lucide="layout-grid" class="w-3.5 h-3.5"></i> Visual style grid</button></label>')
        : ('<label class="cosmos-field"><span>Video Style</span><input value="' + attr(style || "Not set") + '" readonly></label>');
      return [
        '<section class="cosmos-config">',
        '  <div class="cosmos-config-grid">',
        '    <label class="cosmos-field"><span>Switch profile</span><select data-cosmos-channel>' +
          (state.config.channels || []).map(function (channel) {
            var selected = channel.id === state.config.activeYoutubeChannelId ? " selected" : "";
            return '<option value="' + attr(channel.id) + '"' + selected + ">" + esc(channel.name) + "</option>";
          }).join("") + "</select></label>",
        '    <label class="cosmos-field"><span>Channel Niche</span><input value="' + attr(profile ? (profile.content_niche || "Not set") : "") + '" readonly></label>',
        "    " + videoStyleControl,
        "  </div>",
        '  <div class="cosmos-config-grid">',
        "    " + durationControl,
        "    " + aspectControl,
        "    " + thumbControl,
        "  </div>",
        '  <div class="cosmos-config-grid">',
        '    <div class="cosmos-field"><span>Narration voice · provider / model / voice</span>' +
          '<div id="studio-youtube-voice" class="vp-host"></div></div>',
        "  </div>",
        '  <div class="cosmos-config-grid">',
        '    <button type="button" class="cosmos-btn is-ghost" data-cosmos-profile-new>New profile</button>' +
          (profile ? '<button type="button" class="cosmos-btn is-ghost" data-cosmos-profile-edit="' + attr(profile.id) + '">Edit profile</button>' : "") +
          '<button type="button" class="cosmos-btn is-ghost" data-cosmos-edit-template="youtube">Edit template</button>' +
          '<button type="button" class="cosmos-btn is-ghost" data-cosmos-clone-style>Clone style from 3 videos</button>',
        "  </div>",
        '  <p class="cosmos-config-note">Step 1: confirm the aspect ratio, then choose a numbered topic card. A topic is not draftable until its thumbnail is generated.</p>',
        "</section>"
      ].join("\n");
    }
    var rows = [];
    rows.push(
      '<label class="cosmos-field"><span>Ads template</span><select data-cosmos-config="ads">' +
      templates.map(function (tpl) {
        var selected = tpl.id === active ? " selected" : "";
        return '<option value="' + attr(tpl.id) + '"' + selected + ">" + esc(tpl.name) + "</option>";
      }).join("") + "</select></label>"
    );
    rows.push('<button type="button" class="cosmos-btn is-ghost" data-cosmos-edit-template="ads">Edit template</button>');
    return [
      '<section class="cosmos-config">',
      '  <div class="cosmos-config-head"><span>Active configuration</span><em>' + esc(template ? template.name : "No template") + "</em></div>",
      '  <div class="cosmos-config-grid">' + rows.join("") + "</div>",
      '  <div class="cosmos-config-registration">' + platformChip("ads") + "</div>",
      "</section>"
    ].join("\n");
  }

  /* -----------------------------------------------------------------------
     Per-division Agent + Model dropdowns (Workspace pattern, one row per
     division composer). A division with no stored choice inherits the shared
     Studio selection; choosing here overrides it for this division only.
     ----------------------------------------------------------------------- */
  function loadLLMAgents(force) {
    if (S.llmAgentsLoading && !force) return S.llmAgentsLoading;
    S.llmAgentsLoading = api("/api/agents/availability").then(function (data) {
      S.llmAgents = (data && Array.isArray(data.agents)) ? data.agents : [];
      S.llmAgentsLoading = null;
      refreshLLMRowLabels();
      return S.llmAgents;
    }).catch(function () {
      S.llmAgents = [];
      S.llmAgentsLoading = null;
      refreshLLMRowLabels();
      return [];
    });
    return S.llmAgentsLoading;
  }

  function loadLLMModels(agentId, force) {
    if (!agentId) return Promise.resolve([]);
    if (!force && S.llmModels[agentId]) return Promise.resolve(S.llmModels[agentId]);
    if (S.llmModelsLoading[agentId]) return S.llmModelsLoading[agentId];
    S.llmModelsLoading[agentId] = api("/api/agents/" + encodeURIComponent(agentId) + "/models" + (force ? "?refresh=1" : ""))
      .then(function (data) {
        S.llmModels[agentId] = (data && Array.isArray(data.models)) ? data.models : [];
        S.llmProviders[agentId] = (data && Array.isArray(data.providers)) ? data.providers : [];
        delete S.llmModelsLoading[agentId];
        renderOpenModelMenu(agentId);
        return S.llmModels[agentId];
      })
      .catch(function () {
        S.llmModels[agentId] = [];
        S.llmProviders[agentId] = [];
        delete S.llmModelsLoading[agentId];
        renderOpenModelMenu(agentId);
        return [];
      });
    return S.llmModelsLoading[agentId];
  }

  /* Global Ads creative selection (duration default) for the per-candidate
     Duration config on the Ads board cards (the same concept as the YouTube
     per-topic Duration select). Style is configured in the Details modal. */
  function loadAdsCreative(force) {
    if (S.adsCreativeLoading && !force) return S.adsCreativeLoading;
    if (S.adsCreative && !force) return Promise.resolve();
    S.adsCreativeLoading = api("/api/studio/ads/creative-selection").then(function (data) {
      S.adsCreative = data || null;
      S.adsCreativeLoading = null;
      // Repaint candidate cards once, so their Duration selects show the
      // global default instead of the loading fallback.
      if (typeof document !== "undefined" && S.state.initialized && !S.state.loading &&
          document.querySelector(".cosmos-candcard")) render();
      return S.adsCreative;
    }).catch(function () {
      S.adsCreativeLoading = null;
      return null;
    });
    return S.adsCreativeLoading;
  }

  function adsDurationOptions(selectedSeconds) {
    var presets = [5, 10, 15, 20, 30, 45, 60];
    var current = Number(selectedSeconds) || 10; // the Ads default duration
    var hasCustom = presets.indexOf(current) === -1;
    return presets.map(function (value) {
      return '<option value="' + value + '"' + (value === current ? " selected" : "") + ">" + value + "s</option>";
    }).join("") + (hasCustom ? '<option value="' + current + '" selected>' + current + "s</option>" : "");
  }

  function llmAgentById(agentId) {
    return S.llmAgents.filter(function (agent) { return agent.id === agentId; })[0] || null;
  }

  function llmAgentLabel(agentId) {
    var agent = llmAgentById(agentId);
    return (agent && (agent.name || agent.id)) || agentId || "—";
  }

  function llmRowEl(division, selector) {
    var host = $("cosmos-agent");
    if (!host) return null;
    var row = host.querySelector('[data-cosmos-llm-row="' + division + '"]');
    return row ? row.querySelector(selector) : null;
  }

  function llmSelectionFor(division) {
    return C.llmSelection(S.state, S.state.activeAgent, division);
  }

  function closeLLMMenus() {
    S.llmOpenMenu = null;
    var host = $("cosmos-agent");
    if (!host) return;
    host.querySelectorAll(".cosmos-llm-menu").forEach(function (menu) {
      menu.classList.add("hidden");
    });
  }

  function refreshLLMRowLabels() {
    ["ads", "youtube"].forEach(function (division) {
      var selection = llmSelectionFor(division);
      var agentLabel = llmRowEl(division, '[data-cosmos-llm-label="agent"]');
      if (agentLabel) agentLabel.textContent = llmAgentLabel(selection.agent_id);
      var modelLabel = llmRowEl(division, '[data-cosmos-llm-label="model"]');
      if (modelLabel) modelLabel.textContent = selection.model || "Agent default";
      var inherit = llmRowEl(division, "[data-cosmos-llm-inherit]");
      if (inherit) inherit.classList.toggle("hidden", !selection.inherited);
      var dot = llmRowEl(division, "[data-cosmos-llm-dot]");
      if (dot) dot.style.background = selection.agent_id ? "#22c55e" : "#475569";
    });
  }

  function renderLLMAgentOptions(division) {
    var host = llmRowEl(division, '[data-cosmos-llm-options="agent"]');
    if (!host) return;
    var selection = llmSelectionFor(division);
    if (!S.llmAgents.length) {
      host.innerHTML = '<div class="cosmos-llm-empty">No agents registered — refresh the Workspace agent list.</div>';
      return;
    }
    host.innerHTML = S.llmAgents.map(function (agent) {
      var isActive = agent.id === selection.agent_id;
      var available = agent.available !== false;
      var dot = available ? (isActive ? "#22c55e" : "#94a3b8") : "#475569";
      var meta = [agent.provider, available ? "ready" : (agent.reason || "unavailable")].filter(Boolean).join(" · ");
      return '<button type="button" class="ws-menu-item' + (isActive ? " ws-menu-item-active" : "") +
        (available ? "" : " ws-menu-item-disabled") + '" data-cosmos-llm-agent="' + esc(agent.id) + '"' +
        (available ? "" : " disabled") + ">" +
        '<span class="ws-agent-dot" style="background:' + dot + '"></span>' +
        '<span class="cosmos-llm-item-copy">' +
          '<span class="cosmos-llm-item-name">' + esc(agent.name || agent.id) + "</span>" +
          '<span class="cosmos-llm-item-meta">' + esc(meta) + "</span>" +
        "</span>" +
        "</button>";
    }).join("");
    icons();
  }

  function llmModelDisplay(model) {
    if (!model) return "";
    var name = model.name || model.id || "";
    var prefix = (model.provider || "") + "/";
    if (model.provider && name.indexOf(prefix) === 0) return name.slice(prefix.length);
    return name;
  }

  /* Default expansion: the group holding the current model (or the first
     group) is open; everything the user toggled stays as they left it. */
  function llmGroupOpen(division, groupId, models, currentModel) {
    var remembered = S.llmExpanded[division + ":" + groupId];
    if (remembered !== undefined) return remembered;
    var currentProvider = null;
    (models || []).forEach(function (model) {
      if (model.id === currentModel) currentProvider = model.provider || "__default__";
    });
    if (!currentProvider && models && models.length) currentProvider = models[0].provider || "__default__";
    return groupId === currentProvider;
  }

  function renderLLMModelOptions(division, agentId) {
    var host = llmRowEl(division, '[data-cosmos-llm-options="model"]');
    if (!host) return;
    var selection = llmSelectionFor(division);
    if (!agentId) {
      host.innerHTML = '<div class="cosmos-llm-empty">Pick an agent first.</div>';
      return;
    }
    if (!S.llmModels[agentId] && S.llmModelsLoading[agentId]) {
      host.innerHTML = '<div class="cosmos-llm-empty">Loading models…</div>';
      return;
    }
    var models = S.llmModels[agentId] || [];
    if (!models.length) {
      host.innerHTML = '<div class="cosmos-llm-empty">No models reported for this agent — use Refresh.</div>';
      return;
    }
    var search = llmRowEl(division, "[data-cosmos-llm-search]");
    var query = ((search && search.value) || "").trim().toLowerCase();
    if (query) {
      models = models.filter(function (model) {
        return ((model.name || model.id || "") + " " + (model.provider || "")).toLowerCase().indexOf(query) !== -1;
      });
    }
    if (!models.length) {
      host.innerHTML = '<div class="cosmos-llm-empty">No models match that search.</div>';
      return;
    }
    /* Group by the provider each model reports, like the Workspace menu. */
    var order = [];
    models.forEach(function (model) {
      var id = model.provider || "__default__";
      if (order.indexOf(id) === -1) order.push(id);
    });
    var providers = S.llmProviders[agentId] || [];
    var groups = order.map(function (id) {
      var groupModels = models.filter(function (model) { return (model.provider || "__default__") === id; });
      var provider = providers.filter(function (p) { return p.id === id; })[0];
      return {
        id: id,
        label: id === "__default__" ? "Default" : ((provider && provider.label) || id),
        models: groupModels,
        available: groupModels.some(function (model) { return model.available !== false; })
      };
    });
    host.innerHTML = groups.map(function (group) {
      var open = query ? true : llmGroupOpen(division, group.id, S.llmModels[agentId] || [], selection.model);
      var body = group.models.map(function (model) {
        var active = model.id === selection.model;
        var off = model.available === false;
        return '<button type="button" class="ws-menu-item' + (active ? " ws-menu-item-active" : "") +
          (off ? " ws-menu-item-disabled" : "") + '" data-cosmos-llm-model="' + esc(model.id) + '"' +
          (off ? " disabled" : "") + ">" + esc(llmModelDisplay(model)) + "</button>";
      }).join("");
      return '<div class="model-provider-group" data-open="' + (open ? "true" : "false") + '">' +
        '<button type="button" class="model-provider-group-head" data-cosmos-llm-provider="' + esc(group.id) + '"' +
          ' aria-expanded="' + (open ? "true" : "false") + '">' +
          '<span class="ws-agent-dot" style="background:' + (group.available ? "#22c55e" : "#475569") + '"></span>' +
          '<span class="cosmos-llm-group-label">' + esc(group.label) + "</span>" +
          '<span class="model-provider-group-count">' + esc(group.models.length + (group.models.length === 1 ? " model" : " models")) + "</span>" +
          '<i data-lucide="chevron-down" class="model-provider-group-caret w-3 h-3"></i>' +
        "</button>" +
        '<div class="model-provider-group-body">' + body + "</div>" +
      "</div>";
    }).join("");
    icons();
  }

  function renderOpenModelMenu(agentId) {
    ["ads", "youtube"].forEach(function (division) {
      var selection = llmSelectionFor(division);
      if (selection.agent_id !== agentId) return;
      var menu = llmRowEl(division, '[data-cosmos-llm-menu="model"]');
      if (menu && !menu.classList.contains("hidden")) {
        renderLLMModelOptions(division, agentId);
      }
    });
  }

  function toggleLLMMenu(division, kind) {
    var menu = llmRowEl(division, '[data-cosmos-llm-menu="' + kind + '"]');
    if (!menu) return;
    var willOpen = menu.classList.contains("hidden");
    closeLLMMenus();
    if (!willOpen) return;
    menu.classList.remove("hidden");
    S.llmOpenMenu = S.state.activeAgent + ":" + division + ":" + kind;
    var selection = llmSelectionFor(division);
    if (kind === "agent") {
      renderLLMAgentOptions(division);
    } else if (S.llmModels[selection.agent_id]) {
      renderLLMModelOptions(division, selection.agent_id);
    } else {
      // First open: show the loading placeholder; the fetch re-renders the
      // open menu through renderOpenModelMenu when it finishes.
      var options = llmRowEl(division, '[data-cosmos-llm-options="model"]');
      if (options) options.innerHTML = '<div class="cosmos-llm-empty">Loading models…</div>';
      loadLLMModels(selection.agent_id, false);
    }
  }

  function configureDivisionLLM(division, body) {
    var agentId = S.state.activeAgent;
    // The Agent/Model controls belong only to intelligence dashboards.
    // GENESIS owns production routing and must never hit the intelligence LLM
    // endpoint, even if a delayed DOM event arrives from a previous render.
    if (C.isGenesis && C.isGenesis(agentId)) {
      closeLLMMenus();
      return Promise.resolve();
    }
    S.llmBusy = true;
    return api("/api/cosmos/llm/" + encodeURIComponent(agentId) + "/" + division, { method: "POST", body: body })
      .then(function (payload) {
        C.setLLMSelection(S.state, agentId, division, payload.selection || body);
        toast("Agent + model saved for this division.");
      })
      .catch(function (error) {
        toast(error.message);
      })
      .then(function () {
        S.llmBusy = false;
        S.llmOpenMenu = null;
        render();
      });
  }

  function llmRowBlock(division) {
    var selection = llmSelectionFor(division);
    var agentName = llmAgentLabel(selection.agent_id);
    return [
      '<div class="cosmos-llm-row" data-cosmos-llm-row="' + division + '" data-cosmos-llm-division="' + division + '">',
      '  <div class="cosmos-llm-field">',
      '    <span>Agent</span>',
      '    <button type="button" class="cosmos-llm-btn" data-cosmos-llm-toggle="agent" title="Agent that runs this division">',
      '      <span class="ws-agent-dot" data-cosmos-llm-dot style="background:' + (selection.agent_id ? "#22c55e" : "#475569") + '"></span>',
      '      <span class="cosmos-llm-btn-label" data-cosmos-llm-label="agent">' + esc(agentName) + "</span>",
      '      <i data-lucide="chevron-down" class="cosmos-llm-caret w-3 h-3"></i>',
      "    </button>",
      '    <div class="ws-menu cosmos-llm-menu hidden" data-cosmos-llm-menu="agent">',
      '      <div class="cosmos-llm-menu-list" data-cosmos-llm-options="agent"></div>',
      "    </div>",
      "  </div>",
      '  <div class="cosmos-llm-field">',
      "    <span>Model</span>",
      '    <button type="button" class="cosmos-llm-btn" data-cosmos-llm-toggle="model" title="Generation model for this division">',
      '      <span class="cosmos-llm-btn-label" data-cosmos-llm-label="model">' + esc(selection.model || "Agent default") + "</span>",
      '      <i data-lucide="chevron-down" class="cosmos-llm-caret w-3 h-3"></i>',
      "    </button>",
      '    <div class="ws-menu cosmos-llm-menu hidden" data-cosmos-llm-menu="model">',
      '      <div class="cosmos-llm-menu-tools">',
      '        <input type="text" class="cosmos-llm-search" data-cosmos-llm-search placeholder="Search models…" autocomplete="off" spellcheck="false">',
      '        <button type="button" class="cosmos-llm-refresh" data-cosmos-llm-refresh title="Refresh models"><i data-lucide="refresh-cw" class="w-3 h-3"></i></button>',
      "      </div>",
      '      <div class="cosmos-llm-menu-list" data-cosmos-llm-options="model"></div>',
      "    </div>",
      "  </div>",
      '  <span class="cosmos-llm-inherit' + (selection.inherited ? "" : " hidden") + '" data-cosmos-llm-inherit>Studio default</span>',
      "</div>"
    ].join("\n");
  }

  function autonomyBlock(division, agent) {
    // Autonomous (default) runs on the six-hour scheduler and tops up after
    // each draft. Override hands control to the owner: selecting it expands
    // the task prompt box and the Discover button.
    var capability = (agent.capabilities || {})[division] || {};
    var local = C.divisionState(S.state, agent.id, division);
    var mode = C.autonomyMode(S.state, agent.id, division);
    var info = C.autonomyInfo(S.state, agent.id, division);
    var disabled = local.busy ? " disabled" : "";
    var isAutonomous = mode === "autonomous";
    var statusLine = "";
    if (isAutonomous) {
      var next = info.next_run_iso ? C.formatWhen(info.next_run_iso) : "within 6h";
      statusLine = '<p class="cosmos-autonomy-status">Next run ' + esc(next) + "</p>";
    }
    var nicheProfile = division === "youtube" ? C.activeEditorialProfile(S.state) : null;
    var nicheText = nicheProfile && nicheProfile.content_niche ? String(nicheProfile.content_niche) : "";
    var nicheLabel = nicheText
      ? (nicheText.length > 58 ? nicheText.slice(0, 57).trim() + "…" : nicheText)
      : "the selected profile niche";
    var nicheExplore = !isAutonomous && division === "youtube" ? [
      '  <div class="cosmos-niche-explore">',
      '    <button type="button" class="cosmos-btn is-primary cosmos-niche-explore-btn" data-cosmos-niche-explore="youtube"' + disabled +
        ' title="Generate topic ideas from the active profile’s niche, pillars and audience — no task prompt required.">',
      '      <i data-lucide="compass" class="w-3.5 h-3.5"></i> Explore ' + esc(nicheLabel),
      "    </button>",
      '    <span>Uses the active profile’s niche + content pillars; no prompt needed.</span>',
      "  </div>"
    ].join("\n") : "";
    return [
      '<section class="cosmos-autonomy" data-cosmos-autonomy="' + division + '">',
      '  <div class="cosmos-mode-toggle" role="tablist" aria-label="' + esc(capability.label || "Discovery") + ' mode">',
      '    <button type="button" class="cosmos-mode' + (isAutonomous ? " is-active" : "") + '" data-cosmos-mode="autonomous" data-cosmos-division="' + division + '"' + (local.busy ? " disabled" : "") + ">Autonomous</button>",
      '    <button type="button" class="cosmos-mode' + (!isAutonomous ? " is-active" : "") + '" data-cosmos-mode="override" data-cosmos-division="' + division + '"' + (local.busy ? " disabled" : "") + ">Override</button>",
      "  </div>",
      isAutonomous ? statusLine : "",
      // Product-category filter sits BELOW the Autonomous status line (owner
      // request): it filters the Recommendations board directly beneath. In
      // Override mode the dropdown hides — the task prompt takes that spot.
      isAutonomous && division === "ads" ? [
        '  <div class="cosmos-craft-catrow">',
        '    <label class="cosmos-craft-catlabel">Product category' +
        '<select id="cosmos-craft-candcat" class="cosmos-craft-input" title="Shopee categories — pick one and search; the autonomous loop crafts the finds into Recommendations tagged Autonomous">' +
        '<option value="">All categories</option></select></label>',
        '    <button type="button" class="cosmos-btn is-primary' + (local.busy ? " is-busy" : "") + '" data-cosmos-cat-search="' + division + '"' + disabled + ' title="Run the autonomous search for the selected Shopee category, then auto-craft the finds">' +
        (local.busy ? "Searching…" : "Search") + "</button>",
        "  </div>",
      ].join("\n") : "",
      !isAutonomous ? [
        '  <div class="cosmos-override" data-cosmos-override="' + division + '">',
        nicheExplore,
        '    <label class="cosmos-field"><span>Task (optional for niche exploration)</span><textarea data-cosmos-field="task" rows="3" maxlength="8000" placeholder="' + attr(capability.task_placeholder || "Describe a custom task, or click Explore profile niche above.") + '"' + disabled + ">" + esc(local.task) + "</textarea></label>",
        '    <details class="cosmos-notes"><summary>Owner-supplied source notes (optional)</summary>',
        '      <textarea data-cosmos-field="notes" rows="3" maxlength="20000" placeholder="Paste only facts, links or measurements you can verify. These are treated as owner-supplied sources."' + disabled + ">" + esc(local.notes) + "</textarea>",
        "    </details>",
        local.error ? '<p class="cosmos-error">' + esc(local.error) + "</p>" : "",
        '    <div class="cosmos-composer-actions">',
        '      <button type="button" class="cosmos-btn is-primary' + (local.busy ? " is-busy" : "") + '" data-cosmos-run="' + division + '"' + disabled + ">" +
          (local.busy ? "Running…" : esc(capability.action_label || "Discover")) + "</button>",
        "    </div>",
        "  </div>"
      ].join("\n") : "",
      "</section>"
    ].filter(Boolean).join("\n");
  }

  function divisionInfoButton(agent, division, title) {
    // "?" beside the division title. The bubble carries the agent summary
    // (moved out of the removed header panel) plus this division's
    // responsibilities. It only opens while hovering/focusing the button, so
    // it can never cover or block the Agent/Model dropdowns below.
    var meta = (agent.divisions || {})[division] || {};
    var items = meta.responsibilities || [];
    var name = agent.name || C.normalizeAgent(agent.id).toUpperCase();
    var label = title || meta.title || C.divisionTitle(division);
    return [
      '<span class="cosmos-division-info">',
      '  <button type="button" class="cosmos-info-btn" aria-label="About ' + esc(label) + '" title="What this division does">?</button>',
      '  <span class="cosmos-division-info-bubble" role="tooltip">',
      '    <span class="cosmos-division-info-name">' + esc(name) + "<span>" + esc(agent.role || "Intelligence agent") + "</span></span>",
      agent.tagline ? '<p class="cosmos-division-info-tagline">' + esc(agent.tagline) + "</p>" : "",
      agent.description ? "<p>" + esc(agent.description) + "</p>" : "",
      items.length ? '<span class="cosmos-division-info-label">' + esc(label) + " responsibilities</span>" +
        '<ul class="cosmos-responsibilities">' + items.map(function (item) {
          return "<li>" + esc(item) + "</li>";
        }).join("") + "</ul>" : "",
      "  </span>",
      "</span>"
    ].filter(Boolean).join("\n");
  }

  function cosmosTextField(name, label, value, required) {
    return '<label class="cosmos-field"><span>' + esc(label) + (required ? " *" : "") + '</span><input data-product-field="' + attr(name) + '" value="' + attr(value || "") + '"></label>';
  }

  function cosmosNumberField(name, label, value) {
    return '<label class="cosmos-field"><span>' + esc(label) + '</span><input type="number" min="0" step="0.01" data-product-field="' + attr(name) + '" value="' + attr(value == null ? "" : value) + '"></label>';
  }

  var YOUTUBE_STATUS_ORDER = ["idea", "researching", "validated", "approved", "scripted", "in_production", "published", "rejected"];

  function quasarResearchBlock() {
    // Research & evidence workflows migrated from YouTube Studio. QUASAR's
    // YouTube Intelligence domain is the intelligence-side home for analyst
    // validations and competitor observations (evidence rules unchanged).
    var data = S.research || {};
    var rules = data.rules || {};
    var validations = data.validations || [];
    var competitors = (S.competitors && S.competitors.competitors) || [];
    return [
      '<section class="cosmos-backlog">',
      '  <div class="cosmos-section-head"><div><h3>Research &amp; Evidence — YouTube</h3></div>',
      '    <span class="cosmos-count">' + esc(validations.length) + " validations</span></div>",
      validations.length ? '<div class="cosmos-backlog-list">' + validations.slice(0, 10).map(function (validation) {
        return [
          '<div class="cosmos-backlog-row">',
          '  <div class="cosmos-backlog-main"><b>' + esc(validation.subject) + "</b>",
          '    <span class="cosmos-muted">' + esc(validation.total_score) + "/" + esc(validation.max_total) + " · " + esc(validation.verdict) +
          (validation.topic_id ? " · topic " + esc(validation.topic_id) : "") + " · " + esc(C.formatWhen(validation.created_iso)) + "</span>",
          (validation.flags || []).length ? '<span class="cosmos-provenance">flags: ' + esc(validation.flags.join(", ")) + "</span>" : "",
          "  </div>",
          '  <div class="cosmos-backlog-actions">',
          validation.topic_id ? "" : '<button type="button" class="cosmos-btn is-ghost" data-cosmos-validation-topic="' + attr(validation.id) + '">To topic</button>',
          '  <button type="button" class="cosmos-btn is-danger is-ghost" data-cosmos-validation-delete="' + attr(validation.id) + '">Delete</button>',
          "  </div>",
          "</div>"
        ].join("\n");
      }).join("") + "</div>" : emptyBlock("No saved validations", ""),
      '  <button type="button" class="cosmos-btn is-ghost" data-cosmos-add-validation>Record a validation</button>',
      "</section>",
      '<section class="cosmos-backlog">',
      '  <div class="cosmos-section-head"><div><h3>Competitor Intelligence</h3></div>',
      '    <span class="cosmos-count">' + esc(competitors.length) + " competitors</span></div>",
      competitors.length ? '<div class="cosmos-backlog-list">' + competitors.slice(0, 10).map(function (competitor) {
        return [
          '<details class="cosmos-card-more cosmos-competitor"><summary><b>' + esc(competitor.name) + "</b>" +
          (competitor.reference ? ' <span class="cosmos-provenance">reference</span>' : "") + " — " +
          esc((competitor.observations || []).length + " observation(s)") + "</summary>",
          competitor.positioning ? '<p class="cosmos-muted">' + esc(competitor.positioning) + "</p>" : "",
          '<ul class="cosmos-sources">' + (competitor.observations || []).slice(-6).map(function (observation) {
            return "<li><b>" + esc(observation.basis || "observed") + "</b> — " + esc(observation.note) + "</li>";
          }).join("") + "</ul>",
          '<div class="cosmos-backlog-actions">',
          '  <input type="text" placeholder="New observation…" maxlength="600" data-cosmos-observation-input="' + attr(competitor.id) + '" aria-label="New observation for ' + attr(competitor.name) + '">',
          '  <button type="button" class="cosmos-btn is-ghost" data-cosmos-competitor-observe="' + attr(competitor.id) + '">Add observation</button>',
          "</div>",
          "</details>"
        ].join("");
      }).join("") + "</div>" : emptyBlock("No competitors tracked", ""),
      '  <button type="button" class="cosmos-btn is-ghost" data-cosmos-add-competitor>Add competitor</button>',
      "</section>"
    ].join("\n");
  }


  function divisionPanel(division, agent) {
    // One division, top to bottom: Agent/Model row, active configuration,
    // Autonomous/Override, the five-card board, collapsed execution history.
    var local = C.divisionState(S.state, agent.id, division);
    var meta = (agent.divisions || {})[division] || {};
    var live = C.youtubeChannel(S.state);
    var connected = division === "youtube" && C.youtubeChannelConnected(S.state);
    var title = C.divisionDisplayTitle(S.state, division, agent);
    var infoTitle = meta.title || C.divisionTitle(division);
    var mark = connected ? youtubeAvatarMarkup(live)
      : '<span class="cosmos-division-mark">' + (division === "ads" ? "A" : "Y") + "</span>";
    var actionChip = division === "youtube" ? youtubeActionChip(agent, live) : "";
    var cards = C.boardCards(S.state, agent.id, division);
    // Ads board: hypothetical candidates (no Shopee affiliate link) are
    // never listed — only verifiable product candidates are shown.
    var visibleCards = division === "ads" ? cards.filter(hasShopeeLink) : cards;
    var hiddenCount = cards.length - visibleCards.length;
    var executions = local.executions || [];
    return [
      '<section class="cosmos-division" data-division="' + division + '">',
      '  <header class="cosmos-division-head">',
      '    <div class="cosmos-division-title">' + mark,
      '      <div class="cosmos-division-heading"><h2>' + esc(title) + "</h2>" + actionChip +
        divisionInfoButton(agent, division, infoTitle) + "</div></div>",
      '    <div class="cosmos-division-stats"><span><b>' + visibleCards.length + "</b>/" + BOARD_SIZE + " cards" +
        (hiddenCount ? ' <em class="cosmos-hidden-note">' + hiddenCount + " hidden</em>" : "") + "</span></div>",
      "  </header>",
      llmRowBlock(division),
      // ADS division: Product Craft REPLACES the active-configuration panel —
      // the affiliate-link → Recommendation workflow is the division's config.
      (division === "ads" && window.CosmosAdsCraft)
        ? window.CosmosAdsCraft.divisionBlock()
        : configBlock(division, agent),
      autonomyBlock(division, agent),
      '<section class="cosmos-results">',
      '  <div class="cosmos-section-head"><div><h3>Recommendations</h3></div>',
      '    <span class="cosmos-count">' + visibleCards.length + "</span></div>",
      visibleCards.length
        ? '<div class="cosmos-craft-grid is-products">' + visibleCards.map(function (item, index) {
            return recommendationCard(item, division, index);
          }).join("\n") + "</div>"
        : emptyBlock("No cards yet", ""),
      "</section>",
      (division === "youtube" && agent.id === "quasar") ? quasarResearchBlock() : "",
      '<details class="cosmos-history-details">',
      '  <summary><i data-lucide="chevron-right" class="cosmos-history-caret w-3 h-3"></i> Execution history' +
        '<span class="cosmos-count">' + executions.length + "</span></summary>",
      '  <div class="cosmos-history-body">' +
        (executions.length ? executions.map(executionRow).join("\n")
          : emptyBlock("No runs yet", "")) + "</div>",
      "</details>",
      "</section>"
    ].join("\n");
  }

  // Profile emblems: one per COSMOS agent + GENESIS, sliced from the owner's
  // six-panel emblems artwork into img/cosmos/<id>.png. Falls back to the
  // original letter mark for any unknown id.
  var EMBLEM_IDS = ["andromeda", "polaris", "pleiades", "quasar", "helios", "genesis"];
  function emblemSrc(id) {
    var n = C.normalizeAgent(id);
    return EMBLEM_IDS.indexOf(n) >= 0 ? "img/cosmos/" + n + ".png" : "";
  }
  function emblemMark(id, fallback, cls) {
    var src = emblemSrc(id);
    if (!src) return '<span class="cosmos-agent-mark ' + attr(cls || "") + '">' + esc(fallback || "?") + "</span>";
    return '<span class="cosmos-avatar ' + attr(cls || "") + '">' +
      '<img src="' + attr(src) + '" alt="' + attr(fallback || id) + ' emblem" loading="lazy" />' +
      '<span class="cosmos-avatar-fallback">' + esc(fallback || "?") + "</span></span>";
  }

  function renderChrome() {
    // The old COSMOS Intelligence Layer banner is gone; the chrome is just
    // the agent tab rail (with GENESIS) — kept element-safe if the markup
    // ever reintroduces a runtime badge.
    var runtime = $("cosmos-runtime");
    if (runtime) {
      var llm = S.state.llm || {};
      var configured = !!llm.configured;
      runtime.className = "cosmos-runtime" + (configured ? " is-ready" : " is-warn");
      runtime.innerHTML = '<span class="cosmos-dot"></span><b>' + esc(configured ? (llm.model || "Agent default") : "Model not configured") + "</b><em>" +
        esc(configured ? (llm.agent_name || llm.agent_id || "Studio routing") : "Runs will report the error honestly") + "</em>";
    }
    var tabs = $("cosmos-agent-tabs");
    if (tabs) {
      var agents = S.state.agents.length ? S.state.agents : C.AGENT_ORDER.map(function (id) {
        return { id: id, name: id.toUpperCase(), role: "" };
      });
      var agentTabs = agents.map(function (agent) {
        var id = C.normalizeAgent(agent.id);
        var active = id === S.state.activeAgent;
        var local = C.agentState(S.state, id);
        var pending = local.recommendationCounts && local.recommendationCounts.proposed;
        return '<button type="button" role="tab" aria-selected="' + (active ? "true" : "false") + '" class="cosmos-agent-tab' + (active ? " is-active" : "") + '" data-cosmos-agent="' + attr(id) + '">' +
          emblemMark(id, String(agent.name || id).charAt(0), "is-" + (agent.accent || "cyan")) +
          '<span class="cosmos-agent-tab-copy"><b>' + esc(agent.name || id.toUpperCase()) + "</b><em>" + esc(agent.role || "") + "</em></span>" +
          (pending ? '<span class="cosmos-agent-tab-count">' + esc(pending) + "</span>" : "") +
          "</button>";
      });
      // GENESIS: the shared production destination, visually distinguished
      // from the five intelligence agents. A system dashboard, not an agent.
      var genesisActive = S.state.activeAgent === C.GENESIS_ID;
      var genesisCounts = (S.state.counts && S.state.counts.genesis) || {};
      var genesisBusy = ((genesisCounts.renders || {}).active || 0) + ((genesisCounts.publications || {}).scheduled || 0);
      agentTabs.push('<button type="button" role="tab" aria-selected="' + (genesisActive ? "true" : "false") +
        '" class="cosmos-agent-tab cosmos-tab-genesis' + (genesisActive ? " is-active" : "") + '" data-cosmos-agent="' + attr(C.GENESIS_ID) + '">' +
        emblemMark(C.GENESIS_ID, "G", "is-genesis") +
        '<span class="cosmos-agent-tab-copy"><b>GENESIS</b><em>Production · Render · Publish</em></span>' +
        (genesisBusy ? '<span class="cosmos-agent-tab-count">' + esc(genesisBusy) + "</span>" : "") +
        "</button>");
      tabs.innerHTML = agentTabs.join("");
    }
  }

  function alertBlock() {
    var el = $("cosmos-alert");
    if (!el) return;
    if (S.state.error) {
      el.className = "cosmos-alert is-error";
      el.innerHTML = '<i data-lucide="triangle-alert"></i><div><b>Something went wrong</b><p>' + esc(S.state.error) + "</p></div>";
      return;
    }
    if (S.state.notice) {
      el.className = "cosmos-alert is-" + (S.state.notice.tone || "ok");
      el.innerHTML = '<i data-lucide="' + (S.state.notice.tone === "warn" ? "info" : "check-circle-2") + '"></i><div><b>' + esc(S.state.notice.title) + "</b><p>" + esc(S.state.notice.body) + "</p></div>";
      return;
    }
    el.className = "cosmos-alert hidden";
    el.innerHTML = "";
  }

  function render() {
    renderChrome();
    alertBlock();
    // Menus are rebuilt closed; any open dropdown state is stale after this.
    S.llmOpenMenu = null;
    var host = $("cosmos-agent");
    if (!host) return;
    if (S.state.activeAgent === C.GENESIS_ID) {
      // GENESIS owns the host while its tab is active.
      if (window.CosmosGenesis) window.CosmosGenesis.render(host);
      if (window.DennisVoicePicker && window.DennisVoicePicker.prune) window.DennisVoicePicker.prune();
      return;
    }
    if (S.state.loading && !S.state.initialized) {
      host.innerHTML = '<div class="cosmos-loading"><span class="cosmos-spinner"></span><b>Loading…</b></div>';
      if (window.DennisVoicePicker && window.DennisVoicePicker.prune) window.DennisVoicePicker.prune();
      icons();
      return;
    }
    var agent = C.agentById(S.state, S.state.activeAgent);
    if (!agent) {
      host.innerHTML = '<div class="cosmos-empty"><b>Agent unavailable</b><p>Refresh to reload the COSMOS registry.</p></div>';
      if (window.DennisVoicePicker && window.DennisVoicePicker.prune) window.DennisVoicePicker.prune();
      icons();
      return;
    }
    host.innerHTML = '<div class="cosmos-divisions">' +
      divisionPanel("ads", agent) + divisionPanel("youtube", agent) + "</div>";
    icons();
    // Populate the agent-candidate category filter from the live board and
    // re-apply the saved selection to the fresh cards.
    populateCategoryFilter(agent);
    applyCategoryFilter();
    // The Ads division Product Craft block loads its own shared data.
    if (window.CosmosAdsCraft) window.CosmosAdsCraft.refresh();
    // Mount the shared TTS provider → model → voice picker into the YouTube
    // configuration after the DOM rebuild (the slot element is recreated
    // every render; voicePicker prunes the previous portaled panel).
    if (window.DennisVoicePicker) {
      if (window.DennisVoicePicker.prune) window.DennisVoicePicker.prune();
      var voiceSlot = $("studio-youtube-voice");
      if (voiceSlot) {
        window.DennisVoicePicker.mount(voiceSlot, { scope: "youtube", placement: "down" });
      }
    }
  }

  // -----------------------------------------------------------------------
  // Modals
  // -----------------------------------------------------------------------
  function closeModal() {
    var modal = $("cosmos-modal");
    if (modal) modal.classList.add("hidden");
    S.modalSubmit = null;
  }

  function openModal(title, bodyHtml, submitLabel, onSubmit, tone, opts) {
    var modal = $("cosmos-modal");
    if (!modal) return;
    $("cosmos-modal-title").textContent = title;
    $("cosmos-modal-body").innerHTML = bodyHtml;
    var submit = $("cosmos-modal-submit");
    submit.textContent = submitLabel || "Save";
    submit.className = "cosmos-btn " + (tone === "danger" ? "is-danger" : "is-primary");
    submit.disabled = false;
    // Info-style read-only modals hide the primary action entirely.
    submit.style.display = (opts && opts.hideSubmit) ? "none" : "";
    S.modalSubmit = (opts && opts.hideSubmit) ? null : onSubmit;
    var cancel = $("cosmos-modal-cancel");
    if (cancel) cancel.textContent = (opts && opts.hideSubmit) ? "Close" : "Cancel";
    modal.classList.remove("hidden");
    icons();
    var first = modal.querySelector("input, textarea, select");
    if (first) first.focus();
  }

  function modalError(message) {
    var el = $("cosmos-modal-error");
    if (el) {
      el.textContent = message || "";
      el.classList.toggle("hidden", !message);
    }
  }

  function runModalSubmit() {
    if (!S.modalSubmit) return;
    var submit = $("cosmos-modal-submit");
    submit.disabled = true;
    modalError("");
    Promise.resolve(S.modalSubmit()).then(function () {
      submit.disabled = false;
      closeModal();
    }).catch(function (err) {
      submit.disabled = false;
      modalError(err.message || String(err));
    });
  }

  function openTemplateEditor(division) {
    var template = C.templateById(S.state, division, C.activeTemplateId(S.state, division));
    if (!template) {
      toast("No template selected.", "warn");
      return;
    }
    var fields = [];
    function textField(name, label, value) {
      fields.push('<label class="cosmos-field"><span>' + esc(label) + "</span><input data-template-field=\"" + attr(name) + '" value="' + attr(value || "") + '"></label>');
    }
    function listField(name, label, value) {
      fields.push('<label class="cosmos-field"><span>' + esc(label) + " (one per line)</span><textarea rows=\"3\" data-template-field=\"" + attr(name) + '">' + esc((value || []).join("\n")) + "</textarea></label>");
    }
    textField("name", "Name", template.name);
    textField("description", "Description", template.description);
    if (division === "ads") {
      textField("product_category", "Product category", template.product_category);
      textField("target_market", "Target market", template.target_market);
      textField("target_audience", "Target audience", template.target_audience);
      textField("affiliate_strategy", "Affiliate strategy", template.affiliate_strategy);
      textField("creative_style", "Creative style", template.creative_style);
      textField("video_format", "Video format", template.video_format);
      listField("product_interests", "Product interests", template.product_interests || []);
      listField("merchants", "Merchants", template.merchants || []);
      listField("marketplaces", "Marketplaces", template.marketplaces || []);
      listField("target_platforms", "Target platforms", template.target_platforms || []);
      listField("creative_directions", "Creative directions", template.creative_directions || []);
      listField("product_restrictions", "Product restrictions", template.product_restrictions || []);
      var range = template.price_range || {};
      fields.push('<div class="cosmos-field-row"><label class="cosmos-field"><span>Price min</span><input type="number" min="0" data-template-range="min" value="' + attr(range.min == null ? "" : range.min) + '"></label>' +
        '<label class="cosmos-field"><span>Price max</span><input type="number" min="0" data-template-range="max" value="' + attr(range.max == null ? "" : range.max) + '"></label>' +
        '<label class="cosmos-field"><span>Currency</span><input data-template-range="currency" value="' + attr(range.currency || "PHP") + '"></label></div>');
    } else {
      textField("video_style", "Video style", template.video_style);
      textField("visual_approach", "Visual approach", template.visual_approach);
      textField("script_direction", "Script direction", template.script_direction);
      listField("structure", "Structure", template.structure || []);
      listField("audience_interests", "Audience interests", template.audience_interests || []);
      listField("restrictions", "Restrictions", template.restrictions || []);
      fields.push('<label class="cosmos-field"><span>Format</span><select data-template-format><option value="longform"' + (template.format === "longform" ? " selected" : "") + '>Longform</option><option value="shorts"' + (template.format === "shorts" ? " selected" : "") + ">Shorts</option></select></label>");
      fields.push('<label class="cosmos-field"><span>Default duration (minutes)</span><input type="number" min="1" max="120" data-template-duration value="' + attr(template.default_duration_min || 12) + '"></label>');
    }
    var body = '<p class="cosmos-modal-note">Editing <b>' + esc(template.name) + "</b>. Past executions keep the snapshot they ran with.</p>" +
      '<div id="cosmos-modal-error" class="cosmos-error hidden"></div>' +
      '<div class="cosmos-template-form">' + fields.join("") + "</div>";

    openModal("Edit " + (division === "ads" ? "Ads" : "YouTube") + " template", body, "Save template", function () {
      var payload = {};
      var host = $("cosmos-modal-body");
      Array.prototype.forEach.call(host.querySelectorAll("[data-template-field]"), function (input) {
        var name = input.getAttribute("data-template-field");
        var value = input.value;
        if (input.tagName === "TEXTAREA") {
          payload[name] = value.split("\n").map(function (row) { return row.trim(); }).filter(Boolean);
        } else {
          payload[name] = value;
        }
      });
      if (division === "ads") {
        payload.price_range = {
          min: Number(host.querySelector('[data-template-range="min"]').value || 0),
          max: Number(host.querySelector('[data-template-range="max"]').value || 0),
          currency: host.querySelector('[data-template-range="currency"]').value.trim() || "PHP"
        };
      } else {
        payload.format = host.querySelector("[data-template-format]").value;
        payload.default_duration_min = Number(host.querySelector("[data-template-duration]").value || 12);
      }
      return api("/api/cosmos/templates/" + division + "/" + encodeURIComponent(template.id), {
        method: "PATCH", body: payload
      }).then(function (data) {
        var list = division === "ads" ? "adsTemplates" : "youtubeTemplates";
        var templates = (S.state.config[list] || []).map(function (row) {
          return row.id === data.template.id ? data.template : row;
        });
        S.state.config[list] = templates;
        S.state.notice = { tone: "ok", title: "Template saved", body: "Future runs use the new configuration. Historical runs keep their snapshots." };
        toast("Template saved.");
        render();
      });
    });
  }

  function openStyleCloneModal() {
    var rows = [1, 2, 3, 4, 5].map(function (index) {
      var required = index <= 3 ? ' <b class="cosmos-required">required</b>' : " <span class=\"cosmos-muted\">optional</span>";
      return '<label class="cosmos-field"><span>Reference video ' + index + required + '</span>' +
        '<input data-style-reference="' + index + '" type="url" placeholder="https://www.youtube.com/watch?v=…"></label>';
    }).join("");
    var body = '<p class="cosmos-modal-note">Paste three reference videos. GENESIS measures their pacing, palette, camera language and caption mood, then creates a reusable Style Bible and adds it to the Video Style dropdown.</p>' +
      '<div id="cosmos-modal-error" class="cosmos-error hidden"></div>' +
      '<label class="cosmos-field"><span>New style name</span><input data-style-name maxlength="60" placeholder="e.g. Measured science shorts"></label>' +
      rows +
      '<p class="cosmos-modal-note">Use videos with a consistent visual language. The references are analyzed for style metadata; their footage is not copied into the new render.</p>';
    openModal("Create video style from references", body, "Analyze & create style", function () {
      var host = $("cosmos-modal-body");
      var name = (host.querySelector("[data-style-name]").value || "").trim();
      var urls = [];
      Array.prototype.forEach.call(host.querySelectorAll("[data-style-reference]"), function (input) {
        if (input.value.trim()) urls.push(input.value.trim());
      });
      if (!name) {
        modalError("Give the new style a name.");
        return;
      }
      if (urls.length < 3) {
        modalError("Provide at least three reference video URLs.");
        return;
      }
      return api("/api/cosmos/genesis/youtube-production/clone-style", {
        method: "POST",
        body: { name: name, reference_urls: urls.slice(0, 5), download: true }
      }).then(function (data) {
        var skillId = data && data.skill_id;
        if (!skillId) throw new Error("The style was analyzed but no style id was returned.");
        return api("/api/cosmos/config/active", {
          method: "POST", body: { domain: "youtube", template_id: skillId }
        }).then(function () { return data; });
      }).then(function (data) {
        toast("Style created and selected: " + (data.name || data.skill_id));
        return refresh({ keepAgent: true });
      });
    });
  }

  function presetChipsHtml(kind) {
    // One selectable row of preset templates; the choice is recorded as
    // feedback so the intelligence learns what the owner wants.
    var presets = kind === "reject" ? REJECT_PRESETS : REFINE_PRESETS;
    return '<div class="cosmos-preset-chips" data-preset-kind="' + kind + '">' +
      presets.map(function (preset) {
        return '<button type="button" class="cosmos-preset' +
          (S.presetChoice === preset.id ? " is-active" : "") +
          '" data-cosmos-preset="' + attr(preset.id) + '">' + esc(preset.label) + "</button>";
      }).join("") + "</div>";
  }

  function openRefineModal(recommendationId) {
    var card = findRecommendation(recommendationId);
    S.presetChoice = null;
    var body = '<p class="cosmos-modal-note">Refine <b>' + esc(card ? card.title : "this recommendation") + "</b>. The original card is kept and linked. Your preset choice is fed back to the agent.</p>" +
      '<div id="cosmos-modal-error" class="cosmos-error hidden"></div>' +
      '<div class="cosmos-field"><span>What should change? (preset)</span>' + presetChipsHtml("refine") + "</div>" +
      '<label class="cosmos-field"><span>Refinement instruction (optional)</span><textarea id="cosmos-refine-note" rows="4" maxlength="2000" placeholder="What should change? Keep it inside the active configuration."></textarea></label>';
    openModal("Refine recommendation", body, "Run refinement", function () {
      var instruction = $("cosmos-refine-note").value.trim();
      if (!S.presetChoice && !instruction) {
        modalError("Pick a preset or write an instruction.");
        return;
      }
      return api("/api/cosmos/recommendations/" + encodeURIComponent(recommendationId) + "/refine", {
        method: "POST", body: { instruction: instruction, preset: S.presetChoice }
      }).then(function (data) {
        S.state.notice = {
          tone: "ok", title: "Refinement complete",
          body: data.recommendation ? data.recommendation.title : "The refined card is ready for review."
        };
        toast("Refined — the agent learned from this.");
        return reloadCurrentAgent();
      });
    });
  }

  function openAffiliateModal(recommendationId) {
    var card = findRecommendation(recommendationId);
    var body = '<p class="cosmos-modal-note">Affiliate validation is a separate owner operation. Discovery never proves an affiliate relationship. Only record what you can confirm.</p>' +
      '<div id="cosmos-modal-error" class="cosmos-error hidden"></div>' +
      '<label class="cosmos-field"><span>Affiliate program</span><input id="cosmos-aff-program" maxlength="200" placeholder="e.g. Shopee Affiliate"></label>' +
      '<label class="cosmos-field"><span>Tracking URL</span><input id="cosmos-aff-url" maxlength="1000" placeholder="https://…"></label>' +
      '<label class="cosmos-field"><span>Evidence note</span><input id="cosmos-aff-evidence" maxlength="1000" placeholder="e.g. Approved program dashboard"></label>' +
      '<label class="cosmos-check"><input type="checkbox" id="cosmos-aff-confirm"> I confirm this is a validated affiliate link for <b>' + esc(card ? card.title : "this product") + "</b>.</label>";
    openModal("Affiliate check", body, "Record status", function () {
      return api("/api/cosmos/recommendations/" + encodeURIComponent(recommendationId) + "/validate-affiliate", {
        method: "POST",
        body: {
          confirmed: $("cosmos-aff-confirm").checked,
          program: $("cosmos-aff-program").value.trim(),
          url: $("cosmos-aff-url").value.trim(),
          evidence: $("cosmos-aff-evidence").value.trim()
        }
      }).then(function (data) {
        S.state.notice = {
          tone: data.status === "validated" ? "ok" : "warn",
          title: data.status === "validated" ? "Affiliate link recorded" : "Validation pending",
          body: data.note || "No external provider was contacted."
        };
        toast(data.status === "validated" ? "Affiliate link recorded." : "Validation requested.");
        return reloadCurrentAgent();
      });
    });
  }

  function openRejectModal(recommendationId) {
    S.presetChoice = null;
    var body = '<p class="cosmos-modal-note">Rejection removes the card from the board and records why — the agent learns from the preset you pick.</p>' +
      '<div id="cosmos-modal-error" class="cosmos-error hidden"></div>' +
      '<div class="cosmos-field"><span>Reason (preset)</span>' + presetChipsHtml("reject") + "</div>" +
      '<label class="cosmos-field"><span>Note (optional)</span><input id="cosmos-reject-note" maxlength="500" placeholder="Why is this not a fit?"></label>';
    openModal("Reject recommendation", body, "Reject", function () {
      var note = $("cosmos-reject-note").value.trim();
      if (!S.presetChoice && !note) {
        modalError("Pick a preset or write a note.");
        return;
      }
      return api("/api/cosmos/recommendations/" + encodeURIComponent(recommendationId) + "/reject", {
        method: "POST", body: { note: note, preset: S.presetChoice }
      }).then(function () {
        S.state.notice = { tone: "warn", title: "Recommendation rejected", body: "It stays in history and was never drafted. The agent will avoid this pattern." };
        toast("Rejected — feedback recorded.");
        return reloadCurrentAgent();
      });
    }, "danger");
  }

  function openInfoModal(recommendationId) {
    var card = findRecommendation(recommendationId);
    if (!card) return;
    var division = card.division === "youtube" ? "youtube" : "ads";
    var payload = card.payload || {};
    var isAds = division === "ads";
    var name = isAds ? (payload.name || card.title) : card.title;
    var description = payload.description || card.summary || payload.reason || "";
    var body = '<div class="cosmos-info-head">' +
        badge(card.status) + evidenceBadge(card.evidence_status) +
        '<span class="cosmos-score">' + (isFinite(Number(card.relevance_score)) ? esc(card.relevance_score) : "—") + "/100</span>" +
        '<span class="cosmos-card-when">' + esc(C.formatWhen(card.created_iso)) + "</span></div>" +
      "<h4 class='cosmos-info-name'>" + esc(name) + "</h4>" +
      (description ? "<p class='cosmos-info-desc'>" + esc(description) + "</p>" : "") +
      "<div class='cosmos-info-section'><b>Why the agent selected this</b>" + (criteriaRows(payload) || '<p class="cosmos-muted">No candidate criteria recorded for this card.</p>') + "</div>" +
      "<div class='cosmos-info-section'><b>Configuration fit</b>" + (payloadRows(payload, division) || '<p class="cosmos-muted">No configuration rows recorded.</p>') + "</div>" +
      (isAds && card.affiliate_validation
        ? "<div class='cosmos-info-section'><b>Affiliate check</b><p class='cosmos-muted'>" +
          esc(card.affiliate_validation.status) + (card.affiliate_validation.program ? " · " + esc(card.affiliate_validation.program) : "") + "</p></div>"
        : "") +
      (!isAds && card.opportunity ? "<div class='cosmos-info-section'><b>Opportunity</b><p class='cosmos-muted'>" + esc(card.opportunity) + "</p></div>" : "") +
      (!isAds && card.competition ? "<div class='cosmos-info-section'><b>Competition</b><p class='cosmos-muted'>" + esc(card.competition) + "</p></div>" : "") +
      "<div class='cosmos-info-section'><b>Sources &amp; provenance</b>" + sourceList(card.sources) +
        "<p class='cosmos-muted'>Execution " + esc(card.execution_id || "—") + " · template " + esc(card.template_id || "—") + "</p></div>";
    var verifyUrl = cardVerifyUrl(card, payload);
    if (verifyUrl) {
      body = '<a class="cosmos-card-link" href="' + attr(verifyUrl) + '" target="_blank" rel="noopener noreferrer">' +
        '<i data-lucide="external-link" class="w-3 h-3"></i> Open and verify</a>' + body;
    }
    if (isAds && hasShopeeLink(card)) {
      // Formats live inside Details: pick the video format + reference video
      // that production will mirror for this candidate.
      body += '<div class="cosmos-craft-cardactions cosmos-info-formats">' +
        '<button type="button" class="cosmos-btn" data-cosmos-adsformats="' + attr(card.id) + '">' +
        "Formats — choose format &amp; reference video</button></div>";
    }
    openModal(isAds ? "Product info" : "Topic info", body, "Close", null, null, { hideSubmit: true });
  }

  function openShopeeModal() {
    var platform = C.adsPlatform(S.state, "shopee") || {};
    var body = '<p class="cosmos-modal-note">Register the Shopee affiliate program this Ads division sources product candidates from. Discovery uses the handle, region and program link as sourcing context; every card still shows its listing link for you to verify.</p>' +
      '<div id="cosmos-modal-error" class="cosmos-error hidden"></div>' +
      '<div class="cosmos-template-form">' +
      '<label class="cosmos-field"><span>Affiliate handle / ID</span><input data-shopee-field="handle" value="' + attr(platform.handle || "") + '" placeholder="e.g. yourname-ff0aa1"></label>' +
      '<label class="cosmos-field"><span>Program URL</span><input data-shopee-field="program_url" value="' + attr(platform.program_url || "") + '" placeholder="https://affiliate.shopee.com.br/…"></label>' +
      '<label class="cosmos-field"><span>Region</span><input data-shopee-field="region" value="' + attr(platform.region || "PH") + '" placeholder="PH"></label>' +
      '<label class="cosmos-field"><span>Notes</span><textarea data-shopee-field="notes" rows="2" placeholder="Commission rates, exclusions, anything the agent should respect.">' + esc(platform.notes || "") + "</textarea></label>" +
      '<label class="cosmos-check"><input type="checkbox" data-shopee-field="connected"' + (platform.connected === false ? "" : " checked") + "> Registered — the Ads division may source from Shopee</label>" +
      "</div>";
    openModal("Shopee platform registration", body, "Save registration", function () {
      var host = $("cosmos-modal-body");
      var read = function (name) {
        var el = host.querySelector('[data-shopee-field="' + name + '"]');
        return el ? (el.type === "checkbox" ? el.checked : el.value.trim()) : "";
      };
      return api("/api/cosmos/config/ads/platform", {
        method: "POST",
        body: {
          platform: "shopee",
          connected: read("connected"),
          handle: read("handle"),
          program_url: read("program_url"),
          region: read("region"),
          notes: read("notes")
        }
      }).then(function () {
        toast("Shopee registration saved.");
        S.state.notice = { tone: "ok", title: "Platform registered", body: "The Ads division now sources with your Shopee affiliate context." };
        return refresh({ keepAgent: true });
      });
    });
  }

  function openChannelRegisterModal() {
    var body = '<p class="cosmos-modal-note">Register a YouTube channel profile for the Topic Discovery division. For full upload/publish connection use OAuth after registering.</p>' +
      '<div id="cosmos-modal-error" class="cosmos-error hidden"></div>' +
      '<div class="cosmos-template-form">' +
      '<label class="cosmos-field"><span>Channel name *</span><input data-channel-field="name" placeholder="e.g. My Tech Channel"></label>' +
      '<label class="cosmos-field"><span>Handle</span><input data-channel-field="handle" placeholder="@mytechchannel"></label>' +
      '<label class="cosmos-field"><span>Content niche</span><input data-channel-field="content_niche" placeholder="e.g. Small business finance"></label>' +
      '<label class="cosmos-field"><span>Target audience</span><input data-channel-field="target_audience" placeholder="Who the videos are for"></label>' +
      '<label class="cosmos-field"><span>Description</span><textarea data-channel-field="description" rows="2"></textarea></label>' +
      "</div>";
    openModal("Register YouTube channel", body, "Register channel", function () {
      var host = $("cosmos-modal-body");
      var read = function (name) {
        var el = host.querySelector('[data-channel-field="' + name + '"]');
        return el ? el.value.trim() : "";
      };
      if (!read("name")) {
        modalError("Channel name is required.");
        return;
      }
      return api("/api/cosmos/config/youtube/channel", {
        method: "POST",
        body: {
          name: read("name"),
          handle: read("handle"),
          content_niche: read("content_niche"),
          target_audience: read("target_audience"),
          description: read("description")
        }
      }).then(function () {
        toast("Channel registered and set active.");
        return refresh({ keepAgent: true });
      });
    });
  }

  function nicheSuggestionHtml(suggestion) {
    var data = suggestion || {};
    var pillars = Array.isArray(data.content_pillars) ? data.content_pillars : [];
    var cycle = data.content_cycle || {};
    var phases = Array.isArray(cycle.phases) ? cycle.phases : [];
    return [
      '<div class="cosmos-niche-head"><b>Suggested niche</b><span class="cosmos-badge is-info">' + esc((data.domain || {}).label || "Editorial direction") + "</span></div>",
      '<dl class="cosmos-niche-facts">',
      '  <div><dt>Content niche</dt><dd>' + esc(data.content_niche || "") + "</dd></div>",
      '  <div><dt>Target audience</dt><dd>' + esc(data.target_audience || "") + "</dd></div>",
      '  <div><dt>Tagline</dt><dd>' + esc(data.tagline || "") + "</dd></div>",
      "</dl>",
      '<div class="cosmos-niche-section"><b>Content pillars</b><div class="cosmos-niche-pillars">' +
        pillars.map(function (pillar) {
          return '<span class="cosmos-niche-pillar">' + esc(pillar.label || pillar.id) + '<em>' + esc(pillar.allocation || 0) + '%</em></span>';
        }).join("") +
      "</div></div>",
      '<div class="cosmos-niche-section"><b>12-week content cycle</b><p class="cosmos-niche-cycle-meta">' +
        esc(cycle.cadence && cycle.cadence.schedule || "Repeatable weekly publishing cycle") + "</p>",
      '<div class="cosmos-niche-phases">' + phases.map(function (phase) {
        return '<article class="cosmos-niche-phase"><header><b>' + esc(phase.name || phase.id) + '</b><em>Weeks ' +
          esc((phase.weeks || []).join("–")) + "</em></header><p>" + esc(phase.focus || "") + "</p></article>";
      }).join("") + "</div></div>",
      '<p class="cosmos-niche-meta">The profile name below is the channel identity, not the niche. Review the suggestion before applying it.</p>'
    ].join("");
  }

  function openEditorialProfileModal(profileId) {
    var isNew = !profileId;
    var profile = (S.state.config.channels || []).filter(function (channel) {
      return channel.id === profileId;
    })[0] || null;
    var suggestion = null;
    var body = [
      '<p class="cosmos-modal-note">Describe the channel you want to build. The niche suggestion is deterministic and editable; it does not alter your connected YouTube account.</p>',
      '<div id="cosmos-modal-error" class="cosmos-error hidden"></div>',
      '<div class="cosmos-niche-suggest">',
      '  <div class="cosmos-niche-suggest-head"><b>Editorial profile / niche planner</b><span>Start with a plain-language prompt, then review the 12-week plan.</span></div>',
      '  <textarea data-niche-prompt placeholder="I want to make videos about specialty coffee brewing for busy home baristas"></textarea>',
      '  <div class="cosmos-niche-suggest-actions"><button type="button" class="cosmos-btn is-ghost" data-niche-suggest>Suggest niche</button><span class="cosmos-niche-status" data-niche-status></span></div>',
      '  <div class="cosmos-niche-result hidden" data-niche-result></div>',
      "</div>",
      '<label class="cosmos-field"><span>Channel identity / profile name</span><input data-niche-profile-name value="' + attr(isNew ? "" : (profile && profile.name || "")) + '" placeholder="e.g. Home Coffee Lab"></label>',
      '<label class="cosmos-check"><input type="checkbox" data-niche-create-profile' + (isNew ? " checked" : "") + '> Create a new editorial profile</label>'
    ].join("\n");
    openModal(isNew ? "New Editorial Profile" : "Edit Editorial Profile", body, "Apply niche", function () {
      if (!suggestion) {
        modalError("Suggest a niche first, then review it before applying.");
        return;
      }
      var nameEl = document.querySelector("[data-niche-profile-name]");
      var createEl = document.querySelector("[data-niche-create-profile]");
      var name = nameEl ? nameEl.value.trim() : "";
      var create = !!(createEl && createEl.checked);
      if (create && !name) {
        modalError("Name the channel identity before creating the profile.");
        return;
      }
      return api("/api/cosmos/editorial/niche/apply", {
        method: "POST",
        body: {
          channel_id: create ? null : profileId,
          suggestion: suggestion,
          profile_name: name,
          create_profile: create,
          activate: true
        }
      }).then(function (data) {
        S.editorialSuggestion = null;
        S.state.notice = { tone: "ok", title: "Editorial profile saved", body: (data && data.note) || "The active editorial profile now carries the reviewed niche." };
        toast("Editorial profile saved.");
        return refresh({ keepAgent: true });
      });
    });
    var suggestButton = document.querySelector("[data-niche-suggest]");
    if (suggestButton) suggestButton.addEventListener("click", function () {
      var promptEl = document.querySelector("[data-niche-prompt]");
      var statusEl = document.querySelector("[data-niche-status]");
      var resultEl = document.querySelector("[data-niche-result]");
      var prompt = promptEl ? promptEl.value.trim() : "";
      if (!prompt) {
        modalError("Describe the niche you want in a sentence or two.");
        return;
      }
      suggestButton.disabled = true;
      if (statusEl) statusEl.textContent = "Analyzing prompt…";
      api("/api/cosmos/editorial/niche/suggest?prompt=" + encodeURIComponent(prompt) +
        (profileId ? "&channel_id=" + encodeURIComponent(profileId) : ""))
        .then(function (data) {
          suggestion = data;
          S.editorialSuggestion = data;
          if (resultEl) {
            resultEl.innerHTML = nicheSuggestionHtml(data);
            resultEl.classList.remove("hidden");
          }
          if (statusEl) statusEl.textContent = "Suggestion ready to review.";
        })
        .catch(function (err) { modalError(err.message || String(err)); if (statusEl) statusEl.textContent = ""; })
        .then(function () { suggestButton.disabled = false; });
    });
  }

  // Live channel identity comes from Direct Google OAuth, never from Composio.
  function liveChannelEndpoint(refresh) {
    return "/api/cosmos/genesis/publishing/youtube/channel" + (refresh ? "?refresh=1" : "");
  }

  function refreshYouTubeChannel() {
    return api(liveChannelEndpoint(true)).then(function (data) {
      C.mergeYoutubeChannel(S.state, data);
      render();
      if (data && data.status === "connected") {
        toast("Live channel loaded: " + data.name);
      } else {
        toast((data && data.error) || C.youtubeChannelStatusLabel(S.state), "warn");
      }
      return data || {};
    }).catch(function (err) {
      toast(err.message || String(err), "warn");
      throw err;
    });
  }

  function savedChannelsEndpoint() {
    return "/api/cosmos/genesis/publishing/youtube/saved-channels";
  }

  function loadSavedChannels() {
    return api(savedChannelsEndpoint()).then(function (data) {
      S.savedChannels = (data && data.channels) || [];
      return data || { channels: [], active: null };
    });
  }

  function applySavedChannel(channel) {
    if (!channel) return;
    C.mergeYoutubeChannel(S.state, channel);
    render();
  }

  function openSwitchChannelModal() {
    // Saved channels from every connector, with "Connect New Channel" at the
    // bottom of the dropdown. Selecting a saved channel only sets it active.
    return loadSavedChannels().then(function (data) {
      var channels = S.savedChannels || [];
      var activeId = (data && data.active && data.active.id) || null;
      var options = channels.length
        ? channels.map(function (channel) {
          var isActive = channel.id === activeId;
          return [
            '<button type="button" class="cosmos-channel-option' + (isActive ? " is-active" : "") +
              '" data-cosmos-channel-id="' + attr(channel.id) + '">',
            '  <span class="cosmos-channel-option-mark">' + (isActive ? "●" : "○") + "</span>",
            '  <span class="cosmos-channel-option-copy"><b>' + esc(channel.name || "Unnamed channel") + "</b>",
            '    <em>' + esc(channel.provider_label || channel.provider || "connector") +
              (channel.handle ? " · " + esc(channel.handle) : "") + "</em></span>",
            "</button>"
          ].join("");
        }).join("")
        : '<div class="cosmos-channel-empty">No channels saved yet. Connect one below.</div>';
      var body = [
        '<p class="cosmos-modal-note">Choose a previously connected YouTube channel. '
          + 'Switching is instant — it does not re-authenticate.</p>',
        '<div class="cosmos-channel-dropdown">' + options +
          '<button type="button" class="cosmos-channel-new" data-cosmos-channel-new>+ Connect New Channel</button>' +
          "</div>"
      ].join("\n");
      openModal("Switch Channel", body, "Close", function () { return null; });

      Array.prototype.forEach.call(document.querySelectorAll("[data-cosmos-channel-id]"), function (row) {
        row.addEventListener("click", function () {
          var id = row.getAttribute("data-cosmos-channel-id");
          api(savedChannelsEndpoint() + "/active", { method: "POST", body: { id: id } })
            .then(function (result) {
              applySavedChannel(result && result.channel);
              closeModal();
              toast("Switched to " + ((result && result.channel && result.channel.name) || "channel") + ".");
            })
            .catch(function (err) { modalError(err.message || String(err)); });
        });
      });
      var newButton = document.querySelector("[data-cosmos-channel-new]");
      if (newButton) {
        newButton.addEventListener("click", function () { openConnectNewChannelModal(); });
      }
      return data;
    }).catch(function (err) {
      toast(err.message || String(err), "warn");
      throw err;
    });
  }

  function openConnectNewChannelModal() {
    // Three connectors, owner picks explicitly. Nothing auto-opens until a
    // connector button is clicked.
    var body = [
      '<p class="cosmos-modal-note">Connect a YouTube channel using the connector you already use. '
        + 'The channel is added to the Switch Channel list.</p>',
      '<div id="cosmos-modal-error" class="cosmos-error hidden"></div>',
      '<div class="cosmos-connector-choices">',
      '  <button type="button" class="cosmos-btn" data-cosmos-connector="composio">Composio connector</button>',
      '  <button type="button" class="cosmos-btn" data-cosmos-connector="google">Direct Google OAuth</button>',
      '  <button type="button" class="cosmos-btn" data-cosmos-connector="youtube-login">YouTube login account</button>',
      "</div>"
    ].join("\n");
    openModal("Connect New Channel", body, "Done", function () {
      // A completed Composio session is discovered through the live channel
      // read, which also records it in the unified saved list.
      return api("/api/integrations/youtube/channel?refresh=1")
        .catch(function () { return null; })
        .then(function () { return loadSavedChannels(); })
        .then(function (data) {
          var active = data && data.active;
          if (active) applySavedChannel(active);
          render();
        });
    });
    Array.prototype.forEach.call(document.querySelectorAll("[data-cosmos-connector]"), function (button) {
      button.addEventListener("click", function () {
        startConnector(button.getAttribute("data-cosmos-connector"));
      });
    });
  }

  function startConnector(kind) {
    var endpoints = {
      composio: "/api/integrations/youtube/session/link",
      google: "/api/cosmos/genesis/publishing/youtube/authorize",
      "youtube-login": "/api/cosmos/genesis/publishing/youtube/login"
    };
    var endpoint = endpoints[kind];
    if (!endpoint) return;
    api(endpoint, { method: "POST", body: {} }).then(function (data) {
      var link = data && (data.authorization_url || data.redirect_url ||
        (data.session && data.session.redirect_url));
      if (!link) throw new Error("The connector returned no authorization link.");
      window.open(link, "youtube-channel-connect", "width=560,height=720");
      toast("Connector opened. Finish authorization, then click Done to refresh the channel list.");
    }).catch(function (err) { modalError(err.message || String(err)); });
  }

  function findRecommendation(recommendationId) {
    var id = String(recommendationId || "");
    var local = C.agentState(S.state, S.state.activeAgent);
    var found = null;
    ["ads", "youtube"].forEach(function (division) {
      (local[division].recommendations || []).forEach(function (item) {
        if (item.id === id) found = item;
      });
    });
    return found;
  }

  // -----------------------------------------------------------------------
  // Actions
  // -----------------------------------------------------------------------
  // Live elapsed timer on the Running button — an override run should never
  // feel indefinite: the owner sees the seconds count up and knows the 5
  // minute window (the CLI run fails fast with an actionable error).
  function startRunTimer() {
    if (S.runTimer) clearInterval(S.runTimer);
    var startedAt = Date.now();
    S.runTimer = setInterval(function () {
      var host = $("cosmos-view");
      if (!host) { clearInterval(S.runTimer); S.runTimer = null; return; }
      var busyButtons = host.querySelectorAll("[data-cosmos-run].is-busy");
      if (!busyButtons.length) { clearInterval(S.runTimer); S.runTimer = null; return; }
      var seconds = Math.floor((Date.now() - startedAt) / 1000);
      var label = "Running " + Math.floor(seconds / 60) + ":" +
        String(seconds % 60).padStart(2, "0") + "…";
      busyButtons.forEach(function (button) { button.textContent = label; });
    }, 1000);
  }

  function execute(division, options) {
    options = options || {};
    var agentId = S.state.activeAgent;
    var local = C.divisionState(S.state, agentId, division);
    if (local.busy) return;
    local.error = null;
    C.setBusy(S.state, agentId, division, true);
    render();
    startRunTimer();
    var body = {
      division: division,
      task: options.exploreNiche ? "" : local.task,
      source_notes: local.notes,
      explore_niche: !!options.exploreNiche
    };
    if (division === "youtube" && S.state.config.activeYoutubeChannelId) {
      body.channel_id = S.state.config.activeYoutubeChannelId;
    }
    api("/api/cosmos/agents/" + encodeURIComponent(agentId) + "/execute", {
      method: "POST", body: body
    }).then(function (data) {
      var execution = data.execution || {};
      var result = execution.result || {};
      var count = (execution.recommendation_ids || []).length;
      S.state.notice = {
        tone: result.insufficient_results ? "warn" : "ok",
        title: result.insufficient_results ? "Completed with fewer qualified results" : "Run complete",
        body: (result.summary || "Execution finished.") + (count ? " " + count + " card(s) added." : " No cards were added.")
      };
      toast(result.insufficient_results ? "Fewer qualified results than required." : "Run complete.");
    }).catch(function (err) {
      C.setDivisionError(S.state, agentId, division, err.message || String(err));
    }).then(function () {
      C.setBusy(S.state, agentId, division, false);
      return reloadCurrentAgent();
    });
  }

  // The Autonomous loop, owner-triggered: the selected Shopee category
  // leads the search, the finds are auto-crafted with SEO titles and land
  // in the Recommendation list tagged "Autonomous". The selection is also
  // persisted into the active Ads template so the scheduled runs follow it.
  function searchCategory(division) {
    var agentId = S.state.activeAgent;
    var local = C.divisionState(S.state, agentId, division);
    if (local.busy) return;
    var select = $("cosmos-craft-candcat");
    var category = select ? String(select.value || "").trim() : "";
    if (!category) {
      toast("Pick a Shopee category first — or leave it on All categories and use Discover.");
      return;
    }
    var option = select.selectedOptions && select.selectedOptions[0];
    var catId = option ? (option.getAttribute("data-cat-id") || "") : "";
    local.error = null;
    C.setBusy(S.state, agentId, division, true);
    render();
    startRunTimer();
    var templateId = S.state.config.activeAdsTemplateId;
    var persist = templateId
      ? api("/api/cosmos/config/ads/templates/" + encodeURIComponent(templateId), {
          method: "PATCH", body: { product_category: category }
        }).catch(function () { /* template update is best-effort — the run still carries the category */ })
      : Promise.resolve();
    persist.then(function () {
      var body = {
        division: division,
        task: "Autonomous product discovery — find high-converting Shopee affiliate products in the \"" +
          category + "\" category and recommend the best affiliate opportunities.",
        category: catId ? { id: Number(catId), name: category } : category
      };
      return api("/api/cosmos/agents/" + encodeURIComponent(agentId) + "/execute", { method: "POST", body: body });
    }).then(function (data) {
      var execution = data.execution || {};
      var result = execution.result || {};
      var count = (execution.recommendation_ids || []).length;
      var craft = result.auto_craft || {};
      S.state.notice = {
        tone: result.insufficient_results ? "warn" : "ok",
        title: result.insufficient_results ? "Completed with fewer qualified results" : "Autonomous search complete",
        body: (result.summary || "Execution finished.") +
          (count ? " " + count + " card(s) added." : " No cards were added.") +
          (craft.queued ? " " + craft.queued + " candidate(s) auto-crafting into Autonomous Recommendations." : "")
      };
      toast(craft.queued
        ? "Found " + count + " candidate(s) — auto-crafting " + craft.queued + " into Autonomous Recommendations."
        : (result.insufficient_results ? "Fewer qualified results than required." : "Autonomous search complete."));
    }).catch(function (err) {
      C.setDivisionError(S.state, agentId, division, err.message || String(err));
    }).then(function () {
      C.setBusy(S.state, agentId, division, false);
      return reloadCurrentAgent();
    });
  }

  function setAutonomyMode(division, mode) {
    var agentId = S.state.activeAgent;
    var current = C.autonomyMode(S.state, agentId, division);
    if (!mode || mode === current) return;
    // Optimistic flip, then persist; on failure the refresh restores truth.
    C.setAutonomy(S.state, agentId, division, {
      mode: mode,
      updated_iso: new Date().toISOString()
    });
    // The category filter control only exists in Autonomous mode — reset it
    // on Override so the board is never silently filtered.
    if (mode === "override" && division === "ads") S.candidateCategory = "";
    render();
    api("/api/cosmos/config/autonomy", {
      method: "POST",
      body: { agent_id: agentId, division: division, mode: mode }
    }).then(function (data) {
      C.setAutonomy(S.state, agentId, division, data.selection || data);
      S.state.notice = {
        tone: "ok",
        title: mode === "autonomous" ? "Autonomous discovery on" : "Override on",
        body: mode === "autonomous"
          ? "This division now runs by itself every 6 hours and keeps five cards on the board."
          : "This division runs only when you supply a task and press Discover."
      };
      toast(mode === "autonomous" ? "Autonomous mode on." : "Override mode on.");
      return reloadCurrentAgent();
    }).catch(function (err) {
      toast(err.message || String(err), "warn");
      return refresh({ keepAgent: true });
    });
  }

  // Per-candidate Ads duration overrides — stored until the candidate is
  // crafted into a recommendation, then applied before the production
  // review opens. Empty values fall back to the global default (10s).
  function setCandidateCreative(candidateId, patch) {
    var current = S.candidateCreative[candidateId] || {};
    if (patch.duration_seconds !== undefined) current.duration_seconds = patch.duration_seconds || null;
    S.candidateCreative[candidateId] = current;
    if (window.CosmosAdsCraft && CosmosAdsCraft.setCandidateCreative) {
      CosmosAdsCraft.setCandidateCreative(candidateId, current);
    }
    toast("Duration saved — applied when this candidate is produced.");
  }

  function submitDraft(recommendationId, payload) {
    return api("/api/cosmos/recommendations/" + encodeURIComponent(recommendationId) + "/draft", {
      method: "POST",
      body: payload || {}
    }).then(function (data) {
      var fmt = (data && data.format) || (payload && payload.format) || "";
      var summary = fmt === "both"
        ? "Longform & Short extracted and shipped to GENESIS for full video rendering."
        : fmt === "shorts"
          ? "Short extracted from topic content and shipped to GENESIS for rendering."
          : "The card left this board and entered the GENESIS production queue. An autonomous division refills it immediately.";
      S.state.notice = {
        tone: "ok",
        title: "Shipped to GENESIS",
        body: summary
      };
      toast(fmt === "both" ? "Longform & Short shipped to GENESIS!" : "Drafted — rendering on GENESIS…");
      return reloadCurrentAgent();
    }).then(function () {
      if (window.CosmosGenesis && window.CosmosGenesis.state && window.CosmosGenesis.state().overview) {
        window.CosmosGenesis.refresh();
      }
      // Follow the immediate top-up: poll briefly so the owner sees the
      // replacement card land without a manual refresh.
      var agentId = S.state.activeAgent;
      var division = null;
      ["ads", "youtube"].forEach(function (part) {
        if (C.divisionState(S.state, agentId, part).recommendations.some(function (item) {
          return item.id === recommendationId;
        })) division = part;
      });
      if (division && C.autonomyMode(S.state, agentId, division) === "autonomous") {
        startTopupPoll();
      }
    }).catch(function (err) {
      S.state.notice = { tone: "warn", title: "Draft blocked", body: err.message || String(err) };
      return reloadCurrentAgent();
    });
  }

  function prepareRecommendationThumbnail(recommendationId) {
    toast("Creating topic thumbnail…");
    return api("/api/cosmos/recommendations/" + encodeURIComponent(recommendationId) + "/thumbnail", {
      method: "POST", body: {}
    }).then(function (data) {
      if (!data || !data.recommendation) throw new Error("Thumbnail generation returned no recommendation.");
      toast("Thumbnail ready — topic can now be selected.");
      return reloadCurrentAgent();
    }).catch(function (err) {
      S.state.notice = { tone: "warn", title: "Thumbnail not ready", body: err.message || String(err) };
      return reloadCurrentAgent();
    });
  }

  function draftRecommendation(recommendationId) {
    var card = findRecommendation(recommendationId);
    if (!card || card.division !== "youtube") {
      return submitDraft(recommendationId, {});
    }
    var profile = C.activeEditorialProfile(S.state) || {};
    var pub = profile.publishing || {};
    var template = C.templateById(S.state, "youtube", C.activeTemplateId(S.state, "youtube"));
    var cardStyleId = C.recommendationStyleId(S.state, card);
    var cardStyleTemplate = C.templateById(S.state, "youtube", cardStyleId);
    var styleName = (cardStyleTemplate && (cardStyleTemplate.video_style || cardStyleTemplate.name)) || "Selected Video Style";
    var styleOptions = C.templatesFor(S.state, "youtube").map(function (tpl) {
      var selected = tpl.id === cardStyleId ? " selected" : "";
      return '<option value="' + attr(tpl.id) + '"' + selected + ">" + esc(tpl.video_style || tpl.name) + "</option>";
    }).join("");
    var longformMin = Number(pub.default_duration_min || (template && template.default_duration_min) || 12);
    var shortsSec = Number(pub.shorts_duration_sec || 60);
    // The topic card's own Duration config leads; the global publishing
    // defaults are only the fallback for legacy cards.
    var cardDuration = C.recommendationDuration(S.state, card);
    if (cardDuration.min) longformMin = Number(cardDuration.min);
    if (cardDuration.sec) shortsSec = Number(cardDuration.sec);
    var preferred = pub.preferred_format === "shorts" ? "shorts" : "longform";
    var profileAspect = ["16:9", "9:16", "1:1", "4:5"].indexOf(pub.aspect_ratio) !== -1
      ? pub.aspect_ratio : "16:9";
    // The format picker makes the canvas relationship explicit. A Short must
    // open as 9:16 even when the channel's long-form default is 16:9.
    var longformAspect = profileAspect === "9:16" ? "16:9" : profileAspect;
    var aspectRatio = preferred === "shorts" ? "9:16" : longformAspect;
    var thumbMode = pub.thumbnail_mode || "strategist_style";
    var body = [
      '<p class="cosmos-modal-note">Choose how <b>' + esc(card.title || "this topic") + '</b> should ship to GENESIS. Thumbnail uses <b>youtube-thumbnail-strategist</b> synced to <b>' + esc(styleName) + '</b>.</p>',
      '<div id="cosmos-modal-error" class="cosmos-error hidden"></div>',
      '<div class="genesis-provider-picker" data-draft-format-picker>',
      '  <label class="genesis-provider-option">',
      '    <input type="radio" name="cosmos-draft-format" value="longform"' + (preferred === "longform" ? " checked" : "") + '>',
      '    <span class="genesis-provider-copy"><b>Longform video</b><em>16:9 · ' + esc(longformMin) + ' min · Full SCRIBE script + thumbnail</em><small>Renders a complete longform video on GENESIS with 0–100% progress.</small></span>',
      '  </label>',
      '  <label class="genesis-provider-option">',
      '    <input type="radio" name="cosmos-draft-format" value="shorts"' + (preferred === "shorts" ? " checked" : "") + '>',
      '    <span class="genesis-provider-copy"><b>YouTube Short (extract from longform)</b><em>9:16 · ' + esc(shortsSec) + 's · Extracted hook &amp; core insight</em><small>Extracts a high-retention vertical Short from the topic\'s longform content.</small></span>',
      '  </label>',
      '  <label class="genesis-provider-option">',
      '    <input type="radio" name="cosmos-draft-format" value="both">',
      '    <span class="genesis-provider-copy"><b>Both (Longform + Short)</b><em>16:9 (' + esc(longformMin) + 'm) + 9:16 (' + esc(shortsSec) + 's)</em><small>Ships the full Longform video and extracts a companion Short from it — both render on GENESIS.</small></span>',
      '  </label>',
      '</div>',
      '<div class="cosmos-field-row" style="margin-top:10px">',
      '  <label class="cosmos-field"><span>Longform duration (min)</span><input type="number" min="1" max="120" data-draft-longform-min value="' + attr(longformMin) + '"></label>',
      '  <label class="cosmos-field"><span>Short preset</span><select data-draft-shorts-sec>' +
        [15, 30, 45, 60].map(function (sec) {
          return '<option value="' + sec + '"' + (shortsSec === sec ? " selected" : "") + ">" + sec + "s</option>";
        }).join("") +
        "</select></label>",
      "</div>",
      '<label class="cosmos-field"><span>Step 1 · Aspect ratio</span><select data-draft-aspect>' +
        ["9:16", "16:9", "1:1", "4:5"].map(function (ratio) {
          return '<option value="' + attr(ratio) + '"' + (aspectRatio === ratio ? " selected" : "") + ">" + esc(ratio) + "</option>";
        }).join("") +
        "</select></label>",
      '<label class="cosmos-field"><span>Video Style for this topic</span><select data-draft-style>' + styleOptions + "</select>" +
      '<button type="button" class="cosmos-btn is-ghost cosmos-style-grid-btn" data-cosmos-style-grid="draft" title="Preview and choose a style visually"><i data-lucide="layout-grid" class="w-3.5 h-3.5"></i> Visual grid</button></label>'
    ].join("\n");
    openModal("Draft to GENESIS", body, "Draft & Render", function () {
      var host = $("cosmos-modal-body");
      var picked = host.querySelector('input[name="cosmos-draft-format"]:checked');
      var format = picked ? picked.value : "longform";
      var minEl = host.querySelector("[data-draft-longform-min]");
      var secEl = host.querySelector("[data-draft-shorts-sec]");
      var aspectEl = host.querySelector("[data-draft-aspect]");
      var styleEl = host.querySelector("[data-draft-style]");
      return submitDraft(recommendationId, {
        format: format,
        duration_min: minEl ? Number(minEl.value || longformMin) : longformMin,
        duration_sec: secEl ? Number(secEl.value || shortsSec) : shortsSec,
        aspect_ratio: aspectEl ? aspectEl.value : aspectRatio,
        thumbnail_mode: thumbMode,
        style_skill_id: styleEl ? styleEl.value : cardStyleId
      });
    });
    var draftModalBody = $("cosmos-modal-body");
    if (draftModalBody) {
      var formatPicker = draftModalBody.querySelector("[data-draft-format-picker]");
      var aspectSelect = draftModalBody.querySelector("[data-draft-aspect]");
      if (formatPicker && aspectSelect) {
        formatPicker.addEventListener("change", function () {
          var selected = draftModalBody.querySelector('input[name="cosmos-draft-format"]:checked');
          var format = selected ? selected.value : "longform";
          aspectSelect.value = format === "shorts" ? "9:16" : longformAspect;
        });
      }
    }
  }

  function startTopupPoll() {
    if (S.topupTimer) clearTimeout(S.topupTimer);
    S.topupTries = 0;
    var tick = function () {
      S.topupTries += 1;
      if (S.topupTries > 30) return; // ~5 minutes, then stop quietly
      reloadCurrentAgent().then(function () {
        var agentId = S.state.activeAgent;
        var full = ["ads", "youtube"].every(function (division) {
          return C.autonomyMode(S.state, agentId, division) !== "autonomous" ||
            C.boardCards(S.state, agentId, division).length >= BOARD_SIZE;
        });
        if (!full) S.topupTimer = setTimeout(tick, 10000);
      });
    };
    S.topupTimer = setTimeout(tick, 10000);
  }



  function validationToTopic(validationId) {
    api("/api/studio/youtube/research/" + encodeURIComponent(validationId) + "/to-topic", { method: "POST" })
      .then(function (data) {
        toast("Validation converted to a topic.");
        S.state.notice = { tone: "ok", title: "Topic created", body: (data.topic && data.topic.title) || "The validation became a backlog topic." };
        return reloadCurrentAgent();
      }).catch(function (err) {
        S.state.notice = { tone: "warn", title: "Conversion failed", body: err.message || String(err) };
        render();
      });
  }

  function deleteValidation(validationId) {
    api("/api/studio/youtube/research/" + encodeURIComponent(validationId), { method: "DELETE" })
      .then(function () {
        toast("Validation deleted.");
        return fetchResearch().then(render);
      }).catch(function (err) {
        S.state.notice = { tone: "warn", title: "Delete failed", body: err.message || String(err) };
        render();
      });
  }

  function openValidationModal() {
    var body = '<p class="cosmos-modal-note">Record an analyst validation. Score each criterion 1–5 with a basis (estimate or sourced); sourced criteria carry a label. Nothing invents platform data.</p>' +
      '<div id="cosmos-modal-error" class="cosmos-error hidden"></div>' +
      '<div class="cosmos-template-form">' +
      cosmosTextField("val_subject", "Subject", "", true) +
      cosmosTextField("val_pillar", "Pillar", "") +
      '<div class="cosmos-field-row">' +
      cosmosNumberField("val_rpm", "RPM potential (1-5)", 3) +
      cosmosNumberField("val_demand", "Proven demand (1-5)", 3) +
      "</div>" +
      '<div class="cosmos-field-row">' +
      cosmosNumberField("val_geo", "Geographic audience (1-5)", 3) +
      cosmosNumberField("val_sustain", "Sustainability (1-5)", 3) +
      cosmosNumberField("val_gap", "Content gap (1-5)", 3) +
      "</div>" +
      '<label class="cosmos-field"><span>Summary</span><textarea rows="2" data-product-field="val_summary"></textarea></label>' +
      "</div>";
    openModal("Record niche validation", body, "Save validation", function () {
      var host = $("cosmos-modal-body");
      var read = function (name) {
        var el = host.querySelector('[data-product-field="' + name + '"]');
        return el ? el.value.trim() : "";
      };
      var num = function (name) {
        var el = host.querySelector('[data-product-field="' + name + '"]');
        return Math.max(1, Math.min(5, Number(el && el.value) || 3));
      };
      var payload = {
        subject: read("val_subject"),
        pillar: read("val_pillar"),
        summary: read("val_summary"),
        criteria: [
          { id: "rpm_potential", score: num("val_rpm") },
          { id: "proven_demand", score: num("val_demand") },
          { id: "geographic_audience", score: num("val_geo") },
          { id: "content_sustainability", score: num("val_sustain") },
          { id: "content_gap", score: num("val_gap") }
        ]
      };
      return api("/api/studio/youtube/research", { method: "POST", body: payload }).then(function () {
        toast("Validation saved.");
        S.state.notice = { tone: "ok", title: "Validation saved", body: "Scores are analyst estimates — sources stay attached to the record." };
        return reloadCurrentAgent();
      });
    });
  }

  function openCompetitorModal() {
    var body = '<p class="cosmos-modal-note">Track a competitor channel. Observations you record are tagged per-entry as observed or assumed.</p>' +
      '<div id="cosmos-modal-error" class="cosmos-error hidden"></div>' +
      '<div class="cosmos-template-form">' +
      cosmosTextField("comp_name", "Name", "", true) +
      cosmosTextField("comp_url", "URL", "") +
      cosmosTextField("comp_positioning", "Positioning", "") +
      "</div>";
    openModal("Add competitor", body, "Add competitor", function () {
      var host = $("cosmos-modal-body");
      var read = function (name) {
        var el = host.querySelector('[data-product-field="' + name + '"]');
        return el ? el.value.trim() : "";
      };
      return api("/api/studio/youtube/competitors", {
        method: "POST",
        body: { name: read("comp_name"), url: read("comp_url"), positioning: read("comp_positioning") }
      }).then(function () {
        toast("Competitor added.");
        return fetchResearch().then(render);
      });
    });
  }

  function addObservation(competitorId, note) {
    if (!note) {
      toast("Write the observation first.", "warn");
      return;
    }
    api("/api/studio/youtube/competitors/" + encodeURIComponent(competitorId) + "/observations", {
      method: "POST", body: { note: note, basis: "observed" }
    }).then(function () {
      toast("Observation recorded.");
      return fetchResearch().then(render);
    }).catch(function (err) {
      S.state.notice = { tone: "warn", title: "Observation failed", body: err.message || String(err) };
      render();
    });
  }


  function setRecommendationStyle(recommendationId, styleSkillId) {
    if (!styleSkillId) return;
    return api("/api/cosmos/recommendations/" + encodeURIComponent(recommendationId) + "/style", {
      method: "POST", body: { style_skill_id: styleSkillId }
    }).then(function (data) {
      var updated = (data && data.recommendation) || null;
      var label = (updated && updated.payload && updated.payload.video_style) ||
        C.recommendationStyleLabel(S.state, styleSkillId);
      C.applyRecommendationStyle(S.state, recommendationId,
        (updated && updated.style_skill_id) || styleSkillId, label);
      toast("Topic video style updated.");
      render();
    }).catch(function (err) {
      S.state.notice = { tone: "warn", title: "Video style not updated", body: err.message || String(err) };
      return reloadCurrentAgent();
    });
  }

  function setRecommendationDuration(recommendationId, preset) {
    var value = String(preset || "");
    var body = {};
    if (value.slice(-1) === "s") body.duration_sec = parseInt(value, 10);
    else if (value.slice(-1) === "m") body.duration_min = parseInt(value, 10);
    if (!body.duration_sec && !body.duration_min) return;
    return api("/api/cosmos/recommendations/" + encodeURIComponent(recommendationId) + "/duration", {
      method: "POST", body: body
    }).then(function (data) {
      var updated = (data && data.recommendation) || {};
      C.applyRecommendationDuration(S.state, recommendationId,
        updated.target_duration_min, updated.target_duration_sec);
      toast("Topic duration updated.");
      render();
    }).catch(function (err) {
      S.state.notice = { tone: "warn", title: "Duration not updated", body: err.message || String(err) };
      return reloadCurrentAgent();
    });
  }

  function setActiveTemplate(division, templateId) {
    api("/api/cosmos/config/active", {
      method: "POST", body: { domain: division, template_id: templateId }
    }).then(function () {
      if (division === "ads") {
        S.state.config.activeAdsTemplateId = templateId;
        toast("Active template updated.");
      } else {
        S.state.config.activeYoutubeTemplateId = templateId;
        var label = C.recommendationStyleLabel(S.state, templateId);
        C.syncYoutubeRecommendationStyles(S.state, templateId, label);
        (S.state.config.channels || []).forEach(function (channel) {
          if (channel.id === S.state.config.activeYoutubeChannelId) channel.style_template_id = templateId;
        });
        toast("Video style updated — all recommended topics synchronized.");
      }
      render();
    }).catch(function (err) {
      S.state.error = err.message || String(err);
      render();
    });
  }

  function saveYoutubeProductionConfig(patch) {
    api("/api/cosmos/config/youtube/production", {
      method: "POST", body: patch || {}
    }).then(function (data) {
      if (data && data.channel) {
        S.state.config.channels = (S.state.config.channels || []).map(function (ch) {
          return ch.id === data.channel.id ? data.channel : ch;
        });
      }
      // Global Duration switch → every active recommended topic follows it
      // in loaded state (the backend persists the same sync).
      var synced = false;
      if (patch && patch.duration_preset) {
        var publishing = (data && data.publishing) || ((data && data.channel || {}).publishing) || {};
        var shorts = publishing.preferred_format === "shorts";
        C.syncYoutubeRecommendationDurations(
          S.state,
          shorts ? null : publishing.default_duration_min,
          shorts ? publishing.shorts_duration_sec : null);
        synced = true;
      }
      toast(synced ? "Duration updated — all recommended topics synchronized." : "Andromeda YouTube config saved.");
      render();
    }).catch(function (err) {
      S.state.error = err.message || String(err);
      render();
    });
  }

  function setActiveChannel(channelId) {
    api("/api/cosmos/config/active", {
      method: "POST", body: { channel_id: channelId }
    }).then(function (data) {
      S.state.config.activeYoutubeChannelId =
        (data && data.active_youtube_channel_id) || channelId;
      toast("Active editorial profile updated — recommendations synchronized.");
      // Recommendations are profile-scoped: reload the board for the new
      // profile instead of leaving the previous profile's cards on screen.
      return reloadCurrentAgent();
    }).catch(function (err) {
      S.state.error = err.message || String(err);
      render();
    });
  }

  // -----------------------------------------------------------------------
  // Events
  // -----------------------------------------------------------------------
  function bind() {
    var tabs = $("cosmos-agent-tabs");
    if (tabs) {
      tabs.addEventListener("click", function (event) {
        var button = event.target.closest("[data-cosmos-agent]");
        if (button) selectAgent(button.getAttribute("data-cosmos-agent"));
      });
    }

    var refreshBtn = $("cosmos-refresh");
    if (refreshBtn) refreshBtn.addEventListener("click", function () { refresh({ keepAgent: true }); });

    var host = $("cosmos-agent");
    if (host) {
      host.addEventListener("input", function (event) {
        var field = event.target.getAttribute("data-cosmos-field");
        if (!field) return;
        var division = event.target.closest("[data-division]").getAttribute("data-division");
        if (field === "task") C.setTask(S.state, S.state.activeAgent, division, event.target.value);
        if (field === "notes") C.setNotes(S.state, S.state.activeAgent, division, event.target.value);
      });

      host.addEventListener("change", function (event) {
        var configSelect = event.target.getAttribute("data-cosmos-config");
        if (configSelect) return setActiveTemplate(configSelect, event.target.value);
        var recStyleId = event.target.getAttribute("data-cosmos-rec-style");
        if (recStyleId) return setRecommendationStyle(recStyleId, event.target.value);
        var recDurationId = event.target.getAttribute("data-cosmos-rec-duration");
        if (recDurationId) return setRecommendationDuration(recDurationId, event.target.value);
        var candDurationId = event.target.getAttribute("data-cosmos-cand-duration");
        if (candDurationId) return setCandidateCreative(candDurationId, { duration_seconds: parseInt(event.target.value, 10) || null });
        if (event.target.hasAttribute("data-cosmos-channel")) return setActiveChannel(event.target.value);
        if (event.target.hasAttribute("data-cosmos-duration")) {
          return saveYoutubeProductionConfig({ duration_preset: event.target.value });
        }
        if (event.target.hasAttribute("data-cosmos-thumbnail")) {
          return saveYoutubeProductionConfig({ thumbnail_mode: event.target.value });
        }
        if (event.target.hasAttribute("data-cosmos-aspect")) {
          return saveYoutubeProductionConfig({ aspect_ratio: event.target.value });
        }
        // Product category filter (agent-recommended candidate cards).
        if (event.target.id === "cosmos-craft-candcat") {
          S.candidateCategory = event.target.value || "";
          return applyCategoryFilter();
        }
      });

      host.addEventListener("input", function (event) {
        if (event.target.hasAttribute("data-cosmos-llm-search")) {
          // Re-filter the open model menu in place so the input keeps focus.
          var division = event.target.closest("[data-cosmos-llm-row]");
          if (!division) return;
          var div = division.getAttribute("data-cosmos-llm-row");
          var selection = llmSelectionFor(div);
          renderLLMModelOptions(div, selection.agent_id);
          return;
        }
      });

      host.addEventListener("click", function (event) {
        var button = event.target.closest("button");
        if (!button) return;
        var llmToggle = button.getAttribute("data-cosmos-llm-toggle");
        if (llmToggle) {
          var llmRow = button.closest("[data-cosmos-llm-row]");
          return toggleLLMMenu(llmRow ? llmRow.getAttribute("data-cosmos-llm-row") : null, llmToggle);
        }
        var llmAgent = button.getAttribute("data-cosmos-llm-agent");
        if (llmAgent) {
          var agentRow = button.closest("[data-cosmos-llm-row]");
          var agentDiv = agentRow ? agentRow.getAttribute("data-cosmos-llm-row") : null;
          var current = llmSelectionFor(agentDiv);
          if (!agentDiv || llmAgent === current.agent_id) { closeLLMMenus(); return; }
          return configureDivisionLLM(agentDiv, { agent_id: llmAgent, model: "" });
        }
        var llmModel = button.getAttribute("data-cosmos-llm-model");
        if (llmModel) {
          var modelRow = button.closest("[data-cosmos-llm-row]");
          var modelDiv = modelRow ? modelRow.getAttribute("data-cosmos-llm-row") : null;
          var modelSel = llmSelectionFor(modelDiv);
          if (!modelDiv || llmModel === modelSel.model) { closeLLMMenus(); return; }
          return configureDivisionLLM(modelDiv, { agent_id: modelSel.agent_id, model: llmModel });
        }
        var llmProvider = button.getAttribute("data-cosmos-llm-provider");
        if (llmProvider) {
          var providerRow = button.closest("[data-cosmos-llm-row]");
          var providerDiv = providerRow ? providerRow.getAttribute("data-cosmos-llm-row") : null;
          var key = providerDiv + ":" + llmProvider;
          S.llmExpanded[key] = !(S.llmExpanded[key] !== undefined ? S.llmExpanded[key] : true);
          var providerSel = llmSelectionFor(providerDiv);
          renderLLMModelOptions(providerDiv, providerSel.agent_id);
          return;
        }
        if (button.hasAttribute("data-cosmos-llm-refresh")) {
          var refreshRow = button.closest("[data-cosmos-llm-row]");
          var refreshDiv = refreshRow ? refreshRow.getAttribute("data-cosmos-llm-row") : null;
          var refreshSel = llmSelectionFor(refreshDiv);
          if (!refreshSel.agent_id) return;
          var options = llmRowEl(refreshDiv, '[data-cosmos-llm-options="model"]');
          if (options) options.innerHTML = '<div class="cosmos-llm-empty">Loading models…</div>';
          return loadLLMModels(refreshSel.agent_id, true);
        }
        var run = button.getAttribute("data-cosmos-run");
        if (run) return execute(run);
        var nicheExplore = button.getAttribute("data-cosmos-niche-explore");
        if (nicheExplore) return execute(nicheExplore, { exploreNiche: true });
        var catSearch = button.getAttribute("data-cosmos-cat-search");
        if (catSearch) return searchCategory(catSearch);
        var edit = button.getAttribute("data-cosmos-edit-template");
        if (edit) return openTemplateEditor(edit);
        if (button.hasAttribute("data-cosmos-clone-style")) return openStyleCloneModal();
        // Autonomy mode toggle (Autonomous default / Override expands prompt).
        var modeButton = button.getAttribute("data-cosmos-mode");
        if (modeButton) return setAutonomyMode(button.getAttribute("data-cosmos-division"), modeButton);
        if (button.hasAttribute("data-cosmos-platform-shopee")) return openShopeeModal();
        if (button.hasAttribute("data-cosmos-profile-new")) return openEditorialProfileModal(null);
        var profileEdit = button.getAttribute("data-cosmos-profile-edit");
        if (profileEdit) return openEditorialProfileModal(profileEdit);
        if (button.hasAttribute("data-cosmos-channel-switch")) return openSwitchChannelModal();
        if (button.hasAttribute("data-cosmos-channel-register")) return openChannelRegisterModal();
        if (button.hasAttribute("data-cosmos-youtube-link")) return openSwitchChannelModal();
        var preset = button.getAttribute("data-cosmos-preset");
        if (preset) {
          S.presetChoice = S.presetChoice === preset ? null : preset;
          var chips = button.closest(".cosmos-preset-chips");
          if (chips) {
            Array.prototype.forEach.call(chips.querySelectorAll(".cosmos-preset"), function (chip) {
              chip.classList.toggle("is-active", chip.getAttribute("data-cosmos-preset") === S.presetChoice);
            });
          }
          return;
        }
        var validationTopic = button.getAttribute("data-cosmos-validation-topic");
        if (validationTopic) return validationToTopic(validationTopic);
        var validationDelete = button.getAttribute("data-cosmos-validation-delete");
        if (validationDelete) return deleteValidation(validationDelete);
        if (button.hasAttribute("data-cosmos-add-validation")) return openValidationModal();
        var observe = button.getAttribute("data-cosmos-competitor-observe");
        if (observe) {
          var input = host.querySelector('[data-cosmos-observation-input="' + observe + '"]');
          return addObservation(observe, input ? input.value.trim() : "");
        }
        if (button.hasAttribute("data-cosmos-add-competitor")) return openCompetitorModal();
        var adsFormats = button.getAttribute("data-cosmos-adsformats");
        if (adsFormats) {
          if (window.CosmosAdsCraft) CosmosAdsCraft.openFormatPopover({ candidateId: adsFormats });
          return;
        }
        var action = button.getAttribute("data-cosmos-action");
        if (!action) return;
        var id = button.getAttribute("data-cosmos-id");
        if (action === "draft") return draftRecommendation(id);
        if (action === "thumbnail") return prepareRecommendationThumbnail(id);
        if (action === "info") return openInfoModal(id);
        if (action === "refine") return openRefineModal(id);
        if (action === "affiliate") return openAffiliateModal(id);
        if (action === "reject") return openRejectModal(id);
        if (action === "produce") return produceCandidate(id);
      });
    }

    var modal = $("cosmos-modal");
    if (modal) {
      modal.addEventListener("click", function (event) {
        if (event.target === modal) closeModal();
        // Formats entry point inside the Details modal (candidate cards):
        // opens the Format Library popover for that candidate.
        var formatsButton = event.target.closest("[data-cosmos-adsformats]");
        if (formatsButton && window.CosmosAdsCraft) {
          closeModal();
          CosmosAdsCraft.openFormatPopover({ candidateId: formatsButton.getAttribute("data-cosmos-adsformats") });
        }
      });
      var close = $("cosmos-modal-close");
      var cancel = $("cosmos-modal-cancel");
      var submit = $("cosmos-modal-submit");
      if (close) close.addEventListener("click", closeModal);
      if (cancel) cancel.addEventListener("click", closeModal);
      if (submit) submit.addEventListener("click", runModalSubmit);
    }
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        if (S.llmOpenMenu) closeLLMMenus();
        closeModal();
      }
    });

    // Visual style grid is available from the global config, draft modal and
    // every recommendation card. Delegation keeps dynamically rebuilt cards
    // wired without re-binding each control.
    document.addEventListener("click", function (event) {
      var button = event.target.closest ? event.target.closest("[data-cosmos-style-grid]") : null;
      if (!button) return;
      event.preventDefault();
      openStyleGridPicker(button.getAttribute("data-cosmos-style-grid") || "global");
    });

    // Click outside an open division dropdown closes it.
    document.addEventListener("click", function (event) {
      if (!S.llmOpenMenu) return;
      if (event.target.closest(".cosmos-llm-field")) return;
      closeLLMMenus();
    });

    window.addEventListener("hashchange", function () {
      var route = C.parseHash(window.location.hash);
      if (route.view !== "cosmos") return;
      var view = $("cosmos-view");
      if (view && view.classList.contains("hidden") && window.switchMainView) {
        // A pasted #cosmos/<agent> link should open COSMOS from any view.
        window.switchMainView("cosmos");
        return;
      }
      if (route.agent && route.agent !== S.state.activeAgent) selectAgent(route.agent);
    });
  }

  function init() {
    if (S.initialized) return;
    S.initialized = true;
    bind();
    refresh();
  }

  window.Cosmos = {
    init: init,
    // switchMainView may call refresh before this module's own DOMContentLoaded
    // listener runs; init() is idempotent, so bind once and load once.
    refresh: function () {
      if (!S.initialized) {
        init();
        return Promise.resolve();
      }
      return refresh();
    },
    selectAgent: selectAgent,
    state: function () { return S.state; },
    // Shared modal + toast surface (used by the GENESIS module too).
    toast: toast,
    openModal: openModal,
    closeModal: closeModal
  };

  // Initialization is lazy: app.js calls window.Cosmos.refresh() when the
  // COSMOS view actually becomes active. Eagerly loading at script-eval time
  // fetched overview + channels + the active agent even when the user landed
  // on another view (and double-fetched at boot when COSMOS was active).
})();
