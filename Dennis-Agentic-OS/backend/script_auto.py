"""Automatic script generation for drafted topics (free-first, no config).

As soon as a topic is drafted into the backlog, the agent generates the full
pre-production package automatically:

* SCRIBE's 16-stage scriptwriting workflow through the FREE-FIRST framework
  router (free models first, automatic switch when one hits its limit, never a
  silent paid fallback);
* the ``youtube-thumbnail-strategist`` skill rules for three thumbnail
  concepts, with the top concept rendered as a real 1280x720 image via the
  free image engines.

Runs happen on one background worker so the drafting request returns
immediately; live progress is persisted on the topic as ``script_generation``
(``queued → running → completed | failed``) and every failure keeps the real
error — nothing is fabricated and no paid model is ever used without an
explicit owner choice in the existing Agent/Model dropdown.

Tests run deterministically via ``synchronous=True``; without the worker
thread (unit tests) queued items simply stay queued and never execute.
"""

from __future__ import annotations

import queue
import threading

from . import cosmos_common as common
from . import youtube_topics as topics

PROVIDER_ID = "scribe"

_QUEUE = queue.Queue()
_WORKER = None
_WORKER_LOCK = threading.Lock()
_CURRENT = None
_BOOT_EPOCH = common.now()


def _set_status(channel_id, topic_id, patch):
    try:
        topics.set_script_generation(channel_id, topic_id, patch)
    except Exception:
        pass  # status surfacing must never break the workflow itself


def recover_stale():
    """Heal entries left queued/running by a previous app process."""
    stale = topics.stale_script_generations(before_epoch=_BOOT_EPOCH)
    for row in stale:
        _set_status(row["channel_id"], row["topic_id"], {
            "status": "failed",
            "error": "interrupted by app restart — enqueue the topic again",
            "failed_iso": common.iso(),
        })


def ensure_worker():
    """Start the background worker once (called at app startup)."""
    global _WORKER
    with _WORKER_LOCK:
        if _WORKER and _WORKER.is_alive():
            return _WORKER
        recover_stale()
        _WORKER = threading.Thread(target=_worker_loop, name="dennis-script-auto", daemon=True)
        _WORKER.start()
        return _WORKER


def worker_running():
    return bool(_WORKER and _WORKER.is_alive())


def _worker_loop():
    while True:
        item = _QUEUE.get()
        if not item:
            continue
        global _CURRENT
        _CURRENT = item
        try:
            _run_item(item)
        finally:
            _CURRENT = None
            _QUEUE.task_done()


def _run_item(item):
    from . import youtube_script_projects

    topic_id = item["topic_id"]
    channel_id = item["channel_id"]
    style_skill_id = None
    try:
        topic = topics.get_topic(channel_id, topic_id)
        style_skill_id = topic.get("style_skill_id") or None
    except Exception:
        topic = None  # style falls back to the profile default
    _set_status(channel_id, topic_id, {
        "status": "running",
        "started_iso": common.iso(),
        "provider": PROVIDER_ID,
        # Real SCRIBE stage progress (stages_done/stages_total), written by
        # the workflow hook below — no synthetic percentages.
        "progress": {"stages_done": 0, "stages_total": 0, "percent": 5},
    })

    def _progress(stage_id, stages_done, stages_total):
        total = int(stages_total or 0)
        done = int(stages_done or 0)
        percent = 10 + int(60 * done / total) if total else 10
        _set_status(channel_id, topic_id, {
            "progress": {
                "stage_id": stage_id,
                "stages_done": done,
                "stages_total": total,
                "percent": max(10, min(70, percent)),
            },
        })

    def _thumbnail_ready(strategy):
        img = (strategy or {}).get("thumbnail_image") or {}
        _set_status(channel_id, topic_id, {
            "thumbnail_status": img.get("status"),
            "thumbnail_url": img.get("url"),
            "progress": {"stage_id": "thumbnail", "stages_done": 1, "stages_total": 16, "percent": 10},
        })

    try:
        result = youtube_script_projects.generate_script_project(
            topic_id, PROVIDER_ID, channel_id=channel_id,
            style_skill_id=style_skill_id,
            target_duration_min=(topic or {}).get("target_duration_min"),
            target_duration_sec=(topic or {}).get("target_duration_sec"),
            target_format=(topic or {}).get("format"),
            thumbnail_mode=(topic or {}).get("thumbnail_mode"),
            progress_hook=_progress,
            thumbnail_hook=_thumbnail_ready,
        )
        script = result.get("script") or {}
        strategy = result.get("thumbnail_strategy") or {}
        # The finished package is shifted straight into the GENESIS production
        # queue with its generated thumbnail and starts rendering automatically.
        genesis_project_id = None
        render_id = None
        handoff_error = None
        try:
            from . import genesis
            from . import genesis_render

            project = genesis.create_project({
                "source_kind": "youtube_topic",
                "source_id": topic_id,
                "channel_id": channel_id,
                "auto_started": True,
            })
            genesis_project_id = project.get("id")
            avail = genesis_render.availability()
            scenes = project.get("scenes") or []
            ready_to_render = bool(avail.get("available")) and (
                bool(avail.get("runner")) or all(s.get("media_id") for s in scenes)
            )
            if ready_to_render:
                try:
                    render = genesis_render.create_render(project)
                    render_id = render.get("id")
                except Exception:
                    pass  # render errors surface on the project/render record
        except Exception as exc:
            # Handoff problems never undo the completed script; they surface
            # on the topic so the owner can start production manually.
            handoff_error = str(getattr(exc, "message", None) or exc)[:300]
        _set_status(channel_id, topic_id, {
            "status": "completed",
            "completed_iso": common.iso(),
            "script_id": script.get("id"),
            "project_id": (result.get("project") or {}).get("id"),
            "genesis_project_id": genesis_project_id,
            "render_id": render_id,
            "handoff_error": handoff_error,
            "model": ((script.get("generation") or {}).get("model")),
            "style_skill_id": ((script.get("generation") or {}).get("style_skill_id")),
            "thumbnail_status": (strategy.get("thumbnail_image") or {}).get("status"),
            "thumbnail_url": (strategy.get("thumbnail_image") or {}).get("url"),
            "progress": {"stages_done": None, "stages_total": None, "percent": 70},
            "error": None,
        })
    except Exception as exc:
        code = getattr(exc, "code", None) or "script_generation_failed"
        message = str(getattr(exc, "message", None) or exc)[:500]
        _set_status(channel_id, topic_id, {
            "status": "failed",
            "failed_iso": common.iso(),
            "error": "%s: %s" % (code, message),
        })


def enqueue_pending_for_profile(channel_id, source="profile_switch"):
    """Enqueue every drafted topic of a profile that has no script yet.

    Called when the editorial profile is switched: each topic synchronizes
    with the newly active profile and auto-generates under it. Topics that
    are already queued/running/scripted are left untouched.
    """
    enqueued = []
    try:
        listed = topics.list_topics(channel_id)
    except Exception:
        return enqueued
    for topic in listed.get("topics") or []:
        if topic.get("status") not in ("idea", "validated", "approved"):
            continue
        if topic.get("script_id") or topic.get("archived") or topic.get("deleted_at"):
            continue
        state = topic.get("script_generation") or {}
        if state.get("status") in ("queued", "running"):
            continue
        enqueue(topic["id"], channel_id, source=source)
        enqueued.append(topic["id"])
    return enqueued


def enqueue(topic_id, channel_id, source="auto", synchronous=False):
    """Queue one drafted topic for automatic script + thumbnail generation.

    ``synchronous=True`` (tests) runs the generation inline and returns the
    result. Otherwise the item is queued for the background worker started by
    the app (:func:`ensure_worker` at boot). When no worker is running (unit
    tests) the topic stays honestly ``queued`` and nothing executes.
    """
    status_patch = {
        "status": "queued",
        "queued_iso": common.iso(),
        "source": source,
        "provider": PROVIDER_ID,
        "error": None,
    }
    _set_status(channel_id, topic_id, status_patch)
    item = {"topic_id": topic_id, "channel_id": channel_id, "source": source}
    if synchronous:
        _run_item(item)
        return topics.get_topic(channel_id, topic_id).get("script_generation") or {}
    _QUEUE.put(item)
    return topics.get_topic(channel_id, topic_id).get("script_generation") or {}
