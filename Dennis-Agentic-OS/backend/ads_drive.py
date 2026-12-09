"""Google Drive organization for Ads Studio products — Composio-backed.

One connector only: the existing Composio integration
(``backend.integrations.composio_adapter``). When a googledrive connection
exists AND the server-side execute path works, every product gets the
standard folder tree and its assets are uploaded:

    Ads Studio/
      Recommendations/
        <Product Name>/
          Source Images/  Crafted Images/  Product Information/
          Creative Brief/  Character References/
          Production/{Video,Audio,Thumbnails,Exports}

Honest limitations (documented from the integration audit): on the current
Composio tier the REST execute path 404s and session-scoped connections are
tied to agent sessions, so SERVER-side uploads may be unavailable even when
the owner is connected. Therefore this module ALWAYS mirrors the exact same
tree locally (``data/studio/drive/...``) and keeps a pending-sync queue, so
organization is never lost and sync can resume when Drive becomes usable.
A failed Drive upload never invalidates a successful Recommendation.

Idempotency: Drive folder ids are cached per product; local mirror writes
overwrite the same filenames (no duplicate files/folders on retries).
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading

from . import config

DATA_DIR = os.path.join(config.DATA_DIR, "studio")
DRIVE_DIR = os.path.join(DATA_DIR, "drive")
STATE_FILE = os.path.join(DATA_DIR, "ads_drive.json")

SCHEMA_VERSION = 1

FOLDER_TREE = {
    "Source Images": None,
    "Crafted Images": None,
    "Product Information": None,
    "Creative Brief": None,
    "Character References": None,
    "Production": {
        "Video": None,
        "Audio": None,
        "Thumbnails": None,
        "Exports": None,
    },
}

_lock = threading.RLock()


class DriveError(Exception):
    def __init__(self, message, code="drive_error", status=400):
        super().__init__(message)
        self.code = code
        self.status = status


def _read_store():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) and data.get("version") == SCHEMA_VERSION else {}
    except (OSError, ValueError):
        return {}


def _write_store(data):
    data.setdefault("version", SCHEMA_VERSION)
    os.makedirs(DATA_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".ads-drive-", suffix=".json")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, STATE_FILE)
        os.chmod(STATE_FILE, 0o600)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _iso_now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sanitize_name(name, limit=80):
    cleaned = re.sub(r"[^\w\s.-]+", "", str(name or ""), flags=re.UNICODE).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return (cleaned or "Product")[:limit]


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------
def status():
    """Honest Drive availability. Never throws."""
    info = {
        "connected": False,
        "server_execute": False,
        "available": False,
        "reason": "",
        "mirror_root": os.path.relpath(DRIVE_DIR, config.DATA_DIR),
    }
    try:
        from .integrations import composio_adapter
        connection = composio_adapter.resolve_connection("googledrive")
        if not connection:
            info["reason"] = "Google Drive is not connected. Connect it in Plugins → Composio, then re-run organization."
            return info
        info["connected"] = True
        # Probe the server-side execute path with a cheap, harmless call.
        try:
            result = composio_adapter.execute("GOOGLE_DRIVE_LIST_FILES", {"pageSize": 1})
            info["server_execute"] = True
            info["available"] = True
            info["account"] = (connection or {}).get("profile") or ""
            info["probe"] = "ok" if result else "empty"
        except Exception as exc:  # noqa: BLE001 — precise reporting matters here
            info["reason"] = (
                "Drive connection found, but server-side execution is unavailable on this "
                "Composio tier (%s). The local mirror stays authoritative; uploads will sync "
                "when execution becomes available." % str(exc)[:200]
            )
        return info
    except Exception as exc:  # noqa: BLE001
        info["reason"] = "Composio integration unavailable: %s" % str(exc)[:200]
        return info


# ---------------------------------------------------------------------------
# Local mirror (always works; the guaranteed organization layer)
# ---------------------------------------------------------------------------
def _mirror_paths(rec_id, product_name):
    root = os.path.join(DRIVE_DIR, "Ads Studio", "Recommendations", sanitize_name(product_name))
    paths = {"root": root, "subfolders": {}}
    def _walk(tree, prefix):
        for name, subtree in tree.items():
            path = os.path.join(prefix, name)
            paths["subfolders"][name] = path
            if isinstance(subtree, dict):
                _walk(subtree, path)
    _walk(FOLDER_TREE, root)
    paths["rec_id"] = rec_id
    return paths


def _write_mirror_file(path, data, filename):
    os.makedirs(path, exist_ok=True)
    target = os.path.join(path, filename)
    fd, tmp = tempfile.mkstemp(dir=path, prefix=".up-", suffix=".part")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, target)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return target


def _mirror_media_file(target_dir, media_id, label):
    from . import studio_media
    path, record = studio_media.open_path(str(media_id))
    if not path or not os.path.isfile(path):
        return None
    ext = os.path.splitext(record.get("filename") or "")[1] or ".bin"
    with open(path, "rb") as handle:
        data = handle.read()
    filename = "%s-%s%s" % (sanitize_name(label or record.get("title") or "asset", 60), media_id[-6:], ext)
    return _write_mirror_file(target_dir, data, filename)


# ---------------------------------------------------------------------------
# Drive-side helpers (used only when server execution is available)
# ---------------------------------------------------------------------------
def _drive_find_or_create_folder(adapter, name, parent_id, cache):
    key = "%s|%s" % (parent_id or "root", name)
    if key in cache:
        return cache[key]
    created = adapter.execute("GOOGLE_DRIVE_CREATE_FOLDER", {"name": name, "parent": parent_id or ""})
    folder_id = ""
    payload = created if isinstance(created, dict) else {}
    for key_option in ("id", "fileId", "folderId"):
        if payload.get(key_option):
            folder_id = str(payload[key_option])
            break
    if not folder_id and isinstance(payload.get("data"), dict):
        for key_option in ("id", "fileId"):
            if payload["data"].get(key_option):
                folder_id = str(payload["data"][key_option])
                break
    if folder_id:
        cache[key] = folder_id
    return folder_id


def _drive_upload_file(adapter, folder_id, path, filename):
    with open(path, "rb") as handle:
        import base64
        encoded = base64.b64encode(handle.read()).decode("ascii")
    return adapter.execute("GOOGLE_DRIVE_UPLOAD_FILE", {
        "name": filename,
        "folder": folder_id,
        "file": "data:application/octet-stream;base64," + encoded,
    })


# ---------------------------------------------------------------------------
# Public entry point (called after craft; never fails a recommendation)
# ---------------------------------------------------------------------------
def organize_product(rec):
    """Organize one recommendation's assets. Returns a status dict.

    Guarantees: local mirror always written; Drive attempted when
    available; no exception escapes to the caller.
    """
    result = {
        "recommendation_id": rec.get("id"),
        "mirror": {"written": 0, "root": None},
        "drive": {"available": False, "uploaded": 0, "folders_created": 0, "note": ""},
        "pending_sync": False,
        "iso": _iso_now(),
    }
    try:
        rec_id = rec.get("id")
        product_name = (rec.get("product") or {}).get("title") or rec.get("title") or "Product"
        paths = _mirror_paths(rec_id, product_name)
        for path in [paths["root"]] + list(paths["subfolders"].values()):
            os.makedirs(path, exist_ok=True)
        result["mirror"]["root"] = os.path.relpath(paths["root"], config.DATA_DIR)

        written = 0
        for index, image in enumerate(rec.get("original_images") or [], start=1):
            if image.get("media_id") and _mirror_media_file(
                    paths["subfolders"]["Source Images"], image["media_id"],
                    (rec.get("title") or "product") + " original " + str(index)):
                written += 1
        crafted = rec.get("crafted_images") or []
        for index, image in enumerate(crafted, start=1):
            if image.get("media_id") and _mirror_media_file(
                    paths["subfolders"]["Crafted Images"], image["media_id"],
                    (rec.get("title") or "product") + " crafted v" + str(index)):
                written += 1
        info_doc = {
            "recommendation_id": rec_id,
            "product": rec.get("product"),
            "generated_iso": result["iso"],
        }
        _write_mirror_file(paths["subfolders"]["Product Information"],
                           json.dumps(info_doc, indent=2).encode("utf-8"), "product-information.json")
        written += 1
        brief_doc = {
            "style": rec.get("style"),
            "subject_mode": rec.get("subject_mode"),
            "character": rec.get("character"),
            "creative_brief": rec.get("creative_brief"),
            "analysis": rec.get("analysis"),
        }
        _write_mirror_file(paths["subfolders"]["Creative Brief"],
                           json.dumps(brief_doc, indent=2, default=str).encode("utf-8"), "creative-brief.json")
        written += 1
        if rec.get("character"):
            for index, media_id in enumerate((rec.get("character") or {}).get("reference_media_ids") or [], start=1):
                if _mirror_media_file(paths["subfolders"]["Character References"], media_id,
                                      "character ref " + str(index)):
                    written += 1
        result["mirror"]["written"] = written

        # Drive upload — only when the server-side path really works.
        drive_state = status()
        result["drive"]["available"] = bool(drive_state.get("available"))
        if drive_state.get("available"):
            try:
                from .integrations import composio_adapter
                adapter = composio_adapter
                with _lock:
                    store = _read_store()
                    entry = (store.get("folders") or {}).get(rec_id) or {}
                    cache = dict(entry.get("ids") or {})
                root_id = entry.get("root_folder_id")
                if not root_id:
                    # Find or create Ads Studio/Recommendations/<Product>
                    ads_id = _drive_find_or_create_folder(adapter, "Ads Studio", "", cache)
                    recs_id = _drive_find_or_create_folder(adapter, "Recommendations", ads_id, cache)
                    root_id = _drive_find_or_create_folder(adapter, sanitize_name(product_name), recs_id, cache)
                uploaded = 0

                def _ensure(name, parent):
                    return _drive_find_or_create_folder(adapter, name, parent, cache)

                drive_ids = {"root": root_id}
                known_ids = set(cache.values())
                for name in ("Source Images", "Crafted Images", "Product Information",
                             "Creative Brief", "Character References", "Production"):
                    drive_ids[name] = _ensure(name, root_id)
                for name in ("Video", "Audio", "Thumbnails", "Exports"):
                    drive_ids["Production/" + name] = _ensure(name, drive_ids["Production"])
                folders_created = len([fid for fid in cache.values() if fid not in known_ids])

                for index, image in enumerate(rec.get("original_images") or [], start=1):
                    try:
                        from . import studio_media
                        path, _record = studio_media.open_path(image["media_id"])
                        if path and os.path.isfile(path):
                            _drive_upload_file(adapter, drive_ids["Source Images"], path,
                                               "%s-original-%d%s" % (sanitize_name(rec.get("title") or "product", 40),
                                                                     index, os.path.splitext(_record.get("filename") or "")[1]))
                            uploaded += 1
                    except Exception:
                        continue
                for index, image in enumerate(crafted, start=1):
                    try:
                        from . import studio_media
                        path, _record = studio_media.open_path(image["media_id"])
                        if path and os.path.isfile(path):
                            _drive_upload_file(adapter, drive_ids["Crafted Images"], path,
                                               "%s-crafted-%d%s" % (sanitize_name(rec.get("title") or "product", 40),
                                                                    index, os.path.splitext(_record.get("filename") or "")[1]))
                            uploaded += 1
                    except Exception:
                        continue
                info_path = os.path.join(paths["subfolders"]["Product Information"], "product-information.json")
                brief_path = os.path.join(paths["subfolders"]["Creative Brief"], "creative-brief.json")
                _drive_upload_file(adapter, drive_ids["Product Information"], info_path, "product-information.json")
                _drive_upload_file(adapter, drive_ids["Creative Brief"], brief_path, "creative-brief.json")
                uploaded += 2
                result["drive"].update({"uploaded": uploaded, "folders_created": folders_created,
                                        "root_folder_id": root_id})
                with _lock:
                    store = _read_store()
                    folders = store.get("folders") or {}
                    folders[rec_id] = {
                        "root_folder_id": root_id,
                        "ids": cache,
                        "synced_iso": _iso_now(),
                        "pending": [],
                    }
                    store["folders"] = folders
                    store["updated_iso"] = _iso_now()
                    _write_store(store)
            except Exception as exc:  # noqa: BLE001 — Drive must never break the recommendation
                result["drive"]["note"] = "Drive upload failed (%s); local mirror retained." % str(exc)[:200]
                result["pending_sync"] = True
                _mark_pending(rec_id)
        else:
            result["drive"]["note"] = drive_state.get("reason", "Drive unavailable.")
            result["pending_sync"] = True
            _mark_pending(rec_id)
        return result
    except Exception as exc:  # noqa: BLE001 — organization is best-effort by contract
        result["pending_sync"] = True
        result["drive"]["note"] = "Organization failed: %s" % str(exc)[:200]
        return result


def _mark_pending(rec_id):
    with _lock:
        store = _read_store()
        folders = store.get("folders") or {}
        entry = folders.get(rec_id) or {}
        entry["pending"] = True
        entry["pending_iso"] = _iso_now()
        folders[rec_id] = entry
        store["folders"] = folders
        store["updated_iso"] = _iso_now()
        _write_store(store)


def sync_pending():
    """Retry pending products when Drive becomes usable. Honest no-op when
    it is not: nothing is discarded either way."""
    state = status()
    if not state.get("available"):
        return {"synced": 0, "available": False, "reason": state.get("reason", "")}
    from . import ads_recommendations
    with _lock:
        store = _read_store()
        pending = [rec_id for rec_id, entry in (store.get("folders") or {}).items()
                   if isinstance(entry, dict) and entry.get("pending")]
    synced = 0
    for rec_id in pending[:20]:
        try:
            rec = ads_recommendations.get_recommendation(rec_id)
        except Exception:
            continue
        result = organize_product(rec)
        if result.get("drive", {}).get("uploaded"):
            synced += 1
    return {"synced": synced, "available": True}
