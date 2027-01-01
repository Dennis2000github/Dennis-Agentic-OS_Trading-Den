/* =====================================================================
   GENESIS · the COSMOS production dashboard — Overview only.

   GENESIS is a system-level production surface, not a sixth intelligence
   agent. This module renders the single Overview page into the COSMOS host
   (#cosmos-agent) when the GENESIS tab is active:

     · left  — shipped topics: every topic that entered production, shown
               as the actual playable render once complete, using the topic
               thumbnail only as its poster frame, with its title, a Cancel
               button while rendering and a Delete button once rendered
     · right — the publish calendar: the publisher itself. Rendered topics
               are dragged onto a day, the time is configured, and the
               topic is quality-reviewed, approved and scheduled through
               the real backend gates.

   Every count, state and preview comes from the persisted backend records
   (data/cosmos/genesis/* + the Studio media library). Nothing is
   simulated: a render is only "complete" when ffmpeg produced a file, and
   a publication is only "succeeded" when the destination API confirmed a
   remote id.
   ===================================================================== */
(function () {
  "use strict";

  var C = window.CosmosState;
  if (!C) return;

  var S = {
    bound: false,
    token: null,
    loading: false,
    error: null,
    busy: {},
    overview: null,
    engine: null,
    // Division filter: "all" (default, mixed newest first) | "ads" | "youtube"
    divisionFilter: "all",
    // Publish calendar: 0 = this month, -1 = one month back, …
    calOffset: 0,
    dragId: null,
    timer: null,
    mediaState: {},
    repaintDeferred: false
  };

  var RENDER_ACTIVE_STATUSES = ["queued", "preparing", "waiting_media", "assembling"];

  // Refine presets: selecting one appends the angle to the creative
  // direction that production follows (the owner learns the loop).
  var REFINE_PRESETS = [
    "Seasonal angle (Christmas, birthdays, festivals)",
    "Find a cheaper alternative",
    "Better product/topic angle",
    "Aim at a different audience",
    "Stronger viral hook",
    "Tighten to a narrower niche"
  ];

  var WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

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

  function icons() {
    if (window.lucide && window.lucide.createIcons) {
      try { window.lucide.createIcons(); } catch (err) { /* icons are optional */ }
    }
  }

  function toast(message) {
    if (window.Cosmos && window.Cosmos.toast) return window.Cosmos.toast(message);
    if (window.Studio && window.Studio.toast) return window.Studio.toast(message);
    if (window.CosmosDashboard && window.CosmosDashboard.toast) return window.CosmosDashboard.toast(message);
  }

  function fmtWhen(iso) { return C.formatWhen(iso); }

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
    return ensureToken().then(function (token) {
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

  function ensureToken() {
    if (S.token) return Promise.resolve(S.token);
    return fetch("/api/auth/session", { cache: "no-store" }).then(function (response) {
      return response.json();
    }).then(function (data) {
      S.token = (data && data.token) || null;
      return S.token;
    }).catch(function () { return null; });
  }

  function mediaUrl(mediaId) {
    if (!mediaId) return "";
    var base = "/api/studio/media/" + encodeURIComponent(mediaId);
    return S.token ? base + "?token=" + encodeURIComponent(S.token) : base;
  }

  function mediaKey(video) {
    return video.getAttribute("data-media-id") || video.currentSrc || video.src || "";
  }

  function activePlayingVideo() {
    var host = $("cosmos-agent");
    if (!host) return null;
    var videos = host.querySelectorAll("video.genesis-topic-video");
    for (var i = 0; i < videos.length; i += 1) {
      var video = videos[i];
      if (!video.paused && !video.ended && video.readyState >= 2) return video;
    }
    return null;
  }

  function captureMediaState() {
    var host = $("cosmos-agent");
    if (!host) return;
    host.querySelectorAll("video.genesis-topic-video").forEach(function (video) {
      var key = mediaKey(video);
      if (!key) return;
      S.mediaState[key] = {
        currentTime: video.currentTime || 0,
        paused: video.paused,
        muted: video.muted,
        volume: video.volume
      };
    });
  }

  function restoreMediaState() {
    var host = $("cosmos-agent");
    if (!host) return;
    host.querySelectorAll("video.genesis-topic-video").forEach(function (video) {
      var key = mediaKey(video);
      var saved = key && S.mediaState[key];
      if (!saved) return;
      try {
        video.muted = !!saved.muted;
        video.volume = saved.volume;
        if (Math.abs((video.currentTime || 0) - saved.currentTime) > 0.25) {
          video.currentTime = saved.currentTime;
        }
        if (!saved.paused) {
          var playPromise = video.play();
          if (playPromise && playPromise.catch) playPromise.catch(function () { /* autoplay policy */ });
        }
      } catch (err) { /* media metadata may not be ready; native controls still work */ }
    });
  }

  // -----------------------------------------------------------------------
  // Data loading
  // -----------------------------------------------------------------------
  function loadOverview() {
    return api("/api/cosmos/genesis/overview").then(function (data) {
      S.overview = data;
      S.engine = data.engine || S.engine || null;
    });
  }

  function refresh() {
    S.error = null;
    if (!S.overview && !S.loading) S.loading = true;
    return ensureToken().then(function () {
      return loadOverview();
    }).catch(function (err) {
      S.error = err.message || String(err);
    }).then(function () {
      S.loading = false;
      repaint({ deferWhenPlaying: true });
    });
  }

  // -----------------------------------------------------------------------
  // Derived state
  // -----------------------------------------------------------------------
  function activeRenderFor(projectId) {
    var renders = (S.overview && S.overview.renders) || [];
    return renders.filter(function (render) {
      return render.project_id === projectId && RENDER_ACTIVE_STATUSES.indexOf(render.status) !== -1;
    })[0] || null;
  }

  function latestRenderFor(projectId) {
    var renders = (S.overview && S.overview.renders) || [];
    return renders.filter(function (render) { return render.project_id === projectId; })[0] || null;
  }

  function productionItems() {
    // Mix active YouTube drafts (0-70% scripting + thumbnail) and GENESIS
    // production projects (Ads + YouTube, 70-100% / 0-100% rendering),
    // sorted newest on top first.
    var projects = ((S.overview && S.overview.projects) || []).filter(function (project) {
      return project && !project.archived && project.status !== "archived";
    });
    var claimedTopicIds = {};
    projects.forEach(function (project) {
      var src = project.source || {};
      var prov = project.provenance || {};
      if (src.topic_id) claimedTopicIds[src.topic_id] = true;
      if (prov.topic_id) claimedTopicIds[prov.topic_id] = true;
      if (src.kind === "youtube_topic" && src.id) claimedTopicIds[src.id] = true;
    });
    var items = projects.map(function (project) {
      return {
        kind: "project",
        id: project.id,
        division: project.division === "ads" ? "ads" : "youtube",
        title: project.title || "Untitled",
        sortIso: project.updated_iso || project.created_iso || "",
        project: project
      };
    });
    var drafts = (S.overview && S.overview.drafts) || [];
    drafts.forEach(function (draft) {
      if (!draft || !draft.id || claimedTopicIds[draft.id]) return;
      items.push({
        kind: "draft",
        id: draft.id,
        division: draft.division === "ads" ? "ads" : "youtube",
        title: draft.title || "Untitled",
        sortIso: draft.updated_iso || draft.created_iso || "",
        draft: draft
      });
    });
    items.sort(function (a, b) {
      return String(b.sortIso || "").localeCompare(String(a.sortIso || ""));
    });
    return items;
  }

  function combinedProgressForProject(project, activeRender, latestRender) {
    var isYoutube = project.division !== "ads";
    if (activeRender) {
      var pct = Math.max(0, Math.min(100, Number(activeRender.progress_percent || 0)));
      var detail = String(activeRender.detail || "").trim();
      return {
        active: true,
        percent: pct,
        label: detail || "Rendering",
        error: false
      };
    }
    // No active render exists: never invent an active "Rendering 70%"
    // state. Report the real terminal or idle state of the project/render.
    var latestPct = latestRender
      ? Math.max(0, Math.min(100, Number(latestRender.progress_percent || 0)))
      : 0;
    if ((latestRender && latestRender.status === "cancelled") || project.status === "cancelled") {
      return {
        active: false,
        cancelled: true,
        percent: latestPct,
        label: "Render cancelled",
        error: false
      };
    }
    if (project.media_available === false) {
      return { active: false, percent: latestPct, label: "Rendered file unavailable", error: true };
    }
    if (projectRendered(project)) {
      return { active: false, percent: 100, label: "Complete 100%", error: false, done: true };
    }
    if (latestRender && latestRender.status === "failed") {
      var msg = (latestRender.error && (latestRender.error.message || latestRender.error.code)) || "Render failed";
      return { active: false, percent: latestPct, label: msg, error: true };
    }
    if (project.status === "failed") {
      return { active: false, percent: latestPct, label: "Render failed", error: true };
    }
    return {
      active: false,
      percent: latestPct,
      label: latestRender
        ? ("Render " + String(latestRender.status || "idle"))
        : (isYoutube ? "Waiting for render" : "Not rendering"),
      error: false
    };
  }

  function thumbnailId(project) {
    // The topic's exact thumbnail: the owner-picked publishing image wins,
    // then the design thumbnail generated with the topic, then the raw url.
    var metadata = project.publishing_metadata || {};
    var provenance = project.provenance || {};
    return metadata.thumbnail_media_id || provenance.thumbnail_media_id || project.thumbnail_media_id || null;
  }

  function projectRendered(project) {
    return !!project.media_id && project.media_available !== false && !activeRenderFor(project.id);
  }

  function publicationsByDay(year, month) {
    // month: 0-based. Returns { "YYYY-MM-DD": [publication, …] }.
    var map = {};
    var publications = (S.overview && S.overview.publications) || [];
    publications.forEach(function (publication) {
      var iso = publication.status === "scheduled" ? (publication.scheduled_iso || "")
        : publication.status === "succeeded" ? (publication.published_iso || "")
        : (publication.created_iso || "");
      if (!iso) return;
      var date = new Date(iso);
      if (isNaN(date.getTime())) return;
      if (date.getFullYear() !== year || date.getMonth() !== month) return;
      var key = date.getFullYear() + "-" + String(date.getMonth() + 1).padStart(2, "0") + "-" + String(date.getDate()).padStart(2, "0");
      (map[key] = map[key] || []).push(publication);
    });
    return map;
  }

  // -----------------------------------------------------------------------
  // Rendering
  // -----------------------------------------------------------------------
  function render(host) {
    // A background COSMOS re-render must not destroy a video the owner is
    // actively watching. Defer the DOM replacement until pause/end; explicit
    // Genesis interactions call repaint() directly and preserve playback state.
    if (activePlayingVideo() && host.querySelector(".genesis-overview-grid")) {
      S.repaintDeferred = true;
      if (!S.bound) bind(host);
      return;
    }
    captureMediaState();
    host.innerHTML = shell();
    icons();
    restoreMediaState();
    if (!S.bound) bind(host);
    if (!S.overview && !S.loading) refresh();
  }

  function isActiveView() {
    // GENESIS and the intelligence dashboards share one DOM host. A delayed
    // GENESIS request must never repaint that host after the owner switches
    // back to Andromeda (or another intelligence tab).
    return !window.Cosmos || !window.Cosmos.state ||
      window.Cosmos.state().activeAgent === C.GENESIS_ID;
  }

  function repaint(options) {
    options = options || {};
    if (!isActiveView()) return;
    var host = $("cosmos-agent");
    if (!host) return;
    if (options.deferWhenPlaying && activePlayingVideo()) {
      S.repaintDeferred = true;
      return;
    }
    S.repaintDeferred = false;
    captureMediaState();
    host.innerHTML = shell();
    icons();
    restoreMediaState();
  }

  function shell() {
    var counts = (S.overview && S.overview.counts) || {};
    return [
      '<header class="genesis-head">',
      '  <div class="genesis-identity">',
      '    <span class="genesis-mark"><i data-lucide="orbit"></i></span>',
      '    <div class="genesis-name">GENESIS <span>Production</span></div>',
      "  </div>",
      '  <div class="genesis-head-stats">',
      '    <span><b>' + esc((counts.projects && counts.projects.in_production) || 0) + "</b> in production</span>",
      '    <span><b>' + esc((counts.renders && counts.renders.active) || 0) + "</b> rendering</span>",
      '    <span><b>' + esc((counts.projects && counts.projects.awaiting_approval) || 0) + "</b> awaiting approval</span>",
      '    <span><b>' + esc((counts.publications && counts.publications.succeeded) || 0) + "</b> published</span>",
      "  </div>",
      "</header>",
      readinessChip(),
      S.error ? '<div class="cosmos-alert is-error"><i data-lucide="triangle-alert"></i><div><p>' + esc(S.error) + "</p></div></div>" : "",
      S.loading && !S.overview
        ? '<div class="cosmos-loading"><span class="cosmos-spinner"></span><b>Loading production state…</b></div>'
        : '<div class="genesis-overview-grid">' + topicsPanel() + calendarPanel() + "</div>"
    ].join("\n");
  }

  function readinessChip() {
    // One compact line — the long readiness explanations are gone.
    return '<div class="genesis-engine ' + (S.engine && S.engine.available ? "is-ok" : "is-warn") + '">' +
      '<i data-lucide="' + (S.engine && S.engine.available ? "film" : "triangle-alert") + '"></i><div><b>' +
      (S.engine && S.engine.available ? "FFmpeg ready" : "FFmpeg unavailable") +
      "</b></div></div>";
  }

  // -- Left: shipped topics & videos (Ads + YouTube, mixed newest first) ---
  function topicsPanel() {
    var allItems = productionItems();
    var adsCount = allItems.filter(function (it) { return it.division === "ads"; }).length;
    var ytCount = allItems.filter(function (it) { return it.division === "youtube"; }).length;
    var filter = S.divisionFilter || "all";
    var visible = filter === "all"
      ? allItems
      : allItems.filter(function (it) { return it.division === filter; });
    return [
      '<div class="genesis-overview-left">',
      '  <section class="genesis-panel genesis-topics-panel">',
      '    <div class="genesis-topics-head">',
      '      <h3>Production videos <span class="genesis-count">' + esc(visible.length) + "</span></h3>",
      '      <div class="genesis-chips" role="tablist" aria-label="Filter by division">',
      '        <button type="button" class="genesis-chip' + (filter === "all" ? " is-active" : "") + '" data-cg-div="all">All (' + esc(allItems.length) + ")</button>",
      '        <button type="button" class="genesis-chip' + (filter === "ads" ? " is-active" : "") + '" data-cg-div="ads">Ads (' + esc(adsCount) + ")</button>",
      '        <button type="button" class="genesis-chip' + (filter === "youtube" ? " is-active" : "") + '" data-cg-div="youtube">YouTube (' + esc(ytCount) + ")</button>",
      "      </div>",
      "    </div>",
      visible.length
        ? '<div class="genesis-topic-list">' + visible.map(renderProductionCard).join("") + "</div>"
        : '<p class="genesis-overview-empty">No videos in this division yet.</p>',
      "  </section>",
      "</div>"
    ].join("\n");
  }

  function renderProductionCard(item) {
    if (item.kind === "draft") return draftCard(item.draft);
    return topicCard(item.project);
  }

  function draftCard(draft) {
    var prog = draft.progress || {};
    var pct = Math.max(0, Math.min(70, Number(prog.percent || 0)));
    var isErr = !!prog.error;
    var status = (draft.script_generation && draft.script_generation.status) || "queued";
    var active = !isErr && (status === "queued" || status === "running");
    var isShort = draft.format === "shorts";
    var frame = draft.thumbnail_url
      ? '<img class="genesis-topic-thumb" src="' + attr(draft.thumbnail_url + (S.token && draft.thumbnail_url.indexOf("token=") === -1 ? "?token=" + encodeURIComponent(S.token) : "")) + '" alt="' + esc(draft.title || "topic") + ' thumbnail">'
      : '<span class="genesis-topic-placeholder">' + esc(String(draft.title || "?").trim().charAt(0).toUpperCase()) + "</span>";
    var divBadge = '<span class="genesis-division is-youtube">YouTube</span>' +
      (isShort ? '<span class="genesis-division is-short">Short</span>' : "");
    var liveText = isErr ? "Failed" : ("Scripting " + pct + "%");
    return [
      '<article class="genesis-topic-card' + (active ? " is-rendering" : "") + '" data-cg-draft="' + attr(draft.id) + '">',
      '  <div class="genesis-topic-frame">' + frame +
        '<div class="genesis-topic-progress"><span style="width:' + esc(pct) + '%"></span></div>' +
        '<span class="genesis-topic-live' + (isErr ? " is-error" : "") + '">' + esc(liveText) + "</span>" +
        "</div>",
      '  <div class="genesis-topic-badges">' + divBadge +
        (draft.duration_sec && isShort ? '<span class="genesis-topic-dur">' + esc(draft.duration_sec) + "s</span>"
          : (draft.duration_min ? '<span class="genesis-topic-dur">' + esc(draft.duration_min) + "m</span>" : "")) +
        "</div>",
      '  <div class="genesis-topic-title">' + esc(draft.title || "Untitled") + "</div>",
      '  <div class="genesis-progress' + (isErr ? " is-error" : "") + '">',
      '    <div class="genesis-progress-track"><i style="width:' + esc(pct) + '%"></i></div>',
      '    <span class="genesis-progress-label">' + esc(prog.detail || ("Progress " + pct + "%")) + "</span>",
      "  </div>",
      "</article>"
    ].join("\n");
  }

  function topicCard(project) {
    var rendering = activeRenderFor(project.id);
    var rendered = projectRendered(project);
    var thumbId = thumbnailId(project);
    var latest = latestRenderFor(project.id);
    var prog = combinedProgressForProject(project, rendering, latest);
    var division = project.division === "ads" ? "ads" : "youtube";
    var src = project.source || {};
    var snap = src.config_snapshot || {};
    var isShort = division === "youtube" && (src.format === "shorts" || snap.format === "shorts" || ((project.settings || {}).aspect_ratio === "9:16"));
    var classes = "genesis-topic-card" + (prog.active ? " is-rendering" : "") +
      (rendered ? " is-rendered" : "") + (prog.cancelled ? " is-cancelled" : "");
    var frame;
    var mediaUnavailable = !!project.media_id && project.media_available === false;
    if (rendered && project.media_id) {
      // Completed production must expose the actual rendered asset. The
      // topic thumbnail is only the poster frame; it must never replace a
      // playable render in the production view.
      var poster = thumbId ? ' poster="' + attr(mediaUrl(thumbId)) + '"' : "";
      frame = '<video class="genesis-topic-video" data-media-id="' + attr(project.media_id) +
        '" src="' + attr(mediaUrl(project.media_id)) + '"' + poster +
        ' controls preload="metadata" playsinline draggable="false" aria-label="' + esc(project.title || "Rendered video") + '"></video>';
    } else if (mediaUnavailable) {
      frame = '<span class="genesis-topic-placeholder is-error" aria-label="Rendered video unavailable">!</span>';
    } else if (thumbId) {
      frame = '<img class="genesis-topic-thumb" src="' + attr(mediaUrl(thumbId)) + '" alt="' + esc(project.title || "topic") + ' thumbnail">';
    } else {
      frame = '<span class="genesis-topic-placeholder">' + esc(String(project.title || "?").trim().charAt(0).toUpperCase()) + "</span>";
    }
    var divBadge = '<span class="genesis-division is-' + attr(division) + '">' + (division === "ads" ? "Ads" : "YouTube") + "</span>" +
      (isShort ? '<span class="genesis-division is-short">Short</span>' : "");
    var progressBar = '<div class="genesis-topic-progress"><span style="width:' + esc(prog.percent) + '%"></span></div>';
    return [
      '<article class="' + classes + '" data-cg-topic="' + attr(project.id) + '"' +
        (rendered ? ' draggable="true" data-cg-drag="1" title="Drag onto a calendar day to schedule publishing"' : "") + ">",
      '  <div class="genesis-topic-frame">' + frame + progressBar +
        (prog.active
          ? '<span class="genesis-topic-live">Rendering ' + esc(prog.percent) + "%</span>"
          : (rendered
            ? '<span class="genesis-topic-live is-done">100% Ready</span>'
            : (prog.cancelled
              ? '<span class="genesis-topic-live is-cancelled">Cancelled</span>'
              : (prog.error ? '<span class="genesis-topic-live is-error">Failed</span>' : "")))) +
        "</div>",
      '  <div class="genesis-topic-badges">' + divBadge + "</div>",
      '  <div class="genesis-topic-title">' + esc(project.title || "Untitled") + "</div>",
      '  <div class="genesis-progress' + (prog.done ? " is-done" : (prog.error ? " is-error" : "")) + '">',
      '    <div class="genesis-progress-track"><i style="width:' + esc(prog.percent) + '%"></i></div>',
      '    <span class="genesis-progress-label">' + esc(prog.label) + " (" + esc(prog.percent) + "%)</span>",
      "  </div>",
      '  <div class="genesis-topic-actions">',
      rendering
        ? '    <button type="button" class="cosmos-btn is-ghost" data-cg-cancel="' + attr(rendering.id) + '">Cancel</button>'
        : '    <button type="button" class="cosmos-btn ' + (mediaUnavailable ? "is-primary" : "is-ghost") +
          '" data-cg-render="' + attr(project.id) + '">' +
          ((rendered || mediaUnavailable) ? "Render again" : "Render") + "</button>",
      !rendering
        ? '    <button type="button" class="cosmos-btn is-danger is-ghost" data-cg-delete="' + attr(project.id) + '">Delete</button>'
        : "",
      '    <button type="button" class="cosmos-btn is-ghost" data-cg-refine="' + attr(project.id) + '">Refine</button>',
      "  </div>",
      "</article>"
    ].filter(Boolean).join("\n");
  }

  // -- Right: the publish calendar -----------------------------------------
  function calendarPanel() {
    var anchor = calendarAnchor();
    var year = anchor.getFullYear();
    var month = anchor.getMonth();
    var monthLabel = anchor.toLocaleDateString(undefined, { month: "long", year: "numeric" });
    var byDay = publicationsByDay(year, month);
    var today = new Date();
    // Monday-first grid covering the weeks the month spans.
    var first = new Date(year, month, 1);
    var lead = (first.getDay() + 6) % 7; // days since Monday
    var gridStart = new Date(year, month, 1 - lead);
    var cells = [];
    for (var i = 0; i < 42; i++) {
      var day = new Date(gridStart.getFullYear(), gridStart.getMonth(), gridStart.getDate() + i);
      var key = day.getFullYear() + "-" + String(day.getMonth() + 1).padStart(2, "0") + "-" + String(day.getDate()).padStart(2, "0");
      var other = day.getMonth() !== month ? " is-other" : "";
      var isToday = day.getFullYear() === today.getFullYear() && day.getMonth() === today.getMonth() && day.getDate() === today.getDate();
      var events = (byDay[key] || []).map(function (publication) {
        var tone = publication.status === "scheduled" ? " is-scheduled"
          : publication.status === "succeeded" ? " is-succeeded" : " is-publishing";
        var time = publication.status === "scheduled" && publication.scheduled_iso
          ? new Date(publication.scheduled_iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })
          : "";
        return '<button type="button" class="genesis-cal-event' + tone + '" data-cg-event="' + attr(publication.id) + '">' +
          '<b>' + esc((publication.metadata && publication.metadata.title) || "Publication") + "</b>" +
          (time ? "<span>" + esc(time) + "</span>" : "") +
          "</button>";
      }).join("");
      cells.push(
        '<div class="genesis-cal-day' + other + (isToday ? " is-today" : "") + '" data-cg-day="' + attr(key) + '">' +
        '  <span class="genesis-cal-daynum">' + esc(day.getDate()) + "</span>" +
        '  <div class="genesis-cal-events">' + events + "</div>" +
        "</div>"
      );
    }
    return [
      '<div class="genesis-overview-right">',
      '  <section class="genesis-panel genesis-calendar-panel">',
      '    <div class="genesis-cal-head">',
      '      <h3>Publish calendar</h3>',
      '      <div class="genesis-cal-nav">',
      '        <button type="button" class="cosmos-btn is-icon" data-cg-cal="-1" aria-label="Previous month"><i data-lucide="chevron-left"></i></button>',
      '        <span class="genesis-cal-month">' + esc(monthLabel) + "</span>",
      '        <button type="button" class="cosmos-btn is-icon" data-cg-cal="1" aria-label="Next month"><i data-lucide="chevron-right"></i></button>',
      "      </div>",
      "    </div>",
      '    <div class="genesis-cal-weekdays">' + WEEKDAYS.map(function (day) { return "<span>" + esc(day) + "</span>"; }).join("") + "</div>",
      '    <div class="genesis-cal-grid">' + cells.join("") + "</div>",
      "  </section>",
      "</div>"
    ].join("\n");
  }

  function calendarAnchor() {
    var now = new Date();
    return new Date(now.getFullYear(), now.getMonth() + S.calOffset, 1);
  }

  // -----------------------------------------------------------------------
  // Actions
  // -----------------------------------------------------------------------
  function deleteProject(projectId) {
    var key = "delete|" + projectId;
    if (S.busy[key]) return;
    S.busy[key] = true;
    api("/api/cosmos/genesis/projects/" + encodeURIComponent(projectId), { method: "DELETE" })
      .then(function () {
        S.busy[key] = false;
        toast("Topic deleted.");
        return refresh();
      })
      .catch(function (err) {
        S.busy[key] = false;
        S.error = err.message || String(err);
        repaint();
      });
  }

  function cancelRender(renderId) {
    var key = "cancel|" + renderId;
    if (S.busy[key]) return;
    S.busy[key] = true;
    api("/api/cosmos/genesis/renders/" + encodeURIComponent(renderId) + "/cancel", { method: "POST" })
      .then(function () {
        S.busy[key] = false;
        toast("Render cancelled.");
        return refresh();
      })
      .catch(function (err) {
        S.busy[key] = false;
        S.error = err.message || String(err);
        repaint();
      });
  }

  function renderProject(projectId) {
    var key = "render|" + projectId;
    if (S.busy[key]) return;
    S.busy[key] = true;
    api("/api/cosmos/genesis/projects/" + encodeURIComponent(projectId) + "/render", { method: "POST" })
      .then(function () {
        S.busy[key] = false;
        toast("Render queued.");
        return refresh();
      })
      .catch(function (err) {
        S.busy[key] = false;
        S.error = err.message || String(err);
        repaint();
      });
  }

  function openRefineModal(projectId) {
    var project = ((S.overview && S.overview.projects) || []).filter(function (p) { return p.id === projectId; })[0];
    if (!project) return;
    var presets = '<div class="genesis-refine-presets">' + REFINE_PRESETS.map(function (preset, index) {
      return '<label class="cosmos-check"><input type="checkbox" data-cg-preset="' + attr(index) + '"> ' + esc(preset) + "</label>";
    }).join("") + "</div>";
    var body = presets +
      '<label class="cosmos-field"><span>Title</span><input data-cg-field="title" value="' + attr(project.title || "") + '"></label>' +
      '<label class="cosmos-field"><span>Description</span><textarea data-cg-field="description" rows="3">' + esc(project.description || "") + "</textarea></label>" +
      '<label class="cosmos-field"><span>Creative direction</span><textarea data-cg-field="creative_direction" rows="3" placeholder="Visual style, pacing, do/don\'t…">' + esc(project.creative_direction || "") + "</textarea></label>";
    openModal("Refine topic", body, "Save", function () {
      var host = $("cosmos-modal");
      var value = function (name) {
        var el = host.querySelector('[data-cg-field="' + name + '"]');
        return el ? el.value.trim() : "";
      };
      var patch = {};
      if (value("title") && value("title") !== project.title) patch.title = value("title");
      if (value("description") !== (project.description || "")) patch.description = value("description");
      var direction = value("creative_direction");
      host.querySelectorAll("[data-cg-preset]").forEach(function (input) {
        if (input.checked) {
          var preset = REFINE_PRESETS[Number(input.getAttribute("data-cg-preset"))];
          if (preset && direction.indexOf(preset) === -1) direction = (direction ? direction + "\n" : "") + preset;
        }
      });
      if (direction !== (project.creative_direction || "")) patch.creative_direction = direction;
      if (!Object.keys(patch).length) return Promise.resolve();
      return api("/api/cosmos/genesis/projects/" + encodeURIComponent(projectId), { method: "PATCH", body: patch })
        .then(function () {
          toast("Topic refined.");
          return refresh();
        });
    });
  }

  // -- Drag & drop publishing ---------------------------------------------
  function openScheduleModal(projectId, dayKey) {
    var project = ((S.overview && S.overview.projects) || []).filter(function (p) { return p.id === projectId; })[0];
    if (!project) return;
    var body =
      '<p class="cosmos-modal-note"><b>' + esc(project.title || "Untitled") + "</b> → " + esc(dayKey) +
      ". The topic runs quality review and owner approval, then uploads at the configured time.</p>" +
      '<label class="cosmos-field"><span>Time</span><input type="time" data-cg-field="time" value="15:00"></label>';
    openModal("Schedule publish", body, "Schedule", function () {
      var host = $("cosmos-modal");
      var timeEl = host.querySelector('[data-cg-field="time"]');
      var time = (timeEl && timeEl.value) || "15:00";
      // Local wall-clock → UTC ISO: the backend treats naive timestamps as UTC.
      var when = new Date(dayKey + "T" + time + ":00");
      if (isNaN(when.getTime())) throw new Error("Invalid time.");
      if (when.getTime() <= Date.now()) throw new Error("That time is already in the past.");
      return schedulePublish(projectId, when.toISOString());
    });
  }

  function schedulePublish(projectId, scheduleIso) {
    // The calendar is the publisher: chain quality review → owner approval →
    // scheduled publish, skipping the steps the project already satisfies.
    var project = ((S.overview && S.overview.projects) || []).filter(function (p) { return p.id === projectId; })[0];
    if (!project) return Promise.resolve();
    var review = project.quality_review || {};
    var reviewFresh = review.verdict !== "fail" && review.media_id && review.media_id === project.media_id;
    var approved = project.approval && project.approval.approved && reviewFresh;
    var chain = approved ? Promise.resolve()
      : api("/api/cosmos/genesis/projects/" + encodeURIComponent(projectId) + "/quality-review", { method: "POST" })
        .then(function (data) {
          var verdict = (data && data.review && data.review.verdict) || "fail";
          if (verdict === "fail") {
            throw new Error("Quality review failed — fix the issues before scheduling.");
          }
          return api("/api/cosmos/genesis/projects/" + encodeURIComponent(projectId) + "/approval", {
            method: "POST",
            body: { approved: true, note: "Scheduled from the publish calendar." }
          });
        });
    return chain.then(function () {
      return api("/api/cosmos/genesis/projects/" + encodeURIComponent(projectId) + "/publish", {
        method: "POST",
        body: {
          destination: "youtube",
          approved: true,
          approval_note: "Scheduled from the publish calendar.",
          schedule_at: scheduleIso,
          metadata: { title: project.title || "Untitled" }
        }
      });
    }).then(function () {
      toast("Scheduled for " + new Date(scheduleIso).toLocaleString() + ".");
      return refresh();
    }).catch(function (err) {
      throw err;
    });
  }

  function openEventModal(publicationId) {
    var publication = ((S.overview && S.overview.publications) || []).filter(function (p) { return p.id === publicationId; })[0];
    if (!publication) return;
    var when = publication.scheduled_iso
      ? "Scheduled " + new Date(publication.scheduled_iso).toLocaleString()
      : publication.published_iso
        ? "Published " + new Date(publication.published_iso).toLocaleString()
        : "Created " + fmtWhen(publication.created_iso);
    var extra = publication.remote_url
      ? '<p><a href="' + attr(publication.remote_url) + '" target="_blank" rel="noopener">Open on YouTube</a></p>'
      : (publication.error ? '<p class="cosmos-error">' + esc(publication.error.message || publication.error.code || "Failed") + "</p>" : "");
    var cancelAction = publication.status === "scheduled"
      ? '<button type="button" class="cosmos-btn is-danger is-ghost" data-cg-cancel-pub="' + attr(publication.id) + '">Cancel schedule</button>'
      : "";
    openModal("Publication", "<p>" + esc(when) + "</p>" + extra, "", null, null, { hideSubmit: true });
    var footer = document.querySelector("#cosmos-modal .cosmos-modal-actions, #cosmos-modal-footer");
    if (footer && cancelAction) footer.insertAdjacentHTML("afterbegin", cancelAction);
  }

  function cancelPublication(publicationId) {
    return api("/api/cosmos/genesis/publications/" + encodeURIComponent(publicationId) + "/cancel", { method: "POST" })
      .then(function () {
        if (window.Cosmos && window.Cosmos.closeModal) window.Cosmos.closeModal();
        toast("Schedule cancelled.");
        return refresh();
      })
      .catch(function (err) {
        S.error = err.message || String(err);
        repaint();
      });
  }

  // -----------------------------------------------------------------------
  // Modal — the shared COSMOS modal shell (js/cosmosDashboard.js owns the
  // #cosmos-modal markup, submit routing and the #cosmos-modal-error readout)
  // -----------------------------------------------------------------------
  function openModal(title, bodyHtml, submitLabel, onSubmit, tone, opts) {
    if (window.Cosmos && window.Cosmos.openModal) {
      return window.Cosmos.openModal(title, bodyHtml, submitLabel, onSubmit, tone, opts);
    }
    // Fallback if the dashboard module is not loaded.
    var modal = $("cosmos-modal");
    if (!modal) return;
    $("cosmos-modal-title").textContent = title;
    $("cosmos-modal-body").innerHTML = bodyHtml;
    var submit = $("cosmos-modal-submit");
    submit.textContent = submitLabel || "Save";
    submit.className = "cosmos-btn " + (tone === "danger" ? "is-danger" : "is-primary");
    submit.disabled = false;
    submit.style.display = (opts && opts.hideSubmit) ? "none" : "";
    S.modalSubmit = (opts && opts.hideSubmit) ? null : onSubmit;
    var cancel = $("cosmos-modal-cancel");
    if (cancel) cancel.textContent = (opts && opts.hideSubmit) ? "Close" : "Cancel";
    modal.classList.remove("hidden");
    icons();
    var first = modal.querySelector("input, textarea, select");
    if (first) first.focus();
    if (!submit.dataset.genesisBound) {
      submit.dataset.genesisBound = "1";
      submit.addEventListener("click", function () {
        if (!S.modalSubmit) return;
        submit.disabled = true;
        Promise.resolve(S.modalSubmit()).then(function () {
          submit.disabled = false;
          modal.classList.add("hidden");
        }).catch(function (err) {
          submit.disabled = false;
          var errorEl = $("cosmos-modal-error");
          if (errorEl) { errorEl.textContent = err.message || String(err); errorEl.classList.remove("hidden"); }
        });
      });
    }
  }

  // -----------------------------------------------------------------------
  // Events (delegated, bound once)
  // -----------------------------------------------------------------------
  function bind(host) {
    S.bound = true;
    ensureToken();

    host.addEventListener("click", function (event) {
      var button = event.target.closest("button");
      if (!button) return;
      var divFilter = button.getAttribute("data-cg-div");
      if (divFilter) { S.divisionFilter = divFilter; repaint(); return; }
      var cal = button.getAttribute("data-cg-cal");
      if (cal) { S.calOffset += Number(cal); repaint(); return; }
      var deleteId = button.getAttribute("data-cg-delete");
      if (deleteId) { event.preventDefault(); return deleteProject(deleteId); }
      var cancelId = button.getAttribute("data-cg-cancel");
      if (cancelId) { event.preventDefault(); return cancelRender(cancelId); }
      var renderId = button.getAttribute("data-cg-render");
      if (renderId) { event.preventDefault(); return renderProject(renderId); }
      var refineId = button.getAttribute("data-cg-refine");
      if (refineId) { event.preventDefault(); return openRefineModal(refineId); }
      var eventId = button.getAttribute("data-cg-event");
      if (eventId) { event.preventDefault(); return openEventModal(eventId); }
      var cancelPubId = button.getAttribute("data-cg-cancel-pub");
      if (cancelPubId) { event.preventDefault(); return cancelPublication(cancelPubId); }
    });

    // A deferred background refresh is safe to apply once playback stops.
    // Capture-phase listening also catches media events from replaced nodes.
    host.addEventListener("pause", function () {
      if (!S.repaintDeferred || activePlayingVideo()) return;
      window.setTimeout(function () {
        if (S.repaintDeferred && !activePlayingVideo()) repaint();
      }, 0);
    }, true);
    host.addEventListener("ended", function () {
      if (S.repaintDeferred) repaint();
    }, true);

    host.addEventListener("dragstart", function (event) {
      // Native video controls, buttons and form fields must never start the
      // card's calendar drag operation.
      if (event.target.closest && event.target.closest("video, button, a, input, select, textarea")) {
        event.preventDefault();
        return;
      }
      var card = event.target.closest("[data-cg-drag]");
      if (!card) return;
      S.dragId = card.getAttribute("data-cg-topic");
      try { event.dataTransfer.setData("text/plain", S.dragId); } catch (err) { /* IE */ }
      event.dataTransfer.effectAllowed = "copy";
    });
    host.addEventListener("dragend", function () { S.dragId = null; });

    host.addEventListener("dragover", function (event) {
      var day = event.target.closest("[data-cg-day]");
      if (!day || !S.dragId) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "copy";
      day.classList.add("is-drag-over");
    });
    host.addEventListener("dragleave", function (event) {
      var day = event.target.closest("[data-cg-day]");
      if (day) day.classList.remove("is-drag-over");
    });
    host.addEventListener("drop", function (event) {
      var day = event.target.closest("[data-cg-day]");
      if (!day) return;
      event.preventDefault();
      day.classList.remove("is-drag-over");
      var dropped = event.dataTransfer ? event.dataTransfer.getData("text/plain") : "";
      var projectId = S.dragId || dropped;
      S.dragId = null;
      if (!projectId) return;
      openScheduleModal(projectId, day.getAttribute("data-cg-day"));
    });

    // Poll while renders or publications are in flight so the states shown
    // are the real backend states.
    if (!S.timer) {
      S.timer = window.setInterval(function () {
        if (document.hidden) return;
        var data = S.overview;
        if (!data) return;
        var active = (data.renders || []).some(function (render) {
          return RENDER_ACTIVE_STATUSES.indexOf(render.status) !== -1;
        }) || (data.projects || []).some(function (project) {
          if (!project || project.archived || project.status !== "in_production" || project.media_id) return false;
          // Old failed/interrupted projects can remain in_production forever.
          // Only a recently updated project without a render is still live;
          // active renders are covered by the explicit render check above.
          var updatedAt = Number(project.updated_at || 0);
          return !!updatedAt && (Date.now() / 1000 - updatedAt) < 15 * 60;
        }) || (data.publications || []).some(function (publication) {
          return publication.status === "publishing";
        }) || (data.drafts || []).some(function (draft) {
          var st = (draft.script_generation || {}).status;
          return st === "queued" || st === "running";
        });
        if (active) refresh();
      }, 4000);
    }
  }

  // -----------------------------------------------------------------------
  // Public surface
  // -----------------------------------------------------------------------
  window.CosmosGenesis = {
    render: render,
    refresh: refresh,
    state: function () { return S; }
  };
})();
