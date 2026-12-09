/* =====================================================================
   STUDIO · Product Craft (Ads Studio product-to-creative workflow)

   One panel, five sub-tabs:
     * Products        — affiliate link input + craft controls + queue
     * Recommendations — crafted creative packages + production handoff
     * Ads Styles      — style library, AI recommendation, custom styles
     * Characters      — Subject Mode (faceless/character) + Character Library
     * Storage         — Drive organization status + local mirror

   The central workflow rule lives in the backend; this UI mirrors it:
     Craft  = product intelligence + original assets + crafted images + a
              Recommendation. It NEVER starts video generation.
     Start Video Production = explicit review modal + confirmed POST.
   ===================================================================== */
(function (root, factory) {
  var api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.StudioAdsFlow = api;
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  var S = {
    initialized: false,
    tab: "products",
    queue: { counts: {}, active: [], total: 0 },
    products: [],
    recs: [],
    recsQuery: "",
    styles: [],
    styleCategory: "",
    styleMode: "",
    formats: [],
    categories: [],
    characters: [],
    subjectMode: "faceless",
    defaultStyleId: "",
    defaultCharacterId: "",
    drive: null,
    pollTimer: null,
    lastQueueKey: "",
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
  // helpers (module-local, mirroring studio.js conventions)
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
    if (window.Studio && window.Studio.toast) { window.Studio.toast(message); return; }
    if (window.Cosmos && window.Cosmos.toast) { window.Cosmos.toast(message); }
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
  // sub-tab routing
  // ------------------------------------------------------------------
  function setTab(tab) {
    if (["products", "recommendations", "styles", "characters", "storage"].indexOf(tab) === -1) tab = "products";
    S.tab = tab;
    var panel = $("studio-panel-products");
    if (!panel) return;
    Array.prototype.forEach.call(panel.querySelectorAll("[data-adsflow-tab]"), function (button) {
      button.classList.toggle("is-active", button.getAttribute("data-adsflow-tab") === tab);
    });
    show($("adsflow-panel-products"), tab === "products");
    show($("adsflow-panel-recommendations"), tab === "recommendations");
    show($("adsflow-panel-styles"), tab === "styles");
    show($("adsflow-panel-characters"), tab === "characters");
    show($("adsflow-panel-storage"), tab === "storage");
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
    return '<span class="studio-state studio-state-' + tone + '">' + esc(STATE_LABELS[status] || status) + "</span>";
  }

  function renderQueue() {
    var host = $("adsflow-queue");
    var counts = $("adsflow-queue-counts");
    if (!host) return;
    if (counts) {
      var parts = [];
      Object.keys(S.queue.counts || {}).forEach(function (key) {
        parts.push((STATE_LABELS[key] || key) + ": " + S.queue.counts[key]);
      });
      counts.textContent = parts.join(" · ") || "No products yet";
    }
    if (!S.products.length) {
      host.innerHTML = '<div class="collart-empty"><div class="collart-emptyicon"><i data-lucide="shopping-bag"></i></div>' +
        '<h2>No products yet</h2><p>Paste Shopee Affiliate links above, then craft them.</p></div>';
      icons();
      return;
    }
    host.innerHTML = S.products.map(function (product) {
      var title = (product.product && product.product.title) || product.raw_url || "Product";
      var note = "";
      (product.progress || []).slice(-1).forEach(function (entry) { note = entry.note || entry.state; });
      var image = (product.images || [])[0];
      var thumb = image && image.url
        ? '<img class="studio-history-thumb" src="' + esc(image.url) + '" alt="">'
        : '<div class="studio-history-thumb adsflow-thumb-empty"><i data-lucide="image"></i></div>';
      var actions = [];
      if (product.status === "pending" || product.status === "failed" || product.status === "requires_attention") {
        actions.push('<button type="button" class="collart-btn collart-btn-soft collart-btn-mini" data-adsflow-craft="' + esc(product.id) + '">Craft</button>');
      }
      if (product.status === "requires_attention" && !(product.product && product.product.title)) {
        actions.push('<button type="button" class="collart-btn-soft collart-btn-mini" data-adsflow-manual="' + esc(product.id) + '">Add manually</button>');
      }
      if (product.recommendation_id) {
        actions.push('<button type="button" class="collart-btn-soft collart-btn-mini" data-adsflow-open-rec="' + esc(product.recommendation_id) + '">Recommendation</button>');
      }
      if (product.status === "pending" || product.status === "completed" || product.status === "failed" || product.status === "requires_attention") {
        actions.push('<button type="button" class="collart-btn-soft collart-btn-mini adsflow-danger" data-adsflow-remove="' + esc(product.id) + '">Remove</button>');
      }
      return '<div class="studio-history-row" data-adsflow-product="' + esc(product.id) + '">' +
        thumb +
        '<div class="studio-history-body">' +
        '<div class="adsflow-row-title">' + esc(title) + "</div>" +
        '<div class="studio-history-meta">' + statePill(product.status) +
        ' <span class="adsflow-note">' + esc(note) + "</span></div>" +
        '<div class="studio-history-meta"><span>' + esc(product.platform || "") + " · " + esc(timeAgo(product.updated_iso)) + "</span></div>" +
        "</div>" +
        '<div class="studio-history-actions">' + actions.join("") + "</div>" +
        "</div>";
    }).join("");
    icons();
  }

  function addLinks() {
    var input = $("adsflow-links");
    var feedback = $("adsflow-links-feedback");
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
      if (invalid) {
        toast("Some links were rejected: " + describeError((result.invalid[0] || {}).reason));
      }
      loadQueue();
    }).catch(function (err) {
      if (feedback) feedback.textContent = describeError(err);
    });
  }

  function craftAll() {
    var button = $("adsflow-craft-all");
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
      '<p class="adsflow-modal-note">Automated access failed for this link. Provide the essentials — the craft pipeline will continue with your data. Original info is never fabricated.</p>',
      '<label class="collart-label">Title<input id="adsflow-manual-title" class="collart-textarea" rows="1" value="' + esc(product.manual_data && product.manual_data.title || "") + '"></label>',
      '<label class="collart-label">Description<textarea id="adsflow-manual-desc" class="collart-textarea" rows="3">' + esc(product.manual_data && product.manual_data.description || "") + "</textarea></label>",
      '<label class="collart-label">Price (as shown, e.g. ₱299)<input id="adsflow-manual-price" class="collart-textarea" rows="1" value="' + esc(product.manual_data && product.manual_data.price && product.manual_data.price.raw || "") + '"></label>',
      '<label class="collart-label">Category (optional)<input id="adsflow-manual-category" class="collart-textarea" rows="1" value="' + esc(product.manual_data && product.manual_data.category || "") + '"></label>',
    ], [
      '<button type="button" class="collart-btn" id="adsflow-manual-save">Save &amp; Craft</button>',
      '<button type="button" class="collart-btn-soft" data-adsflow-close>Cancel</button>',
    ]);
    var save = $("adsflow-manual-save");
    if (save) save.addEventListener("click", function () {
      save.disabled = true;
      api("/products/" + productId + "/manual", {
        method: "POST",
        body: {
          title: ($("adsflow-manual-title") || {}).value || "",
          description: ($("adsflow-manual-desc") || {}).value || "",
          price: ($("adsflow-manual-price") || {}).value || "",
          category: ($("adsflow-manual-category") || {}).value || "",
        },
      }).then(function () {
        closeModal();
        toast("Manual details saved — crafting with your data.");
        startPolling();
        loadQueue();
      }).catch(function (err) { toast(describeError(err)); save.disabled = false; });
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
    var host = $("adsflow-recs");
    if (!host) return;
    if (!S.recs.length) {
      host.innerHTML = '<div class="collart-empty"><div class="collart-emptyicon"><i data-lucide="package"></i></div>' +
        '<h2>No recommendations yet</h2><p>Craft a product to receive its first Recommendation.</p></div>';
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
        ? '<img class="adsflow-rec-thumb" src="' + esc(image.url) + '" alt="">'
        : '<div class="adsflow-rec-thumb adsflow-thumb-empty"><i data-lucide="image"></i></div>';
      var price = product.price && (product.price.raw || product.price.min)
        ? esc(product.price.raw || product.price.min) : "";
      var badges = [];
      if (product.seller) badges.push('<span class="collart-badge brand">' + esc(product.seller) + "</span>");
      if (style.style_name) badges.push('<span class="collart-badge orange">' + esc(style.style_name) + "</span>");
      badges.push('<span class="collart-badge custom">' + (rec.subject_mode === "character" ? "Character" : "Faceless") + "</span>");
      if (rec.production_jobs && rec.production_jobs.length) {
        badges.push('<span class="collart-badge custom">In production</span>');
      }
      return '<div class="collart-tile adsflow-rec-card" data-adsflow-rec="' + esc(rec.id) + '">' +
        '<div class="adsflow-rec-media">' + thumb +
        '<div class="adsflow-rec-badges">' + badges.join("") + "</div></div>" +
        '<div class="collart-tile-name">' + esc(rec.title || "Recommendation") + "</div>" +
        '<div class="adsflow-rec-meta">' +
        (price ? "<span>₱" + price + "</span>" : "") +
        (product.rating ? "<span>★ " + esc(product.rating) + "</span>" : "") +
        (product.sold_count != null ? "<span>" + esc(product.sold_count) + " sold</span>" : "") +
        "</div>" +
        '<div class="adsflow-rec-actions">' +
        '<button type="button" class="collart-btn collart-btn-soft collart-btn-mini" data-adsflow-rec-details="' + esc(rec.id) + '">Details</button>' +
        '<button type="button" class="collart-btn collart-btn-mini" data-adsflow-rec-produce="' + esc(rec.id) + '">Start Video Production</button>' +
        "</div>" +
        "</div>";
    }).join("");
    icons();
  }

  function openRecModal(recId) {
    api("/recommendations/" + recId).then(function (rec) {
      var product = rec.product || {};
      var brief = rec.creative_brief || {};
      var style = rec.style || {};
      var character = rec.character || {};
      var price = product.price && (product.price.raw || product.price.min) ? esc(product.price.raw || product.price.min) : "—";
      var originalImgs = (rec.original_images || []).map(function (img) {
        return img.url ? '<img class="adsflow-shot" src="' + esc(img.url) + '" alt="original">' : "";
      }).join("");
      var craftedImgs = (rec.crafted_images || []).filter(function (img) { return img.status === "complete"; }).map(function (img) {
        var preferred = img.media_id === rec.preferred_image_id ? " is-preferred" : "";
        return '<div class="adsflow-shot-wrap' + preferred + '" data-adsflow-pick="' + esc(img.media_id) + '" title="Select as preferred">' +
          '<img class="adsflow-shot" src="' + esc(img.url) + '" alt="crafted">' +
          (img.media_id === rec.preferred_image_id ? '<span class="adsflow-pick-badge">Preferred</span>' : "") +
          "</div>";
      }).join("");
      var dataGaps = (product.data_gaps || []).map(function (gap) { return esc(gap); }).join(", ");
      openModal(rec.title || "Recommendation", [
        '<div class="adsflow-detail-grid">',
        "<div><h4>Product</h4><p class='adsflow-detail-text'>" + esc(product.title || rec.title) + "</p>" +
        "<p class='adsflow-detail-meta'>Seller: " + esc(product.seller || "—") + " · Price: ₱" + price +
        (product.rating ? " · ★ " + esc(product.rating) : "") + (product.sold_count != null ? " · " + esc(product.sold_count) + " sold" : "") + "</p>" +
        "<p class='adsflow-detail-meta'>" + (dataGaps ? "Not retrieved (never fabricated): " + dataGaps : "All key data retrieved.") + "</p>" +
        '<p class="adsflow-detail-meta"><a href="' + esc(product.affiliate_url || "#") + '" target="_blank" rel="noopener">Affiliate link ↗</a></p>' +
        "<h4>Original images</h4><div class='adsflow-shots'>" + (originalImgs || "<span class='adsflow-detail-meta'>None preserved.</span>") + "</div></div>",
        "<div><h4>Creative intelligence</h4>" +
        "<p class='adsflow-detail-meta'><strong>Ads Style:</strong> " + esc(style.style_name) + " (v" + esc(style.style_version || 1) + ")</p>" +
        "<p class='adsflow-detail-meta'><strong>Why:</strong> " + esc(style.reason || "—") + "</p>" +
        "<p class='adsflow-detail-meta'><strong>Angle:</strong> " + esc(brief.angle || "—") + "</p>" +
        "<p class='adsflow-detail-meta'><strong>Hook:</strong> " + esc(brief.hook || "—") + "</p>" +
        "<p class='adsflow-detail-meta'><strong>Audience:</strong> " + esc(brief.target_audience || "—") + "</p>" +
        "<p class='adsflow-detail-meta'><strong>Subject Mode:</strong> " +
        (rec.subject_mode === "character" ? "Character Sheet — " + esc(character.character_name || "") : "Faceless") + "</p>" +
        "<p class='adsflow-detail-meta'><strong>Duration / ratio:</strong> " + esc(brief.duration_hint || "—") + " · " + esc(brief.aspect_ratio || "—") + "</p>" +
        "<h4>Crafted images</h4><div class='adsflow-shots'>" + (craftedImgs || "<span class='adsflow-detail-meta'>None — regenerate from details.</span>") + "</div>" +
        "</div></div>",
      ], [
        '<button type="button" class="collart-btn" data-adsflow-rec-produce="' + esc(rec.id) + '">Start Video Production</button>',
        '<button type="button" class="collart-btn-soft" data-adsflow-rec-brief="' + esc(rec.id) + '">Edit Brief</button>',
        '<button type="button" class="collart-btn-soft" data-adsflow-rec-style="' + esc(rec.id) + '">Change Style</button>',
        '<button type="button" class="collart-btn-soft" data-adsflow-rec-mode="' + esc(rec.id) + '">Change Subject Mode</button>',
        '<button type="button" class="collart-btn-soft" data-adsflow-rec-regen="' + esc(rec.id) + '">Regenerate Images</button>',
        '<button type="button" class="collart-btn-soft" data-adsflow-rec-drive="' + esc(rec.id) + '">Organize in Drive</button>',
        '<button type="button" class="collart-btn-soft" data-adsflow-rec-duplicate="' + esc(rec.id) + '">Duplicate</button>',
        '<button type="button" class="collart-btn-soft adsflow-danger" data-adsflow-rec-archive="' + esc(rec.id) + '">Archive</button>',
        '<button type="button" class="collart-btn-soft" data-adsflow-close>Close</button>',
      ]);
    }).catch(function (err) { toast(describeError(err)); });
  }

  function openBriefModal(recId) {
    api("/recommendations/" + recId).then(function (rec) {
      var brief = rec.creative_brief || {};
      openModal("Edit creative brief", [
        '<label class="collart-label">Angle<input id="adsflow-brief-angle" class="collart-textarea" rows="1" value="' + esc(brief.angle || "") + '"></label>',
        '<label class="collart-label">Hook<input id="adsflow-brief-hook" class="collart-textarea" rows="1" value="' + esc(brief.hook || "") + '"></label>',
        '<label class="collart-label">Concept<textarea id="adsflow-brief-concept" class="collart-textarea" rows="2">' + esc(brief.concept || "") + "</textarea></label>",
        '<label class="collart-label">CTA<input id="adsflow-brief-cta" class="collart-textarea" rows="1" value="' + esc(brief.cta || "") + '"></label>',
        '<label class="collart-label">Duration hint<input id="adsflow-brief-duration" class="collart-textarea" rows="1" value="' + esc(brief.duration_hint || "") + '"></label>',
      ], [
        '<button type="button" class="collart-btn" id="adsflow-brief-save">Save brief</button>',
        '<button type="button" class="collart-btn-soft" data-adsflow-close>Cancel</button>',
      ]);
      var save = $("adsflow-brief-save");
      if (save) save.addEventListener("click", function () {
        save.disabled = true;
        api("/recommendations/" + recId, {
          method: "PATCH",
          body: {
            angle: ($("adsflow-brief-angle") || {}).value || "",
            hook: ($("adsflow-brief-hook") || {}).value || "",
            concept: ($("adsflow-brief-concept") || {}).value || "",
            cta: ($("adsflow-brief-cta") || {}).value || "",
            duration_hint: ($("adsflow-brief-duration") || {}).value || "",
          },
        }).then(function () { closeModal(); toast("Brief updated."); loadRecs(); })
          .catch(function (err) { toast(describeError(err)); save.disabled = false; });
      });
    }).catch(function (err) { toast(describeError(err)); });
  }

  function openStyleChangeModal(recId) {
    var options = S.styles.length ? S.styles : [];
    var body = ['<p class="adsflow-modal-note">Pick a different Ads Style for this recommendation. The new style is frozen with its version; the old snapshot stays in history.</p>'];
    if (!options.length) body.push('<p class="adsflow-modal-note">Loading styles… open the Ads Styles tab once, then retry.</p>');
    else body.push('<select id="adsflow-recstyle-select" class="collart-textarea">' +
      options.map(function (style) {
        return '<option value="' + esc(style.id) + '">' + esc(style.name) + " — " + esc((style.subject_modes || []).join("/")) + "</option>";
      }).join("") + "</select>");
    openModal("Change Ads Style", body, [
      '<button type="button" class="collart-btn" id="adsflow-recstyle-save">Apply style</button>',
      '<button type="button" class="collart-btn-soft" data-adsflow-close>Cancel</button>',
    ]);
    var save = $("adsflow-recstyle-save");
    if (save) save.addEventListener("click", function () {
      var select = $("adsflow-recstyle-select");
      if (!select || !select.value) { toast("Open the Ads Styles tab first so the list loads."); return; }
      save.disabled = true;
      api("/recommendations/" + recId + "/style", { method: "POST", body: { style_id: select.value } })
        .then(function () { closeModal(); toast("Style changed."); loadRecs(); loadRecModalRefresh(recId); })
        .catch(function (err) { toast(describeError(err)); save.disabled = false; });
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
        '<label class="collart-label">Subject mode<select id="adsflow-recmode-select" class="collart-textarea">' +
        '<option value="faceless">Faceless</option><option value="character">Character Sheet</option></select></label>',
        '<label class="collart-label">Character (Character Sheet mode)<select id="adsflow-recmode-character" class="collart-textarea">' +
        (options || '<option value="">No characters saved — add one in Characters</option>') + "</select></label>",
        '<p class="adsflow-modal-note">Character mode without any saved character is rejected — nothing silently falls back.</p>',
      ], [
        '<button type="button" class="collart-btn" id="adsflow-recmode-save">Apply</button>',
        '<button type="button" class="collart-btn-soft" data-adsflow-close>Cancel</button>',
      ]);
      var save = $("adsflow-recmode-save");
      if (save) save.addEventListener("click", function () {
        var mode = ($("adsflow-recmode-select") || {}).value || "faceless";
        var characterId = ($("adsflow-recmode-character") || {}).value || "";
        save.disabled = true;
        api("/recommendations/" + recId + "/subject-mode", {
          method: "POST",
          body: { mode: mode, character_id: mode === "character" ? characterId : null },
        }).then(function () {
          closeModal(); toast("Subject mode updated."); loadRecs(); loadRecModalRefresh(recId);
        }).catch(function (err) { toast(describeError(err)); save.disabled = false; });
      });
    }).catch(function (err) { toast(describeError(err)); });
  }

  function loadRecModalRefresh(recId) {
    if ($("adsflow-modal") && !$("adsflow-modal").classList.contains("hidden")) openRecModal(recId);
  }

  // ------------------------------------------------------------------
  // Production handoff (explicit only)
  // ------------------------------------------------------------------
  function openProductionReview(recId) {
    api("/recommendations/" + recId + "/production").then(function (payload) {
      var review = payload.review_context || {};
      var character = review.character || {};
      var aspect = (payload.settings && payload.settings.aspect_ratio) || "9:16";
      var platforms = (payload.settings && payload.settings.target_platforms) || [];
      openModal("Production review — confirm before GENESIS starts", [
        '<p class="adsflow-modal-note">Review the production configuration. Video generation begins ONLY after you confirm. Craft never reaches this point on its own.</p>',
        '<label class="collart-label">Title<input id="adsflow-prod-title" class="collart-textarea" rows="1" value="' + esc(payload.title || "") + '"></label>',
        '<label class="collart-label">Creative direction<textarea id="adsflow-prod-direction" class="collart-textarea" rows="4">' + esc(payload.creative_direction || "") + "</textarea></label>",
        '<div class="adsflow-detail-grid">',
        "<div><label class='collart-label'>Aspect ratio<select id='adsflow-prod-aspect' class='collart-textarea'>" +
        ASPECTS.map(function (ratio) {
          return '<option value="' + ratio + '"' + (ratio === aspect ? " selected" : "") + ">" + ratio + "</option>";
        }).join("") + "</select></label>" +
        "<p class='adsflow-detail-meta'><strong>Subject Mode:</strong> " + esc(review.subject_mode || "faceless") +
        (review.subject_mode === "character" ? " — " + esc(character.character_name || "") : "") + "</p>" +
        "<p class='adsflow-detail-meta'><strong>Scenes:</strong> " + ((payload.scenes || []).length) +
        " · <strong>Crafted refs:</strong> " + ((review.crafted_media_ids || []).length) +
        " · <strong>Originals:</strong> " + ((review.original_media_ids || []).length) + "</p></div>",
        "<div><label class='collart-label'>Target platforms<div class='adsflow-platforms'>" +
        PLATFORMS.map(function (platform) {
          var checked = platforms.indexOf(platform) !== -1 ? " checked" : "";
          return '<label class="adsflow-check"><input type="checkbox" value="' + platform + '"' + checked + "> " + platform + "</label>";
        }).join("") + "</div></label></div>",
        "</div>",
      ], [
        '<button type="button" class="collart-btn" id="adsflow-prod-confirm">Confirm &amp; Start Production</button>',
        '<button type="button" class="collart-btn-soft" data-adsflow-close>Cancel</button>',
      ]);
      var confirmButton = $("adsflow-prod-confirm");
      if (confirmButton) confirmButton.addEventListener("click", function () {
        confirmButton.disabled = true;
        confirmButton.textContent = "Starting…";
        var checked = Array.prototype.slice.call(
          document.querySelectorAll("#adsflow-prod-modal .adsflow-check input:checked") ||
          document.querySelectorAll(".adsflow-check input:checked"));
        api("/recommendations/" + recId + "/production", {
          method: "POST",
          body: {
            confirmed: true,
            overrides: {
              title: ($("adsflow-prod-title") || {}).value || "",
              creative_direction: ($("adsflow-prod-direction") || {}).value || "",
              settings: {
                aspect_ratio: ($("adsflow-prod-aspect") || {}).value || aspect,
                target_platforms: checked.map(function (box) { return box.value; }),
              },
            },
          },
        }).then(function (result) {
          closeModal();
          toast("GENESIS production started: " + (result.project && result.project.id || "project created"));
          loadRecs();
        }).catch(function (err) {
          confirmButton.disabled = false;
          confirmButton.textContent = "Confirm & Start Production";
          if (err.code === "duplicate_project") {
            toast("This recommendation already has an active GENESIS project.");
          } else {
            toast(describeError(err));
          }
        });
      });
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
      S.categories = data.categories || [];
      var select = $("adsflow-style-category");
      if (select) {
        select.innerHTML = '<option value="">All categories</option>' + S.categories.map(function (category) {
          return '<option value="' + esc(category.id) + '">' + esc(category.name) + " (" + category.format_count + ")</option>";
        }).join("");
      }
    }).catch(function (err) { /* non-fatal */ });
  }

  function renderStyles() {
    var host = $("adsflow-styles");
    if (!host) return;
    if (!S.styles.length) {
      host.innerHTML = '<div class="collart-empty"><div class="collart-emptyicon"><i data-lucide="palette"></i></div>' +
        "<h2>No styles match</h2><p>Clear the filters or create a custom Ads Style.</p></div>";
      icons();
      return;
    }
    host.innerHTML = S.styles.map(function (style) {
      var modes = (style.subject_modes || []).map(function (mode) {
        return '<span class="collart-badge custom">' + (mode === "character" ? "Character" : "Faceless") + "</span>";
      }).join("");
      var isDefault = style.id === S.defaultStyleId;
      var toggleLabel = style.enabled === false ? "Enable" : "Disable";
      return '<div class="collart-tile adsflow-style-card">' +
        '<div class="collart-tile-name">' + esc(style.name) +
        (isDefault ? ' <span class="collart-badge brand">Default</span>' : "") +
        (style.enabled === false ? ' <span class="collart-badge custom">Disabled</span>' : "") + "</div>" +
        '<p class="adsflow-style-summary">' + esc(style.summary || "") + "</p>" +
        '<div class="adsflow-rec-meta"><span>v' + esc(style.version || 1) + "</span>" +
        "<span>" + esc(style.duration_hint || "") + "</span><span>" + esc(style.aspect_ratio || "") + "</span>" + modes + "</div>" +
        '<div class="adsflow-style-actions">' +
        '<button type="button" class="collart-btn-soft collart-btn-mini" data-adsflow-style-default="' + esc(style.id) + '">Set default</button>' +
        '<button type="button" class="collart-btn-soft collart-btn-mini" data-adsflow-style-edit="' + esc(style.id) + '">Edit</button>' +
        '<button type="button" class="collart-btn-soft collart-btn-mini" data-adsflow-style-duplicate="' + esc(style.id) + '">Duplicate</button>' +
        '<button type="button" class="collart-btn-soft collart-btn-mini" data-adsflow-style-toggle="' + esc(style.id) + '" data-enabled="' + (style.enabled === false ? "1" : "0") + '">' + toggleLabel + "</button>" +
        (style.source === "custom" ? '<button type="button" class="collart-btn-soft collart-btn-mini adsflow-danger" data-adsflow-style-delete="' + esc(style.id) + '">Delete</button>' : "") +
        "</div></div>";
    }).join("");
    icons();
  }

  function recommendForProduct() {
    var host = $("adsflow-style-recommend");
    var title = window.prompt("Product title (and optional description) for the Ads Style recommendation:");
    if (!title) return;
    host.classList.remove("hidden");
    host.innerHTML = '<p class="adsflow-modal-note">Recommending…</p>';
    api("/styles/recommend", { method: "POST", body: { product: { title: title }, subject_mode: S.subjectMode } })
      .then(function (selection) {
        host.innerHTML = '<div class="adsflow-recommend-card"><strong>' + esc(selection.style_name) + "</strong> — " +
          esc(selection.reason) +
          (selection.subject_mode_note ? " <em>" + esc(selection.subject_mode_note) + "</em>" : "") +
          (selection.alternates && selection.alternates.length ? " Alternates: " + esc(selection.alternates.join(", ")) : "") +
          '<button type="button" class="collart-btn-soft collart-btn-mini" data-adsflow-recommend-hide>Dismiss</button></div>';
      }).catch(function (err) { host.innerHTML = '<p class="adsflow-modal-note">' + esc(describeError(err)) + "</p>"; });
  }

  function openStyleEditModal(styleId) {
    var style = S.styles.filter(function (s) { return s.id === styleId; })[0];
    if (!style) return;
    openModal("Edit Ads Style — " + style.name, [
      '<p class="adsflow-modal-note">Editing bumps the style version. Existing recommendations keep their frozen snapshot until you change them explicitly.</p>',
      '<label class="collart-label">Summary<input id="adsflow-style-summary" class="collart-textarea" rows="1" value="' + esc(style.summary || "") + '"></label>',
      '<label class="collart-label">Hook<input id="adsflow-style-hook" class="collart-textarea" rows="1" value="' + esc(style.hook || "") + '"></label>',
      '<label class="collart-label">Image instructions<textarea id="adsflow-style-image" class="collart-textarea" rows="3">' + esc(style.image_instructions || "") + "</textarea></label>",
      '<label class="collart-label">Video instructions<textarea id="adsflow-style-video" class="collart-textarea" rows="4">' + esc(style.video_instructions || style.prompt || "") + "</textarea></label>",
      '<label class="collart-label">CTA<input id="adsflow-style-cta" class="collart-textarea" rows="1" value="' + esc(style.cta || "") + '"></label>',
      '<label class="collart-label">Duration hint<input id="adsflow-style-duration" class="collart-textarea" rows="1" value="' + esc(style.duration_hint || "") + '"></label>',
    ], [
      '<button type="button" class="collart-btn" id="adsflow-style-save">Save style</button>',
      '<button type="button" class="collart-btn-soft" data-adsflow-close>Cancel</button>',
    ]);
    var save = $("adsflow-style-save");
    if (save) save.addEventListener("click", function () {
      save.disabled = true;
      api("/styles/" + styleId, {
        method: "PATCH",
        body: {
          summary: ($("adsflow-style-summary") || {}).value || "",
          hook: ($("adsflow-style-hook") || {}).value || "",
          image_instructions: ($("adsflow-style-image") || {}).value || "",
          video_instructions: ($("adsflow-style-video") || {}).value || "",
          cta: ($("adsflow-style-cta") || {}).value || "",
          duration_hint: ($("adsflow-style-duration") || {}).value || "",
        },
      }).then(function () { closeModal(); toast("Style saved (version bumped)."); loadStyles(); })
        .catch(function (err) { toast(describeError(err)); save.disabled = false; });
    });
  }

  function openStyleAddModal() {
    openModal("New Ads Style", [
      '<label class="collart-label">Name<input id="adsflow-newstyle-name" class="collart-textarea" rows="1"></label>',
      '<label class="collart-label">Summary<input id="adsflow-newstyle-summary" class="collart-textarea" rows="1"></label>',
      '<label class="collart-label">Video instructions (required)<textarea id="adsflow-newstyle-video" class="collart-textarea" rows="4"></textarea></label>',
      '<label class="collart-label">Image instructions<textarea id="adsflow-newstyle-image" class="collart-textarea" rows="3"></textarea></label>',
      '<label class="collart-label">Subject modes<div class="adsflow-platforms">' +
      '<label class="adsflow-check"><input type="checkbox" value="faceless" checked> Faceless</label>' +
      '<label class="adsflow-check"><input type="checkbox" value="character" checked> Character Sheet</label></div></label>',
    ], [
      '<button type="button" class="collart-btn" id="adsflow-newstyle-save">Create style</button>',
      '<button type="button" class="collart-btn-soft" data-adsflow-close>Cancel</button>',
    ]);
    var save = $("adsflow-newstyle-save");
    if (save) save.addEventListener("click", function () {
      var name = ($("adsflow-newstyle-name") || {}).value || "";
      var video = ($("adsflow-newstyle-video") || {}).value || "";
      if (!name.trim() || !video.trim()) { toast("Name and video instructions are required."); return; }
      var modes = Array.prototype.slice.call(document.querySelectorAll(".adsflow-check input:checked"))
        .map(function (box) { return box.value; }).filter(function (value) { return value === "faceless" || value === "character"; });
      save.disabled = true;
      api("/styles", {
        method: "POST",
        body: {
          name: name,
          summary: ($("adsflow-newstyle-summary") || {}).value || "",
          video_instructions: video,
          image_instructions: ($("adsflow-newstyle-image") || {}).value || "",
          subject_modes: modes.length ? modes : ["faceless"],
        },
      }).then(function () { closeModal(); toast("Custom style created."); loadStyles(); })
        .catch(function (err) { toast(describeError(err)); save.disabled = false; });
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
    Array.prototype.forEach.call(document.querySelectorAll("[data-adsflow-mode]"), function (button) {
      button.classList.toggle("is-active", button.getAttribute("data-adsflow-mode") === S.subjectMode);
    });
    var note = $("adsflow-mode-note");
    if (note) {
      note.textContent = S.subjectMode === "character"
        ? "Character Sheet mode: crafted images and GENESIS production use the selected character as the presenter."
        : "Faceless mode: no persistent human character — product-only, hands, POV or silhouette presentations.";
    }
    var host = $("adsflow-characters");
    if (!host) return;
    if (S.subjectMode !== "character") {
      host.innerHTML = '<div class="collart-empty"><div class="collart-emptyicon"><i data-lucide="user"></i></div>' +
        "<h2>Faceless mode is active</h2><p>Switch to Character Sheet to manage characters, or keep crafting without one.</p></div>";
      icons();
      return;
    }
    if (!S.characters.length) {
      host.innerHTML = '<div class="collart-empty"><div class="collart-emptyicon"><i data-lucide="user-plus"></i></div>' +
        "<h2>No characters yet</h2><p>Create a character with an uploaded character sheet to use Character Sheet mode.</p>" +
        '<button type="button" class="collart-btn" id="adsflow-character-add-empty">New Character</button></div>';
      icons();
      var emptyAdd = $("adsflow-character-add-empty");
      if (emptyAdd) emptyAdd.addEventListener("click", openCharacterAddModal);
      return;
    }
    host.innerHTML = S.characters.map(function (character) {
      var reference = (character.references || [])[0];
      var thumb = reference && reference.url
        ? '<img class="adsflow-rec-thumb" src="' + esc(reference.url) + '" alt="">'
        : '<div class="adsflow-rec-thumb adsflow-thumb-empty"><i data-lucide="user"></i></div>';
      var isDefault = character.id === S.defaultCharacterId;
      return '<div class="collart-tile adsflow-char-card" data-adsflow-character="' + esc(character.id) + '">' +
        '<div class="adsflow-rec-media">' + thumb +
        (isDefault ? '<div class="adsflow-rec-badges"><span class="collart-badge brand">Default</span></div>' : "") +
        (character.archived ? '<div class="adsflow-rec-badges"><span class="collart-badge custom">Archived</span></div>' : "") +
        "</div>" +
        '<div class="collart-tile-name">' + esc(character.name) + "</div>" +
        '<p class="adsflow-style-summary">' + esc((character.profile || {}).description || (character.references || []).length + " reference(s)") + "</p>" +
        '<div class="adsflow-style-actions">' +
        (isDefault ? "" : '<button type="button" class="collart-btn-soft collart-btn-mini" data-adsflow-char-default="' + esc(character.id) + '">Set default</button>') +
        '<button type="button" class="collart-btn-soft collart-btn-mini" data-adsflow-char-edit="' + esc(character.id) + '">Edit</button>' +
        '<button type="button" class="collart-btn-soft collart-btn-mini" data-adsflow-char-duplicate="' + esc(character.id) + '">Duplicate</button>' +
        (character.archived
          ? '<button type="button" class="collart-btn-soft collart-btn-mini" data-adsflow-char-archive="' + esc(character.id) + '" data-archived="0">Restore</button>'
          : '<button type="button" class="collart-btn-soft collart-btn-mini" data-adsflow-char-archive="' + esc(character.id) + '" data-archived="1">Archive</button>') +
        '<button type="button" class="collart-btn-soft collart-btn-mini adsflow-danger" data-adsflow-char-delete="' + esc(character.id) + '">Delete</button>' +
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

  function openCharacterAddModal() {
    openCharacterModal(null);
  }

  function openCharacterModal(character) {
    var profile = (character && character.profile) || {};
    var field = function (id, label, value) {
      return '<label class="collart-label">' + label + '<input id="' + id + '" class="collart-textarea" rows="1" value="' + esc(value || "") + '"></label>';
    };
    openModal(character ? "Edit character — " + character.name : "New character", [
      '<label class="collart-label">Name<input id="adsflow-char-name" class="collart-textarea" rows="1" value="' + esc(character && character.name || "") + '"></label>',
      '<label class="collart-label">Description<textarea id="adsflow-char-description" class="collart-textarea" rows="2">' + esc(profile.description || "") + "</textarea></label>",
      '<div class="adsflow-detail-grid"><div>' +
      field("adsflow-char-face", "Face", profile.face) +
      field("adsflow-char-hairstyle", "Hairstyle", profile.hairstyle) +
      field("adsflow-char-haircolor", "Hair color", profile.hair_color) +
      field("adsflow-char-body", "Body type", profile.body_type) +
      "</div><div>" +
      field("adsflow-char-skin", "Skin appearance", profile.skin) +
      field("adsflow-char-outfit", "Outfit / wardrobe", profile.outfit) +
      field("adsflow-char-accessories", "Accessories", profile.accessories) +
      field("adsflow-char-restrictions", "Consistency restrictions", profile.restrictions) +
      "</div></div>",
      '<label class="collart-label">Reference image (character sheet)<input id="adsflow-char-file" type="file" accept="image/*"></label>',
      '<p class="adsflow-modal-note">' + (character
        ? "Adding a new reference keeps the original sheet untouched."
        : "Upload the character sheet — it is preserved as-is in the media library.") + "</p>",
    ], [
      '<button type="button" class="collart-btn" id="adsflow-char-save">' + (character ? "Save character" : "Create character") + "</button>",
      '<button type="button" class="collart-btn-soft" data-adsflow-close>Cancel</button>',
    ]);
    var save = $("adsflow-char-save");
    if (save) save.addEventListener("click", function () {
      var name = ($("adsflow-char-name") || {}).value || "";
      if (!name.trim()) { toast("A character name is required."); return; }
      save.disabled = true;
      save.textContent = "Saving…";
      var payload = {
        name: name,
        profile: {
          description: ($("adsflow-char-description") || {}).value || "",
          face: ($("adsflow-char-face") || {}).value || "",
          hairstyle: ($("adsflow-char-hairstyle") || {}).value || "",
          hair_color: ($("adsflow-char-haircolor") || {}).value || "",
          body_type: ($("adsflow-char-body") || {}).value || "",
          skin: ($("adsflow-char-skin") || {}).value || "",
          outfit: ($("adsflow-char-outfit") || {}).value || "",
          accessories: ($("adsflow-char-accessories") || {}).value || "",
          restrictions: ($("adsflow-char-restrictions") || {}).value || "",
        },
      };
      var finish = function (mediaId) {
        var call = character
          ? api("/characters/" + character.id, { method: "PATCH", body: payload })
          : api("/characters", { method: "POST", body: payload });
        call.then(function (saved) {
          var targetId = (saved && saved.id) || character.id;
          if (!mediaId) { closeModal(); toast("Character saved."); loadCharacters(); return null; }
          return api("/characters/" + targetId + "/references", {
            method: "POST",
            body: { media_id: mediaId, view: "sheet", label: "Character sheet" },
          }).then(function () {
            closeModal();
            if (!character && !S.defaultCharacterId) {
              return api("/characters/" + targetId + "/default", { method: "POST", body: {} }).then(function () {
                toast("Character saved and set as default.");
              });
            }
            toast("Character saved.");
            return null;
          }).then(function () { loadCharacters(); });
        }).catch(function (err) { toast(describeError(err)); save.disabled = false; save.textContent = character ? "Save character" : "Create character"; });
      };
      var fileInput = $("adsflow-char-file");
      var file = fileInput && fileInput.files && fileInput.files[0];
      if (file) {
        uploadFileToMedia(file).then(function (uploaded) {
          finish(uploaded.id);
        }).catch(function (err) { toast(describeError(err)); save.disabled = false; });
      } else {
        finish(null);
      }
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
    var host = $("adsflow-drive");
    if (!host || !S.drive) return;
    var status = S.drive.available ? "ok" : (S.drive.connected ? "warn" : "muted");
    host.innerHTML = '<div class="studio-history-row"><div class="studio-history-body">' +
      '<div class="adsflow-row-title">Google Drive organization</div>' +
      '<div class="studio-history-meta"><span class="studio-state studio-state-' + status + '">' +
      (S.drive.available ? "Connected — server uploads active" : (S.drive.connected ? "Connected — server uploads unavailable" : "Not connected")) +
      "</span></div>" +
      '<p class="adsflow-detail-meta">' + esc(S.drive.reason || "Every product is also mirrored locally under " + esc(S.drive.mirror_root || "data/studio/drive") + " with the same folder tree — nothing is lost while Drive is unavailable.") + "</p>" +
      "</div><div class=\"studio-history-actions\">" +
      '<button type="button" class="collart-btn-soft collart-btn-mini" id="adsflow-drive-sync">Sync pending</button>' +
      "</div></div>";
    icons();
    var sync = $("adsflow-drive-sync");
    if (sync) sync.addEventListener("click", function () {
      sync.disabled = true;
      api("/drive/sync", { method: "POST", body: {} }).then(function (result) {
        toast(result.available ? ("Synced " + result.synced + " product(s).") : "Drive is still unavailable — local mirror retained.");
      }).catch(function (err) { toast(describeError(err)); }).then(function () { sync.disabled = false; loadDrive(); });
    });
  }

  // ------------------------------------------------------------------
  // Modal (self-contained; mirrors studio.js #studio-modal pattern)
  // ------------------------------------------------------------------
  function ensureModal() {
    var modal = $("adsflow-modal");
    if (modal) return modal;
    modal = document.createElement("div");
    modal.id = "adsflow-modal";
    modal.className = "studio-modal hidden";
    modal.innerHTML = '<div class="studio-modal-card" id="adsflow-prod-modal">' +
      '<div class="studio-modal-head"><h3 id="adsflow-modal-title"></h3>' +
      '<button type="button" class="studio-modal-close" data-adsflow-close aria-label="Close">×</button></div>' +
      '<div class="studio-modal-body" id="adsflow-modal-body"></div>' +
      '<div class="studio-modal-foot" id="adsflow-modal-foot"></div></div>';
    var host = $("studio-view") || document.body;
    host.appendChild(modal);
    modal.addEventListener("click", function (event) {
      if (event.target === modal || event.target.closest("[data-adsflow-close]")) closeModal();
    });
    return modal;
  }

  function openModal(title, bodyHtml, footHtml) {
    var modal = ensureModal();
    $("adsflow-modal-title").textContent = title || "";
    $("adsflow-modal-body").innerHTML = bodyHtml.join("");
    $("adsflow-modal-foot").innerHTML = footHtml.join("");
    show(modal, true);
    icons();
  }

  function closeModal() {
    var modal = $("adsflow-modal");
    if (modal) show(modal, false);
  }

  // ------------------------------------------------------------------
  // polling (only while craft is active)
  // ------------------------------------------------------------------
  function queueKey() {
    return S.products.map(function (product) {
      return product.id + ":" + product.status;
    }).join("|") + "#" + S.queue.total;
  }

  function pollTick() {
    var hasActive = S.products.some(function (product) {
      return RUNNING_STATES.indexOf(product.status) !== -1 || product.status === "pending";
    });
    loadQueue();
    if (!hasActive && S.tab === "products") {
      // One final refresh after the last state change, then stop.
      stopPolling();
    }
  }

  function startPolling() {
    if (S.pollTimer) return;
    S.pollTimer = setInterval(pollTick, 2500);
  }

  function stopPolling() {
    if (S.pollTimer) { clearInterval(S.pollTimer); S.pollTimer = null; }
  }

  // ------------------------------------------------------------------
  // events
  // ------------------------------------------------------------------
  function bind() {
    var panel = $("studio-panel-products");
    if (!panel) return;
    panel.addEventListener("click", function (event) {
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
      else if ((attribute = target.getAttribute("data-adsflow-rec-produce"))) { closeModal(); openProductionReview(attribute); }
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
        if (window.confirm("Archive this recommendation? It stays available under archived view via search.")) {
          api("/recommendations/" + attribute + "/archive", { method: "POST", body: { archived: true } })
            .then(function () { toast("Archived."); loadRecs(); })
            .catch(function (err) { toast(describeError(err)); });
        }
      } else if ((attribute = target.getAttribute("data-adsflow-pick"))) {
        var recCard = target.closest("[data-adsflow-rec]");
        var recId = recCard ? recCard.getAttribute("data-adsflow-rec") : null;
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
        show($("adsflow-style-recommend"), false);
      }
    });

    var addLinksButton = $("adsflow-add-links");
    if (addLinksButton) addLinksButton.addEventListener("click", addLinks);
    var craftAllButton = $("adsflow-craft-all");
    if (craftAllButton) craftAllButton.addEventListener("click", craftAll);
    var refreshQueue = $("adsflow-refresh-queue");
    if (refreshQueue) refreshQueue.addEventListener("click", function () { loadQueue(); });
    var refreshRecs = $("adsflow-refresh-recs");
    if (refreshRecs) refreshRecs.addEventListener("click", function () { loadRecs(); });
    var recsSearch = $("adsflow-recs-search");
    if (recsSearch) recsSearch.addEventListener("change", function () {
      S.recsQuery = recsSearch.value || "";
      loadRecs();
    });
    var recommendButton = $("adsflow-style-recommend-btn");
    if (recommendButton) recommendButton.addEventListener("click", recommendForProduct);
    var styleAdd = $("adsflow-style-add");
    if (styleAdd) styleAdd.addEventListener("click", openStyleAddModal);
    var styleCategory = $("adsflow-style-category");
    if (styleCategory) styleCategory.addEventListener("change", function () {
      S.styleCategory = styleCategory.value || "";
      loadStyles();
    });
    var styleMode = $("adsflow-style-mode");
    if (styleMode) styleMode.addEventListener("change", function () {
      S.styleMode = styleMode.value || "";
      loadStyles();
    });
    var characterAdd = $("adsflow-character-add");
    if (characterAdd) characterAdd.addEventListener("click", openCharacterAddModal);
  }

  // ------------------------------------------------------------------
  // init / show
  // ------------------------------------------------------------------
  function refresh() {
    loadQueue();
    if (S.tab === "recommendations") loadRecs();
    if (S.tab === "characters") loadCharacters();
    if (S.tab === "styles") loadStyles();
    if (S.tab === "storage") loadDrive();
  }

  function show() {
    if (!S.initialized) {
      S.initialized = true;
      bind();
    }
    refresh();
  }

  function init() {
    if (!$("studio-panel-products") || S.initialized) return;
    S.initialized = true;
    bind();
  }

  return {
    init: init,
    show: show,
    refresh: refresh,
    setTab: setTab,
    startPolling: startPolling,
    stopPolling: stopPolling,
  };
});
