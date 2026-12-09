/* =====================================================================
   STUDIO · Ads Studio — five-step production workflow (Collart-style)

     1 Model           — preset / upload / generate (Prompt 1)
     2 Product/Props   — uploads + product sheet (Prompt 2)        [optional]
     3 Dressing        — model wears the product/props (Prompt 3)  [optional]
     4 Reference Video — motion clip or storyboard prompt box      [optional]
     5 Production      — final prompt + template dropdowns + result

   Every step is skippable when an earlier step already provides what the
   next one needs. Uploaded and generated images are saved to Preset
   Images automatically after 1 minute. Preset Video stays the default
   preview page; the backend owns validation and prompt composition.
   ===================================================================== */
(function () {
  "use strict";

  var MAX_BYTES = 25 * 1024 * 1024;
  var POLL_MS = 3000;
  var STEP_COUNT = 5;
  var AUTOSAVE_MS = 60 * 1000; // uploads/generated media auto-save after 1 minute

  var PROMPT_1 = "use the attached image to create a character sheet, grey background, 9:16. " +
    "Do not modify the skin tone and original facial features.";
  var PROMPT_2 = "use the attached images to create product sheet";
  var PROMPT_3 = "step 1 model dress/wear like step 2.";

  var S = {
    initialized: false,
    loading: false,
    submitting: false,
    uploading: 0,
    config: null,
    providerId: "higgsfield",
    configured: false,
    token: null,
    step: 1,

    /* Step 1 · Model */
    modelTab: "preset",
    filters: { engine: "", type: "", style: "", model: "" },
    modelFilter: "",
    modelId: "",
    model: { url: "", name: "" },
    modelPresetId: "",
    modelLibrary: { custom: [], hidden: [] },
    libraryLoaded: false,
    libraryLoading: null,
    createRef: { url: "", name: "" },
    creating: false,
    createJob: null,
    createResults: [],
    imageModels: null,
    modelDetailCache: {},
    menuKey: null,

    /* Step 2 · Product/Props */
    productUploads: [],
    productResults: [],
    productSelected: [],
    productCreating: false,

    /* Step 3 · Dressing */
    dressingResults: [],
    dressed: { url: "", name: "" },
    dressingCreating: false,

    /* Step 4 · Reference Video */
    reference: { url: "", name: "", duration: 0 },
    presetId: "",
    refSkipped: false,

    /* Step 5 · Production */
    envTemplate: "",
    videoTemplate: "",
    job: null,
    duplicate: false,
    pollTimer: null,

    assetsTab: "creations",
    assetTag: "all",
    assetsLoading: false,
    assetsItems: { output: [], input: [] },
    /* Assets page selection state. `assetSelection` is the per-card
       checkbox map (session only); `assetHighlights` is the star/flag map
       persisted to localStorage so highlights survive reloads. Delete
       removes the union of both. */
    assetSelection: {},
    assetHighlights: {},
    assetSort: "newest",
    assetsDeleting: false,
    pendingSaves: {},
    credentialProblem: false,
    freeModels: null,
    freeModelsLoading: null,
    registry: null,
    genCatalog: null,
    registryLoading: null,
    gen: {
      "1": { provider: "auto", model: "auto" },
      "2": { provider: "auto", model: "auto" },
      "3": { provider: "auto", model: "auto" },
      "5": { provider: "auto", model: "veo-3.0-fast-generate-001" }
    },
    uploadCache: {},
    /* Runtime row (Agent · Model, shared by the Create and Generate tabs):
       zone A = the agent's own provider + integrated custom providers
       (agent work), zone B = the generation engines (rendering). */
    runtimeExpanded: {},
    runtimeQuery: "",
    agentModels: null,
    agentModelsFor: null,
    agentProviders: [],
    agentModelsLoading: null,
    agentExpanded: {},
    modelPending: null,
    referencePending: null,
    createRefPending: null
  };

  function $(id) { return document.getElementById(id); }

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) {
      return { "\x26": "\x26amp;", "<": "\x26lt;", ">": "\x26gt;", '"': "\x26quot;", "'": "\x26#39;" }[c];
    });
  }

  function icons() {
    if (window.lucide && window.lucide.createIcons) {
      try { window.lucide.createIcons(); } catch (err) { /* no-op */ }
    }
  }

  function toast(message) {
    if (window.Studio && window.Studio.toast) window.Studio.toast(message);
  }

  /* ------------------------------------------------------------------ */
  /* Asset highlight persistence (localStorage, best effort)             */
  /* ------------------------------------------------------------------ */
  var HIGHLIGHTS_KEY = "dennis.studio.ads.assets.highlights";

  function loadHighlights() {
    try {
      var raw = window.localStorage.getItem(HIGHLIGHTS_KEY);
      var parsed = raw ? JSON.parse(raw) : null;
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        S.assetHighlights = parsed;
      }
    } catch (err) { /* private mode or corrupted store — start clean */ }
  }

  function saveHighlights() {
    try {
      window.localStorage.setItem(HIGHLIGHTS_KEY, JSON.stringify(S.assetHighlights));
    } catch (err) { /* persistence is best effort */ }
  }

  function api(path, options) {
    var opts = options ? Object.assign({}, options) : {};
    if (opts.body && typeof opts.body !== "string") {
      opts.body = JSON.stringify(opts.body);
      opts.headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    }
    return fetch(path, opts).then(function (response) {
      return response.text().then(function (text) {
        var data = {};
        if (text) {
          try { data = JSON.parse(text); } catch (err) { data = { error: text }; }
        }
        if (!response.ok) {
          var problem = new Error(data.message || data.error || ("HTTP " + response.status));
          problem.code = data.code || "http_error";
          problem.status = response.status;
          throw problem;
        }
        return data;
      });
    });
  }

  function currentProvider() {
    if (window.Studio && window.Studio.providerId) {
      var id = window.Studio.providerId();
      if (id) return id;
    }
    return S.providerId || "higgsfield";
  }

  /* ------------------------------------------------------------------ */
  /* Credential error handling (raw engine error text is cryptic)         */
  /* ------------------------------------------------------------------ */

  function isAuthError(err) {
    var code = String((err && err.code) || "");
    var text = String((err && err.message) || "");
    return code === "authentication_failed" || code === "credentials_error" ||
      code === "invalid_key" || code === "missing_key" ||
      /invalid credential|invalid credentials|unauthorized|authentication failed|rejected the key/i.test(text);
  }

  function flagCredentialProblem() {
    S.credentialProblem = true;
    var hint = $("fashion-setup-hint");
    if (hint) hint.classList.remove("hidden");
    var text = $("fashion-setup-hint-text");
    if (text) {
      text.textContent = "Google AI rejected your key. Open Provider Setup, re-save your free Google AI key, then press Test to verify.";
    }
    renderStatus();
  }

  function clearCredentialProblem() {
    if (!S.credentialProblem) return;
    S.credentialProblem = false;
    var text = $("fashion-setup-hint-text");
    if (text) {
      text.textContent = "Images already run on free credits (no key). Add a free Google AI key in Provider Setup to edit your uploads and to generate video (Veo).";
    }
    syncUI();
  }

  function friendlyError(err) {
    var text = String((err && err.message) || "Something went wrong.");
    var code = String((err && err.code) || "");
    if (code === "missing_key") {
      flagCredentialProblem();
      return "Add your free Google AI key in Provider Setup to use this engine (get one at aistudio.google.com — it's free). " + text;
    }
    if (code === "invalid_key" || isAuthError(err)) {
      flagCredentialProblem();
      return "Google AI rejected the key (" + text + "). Open Provider Setup, re-save your free key, then press Test to verify.";
    }
    return text;
  }

  /* ------------------------------------------------------------------ */
  /* Free engines (Pollinations + Google AI) — no paid provider keys      */
  /* ------------------------------------------------------------------ */
  function ensureFreeModels(force) {
    if (S.freeModels && !force) return Promise.resolve(S.freeModels);
    if (S.freeModelsLoading) return S.freeModelsLoading;
    S.freeModelsLoading = api("/api/studio/free/models").then(function (caps) {
      S.freeModels = caps || { google: false, image_engines: [], video_engines: [] };
      var gen5 = genEntry("5");
      if (!gen5.model || !(S.freeModels.video_engines || []).some(function (e) { return e.id === gen5.model; })) {
        S.modelId = ((S.freeModels.video_engines || [])[0] || {}).id || "";
        gen5.model = S.modelId;
      } else {
        S.modelId = gen5.model;
      }
      applyModelDefaults(true);
      renderGenSelects();
      syncUI();
    }).catch(function (err) {
      toast(friendlyError(err));
    }).then(function () {
      S.freeModelsLoading = null;
    });
    return S.freeModelsLoading;
  }

  /* ------------------------------------------------------------------ */
  /* Provider registry + classified model catalog (per-step dropdowns)   */
  /* ------------------------------------------------------------------ */
  function ensureRegistry(force) {
    if (S.registry && S.genCatalog && !force) return Promise.resolve();
    if (S.registryLoading) return S.registryLoading;
    S.registryLoading = Promise.all([
      api("/api/studio/registry"),
      api("/api/studio/generation/catalog")
    ]).then(function (results) {
      S.registry = results[0] || { providers: [] };
      S.genCatalog = results[1] || { providers: {} };
      renderGenSelects();
      renderStatus();
    }).catch(function () {
      /* The registry is optional; free engines still work. */
    }).then(function () {
      S.registryLoading = null;
    });
    return S.registryLoading;
  }

  function refreshRegistry() {
    return ensureRegistry(true);
  }

  function genKind(step) {
    return String(step) === "5" ? "video" : "image";
  }

  function genEntry(step) {
    return S.gen[String(step)] || { provider: "auto", model: "auto" };
  }

  function genCatalogModels(provider, kind) {
    if (!S.genCatalog || !S.genCatalog.providers) return [];
    var entry = S.genCatalog.providers[provider];
    return (entry && entry[kind]) || [];
  }

  function genModelNeeds(provider, kind, modelId) {
    var models = genCatalogModels(provider, kind);
    for (var i = 0; i < models.length; i += 1) {
      if (models[i].id === modelId) return models[i].needs || "prompt";
    }
    return "prompt";
  }

  function providerConnected(providerId) {
    if (!S.registry || !S.registry.providers) return providerId === "auto";
    for (var i = 0; i < S.registry.providers.length; i += 1) {
      if (S.registry.providers[i].id === providerId) return !!S.registry.providers[i].connected;
    }
    return false;
  }

  function renderGenSelects() {
    var steps = ["1", "2", "3", "5"];
    var providers = (S.registry && S.registry.providers) || [];
    steps.forEach(function (step) {
      var kind = genKind(step);
      var gen = genEntry(step);
      var providerSel = $("fashion-gen-provider-" + step);
      var modelSel = $("fashion-gen-model-" + step);
      if (providerSel) {
        providerSel.innerHTML = providers.filter(function (p) {
          if (!p.adapter) return false;
          if (p.id === "auto") return true;
          if (!p.connected) return false;
          return genCatalogModels(p.id, kind).length > 0;
        }).map(function (p) {
          var label = p.label || p.id;
          if (p.id !== "auto" && genCatalogModels(p.id, kind).length === 0) {
            label += " (no " + kind + " models)";
          }
          return '<option value="' + esc(p.id) + '">' + esc(label) + "</option>";
        }).join("");
        if (providers.some(function (p) { return p.id === gen.provider; }) &&
            providerSel.querySelector('option[value="' + gen.provider + '"]')) {
          providerSel.value = gen.provider;
        } else {
          providerSel.value = "auto";
          gen.provider = "auto";
        }
      }
      if (modelSel) {
        modelSel.innerHTML = genModelOptionsHtml(gen.provider, kind);
        var models = genCatalogModels(gen.provider, kind);
        var has = models.some(function (m) { return m.id === gen.model; });
        if (!has && models.length) {
          gen.model = models[0].id;
        }
        if (gen.model) modelSel.value = gen.model;
      }
    });
    renderRuntimeRail();
  }

  /* ------------------------------------------------------------------ */
  /* Shared runtime row (Agent · Model — provider folded into the menu)  */
  /* ------------------------------------------------------------------ */
  function runtimeGenStep() {
    /* Step 4 is a reference clip; the video model it feeds lives in Step 5. */
    return S.step === 4 ? "5" : String(S.step);
  }

  function runtimeProviders(kind) {
    return ((S.registry && S.registry.providers) || []).filter(function (p) {
      if (!p.adapter) return false;
      if (p.id === "auto") return true;
      if (!p.connected) return false;
      return genCatalogModels(p.id, kind).length > 0;
    });
  }

  function runtimeProviderLabel(providerId) {
    var providers = (S.registry && S.registry.providers) || [];
    var provider = providers.filter(function (p) { return p.id === providerId; })[0];
    return provider ? (provider.label || provider.id) : (providerId || "Default");
  }

  function runtimeModelLabel(providerId, kind, modelId) {
    var models = genCatalogModels(providerId, kind);
    var model = models.filter(function (m) { return m.id === modelId; })[0];
    return model ? (model.label || model.id) : (modelId || "—");
  }

  function closeRuntimeMenus() {
    ["fashion-runtime-agent-menu", "fashion-runtime-model-menu",
      "adc-agent-menu", "adc-model-menu"].forEach(function (id) {
      var menu = $(id);
      if (menu) menu.classList.add("hidden");
    });
  }

  function toggleRuntimeMenu(menuId) {
    var menu = $(menuId);
    if (!menu) return;
    var willOpen = menu.classList.contains("hidden");
    closeRuntimeMenus();
    if (!willOpen) return;
    menu.classList.remove("hidden");
    if (menuId.indexOf("-model-menu") !== -1) {
      ensureRegistry();   // generation engine catalog
      loadAgentModels();  // agent's own models + custom providers
      var search = $(menuId.replace(/-menu$/, "-search"));
      if (search) window.setTimeout(function () { search.focus(); }, 0);
    }
  }

  /* The Agent menu mirrors the Workspace roster: available agents ready,
   * detected-but-not-integrated agents amber, missing agents grey. */
  function renderRuntimeAgent() {
    var roster = (window.Studio && window.Studio.agents) ? window.Studio.agents() : [];
    var activeId = (window.Studio && window.Studio.agentId) ? window.Studio.agentId() : "";
    var active = roster.filter(function (agent) { return agent.id === activeId; })[0];
    RUNTIME_ROWS.forEach(function (prefix) {
      var btn = $(prefix + "-agent-btn");
      var label = $(prefix + "-agent-label");
      if (label) label.textContent = "Agent: " + (active ? (active.name || active.id) : "—");
      if (btn) btn.disabled = !roster.length;
    });
    var html;
    if (!roster.length) {
      html = '<div class="fashion-runtime-empty">No agents detected.</div>';
    } else {
      html = roster.map(function (agent) {
        var off = agent.available === false;
        var detected = !off && agent.registered === false;
        var dot = off ? "#475569" : detected ? "#f59e0b" : "#22c55e";
        var meta = off ? (agent.reason || "unavailable")
          : detected ? "detected · setup"
          : (agent.provider || "");
        return '<button type="button" class="ws-menu-item' + (agent.id === activeId ? " ws-menu-item-active" : "") +
          (off ? " ws-menu-item-disabled" : "") + '" data-runtime-agent="' + esc(agent.id) + '"' +
          (off ? " disabled" : "") + '>' +
          '<span class="ws-agent-dot" style="background:' + dot + '"></span>' +
          '<span class="flex-1 min-w-0 text-left truncate">' + esc(agent.name || agent.id) + '</span>' +
          '<span class="text-[9.5px] text-slate-500 shrink-0 truncate max-w-[45%]">' + esc(meta) + '</span>' +
          '</button>';
      }).join("");
    }
    ["fashion-runtime-agent-options", "adc-agent-options"].forEach(function (hostId) {
      var host = $(hostId);
      if (host) host.innerHTML = html;
    });
    icons();
  }

  function runtimeModelRow(providerId, kind, model) {
    var gen = genEntry(runtimeGenStep());
    var active = providerId === gen.provider && model.id === gen.model;
    return '<button type="button" class="ws-menu-item' + (active ? " ws-menu-item-active" : "") + '"' +
      ' data-runtime-model="' + esc(model.id) + '" data-runtime-provider="' + esc(providerId) + '">' +
      '<span class="flex-1 min-w-0 text-left">' +
        '<span class="block truncate">' + esc(model.label || model.id) + '</span>' +
        '<span class="block text-[9.5px] text-slate-500 truncate">' +
          esc(model.mode_label || model.mode || "") +
        '</span>' +
      '</span>' +
      '</button>';
  }

  /* The Model menu groups every connected provider's models for the step's
   * kind (image/video). Picking a model inside a group selects that group's
   * provider too — there is no separate Provider control. */
  /* One Model menu, two zones: the agent's own provider + integrated
     custom providers lead (agent work), the generation engines follow
     (rendering) — the Workspace arrangement, extended with the engines
     that actually run the image/video jobs. */
  function runtimeGroupHead(toggleAttr, groupId, label, count, connected, open) {
    return '<button type="button" class="model-provider-group-head" ' + toggleAttr + '="' + esc(groupId) + '"' +
        ' aria-expanded="' + (open ? "true" : "false") + '">' +
        '<span class="ws-agent-dot" style="background:' + (connected ? "#22c55e" : "#475569") + '"></span>' +
        '<span class="flex-1 min-w-0 truncate">' + esc(label) + '</span>' +
        '<span class="model-provider-group-count">' + esc(count) + '</span>' +
        '<i data-lucide="chevron-down" class="model-provider-group-caret w-3 h-3"></i>' +
      '</button>';
  }

  function runtimeSectionTitle(text) {
    return '<div class="fashion-runtime-section">' + esc(text) + '</div>';
  }

  function renderRuntimeModelOptions() {
    var hosts = ["fashion-runtime-model-options", "adc-model-options"];
    var genStep = runtimeGenStep();
    var kind = genKind(genStep);
    var gen = genEntry(genStep);
    var providers = runtimeProviders(kind);
    var terms = (S.runtimeQuery || "").toLowerCase().trim().split(/\s+/).filter(Boolean);
    var agent = runtimeAgent();

    var agentModels = S.agentModels || [];
    var agentLoading = S.agentModelsLoading && S.agentModelsFor === runtimeAgentId();
    var agentGroups = agentModels.length ? agentModelGroups(terms) : [];
    var zoneAHtml = "";
    if (agentLoading) {
      zoneAHtml = '<div class="fashion-runtime-empty">Loading agent models…</div>';
    } else if (!agentModels.length) {
      zoneAHtml = '<div class="fashion-runtime-empty">' +
        (runtimeAgentId()
          ? "No agent models reported — integrated custom providers appear here once connected."
          : "Select an agent to see its models.") + '</div>';
    } else if (!agentGroups.length) {
      zoneAHtml = ""; // searching: no agent model matches
    } else {
      zoneAHtml = agentGroups.map(function (group) {
        var remembered = S.agentExpanded[group.id];
        var open = terms.length ? true : (remembered === undefined ? group.id === agentPreferredProvider() : remembered);
        var count = terms.length && group.models.length !== group.total
          ? group.models.length + " / " + group.total + " models"
          : group.total + (group.total === 1 ? " model" : " models");
        var stored = storedAgentModel();
        var body = group.models.map(function (model) {
          var active = model.id === stored;
          var off = model.available === false;
          var description = model.description && model.description !== model.provider ? model.description : "";
          return '<button type="button" class="ws-menu-item' + (active ? " ws-menu-item-active" : "") +
            (off ? " ws-menu-item-disabled" : "") + '" data-runtime-agent-model="' + esc(model.id) + '"' +
            (off ? " disabled" : "") + '>' +
            '<span class="flex-1 min-w-0 text-left truncate">' + esc(model.name || model.id) + '</span>' +
            (description ? '<span class="text-[9.5px] text-slate-500 shrink-0 truncate max-w-[40%]">' + esc(description) + '</span>' : '') +
            '</button>';
        }).join("");
        return '<div class="model-provider-group" data-open="' + (open ? "true" : "false") + '">' +
          runtimeGroupHead("data-runtime-agent-toggle", group.id, group.label, count,
            group.id === agentPreferredProvider() || group.models.some(function (m) { return m.available !== false; }), open) +
          '<div class="model-provider-group-body">' + body + '</div>' +
        '</div>';
      }).join("");
      zoneAHtml = runtimeSectionTitle("Agent models" + (agent ? " · " + (agent.name || agent.id) : "")) + zoneAHtml;
    }

    var engineGroups = providers.map(function (provider) {
      var all = genCatalogModels(provider.id, kind);
      var models = all.filter(function (model) {
        if (!terms.length) return true;
        var hay = [model.label || model.id, model.id, model.mode_label || model.mode || "",
          provider.label || provider.id].join(" ").toLowerCase();
        return terms.every(function (term) { return hay.indexOf(term) !== -1; });
      });
      return { provider: provider, models: models, total: all.length };
    }).filter(function (group) {
      if (!terms.length) return true;
      return group.models.length > 0;
    });
    var zoneBHtml = "";
    if (!providers.length) {
      zoneBHtml = '<div class="fashion-runtime-empty">No connected generation providers yet — add a key in Provider Setup, or refresh.</div>';
    } else if (!engineGroups.length) {
      zoneBHtml = ""; // searching: no engine matches
    } else {
      zoneBHtml = engineGroups.map(function (group) {
        var id = group.provider.id;
        var remembered = S.runtimeExpanded[id];
        var open = terms.length ? true : (remembered === undefined ? id === gen.provider : remembered);
        var count = terms.length && group.models.length !== group.total
          ? group.models.length + " / " + group.total + " models"
          : group.total + (group.total === 1 ? " model" : " models");
        var body = group.models.length
          ? group.models.map(function (model) { return runtimeModelRow(id, kind, model); }).join("")
          : '<div class="model-provider-group-empty">No models reported for this provider.</div>';
        var connected = id === "auto" || group.provider.connected;
        return '<div class="model-provider-group" data-open="' + (open ? "true" : "false") + '">' +
          runtimeGroupHead("data-runtime-provider-toggle", id, group.provider.label || group.provider.id, count, connected, open) +
          '<div class="model-provider-group-body">' + body + '</div>' +
        '</div>';
      }).join("");
      zoneBHtml = runtimeSectionTitle("Generation engines · " + (kind === "video" ? "video" : "image")) + zoneBHtml;
    }

    hosts.forEach(function (hostId) {
      var host = $(hostId);
      if (!host) return;
      if (!zoneAHtml && !zoneBHtml) {
        host.innerHTML = '<div class="fashion-runtime-empty">' +
          (terms.length ? "No model matches this search." : "No models available yet.") + '</div>';
        return;
      }
      host.innerHTML = zoneAHtml + zoneBHtml;
    });
    icons();
  }

  /* The Generate row (fashion-runtime-*) and the Create row (adc-*) mirror
     the same shared state, so both tabs always agree. */
  var RUNTIME_ROWS = ["fashion-runtime", "adc"];

  function renderRuntimeRail() {
    var genStep = runtimeGenStep();
    var kind = genKind(genStep);
    var gen = genEntry(genStep);
    var providers = runtimeProviders(kind);

    var stepLabels = { "fashion-runtime-step": "step " + S.step + (kind === "video" ? " · video" : " · image"), "adc-runtime-step": "create" };
    Object.keys(stepLabels).forEach(function (id) {
      var el = $(id);
      if (el) el.textContent = stepLabels[id];
    });

    var kindHints = {
      "fashion-runtime-kind": kind === "video"
        ? "Video model — used by Production."
        : "Image model for Steps 1–3.",
      "adc-runtime-kind": "Agent models on top · generation engines below."
    };
    Object.keys(kindHints).forEach(function (id) {
      var el = $(id);
      if (el) el.textContent = kindHints[id];
    });

    RUNTIME_ROWS.forEach(function (prefix) {
      var btn = $(prefix + "-model-btn");
      var label = $(prefix + "-model-label");
      if (btn) btn.disabled = !providers.length;
      if (label) {
        var ready = genCatalogModels(gen.provider, kind).length > 0;
        if (!providers.length) {
          label.textContent = "Loading models…";
        } else if (gen.provider === "auto" || !ready) {
          /* Auto keeps its own pseudo-provider, so the model label alone reads
             cleaner than "Auto (free engines) · Auto — best free engine". */
          label.textContent = runtimeModelLabel(gen.provider, kind, gen.model);
        } else {
          label.textContent = runtimeProviderLabel(gen.provider) + " · " +
            runtimeModelLabel(gen.provider, kind, gen.model);
        }
      }
    });

    renderRuntimeModelOptions();
    renderRuntimeAgent();
  }

  /* Picking a model from a provider group selects that provider with it. */
  function chooseRuntimeModel(providerId, modelId) {
    var genStep = runtimeGenStep();
    var kind = genKind(genStep);
    var gen = S.gen[genStep];
    if (!gen || !providerId || !modelId) return;
    if (!genCatalogModels(providerId, kind).some(function (m) { return m.id === modelId; })) return;
    gen.provider = providerId;
    gen.model = modelId;
    if (genStep === "5") {
      S.modelId = modelId;
      applyModelDefaults(true);
    }
    renderGenSelects();
    renderStatus();
    renderDock();
    closeRuntimeMenus();
  }

  /* ------------------------------------------------------------------ */
  /* Zone A — the agent's own models + integrated custom providers       */
  /* ------------------------------------------------------------------ */
  function runtimeAgentId() {
    return (window.Studio && window.Studio.agentId) ? window.Studio.agentId() : "";
  }

  function runtimeAgent() {
    var id = runtimeAgentId();
    return ((window.Studio && window.Studio.agents) ? window.Studio.agents() : [])
      .filter(function (agent) { return agent.id === id; })[0] || null;
  }

  function storedAgentModel() {
    var id = runtimeAgentId();
    if (!id) return null;
    if (window.Studio && window.Studio.agentModel) return window.Studio.agentModel(id) || null;
    return S.agentModelId;
  }

  /* Same catalog the Workspace and Skill Builder use: the agent CLI's own
     models plus every model discovered on integrated custom providers
     (FreeLLMAPI and agent-compatible connections). */
  function loadAgentModels(force) {
    var agentId = runtimeAgentId();
    if (!agentId) return Promise.resolve(null);
    if (!force && S.agentModelsFor === agentId && S.agentModels) return Promise.resolve(S.agentModels);
    if (S.agentModelsLoading && S.agentModelsFor === agentId) return S.agentModelsLoading;
    S.agentModelsFor = agentId;
    S.agentModelsLoading = fetch("/api/agents/" + encodeURIComponent(agentId) + "/models" + (force ? "?refresh=1" : ""), { cache: "no-store" })
      .then(function (response) { return response.json(); })
      .then(function (data) {
        S.agentModels = (data && Array.isArray(data.models)) ? data.models : [];
        S.agentProviders = (data && Array.isArray(data.providers)) ? data.providers : [];
        S.agentModelsLoading = null;
        renderRuntimeModelOptions();
        return S.agentModels;
      })
      .catch(function () {
        S.agentModels = [];
        S.agentProviders = [];
        S.agentModelsLoading = null;
        renderRuntimeModelOptions();
        return [];
      });
    return S.agentModelsLoading;
  }

  function agentProviderName(id) {
    var provider = (S.agentProviders || []).filter(function (p) { return p.id === id; })[0];
    if (provider && provider.label) return provider.label;
    var agent = runtimeAgent();
    if (agent && agent.provider && agent.provider.toLowerCase() === String(id).toLowerCase()) return agent.provider;
    return id;
  }

  /* The agent's own provider group leads (its current or default model's
     provider, matching the agent's roster provider when possible); the
     integrated custom providers follow — the Workspace ordering. */
  function agentPreferredProvider() {
    var models = S.agentModels || [];
    var stored = storedAgentModel();
    var agent = runtimeAgent();
    for (var i = 0; i < models.length; i += 1) {
      if (models[i] && models[i].id === stored) return models[i].provider || "__default__";
    }
    if (agent && agent.provider) {
      for (var j = 0; j < models.length; j += 1) {
        if (models[j] && String(models[j].provider || "").toLowerCase() === agent.provider.toLowerCase()) {
          return models[j].provider || "__default__";
        }
      }
    }
    for (var k = 0; k < models.length; k += 1) {
      if (models[k] && models[k].is_default) return models[k].provider || "__default__";
    }
    return ((S.agentProviders || [])[0] || {}).id || "__default__";
  }

  function agentModelGroups(terms) {
    var models = S.agentModels || [];
    var order = [];
    (S.agentProviders || []).forEach(function (p) { order.push(p.id); });
    models.forEach(function (model) {
      var id = model.provider || "__default__";
      if (order.indexOf(id) === -1) order.push(id);
    });
    var preferred = agentPreferredProvider();
    if (order.indexOf(preferred) > 0) {
      order.splice(order.indexOf(preferred), 1);
      order.unshift(preferred);
    }
    return order.map(function (id) {
      var groupModels = models.filter(function (model) {
        if ((model.provider || "__default__") !== id) return false;
        if (!terms.length) return true;
        var hay = [model.name || model.id, model.id, model.description || "", model.provider || ""].join(" ").toLowerCase();
        return terms.every(function (term) { return hay.indexOf(term) !== -1; });
      });
      return {
        id: id,
        label: id === "__default__" ? "Default" : agentProviderName(id),
        models: groupModels,
        total: models.filter(function (model) { return (model.provider || "__default__") === id; }).length
      };
    }).filter(function (group) {
      if (!terms.length) return true;
      return group.models.length > 0;
    });
  }

  /* Zone A pick: the model the agent uses when it runs Studio tools. */
  function chooseAgentModel(modelId) {
    var agentId = runtimeAgentId();
    var model = (S.agentModels || []).filter(function (m) { return m.id === modelId; })[0];
    if (!agentId || !model) return;
    if (window.Studio && window.Studio.setAgentModel) window.Studio.setAgentModel(agentId, modelId);
    else S.agentModelId = modelId;
    renderRuntimeModelOptions();
    toast("Agent model set: " + (model.name || model.id) +
      " — used when " + (runtimeAgent() ? (runtimeAgent().name || agentId) : agentId) + " runs Studio tools.");
  }

  function genModelOptionsHtml(provider, kind) {
    var models = genCatalogModels(provider, kind);
    if (!models.length) {
      return '<option value="">No ' + esc(kind) + ' models for this provider</option>';
    }
    var groups = {};
    models.forEach(function (model) {
      var label = model.mode_label || "Models";
      (groups[label] = groups[label] || []).push(model);
    });
    var html = "";
    Object.keys(groups).sort().forEach(function (groupLabel) {
      html += '<optgroup label="' + esc(groupLabel) + '">';
      groups[groupLabel].forEach(function (model) {
        html += '<option value="' + esc(model.id) + '">' + esc(model.label) + "</option>";
      });
      html += "</optgroup>";
    });
    return html;
  }

  function videoEngines() {
    return (S.freeModels && S.freeModels.video_engines) || [];
  }

  function selectedEngine() {
    /* The active Step 5 video model (free-engine view of the selection). */
    var activeId = genEntry("5").model;
    var engines = videoEngines();
    for (var i = 0; i < engines.length; i += 1) {
      if (engines[i].id === activeId) return engines[i];
    }
    return null;
  }

  /* True when every reference is on the public internet (Pollinations can
     fetch it themselves). Local /api/studio/media URLs are not public. */
  function allRefsPublic(refs) {
    var origin = window.location.origin;
    return refs.every(function (url) {
      return /^https?:\/\//i.test(String(url)) && String(url).indexOf(origin) !== 0;
    });
  }

  function validateFreeEngine(engine, refs) {
    /* Free-engine constraints, explained before any round trip. */
    var google = !!(S.freeModels && S.freeModels.google);
    if (engine === "google-gemini-image" || engine === "google") {
      if (!google) {
        throw new Error("Gemini Image needs a free Google AI key — connect Google in Provider Setup (aistudio.google.com, it's free), or switch the provider back to Auto.");
      }
      return;
    }
    if (engine === "pollinations-flux" || engine === "pollinations-turbo") {
      if (refs.length && !allRefsPublic(refs)) {
        throw new Error("Pollinations can only edit images that are already public — connect Google (free key) in Provider Setup to edit your uploads.");
      }
      return;
    }
    // "auto": Google when a key exists; Pollinations edits need public refs.
    if (refs.length && !google && !allRefsPublic(refs)) {
      throw new Error("Editing uploaded images needs a free Google AI key — connect Google in Provider Setup (aistudio.google.com, it's free).");
    }
  }

  function higgsfieldConnected() {
    return providerConnected("higgsfield");
  }

  function imageFieldFor(detail) {
    var props = (detail && detail.schema && detail.schema.properties) || {};
    var arrayField = null;
    var singleField = null;
    Object.keys(props).forEach(function (name) {
      if (!/image/i.test(name)) return;
      var type = props[name] && props[name].type;
      if (type === "array" && !arrayField) arrayField = name;
      if (type === "string" && !singleField) singleField = name;
    });
    return arrayField || singleField;
  }

  function aspectFieldFor(detail) {
    var props = (detail && detail.schema && detail.schema.properties) || {};
    var names = Object.keys(props);
    for (var i = 0; i < names.length; i += 1) {
      if (/aspect/i.test(names[i])) return names[i];
    }
    return null;
  }

  function submitHiggsfieldImage(prompt, refs, modelId, aspect) {
    if (!higgsfieldConnected()) {
      return Promise.reject(new Error("Higgsfield is not connected — save its API key and secret in Provider Setup first."));
    }
    return api("/api/studio/models?id=" + encodeURIComponent(modelId)).then(function (detail) {
      var params = { prompt: prompt };
      if (refs.length) {
        var field = imageFieldFor(detail);
        if (!field) {
          throw new Error("This model does not accept reference images — pick a Text → Image model or remove the reference.");
        }
        var prop = (detail.schema && detail.schema.properties && detail.schema.properties[field]) || {};
        params[field] = prop.type === "array" ? refs.slice() : refs[0];
      }
      if (aspect) {
        var aspectField = aspectFieldFor(detail);
        if (aspectField) params[aspectField] = aspect;
      }
      return api("/api/studio/jobs", {
        method: "POST",
        body: { provider: "higgsfield", model_id: modelId, params: params, auto_download: true }
      }).then(function (data) { return (data && data.job) || null; });
    });
  }

  function limits() {
    return (S.config && S.config.limits) || { outfits: 5, outfit_images: 5, reference_seconds: 15 };
  }

  /* ------------------------------------------------------------------ */
  /* Selection helpers (what the later steps carry forward)              */
  /* ------------------------------------------------------------------ */
  function identityUrl() {
    /* The dressed model (Step 3) wins over the raw model (Step 1). */
    return S.dressed.url || S.model.url;
  }

  function productUrls() {
    return S.productSelected.slice();
  }

  function imageCount() {
    var urls = identityUrl() ? 1 : 0;
    return urls + S.productSelected.length;
  }

  /* Engine pool: the free video engines (Veo via Google AI). */
  function enginePool() {
    return videoEngines();
  }

  function selectedModel() {
    return selectedEngine();
  }

  function ensureEngineForPool() {
    var pool = enginePool();
    if (!pool.length) return;
    for (var i = 0; i < pool.length; i += 1) {
      if (pool[i].id === S.modelId) return;
    }
    S.modelId = pool[0].id;
    applyModelDefaults(true);
  }

  /* ------------------------------------------------------------------ */
  /* Step navigation                                                     */
  /* ------------------------------------------------------------------ */
  function goToStep(step) {
    S.step = Math.max(1, Math.min(STEP_COUNT, Number(step) || 1));
    updateStepUI();
  }

  function nextStep() {
    if (S.step >= STEP_COUNT) return;
    goToStep(S.step + 1);
  }

  function prevStep() {
    if (S.step > 1) goToStep(S.step - 1);
  }

  function updateStepUI() {
    for (var i = 1; i <= STEP_COUNT; i += 1) {
      var section = $("step-" + i + "-content");
      if (section) section.classList.toggle("hidden", i !== S.step);
      var chip = $("step-btn-" + i);
      if (chip) {
        var num = chip.querySelector(".step-num");
        chip.classList.toggle("is-active", i === S.step);
        chip.classList.toggle("is-done", i !== S.step && stepComplete(i));
        if (num) num.textContent = (chip.classList.contains("is-done")) ? "✓" : String(i);
      }
    }
    var prev = $("prev-btn");
    if (prev) prev.disabled = S.step <= 1;
    var next = $("next-btn");
    var generate = $("generate-btn");
    if (next && generate) {
      next.classList.toggle("hidden", S.step === STEP_COUNT);
      generate.classList.toggle("hidden", S.step !== STEP_COUNT);
    }
    var stepper = $("collart-stepper");
    if (stepper) stepper.setAttribute("data-step", String(S.step));
    if (S.step === 2 && window.StudioShopee && window.StudioShopee.onStepVisible) {
      window.StudioShopee.onStepVisible(2);
    }
    renderRuntimeRail();
    icons();
  }

  function stepComplete(step) {
    if (step === 1) return !!S.model.url;
    if (step === 2) return S.productSelected.length > 0;
    if (step === 3) return !!S.dressed.url;
    if (step === 4) return !!S.reference.url || S.refSkipped;
    return !!(S.job && S.job.state === "succeeded");
  }

  function nextIncomplete() {
    if (!identityUrl()) return 1;
    return 0;
  }

  /* ------------------------------------------------------------------ */
  /* Uploads                                                             */
  /* ------------------------------------------------------------------ */
  function fileToBase64(file) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () {
        var text = String(reader.result || "");
        resolve(text.slice(text.indexOf(",") + 1));
      };
      reader.onerror = function () { reject(new Error("Could not read " + file.name)); };
      reader.readAsDataURL(file);
    });
  }

  /* Local blob preview so the attach box shows the image instantly while
     the upload runs in the background. */
  function localPreviewUrl(file) {
    try { return URL.createObjectURL(file); } catch (err) { return ""; }
  }

  function uploadCacheKey(file) {
    return file.name + ":" + file.size + ":" + (file.lastModified || 0);
  }

  function uploadFile(file) {
    /* Free pipeline: uploads are stored in the local media library — no
       provider credentials involved. Identical files are served from the
       client cache (and deduped server-side by content hash), so re-attaching
       the same media is instant. */
    if (file.size > MAX_BYTES) {
      return Promise.reject(new Error(file.name + " is larger than 25 MB."));
    }
    var cacheKey = uploadCacheKey(file);
    if (S.uploadCache[cacheKey]) {
      return Promise.resolve(S.uploadCache[cacheKey]);
    }
    S.uploading += 1;
    renderDock();
    return fileToBase64(file)
      .then(function (data) {
        return api("/api/studio/free/uploads", {
          method: "POST",
          body: {
            filename: file.name,
            content_type: file.type || "image/png",
            data_base64: data
          }
        });
      })
      .then(function (result) {
        if (!result.public_url) throw new Error("The upload could not be stored.");
        var item = { url: result.public_url, name: file.name };
        S.uploadCache[cacheKey] = item;
        return item;
      })
      .then(function (item) {
        S.uploading = Math.max(0, S.uploading - 1);
        clearCredentialProblem();
        renderDock();
        return item;
      }, function (err) {
        S.uploading = Math.max(0, S.uploading - 1);
        renderDock();
        if (err && err.status === 404) {
          throw new Error("This server build predates the free upload route — restart the DENNIS server and refresh this page.");
        }
        throw err;
      });
  }

  function videoDuration(file) {
    return new Promise(function (resolve) {
      var video = document.createElement("video");
      var url = URL.createObjectURL(file);
      var settled = false;
      function finish(value) {
        if (settled) return;
        settled = true;
        URL.revokeObjectURL(url);
        resolve(value);
      }
      video.preload = "metadata";
      video.onloadedmetadata = function () {
        finish(Number.isFinite(video.duration) ? video.duration : 0);
      };
      video.onerror = function () { finish(0); };
      window.setTimeout(function () { finish(0); }, 5000);
      video.src = url;
    });
  }

  /* ------------------------------------------------------------------ */
  /* Config                                                              */
  /* ------------------------------------------------------------------ */
  function loadConfig() {
    S.loading = true;
    syncUI();
    return api("/api/studio/fashion/config?provider=" + encodeURIComponent(currentProvider()))
      .then(function (data) {
        var config = data || {};
        /* The Collart catalog used to seed demo models, image sheets and
           motion clips here. The Studio now shows only real uploads and
           generated media, so drop those mock catalogs at the boundary. */
        config.presets = [];
        config.model_presets = [];
        config.outfit_presets = [];
        config.preset_filters = { engine: [], type: [], style: [], model: [], identity: [] };
        S.config = config;
        S.loading = false;
        syncUI();
      })
      .catch(function (err) {
        S.loading = false;
        syncUI(err.message);
      });
  }

  function applyModelDefaults(force) {
    var model = selectedModel();
    if (!model) return;
    var defaults = (S.config && S.config.defaults) || {};
    var res = $("fashion-resolution");
    var dur = $("fashion-duration");
    var aspect = $("fashion-aspect");
    var audio = $("fashion-audio");
    if (audio) audio.checked = defaults.generate_audio !== false;
    if (res) {
      fillSelect(res, model.resolutions || [], function (value) { return value; });
      if (force || !res.value) {
        var preferredRes = defaults.resolution || "";
        res.value = (preferredRes && (model.resolutions || []).indexOf(preferredRes) !== -1)
          ? preferredRes
          : (res.options[0] && res.options[0].value) || "";
      }
    }
    if (dur) {
      var durations = (model.durations || []).slice();
      if (!durations.length && (model.duration_min != null || model.duration_max != null)) {
        var min = model.duration_min != null ? model.duration_min : 4;
        var max = model.duration_max != null ? model.duration_max : 15;
        for (var d = min; d <= max && durations.length < 20; d += 1) durations.push(d);
      }
      fillSelect(dur, durations, function (value) { return value + "s"; });
      if (force || !dur.value) {
        var preferredDur = defaults.duration != null ? String(defaults.duration) : "";
        dur.value = (preferredDur && durations.some(function (v) { return String(v) === preferredDur; }))
          ? preferredDur
          : (durations.length ? String(durations[0]) : "");
      }
    }
    if (aspect) {
      fillSelect(aspect, model.aspect_ratios || [], function (value) { return value; });
      if (force || !aspect.value) {
        var preferredAspect = defaults.aspect_ratio || "";
        aspect.value = (preferredAspect && (model.aspect_ratios || []).indexOf(preferredAspect) !== -1)
          ? preferredAspect
          : (aspect.options[0] && aspect.options[0].value) || "";
      }
    }
  }

  function fillSelect(select, values, label) {
    var previous = select.value;
    select.innerHTML = "";
    if (!values.length) {
      var option = document.createElement("option");
      option.value = "";
      option.textContent = "Model default";
      select.appendChild(option);
      select.disabled = true;
      return;
    }
    select.disabled = false;
    values.forEach(function (value) {
      var item = document.createElement("option");
      item.value = String(value);
      item.textContent = label ? label(value) : String(value);
      select.appendChild(item);
    });
    if (previous && values.some(function (v) { return String(v) === previous; })) {
      select.value = previous;
    }
  }

  function populateFilter(select, values, placeholder) {
    if (!select) return;
    select.innerHTML = "";
    var any = document.createElement("option");
    any.value = "";
    any.textContent = placeholder;
    select.appendChild(any);
    (values || []).forEach(function (value) {
      var option = document.createElement("option");
      option.value = value;
      option.textContent = value;
      select.appendChild(option);
    });
  }

  function setFilterSelect(id, value) {
    var select = $(id);
    if (!select) return;
    for (var i = 0; i < select.options.length; i += 1) {
      if (select.options[i].value === value) { select.value = value; return; }
    }
    select.value = "";
  }

  /* ------------------------------------------------------------------ */
  /* Media library (My Models + uploaded/generated images)               */
  /* ------------------------------------------------------------------ */
  function loadLibrary(force) {
    if (S.libraryLoading) return S.libraryLoading;
    if (S.libraryLoaded && !force) return Promise.resolve();
    S.libraryLoading = api("/api/studio/fashion/model-library").then(function (data) {
      S.modelLibrary = {
        custom: (data && data.custom) || [],
        hidden: (data && data.hidden_presets) || []
      };
      S.libraryLoaded = true;
      renderModelGrid();
      renderProductPresets();
    }).catch(function () {
      /* The library is optional; the catalog presets still work without it. */
    }).then(function () {
      S.libraryLoading = null;
    });
    return S.libraryLoading;
  }

  function saveToLibrary(url, name, source, prompt, kind) {
    return api("/api/studio/fashion/model-library", {
      method: "POST",
      body: {
        url: url,
        name: name,
        source: source || "upload",
        prompt: prompt || "",
        kind: kind || "model"
      }
    }).then(function () {
      S.libraryLoaded = false;
      return loadLibrary(true);
    }).catch(function (err) { toast(friendlyError(err)); });
  }

  /* Every uploaded/generated image lands in the image library after 1 minute. */
  function schedulePresetSave(kind, item, source) {
    if (!item || !item.url || S.pendingSaves[item.url]) return;
    S.pendingSaves[item.url] = true;
    window.setTimeout(function () {
      saveToLibrary(item.url, item.name, source || item.source || "upload", item.prompt || "", kind)
        .then(function () {
          toast("Saved to your images — " + (item.name || kind) + ".");
        })
        .catch(function () { delete S.pendingSaves[item.url]; });
    }, AUTOSAVE_MS);
  }

  /* ------------------------------------------------------------------ */
  /* Rendering                                                           */
  /* ------------------------------------------------------------------ */
  function syncUI(error) {
    var models = enginePool();
    var select = $("fashion-model-select");
    if (select) {
      select.innerHTML = "";
      models.forEach(function (model) {
        var option = document.createElement("option");
        option.value = model.id;
        option.textContent = model.label || model.id;
        option.selected = model.id === S.modelId;
        select.appendChild(option);
      });
      select.disabled = !models.length;
    }

    var filters = (S.config && S.config.preset_filters) || {};
    populateFilter($("fashion-filter-engine"), filters.engine, "Engine");
    populateFilter($("fashion-filter-type"), filters.type, "Type");
    populateFilter($("fashion-filter-style"), filters.style, "Style");
    populateFilter($("fashion-filter-model"), filters.model, "Model");
    populateFilter($("fashion-model-filter"), filters.identity, "Region");
    setFilterSelect("fashion-filter-engine", S.filters.engine);
    setFilterSelect("fashion-filter-type", S.filters.type);
    setFilterSelect("fashion-filter-style", S.filters.style);
    setFilterSelect("fashion-filter-model", S.filters.model);
    setFilterSelect("fashion-model-filter", S.modelFilter);

    var hint = $("fashion-setup-hint");
    if (hint) {
      var needsGoogleKey = S.freeModels && !S.freeModels.google && !S.loading;
      hint.classList.toggle("hidden", S.credentialProblem ? false : !needsGoogleKey);
      var hintText = $("fashion-setup-hint-text");
      if (hintText && !S.credentialProblem) {
        hintText.textContent = "Images already run on free credits (no key). Add a free Google AI key in Provider Setup to edit your uploads and to generate video (Veo).";
      }
    }

    renderStatus(error);
    renderModelTabs();
    renderModelGrid();
    renderModel();
    renderCreateRef();
    renderCreate();
    renderProductUploads();
    renderProductResults();
    renderProductPresets();
    renderDressingBusy();
    renderDressingResults();
    renderVideo();
    renderTemplateSelects();
    renderGenSelects();
    renderCarried();
    renderResult();
    updateStepUI();
    renderDock();
    icons();
  }

  function renderStatus(error) {
    var note = $("fashion-status");
    if (!note) return;
    if (S.loading) { note.textContent = "Loading models…"; note.hidden = false; return; }
    if (error) { note.textContent = error; note.hidden = false; return; }
    if (S.credentialProblem) {
      note.textContent = "Google AI rejected the key — re-save it (and Test) in Provider Setup.";
      note.hidden = false;
      return;
    }
    var bits = [];
    if (S.freeModels) {
      bits.push(S.freeModels.google ? "Google AI key ✓" : "Google key —");
      bits.push("Pollinations ✓ (no key)");
    } else {
      bits.push("Loading free engines…");
    }
    bits.push(S.model.url ? "Model ✓" : "Model —");
    bits.push(S.productSelected.length ? S.productSelected.length + " product image" + (S.productSelected.length > 1 ? "s" : "") + " ✓" : "No products");
    bits.push(S.dressed.url ? "Dressed ✓" : "Not dressed");
    bits.push(S.reference.url ? "Reference video ✓" : "No reference video");
    var gen = genEntry("5");
    var genLabel = gen.provider === "higgsfield" ? "Higgsfield · " + gen.model
      : (gen.provider === "google" ? "Google · " + (gen.model !== "auto" ? gen.model : "Veo")
        : (gen.provider === "pollinations" ? "Pollinations" : "Auto (free)"));
    bits.push("Step 5: " + genLabel);
    note.textContent = bits.join(" · ") + " — configure the draft in Production.";
    note.hidden = false;
  }

  function renderModelTabs() {
    var views = { preset: "step2-preset-view", create: "step2-create-view" };
    Object.keys(views).forEach(function (key) {
      var view = $(views[key]);
      if (view) view.classList.toggle("hidden", key !== S.modelTab);
    });
    var tabs = { preset: "tab-model-preset", create: "tab-model-create" };
    Object.keys(tabs).forEach(function (key) {
      var button = $(tabs[key]);
      if (button) button.classList.toggle("is-active", key === S.modelTab);
    });
  }

  function switchModelTab(tab) {
    S.modelTab = tab === "create" ? "create" : "preset";
    renderModelTabs();
    if (S.modelTab === "preset") {
      renderModelGrid();
    } else {
      renderCreate();
      renderCreateResult();
    }
  }

  function filteredPresets() {
    var videos = (S.config && S.config.presets) || [];
    return videos.filter(function (item) {
      if (S.filters.engine && (item.engines || []).indexOf(S.filters.engine) === -1) return false;
      if (S.filters.type && (item.type || []).indexOf(S.filters.type) === -1) return false;
      if (S.filters.style && (item.style || []).indexOf(S.filters.style) === -1) return false;
      if (S.filters.model && (item.model || []).indexOf(S.filters.model) === -1) return false;
      return true;
    });
  }

  function presetById(id) {
    var videos = (S.config && S.config.presets) || [];
    for (var i = 0; i < videos.length; i += 1) {
      if (videos[i].id === id) return videos[i];
    }
    return null;
  }

  function renderVideoGrid() {
    var grid = $("video-grid");
    if (!grid) return;
    var items = filteredPresets();
    var total = ((S.config && S.config.presets) || []).length;
    var count = $("fashion-preset-count");
    if (count) count.textContent = total ? items.length + " of " + total : "";
    if (!items.length) {
      grid.innerHTML = '<p class="collart-note">No presets match these filters.</p>';
      return;
    }
    grid.innerHTML = items.map(function (item) {
      var active = item.id === S.presetId;
      var badge = item.vip
        ? '<span class="collart-badge brand">VIP</span>'
        : '<span class="collart-badge orange">FREE TRIAL</span>';
      var engine = (item.engines && item.engines[0]) || "";
      return '<button type="button" class="collart-tile' + (active ? " is-active" : "") +
        '" data-preset-id="' + esc(item.id) + '" title="' + esc(item.title + (engine ? " · " + engine : "")) + '">' +
        '<span class="collart-tile-media">' +
        (item.cover ? '<img src="' + esc(item.cover) + '" alt="" loading="lazy">' : "") +
        "</span>" +
        '<span class="collart-tile-badges">' + badge +
        '<span class="collart-badge dark">' + item.outfits + " Outfit" + (item.outfits > 1 ? "s" : "") + "</span></span>" +
        (item.duration ? '<span class="collart-badge duration"><i data-lucide="volume-2" class="w-2.5 h-2.5"></i>' + esc(item.duration) + "s</span>" : "") +
        '<span class="collart-tile-name">' + esc(item.title) + "</span>" +
        "</button>";
    }).join("");
  }

  function allModels() {
    var catalog = ((S.config && S.config.model_presets) || []).filter(function (item) {
      return S.modelLibrary.hidden.indexOf(String(item.id)) === -1;
    }).map(function (item) {
      return { key: "preset:" + item.id, id: String(item.id), title: item.title || item.id, cover: item.cover, kind: "preset" };
    });
    var custom = (S.modelLibrary.custom || []).filter(function (item) {
      return (item.kind || "model") === "model";
    }).map(function (item) {
      return { key: "custom:" + item.id, id: item.id, title: item.name || "My model", cover: item.url, kind: "custom", source: item.source };
    });
    return custom.concat(catalog);
  }

  function findModelEntry(key) {
    var parts = String(key || "").split(":");
    var kind = parts[0];
    var id = parts.slice(1).join(":");
    var items = allModels();
    for (var i = 0; i < items.length; i += 1) {
      if (items[i].kind === kind && String(items[i].id) === id) return items[i];
    }
    return null;
  }

  function renderModelGrid() {
    closeModelMenu();
    var grid = $("model-grid");
    if (!grid) return;
    var items = allModels().filter(function (item) {
      if (item.kind !== "preset") return true;
      if (!S.modelFilter) return true;
      var preset = findById((S.config && S.config.model_presets) || [], item.id);
      return !!preset && (preset.identity || []).indexOf(S.modelFilter) !== -1;
    });
    if (!items.length) {
      grid.innerHTML = '<p class="collart-note">No models yet — upload one above or create one in the Create Model tab.</p>';
      return;
    }
    grid.innerHTML = items.map(function (item) {
      var active = item.kind === "preset"
        ? item.id === S.modelPresetId
        : item.cover === S.model.url;
      var badge = item.kind === "custom"
        ? '<span class="collart-badge custom">' + (item.source === "generated" ? "GENERATED" : "MY MODEL") + "</span>"
        : "";
      return '<div class="collart-tilewrap">' +
        '<button type="button" class="collart-tile' + (active ? " is-active" : "") +
        '" data-model-preset-key="' + esc(item.key) + '" title="' + esc(item.title) + '">' +
        '<span class="collart-tile-media">' +
        (item.cover ? '<img src="' + esc(item.cover) + '" alt="" loading="lazy">' : "") +
        "</span>" +
        '<span class="collart-tile-badges">' + badge + "</span>" +
        '<span class="collart-tile-name">' + esc(item.title) + "</span>" +
        "</button>" +
        '<button type="button" class="collart-kebab" data-model-kebab="' + esc(item.key) +
        '" title="Model actions" aria-label="Model actions"><i data-lucide="more-horizontal" class="w-3.5 h-3.5"></i></button>' +
        "</div>";
    }).join("");
    icons();
  }

  function renderModel() {
    var preview = $("fashion-model-preview");
    if (!preview) return;
    if (S.modelPending) {
      preview.classList.remove("is-empty");
      preview.innerHTML = '<img src="' + esc(S.modelPending.url) + '" alt="Model reference">' +
        '<span class="collart-uploadbadge"><span class="collart-spinner"></span>Uploading…</span>';
    } else if (S.model.url) {
      preview.classList.remove("is-empty");
      preview.innerHTML = '<img src="' + esc(S.model.url) + '" alt="Model reference">' +
        '<button type="button" class="collart-mini collart-mini-float" data-clear-model title="Remove model">×</button>';
    } else {
      preview.classList.add("is-empty");
      preview.innerHTML = '<span class="collart-dropicon"><i data-lucide="user-round" class="w-6 h-6"></i></span>' +
        "<p>Click or drag to upload a full-body model photo</p><em>JPG / PNG / WebP · up to 25 MB</em>" +
        '<span class="collart-btn">Upload Image</span>';
    }
  }

  /* ------------------------------------------------------------------ */
  /* Step 2 · Product/Props                                              */
  /* ------------------------------------------------------------------ */
  function renderProductUploads() {
    var grid = $("fashion-product-uploads");
    if (!grid) return;
    if (!S.productUploads.length) {
      grid.innerHTML = "";
      grid.classList.add("hidden");
      return;
    }
    grid.classList.remove("hidden");
    grid.innerHTML = S.productUploads.map(function (item, index) {
      if (item.pending) {
        return '<div class="collart-thumbitem is-pending" title="Uploading ' + esc(item.name || "image") + '…">' +
          '<img src="' + esc(item.url) + '" alt="" loading="lazy">' +
          '<span class="collart-uploadbadge"><span class="collart-spinner"></span>Uploading…</span>' +
          "</div>";
      }
      var selected = S.productSelected.indexOf(item.url) !== -1;
      return '<div class="collart-thumbitem' + (selected ? " is-selected" : "") +
        '" data-product-pick="' + esc(item.url) + '" title="' + esc(item.name || "Product image") + '">' +
        '<img src="' + esc(item.url) + '" alt="" loading="lazy">' +
        '<span class="collart-thumbbadge">' + (item.source === "shopee" ? "SHOPEE" : "UPLOADED") + '</span>' +
        '<button type="button" class="collart-mini" data-product-upload-remove="' + index + '" title="Remove">×</button>' +
        "</div>";
    }).join("");
  }

  function renderProductResults() {
    var grid = $("fashion-product-results");
    if (!grid) return;
    if (!S.productResults.length) {
      grid.innerHTML = "";
      grid.classList.add("hidden");
      return;
    }
    grid.classList.remove("hidden");
    grid.innerHTML = S.productResults.map(function (item, index) {
      var selected = S.productSelected.indexOf(item.url) !== -1;
      return '<div class="collart-thumbitem' + (selected ? " is-selected" : "") +
        '" data-product-pick="' + esc(item.url) + '" title="' + esc(item.name || "Product sheet") + '">' +
        '<img src="' + esc(item.url) + '" alt="" loading="lazy">' +
        '<span class="collart-thumbbadge">GENERATED</span>' +
        '<button type="button" class="collart-mini" data-product-result-remove="' + index + '" title="Discard">×</button>' +
        "</div>";
    }).join("");
  }

  function renderProductPresets() {
    var grid = $("product-preset-grid");
    if (!grid) return;
    var custom = (S.modelLibrary.custom || []).filter(function (item) {
      return (item.kind || "model") === "product";
    }).map(function (item) {
      return { url: item.url, name: item.name, source: item.source || "upload" };
    });
    var catalog = ((S.config && S.config.outfit_presets) || []).map(function (item) {
      return { url: item.cover, name: item.title || item.id, source: "preset" };
    });
    var items = custom.concat(catalog);
    if (!items.length) {
      grid.innerHTML = '<p class="collart-note">No images yet — upload or generate one and it lands here automatically after 1 minute.</p>';
      return;
    }
    grid.innerHTML = items.map(function (item) {
      var selected = S.productSelected.indexOf(item.url) !== -1;
      var badge = item.source === "generated"
        ? '<span class="collart-badge custom">GENERATED</span>'
        : item.source === "upload"
          ? '<span class="collart-badge custom">UPLOADED</span>'
          : "";
      return '<button type="button" class="collart-tile small' + (selected ? " is-active" : "") +
        '" data-product-pick="' + esc(item.url) + '" title="' + esc(item.name) + '">' +
        '<span class="collart-tile-media">' +
        (item.url ? '<img src="' + esc(item.url) + '" alt="" loading="lazy">' : "") +
        "</span>" +
        '<span class="collart-tile-badges">' + badge + "</span>" +
        '<span class="collart-tile-name">' + esc(item.name) + "</span>" +
        "</button>";
    }).join("");
  }

  /* ------------------------------------------------------------------ */
  /* Step 3 · Dressing                                                   */
  /* ------------------------------------------------------------------ */
  function renderDressingBusy() {
    var busy = $("fashion-dressing-busy");
    if (!busy) return;
    busy.classList.toggle("hidden", !S.dressingCreating);
  }

  function renderDressingResults() {
    var grid = $("fashion-dressing-result");
    if (!grid) return;
    if (!S.dressingResults.length) {
      grid.innerHTML = "";
      grid.classList.add("hidden");
      return;
    }
    grid.classList.remove("hidden");
    grid.innerHTML = S.dressingResults.map(function (item, index) {
      var selected = S.dressed.url === item.url;
      return '<div class="collart-thumbitem' + (selected ? " is-selected" : "") +
        '" data-dressing-pick="' + index + '" title="' + esc(item.name || "Dressed model") + '">' +
        '<img src="' + esc(item.url) + '" alt="" loading="lazy">' +
        '<span class="collart-thumbbadge">' + (selected ? "SELECTED" : "GENERATED") + "</span>" +
        '<button type="button" class="collart-mini" data-dressing-discard="' + index + '" title="Discard">×</button>' +
        "</div>";
    }).join("");
  }

  /* ------------------------------------------------------------------ */
  /* Step 4 · Reference Video                                            */
  /* ------------------------------------------------------------------ */
  function renderVideo() {
    var preview = $("fashion-video-preview");
    if (!preview) return;
    if (S.referencePending) {
      preview.classList.remove("is-empty");
      preview.innerHTML = '<video src="' + esc(S.referencePending.url) + '" muted playsinline preload="metadata"></video>' +
        '<span class="collart-uploadbadge"><span class="collart-spinner"></span>Uploading…</span>';
    } else if (S.reference.url) {
      preview.classList.remove("is-empty");
      preview.innerHTML = '<video src="' + esc(S.reference.url) + '" muted playsinline preload="metadata"></video>' +
        '<button type="button" class="collart-mini collart-mini-float" data-clear-video title="Remove video">×</button>';
    } else {
      preview.classList.add("is-empty");
      preview.innerHTML = '<span class="collart-dropicon"><i data-lucide="clapperboard" class="w-6 h-6"></i></span>' +
        "<p>Click or drag to upload a local reference video</p><em>MP4 / MOV / WebM · up to 15 seconds</em>" +
        '<span class="collart-btn">Upload Video</span>';
    }
    var meta = $("fashion-video-meta");
    if (meta) {
      meta.textContent = S.reference.url
        ? (S.reference.duration ? S.reference.duration.toFixed(1) + "s · " : "") + (S.reference.name || "Reference clip")
        : "";
    }
  }

  /* ------------------------------------------------------------------ */
  /* Step 5 · Production                                                 */
  /* ------------------------------------------------------------------ */
  function renderTemplateSelects() {
    if (!window.AdsTemplates) return;
    var env = $("fashion-env-template");
    if (env && env.options.length <= 1) {
      env.innerHTML = window.AdsTemplates.optionsHtml(window.AdsTemplates.env);
      env.value = S.envTemplate || "";
    }
    var video = $("fashion-video-template");
    if (video && video.options.length <= 1) {
      video.innerHTML = window.AdsTemplates.optionsHtml(window.AdsTemplates.video);
      video.value = S.videoTemplate || "";
    }
  }

  /* The Model Engine panel (Veo cards) was removed — the same engines stay
     selectable inside the Model menu's "Auto (free engines)" and "Google AI"
     groups, so there is no separate engine renderer anymore. */

  function carriedEntries() {
    var entries = [];
    if (S.model.url) {
      entries.push({ label: "Step 1 · Model", type: "image", url: S.model.url, name: S.model.name || "Model" });
    }
    if (S.productSelected.length) {
      entries.push({
        label: "Step 2 · Product/Props", type: "image", url: S.productSelected[0],
        name: S.productSelected[1] ? S.productSelected.length + " images selected" : "1 image selected"
      });
    }
    if (S.dressed.url) {
      entries.push({ label: "Step 3 · Dressed Model", type: "image", url: S.dressed.url, name: S.dressed.name || "Dressed model" });
    }
    if (S.reference.url) {
      entries.push({ label: "Step 4 · Reference Video", type: "video", url: S.reference.url, name: S.reference.name || "Reference clip" });
    }
    return entries;
  }

  function renderCarried() {
    var host = $("fashion-carried");
    if (!host) return;
    var entries = carriedEntries();
    if (!entries.length) {
      host.classList.add("hidden");
      host.innerHTML = "";
      return;
    }
    host.classList.remove("hidden");
    host.innerHTML = '<span class="collart-carried-label"><i data-lucide="layers" class="w-3.5 h-3.5"></i>Selected media for generation</span>' +
      '<div class="collart-carriedrow">' +
      entries.map(function (entry) {
        var media = entry.type === "video"
          ? '<video src="' + esc(entry.url) + '" muted playsinline preload="metadata"></video>'
          : '<img src="' + esc(entry.url) + '" alt="' + esc(entry.label) + '" loading="lazy">';
        return '<span class="collart-carrieditem">' +
          '<span class="collart-carriedmedia">' + media + "</span>" +
          "<b>" + esc(entry.label) + "</b><em>" + esc(entry.name) + "</em></span>";
      }).join("") +
      "</div>";
  }

  /* ------------------------------------------------------------------ */
  /* Result (Generated Video)                                            */
  /* ------------------------------------------------------------------ */
  function stateLabel(job) {
    if (!job) return "Queued";
    if (window.StudioState && window.StudioState.stateLabel) {
      return window.StudioState.stateLabel(job.state);
    }
    return job.state || "Queued";
  }

  function jobOutput(job) {
    if (window.StudioState && window.StudioState.jobOutput) {
      return window.StudioState.jobOutput(job);
    }
    return (job && job.outputs && job.outputs[0]) || null;
  }

  function outputSource(job) {
    var output = jobOutput(job);
    if (!output) return "";
    if (output.media_id && window.StudioState && window.StudioState.mediaUrl) {
      return window.StudioState.mediaUrl(output.media_id, S.token);
    }
    return output.url || "";
  }

  function renderResult() {
    var host = $("fashion-result");
    var body = $("fashion-result-body");
    var title = $("fashion-result-title");
    var actions = $("fashion-result-actions");
    if (!host || !body) return;
    if (!S.job) {
      host.classList.add("hidden");
      if (actions) actions.classList.add("hidden");
      return;
    }
    host.classList.remove("hidden");
    if (title) title.textContent = stateLabel(S.job) + " · " + (S.job.model_label || S.job.model_id || "Ads video");
    var output = outputSource(S.job);
    var hasVideo = !!(output && (S.job.state === "succeeded" || S.job.terminal));
    if (output) {
      body.innerHTML = '<video class="collart-result-video" controls muted loop playsinline src="' +
        esc(output) + '"></video>' +
        '<p class="collart-note">Model image + Product/Props' + (S.reference.url ? " + Reference Video" : "") +
        ' = this generated video. Saved to the Studio Assets library when the provider returns it.</p>';
    } else if (S.job.state === "failed") {
      var message = (S.job.error && (S.job.error.message || S.job.error.code)) || "The provider failed this job.";
      body.innerHTML = '<div class="collart-result-error"><i data-lucide="alert-triangle" class="w-4 h-4"></i><span>' +
        esc(message) + "</span></div>";
    } else if (S.job.terminal && S.job.state === "succeeded") {
      body.innerHTML = '<div class="collart-result-error ok"><i data-lucide="check-circle-2" class="w-4 h-4"></i>' +
        "<span>Completed, but the provider returned no downloadable output.</span></div>";
    } else {
      var elapsed = window.StudioState && window.StudioState.elapsedLabel
        ? window.StudioState.elapsedLabel(S.job.elapsed_seconds)
        : Math.round(S.job.elapsed_seconds || 0) + "s";
      body.innerHTML = '<div class="collart-result-busy"><span class="collart-spinner"></span>' +
        "<div><b>" + esc(stateLabel(S.job)) + "</b><p>" + esc(elapsed) +
        " elapsed. Studio polls the provider; no progress is invented.</p></div></div>";
    }
    if (actions) actions.classList.toggle("hidden", !hasVideo);
    icons();
  }

  /* ------------------------------------------------------------------ */
  /* Bottom dock                                                         */
  /* ------------------------------------------------------------------ */
  function renderDock() {
    var preset = presetById(S.presetId) || {};
    var slots = [
      { ok: !!S.model.url, img: S.model.url, icon: "user-round" },
      { ok: S.productSelected.length > 0, img: S.productSelected[0] || "", icon: "package" },
      { ok: !!S.dressed.url, img: S.dressed.url, icon: "shirt" },
      { ok: !!S.reference.url, img: preset.cover || "", icon: "film" },
      { ok: !!(S.job && S.job.state === "succeeded"), img: "", icon: "clapperboard" }
    ];
    var ready = slots.filter(function (slot) { return slot.ok; }).length;
    var thumbs = $("dock-thumbnails");
    if (thumbs) {
      thumbs.innerHTML = slots.map(function (slot) {
        if (slot.ok && slot.img) {
          return '<span class="collart-dockthumb ready"><img src="' + esc(slot.img) + '" alt=""></span>';
        }
        if (slot.ok) {
          return '<span class="collart-dockthumb ready"><i data-lucide="' + slot.icon + '" class="w-3.5 h-3.5"></i></span>';
        }
        return '<span class="collart-dockthumb"><i data-lucide="' + slot.icon + '" class="w-3.5 h-3.5"></i></span>';
      }).join("");
    }
    var badge = $("ready-badge");
    if (badge) {
      badge.textContent = ready + "/5 ready";
      badge.classList.toggle("all-ready", ready === 5);
    }

    var model = selectedModel();
    var max = model && model.max_images ? model.max_images : 0;
    var images = imageCount();
    var valid = !validateDraft(true);
    var generate = $("generate-btn");
    if (generate) {
      generate.disabled = !valid || S.submitting || S.uploading > 0;
      var span = generate.querySelector("span");
      if (span) {
        span.textContent = S.submitting ? "Submitting…" :
          S.uploading ? "Uploading…" : "Generate Video";
      }
    }
    var status = $("fashion-status");
    if (status && !S.loading && max && images > max) {
      status.textContent = "This engine accepts " + max + " images; the draft needs " + images + ".";
    }
    icons();
  }

  /* ------------------------------------------------------------------ */
  /* Draft actions                                                       */
  /* ------------------------------------------------------------------ */
  function setModel(item) {
    S.model = { url: item.url || "", name: item.name || "" };
    S.modelPresetId = "";
    S.modelPending = null;
    renderModel();
    renderModelGrid();
    renderCarried();
    renderDock();
    renderStatus();
  }

  function setModelPreset(item) {
    S.modelPresetId = item.id;
    S.model = { url: item.cover, name: item.title || item.id };
    syncUI();
  }

  function applyModelEntry(entry) {
    if (!entry) return;
    if (entry.kind === "preset") {
      var preset = findById((S.config && S.config.model_presets) || [], entry.id);
      if (preset) setModelPreset(preset);
      return;
    }
    setModel({ url: entry.cover, name: entry.title });
  }

  function toggleProductSelect(url) {
    if (!url) return;
    var index = S.productSelected.indexOf(url);
    if (index >= 0) S.productSelected.splice(index, 1);
    else S.productSelected.push(url);
    renderProductUploads();
    renderProductResults();
    renderProductPresets();
    renderCarried();
    renderDock();
    renderStatus();
  }

  function removeProductUpload(index) {
    var item = S.productUploads[index];
    if (!item) return;
    S.productUploads.splice(index, 1);
    var selected = S.productSelected.indexOf(item.url);
    if (selected >= 0) S.productSelected.splice(selected, 1);
    renderProductUploads();
    renderProductResults();
    renderProductPresets();
    renderCarried();
    renderDock();
  }

  function discardProductResult(index) {
    var item = S.productResults[index];
    if (!item) return;
    S.productResults.splice(index, 1);
    var selected = S.productSelected.indexOf(item.url);
    if (selected >= 0) S.productSelected.splice(selected, 1);
    renderProductResults();
    renderProductPresets();
    renderCarried();
    renderDock();
  }

  function setDressedFromResult(index) {
    var item = S.dressingResults[index];
    if (!item) return;
    S.dressed = { url: item.url, name: item.name || "Dressed model" };
    renderDressingResults();
    renderCarried();
    renderDock();
    renderStatus();
    toast("Dressed model selected for Production.");
  }

  function discardDressedResult(index) {
    var item = S.dressingResults[index];
    if (!item) return;
    S.dressingResults.splice(index, 1);
    if (S.dressed.url === item.url) S.dressed = { url: "", name: "" };
    renderDressingResults();
    renderCarried();
    renderDock();
  }

  function setReference(item) {
    S.reference = { url: item.url || "", name: item.name || "", duration: item.duration || 0 };
    S.refSkipped = false;
    S.referencePending = null;
    ensureEngineForPool();
    syncUI();
  }

  function clearReference() {
    S.presetId = "";
    S.reference = { url: "", name: "", duration: 0 };
    S.refSkipped = false;
    S.referencePending = null;
    ensureEngineForPool();
    syncUI();
  }

  function skipReference() {
    S.refSkipped = true;
    S.presetId = "";
    S.reference = { url: "", name: "", duration: 0 };
    ensureEngineForPool();
    syncUI();
    goToStep(5);
    toast("Step 4 skipped — Production will generate from your prompt (text/image to video).");
  }

  function selectPreset(item) {
    S.presetId = item.id;
    S.reference = { url: item.video, name: item.title || item.id, duration: item.duration || 0 };
    S.refSkipped = false;
    // Presets were tuned for a specific engine; follow the suggestion.
    if (item.suggested_model_id) {
      var models = (S.config && S.config.models) || [];
      for (var i = 0; i < models.length; i += 1) {
        if (models[i].id === item.suggested_model_id) {
          S.modelId = item.suggested_model_id;
          applyModelDefaults(true);
          break;
        }
      }
    }
    ensureEngineForPool();
    syncUI();
  }

  /* ------------------------------------------------------------------ */
  /* Prompt composition (Step 5)                                         */
  /* ------------------------------------------------------------------ */
  function composedPrompt() {
    var parts = [];
    var final = (($("fashion-final-prompt") || {}).value || "").trim();
    var story = (($("fashion-storyboard") || {}).value || "").trim();
    if (final) parts.push(final);
    if (story) parts.push("Storyboard: " + story);
    if (window.AdsTemplates) {
      var envText = window.AdsTemplates.textFor(window.AdsTemplates.env, S.envTemplate);
      if (envText) parts.push("Model placement & environment: " + envText);
      var vidText = window.AdsTemplates.textFor(window.AdsTemplates.video, S.videoTemplate);
      if (vidText) parts.push("Video direction: " + vidText);
    }
    return parts.join("\n");
  }

  /* ------------------------------------------------------------------ */
  /* Generate + result                                                   */
  /* ------------------------------------------------------------------ */
  function validateDraft(silent) {
    if (S.loading) {
      if (!silent) toast("Studio is still loading.");
      return { message: "Loading." };
    }
    if (!S.freeModels) {
      if (!silent) toast("Loading free engines…");
      return { message: "Loading." };
    }
    var prompt = composedPrompt();
    if (S.reference.url && !identityUrl() && !prompt) {
      if (!silent) { toast("Motion transfer needs a model — pick one in Step 1."); goToStep(1); }
      return { step: 1, message: "Model missing." };
    }
    if (!identityUrl() && !prompt) {
      if (!silent) { toast("Add a model in Step 1 or write the final prompt in Step 5."); goToStep(1); }
      return { step: 1, message: "Nothing to generate." };
    }
    var gen = genEntry("5");
    if (gen.provider === "higgsfield") {
      if (!higgsfieldConnected()) {
        if (!silent) {
          toast("Higgsfield is not connected — save its API key and secret in Provider Setup.");
          goToStep(5);
        }
        return { step: 5, message: "Higgsfield not connected." };
      }
      var needs = genModelNeeds("higgsfield", "video", gen.model);
      if (needs === "reference_video" && !S.reference.url) {
        if (!silent) { toast("This model transfers motion from a reference video — add one in Step 4, or pick a Text/Image → Video model."); goToStep(4); }
        return { step: 4, message: "Reference video missing." };
      }
      if (needs === "image" && !identityUrl()) {
        if (!silent) { toast("This model animates an image — pick a model image in Step 1 first."); goToStep(1); }
        return { step: 1, message: "Model image missing." };
      }
      return null;
    }
    // Free providers (auto / google / pollinations).
    if (gen.provider === "pollinations") {
      if (!silent) { toast("Pollinations has no video models — pick Google, Auto, or Higgsfield as the Step 5 provider."); goToStep(5); }
      return { step: 5, message: "No video models." };
    }
    if (!S.freeModels.google) {
      if (!silent) {
        flagCredentialProblem();
        toast("Free video generation runs on Google Veo — connect Google in Provider Setup (aistudio.google.com, it's free).");
        goToStep(5);
      }
      return { step: 5, message: "Google key missing." };
    }
    if (S.reference.url && !silent) {
      toast("Note: free engines generate from your prompt and model image — the reference clip is used as storyboard context only.");
    }
    return null;
  }

  function parseDuration(value) {
    if (value == null || value === "") return null;
    var number = parseInt(String(value).replace(/[^0-9]/g, ""), 10);
    return Number.isFinite(number) ? number : null;
  }

  function generate() {
    if (S.submitting) return;
    if (validateDraft()) return;
    S.submitting = true;
    renderDock();
    var gen = genEntry("5");
    var submit;
    var engineLabel = gen.provider;
    if (gen.provider === "higgsfield") {
      engineLabel = "Higgsfield · " + gen.model;
      submit = submitHiggsfieldVideo(gen.model);
    } else {
      var engine = gen.model && gen.model !== "auto" ? gen.model : "veo-3.0-fast-generate-001";
      engineLabel = "Veo (Google Flow engine)";
      submit = api("/api/studio/free/jobs", {
        method: "POST",
        body: {
          kind: "video",
          engine: engine,
          prompt: composedPrompt(),
          image_urls: identityUrl() ? [identityUrl()] : [],
          aspect_ratio: ($("fashion-aspect") && $("fashion-aspect").value) || "9:16",
          duration: parseDuration($("fashion-duration") && $("fashion-duration").value)
        }
      }).then(function (data) {
        var job = (data && data.job) || null;
        if (job) job._free = true;
        return job;
      });
    }
    submit
      .then(function (job) {
        S.job = job;
        S.duplicate = false;
        clearCredentialProblem();
        renderResult();
        startPolling();
        toast("Video queued on " + engineLabel + ".");
      })
      .catch(function (err) {
        toast(friendlyError(err));
      })
      .then(function () {
        S.submitting = false;
        renderDock();
      });
  }

  function startPolling() {
    stopPolling();
    S.pollTimer = window.setInterval(function () {
      if (!S.job || !S.job.id) return stopPolling();
      api(jobEndpoint(S.job)).then(function (job) {
        job._free = !!(S.job && S.job._free);
        S.job = job;
        renderResult();
        renderDock();
        if (job.terminal) stopPolling();
      }).catch(function () { /* keep polling; transient read error */ });
    }, POLL_MS);
  }

  function stopPolling() {
    if (S.pollTimer) window.clearInterval(S.pollTimer);
    S.pollTimer = null;
  }

  function resultAction(action) {
    if (!S.job) return;
    var output = outputSource(S.job);
    if (action === "play") {
      var video = document.querySelector("#fashion-result-body video");
      if (video) {
        video.muted = false;
        var attempt = video.play();
        if (attempt && attempt.catch) attempt.catch(function () { /* autoplay blocked */ });
        video.scrollIntoView({ behavior: "smooth", block: "center" });
      }
      return;
    }
    if (action === "edit") {
      goToStep(5);
      var box = $("fashion-final-prompt");
      if (box) {
        box.focus();
        box.scrollIntoView({ behavior: "smooth", block: "center" });
      }
      return;
    }
    if (action === "library") {
      if (!output) { toast("Nothing to save yet."); return; }
      api("/api/studio/library/import", {
        method: "POST",
        body: {
          url: output,
          kind: "video",
          title: "Ads Studio video",
          provider: currentProvider(),
          model_id: (S.job && S.job.model_id) || ""
        }
      }).then(function () { toast("Saved to the Studio Library."); })
        .catch(function (err) { toast(friendlyError(err)); });
      return;
    }
    if (action === "download") {
      if (!output) { toast("Nothing to download yet."); return; }
      var link = document.createElement("a");
      link.href = output;
      link.download = "ads-studio-video.mp4";
      link.target = "_blank";
      link.rel = "noopener";
      document.body.appendChild(link);
      link.click();
      link.remove();
      return;
    }
    if (action === "delete") {
      var output0 = jobOutput(S.job) || {};
      var mediaId = output0.media_id || "";
      var clear = function () {
        S.job = null;
        renderResult();
        renderDock();
        toast("Result deleted.");
      };
      if (mediaId) {
        api("/api/studio/library/" + encodeURIComponent(mediaId), { method: "DELETE" })
          .then(clear)
          .catch(function (err) { toast(friendlyError(err)); clear(); });
      } else {
        clear();
      }
      return;
    }
  }

  /* ------------------------------------------------------------------ */
  /* Shared image job runner (Step 1 create · Step 2 sheet · Step 3 dress)*/
  /* ------------------------------------------------------------------ */
  function promptAspectRatio(prompt) {
    var match = String(prompt || "").match(/\b(\d{1,2}:\d{1,2})\b/);
    return match ? match[1] : "";
  }

  function createImageJob(prompt, refs, step) {
    /* Route the step's image generation through its selected Provider +
       Model: free engines via /api/studio/free/jobs, Higgsfield catalog
       models via /api/studio/jobs with schema-mapped params. */
    return Promise.all([ensureFreeModels(), ensureRegistry()]).then(function () {
      var gen = genEntry(step || 1);
      var aspect = promptAspectRatio(prompt);
      if (gen.provider === "higgsfield" && gen.model && gen.model !== "auto") {
        return submitHiggsfieldImage(prompt, refs, gen.model, aspect);
      }
      var engine = gen.provider === "google" ? "google-gemini-image"
        : (gen.provider === "pollinations" ? (gen.model !== "auto" ? gen.model : "pollinations-flux")
          : (gen.model !== "auto" ? gen.model : "auto"));
      validateFreeEngine(engine, refs);
      return api("/api/studio/free/jobs", {
        method: "POST",
        body: {
          kind: "image",
          engine: engine,
          prompt: prompt,
          image_urls: refs,
          aspect_ratio: aspect
        }
      }).then(function (data) {
        var job = (data && data.job) || null;
        if (job) job._free = true;
        return job;
      });
    });
  }

  function submitHiggsfieldVideo(modelId) {
    if (!higgsfieldConnected()) {
      return Promise.reject(new Error("Higgsfield is not connected — save its API key and secret in Provider Setup first."));
    }
    var needs = genModelNeeds("higgsfield", "video", modelId);
    if (needs === "reference_video" && !S.reference.url) {
      return Promise.reject(new Error("This model transfers motion from a reference video — add one in Step 4 first, or pick a Text/Image → Video model."));
    }
    if (needs === "image" && !identityUrl()) {
      return Promise.reject(new Error("This model animates an image — pick a model image in Step 1 first."));
    }
    var products = productUrls();
    var draft = {
      preset: S.presetId,
      model_preset: S.modelPresetId,
      model: identityUrl(),
      scene_image: "",
      outfits: products.length ? [{ name: "Product/Props", preset: "", images: products }] : [],
      reference_video: S.reference.url,
      template: "",
      prompt: composedPrompt(),
      resolution: ($("fashion-resolution") && $("fashion-resolution").value) || "",
      duration: parseDuration($("fashion-duration") && $("fashion-duration").value),
      aspect_ratio: ($("fashion-aspect") && $("fashion-aspect").value) || "",
      generate_audio: !!($("fashion-audio") && $("fashion-audio").checked)
    };
    return api("/api/studio/fashion/jobs", {
      method: "POST",
      body: { provider: "higgsfield", model_id: modelId, draft: draft, auto_download: true }
    }).then(function (data) { return (data && data.job) || null; });
  }

  function jobEndpoint(job) {
    if (job && job._free) return "/api/studio/free/jobs/" + encodeURIComponent(job.id);
    return "/api/studio/jobs/" + encodeURIComponent(job.id);
  }

  function watchJob(job, onTick) {
    return new Promise(function (resolve, reject) {
      if (!job || !job.id) {
        reject(new Error("The engine did not return a job."));
        return;
      }
      // Bounded polling: the backend fails a job after 8 consecutive poll
      // errors, so the frontend mirrors that instead of spinning forever on
      // a vanished backend or a deleted job record.
      var MAX_FAILURES = 8;
      var failures = 0;
      var timer = window.setInterval(function () {
        api(jobEndpoint(job)).then(function (fresh) {
          failures = 0;
          fresh._free = !!job._free;
          job = fresh;
          if (onTick) {
            try { onTick(job); } catch (err) { /* rendering must never kill polling */ }
          }
          if (job.terminal) {
            window.clearInterval(timer);
            if (job.state === "succeeded") resolve(job);
            else reject(new Error((job.error && job.error.message) || "Generation failed."));
          }
        }).catch(function (err) {
          failures += 1;
          if (err && err.status === 404) {
            window.clearInterval(timer);
            reject(new Error("This job no longer exists on the server."));
            return;
          }
          if (failures >= MAX_FAILURES) {
            window.clearInterval(timer);
            reject(new Error("Lost contact with the backend while waiting for this job. Check the connection and reopen History."));
          }
          /* transient read error: keep polling within the failure budget */
        });
      }, POLL_MS);
    });
  }

  function jobOutputUrls(job) {
    var outs = (job && job.outputs) || [];
    var urls = [];
    for (var i = 0; i < outs.length; i += 1) {
      var out = outs[i] || {};
      if (out.url) urls.push(out.url);
      else if (out.media_id && window.StudioState && window.StudioState.mediaUrl) {
        urls.push(window.StudioState.mediaUrl(out.media_id, S.token));
      }
    }
    return urls;
  }

  function harvestImages(job, target, fallbackName, presetKind) {
    var urls = jobOutputUrls(job);
    if (!urls.length) {
      toast("The image model returned no output.");
      return;
    }
    clearCredentialProblem();
    var prompt = job.prompt || "";
    urls.forEach(function (url) {
      var item = { url: url, name: fallbackName, prompt: prompt };
      target.unshift(item);
      schedulePresetSave(presetKind, item, "generated");
    });
    syncUI();
  }

  /* ------------------------------------------------------------------ */
  /* Step 1 · Create Model (character sheet)                             */
  /* ------------------------------------------------------------------ */
  function renderCreateRef() {
    var wrap = $("fashion-create-ref");
    if (!wrap) return;
    wrap.classList.toggle("hidden", !S.createRef.url && !S.createRefPending);
    var thumb = $("fashion-create-ref-thumb");
    if (thumb) {
      thumb.src = (S.createRefPending && S.createRefPending.url) || S.createRef.url || "";
    }
    var name = $("fashion-create-ref-name");
    if (name) {
      name.textContent = S.createRefPending
        ? "Uploading " + (S.createRefPending.name || "reference") + "…"
        : (S.createRef.name || "Reference image");
    }
  }

  function renderCreate() {
    renderCreateRef();
    var button = $("fashion-create-generate");
    if (button) {
      button.disabled = S.creating || S.uploading > 0;
      var span = button.querySelector("span");
      if (span) span.textContent = S.creating ? "Starting…" : (S.uploading > 0 ? "Uploading…" : "Generate Model");
    }
  }

  function renderCreateResult() {
    closeModelMenu();
    var host = $("fashion-create-result");
    if (!host) return;
    var job = S.createJob;
    var busy = !!(job && !job.terminal);
    if (!busy && !S.createResults.length) {
      host.classList.add("hidden");
      host.innerHTML = "";
      return;
    }
    host.classList.remove("hidden");
    var html = "";
    if (busy) {
      var elapsed = job.elapsed_seconds ? Math.round(job.elapsed_seconds) + "s elapsed — " : "";
      html += '<div class="collart-createbusy"><span class="collart-spinner"></span>' +
        "<div><b>" + esc(stateLabel(job)) + "</b><p>" + esc(elapsed) + "generating with " +
        esc(job.model_label || job.model_id || "the image model") + ".</p></div></div>";
    }
    html += S.createResults.map(function (result, index) {
      return '<div class="collart-tilewrap">' +
        '<div class="collart-tile is-static' + (S.model.url === result.url ? " is-active" : "") +
        '" data-created-pick="' + index + '" title="Click to select this model">' +
        '<span class="collart-tile-media"><img src="' + esc(result.url) + '" alt="" loading="lazy"></span>' +
        '<span class="collart-tile-badges"><span class="collart-badge custom">GENERATED</span></span>' +
        '<span class="collart-tile-name">' + esc(result.name) + "</span>" +
        "</div>" +
        '<button type="button" class="collart-kebab" data-create-kebab="' + index +
        '" title="Image actions" aria-label="Image actions"><i data-lucide="more-horizontal" class="w-3.5 h-3.5"></i></button>' +
        "</div>";
    }).join("");
    host.innerHTML = html;
    icons();
  }

  function generateModel() {
    if (S.creating) return;
    var prompt = (($("fashion-create-prompt") || {}).value || "").trim();
    if (!prompt) { toast("Describe the model to create — or load Prompt 1."); return; }
    var hasRef = !!S.createRef.url;
    S.creating = true;
    renderCreate();
    var refs = hasRef ? [S.createRef.url] : [];
    createImageJob(prompt, refs, 1).then(function (job) {
      S.createJob = job;
      renderCreateResult();
      return watchJob(job, function (fresh) { S.createJob = fresh; renderCreateResult(); })
        .then(function (done) {
          S.createJob = null;
          harvestImages(done, S.createResults, "Created model", "model");
          toast("Model created — click an image to select it, or use the ⋯ menu to add it to the presets.");
        });
    }).catch(function (err) {
      toast(friendlyError(err));
      S.createJob = null;
      renderCreateResult();
    }).then(function () {
      S.creating = false;
      renderCreate();
      renderCreateResult();
    });
  }

  function addGeneratedToPresets(index) {
    var result = S.createResults[index];
    if (!result) return;
    askConfirm({
      title: "Add to Preset Models?",
      message: "The generated image will be saved to your preset models and can be picked in Step 1 from now on.",
      confirmLabel: "Add to presets"
    }).then(function (ok) {
      if (!ok) return;
      saveToLibrary(result.url, result.name, "generated", result.prompt, "model").then(function () {
        toast("Saved to Preset Models.");
        switchModelTab("preset");
      });
    });
  }

  function selectCreatedModel(index) {
    var result = S.createResults[index];
    if (!result) return;
    setModel({ url: result.url, name: result.name });
    toast("Model selected — continue in Product/Props (Step 2).");
  }

  function discardCreatedModel(index) {
    var result = S.createResults[index];
    if (!result) return;
    askConfirm({
      title: "Discard this image?",
      message: "The generated image will be removed from this list. Images already added to the presets stay there.",
      confirmLabel: "Discard",
      danger: true
    }).then(function (ok) {
      if (!ok) return;
      S.createResults.splice(index, 1);
      renderCreateResult();
    });
  }

  /* ------------------------------------------------------------------ */
  /* Step 2 · Product uploads + product sheet                            */
  /* ------------------------------------------------------------------ */
  function addProductFiles(files) {
    var list = Array.prototype.slice.call(files || []);
    if (!list.length) return;
    /* Show every file instantly from its local blob, then upload in
       parallel; each thumb flips to its stored URL as it lands. */
    var slots = list.map(function (file) {
      var slot = { url: localPreviewUrl(file), name: file.name, pending: true };
      S.productUploads.unshift(slot);
      return { slot: slot, file: file };
    });
    renderProductUploads();
    renderDock();
    Promise.allSettled(slots.map(function (entry) {
      return uploadFile(entry.file).then(function (item) {
        var wasSelected = S.productSelected.indexOf(entry.slot.url) !== -1;
        if (wasSelected) S.productSelected.splice(S.productSelected.indexOf(entry.slot.url), 1);
        entry.slot.url = item.url;
        entry.slot.name = item.name;
        delete entry.slot.pending;
        if (S.productSelected.indexOf(item.url) === -1) S.productSelected.push(item.url);
        schedulePresetSave("product", item, "upload");
        renderProductUploads();
        renderCarried();
        renderDock();
      });
    })).then(function (results) {
      results.forEach(function (result, index) {
        if (result.status === "rejected") {
          var at = S.productUploads.indexOf(slots[index].slot);
          if (at >= 0) S.productUploads.splice(at, 1);
          toast(friendlyError(results[index].reason));
        }
      });
      renderProductUploads();
      renderProductPresets();
      renderCarried();
      renderDock();
      renderStatus();
    });
  }

  /* Add an already-stored product image (for example a Shopee offer imported
     into the local media library) without re-uploading its bytes. Keeps the
     same selection semantics as a manual upload so Steps 3–5 carry it. */
  function addProductUrl(url, name, options) {
    url = String(url || "");
    if (!url) return false;
    var opts = options || {};
    var existing = null;
    for (var i = 0; i < S.productUploads.length; i += 1) {
      if (S.productUploads[i].url === url) { existing = S.productUploads[i]; break; }
    }
    if (!existing) {
      existing = { url: url, name: name || "Shopee product", source: opts.source || "shopee" };
      S.productUploads.unshift(existing);
    }
    if (S.productSelected.indexOf(url) === -1) S.productSelected.push(url);
    renderProductUploads();
    renderCarried();
    renderDock();
    renderStatus();
    return true;
  }

  function generateProductSheet() {
    if (S.productCreating) return;
    var prompt = (($("fashion-product-prompt") || {}).value || "").trim() || PROMPT_2;
    var refs = S.productUploads.map(function (item) { return item.url; });
    if (!refs.length) refs = productUrls();
    if (!refs.length) { toast("Upload product/props images first (left panel)."); return; }
    S.productCreating = true;
    syncUI();
    createImageJob(prompt, refs, 2).then(function (job) {
      return watchJob(job).then(function (done) {
        harvestImages(done, S.productResults, "Product sheet", "product");
        toast("Product sheet created — click it to select it for the next steps.");
      });
    }).catch(function (err) { toast(friendlyError(err)); }).then(function () {
      S.productCreating = false;
      syncUI();
    });
  }

  /* ------------------------------------------------------------------ */
  /* Step 3 · Dressing                                                   */
  /* ------------------------------------------------------------------ */
  function generateDressing() {
    if (S.dressingCreating) return;
    if (!identityUrl()) {
      toast("Pick a model in Step 1 first.");
      goToStep(1);
      return;
    }
    var prompt = (($("fashion-dressing-prompt") || {}).value || "").trim() || PROMPT_3;
    var refs = [identityUrl()].concat(productUrls());
    refs = refs.filter(function (url, index) { return refs.indexOf(url) === index; });
    S.dressingCreating = true;
    syncUI();
    createImageJob(prompt, refs, 3).then(function (job) {
      return watchJob(job).then(function (done) {
        var urls = jobOutputUrls(done);
        if (!urls.length) {
          toast("The image model returned no output.");
          return;
        }
        urls.forEach(function (url) {
          var item = { url: url, name: "Dressed model", prompt: done.prompt || prompt };
          S.dressingResults.unshift(item);
          schedulePresetSave("dressed", item, "generated");
        });
        S.dressed = { url: S.dressingResults[0].url, name: S.dressingResults[0].name };
        toast("Dressed model selected — click another result to switch.");
      });
    }).catch(function (err) { toast(friendlyError(err)); }).then(function () {
      S.dressingCreating = false;
      syncUI();
    });
  }

  /* ------------------------------------------------------------------ */
  /* Per-image action menu (⋯) + confirmation modal                      */
  /* ------------------------------------------------------------------ */
  var confirmState = null;

  function closeModelMenu() {
    var menu = $("fashion-kebab-menu");
    if (!menu) return;
    menu.classList.add("hidden");
    menu.innerHTML = "";
    var host = $("studio-panel-fashion");
    if (host && menu.parentElement !== host) host.appendChild(menu); // park it where re-renders can't destroy it
  }

  function openKebabMenu(container, items) {
    var menu = $("fashion-kebab-menu");
    if (!menu || !container) return;
    closeModelMenu();
    menu.innerHTML = items.map(function (item) {
      return '<button type="button" class="collart-kebabmenu-item' + (item.danger ? " danger" : "") +
        '" data-model-action="' + esc(item.action) + '" data-model-key="' + esc(item.key || "") + '" role="menuitem">' +
        '<i data-lucide="' + esc(item.icon || "circle-dot") + '" class="w-3.5 h-3.5"></i>' + esc(item.label) + "</button>";
    }).join("");
    container.appendChild(menu);
    menu.classList.remove("hidden");
    icons();
  }

  function toggleModelMenu(key, anchor) {
    if (S.menuKey === key && !$("fashion-kebab-menu").classList.contains("hidden")) { closeModelMenu(); return; }
    var entry = findModelEntry(key);
    if (!entry) return;
    S.menuKey = key;
    var container = anchor.closest(".collart-tilewrap");
    openKebabMenu(container, [
      { action: "select", key: key, label: "Select for next step", icon: "check" },
      {
        action: "delete", key: key, icon: "trash-2", danger: true,
        label: entry.kind === "custom" ? "Delete model" : "Remove preset"
      }
    ]);
  }

  function toggleCreateMenu(index, anchor) {
    var menuKey = "created:" + index;
    if (S.menuKey === menuKey && !$("fashion-kebab-menu").classList.contains("hidden")) { closeModelMenu(); return; }
    if (!S.createResults[index]) return;
    S.menuKey = menuKey;
    var container = anchor.closest(".collart-tilewrap");
    openKebabMenu(container, [
      { action: "add-generated", key: String(index), label: "Add to Preset Models", icon: "folder-plus" },
      { action: "select-generated", key: String(index), label: "Select for next step", icon: "check" },
      { action: "discard-generated", key: String(index), label: "Discard image", icon: "trash-2", danger: true }
    ]);
  }

  function runModelAction(action, key) {
    closeModelMenu();
    if (action === "select") { selectModelForNext(findModelEntry(key)); return; }
    if (action === "delete") { deleteModelEntry(findModelEntry(key)); return; }
    if (action === "add-generated") { addGeneratedToPresets(Number(key)); return; }
    if (action === "select-generated") { selectCreatedModel(Number(key)); return; }
    if (action === "discard-generated") { discardCreatedModel(Number(key)); return; }
  }

  function askConfirm(options) {
    var modal = $("fashion-modal");
    if (!modal) return Promise.resolve(true);
    if (confirmState) resolveConfirm(false);
    var title = $("fashion-modal-title");
    var message = $("fashion-modal-message");
    var confirm = $("fashion-modal-confirm");
    if (title) title.textContent = options.title || "Are you sure?";
    if (message) message.textContent = options.message || "";
    if (confirm) {
      confirm.textContent = options.confirmLabel || "Confirm";
      confirm.classList.toggle("danger", !!options.danger);
    }
    modal.classList.remove("hidden");
    return new Promise(function (resolve) {
      confirmState = { resolve: resolve };
    });
  }

  function resolveConfirm(result) {
    if (!confirmState) return;
    var resolve = confirmState.resolve;
    confirmState = null;
    var modal = $("fashion-modal");
    if (modal) modal.classList.add("hidden");
    resolve(result);
  }

  function selectModelForNext(entry) {
    if (!entry) return;
    askConfirm({
      title: "Use this model for the next step?",
      message: '"' + (entry.title || "Model") + '" will be the model in Product/Props.',
      confirmLabel: "Use model"
    }).then(function (ok) {
      if (!ok) return;
      applyModelEntry(entry);
      goToStep(2);
      toast("Model selected — continue in Product/Props.");
    });
  }

  function deleteModelEntry(entry) {
    if (!entry) return;
    var isCustom = entry.kind === "custom";
    askConfirm({
      title: isCustom ? "Delete this model?" : "Remove this preset model?",
      message: isCustom
        ? '"' + entry.title + '" will be removed from your model library.'
        : '"' + entry.title + '" will be removed from the preset picker.',
      confirmLabel: "Delete",
      danger: true
    }).then(function (ok) {
      if (!ok) return;
      if (isCustom) {
        api("/api/studio/fashion/model-library/" + encodeURIComponent(entry.id), { method: "DELETE" })
          .then(function () { return loadLibrary(true); })
          .then(function () {
            if (S.model.url === entry.cover) setModel({ url: "", name: "" });
            toast("Model deleted.");
          })
          .catch(function (err) { toast(friendlyError(err)); });
      } else {
        api("/api/studio/fashion/model-library/hide", {
          method: "POST",
          body: { preset_id: entry.id, hidden: true }
        }).then(function () { return loadLibrary(true); })
          .then(function () { toast("Preset model removed."); })
          .catch(function (err) { toast(friendlyError(err)); });
      }
    });
  }

  /* ------------------------------------------------------------------ */
  /* Assets dashboard (Creations / Uploads)                              */
  /* ------------------------------------------------------------------ */
  function fetchAssets(role) {
    return api("/api/studio/library?role=" + role + "&limit=60").then(function (data) {
      return (data && data.items) || [];
    }).catch(function () { return []; });
  }

  function showAssets() {
    if (!S.initialized) init();
    loadHighlights();
    S.assetsLoading = true;
    renderAssets();
    Promise.all([fetchAssets("output"), fetchAssets("input")]).then(function (results) {
      S.assetsItems = { output: results[0], input: results[1] };
      S.assetsLoading = false;
      pruneAssetState();
      renderAssets();
    });
  }

  function mediaHref(item) {
    if (item.id && window.StudioState && window.StudioState.mediaUrl) {
      return window.StudioState.mediaUrl(item.id, S.token);
    }
    return item.url || item.remote_url || "";
  }

  function assetMatchesTag(item) {
    if (S.assetTag === "all") return true;
    if (S.assetTag === "videos") return item.kind === "video";
    return item.kind === "image";
  }

  function assetLabel(item) {
    return item.title || item.filename || item.id;
  }

  function sortAssetItems(items) {
    var sorted = items.slice();
    if (S.assetSort === "oldest") {
      sorted.sort(function (a, b) { return (a.created_at || 0) - (b.created_at || 0); });
    } else if (S.assetSort === "name-asc" || S.assetSort === "name-desc") {
      var dir = S.assetSort === "name-asc" ? 1 : -1;
      sorted.sort(function (a, b) {
        return dir * String(assetLabel(a)).localeCompare(String(assetLabel(b)), undefined, { sensitivity: "base" });
      });
    } else {
      // Default: newest first (also the library API's default order).
      sorted.sort(function (a, b) { return (b.created_at || 0) - (a.created_at || 0); });
    }
    return sorted;
  }

  function isAssetSelected(item) { return !!S.assetSelection[item.id]; }

  function isAssetHighlighted(item) { return !!S.assetHighlights[item.id]; }

  function renderAssetGrid(items) {
    return items.map(function (item) {
      var href = mediaHref(item);
      var label = assetLabel(item);
      var id = item.id;
      var media = item.kind === "video"
        ? '<video src="' + esc(href) + '" muted playsinline preload="metadata"></video>'
        : '<img src="' + esc(href) + '" alt="" loading="lazy" draggable="false">';
      var selected = isAssetSelected(item);
      var highlighted = isAssetHighlighted(item);
      var cardClass = "collart-assetcard" +
        (selected ? " is-selected" : "") +
        (highlighted ? " is-highlighted" : "");
      return '<div class="' + cardClass + '" data-asset-id="' + esc(id) + '">' +
        '<input type="checkbox" class="collart-assetcheck" data-asset-check="' + esc(id) + '"' +
        (selected ? " checked" : "") +
        ' title="Select" aria-label="Select ' + esc(label) + '">' +
        '<a class="collart-assetmedia" href="' + esc(href) + '" target="_blank" rel="noopener noreferrer" ' +
        'title="' + esc(label) + ' — drag across cards to highlight for deletion">' +
        media +
        '<span class="collart-assetlabel">' + esc(label) + "</span>" +
        "</a>" +
        "</div>";
    }).join("");
  }

  function renderAssets() {
    var creations = sortAssetItems((S.assetsItems.output || []).filter(assetMatchesTag));
    var uploads = sortAssetItems((S.assetsItems.input || []).filter(assetMatchesTag));

    var tabCreations = $("assets-tab-creations");
    var tabUploads = $("assets-tab-uploads");
    if (tabCreations) tabCreations.classList.toggle("is-active", S.assetsTab === "creations");
    if (tabUploads) tabUploads.classList.toggle("is-active", S.assetsTab === "uploads");

    Array.prototype.forEach.call(document.querySelectorAll("[data-asset-tag]"), function (button) {
      button.classList.toggle("is-active", button.getAttribute("data-asset-tag") === S.assetTag);
    });

    var creationsContent = $("assets-creations-content");
    var uploadsContent = $("assets-uploads-content");
    if (creationsContent) creationsContent.classList.toggle("hidden", S.assetsTab !== "creations");
    if (uploadsContent) uploadsContent.classList.toggle("hidden", S.assetsTab !== "uploads");

    var creationsEmpty = $("assets-creations-empty");
    var creationsGrid = $("assets-creations-grid");
    if (creationsEmpty) {
      creationsEmpty.classList.toggle("hidden", S.assetsLoading || creations.length > 0);
      var heading = creationsEmpty.querySelector("h2");
      if (heading && S.assetsLoading) heading.textContent = "Loading your creations…";
    }
    if (creationsGrid) {
      creationsGrid.classList.toggle("hidden", creations.length === 0);
      creationsGrid.innerHTML = renderAssetGrid(creations);
    }

    var uploadsEmpty = $("assets-uploads-empty");
    var uploadsGrid = $("assets-uploads-grid");
    if (uploadsEmpty) {
      uploadsEmpty.classList.toggle("hidden", S.assetsLoading || uploads.length > 0);
      var uploadsHeading = uploadsEmpty.querySelector("h2");
      if (uploadsHeading && S.assetsLoading) uploadsHeading.textContent = "Loading your uploads…";
    }
    if (uploadsGrid) {
      uploadsGrid.classList.toggle("hidden", uploads.length === 0);
      uploadsGrid.innerHTML = renderAssetGrid(uploads);
    }
    renderAssetsToolbar(creations, uploads);
    icons();
  }

  /* ------------------------------------------------------------------ */
  /* Assets toolbar: Select All · counts · Sort · Delete                 */
  /* ------------------------------------------------------------------ */
  function visibleItems() {
    var active = S.assetsTab === "uploads"
      ? (S.assetsItems.input || [])
      : (S.assetsItems.output || []);
    return sortAssetItems(active.filter(assetMatchesTag));
  }

  function pruneAssetState() {
    var known = {};
    (S.assetsItems.output || []).forEach(function (item) { known[item.id] = true; });
    (S.assetsItems.input || []).forEach(function (item) { known[item.id] = true; });
    Object.keys(S.assetSelection).forEach(function (id) {
      if (!known[id]) delete S.assetSelection[id];
    });
    Object.keys(S.assetHighlights).forEach(function (id) {
      if (!known[id]) delete S.assetHighlights[id];
    });
  }

  /* Delete targets: the union of the three selection controls — per-item
     Select checkboxes (including everything chosen via Select All) and the
     persisted Highlight stars. */
  function assetTargetIds() {
    var ids = {};
    Object.keys(S.assetSelection).forEach(function (id) {
      if (S.assetSelection[id]) ids[id] = true;
    });
    Object.keys(S.assetHighlights).forEach(function (id) {
      if (S.assetHighlights[id]) ids[id] = true;
    });
    return Object.keys(ids);
  }

  function renderAssetsToolbar(creations, uploads) {
    var items = S.assetsTab === "uploads" ? uploads : creations;

    var selectAll = $("assets-select-all");
    if (selectAll) {
      var selectedInView = items.filter(isAssetSelected).length;
      selectAll.disabled = items.length === 0;
      selectAll.checked = items.length > 0 && selectedInView === items.length;
      selectAll.indeterminate = selectedInView > 0 && selectedInView < items.length;
    }

    var count = $("assets-selection-count");
    if (count) {
      var selectedTotal = assetTargetIds().filter(function (id) {
        return S.assetSelection[id];
      }).length;
      var highlightedTotal = Object.keys(S.assetHighlights).filter(function (id) {
        return S.assetHighlights[id];
      }).length;
      var parts = [];
      if (selectedTotal) parts.push(selectedTotal + " selected");
      if (highlightedTotal) parts.push(highlightedTotal + " highlighted");
      count.textContent = parts.join(" · ");
      count.hidden = parts.length === 0;
    }

    var clearHighlights = $("assets-clear-highlights");
    if (clearHighlights) {
      var anyHighlight = Object.keys(S.assetHighlights).some(function (id) {
        return S.assetHighlights[id];
      });
      clearHighlights.classList.toggle("hidden", !anyHighlight);
    }

    var sort = $("assets-sort");
    if (sort) sort.value = S.assetSort;

    var del = $("assets-delete");
    if (del) {
      var targets = assetTargetIds().length;
      del.disabled = targets === 0 || S.assetsDeleting;
      var label = del.querySelector("span");
      if (label) label.textContent = targets > 0 ? "Delete (" + targets + ")" : "Delete";
    }
  }

  function toggleAssetSelection(id, checked) {
    if (!id) return;
    if (checked) S.assetSelection[id] = true;
    else delete S.assetSelection[id];
    renderAssets();
  }

  function toggleSelectAll(checked) {
    visibleItems().forEach(function (item) {
      if (checked) S.assetSelection[item.id] = true;
      else delete S.assetSelection[item.id];
    });
    renderAssets();
  }

  /* ------------------------------------------------------------------ */
  /* Drag-to-highlight (marquee): drag a rectangle across cards to mark  */
  /* them for deletion. Option/Alt-drag unmarks. Highlights persist in   */
  /* localStorage exactly like the previous star toggles. A stationary  */
  /* click still opens the media; Escape cancels an in-progress drag.    */
  /* ------------------------------------------------------------------ */
  var MARQUEE_THRESHOLD = 4;
  var marquee = null;

  function rectsIntersect(a, b) {
    return a.left < b.right - 1 && a.right > b.left + 1 &&
           a.top < b.bottom - 1 && a.bottom > b.top + 1;
  }

  function onAssetGridPointerDown(grid, event) {
    if (event.button !== 0) return;
    if (event.target.closest("[data-asset-check]")) return;
    event.preventDefault(); // no text selection, no native image/link drag
    var snapshot = {};
    Object.keys(S.assetHighlights).forEach(function (id) {
      snapshot[id] = true;
    });
    marquee = {
      grid: grid,
      startX: event.clientX,
      startY: event.clientY,
      removeMode: event.altKey,
      snapshot: snapshot,
      overlay: null,
      active: false
    };
    try { grid.setPointerCapture(event.pointerId); } catch (err) { /* mouse fallback is fine */ }
    grid.addEventListener("pointermove", onMarqueeMove);
    grid.addEventListener("pointerup", onMarqueeEnd);
    grid.addEventListener("pointercancel", onMarqueeCancel);
    document.addEventListener("keydown", onMarqueeCancelKey, true);
  }

  function beginMarqueeOverlay() {
    var overlay = document.createElement("div");
    overlay.className = "collart-marquee is-active";
    document.body.appendChild(overlay);
    document.body.classList.add("is-marqueeing");
    marquee.overlay = overlay;
    marquee.active = true;
  }

  function updateMarquee(event) {
    var m = marquee;
    if (!m) return;
    var left = Math.min(m.startX, event.clientX);
    var top = Math.min(m.startY, event.clientY);
    var width = Math.abs(event.clientX - m.startX);
    var height = Math.abs(event.clientY - m.startY);
    m.overlay.style.left = left + "px";
    m.overlay.style.top = top + "px";
    m.overlay.style.width = width + "px";
    m.overlay.style.height = height + "px";
    var rect = { left: left, top: top, right: left + width, bottom: top + height };
    Array.prototype.forEach.call(m.grid.querySelectorAll(".collart-assetcard"), function (card) {
      var id = card.getAttribute("data-asset-id");
      if (!id) return;
      var hit = rectsIntersect(rect, card.getBoundingClientRect());
      var keep = m.removeMode ? (!!m.snapshot[id] && !hit) : (!!m.snapshot[id] || hit);
      if (keep) {
        S.assetHighlights[id] = true;
        card.classList.add("is-highlighted");
      } else {
        delete S.assetHighlights[id];
        card.classList.remove("is-highlighted");
      }
    });
  }

  function endMarquee(commit) {
    var m = marquee;
    if (!m) return;
    marquee = null;
    m.grid.removeEventListener("pointermove", onMarqueeMove);
    m.grid.removeEventListener("pointerup", onMarqueeEnd);
    m.grid.removeEventListener("pointercancel", onMarqueeCancel);
    document.removeEventListener("keydown", onMarqueeCancelKey, true);
    document.body.classList.remove("is-marqueeing");
    if (m.overlay) m.overlay.remove();
    if (!m.active) return;
    if (commit === false) {
      S.assetHighlights = m.snapshot;
    } else {
      saveHighlights();
    }
    renderAssets();
    // The drag began on a card: swallow the click that follows mouseup so
    // the media link does not open after a marquee gesture.
    var timer = setTimeout(cleanup, 0);
    function swallow(e) {
      e.preventDefault();
      e.stopPropagation();
      cleanup();
    }
    function cleanup() {
      clearTimeout(timer);
      document.removeEventListener("click", swallow, true);
    }
    document.addEventListener("click", swallow, true);
  }

  function onMarqueeMove(event) {
    if (!marquee) return;
    if (!marquee.active) {
      if (Math.abs(event.clientX - marquee.startX) < MARQUEE_THRESHOLD &&
          Math.abs(event.clientY - marquee.startY) < MARQUEE_THRESHOLD) return;
      beginMarqueeOverlay();
    }
    event.preventDefault();
    updateMarquee(event);
  }

  function onMarqueeEnd() {
    if (!marquee) return;
    endMarquee(true);
  }

  function onMarqueeCancel() {
    if (!marquee) return;
    endMarquee(false);
  }

  function onMarqueeCancelKey(event) {
    if (event.key !== "Escape" || !marquee || !marquee.active) return;
    event.preventDefault();
    endMarquee(false);
  }

  function clearAssetHighlights() {
    S.assetHighlights = {};
    saveHighlights();
    renderAssets();
  }

  function deleteSelectedAssets() {
    if (S.assetsDeleting) return;
    var ids = assetTargetIds();
    if (!ids.length) return;
    askConfirm({
      title: "Delete " + ids.length + " item" + (ids.length === 1 ? "" : "s") + "?",
      message: "Every selected and highlighted media will be permanently removed from the library. This cannot be undone.",
      confirmLabel: "Delete",
      danger: true
    }).then(function (ok) {
      if (!ok) return;
      S.assetsDeleting = true;
      renderAssets();
      var done = 0;
      var failed = 0;
      Promise.all(ids.map(function (id) {
        return api("/api/studio/library/" + encodeURIComponent(id), { method: "DELETE" }).then(function () {
          done++;
          delete S.assetSelection[id];
          delete S.assetHighlights[id];
        }).catch(function () { failed++; });
      })).then(function () {
        S.assetsDeleting = false;
        saveHighlights();
        if (failed) {
          toast("Deleted " + done + " item" + (done === 1 ? "" : "s") + "; " + failed + " could not be deleted.");
        } else {
          toast("Deleted " + done + " item" + (done === 1 ? "" : "s") + ".");
        }
        showAssets();
      });
    });
  }

  function switchAssetsTab(tab) {
    S.assetsTab = tab === "uploads" ? "uploads" : "creations";
    renderAssets();
  }

  function filterAssetsTag(tag) {
    S.assetTag = tag || "all";
    renderAssets();
  }

  /* ------------------------------------------------------------------ */
  /* Preset Video browse page (default preview page)                     */
  /* ------------------------------------------------------------------ */
  function showPresetPage() {
    if (!S.initialized) init();
    var grid = $("preset-page-grid");
    if (!grid) return;
    var videos = (S.config && S.config.presets) || [];
    if (!videos.length) {
      grid.innerHTML = '<p class="collart-note">No presets available yet.</p>';
      return;
    }
    grid.innerHTML = videos.map(function (item) {
      var active = item.id === S.presetId ? " is-active" : "";
      var badge = item.vip
        ? '<span class="collart-badge brand">VIP</span>'
        : '<span class="collart-badge orange">FREE TRIAL</span>';
      return '<button type="button" class="collart-tile' + active + '" data-page-preset-id="' +
        esc(item.id) + '" title="' + esc(item.title) + '">' +
        '<span class="collart-tile-media">' +
        (item.cover ? '<img src="' + esc(item.cover) + '" alt="" loading="lazy">' : "") +
        "</span>" +
        '<span class="collart-tile-badges">' + badge +
        '<span class="collart-badge dark">' + item.outfits + " Outfit" + (item.outfits > 1 ? "s" : "") + "</span></span>" +
        '<span class="collart-tile-name">' + esc(item.title) + "</span>" +
        "</button>";
    }).join("");
    icons();
  }

  function presetPageSelect(id) {
    var preset = presetById(id);
    if (!preset) return;
    selectPreset(preset);
    toast("Preset " + preset.id + " selected — continue in Reference Video (Step 4).");
    if (window.Studio && window.Studio.setTab) window.Studio.setTab("fashion");
  }

  /* ------------------------------------------------------------------ */
  /* Small utils                                                         */
  /* ------------------------------------------------------------------ */
  function findById(items, id) {
    for (var i = 0; i < items.length; i += 1) {
      if (items[i].id === id) return items[i];
    }
    return null;
  }

  function loadToken() {
    return api("/api/auth/session").then(function (data) {
      S.token = (data && data.token) || null;
    }).catch(function () { S.token = null; });
  }

  function seedPrompt(id, text) {
    var box = $(id);
    if (!box) return;
    box.value = text;
    box.focus();
  }

  /* ------------------------------------------------------------------ */
  /* Events                                                              */
  /* ------------------------------------------------------------------ */
  function bind() {
    // The stepper chips and the bottom dock (Previous / Next / Generate) sit
    // outside #studio-panel-fashion, so delegated clicks must be bound to the
    // whole Studio view -- otherwise "Next" never advances the workflow.
    var root = $("studio-view") || $("studio-panel-fashion");
    if (!root) return;

    var assetsPanel = $("studio-panel-assets");
    if (assetsPanel) {
      assetsPanel.addEventListener("click", function (event) {
        var tab = event.target.closest("[data-assets-tab]");
        if (tab) { switchAssetsTab(tab.getAttribute("data-assets-tab")); return; }
        var tag = event.target.closest("[data-asset-tag]");
        if (tag) { filterAssetsTag(tag.getAttribute("data-asset-tag")); return; }
        if (event.target.closest("#assets-clear-highlights")) { clearAssetHighlights(); return; }
        if (event.target.closest("#assets-delete")) { deleteSelectedAssets(); return; }
      });
      assetsPanel.addEventListener("change", function (event) {
        var target = event.target;
        if (!target) return;
        if (target.id === "assets-select-all") { toggleSelectAll(target.checked); return; }
        if (target.id === "assets-sort") {
          S.assetSort = target.value || "newest";
          renderAssets();
          return;
        }
        var check = target.closest ? target.closest("[data-asset-check]") : null;
        if (check) toggleAssetSelection(check.getAttribute("data-asset-check"), check.checked);
      });
      // Drag-to-highlight lives on each grid: mousedown + drag draws a
      // marquee that marks every card it touches.
      ["assets-creations-grid", "assets-uploads-grid"].forEach(function (gridId) {
        var grid = $(gridId);
        if (!grid) return;
        grid.addEventListener("pointerdown", function (event) {
          onAssetGridPointerDown(grid, event);
        });
        grid.addEventListener("dragstart", function (event) {
          event.preventDefault(); // never let cards become native drag ghosts
        });
      });
    }

    var presetPanel = $("studio-panel-preset");
    if (presetPanel) {
      presetPanel.addEventListener("click", function (event) {
        var tile = event.target.closest("[data-page-preset-id]");
        if (tile) { presetPageSelect(tile.getAttribute("data-page-preset-id")); }
      });
    }

    var modal = $("fashion-modal");
    if (modal) {
      modal.addEventListener("click", function (event) {
        if (event.target === modal) resolveConfirm(false);
      });
      var cancelBtn = $("fashion-modal-cancel");
      if (cancelBtn) cancelBtn.addEventListener("click", function () { resolveConfirm(false); });
      var confirmBtn = $("fashion-modal-confirm");
      if (confirmBtn) confirmBtn.addEventListener("click", function () { resolveConfirm(true); });
    }

    document.addEventListener("click", function (event) {
      var menu = $("fashion-kebab-menu");
      if (menu && !menu.classList.contains("hidden") && !menu.contains(event.target)) closeModelMenu();
    });
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      closeModelMenu();
      closeRuntimeMenus();
      resolveConfirm(false);
    });
    document.addEventListener("studio:agents-updated", function () {
      // The roster (and with it the agent-model catalog) may have changed.
      S.agentModels = null;
      S.agentModelsFor = null;
      S.agentExpanded = {};
      renderRuntimeAgent();
    });

    /* Runtime rows (Create: top of page · Generate: below the prompt box).
       Same shared state, Workspace-style menus: the Agent menu picks the
       build agent; the Model menu lists the agent's provider + integrated
       custom providers first (agent work), then the generation engines
       (rendering) — picking an engine picks its provider. */
    RUNTIME_ROWS.forEach(function (prefix) {
      var agentBtn = $(prefix + "-agent-btn");
      if (agentBtn) agentBtn.addEventListener("click", function (event) {
        toggleRuntimeMenu(prefix + "-agent-menu");
      });
      var agentHost = $(prefix + "-agent-options");
      if (agentHost) agentHost.addEventListener("click", function (event) {
        var item = event.target.closest("[data-runtime-agent]");
        if (!item || item.disabled) return;
        closeRuntimeMenus();
        if (window.Studio && window.Studio.setAgent) window.Studio.setAgent(item.getAttribute("data-runtime-agent"));
      });
      var modelBtn = $(prefix + "-model-btn");
      if (modelBtn) modelBtn.addEventListener("click", function (event) {
        toggleRuntimeMenu(prefix + "-model-menu");
      });
      var modelHost = $(prefix + "-model-options");
      if (modelHost) modelHost.addEventListener("click", function (event) {
        var agentHead = event.target.closest("[data-runtime-agent-toggle]");
        if (agentHead) {
          // The re-render below detaches the clicked node; stop the event from
          // reaching the document outside-click handler, which would otherwise
          // collapse the entire model menu instead of expanding this group.
          event.stopPropagation();
          var agentGroup = agentHead.getAttribute("data-runtime-agent-toggle");
          var agentOpen = S.agentExpanded[agentGroup];
          if (agentOpen === undefined) agentOpen = agentGroup === agentPreferredProvider();
          S.agentExpanded[agentGroup] = !agentOpen;
          renderRuntimeModelOptions();
          return;
        }
        var agentModel = event.target.closest("[data-runtime-agent-model]");
        if (agentModel) {
          chooseAgentModel(agentModel.getAttribute("data-runtime-agent-model"));
          return;
        }
        var head = event.target.closest("[data-runtime-provider-toggle]");
        if (head) {
          // Same detached-target issue as the agent group above: keep the
          // document outside-click handler from closing the model menu.
          event.stopPropagation();
          var providerId = head.getAttribute("data-runtime-provider-toggle");
          var currentOpen = S.runtimeExpanded[providerId];
          if (currentOpen === undefined) currentOpen = providerId === genEntry(runtimeGenStep()).provider;
          S.runtimeExpanded[providerId] = !currentOpen;
          renderRuntimeModelOptions();
          return;
        }
        var item = event.target.closest("[data-runtime-model]");
        if (!item) return;
        chooseRuntimeModel(item.getAttribute("data-runtime-provider"), item.getAttribute("data-runtime-model"));
      });
      var modelSearch = $(prefix + "-model-search");
      if (modelSearch) {
        modelSearch.addEventListener("input", function (event) {
          S.runtimeQuery = event.target.value || "";
          renderRuntimeModelOptions();
        });
        modelSearch.addEventListener("click", function (event) { event.stopPropagation(); });
      }
      var modelRefresh = $(prefix + "-model-refresh");
      if (modelRefresh) modelRefresh.addEventListener("click", function (event) {
        event.stopPropagation();
        S.agentModels = null;
        S.agentModelsFor = null;
        loadAgentModels(true);
        refreshRegistry();
      });
    });
    document.addEventListener("click", function (event) {
      var menus = ["fashion-runtime-agent-menu", "fashion-runtime-model-menu", "adc-agent-menu", "adc-model-menu"];
      for (var i = 0; i < menus.length; i += 1) {
        var menu = $(menus[i]);
        if (menu && !menu.classList.contains("hidden") && menu.contains(event.target)) return;
      }
      if (event.target.closest &&
          event.target.closest("#fashion-runtime-agent-btn, #fashion-runtime-model-btn, #adc-agent-btn, #adc-model-btn")) return;
      closeRuntimeMenus();
    });

    root.addEventListener("click", function (event) {
      var jump = event.target.closest("[data-step-jump]");
      if (jump) { goToStep(jump.getAttribute("data-step-jump")); return; }
      var dock = event.target.closest("[data-dock]");
      if (dock) {
        var action = dock.getAttribute("data-dock");
        if (action === "prev") prevStep();
        else if (action === "next") nextStep();
        else if (action === "generate") generate();
        else if (action === "review") goToStep(nextIncomplete() || S.step);
        return;
      }
      var modelTab = event.target.closest("[data-model-tab]");
      if (modelTab) { switchModelTab(modelTab.getAttribute("data-model-tab")); return; }
      var presetCard = event.target.closest("[data-preset-id]");
      if (presetCard) {
        var preset = presetById(presetCard.getAttribute("data-preset-id"));
        if (preset) selectPreset(preset);
        return;
      }
      var kebab = event.target.closest("[data-model-kebab]");
      if (kebab) {
        event.stopPropagation();
        toggleModelMenu(kebab.getAttribute("data-model-kebab"), kebab);
        return;
      }
      var modelAction = event.target.closest("[data-model-action]");
      if (modelAction) {
        runModelAction(modelAction.getAttribute("data-model-action"), modelAction.getAttribute("data-model-key"));
        return;
      }
      var createKebab = event.target.closest("[data-create-kebab]");
      if (createKebab) {
        event.stopPropagation();
        toggleCreateMenu(Number(createKebab.getAttribute("data-create-kebab")), createKebab);
        return;
      }
      var createdPick = event.target.closest("[data-created-pick]");
      if (createdPick) { selectCreatedModel(Number(createdPick.getAttribute("data-created-pick"))); return; }
      var modelCard = event.target.closest("[data-model-preset-key]");
      if (modelCard) {
        var entry = findModelEntry(modelCard.getAttribute("data-model-preset-key"));
        if (entry) applyModelEntry(entry);
        return;
      }
      var productPick = event.target.closest("[data-product-pick]");
      if (productPick) { toggleProductSelect(productPick.getAttribute("data-product-pick")); return; }
      var productUploadRemove = event.target.closest("[data-product-upload-remove]");
      if (productUploadRemove) {
        event.stopPropagation();
        removeProductUpload(Number(productUploadRemove.getAttribute("data-product-upload-remove")));
        return;
      }
      var productResultRemove = event.target.closest("[data-product-result-remove]");
      if (productResultRemove) {
        event.stopPropagation();
        discardProductResult(Number(productResultRemove.getAttribute("data-product-result-remove")));
        return;
      }
      var dressingPick = event.target.closest("[data-dressing-pick]");
      if (dressingPick) { setDressedFromResult(Number(dressingPick.getAttribute("data-dressing-pick"))); return; }
      var dressingDiscard = event.target.closest("[data-dressing-discard]");
      if (dressingDiscard) {
        event.stopPropagation();
        discardDressedResult(Number(dressingDiscard.getAttribute("data-dressing-discard")));
        return;
      }
      var resultAction = event.target.closest("[data-result-action]");
      if (resultAction) { resultAction(resultAction.getAttribute("data-result-action")); return; }
      if (event.target.closest("[data-ref-skip]")) { skipReference(); return; }
      if (event.target.closest("[data-dressing-skip]")) {
        S.dressed = { url: "", name: "" };
        syncUI();
        goToStep(4);
        toast("Dressing skipped — the Step 1 model is used as-is.");
        return;
      }
      if (event.target.closest("[data-clear-model]")) {
        S.model = { url: "", name: "" };
        S.modelPresetId = "";
        ensureEngineForPool();
        syncUI();
        return;
      }
      if (event.target.closest("[data-clear-video]")) { clearReference(); return; }
      if (event.target.closest("#fashion-prompt1-seed")) { seedPrompt("fashion-create-prompt", PROMPT_1); return; }
      if (event.target.closest("#fashion-prompt2-seed")) { seedPrompt("fashion-product-prompt", PROMPT_2); return; }
      if (event.target.closest("#fashion-prompt3-seed")) { seedPrompt("fashion-dressing-prompt", PROMPT_3); return; }
      if (event.target.closest("#fashion-product-generate")) { generateProductSheet(); return; }
      if (event.target.closest("#fashion-dressing-generate")) { generateDressing(); return; }
      if (event.target.closest("#fashion-create-generate")) { generateModel(); return; }
      if (event.target.closest("#fashion-create-ref-btn")) {
        var refInput = $("fashion-create-ref-file");
        if (refInput) refInput.click();
        return;
      }
      if (event.target.closest("#fashion-create-ref-clear")) {
        S.createRef = { url: "", name: "" };
        renderCreateRef();
        return;
      }
      if (event.target.closest("#fashion-product-drop")) {
        var productInput = $("fashion-product-file");
        if (productInput) productInput.click();
        return;
      }
      if (event.target.closest("#fashion-result-open") && S.job) {
        if (window.Studio && window.Studio.openJob) window.Studio.openJob(S.job.id);
        else toast("Open History from the sidebar to see this job.");
        return;
      }
      if (event.target.closest("#fashion-model-drop")) {
        var modelInput = $("fashion-model-file");
        if (modelInput) modelInput.click();
      }
    });

    root.addEventListener("change", function (event) {
      var input = event.target;
      if (input.id === "fashion-model-filter") { S.modelFilter = input.value; renderModelGrid(); return; }
      if (input.id && input.id.indexOf("fashion-gen-provider-") === 0) {
        var providerStep = input.id.replace("fashion-gen-provider-", "");
        if (S.gen[providerStep]) {
          S.gen[providerStep].provider = input.value;
          var models = genCatalogModels(input.value, genKind(providerStep));
          S.gen[providerStep].model = models.length ? models[0].id : "auto";
          renderGenSelects();
        }
        return;
      }
      if (input.id && input.id.indexOf("fashion-gen-model-") === 0) {
        var modelStep = input.id.replace("fashion-gen-model-", "");
        if (S.gen[modelStep]) {
          S.gen[modelStep].model = input.value;
          renderStatus();
        }
        return;
      }
      if (input.id === "fashion-env-template") { S.envTemplate = input.value; return; }
      if (input.id === "fashion-video-template") { S.videoTemplate = input.value; return; }
      if (input.id === "fashion-model-file") {
        var modelFile = input.files && input.files[0];
        input.value = "";
        if (!modelFile) return;
        S.modelPending = { url: localPreviewUrl(modelFile), name: modelFile.name };
        renderModel();
        uploadFile(modelFile).then(function (item) {
          setModel(item);
          saveToLibrary(item.url, item.name, "upload", "", "model");
          schedulePresetSave("model", item, "upload");
          toast("Model added to the presets.");
        }).catch(function (err) {
          S.modelPending = null;
          renderModel();
          toast(friendlyError(err));
        });
        return;
      }
      if (input.id === "fashion-product-file") {
        var productFiles = Array.prototype.slice.call(input.files || []);
        input.value = "";
        addProductFiles(productFiles);
        return;
      }
      if (input.id === "fashion-create-ref-file") {
        var refFile = input.files && input.files[0];
        input.value = "";
        if (!refFile) return;
        S.createRefPending = { url: localPreviewUrl(refFile), name: refFile.name };
        renderCreateRef();
        uploadFile(refFile).then(function (item) {
          S.createRef = { url: item.url, name: item.name || refFile.name };
          S.createRefPending = null;
          renderCreateRef();
        }).catch(function (err) {
          S.createRefPending = null;
          renderCreateRef();
          toast(friendlyError(err));
        });
        return;
      }
      if (input.id === "fashion-video-file") {
        var videoFile = input.files && input.files[0];
        input.value = "";
        if (!videoFile) return;
        videoDuration(videoFile).then(function (duration) {
          var limit = limits().reference_seconds;
          if (duration && duration > limit + 0.5) {
            throw new Error("The reference video is longer than " + limit + " seconds.");
          }
          S.referencePending = { url: localPreviewUrl(videoFile), name: videoFile.name };
          renderVideo();
          return uploadFile(videoFile).then(function (item) {
            item.duration = duration || 0;
            S.presetId = "";
            setReference(item);
            toast("Reference video uploaded.");
          }).catch(function (err) {
            S.referencePending = null;
            renderVideo();
            throw err;
          });
        }).catch(function (err) { toast(friendlyError(err)); });
        return;
      }
      if (input.id === "fashion-model-select") {
        S.modelId = input.value;
        if (S.gen["5"]) S.gen["5"].model = input.value;
        applyModelDefaults(true);
        renderGenSelects();
        renderDock();
        return;
      }
    });

    var videoDrop = $("fashion-video-drop");
    if (videoDrop) {
      videoDrop.addEventListener("dragover", function (event) {
        event.preventDefault();
        videoDrop.classList.add("is-drag");
      });
      videoDrop.addEventListener("dragleave", function () { videoDrop.classList.remove("is-drag"); });
      videoDrop.addEventListener("drop", function (event) {
        event.preventDefault();
        videoDrop.classList.remove("is-drag");
        var file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
        if (!file) return;
        videoDuration(file).then(function (duration) {
          var limit = limits().reference_seconds;
          if (duration && duration > limit + 0.5) throw new Error("The reference video is longer than " + limit + " seconds.");
          S.referencePending = { url: localPreviewUrl(file), name: file.name };
          renderVideo();
          return uploadFile(file).then(function (item) {
            item.duration = duration || 0;
            S.presetId = "";
            setReference(item);
          }).catch(function (err) {
            S.referencePending = null;
            renderVideo();
            throw err;
          });
        }).catch(function (err) { toast(friendlyError(err)); });
      });
      videoDrop.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          var input = $("fashion-video-file");
          if (input) input.click();
        }
      });
    }

    var modelDrop = $("fashion-model-drop");
    if (modelDrop) {
      modelDrop.addEventListener("dragover", function (event) {
        event.preventDefault();
        modelDrop.classList.add("is-drag");
      });
      modelDrop.addEventListener("dragleave", function () { modelDrop.classList.remove("is-drag"); });
      modelDrop.addEventListener("drop", function (event) {
        event.preventDefault();
        modelDrop.classList.remove("is-drag");
        var file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
        if (!file) return;
        S.modelPending = { url: localPreviewUrl(file), name: file.name };
        renderModel();
        uploadFile(file).then(function (item) {
          setModel(item);
          saveToLibrary(item.url, item.name, "upload", "", "model");
          schedulePresetSave("model", item, "upload");
        }).catch(function (err) {
          S.modelPending = null;
          renderModel();
          toast(friendlyError(err));
        });
      });
      modelDrop.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          var input = $("fashion-model-file");
          if (input) input.click();
        }
      });
    }

    var productDrop = $("fashion-product-drop");
    if (productDrop) {
      productDrop.addEventListener("dragover", function (event) {
        event.preventDefault();
        productDrop.classList.add("is-drag");
      });
      productDrop.addEventListener("dragleave", function () { productDrop.classList.remove("is-drag"); });
      productDrop.addEventListener("drop", function (event) {
        event.preventDefault();
        productDrop.classList.remove("is-drag");
        var files = event.dataTransfer && event.dataTransfer.files;
        if (files && files.length) addProductFiles(Array.prototype.slice.call(files));
      });
      productDrop.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          var input = $("fashion-product-file");
          if (input) input.click();
        }
      });
    }
  }

  /* ------------------------------------------------------------------ */
  /* Lifecycle                                                           */
  /* ------------------------------------------------------------------ */
  function show() {
    if (!S.initialized) init();
    if (!S.config && !S.loading) loadConfig();
    ensureFreeModels(false);
    ensureRegistry(false);
  }

  function refresh() {
    if (!S.initialized) { init(); return; }
    S.config = null;
    loadConfig();
    ensureFreeModels(true);
    ensureRegistry(true);
  }

  function refreshFreeModels() {
    if (!S.initialized) return;
    ensureFreeModels(true);
  }

  function init() {
    if (S.initialized) return;
    if (!$("studio-panel-fashion")) return;
    S.initialized = true;
    bind();
    loadToken();
    loadConfig();
    ensureFreeModels(false);
    ensureRegistry(false);
    loadLibrary(false);
    goToStep(1);
  }

  window.StudioFashion = {
    init: init,
    show: show,
    refresh: refresh,
    refreshFreeModels: refreshFreeModels,
    refreshRegistry: refreshRegistry,
    showAssets: showAssets,
    showPresetPage: showPresetPage,
    goToStep: goToStep,
    addProductUrl: addProductUrl,
    state: S
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
