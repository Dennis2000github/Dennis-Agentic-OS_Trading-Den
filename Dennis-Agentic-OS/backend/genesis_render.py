"""GENESIS render orchestration — AI generation + final assembly.

The architecture distinguishes two things that are often confused:

1. **AI media generation** — clip/image/voice generation. GENESIS never
   implements its own provider calls: any generation goes through the
   existing Studio provider registry and the asynchronous ``StudioRunner``
   (``app.py`` wires the runner in via :func:`set_runner`). Outputs land in
   the shared Studio media library exactly like Studio jobs do.

2. **Final assembly / rendering** — turning scene media that already exists
   (from the media library) plus optional voiceover/music/captions into one
   exported video file. This is a *renderer*, not a model. The adapter uses
   the local ``ffmpeg``/``ffprobe`` binaries when they are installed. When
   they are not installed, the render center reports them honestly as
   unavailable — nothing pretends to render.

Render job states reflect real execution only: ``queued → preparing →
[waiting_media] → assembling → complete | failed | cancelled``. The progress
percent is derived from real execution signals only: completed generation
jobs vs. submitted jobs, voiceover synthesis, assembly and finalization —
there are no time-based synthetic percentages.

YouTube topic projects render as narrated videos: scene stills are generated
per scene under the topic's chosen video-style skill, an edge-tts voiceover
is synthesized from the script narration (with synced SRT captions), and
ffmpeg assembles everything with camera motion and mixed audio.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time

from . import cosmos_common as common
from . import genesis_store as store
from . import skill_media
from . import studio_media

POLL_INTERVAL = 2.0
MAX_PROVIDER_WAIT = 60 * 60  # one hour ceiling for provider-backed media
FFMPEG_TIMEOUT = 60 * 60

_status_lock = threading.RLock()
_runner = None
_engine = None
# Live worker threads by render id. A render whose worker thread is gone can
# never reach a terminal state on its own — that is how a job ends up
# "still loading" forever after a crash, and cancel is the only honest exit.
_threads = {}


class RenderError(Exception):
    """A user-facing render failure with a stable code."""

    def __init__(self, code, message, status=400):
        self.code = code
        self.message = message
        self.status = status
        super().__init__(message)


def set_runner(runner):
    """Wire the shared StudioRunner (called once by ``app.py``)."""
    global _runner
    _runner = runner


# ---------------------------------------------------------------------------
# Engine availability — honest reporting, never assumed
# ---------------------------------------------------------------------------
def availability():
    ffmpeg = skill_media.find_binary("ffmpeg")
    ffprobe = skill_media.find_binary("ffprobe")
    version = None
    if ffmpeg:
        try:
            out = subprocess.run(
                [ffmpeg, "-version"], capture_output=True, text=True, timeout=10
            )
            match = re.search(r"ffmpeg version (\S+)", out.stdout or "")
            version = match.group(1) if match else None
        except (OSError, subprocess.SubprocessError):
            version = None
    return {
        "engine": "ffmpeg",
        "available": bool(ffmpeg and ffprobe),
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "version": version,
        "runner": bool(_runner),
    }


def _require_binaries():
    info = availability()
    if not info["available"]:
        missing = [name for name in ("ffmpeg", "ffprobe") if not info.get(name)]
        raise RenderError(
            "renderer_unavailable",
            "FFmpeg is not installed (%s missing). Install ffmpeg to enable final rendering."
            % " and ".join(missing),
            409,
        )
    return info["ffmpeg"], info["ffprobe"]


def _run(argv, timeout=120):
    try:
        result = subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout
        )
    except OSError as exc:
        raise RenderError("renderer_failed", "Could not run %s: %s" % (os.path.basename(argv[0]), exc), 500)
    except subprocess.TimeoutExpired:
        raise RenderError("renderer_timeout", "%s timed out." % os.path.basename(argv[0]), 500)
    return result.returncode, (result.stdout or ""), (result.stderr or "")


# ---------------------------------------------------------------------------
# Probing
# ---------------------------------------------------------------------------
def probe(path):
    """Return parsed ffprobe JSON for a media file (raises RenderError on failure)."""
    _, ffprobe = _require_binaries()
    code, stdout, stderr = _run(
        [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        timeout=30,
    )
    if code != 0:
        raise RenderError("probe_failed", (stderr or "ffprobe failed").strip()[:400], 500)
    try:
        return json.loads(stdout or "{}")
    except ValueError as exc:
        raise RenderError("probe_failed", "ffprobe returned unreadable output: %s" % exc, 500)


def parse_fps(rate):
    """Parse an ffprobe rational frame rate string like ``30000/1001``."""
    if not rate:
        return None
    match = re.match(r"^(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)$", str(rate))
    if match:
        denominator = float(match.group(2))
        if denominator:
            return float(match.group(1)) / denominator
        return None
    try:
        return float(rate)
    except (TypeError, ValueError):
        return None


def _h264_encoder(ffmpeg):
    """Pick the best available H.264 encoder; honest failure when none exists."""
    code, stdout, _ = _run([ffmpeg, "-hide_banner", "-encoders"], timeout=20)
    if code != 0:
        raise RenderError("renderer_unavailable", "ffmpeg -encoders failed.", 500)
    names = set(re.findall(r"^ [AVS]\.\S*\s+(\S+)", stdout, re.MULTILINE))
    for candidate in ("libx264", "h264_videotoolbox", "h264_qsv", "h264_nvenc", "mpeg4"):
        if candidate in names:
            return candidate
    raise RenderError(
        "no_video_encoder",
        "No usable H.264/MPEG-4 encoder was found in the installed ffmpeg build.",
        500,
    )


def _subtitles_filter_available(ffmpeg):
    code, stdout, _ = _run([ffmpeg, "-hide_banner", "-filters"], timeout=20)
    return code == 0 and re.search(r"\bsubtitles\b", stdout) is not None


# ---------------------------------------------------------------------------
# Validation + manifest
# ---------------------------------------------------------------------------
def _scene_clip(project, scene):
    """Resolve one scene to a concrete media file path."""
    media_id = scene.get("media_id")
    if not media_id:
        return None, "missing"
    record = studio_media.find(media_id)
    if record is None:
        return None, "missing_media_%s" % media_id
    if scene.get("kind") == "image" or (record.get("kind") == "image"):
        return record, "image"
    try:
        path, _ = studio_media.open_path(media_id)
    except studio_media.MediaError:
        return None, "file_missing_%s" % media_id
    if not path or not os.path.isfile(path):
        return None, "file_missing_%s" % media_id
    return record, "video"


def _generation_ready(scene):
    generation = scene.get("generation") or {}
    return bool(generation.get("provider") and generation.get("model_id"))


def build_manifest(project, allow_generation=False):
    """Validate project inputs and build the concrete render manifest.

    With ``allow_generation`` a scene without media is accepted when it has a
    complete provider/model generation spec — the render thread generates that
    media through the shared StudioRunner before assembly. Assembly itself
    always calls this in strict mode, so ffmpeg never receives a missing path.

    Raises RenderError with a precise reason when required assets are absent.
    """
    settings = project.get("settings") or {}
    audio = project.get("audio") or {}
    clips = []
    pending = []
    for scene in project.get("scenes") or []:
        if not scene.get("media_id"):
            # A scene with a complete generation spec OR no spec at all is
            # renderable when generation is allowed: spec-less scenes default
            # to the free engine pipeline in _generate_missing_media. A scene
            # with a half-configured spec still fails honestly.
            if allow_generation and (_generation_ready(scene) or not scene.get("generation")):
                pending.append(scene)
                continue
            raise RenderError(
                "scene_without_media",
                "Scene '%s' has no media. Generate or attach media before rendering."
                % (scene.get("title") or scene.get("id")),
            )
        record, kind = _scene_clip(project, scene)
        if record is None:
            raise RenderError("scene_media_missing", "Scene '%s': %s." % (scene.get("title") or scene.get("id"), kind))
        try:
            path, _ = studio_media.open_path(record["id"])
        except studio_media.MediaError:
            raise RenderError("scene_media_missing", "Scene '%s': the media file is missing on disk." % scene.get("title"))
        if not path or not os.path.isfile(path):
            raise RenderError("scene_media_missing", "Scene '%s': the media file is missing on disk." % scene.get("title"))
        clips.append({
            "scene_id": scene.get("id"),
            "title": scene.get("title"),
            "media_id": record["id"],
            "path": path,
            "kind": record.get("kind") or scene.get("kind") or "video",
            "duration_hint": scene.get("duration_hint"),
        })
    if not clips and not pending:
        raise RenderError("empty_timeline", "The project timeline has no scenes to render.")

    audio_tracks = {}
    for key in ("voiceover_media_id", "music_media_id"):
        media_id = audio.get(key)
        if media_id:
            record = studio_media.find(media_id)
            path = None
            if record:
                try:
                    path, _ = studio_media.open_path(media_id)
                except studio_media.MediaError:
                    path = None
            if record is None or not path or not os.path.isfile(path):
                raise RenderError("audio_missing", "%s media %s is missing." % (key, media_id))
            audio_tracks[key] = {"media_id": media_id, "path": path}

    # Inline SRT wins; otherwise an attached captions media file is read and
    # burned exactly like inline text. A broken attachment is a render error,
    # never a silently caption-less video.
    captions_srt = caption_text(audio)
    captions_media = None
    if audio.get("captions_media_id"):
        captions_media = studio_media.find(audio["captions_media_id"])

    return {
        "clips": clips,
        "pending_scenes": pending,
        "audio_tracks": audio_tracks,
        "captions_srt": captions_srt,
        "captions_media_id": audio.get("captions_media_id"),
        "captions_media": captions_media,
        "settings": {
            "width": settings.get("width"),
            "height": settings.get("height"),
            "fps": settings.get("fps"),
            "aspect_ratio": settings.get("aspect_ratio"),
            "export_format": settings.get("export_format") or "mp4",
        },
    }


def _manifest_snapshot(project):
    """Persisted description of what the job was asked to render.

    This is provenance, not a claim of success: scene entries keep the real
    media ids (or the generation spec that still has to run).
    """
    settings = project.get("settings") or {}
    audio = project.get("audio") or {}
    clips = []
    for scene in project.get("scenes") or []:
        entry = {
            "scene_id": scene.get("id"),
            "title": scene.get("title"),
            "media_id": scene.get("media_id"),
            "kind": scene.get("kind") or "video",
        }
        if _generation_ready(scene) and not scene.get("media_id"):
            entry["generation"] = {
                "provider": scene["generation"].get("provider"),
                "model_id": scene["generation"].get("model_id"),
            }
        clips.append(entry)
    return {
        "clips": clips,
        "audio_tracks": {
            key: audio.get(key)
            for key in ("voiceover_media_id", "music_media_id")
            if audio.get(key)
        },
        "captions_srt": bool(audio.get("captions_srt")),
        "captions_media_id": audio.get("captions_media_id"),
        "settings": {
            "width": settings.get("width"),
            "height": settings.get("height"),
            "fps": settings.get("fps"),
            "aspect_ratio": settings.get("aspect_ratio"),
            "export_format": settings.get("export_format") or "mp4",
        },
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
ACTIVE_STATUSES = ("queued", "preparing", "waiting_media", "assembling")


def create_render(project):
    """Create a queued render job for a project and start real execution."""
    _require_binaries()
    # Validation happens before the record exists, so an invalid timeline
    # never leaves a phantom job. Generation-only scenes are allowed here and
    # resolved through the StudioRunner inside the worker.
    build_manifest(project, allow_generation=True)
    with store.acquire():
        for existing in store.list_renders(project_id=project["id"], limit=50):
            if existing.get("status") in ACTIVE_STATUSES:
                raise RenderError(
                    "render_in_progress",
                    "Render %s is already %s for this project." % (existing["id"], existing["status"]),
                    409,
                )
        now = common.now()
        record = {
            "id": common.new_id("gr_"),
            "project_id": project["id"],
            "division": project.get("division"),
            "status": "queued",
            "stage": "queued",
            "detail": "Queued.",
            # Real execution progress 0-100 (see module docstring).
            "progress_percent": 0,
            # Which engine produced the output: local-webgl | stills-ffmpeg.
            "engine_path": None,
            "error": None,
            "warnings": [],
            "manifest": _manifest_snapshot(project),
            "provider_jobs": [],
            "captions_burned": False,
            "media_id": None,
            "output_size": None,
            "duration_seconds": None,
            "engine": "ffmpeg",
            "engine_version": availability().get("version"),
            "cancel_requested": False,
            "created_at": now,
            "created_iso": common.iso(now),
            "started_at": None,
            "finished_at": None,
        }
        store.insert_render(record)
        # Record the attempt immediately: failed jobs are part of the project's
        # provenance too, not only successful ones.
        try:
            from . import genesis

            genesis.store.update_project(project["id"], {
                "render_ids": list(dict.fromkeys((project.get("render_ids") or []) + [record["id"]])),
                "updated_at": common.now(),
                "updated_iso": common.iso(),
            })
        except common.CosmosError:
            pass
    thread = threading.Thread(target=_execute, args=(record["id"],), daemon=True, name="genesis-render")
    _remember_thread(record["id"], thread)
    thread.start()
    return store.get_render(record["id"])


def _remember_thread(render_id, thread):
    """Track the worker thread so a dead worker is detectable later."""
    _threads[render_id] = thread
    if len(_threads) > 200:
        # Drop entries whose job is no longer active; the store caps renders
        # at MAX_RENDERS, so this keeps the dict small without bookkeeping
        # on every update.
        for done_id in list(_threads):
            if done_id == render_id:
                continue
            try:
                if store.get_render(done_id).get("status") not in ACTIVE_STATUSES:
                    _threads.pop(done_id, None)
            except common.CosmosError:
                _threads.pop(done_id, None)


def _worker_dead(render_id):
    """True when the render is active but its worker thread is gone."""
    thread = _threads.get(render_id)
    if thread is None:
        return False  # pre-upgrade record or another process — recovery sweeps handle it
    return not thread.is_alive()


def cancel_render(render_id):
    """Request cancellation on a render.

    Cancel is idempotent: an already-terminal render returns its record
    unchanged instead of raising, so a Cancel click that races a failure
    refreshes the truth instead of reporting a confusing error. Assembly
    cannot be killed mid-ffmpeg, so there the request is recorded and the
    worker discards the output when the encoder returns.
    """
    record = store.get_render(render_id)
    status = record.get("status")
    if status in ("complete", "failed", "cancelled"):
        return record
    if _worker_dead(render_id):
        # The worker died without finishing (crash). The job is over — report
        # it as failed instead of pretending it can still be cancelled.
        _fail(render_id, "render_worker_died",
              "The render worker exited without finishing the job. Start a new render from the project.")
        return store.get_render(render_id)
    if status == "assembling":
        store.update_render(render_id, {
            "cancel_requested": True,
            "detail": "Cancellation requested — the running ffmpeg pass will finish and its output is discarded.",
        })
        return store.get_render(render_id)
    return store.update_render(render_id, {
        "status": "cancelled" if status == "queued" else status,
        "cancel_requested": True,
        "detail": "Cancellation requested.",
        "finished_at": common.now() if status == "queued" else record.get("finished_at"),
    })


def recover_interrupted():
    """Startup sweep: a render left in an active state by a previous process
    can never finish — its worker thread died with that process. Mark those
    jobs honestly failed and release the project + production source they
    were blocking, so nothing spins forever after a restart.
    """
    recovered = []
    try:
        records = store.list_renders(limit=500)
    except common.CosmosError:
        return {"recovered": recovered}
    for record in records:
        if record.get("status") not in ACTIVE_STATUSES:
            continue
        try:
            _fail(record["id"], "render_interrupted",
                  "The render was interrupted by a server restart and cannot resume. "
                  "Start it again from the project.")
            recovered.append(record["id"])
        except Exception:
            pass  # a single unreadable record must not block the rest
    return {"recovered": recovered}


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------
def _update(render_id, **patch):
    return store.update_render(render_id, patch)


def _cancelled(render_id):
    current = store.get_render(render_id)
    return current.get("status") == "cancelled" or current.get("cancel_requested")


def _abort_provider_jobs(render_id):
    """Stop the generation jobs this render submitted, best-effort.

    A failed or cancelled render must not leave provider jobs generating
    media nobody will use — that is exactly "still producing" after the job
    is over. Jobs already accepted by a provider cannot be recalled; those
    are left alone (the provider finishes them on its own clock).
    """
    try:
        record = store.get_render(render_id)
    except common.CosmosError:
        return
    for job_id in record.get("provider_jobs") or []:
        if str(job_id).startswith("free_"):
            try:
                from . import studio_free
                studio_free.cancel_job(job_id, "The render that requested this media is no longer running.")
            except Exception:
                pass  # abort is best-effort; the render outcome stands
            continue
        if _runner is None:
            continue
        try:
            _runner.cancel(job_id)
        except Exception:
            pass  # running/terminal provider jobs cannot be cancelled


def _fail(render_id, code, message):
    try:
        if _cancelled(render_id):
            store.update_render(render_id, {
                "status": "cancelled",
                "stage": "cancelled",
                "detail": "Cancelled.",
                "finished_at": common.now(),
            })
        else:
            store.update_render(render_id, {
                "status": "failed",
                "stage": "failed",
                "error": {"code": code, "message": message[:800]},
                "finished_at": common.now(),
            })
        _abort_provider_jobs(render_id)
        try:
            record = store.get_render(render_id)
            project = _project(record["project_id"])
            # Release the source: a failed project must not block re-producing.
            if project.get("status") in ("in_production", "queued", "preparing"):
                from . import genesis
                genesis.store.update_project(project["id"], {
                    "status": "failed",
                    "stage": "failed",
                    "updated_at": common.now(),
                    "updated_iso": common.iso(),
                })
            _sync_production_source(project, record)
        except Exception:
            pass  # provenance sync is best-effort
    except common.CosmosError:
        pass


def _complete(render_id, patch):
    patch = dict(patch)
    patch.update({
        "status": "complete",
        "stage": "done",
        "detail": "Render complete.",
        "progress_percent": 100,
        "finished_at": common.now(),
    })
    try:
        store.update_render(render_id, patch)
    except common.CosmosError:
        pass
    try:
        record = store.get_render(render_id)
        _sync_production_source(_project(record["project_id"]), record)
    except Exception:
        pass  # provenance sync is best-effort


def _sync_production_source(project, render):
    """Mirror a render's terminal state onto the Ads recommendation that
    started it, so its card shows the real outcome instead of spinning."""
    if (project or {}).get("source_kind") != "ads_recommendation":
        return
    try:
        from . import ads_recommendations
        ads_recommendations.sync_production_status(
            project.get("source_id"), (render or {}).get("id"),
            "succeeded" if (render or {}).get("status") == "complete" else "failed",
            (render or {}).get("error"), (render or {}).get("media_id"))
    except Exception:
        pass


def _mark_cancelled(render_id, detail="Cancelled."):
    """Mark cancelled AND mirror it onto the source recommendation + project —
    otherwise the card spins forever after a cancel."""
    _update(render_id, status="cancelled", stage="cancelled", detail=detail,
            finished_at=common.now())
    _abort_provider_jobs(render_id)
    try:
        record = store.get_render(render_id)
        project = _project(record["project_id"])
        if project.get("status") in ("in_production", "queued", "preparing"):
            from . import genesis
            genesis.store.update_project(project["id"], {
                "status": "cancelled", "stage": "cancelled",
                "updated_at": common.now(), "updated_iso": common.iso(),
            })
        _sync_production_source(project, record)
    except Exception:
        pass  # provenance sync is best-effort


def _execute(render_id):
    try:
        record = store.get_render(render_id)
    except common.CosmosError:
        return
    try:
        ffmpeg, _ = _require_binaries()
        if _cancelled(render_id):
            _mark_cancelled(render_id, "Cancelled.")
            return

        started = time.time()
        _update(render_id, status="preparing", stage="prepare", detail="Validating project inputs.",
                progress_percent=5, started_at=started)
        project = _project(record["project_id"])
        # Validate in permissive mode first: generation-only scenes are
        # resolved below through the shared StudioRunner.
        build_manifest(project, allow_generation=True)

        # Engine selection — YouTube projects try the local WebGL pipeline
        # (Three.js scene engine + headless-Chrome QA + −14 LUFS assembly)
        # first, and fall back to the stills pipeline visibly when it is
        # unavailable, impractical (long-form), or fails mid-flight.
        if (project.get("division") or "") == "youtube":
            outcome = _try_webgl(render_id, project)
            if outcome == "cancelled":
                _mark_cancelled(render_id, "Cancelled.")
                return
            if isinstance(outcome, dict):
                _finalize(render_id, project, record, outcome["data"],
                          outcome.get("warnings") or [], outcome.get("captions_burned", False),
                          outcome.get("duration_seconds"),
                          provider="genesis-local-webgl",
                          extra_meta=outcome.get("extra_meta") or {})
                return
            # outcome None → honest fallback to the stills pipeline below.

        project = _project(record["project_id"])

        # Stage: provider-backed generation for scenes that need it.
        _generate_missing_media(render_id, project)
        if _cancelled(render_id):
            _mark_cancelled(render_id, "Cancelled.")
            return
        project = _project(record["project_id"])

        # Stage: narrated voiceover for YouTube projects (edge-tts from the
        # script narration, with synced SRT captions) — the render fails
        # honestly when synthesis fails instead of shipping a silent video.
        _ensure_voiceover(render_id, project)
        if _cancelled(render_id):
            _mark_cancelled(render_id, "Cancelled.")
            return

        manifest = build_manifest(project)

        # Stage: assemble with ffmpeg.
        _update(render_id, status="assembling", stage="assemble", progress_percent=82,
                detail="Assembling %d clip(s) with ffmpeg." % len(manifest["clips"]))
        data, warnings, captions_burned, output_duration = _assemble(ffmpeg, record, manifest)

        if _cancelled(render_id):
            # Cancellation arrived while ffmpeg was running: the assembled
            # bytes are discarded and the job is honestly reported cancelled.
            _mark_cancelled(render_id, "Cancelled before the output was saved.")
            return

        _finalize(render_id, project, record, data, warnings, captions_burned,
                  output_duration, provider="genesis-ffmpeg",
                  extra_meta={"model_id": availability().get("version")})
    except RenderError as exc:
        _fail(render_id, exc.code, exc.message)
    except common.CosmosError as exc:
        _fail(render_id, exc.code, exc.message)
    except Exception as exc:  # never leave a job stuck in a running state
        _fail(render_id, "render_error", str(exc))


def _merge_warnings(existing, new):
    """Merge warning lists in order without duplicates or empty entries.

    Render warnings accumulate across stages (engine selection fallback,
    skipped/failed scene generation, voiceover fallback, assembly notes). A
    later stage must never silently discard an earlier honest warning.
    """
    merged = []
    seen = set()
    for item in list(existing or []) + list(new or []):
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        merged.append(text)
    return merged


def _finalize(render_id, project, record, data, warnings, captions_burned,
              output_duration, provider, extra_meta=None):
    """Persist the finished bytes, complete the job and link the project."""
    _update(render_id, stage="finalize", progress_percent=95,
            detail="Saving the rendered video into the media library.")
    try:
        existing_warnings = list(store.get_render(render_id).get("warnings") or [])
    except common.CosmosError:
        existing_warnings = []
    merged_warnings = _merge_warnings(existing_warnings, warnings)
    meta = {
        "title": "%s — final render" % (project.get("title") or "Production"),
        "role": "output",
        "provider": provider,
        "job_id": render_id,
        "duration": output_duration,
    }
    for key, value in (extra_meta or {}).items():
        if value is not None:
            meta[key] = value
    media_record = studio_media.add_bytes(
        data,
        "video/mp4",
        kind="video",
        filename="%s-genesis-render.mp4" % record["project_id"],
        meta=meta,
    )
    _complete(render_id, {
        "media_id": media_record["id"],
        "output_size": media_record.get("size"),
        "duration_seconds": output_duration,
        "captions_burned": captions_burned,
        "engine_path": (extra_meta or {}).get("engine_path")
                       or ("stills-ffmpeg" if provider == "genesis-ffmpeg" else None),
        "warnings": merged_warnings,
        "detail": "Render complete — media %s." % media_record["id"],
    })
    _link_render(record["project_id"], render_id, media_record["id"])


def _bump(render_id, **patch):
    """Update the render record, never lowering progress_percent.

    Tolerates a vanished record: engine/progress provenance must never crash
    the render worker itself.
    """
    try:
        current = store.get_render(render_id)
        previous = int(current.get("progress_percent") or 0)
        new_value = patch.get("progress_percent")
        if isinstance(new_value, int) and new_value < previous:
            patch["progress_percent"] = previous
    except common.CosmosError:
        pass
    try:
        return _update(render_id, **patch)
    except common.CosmosError:
        return None


def _try_webgl(render_id, project):
    """Run the local WebGL pipeline for a YouTube project.

    Returns ``{"data": …, "warnings": …, "captions_burned": …,
    "duration_seconds": …, "extra_meta": …}`` on success, ``None`` when the
    stills pipeline should take over (with the reason recorded as a warning),
    or the string ``"cancelled"``.
    """
    from . import genesis_style_presets as presets
    from . import genesis_webgl_render as webgl

    settings = project.get("settings") or {}
    engine_choice = str(settings.get("render_engine") or "auto").strip().lower()

    def _existing_warnings():
        try:
            return list(store.get_render(render_id).get("warnings") or [])
        except common.CosmosError:
            return []

    def _fallback(reason):
        _bump(render_id,
              engine_path="stills-ffmpeg",
              warnings=_merge_warnings(_existing_warnings(), [reason]),
              detail="Local WebGL pipeline unavailable — rendering with the stills pipeline.")
        return None

    narration_seconds = webgl._narration_estimate_seconds(webgl._narration_of(project))
    if engine_choice == "stills":
        return _fallback("Engine choice: stills pipeline (settings.render_engine=stills).")
    if narration_seconds > webgl.WEBGL_MAX_SECONDS and engine_choice != "webgl":
        return _fallback(
            "Narration is ~%ds — long-form renders use the stills pipeline (WebGL cap %ds)."
            % (int(narration_seconds), int(webgl.WEBGL_MAX_SECONDS)))

    try:
        readiness = webgl.readiness()
    except Exception as exc:
        return _fallback("Readiness check failed: %s" % str(exc)[:200])
    if not readiness.get("webgl_ready"):
        missing = ", ".join((readiness.get("missing_tools") or []) + (readiness["skills"].get("missing") or []))
        return _fallback("Local WebGL tools missing (%s) — stills pipeline used." % missing[:220])

    style_skill_id = webgl._project_style_skill(project)
    preset = presets.preset_for(style_skill_id)

    def _progress(percent, detail):
        if _cancelled(render_id):
            raise RenderError("render_cancelled", "Cancelled.")
        _bump(render_id, progress_percent=int(percent), detail=str(detail)[:400])

    _bump(render_id, engine_path="local-webgl",
          detail="Local WebGL engine selected (style %s)." % (style_skill_id or "default"))
    try:
        result = webgl.render_webgl(render_id, project, _progress)
    except RenderError as exc:
        if exc.code == "render_cancelled":
            return "cancelled"
        return _fallback("Local WebGL render failed (%s): %s — stills pipeline used." % (exc.code, exc.message[:220]))
    except webgl.WebGLUnavailable as exc:
        return _fallback("%s — stills pipeline used." % str(exc)[:260])
    except Exception as exc:  # noqa: BLE001 — any engine crash falls back honestly
        return _fallback("Local WebGL render crashed: %s — stills pipeline used." % str(exc)[:220])

    if _cancelled(render_id):
        return "cancelled"

    captions_burned = False
    warnings = list(result.get("warnings") or [])
    qa = result.get("qa") or {}
    if qa:
        warnings.append("Video QA (watch skill): %s" % json.dumps(
            {k: qa.get(k) for k in ("ok", "duration_s", "loudness_lufs") if k in qa})[:220])
    return {
        "data": result["data"],
        "warnings": warnings,
        "captions_burned": bool(result.get("srt")),
        "duration_seconds": result.get("duration_s"),
        "extra_meta": {
            "engine_path": "local-webgl",
            "model_id": style_skill_id or "default-style",
            "style_look": preset["look"][:120],
            "frames": result.get("frames"),
            "voiceover_provider": result.get("voiceover_provider"),
            "voiceover_model_id": result.get("voiceover_model_id"),
            "voiceover_voice": result.get("voiceover_voice"),
        },
    }


def _project(project_id):
    from . import genesis  # local import avoids a cycle at module load

    return genesis.store.get_project(project_id)


def _link_render(project_id, render_id, media_id):
    from . import genesis

    project = genesis.store.get_project(project_id)
    render_ids = list(project.get("render_ids") or [])
    if render_id not in render_ids:
        render_ids.append(render_id)
    genesis.store.update_project(project_id, {
        "render_ids": render_ids,
        "media_id": media_id,
        "status": "quality_review" if project.get("status") in ("in_production", "failed") else project.get("status"),
        "stage": "quality_review",
        # A new output invalidates the previous review and owner approval; both
        # were made about a different file and must not carry over silently.
        "quality_review": None,
        "approval": None,
        "updated_at": common.now(),
        "updated_iso": common.iso(),
        "history": genesis._append(project, "render_complete", "Render %s → media %s" % (render_id, media_id)),
    })


def _project_style_note(project):
    """Build the visual style directive for scene generation.

    Resolves the topic's chosen video-style skill (falling back to the
    editorial profile's style) and condenses its SKILL.md guidance into the
    scene prompt — this is how the selected style actually reaches the
    rendered visuals instead of only shaping the script text.
    """
    source = project.get("source") or {}
    snapshot = source.get("config_snapshot") or {}
    style_skill_id = (
        source.get("style_skill_id")
        or snapshot.get("style_skill_id")
        or None
    )
    if not style_skill_id:
        return "", None
    try:
        from . import cosmos_video_templates

        template = cosmos_video_templates.get_template(style_skill_id, include_skill_md=True)
    except Exception:
        return "", style_skill_id
    title = template.get("title") or template.get("name") or style_skill_id
    guidance = re.sub(r"<[^>]+>", " ", str(template.get("skill_md") or ""))
    guidance = re.sub(r"[#*`>_\-]{2,}", " ", guidance)
    guidance = re.sub(r"\s+", " ", guidance).strip()
    # Keep the prompt inside studio_free's limits while carrying real
    # guidance from the installed skill.
    note = "Visual style '%s': %s" % (title, guidance[:600].strip())
    return note, style_skill_id


#: Provider params that carry reference media URLs. Local Studio media ids
#: must be materialized to provider-accessible URLs before submission.
_MEDIA_URL_KEYS = ("image_urls", "video_urls", "audio_urls")


def _materialize_provider_params(provider, params, project_id, render_id):
    """Convert local Studio media references in provider params into
    provider-accessible URLs via the provider's own upload capability.

    ``image_urls``/``video_urls``/``audio_urls`` entries may be studio media
    ids or ``/api/studio/media/<id>`` paths. Providers require public http(s)
    URLs (Higgsfield rejects anything else), so each local entry is read from
    the media library and uploaded through ``provider.upload`` — the
    capability every generation provider already exposes. Already-public
    http(s) URLs pass through untouched.
    """
    from . import studio_providers as providers
    clean = dict(params)
    upload = getattr(provider, "upload", None)
    if upload is None:
        return clean
    for key in _MEDIA_URL_KEYS:
        entries = clean.get(key)
        if not isinstance(entries, list) or not entries:
            continue
        resolved = []
        for entry in entries:
            entry = str(entry or "").strip()
            if entry.startswith(("http://", "https://")):
                resolved.append(entry)
                continue
            media_id = entry
            if media_id.startswith("/api/studio/media/"):
                media_id = media_id[len("/api/studio/media/"):]
            record = None
            try:
                record = studio_media.find(media_id) or studio_media.get(media_id)
            except Exception:
                record = None
            if record is None:
                raise RenderError(
                    "materialize_failed",
                    "Scene reference %s is not in the media library." % entry)
            path, opened = studio_media.open_path(media_id)
            with open(path, "rb") as handle:
                data = handle.read()
            if not data:
                raise RenderError(
                    "materialize_failed",
                    "Scene reference %s is empty." % media_id)
            try:
                result = upload(data, record.get("content_type") or "application/octet-stream",
                                record.get("filename") or media_id)
            except Exception as exc:
                detail = getattr(exc, "message", None) or str(exc)[:200]
                raise RenderError(
                    "materialize_failed",
                    "Could not upload %s to %s: %s" % (
                        record.get("filename") or media_id,
                        getattr(provider, "id", "provider"), detail))
            url = (result or {}).get("public_url")
            if not url:
                raise RenderError(
                    "materialize_failed",
                    "%s did not return an upload URL for %s." % (
                        getattr(provider, "id", "provider"),
                        record.get("filename") or media_id))
            resolved.append(url)
        clean[key] = resolved
    return clean


def _fallback_still_dimensions(settings):
    aspect = str((settings or {}).get("aspect_ratio") or "16:9").strip()
    if aspect == "9:16":
        return (720, 1280)
    if aspect == "1:1":
        return (1080, 1080)
    if aspect == "4:5":
        return (1080, 1350)
    return (1280, 720)


def _fallback_still_png(project, scene):
    """Deterministic local placeholder still for a failed image scene.

    Renders a dark style-neutral gradient with accent bars and the scene
    title. Uses Pillow when available and falls back to a dependency-free
    pure-Python PNG encoder so the fallback works in the live app's framework
    Python as well as in the isolated venv.
    """
    import hashlib
    import io
    import struct
    import zlib

    scene = scene or {}
    title = str(scene.get("title") or "Scene").strip()[:80]
    settings = (project or {}).get("settings") or {}
    width, height = _fallback_still_dimensions(settings)
    seed = "%s|%s|%s" % (
        (project or {}).get("title") or "",
        scene.get("id") or "",
        scene.get("title") or "",
    )
    digest = hashlib.sha256(seed.encode("utf-8")).digest()

    def _color(offset, low, high):
        return tuple(
            low + (digest[offset + i] * (high - low)) // 255
            for i in range(3)
        )

    top = _color(0, 10, 42)
    bottom = _color(3, 22, 78)
    accent = _color(6, 140, 245)
    accent2 = _color(9, 90, 220)

    try:
        from PIL import Image, ImageDraw

        img = Image.new("RGB", (width, height), top)
        draw = ImageDraw.Draw(img)
        denom = max(1, height - 1)
        for y in range(height):
            t = y / float(denom)
            row = (
                int(top[0] + (bottom[0] - top[0]) * t),
                int(top[1] + (bottom[1] - top[1]) * t),
                int(top[2] + (bottom[2] - top[2]) * t),
            )
            draw.line([(0, y), (width, y)], fill=row)
        margin = max(24, width // 12)
        bar_h = max(4, height // 90)
        draw.rectangle(
            [margin, int(height * 0.16), width - margin, int(height * 0.16) + bar_h],
            fill=accent,
        )
        draw.rectangle(
            [margin, int(height * 0.82), margin + width // 5, int(height * 0.82) + max(3, bar_h - 1)],
            fill=accent2,
        )
        if title:
            font = None
            try:
                from PIL import ImageFont
                try:
                    font = ImageFont.load_default(size=max(18, width // 26))
                except Exception:
                    font = ImageFont.truetype("Arial Bold.ttf", max(18, width // 26))
            except Exception:
                try:
                    from PIL import ImageFont
                    font = ImageFont.load_default()
                except Exception:
                    font = None
            if font is not None:
                draw.text((margin, int(height * 0.28)), title, fill=(242, 246, 255), font=font)
        out = io.BytesIO()
        img.save(out, format="PNG")
        return out.getvalue()
    except Exception:
        pass

    # Pure-Python PNG fallback (no third-party imports).
    if width >= height:
        pw, ph = 640, 360
    else:
        pw, ph = 360, 640
    rows = []
    for y in range(ph):
        t = y / float(max(1, ph - 1))
        base = bytes((
            int(top[0] + (bottom[0] - top[0]) * t),
            int(top[1] + (bottom[1] - top[1]) * t),
            int(top[2] + (bottom[2] - top[2]) * t),
        ))
        ratio = y / float(max(1, ph))
        if 0.16 <= ratio <= 0.185:
            pixels = bytes(accent) * pw
        elif 0.80 <= ratio <= 0.815:
            left = max(1, int(pw * 0.12))
            right = max(left + 1, int(pw * 0.32))
            pixels = bytes(base) * left + bytes(accent2) * (right - left) + bytes(base) * (pw - right)
        else:
            pixels = base * pw
        rows.append(b"\x00" + pixels)
    raw = b"".join(rows)

    def _chunk(kind, payload):
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", pw, ph, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw, 6))
        + _chunk(b"IEND", b"")
    )


def _fallback_image_for_scene(render_id, project, scene, title, reason):
    """Keep a failed image scene alive with a deterministic local still.

    Removing failed image scenes used to collapse the stills pipeline down to
    a single long zoompan clip. A visibly-labelled local fallback still keeps
    every scene in the render while still recording the provider failure as
    an honest warning.
    """
    scene_id = scene.get("id")
    try:
        png = _fallback_still_png(project, scene)
        record = studio_media.add_bytes(
            png,
            "image/png",
            kind="image",
            filename="%s-%s-fallback.png" % (project.get("id") or "project", scene_id or "scene"),
            meta={
                "title": "%s — local fallback still" % (title or scene_id or "Scene"),
                "role": "output",
                "provider": "local-fallback",
                "model_id": "deterministic-still",
                "job_id": render_id,
            },
        )
        _attach_scene_media(project["id"], scene_id, record["id"])
    except Exception as exc:
        raise RenderError(
            "provider_job_failed",
            "Scene '%s': image generation failed (%s) and the local fallback still could not be saved (%s)."
            % (title or scene_id, str(reason)[:200], str(exc)[:160]),
        )
    try:
        current = store.get_render(render_id)
        _update(
            render_id,
            warnings=_merge_warnings(current.get("warnings") or [], [
                "Image scene '%s': image generation failed (%s) — using a deterministic local fallback still instead of dropping the scene." % (
                    title or scene_id, str(reason)[:220]),
            ]),
            detail="Image scene fallback still generated — continuing.",
        )
    except Exception:
        pass


def _generate_missing_media(render_id, project):
    """Submit generation jobs for scenes that declare generation intent.

    Two engines families share one waiting loop:

    * ``provider: "free"`` — the OS's free tier (studio_free: Pollinations /
      Gemini image edits, Veo + Hugging Face Wan video). Jobs land their
      outputs straight in the media library with a media_id.
    * every other provider — the shared StudioRunner over the paid provider
      registry.

    Scenes without media and without a usable generation spec default to the
    free pipeline with prompts enriched by the project's chosen video-style
    skill, so the selected style shapes the actual visuals.

    Scenes without media and without a usable generation spec fail the render
    with a precise error.
    """
    from . import studio_free as _free

    pending_scenes = [scene for scene in (project.get("scenes") or []) if not scene.get("media_id")]
    if not pending_scenes:
        return
    if _runner is None:
        raise RenderError(
            "runner_unavailable",
            "%d scene(s) still need generated media and the Studio job runner is not wired." % len(pending_scenes),
        )
    jobs = {}
    titles = {}
    free_jobs = {}
    settings = project.get("settings") or {}
    style_note, style_skill_id = _project_style_note(project)
    if style_note:
        _update(render_id, detail="Applying video style skill '%s' to %d scene(s)." % (style_skill_id, len(pending_scenes)))
    for scene in pending_scenes:
        generation = scene.get("generation") or {}
        provider = str(generation.get("provider") or "").lower()
        title = scene.get("title") or scene.get("id")
        if provider == "free":
            kind = "image" if scene.get("kind") == "image" else "video"
            plan = {
                "kind": kind,
                "engine": generation.get("model_id") or ("auto" if kind == "image" else ""),
                "prompt": generation.get("prompt") or scene.get("description") or title or "",
                "aspect_ratio": settings.get("aspect_ratio") or "16:9",
            }
            if kind == "image":
                # Character sheets + crafted product images — Gemini edits can
                # dress the character with the product inline.
                refs = [str(m) for m in (project.get("model_media_ids") or [])][:2] \
                     + [str(m) for m in (project.get("product_media_ids") or [])][:3]
                plan["image_urls"] = ["/api/studio/media/%s" % m for m in refs if m]
            else:
                # Video: Veo (Google Flow) is image-conditioned — hand it the
                # primary dressed outfit so the character is wearing the
                # product in the generated clip. Character-sheet references
                # ride along for engines that accept more than one image
                # (Veo uses the first; the prompt carries identity too).
                refs = [str(m) for m in (project.get("product_media_ids") or [])[:1]] \
                     + [str(m) for m in (project.get("model_media_ids") or [])[:2]]
                refs = list(dict.fromkeys(r for r in refs if r))
                if refs:
                    plan["image_urls"] = ["/api/studio/media/%s" % m for m in refs]
            try:
                job = _free.submit_job(plan)
            except _free.FreeError as exc:
                raise RenderError(
                    "provider_submit_failed",
                    "Scene '%s': %s (%s)" % (title, exc.message, exc.code),
                )
            free_jobs[scene["id"]] = job["id"]
            titles[scene["id"]] = title
            continue
        if not (generation.get("provider") and generation.get("model_id")):
            # No generation spec: default the scene to the FREE pipeline
            # (the same free-first engines the script and thumbnail used)
            # instead of blocking the render. The owner can still pin a paid
            # provider per scene in the project editor. The chosen video-style
            # skill is injected into every prompt so the rendered visuals
            # follow the selected style instead of a hardcoded look.
            kind = "image" if scene.get("kind") == "image" else "video"
            prompt_bits = [
                scene.get("description") or scene.get("title") or title or "",
                "Project: %s" % (project.get("title") or ""),
            ]
            if style_note:
                prompt_bits.append(style_note)
            if kind == "video":
                prompt_bits.append(
                    "Clean educational motion-graphics clip, smooth camera, "
                    "consistent style across scenes, no text overlays.")
            else:
                prompt_bits.append(
                    "Cinematic editorial illustration for this story beat, "
                    "rich detail, consistent look across scenes, no text or captions.")
            plan = {
                "kind": kind,
                "engine": "auto" if kind == "image" else "",
                "prompt": " — ".join(bit for bit in prompt_bits if bit.strip())[:2000],
                "aspect_ratio": settings.get("aspect_ratio") or "16:9",
            }
            if kind == "video":
                primary = next(iter(project.get("product_media_ids") or []), None)
                if primary:
                    plan["image_urls"] = ["/api/studio/media/%s" % primary]
            try:
                job = _free.submit_job(plan)
            except _free.FreeError as exc:
                raise RenderError(
                    "provider_submit_failed",
                    "Scene '%s': %s (%s)" % (title, exc.message, exc.code),
                )
            free_jobs[scene["id"]] = job["id"]
            titles[scene["id"]] = title
            continue
        params = dict(generation.get("params") or {})
        params.setdefault("prompt", generation.get("prompt") or scene.get("description") or scene.get("title") or "")
        params.setdefault("duration", scene.get("duration_hint") or 5)
        params.setdefault("aspect_ratio", settings.get("aspect_ratio") or "16:9")
        try:
            # Reference materials (product images, character sheets, the
            # reference video) may arrive as local studio media — providers
            # require public URLs, so materialize them through the provider's
            # own upload capability before validation.
            provider = _runner.registry.get(generation["provider"])
            params = _materialize_provider_params(provider, params, project.get("id"), render_id)
            job, _duplicate = _runner.submit(
                generation["provider"], generation["model_id"], params, auto_download=True
            )
        except RenderError:
            raise
        except Exception as exc:
            raise RenderError(
                "provider_submit_failed",
                "Scene '%s': %s" % (title, exc),
            )
        jobs[scene["id"]] = job["id"]
        titles[scene["id"]] = title
    if not jobs and not free_jobs:
        return
    waiting = len(jobs) + len(free_jobs)
    _update(render_id, status="waiting_media", stage="generate",
            detail="Waiting for %d generation job(s): %s." % (
                waiting, ", ".join(list(jobs.values()) + list(free_jobs.values()))),
            provider_jobs=list(jobs.values()) + list(free_jobs.values()))

    deadline = time.time() + MAX_PROVIDER_WAIT
    pending = dict(jobs)
    free_pending = dict(free_jobs)
    total_jobs = len(jobs) + len(free_jobs)

    def _media_progress(detail_suffix=""):
        done = total_jobs - len(pending) - len(free_pending)
        percent = 10 + int(55 * done / total_jobs) if total_jobs else 65
        _update(render_id, stage="generate",
                progress_percent=max(10, min(65, percent)),
                detail="Generated scene media %d/%d.%s" % (done, total_jobs, detail_suffix))

    _update(render_id, status="waiting_media", stage="generate", progress_percent=10,
            detail="Waiting for %d generation job(s): %s." % (
                total_jobs, ", ".join(list(jobs.values()) + list(free_jobs.values()))),
            provider_jobs=list(jobs.values()) + list(free_jobs.values()))
    while pending or free_pending:
        if _cancelled(render_id):
            _mark_cancelled(render_id, "Cancelled.")
            return
        if time.time() > deadline:
            raise RenderError("provider_timeout", "Generation jobs did not finish within one hour.")
        for scene_id, job_id in list(pending.items()):
            try:
                job = _runner.store.get(job_id)
            except Exception as exc:
                raise RenderError("provider_job_lost", "Provider job %s: %s" % (job_id, exc))
            if not job:
                raise RenderError("provider_job_lost", "Provider job %s was not found." % job_id)
            state = job.get("state")
            if state == "succeeded":
                media_ids = [o.get("media_id") for o in (job.get("outputs") or []) if o.get("media_id")]
                if not media_ids:
                    raise RenderError(
                        "provider_no_output",
                        "Provider job %s finished without downloadable media." % job_id,
                    )
                _attach_scene_media(project["id"], scene_id, media_ids[0])
                del pending[scene_id]
                _media_progress()
            elif state in ("failed", "cancelled"):
                error = job.get("error") or {}
                raise RenderError(
                    "provider_job_failed",
                    "Scene '%s': provider job %s %s (%s)." % (
                        titles.get(scene_id) or scene_id, job_id, state,
                        error.get("message") or error.get("code") or "no detail",
                    ),
                )
        for scene_id, job_id in list(free_pending.items()):
            try:
                snapshot = _free.job_status(job_id)
            except _free.FreeError as exc:
                raise RenderError("provider_job_lost", "Free job %s: %s" % (job_id, exc.message))
            if snapshot.get("state") == "succeeded":
                media_ids = [o.get("media_id") for o in (snapshot.get("outputs") or []) if o.get("media_id")]
                if not media_ids:
                    raise RenderError(
                        "provider_no_output",
                        "Free job %s finished without media." % job_id,
                    )
                _attach_scene_media(project["id"], scene_id, media_ids[0])
                # Honest degradation: when the free video chain fell through
                # to the text-only kinetic renderer, the product/character/
                # reference materials cannot appear in the clip — say so on
                # the render instead of completing silently.
                outputs = snapshot.get("outputs") or []
                engines = {str((o or {}).get("engine") or "") for o in outputs}
                has_materials = bool((project.get("product_media_ids") or [])
                                     or (project.get("model_media_ids") or []))
                if "local-kinetic" in engines and has_materials \
                        and any((s.get("kind") == "video") for s in (project.get("scenes") or [])):
                    try:
                        current = store.get_render(render_id)
                        _update(render_id, warnings=(current.get("warnings") or []) + [
                            "Video engine fell back to local kinetic text clips — "
                            "the product images, character sheet and reference "
                            "motion CANNOT be applied by this engine. Connect a "
                            "video model (Provider Setup: Higgsfield / MCP / a "
                            "Veo-capable Google key) for material-true video."])
                    except Exception:
                        pass
                del free_pending[scene_id]
                _media_progress()
            elif snapshot.get("state") == "failed":
                error = snapshot.get("error") or {}
                message = error.get("message") if isinstance(error, dict) else str(error)
                failed_scene = next(
                    (s for s in (project.get("scenes") or []) if s.get("id") == scene_id), None)
                if failed_scene and failed_scene.get("kind") == "image":
                    # Images are best-effort: a dead image provider (quota,
                    # credit gate) must not kill the video scene. Keep the
                    # scene in the render by attaching a deterministic local
                    # fallback still instead of dropping it (dropping every
                    # failed image scene collapsed the video to one still).
                    _fallback_image_for_scene(
                        render_id, project, failed_scene,
                        titles.get(scene_id) or failed_scene.get("title") or scene_id,
                        message,
                    )
                    del free_pending[scene_id]
                    _media_progress(" One image scene used a fallback still.")
                    continue
                raise RenderError(
                    "provider_job_failed",
                    "Scene '%s': %s (%s)" % (
                        titles.get(scene_id) or scene_id, message,
                        error.get("code") if isinstance(error, dict) else "free_error",
                    ),
                )
        if pending or free_pending:
            time.sleep(POLL_INTERVAL)
    _update(render_id, detail="All scene media is ready.", progress_percent=66,
            provider_jobs=list(jobs.values()) + list(free_jobs.values()))


def _ensure_voiceover(render_id, project):
    """Synthesize the narration voiceover for YouTube projects with edge-tts.

    The narration is the scenes' real script text. The generated mp3 becomes
    the project's voiceover track and the synced SRT becomes burned captions,
    so the assembled video actually speaks its script instead of playing as a
    silent clip. Failures are honest render failures — a narrated video
    without its narration is a broken deliverable, never shipped silently.
    """
    if (project.get("division") or "") != "youtube":
        return
    audio = project.get("audio") or {}
    if audio.get("voiceover_media_id"):
        return
    from . import youtube_production
    from . import youtube_scripts

    narration = "\n\n".join(
        cleaned
        for cleaned in (
            youtube_scripts.clean_narration(scene.get("description"))
            for scene in (project.get("scenes") or [])
        )
        if cleaned
    ).strip()
    if not narration:
        return
    selection = youtube_production.resolve_voiceover_selection(project)
    provider = str(selection.get("provider") or "edge")
    model_id = str(selection.get("model_id") or "")
    voice = str(selection.get("voice_id") or "")

    def _provider_label(pid):
        if pid == "edge":
            return "edge-tts"
        return str(pid or "tts")

    _update(render_id, stage="voiceover", progress_percent=68,
            detail="Synthesizing the narration voiceover (%s · %s · %s)." % (
                _provider_label(provider), model_id or "default model",
                voice or "default voice"))

    def _voice_progress(detail):
        try:
            _update(render_id, detail=str(detail)[:400])
        except Exception:
            pass

    result = None
    last_error = None
    # The edge-tts service occasionally drops a connection (close code 1006,
    # transient by the tool's own guidance) — one honest retry.
    for attempt in (1, 2):
        try:
            result = youtube_production.synthesize_project_voiceover(
                project, narration[:30000], on_progress=_voice_progress)
            break
        except Exception as exc:
            last_error = exc
            if attempt == 1:
                time.sleep(2.0)
    if result is None:
        message = str(getattr(last_error, "message", None) or last_error)
        raise RenderError(
            "voiceover_failed",
            "Voiceover synthesis failed (%s): %s" % (voice or provider, message[:300]),
        )
    selection = result.get("selection") or selection
    provider = str(result.get("provider") or selection.get("provider") or "edge")
    model_id = str(result.get("model_id") or selection.get("model_id") or "")
    voice = str(
        result.get("voice") or result.get("requested_voice")
        or selection.get("voice_id") or voice or "")
    out_dir = result.get("out_dir") or ""
    audio_path = result.get("audio_path") or ""
    if not audio_path and out_dir:
        for candidate_name in ("voice.mp3", "voice.wav", "voice.m4a", "voice.ogg"):
            candidate = os.path.join(out_dir, candidate_name)
            if os.path.isfile(candidate):
                audio_path = candidate
                break
    if not audio_path or not os.path.isfile(audio_path):
        raise RenderError("voiceover_failed", "Voiceover synthesis produced no audio file.")
    try:
        with open(audio_path, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        raise RenderError("voiceover_failed", "Voiceover audio could not be read: %s" % exc)
    ext = os.path.splitext(audio_path)[1].lower()
    if ext not in (".mp3", ".wav", ".m4a", ".ogg"):
        ext = ".mp3" if provider == "edge" else ".wav"
    content_type = str(result.get("content_type") or "").split(";", 1)[0].strip().lower()
    if not content_type.startswith("audio/"):
        content_type = {
            ".mp3": "audio/mpeg",
            ".wav": "audio/wav",
            ".m4a": "audio/mp4",
            ".ogg": "audio/ogg",
        }.get(ext, "audio/mpeg")
    meta = {
        "title": "%s — narration voiceover" % (project.get("title") or "Production"),
        "role": "voiceover",
        "provider": "edge-tts" if provider == "edge" else provider,
        "model_id": model_id or (voice if provider == "edge" else None),
        "voice_id": voice or None,
        "engine": result.get("engine") or provider,
        "job_id": render_id,
    }
    media_record = studio_media.add_bytes(
        data,
        content_type,
        kind="audio",
        filename="%s-voiceover%s" % (project["id"], ext),
        meta={k: v for k, v in meta.items() if v is not None},
    )
    patch = {
        "audio": dict(audio, voiceover_media_id=media_record["id"]),
        "updated_at": common.now(),
        "updated_iso": common.iso(),
    }
    srt_path = result.get("out_srt") or ""
    if not srt_path and out_dir:
        candidate_srt = os.path.join(out_dir, "captions.srt")
        if os.path.isfile(candidate_srt):
            srt_path = candidate_srt
    if srt_path and os.path.isfile(srt_path):
        try:
            size = os.path.getsize(srt_path)
            if 0 < size <= 2 * 1024 * 1024:
                with open(srt_path, "r", encoding="utf-8", errors="replace") as handle:
                    srt_text = handle.read()
                if "-->" in srt_text:
                    # Inline captions travel with the project and are burned
                    # during assembly (same path as owner-attached SRT).
                    patch["audio"]["captions_srt"] = srt_text.strip() + "\n"
        except OSError:
            pass  # captions stay off; the voiceover itself is the deliverable
    from . import genesis

    genesis.store.update_project(project["id"], patch)
    project["audio"] = patch["audio"]
    voice_warnings = [str(w).strip() for w in (result.get("warnings") or []) if str(w).strip()]
    final_update = {
        "stage": "voiceover",
        "progress_percent": 76,
        "detail": "Voiceover ready (%s %s) — media %s." % (
            _provider_label(provider), voice or model_id or provider, media_record["id"]),
    }
    if voice_warnings:
        try:
            existing_warnings = list(store.get_render(render_id).get("warnings") or [])
        except Exception:
            existing_warnings = []
        final_update["warnings"] = _merge_warnings(existing_warnings, voice_warnings)
    _update(render_id, **final_update)


def _attach_scene_media(project_id, scene_id, media_id):
    from . import genesis

    project = genesis.store.get_project(project_id)
    scenes = []
    for scene in project.get("scenes") or []:
        if scene.get("id") == scene_id:
            scene = dict(scene)
            scene["media_id"] = media_id
            scene["status"] = "ready"
        scenes.append(scene)
    genesis.store.update_project(project_id, {
        "scenes": scenes,
        "updated_at": common.now(),
        "updated_iso": common.iso(),
    })


# ---------------------------------------------------------------------------
# FFmpeg assembly
# ---------------------------------------------------------------------------
def _probe_clip(path):
    try:
        data = probe(path)
    except RenderError:
        return {"has_audio": False, "duration": 0.0}
    has_audio = any(stream.get("codec_type") == "audio" for stream in data.get("streams") or [])
    duration = 0.0
    try:
        duration = float(data.get("format", {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    for stream in data.get("streams") or []:
        if stream.get("codec_type") == "video" and stream.get("duration"):
            try:
                duration = max(duration, float(stream["duration"]))
            except (TypeError, ValueError):
                pass
    return {"has_audio": has_audio, "duration": duration}


_SRT_TIME = re.compile(
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})"
)


def _srt_seconds(hours, minutes, seconds, fraction):
    return (
        int(hours) * 3600
        + int(minutes) * 60
        + int(seconds)
        + int(str(fraction).ljust(3, "0")[:3]) / 1000.0
    )


def parse_srt_cues(text):
    """Parse SRT cue timings without trusting or rewriting the text."""
    cues = []
    for block in re.split(r"\r?\n\s*\r?\n", str(text or "").strip()):
        match = _SRT_TIME.search(block)
        if not match:
            continue
        groups = match.groups()
        start = _srt_seconds(*groups[:4])
        end = _srt_seconds(*groups[4:])
        body = block[match.end():].strip().replace("\r", "")
        cues.append({"start": start, "end": end, "text": body})
    return cues


def caption_text(audio):
    """Return the SRT text for a project, reading an attached captions file.

    Raises ``RenderError`` when the referenced media is missing, unreadable
    or is not UTF-8 SRT. Nothing is silently ignored: a captions file the
    owner attached must either be burned or reported as a real failure.
    """
    audio = audio or {}
    text = audio.get("captions_srt")
    if text:
        return str(text)
    media_id = audio.get("captions_media_id")
    if not media_id:
        return None
    record = studio_media.find(media_id)
    if record is None:
        raise RenderError(
            "captions_missing",
            "Captions media %s is missing from the library." % media_id,
        )
    try:
        path, _ = studio_media.open_path(media_id)
    except studio_media.MediaError as exc:
        raise RenderError("captions_missing", str(exc))
    try:
        size = os.path.getsize(path)
        if size > 2 * 1024 * 1024:
            raise RenderError("captions_invalid", "Captions file is larger than 2 MB.")
        with open(path, "rb") as handle:
            raw = handle.read(2 * 1024 * 1024 + 1)
    except OSError as exc:
        raise RenderError("captions_missing", "Captions file could not be read: %s" % exc)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise RenderError("captions_invalid", "Captions file must be UTF-8 SRT text.")
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if "-->" not in text or not parse_srt_cues(text):
        raise RenderError(
            "captions_invalid",
            "Captions media %s is not a valid SRT file (no cue timings found)." % media_id,
        )
    return text + "\n"


def caption_sync(text, duration=None):
    """Check cue timings against the rendered duration.

    Returns ``(status, detail)`` using the same pass/warn/fail vocabulary as
    the quality review. This is evidence from the caption file and the real
    probe, not an estimate.
    """
    cues = parse_srt_cues(text)
    if not cues:
        return "fail", "No valid SRT cues were found."
    invalid = [cue for cue in cues if cue["end"] <= cue["start"]]
    if invalid:
        return "fail", "%d cue(s) have an end time at or before their start time." % len(invalid)
    first = min(cue["start"] for cue in cues)
    last = max(cue["end"] for cue in cues)
    if duration:
        if last > duration + 1.0:
            return "warn", (
                "Last caption ends at %.2fs but the video is %.2fs — late cues will not display."
                % (last, duration)
            )
        if first > 2.0 and duration > 3.0:
            return "warn", (
                "First caption starts at %.2fs; the opening has no captions." % first
            )
        return "pass", "%d cue(s); %.2fs–%.2fs within the %.2fs video." % (
            len(cues), first, last, duration
        )
    return "pass", "%d cue(s); timings are internally valid." % len(cues)


def _escape_filter_path(path):
    """Escape a filesystem path for use inside an ffmpeg filter string."""
    text = str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    return text


def _assemble(ffmpeg, record, manifest):
    """Run the real ffmpeg assembly.

    Returns ``(output_bytes, warnings, captions_burned, duration_seconds)``.
    The output lives inside a temp workspace that is removed afterwards, so
    the bytes (and their probed metadata) are read before the cleanup.
    """
    warnings = []
    clips = manifest["clips"]
    settings = manifest["settings"]
    width = int(settings.get("width") or 1920)
    height = int(settings.get("height") or 1080)
    fps = int(settings.get("fps") or 30)

    with tempfile.TemporaryDirectory(prefix="genesis-render-", dir=store.TMP_DIR) as workdir:
        inputs = []
        filters = []
        concat_pairs = []
        concat_audio = []
        segment_durations = []
        probed = [_probe_clip(clip["path"]) for clip in clips]
        # ffmpeg input indices are positional. Silent lavfi inputs are added
        # between clip inputs whenever a clip has no audio track, so the index
        # of a clip's own (video/audio) streams is not necessarily its position
        # in the timeline. Track it explicitly instead of assuming index==clip.
        next_input = 0

        for index, clip in enumerate(clips):
            is_image = clip.get("kind") == "image"
            # A record may be mislabeled (e.g. an mp4 stored through an
            # image-upload path). Real still images have no container
            # duration; anything with a real duration is a video.
            if is_image and probed[index]["duration"]:
                is_image = False
            # Still images are held for their scene duration (or a 4s
            # default); video clips play for their real probed length.
            display_duration = float(clip.get("duration_hint") or 0) if is_image else None
            if is_image and not display_duration:
                display_duration = 4.0
            video_input = next_input
            if is_image:
                # Single-frame input + zoompan: the still fills the frame and
                # gets a slow cinematic push/pull (alternating per scene) for
                # its whole narration-timed duration instead of sitting
                # frozen on screen.
                inputs += ["-i", clip["path"]]
                next_input += 1
                frames = max(int(round(display_duration * fps)), fps)  # >= 1s
                if index % 2 == 0:
                    zoom_expr = "min(1.0+0.10*on/%d,1.10)" % frames
                else:
                    zoom_expr = "max(1.10-0.10*on/%d,1.0)" % frames
                filters.append(
                    "[%d:v]scale=%d:%d:force_original_aspect_ratio=increase,"
                    "crop=%d:%d,zoompan=z='%s':d=%d:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                    "s=%dx%d:fps=%d,format=yuv420p[v%d]"
                    % (video_input, width, height, width, height, zoom_expr, frames,
                       width, height, fps, index)
                )
            else:
                inputs += ["-i", clip["path"]]
                next_input += 1
                filters.append(
                    "[%d:v]scale=%d:%d:force_original_aspect_ratio=decrease,"
                    "pad=%d:%d:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=%d,format=yuv420p[v%d]"
                    % (video_input, width, height, width, height, fps, index)
                )
            segment_durations.append(display_duration if is_image else max(0.5, probed[index]["duration"] or 1.0))
            concat_pairs.append("[v%d]" % index)
            if probed[index]["has_audio"]:
                filters.append(
                    "[%d:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a%d]"
                    % (video_input, index)
                )
            else:
                # Silent input for clips without audio keeps concat a=1 valid.
                inputs += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
                silent_input = next_input
                next_input += 1
                segment = display_duration if is_image else max(0.5, probed[index]["duration"] or 1.0)
                filters.append(
                    "[%d:a]atrim=duration=%.3f,asetpts=PTS-STARTPTS,aresample=44100,"
                    "aformat=sample_fmts=fltp:channel_layouts=stereo[a%d]"
                    % (silent_input, segment, index)
                )
            concat_audio.append("[a%d]" % index)

        n = len(clips)
        # concat expects its inputs interleaved per segment: v0,a0,v1,a1,...
        concat_inputs = "".join(
            "%s%s" % (concat_pairs[i], concat_audio[i]) for i in range(n)
        )
        filters.append("%sconcat=n=%d:v=1:a=1[vcat][acat]" % (concat_inputs, n))

        final_video = "[vcat]"
        final_audio = "[acat]"

        voiceover = (manifest["audio_tracks"] or {}).get("voiceover_media_id")
        music = (manifest["audio_tracks"] or {}).get("music_media_id")

        # Keep the narration intact: when the synthesized voiceover runs
        # longer than the visual timeline, the video holds its last frame
        # until the narration ends instead of cutting the voice mid-word.
        if voiceover:
            vo_duration = _probe_clip(voiceover["path"])["duration"] or 0.0
            timeline = sum(segment_durations) if segment_durations else 0.0
            extra = vo_duration - timeline
            if extra > 0.75:
                filters.append("[vcat]tpad=stop_mode=clone:stop_duration=%.3f[vext]" % extra)
                filters.append("[acat]apad=pad_dur=%.3f[aext]" % (extra + 0.25))
                final_video = "[vext]"
                final_audio = "[aext]"

        if voiceover or music:
            parts = ["[%s]" % final_audio[1:-1]]
            if voiceover:
                inputs += ["-i", voiceover["path"]]
                voiceover_input = next_input
                next_input += 1
                filters.append(
                    "[%d:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[xvoice]"
                    % voiceover_input
                )
                parts.append("[xvoice]")
            if music:
                inputs += ["-i", music["path"]]
                music_input = next_input
                next_input += 1
                # Background music sits under the voiceover instead of
                # competing with it at full scale.
                filters.append(
                    "[%d:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                    "volume=0.25[xmusic]" % music_input
                )
                parts.append("[xmusic]")
            # duration=first pins the mix to the (narration-padded) timeline,
            # so a longer music bed can never extend the video past the voice.
            filters.append(
                "%samix=inputs=%d:duration=first:dropout_transition=2[amix]"
                % ("".join(parts), len(parts))
            )
            final_audio = "[amix]"

        burned = False
        captions_srt = manifest.get("captions_srt")
        if captions_srt and not _subtitles_filter_available(ffmpeg):
            warnings.append("Captions could not be burned: this ffmpeg build has no subtitles filter.")
        elif captions_srt:
            srt_path = os.path.join(workdir, "captions.srt")
            with open(srt_path, "w", encoding="utf-8") as handle:
                handle.write(captions_srt)
            style = "FontSize=20,Outline=1,MarginV=30"
            filters.append(
                "[%s]subtitles=filename='%s':force_style='%s'[vcap]"
                % (final_video[1:-1], _escape_filter_path(srt_path), style)
            )
            final_video = "[vcap]"
            burned = True

        encoder = _h264_encoder(ffmpeg)
        output_path = os.path.join(workdir, "output.mp4")
        command = [ffmpeg, "-hide_banner", "-y"]
        command += inputs
        command += [
            "-filter_complex", ";".join(filters),
            "-map", final_video, "-map", final_audio,
            "-c:v", encoder,
            "-pix_fmt", "yuv420p",
            "-r", str(fps),
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
        ]
        if encoder != "libx264":
            warnings.append("Encoded with %s (libx264 was not available in this ffmpeg build)." % encoder)
        command.append(output_path)

        _update(record["id"], detail="Running ffmpeg (%s, %d clip(s))." % (encoder, n))
        code, _, stderr = _run(command, timeout=FFMPEG_TIMEOUT)
        if code != 0:
            detail = (stderr or "").strip().splitlines()
            raise RenderError(
                "ffmpeg_failed",
                "ffmpeg exited with code %d: %s" % (code, detail[-1][:400] if detail else "no output"),
                500,
            )
        # Probe the real output, then read the bytes before the temp dir goes away.
        out_probe = probe(output_path)
        output_duration = None
        try:
            output_duration = float(out_probe.get("format", {}).get("duration") or 0) or None
        except (TypeError, ValueError):
            pass
        if not output_duration:
            output_duration = sum(info["duration"] for info in probed) or None
        with open(output_path, "rb") as handle:
            data = handle.read()
        return data, warnings, burned, output_duration
