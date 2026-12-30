"""Ads reference videos — the Format Library's reverse-engineering memory.

Owners attach reference videos (local upload, or a TikTok / YouTube /
Facebook link) to Ads Format Library formats. When a reference is used for a
product's production the agent reverse-engineers its structure (probe +
scene detection), stores the learned recipe as a Vault skill, and reuses the
skill on every later use — the video is never analyzed twice.

The skill keeps improving: every owner reject/refine of a rendered video is
recorded as feedback and folded back into the Vault skill (version bump).

Fallback rule (mirrors the owner-facing contract): if a character or the
reference video cannot be used (format does not support Character mode,
reference not ready / failed), production falls back to Faceless with the
format's original seeded prompt and an explicit note on the render.

Storage: ``data/studio/ads_references.json``. Skills: atomic
``vault/Skills/ads-reference-<slug>/SKILL.md`` writes (the
``ads_styles.ensure_vault_skill`` pattern).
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
from . import video_formats

try:  # resolve the Vault skills root dynamically (tests relocate the Vault)
    from . import skill_access

    def _skills_root():
        return skill_access.VAULT_SKILLS_ROOT()
except Exception:  # pragma: no cover - direct fallback
    def _skills_root():
        return os.path.join(config.VAULT_DIR, "Skills")

DATA_DIR = os.path.join(config.DATA_DIR, "studio")
REFERENCES_FILE = os.path.join(DATA_DIR, "ads_references.json")
SCHEMA_VERSION = 1

#: Longest stretch of a linked video we download for analysis.
DOWNLOAD_MAX_SECONDS = 25

#: Owner-selectable clip duration for production (the AI video generator's
#: workable range) — a reference recipe always mirrors at least 10 seconds.
MIN_DURATION_SECONDS = 10
MAX_DURATION_SECONDS = 60
DEFAULT_DURATION_SECONDS = 10

#: Platforms accepted for linked references (owner's contract).
LINK_PLATFORMS = {
    "youtube": ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    "tiktok": ("tiktok.com",),
    "facebook": ("facebook.com", "fb.watch", "fb.com"),
}

_lock = threading.RLock()


class ReferenceError(Exception):
    def __init__(self, message, code="reference_error", status=400):
        super().__init__(message)
        self.code = code
        self.status = status


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def _iso_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S." + "%fZ")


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
    if not os.path.isfile(REFERENCES_FILE):
        return {"schema_version": SCHEMA_VERSION, "references": []}
    try:
        with open(REFERENCES_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except Exception:
        return {"schema_version": SCHEMA_VERSION, "references": []}
    if not isinstance(data, dict):
        return {"schema_version": SCHEMA_VERSION, "references": []}
    data.setdefault("schema_version", SCHEMA_VERSION)
    data.setdefault("references", [])
    return data


def _write_store(data):
    data["schema_version"] = SCHEMA_VERSION
    data["updated_iso"] = _iso_now()
    _atomic_write(REFERENCES_FILE, data)


def _public(ref):
    out = dict(ref)
    return out


def _update(ref_id, mutator):
    with _lock:
        store = _read_store()
        refs = store.get("references") or []
        target = None
        for ref in refs:
            if ref.get("id") == ref_id:
                target = ref
                break
        if target is None:
            raise ReferenceError("Unknown reference: %s" % ref_id, "reference_not_found", 404)
        mutator(target)
        store["references"] = refs
        _write_store(store)
        return _public(target)


def _slug_for(ref):
    """Stable short slug — same source always maps to the same skill."""
    signature = "%s|%s|%s" % (ref.get("source_type"), ref.get("source_url"),
                              ref.get("media_id"))
    digest = hashlib.sha1(signature.encode("utf-8")).hexdigest()[:8]
    return "ads-reference-" + digest


def _detect_link_platform(url):
    host = (url or "").lower()
    for platform, hosts in LINK_PLATFORMS.items():
        if any(needle in host for needle in hosts):
            return platform
    return None


def _ytdlp_argv():
    """Resolve a working yt-dlp command, or None (skill_builder pattern)."""
    # The app's own bin dir first (agent-skill-builder/bin) — the server may
    # run with a minimal PATH where a machine-wide yt-dlp is invisible.
    argv = skill_media.ytdlp_command()
    if argv:
        return argv
    from shutil import which
    exe = which("yt-dlp")
    if exe:
        return [exe]
    import sys
    for py in (sys.executable, "python3"):
        if py:
            try:
                code, _out, _err = skill_media.run([py, "-c", "import yt_dlp"], timeout=20)
                if code == 0:
                    return [py, "-m", "yt_dlp"]
            except Exception:
                continue
    return None


# ---------------------------------------------------------------------------
# vault skill (the reverse-engineering memory)
# ---------------------------------------------------------------------------
def _skill_dir(ref):
    slug = ref.get("skill_slug") or _slug_for(ref)
    return os.path.join(_skills_root(), slug)


def _beats_text(ref):
    analysis = ref.get("analysis") or {}
    timeline = analysis.get("timeline") or []
    if timeline:
        parts = []
        for action in timeline[:12]:
            parts.append("%.1f-%.1fs %s" % (
                float(action.get("start") or 0), float(action.get("end") or 0),
                str(action.get("action") or "")[:110]))
        return "%d action beat(s): %s." % (len(timeline), " → ".join(parts))
    scenes = analysis.get("scenes") or []
    if not scenes:
        return "Scene timing not captured yet — structural analysis pending."
    parts = []
    for index, scene in enumerate(scenes[:12], start=1):
        start = scene.get("start") or scene.get("time") or 0
        parts.append("%d. %.1fs" % (index, float(start or 0)))
    return "%d scene beat(s): %s." % (len(scenes), " → ".join(parts))


def _skill_markdown(ref):
    name = ref.get("name") or "Reference video"
    fmt = video_formats.get_format(ref.get("format_id") or "")
    fmt_name = (fmt or {}).get("name") or ref.get("format_id") or "—"
    modes = " / ".join((fmt or {}).get("subject_modes") or ["faceless"])
    feedback = ref.get("feedback") or []
    lines = [
        "---",
        'name: "Ads reference recipe — %s"' % name.replace('"', "'"),
        'description: "Reverse-engineered structure of the reference video for the '
        '%s format. Reuse this recipe instead of re-analyzing the video; it '
        'improves with every owner reject/refine." (v%s)' % (fmt_name, ref.get("skill_version", 1)),
        "---",
        "",
        "# SKILL: ADS REFERENCE RECIPE — %s" % (name or ref.get("id")),
        "",
        "## Source",
        "- Reference: `%s` (%s)" % (ref.get("id"), ref.get("source_type")),
        "- Platform: %s" % (ref.get("source_platform") or "local upload"),
        "- Origin: %s" % (ref.get("source_url") or "uploaded file (media %s)" % ref.get("media_id")),
        "- Format: %s (`%s`)" % (fmt_name, ref.get("format_id")),
        "- Subject-mode requirement: %s" % modes,
        "- Audio: %s" % (
            "SILENT — every production from this recipe must contain NO speech "
            "and NO music (owner's music-plagiarism guard for affiliate posts)."
            if ref.get("audio_mode") == "silent"
            else "Sound on — mirror the reference's sound design; never carry "
                 "third-party music into production unless the owner owns it."),
        "- Reverse engineering: %s analysis%s" % (
            (ref.get("analysis") or {}).get("quality") or "none",
            (" (probe + scene detection + keyframe vision pass — the motion "
             "timeline below is the mirror source)." if
             (ref.get("analysis") or {}).get("quality") == "visual" else
             " (probe + scene detection); no vision pass yet — re-analyze the "
             "reference to capture its motion timeline.")),
        "",
        "## Captured structure",
        "- Duration: %s" % (ref.get("duration") or "unknown"),
        "- Aspect: %s" % (ref.get("aspect_ratio") or "unknown"),
        "- Clip to mirror: first ~%ss of the structure (AI video generator range)."
        % (ref.get("target_duration") or DEFAULT_DURATION_SECONDS),
        "- Beats: %s" % _beats_text(ref),
    ]
    analysis = ref.get("analysis") or {}
    if analysis.get("quality") == "visual" and analysis.get("timeline"):
        camera = analysis.get("camera") or {}
        camera_bits = " ".join(str(camera.get(key) or "") for key in
                               ("framing", "angle", "movement", "zoom")).strip()
        environment = analysis.get("environment") or {}
        if camera_bits:
            lines.append("- Camera: %s (confidence %s)" % (
                camera_bits, camera.get("confidence")))
        if environment.get("background") or environment.get("lighting"):
            lines.append("- Setting: %s · %s" % (
                environment.get("background") or "unknown background",
                environment.get("lighting") or "unknown lighting"))
        lines += [
            "",
            "## Motion timeline (per-beat actions to mirror)",
        ]
        for action in analysis["timeline"][:12]:
            lines.append("- [%.1f-%.1fs] %s (intent: %s%s)" % (
                float(action.get("start") or 0), float(action.get("end") or 0),
                action.get("action"), action.get("intent"),
                ", product interaction" if action.get("product_interaction") else ""))
    lines += [
        "",
        "## Production rules",
        "- Reuse this recipe for every product produced with this reference — "
        "never re-download or re-analyze the source video.",
        "- If the product's Subject Mode is Character and the format allows it, "
        "carry the recipe with the owner's character sheet.",
        "- If a limitation blocks the character or the reference (mode mismatch, "
        "reference failed), fall back to Faceless with the format's original "
        "seeded prompt and write the fallback note onto the render.",
        "",
        "## Usage history",
    ]
    usage = ref.get("usage") or []
    if not usage:
        lines.append("- Not used yet.")
    else:
        for entry in usage[-10:]:
            lines.append("- %s — recommendation `%s`" % (entry.get("iso"), entry.get("recommendation_id")))
    lines += ["", "## Owner feedback (reject / refine → smarter recipe)", ""]
    if not feedback:
        lines.append("- No feedback yet.")
    else:
        for entry in feedback[-15:]:
            lines.append("- [%s] %s — %s" % (
                entry.get("verdict", "note"), entry.get("iso"),
                (entry.get("note") or "").replace("\n", " ")[:400]))
    lines.append("")
    return "\n".join(lines)


def write_skill(ref):
    """Atomically (re)write the Vault skill for a reference."""
    ref = ref or {}
    if not ref.get("id"):
        return None
    directory = _skill_dir(ref)
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "SKILL.md")
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(_skill_markdown(ref))
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return path


# ---------------------------------------------------------------------------
# vault skills as reusable styles (survive reference deletion)
# ---------------------------------------------------------------------------
_FRONT_TITLE_RE = re.compile(r'(?m)^name:\s*"?(.+?)"?\s*$')
_FRONT_DESC_RE = re.compile(
    r'(?ms)^description:\s*"(.*?)"(?:\s*\(v(\d+)\))?\s*$')
_CAPTURED_RE = {
    "duration": re.compile(r"(?m)^- Duration:\s*(.+?)\s*$"),
    "aspect": re.compile(r"(?m)^- Aspect:\s*(.+?)\s*$"),
    "clip": re.compile(r"(?m)^- Clip to mirror: first ~([0-9.]+)s"),
    "beats": re.compile(r"(?m)^- Beats:\s*(\d+) scene beat"),
    "format": re.compile(r"(?m)^- Format:\s*(.+?)\s*\(`"),
    "platform": re.compile(r"(?m)^- Platform:\s*(.+?)\s*$"),
}


def _read_skill_file(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


def list_skills():
    """Every Vault skill created from a reference video — the Ads Style
    dropdown's source of truth. These survive deleting the reference video:
    the SKILL.md stays in the Vault, so the recipe stays reusable forever.
    """
    skills = []
    try:
        entries = sorted(os.listdir(_skills_root()))
    except OSError:
        entries = []
    for name in entries:
        if not name.startswith("ads-reference-"):
            continue
        path = os.path.join(_skills_root(), name, "SKILL.md")
        content = _read_skill_file(path)
        if not content:
            continue

        def captured(pattern, default=None):
            match = pattern.search(content)
            return (match.group(1).strip() if match else default)

        title = captured(_FRONT_TITLE_RE) or name
        desc_match = _FRONT_DESC_RE.search(content)
        version = 1
        if desc_match:
            try:
                version = int(desc_match.group(2) or 1)
            except (TypeError, ValueError):
                version = 1
        duration_text = captured(_CAPTURED_RE["duration"]) or "unknown"
        try:
            duration = float(duration_text)
        except (TypeError, ValueError):
            duration = None
        clip = captured(_CAPTURED_RE["clip"])
        skills.append({
            "id": "skill:" + name,
            "slug": name,
            "name": title.replace("Ads reference recipe — ", ""),
            "description": (desc_match.group(1).strip() if desc_match else ""),
            "format": captured(_CAPTURED_RE["format"]) or "—",
            "platform": captured(_CAPTURED_RE["platform"]) or "local",
            "duration": duration,
            "duration_text": duration_text,
            "clip_seconds": float(clip) if clip else None,
            "beats": int(captured(_CAPTURED_RE["beats"]) or 0),
            "aspect": captured(_CAPTURED_RE["aspect"]) or "9:16",
            "version": version,
            "created_iso": (os.path.getmtime(path)
                            and datetime.fromtimestamp(
                                os.path.getmtime(path), tz=timezone.utc)
                            .strftime("%Y-%m-%dT%H:%M:%SZ")),
        })
    return sorted(skills, key=lambda s: (s.get("created_iso") or ""), reverse=True)


def skill_as_style(reference):
    """Build an Ads-Style-shaped record from a Vault reference skill.

    ``reference`` is ``"skill:<slug>"`` or the bare slug. The SKILL.md body
    (after the frontmatter) IS the recipe — ``change_style`` freezes it into
    the recommendation's brief, so production mirrors the learned structure
    exactly like any other style preset.
    """
    slug = str(reference or "").strip()
    if slug.startswith("skill:"):
        slug = slug[len("skill:"):]
    if not slug.startswith("ads-reference-"):
        raise ReferenceError("Not a reference skill: %s" % reference, "unknown_reference_skill", 404)
    path = os.path.join(_skills_root(), slug, "SKILL.md")
    content = _read_skill_file(path)
    if not content:
        raise ReferenceError("Reference skill not found in the Vault: %s" % slug,
                             "unknown_reference_skill", 404)
    entry = next((s for s in list_skills() if s["slug"] == slug), None)
    if not entry:
        raise ReferenceError("Reference skill not found in the Vault: %s" % slug,
                             "unknown_reference_skill", 404)
    body = content.split("---", 2)[-1].lstrip("\n")
    clip = int(entry.get("clip_seconds") or DEFAULT_DURATION_SECONDS)
    instructions = (
        "Mirror the reverse-engineered reference recipe below — reuse the stored "
        "skill instead of re-analyzing the source video. Mirror the first ~%ds "
        "of the structure (AI video generator range).%s%s" % (
            clip,
            "\n\n" if body.strip() else "",
            body.strip()[:2400],
        )
    )
    return {
        "id": "skill:%s" % slug,
        "name": "%s (reference skill)" % entry["name"],
        "group": "From reference",
        "summary": entry["description"] or ("Vault recipe %s — %s · %s" % (
            entry["format"], entry["duration_text"], entry["aspect"])),
        "platform": "TikTok, Reels, Shorts",
        "source": "reference_skill",
        "best_for": [],
        "keywords": ["reference", entry["platform"].lower()],
        "format_id": "",
        "subformat_id": "",
        "visual_aesthetic": "Mirrors the captured reference structure.",
        "presentation_style": "Reference-recipe motion control",
        "camera_direction": "Follow the recipe's beats and camera moves.",
        "subject_direction": "",
        "scene_design": "Scene beats as captured in the Vault skill.",
        "lighting": "",
        "editing_direction": "Match the recipe's pacing (first ~%ds)." % clip,
        "story_structure": "Hook → product beats → CTA as captured.",
        "hook": "Open the way the reference opens.",
        "product_presentation": "The new product replaces the reference's product 1:1.",
        "cta": "Close the way the reference closes.",
        "audio_direction": "",
        "image_instructions": "",
        "video_instructions": instructions[:2400],
        "duration_hint": "%ds" % clip,
        "aspect_ratio": entry["aspect"] or "9:16",
        "platforms": ["tiktok", "reels", "shorts"],
        "subject_modes": ["faceless", "character"],
        "required_references": ["product image"],
        "prompt": instructions[:2400],
        "version": entry["version"],
        "skill_slug": slug,
    }


# ---------------------------------------------------------------------------
# background analysis (the reverse-engineering pass)
# ---------------------------------------------------------------------------
def _analyze(ref_id):
    """Reverse-engineer the reference: resolve the file, probe it, detect
    scene beats. Never raises — failures land on the record with a reason."""
    try:
        with _lock:
            store = _read_store()
            ref = next((r for r in store.get("references") or [] if r.get("id") == ref_id), None)
        if not ref:
            return
        source_type = ref.get("source_type")
        local_path = None
        media_record = None
        if source_type == "upload":
            from . import studio_media as media
            try:
                local_path, media_record = media.open_path(ref.get("media_id"))
            except Exception as exc:
                _update(ref_id, lambda r: r.update({
                    "status": "failed",
                    "reason": "The uploaded video is missing from the media library: %s" % exc,
                }))
                return
        else:
            # Link: download the first stretch with yt-dlp, ingest into the
            # media library so every later use reads the local copy.
            from . import studio_media as media
            from . import skill_sources
            url = ref.get("source_url") or ""
            try:
                skill_sources.validate_public_url(url)
            except Exception as exc:
                _update(ref_id, lambda r: r.update({
                    "status": "failed", "reason": "Link rejected: %s" % exc,
                }))
                return
            argv = _ytdlp_argv()
            if not argv:
                _update(ref_id, lambda r: r.update({
                    "status": "failed",
                    "reason": "yt-dlp is not available on the server — install it to attach links.",
                }))
                return
            out_dir = tempfile.mkdtemp(prefix="ads-ref-")
            try:
                # Cover the owner-selected clip duration even when it exceeds
                # the default analysis window.
                max_seconds = max(DOWNLOAD_MAX_SECONDS,
                                  int(ref.get("target_duration") or 0))
                path, error = skill_media.download_section(
                    url, out_dir, max_seconds=max_seconds, ytdlp_argv=argv)
                if not path:
                    raise ReferenceError(error or "The video could not be downloaded.", "download_failed")
                # A reference must BE a video: platforms like TikTok happily
                # hand back audio-only files for photo/slideshow posts.
                streams = skill_media.stream_info(path)
                if not streams.get("video_codec"):
                    raise ReferenceError(
                        "The link only contains audio — no video stream (the post is "
                        "likely a photo/slideshow post, or the video is region/age "
                        "locked). Paste a direct video URL instead.", "audio_only")
                # Some platforms serve HEVC/HVC1, which browsers refuse to play
                # — normalize those clips to H.264/AAC MP4.
                if streams.get("video_codec") in ("hevc", "hvc1", "hvc1.1", "hvc1.2"):
                    transcoded, transcode_error = skill_media.transcode_to_h264(path, out_dir)
                    if not transcoded:
                        raise ReferenceError(
                            "The video is HEVC and could not be transcoded: %s"
                            % transcode_error, "transcode_failed")
                    path = transcoded
                with open(path, "rb") as handle:
                    data = handle.read()
                guessed = "video/mp4"
                lowered = path.lower()
                if lowered.endswith(".webm"):
                    guessed = "video/webm"
                elif lowered.endswith(".mov"):
                    guessed = "video/quicktime"
                media_record = media.add_bytes(
                    data, guessed, kind="video",
                    filename=os.path.basename(path) or "reference.mp4",
                    meta={"provider": "ads_reference", "role": "input",
                          "source_url": url},
                )
                local_path, _ = media.open_path(media_record["id"])
                # Name the reference after the source video so its Vault
                # skill is identifiable in the Ads Style dropdown.
                title, _title_error = skill_media.video_title(url, ytdlp_argv=argv)
                if title and (not ref.get("name")
                              or ref["name"] == "%s reference" % ref.get("source_platform", "").capitalize()):
                    ref["name"] = title
            except ReferenceError as exc:
                _update(ref_id, lambda r: r.update({"status": "failed", "reason": str(exc)}))
                return
            except Exception as exc:
                _update(ref_id, lambda r: r.update({
                    "status": "failed",
                    "reason": "The video could not be downloaded: %s" % exc,
                }))
                return
            finally:
                shutil.rmtree(out_dir, ignore_errors=True)

        # Motion pass (Stage-2 deconstruction: bounded keyframes + one vision
        # call) — runs BEFORE the store update so the model call never holds
        # the store lock. A vision failure degrades honestly to the structural
        # timeline; the reference still attaches.
        probed = skill_media.probe(local_path) or {}
        duration = probed.get("duration_seconds") or 0
        motion = None
        motion_note = None
        if local_path and duration:
            try:
                from . import ads_motion_dna
                motion, _frames_dir = ads_motion_dna.deconstruct_video(
                    local_path, duration)
                if _frames_dir:
                    shutil.rmtree(_frames_dir, ignore_errors=True)
            except Exception as exc:  # vision unavailable / failed
                motion_note = str(exc)[:220]

        def _mutate(record):
            scenes, _scene_error = skill_media.detect_scenes(
                local_path, duration=duration) if local_path else ([], "missing file")
            width = probed.get("width")
            height = probed.get("height")
            record["status"] = "ready"
            record["reason"] = None
            record["media_id"] = (media_record or {}).get("id") or record.get("media_id")
            record["name"] = ref.get("name") or record.get("name")
            record["duration"] = round(float(duration), 2) if duration else None
            record["aspect_ratio"] = skill_media._aspect(width, height) if width and height else None
            record["scene_count"] = len(scenes or [])
            analysis = {
                "quality": "structural",
                "scenes": [
                    {"start": round(float(s.get("start") or s.get("time") or 0), 2)}
                    for s in (scenes or [])[:60]
                ],
                "analyzed_iso": _iso_now(),
            }
            if motion and (motion.get("vision_quality") == "visual"
                           and motion.get("timeline")):
                # Real motion control: per-beat actions + camera + setting.
                analysis.update({
                    "quality": "visual",
                    "confidence": motion.get("confidence"),
                    "timeline": motion.get("timeline") or [],
                    "camera": motion.get("camera") or {},
                    "environment": motion.get("environment") or {},
                    "character": motion.get("character") or {},
                    "clothing": motion.get("clothing") or {},
                    "accessories": motion.get("accessories") or [],
                    "summary": motion.get("summary"),
                    "vision_note": None,
                })
            elif motion_note:
                analysis["vision_note"] = motion_note
            record["analysis"] = analysis
        updated = _update(ref_id, _mutate)
        write_skill(updated)
    except Exception as exc:  # never crash the worker thread
        try:
            _update(ref_id, lambda r: r.update({
                "status": "failed",
                "reason": "Reverse engineering failed: %s" % exc,
            }))
        except Exception:
            pass


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------
def list_references():
    with _lock:
        store = _read_store()
        refs = [_public(r) for r in (store.get("references") or [])]
    return sorted(refs, key=lambda r: r.get("created_iso") or "", reverse=True)


def get_reference(ref_id):
    with _lock:
        store = _read_store()
        for ref in store.get("references") or []:
            if ref.get("id") == ref_id:
                return _public(ref)
    raise ReferenceError("Unknown reference: %s" % ref_id, "reference_not_found", 404)


def create_reference(payload):
    payload = payload if isinstance(payload, dict) else {}
    format_id = str(payload.get("format_id") or "").strip()
    if not format_id:
        raise ReferenceError("A format is required.", "format_required")
    try:
        fmt = video_formats.get_format(format_id)
    except video_formats.FormatError:
        raise ReferenceError("Unknown format: %s" % format_id, "format_not_found", 404)
    if not fmt:
        raise ReferenceError("Unknown format: %s" % format_id, "format_not_found", 404)
    source_type = str(payload.get("source_type") or "").strip()
    if source_type not in ("upload", "link"):
        raise ReferenceError("source_type must be 'upload' or 'link'.", "invalid_source_type")
    try:
        target_duration = float(payload.get("target_duration") or DEFAULT_DURATION_SECONDS)
    except (TypeError, ValueError):
        target_duration = float(DEFAULT_DURATION_SECONDS)
    target_duration = max(float(MIN_DURATION_SECONDS),
                          min(float(MAX_DURATION_SECONDS), target_duration))
    audio_mode = str(payload.get("audio_mode") or "sound").strip().lower()
    if audio_mode not in ("sound", "silent"):
        audio_mode = "sound"

    now = _iso_now()
    ref = {
        "id": "ref_" + uuid.uuid4().hex[:16],
        "format_id": format_id,
        "name": str(payload.get("name") or "").strip()[:120] or None,
        "source_type": source_type,
        "source_platform": "local",
        "source_url": None,
        "media_id": None,
        "status": "preparing",
        "reason": None,
        "target_duration": round(target_duration, 1),
        "audio_mode": audio_mode,
        "duration": None,
        "aspect_ratio": None,
        "scene_count": 0,
        "analysis": None,
        "skill_slug": None,
        "skill_version": 1,
        "usage": [],
        "usage_count": 0,
        "last_used_iso": None,
        "feedback": [],
        "created_iso": now,
    }

    if source_type == "upload":
        media_id = str(payload.get("media_id") or "").strip()
        if not media_id:
            raise ReferenceError("An uploaded video (media id) is required.", "media_required")
        from . import studio_media as media
        record = media.find(media_id)
        if record is None:
            raise ReferenceError("Media %s was not found in the library." % media_id, "media_not_found", 404)
        if (record.get("kind") or "").lower() != "video":
            raise ReferenceError("The attached media is not a video.", "not_a_video")
        ref["media_id"] = media_id
        ref["name"] = ref["name"] or record.get("title") or record.get("filename") or "Reference video"
    else:
        url = str(payload.get("url") or "").strip()
        if not url:
            raise ReferenceError("A video link is required.", "url_required")
        platform = _detect_link_platform(url)
        if not platform:
            raise ReferenceError(
                "Only TikTok, YouTube and Facebook video links are supported.", "unsupported_platform")
        ref["source_type"] = "link"
        ref["source_platform"] = platform
        ref["source_url"] = url
        ref["name"] = ref["name"] or "%s reference" % platform.capitalize()

    ref["skill_slug"] = _slug_for(ref)
    retry_id = None
    with _lock:
        store = _read_store()
        refs = store.get("references") or []
        # Same source + format → return the existing reference (idempotent).
        for existing in refs:
            if (existing.get("skill_slug") == ref["skill_slug"]
                    and existing.get("format_id") == format_id):
                if existing.get("status") != "failed":
                    return _public(existing)
                # A failed attach (e.g. yt-dlp was missing when it was added)
                # is retried by adding the same link again: reset the record
                # and run the reverse-engineering pass anew.
                existing.update({
                    "status": "preparing",
                    "reason": None,
                    "target_duration": round(target_duration, 1),
                    "audio_mode": audio_mode,
                    "media_id": None,
                    "duration": None,
                    "aspect_ratio": None,
                    "scene_count": 0,
                    "analysis": None,
                })
                _write_store(store)
                retry_id = existing["id"]
        if retry_id is None:
            refs.insert(0, ref)
            store["references"] = refs
            _write_store(store)
            retry_id = ref["id"]

    thread = threading.Thread(target=_analyze, args=(retry_id,), daemon=True)
    thread.start()
    return _public(next((r for r in (store.get("references") or [])
                        if r.get("id") == retry_id), ref))


def reanalyze_motion(ref_id):
    """Upgrade an existing reference's analysis with a visual motion pass.

    Older references (and attaches that ran without a vision model) carry a
    structural-only analysis — scene timestamps with no motion description,
    which gives production nothing to mirror. This re-runs the full
    deconstruction (bounded keyframes + vision) on the ingested local copy.
    The reference returns to ``preparing`` and the UI polls it back to
    ``ready`` — the same lifecycle as the initial attach.
    """
    ref = get_reference(ref_id)  # 404 when unknown
    if not ref.get("media_id"):
        raise ReferenceError(
            "The reference has no local video to analyze — its attach never "
            "completed. Re-attach the video.", "no_local_media", 409)

    def _prepare(record):
        record["status"] = "preparing"
        record["reason"] = None
    _update(ref_id, _prepare)
    thread = threading.Thread(target=_analyze, args=(ref_id,), daemon=True)
    thread.start()
    return get_reference(ref_id)


def set_audio_mode(ref_id, mode):
    """Owner toggle on the reference card's speaker icon: sound ↔ silent.

    ``silent`` means every production from this reference renders with NO
    speech and NO music (the music-plagiarism guard for affiliate posts).
    The Vault skill is rewritten so the recipe always carries the rule.
    """
    mode = str(mode or "").strip().lower()
    if mode not in ("sound", "silent"):
        raise ReferenceError("audio_mode must be 'sound' or 'silent'.", "invalid_audio_mode")
    updated = _update(ref_id, lambda r: r.update({"audio_mode": mode}))
    write_skill(updated)
    return updated


def delete_reference(ref_id):
    with _lock:
        store = _read_store()
        refs = store.get("references") or []
        remaining = [r for r in refs if r.get("id") != ref_id]
        if len(remaining) == len(refs):
            raise ReferenceError("Unknown reference: %s" % ref_id, "reference_not_found", 404)
        store["references"] = remaining
        _write_store(store)
    return True


def record_feedback(ref_id, verdict, note, recommendation_id=None):
    verdict = str(verdict or "").strip().lower()
    if verdict not in ("rejected", "refined", "approved", "note"):
        raise ReferenceError("verdict must be rejected, refined, approved or note.", "invalid_verdict")
    entry = {
        "iso": _iso_now(),
        "verdict": verdict,
        "note": str(note or "").strip()[:2000] or None,
        "recommendation_id": str(recommendation_id or "").strip() or None,
    }

    def _mutate(ref):
        ref.setdefault("feedback", []).append(entry)
        ref["skill_version"] = int(ref.get("skill_version") or 1) + 1
    updated = _update(ref_id, _mutate)
    write_skill(updated)  # feedback feeds the recipe — version bump
    return updated


def mark_used(ref_id, recommendation_id):
    """Record a production use and store/refresh the Vault skill."""
    def _mutate(ref):
        ref["usage_count"] = int(ref.get("usage_count") or 0) + 1
        ref["last_used_iso"] = _iso_now()
        ref.setdefault("usage", []).append({
            "iso": _iso_now(),
            "recommendation_id": str(recommendation_id or "")[:60] or None,
        })
    updated = _update(ref_id, _mutate)
    write_skill(updated)
    return updated


def format_references(format_id):
    """Ready-or-not references attached to one format (popover view)."""
    return [r for r in list_references() if r.get("format_id") == format_id]
