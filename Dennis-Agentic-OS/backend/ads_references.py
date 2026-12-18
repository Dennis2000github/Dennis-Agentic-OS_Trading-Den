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
    scenes = (ref.get("analysis") or {}).get("scenes") or []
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
        "- Reverse engineering: %s structural analysis (probe + scene detection); "
        "no frame-by-frame vision pass yet — owner feedback refines this recipe." % (
            (ref.get("analysis") or {}).get("quality") or "none"),
        "",
        "## Captured structure",
        "- Duration: %s" % (ref.get("duration") or "unknown"),
        "- Aspect: %s" % (ref.get("aspect_ratio") or "unknown"),
        "- Beats: %s" % _beats_text(ref),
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
                path, error = skill_media.download_section(
                    url, out_dir, max_seconds=DOWNLOAD_MAX_SECONDS, ytdlp_argv=argv)
                if not path:
                    raise ReferenceError(error or "The video could not be downloaded.", "download_failed")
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

        def _mutate(record):
            probed = skill_media.probe(local_path) or {}
            duration = probed.get("duration_seconds") or 0
            scenes, _scene_error = skill_media.detect_scenes(
                local_path, duration=duration) if local_path else ([], "missing file")
            width = probed.get("width")
            height = probed.get("height")
            record["status"] = "ready"
            record["reason"] = None
            record["media_id"] = (media_record or {}).get("id") or record.get("media_id")
            record["duration"] = round(float(duration), 2) if duration else None
            record["aspect_ratio"] = skill_media._aspect(width, height) if width and height else None
            record["scene_count"] = len(scenes or [])
            record["analysis"] = {
                "quality": "structural",
                "scenes": [
                    {"start": round(float(s.get("start") or s.get("time") or 0), 2)}
                    for s in (scenes or [])[:60]
                ],
                "analyzed_iso": _iso_now(),
            }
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
    with _lock:
        store = _read_store()
        refs = store.get("references") or []
        # Same source + format → return the existing reference (idempotent).
        for existing in refs:
            if (existing.get("skill_slug") == ref["skill_slug"]
                    and existing.get("format_id") == format_id):
                return _public(existing)
        refs.insert(0, ref)
        store["references"] = refs
        _write_store(store)

    thread = threading.Thread(target=_analyze, args=(ref["id"],), daemon=True)
    thread.start()
    return _public(ref)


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
