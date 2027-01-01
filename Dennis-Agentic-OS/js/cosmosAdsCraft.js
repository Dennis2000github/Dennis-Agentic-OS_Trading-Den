/* =====================================================================
   COSMOS · Ads division — Product Craft (shared division capability)

   The product-to-creative workflow rendered INSIDE the Ads division panel
   of every COSMOS intelligence (same shared products/recommendations for
   all agents — one pipeline, one data layer):

     * one affiliate-link input with Add inside it (right side) — adding a
       link never fetches anything; each pasted link is listed below the
       input with its own Craft button that fetches the product + images
     * YouTube-style Recommendation cards — the crafted image IS the card
       top (full-bleed, no inner frame), the title sits directly below,
       then the affiliate link and a compact single-row action set
       (Details · Produce · delete icon). No pills, badges or price.
     * the Details modal opens with a Format | Style toggle — the two are
       exclusive and persisted on the recommendation (creative_mode):
         Format = motion control — a reference video is reverse-engineered
         and its motion is recreated with the new character and outfit;
         Style  = Ads Style skill prompt presets that let the video AI
         generate freely. Switching modes clears the other selection.

   Central rule, mirrored from the backend:
     Craft  = product intelligence + original assets + a Recommendation.
     Start Video Production = explicit review modal + confirmed POST to
     GENESIS. Craft NEVER starts video generation on its own.
   ===================================================================== */
(function (root, factory) {
  var api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) {
    root.CosmosAdsCraft = api;
    // Self-init (inside scope — a trailing block here cannot see `api`).
    if (typeof document !== "undefined") {
      if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", function () { api.init(); });
      } else {
        api.init();
      }
    }
  }
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  var S = {
    initialized: false,
    mediaToken: null,
    mediaTokenLoading: false,
    mediaTokenPromise: null,
    formatPage: null,
    prodTimer: null,
    queue: { counts: {}, active: [], total: 0 },
    products: [],
    recs: [],
    formats: [],
    formatsLoaded: false,
    creative: null,          // global creative selection: mode + style + duration
    categories: [],
    references: [],
    referencesLoaded: false,
    formatPop: null,          // { recId } | { candidateId } | null (closed)
    formatPopSearch: "",
    candidateSelections: {},  // candidate id -> { reference_id, format_id }
    candidatePoll: null,
    pollTimer: null,
    refTimer: null,
    currentDetailRec: null,
    drive: { items: [], loading: false, loaded: false, cached: false, fetchedIso: null, reason: "", connectUrl: "" },
    driveOpen: false,
    recSignature: "",         // recommendation ids seen through /products polling
    regenPoll: null,          // regenerate-images follow-up polling
    reanalyzingRefs: {},      // reference id -> true while its motion pass runs
  };

  var ASPECTS = ["9:16", "16:9", "1:1", "4:5"];
  var PLATFORMS = ["tiktok", "reels", "shorts", "meta_ads", "youtube", "youtube_shorts"];
  var STATE_LABELS = {
    pending: "Pending", validating: "Validating", accessing_product: "Accessing Product",
    extracting_information: "Extracting Information", downloading_images: "Downloading Images",
    analyzing: "Analyzing Product", selecting_style: "Selecting Ads Style",
    crafting_images: "Crafting Images", preparing_recommendation: "Preparing Recommendation",
    completed: "Completed", failed: "Failed", requires_attention: "Requires Attention",
  };
  var RUNNING_STATES = ["validating", "accessing_product", "extracting_information",
    "downloading_images", "analyzing", "selecting_style", "crafting_images",
    "preparing_recommendation"];

  // ------------------------------------------------------------------
  // helpers
  // ------------------------------------------------------------------
  function $(id) {
    if (typeof document === "undefined") return null; // node tests: no DOM
    return document.getElementById(id);
  }
  function show(el, visible) { if (el) el.classList.toggle("hidden", !visible); }
  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function icons() {
    try { if (window.lucide) window.lucide.createIcons(); } catch (err) { /* no-op */ }
  }
  function toast(message) {
    if (typeof window === "undefined") return; // node tests: no UI
    if (window.Cosmos && window.Cosmos.toast) { window.Cosmos.toast(message); return; }
    if (window.Studio && window.Studio.toast) window.Studio.toast(message);
  }

  function api(path, options) {
    options = options || {};
    var controller = typeof AbortController === "function" ? new AbortController() : null;
    var timer = controller ? setTimeout(function () { controller.abort(); }, 45000) : null;
    var init = { method: options.method || "GET", headers: {}, signal: controller ? controller.signal : undefined };
    if (options.body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    return loadToken().then(function (token) {
      if (token) init.headers["X-Dennis-Token"] = token;
      return fetch("/api/studio/ads" + path, init).then(function (response) {
        if (timer) clearTimeout(timer);
        return response.text().then(function (text) {
          var data = null;
          try { data = text ? JSON.parse(text) : null; } catch (err) { data = null; }
          if (!response.ok) {
            var message = (data && (data.error || data.message)) || ("HTTP " + response.status);
            var error = new Error(message);
            error.code = data && data.code;
            error.status = response.status;
            throw error;
          }
          return data;
        });
      });
    }).catch(function (err) {
      if (timer) clearTimeout(timer);
      throw err;
    });
  }

  function describeError(err) {
    return String(err && err.message ? err.message : err || "Request failed.");
  }

  // Media endpoints are owner-gated: previews need the session token on the
  // URL (the same mechanism the Studio module uses). The token is public
  // bootstrap data from /api/auth/session, stable per app process.
  function loadToken(force) {
    if (typeof fetch === "undefined") return Promise.resolve(null);
    if (S.mediaToken && !force) return Promise.resolve(S.mediaToken);
    if (S.mediaTokenPromise && !force) return S.mediaTokenPromise;
    S.mediaTokenLoading = true;
    S.mediaTokenPromise = fetch("/api/auth/session", { cache: "no-store" }).then(function (response) { return response.json(); })
      .then(function (data) {
        S.mediaToken = (data && data.token) || null;
        S.mediaTokenLoading = false;
        if (S.mediaToken) {
          refresh(); // re-render previews that loaded before the token
          renderFormatPopover(); // and any open Format Library reference cards
        }
        return S.mediaToken;
      }).catch(function () {
        S.mediaTokenLoading = false;
        return null;
      });
    return S.mediaTokenPromise;
  }

  function mediaSrc(url) {
    var text = String(url || "");
    if (!S.mediaToken || text.indexOf("/api/studio/media/") !== 0 || text.indexOf("token=") !== -1) {
      return text;
    }
    return text + (text.indexOf("?") === -1 ? "?" : "&") +
      "token=" + encodeURIComponent(S.mediaToken);
  }

  // ------------------------------------------------------------------
  // the Ads division block (returned as HTML into divisionPanel)
  // ------------------------------------------------------------------
  // Duration preset options (whole seconds) shared by the global Ads
  // Duration config and every per-recommendation card select. 10s default.
  function craftDurationOptions(selectedSeconds) {
    var presets = [5, 10, 15, 20, 30, 45, 60];
    var current = Number(selectedSeconds) || 10;
    var hasCustom = presets.indexOf(current) === -1;
    var options = presets.map(function (value) {
      return '<option value="' + value + '"' + (value === current ? " selected" : "") + ">" + value + "s</option>";
    });
    if (hasCustom) options.push('<option value="' + current + '" selected>' + current + "s</option>");
    return options.join("");
  }

  function craftCountsSummary() {
    var parts = [];
    Object.keys(S.queue.counts || {}).forEach(function (key) {
      if (!S.queue.counts[key]) return;
      parts.push((STATE_LABELS[key] || key) + " " + S.queue.counts[key]);
    });
    return parts.join(" · ");
  }

  function divisionBlock() {
    var summary = craftCountsSummary();
    return '<section class="cosmos-config cosmos-craft-panel" id="cosmos-craft-panel">' +
      '<div class="cosmos-config-head"><span>Product Craft</span>' +
      '<em id="cosmos-craft-summary-counts">' + esc(summary || "idle") + "</em></div>" +
      '<div class="cosmos-craft-creativedefaults">' +
      '<label class="cosmos-field cosmos-topic-style"><span>Duration</span>' +
      '<select id="cosmos-craft-duration" aria-label="Global Ads duration (default 10s)"></select></label>' +
      "</div>" +
      '<div class="cosmos-craft-blockbody">' +
      '<div class="cosmos-craft-inputwrap">' +
      '<textarea id="cosmos-craft-links" class="cosmos-craft-input" rows="2" placeholder="Paste a Shopee affiliate link…"></textarea>' +
      '<button type="button" class="cosmos-btn is-primary cosmos-craft-inputbtn" id="cosmos-craft-add-links">Add</button>' +
      '<button type="button" class="cosmos-btn is-icon cosmos-craft-drivebtn" id="cosmos-craft-drive-toggle"' +
      ' aria-haspopup="listbox" title="Affiliate links from Google Drive — the “Affiliate Links” folder">' +
      '<i data-lucide="chevron-down" class="w-4 h-4"></i></button>' +
      '<div id="cosmos-craft-drivepop" class="cosmos-craft-drivepop hidden" role="listbox" aria-label="Affiliate links from Google Drive"></div>' +
      "</div>" +
      '<span id="cosmos-craft-links-feedback" class="cosmos-craft-feedback"></span>' +
      '<div id="cosmos-craft-links-list" class="cosmos-craft-linklist"></div>' +
      '<div class="cosmos-craft-subhead"><h4>Format Library</h4>' +
      '<button type="button" class="cosmos-btn is-primary" id="cosmos-craft-open-formatlibrary"' +
      ' title="Manage reference videos: open a format and paste a TikTok / YouTube / Facebook link or upload a clip — no recommendation needed">' +
      '<i data-lucide="clapperboard" class="w-3.5 h-3.5"></i> Open Format Library</button></div>' +
      '<p class="cosmos-craft-note cosmos-craft-flnote">Reference videos live here — attached to formats, not to products. Add a link once; every recommendation can reuse it, with its motion timeline captured automatically.</p>' +
      '<div class="cosmos-craft-subhead"><h4>Recommendations</h4>' +
      '<button type="button" class="cosmos-btn" id="cosmos-craft-refresh-recs" title="Refresh"><i data-lucide="refresh-cw" class="w-3.5 h-3.5"></i></button></div>' +
      '<div id="cosmos-craft-recs" class="cosmos-craft-grid is-products"></div>' +
      "</div>" +
      "</section>";
  }

  // ------------------------------------------------------------------
  // data loading + partial renders
  // ------------------------------------------------------------------
  function loadQueue() {
    return api("/products").then(function (data) {
      S.products = data.products || [];
      S.queue = data.queue || { counts: {}, active: [], total: 0 };
      updateSummary();
      renderLinkRows();
      return data;
    }).catch(function (err) { toast("Could not load products: " + describeError(err)); });
  }

  function updateSummary() {
    var summary = $("cosmos-craft-summary-counts");
    if (summary) summary.textContent = craftCountsSummary() || "idle";
  }

  function statePill(status) {
    var tone = "muted";
    if (status === "completed") tone = "ok";
    else if (status === "failed") tone = "error";
    else if (status === "requires_attention") tone = "warn";
    else if (RUNNING_STATES.indexOf(status) !== -1) tone = "running";
    else if (status === "pending") tone = "queued";
    return '<span class="cosmos-pill cosmos-pill-' + tone + '">' + esc(STATE_LABELS[status] || status) + "</span>";
  }

  function loadRecs() {
    return api("/recommendations").then(function (data) {
      S.recs = data.recommendations || [];
      renderRecs();
      ensureProductionPolling();
    }).catch(function (err) { toast("Could not load recommendations: " + describeError(err)); });
  }

  // Global Ads Duration — the Ads mirror of the YouTube division's global
  // Duration config. Style stays in the Details modal (Format | Style toggle
  // + Change Ads Style); switching the duration here synchronizes every
  // active Ads recommendation (the backend persists the sync; this reload
  // picks the updated cards up).
  function loadCreative() {
    return api("/creative-selection").then(function (data) {
      S.creative = data || {};
      renderCreativeConfig();
      return S.creative;
    }).catch(function (err) { /* non-fatal — the select stays on the 10s default */ });
  }

  function renderCreativeConfig() {
    var durationSelect = $("cosmos-craft-duration");
    if (durationSelect) {
      durationSelect.innerHTML = craftDurationOptions((S.creative || {}).duration_seconds || 10);
    }
  }

  function saveCreativeSelection(patch) {
    if (!patch.duration_seconds) return;
    return api("/creative-selection", {
      method: "POST",
      body: { duration_seconds: patch.duration_seconds },
    }).then(function (data) {
      S.creative = data || S.creative;
      toast("Duration updated — active Ads recommendations synchronized.");
      loadRecs(); // the backend synced active recommendations; show them
    }).catch(function (err) {
      toast(describeError(err));
      renderCreativeConfig(); // restore the stored truth
    });
  }

  // YouTube-style card: the image IS the card top (full-bleed, no inner
  // frame), the title sits directly below, then the affiliate link and the
  // compact action row. No overlays, pills or price — the Details modal
  // carries all of that. Shared with the agent candidate cards so both
  // divisions are symmetrical.
  function vidcardMedia(imageUrl, fallbackLetter, pill, tag) {
    return '<div class="cosmos-vidcard-media">' +
      '<span class="cosmos-vidcard-fallback">' + esc(fallbackLetter || "P") + "</span>" +
      (imageUrl ? '<img src="' + esc(mediaSrc(imageUrl)) + '" alt="" loading="lazy" onerror="this.remove()">' : "") +
      (pill ? '<span class="cosmos-craft-craftpill"><i data-lucide="loader" class="w-3 h-3"></i> ' + esc(pill) + "</span>" : "") +
      (tag ? '<span class="cosmos-craft-tag-autonomous">' + esc(tag) + "</span>" : "") +
      "</div>";
  }

  function creativeMode(rec) {
    if (rec.creative_mode === "format" || rec.creative_mode === "style") return rec.creative_mode;
    return rec.reference_selection ? "format" : "style"; // records from before the toggle
  }

  function enhancingProduct(recId) {
    // The Recommendation exists but its optional AI image enhancement is
    // still running in the craft pipeline (product not terminal yet).
    return (S.products || []).filter(function (product) {
      return product.recommendation_id === recId && product.status === "crafting_images";
    })[0] || null;
  }

  function recDurationSeconds(rec) {
    if (rec && rec.duration_seconds) return Number(rec.duration_seconds);
    var hint = String(((rec && rec.creative_brief) || {}).duration_hint || "");
    var match = hint.match(/(\d+)/);
    return match ? parseInt(match[1], 10) : 10;
  }

  function recCard(rec) {
    var product = rec.product || {};
    var image = null;
    (rec.crafted_images || []).forEach(function (img) { if (img.media_id === rec.preferred_image_id) image = img; });
    if (!image) image = (rec.crafted_images || [])[0] || (rec.original_images || [])[0];
    var link = product.affiliate_url || "";
    var pill = enhancingProduct(rec.id) ? "Crafting images…" : "";
    var tag = rec.origin === "autonomous" ? "Autonomous" : "";
    // Production state comes from the job entry's synced status (the render
    // worker mirrors terminal states back onto the recommendation).
    var job = (rec.production_jobs || []).slice(-1)[0] || null;
    var producing = rec.status === "in_production" && (rec.production_jobs || []).length
      && ["succeeded", "failed", "cancelled", "render_failed"].indexOf(job && job.status) === -1;
    return '<div class="cosmos-card is-thumb cosmos-vidcard" data-adsflow-rec="' + esc(rec.id) + '">' +
      vidcardMedia(image && image.url, (rec.title || "P").charAt(0), pill, tag) +
      '<div class="cosmos-vidcard-body">' +
      '<div class="cosmos-vidcard-title" title="' + esc(rec.title || "Recommendation") + '">' +
      esc(rec.title || "Recommendation") + "</div>" +
      (link
        ? '<a class="cosmos-craft-cardlink" href="' + esc(link) + '" target="_blank" rel="noopener noreferrer" ' +
          'title="Open the affiliate link"><i data-lucide="external-link" class="w-3 h-3"></i> Affiliate link</a>'
        : '<span class="cosmos-card-link is-none" title="Crafted without an affiliate link — paste one to attach commission tracking">No affiliate link yet</span>') +
      // Per-recommendation Duration — independent from the global Duration
      // default above, and synchronized to it whenever the owner switches
      // the global control. Style lives in the Details modal.
      '<div class="cosmos-craft-recconfig">' +
      '<label class="cosmos-field cosmos-topic-style"><span>Duration</span>' +
      '<select data-adsflow-rec-duration="' + esc(rec.id) + '" aria-label="Duration for ' + esc(rec.title || "recommendation") + '">' +
      craftDurationOptions(recDurationSeconds(rec)) + "</select></label>" +
      "</div>" +
      '<div class="cosmos-craft-cardactions">' +
      '<button type="button" class="cosmos-btn is-compact" data-adsflow-rec-details="' + esc(rec.id) + '">Details</button>' +
      (producing
        ? '<button type="button" class="cosmos-btn is-danger is-compact" data-adsflow-rec-cancel="' + esc(rec.id) + '">Cancel</button>'
        : '<button type="button" class="cosmos-btn is-primary is-compact" data-adsflow-rec-produce="' + esc(rec.id) + '">Produce</button>') +
      '<button type="button" class="cosmos-btn is-icon cosmos-craft-danger" data-adsflow-rec-delete="' + esc(rec.id) +
      '" aria-label="Delete" title="Delete"><i data-lucide="trash-2" class="w-3.5 h-3.5"></i></button>' +
      "</div>" +
      productionStrip(rec, job, producing) +
      "</div></div>";
  }

  function productionStrip(rec, job, producing) {
    if (producing) {
      return '<div class="cosmos-craft-prodprogress" data-prod-progress="' + esc(rec.id) + '">' +
        '<i data-lucide="loader" class="w-3.5 h-3.5 cosmos-craft-progspin"></i>' +
        '<span>Production rendering — queued…</span></div>';
    }
    if (job && job.status === "succeeded") {
      return '<div class="cosmos-craft-prodprogress is-done" data-prod-progress="' + esc(rec.id) + '">' +
        '<i data-lucide="check" class="w-3.5 h-3.5"></i><span>Video ready</span>' +
        (job.media_id
          ? ' <a href="' + esc(mediaSrc("/api/studio/media/" + job.media_id)) + '" target="_blank" rel="noopener">watch →</a>'
          : "") + "</div>";
    }
    if (job && (job.status === "failed" || job.status === "render_failed")) {
      return '<div class="cosmos-craft-prodprogress is-error" data-prod-progress="' + esc(rec.id) + '">' +
        '<i data-lucide="alert-triangle" class="w-3.5 h-3.5"></i>' +
        "<span>" + esc(String(job.error || "Production failed.").slice(0, 160)) + "</span></div>";
    }
    if (job && job.status === "cancelled") {
      return '<div class="cosmos-craft-prodprogress" data-prod-progress="' + esc(rec.id) + '">' +
        '<i data-lucide="ban" class="w-3.5 h-3.5"></i><span>Production cancelled — Produce again whenever you like.</span></div>';
    }
    return "";
  }

  function renderRecs() {
    var host = $("cosmos-craft-recs");
    if (!host) return;
    if (!S.recs.length) {
      host.innerHTML = '<p class="cosmos-craft-hint">No recommendations yet — paste a Shopee affiliate link above.</p>';
      icons();
      return;
    }
    host.innerHTML = S.recs.slice(0, 12).map(recCard).join("");
    icons();
  }

  function loadAllFormats() {
    if (S.formatsLoaded) return Promise.resolve();
    return api("/formats").then(function (data) {
      S.formats = data.formats || [];
      S.formatsLoaded = true;
      if (S.formatPop) renderFormatPopover();
    }).catch(function (err) { /* non-fatal */ });
  }

  function loadCategories() {
    return api("/formats/categories").then(function (data) {
      S.categories = data.categories || [];
      if (S.formatPop) renderFormatPopover();
    }).catch(function (err) { /* non-fatal */ });
  }

  function loadReferences() {
    return api("/references").then(function (data) {
      S.references = data.references || [];
      S.referencesLoaded = true;
      if (S.formatPop) renderFormatPopover();
      return S.references;
    }).catch(function (err) { /* non-fatal */ });
  }

  function refsForFormat(formatId) {
    return (S.references || []).filter(function (ref) { return ref.format_id === formatId; });
  }

  function refresh() {
    if (!$("cosmos-craft-panel")) return; // no ads division panel in the DOM right now
    loadQueue();
    loadRecs();
    loadAllFormats();
    loadCategories();
    loadReferences();
    loadCreative();
    if (hasActiveWork()) startPolling();
  }

  // ------------------------------------------------------------------
  // actions
  // ------------------------------------------------------------------
  function addLinks() {
    var input = $("cosmos-craft-links");
    var feedback = $("cosmos-craft-links-feedback");
    if (!input || !input.value.trim()) {
      if (feedback) feedback.textContent = "Paste at least one link first.";
      return;
    }
    if (feedback) feedback.textContent = "Adding…";
    // Add ONLY — no fetching happens until the Craft button beside the link
    // is pressed (owner request). Duplicates resolve to their existing
    // product row so a re-paste is always actionable, never a dead end.
    api("/products", { method: "POST", body: { links: input.value } }).then(function (result) {
      input.value = "";
      var added = (result.added || []).length;
      var dupes = (result.duplicates || []).length;
      var invalid = (result.invalid || []).length;
      var message = added + " added";
      if (dupes) message += ", " + dupes + " already in the pipeline (press Craft to fetch its images)";
      if (invalid) message += ", " + invalid + " invalid";
      if (feedback) feedback.textContent = message + ".";
      if (invalid) toast("Some links were rejected: " + describeError((result.invalid[0] || {}).reason));
      renderLinkRows();
      startPolling();
      loadQueue();
    }).catch(function (err) {
      if (feedback) feedback.textContent = describeError(err);
    });
  }

  function craftLabel(product) {
    var status = product.status || "pending";
    if (status === "pending") return "Craft";
    if (status === "failed" || status === "requires_attention") return "Retry craft";
    if (status === "completed") return "Re-craft";
    return "Crafting…"; // mid-flight states
  }

  function linkRow(product) {
    var meta = product.product || {};
    var label = meta.title || product.canonical_url || product.raw_url || "Link";
    var status = product.status || "pending";
    var busy = status !== "pending" && status !== "failed" &&
      status !== "requires_attention" && status !== "completed";
    var stuck = status === "failed" || status === "requires_attention";
    return '<div class="cosmos-craft-linkrow' + (stuck ? " is-stuck" : "") + '">' +
      '<span class="cosmos-craft-linklabel" title="' + esc(label) + '">' + esc(label) + "</span>" +
      statePill(status) +
      '<button type="button" class="cosmos-btn is-compact' + (busy ? "" : " is-primary") + '"' +
      ' data-adsflow-product-craft="' + esc(product.id) + '"' + (busy ? " disabled" : "") +
      ' title="' + (status === "completed"
        ? "Fetch the product again and build a fresh Recommendation"
        : "Fetch the product page, images and build the Recommendation") + '">' +
      craftLabel(product) + "</button>" +
      (stuck
        // A failure that insists can be removed by hand — the owner asked
        // for an explicit delete instead of a row that never goes away.
        ? '<button type="button" class="cosmos-btn is-icon cosmos-craft-danger" data-adsflow-product-remove="' + esc(product.id) +
          '" aria-label="Remove link" title="Remove this link from the list"><i data-lucide="x" class="w-3.5 h-3.5"></i></button>'
        : "") +
      "</div>";
  }

  function renderLinkRows() {
    var host = $("cosmos-craft-links-list");
    if (!host) return;
    // Successful crafts leave the list (their Recommendation lives in the
    // grid below). Pending + running + failed/attention rows remain.
    var rows = (S.products || []).filter(function (product) {
      return product.status !== "completed";
    }).slice(0, 8);
    host.innerHTML = rows.length
      ? '<div class="cosmos-craft-linklist-head">Pasted links</div>' + rows.map(linkRow).join("")
      : "";
    icons();
  }

  function removeProduct(productId) {
    api("/products/" + productId, { method: "DELETE" }).then(function () {
      toast("Link removed from the list.");
      loadQueue();
    }).catch(function (err) { toast(describeError(err)); });
  }

  // ------------------------------------------------------------------
  // Google Drive dropdown — the "Affiliate Links" folder
  //
  // The chevron inside the input box lists every affiliate link saved in
  // the Drive folder "Affiliate Links" (a spreadsheet/doc whose rows are
  // links, optionally labeled with a product name). Picking one fills the
  // input box; nothing is fetched until Add is pressed. Drive failures
  // are shown honestly (with the last snapshot when one exists).
  // ------------------------------------------------------------------
  function drivePop() { return $("cosmos-craft-drivepop"); }

  function loadDriveLinks(force) {
    if (S.drive.loading) return;
    S.drive.loading = true;
    renderDrivePop();
    api("/drive/affiliate-links" + (force ? "?refresh=1" : "")).then(function (data) {
      S.drive = {
        items: data.items || [],
        loading: false,
        loaded: true,
        cached: !!data.cached,
        fetchedIso: data.fetched_iso || null,
        reason: data.reason || "",
        connectUrl: data.connect_url || "",
      };
    }).catch(function (err) {
      S.drive.loading = false;
      S.drive.loaded = true;
      S.drive.items = [];
      S.drive.reason = describeError(err);
      S.drive.connectUrl = "";
    }).then(renderDrivePop);
  }

  function driveRow(item, index) {
    var label = item.label || item.url || "Affiliate link";
    return '<button type="button" class="cosmos-craft-driverow" role="option" data-drive-pick="' + esc(index) + '"' +
      ' title="' + esc(item.url || "") + '">' +
      '<span class="cosmos-craft-driverow-label">' + esc(label) + "</span>" +
      '<span class="cosmos-craft-driverow-url">' + esc(item.url || "") + "</span>" +
      "</button>";
  }

  function renderDrivePop() {
    var pop = drivePop();
    if (!pop) return;
    var body = "";
    if (S.drive.loading) {
      body = '<p class="cosmos-craft-hint">Reading the “Affiliate Links” folder from Google Drive…</p>';
    } else if (!S.drive.loaded) {
      body = '<p class="cosmos-craft-hint">Open to load your Drive links.</p>';
    } else if (S.drive.reason && !S.drive.items.length) {
      body = '<p class="cosmos-craft-hint is-error">' + esc(S.drive.reason) + "</p>" +
        (S.drive.connectUrl
          ? '<a class="cosmos-craft-driveconnect" href="' + esc(S.drive.connectUrl) + '" target="_blank" rel="noopener noreferrer">' +
            '<i data-lucide="link" class="w-3.5 h-3.5"></i> Bind Google Drive — one click, then reopen this dropdown</a>'
          : "");
    } else {
      body = (S.drive.cached
        ? '<p class="cosmos-craft-hint">' + esc(S.drive.reason || "Cached from the last successful read.") + "</p>"
        : "") +
        (S.drive.items.length
          ? S.drive.items.map(driveRow).join("")
          : '<p class="cosmos-craft-hint">No links found in the folder yet.</p>');
    }
    pop.innerHTML = '<div class="cosmos-craft-drivepop-head">' +
      '<span title="Google Drive → Affiliate Links"><i data-lucide="hard-drive" class="w-3.5 h-3.5"></i> Affiliate Links</span>' +
      '<button type="button" class="cosmos-btn is-compact" id="cosmos-craft-drive-refresh" title="Re-read from Drive">' +
      '<i data-lucide="refresh-cw" class="w-3 h-3"></i></button>' +
      "</div>" +
      '<div class="cosmos-craft-drivepop-list">' + body + "</div>";
    icons();
  }

  function toggleDrivePop(force) {
    var open = typeof force === "boolean" ? force : !S.driveOpen;
    S.driveOpen = open;
    var pop = drivePop();
    if (pop) show(pop, open);
    if (open) {
      if (!S.drive.loaded || S.drive.cached) loadDriveLinks(!S.drive.loaded);
      else renderDrivePop();
    }
  }

  function pickDriveItem(index) {
    var item = (S.drive.items || [])[Number(index)];
    var input = $("cosmos-craft-links");
    if (!item || !item.url || !input) return;
    input.value = item.url; // fill the input box — Add stays the owner's call
    toggleDrivePop(false);
    input.focus();
    toast("Link filled from Drive — press Add to craft it.");
  }

  function craftProduct(productId) {
    // The ONLY path that fetches product data + images for a pasted link.
    api("/products/" + productId + "/craft", { method: "POST", body: {} })
      .then(function () {
        toast("Crafting — fetching the product page and images…");
        renderLinkRows();
        startPolling();
      })
      .catch(function (err) { toast(describeError(err)); });
  }

  function deleteRecommendation(recId) {
    if (!window.confirm("Delete this recommendation? The product stays in the pipeline.")) return;
    api("/recommendations/" + recId, { method: "DELETE" }).then(function () {
      toast("Recommendation deleted.");
      if (S.currentDetailRec && S.currentDetailRec.id === recId) {
        S.currentDetailRec = null;
        closeModal();
      }
      loadRecs();
    }).catch(function (err) { toast(describeError(err)); });
  }

  // ------------------------------------------------------------------
  // Recommendation detail + actions
  // ------------------------------------------------------------------
  function openRecModal(recId) {
    api("/recommendations/" + recId).then(function (rec) {
      S.currentDetailRec = rec;
      var product = rec.product || {};
      var brief = rec.creative_brief || {};
      var style = rec.style || {};
      var character = rec.character || {};
      var price = product.price && (product.price.raw || product.price.min) ? esc(product.price.raw || product.price.min) : "—";
      var originalImgs = (rec.original_images || []).map(function (img) {
        return img.url ? '<img class="cosmos-craft-shot" src="' + esc(mediaSrc(img.url)) + '" alt="original">' : "";
      }).join("");
      var craftedImgs = (rec.crafted_images || []).filter(function (img) { return img.status === "complete"; }).map(function (img) {
        var preferred = img.media_id === rec.preferred_image_id ? " is-preferred" : "";
        return '<div class="cosmos-craft-shotwrap' + preferred + '" data-adsflow-pick="' + esc(img.media_id) + '" title="Select as preferred">' +
          '<img class="cosmos-craft-shot" src="' + esc(mediaSrc(img.url)) + '" alt="crafted">' +
          (img.media_id === rec.preferred_image_id ? '<span class="cosmos-craft-pickbadge">Preferred</span>' : "") +
          "</div>";
      }).join("");
      var dataGaps = (product.data_gaps || []).map(function (gap) { return esc(gap); }).join(", ");
      var selection = rec.reference_selection || null;
      var mode = creativeMode(rec);
      // Format | Style toggle — the exclusive, persisted source of truth
      // for how GENESIS generates this video.
      var modeToggle = '<div class="cosmos-craft-modetoggle" role="tablist" aria-label="Creative mode">' +
        '<button type="button" role="tab" aria-selected="' + (mode === "format") + '" class="cosmos-craft-modebtn' +
        (mode === "format" ? " is-active" : "") + '" data-adsflow-rec-cmode="format" data-adsflow-rec-id="' + esc(rec.id) + '" ' +
        'title="Motion control — recreate a reference video\u2019s motion with the new character and outfit">Format</button>' +
        '<button type="button" role="tab" aria-selected="' + (mode === "style") + '" class="cosmos-craft-modebtn' +
        (mode === "style" ? " is-active" : "") + '" data-adsflow-rec-cmode="style" data-adsflow-rec-id="' + esc(rec.id) + '" ' +
        'title="Prompt presets — the video AI generates freely from the Ads Style skill">Style</button>' +
        "</div>";
      var formatPane = '<div class="cosmos-craft-modepane' + (mode === "format" ? "" : " hidden") + '" data-cmode-pane="format">' +
        '<p class="cosmos-craft-note"><strong>Format — motion control.</strong> The agent reverse-engineers a reference ' +
        "video once, stores the recipe as a Vault skill, and recreates its motion with your new character and outfit. " +
        "The skill improves with every reject/refine.</p>" +
        (selection && selection.reference_name
          ? '<p class="cosmos-craft-detailmeta"><strong>Reference video:</strong> ' + esc(selection.reference_name) + "</p>"
          : '<p class="cosmos-craft-detailmeta"><strong>Reference video:</strong> none yet.</p>') +
        '<button type="button" class="cosmos-btn" data-adsflow-rec-formats="' + esc(rec.id) + '">Open Format Library</button>' +
        "</div>";
      var stylePane = '<div class="cosmos-craft-modepane' + (mode === "style" ? "" : " hidden") + '" data-cmode-pane="style">' +
        '<p class="cosmos-craft-note"><strong>Style — prompt presets.</strong> The video AI generates freely from the ' +
        "selected Ads Style skill preset — no reference video is used.</p>" +
        '<p class="cosmos-craft-detailmeta"><strong>Ads Style:</strong> ' + esc(style.style_name || "—") +
        " (v" + esc(style.style_version || 1) + ")</p>" +
        '<button type="button" class="cosmos-btn" data-adsflow-rec-style="' + esc(rec.id) + '">Change Ads Style</button>' +
        "</div>";
      openModal(rec.title || "Recommendation", [
        modeToggle,
        formatPane,
        stylePane,
        '<div class="cosmos-craft-detailgrid">',
        "<div><h4>Product</h4><p class='cosmos-craft-detailtext'>" + esc(product.title || rec.title) + "</p>" +
        "<p class='cosmos-craft-detailmeta'>Seller: " + esc(product.seller || "—") + " · Price: ₱" + price +
        (product.rating ? " · ★ " + esc(product.rating) : "") + (product.sold_count != null ? " · " + esc(product.sold_count) + " sold" : "") + "</p>" +
        "<p class='cosmos-craft-detailmeta'>" + (dataGaps ? "Not retrieved (never fabricated): " + dataGaps : "All key data retrieved.") + "</p>" +
        (product.affiliate_url
          ? '<p class="cosmos-craft-detailmeta"><a href="' + esc(product.affiliate_url) + '" target="_blank" rel="noopener">Affiliate link ↗</a></p>'
          : '<p class="cosmos-craft-detailmeta cosmos-craft-nolink">No affiliate link yet — this was crafted from the candidate data only; paste the link to attach commission tracking.</p>') +
        "<h4>Original images (Shopee)</h4><div class='cosmos-craft-shots'>" + (originalImgs || "<span class='cosmos-craft-detailmeta'>None preserved.</span>") + "</div></div>",
        "<div><h4>Creative intelligence</h4>" +
        "<p class='cosmos-craft-detailmeta'><strong>Creative mode:</strong> " + (mode === "format" ? "Format — motion control" : "Style — prompt presets") + "</p>" +
        "<p class='cosmos-craft-detailmeta'><strong>Ads Style:</strong> " + esc(style.style_name) + " (v" + esc(style.style_version || 1) + ")</p>" +
        "<p class='cosmos-craft-detailmeta'><strong>Why:</strong> " + esc(style.reason || "—") + "</p>" +
        "<p class='cosmos-craft-detailmeta'><strong>Angle:</strong> " + esc(brief.angle || "—") + "</p>" +
        "<p class='cosmos-craft-detailmeta'><strong>Hook:</strong> " + esc(brief.hook || "—") + "</p>" +
        "<p class='cosmos-craft-detailmeta'><strong>Audience:</strong> " + esc(brief.target_audience || "—") + "</p>" +
        "<p class='cosmos-craft-detailmeta'><strong>Subject Mode:</strong> " +
        (rec.subject_mode === "character" ? "Character Sheet — " + esc(character.character_name || "") : "Faceless") + "</p>" +
        "<p class='cosmos-craft-detailmeta'><strong>Duration / ratio:</strong> " + esc(brief.duration_hint || "—") + " · " + esc(brief.aspect_ratio || "—") + "</p>" +
        "<h4>AI-crafted images <span class='cosmos-craft-hint'>(optional — click to set preferred)</span></h4>" +
        "<div class='cosmos-craft-shots'>" + (craftedImgs || "<span class='cosmos-craft-detailmeta'>None — the Recommendation stands on the original images.</span>") + "</div>" +
        "</div></div>",
      ], null, [
        '<button type="button" class="cosmos-btn is-primary" data-adsflow-rec-produce="' + esc(rec.id) + '">Start Video Production</button>',
        '<button type="button" class="cosmos-btn" data-mdna-open="' + esc(rec.id) + '" title="Reconstruct a reference video\u2019s presentation with this recommendation\u2019s character and product">Motion DNA</button>',
        '<button type="button" class="cosmos-btn" data-adsflow-rec-seo="' + esc(rec.id) + '">SEO Title</button>',
        '<button type="button" class="cosmos-btn" data-adsflow-rec-brief="' + esc(rec.id) + '">Edit Brief</button>',
        '<button type="button" class="cosmos-btn" data-adsflow-rec-mode="' + esc(rec.id) + '">Change Subject Mode</button>',
        '<button type="button" class="cosmos-btn" data-adsflow-rec-regen="' + esc(rec.id) + '">Regenerate AI Images</button>',
        '<button type="button" class="cosmos-btn" data-adsflow-rec-drive="' + esc(rec.id) + '">Organize in Drive</button>',
        '<button type="button" class="cosmos-btn" data-adsflow-rec-duplicate="' + esc(rec.id) + '">Duplicate</button>',
        '<button type="button" class="cosmos-btn cosmos-craft-danger" data-adsflow-rec-delete="' + esc(rec.id) + '">Delete</button>',
      ]);
    }).catch(function (err) { toast(describeError(err)); });
  }

  function changeCreativeMode(recId, mode) {
    if (!recId || (mode !== "format" && mode !== "style")) return;
    // Optimistic pane switch — the POST persists it; a failure re-renders
    // the modal back to the stored truth.
    var modalBody = $("cosmos-craft-modal-body");
    if (modalBody) {
      Array.prototype.forEach.call(modalBody.querySelectorAll(".cosmos-craft-modebtn"), function (btn) {
        var active = btn.getAttribute("data-adsflow-rec-cmode") === mode;
        btn.classList.toggle("is-active", active);
        btn.setAttribute("aria-selected", active ? "true" : "false");
      });
      Array.prototype.forEach.call(modalBody.querySelectorAll("[data-cmode-pane]"), function (pane) {
        show(pane, pane.getAttribute("data-cmode-pane") === mode);
      });
    }
    api("/recommendations/" + recId + "/creative-mode", { method: "POST", body: { mode: mode } })
      .then(function () {
        toast(mode === "format"
          ? "Format mode — pick a reference video whose motion GENESIS will mirror."
          : "Style mode — GENESIS generates freely from the Ads Style preset.");
        loadRecs();
        loadRecModalRefresh(recId);
      })
      .catch(function (err) {
        toast(describeError(err));
        loadRecModalRefresh(recId);
      });
  }

  function loadRecModalRefresh(recId) {
    var modal = $("cosmos-craft-modal");
    if (modal && !modal.classList.contains("hidden") && S.currentDetailRec && S.currentDetailRec.id === recId) {
      openRecModal(recId);
    }
  }

  function setRecDuration(recId, value) {
    var seconds = parseInt(value, 10);
    if (!recId || !isFinite(seconds)) return;
    return api("/recommendations/" + recId + "/duration", { method: "POST", body: { duration_seconds: seconds } })
      .then(function () {
        toast("Duration updated — the next production renders ~" + seconds + "s.");
        loadRecs();
        loadRecModalRefresh(recId);
      })
      .catch(function (err) {
        toast(describeError(err));
        loadRecs();
      });
  }

  function openBriefModal(recId) {
    api("/recommendations/" + recId).then(function (rec) {
      var brief = rec.creative_brief || {};
      openModal("Edit creative brief", [
        '<label class="cosmos-craft-label">Angle<input id="cosmos-craft-brief-angle" class="cosmos-craft-input" value="' + esc(brief.angle || "") + '"></label>',
        '<label class="cosmos-craft-label">Hook<input id="cosmos-craft-brief-hook" class="cosmos-craft-input" value="' + esc(brief.hook || "") + '"></label>',
        '<label class="cosmos-craft-label">Concept<textarea id="cosmos-craft-brief-concept" class="cosmos-craft-input" rows="2">' + esc(brief.concept || "") + "</textarea></label>",
        '<label class="cosmos-craft-label">CTA<input id="cosmos-craft-brief-cta" class="cosmos-craft-input" value="' + esc(brief.cta || "") + '"></label>',
        '<label class="cosmos-craft-label">Duration hint<input id="cosmos-craft-brief-duration" class="cosmos-craft-input" value="' + esc(brief.duration_hint || "") + '"></label>',
      ], function () {
        return api("/recommendations/" + recId, {
          method: "PATCH",
          body: {
            angle: ($("cosmos-craft-brief-angle") || {}).value || "",
            hook: ($("cosmos-craft-brief-hook") || {}).value || "",
            concept: ($("cosmos-craft-brief-concept") || {}).value || "",
            cta: ($("cosmos-craft-brief-cta") || {}).value || "",
            duration_hint: ($("cosmos-craft-brief-duration") || {}).value || "",
          },
        }).then(function () { toast("Brief updated."); loadRecs(); });
      });
    }).catch(function (err) { toast(describeError(err)); });
  }

  // ------------------------------------------------------------------
  // SEO intelligence — recreate the title from the product data.
  // AI first (the workspace text model), honest offline fallback; the
  // owner applies it explicitly, nothing is overwritten silently.
  // ------------------------------------------------------------------
  function seoSuggest(recId) {
    return api("/recommendations/" + recId + "/seo-title", { method: "POST", body: {} });
  }

  function applySeoTitle(recId, title) {
    return api("/recommendations/" + recId + "/title", { method: "POST", body: { title: title } });
  }

  function seoSourceLabel(seo) {
    if (!seo) return "";
    if (seo.source === "ai") return "AI" + (seo.model ? " · " + seo.model : "");
    if (seo.source === "original") return "Original title kept";
    return "Offline keyword fallback";
  }

  function openSeoModal(recId, onApplied) {
    var modalTitle = "SEO intelligence — recreate the title";
    openModal(modalTitle, [
      '<p class="cosmos-craft-note">A short, informative, search-friendly title rebuilt from the product data ' +
      "(keyword-first, at most 70 characters). Your current title is kept in history; apply only if you like it.</p>",
      '<div id="cosmos-craft-seo-busy" class="cosmos-craft-note"><i data-lucide="loader" class="w-3.5 h-3.5"></i> Analyzing the product…</div>',
      '<div id="cosmos-craft-seo-result" class="hidden">' +
      '<label class="cosmos-craft-label">Suggested title<input id="cosmos-craft-seo-title" class="cosmos-craft-input"></label>' +
      '<p class="cosmos-craft-detailmeta" id="cosmos-craft-seo-source"></p>' +
      "</div>",
      '<p class="cosmos-craft-hint is-error hidden" id="cosmos-craft-seo-error"></p>',
    ], function () {
      var value = ($("cosmos-craft-seo-title") || {}).value || "";
      if (!value.trim()) throw new Error("Generate a title first.");
      return applySeoTitle(recId, value).then(function () {
        toast("Title applied.");
        loadRecs();
        loadRecModalRefresh(recId);
        if (onApplied) onApplied(value);
      });
    }, null, "Apply title");
    var busy = $("cosmos-craft-seo-busy");
    if (busy) busy.style.display = "";
    seoSuggest(recId).then(function (seo) {
      if (!$("cosmos-craft-seo-result")) return; // modal closed meanwhile
      if (busy) busy.style.display = "none";
      show($("cosmos-craft-seo-result"), true);
      var input = $("cosmos-craft-seo-title");
      if (input) input.value = seo.suggested_title || "";
      var source = $("cosmos-craft-seo-source");
      if (source) {
        source.textContent = "Source: " + (seoSourceLabel(seo) || "unknown") +
          (seo.note ? " — " + seo.note : "");
      }
    }).catch(function (err) {
      if (!$("cosmos-craft-seo-result")) return;
      if (busy) busy.style.display = "none";
      var error = $("cosmos-craft-seo-error");
      if (error) {
        error.textContent = describeError(err);
        show(error, true);
      }
    });
    icons();
  }

  function fillProductionSeoTitle(recId) {
    var input = $("cosmos-craft-prod-title");
    if (!input) return;
    input.value = "";
    input.placeholder = "Generating SEO title…";
    seoSuggest(recId).then(function (seo) {
      input.value = seo.suggested_title || "";
      input.placeholder = "";
      toast("SEO title filled — it starts with GENESIS only after you confirm.");
    }).catch(function (err) {
      input.placeholder = "";
      toast(describeError(err));
    });
  }

  function openStyleChangeModal(recId) {
    // The Ads Style dropdown lists the Vault skills created from reference
    // videos — they survive deleting the video from the Format Library, so
    // every recipe stays reusable here.
    api("/reference-skills").then(function (data) {
      var options = data.skills || [];
      var body = ['<p class="cosmos-craft-note">Pick a reference recipe (Vault skill) for this recommendation. ' +
        "These skills were created from your reference videos and stay available even after the video is deleted from the Format Library. " +
        "The recipe is frozen with its version; the old snapshot stays in history.</p>"];
      if (!options.length) {
        body.push('<p class="cosmos-craft-note">No reference skills yet — attach a reference video in the Format Library; ' +
          "its reverse-engineered skill appears here.</p>");
      } else {
        body.push('<select id="cosmos-craft-recstyle-select" class="cosmos-craft-input">' +
          options.map(function (skill) {
            var meta = [];
            if (skill.platform) meta.push(esc(skill.platform));
            if (skill.duration_text) meta.push(esc(skill.duration_text) + "s source");
            if (skill.beats) meta.push(esc(skill.beats) + " beats");
            if (skill.clip_seconds) meta.push("~" + esc(skill.clip_seconds) + "s clip");
            return '<option value="' + esc(skill.id) + '">' + esc(skill.name) +
              (meta.length ? " — " + meta.join(" · ") : "") + "</option>";
          }).join("") + "</select>");
        body.push('<p class="cosmos-craft-note">Production mirrors the recipe: first ~' +
          esc((options[0].clip_seconds) || 10) + "s of the captured structure, with the product replaced 1:1.</p>");
      }
      openModal("Change Ads Style", body, function () {
        var select = $("cosmos-craft-recstyle-select");
        if (!select || !select.value) { throw new Error("No reference skill is available to select."); }
        return api("/recommendations/" + recId + "/style", { method: "POST", body: { style_id: select.value } })
          .then(function () { toast("Reference skill selected — its recipe is frozen into the production brief."); loadRecs(); loadRecModalRefresh(recId); });
      });
    }).catch(function (err) { toast(describeError(err)); });
  }

  function openModeChangeModal(recId) {
    api("/characters").then(function (data) {
      var characters = (data.characters || []).filter(function (c) { return !c.archived; });
      var current = S.currentDetailRec && S.currentDetailRec.character || {};
      var picked = { characterId: current.character_id || "" };
      function charCards() {
        return characters.map(function (character) {
          var reference = (character.references || [])[0];
          var thumb = reference && reference.url
            ? '<img src="' + esc(mediaSrc(reference.url)) + '" alt="" loading="lazy">'
            : "";
          return '<button type="button" class="cosmos-charcard' +
            (character.id === picked.characterId ? " is-picked" : "") +
            '" data-modechar-id="' + esc(character.id) + '" title="Use ' + esc(character.name) + '">' +
            '<span class="cosmos-charcard-img">' + thumb +
            (thumb ? "" : '<span class="cosmos-charcard-fallback">' + esc((character.name || "?").charAt(0)) + "</span>") +
            "</span>" +
            '<span class="cosmos-charcard-name">' + esc(character.name) + "</span>" +
            "</button>";
        }).join("");
      }
      // Upload lives INSIDE the picker (owner: selecting Character mode must
      // be able to add a new sheet to the library, not just pick old ones).
      var uploadTile = '<label class="cosmos-charcard is-upload" title="Upload a new character sheet">' +
        '<span class="cosmos-charcard-img"><i data-lucide="upload" class="w-5 h-5"></i></span>' +
        '<span class="cosmos-charcard-name">Upload sheet</span>' +
        '<input type="file" accept="image/*" hidden id="cosmos-craft-modechar-upload"></label>';
      openModal("Change Subject Mode", [
        '<label class="cosmos-craft-label">Subject mode<select id="cosmos-craft-recmode-select" class="cosmos-craft-input">' +
        '<option value="faceless">Faceless</option><option value="character">Character Sheet</option></select></label>',
        '<div id="cosmos-craft-mode-chargrid" class="cosmos-chargrid">' +
        uploadTile + charCards() +
        (characters.length ? "" : '<p class="cosmos-craft-note">No characters saved yet — upload one here, or pick from the library once it has sheets.</p>') +
        "</div>",
        '<p class="cosmos-craft-note">Pick any uploaded character sheet from the Character Library, or upload a new one ' +
        "(it is added to the library and selected). " +
        "Character mode without a saved character is rejected — nothing silently falls back.</p>",
      ], function () {
        var mode = ($("cosmos-craft-recmode-select") || {}).value || "faceless";
        var characterId = picked.characterId;
        if (mode === "character" && !characterId) {
          throw new Error("Pick a character sheet from the library first.");
        }
        return api("/recommendations/" + recId + "/subject-mode", {
          method: "POST",
          body: { mode: mode, character_id: mode === "character" ? characterId : null },
        }).then(function () {
          toast("Subject mode updated."); loadRecs(); loadRecModalRefresh(recId);
        });
      });
      // Rebind after every upload so the fresh grid picks cards directly.
      function bindGrid() {
        var grid = $("cosmos-craft-mode-chargrid");
        if (!grid) return;
        grid.addEventListener("click", function (event) {
          var card = event.target.closest("[data-modechar-id]");
          if (!card) return;
          picked.characterId = card.getAttribute("data-modechar-id");
          Array.prototype.forEach.call(grid.querySelectorAll(".cosmos-charcard"), function (el) {
            el.classList.toggle("is-picked", el === card);
          });
          var select = $("cosmos-craft-recmode-select");
          if (select) select.value = "character";
        });
      }
      bindGrid();
      var fileInput = $("cosmos-craft-modechar-upload");
      if (fileInput) {
        fileInput.addEventListener("change", function () {
          var file = fileInput.files && fileInput.files[0];
          fileInput.value = "";
          if (!file) return;
          toast("Uploading character sheet…");
          uploadFileToMedia(file).then(function (uploaded) {
            var name = String(file.name || "Character").replace(/\.[a-z0-9]+$/i, "")
              .replace(/[_-]+/g, " ").trim().slice(0, 80) || "Character sheet";
            return api("/characters", {
              method: "POST",
              body: { name: name, references: [{ media_id: uploaded.id, view: "sheet", label: "Character sheet" }] },
            }).then(function (character) {
              characters.unshift(character);
              picked.characterId = character.id;
              var grid = $("cosmos-craft-mode-chargrid");
              if (grid) grid.innerHTML = uploadTile + charCards();
              bindGrid();
              icons();
              var select = $("cosmos-craft-recmode-select");
              if (select) select.value = "character";
              toast("Character sheet added to the library and selected.");
            });
          }).catch(function (err) { toast(describeError(err)); });
        });
      }
      // The grid picker is bound by bindGrid(); only the mode select needs
      // its own listener (rebound fresh with this modal DOM).
      var modeSelect = $("cosmos-craft-recmode-select");
      if (modeSelect) {
        modeSelect.addEventListener("change", function () {
          var grid = $("cosmos-craft-mode-chargrid");
          if (grid) grid.classList.toggle("hidden", modeSelect.value !== "character");
        });
        // Character Sheet is the interesting case — default the picker to it
        // when a character exists, otherwise stay on Faceless.
        modeSelect.value = characters.length || S.currentDetailRec && S.currentDetailRec.character ? "character" : "faceless";
        var modeGrid = $("cosmos-craft-mode-chargrid");
        if (modeGrid) modeGrid.classList.toggle("hidden", modeSelect.value !== "character");
      }
    }).catch(function (err) { toast(describeError(err)); });
  }

  // ------------------------------------------------------------------
  // Production handoff (explicit only)
  // ------------------------------------------------------------------
  function openProductionReview(recId) {
    closeModal();
    closeFormatPopover();
    function loadFreeModels() {
      if (!S.mediaToken) return Promise.resolve(null);
      return fetch("/api/studio/free/models", { headers: { "X-Dennis-Token": S.mediaToken } })
        .then(function (response) { return response.json(); })
        .catch(function () { return null; });
    }
    Promise.all([
      api("/recommendations/" + recId + "/production"),
      loadFreeModels(),
    ]).then(function (loaded) {
      var payload = loaded[0];
      var free = loaded[1] || {};
      var videoEngines = free.video_engines || [];
      var defaultEngine = free.huggingface ? "hf-wan2.1-t2v"
        : (free.google ? "veo-3.0-fast-generate-001"
          : ((videoEngines[0] || {}).id || "hf-wan2.1-t2v"));
      var engineHint = !(free.huggingface || free.google)
        ? "<p class='cosmos-craft-detailmeta'><strong>Setup:</strong> no free video key yet — add a free " +
          "Hugging Face token (huggingface.co/settings/tokens) or a Google AI key in Provider Setup.</p>"
        : "";
      var review = payload.review_context || {};
      var character = review.character || {};
      var reference = review.reference || null;
      var aspect = (payload.settings && payload.settings.aspect_ratio) || "9:16";
      var platforms = (payload.settings && payload.settings.target_platforms) || [];
      var mode = review.creative_mode || (reference ? "format" : "style");
      var modeNote = mode === "format"
        ? "<p class='cosmos-craft-detailmeta'><strong>Creative mode:</strong> Format — motion control. GENESIS mirrors the reference recipe with your character and outfit.</p>"
        : "<p class='cosmos-craft-detailmeta'><strong>Creative mode:</strong> Style preset — GENESIS generates freely from the Ads Style prompts; reference videos are not used.</p>";
      var referenceNote = "";
      if (mode === "format" && reference) {
        referenceNote = reference.usable
          ? (reference.motion_captured
            ? "<p class='cosmos-craft-detailmeta'><strong>Reference video:</strong> " + esc(reference.reference_name || "") +
              " — motion captured: production mirrors the reference <strong>beat by beat</strong> (" +
              esc((reference.timeline || []).length) + " action beat(s), recipe v" + esc(reference.skill_version || 1) + ").</p>"
            : "<p class='cosmos-craft-detailmeta'><strong>Reference video:</strong> " + esc(reference.reference_name || "") +
              " — <strong>structure only</strong> (scene cuts, no motion captured): the render follows the style preset, not the reference's actions. " +
              "Re-analyze the reference in the Format Library to capture its motion timeline.</p>")
          : "<p class='cosmos-craft-detailmeta'><strong>Reference video:</strong> unusable — falls back to Faceless with the format's seeded prompt.</p>";
        ((reference.fallback_notes) || []).forEach(function (note) {
          referenceNote += "<p class='cosmos-craft-detailmeta'><strong>Note:</strong> " + esc(note) + "</p>";
        });
        if (reference.audio_mode === "silent") {
          referenceNote += "<p class='cosmos-craft-detailmeta'><strong>Audio:</strong> SILENT render — no speech, no music (music-plagiarism guard).</p>";
        }
      }
      // MOTION CONTROL engine selection: ranked provider models (reference
      // video + product + character as materials) first, then the free tier.
      var enginePlan = review.engine_plan || null;
      var engineOptions = review.engine_options || [];
      var materials = review.materials || null;
      var engineLabel = "Video model (free tier)";
      var engineSelect = '<select id="cosmos-craft-prod-videoengine" class="cosmos-craft-input">' +
        videoEngines.map(function (engine) {
          return '<option value="' + esc(engine.id) + '"' + (engine.id === defaultEngine ? " selected" : "") + ">" +
            esc(engine.label) + " · " + esc((engine.durations || []).join("/") || "?") + "s</option>";
        }).join("") + "</select>";
      if (engineOptions.length) {
        engineLabel = "Video model — motion control";
        engineSelect = '<select id="cosmos-craft-prod-engine" class="cosmos-craft-input">' +
          engineOptions.map(function (option) {
            var value = option.provider + "|" + option.model_id;
            var plan = enginePlan && enginePlan.provider === option.provider && enginePlan.model_id === option.model_id;
            var tag = option.paid ? " · paid" : " · free";
            return '<option value="' + esc(value) + '"' + (plan ? " selected" : "") + ">" +
              esc(option.label) + " (" + esc(option.mode_label) + tag + ")</option>";
          }).join("") + "</select>" +
          (enginePlan ? "<p class='cosmos-craft-detailmeta'><strong>Selected by the workflow:</strong> " +
            esc(enginePlan.label) + " — " + esc(enginePlan.reason || "") + "</p>" : "");
      }
      var materialsNote = "";
      if (materials) {
        materialsNote = "<p class='cosmos-craft-detailmeta'><strong>Materials sent to the model:</strong> " +
          "reference video ✓" + (materials.reference_video_media_id ? "" : " (missing)") +
          " · product images " + esc((materials.product_media_ids || []).length) +
          " · character references " + esc((materials.character_media_ids || []).length) +
          " · accessories " + esc((materials.accessories || []).length) + " (in prompt)</p>";
      }
      openModal("Production review — confirm before GENESIS starts", [
        '<p class="cosmos-craft-note">Review the production configuration. Video generation begins ONLY after you confirm. Craft never reaches this point on its own.</p>',
        '<label class="cosmos-craft-label">Title' +
        '<span class="cosmos-craft-titlebar"><input id="cosmos-craft-prod-title" class="cosmos-craft-input" value="' + esc(payload.title || "") + '">' +
        '<button type="button" class="cosmos-btn is-compact" data-adsflow-prod-seo="' + esc(recId) + '" title="Suggest a short SEO title from the product data">SEO</button></span></label>',
        '<label class="cosmos-craft-label">Creative direction<textarea id="cosmos-craft-prod-direction" class="cosmos-craft-input" rows="4">' + esc(payload.creative_direction || "") + "</textarea></label>",
        '<div class="cosmos-craft-detailgrid">',
        "<div><label class='cosmos-craft-label'>Aspect ratio<select id='cosmos-craft-prod-aspect' class='cosmos-craft-input'>" +
        ASPECTS.map(function (ratio) {
          return '<option value="' + ratio + '"' + (ratio === aspect ? " selected" : "") + ">" + ratio + "</option>";
        }).join("") + "</select></label>" +
        "<p class='cosmos-craft-detailmeta'><strong>Subject Mode:</strong> " + esc(review.subject_mode || "faceless") +
        (review.subject_mode === "character" ? " — " + esc(character.character_name || "") : "") + "</p>" +
        modeNote +
        referenceNote +
        "<p class='cosmos-craft-detailmeta'><strong>Scenes:</strong> " + ((payload.scenes || []).length) +
        " · <strong>Duration:</strong> ~" + esc(review.duration_seconds || 10) + "s" +
        (reference && reference.motion_captured ? " (synced to the reference's coverage)" : "") +
        " · <strong>Primary outfit:</strong> " + (review.primary_outfit_media_id ? "1" : "0") +
        " · <strong>Variety looks:</strong> " + ((review.variety_media_ids || []).length) +
        ((review.variety_media_ids || []).length ? " (fast outfit transitions)" : "") +
        " · <strong>Originals:</strong> " + ((review.original_media_ids || []).length) + "</p></div>",
        "<div><label class='cosmos-craft-label'>" + esc(engineLabel) +
        (engineOptions.length ? engineSelect : engineSelect + engineHint) + "</label>" +
        materialsNote +
        "<label class='cosmos-craft-label'>Target platforms<div class='cosmos-craft-platforms'>" +
        PLATFORMS.map(function (platform) {
          var checked = platforms.indexOf(platform) !== -1 ? " checked" : "";
          return '<label class="cosmos-craft-check"><input type="checkbox" value="' + platform + '"' + checked + "> " + platform + "</label>";
        }).join("") + "</div></label></div>",
        "</div>",
      ], function () {
        var checked = Array.prototype.slice.call(
          document.querySelectorAll("#cosmos-craft-modal .cosmos-craft-check input:checked"));
        var settings = {
          aspect_ratio: ($("cosmos-craft-prod-aspect") || {}).value || aspect,
          video_engine: (($("cosmos-craft-prod-videoengine") || {}).value || ""),
          target_platforms: checked.map(function (box) { return box.value; }),
        };
        var enginePick = ($("cosmos-craft-prod-engine") || {}).value || "";
        if (enginePick && enginePick.indexOf("|") !== -1) {
          var parts = enginePick.split("|");
          settings.video_provider = parts[0];
          settings.video_model = parts.slice(1).join("|");
          settings.video_engine = "";
        }
        return api("/recommendations/" + recId + "/production", {
          method: "POST",
          body: {
            confirmed: true,
            overrides: {
              title: ($("cosmos-craft-prod-title") || {}).value || "",
              creative_direction: ($("cosmos-craft-prod-direction") || {}).value || "",
              settings: settings,
            },
          },
        }).then(function (result) {
          toast("GENESIS production started: " + (result.project && result.project.id || "project created"));
          ensureProductionPolling();
          loadRecs();
        }).catch(function (err) {
          if (err.code === "duplicate_project") {
            throw new Error("This recommendation already has an active GENESIS project.");
          }
          throw err;
        });
      }, null, "Confirm & Start Production");
    }).catch(function (err) { toast(describeError(err)); });
  }

  // ------------------------------------------------------------------
  // Format Library modal (compact centered panel)
  //
  // Opens from a card's Formats button. Formats render as a HORIZONTAL TAB
  // STRIP — clicking a tab displays only that format's landing page (its
  // description, requirement labels, add-row (upload / link / clip
  // duration) and its reference video cards with Delete / Select).
  // Selecting a reference ties it to the product.
  // ------------------------------------------------------------------
  function ensureFormatBackdrop() {
    var backdrop = $("cosmos-craft-formatpop-backdrop");
    if (backdrop) return backdrop;
    backdrop = document.createElement("div");
    backdrop.id = "cosmos-craft-formatpop-backdrop";
    backdrop.className = "cosmos-craft-formatpop-backdrop hidden";
    var host = $("cosmos-view") || document.body;
    host.appendChild(backdrop);
    return backdrop;
  }

  function ensureFormatPopover() {
    var pop = $("cosmos-craft-formatpop");
    if (pop) return pop;
    ensureFormatBackdrop();
    pop = document.createElement("div");
    pop.id = "cosmos-craft-formatpop";
    pop.className = "cosmos-craft-formatpop hidden";
    pop.setAttribute("role", "dialog");
    pop.setAttribute("aria-modal", "true");
    pop.innerHTML = '<div class="cosmos-craft-formatpop-head">' +
      '<button type="button" class="cosmos-btn" id="cosmos-craft-formatpop-back">Back</button>' +
      "<div><h3>Format Library</h3>" +
      '<p class="cosmos-craft-formatpop-sub" id="cosmos-craft-formatpop-context"></p></div>' +
      '<input id="cosmos-craft-formatpop-search" class="cosmos-craft-input" placeholder="Search formats…">' +
      '<button type="button" class="cosmos-btn cosmos-craft-formatpop-close" id="cosmos-craft-formatpop-close" aria-label="Close Format Library">×</button>' +
      "</div>" +
      '<div class="cosmos-craft-formatpop-body" id="cosmos-craft-formatpop-list"></div>';
    var host = $("cosmos-view") || document.body;
    host.appendChild(pop);
    return pop;
  }

  function openFormatPopover(context) {
    S.formatPop = context || {};
    S.formatPage = null;
    var pop = ensureFormatPopover();
    var contextLabel = $("cosmos-craft-formatpop-context");
    if (contextLabel) {
      var rec = S.formatPop.recId ? S.recs.filter(function (r) { return r.id === S.formatPop.recId; })[0] : null;
      contextLabel.textContent = rec
        ? "Reference videos are reverse-engineered once, stored as Vault skills and reused — select one for “" + (rec.title || "this product") + "”. If the character cannot be used, production falls back to Faceless with the format's seeded prompt."
        : "Every format is a landing page — open one to see its reference videos, upload clips or paste a TikTok / YouTube / Facebook link.";
    }
    if (!S.formatsLoaded) loadAllFormats();
    loadToken(); // reference previews need the ?token= media URL
    loadReferences();
    show(ensureFormatBackdrop(), true);
    show(pop, true);
    renderFormatPopover();
    icons();
  }

  function closeFormatPopover() {
    S.formatPop = null;
    S.formatPage = null;
    var pop = $("cosmos-craft-formatpop");
    if (pop) show(pop, false);
    var backdrop = $("cosmos-craft-formatpop-backdrop");
    if (backdrop) show(backdrop, false);
    stopReferencePolling();
  }

  function openFormatPage(formatId) {
    if (!S.formatPop) return;
    S.formatPage = formatId;
    S.formatPopSearch = "";
    var search = $("cosmos-craft-formatpop-search");
    if (search) search.value = "";
    renderFormatPopover();
    var body = $("cosmos-craft-formatpop-list");
    if (body) body.scrollTop = 0;
    icons();
  }

  function closeFormatPage() {
    S.formatPage = null;
    renderFormatPopover();
    icons();
  }

  function selectedReferenceId() {
    if (!S.formatPop) return null;
    if (S.formatPop.recId) {
      var rec = S.recs.filter(function (r) { return r.id === S.formatPop.recId; })[0];
      return rec && rec.reference_selection ? rec.reference_selection.reference_id : null;
    }
    if (S.formatPop.candidateId && S.candidateSelections[S.formatPop.candidateId]) {
      return S.candidateSelections[S.formatPop.candidateId].reference_id;
    }
    return null;
  }

  function modePill(mode, modes) {
    var allowed = (modes || []).indexOf(mode) !== -1;
    return '<span class="cosmos-pill cosmos-pill-' + (allowed ? "ok" : "muted") + '" title="' +
      (allowed ? "This format supports " : "This format does NOT support ") +
      (mode === "character" ? "a character sheet" : "faceless production") + '">' +
      (mode === "character" ? "Characterize" : "Faceless") + "</span>";
  }

  function referenceCard(ref) {
    var status = ref.status || "preparing";
    var selected = selectedReferenceId() === ref.id;
    var silent = ref.audio_mode === "silent";
    var src = ref.media_id ? mediaSrc("/api/studio/media/" + ref.media_id) : (ref.source_url || "");
    var preview = status === "ready" && src
      ? '<video class="cosmos-craft-refvideo" data-adsflow-ref-video="' + esc(ref.id) + '" src="' + esc(src) + '" playsinline controls preload="metadata"></video>' +
        '<button type="button" class="cosmos-craft-refexpand" data-adsflow-ref-fullscreen="' + esc(ref.id) + '" title="Fullscreen">' +
        '<i data-lucide="maximize" class="w-3.5 h-3.5"></i></button>'
      : '<div class="cosmos-craft-refvideo cosmos-craft-thumb-empty"><i data-lucide="' +
        (status === "failed" ? "alert-triangle" : "loader") + '"></i></div>';
    var statusPill = status === "ready"
      ? '<span class="cosmos-pill cosmos-pill-ok">Ready</span>'
      : status === "failed"
        ? '<span class="cosmos-pill cosmos-pill-error" title="' + esc(ref.reason || "") + '">Failed</span>'
        : '<span class="cosmos-pill cosmos-pill-running">Reverse engineering…</span>';
    // Motion-capture state: a structural-only analysis has no motion to
    // mirror — offer the vision re-analyze upgrade.
    var analysis = ref.analysis || {};
    var motionPill = status === "ready"
      ? (analysis.quality === "visual" && (analysis.timeline || []).length
        ? '<span class="cosmos-pill cosmos-pill-ok" title="Motion timeline captured — production mirrors the reference beat by beat">Motion ✓</span>'
        : '<span class="cosmos-pill cosmos-pill-muted" title="Structure only (scene cuts) — no motion captured yet. Re-analyze to capture the beat-by-beat actions.">Structure only</span>')
      : "";
    var reanalyzeBtn = status === "ready" && !(analysis.quality === "visual" && (analysis.timeline || []).length)
      ? '<button type="button" class="cosmos-btn" data-adsflow-ref-reanalyze="' + esc(ref.id) + '"' +
        ' title="Capture this reference\u2019s motion timeline (keyframe vision pass) — production can then mirror the actions beat by beat">Re-analyze motion</button>'
      : "";
    return '<div class="cosmos-craft-refcard' + (selected ? " is-selected" : "") + '">' +
      '<div class="cosmos-craft-refvideo-wrap">' + preview + "</div>" +
      '<div class="cosmos-craft-refmeta">' + statusPill + motionPill +
      '<button type="button" class="cosmos-craft-refaudio' + (silent ? " is-silent" : "") + '" data-adsflow-ref-audio="' + esc(ref.id) + '"' +
      ' title="' + (silent
        ? "Silent render is ON for this reference — click for sound"
        : "Sound on — click to make every production from this reference SILENT (no speech, no music)") + '">' +
      '<i data-lucide="' + (silent ? "volume-x" : "volume-2") + '" class="w-3.5 h-3.5"></i></button>' +
      "</div>" +
      '<div class="cosmos-craft-refactions">' + reanalyzeBtn +
      '<button type="button" class="cosmos-btn cosmos-craft-danger" data-adsflow-ref-delete="' + esc(ref.id) + '">Delete</button>' +
      '<button type="button" class="cosmos-btn' + (selected ? "" : " is-primary") + '" data-adsflow-ref-select="' + esc(ref.id) + '"' +
      (selected ? " disabled" : "") + ">" + (selected ? "Selected" : "Select") + "</button>" +
      "</div>" +
      "</div>";
  }

  function refAddRow(fmt) {
    return '<div class="cosmos-craft-refadd">' +
      '<label class="cosmos-btn">Upload video' +
      '<input type="file" accept="video/mp4,video/webm,video/quicktime,video/*" hidden data-adsflow-ref-upload="' + esc(fmt.id) + '"></label>' +
      '<input type="url" class="cosmos-craft-input cosmos-craft-refurl" data-adsflow-ref-url="' + esc(fmt.id) + '" ' +
      'placeholder="TikTok / YouTube / Facebook link">' +
      '<button type="button" class="cosmos-btn" data-adsflow-ref-link="' + esc(fmt.id) + '">Add link</button>' +
      '<label class="cosmos-craft-refduration" title="How much of the reference the AI video generator mirrors (minimum 10s)">' +
      'Clip<select class="cosmos-craft-input" data-adsflow-ref-duration="' + esc(fmt.id) + '">' +
      [10, 15, 20, 30, 60].map(function (sec) {
        return '<option value="' + sec + '"' + (sec === 10 ? " selected" : "") + ">" + sec + "s</option>";
      }).join("") + "</select></label>" +
      "</div>";
  }

  function refsSection(fmt) {
    var refs = refsForFormat(fmt.id);
    return '<div class="cosmos-craft-formatrefs">' +
      (refs.length
        ? '<p class="cosmos-craft-refcount">' + refs.length + " reference video" + (refs.length === 1 ? "" : "s") +
          " — reverse-engineered once, stored as Vault skills, reused forever.</p>" +
          refs.map(referenceCard).join("")
        : '<p class="cosmos-craft-hint">No reference videos yet — upload one or paste a link above. ' +
          "The agent reverse-engineers it once, names the skill after the video and reuses it.</p>") +
      "</div>";
  }

  // Horizontal tab strip — one tab per format; a tab's video cards only
  // render after it is clicked (S.formatPage).
  function formatTabs() {
    var needle = S.formatPopSearch.trim().toLowerCase();
    var items = (S.formats || []).filter(function (fmt) {
      if (fmt.enabled === false) return false;
      if (!needle) return true;
      var hay = (fmt.name + " " + (fmt.description || "") + " " + (fmt.tags || []).join(" ")).toLowerCase();
      return hay.indexOf(needle) !== -1;
    });
    var tabs = items.slice(0, 80).map(function (fmt) {
      var refs = refsForFormat(fmt.id).length;
      return '<button type="button" class="cosmos-craft-formattab' +
        (S.formatPage === fmt.id ? " is-active" : "") +
        '" data-adsflow-format-open="' + esc(fmt.id) + '">' + esc(fmt.name) +
        (refs ? ' <span class="cosmos-craft-tabcount">' + refs + "</span>" : "") +
        "</button>";
    });
    if (items.length > 80) {
      tabs.push('<span class="cosmos-craft-hint">+' + (items.length - 80) + " more — refine the search.</span>");
    }
    return '<div class="cosmos-craft-formattabs" role="tablist">' +
      (tabs.join("") || '<span class="cosmos-craft-hint">No formats match.</span>') + "</div>";
  }

  // A format's landing page — its full reference-video management view.
  function formatLanding(fmt) {
    var category = (S.categories || []).filter(function (c) { return c.id === fmt.category_id; })[0] || {};
    return '<div class="cosmos-craft-formatlanding">' +
      '<div class="cosmos-craft-formathead">' +
      '<div><h4 class="cosmos-craft-formattitle">' + esc(fmt.name) +
      ' <span class="cosmos-pill cosmos-pill-muted">' + esc(category.name || fmt.category_id) + "</span></h4>" +
      '<p class="cosmos-craft-summary">' + esc(fmt.description || "") + "</p></div>" +
      '<div class="cosmos-craft-recmeta cosmos-craft-formatmeta">' +
      modePill("faceless", fmt.subject_modes) +
      modePill("character", fmt.subject_modes) +
      (fmt.duration_hint ? "<span>" + esc(fmt.duration_hint) + "</span>" : "") +
      "</div>" +
      "</div>" +
      refAddRow(fmt) +
      refsSection(fmt) +
      "</div>";
  }

  function renderFormatPopover() {
    if (!S.formatPop) return;
    var host = $("cosmos-craft-formatpop-list");
    if (!host) return;
    var headTitle = document.querySelector("#cosmos-craft-formatpop-head h3");
    if (headTitle) headTitle.textContent = "Format Library";
    if (!S.formatsLoaded) {
      host.innerHTML = '<p class="cosmos-craft-hint">Loading the Format Library…</p>';
      return;
    }
    if (S.formatPage) {
      // A tab is open: the format's landing page renders UNDER the tab strip.
      var fmt = (S.formats || []).filter(function (f) { return f.id === S.formatPage; })[0];
      if (!fmt) {
        S.formatPage = null;
        host.innerHTML = formatTabs() +
          '<p class="cosmos-craft-hint">Pick a format tab to see its reference videos.</p>';
        icons();
        return;
      }
      host.innerHTML = formatTabs() + formatLanding(fmt);
      icons();
      return;
    }
    // No tab clicked yet — only the horizontal tab list shows.
    host.innerHTML = formatTabs() +
      '<p class="cosmos-craft-hint">Pick a format tab above to see its reference videos.</p>';
    icons();
  }

  function selectReference(recOrCandidate, refId) {
    var ref = (S.references || []).filter(function (r) { return r.id === refId; })[0];
    if (!ref) return;
    if (S.formatPop && S.formatPop.recId) {
      api("/recommendations/" + S.formatPop.recId + "/reference", {
        method: "POST",
        body: { reference_id: refId },
      }).then(function (result) {
        var selection = result.reference_selection || {};
        var notes = selection.fallback_notes || [];
        loadRecs();
        renderFormatPopover();
        loadRecModalRefresh(S.formatPop.recId); // the Details modal stays open underneath
        toast(notes.length
          ? "Reference selected — " + notes[0]
          : "Reference selected — its Vault recipe will be mirrored in production.");
      }).catch(function (err) { toast(describeError(err)); });
      return;
    }
    if (S.formatPop && S.formatPop.candidateId) {
      S.candidateSelections[S.formatPop.candidateId] = { reference_id: refId, format_id: ref.format_id };
      renderFormatPopover();
      toast(ref.status === "ready"
        ? "Reference selected — it will be used when this candidate is crafted for production."
        : "Reference selected — production falls back to the format's seeded prompt until its analysis is ready.");
      if (window.Cosmos && window.Cosmos.refresh) {
        // refresh the candidate card pill without a full state reload
        try { window.dispatchEvent(new CustomEvent("cosmos-candidate-selection")); } catch (err) { /* optional */ }
      }
    }
  }

  function referenceDuration(formatId) {
    var select = document.querySelector('[data-adsflow-ref-duration="' + formatId + '"]');
    var value = select ? parseInt(select.value, 10) : 10;
    return isFinite(value) && value >= 10 ? value : 10; // AI-generator minimum
  }

  function addReferenceLink(formatId) {
    var input = document.querySelector('[data-adsflow-ref-url="' + formatId + '"]');
    var url = input && input.value ? input.value.trim() : "";
    if (!url) { toast("Paste a TikTok, YouTube or Facebook video link first."); return; }
    toast("Adding reference — reverse engineering starts…");
    api("/references", {
      method: "POST",
      body: { source_type: "link", url: url, format_id: formatId, target_duration: referenceDuration(formatId) },
    }).then(function (ref) {
      if (input) input.value = "";
      loadReferences();
      startReferencePolling();
      toast("Reference added (" + ref.source_platform + ") — reverse engineering in the background.");
    }).catch(function (err) { toast(describeError(err)); });
  }

  function uploadReferenceFile(formatId, file) {
    if (!file) return;
    if (file.size > 25 * 1024 * 1024) {
      toast("Reference videos are limited to 25 MB — trim the clip or use a link.");
      return;
    }
    toast("Uploading reference video…");
    uploadFileToMedia(file).then(function (uploaded) {
      var name = String(file.name || "Reference").replace(/\.[a-z0-9]+$/i, "").replace(/[_-]+/g, " ").trim() || "Reference video";
      return api("/references", {
        method: "POST",
        body: { source_type: "upload", media_id: uploaded.id, format_id: formatId,
                name: name.slice(0, 120), target_duration: referenceDuration(formatId) },
      }).then(function () {
        toast("Reference uploaded — analyzing structure…");
        loadReferences();
        startReferencePolling();
      });
    }).catch(function (err) { toast(describeError(err)); });
  }

  function reanalyzeReferenceMotion(refId) {
    if (!refId || S.reanalyzingRefs[refId]) return;
    S.reanalyzingRefs[refId] = true;
    toast("Capturing the reference's motion timeline (keyframe vision pass)…");
    api("/references/" + refId + "/reanalyze", { method: "POST", body: {} })
      .then(function () {
        startReferencePolling();
        renderFormatPopover();
      })
      .catch(function (err) { toast(describeError(err)); })
      .then(function () { delete S.reanalyzingRefs[refId]; });
  }

  function toggleReferenceAudio(refId) {
    var ref = (S.references || []).filter(function (r) { return r.id === refId; })[0];
    if (!ref) return;
    var next = ref.audio_mode === "silent" ? "sound" : "silent";
    api("/references/" + refId + "/audio", { method: "POST", body: { audio_mode: next } })
      .then(function (updated) {
        ref.audio_mode = updated.audio_mode;
        renderFormatPopover();
        toast(next === "silent"
          ? "Silent render ON for this reference — its productions get no speech and no music."
          : "Sound on for this reference.");
      })
      .catch(function (err) { toast(describeError(err)); });
  }

  function fullscreenReferenceVideo(refId) {
    var video = document.querySelector('video[data-adsflow-ref-video="' + refId + '"]');
    if (!video) return;
    var request = video.requestFullscreen || video.webkitRequestFullscreen || video.msRequestFullscreen;
    if (request) {
      try {
        var result = request.call(video);
        if (result && result.catch) result.catch(function () { overlayFullscreenVideo(video); });
        return;
      } catch (err) { /* fall through to the overlay */ }
    }
    overlayFullscreenVideo(video);
  }

  function overlayFullscreenVideo(video) {
    var existing = $("cosmos-craft-refvideo-full");
    if (existing) existing.remove();
    var overlay = document.createElement("div");
    overlay.id = "cosmos-craft-refvideo-full";
    overlay.innerHTML = '<video src="' + esc(video.getAttribute("src") || "") + '" playsinline controls autoplay></video>' +
      '<button type="button" class="cosmos-craft-refvideo-close" aria-label="Close">&times;</button>';
    overlay.addEventListener("click", function (event) {
      if (event.target === overlay || event.target.closest(".cosmos-craft-refvideo-close")) overlay.remove();
    });
    document.body.appendChild(overlay);
  }

  // -- production progress (live loading indicator on the card) -----------
  function ensureProductionPolling() {
    if (S.prodTimer) return;
    S.prodTimer = setInterval(function () {
      var active = (S.recs || []).filter(function (r) {
        var job = (r.production_jobs || []).slice(-1)[0] || {};
        return r.status === "in_production" && (r.production_jobs || []).length
          && ["succeeded", "failed", "cancelled", "render_failed"].indexOf(job.status) === -1;
      });
      if (!active.length) { stopProductionPolling(); return; }
      active.forEach(function (rec) { updateProductionProgress(rec.id); });
    }, 5000);
  }

  function stopProductionPolling() {
    if (S.prodTimer) { clearInterval(S.prodTimer); S.prodTimer = null; }
  }

  function updateProductionProgress(recId) {
    var strip = document.querySelector('[data-prod-progress="' + recId + '"]');
    if (!strip) return;
    api("/recommendations/" + recId + "/production-progress")
      .then(function (p) {
        if (p.media_id) {
          strip.innerHTML = '<i data-lucide="check" class="w-3.5 h-3.5"></i>' +
            "<span>Video ready</span>" +
            (p.media_id ? ' <a href="' + esc(mediaSrc("/api/studio/media/" + p.media_id)) +
              '" target="_blank" rel="noopener">watch →</a>' : "");
          strip.classList.add("is-done");
          icons();
          loadRecs(); // re-render from the synced job entry
          return;
        }
        if (p.error) {
          strip.innerHTML = '<i data-lucide="alert-triangle" class="w-3.5 h-3.5"></i>' +
            "<span>" + esc(String(p.error).slice(0, 160)) + "</span>";
          strip.classList.add("is-error");
          icons();
          loadRecs(); // re-render from the synced job entry
          return;
        }
        var stage = p.stage || p.status || "working";
        var bits = ["Production " + esc(String(stage)) + "…"];
        if (p.scenes_total) bits.push("scene " + (p.scenes_ready || 0) + "/" + p.scenes_total);
        if (p.elapsed_seconds != null) bits.push(Math.round(p.elapsed_seconds) + "s elapsed");
        if (p.detail) bits.push(esc(String(p.detail).slice(0, 110)));
        strip.innerHTML = '<i data-lucide="loader" class="w-3.5 h-3.5 cosmos-craft-progspin"></i>' +
          "<span>" + bits.join(" · ") + "</span>";
        icons();
      })
      .catch(function () { /* transient — next tick retries */ });
  }

  function cancelProduction(recId) {
    if (!window.confirm("Cancel this production? The render stops and you can start again anytime.")) return;
    api("/recommendations/" + recId + "/production-cancel", { method: "POST", body: {} })
      .then(function (result) {
        toast(result.ok ? "Production cancelled — Produce again anytime." : "Cancel requested.");
        loadRecs();
      })
      .catch(function (err) { toast(describeError(err)); });
  }

  function deleteReference(refId) {
    if (!window.confirm("Delete this reference video? Its Vault skill stays for history.")) return;
    api("/references/" + refId, { method: "DELETE" }).then(function () {
      loadReferences();
    }).catch(function (err) { toast(describeError(err)); });
  }

  function uploadFileToMedia(file) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () {
        var bytes = new Uint8Array(reader.result);
        var binary = "";
        for (var i = 0; i < bytes.length; i += 1) binary += String.fromCharCode(bytes[i]);
        fetch("/api/studio/free/uploads", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ filename: file.name || "reference.mp4", data_base64: btoa(binary) }),
        }).then(function (response) { return response.json(); }).then(function (data) {
          var mediaId = data && (data.media_id || data.id || (data.item && data.item.id));
          if (mediaId) resolve({ id: mediaId, url: data.public_url || "/api/studio/media/" + mediaId });
          else reject(new Error((data && data.error) || "Upload failed."));
        }).catch(reject);
      };
      reader.onerror = function () { reject(new Error("Could not read the file.")); };
      reader.readAsArrayBuffer(file);
    });
  }

  // ------------------------------------------------------------------
  // candidates (agent-recommended product cards) → craft → production
  // ------------------------------------------------------------------
  function candidateAffiliateUrl(candidate) {
    var payload = candidate.payload || {};
    if (candidate.affiliate_validation && candidate.affiliate_validation.url) {
      return candidate.affiliate_validation.url;
    }
    return payload.product_url || payload.url || null;
  }

  function candidateSelection(candidateId) {
    return S.candidateSelections[candidateId] || null;
  }

  // Per-candidate Duration overrides set on the Ads board cards. Stored
  // until the recommendation exists, then applied before the production
  // review opens. Everything else follows the global defaults.
  function setCandidateCreative(candidateId, patch) {
    var id = String(candidateId || "");
    if (!id) return null;
    var current = S.candidateSelections[id] || {};
    var patchData = patch || {};
    if (patchData.duration_seconds !== undefined) current.duration_seconds = patchData.duration_seconds || null;
    S.candidateSelections[id] = current;
    return current;
  }

  function applySelectionAndReview(candidateId, recId) {
    var selection = S.candidateSelections[candidateId] || {};
    var calls = [];
    if (selection.reference_id) {
      calls.push(api("/recommendations/" + recId + "/reference", {
        method: "POST",
        body: { reference_id: selection.reference_id },
      }).catch(function () { return null; })); // selection is best-effort
    }
    if (selection.duration_seconds) {
      // The candidate card's Duration override, applied to the freshly
      // crafted recommendation before the review modal opens.
      calls.push(api("/recommendations/" + recId + "/duration", {
        method: "POST",
        body: { duration_seconds: selection.duration_seconds },
      }).catch(function () { return null; }));
    }
    Promise.all(calls).then(function () {
      delete S.candidateSelections[candidateId];
      loadRecs();
      openProductionReview(recId);
    });
  }

  function awaitRecommendation(productId, candidateId, tries) {
    tries = tries || 0;
    if (tries > 200) { // ~10 minutes at 3s
      toast("Craft is taking long — the Recommendation will appear in the grid below.");
      return;
    }
    S.candidatePoll = setTimeout(function () {
      api("/products").then(function (data) {
        S.products = data.products || [];
        S.queue = data.queue || S.queue;
        updateSummary();
        var product = S.products.filter(function (p) { return p.id === productId; })[0];
        if (product && product.recommendation_id) {
          loadRecs();
          applySelectionAndReview(candidateId, product.recommendation_id);
          return;
        }
        if (product && product.status === "failed") {
          toast("Craft failed for this candidate: " + (product.error || "unknown reason"));
          return;
        }
        awaitRecommendation(productId, candidateId, tries + 1);
      }).catch(function () {
        awaitRecommendation(productId, candidateId, tries + 1);
      });
    }, 3000);
  }

  function produceFromCandidate(candidate) {
    candidate = candidate || {};
    var url = candidateAffiliateUrl(candidate);
    if (!url) {
      toast("This candidate has no affiliate link — it is not listed for production.");
      return;
    }
    var candidateId = candidate.id;
    toast("Crafting candidate: " + (candidate.title || "product") + "…");
    api("/products", { method: "POST", body: { links: url } }).then(function (result) {
      var added = (result.added || [])[0];
      var dupe = ((result.duplicates || [])[0] || {}).product || null;
      var product = added || dupe;
      if (!product) { toast("This product is already in the pipeline."); return null; }
      if (product.recommendation_id) {
        // Crafted before — go straight to production review.
        applySelectionAndReview(candidateId, product.recommendation_id);
        return null;
      }
      if (product.status !== "pending" && product.status !== "failed" &&
          product.status !== "requires_attention" && product.status !== "completed") {
        toast("Already crafting — the production review opens when the Recommendation is ready.");
        awaitRecommendation(product.id, candidateId);
        return null;
      }
      return api("/products/" + product.id + "/craft", { method: "POST", body: {} }).then(function () {
        startPolling();
        toast("Crafting… the production review opens when the Recommendation is ready.");
        awaitRecommendation(product.id, candidateId);
      });
    }).catch(function (err) { toast(describeError(err)); });
  }

  // ------------------------------------------------------------------
  // modal (module-local, styled with the COSMOS modal classes)
  // ------------------------------------------------------------------
  function ensureModal() {
    var modal = $("cosmos-craft-modal");
    if (modal) return modal;
    modal = document.createElement("div");
    modal.id = "cosmos-craft-modal";
    modal.className = "cosmos-modal hidden";
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.innerHTML = '<div class="cosmos-modal-card">' +
      '<div class="cosmos-modal-head"><h3 id="cosmos-craft-modal-title"></h3>' +
      '<button type="button" class="cosmos-modal-close" data-adsflow-close aria-label="Close">×</button></div>' +
      '<div class="cosmos-modal-body" id="cosmos-craft-modal-body"></div>' +
      '<div class="cosmos-modal-actions" id="cosmos-craft-modal-actions"></div></div>';
    var host = $("cosmos-view") || document.body;
    host.appendChild(modal);
    modal.addEventListener("click", function (event) {
      if (event.target === modal || event.target.closest("[data-adsflow-close]")) closeModal();
    });
    return modal;
  }

  function openModal(title, bodyHtml, onSubmit, extraActions, submitLabel) {
    var modal = ensureModal();
    $("cosmos-craft-modal-title").textContent = title || "";
    $("cosmos-craft-modal-body").innerHTML = bodyHtml.join("");
    var actions = $("cosmos-craft-modal-actions");
    var buttons = (extraActions || []).slice();
    if (onSubmit) {
      buttons.push('<button type="button" class="cosmos-btn is-primary" id="cosmos-craft-modal-submit">' +
        esc(submitLabel || "Save") + "</button>");
    }
    buttons.push('<button type="button" class="cosmos-btn" data-adsflow-close>Close</button>');
    actions.innerHTML = buttons.join("");
    S.modalSubmit = onSubmit;
    var submit = $("cosmos-craft-modal-submit");
    if (submit) submit.addEventListener("click", function () {
      if (!S.modalSubmit) return;
      submit.disabled = true;
      Promise.resolve().then(S.modalSubmit).then(function () {
        submit.disabled = false;
        closeModal();
      }).catch(function (err) {
        submit.disabled = false;
        toast(describeError(err));
      });
    });
    show(modal, true);
    icons();
    var first = modal.querySelector("input, textarea, select");
    if (first) first.focus();
  }

  function closeModal() {
    var modal = $("cosmos-craft-modal");
    if (modal) show(modal, false);
    S.modalSubmit = null;
  }

  // ------------------------------------------------------------------
  // events (document-level delegation — survives division re-renders)
  // ------------------------------------------------------------------
  function bind() {
    if (S.initialized || typeof document === "undefined") return;
    S.initialized = true;
    document.addEventListener("click", function (event) {
      var target = event.target.closest("[data-adsflow-open-rec],[data-adsflow-rec-details]," +
        "[data-adsflow-rec-produce],[data-adsflow-rec-formats],[data-adsflow-rec-delete]," +
        "[data-adsflow-rec-brief],[data-adsflow-rec-style],[data-adsflow-rec-mode]," +
        "[data-adsflow-rec-cmode],[data-adsflow-rec-regen],[data-adsflow-rec-drive]," +
        "[data-adsflow-rec-duplicate],[data-adsflow-rec-seo],[data-adsflow-prod-seo]," +
        "[data-adsflow-pick],[data-adsflow-ref-delete]," +
        "[data-adsflow-ref-select],[data-adsflow-ref-link],[data-adsflow-ref-audio]," +
        "[data-adsflow-ref-reanalyze]," +
        "[data-adsflow-ref-fullscreen],[data-adsflow-rec-cancel],[data-adsflow-product-craft]," +
        "[data-adsflow-product-remove],[data-drive-pick],[data-adsflow-open]," +
        "[data-adsflow-format-open]");
      if (!target) return;
      var attribute;
      if ((attribute = target.getAttribute("data-adsflow-product-craft"))) {
        craftProduct(attribute);
        return;
      }
      if ((attribute = target.getAttribute("data-adsflow-product-remove"))) {
        removeProduct(attribute);
        return;
      }
      if ((attribute = target.getAttribute("data-drive-pick"))) {
        pickDriveItem(attribute);
        return;
      }
      if ((attribute = target.getAttribute("data-adsflow-rec-seo"))) {
        openSeoModal(attribute);
        return;
      }
      if ((attribute = target.getAttribute("data-adsflow-prod-seo"))) {
        fillProductionSeoTitle(attribute);
        return;
      }
      if ((attribute = target.getAttribute("data-adsflow-open"))) {
        if (attribute === "formats") openFormatPopover({});
      } else if ((attribute = target.getAttribute("data-adsflow-format-open"))) {
        openFormatPage(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-rec-formats"))) {
        openFormatPopover({ recId: attribute });
      } else if ((attribute = target.getAttribute("data-adsflow-ref-select"))) {
        selectReference(null, attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-ref-audio"))) {
        toggleReferenceAudio(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-ref-reanalyze"))) {
        reanalyzeReferenceMotion(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-ref-fullscreen"))) {
        fullscreenReferenceVideo(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-ref-delete"))) {
        deleteReference(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-ref-link"))) {
        addReferenceLink(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-rec-delete"))) {
        deleteRecommendation(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-rec-produce"))) {
        openProductionReview(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-rec-cancel"))) {
        cancelProduction(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-rec-details"))) {
        openRecModal(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-open-rec"))) {
        openRecModal(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-rec-brief"))) {
        openBriefModal(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-rec-style"))) {
        openStyleChangeModal(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-rec-mode"))) {
        openModeChangeModal(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-rec-cmode"))) {
        changeCreativeMode(target.getAttribute("data-adsflow-rec-id") || "", attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-rec-regen"))) {
        if (window.confirm("Regenerate AI-crafted images from the original references? Originals are never touched.")) {
          toast("Regeneration started — the card updates when the new images land.");
          pollRegeneration(attribute);
          api("/recommendations/" + attribute + "/regenerate-images", { method: "POST", body: {} })
            .then(function () { toast("Regeneration running in the background."); })
            .catch(function (err) { toast(describeError(err)); });
        }
      } else if ((attribute = target.getAttribute("data-adsflow-rec-drive"))) {
        api("/recommendations/" + attribute + "/drive", { method: "POST", body: {} })
          .then(function (result) {
            toast("Organized: " + result.mirror.written + " file(s) mirrored" +
              (result.drive.uploaded ? ", " + result.drive.uploaded + " uploaded to Drive." : "."));
          }).catch(function (err) { toast(describeError(err)); });
      } else if ((attribute = target.getAttribute("data-adsflow-rec-duplicate"))) {
        api("/recommendations/" + attribute + "/duplicate", { method: "POST", body: {} })
          .then(function () { toast("Recommendation duplicated."); loadRecs(); })
          .catch(function (err) { toast(describeError(err)); });
      } else if ((attribute = target.getAttribute("data-adsflow-pick"))) {
        var recId = (S.currentDetailRec && S.currentDetailRec.id) || null;
        if (recId) {
          api("/recommendations/" + recId + "/preferred-image", { method: "POST", body: { media_id: attribute } })
            .then(function () { toast("Preferred image selected."); openRecModal(recId); loadRecs(); })
            .catch(function (err) { toast(describeError(err)); });
        }
      }
    });

    // Static controls inside the division block (rebound per render via ids).
    document.addEventListener("click", function (event) {
      if (event.target.closest("#cosmos-craft-add-links")) addLinks();
      else if (event.target.closest("#cosmos-craft-refresh-recs")) loadRecs();
      else if (event.target.closest("#cosmos-craft-open-formatlibrary")) {
        // Standalone Format Library — manage reference videos without a
        // recommendation context (add links / uploads per format).
        openFormatPopover({});
      }
      else if (event.target.closest("#cosmos-craft-formatpop-back")) {
        if (S.formatPage) closeFormatPage(); // landing page → back to the library grid
        else closeFormatPopover();
      }
      else if (event.target.closest("#cosmos-craft-formatpop-close") ||
               event.target.id === "cosmos-craft-formatpop-backdrop") {
        closeFormatPopover();
      }
      else if (event.target.closest("#cosmos-craft-drive-toggle")) toggleDrivePop();
      else if (event.target.closest("#cosmos-craft-drive-refresh")) loadDriveLinks(true);
      else if (S.driveOpen && !event.target.closest("#cosmos-craft-drivepop") &&
               !event.target.closest("#cosmos-craft-drive-toggle")) {
        toggleDrivePop(false); // outside click closes the Drive dropdown
      }
    });

    // typing in the textarea keeps the dropdown closed
    document.addEventListener("input", function (event) {
      if (event.target && event.target.id === "cosmos-craft-links" && S.driveOpen) {
        toggleDrivePop(false);
      }
    });

    // Change events are delegated too: the division panel DOM is rebuilt on
    // every agent switch, so direct listeners would be lost.
    document.addEventListener("change", function (event) {
      var target = event.target;
      if (!target) return;
      if (target.id === "cosmos-craft-formatpop-search") {
        S.formatPopSearch = target.value || "";
        renderFormatPopover();
      } else if (target.id === "cosmos-craft-duration") {
        // Global Ads Duration switch — syncs every active recommendation.
        saveCreativeSelection({ duration_seconds: parseInt(target.value, 10) });
      } else if (target.hasAttribute && target.hasAttribute("data-adsflow-rec-duration")) {
        setRecDuration(target.getAttribute("data-adsflow-rec-duration"), target.value);
      } else if (target.hasAttribute && target.hasAttribute("data-adsflow-ref-upload")) {
        var formatId = target.getAttribute("data-adsflow-ref-upload");
        var file = target.files && target.files[0];
        if (formatId && file) uploadReferenceFile(formatId, file);
        target.value = ""; // allow re-uploading the same file later
      }
    });

    // Escape closes the popover (Back button stays the primary path).
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        if (S.formatPop && S.formatPage) closeFormatPage();
        else if (S.formatPop) closeFormatPopover();
        if (S.driveOpen) toggleDrivePop(false);
      }
    });
  }

  // ------------------------------------------------------------------
  // polling (only while craft is active)
  // ------------------------------------------------------------------
  function hasActiveWork() {
    // Pending links wait for the owner's Craft click — they must not keep
    // a background poll alive forever. Only mid-flight states poll.
    return S.products.some(function (product) {
      return RUNNING_STATES.indexOf(product.status) !== -1;
    });
  }

  function activeCount() {
    var total = 0;
    Object.keys(S.queue.counts || {}).forEach(function (key) {
      if (RUNNING_STATES.indexOf(key) !== -1 || key === "pending") total += S.queue.counts[key];
    });
    return total;
  }

  function recSignature(products) {
    return (products || []).map(function (product) {
      return product.recommendation_id || "";
    }).join("|");
  }

  var idleTicks = 0; // a queued craft needs a moment before a worker picks it up

  function pollTick() {
    // loadQueue is ASYNC — the old tick compared stale snapshots and the
    // refresh-when-finished branch never ran (the "crafted images appear
    // after an indefinite time" bug). Await it, then compare for real.
    var before = activeCount();
    var beforeSig = S.recSignature;
    loadQueue().then(function () {
      var after = activeCount();
      var sig = recSignature(S.products);
      if (after < before) {
        loadRecs(); // a product finished — its crafted images just attached
      } else if (sig !== beforeSig) {
        loadRecs(); // a Recommendation just published (images still crafting)
      }
      S.recSignature = sig;
      if (!hasActiveWork()) {
        // Two consecutive idle ticks before stopping: a just-queued craft
        // is still "pending" until a worker frees up — don't drop the poll
        // inside that gap.
        idleTicks += 1;
        if (idleTicks >= 2) {
          idleTicks = 0;
          stopPolling();
          loadRecs(); // final sync so the last images always land
        }
      } else {
        idleTicks = 0;
      }
    });
  }

  function startPolling() {
    if (S.pollTimer || typeof setInterval === "undefined") return;
    idleTicks = 0;
    S.pollTimer = setInterval(pollTick, 2500);
  }

  function stopPolling() {
    if (S.pollTimer) { clearInterval(S.pollTimer); S.pollTimer = null; }
  }

  function pollRegeneration(recId) {
    // Regeneration is synchronous server-side and can outlive the client's
    // request timeout — follow the record instead of the request.
    stopRegenerationPolling();
    var seen = JSON.stringify((S.recs.filter(function (rec) {
      return rec.id === recId;
    })[0] || {}).crafted_images || []);
    var ticks = 0;
    S.regenPoll = setInterval(function () {
      ticks += 1;
      api("/recommendations/" + recId).then(function (rec) {
        var images = JSON.stringify(rec.crafted_images || []);
        if (images !== seen || ticks > 150) { // ~12 minutes at 4.8s
          stopRegenerationPolling();
          loadRecs();
          loadRecModalRefresh(recId);
          if (images !== seen) toast("New AI-crafted images are in.");
        }
      }).catch(function () { /* transient — keep following */ });
    }, 4800);
  }

  function stopRegenerationPolling() {
    if (S.regenPoll) { clearInterval(S.regenPoll); S.regenPoll = null; }
  }

  function startReferencePolling() {
    if (S.refTimer || typeof setInterval === "undefined") return;
    S.refTimer = setInterval(function () {
      var pending = (S.references || []).some(function (ref) {
        return ref.status === "preparing";
      });
      if (!pending) { stopReferencePolling(); return; }
      loadReferences();
    }, 3000);
  }

  function stopReferencePolling() {
    if (S.refTimer) { clearInterval(S.refTimer); S.refTimer = null; }
  }

  // ------------------------------------------------------------------
  // public API
  // ------------------------------------------------------------------
  function init() {
    bind();
    loadToken();
  }

  return {
    init: init,
    divisionBlock: divisionBlock,
    refresh: refresh,
    activeCount: activeCount,
    startPolling: startPolling,
    stopPolling: stopPolling,
    produceFromCandidate: produceFromCandidate,
    candidateSelection: candidateSelection,
    setCandidateCreative: setCandidateCreative,
    candidateAffiliateUrl: candidateAffiliateUrl,
    openFormatPopover: openFormatPopover,
    toggleDrivePop: toggleDrivePop,
    loadDriveLinks: loadDriveLinks,
  };
});
