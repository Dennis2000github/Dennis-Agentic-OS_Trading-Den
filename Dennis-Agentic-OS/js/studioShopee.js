/* =====================================================================
   STUDIO · Shopee connector (Ads Studio)

   One surface, two places:
     * Provider Setup  — connection status + write-only App ID / Secret;
     * Step 2 (Product/Props) — search the saved catalog or the live
       Shopee Affiliate `productOfferV2` API and pull an offer's image
       into the ad workflow.

   The connector is the EXISTING shared integration router
   (`/api/integrations/shopee*`). This file never talks to Shopee itself
   and never receives a secret back from the server.

   Import path: an offer image URL is downloaded server-side through the
   Studio media library's public-host SSRF guard (`/api/studio/library/import`)
   and handed to Ads Studio as a local /api/studio/media/<id> URL, so the
   normal upload → generate pipeline is unchanged.
   ===================================================================== */
(function (root, factory) {
  var api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.StudioShopee = api;
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  var STATUS_PATH = "/api/integrations/shopee";
  var PRODUCTS_PATH = "/api/integrations/shopee/products";
  var SEARCH_PATH = "/api/integrations/shopee/offers/search";
  var CREDENTIALS_PATH = "/api/integrations/shopee/credentials";
  var IMPORT_PATH = "/api/studio/library/import";
  var MAX_RESULTS = 24;

  var state = {
    initialized: false,
    status: null,
    statusError: null,
    statusLoading: null,
    catalog: [],
    catalogById: {},
    total: 0,
    loading: false,
    searching: false,
    importing: {},
    added: {},
    liveVerified: false,
    message: "",
    lastLoadedAt: 0
  };

  function $(id) {
    return document.getElementById(id);
  }

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }

  function text(value) {
    return String(value == null ? "" : value).trim();
  }

  function icons() {
    if (window.lucide && window.lucide.createIcons) {
      try { window.lucide.createIcons(); } catch (err) { /* no-op */ }
    }
  }

  function toast(message) {
    if (window.Studio && window.Studio.toast) {
      try { window.Studio.toast(message); return; } catch (err) { /* fall through */ }
    }
  }

  function request(path, options) {
    var opts = options || {};
    var init = { method: opts.method || "GET", headers: {} };
    if (opts.body != null) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(opts.body);
    }
    return fetch(path, init).then(function (response) {
      return response.text().then(function (raw) {
        var data = {};
        if (raw) {
          try { data = JSON.parse(raw); } catch (err) { data = { error: raw }; }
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

  /* ------------------------------------------------------------------ */
  /* Pure helpers (node-testable)                                       */
  /* ------------------------------------------------------------------ */
  function toObject(value) {
    if (!value) return null;
    if (typeof value === "object") return value;
    if (typeof value === "string") {
      try {
        var parsed = JSON.parse(value);
        return parsed && typeof parsed === "object" ? parsed : null;
      } catch (err) {
        return null;
      }
    }
    return null;
  }

  var IMAGE_KEYS = [
    "imageurl", "image_url", "image", "image_link", "imagelink",
    "productimage", "product_image", "mainimage", "main_image",
    "picture", "thumbnail", "cover", "cover_url"
  ];

  function httpUrl(value) {
    var raw = text(value);
    return /^https?:\/\//i.test(raw) ? raw : "";
  }

  function findImage(value, depth) {
    if ((depth || 0) > 3 || value == null) return "";
    if (Array.isArray(value)) {
      for (var i = 0; i < value.length; i += 1) {
        var fromArray = findImage(value[i], (depth || 0) + 1);
        if (fromArray) return fromArray;
      }
      return "";
    }
    if (typeof value !== "object") return "";
    var keys = Object.keys(value);
    for (var k = 0; k < keys.length; k += 1) {
      var key = keys[k].toLowerCase();
      if (IMAGE_KEYS.indexOf(key) !== -1) {
        var direct = httpUrl(value[keys[k]]);
        if (direct) return direct;
      }
    }
    for (var j = 0; j < keys.length; j += 1) {
      var nested = value[keys[j]];
      if (nested && typeof nested === "object") {
        var found = findImage(nested, (depth || 0) + 1);
        if (found) return found;
      }
    }
    return "";
  }

  function numberOrNull(value) {
    if (value == null || value === "") return null;
    var n = Number(value);
    return isFinite(n) ? n : null;
  }

  function formatPrice(item) {
    if (!item) return "";
    var min = numberOrNull(item.priceMin);
    var max = numberOrNull(item.priceMax);
    function fmt(value) {
      try {
        return Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 });
      } catch (err) {
        return String(value);
      }
    }
    if (min == null && max == null) return "";
    if (min != null && max != null && min !== max) return fmt(min) + " – " + fmt(max);
    return fmt(min != null ? min : max);
  }

  function normalizeRecord(record) {
    if (!record || typeof record !== "object") return null;
    var n = record.normalized && typeof record.normalized === "object" ? record.normalized : record;
    var rawColumns = toObject(record.raw_columns);
    var raw = toObject(record.raw);
    var name = text(
      n.product_name || n.productName || n.name || n.title ||
      record.title || (rawColumns && (rawColumns.product_name || rawColumns.productName || rawColumns.name))
    );
    var image = httpUrl(n.image_url) || httpUrl(n.imageUrl) ||
      findImage(record.normalized) || findImage(rawColumns) || findImage(raw);
    var itemId = n.item_id != null ? n.item_id : n.itemId;
    var shopId = n.shop_id != null ? n.shop_id : n.shopId;
    var id = text(record.id) || text(record.identity) || (itemId != null ? (itemId + ":" + shopId) : "");
    if (!name) name = "Shopee product";
    return {
      id: id || name,
      recordId: text(record.id),
      name: name,
      image: image,
      priceMin: n.price_min != null ? n.price_min : n.priceMin,
      priceMax: n.price_max != null ? n.price_max : n.priceMax,
      sales: n.sales,
      rating: n.rating_star != null ? n.rating_star : n.ratingStar,
      commission: n.commission_rate != null ? n.commission_rate : n.commissionRate,
      link: httpUrl(n.offer_link) || httpUrl(n.offerLink) ||
        httpUrl(n.product_link) || httpUrl(n.productLink),
      itemId: itemId,
      shopId: shopId
    };
  }

  function statusInfo(payload) {
    var data = payload || {};
    var creds = data.credentials && typeof data.credentials === "object" ? data.credentials : {};
    var configured = !!creds.configured;
    var source = text(creds.source) || "none";
    var endpoint = text(data.endpoint);
    var selfTest = data.self_test && typeof data.self_test === "object" ? data.self_test : {};
    return {
      configured: configured,
      source: source,
      endpoint: endpoint,
      selfTestMatch: !!selfTest.match,
      label: configured ? "credentials saved" : "not configured",
      detail: configured
        ? "Credentials saved (" + source + "). Live calls are proven by a search in Step 2."
        : "Add the Shopee Affiliate App ID and Secret to pull products into ads."
    };
  }

  function friendlyError(err, fallback) {
    var message = text(err && err.message) || fallback || "Something went wrong.";
    if (err && (err.code === "not_configured" || err.code === "missing_credentials")) {
      return "Shopee isn't connected yet. Save your App ID and Secret in Provider Setup first.";
    }
    if (err && err.code === "shopee_error") {
      return "Shopee could not complete that request: " + message;
    }
    return message;
  }

  /* ------------------------------------------------------------------ */
  /* Status (Provider Setup card + Step 2 chip)                         */
  /* ------------------------------------------------------------------ */
  function renderStatus() {
    var badge = $("studio-shopee-state");
    var chip = $("shopee-import-state");
    var info = statusInfo(state.status);
    var label = state.statusError ? "status unavailable" : (state.status ? info.label : "checking…");
    var tone = state.statusError ? "is-warn" : (info.configured ? "is-ok" : "is-muted");
    [badge, chip].forEach(function (el) {
      if (!el) return;
      el.textContent = label;
      el.className = el.className.replace(/\s*is-(ok|warn|muted)/g, "") + " " + tone;
    });

    var detail = $("studio-shopee-detail");
    if (detail) {
      if (state.statusError) {
        detail.textContent = "Could not read Shopee status: " + friendlyError(state.statusError);
      } else if (!state.status) {
        detail.textContent = "Loading Shopee status…";
      } else {
        var parts = [info.detail];
        if (info.endpoint) parts.push("Endpoint: " + info.endpoint);
        if (state.status.self_test) {
          parts.push(info.selfTestMatch
            ? "Signing self-test matches the documented vector."
            : "Signing self-test: the documented vector payload is not available yet, so it reports match=false honestly.");
        }
        if (info.source === "env") parts.push("Using the SHOPEE_APP_ID / SHOPEE_AFFILIATE_SECRET environment variables.");
        detail.textContent = parts.join(" · ");
      }
    }

    var catalog = $("studio-shopee-catalog");
    if (catalog) {
      catalog.textContent = state.total
        ? state.total + " saved Shopee offer" + (state.total === 1 ? "" : "s") + " available to Step 2."
        : "No saved Shopee offers yet. Search in Step 2 to fill the catalog.";
    }
  }

  function loadStatus(force) {
    if (state.statusLoading && !force) return state.statusLoading;
    state.statusLoading = request(STATUS_PATH).then(function (data) {
      state.status = data || {};
      state.statusError = null;
      renderStatus();
      return state.status;
    }).catch(function (err) {
      state.statusError = err;
      state.status = null;
      renderStatus();
      return null;
    }).then(function (data) {
      state.statusLoading = null;
      return data;
    });
    return state.statusLoading;
  }

  /* ------------------------------------------------------------------ */
  /* Catalog + live search                                              */
  /* ------------------------------------------------------------------ */
  function setMessage(message) {
    state.message = text(message);
    var host = $("shopee-import-message");
    if (host) host.textContent = state.message;
  }

  function setCatalog(rows) {
    state.catalog = [];
    state.catalogById = {};
    (rows || []).slice(0, MAX_RESULTS).forEach(function (record) {
      var item = normalizeRecord(record);
      if (!item) return;
      state.catalog.push(item);
      state.catalogById[item.id] = item;
    });
  }

  function renderResults() {
    var host = $("shopee-import-results");
    if (!host) return;
    if (state.loading) {
      host.innerHTML = '<p class="collart-shopee-empty">Loading Shopee offers…</p>';
      return;
    }
    if (state.searching) {
      host.innerHTML = '<p class="collart-shopee-empty">Searching Shopee live…</p>';
      return;
    }
    if (!state.catalog.length) {
      var empty = state.status && statusInfo(state.status).configured
        ? "No saved offers match. Search Shopee above to fetch live affiliate offers."
        : "Shopee isn't connected yet. Add your App ID and Secret in Provider Setup, then search here — or upload product images manually.";
      host.innerHTML = '<p class="collart-shopee-empty">' + esc(empty) + '</p>';
      return;
    }
    host.innerHTML = state.catalog.map(function (item) {
      var busy = !!state.importing[item.id];
      var done = !!state.added[item.id];
      var meta = [];
      var price = formatPrice(item);
      if (price) meta.push(price);
      if (item.sales != null) meta.push(Number(item.sales).toLocaleString() + " sold");
      if (item.rating != null) meta.push("★ " + item.rating);
      if (item.commission != null) meta.push(Math.round(Number(item.commission) * 1000) / 10 + "% commission");
      var action = done
        ? '<span class="collart-shopee-added"><i data-lucide="check" class="w-3.5 h-3.5"></i>Added</span>'
        : '<button type="button" class="collart-btn collart-btn-mini" data-shopee-add="' + esc(item.id) + '"' +
          (busy || !item.image ? " disabled" : "") + ">" +
          (busy ? '<span class="collart-spinner"></span>Adding…' : "Add to ad") + "</button>";
      return '<article class="collart-shopee-item' + (done ? " is-added" : "") + '">' +
        '<div class="collart-shopee-thumb">' +
        (item.image
          ? '<img src="' + esc(item.image) + '" alt="" loading="lazy" referrerpolicy="no-referrer">'
          : '<span class="collart-shopee-noimg"><i data-lucide="image-off" class="w-4 h-4"></i>No image</span>') +
        "</div>" +
        '<div class="collart-shopee-copy">' +
        '<b title="' + esc(item.name) + '">' + esc(item.name) + "</b>" +
        (meta.length ? "<span>" + esc(meta.join(" · ")) + "</span>" : "") +
        '<div class="collart-shopee-actions">' + action +
        (item.link ? ' <a class="collart-shopee-link" href="' + esc(item.link) + '" target="_blank" rel="noopener noreferrer">Listing</a>' : "") +
        "</div></div></article>";
    }).join("");
    icons();
  }

  function loadCatalog(keyword) {
    if (state.loading) return state.loading;
    state.loading = true;
    renderResults();
    var query = text(keyword);
    var path = PRODUCTS_PATH + "?limit=" + MAX_RESULTS +
      (query ? "&keyword=" + encodeURIComponent(query) : "");
    state.loading = request(path).then(function (data) {
      setCatalog((data && data.products) || []);
      state.total = Number((data && data.total) || state.catalog.length);
      state.lastLoadedAt = Date.now();
      state.loading = false;
      renderResults();
      renderStatus();
      return state.catalog;
    }).catch(function (err) {
      state.loading = false;
      renderResults();
      setMessage("Could not load the saved Shopee catalog: " + friendlyError(err));
      return state.catalog;
    });
    return state.loading;
  }

  function searchLive() {
    if (state.searching) return;
    var input = $("shopee-import-query");
    var query = text(input && input.value);
    var connected = !!(state.status && statusInfo(state.status).configured);
    if (!connected) {
      setMessage("Shopee isn't connected yet. Save your App ID and Secret in Provider Setup to search live offers. Showing the saved catalog instead.");
      loadCatalog(query);
      return;
    }
    if (!query) {
      setMessage("Type a keyword to search live Shopee affiliate offers, or clear the box to browse the saved catalog.");
      loadCatalog("");
      return;
    }
    state.searching = true;
    setMessage("Searching Shopee for “" + query + "”…");
    renderResults();
    request(SEARCH_PATH, { method: "POST", body: { keyword: query, limit: 20 } })
      .then(function (data) {
        var offers = (data && data.offers) || [];
        state.searching = false;
        state.liveVerified = true;
        setCatalog(offers);
        state.total = Number((data && data.total) || offers.length);
        setMessage(offers.length
          ? "Live Shopee results for “" + query + "”. Click Add to ad to pull a product image into Step 2."
          : "Shopee returned no offers for “" + query + "”. Try a broader keyword.");
        renderResults();
        renderStatus();
      })
      .catch(function (err) {
        state.searching = false;
        state.liveVerified = false;
        setMessage(friendlyError(err) + " Showing the saved catalog instead.");
        loadCatalog(query);
        renderResults();
      });
  }

  /* ------------------------------------------------------------------ */
  /* Import one offer image into the Studio media library + Step 2      */
  /* ------------------------------------------------------------------ */
  function addOffer(id) {
    var item = state.catalogById[id];
    if (!item) return;
    if (!item.image) {
      setMessage("That offer has no image URL. Choose another offer or upload the product image manually.");
      return;
    }
    if (state.importing[id]) return;
    state.importing[id] = true;
    setMessage("Importing “" + item.name + "” into the Studio library…");
    renderResults();
    request(IMPORT_PATH, {
      method: "POST",
      body: {
        url: item.image,
        kind: "image",
        title: item.name,
        provider: "shopee",
        model_id: "shopee:" + (item.recordId || item.id)
      }
    }).then(function (data) {
      var mediaId = data && data.item && data.item.id;
      if (!mediaId) throw new Error("The product image could not be stored.");
      var mediaUrl = "/api/studio/media/" + encodeURIComponent(mediaId);
      if (!window.StudioFashion || !window.StudioFashion.addProductUrl) {
        throw new Error("Ads Studio is still loading. Try again in a moment.");
      }
      window.StudioFashion.addProductUrl(mediaUrl, item.name, {
        source: "shopee",
        link: item.link
      });
      state.added[id] = true;
      setMessage("Added “" + item.name + "” to Product/Props. It is selected for Dressing and Production.");
      toast("Added “" + item.name + "” from Shopee");
    }).catch(function (err) {
      setMessage("Could not import that Shopee image: " + friendlyError(err));
    }).then(function () {
      delete state.importing[id];
      renderResults();
    });
  }

  /* ------------------------------------------------------------------ */
  /* Provider Setup card events                                         */
  /* ------------------------------------------------------------------ */
  function saveCredentials() {
    var appId = text(($("studio-shopee-app-id") || {}).value);
    var secretInput = $("studio-shopee-secret");
    var secret = text(secretInput && secretInput.value);
    var endpoint = text(($("studio-shopee-endpoint") || {}).value);
    var message = $("studio-shopee-message");
    var button = $("studio-shopee-save");

    function say(value, ok) {
      if (!message) return;
      message.textContent = value;
      message.className = "studio-setup-message" + (ok ? " ok" : " warn");
    }

    if (!appId || !secret) {
      say("App ID and Secret are both required.", false);
      return;
    }
    if (button) button.disabled = true;
    say("Saving credentials…", true);
    var body = { app_id: appId, secret: secret };
    if (endpoint) body.endpoint = endpoint;
    request(CREDENTIALS_PATH, { method: "POST", body: body }).then(function (data) {
      state.status = {
        credentials: (data && data.credentials) || { configured: true },
        endpoint: (data && data.credentials && data.credentials.endpoint) || endpoint,
        self_test: state.status && state.status.self_test
      };
      renderStatus();
      say("Saved. Credentials stay server-side; search live offers in Step 2 to verify the connection.", true);
      loadStatus(true);
    }).catch(function (err) {
      say(friendlyError(err, "Could not save the Shopee credentials."), false);
    }).then(function () {
      /* Never keep the secret in the DOM after the attempt. */
      if (secretInput) secretInput.value = "";
      if (button) button.disabled = false;
    });
  }

  function openStep2() {
    var fashionTab = document.querySelector('#studio-ads-sidebar [data-studio-tab="fashion"]');
    if (fashionTab) fashionTab.click();
    if (window.StudioFashion && window.StudioFashion.goToStep) {
      window.StudioFashion.goToStep(2);
    }
    loadStatus(false);
    loadCatalog("");
  }

  /* ------------------------------------------------------------------ */
  /* Wiring                                                             */
  /* ------------------------------------------------------------------ */
  function onStepVisible(step) {
    if (Number(step) !== 2) return;
    init();
    if (!state.status && !state.statusLoading) loadStatus(false);
    if (!state.loading) loadCatalog("");
  }

  function refresh() {
    if (!state.initialized) { init(); return; }
    loadStatus(true);
    loadCatalog("");
  }

  function bind() {
    var save = $("studio-shopee-save");
    if (save) save.addEventListener("click", saveCredentials);
    var refreshBtn = $("studio-shopee-refresh");
    if (refreshBtn) refreshBtn.addEventListener("click", function () { refresh(); });
    var open = $("studio-shopee-open-products");
    if (open) open.addEventListener("click", openStep2);

    var search = $("shopee-import-search");
    if (search) search.addEventListener("click", searchLive);
    var query = $("shopee-import-query");
    if (query) {
      query.addEventListener("keydown", function (event) {
        if (event.key === "Enter") {
          event.preventDefault();
          searchLive();
        }
      });
    }
    var results = $("shopee-import-results");
    if (results) {
      results.addEventListener("click", function (event) {
        var button = event.target.closest("[data-shopee-add]");
        if (button) {
          addOffer(button.getAttribute("data-shopee-add"));
        }
      });
    }
  }

  function init() {
    if (state.initialized) return;
    if (!$("studio-shopee-card") && !$("shopee-import")) return;
    state.initialized = true;
    bind();
    loadStatus(false);
    loadCatalog("");
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
    else init();
  }

  return {
    init: init,
    refresh: refresh,
    onStepVisible: onStepVisible,
    openStep2: openStep2,
    /* Pure helpers exposed for tests. */
    normalizeRecord: normalizeRecord,
    statusInfo: statusInfo,
    formatPrice: formatPrice,
    findImage: findImage,
    friendlyError: friendlyError,
    state: state
  };
});
