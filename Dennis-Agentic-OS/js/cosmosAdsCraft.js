/* =====================================================================
   COSMOS · Ads division — Product Craft workspace

   The product-to-creative workflow of the Ads division, rendered inside
   the COSMOS dashboard (its own rail destination, like GENESIS):

     * Products        — affiliate link input + craft controls + queue
     * Recommendations — crafted creative packages + production handoff
     * Ads Styles      — style library, AI recommendation, custom styles
     * Characters      — Subject Mode (faceless/character) + Character Library
     * Storage         — Drive organization status + local mirror

   The central workflow rule lives in the backend and is mirrored here:
     Craft  = product intelligence + original assets + crafted images + a
              Recommendation. It NEVER starts video generation.
     Start Video Production = explicit review modal + confirmed POST.
   ===================================================================== */
(function (root, factory) {
  var api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.CosmosAdsCraft = api;
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  var S = {
    initialized: false,
    host: null,
    tab: "products",
    queue: { counts: {}, active: [], total: 0 },
    products: [],
    recs: [],
    recsQuery: "",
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
  function refreshChrome() {
    // Keep the rail badge in sync while work runs.
    if (typeof window === "undefined") return;
    try { if (window.Cosmos && window.Cosmos.render) window.Cosmos.render(); } catch (err) { /* cosmetic */ }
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
  // skeleton (built once per host; data renders into inner containers)
  // ------------------------------------------------------------------
  function ensureDom(host) {
    if (!host) return;
    S.host = host;
    if (host.querySelector("#cosmos-craft-root")) return;
    host.innerHTML =
      '<div id="cosmos-craft-root" class="cosmos-craft">' +
      '<div class="cosmos-craft-banner"><i data-lucide="shopping-bag"></i><div>' +
      "<b>Ads division — Product Craft.</b> Paste Shopee Affiliate links; the pipeline analyzes the product, " +
      "preserves the original images, crafts advertising images against an explained Ads Style and publishes a " +
      "Recommendation. <b>Craft never starts video generation</b> — production begins only when you open a " +
      "Recommendation and confirm Start Video Production (hands off to GENESIS)." +
      "</div></div>" +
      '<div class="cosmos-craft-subtabs" role="tablist">' +
      '<button type="button" class="cosmos-craft-subtab is-active" data-adsflow-tab="products">Products</button>' +
      '<button type="button" class="cosmos-craft-subtab" data-adsflow-tab="recommendations">Recommendations</button>' +
      '<button type="button" class="cosmos-craft-subtab" data-adsflow-tab="styles">Ads Styles</button>' +
      '<button type="button" class="cosmos-craft-subtab" data-adsflow-tab="characters">Characters</button>' +
      '<button type="button" class="cosmos-craft-subtab" data-adsflow-tab="storage">Storage</button>' +
      "</div>" +
      '<section id="cosmos-craft-panel-products" class="cosmos-craft-section">' +
      '<div class="cosmos-craft-card">' +
      '<div class="cosmos-craft-cardhead"><h3>Product Links</h3>' +
      '<span class="cosmos-craft-hint">One or many — one per line. Shopee, Lazada and TikTok Shop links are supported. Your affiliate tracking is preserved.</span></div>' +
      '<textarea id="cosmos-craft-links" class="cosmos-craft-input" rows="3" placeholder="https://shopee.ph/product/123&#10;https://s.shopee.ph/XXXXXX"></textarea>' +
      '<div class="cosmos-craft-actions"><button type="button" class="cosmos-btn is-primary" id="cosmos-craft-add-links">Add Links</button>' +
      '<span id="cosmos-craft-links-feedback" class="cosmos-craft-feedback"></span></div>' +
      "</div>" +
      '<div class="cosmos-craft-queuehead"><h3>Processing Queue</h3><div class="cosmos-craft-queuemeta">' +
      '<span id="cosmos-craft-queue-counts" class="cosmos-craft-counts"></span>' +
      '<button type="button" class="cosmos-btn" id="cosmos-craft-craft-all">Craft All</button>' +
      '<button type="button" class="cosmos-btn" id="cosmos-craft-refresh-queue" title="Refresh"><i data-lucide="refresh-cw" class="w-3.5 h-3.5"></i></button>' +
      "</div></div>" +
      '<div id="cosmos-craft-queue" class="cosmos-craft-queue"></div>' +
      "</section>" +
      '<section id="cosmos-craft-panel-recommendations" class="cosmos-craft-section hidden">' +
      '<div class="cosmos-craft-queuehead"><h3>Recommendations</h3><div class="cosmos-craft-queuemeta">' +
      '<input id="cosmos-craft-recs-search" class="cosmos-craft-input cosmos-craft-search" placeholder="Search recommendations…">' +
      '<button type="button" class="cosmos-btn" id="cosmos-craft-refresh-recs" title="Refresh"><i data-lucide="refresh-cw" class="w-3.5 h-3.5"></i></button>' +
      "</div></div>" +
      '<div id="cosmos-craft-recs" class="cosmos-craft-grid"></div>' +
      "</section>" +
      '<section id="cosmos-craft-panel-styles" class="cosmos-craft-section hidden">' +
      '<div class="cosmos-craft-queuehead"><h3>Ads Styles</h3><div class="cosmos-craft-queuemeta">' +
      '<select id="cosmos-craft-style-category" class="cosmos-craft-input cosmos-craft-select"><option value="">All categories</option></select>' +
      '<select id="cosmos-craft-style-mode" class="cosmos-craft-input cosmos-craft-select">' +
      '<option value="">Any subject mode</option><option value="faceless">Faceless</option><option value="character">Character Sheet</option></select>' +
      '<button type="button" class="cosmos-btn" id="cosmos-craft-style-recommend-btn">Recommend for product</button>' +
      '<button type="button" class="cosmos-btn is-primary" id="cosmos-craft-style-add">New Style</button>' +
      "</div></div>" +
      '<div id="cosmos-craft-style-recommend" class="cosmos-craft-recommendbox hidden"></div>' +
      '<div id="cosmos-craft-styles" class="cosmos-craft-grid"></div>' +
      "</section>" +
      '<section id="cosmos-craft-panel-characters" class="cosmos-craft-section hidden">' +
      '<div class="cosmos-craft-queuehead"><h3>Subject Mode &amp; Characters</h3><div class="cosmos-craft-queuemeta">' +
      '<button type="button" class="cosmos-btn" data-adsflow-mode="faceless" id="cosmos-craft-mode-faceless">Faceless</button>' +
      '<button type="button" class="cosmos-btn" data-adsflow-mode="character" id="cosmos-craft-mode-character">Character Sheet</button>' +
      '<button type="button" class="cosmos-btn is-primary" id="cosmos-craft-character-add">New Character</button>' +
      "</div></div>" +
      '<div id="cosmos-craft-mode-note" class="cosmos-craft-hint"></div>' +
      '<div id="cosmos-craft-characters" class="cosmos-craft-grid"></div>' +
      "</section>" +
      '<section id="cosmos-craft-panel-storage" class="cosmos-craft-section hidden">' +
      '<div class="cosmos-craft-queuehead"><h3>Asset Storage</h3></div>' +
      '<div id="cosmos-craft-drive" class="cosmos-craft-queue"></div>' +
      "</section>" +
      "</div>";
    bind();
    setTab(S.tab);
  }

  // ------------------------------------------------------------------
  // sub-tab routing
  // ------------------------------------------------------------------
  function setTab(tab) {
    if (["products", "recommendations", "styles", "characters", "storage"].indexOf(tab) === -1) tab = "products";
    S.tab = tab;
    var root = $("cosmos-craft-root");
    if (!root) return;
    Array.prototype.forEach.call(root.querySelectorAll("[data-adsflow-tab]"), function (button) {
      button.classList.toggle("is-active", button.getAttribute("data-adsflow-tab") === tab);
    });
    show($("cosmos-craft-panel-products"), tab === "products");
    show($("cosmos-craft-panel-recommendations"), tab === "recommendations");
    show($("cosmos-craft-panel-styles"), tab === "styles");
    show($("cosmos-craft-panel-characters"), tab === "characters");
    show($("cosmos-craft-panel-storage"), tab === "storage");
    if (tab === "recommendations") loadRecs();
    if (tab === "styles") { loadStyles(); loadFormats(); }
    if (tab === "characters") loadCharacters();
    if (tab === "storage") loadDrive();
  }

  // ------------------------------------------------------------------
  // Products + queue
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
    var counts = $("cosmos-craft-queue-counts");
    if (!host) return;
    if (counts) {
      var parts = [];
      Object.keys(S.queue.counts || {}).forEach(function (key) {
        parts.push((STATE_LABELS[key] || key) + ": " + S.queue.counts[key]);
      });
      counts.textContent = parts.join(" · ") || "No products yet";
    }
    if (!S.products.length) {
      host.innerHTML = '<div class="cosmos-craft-empty"><b>No products yet</b><p>Paste Shopee Affiliate links above, then craft them.</p></div>';
      icons();
      return;
    }
    host.innerHTML = S.products.map(function (product) {
      var title = (product.product && product.product.title) || product.raw_url || "Product";
      var note = "";
      (product.progress || []).slice(-1).forEach(function (entry) { note = entry.note || entry.state; });
      var image = (product.images || [])[0];
      var thumb = image && image.url
        ? '<img class="cosmos-craft-thumb" src="' + esc(image.url) + '" alt="">'
        : '<div class="cosmos-craft-thumb cosmos-craft-thumb-empty"><i data-lucide="image"></i></div>';
      var actions = [];
      if (product.status === "pending" || product.status === "failed" || product.status === "requires_attention") {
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
      return '<div class="cosmos-craft-row" data-adsflow-product="' + esc(product.id) + '">' +
        thumb +
        '<div class="cosmos-craft-rowbody">' +
        '<div class="cosmos-craft-rowtitle">' + esc(title) + "</div>" +
        '<div class="cosmos-craft-rowmeta">' + statePill(product.status) +
        ' <span class="cosmos-craft-note">' + esc(note) + "</span></div>" +
        '<div class="cosmos-craft-rowmeta"><span>' + esc(product.platform || "") + " · " + esc(timeAgo(product.updated_iso)) + "</span></div>" +
        "</div>" +
        '<div class="cosmos-craft-rowactions">' + actions.join("") + "</div>" +
        "</div>";
    }).join("");
    icons();
  }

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
      refreshChrome();
      loadQueue();
    }).catch(function (err) { toast(describeError(err)); })
      .then(function () { if (button) button.disabled = false; });
  }

  function craftOne(productId) {
    api("/products/" + productId + "/craft", { method: "POST", body: {} }).then(function () {
      toast("Crafting started.");
      startPolling();
      refreshChrome();
      loadQueue();
    }).catch(function (err) { toast(describeError(err)); });
  }

  function removeProduct(productId) {
    api("/products/" + productId, { method: "DELETE" }).then(function () {
      loadQueue();
      refreshChrome();
    }).catch(function (err) { toast(describeError(err)); });
  }

  function openManualModal(productId) {
    var product = S.products.filter(function (p) { return p.id === productId; })[0];
    if (!product) return;
    openModal("Add product details manually", [
      '<p class="cosmos-craft-note">Automated access failed for this link. Provide the essentials — the craft pipeline will continue with your data. Nothing is fabricated.</p>',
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
  // Recommendations
  // ------------------------------------------------------------------
  function loadRecs() {
    var query = S.recsQuery ? "?q=" + encodeURIComponent(S.recsQuery) : "";
    return api("/recommendations" + query).then(function (data) {
      S.recs = data.recommendations || [];
      renderRecs();
    }).catch(function (err) { toast("Could not load recommendations: " + describeError(err)); });
  }

  function renderRecs() {
    var host = $("cosmos-craft-recs");
    if (!host) return;
    if (!S.recs.length) {
      host.innerHTML = '<div class="cosmos-craft-empty"><b>No recommendations yet</b><p>Craft a product to receive its first Recommendation.</p></div>';
      icons();
      return;
    }
    host.innerHTML = S.recs.map(function (rec) {
      var product = rec.product || {};
      var style = rec.style || {};
      var image = null;
      (rec.crafted_images || []).forEach(function (img) { if (img.media_id === rec.preferred_image_id) image = img; });
      if (!image) image = (rec.crafted_images || [])[0] || (rec.original_images || [])[0];
      var thumb = image && image.url
        ? '<img class="cosmos-craft-cardimg" src="' + esc(image.url) + '" alt="">'
        : '<div class="cosmos-craft-cardimg cosmos-craft-thumb-empty"><i data-lucide="image"></i></div>';
      var price = product.price && (product.price.raw || product.price.min)
        ? esc(product.price.raw || product.price.min) : "";
      var badges = [];
      if (product.seller) badges.push('<span class="cosmos-pill cosmos-pill-muted">' + esc(product.seller) + "</span>");
      if (style.style_name) badges.push('<span class="cosmos-pill cosmos-pill-running">' + esc(style.style_name) + "</span>");
      badges.push('<span class="cosmos-pill cosmos-pill-' + (rec.subject_mode === "character" ? "ok" : "muted") + '">' +
        (rec.subject_mode === "character" ? "Character" : "Faceless") + "</span>");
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
    }).join("");
    icons();
  }

  function openRecModal(recId) {
    api("/recommendations/" + recId).then(function (rec) {
      S.currentDetailRec = rec;
      var product = rec.product || {};
      var brief = rec.creative_brief || {};
      var style = rec.style || {};
      var character = rec.character || {};
      var price = product.price && (product.price.raw || product.price.min) ? esc(product.price.raw || product.price.min) : "—";
      var originalImgs = (rec.original_images || []).map(function (img) {
        return img.url ? '<img class="cosmos-craft-shot" src="' + esc(img.url) + '" alt="original">' : "";
      }).join("");
      var craftedImgs = (rec.crafted_images || []).filter(function (img) { return img.status === "complete"; }).map(function (img) {
        var preferred = img.media_id === rec.preferred_image_id ? " is-preferred" : "";
        return '<div class="cosmos-craft-shotwrap' + preferred + '" data-adsflow-pick="' + esc(img.media_id) + '" title="Select as preferred">' +
          '<img class="cosmos-craft-shot" src="' + esc(img.url) + '" alt="crafted">' +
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
        "<h4>Original images</h4><div class='cosmos-craft-shots'>" + (originalImgs || "<span class='cosmos-craft-detailmeta'>None preserved.</span>") + "</div></div>",
        "<div><h4>Creative intelligence</h4>" +
        "<p class='cosmos-craft-detailmeta'><strong>Ads Style:</strong> " + esc(style.style_name) + " (v" + esc(style.style_version || 1) + ")</p>" +
        "<p class='cosmos-craft-detailmeta'><strong>Why:</strong> " + esc(style.reason || "—") + "</p>" +
        "<p class='cosmos-craft-detailmeta'><strong>Angle:</strong> " + esc(brief.angle || "—") + "</p>" +
        "<p class='cosmos-craft-detailmeta'><strong>Hook:</strong> " + esc(brief.hook || "—") + "</p>" +
        "<p class='cosmos-craft-detailmeta'><strong>Audience:</strong> " + esc(brief.target_audience || "—") + "</p>" +
        "<p class='cosmos-craft-detailmeta'><strong>Subject Mode:</strong> " +
        (rec.subject_mode === "character" ? "Character Sheet — " + esc(character.character_name || "") : "Faceless") + "</p>" +
        "<p class='cosmos-craft-detailmeta'><strong>Duration / ratio:</strong> " + esc(brief.duration_hint || "—") + " · " + esc(brief.aspect_ratio || "—") + "</p>" +
        "<h4>Crafted images <span class='cosmos-craft-hint'>(click to set preferred)</span></h4>" +
        "<div class='cosmos-craft-shots'>" + (craftedImgs || "<span class='cosmos-craft-detailmeta'>None — regenerate from the actions below.</span>") + "</div>" +
        "</div></div>",
      ], null, [
        '<button type="button" class="cosmos-btn is-primary" data-adsflow-rec-produce="' + esc(rec.id) + '">Start Video Production</button>',
        '<button type="button" class="cosmos-btn" data-adsflow-rec-brief="' + esc(rec.id) + '">Edit Brief</button>',
        '<button type="button" class="cosmos-btn" data-adsflow-rec-style="' + esc(rec.id) + '">Change Style</button>',
        '<button type="button" class="cosmos-btn" data-adsflow-rec-mode="' + esc(rec.id) + '">Change Subject Mode</button>',
        '<button type="button" class="cosmos-btn" data-adsflow-rec-regen="' + esc(rec.id) + '">Regenerate Images</button>',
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
    if (!options.length) body.push('<p class="cosmos-craft-note">No styles loaded yet — open the Ads Styles tab once, then retry.</p>');
    else body.push('<select id="cosmos-craft-recstyle-select" class="cosmos-craft-input">' +
      options.map(function (style) {
        return '<option value="' + esc(style.id) + '">' + esc(style.name) + " — " + esc((style.subject_modes || []).join("/")) + "</option>";
      }).join("") + "</select>");
    openModal("Change Ads Style", body, function () {
      var select = $("cosmos-craft-recstyle-select");
      if (!select || !select.value) { throw new Error("Open the Ads Styles tab first so the list loads."); }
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
  // Ads Styles
  // ------------------------------------------------------------------
  function loadStyles() {
    var query = [];
    if (S.styleCategory) query.push("category=" + encodeURIComponent(S.styleCategory));
    if (S.styleMode) query.push("subject_mode=" + encodeURIComponent(S.styleMode));
    return api("/styles" + (query.length ? "?" + query.join("&") : "")).then(function (data) {
      S.styles = data.styles || [];
      S.defaultStyleId = data.default_style_id || "";
      renderStyles();
    }).catch(function (err) { toast("Could not load styles: " + describeError(err)); });
  }

  function loadFormats() {
    return api("/formats/categories").then(function (data) {
      var categories = data.categories || [];
      var select = $("cosmos-craft-style-category");
      if (select) {
        select.innerHTML = '<option value="">All categories</option>' + categories.map(function (category) {
          return '<option value="' + esc(category.id) + '">' + esc(category.name) + " (" + category.format_count + ")</option>";
        }).join("");
      }
    }).catch(function (err) { /* non-fatal */ });
  }

  function renderStyles() {
    var host = $("cosmos-craft-styles");
    if (!host) return;
    if (!S.styles.length) {
      host.innerHTML = '<div class="cosmos-craft-empty"><b>No styles match</b><p>Clear the filters or create a custom Ads Style.</p></div>';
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

  function recommendForProduct() {
    var host = $("cosmos-craft-style-recommend");
    if (!host) return;
    var title = window.prompt("Product title (and optional description) for the Ads Style recommendation:");
    if (!title) return;
    host.classList.remove("hidden");
    host.innerHTML = '<p class="cosmos-craft-note">Recommending…</p>';
    api("/styles/recommend", { method: "POST", body: { product: { title: title }, subject_mode: S.subjectMode } })
      .then(function (selection) {
        host.innerHTML = '<div class="cosmos-craft-recommendcard"><strong>' + esc(selection.style_name) + "</strong> — " +
          esc(selection.reason) +
          (selection.subject_mode_note ? " <em>" + esc(selection.subject_mode_note) + "</em>" : "") +
          (selection.alternates && selection.alternates.length ? " Alternates: " + esc(selection.alternates.join(", ")) : "") +
          '<button type="button" class="cosmos-btn" data-adsflow-recommend-hide>Dismiss</button></div>';
      }).catch(function (err) { host.innerHTML = '<p class="cosmos-craft-note">' + esc(describeError(err)) + "</p>"; });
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

  // ------------------------------------------------------------------
  // Subject mode + Characters
  // ------------------------------------------------------------------
  function loadCharacters() {
    return api("/characters").then(function (data) {
      S.characters = data.characters || [];
      S.subjectMode = data.subject_mode || "faceless";
      S.defaultCharacterId = data.default_character_id || "";
      renderCharacters();
    }).catch(function (err) { toast("Could not load characters: " + describeError(err)); });
  }

  function renderCharacters() {
    var facelessButton = $("cosmos-craft-mode-faceless");
    var characterButton = $("cosmos-craft-mode-character");
    if (facelessButton) facelessButton.classList.toggle("is-active", S.subjectMode === "faceless");
    if (characterButton) characterButton.classList.toggle("is-active", S.subjectMode === "character");
    var note = $("cosmos-craft-mode-note");
    if (note) {
      note.textContent = S.subjectMode === "character"
        ? "Character Sheet mode: crafted images and GENESIS production use the selected character as the presenter."
        : "Faceless mode: no persistent human character — product-only, hands, POV or silhouette presentations.";
    }
    var host = $("cosmos-craft-characters");
    if (!host) return;
    if (S.subjectMode !== "character") {
      host.innerHTML = '<div class="cosmos-craft-empty"><b>Faceless mode is active</b><p>Switch to Character Sheet to manage characters, or keep crafting without one.</p></div>';
      icons();
      return;
    }
    if (!S.characters.length) {
      host.innerHTML = '<div class="cosmos-craft-empty"><b>No characters yet</b><p>Create a character with an uploaded character sheet to use Character Sheet mode.</p></div>';
      icons();
      return;
    }
    host.innerHTML = S.characters.map(function (character) {
      var reference = (character.references || [])[0];
      var thumb = reference && reference.url
        ? '<img class="cosmos-craft-cardimg" src="' + esc(reference.url) + '" alt="">'
        : '<div class="cosmos-craft-cardimg cosmos-craft-thumb-empty"><i data-lucide="user"></i></div>';
      var isDefault = character.id === S.defaultCharacterId;
      return '<div class="cosmos-craft-card cosmos-craft-charcard" data-adsflow-character="' + esc(character.id) + '">' +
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

  function setSubjectMode(mode) {
    api("/subject-mode", { method: "POST", body: { mode: mode } }).then(function () {
      S.subjectMode = mode;
      renderCharacters();
      toast(mode === "character" ? "Character Sheet mode active." : "Faceless mode active.");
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

  // ------------------------------------------------------------------
  // Storage (Drive)
  // ------------------------------------------------------------------
  function loadDrive() {
    return api("/drive").then(function (data) {
      S.drive = data;
      renderDrive();
    }).catch(function (err) { toast("Could not load Drive status: " + describeError(err)); });
  }

  function renderDrive() {
    var host = $("cosmos-craft-drive");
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
    buttons.push('<button type="button" class="cosmos-btn" data-adsflow-close>Cancel</button>');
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
  // events
  // ------------------------------------------------------------------
  function bind() {
    var root = $("cosmos-craft-root");
    if (!root || root.dataset.bound === "1") return;
    root.dataset.bound = "1";
    root.addEventListener("click", function (event) {
      var target = event.target.closest("[data-adsflow-tab],[data-adsflow-craft],[data-adsflow-manual]," +
        "[data-adsflow-remove],[data-adsflow-open-rec],[data-adsflow-rec-details],[data-adsflow-rec-produce]," +
        "[data-adsflow-rec-brief],[data-adsflow-rec-style],[data-adsflow-rec-mode],[data-adsflow-rec-regen]," +
        "[data-adsflow-rec-drive],[data-adsflow-rec-duplicate],[data-adsflow-rec-archive],[data-adsflow-pick]," +
        "[data-adsflow-style-default],[data-adsflow-style-edit],[data-adsflow-style-duplicate]," +
        "[data-adsflow-style-toggle],[data-adsflow-style-delete],[data-adsflow-mode]," +
        "[data-adsflow-char-default],[data-adsflow-char-edit],[data-adsflow-char-duplicate]," +
        "[data-adsflow-char-archive],[data-adsflow-char-delete],[data-adsflow-recommend-hide]");
      if (!target) return;
      var attribute;
      if ((attribute = target.getAttribute("data-adsflow-tab"))) setTab(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-craft"))) craftOne(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-manual"))) openManualModal(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-remove"))) removeProduct(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-open-rec"))) { setTab("recommendations"); openRecModal(attribute); }
      else if ((attribute = target.getAttribute("data-adsflow-rec-details"))) openRecModal(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-rec-produce"))) openProductionReview(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-rec-brief"))) openBriefModal(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-rec-style"))) openStyleChangeModal(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-rec-mode"))) openModeChangeModal(attribute);
      else if ((attribute = target.getAttribute("data-adsflow-rec-regen"))) {
        if (window.confirm("Regenerate crafted images from the original references? Originals are never touched.")) {
          api("/recommendations/" + attribute + "/regenerate-images", { method: "POST", body: {} })
            .then(function () { toast("Regeneration started."); loadRecs(); })
            .catch(function (err) { toast(describeError(err)); });
        }
      } else if ((attribute = target.getAttribute("data-adsflow-rec-drive"))) {
        api("/recommendations/" + attribute + "/drive", { method: "POST", body: {} })
          .then(function (result) {
            toast("Organized: " + result.mirror.written + " file(s) mirrored" +
              (result.drive.uploaded ? ", " + result.drive.uploaded + " uploaded to Drive." : "."));
            if (S.tab === "storage") loadDrive();
          }).catch(function (err) { toast(describeError(err)); });
      } else if ((attribute = target.getAttribute("data-adsflow-rec-duplicate"))) {
        api("/recommendations/" + attribute + "/duplicate", { method: "POST", body: {} })
          .then(function () { toast("Recommendation duplicated."); loadRecs(); })
          .catch(function (err) { toast(describeError(err)); });
      } else if ((attribute = target.getAttribute("data-adsflow-rec-archive"))) {
        if (window.confirm("Archive this recommendation? It stays reachable via search when included.")) {
          api("/recommendations/" + attribute + "/archive", { method: "POST", body: { archived: true } })
            .then(function () { toast("Archived."); loadRecs(); closeModal(); })
            .catch(function (err) { toast(describeError(err)); });
        }
      } else if ((attribute = target.getAttribute("data-adsflow-pick"))) {
        var recCard = target.closest("[data-adsflow-rec]");
        var recId = (recCard && recCard.getAttribute("data-adsflow-rec")) || (S.currentDetailRec && S.currentDetailRec.id);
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
      } else if (target.hasAttribute("data-adsflow-recommend-hide")) {
        show($("cosmos-craft-style-recommend"), false);
      }
    });

    var addLinksButton = $("cosmos-craft-add-links");
    if (addLinksButton) addLinksButton.addEventListener("click", addLinks);
    var craftAllButton = $("cosmos-craft-craft-all");
    if (craftAllButton) craftAllButton.addEventListener("click", craftAll);
    var refreshQueue = $("cosmos-craft-refresh-queue");
    if (refreshQueue) refreshQueue.addEventListener("click", function () { loadQueue(); });
    var refreshRecs = $("cosmos-craft-refresh-recs");
    if (refreshRecs) refreshRecs.addEventListener("click", function () { loadRecs(); });
    var recsSearch = $("cosmos-craft-recs-search");
    if (recsSearch) recsSearch.addEventListener("change", function () {
      S.recsQuery = recsSearch.value || "";
      loadRecs();
    });
    var recommendButton = $("cosmos-craft-style-recommend-btn");
    if (recommendButton) recommendButton.addEventListener("click", recommendForProduct);
    var styleAdd = $("cosmos-craft-style-add");
    if (styleAdd) styleAdd.addEventListener("click", openStyleAddModal);
    var styleCategory = $("cosmos-craft-style-category");
    if (styleCategory) styleCategory.addEventListener("change", function () {
      S.styleCategory = styleCategory.value || "";
      loadStyles();
    });
    var styleMode = $("cosmos-craft-style-mode");
    if (styleMode) styleMode.addEventListener("change", function () {
      S.styleMode = styleMode.value || "";
      loadStyles();
    });
    var characterAdd = $("cosmos-craft-character-add");
    if (characterAdd) characterAdd.addEventListener("click", function () { openCharacterModal(null); });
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
    loadQueue();
    refreshChrome();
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
  // public API (CosmosGenesis conventions)
  // ------------------------------------------------------------------
  function render(host) {
    if (typeof host === "string") host = $(host);
    ensureDom(host || S.host);
    refreshData();
  }

  function refreshData() {
    loadQueue();
    if (S.tab === "recommendations") loadRecs();
    if (S.tab === "characters") loadCharacters();
    if (S.tab === "styles") loadStyles();
    if (S.tab === "storage") loadDrive();
  }

  function refresh() {
    render(S.host);
  }

  function init() { /* rendering is host-driven; nothing to pre-bind */ }

  return {
    init: init,
    render: render,
    refresh: refresh,
    setTab: setTab,
    activeCount: activeCount,
    startPolling: startPolling,
    stopPolling: stopPolling,
  };
});
