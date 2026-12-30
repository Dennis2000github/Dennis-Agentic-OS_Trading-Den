"""MOTION DNA — reference-video reconstruction workflow for Ads Studio.

One unified workflow, inserted into the existing Ads Intelligence stack
(no second production system, no new platform):

    Stage 1  Reference intake          (media library / yt-dlp + ffprobe)
    Stage 2  Visual & motion deconstruction
                                       (keyframe extraction + Gemini vision,
                                       structural fallback, confidence labels)
    Stage 3  Replacement configuration (character library + product images)
    Stage 4  Semantic action translation
                                       (LLM with a deterministic fallback)
    Stage 5  Reconstruction package    (11 sections, model-independent)
             + guardrails + approvals  (stage-level, blocking)
    Stage 6  GENESIS production handoff
                                       (genesis.create_project + render)
    Loop     Evaluation → diagnosis → improvement versions
                                       (baseline never overwritten)

Reuses: skill_media (probe/scenes/frames), studio_media (library),
skill_builder vision chain, ads_characters (subject mode), ads_products
(product images), genesis + genesis_render (production), studio_llm (text),
vault skill storage with version bumps.

Storage: ``data/studio/ads_motion_dna.json`` — atomic 0600 writes.
Skills:  atomic ``vault/Skills/motion-dna-<slug>/SKILL.md`` writes.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import uuid
from datetime import datetime, timezone

from . import config
from . import skill_media

try:  # resolve the Vault skills root dynamically (tests relocate the Vault)
    from . import skill_access

    def _skills_root():
        return skill_access.VAULT_SKILLS_ROOT()
except Exception:  # pragma: no cover - direct fallback
    def _skills_root():
        return os.path.join(config.VAULT_DIR, "Skills")

DATA_DIR = os.path.join(config.DATA_DIR, "studio")
STORE_FILE = os.path.join(DATA_DIR, "ads_motion_dna.json")
SCHEMA_VERSION = 1

#: Workable generation range (mirrors ads_references contract).
MIN_DURATION_SECONDS = 10
MAX_DURATION_SECONDS = 60

#: Keyframe sampling for the deconstruction pass (bounded cost).
MAX_ANALYSIS_FRAMES = 10
FRAME_WIDTH = 768

#: Statuses. Each stage validates its own output before the next opens.
STATUS_INTAKE = "intake"
STATUS_ANALYZING = "analyzing"
STATUS_DECONSTRUCTED = "deconstructed"
STATUS_MAPPED = "mapped"
STATUS_TRANSLATED = "translated"
STATUS_COMPILED = "compiled"
STATUS_IN_PRODUCTION = "in_production"
STATUS_EVALUATED = "evaluated"
STATUS_FAILED = "failed"

#: Translation modes.
PRESERVE = "preserve"
RETARGET = "retarget"

#: Approval kinds that block production until the owner resolves them.
BLOCKING_KINDS = ("action_incompatibility", "low_confidence_analysis",
                  "choreography_change", "structural_only_analysis",
                  "baseline_change")

#: Link platforms accepted for reference intake (mirrors ads_references).
LINK_PLATFORMS = {
    "youtube": ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    "tiktok": ("tiktok.com",),
    "facebook": ("facebook.com", "fb.watch", "fb.com"),
}

#: Evaluation dimensions. A critical failure in a MANDATORY dimension fails
#: the whole evaluation even when every other dimension passes.
EVALUATION_DIMENSIONS = (
    "character_identity", "product_fidelity", "motion_similarity",
    "clothing_consistency", "accessory_consistency",
    "action_translation_accuracy", "temporal_consistency",
    "camera_consistency",
)
MANDATORY_DIMENSIONS = ("product_fidelity",)

_lock = threading.RLock()


class MotionDnaError(Exception):
    def __init__(self, message, code="motion_dna_error", status=400):
        super().__init__(message)
        self.code = code
        self.status = status


# ---------------------------------------------------------------------------
# store helpers (ads_references pattern)
# ---------------------------------------------------------------------------
def _iso_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomic_write(path, data):
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _read_store():
    if not os.path.isfile(STORE_FILE):
        return {"schema_version": SCHEMA_VERSION, "projects": []}
    try:
        with open(STORE_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except Exception:
        return {"schema_version": SCHEMA_VERSION, "projects": []}
    if not isinstance(data, dict):
        return {"schema_version": SCHEMA_VERSION, "projects": []}
    data.setdefault("schema_version", SCHEMA_VERSION)
    data.setdefault("projects", [])
    return data


def _write_store(data):
    data["schema_version"] = SCHEMA_VERSION
    data["updated_iso"] = _iso_now()
    _atomic_write(STORE_FILE, data)


def _public(project):
    out = dict(project)
    out["pending_approvals"] = [a for a in (project.get("approvals") or [])
                                if not a.get("resolved")]
    return out


def _update(project_id, mutator):
    with _lock:
        store = _read_store()
        projects = store.get("projects") or []
        target = None
        for project in projects:
            if project.get("id") == project_id:
                target = project
                break
        if target is None:
            raise MotionDnaError("Unknown Motion DNA project: %s" % project_id,
                                 "project_not_found", 404)
        mutator(target)
        target["updated_iso"] = _iso_now()
        store["projects"] = projects
        _write_store(store)
        return _public(target)


def _get(project_id):
    with _lock:
        store = _read_store()
        for project in store.get("projects") or []:
            if project.get("id") == project_id:
                return project
    raise MotionDnaError("Unknown Motion DNA project: %s" % project_id,
                         "project_not_found", 404)


def _slug_for(project):
    signature = "%s|%s|%s" % (project.get("reference", {}).get("source_type"),
                              project.get("reference", {}).get("source_url"),
                              project.get("reference", {}).get("media_id"))
    digest = hashlib.sha1(signature.encode("utf-8")).hexdigest()[:10]
    return "motion-dna-" + digest


# ---------------------------------------------------------------------------
# shared helpers
# ---------------------------------------------------------------------------
def _ytdlp_argv():
    argv = skill_media.ytdlp_command()
    if argv:
        return argv
    from shutil import which
    exe = which("yt-dlp")
    if exe:
        return [exe]
    return None


def _resolve_link(url):
    """Validate a reference link and return (platform, url)."""
    host = str(url or "").lower()
    for platform, hosts in LINK_PLATFORMS.items():
        if any(needle in host for needle in hosts):
            return platform, url
    return None, url


def _media_path(media_id):
    """Resolve a media library id to a local path + record."""
    from . import studio_media as media
    record = media.find(media_id)
    if record is None:
        raise MotionDnaError("Media %s was not found in the library." % media_id,
                             "media_not_found", 404)
    path, opened = media.open_path(media_id)
    return path, opened or record


def _require_media_ids(ids, field):
    """Every referenced media id must exist (product fidelity + character)."""
    from . import studio_media as media
    clean = []
    for media_id in ids or []:
        media_id = str(media_id or "").strip()
        if not media_id:
            continue
        if media.find(media_id) is None:
            raise MotionDnaError(
                "%s references media %s which is not in the Studio media library."
                % (field, media_id), "media_not_found", 404)
        clean.append(media_id)
    return clean[:8]


# ---------------------------------------------------------------------------
# Stage 1 — reference intake
# ---------------------------------------------------------------------------
def create_project(payload):
    """Receive a reference video (upload media id or platform link) and probe
    its technicals. Unreadable/unsupported media is rejected with a clear
    explanation — never silently accepted."""
    payload = payload if isinstance(payload, dict) else {}
    source_type = str(payload.get("source_type") or "").strip()
    if source_type not in ("upload", "link"):
        raise MotionDnaError("source_type must be 'upload' or 'link'.",
                             "invalid_source_type")
    name = str(payload.get("name") or "").strip()[:120] or None
    recommendation_id = str(payload.get("recommendation_id") or "").strip() or None

    now = _iso_now()
    project = {
        "id": "mdna_" + uuid.uuid4().hex[:16],
        "name": name,
        "status": STATUS_INTAKE,
        "reason": None,
        "recommendation_id": recommendation_id,
        "reference": {
            "source_type": source_type,
            "source_platform": "local",
            "source_url": None,
            "media_id": None,
            "duration": None, "width": None, "height": None,
            "aspect_ratio": None, "fps": None, "has_audio": None,
        },
        "deconstruction": None,
        "mapping": None,
        "translation": None,
        "package": None,
        "baseline_package": None,
        "guardrails": None,
        "approvals": [],
        "production": None,
        "production_jobs": [],
        "evaluation": None,
        "versions": [],
        "skill_slug": None,
        "skill_version": 1,
        "created_iso": now,
        "updated_iso": now,
    }

    if source_type == "upload":
        media_id = str(payload.get("media_id") or "").strip()
        if not media_id:
            raise MotionDnaError("An uploaded video (media id) is required.",
                                 "media_required")
        path, record = _media_path(media_id)
        if (record.get("kind") or "").lower() != "video":
            raise MotionDnaError("The attached media is not a video.",
                                 "not_a_video")
        project["reference"]["media_id"] = media_id
        project["name"] = name or record.get("title") or record.get("filename") \
            or "Reference video"
    else:
        url = str(payload.get("url") or "").strip()
        if not url:
            raise MotionDnaError("A video link is required.", "url_required")
        platform, _url = _resolve_link(url)
        if not platform:
            raise MotionDnaError(
                "Only TikTok, YouTube and Facebook video links are supported "
                "for reference links — upload the file directly instead.",
                "unsupported_platform")
        project["reference"]["source_type"] = "link"
        project["reference"]["source_platform"] = platform
        project["reference"]["source_url"] = url
        project["name"] = name or "%s reference" % platform.capitalize()

    project["skill_slug"] = _slug_for(project)

    # Probe synchronously — it is fast and decides viability up front.
    local_path = _local_reference_path(project)
    try:
        probed = skill_media.probe(local_path)
    except Exception as exc:
        raise MotionDnaError(
            "The reference video could not be read by ffprobe: %s" % exc,
            "unreadable_media")
    if not probed or not probed.get("duration_seconds"):
        raise MotionDnaError(
            "The reference video has no readable video stream (it may be "
            "audio-only, corrupted, or an unsupported codec).",
            "unreadable_media")
    duration = float(probed.get("duration_seconds") or 0)
    if duration > MAX_DURATION_SECONDS * 4:
        raise MotionDnaError(
            "The reference video is %.0fs long — reconstruction works on "
            "short-form clips up to ~%ds. Trim the clip first." % (
                duration, MAX_DURATION_SECONDS * 4),
            "reference_too_long")
    streams = skill_media.stream_info(local_path)
    reference = project["reference"]
    reference.update({
        "duration": round(duration, 2),
        "width": probed.get("width"),
        "height": probed.get("height"),
        "aspect_ratio": skill_media._aspect(probed.get("width"), probed.get("height"))
        if probed.get("width") and probed.get("height") else None,
        "fps": probed.get("fps") or None,
        "has_audio": bool(streams.get("audio_codec")),
    })

    with _lock:
        store = _read_store()
        projects = store.get("projects") or []
        projects.insert(0, project)
        store["projects"] = projects
        _write_store(store)
    return _public(project)


def _local_reference_path(project):
    """The reference video's local path — downloading links on demand."""
    reference = project.get("reference") or {}
    if reference.get("source_type") == "upload":
        path, _record = _media_path(reference.get("media_id"))
        return path
    # Link: download the first stretch once, ingest into the media library,
    # then behave exactly like an upload (every later use reads the copy).
    if reference.get("media_id"):
        path, _record = _media_path(reference.get("media_id"))
        return path
    url = reference.get("source_url") or ""
    argv = _ytdlp_argv()
    if not argv:
        raise MotionDnaError(
            "yt-dlp is not available on the server — install it to use links, "
            "or upload the video file directly.", "ytdlp_unavailable")
    out_dir = tempfile.mkdtemp(prefix="motion-dna-")
    try:
        from . import skill_sources
        try:
            skill_sources.validate_public_url(url)
        except Exception as exc:
            raise MotionDnaError("Link rejected: %s" % exc, "link_rejected")
        path, error = skill_media.download_section(url, out_dir,
                                                   max_seconds=MAX_DURATION_SECONDS,
                                                   ytdlp_argv=argv)
        if not path:
            raise MotionDnaError(error or "The video could not be downloaded.",
                                 "download_failed")
        streams = skill_media.stream_info(path)
        if not streams.get("video_codec"):
            raise MotionDnaError(
                "The link only contains audio — no video stream (the post is "
                "likely a photo/slideshow post, or the video is region/age "
                "locked). Paste a direct video URL instead.", "audio_only")
        if streams.get("video_codec") in ("hevc", "hvc1", "hvc1.1", "hvc1.2"):
            transcoded, transcode_error = skill_media.transcode_to_h264(path, out_dir)
            if not transcoded:
                raise MotionDnaError(
                    "The video is HEVC and could not be transcoded: %s"
                    % transcode_error, "transcode_failed")
            path = transcoded
        with open(path, "rb") as handle:
            data = handle.read()
        from . import studio_media as media
        guessed = "video/mp4"
        if path.lower().endswith(".webm"):
            guessed = "video/webm"
        elif path.lower().endswith(".mov"):
            guessed = "video/quicktime"
        record = media.add_bytes(data, guessed, kind="video",
                                 filename=os.path.basename(path) or "reference.mp4",
                                 meta={"provider": "motion_dna", "role": "input",
                                       "source_url": url})
        reference["media_id"] = record["id"]
        return media.open_path(record["id"])[0]
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Stage 2 — visual & motion deconstruction
# ---------------------------------------------------------------------------
def analyze(project_id):
    """Run the deconstruction pass in the background. Returns the project
    immediately (status ``analyzing``); poll for ``deconstructed``/``failed``."""
    project = _get(project_id)
    if project.get("status") == STATUS_ANALYZING:
        return _public(project)
    if project.get("status") not in (STATUS_INTAKE, STATUS_FAILED,
                                     STATUS_DECONSTRUCTED):
        raise MotionDnaError(
            "This project already passed analysis (status %s)."
            % project.get("status"), "invalid_stage", 409)
    _update(project_id, lambda p: p.update({"status": STATUS_ANALYZING,
                                            "reason": None}))
    thread = threading.Thread(target=_analyze_worker, args=(project_id,),
                              daemon=True)
    thread.start()
    return _public(_get(project_id))


def _extract_reference_frames(local_path, duration):
    """Dense keyframes + transition frames — the bounded evidence set."""
    try:
        scenes, _err = skill_media.detect_scenes(local_path, duration=duration)
    except Exception:
        scenes = []
    stamps = skill_media.plan_sampling(duration, max_frames=MAX_ANALYSIS_FRAMES,
                                       min_gap=0.4)
    # One frame shortly after every hard cut — transitions carry the motion.
    for scene in (scenes or [])[1:5]:
        stamp = round(float(scene.get("start") or 0) + 0.4, 2)
        if stamp < duration and all(abs(stamp - s) > 0.35 for s in stamps):
            stamps.append(stamp)
    stamps = sorted(stamps)[:MAX_ANALYSIS_FRAMES + 4]
    out_dir = skill_media.temp_dir(prefix="motion-dna-frames-")
    frames, error = skill_media.extract_frames(local_path, stamps, out_dir,
                                               width=FRAME_WIDTH)
    return frames, scenes, error, out_dir


def _vision_deconstruct(local_path, duration, frame_meta, scenes, character_hint):
    """One Gemini call over the keyframes producing the structured
    deconstruction JSON. Raises when vision is unavailable."""
    from . import skill_builder
    env = skill_builder._load_env()
    if not (env.get("GEMINI_API_KEY") or "").strip():
        raise MotionDnaError("GEMINI_API_KEY is not configured.",
                             "vision_unavailable", 400)
    parts = []
    for frame in frame_meta:
        part = skill_builder._image_part(frame["path"])
        if part:
            parts.append(part)
    scene_lines = " → ".join("%.1fs" % float(s.get("start") or 0)
                              for s in (scenes or [])[:12]) or "none detected"
    stamp_lines = ", ".join("%.1fs" % float(f["t"]) for f in frame_meta)
    prompt = (
        "You are the eyes of the MOTION DNA reconstruction workflow. These are "
        "keyframes (in order) extracted from one reference video. Frame times: "
        "%s. Hard-cut scene boundaries: %s. Total duration: %.1fs.\n\n"
        "Deconstruct the video's presentation for a shot-accurate recreation "
        "with a REPLACEMENT character and REPLACEMENT product. Return STRICT "
        "JSON only (no markdown fences) with exactly this shape:\n"
        '{"summary": str, "confidence": 0.0-1.0, '
        '"character": {"present": bool, "description": str, "body_position": str, '
        '"movements": [str], "expression": str, "confidence": 0.0-1.0}, '
        '"clothing": {"category": str, "color": str, "pattern": str, "fit": str, '
        '"movement": str, "presentation": str, "confidence": 0.0-1.0}, '
        '"accessories": [{"type": str, "appearance": str, "handling": '
        '"held|worn|displayed|removed", "interaction": str, "confidence": 0.0-1.0}], '
        '"camera": {"framing": str, "angle": str, "movement": str, "zoom": str, '
        '"confidence": 0.0-1.0}, '
        '"environment": {"background": str, "lighting": str, "confidence": 0.0-1.0}, '
        '"timeline": [{"start": seconds, "end": seconds, "action": str, '
        '"intent": str, "product_interaction": bool, "confidence": 0.0-1.0}]}\n\n'
        "Rules: describe ONLY what is observable across the frames; mark low "
        "confidence (<= 0.4) where frames are ambiguous; never invent brands, "
        "text, or details not visible; the timeline must cover the whole video "
        "in order with 3-8 actions, each with a short semantic intent phrase "
        "(e.g. 'present product', 'display full garment', 'highlight detail', "
        "'wear transition', 'showcase final look').%s" % (
            stamp_lines, scene_lines, duration,
            ("\nA reference image of the intended REPLACEMENT character is "
             "attached last — use it only as context for how identity will be "
             "swapped, not as part of the reference video's description."
             if character_hint else ""))
    )
    if character_hint:
        part = skill_builder._image_part(character_hint)
        if part:
            parts.append(part)
    parts.append({"text": prompt})
    text, model = skill_builder._gemini_parts(env, parts, temperature=0.2,
                                              max_tokens=4096)
    return _parse_json_object(text), model


def _parse_json_object(text):
    """Extract the first JSON object from a model response."""
    cleaned = re.sub(r"```(?:json)?", "", str(text or ""))
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end <= start:
        raise MotionDnaError("The vision model did not return JSON.",
                             "vision_parse_failed")
    try:
        data = json.loads(cleaned[start:end + 1])
    except ValueError as exc:
        raise MotionDnaError("The vision JSON could not be parsed: %s" % exc,
                             "vision_parse_failed")
    if not isinstance(data, dict):
        raise MotionDnaError("The vision JSON is not an object.",
                             "vision_parse_failed")
    return data


def _structural_deconstruction(duration, scenes):
    """Honest no-vision fallback: structure only, explicit gaps."""
    return {
        "summary": "Structural analysis only — visual model unavailable.",
        "confidence": 0.3,
        "vision_quality": "structural",
        "character": {"present": None, "description": "", "body_position": "",
                      "movements": [], "expression": "", "confidence": 0.2},
        "clothing": {"category": "", "color": "", "pattern": "", "fit": "",
                     "movement": "", "presentation": "", "confidence": 0.2},
        "accessories": [],
        "camera": {"framing": "", "angle": "", "movement": "", "zoom": "",
                   "confidence": 0.2},
        "environment": {"background": "", "lighting": "", "confidence": 0.2},
        "timeline": [
            {"start": round(float(s.get("start") or 0), 2),
             "end": round(float(s.get("end") or duration), 2),
             "action": "Scene beat %d (structure only — visual detail "
                       "unavailable)" % (index + 1),
             "intent": "scene transition" if index else "opening",
             "product_interaction": False, "confidence": 0.3}
            for index, s in enumerate((scenes or [])[:8])
        ] or [{"start": 0.0, "end": round(duration, 2),
               "action": "Full clip (structure only)", "intent": "present product",
               "product_interaction": True, "confidence": 0.3}],
    }


def deconstruct_video(local_path, duration, character_hint=None):
    """Reusable Stage-2 deconstruction for any local video.

    Extracts bounded keyframes + transition frames and runs one vision pass
    producing the structured deconstruction (character, clothing, accessories,
    camera, environment, ordered timeline with per-action confidence). Degrades
    honestly to a structural timeline when the vision model is unavailable or
    fails — the media itself is readable, only the model pass failed.

    Returns ``(deconstruction, frames_dir_or_None)``. The caller owns the
    frames temp directory (``shutil.rmtree`` it when done).
    """
    frames, scenes, frame_error, out_dir = _extract_reference_frames(
        local_path, float(duration or 0))
    try:
        if not frames:
            raise MotionDnaError(
                "No frames could be extracted from the reference video: %s"
                % (frame_error or "unknown error"), "frame_extraction_failed")
        try:
            deconstruction, model = _vision_deconstruct(
                local_path, float(duration or 0), frames, scenes, character_hint)
            deconstruction["vision_quality"] = "visual"
            deconstruction["vision_model"] = model
        except Exception as exc:
            deconstruction = _structural_deconstruction(float(duration or 0), scenes)
            deconstruction["vision_note"] = str(exc)[:300]
        deconstruction["frames"] = [
            {"t": frame["t"], "media_id": None, "path": frame["path"]}
            for frame in frames
        ]
        deconstruction["scene_count"] = len(scenes or [])
        deconstruction["analyzed_iso"] = _iso_now()
        _validate_deconstruction(deconstruction, float(duration or 0))
        return deconstruction, out_dir
    except Exception:
        if out_dir:
            shutil.rmtree(out_dir, ignore_errors=True)
        raise


def _analyze_worker(project_id):
    """Background deconstruction. Never raises — failures land on the record."""
    out_dir = None
    try:
        project = _get(project_id)
        reference = project.get("reference") or {}
        local_path = _local_reference_path(project)
        duration = float(reference.get("duration") or 0)
        character_hint = None
        mapping = project.get("mapping") or {}
        if (mapping.get("character") or {}).get("reference_media_ids"):
            try:
                character_hint = _media_path(
                    mapping["character"]["reference_media_ids"][0])[0]
            except MotionDnaError:
                character_hint = None
        deconstruction, out_dir = deconstruct_video(local_path, duration,
                                                    character_hint)

        def _mutate(record):
            record["status"] = STATUS_DECONSTRUCTED
            record["reason"] = None
            record["deconstruction"] = deconstruction
        _update(project_id, _mutate)
        write_skill(_get(project_id))
    except MotionDnaError as exc:
        try:
            _update(project_id, lambda p: p.update({
                "status": STATUS_FAILED, "reason": str(exc), "error_code": exc.code}))
        except Exception:
            pass
    except Exception as exc:  # never crash the worker thread
        try:
            _update(project_id, lambda p: p.update({
                "status": STATUS_FAILED,
                "reason": "Deconstruction failed: %s" % exc,
                "error_code": "analysis_error"}))
        except Exception:
            pass
    finally:
        if out_dir:
            shutil.rmtree(out_dir, ignore_errors=True)


def _validate_deconstruction(deconstruction, duration):
    """Stage 2 gate: ordered timeline inside the reference duration."""
    timeline = deconstruction.get("timeline") or []
    if not timeline:
        raise MotionDnaError(
            "The deconstruction produced no movement timeline.",
            "deconstruction_invalid")
    previous_end = 0.0
    for action in timeline:
        start = float(action.get("start") or 0)
        end = float(action.get("end") or start)
        if end < start:
            end = start
        if start < previous_end - 0.75:  # allow small overlaps, not chaos
            action["start"] = previous_end
        previous_end = max(previous_end, float(action.get("end") or 0))
        if previous_end > duration * 1.5:
            action["end"] = round(duration, 2)
            break
    return True


# ---------------------------------------------------------------------------
# Stage 3 — replacement configuration
# ---------------------------------------------------------------------------
def import_reference_analysis(project_id, reference_id):
    """Seed the project's deconstruction from a Format Library reference.

    The owner already selected (and the workflow already deconstructed) this
    video in the Format Library — reconstructing it here must not demand a
    re-attach or a second vision pass. The stored visual timeline, camera,
    environment, entities and confidence are imported verbatim and marked as
    imported, then the workflow opens at the mapping stage.
    """
    project = _get(project_id)
    from . import ads_references
    ref = ads_references.get_reference(reference_id)  # 404 when unknown
    analysis = ref.get("analysis") or {}
    timeline = analysis.get("timeline") or []
    if analysis.get("quality") != "visual" or not timeline:
        raise MotionDnaError(
            "The selected reference has no motion timeline yet — run "
            "Re-analyze motion on its Format Library card first.",
            "reference_timeline_missing", 409)
    duration = float((project.get("reference") or {}).get("duration") or 0)
    deconstruction = {
        "summary": analysis.get("summary") or "",
        "confidence": analysis.get("confidence") or 0.7,
        "vision_quality": "visual",
        "imported_from": {
            "reference_id": reference_id,
            "reference_name": ref.get("name"),
            "skill_slug": ref.get("skill_slug"),
        },
        "character": analysis.get("character") or {},
        "clothing": analysis.get("clothing") or {},
        "accessories": analysis.get("accessories") or [],
        "camera": analysis.get("camera") or {},
        "environment": analysis.get("environment") or {},
        "timeline": timeline,
        "frames": [],
        "scene_count": analysis.get("scene_count"),
        "analyzed_iso": analysis.get("analyzed_iso") or _iso_now(),
    }
    _validate_deconstruction(deconstruction, duration)

    def _mutate(record):
        record["status"] = STATUS_DECONSTRUCTED
        record["reason"] = None
        record["deconstruction"] = deconstruction
        record.setdefault("reference", {})["format_reference_id"] = reference_id
    updated = _update(project_id, _mutate)
    write_skill(_get(project_id))
    return updated


def set_mapping(project_id, payload):
    """Attach the replacement configuration: character, product images,
    and the explicit entity mapping table. Product images are the
    authoritative source for the promoted product's appearance."""
    payload = payload if isinstance(payload, dict) else {}
    project = _get(project_id)
    if project.get("status") not in (STATUS_DECONSTRUCTED, STATUS_MAPPED,
                                     STATUS_FAILED):
        raise MotionDnaError(
            "Mapping requires a completed deconstruction (status %s)."
            % project.get("status"), "invalid_stage", 409)

    from . import ads_characters
    mode = str(payload.get("subject_mode") or "").strip().lower()
    character_id = str(payload.get("character_id") or "").strip() or None
    if mode not in ("faceless", "character", ""):
        raise MotionDnaError("subject_mode must be 'faceless' or 'character'.",
                             "invalid_subject_mode")
    if mode == "character" and not character_id:
        raise MotionDnaError("Character mode requires a character_id.",
                             "character_required")
    resolved = ads_characters.resolve_character(
        explicit_id=character_id if mode == "character" else None)
    brief = ads_characters.character_brief(resolved)
    if brief.get("mode") == "character" and not brief.get("reference_media_ids"):
        raise MotionDnaError(
            "The selected character has no reference images — upload its "
            "character sheet first.", "character_references_missing")

    product_media = _require_media_ids(payload.get("product_media_ids"),
                                       "product_media_ids")
    if not product_media:
        raise MotionDnaError(
            "At least one replacement product image is required — the "
            "supplied images are the source of truth for the product.",
            "product_media_required")
    product_info = payload.get("product") if isinstance(payload.get("product"), dict) else {}
    category = str(product_info.get("category") or "").strip()[:60] or "product"
    product = {
        "name": str(product_info.get("name") or "").strip()[:120] or None,
        "category": category,
        "notes": str(product_info.get("notes") or "").strip()[:500] or None,
    }

    # Explicit mapping entries (optional — the UI composes them from the
    # detected accessories + clothing + character).
    entries = []
    for entry in payload.get("entries") or []:
        if not isinstance(entry, dict):
            continue
        instruction = str(entry.get("instruction") or "").strip().lower()
        if instruction not in ("replace", "preserve", "remove", "introduce"):
            continue
        entries.append({
            "entity": str(entry.get("entity") or "").strip()[:80] or "entity",
            "detected": str(entry.get("detected") or "").strip()[:300] or None,
            "instruction": instruction,
            "replacement": str(entry.get("replacement") or "").strip()[:300] or None,
            "media_id": str(entry.get("media_id") or "").strip()[:40] or None,
        })

    mapping = {
        "subject_mode": brief.get("mode"),
        "character_id": brief.get("character_id"),
        "character": brief,
        "product": product,
        "product_media_ids": product_media,
        "entries": entries,
        "updated_iso": _iso_now(),
    }

    def _mutate(record):
        record["mapping"] = mapping
        record["status"] = (STATUS_DECONSTRUCTED
                            if record.get("status") == STATUS_FAILED
                            else STATUS_MAPPED)
    updated = _update(project_id, _mutate)
    write_skill(_get(project_id))
    return updated


# ---------------------------------------------------------------------------
# Stage 4 — semantic action translation
# ---------------------------------------------------------------------------
#: Deterministic intent library — the offline fallback translation. Each
#: entry: action verbs, whether the action is preserved or retargeted, and
#: a replacement template. {product} = the replacement product's name.
INTENT_LIBRARY = (
    {"intent": "present product", "verbs": ("hold", "holds", "holding", "raise",
                                            "raises", "present", "presents",
                                            "lift", "lifts", "show toward",
                                            "offer"),
     "mode": RETARGET,
     "template": "Hold the {product} toward the camera with both hands, "
                 "presenting it clearly exactly as it appears in the supplied "
                 "product images."},
    {"intent": "display full product", "verbs": ("spread", "spreads", "display",
                                                 "displays", "show full",
                                                 "shows full", "unfold",
                                                 "unfolds", "open up",
                                                 "stretch", "hold up", "holds up",
                                                 "hold out", "holds out"),
     "mode": RETARGET,
     "template": "Display the complete {product} to the camera, showing its "
                 "full design exactly as it appears in the supplied product "
                 "images."},
    {"intent": "highlight detail", "verbs": ("point", "points", "pointing",
                                             "touch", "touches", "detail",
                                             "details", "button", "buttons",
                                             "stroke", "strokes", "trace",
                                             "tap", "taps", "pinch"),
     "mode": RETARGET,
     "template": "Highlight the {product}'s key visible details (only those "
                 "shown in the supplied product images) with a slow pointing "
                 "gesture."},
    {"intent": "wear transition", "verbs": ("put on", "puts on", "putting on",
                                            "wear", "wears", "wearing", "slip",
                                            "slips", "dress", "dresses",
                                            "dons", "step into", "steps into",
                                            "pull on", "pulls on", "zip",
                                            "zips"),
     "mode": RETARGET,
     "template": "Prepare to put on the {product}, then transition naturally "
                 "into wearing it — a complete wearing motion suited to the "
                 "product type."},
    {"intent": "adjust product", "verbs": ("adjust", "adjusts", "fix", "fixes",
                                           "tuck", "tucks", "straighten",
                                           "straightens", "smooth", "smooths",
                                           "arrange", "arranges"),
     "mode": RETARGET,
     "template": "Adjust the {product} naturally where it is worn or held."},
    {"intent": "remove product", "verbs": ("take off", "takes off", "remove",
                                           "removes", "unbutton", "unbuttons",
                                           "undo", "undoes", "pull off"),
     "mode": RETARGET,
     "template": "Remove the {product} with a natural, unhurried motion."},
    {"intent": "showcase final look", "verbs": ("turn", "turns", "turning",
                                                "pose", "poses", "model",
                                                "models", "showcase",
                                                "showcases", "twirl", "twirls",
                                                "spin", "spins", "walk",
                                                "walks", "step", "steps",
                                                "approach", "approaches",
                                                "stance"),
     "mode": PRESERVE, "template": None},
    {"intent": "camera beat", "verbs": ("zoom", "zooms", "pan", "pans", "camera",
                                        "cut", "cuts", "frame", "frames",
                                        "close-up", "closeup"),
     "mode": PRESERVE, "template": None},
)

_PRESERVE_FALLBACK = {
    "intent": "preserve choreography",
    "mode": PRESERVE,
    "template": "Preserve the reference movement: {action}",
}


def _classify_action(action_text):
    lowered = str(action_text or "").lower()
    for entry in INTENT_LIBRARY:
        if any(verb in lowered for verb in entry["verbs"]):
            return entry
    return _PRESERVE_FALLBACK


def _deterministic_translation(deconstruction, mapping):
    """Offline semantic translation — honest, conservative, hermetic."""
    product_name = ((mapping.get("product") or {}).get("name")
                    or (mapping.get("product") or {}).get("category")
                    or "product")
    actions = []
    incompatibilities = []
    for action in (deconstruction.get("timeline") or []):
        text = str(action.get("action") or "")
        intent_entry = _classify_action(text)
        base_intent = str(action.get("intent") or intent_entry["intent"])
        if intent_entry["mode"] == RETARGET:
            actions.append({
                "ref_action": text[:300],
                "intent": base_intent,
                "mode": RETARGET,
                "replacement_action": (intent_entry["template"]
                                       .format(product=product_name))[:500],
                "confidence": 0.6,
                "note": "Deterministic translation (no language model "
                        "configured) — review before production.",
            })
        else:
            actions.append({
                "ref_action": text[:300],
                "intent": base_intent,
                "mode": PRESERVE,
                "replacement_action": "Preserve the reference movement: %s"
                                      % text[:300],
                "confidence": float(action.get("confidence") or 0.5),
                "note": None,
            })
    return {
        "actions": actions,
        "incompatibilities": incompatibilities,
        "confidence": 0.55,
        "engine": "deterministic",
        "translated_iso": _iso_now(),
    }


_TRANSLATION_PROMPT = """You are the MOTION DNA semantic translator for an ad reconstruction.

The REFERENCE video's deconstruction follows. The owner replaces the original
character (Subject Mode: %(mode)s) and the promoted product with "%(product)s"
(category: %(category)s).%(extra)s

Deconstruction timeline:
%(timeline)s

Detected entities:
%(entities)s

Translate EVERY timeline action. Return STRICT JSON only:
{"actions": [{"ref_action": str, "intent": str, "mode": "preserve"|"retarget",
"replacement_action": str, "confidence": 0.0-1.0, "note": str|null}],
"incompatibilities": [{"ref_action": str, "reason": str, "proposal": str}],
"confidence": 0.0-1.0}

Rules:
- PRESERVE overall body choreography, walking/turning, head movements, camera
  framing and movement, general presentation timing, scene transitions.
- RETARGET hand positioning, object handling, product orientation, wearing and
  removal actions, product-specific gestures — translate them into equivalent
  actions appropriate for %(product)s.
- %(product)s appears ONLY as shown in the supplied product images: never
  invent features, colors, patterns or details that the images cannot confirm;
  when a detail was never shown, reference "as visible in the supplied images".
- NEVER force an original product's physical interaction onto an incompatible
  replacement (e.g. buttoning onto pants without buttons). If an action cannot
  reasonably translate, add it to incompatibilities with a concrete proposal.
- Keep replacement actions concrete and shootable (body, hands, object, camera).
"""


def translate(project_id):
    """Stage 4 — semantic action translation. Uses the configured text model;
    falls back to the deterministic intent library when none is available."""
    project = _get(project_id)
    if project.get("status") not in (STATUS_MAPPED, STATUS_TRANSLATED):
        raise MotionDnaError(
            "Translation requires a completed mapping (status %s)."
            % project.get("status"), "invalid_stage", 409)
    mapping = project.get("mapping") or {}
    product = mapping.get("product") or {}
    extra = ""
    if product.get("notes"):
        extra = "\nOwner product notes: %s" % product["notes"]
    timeline_lines = []
    for index, action in enumerate((project.get("deconstruction") or {}).get("timeline") or []):
        timeline_lines.append("%d. [%.1fs-%.1fs] %s (intent: %s, product "
                              "interaction: %s, confidence: %s)" % (
                                  index + 1, float(action.get("start") or 0),
                                  float(action.get("end") or 0),
                                  action.get("action"), action.get("intent"),
                                  "yes" if action.get("product_interaction") else "no",
                                  action.get("confidence")))
    entity_lines = []
    for entry in mapping.get("entries") or []:
        entity_lines.append("- %s: %s -> %s" % (
            entry.get("entity"), entry.get("detected") or "?",
            entry.get("instruction") + (": %s" % entry["replacement"] if entry.get("replacement") else "")))
    prompt = _TRANSLATION_PROMPT % {
        "mode": mapping.get("subject_mode") or "faceless",
        "product": product.get("name") or product.get("category") or "the product",
        "category": product.get("category") or "product",
        "extra": extra,
        "timeline": "\n".join(timeline_lines) or "(no timeline)",
        "entities": "\n".join(entity_lines) or "(none declared)",
    }
    translation = None
    try:
        from . import studio_llm
        raw = studio_llm.complete(
            [{"role": "user", "content": prompt}],
            temperature=0.2, max_tokens=4000)
        parsed = _parse_json_object(raw)
        if isinstance(parsed.get("actions"), list) and parsed["actions"]:
            parsed["engine"] = "llm"
            parsed["confidence"] = float(parsed.get("confidence") or 0.7)
            parsed["translated_iso"] = _iso_now()
            translation = parsed
    except Exception:
        translation = None
    if translation is None:
        translation = _deterministic_translation(
            project.get("deconstruction") or {}, mapping)
    _validate_translation(translation)

    def _mutate(record):
        record["translation"] = translation
        record["status"] = STATUS_TRANSLATED
    updated = _update(project_id, _mutate)
    write_skill(_get(project_id))
    return updated


def _validate_translation(translation):
    """Stage 4 gate: every action has a mode and a replacement action."""
    actions = translation.get("actions") or []
    if not actions:
        raise MotionDnaError("The translation produced no actions.",
                             "translation_invalid")
    for action in actions:
        action["mode"] = action.get("mode") if action.get("mode") in (PRESERVE, RETARGET) else PRESERVE
        if not str(action.get("replacement_action") or "").strip():
            action["replacement_action"] = str(action.get("ref_action") or "")[:300]
        action["confidence"] = _clamp01(action.get("confidence"), 0.5)
    translation.setdefault("incompatibilities", [])
    translation["confidence"] = _clamp01(translation.get("confidence"), 0.55)
    return True


def _clamp01(value, default):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return round(max(0.0, min(1.0, number)), 2)


# ---------------------------------------------------------------------------
# Stage 5 — reconstruction package compilation + guardrails
# ---------------------------------------------------------------------------
def compile_package(project_id):
    """Compile the 11-section, model-independent reconstruction package and
    run the guardrails. The first compile freezes the baseline (v1)."""
    project = _get(project_id)
    if project.get("status") not in (STATUS_TRANSLATED, STATUS_COMPILED,
                                     STATUS_EVALUATED):
        raise MotionDnaError(
            "Compilation requires a completed translation (status %s)."
            % project.get("status"), "invalid_stage", 409)
    deconstruction = project.get("deconstruction") or {}
    mapping = project.get("mapping") or {}
    translation = project.get("translation") or {}

    product = mapping.get("product") or {}
    product_name = product.get("name") or product.get("category") or "the product"
    reference = project.get("reference") or {}

    preserved = [a for a in (translation.get("actions") or []) if a.get("mode") == PRESERVE]
    retargeted = [a for a in (translation.get("actions") or []) if a.get("mode") == RETARGET]

    package = {
        "version": _next_version(project),
        "compiled_iso": _iso_now(),
        "1_reference_summary": {
            "source": reference.get("source_platform"),
            "duration_seconds": reference.get("duration"),
            "aspect_ratio": reference.get("aspect_ratio"),
            "scene_count": deconstruction.get("scene_count"),
            "summary": deconstruction.get("summary"),
            "confidence": deconstruction.get("confidence"),
            "vision_quality": deconstruction.get("vision_quality"),
        },
        "2_character_replacement": {
            "subject_mode": mapping.get("subject_mode"),
            "character_id": mapping.get("character_id"),
            "instructions": (mapping.get("character") or {}).get("instructions"),
            "reference_media_ids": (mapping.get("character") or {}).get("reference_media_ids") or [],
            "profile_facts": (mapping.get("character") or {}).get("profile_facts") or [],
        },
        "3_product_replacement": {
            "name": product.get("name"),
            "category": product.get("category"),
            "notes": product.get("notes"),
            "media_ids": mapping.get("product_media_ids") or [],
            "fidelity_rule": "The supplied product images are the ONLY source "
                             "of truth for the product's appearance. Never "
                             "invent features, colors, patterns or designs.",
        },
        "4_accessory_instructions": {
            "detected": deconstruction.get("accessories") or [],
            "mapping": mapping.get("entries") or [],
        },
        "5_motion_timeline": deconstruction.get("timeline") or [],
        "6_semantic_action_sequence": translation.get("actions") or [],
        "7_preserved_movement": [
            {"ref_action": a.get("ref_action"), "instruction": a.get("replacement_action")}
            for a in preserved
        ],
        "8_retargeted_interactions": [
            {"ref_action": a.get("ref_action"), "intent": a.get("intent"),
             "instruction": a.get("replacement_action"), "confidence": a.get("confidence")}
            for a in retargeted
        ],
        "9_camera_scene": {
            "camera": deconstruction.get("camera") or {},
            "environment": deconstruction.get("environment") or {},
            "aspect_ratio": reference.get("aspect_ratio"),
        },
        "10_consistency_constraints": _consistency_constraints(project),
        "11_model_compatibility": _model_compatibility(project),
        "known_limitations": _package_limitations(project),
    }
    guardrails = run_guardrails(project, package)
    approvals = _required_approvals(project, guardrails)

    def _mutate(record):
        record["package"] = package
        record["guardrails"] = guardrails
        record["status"] = STATUS_COMPILED
        if not record.get("baseline_package"):
            record["baseline_package"] = package
            record["versions"] = [{
                "version": package["version"],
                "iso": package["compiled_iso"],
                "kind": "baseline",
                "source": "first_compilation",
                "changes": [],
                "status": "verified",
                "note": "Frozen baseline — never overwritten.",
            }]
        for approval in approvals:
            existing = [a for a in record.get("approvals") or []
                        if a.get("kind") == approval["kind"] and not a.get("resolved")]
            if not existing:
                record.setdefault("approvals", []).append(approval)
    updated = _update(project_id, _mutate)
    write_skill(_get(project_id))
    return updated


def _next_version(project):
    versions = project.get("versions") or []
    return (versions[-1]["version"] + 1) if versions else 1


def _consistency_constraints(project):
    mapping = project.get("mapping") or {}
    reference = project.get("reference") or {}
    constraints = [
        "One presenter only — keep the mapped character's identity, hair and "
        "proportions in every scene.",
        "Product fidelity: match the supplied product images exactly; never "
        "invent unseen details (front images only means no rear details).",
        "Clothing consistency: no garment changes, morphing or silhouette "
        "drift between scenes.",
        "Accessory consistency: every mapped accessory appears exactly once "
        "and stays correctly positioned.",
        "Motion continuity: smooth transitions between consecutive actions; "
        "no broken poses.",
        "Camera: keep the reference framing and camera behaviour unless the "
        "owner explicitly changed it.",
    ]
    if mapping.get("subject_mode") == "faceless":
        constraints.insert(0, "Faceless presentation: no persistent "
                              "identifiable human character.")
    if reference.get("aspect_ratio"):
        constraints.append("Aspect ratio: %s throughout." % reference["aspect_ratio"])
    return constraints


def _model_compatibility(project):
    """Honest capability check against the available video engines."""
    from . import studio_free
    try:
        caps = studio_free.capabilities()
        engines = caps.get("video_engines") or []
    except Exception:
        engines = []
    engine_list = []
    for engine in engines:
        engine_list.append({
            "id": engine.get("id"),
            "label": engine.get("label"),
            "accepts_image": bool(engine.get("accepts_image")),
            "durations": engine.get("durations") or [],
            "aspect_ratios": engine.get("aspect_ratios") or [],
        })
    required = [
        {"capability": "reference_image_conditioning",
         "why": "Scene 1 conditions on the supplied product/character images."},
        {"capability": "character_consistency",
         "why": "The same presenter must persist across scenes."},
        {"capability": "multi_scene_continuity",
         "why": "Actions must flow across the timeline."},
    ]
    return {
        "required_capabilities": required,
        "available_engines": engine_list,
        "limitation": (
            "Free-tier video engines are prompt+image conditioned: they "
            "cannot accept the reference video as a driving input. MOTION DNA "
            "compensates by compiling the reference motion into detailed "
            "per-scene prompts (the compiled timeline IS the driving signal); "
            "expect faithful presentation structure with best-effort motion "
            "fidelity. A driving-video-capable provider would raise fidelity."),
        "checked_iso": _iso_now(),
    }


def _package_limitations(project):
    limitations = []
    deconstruction = project.get("deconstruction") or {}
    if deconstruction.get("vision_quality") != "visual":
        limitations.append(
            "Visual analysis unavailable — the package rests on structural "
            "(scene-boundary) analysis only; entity details are unknown.")
    if float(deconstruction.get("confidence") or 0) < 0.5:
        limitations.append("Low analysis confidence (%s) — verify detected "
                           "entities before production."
                           % deconstruction.get("confidence"))
    translation = project.get("translation") or {}
    if translation.get("engine") == "deterministic":
        limitations.append(
            "Semantic translation ran on the deterministic intent library — "
            "configure a text model for intent-aware translation.")
    try:
        from . import studio_free
        engines = studio_free.capabilities().get("video_engines") or []
    except Exception:
        engines = []
    if not engines:
        limitations.append(
            "No video generation engines are currently available — production "
            "cannot start until an engine (e.g. Veo or Hugging Face Wan) is "
            "configured.")
    elif not any(engine.get("accepts_image") for engine in engines):
        limitations.append(
            "No available engine accepts reference-image conditioning — "
            "product/character fidelity will rely on prompt description alone.")
    return limitations


# ---------------------------------------------------------------------------
# guardrails (stage-level, inside the workflow)
# ---------------------------------------------------------------------------
def run_guardrails(project, package=None):
    """Validate the ten mandatory rules. Returns {rule: {status, detail}}."""
    package = package or project.get("package") or {}
    deconstruction = project.get("deconstruction") or {}
    mapping = project.get("mapping") or {}
    translation = project.get("translation") or {}
    reference = project.get("reference") or {}
    results = {}

    def rule(name, status, detail):
        results[name] = {"status": status, "detail": detail[:400]}

    # 1 reference integrity — the package carries the analysis verbatim.
    timeline = package.get("5_motion_timeline") or []
    if timeline == (deconstruction.get("timeline") or []) and timeline:
        rule("reference_integrity", "pass",
             "The compiled timeline is the untouched deconstruction timeline.")
    else:
        rule("reference_integrity", "fail",
             "The compiled timeline diverges from the deconstruction.")

    # 2 character consistency
    character = package.get("2_character_replacement") or {}
    if character.get("subject_mode") == "character":
        if character.get("reference_media_ids"):
            rule("character_consistency", "pass",
                 "Character mode with %d reference image(s) carried into "
                 "production." % len(character["reference_media_ids"]))
        else:
            rule("character_consistency", "fail",
                 "Character mode without reference images.")
    else:
        rule("character_consistency", "pass", "Faceless mode — no identity "
             "constraints beyond faceless presentation.")

    # 3 product fidelity
    product = package.get("3_product_replacement") or {}
    if product.get("media_ids"):
        rule("product_fidelity", "pass",
             "%d supplied product image(s) are the source of truth."
             % len(product["media_ids"]))
    else:
        rule("product_fidelity", "fail", "No product images supplied.")

    # 4 clothing consistency — retargeted actions must not mutate the garment.
    drift = [a for a in (translation.get("actions") or [])
             if a.get("mode") == RETARGET
             and re.search(r"change|different|another (shirt|blouse|outfit)",
                           str(a.get("replacement_action") or ""), re.I)]
    rule("clothing_consistency", "fail" if drift else "pass",
         "No garment-change instructions." if not drift else
         "Retargeted actions mention garment changes: %s"
         % drift[0].get("replacement_action"))

    # 5 accessory consistency — explicit mapping for every detected accessory.
    detected = [a.get("type") for a in (deconstruction.get("accessories") or [])]
    mapped_entities = {e.get("entity", "").lower()
                       for e in (mapping.get("entries") or [])}
    unmapped = [t for t in detected
                if t and t.lower() not in mapped_entities
                and not any(t.lower() in str(e) for e in mapped_entities)]
    if detected and unmapped:
        rule("accessory_consistency", "warn",
             "Detected accessories without an explicit mapping: %s — they "
             "will follow the default (preserve) behaviour."
             % ", ".join(str(t) for t in unmapped))
    else:
        rule("accessory_consistency", "pass",
             "All detected accessories are explicitly mapped." if detected
             else "No accessories detected in the reference.")

    # 6 motion continuity — ordered, sane timeline.
    ok, problem = True, ""
    previous_end = 0.0
    for action in (translation.get("actions") or []):
        pass  # ordering was validated on the timeline itself
    for action in timeline:
        start, end = float(action.get("start") or 0), float(action.get("end") or 0)
        if end < start:
            ok, problem = False, "Action ends before it starts: %s" % action.get("action")
            break
        previous_end = end
    rule("motion_continuity", "pass" if ok else "fail",
         "Timeline is ordered and continuous." if ok else problem)

    # 7 semantic correctness
    incompat = translation.get("incompatibilities") or []
    if incompat:
        rule("semantic_correctness", "warn",
             "%d action(s) could not translate cleanly — owner decision "
             "required: %s" % (len(incompat), incompat[0].get("reason", "")))
    else:
        rule("semantic_correctness", "pass", "Every action translated to a "
             "product-appropriate equivalent.")

    # 8 temporal consistency
    duration = float(reference.get("duration") or 0)
    covered = max((float(a.get("end") or 0) for a in timeline), default=0.0)
    if duration and covered >= duration * 0.6:
        rule("temporal_consistency", "pass",
             "Timeline covers %.1fs of the %.1fs reference." % (covered, duration))
    else:
        rule("temporal_consistency", "fail",
             "Timeline covers only %.1fs of %.1fs." % (covered, duration))

    # 9 camera consistency
    camera = (package.get("9_camera_scene") or {}).get("camera") or {}
    if camera and (camera.get("framing") or camera.get("movement")):
        rule("camera_consistency", "pass",
             "Camera direction carried from the reference: %s."
             % (camera.get("movement") or camera.get("framing")))
    else:
        rule("camera_consistency", "warn",
             "Camera behaviour unknown — production keeps framing neutral.")

    # 10 model compatibility
    compatibility = package.get("11_model_compatibility") or {}
    engines = compatibility.get("available_engines") or []
    image_conditioned = [e for e in engines if e.get("accepts_image")]
    if image_conditioned:
        rule("model_compatibility", "pass",
             "Image-conditioned engine(s) available: %s."
             % ", ".join(e.get("id") or "" for e in image_conditioned[:3]))
    elif engines:
        rule("model_compatibility", "warn",
             "No engine accepts reference-image conditioning — fidelity will "
             "drop.")
    else:
        rule("model_compatibility", "fail", "No video engines available.")
    return results


def _required_approvals(project, guardrails):
    """Blocking approvals derived from the guardrail results + confidence."""
    approvals = []
    deconstruction = project.get("deconstruction") or {}
    translation = project.get("translation") or {}
    if float(deconstruction.get("confidence") or 0) < 0.5 \
            or deconstruction.get("vision_quality") != "visual":
        approvals.append({
            "kind": "structural_only_analysis" if deconstruction.get("vision_quality") != "visual"
                    else "low_confidence_analysis",
            "reason": "The deconstruction %s — important reference "
                      "information is uncertain. Review the detected entities "
                      "and approve to proceed." % (
                          "used structural analysis only"
                          if deconstruction.get("vision_quality") != "visual"
                          else "has low confidence (%s)" % deconstruction.get("confidence")),
            "raised_iso": _iso_now(),
        })
    if translation.get("incompatibilities"):
        approvals.append({
            "kind": "action_incompatibility",
            "reason": "%d reference action(s) cannot physically apply to the "
                      "replacement product: %s" % (
                          len(translation["incompatibilities"]),
                          "; ".join(str(i.get("reason") or "")[:120]
                                    for i in translation["incompatibilities"][:3])),
            "raised_iso": _iso_now(),
        })
    if (guardrails or {}).get("camera_consistency", {}).get("status") == "warn":
        approvals.append({
            "kind": "choreography_change",
            "reason": "Camera behaviour could not be read from the reference "
                      "— production uses neutral framing. Approve or supply "
                      "the framing manually.",
            "raised_iso": _iso_now(),
        })
    for approval in approvals:
        approval["resolved"] = False
        approval["decision"] = None
        approval["note"] = None
    return approvals


def resolve_approval(project_id, kind, decision, note=None):
    """Owner decision on a blocking approval: approved | rejected."""
    decision = str(decision or "").strip().lower()
    if decision not in ("approved", "rejected"):
        raise MotionDnaError("decision must be 'approved' or 'rejected'.",
                             "invalid_decision")
    if kind not in BLOCKING_KINDS:
        raise MotionDnaError("Unknown approval kind: %s" % kind,
                             "unknown_approval", 404)

    def _mutate(record):
        matched = False
        for approval in record.get("approvals") or []:
            if approval.get("kind") == kind and not approval.get("resolved"):
                approval["resolved"] = True
                approval["decision"] = decision
                approval["note"] = str(note or "").strip()[:500] or None
                approval["resolved_iso"] = _iso_now()
                matched = True
        if not matched:
            raise MotionDnaError("No pending approval of kind %s." % kind,
                                 "approval_not_found", 404)
    return _update(project_id, _mutate)


# ---------------------------------------------------------------------------
# Stage 6 — production handoff (existing GENESIS path, never a second system)
# ---------------------------------------------------------------------------
def build_production_payload(project_id):
    """Compose the GENESIS intake payload from the compiled package.
    Nothing runs until ``start_production`` with explicit confirmation."""
    project = _get(project_id)
    package = project.get("package")
    if not package:
        raise MotionDnaError("Compile the reconstruction package first.",
                             "not_compiled", 409)
    blocking = [a for a in project.get("approvals") or []
                if a.get("kind") in BLOCKING_KINDS and not a.get("resolved")]
    if blocking:
        raise MotionDnaError(
            "Blocking approvals need an owner decision first: %s"
            % ", ".join(a["kind"] for a in blocking),
            "approvals_pending", 409)
    mapping = project.get("mapping") or {}
    product = mapping.get("product") or {}
    reference = project.get("reference") or {}
    camera = (package.get("9_camera_scene") or {}).get("camera") or {}
    constraints = " ".join((package.get("10_consistency_constraints") or [])[:6])

    direction_parts = [
        "MOTION DNA reconstruction v%s of a %.1fs reference (%s)." % (
            package.get("version"), float(reference.get("duration") or 0),
            reference.get("source_platform") or "upload"),
        "Presentation summary: %s" % (package.get("1_reference_summary") or {}).get("summary", ""),
        "Camera: %s. Environment: %s." % (
            " ".join(str(v) for k, v in (camera.items() if isinstance(camera, dict) else [])
                     if k in ("framing", "angle", "movement", "zoom") and v),
            ((package.get("9_camera_scene") or {}).get("environment") or {}).get("background", "")),
        "Constraints: %s" % constraints,
    ]
    direction = " ".join(part for part in direction_parts if part.strip())[:3900]

    scenes = []
    for index, action in enumerate(package.get("6_semantic_action_sequence") or []):
        scenes.append({
            "title": "Beat %d — %s" % (index + 1, action.get("intent") or "action"),
            "description": str(action.get("replacement_action") or "")[:2000],
            "kind": "video",
        })
    if not scenes:
        raise MotionDnaError("The package has no executable action sequence.",
                             "empty_sequence", 409)
    # Duration: split the reference duration across the beats, clamped to the
    # generator's workable range.
    total = float(reference.get("duration") or MIN_DURATION_SECONDS)
    total = max(MIN_DURATION_SECONDS, min(MAX_DURATION_SECONDS, total))
    per_scene = max(2.0, round(total / len(scenes), 1))
    for scene in scenes:
        scene["duration_hint"] = per_scene

    payload = {
        "recommendation_id": project.get("recommendation_id") or None,
        "source_kind": "ads_motion_dna",
        "source_id": project["id"],
        "title": project.get("name") or "Motion DNA reconstruction",
        "description": (product.get("name") or "") and
                       "Reconstruction of the reference presentation with %s."
                       % product["name"] or "",
        "creative_direction": direction,
        "scenes": scenes,
        "settings": {
            "aspect_ratio": reference.get("aspect_ratio") or "9:16",
            "target_platforms": ["meta_ads"],
        },
        "model_media_ids": ((package.get("2_character_replacement") or {})
                            .get("reference_media_ids") or [])[:12],
        "product_media_ids": ((package.get("3_product_replacement") or {})
                              .get("media_ids") or [])[:8],
        "publishing_metadata": {
            "title": project.get("name") or "Motion DNA reconstruction",
            "description": (package.get("1_reference_summary") or {}).get("summary") or "",
            "sponsored": True,
            "privacy_status": "private",
        },
        "review_context": {
            "motion_dna": {
                "project_id": project["id"],
                "package_version": package.get("version"),
                "subject_mode": mapping.get("subject_mode"),
                "reference_duration": reference.get("duration"),
                "guardrails": project.get("guardrails"),
            },
        },
    }
    return payload


def start_production(project_id, confirmed=False):
    """Explicit production entry — mirrors the ads_recommendations contract:
    ``confirmed`` must be True (the owner saw the review screen)."""
    if not confirmed:
        raise MotionDnaError(
            "Video production requires explicit confirmation on the review "
            "screen.", "production_not_confirmed", 400)
    payload = build_production_payload(project_id)  # raises on blocking approvals
    from . import genesis
    # A new production supersedes the previous one for this project.
    try:
        old = genesis.store.find_active_by_source("ads_motion_dna", project_id)
        if old:
            genesis.store.update_project(old["id"], {
                "status": "superseded", "stage": "superseded",
                "updated_iso": _iso_now(),
            })
    except Exception:
        pass
    project = genesis.create_project(payload)
    render = None
    render_error = None
    try:
        from . import genesis_render
        render = genesis_render.create_render(project)
    except Exception as exc:
        render_error = str(exc)[:300]
    job_entry = {
        "project_id": project["id"],
        "render_id": (render or {}).get("id"),
        "started_iso": _iso_now(),
        "status": "rendering" if render else "render_failed",
        "error": None if render else render_error,
        "package_version": (payload.get("review_context") or {})
        .get("motion_dna", {}).get("package_version"),
    }

    def _mutate(record):
        record.setdefault("production_jobs", []).append(job_entry)
        record["production"] = job_entry
        record["status"] = STATUS_IN_PRODUCTION
    updated = _update(project_id, _mutate)
    write_skill(_get(project_id))
    return {"project": updated, "genesis_project": project}


# ---------------------------------------------------------------------------
# Learning loop — evaluate, diagnose, improve, version
# ---------------------------------------------------------------------------
def evaluate(project_id):
    """Evaluate the latest completed render per dimension. Vision dimensions
    need Gemini; structural dimensions are always honest. A mandatory
    dimension failure fails the whole evaluation."""
    project = _get(project_id)
    job = _latest_render_job(project)
    if not job or not job.get("media_id"):
        raise MotionDnaError(
            "No completed render is linked to this project yet.",
            "render_not_ready", 409)
    render_media_id = job["media_id"]
    path, _record = _media_path(render_media_id)
    probed = skill_media.probe(path) or {}
    out_duration = float(probed.get("duration_seconds") or 0)
    reference_duration = float((project.get("reference") or {}).get("duration") or 0)

    dimensions = {}
    # Structural dimensions — always available, never fabricated.
    duration_ratio = (out_duration / reference_duration) if reference_duration else 0
    if 0.5 <= duration_ratio <= 1.6:
        dimensions["temporal_consistency"] = {
            "status": "pass", "score": 0.8,
            "note": "Output %.1fs vs reference %.1fs." % (out_duration, reference_duration)}
    else:
        dimensions["temporal_consistency"] = {
            "status": "fail", "score": 0.2,
            "note": "Output %.1fs vs reference %.1fs — pacing diverged."
                    % (out_duration, reference_duration)}
    dimensions["camera_consistency"] = {
        "status": "unavailable", "score": None,
        "note": "Requires visual comparison."}

    # Vision dimensions — one bounded frame comparison pass.
    vision = _vision_evaluation(project, path)
    dimensions.update(vision.get("dimensions") or {})
    defects = vision.get("defects") or []
    if vision.get("unavailable"):
        for name in EVALUATION_DIMENSIONS:
            dimensions.setdefault(name, {
                "status": "unavailable", "score": None,
                "note": "Visual evaluation unavailable: %s"
                        % vision.get("unavailable")})
        defects = []

    mandatory_mode = (project.get("mapping") or {}).get("subject_mode")
    mandatory = list(MANDATORY_DIMENSIONS)
    if mandatory_mode == "character":
        mandatory.append("character_identity")
    failed_mandatory = [name for name in mandatory
                        if (dimensions.get(name) or {}).get("status") == "fail"]
    if failed_mandatory:
        verdict = "failed"
    elif any((d or {}).get("status") == "fail" for d in dimensions.values()):
        verdict = "passed_with_defects"
    elif any((d or {}).get("status") == "warn" for d in dimensions.values()):
        verdict = "passed_with_defects"
    else:
        verdict = "passed"

    evaluation = {
        "render_media_id": render_media_id,
        "genesis_render_id": job.get("render_id"),
        "package_version": job.get("package_version"),
        "dimensions": dimensions,
        "defects": defects,
        "verdict": verdict,
        "evaluated_iso": _iso_now(),
    }

    def _mutate(record):
        record["evaluation"] = evaluation
        record["status"] = STATUS_EVALUATED
    updated = _update(project_id, _mutate)
    write_skill(_get(project_id))
    return updated


def _latest_render_job(project):
    """The most recent production job, upgraded with the render's output
    media id when GENESIS finished it."""
    jobs = project.get("production_jobs") or []
    if not jobs:
        return None
    job = dict(jobs[-1])
    if job.get("media_id"):
        return job
    render_id = job.get("render_id")
    if not render_id:
        return None
    try:
        from . import genesis_render
        record = genesis_render.store.get_render(render_id)
    except Exception:
        return job
    state = record.get("status")
    if state == "complete":
        job["status"] = "complete"
        job["media_id"] = record.get("output_media_id")
        job["completed_iso"] = record.get("completed_at")
        _update(project["id"], lambda r: r["production_jobs"][-1].update({
            "status": "complete", "media_id": record.get("output_media_id")}))
    elif state in ("failed", "cancelled"):
        job["status"] = state
        job["error"] = record.get("error") or job.get("error")
        _update(project["id"], lambda r: r["production_jobs"][-1].update({
            "status": state, "error": job["error"]}))
    return job


def _vision_evaluation(project, output_path):
    """One Gemini call: output frames vs product images (and character
    reference) → per-dimension verdicts + diagnosed defects."""
    from . import skill_builder
    try:
        env = skill_builder._load_env()
        if not (env.get("GEMINI_API_KEY") or "").strip():
            return {"unavailable": "GEMINI_API_KEY is not configured."}
        frames, _scenes, error, out_dir = _extract_reference_frames(
            output_path, float(skill_media.probe(output_path)
                               .get("duration_seconds") or 0))
        try:
            if not frames:
                return {"unavailable": "No frames could be extracted from the "
                                       "output render."}
            mapping = project.get("mapping") or {}
            product_media = (mapping.get("product_media_ids") or [])[:3]
            parts = []
            for frame in frames[:6]:
                part = skill_builder._image_part(frame["path"])
                if part:
                    parts.append(part)
            for media_id in product_media:
                try:
                    part = skill_builder._image_part(_media_path(media_id)[0])
                except MotionDnaError:
                    continue
                if part:
                    parts.append(part)
                    parts.append({"text": "(supplied product image — the "
                                          "source of truth for the promoted "
                                          "product's appearance)"})
            character_ids = ((mapping.get("character") or {})
                             .get("reference_media_ids") or [])[:1]
            for media_id in character_ids:
                try:
                    part = skill_builder._image_part(_media_path(media_id)[0])
                except MotionDnaError:
                    continue
                if part:
                    parts.append(part)
                    parts.append({"text": "(the owner's character reference — "
                                          "the ONE permitted presenter)"})
            package = project.get("package") or {}
            timeline_text = json.dumps(
                [a.get("ref_action") for a in
                 (package.get("6_semantic_action_sequence") or [])][:8])
            prompt = (
                "You are the MOTION DNA evaluator. The first frames are from "
                "the GENERATED reconstruction; the labelled product/character "
                "images are the owner's sources of truth. The intended action "
                "sequence was: %s.\n\n"
                "Score each dimension STRICTLY as pass/warn/fail with 0-1 "
                "confidence and a one-line note. Return STRICT JSON only:\n"
                '{"dimensions": {"character_identity": {"status": "pass|warn|fail|unavailable",'
                ' "score": 0-1, "note": str}, "product_fidelity": {...}, '
                '"motion_similarity": {...}, "clothing_consistency": {...}, '
                '"accessory_consistency": {...}, "action_translation_accuracy": {...}, '
                '"temporal_consistency": {...}, "camera_consistency": {...}}, '
                '"defects": [{"dimension": str, "severity": "critical|major|minor", '
                '"observation": str, "probable_stage": "deconstruction|mapping|'
                'translation|compilation|generation", "proposed_fix": str}], '
                '"notes": str}\n\n'
                "Critical rule: product_fidelity FAILS when the promoted "
                "product in the generated frames is materially different from "
                "the supplied product images (wrong shape, color, pattern, or "
                "invented features). A visually attractive video must NOT pass "
                "if the product is wrong." % timeline_text)
            parts.append({"text": prompt})
            text, _model = skill_builder._gemini_parts(env, parts, temperature=0.1,
                                                       max_tokens=3000)
            parsed = _parse_json_object(text)
            dims = parsed.get("dimensions") or {}
            for name, entry in dims.items():
                if isinstance(entry, dict):
                    entry["status"] = entry.get("status") if entry.get("status") in (
                        "pass", "warn", "fail", "unavailable") else "unavailable"
                    entry["score"] = _clamp01(entry.get("score"), None) \
                        if entry.get("score") is not None else None
            return {"dimensions": dims, "defects": parsed.get("defects") or []}
        finally:
            if out_dir:
                shutil.rmtree(out_dir, ignore_errors=True)
    except MotionDnaError as exc:
        return {"unavailable": str(exc)}
    except Exception as exc:
        return {"unavailable": str(exc)[:300]}


def apply_improvement(project_id, note=None):
    """Diagnose the evaluation's defects into package changes and compile a
    new version. The baseline stays frozen; the new version is experimental
    until the owner validates it."""
    project = _get(project_id)
    evaluation = project.get("evaluation")
    if not evaluation or not (evaluation.get("defects") or []):
        raise MotionDnaError(
            "No diagnosed defects to improve — run evaluate() on a completed "
            "render first.", "nothing_to_improve", 409)
    changes = []
    for defect in (evaluation.get("defects") or [])[:6]:
        stage = defect.get("probable_stage") or "generation"
        observation = str(defect.get("observation") or "")[:200]
        fix = str(defect.get("proposed_fix") or "")[:200]
        changes.append({"stage": stage, "observation": observation, "fix": fix})
    constraint_additions = [
        "Defect guard (%s): %s — %s" % (d["stage"], d["observation"], d["fix"])
        for d in changes
    ]

    def _mutate(record):
        package = json.loads(json.dumps(record.get("package") or {}))
        package["version"] = _next_version(record)
        package["compiled_iso"] = _iso_now()
        package.setdefault("10_consistency_constraints", []).extend(constraint_additions)
        package.setdefault("known_limitations", []).append(
            "Version %d hardens %d diagnosed defect(s)." % (package["version"], len(changes)))
        record["package"] = package
        record["guardrails"] = run_guardrails(record, package)
        record["versions"].append({
            "version": package["version"],
            "iso": package["compiled_iso"],
            "kind": "improvement",
            "source": "evaluation",
            "changes": changes,
            "status": "experimental",
            "note": str(note or "").strip()[:500]
                    or "Auto-compiled from the evaluation diagnosis.",
        })
    updated = _update(project_id, _mutate)
    write_skill(_get(project_id))
    return updated


def validate_version(project_id, version, verdict, note=None):
    """Owner validation of an improvement version:
    verified | experimental | failed | model_specific."""
    verdict = str(verdict or "").strip().lower()
    if verdict not in ("verified", "experimental", "failed", "model_specific"):
        raise MotionDnaError(
            "verdict must be verified, experimental, failed or model_specific.",
            "invalid_verdict")

    def _mutate(record):
        for entry in reversed(record.get("versions") or []):
            if int(entry.get("version") or 0) == int(version):
                entry["status"] = verdict
                entry["validated_iso"] = _iso_now()
                if note:
                    entry["note"] = str(note)[:500]
                return
        raise MotionDnaError("Unknown version: %s" % version, "version_not_found", 404)
    updated = _update(project_id, _mutate)
    write_skill(_get(project_id))
    return updated


def revert_version(project_id, version=1):
    """Roll the working package back to a stored version (default baseline)."""
    version = int(version)

    def _mutate(record):
        entry = next((v for v in (record.get("versions") or [])
                      if int(v.get("version") or 0) == version), None)
        if not entry:
            raise MotionDnaError("Unknown version: %s" % version,
                                 "version_not_found", 404)
        baseline = record.get("baseline_package") or {}
        package = dict(baseline) if version == int(baseline.get("version") or 1) \
            else None
        if package is None:
            raise MotionDnaError(
                "Only the frozen baseline (v%s) can be restored — later "
                "versions exist as change records." % baseline.get("version"),
                "version_unavailable", 409)
        record["package"] = package
        record["guardrails"] = run_guardrails(record, package)
        record["versions"].append({
            "version": _next_version(record),
            "iso": _iso_now(),
            "kind": "rollback",
            "source": "owner",
            "changes": [],
            "status": "verified",
            "note": "Rolled back to baseline v%s." % baseline.get("version"),
        })
    return _update(project_id, _mutate)


def record_feedback(project_id, verdict, note=None, render_media_id=None):
    """Owner reject/refine of a reconstruction — bumps the skill version and
    records the note in the Vault skill (the ads_references pattern)."""
    verdict = str(verdict or "").strip().lower()
    if verdict not in ("rejected", "refined", "approved", "note"):
        raise MotionDnaError("verdict must be rejected, refined, approved or note.",
                             "invalid_verdict")
    entry = {"iso": _iso_now(), "verdict": verdict,
             "note": str(note or "").strip()[:2000] or None,
             "render_media_id": str(render_media_id or "")[:60] or None}

    def _mutate(record):
        record.setdefault("feedback", []).append(entry)
        record["skill_version"] = int(record.get("skill_version") or 1) + 1
    updated = _update(project_id, _mutate)
    write_skill(updated)
    return updated


# ---------------------------------------------------------------------------
# Vault skill storage (per-project reconstruction skill)
# ---------------------------------------------------------------------------
def _skill_dir(project):
    slug = project.get("skill_slug") or _slug_for(project)
    return os.path.join(_skills_root(), slug)


def _skill_markdown(project):
    reference = project.get("reference") or {}
    deconstruction = project.get("deconstruction") or {}
    mapping = project.get("mapping") or {}
    package = project.get("package") or {}
    feedback = project.get("feedback") or []
    versions = project.get("versions") or []
    lines = [
        "---",
        'name: "MOTION DNA reconstruction — %s"' % (project.get("name")
                                                    or project["id"]).replace('"', "'"),
        'description: "Compiled reconstruction package for the %s reference '
        'video: deconstruction, replacement mapping, semantic action '
        'translation, guardrail results and version history. Reuse the '
        'validated techniques; never carry project-specific identity between '
        'reconstructions." (v%s)' % (reference.get("source_platform") or "upload",
                                     project.get("skill_version", 1)),
        "---",
        "",
        "# SKILL: MOTION DNA RECONSTRUCTION — %s" % (project.get("name") or project["id"]),
        "",
        "## Reference",
        "- Platform: %s" % (reference.get("source_platform") or "local upload"),
        "- Duration: %ss · Aspect: %s" % (reference.get("duration"),
                                          reference.get("aspect_ratio") or "?"),
        "- Vision quality: %s" % (deconstruction.get("vision_quality") or "pending"),
        "",
        "## Replacement mapping (project-specific — do NOT reuse verbatim)",
        "- Subject mode: %s" % (mapping.get("subject_mode") or "?"),
        "- Product: %s (category: %s) — supplied images are the source of truth."
        % ((mapping.get("product") or {}).get("name") or "?",
           (mapping.get("product") or {}).get("category") or "?"),
    ]
    for entry in mapping.get("entries") or []:
        lines.append("- %s: %s" % (entry.get("entity"), entry.get("instruction")))
    lines += [
        "",
        "## Reusable techniques (validated knowledge ONLY)",
    ]
    verified = [v for v in versions if v.get("status") == "verified"
                and v.get("kind") == "improvement"]
    if verified:
        for version in verified[-5:]:
            for change in version.get("changes") or []:
                lines.append("- %s: %s → %s" % (change.get("stage"),
                                                change.get("observation"),
                                                change.get("fix")))
    else:
        lines.append("- No validated improvements yet.")
    lines += [
        "",
        "## Current package version: %s" % (package.get("version") or "-"),
        "",
        "## Version history",
    ]
    for version in versions[-10:]:
        lines.append("- v%s [%s] %s — %s" % (version.get("version"),
                                             version.get("kind"),
                                             version.get("status"),
                                             (version.get("note") or "")[:160]))
    lines += ["", "## Owner feedback", ""]
    if not feedback:
        lines.append("- No feedback yet.")
    else:
        for entry in feedback[-10:]:
            lines.append("- [%s] %s — %s" % (entry.get("verdict"), entry.get("iso"),
                                             (entry.get("note") or "")[:300]))
    lines.append("")
    return "\n".join(lines)


def write_skill(project):
    """Atomically (re)write the Vault skill for a reconstruction project."""
    project = project or {}
    if not project.get("id"):
        return None
    directory = _skill_dir(project)
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "SKILL.md")
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(_skill_markdown(project))
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return None
    try:  # register so the Skill Builder/registry sees the version
        from . import skill_registry
        skill_registry.register(project["skill_slug"],
                                os.path.relpath(path, config.VAULT_DIR),
                                meta={"source": "ads_motion_dna"})
    except Exception:
        pass
    return path


def list_skills():
    """Every Vault skill created from a MOTION DNA reconstruction."""
    skills = []
    try:
        entries = sorted(os.listdir(_skills_root()))
    except OSError:
        entries = []
    for name in entries:
        if not name.startswith("motion-dna-"):
            continue
        path = os.path.join(_skills_root(), name, "SKILL.md")
        try:
            with open(path, "r", encoding="utf-8") as handle:
                content = handle.read()
        except OSError:
            continue
        match = re.search(r'(?m)^name:\s*"MOTION DNA reconstruction — (.+?)"\s*$', content)
        vmatch = re.search(r'\(v(\d+)\)\s*$', content[:1200], re.M)
        skills.append({
            "slug": name,
            "name": match.group(1) if match else name,
            "version": int(vmatch.group(1)) if vmatch else 1,
            "updated_iso": datetime.fromtimestamp(
                os.path.getmtime(path), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        })
    return sorted(skills, key=lambda s: s.get("updated_iso") or "", reverse=True)


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------
def list_projects():
    with _lock:
        store = _read_store()
        projects = [_public(p) for p in (store.get("projects") or [])]
    return sorted(projects, key=lambda p: p.get("created_iso") or "", reverse=True)


def get_project(project_id):
    return _public(_get(project_id))


def set_name(project_id, name):
    name = str(name or "").strip()[:120]
    if not name:
        raise MotionDnaError("A name is required.", "name_required")
    return _update(project_id, lambda p: p.update({"name": name}))


def delete_project(project_id):
    with _lock:
        store = _read_store()
        projects = store.get("projects") or []
        remaining = [p for p in projects if p.get("id") != project_id]
        if len(remaining) == len(projects):
            raise MotionDnaError("Unknown Motion DNA project: %s" % project_id,
                                 "project_not_found", 404)
        store["projects"] = remaining
        _write_store(store)
    return True
