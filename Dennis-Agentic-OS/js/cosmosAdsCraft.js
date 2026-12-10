/* =====================================================================
   COSMOS · Ads division — Product Craft (shared division capability)

   The product-to-creative workflow rendered INSIDE the Ads division panel
   of every COSMOS intelligence (same shared products/recommendations for
   all agents — one pipeline, one data layer):

     * link input + craft controls (Craft All / per product)
     * live processing queue with per-product states
     * Recommendations (original Shopee images are enough; AI-crafted
       images are an enhancement that can never block publication)
     * Ads Styles library, Character Library (Subject Mode), Drive storage
       — opened as modals so every agent can manage them in place

   Central rule, mirrored from the backend:
     Craft  = product intelligence + original assets + a Recommendation.
     Start Video Production = explicit review modal + confirmed POST to
     GENESIS. Craft NEVER starts video generation.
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
    queue: { counts: {}, active: [], total: 0 },
    products: [],
    recs: [],
    styles: [],
    styleCategory: "",
    styleMode: "",
    characters: [],
    subjectMode: "faceless",
    defaultStyleId: "",
    defaultCharacterId: "",
    drive: null,
    pollTimer: null,
    currentDetailRec: null,
    lastQueueSignature: "",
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
    if (S.mediaTokenLoading) return Promise.resolve(null);
    S.mediaTokenLoading = true;
    return fetch("/api/auth/session").then(function (response) { return response.json(); })
      .then(function (data) {
        S.mediaToken = (data && data.token) || null;
        S.mediaTokenLoading = false;
        if (S.mediaToken) refresh(); // re-render previews that loaded before the token
        return S.mediaToken;
      }).catch(function () {
        S.mediaTokenLoading = false;
        return null;
      });
  }

  function mediaSrc(url) {
    var text = String(url || "");
    if (!S.mediaToken || text.indexOf("/api/studio/media/") !== 0 || text.indexOf("token=") !== -1) {
      return text;
    }
    return text + (text.indexOf("?") === -1 ? "?" : "&") +
      "token=" + encodeURIComponent(S.mediaToken);
  }

  function timeAgo(iso) {
    if (!iso) return "";
    var then = new Date(iso).getTime();
    if (!then) return "";
    var mins = Math.max(0, Math.round((Date.now() - then) / 60000));
    if (mins < 1) return "just now";
    if (mins < 60) return mins + "m ago";
    var hours = Math.round(mins / 60);
    if (hours < 24) return hours + "h ago";
    return Math.round(hours / 24) + "d ago";
  }

  // ------------------------------------------------------------------
  // the Ads division block (returned as HTML into divisionPanel)
  // ------------------------------------------------------------------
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
      '<div class="cosmos-craft-blockbody">' +
      '<p class="cosmos-craft-hint">Paste Shopee affiliate links — the pipeline preserves the original product images, ' +
      "analyzes the product, recommends an explained Ads Style and publishes a Recommendation. Originals alone are " +
      "enough; AI-crafted images are added as an enhancement. Craft never starts video production — that is an " +
      "explicit handoff to GENESIS from a Recommendation." + "</p>" +
      '<div class="cosmos-craft-inline">' +
      '<textarea id="cosmos-craft-links" class="cosmos-craft-input" rows="2" placeholder="https://shopee.ph/product/123&#10;https://s.shopee.ph/XXXXXX (one per line)"></textarea>' +
      '<div class="cosmos-craft-actions">' +
      '<button type="button" class="cosmos-btn is-primary" id="cosmos-craft-add-links">Add &amp; Craft</button>' +
      '<button type="button" class="cosmos-btn" id="cosmos-craft-craft-all">Craft All</button>' +
      '<button type="button" class="cosmos-btn" data-adsflow-open="styles">Ads Styles</button>' +
      '<button type="button" class="cosmos-btn" data-adsflow-open="characters">Characters</button>' +
      '<button type="button" class="cosmos-btn" data-adsflow-open="storage">Storage</button>' +
      "</div>" +
      '<span id="cosmos-craft-links-feedback" class="cosmos-craft-feedback"></span>' +
      "</div>" +
      '<div class="cosmos-craft-subhead"><h4>Queue</h4></div>' +
      '<div id="cosmos-craft-queue" class="cosmos-craft-queue"></div>' +
      '<div class="cosmos-craft-subhead"><h4>Recommendations</h4>' +
      '<button type="button" class="cosmos-btn" id="cosmos-craft-refresh-recs" title="Refresh"><i data-lucide="refresh-cw" class="w-3.5 h-3.5"></i></button></div>' +
      '<div id="cosmos-craft-recs" class="cosmos-craft-grid"></div>' +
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
      renderQueue();
      return data;
    }).catch(function (err) { toast("Could not load products: " + describeError(err)); });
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

  function renderQueue() {
    var host = $("cosmos-craft-queue");
    var summary = $("cosmos-craft-summary-counts");
    if (summary) summary.textContent = craftCountsSummary() || "idle";
    if (!host) return;
    if (!S.products.length) {
      host.innerHTML = '<p class="cosmos-craft-hint">No products yet — paste Shopee affiliate links above.</p>';
      icons();
      return;
    }
    host.innerHTML = S.products.slice(0, 8).map(function (product) {
      var title = (product.product && product.product.title) || product.raw_url || "Product";
      var note = "";
      (product.progress || []).slice(-1).forEach(function (entry) { note = entry.note || entry.state; });
      var image = (product.images || [])[0];
      var thumb = image && image.url
        ? '<img class="cosmos-craft-thumb" src="' + esc(mediaSrc(image.url)) + '" alt="">'
        : '<div class="cosmos-craft-thumb cosmos-craft-thumb-empty"><i data-lucide="image"></i></div>';
      var actions = [];
      if (["pending", "failed", "requires_attention"].indexOf(product.status) !== -1) {
        actions.push('<button type="button" class="cosmos-btn" data-adsflow-craft="' + esc(product.id) + '">Craft</button>');
      }
      if (product.status === "requires_attention" && !(product.product && product.product.title)) {
        actions.push('<button type="button" class="cosmos-btn" data-adsflow-manual="' + esc(product.id) + '">Add manually</button>');
      }
      if (product.recommendation_id) {
        actions.push('<button type="button" class="cosmos-btn" data-adsflow-open-rec="' + esc(product.recommendation_id) + '">Recommendation</button>');
      }
      if (["pending", "completed", "failed", "requires_attention"].indexOf(product.status) !== -1) {
        actions.push('<button type="button" class="cosmos-btn cosmos-craft-danger" data-adsflow-remove="' + esc(product.id) + '">Remove</button>');
      }
      return '<div class="cosmos-craft-row">' +
        thumb +
        '<div class="cosmos-craft-rowbody">' +
        '<div class="cosmos-craft-rowtitle">' + esc(title) + "</div>" +
        '<div class="cosmos-craft-rowmeta">' + statePill(product.status) +
        ' <span class="cosmos-craft-note">' + esc(note) + "</span></div>" +
        "</div>" +
        '<div class="cosmos-craft-rowactions">' + actions.join("") + "</div>" +
        "</div>";
    }).join("");
    icons();
  }

  function loadRecs() {
    return api("/recommendations").then(function (data) {
      S.recs = data.recommendations || [];
      renderRecs();
    }).catch(function (err) { toast("Could not load recommendations: " + describeError(err)); });
  }

  function recCard(rec) {
    var product = rec.product || {};
    var style = rec.style || {};
    var image = null;
    (rec.crafted_images || []).forEach(function (img) { if (img.media_id === rec.preferred_image_id) image = img; });
    if (!image) image = (rec.crafted_images || [])[0] || (rec.original_images || [])[0];
    var thumb = image && image.url
      ? '<img class="cosmos-craft-cardimg" src="' + esc(mediaSrc(image.url)) + '" alt="">'
      : '<div class="cosmos-craft-cardimg cosmos-craft-thumb-empty"><i data-lucide="image"></i></div>';
    var price = product.price && (product.price.raw || product.price.min)
      ? esc(product.price.raw || product.price.min) : "";
    var badges = [];
    if (style.style_name) badges.push('<span class="cosmos-pill cosmos-pill-running">' + esc(style.style_name) + "</span>");
    badges.push('<span class="cosmos-pill cosmos-pill-' + (rec.subject_mode === "character" ? "ok" : "muted") + '">' +
      (rec.subject_mode === "character" ? "Character" : "Faceless") + "</span>");
    if (!(rec.crafted_images || []).length) {
      badges.push('<span class="cosmos-pill cosmos-pill-muted">Originals</span>');
    }
    if (rec.production_jobs && rec.production_jobs.length) {
      badges.push('<span class="cosmos-pill cosmos-pill-warn">In production</span>');
    }
    return '<div class="cosmos-craft-card" data-adsflow-rec="' + esc(rec.id) + '">' +
      '<div class="cosmos-craft-cardmedia">' + thumb +
      '<div class="cosmos-craft-badges">' + badges.join("") + "</div></div>" +
      '<div class="cosmos-craft-cardname">' + esc(rec.title || "Recommendation") + "</div>" +
      '<div class="cosmos-craft-recmeta">' +
      (price ? "<span>₱" + price + "</span>" : "") +
      (product.rating ? "<span>★ " + esc(product.rating) + "</span>" : "") +
      (product.sold_count != null ? "<span>" + esc(product.sold_count) + " sold</span>" : "") +
      "</div>" +
      '<div class="cosmos-craft-cardactions">' +
      '<button type="button" class="cosmos-btn" data-adsflow-rec-details="' + esc(rec.id) + '">Details</button>' +
      '<button type="button" class="cosmos-btn is-primary" data-adsflow-rec-produce="' + esc(rec.id) + '">Start Video Production</button>' +
      "</div>" +
      "</div>";
  }

  function renderRecs() {
    var host = $("cosmos-craft-recs");
    if (!host) return;
    if (!S.recs.length) {
      host.innerHTML = '<p class="cosmos-craft-hint">No recommendations yet — craft a product to receive the first one.</p>';
      icons();
      return;
    }
    host.innerHTML = S.recs.slice(0, 6).map(recCard).join("");
    icons();
  }

  function refresh() {
    if (!$("cosmos-craft-panel")) return; // no ads division panel in the DOM right now
    loadQueue();
    loadRecs();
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
    api("/products", { method: "POST", body: { links: input.value } }).then(function (result) {
      input.value = "";
      var added = (result.added || []).length;
      var dupes = (result.duplicates || []).length;
      var invalid = (result.invalid || []).length;
      var message = added + " added";
      if (dupes) message += ", " + dupes + " duplicate" + (dupes > 1 ? "s" : "") + " skipped";
      if (invalid) message += ", " + invalid + " invalid";
      if (feedback) feedback.textContent = message + ".";
      if (invalid) toast("Some links were rejected: " + describeError((result.invalid[0] || {}).reason));
      startPolling();
      loadQueue();
    }).catch(function (err) {
      if (feedback) feedback.textContent = describeError(err);
    });
  }

  function craftAll() {
    var button = $("cosmos-craft-craft-all");
    if (button) button.disabled = true;
    api("/products/craft-all", { method: "POST", body: { all: true } }).then(function (result) {
      toast("Crafting " + result.queued + " product(s).");
      startPolling();
      loadQueue();
    }).catch(function (err) { toast(describeError(err)); })
      .then(function () { if (button) button.disabled = false; });
  }

  function craftOne(productId) {
    api("/products/" + productId + "/craft", { method: "POST", body: {} }).then(function () {
      toast("Crafting started.");
      startPolling();
      loadQueue();
    }).catch(function (err) { toast(describeError(err)); });
  }

  function removeProduct(productId) {
    api("/products/" + productId, { method: "DELETE" }).then(function () {
      loadQueue();
    }).catch(function (err) { toast(describeError(err)); });
  }

  function openManualModal(productId) {
    var product = S.products.filter(function (p) { return p.id === productId; })[0];
    if (!product) return;
    openModal("Add product details manually", [
      '<p class="cosmos-craft-note">Automated access failed for this link. Provide the essentials — the craft pipeline continues with your data. Nothing is fabricated.</p>',
      '<label class="cosmos-craft-label">Title<input id="cosmos-craft-manual-title" class="cosmos-craft-input" value="' + esc(product.manual_data && product.manual_data.title || "") + '"></label>',
      '<label class="cosmos-craft-label">Description<textarea id="cosmos-craft-manual-desc" class="cosmos-craft-input" rows="3">' + esc(product.manual_data && product.manual_data.description || "") + "</textarea></label>",
      '<label class="cosmos-craft-label">Price (as shown, e.g. ₱299)<input id="cosmos-craft-manual-price" class="cosmos-craft-input" value="' + esc(product.manual_data && product.manual_data.price && product.manual_data.price.raw || "") + '"></label>',
      '<label class="cosmos-craft-label">Category (optional)<input id="cosmos-craft-manual-category" class="cosmos-craft-input" value="' + esc(product.manual_data && product.manual_data.category || "") + '"></label>',
    ], function () {
      return api("/products/" + productId + "/manual", {
        method: "POST",
        body: {
          title: ($("cosmos-craft-manual-title") || {}).value || "",
          description: ($("cosmos-craft-manual-desc") || {}).value || "",
          price: ($("cosmos-craft-manual-price") || {}).value || "",
          category: ($("cosmos-craft-manual-category") || {}).value || "",
        },
      }).then(function () {
        toast("Manual details saved — crafting with your data.");
        startPolling();
        loadQueue();
      });
    });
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
      openModal(rec.title || "Recommendation", [
        '<div class="cosmos-craft-detailgrid">',
        "<div><h4>Product</h4><p class='cosmos-craft-detailtext'>" + esc(product.title || rec.title) + "</p>" +
        "<p class='cosmos-craft-detailmeta'>Seller: " + esc(product.seller || "—") + " · Price: ₱" + price +
        (product.rating ? " · ★ " + esc(product.rating) : "") + (product.sold_count != null ? " · " + esc(product.sold_count) + " sold" : "") + "</p>" +
        "<p class='cosmos-craft-detailmeta'>" + (dataGaps ? "Not retrieved (never fabricated): " + dataGaps : "All key data retrieved.") + "</p>" +
        '<p class="cosmos-craft-detailmeta"><a href="' + esc(product.affiliate_url || "#") + '" target="_blank" rel="noopener">Affiliate link ↗</a></p>' +
        "<h4>Original images (Shopee)</h4><div class='cosmos-craft-shots'>" + (originalImgs || "<span class='cosmos-craft-detailmeta'>None preserved.</span>") + "</div></div>",
        "<div><h4>Creative intelligence</h4>" +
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
        '<button type="button" class="cosmos-btn" data-adsflow-rec-brief="' + esc(rec.id) + '">Edit Brief</button>',
        '<button type="button" class="cosmos-btn" data-adsflow-rec-style="' + esc(rec.id) + '">Change Style</button>',
        '<button type="button" class="cosmos-btn" data-adsflow-rec-mode="' + esc(rec.id) + '">Change Subject Mode</button>',
        '<button type="button" class="cosmos-btn" data-adsflow-rec-regen="' + esc(rec.id) + '">Regenerate AI Images</button>',
        '<button type="button" class="cosmos-btn" data-adsflow-rec-drive="' + esc(rec.id) + '">Organize in Drive</button>',
        '<button type="button" class="cosmos-btn" data-adsflow-rec-duplicate="' + esc(rec.id) + '">Duplicate</button>',
        '<button type="button" class="cosmos-btn cosmos-craft-danger" data-adsflow-rec-archive="' + esc(rec.id) + '">Archive</button>',
      ]);
    }).catch(function (err) { toast(describeError(err)); });
  }

  function loadRecModalRefresh(recId) {
    var modal = $("cosmos-craft-modal");
    if (modal && !modal.classList.contains("hidden") && S.currentDetailRec && S.currentDetailRec.id === recId) {
      openRecModal(recId);
    }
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

  function openStyleChangeModal(recId) {
    var options = S.styles;
    var body = ['<p class="cosmos-craft-note">Pick a different Ads Style for this recommendation. The new style is frozen with its version; the old snapshot stays in history.</p>'];
    if (!options.length) body.push('<p class="cosmos-craft-note">No styles loaded yet — close this, wait a moment (styles load with the block), then retry.</p>');
    else body.push('<select id="cosmos-craft-recstyle-select" class="cosmos-craft-input">' +
      options.map(function (style) {
        return '<option value="' + esc(style.id) + '">' + esc(style.name) + " — " + esc((style.subject_modes || []).join("/")) + "</option>";
      }).join("") + "</select>");
    openModal("Change Ads Style", body, function () {
      var select = $("cosmos-craft-recstyle-select");
      if (!select || !select.value) { throw new Error("Style list is still loading — try again in a moment."); }
      return api("/recommendations/" + recId + "/style", { method: "POST", body: { style_id: select.value } })
        .then(function () { toast("Style changed."); loadRecs(); loadRecModalRefresh(recId); });
    });
  }

  function openModeChangeModal(recId) {
    api("/characters").then(function (data) {
      var characters = data.characters || [];
      var options = characters.map(function (character) {
        return '<option value="' + esc(character.id) + '">' + esc(character.name) +
          (character.id === S.defaultCharacterId ? " (default)" : "") + "</option>";
      }).join("");
      openModal("Change Subject Mode", [
        '<label class="cosmos-craft-label">Subject mode<select id="cosmos-craft-recmode-select" class="cosmos-craft-input">' +
        '<option value="faceless">Faceless</option><option value="character">Character Sheet</option></select></label>',
        '<label class="cosmos-craft-label">Character (Character Sheet mode)<select id="cosmos-craft-recmode-character" class="cosmos-craft-input">' +
        (options || '<option value="">No characters saved — add one in Characters</option>') + "</select></label>",
        '<p class="cosmos-craft-note">Character mode without any saved character is rejected — nothing silently falls back.</p>',
      ], function () {
        var mode = ($("cosmos-craft-recmode-select") || {}).value || "faceless";
        var characterId = ($("cosmos-craft-recmode-character") || {}).value || "";
        return api("/recommendations/" + recId + "/subject-mode", {
          method: "POST",
          body: { mode: mode, character_id: mode === "character" ? characterId : null },
        }).then(function () {
          toast("Subject mode updated."); loadRecs(); loadRecModalRefresh(recId);
        });
      });
    }).catch(function (err) { toast(describeError(err)); });
  }

  // ------------------------------------------------------------------
  // Production handoff (explicit only)
  // ------------------------------------------------------------------
  function openProductionReview(recId) {
    closeModal();
    api("/recommendations/" + recId + "/production").then(function (payload) {
      var review = payload.review_context || {};
      var character = review.character || {};
      var aspect = (payload.settings && payload.settings.aspect_ratio) || "9:16";
      var platforms = (payload.settings && payload.settings.target_platforms) || [];
      openModal("Production review — confirm before GENESIS starts", [
        '<p class="cosmos-craft-note">Review the production configuration. Video generation begins ONLY after you confirm. Craft never reaches this point on its own.</p>',
        '<label class="cosmos-craft-label">Title<input id="cosmos-craft-prod-title" class="cosmos-craft-input" value="' + esc(payload.title || "") + '"></label>',
        '<label class="cosmos-craft-label">Creative direction<textarea id="cosmos-craft-prod-direction" class="cosmos-craft-input" rows="4">' + esc(payload.creative_direction || "") + "</textarea></label>",
        '<div class="cosmos-craft-detailgrid">',
        "<div><label class='cosmos-craft-label'>Aspect ratio<select id='cosmos-craft-prod-aspect' class='cosmos-craft-input'>" +
        ASPECTS.map(function (ratio) {
          return '<option value="' + ratio + '"' + (ratio === aspect ? " selected" : "") + ">" + ratio + "</option>";
        }).join("") + "</select></label>" +
        "<p class='cosmos-craft-detailmeta'><strong>Subject Mode:</strong> " + esc(review.subject_mode || "faceless") +
        (review.subject_mode === "character" ? " — " + esc(character.character_name || "") : "") + "</p>" +
        "<p class='cosmos-craft-detailmeta'><strong>Scenes:</strong> " + ((payload.scenes || []).length) +
        " · <strong>Crafted refs:</strong> " + ((review.crafted_media_ids || []).length) +
        " · <strong>Originals:</strong> " + ((review.original_media_ids || []).length) + "</p></div>",
        "<div><label class='cosmos-craft-label'>Target platforms<div class='cosmos-craft-platforms'>" +
        PLATFORMS.map(function (platform) {
          var checked = platforms.indexOf(platform) !== -1 ? " checked" : "";
          return '<label class="cosmos-craft-check"><input type="checkbox" value="' + platform + '"' + checked + "> " + platform + "</label>";
        }).join("") + "</div></label></div>",
        "</div>",
      ], function () {
        var checked = Array.prototype.slice.call(
          document.querySelectorAll("#cosmos-craft-modal .cosmos-craft-check input:checked"));
        return api("/recommendations/" + recId + "/production", {
          method: "POST",
          body: {
            confirmed: true,
            overrides: {
              title: ($("cosmos-craft-prod-title") || {}).value || "",
              creative_direction: ($("cosmos-craft-prod-direction") || {}).value || "",
              settings: {
                aspect_ratio: ($("cosmos-craft-prod-aspect") || {}).value || aspect,
                target_platforms: checked.map(function (box) { return box.value; }),
              },
            },
          },
        }).then(function (result) {
          toast("GENESIS production started: " + (result.project && result.project.id || "project created"));
          loadRecs();
        }).catch(function (err) {
          if (err.code === "duplicate_project") {
            throw new Error("This recommendation already has an active GENESIS project.");
          }
          throw err;
        });
      }, "Confirm & Start Production");
    }).catch(function (err) { toast(describeError(err)); });
  }

  // ------------------------------------------------------------------
  // Ads Styles / Characters / Storage (modal-managed)
  // ------------------------------------------------------------------
  function loadStyles() {
    var query = [];
    if (S.styleCategory) query.push("category=" + encodeURIComponent(S.styleCategory));
    if (S.styleMode) query.push("subject_mode=" + encodeURIComponent(S.styleMode));
    return api("/styles" + (query.length ? "?" + query.join("&") : "")).then(function (data) {
      S.styles = data.styles || [];
      S.defaultStyleId = data.default_style_id || "";
      var host = $("cosmos-craft-styles");
      if (host) renderStylesInto(host);
    }).catch(function (err) { toast("Could not load styles: " + describeError(err)); });
  }

  function renderStylesInto(host) {
    if (!host) return;
    if (!S.styles.length) {
      host.innerHTML = '<p class="cosmos-craft-hint">No styles match.</p>';
      icons();
      return;
    }
    host.innerHTML = S.styles.map(function (style) {
      var modes = (style.subject_modes || []).map(function (mode) {
        return '<span class="cosmos-pill cosmos-pill-muted">' + (mode === "character" ? "Character" : "Faceless") + "</span>";
      }).join("");
      var isDefault = style.id === S.defaultStyleId;
      var toggleLabel = style.enabled === false ? "Enable" : "Disable";
      return '<div class="cosmos-craft-card cosmos-craft-stylecard">' +
        '<div class="cosmos-craft-cardname">' + esc(style.name) +
        (isDefault ? ' <span class="cosmos-pill cosmos-pill-ok">Default</span>' : "") +
        (style.enabled === false ? ' <span class="cosmos-pill cosmos-pill-muted">Disabled</span>' : "") + "</div>" +
        '<p class="cosmos-craft-summary">' + esc(style.summary || "") + "</p>" +
        '<div class="cosmos-craft-recmeta"><span>v' + esc(style.version || 1) + "</span>" +
        "<span>" + esc(style.duration_hint || "") + "</span><span>" + esc(style.aspect_ratio || "") + "</span>" + modes + "</div>" +
        '<div class="cosmos-craft-cardactions">' +
        '<button type="button" class="cosmos-btn" data-adsflow-style-default="' + esc(style.id) + '">Set default</button>' +
        '<button type="button" class="cosmos-btn" data-adsflow-style-edit="' + esc(style.id) + '">Edit</button>' +
        '<button type="button" class="cosmos-btn" data-adsflow-style-duplicate="' + esc(style.id) + '">Duplicate</button>' +
        '<button type="button" class="cosmos-btn" data-adsflow-style-toggle="' + esc(style.id) + '" data-enabled="' + (style.enabled === false ? "1" : "0") + '">' + toggleLabel + "</button>" +
        (style.source === "custom" ? '<button type="button" class="cosmos-btn cosmos-craft-danger" data-adsflow-style-delete="' + esc(style.id) + '">Delete</button>' : "") +
        "</div></div>";
    }).join("");
    icons();
  }

  function openStylesModal() {
    openModal("Ads Styles — complete creative presets", [
      '<div id="cosmos-craft-styles" class="cosmos-craft-grid cosmos-craft-modalgrid"><p class="cosmos-craft-hint">Loading…</p></div>',
    ], null, [
      '<button type="button" class="cosmos-btn is-primary" id="cosmos-craft-style-add">New Style</button>',
    ]);
    loadStyles();
    var add = $("cosmos-craft-style-add");
    if (add) add.addEventListener("click", openStyleAddModal);
  }

  function recommendForProduct() {
    var title = window.prompt("Product title (and optional description) for the Ads Style recommendation:");
    if (!title) return;
    toast("Recommending…");
    api("/styles/recommend", { method: "POST", body: { product: { title: title }, subject_mode: S.subjectMode } })
      .then(function (selection) {
        toast("Recommended: " + selection.style_name + " — " + selection.reason);
      }).catch(function (err) { toast(describeError(err)); });
  }

  function openStyleEditModal(styleId) {
    var style = S.styles.filter(function (s) { return s.id === styleId; })[0];
    if (!style) return;
    openModal("Edit Ads Style — " + style.name, [
      '<p class="cosmos-craft-note">Editing bumps the style version. Existing recommendations keep their frozen snapshot until you change them explicitly.</p>',
      '<label class="cosmos-craft-label">Summary<input id="cosmos-craft-style-summary" class="cosmos-craft-input" value="' + esc(style.summary || "") + '"></label>',
      '<label class="cosmos-craft-label">Hook<input id="cosmos-craft-style-hook" class="cosmos-craft-input" value="' + esc(style.hook || "") + '"></label>',
      '<label class="cosmos-craft-label">Image instructions<textarea id="cosmos-craft-style-image" class="cosmos-craft-input" rows="3">' + esc(style.image_instructions || "") + "</textarea></label>",
      '<label class="cosmos-craft-label">Video instructions<textarea id="cosmos-craft-style-video" class="cosmos-craft-input" rows="4">' + esc(style.video_instructions || style.prompt || "") + "</textarea></label>",
      '<label class="cosmos-craft-label">CTA<input id="cosmos-craft-style-cta" class="cosmos-craft-input" value="' + esc(style.cta || "") + '"></label>',
      '<label class="cosmos-craft-label">Duration hint<input id="cosmos-craft-style-duration" class="cosmos-craft-input" value="' + esc(style.duration_hint || "") + '"></label>',
    ], function () {
      return api("/styles/" + styleId, {
        method: "PATCH",
        body: {
          summary: ($("cosmos-craft-style-summary") || {}).value || "",
          hook: ($("cosmos-craft-style-hook") || {}).value || "",
          image_instructions: ($("cosmos-craft-style-image") || {}).value || "",
          video_instructions: ($("cosmos-craft-style-video") || {}).value || "",
          cta: ($("cosmos-craft-style-cta") || {}).value || "",
          duration_hint: ($("cosmos-craft-style-duration") || {}).value || "",
        },
      }).then(function () { toast("Style saved (version bumped)."); loadStyles(); });
    });
  }

  function openStyleAddModal() {
    openModal("New Ads Style", [
      '<label class="cosmos-craft-label">Name<input id="cosmos-craft-newstyle-name" class="cosmos-craft-input"></label>',
      '<label class="cosmos-craft-label">Summary<input id="cosmos-craft-newstyle-summary" class="cosmos-craft-input"></label>',
      '<label class="cosmos-craft-label">Video instructions (required)<textarea id="cosmos-craft-newstyle-video" class="cosmos-craft-input" rows="4"></textarea></label>',
      '<label class="cosmos-craft-label">Image instructions<textarea id="cosmos-craft-newstyle-image" class="cosmos-craft-input" rows="3"></textarea></label>',
      '<label class="cosmos-craft-label">Subject modes<div class="cosmos-craft-platforms">' +
      '<label class="cosmos-craft-check"><input type="checkbox" value="faceless" checked> Faceless</label>' +
      '<label class="cosmos-craft-check"><input type="checkbox" value="character" checked> Character Sheet</label></div></label>',
    ], function () {
      var name = ($("cosmos-craft-newstyle-name") || {}).value || "";
      var video = ($("cosmos-craft-newstyle-video") || {}).value || "";
      if (!name.trim() || !video.trim()) throw new Error("Name and video instructions are required.");
      var modes = Array.prototype.slice.call(
        document.querySelectorAll("#cosmos-craft-modal .cosmos-craft-check input:checked"))
        .map(function (box) { return box.value; })
        .filter(function (value) { return value === "faceless" || value === "character"; });
      return api("/styles", {
        method: "POST",
        body: {
          name: name,
          summary: ($("cosmos-craft-newstyle-summary") || {}).value || "",
          video_instructions: video,
          image_instructions: ($("cosmos-craft-newstyle-image") || {}).value || "",
          subject_modes: modes.length ? modes : ["faceless"],
        },
      }).then(function () { toast("Custom style created."); loadStyles(); });
    });
  }

  // -- characters ---------------------------------------------------------
  function loadCharacters() {
    return api("/characters").then(function (data) {
      S.characters = data.characters || [];
      S.subjectMode = data.subject_mode || "faceless";
      S.defaultCharacterId = data.default_character_id || "";
      var host = $("cosmos-craft-characters");
      if (host) renderCharactersInto(host);
      var note = $("cosmos-craft-char-mode-note");
      if (note) {
        note.textContent = "Global Subject Mode: " + (S.subjectMode === "character"
          ? "Character Sheet — crafted images and GENESIS production use the selected character."
          : "Faceless — no persistent human character; product-only, hands, POV or silhouette.");
      }
    }).catch(function (err) { toast("Could not load characters: " + describeError(err)); });
  }

  function renderCharactersInto(host) {
    if (!host) return;
    if (!S.characters.length) {
      host.innerHTML = '<p class="cosmos-craft-hint">No characters yet — create one with an uploaded character sheet to use Character Sheet mode.</p>';
      icons();
      return;
    }
    host.innerHTML = S.characters.map(function (character) {
      var reference = (character.references || [])[0];
      var thumb = reference && reference.url
        ? '<img class="cosmos-craft-cardimg" src="' + esc(mediaSrc(reference.url)) + '" alt="">'
        : '<div class="cosmos-craft-cardimg cosmos-craft-thumb-empty"><i data-lucide="user"></i></div>';
      var isDefault = character.id === S.defaultCharacterId;
      return '<div class="cosmos-craft-card cosmos-craft-charcard">' +
        '<div class="cosmos-craft-cardmedia">' + thumb +
        (isDefault ? '<div class="cosmos-craft-badges"><span class="cosmos-pill cosmos-pill-ok">Default</span></div>' : "") +
        (character.archived ? '<div class="cosmos-craft-badges"><span class="cosmos-pill cosmos-pill-muted">Archived</span></div>' : "") +
        "</div>" +
        '<div class="cosmos-craft-cardname">' + esc(character.name) + "</div>" +
        '<p class="cosmos-craft-summary">' + esc((character.profile || {}).description || (character.references || []).length + " reference(s)") + "</p>" +
        '<div class="cosmos-craft-cardactions">' +
        (isDefault ? "" : '<button type="button" class="cosmos-btn" data-adsflow-char-default="' + esc(character.id) + '">Set default</button>') +
        '<button type="button" class="cosmos-btn" data-adsflow-char-edit="' + esc(character.id) + '">Edit</button>' +
        '<button type="button" class="cosmos-btn" data-adsflow-char-duplicate="' + esc(character.id) + '">Duplicate</button>' +
        (character.archived
          ? '<button type="button" class="cosmos-btn" data-adsflow-char-archive="' + esc(character.id) + '" data-archived="0">Restore</button>'
          : '<button type="button" class="cosmos-btn" data-adsflow-char-archive="' + esc(character.id) + '" data-archived="1">Archive</button>') +
        '<button type="button" class="cosmos-btn cosmos-craft-danger" data-adsflow-char-delete="' + esc(character.id) + '">Delete</button>' +
        "</div></div>";
    }).join("");
    icons();
  }

  function openCharactersModal() {
    openModal("Characters & Subject Mode", [
      '<p class="cosmos-craft-note" id="cosmos-craft-char-mode-note"></p>',
      '<div class="cosmos-craft-actions">' +
      '<button type="button" class="cosmos-btn" data-adsflow-mode="faceless">Use Faceless</button>' +
      '<button type="button" class="cosmos-btn is-primary" data-adsflow-mode="character">Use Character Sheet</button>' +
      '<button type="button" class="cosmos-btn is-primary" id="cosmos-craft-character-add">New Character</button></div>',
      '<div id="cosmos-craft-characters" class="cosmos-craft-grid cosmos-craft-modalgrid"><p class="cosmos-craft-hint">Loading…</p></div>',
    ]);
    loadCharacters();
    var add = $("cosmos-craft-character-add");
    if (add) add.addEventListener("click", function () { openCharacterModal(null); });
  }

  function setSubjectMode(mode) {
    api("/subject-mode", { method: "POST", body: { mode: mode } }).then(function () {
      S.subjectMode = mode;
      toast(mode === "character" ? "Character Sheet mode active." : "Faceless mode active.");
      loadCharacters();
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
          body: JSON.stringify({ filename: file.name || "character-sheet.png", data_base64: btoa(binary) }),
        }).then(function (response) { return response.json(); }).then(function (data) {
          if (data && data.id) resolve(data);
          else reject(new Error((data && data.error) || "Upload failed."));
        }).catch(reject);
      };
      reader.onerror = function () { reject(new Error("Could not read the file.")); };
      reader.readAsArrayBuffer(file);
    });
  }

  function openCharacterModal(character) {
    var profile = (character && character.profile) || {};
    var field = function (id, label, value) {
      return '<label class="cosmos-craft-label">' + label + '<input id="' + id + '" class="cosmos-craft-input" value="' + esc(value || "") + '"></label>';
    };
    openModal(character ? "Edit character — " + character.name : "New character", [
      '<label class="cosmos-craft-label">Name<input id="cosmos-craft-char-name" class="cosmos-craft-input" value="' + esc(character && character.name || "") + '"></label>',
      '<label class="cosmos-craft-label">Description<textarea id="cosmos-craft-char-description" class="cosmos-craft-input" rows="2">' + esc(profile.description || "") + "</textarea></label>",
      '<div class="cosmos-craft-detailgrid"><div>' +
      field("cosmos-craft-char-face", "Face", profile.face) +
      field("cosmos-craft-char-hairstyle", "Hairstyle", profile.hairstyle) +
      field("cosmos-craft-char-haircolor", "Hair color", profile.hair_color) +
      field("cosmos-craft-char-body", "Body type", profile.body_type) +
      "</div><div>" +
      field("cosmos-craft-char-skin", "Skin appearance", profile.skin) +
      field("cosmos-craft-char-outfit", "Outfit / wardrobe", profile.outfit) +
      field("cosmos-craft-char-accessories", "Accessories", profile.accessories) +
      field("cosmos-craft-char-restrictions", "Consistency restrictions", profile.restrictions) +
      "</div></div>",
      '<label class="cosmos-craft-label">Reference image (character sheet)<input id="cosmos-craft-char-file" type="file" accept="image/*"></label>',
      '<p class="cosmos-craft-note">' + (character
        ? "Adding a new reference keeps the original sheet untouched."
        : "Upload the character sheet — it is preserved as-is in the media library.") + "</p>",
    ], function () {
      var name = ($("cosmos-craft-char-name") || {}).value || "";
      if (!name.trim()) return Promise.reject(new Error("A character name is required."));
      var payload = {
        name: name,
        profile: {
          description: ($("cosmos-craft-char-description") || {}).value || "",
          face: ($("cosmos-craft-char-face") || {}).value || "",
          hairstyle: ($("cosmos-craft-char-hairstyle") || {}).value || "",
          hair_color: ($("cosmos-craft-char-haircolor") || {}).value || "",
          body_type: ($("cosmos-craft-char-body") || {}).value || "",
          skin: ($("cosmos-craft-char-skin") || {}).value || "",
          outfit: ($("cosmos-craft-char-outfit") || {}).value || "",
          accessories: ($("cosmos-craft-char-accessories") || {}).value || "",
          restrictions: ($("cosmos-craft-char-restrictions") || {}).value || "",
        },
      };
      var finish = function (mediaId) {
        var call = character
          ? api("/characters/" + character.id, { method: "PATCH", body: payload })
          : api("/characters", { method: "POST", body: payload });
        return call.then(function (saved) {
          var targetId = (saved && saved.id) || character.id;
          if (!mediaId) { toast("Character saved."); return loadCharacters(); }
          return api("/characters/" + targetId + "/references", {
            method: "POST",
            body: { media_id: mediaId, view: "sheet", label: "Character sheet" },
          }).then(function () {
            if (!character && !S.defaultCharacterId) {
              return api("/characters/" + targetId + "/default", { method: "POST", body: {} }).then(function () {
                toast("Character saved and set as default.");
              });
            }
            toast("Character saved.");
            return null;
          }).then(function () { loadCharacters(); });
        });
      };
      var fileInput = $("cosmos-craft-char-file");
      var file = fileInput && fileInput.files && fileInput.files[0];
      if (file) {
        return uploadFileToMedia(file).then(function (uploaded) { return finish(uploaded.id); });
      }
      return finish(null);
    });
  }

  // -- storage ---------------------------------------------------------
  function loadDrive() {
    return api("/drive").then(function (data) {
      S.drive = data;
      var host = $("cosmos-craft-drive");
      if (host) renderDriveInto(host);
    }).catch(function (err) { toast("Could not load Drive status: " + describeError(err)); });
  }

  function renderDriveInto(host) {
    if (!host || !S.drive) return;
    var tone = S.drive.available ? "ok" : (S.drive.connected ? "warn" : "muted");
    host.innerHTML = '<div class="cosmos-craft-row"><div class="cosmos-craft-rowbody">' +
      '<div class="cosmos-craft-rowtitle">Google Drive organization</div>' +
      '<div class="cosmos-craft-rowmeta"><span class="cosmos-pill cosmos-pill-' + tone + '">' +
      (S.drive.available ? "Connected — server uploads active" : (S.drive.connected ? "Connected — server uploads unavailable" : "Not connected")) +
      "</span></div>" +
      '<p class="cosmos-craft-detailmeta">' + esc(S.drive.reason || "Every product is also mirrored locally under " + esc(S.drive.mirror_root || "data/studio/drive") + " with the same folder tree — nothing is lost while Drive is unavailable.") + "</p>" +
      "</div><div class=\"cosmos-craft-rowactions\">" +
      '<button type="button" class="cosmos-btn" id="cosmos-craft-drive-sync">Sync pending</button>' +
      "</div></div>";
    icons();
    var sync = $("cosmos-craft-drive-sync");
    if (sync) sync.addEventListener("click", function () {
      sync.disabled = true;
      api("/drive/sync", { method: "POST", body: {} }).then(function (result) {
        toast(result.available ? ("Synced " + result.synced + " product(s).") : "Drive is still unavailable — local mirror retained.");
      }).catch(function (err) { toast(describeError(err)); }).then(function () { sync.disabled = false; loadDrive(); });
    });
  }

  function openStorageModal() {
    openModal("Asset Storage — Google Drive + local mirror", [
      '<div id="cosmos-craft-drive" class="cosmos-craft-queue"><p class="cosmos-craft-hint">Loading…</p></div>',
    ]);
    loadDrive();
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
      var target = event.target.closest("[data-adsflow-craft],[data-adsflow-manual]," +
        "[data-adsflow-remove],[data-adsflow-open-rec],[data-adsflow-rec-details],[data-adsflow-rec-produce]," +
        "[data-adsflow-rec-brief],[data-adsflow-rec-style],[data-adsflow-rec-mode],[data-adsflow-rec-regen]," +
        "[data-adsflow-rec-drive],[data-adsflow-rec-duplicate],[data-adsflow-rec-archive],[data-adsflow-pick]," +
        "[data-adsflow-style-default],[data-adsflow-style-edit],[data-adsflow-style-duplicate]," +
        "[data-adsflow-style-toggle],[data-adsflow-style-delete],[data-adsflow-mode]," +
        "[data-adsflow-char-default],[data-adsflow-char-edit],[data-adsflow-char-duplicate]," +
        "[data-adsflow-char-archive],[data-adsflow-char-delete],[data-adsflow-open]");
      if (!target) return;
      var attribute;
      if ((attribute = target.getAttribute("data-adsflow-open"))) {
        if (attribute === "styles") openStylesModal();
        else if (attribute === "characters") openCharactersModal();
        else if (attribute === "storage") openStorageModal();
      } else if ((attribute = target.getAttribute("data-adsflow-craft"))) craftOne(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-manual"))) openManualModal(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-remove"))) removeProduct(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-open-rec"))) openRecModal(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-rec-details"))) openRecModal(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-rec-produce"))) openProductionReview(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-rec-brief"))) openBriefModal(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-rec-style"))) openStyleChangeModal(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-rec-mode"))) openModeChangeModal(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-rec-regen"))) {
        if (window.confirm("Regenerate AI-crafted images from the original references? Originals are never touched.")) {
          api("/recommendations/" + attribute + "/regenerate-images", { method: "POST", body: {} })
            .then(function () { toast("Regeneration started."); loadRecs(); })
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
      } else if ((attribute = target.getAttribute("data-adsflow-rec-archive"))) {
        if (window.confirm("Archive this recommendation?")) {
          api("/recommendations/" + attribute + "/archive", { method: "POST", body: { archived: true } })
            .then(function () { toast("Archived."); loadRecs(); closeModal(); })
            .catch(function (err) { toast(describeError(err)); });
        }
      } else if ((attribute = target.getAttribute("data-adsflow-pick"))) {
        var recId = (S.currentDetailRec && S.currentDetailRec.id) || null;
        if (recId) {
          api("/recommendations/" + recId + "/preferred-image", { method: "POST", body: { media_id: attribute } })
            .then(function () { toast("Preferred image selected."); openRecModal(recId); loadRecs(); })
            .catch(function (err) { toast(describeError(err)); });
        }
      } else if ((attribute = target.getAttribute("data-adsflow-style-default"))) {
        api("/styles/default", { method: "POST", body: { style_id: attribute } })
          .then(function () { toast("Default Ads Style set."); loadStyles(); })
          .catch(function (err) { toast(describeError(err)); });
      } else if ((attribute = target.getAttribute("data-adsflow-style-edit"))) {
        openStyleEditModal(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-style-duplicate"))) {
        api("/styles", { method: "POST", body: { duplicate_of: attribute } })
          .then(function () { toast("Style duplicated."); loadStyles(); })
          .catch(function (err) { toast(describeError(err)); });
      } else if ((attribute = target.getAttribute("data-adsflow-style-toggle"))) {
        var enable = target.getAttribute("data-enabled") === "0";
        api("/styles/" + attribute + "/enabled", { method: "POST", body: { enabled: enable } })
          .then(function () { loadStyles(); })
          .catch(function (err) { toast(describeError(err)); });
      } else if ((attribute = target.getAttribute("data-adsflow-style-delete"))) {
        if (window.confirm("Delete this custom style?")) {
          api("/styles/" + attribute, { method: "DELETE" })
            .then(function () { toast("Style deleted."); loadStyles(); })
            .catch(function (err) { toast(describeError(err)); });
        }
      } else if ((attribute = target.getAttribute("data-adsflow-mode"))) {
        setSubjectMode(attribute);
      } else if ((attribute = target.getAttribute("data-adsflow-char-default"))) {
        api("/characters/" + attribute + "/default", { method: "POST", body: {} })
          .then(function () { toast("Default character set. Existing recommendations keep their frozen character."); loadCharacters(); })
          .catch(function (err) { toast(describeError(err)); });
      } else if ((attribute = target.getAttribute("data-adsflow-char-edit"))) {
        var character = S.characters.filter(function (c) { return c.id === attribute; })[0];
        openCharacterModal(character);
      } else if ((attribute = target.getAttribute("data-adsflow-char-duplicate"))) {
        api("/characters/" + attribute + "/duplicate", { method: "POST", body: {} })
          .then(function () { toast("Character duplicated."); loadCharacters(); })
          .catch(function (err) { toast(describeError(err)); });
      } else if ((attribute = target.getAttribute("data-adsflow-char-archive"))) {
        var archived = target.getAttribute("data-archived") === "1";
        api("/characters/" + attribute + "/archive", { method: "POST", body: { archived: archived } })
          .then(function () { toast(archived ? "Character archived." : "Character restored."); loadCharacters(); })
          .catch(function (err) { toast(describeError(err)); });
      } else if ((attribute = target.getAttribute("data-adsflow-char-delete"))) {
        if (window.confirm("Delete this character? References stay in the media library.")) {
          api("/characters/" + attribute, { method: "DELETE" })
            .then(function () { toast("Character deleted."); loadCharacters(); })
            .catch(function (err) { toast(describeError(err)); });
        }
      }
    });

    // Static controls inside the division block (rebound per render via ids).
    document.addEventListener("click", function (event) {
      if (event.target.closest("#cosmos-craft-add-links")) addLinks();
      else if (event.target.closest("#cosmos-craft-craft-all")) craftAll();
      else if (event.target.closest("#cosmos-craft-refresh-recs")) loadRecs();
    });
  }

  // ------------------------------------------------------------------
  // polling (only while craft is active)
  // ------------------------------------------------------------------
  function hasActiveWork() {
    return S.products.some(function (product) {
      return RUNNING_STATES.indexOf(product.status) !== -1 || product.status === "pending";
    });
  }

  function activeCount() {
    var total = 0;
    Object.keys(S.queue.counts || {}).forEach(function (key) {
      if (RUNNING_STATES.indexOf(key) !== -1 || key === "pending") total += S.queue.counts[key];
    });
    return total;
  }

  function pollTick() {
    var before = activeCount();
    loadQueue();
    if (hasActiveWork() && before === 0) loadRecs(); // a product just finished
    if (!hasActiveWork()) stopPolling();
  }

  function startPolling() {
    if (S.pollTimer) return;
    S.pollTimer = setInterval(pollTick, 2500);
  }

  function stopPolling() {
    if (S.pollTimer) { clearInterval(S.pollTimer); S.pollTimer = null; }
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
  };
});
