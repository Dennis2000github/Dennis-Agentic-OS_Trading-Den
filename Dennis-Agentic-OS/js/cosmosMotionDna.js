/*
 * MOTION DNA — reference-video reconstruction workflow for Ads Intelligence.
 *
 * A staged overlay inserted into the existing Ads Studio recommendation flow:
 *   intake → deconstruction → mapping → semantic translation → compile +
 *   guardrails + approvals → GENESIS production → evaluation → versions.
 *
 * Talks only to `/api/studio/ads/motion` (the workflow engine lives in
 * backend/ads_motion_dna.py). No new dashboard — one overlay, opened from a
 * recommendation's Details modal (context: character + product images).
 */
(function (root, factory) {
  var api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) {
    root.CosmosMotionDna = api;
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
    rec: null,          // recommendation context (product images, character)
    recId: null,
    project: null,      // current MOTION DNA project record
    characters: [],
    timer: null,
    busy: {},
  };

  // ------------------------------------------------------------------
  // helpers
  // ------------------------------------------------------------------
  function $(id) {
    return (typeof document !== "undefined") ? document.getElementById(id) : null;
  }
  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function icons() {
    try { if (window.lucide && window.lucide.createIcons) window.lucide.createIcons(); } catch (err) { /* optional */ }
  }
  function toast(message) {
    try { if (window.CosmosAdsCraft && window.CosmosAdsCraft.toast) { window.CosmosAdsCraft.toast(message); return; } } catch (err) { /* fall through */ }
    if (typeof console !== "undefined") console.log("[motion-dna] " + message);
  }
  function mediaSrc(url) { return url || ""; }

  function api(path, options) {
    options = options || {};
    var init = {
      method: options.method || "GET",
      headers: { "Content-Type": "application/json" },
    };
    if (options.body !== undefined) init.body = JSON.stringify(options.body);
    var controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    var timer = controller ? setTimeout(function () { controller.abort(); }, 60000) : null;
    if (controller) init.signal = controller.signal;
    return fetch("/api/studio/ads" + path, init).then(function (response) {
      if (timer) clearTimeout(timer);
      return response.text().then(function (text) {
        var data = {};
        try { data = text ? JSON.parse(text) : {}; } catch (err) { data = { error: text }; }
        if (!response.ok) {
          var err = new Error((data && data.error) || ("Request failed (" + response.status + ")"));
          err.code = data && data.code;
          throw err;
        }
        return data;
      });
    }).catch(function (err) {
      if (timer) clearTimeout(timer);
      throw err;
    });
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
          if (mediaId) resolve({ id: mediaId });
          else reject(new Error((data && data.error) || "Upload failed."));
        }).catch(reject);
      };
      reader.onerror = function () { reject(new Error("Could not read the file.")); };
      reader.readAsArrayBuffer(file);
    });
  }

  function once(key, fn) {
    if (S.busy[key]) return;
    S.busy[key] = true;
    Promise.resolve().then(fn).catch(function (err) {
      toast("MOTION DNA: " + (err && err.message ? err.message : err));
    }).then(function () { delete S.busy[key]; });
  }

  // ------------------------------------------------------------------
  // overlay shell
  // ------------------------------------------------------------------
  function ensureOverlay() {
    var existing = $("cosmos-mdna-overlay");
    if (existing) return existing;
    var overlay = document.createElement("div");
    overlay.id = "cosmos-mdna-overlay";
    overlay.className = "cosmos-mdna-overlay hidden";
    overlay.innerHTML =
      '<div class="cosmos-mdna-modal" role="dialog" aria-label="MOTION DNA reconstruction">' +
      '<div class="cosmos-mdna-head"><span><i data-lucide="dna" class="w-4 h-4"></i> ' +
      "MOTION DNA — reference reconstruction</span>" +
      '<button type="button" class="cosmos-btn is-icon" data-mdna-close aria-label="Close">&times;</button></div>' +
      '<div class="cosmos-mdna-body" id="cosmos-mdna-body"></div>' +
      "</div>";
    overlay.addEventListener("click", function (event) {
      if (event.target === overlay || event.target.closest("[data-mdna-close]")) close();
    });
    document.body.appendChild(overlay);
    return overlay;
  }

  function open(recId) {
    if (typeof document === "undefined") return; // headless (tests) — no-op
    S.recId = recId || null;
    S.rec = null;
    S.formatReference = null;
    var overlay = ensureOverlay();
    overlay.classList.remove("hidden");
    document.body.classList.add("cosmos-mdna-open");
    renderLoading("Loading recommendation context…");
    var contextLoad = S.recId
      ? api("/recommendations/" + S.recId)
      : Promise.resolve(null);
    contextLoad.then(function (rec) {
      S.rec = rec;
      return api("/motion").then(function (data) {
        S.project = (data.projects || []).filter(function (p) {
          return !S.recId || p.recommendation_id === S.recId;
        })[0] || null;
        if (S.project) {
          return api("/motion/" + S.project.id).then(function (fresh) {
            S.project = fresh;
          });
        }
        return null;
      });
    }).then(function () {
      // The recommendation's already-selected Format Library reference IS a
      // valid reconstruction source — never demand a second attach.
      var selection = S.rec && S.rec.reference_selection;
      if (selection && selection.reference_id) {
        return api("/references/" + selection.reference_id).then(function (ref) {
          if (ref && ref.media_id) S.formatReference = ref;
        }).catch(function () { S.formatReference = null; });
      }
      return null;
    }).then(function () {
      return api("/characters").then(function (data) {
        S.characters = data.characters || [];
      }).catch(function () { S.characters = []; });
    }).then(render)
      .catch(function (err) { renderLoading("Could not load MOTION DNA: " + (err.message || err)); });
  }

  function close() {
    var overlay = $("cosmos-mdna-overlay");
    if (overlay) overlay.classList.add("hidden");
    if (typeof document !== "undefined") {
      document.body.classList.remove("cosmos-mdna-open");
    }
    stopPolling();
    S.project = null;
  }

  function renderLoading(message) {
    var body = $("cosmos-mdna-body");
    if (body) body.innerHTML = '<p class="cosmos-mdna-note">' + esc(message || "Loading…") + "</p>";
  }

  function save(promise, message) {
    return promise.then(function (data) {
      if (data && data.id) S.project = data;
      else if (data && data.project) S.project = data.project;
      else return refresh().then(function () { return data; });
      render();
      if (message) toast(message);
      return data;
    });
  }

  function refresh() {
    if (!S.project) return Promise.resolve();
    return api("/motion/" + S.project.id).then(function (fresh) {
      S.project = fresh;
      render();
      return fresh;
    });
  }

  // ------------------------------------------------------------------
  // workflow steps
  // ------------------------------------------------------------------
  function startPolling() {
    stopPolling();
    S.timer = setInterval(function () {
      if (!S.project || !$("cosmos-mdna-overlay") ||
          $("cosmos-mdna-overlay").classList.contains("hidden")) { stopPolling(); return; }
      if (["analyzing", "in_production"].indexOf(S.project.status) === -1) { stopPolling(); return; }
      refresh().then(function (project) {
        if (project.status === "in_production") maybeOfferEvaluation(project);
      }).catch(stopPolling);
    }, 4000);
  }
  function stopPolling() {
    if (S.timer) { clearInterval(S.timer); S.timer = null; }
  }

  function maybeOfferEvaluation(project) {
    var job = (project.production_jobs || []).slice(-1)[0] || {};
    if (job.status !== "complete") return;
    once("evaluate", function () {
      // Auto-evaluate the completed render once (the learning loop's entry).
      return api("/motion/" + project.id + "/evaluate", { method: "POST", body: {} })
        .then(function (evaluation) {
          S.project = evaluation;
          render();
        }).catch(function () { /* evaluation needs a completed media; retry later */ });
    });
  }

  function statusPill(status) {
    var tone = "idle";
    if (status === "failed") tone = "error";
    else if (["in_production", "analyzing"].indexOf(status) !== -1) tone = "running";
    else if (["compiled", "evaluated"].indexOf(status) !== -1) tone = "ok";
    return '<span class="cosmos-mdna-pill is-' + tone + '">' + esc(status || "intake") + "</span>";
  }

  function referenceBlock(project) {
    var ref = project.reference || {};
    return '<div class="cosmos-mdna-card"><h4>Reference</h4>' +
      '<p class="cosmos-mdna-meta">' + esc(ref.source_platform || "local upload") +
      " · " + esc(ref.duration ? ref.duration + "s" : "?") + " · " + esc(ref.aspect_ratio || "?") +
      (ref.has_audio === false ? " · silent" : "") + "</p></div>";
  }

  function deconstructionBlock(project) {
    var d = project.deconstruction || {};
    if (!d) return "";
    var timeline = (d.timeline || []).map(function (action, index) {
      return "<li><strong>" + esc(action.start || 0) + "–" + esc(action.end || 0) + "s</strong> " +
        esc(action.action) + ' <em class="cosmos-mdna-intent">(' + esc(action.intent || "?") +
        ", confidence " + esc(action.confidence != null ? action.confidence : "?") + ")</em></li>";
    }).join("");
    var accessories = (d.accessories || []).map(function (item) {
      return "<li>" + esc(item.type) + " — " + esc(item.appearance) + " (" + esc(item.handling) +
        ", confidence " + esc(item.confidence != null ? item.confidence : "?") + ")</li>";
    }).join("");
    return '<div class="cosmos-mdna-card"><h4>Deconstruction ' +
      '<span class="cosmos-mdna-qual">' + esc(d.vision_quality || "pending") +
      " · confidence " + esc(d.confidence != null ? d.confidence : "?") + "</span></h4>" +
      '<p class="cosmos-mdna-meta">' + esc(d.summary || "") + "</p>" +
      '<p class="cosmos-mdna-meta"><strong>Camera:</strong> ' +
      esc([d.camera && d.camera.framing, d.camera && d.camera.movement].filter(Boolean).join(" · ") || "unknown") +
      " · <strong>Setting:</strong> " + esc((d.environment && d.environment.background) || "unknown") + "</p>" +
      (accessories ? '<p class="cosmos-mdna-meta"><strong>Accessories:</strong></p><ul class="cosmos-mdna-list">' + accessories + "</ul>" : "") +
      '<p class="cosmos-mdna-meta"><strong>Movement timeline</strong> (edit detected facts before production if needed):</p>' +
      '<ul class="cosmos-mdna-list">' + (timeline || "<li>none</li>") + "</ul></div>";
  }

  function mappingBlock(project) {
    var rec = S.rec || {};
    var images = [].concat(rec.original_images || [], rec.crafted_images || [])
      .filter(function (img) { return img && img.media_id && (img.status || "complete") !== "failed"; });
    var selected = ((project.mapping || {}).product_media_ids) || [];
    var seen = {};
    var imageBoxes = images.filter(function (img) {
      if (seen[img.media_id]) return false;
      seen[img.media_id] = true;
      return true;
    }).map(function (img) {
      var checked = selected.indexOf(img.media_id) !== -1;
      return '<label class="cosmos-mdna-shotwrap' + (checked ? " is-selected" : "") + '">' +
        '<input type="checkbox" data-mdna-product-media value="' + esc(img.media_id) + '"' +
        (checked ? " checked" : "") + ">" +
        '<img src="' + esc(mediaSrc(img.url || "/api/studio/media/" + img.media_id)) + '" alt="product" loading="lazy"></label>';
    }).join("");
    var characterOptions = ['<option value="">Faceless (no character)</option>']
      .concat(S.characters.map(function (character) {
        var selectedId = (project.mapping || {}).character_id;
        return '<option value="' + esc(character.id) + '"' +
          (selectedId === character.id ? " selected" : "") + ">" +
          esc(character.name) + "</option>";
      })).join("");
    var mapping = project.mapping || {};
    var entries = (mapping.entries || []).map(function (entry, index) {
      return '<li class="cosmos-mdna-maprow">' +
        '<span>' + esc(entry.entity) + (entry.detected ? " <em>(" + esc(entry.detected) + ")</em>" : "") + "</span>" +
        '<select data-mdna-entry-instruction="' + index + '">' +
        ["replace", "preserve", "remove", "introduce"].map(function (mode) {
          return '<option value="' + mode + '"' + (entry.instruction === mode ? " selected" : "") + ">" + mode + "</option>";
        }).join("") + "</select>" +
        '<input type="text" data-mdna-entry-replacement="' + index + '" placeholder="replacement" value="' + esc(entry.replacement || "") + '">' +
        "</li>";
    }).join("");
    return '<div class="cosmos-mdna-card"><h4>Replacement mapping</h4>' +
      '<label class="cosmos-mdna-field"><span>Character</span>' +
      '<select id="cosmos-mdna-character">' + characterOptions + "</select></label>" +
      '<p class="cosmos-mdna-meta">Replacement product images — the source of truth for the promoted product:</p>' +
      '<div class="cosmos-mdna-shots">' + (imageBoxes || '<p class="cosmos-mdna-meta">No product images on this recommendation — craft the product first or map manually below.</p>') + "</div>" +
      '<div class="cosmos-mdna-mapactions">' +
      '<button type="button" class="cosmos-btn" data-mdna-add-entry>Add entity mapping</button>' +
      '<button type="button" class="cosmos-btn" data-mdna-add-detected>From detected accessories</button></div>' +
      (entries ? '<ul class="cosmos-mdna-maplist">' + entries + "</ul>" : "") +
      '<div class="cosmos-mdna-actions"><button type="button" class="cosmos-btn is-primary" data-mdna-save-mapping>Save mapping</button>' +
      '<button type="button" class="cosmos-btn is-primary" data-mdna-translate>Translate actions</button></div></div>';
  }

  function translationBlock(project) {
    var translation = project.translation || {};
    var rows = (translation.actions || []).map(function (action) {
      return "<tr><td>" + esc(action.ref_action) + "</td>" +
        '<td><span class="cosmos-mdna-mode is-' + esc(action.mode) + '">' + esc(action.mode) + "</span></td>" +
        "<td>" + esc(action.replacement_action) +
        (action.note ? '<em class="cosmos-mdna-intent"> ' + esc(action.note) + "</em>" : "") + "</td></tr>";
    }).join("");
    var incompat = (translation.incompatibilities || []).map(function (item) {
      return '<li class="cosmos-mdna-warn"><strong>' + esc(item.ref_action) + "</strong> — " +
        esc(item.reason) + (item.proposal ? " Proposal: " + esc(item.proposal) : "") + "</li>";
    }).join("");
    return '<div class="cosmos-mdna-card"><h4>Semantic action translation <span class="cosmos-mdna-qual">' +
      esc(translation.engine || "?") + " · confidence " + esc(translation.confidence != null ? translation.confidence : "?") + "</span></h4>" +
      '<table class="cosmos-mdna-table"><thead><tr><th>Reference action</th><th>Mode</th><th>Reconstruction</th></tr></thead>' +
      "<tbody>" + rows + "</tbody></table>" +
      (incompat ? '<ul class="cosmos-mdna-list">' + incompat + "</ul>" : "") +
      '<div class="cosmos-mdna-actions"><button type="button" class="cosmos-btn is-primary" data-mdna-compile>Compile package + guardrails</button></div></div>';
  }

  function guardrailPill(name, result) {
    return '<li class="cosmos-mdna-guard is-' + esc(result.status) + '"><strong>' +
      esc(name.replace(/_/g, " ")) + "</strong> " + esc(result.status) + " — " + esc(result.detail) + "</li>";
  }

  function packageBlock(project) {
    var guardrails = project.guardrails || {};
    var pills = Object.keys(guardrails).map(function (name) {
      return guardrailPill(name, guardrails[name]);
    }).join("");
    var approvals = (project.pending_approvals || []).map(function (approval) {
      return '<div class="cosmos-mdna-approval"><p>' + esc(approval.reason) + "</p>" +
        '<div class="cosmos-mdna-actions">' +
        '<button type="button" class="cosmos-btn is-primary" data-mdna-approve="' + esc(approval.kind) + '">Approve</button>' +
        '<button type="button" class="cosmos-btn cosmos-craft-danger" data-mdna-reject="' + esc(approval.kind) + '">Reject</button>' +
        "</div></div>";
    }).join("");
    var limitations = ((project.package || {}).known_limitations || []).map(function (note) {
      return '<li class="cosmos-mdna-warn">' + esc(note) + "</li>";
    }).join("");
    var produceDisabled = (project.pending_approvals || []).length ? " disabled" : "";
    return '<div class="cosmos-mdna-card"><h4>Guardrails <span class="cosmos-mdna-qual">package v' +
      esc((project.package || {}).version) + "</span></h4>" +
      '<ul class="cosmos-mdna-guards">' + pills + "</ul>" +
      (limitations ? '<ul class="cosmos-mdna-list">' + limitations + "</ul>" : "") +
      approvals +
      '<div class="cosmos-mdna-actions">' +
      '<button type="button" class="cosmos-btn is-primary" data-mdna-produce' + produceDisabled + ">Review production</button>" +
      '<button type="button" class="cosmos-btn" data-mdna-feedback>Send feedback</button></div></div>' +
      productionBlock(project);
  }

  function productionBlock(project) {
    var job = (project.production_jobs || []).slice(-1)[0];
    if (!job) return "";
    var state = job.status || "rendering";
    var link = job.media_id
      ? '<video class="cosmos-mdna-video" src="' + esc(mediaSrc("/api/studio/media/" + job.media_id)) + '" controls playsinline></video>'
      : '<p class="cosmos-mdna-meta">Render status: ' + esc(state) +
        (job.error ? " — " + esc(job.error) : "") + "</p>";
    var evaluation = project.evaluation;
    var evaluationHtml = "";
    if (evaluation) {
      var dims = Object.keys(evaluation.dimensions || {}).map(function (name) {
        var entry = evaluation.dimensions[name] || {};
        return '<li class="cosmos-mdna-guard is-' + esc(entry.status || "unavailable") + '"><strong>' +
          esc(name.replace(/_/g, " ")) + "</strong> " + esc(entry.status || "unavailable") +
          (entry.note ? " — " + esc(entry.note) : "") + "</li>";
      }).join("");
      var defects = (evaluation.defects || []).map(function (defect) {
        return '<li class="cosmos-mdna-warn"><strong>' + esc(defect.dimension) + "</strong> (" +
          esc(defect.severity) + ", stage: " + esc(defect.probable_stage) + ") — " +
          esc(defect.observation) + " Fix: " + esc(defect.proposed_fix) + "</li>";
      }).join("");
      evaluationHtml = '<div class="cosmos-mdna-card"><h4>Evaluation <span class="cosmos-mdna-pill is-' +
        (evaluation.verdict === "failed" ? "error" : "ok") + '">' + esc(evaluation.verdict) + "</span></h4>" +
        '<ul class="cosmos-mdna-guards">' + dims + "</ul>" +
        (defects ? '<ul class="cosmos-mdna-list">' + defects + "</ul>" : "") +
        '<div class="cosmos-mdna-actions">' +
        '<button type="button" class="cosmos-btn is-primary" data-mdna-improve>Compile improvement</button>' +
        '<button type="button" class="cosmos-btn" data-mdna-feedback>Send feedback</button></div></div>';
    }
    var versions = (project.versions || []).map(function (version) {
      return "<li>v" + esc(version.version) + " [" + esc(version.kind) + "] " +
        esc(version.status) + " — " + esc(version.note || "") + "</li>";
    }).join("");
    return '<div class="cosmos-mdna-card"><h4>Production</h4>' + link +
      '<div class="cosmos-mdna-actions"><button type="button" class="cosmos-btn" data-mdna-evaluate>Evaluate render</button></div>' +
      (versions ? '<p class="cosmos-mdna-meta"><strong>Versions</strong></p><ul class="cosmos-mdna-list">' + versions + "</ul>" : "") +
      "</div>" + evaluationHtml;
  }

  function productionReviewBlock(payload) {
    var scenes = (payload.scenes || []).map(function (scene, index) {
      return "<li><strong>" + esc(scene.title) + "</strong> (" + esc(scene.duration_hint) +
        "s) — " + esc(scene.description) + "</li>";
    }).join("");
    return '<div class="cosmos-mdna-card"><h4>Production review</h4>' +
      '<p class="cosmos-mdna-meta">' + esc(payload.creative_direction) + "</p>" +
      '<ul class="cosmos-mdna-list">' + scenes + "</ul>" +
      '<p class="cosmos-mdna-meta">' + esc((payload.model_media_ids || []).length) + " character reference(s) · " +
      esc((payload.product_media_ids || []).length) + " product image(s) · " +
      esc(payload.settings && payload.settings.aspect_ratio) + "</p>" +
      '<div class="cosmos-mdna-actions">' +
      '<button type="button" class="cosmos-btn is-primary" data-mdna-produce-confirm>Start production</button>' +
      '<button type="button" class="cosmos-btn" data-mdna-render-workflow>Back</button></div></div>';
  }

  function render() {
    var body = $("cosmos-mdna-body");
    if (!body) return;
    if (!S.project) { body.innerHTML = intakeBlock(); icons(); bindIntake(); return; }
    var project = S.project;
    var html = '<div class="cosmos-mdna-status">' + statusPill(project.status) +
      "<strong>" + esc(project.name || project.id) + "</strong>" +
      (project.reason ? '<span class="cosmos-mdna-error">' + esc(project.reason) + "</span>" : "") + "</div>" +
      referenceBlock(project);
    if (project.status === "analyzing") {
      html += '<p class="cosmos-mdna-note">Deconstructing the reference — extracting keyframes and analysing motion…</p>';
      startPolling();
    } else if (["intake", "failed"].indexOf(project.status) !== -1) {
      html += '<div class="cosmos-mdna-actions"><button type="button" class="cosmos-btn is-primary" data-mdna-analyze>Analyze reference</button></div>';
    } else {
      html += deconstructionBlock(project);
      if (["deconstructed", "mapped"].indexOf(project.status) !== -1) {
        html += mappingBlock(project);
      } else if (["translated", "compiled", "in_production", "evaluated"].indexOf(project.status) !== -1) {
        html += translationBlock(project);
        if (project.status === "translated") {
          // fallthrough — compile button is inside translationBlock
        } else {
          html = html.replace(/data-mdna-compile[^>]*>?/, 'data-mdna-compile hidden>');
          html += packageBlock(project);
        }
      }
    }
    body.innerHTML = html;
    icons();
    bindWorkflow();
  }

  function intakeBlock() {
    var rec = S.rec || {};
    var recImages = [].concat(rec.original_images || [], rec.crafted_images || [])
      .filter(function (img) { return img && img.media_id; }).slice(0, 6);
    var selected = S.formatReference;
    var selectedBlock = "";
    if (selected) {
      var captured = (selected.analysis || {}).quality === "visual" &&
        ((selected.analysis || {}).timeline || []).length;
      selectedBlock =
        '<div class="cosmos-mdna-card"><h4>1 · Reference video — already selected</h4>' +
        '<p class="cosmos-mdna-note">“' + esc(selected.name || "Reference") + "” is this recommendation's selected " +
        "Format Library reference" + (captured ? " with a captured motion timeline" : "") + ". " +
        "Reconstruct it directly — no upload needed.</p>" +
        '<div class="cosmos-mdna-actions">' +
        '<button type="button" class="cosmos-btn is-primary" data-mdna-use-selected>Use this reference</button>' +
        (captured ? "" : '<span class="cosmos-mdna-meta">Its motion timeline is not captured yet — MOTION DNA will analyze it (or use Re-analyze motion on the Format Library card first).</span>') +
        "</div></div>";
    }
    var manualBlock =
      '<div class="cosmos-mdna-card"><h4>' + (selected ? "…or a different reference" : "1 · Reference video") + "</h4>" +
      '<input type="file" id="cosmos-mdna-file" accept="video/*" class="cosmos-mdna-file">' +
      '<label class="cosmos-mdna-field"><span>…or paste a TikTok / YouTube / Facebook link</span>' +
      '<input type="text" id="cosmos-mdna-link" placeholder="https://…"></label>' +
      (S.recId ? '<button type="button" class="cosmos-btn" data-mdna-create>Create reconstruction' +
        (rec.title ? " for “" + esc(rec.title) + "”" : "") + "</button>"
        : '<p class="cosmos-mdna-meta">Open MOTION DNA from a recommendation to map its product and character.</p>') +
      "</div>";
    return selectedBlock + manualBlock +
      (recImages.length ? '<div class="cosmos-mdna-card"><h4>Product images available from the recommendation</h4>' +
        '<div class="cosmos-mdna-shots">' + recImages.map(function (img) {
          return '<img class="cosmos-mdna-shot" src="' + esc(mediaSrc(img.url || "/api/studio/media/" + img.media_id)) + '" alt="product" loading="lazy">';
        }).join("") + "</div></div>" : "");
  }

  function bindIntake() {
    var useSelected = document.querySelector("[data-mdna-use-selected]");
    if (useSelected) {
      useSelected.addEventListener("click", function () {
        if (!S.formatReference) return;
        var ref = S.formatReference;
        renderLoading("Creating the reconstruction from “" + (ref.name || "the selected reference") + "”…");
        api("/motion", { method: "POST", body: {
          source_type: "upload", media_id: ref.media_id,
          recommendation_id: S.recId,
          name: ref.name || "Reconstruction",
        }}).then(function (project) {
          S.project = project;
          // The Format Library already deconstructed this video — import its
          // motion timeline instead of running a second vision pass.
          var analysis = ref.analysis || {};
          if (analysis.quality === "visual" && (analysis.timeline || []).length) {
            return api("/motion/" + project.id + "/import", { method: "POST",
              body: { reference_id: ref.id } });
          }
          return api("/motion/" + project.id + "/analyze", { method: "POST", body: {} });
        }).then(function (project) {
          S.project = project;
          render();
        }).catch(function (err) {
          toast("MOTION DNA: " + (err.message || err));
          render();
        });
      });
    }
    var file = $("cosmos-mdna-file");
    if (file) {
      file.addEventListener("change", function () {
        var picked = file.files && file.files[0];
        if (!picked) return;
        if (picked.size > 25 * 1024 * 1024) { toast("Reference videos are limited to 25 MB — trim the clip."); file.value = ""; return; }
        toast("Uploading reference…");
        uploadFileToMedia(picked).then(function (uploaded) {
          return api("/motion", { method: "POST", body: {
            source_type: "upload", media_id: uploaded.id,
            recommendation_id: S.recId,
            name: String(picked.name || "Reference").replace(/\.[a-z0-9]+$/i, "") || "Reference video",
          }});
        }).then(function (project) {
          S.project = project;
          toast("Reference received — starting deconstruction…");
          return api("/motion/" + project.id + "/analyze", { method: "POST", body: {} });
        }).then(function (project) {
          S.project = project;
          render();
        }).catch(function (err) { toast("MOTION DNA: " + (err.message || err)); });
        file.value = "";
      });
    }
    var create = document.querySelector("[data-mdna-create]");
    if (create) {
      create.addEventListener("click", once.bind(null, "create", function () {
        var link = ($("cosmos-mdna-link") || {}).value || "";
        var body = { recommendation_id: S.recId };
        if (link.trim()) { body.source_type = "link"; body.url = link.trim(); }
        else { throw new Error("Upload a reference video or paste a link first."); }
        return api("/motion", { method: "POST", body: body }).then(function (project) {
          S.project = project;
          return api("/motion/" + project.id + "/analyze", { method: "POST", body: {} });
        }).then(function (project) { S.project = project; render(); });
      }));
    }
  }

  function bindWorkflow() {
    var root = $("cosmos-mdna-body");
    if (!root) return;

    function click(selector, handler) {
      var node = root.querySelector(selector);
      if (node) node.addEventListener("click", handler);
    }

    click("[data-mdna-analyze]", function () {
      save(api("/motion/" + S.project.id + "/analyze", { method: "POST", body: {} }),
        "Deconstruction started…");
    });
    click("[data-mdna-save-mapping]", function () {
      var productIds = Array.prototype.map.call(
        root.querySelectorAll("[data-mdna-product-media]:checked"),
        function (node) { return node.value; });
      var characterId = ($("cosmos-mdna-character") || {}).value || "";
      var entries = collectEntries();
      save(api("/motion/" + S.project.id + "/mapping", { method: "POST", body: {
        subject_mode: characterId ? "character" : "faceless",
        character_id: characterId || undefined,
        product_media_ids: productIds,
        product: {
          name: (S.rec && (S.rec.product || {}).title) || "the product",
          category: (S.rec && (S.rec.product || {}).category) || "product",
        },
        entries: entries,
      }}), "Mapping saved.");
    });
    click("[data-mdna-add-entry]", function () {
      var list = root.querySelector(".cosmos-mdna-maplist");
      if (!list) { list = document.createElement("ul"); list.className = "cosmos-mdna-maplist";
        root.querySelector(".cosmos-mdna-mapactions").after(list); }
      var index = list.children.length;
      var row = document.createElement("li");
      row.className = "cosmos-mdna-maprow";
      row.innerHTML = '<span><input type="text" data-mdna-entry-entity="' + index + '" placeholder="entity (e.g. handbag)"></span>' +
        '<select data-mdna-entry-instruction="' + index + '">' +
        ["replace", "preserve", "remove", "introduce"].map(function (mode) {
          return '<option value="' + mode + '">' + mode + "</option>";
        }).join("") + "</select>" +
        '<input type="text" data-mdna-entry-replacement="' + index + '" placeholder="replacement">';
      list.appendChild(row);
    });
    click("[data-mdna-add-detected]", function () {
      var d = (S.project.deconstruction || {});
      var list = root.querySelector(".cosmos-mdna-maplist");
      if (!list) { list = document.createElement("ul"); list.className = "cosmos-mdna-maplist";
        root.querySelector(".cosmos-mdna-mapactions").after(list); }
      (d.accessories || []).concat([{ type: "clothing", appearance: (d.clothing || {}).category || "garment" }])
        .forEach(function (item, index) {
          if (root.querySelector('[data-mdna-entry-entity="' + index + '"]')) return;
          var row = document.createElement("li");
          row.className = "cosmos-mdna-maprow";
          row.innerHTML = '<span><input type="text" data-mdna-entry-entity="' + index +
            '" value="' + esc(item.type) + '" data-mdna-detected="' + esc(item.appearance || "") + '"></span>' +
            '<select data-mdna-entry-instruction="' + index + '"><option value="replace">replace</option>' +
            '<option value="preserve" selected>preserve</option><option value="remove">remove</option>' +
            '<option value="introduce">introduce</option></select>' +
            '<input type="text" data-mdna-entry-replacement="' + index + '" placeholder="replacement">';
          list.appendChild(row);
        });
    });
    click("[data-mdna-translate]", function () {
      save(api("/motion/" + S.project.id + "/translate", { method: "POST", body: {} }),
        "Actions translated — review the sequence.");
    });
    click("[data-mdna-compile]", function () {
      save(api("/motion/" + S.project.id + "/compile", { method: "POST", body: {} }),
        "Package compiled — guardrails validated.");
    });
    root.querySelectorAll("[data-mdna-approve]").forEach(function (node) {
      node.addEventListener("click", function () {
        save(api("/motion/" + S.project.id + "/approvals", { method: "POST", body: {
          kind: node.getAttribute("data-mdna-approve"), decision: "approved" }}),
          "Approved.");
      });
    });
    root.querySelectorAll("[data-mdna-reject]").forEach(function (node) {
      node.addEventListener("click", function () {
        save(api("/motion/" + S.project.id + "/approvals", { method: "POST", body: {
          kind: node.getAttribute("data-mdna-reject"), decision: "rejected",
          note: "Rejected from the workflow review." }}), "Rejected — adjust the mapping or translation.");
      });
    });
    click("[data-mdna-produce]", function () {
      api("/motion/" + S.project.id + "/production").then(function (payload) {
        S.productionPayload = payload;
        var body = $("cosmos-mdna-body");
        body.innerHTML = productionReviewBlock(payload);
        icons();
        bindWorkflow();
      }).catch(function (err) { toast("MOTION DNA: " + (err.message || err)); });
    });
    click("[data-mdna-produce-confirm]", function () {
      save(api("/motion/" + S.project.id + "/production", { method: "POST",
        body: { confirmed: true } }), "Production started — GENESIS is rendering.");
      startPolling();
    });
    click("[data-mdna-render-workflow]", function () { render(); });
    click("[data-mdna-evaluate]", function () {
      save(api("/motion/" + S.project.id + "/evaluate", { method: "POST", body: {} }),
        "Render evaluated.");
    });
    click("[data-mdna-improve]", function () {
      save(api("/motion/" + S.project.id + "/improve", { method: "POST", body: {} }),
        "Improvement compiled as a new experimental version.");
    });
    click("[data-mdna-feedback]", function () {
      var note = window.prompt("Feedback for this reconstruction (improves the stored skill):");
      if (note == null) return;
      save(api("/motion/" + S.project.id + "/feedback", { method: "POST", body: {
        verdict: "refined", note: note }}), "Feedback recorded — skill version bumped.");
    });
  }

  function collectEntries() {
    var root = $("cosmos-mdna-body");
    var entries = [];
    root.querySelectorAll("[data-mdna-entry-instruction]").forEach(function (select) {
      var index = select.getAttribute("data-mdna-entry-instruction");
      var entityNode = root.querySelector('[data-mdna-entry-entity="' + index + '"]');
      var replacementNode = root.querySelector('[data-mdna-entry-replacement="' + index + '"]');
      var entity = entityNode ? (entityNode.value || entityNode.placeholder) : null;
      if (!entity) return;
      entries.push({
        entity: entity,
        detected: entityNode ? (entityNode.getAttribute("data-mdna-detected") || null) : null,
        instruction: select.value,
        replacement: replacementNode ? replacementNode.value : "",
      });
    });
    return entries;
  }

  // ------------------------------------------------------------------
  // events
  // ------------------------------------------------------------------
  function bind() {
    if (S.initialized || typeof document === "undefined") return;
    S.initialized = true;
    document.addEventListener("click", function (event) {
      var target = event.target.closest("[data-mdna-open]");
      if (target) { open(target.getAttribute("data-mdna-open")); }
    });
  }

  function init() {
    bind();
  }

  return {
    init: init,
    open: open,
    close: close,
  };
});
