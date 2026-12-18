"""Google Drive affiliate-link directory — the "Affiliate Links" folder.

The owner keeps a Google Drive folder named "Affiliate Links" that holds
the affiliate links to craft: a spreadsheet or document whose rows/lines
are links, optionally prefixed with a product label. The affiliate-link
input's dropdown arrow lists exactly those links.

Folder resolution: a saved folder ref (the Drive link the owner pasted,
persisted via :func:`set_folder_ref`), then the
``ADS_DRIVE_AFFILIATE_FOLDER_ID`` env override, then a by-name search,
then the owner's known folder id. A link pasted as
``https://drive.google.com/.../folders/<id>`` is parsed to the id.

One connector: the existing Composio integration. The Composio tier's
available Drive actions and argument names vary (documented in the
integration audit), so every lookup walks a list of candidate action
slugs / argument shapes and uses the first one that answers. Nothing is
fabricated: when Drive is unreachable the API says so, and when a
previous successful read exists that snapshot is served clearly labeled
as cached (with its fetch time), never as live data.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time

from . import config

DATA_DIR = os.path.join(config.DATA_DIR, "studio")
SNAPSHOT_FILE = os.path.join(DATA_DIR, "ads_drive_links.json")

FOLDER_NAME = "Affiliate Links"
# The owner's actual folder (shared as a Drive link). Resolution order:
# saved folder ref → ADS_DRIVE_AFFILIATE_FOLDER_ID env → by-name search →
# this default, so a renamed or search-hostile folder still resolves.
DEFAULT_FOLDER_ID = "1E9dYAR3oAH6brtyHJihoRoGR9XSXG89B"
FOLDER_REF_FILE = os.path.join(DATA_DIR, "ads_drive_folder.json")
_CACHE_TTL_S = 300        # in-process cache: one Drive read per 5 minutes
CACHE_TTL_S = _CACHE_TTL_S
MAX_FILES = 20             # files read per refresh
MAX_ENTRIES = 300          # links listed per refresh
SHEET_MIME = "application/vnd.google-apps.spreadsheet"
DOC_MIME = "application/vnd.google-apps.document"
FOLDER_MIME = "application/vnd.google-apps.folder"

_URL_RE = re.compile(r"https?://[^\s<>\"'，]+", re.IGNORECASE)

_lock = threading.RLock()
_cache = {"at": 0.0, "payload": None}


class DriveLinksError(Exception):
    def __init__(self, message, code="drive_links_error", status=400):
        super().__init__(message)
        self.code = code
        self.status = status


def _iso_now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# Folder resolution (link / id / name)
# ---------------------------------------------------------------------------
_FOLDER_ID_RE = re.compile(r"/folders/([A-Za-z0-9_-]{10,})")
_BARE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,}$")


def parse_folder_ref(text):
    """Extract a folder id from a Drive link ('https://drive.google.com/…/
    folders/<id>?…') or accept a bare id. Returns '' when nothing parses."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    match = _FOLDER_ID_RE.search(raw)
    if match:
        return match.group(1)
    if _BARE_ID_RE.match(raw) and "." not in raw:
        return raw
    return ""


def _read_folder_ref():
    try:
        with open(FOLDER_REF_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return parse_folder_ref((data or {}).get("folder_ref"))
    except (OSError, ValueError):
        return ""


def set_folder_ref(text):
    """Save the owner's Drive folder link (or bare id). Returns the parsed id."""
    folder_id = parse_folder_ref(text)
    if not folder_id:
        raise DriveLinksError(
            "Paste the folder's Drive link (https://drive.google.com/…/folders/<id>) "
            "or the bare folder id.", "invalid_folder_ref")
    os.makedirs(DATA_DIR, exist_ok=True)
    import tempfile
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".ads-drive-folder-", suffix=".json")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"folder_ref": folder_id, "saved_iso": _iso_now()}, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, FOLDER_REF_FILE)
        os.chmod(FOLDER_REF_FILE, 0o600)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return folder_id


def _resolve_folder_id(adapter, tried):
    """Saved ref → env override → by-name search → the owner's default id."""
    for candidate in (_read_folder_ref(),
                      parse_folder_ref(os.environ.get("ADS_DRIVE_AFFILIATE_FOLDER_ID", ""))):
        if candidate:
            return candidate
    found = _find_folder(adapter, tried)
    if found:
        return found
    return DEFAULT_FOLDER_ID


# ---------------------------------------------------------------------------
# Snapshot (the cold fallback — clearly labeled, never presented as live)
# ---------------------------------------------------------------------------
def _read_snapshot():
    try:
        with open(SNAPSHOT_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) and isinstance(data.get("items"), list) else None
    except (OSError, ValueError):
        return None


def _write_snapshot(payload):
    os.makedirs(DATA_DIR, exist_ok=True)
    import tempfile
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".ads-drive-links-", suffix=".json")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, SNAPSHOT_FILE)
        os.chmod(SNAPSHOT_FILE, 0o600)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Tolerant Composio execution helpers
# ---------------------------------------------------------------------------
def _pick(record, *names):
    """Case-insensitive key lookup across common Composio field aliases."""
    if not isinstance(record, dict):
        return None
    lowered = {str(key).lower(): value for key, value in record.items()}
    for name in names:
        value = lowered.get(name.lower())
        if value not in (None, ""):
            return value
    return None


def _as_records(data):
    """Normalize a Composio list response into a list of dicts (or strings)."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("files", "results", "rows", "values", "items", "data"):
            nested = data.get(key)
            if isinstance(nested, list) and nested:
                return _as_records(nested) if key in ("data", "results") and nested and isinstance(nested[0], dict) and isinstance(nested[0].get("data"), (list, dict)) else nested
        single = data.get("file") or data.get("row")
        if isinstance(single, (list, dict)):
            return single if isinstance(single, list) else [single]
    return []


def _execute_first(adapter, variants, tried):
    """Try (slug, args) candidates in order; return the first non-empty data.
    Every failed attempt is recorded in ``tried`` for the honest error. A
    session-unbound connection raises through (it is not a slug mismatch —
    every slug would fail the same way and the fix is the owner's connect
    link, not another candidate)."""
    session_error = None
    for slug, args in variants:
        try:
            data = adapter.execute(slug, args)
        except Exception as exc:  # noqa: BLE001 — the next candidate may exist
            message = str(exc)
            tried.append("%s: %s" % (slug, message[:120]))
            if "No active connection" in message:
                session_error = message
                break  # every remaining slug fails identically
            continue
        if data in (None, "", [], {}):
            tried.append("%s: empty" % slug)
            continue
        return data
    if session_error:
        raise DriveLinksError(
            "Google Drive is connected but not bound to this server session (one-time step).",
            "drive_session_unbound", 409)
    return None


def _adapter():
    from .integrations import composio_adapter
    connection = composio_adapter.resolve_connection("googledrive")
    if not connection:
        raise DriveLinksError(
            "Google Drive is not connected. Connect it under Plugins → Composio, then reopen the dropdown.",
            "drive_not_connected", 409)
    return composio_adapter


def _session_connect_url():
    """When the tier's session-scoped connection is not bound to the server
    session, this is the one-click binding link (owner opens it once)."""
    try:
        from .integrations import composio_adapter
        state = composio_adapter.session_connection_state("googledrive") or {}
        if str(state.get("status") or "").lower() in ("active", "connected"):
            return ""
        return str(state.get("redirect_url") or "")
    except Exception:  # noqa: BLE001 — the link is best-effort enrichment
        return ""


# ---------------------------------------------------------------------------
# Drive lookups (folder → files → text)
# ---------------------------------------------------------------------------
def _find_folder(adapter, tried):
    name_query = "name = '%s'" % FOLDER_NAME
    folder_query = "%s and mimeType = '%s'" % (name_query, FOLDER_MIME)
    data = _execute_first(adapter, [
        # The current tier: GOOGLEDRIVE_* slugs with dedicated find params.
        ("GOOGLEDRIVE_FIND_FOLDER", {"name_exact": FOLDER_NAME, "page_size": 5}),
        ("GOOGLEDRIVE_FIND_FOLDER", {"name_contains": FOLDER_NAME, "page_size": 5}),
        # Older tiers (GOOGLE_DRIVE_* / query strings) as fallbacks.
        ("GOOGLE_DRIVE_SEARCH_FILES", {"query": folder_query, "pageSize": 5}),
        ("GOOGLE_DRIVE_SEARCH_FILES", {"query": name_query, "pageSize": 5}),
        ("GOOGLE_DRIVE_SEARCH_FILES", {"name": FOLDER_NAME, "type": "folder", "pageSize": 5}),
        ("GOOGLE_DRIVE_FIND_FOLDER", {"name": FOLDER_NAME}),
        ("GOOGLE_DRIVE_LIST_FILES", {"query": folder_query, "pageSize": 5}),
        ("GOOGLE_DRIVE_LIST_FILES", {"name": FOLDER_NAME, "pageSize": 5}),
    ], tried)
    for record in _as_records(data):
        mime = str(_pick(record, "mime_type", "mimeType", "type") or "")
        name = str(_pick(record, "name", "title", "filename") or "")
        file_id = str(_pick(record, "id", "file_id", "fileId") or "")
        if file_id and (FOLDER_MIME in mime or name.strip().lower() == FOLDER_NAME.lower()):
            return file_id
    return None


def _list_folder_files(adapter, folder_id, tried):
    folder_query = "'%s' in parents and mimeType != '%s' and trashed = false" % (folder_id, FOLDER_MIME)
    data = _execute_first(adapter, [
        # The current tier: List Folder Children (v2) keyed by folderId.
        ("GOOGLEDRIVE_LIST_CHILDREN_V2", {"folderId": folder_id, "maxResults": MAX_FILES}),
        ("GOOGLEDRIVE_LIST_CHILDREN_V2", {"folderId": folder_id, "q": folder_query, "maxResults": MAX_FILES}),
        # Older tiers (GOOGLE_DRIVE_* / query strings) as fallbacks.
        ("GOOGLE_DRIVE_LIST_FILES", {"query": folder_query, "pageSize": MAX_FILES}),
        ("GOOGLE_DRIVE_LIST_FILES", {"folder": folder_id, "pageSize": MAX_FILES}),
        ("GOOGLE_DRIVE_LIST_FILES", {"folder_id": folder_id, "pageSize": MAX_FILES}),
        ("GOOGLE_DRIVE_LIST_FILES", {"parent": folder_id, "pageSize": MAX_FILES}),
        ("GOOGLEDRIVE_FIND_FILE", {"folder_id": folder_id, "page_size": MAX_FILES}),
        ("GOOGLEDRIVE_FIND_FILE", {"parent_folder_id": folder_id, "page_size": MAX_FILES}),
        ("GOOGLE_DRIVE_SEARCH_FILES", {"query": folder_query, "pageSize": MAX_FILES}),
    ], tried)
    records = []
    for record in _as_records(data):
        if isinstance(record, dict) and _pick(record, "id", "file_id", "fileId"):
            records.append(record)
    return records[:MAX_FILES]


def _lines_from(data):
    """Flatten any Drive export/rows payload into text lines."""
    if isinstance(data, str):
        return data.splitlines()
    if isinstance(data, list):
        lines = []
        for row in data:
            if isinstance(row, dict):
                cells = [str(value) for value in row.values() if value not in (None, "")]
                lines.append(" ".join(cells))
            elif isinstance(row, (list, tuple)):
                lines.append(" ".join(str(cell) for cell in row if cell not in (None, "")))
            else:
                lines.append(str(row))
        return lines
    if isinstance(data, dict):
        for key in ("content", "text", "csv", "value", "body", "data", "rows", "values"):
            if key in data:
                nested = _lines_from(data[key])
                if nested:
                    return nested
    return []


def _file_lines(adapter, record, tried):
    file_id = str(_pick(record, "id", "file_id", "fileId") or "")
    if not file_id:
        return []
    mime = str(_pick(record, "mime_type", "mimeType") or "")
    variants = []
    if mime in (SHEET_MIME, DOC_MIME) or mime.startswith("application/vnd.google-apps"):
        export_mime = "text/csv" if mime == SHEET_MIME else "text/plain"
        variants.extend([
            ("GOOGLEDRIVE_EXPORT_GOOGLE_WORKSPACE_FILE", {"fileId": file_id, "mimeType": export_mime}),
            ("GOOGLEDRIVE_EXPORT_GOOGLE_WORKSPACE_FILE", {"file_id": file_id, "mime_type": export_mime}),
            ("GOOGLEDRIVE_PARSE_FILE", {"fileId": file_id, "mimeType": export_mime}),
            ("GOOGLEDRIVE_PARSE_FILE", {"file_id": file_id, "mime_type": export_mime}),
            ("GOOGLE_DRIVE_EXPORT_FILE", {"file_id": file_id, "mime_type": export_mime}),
            ("GOOGLE_DRIVE_EXPORT_FILE", {"fileId": file_id, "mimeType": export_mime}),
            ("GOOGLE_DRIVE_EXPORT_FILE", {"file": file_id, "mime_type": export_mime}),
        ])
    if mime == SHEET_MIME:
        variants.extend([
            ("GOOGLEDRIVE_GET_SPREADSHEET_VALUES", {"spreadsheet_id": file_id, "range": "A1:Z500"}),
            ("GOOGLEDRIVE_READ_SPREADSHEET_VALUES", {"spreadsheet_id": file_id, "range": "A1:Z500"}),
            ("GOOGLE_SHEETS_GET_ALL_ROWS", {"spreadsheet_id": file_id}),
            ("GOOGLE_SHEETS_GET_ALL_ROWS", {"spreadsheetId": file_id}),
            ("GOOGLE_SHEETS_GET_ALL_ROWS", {"file_id": file_id}),
        ])
    variants.extend([
        ("GOOGLEDRIVE_DOWNLOAD_FILE", {"fileId": file_id}),
        ("GOOGLEDRIVE_DOWNLOAD_FILE", {"file_id": file_id}),
        ("GOOGLEDRIVE_PARSE_FILE", {"fileId": file_id}),
        ("GOOGLEDRIVE_DOWNLOAD_FILE2", {"fileId": file_id}),
        ("GOOGLE_DRIVE_EXPORT_FILE", {"file_id": file_id, "mime_type": "text/plain"}),
        ("GOOGLE_DRIVE_DOWNLOAD_FILE", {"file_id": file_id}),
        ("GOOGLE_DRIVE_DOWNLOAD_FILE", {"fileId": file_id}),
        ("GOOGLE_DRIVE_GET_FILE", {"file_id": file_id}),
    ])
    data = _execute_first(adapter, variants, tried)
    return _lines_from(data)


# ---------------------------------------------------------------------------
# Link parsing (spreadsheet/doc text → entries)
# ---------------------------------------------------------------------------
def detect_platform(url):
    lowered = str(url or "").lower()
    if "shopee" in lowered:
        return "shopee"
    if "lazada" in lowered:
        return "lazada"
    if "tiktok" in lowered:
        return "tiktok"
    return "web"


def parse_entries(lines, source_name):
    """Extract {label, url, platform} entries. The label is the row text
    around the URL (e.g. a product-name column) or the file name."""
    entries = []
    seen = set()
    source = str(source_name or "Affiliate Links").strip() or "Affiliate Links"
    for raw in lines or []:
        for match in _URL_RE.finditer(str(raw or "")):
            url = match.group(0).rstrip(").,;]")
            key = url.lower()
            if key in seen:
                continue
            seen.add(key)
            label = re.sub(r"https?://\S+", " ", str(raw))
            label = re.sub(r"[\s|,;\t]+", " ", label).strip(" -–—|:;,*·")
            entries.append({
                "label": (label or source)[:120],
                "url": url,
                "platform": detect_platform(url),
                "source_file": source,
            })
            if len(entries) >= MAX_ENTRIES:
                return entries
    return entries


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def list_links(force=False):
    """List the affiliate links in the Drive folder. Never fabricates:
    on failure it returns an honest error and, when one exists, the last
    successful snapshot labeled ``cached: true``."""
    with _lock:
        if not force and _cache["payload"] and (time.time() - _cache["at"]) < CACHE_TTL_S:
            payload = dict(_cache["payload"])
            payload["cached"] = False  # in-process cache is fresh enough to be "live"
            return payload
    tried = []
    try:
        adapter = _adapter()
        folder_id = _resolve_folder_id(adapter, tried)
        if not folder_id:
            raise DriveLinksError(
                'Could not resolve the "%s" Drive folder (searched via: %s).' % (FOLDER_NAME, "; ".join(tried[-3:]) or "no action"),
                "folder_not_found", 404)
        items = []
        files = _list_folder_files(adapter, folder_id, tried)
        for record in files:
            name = str(_pick(record, "name", "title", "filename") or "Untitled")
            lines = _file_lines(adapter, record, tried)
            items.extend(parse_entries(lines, name))
            if len(items) >= MAX_ENTRIES:
                items = items[:MAX_ENTRIES]
                break
        reason = ""
        if not items:
            reason = ("The folder is reachable but contains no links yet — add rows/lines with links to it."
                      if files else
                      "The folder resolved, but no files could be listed from it (%s)."
                      % ("; ".join(tried[-2:]) or "no listing action available"))
        payload = {
            "available": True,
            "folder": FOLDER_NAME,
            "items": items,
            "files": len(files),
            "fetched_iso": _iso_now(),
            "cached": False,
            "reason": reason,
        }
        with _lock:
            _cache["at"] = time.time()
            _cache["payload"] = dict(payload)
            _write_snapshot(payload)
        return payload
    except DriveLinksError as exc:
        connect_url = _session_connect_url() if exc.code == "drive_session_unbound" else ""
        return _fallback(str(exc), exc.code, connect_url=connect_url)
    except Exception as exc:  # noqa: BLE001 — the dropdown must always answer
        message = str(exc)
        if "No active connection" in message or "session" in message.lower():
            return _fallback("Google Drive is connected but not bound to this server session "
                             "(one-time step).", "drive_session_unbound",
                             connect_url=_session_connect_url())
        return _fallback("Drive read failed: %s" % message[:300], "drive_error")


def _fallback(reason, code, connect_url=""):
    snapshot = _read_snapshot()
    if snapshot and snapshot.get("items"):
        payload = {
            "available": True,
            "folder": snapshot.get("folder") or FOLDER_NAME,
            "items": snapshot.get("items") or [],
            "files": snapshot.get("files", 0),
            "fetched_iso": snapshot.get("fetched_iso"),
            "cached": True,
            "reason": "%s Showing the last successful snapshot instead." % reason,
            "error_code": code,
        }
        if connect_url:
            payload["connect_url"] = connect_url
        return payload
    payload = {"available": False, "folder": FOLDER_NAME, "items": [], "files": 0,
               "fetched_iso": None, "cached": False, "reason": reason, "error_code": code}
    if connect_url:
        payload["connect_url"] = connect_url
    return payload
