"""Character Library + Subject Mode — persistent creative identities.

A Character is a saved visual-identity reference (uploaded character sheet
plus optional multi-view references) with an editable profile. Ads Studio
uses characters in Character Sheet Subject Mode so images and videos keep
one consistent presenter across every generation stage.

Precedence (highest wins — resolved at craft/production time and frozen
into whatever is created):
  1. explicit per-video selection
  2. per-product override
  3. global default character
  4. no character -> Faceless mode

Changing the global default never rewrites existing records: craft and
production resolve-and-freeze, so history stays honest.

Store: ``data/studio/ads_characters.json`` — atomic 0600 writes. Reference
images live in the shared Studio media library (``data/studio/media/``);
only their ids are kept here, and the ORIGINAL uploaded sheet is preserved
untouched as its own media record.
"""

from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import threading

from . import config

DATA_DIR = os.path.join(config.DATA_DIR, "studio")
CHARACTERS_FILE = os.path.join(DATA_DIR, "ads_characters.json")

SCHEMA_VERSION = 1

SUBJECT_MODES = ("faceless", "character")

REFERENCE_VIEWS = (
    "front", "side", "back", "full_body", "face", "expression", "outfit",
    "masked", "unmasked", "sheet", "other",
)

# Editable profile fields (goal 5.4). All optional; incomplete profiles are
# valid and usable. Never inferred from images — only user-provided values.
PROFILE_FIELDS = (
    "description", "face", "body_type", "hairstyle", "hair_color", "skin",
    "mask_preference", "outfit", "accessories", "personality", "voice",
    "language", "speaking_style", "movement", "poses", "camera_preferences",
    "restrictions",
)

_lock = threading.Lock()


class CharacterError(Exception):
    def __init__(self, message, code="character_error", status=400):
        super().__init__(message)
        self.code = code
        self.status = status


def _read_store():
    try:
        with open(CHARACTERS_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) and data.get("version") == SCHEMA_VERSION else {}
    except (OSError, ValueError):
        return {}


def _write_store(data):
    data.setdefault("version", SCHEMA_VERSION)
    os.makedirs(DATA_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".ads-chars-", suffix=".json")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, CHARACTERS_FILE)
        os.chmod(CHARACTERS_FILE, 0o600)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _iso_now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _validate_media_id(media_id):
    """The reference must exist in the shared media library."""
    try:
        from . import studio_media
        _, record = studio_media.open_path(str(media_id))
        if record:
            return record
    except Exception:
        pass
    try:
        from . import studio_media
        for item in studio_media.list_items(limit=400):
            if item.get("id") == str(media_id):
                return item
    except Exception:
        pass
    raise CharacterError(
        "Reference media %s was not found in the Studio media library." % media_id,
        "media_not_found", 404,
    )


def _public(character):
    out = copy.deepcopy(character)
    for ref in out.get("references") or []:
        media_id = ref.get("media_id")
        if media_id:
            ref["url"] = "/api/studio/media/%s" % media_id
    return out


# ---------------------------------------------------------------------------
# Character CRUD
# ---------------------------------------------------------------------------
def list_characters(include_archived=False, query=None):
    with _lock:
        store = _read_store()
    characters = store.get("characters") or []
    needle = str(query or "").strip().lower()
    out = []
    for character in characters:
        if not isinstance(character, dict) or not character.get("id"):
            continue
        if not include_archived and character.get("archived"):
            continue
        if needle:
            hay = " ".join([
                character.get("name", ""), character.get("description", ""),
                " ".join(str(v) for v in (character.get("profile") or {}).values()),
            ]).lower()
            if needle not in hay:
                continue
        out.append(copy.deepcopy(character))
    out.sort(key=lambda c: (c.get("name", "").lower(), c.get("id")))
    return [_public(c) for c in out]


def get_character(character_id, include_archived=True):
    with _lock:
        store = _read_store()
    for character in store.get("characters") or []:
        if character.get("id") == str(character_id or ""):
            if character.get("archived") and not include_archived:
                break
            return _public(character)
    raise CharacterError("Unknown character: %s" % character_id, "character_not_found", 404)


def add_character(payload):
    """Create a character. ``references`` are [{media_id, view, label}] and
    are attached AFTER the record is persisted (a reference needs an existing
    character). Per-reference failures never abort the creation."""
    if not isinstance(payload, dict):
        raise CharacterError("A character payload is required.", "invalid_payload")
    name = str(payload.get("name") or "").strip()[:80]
    if not name:
        raise CharacterError("A character name is required.", "name_required")
    now = _iso_now()
    character = {
        "id": "chr_" + __import__("uuid").uuid4().hex[:16],
        "name": name,
        "profile": {k: str(payload.get(k) or (payload.get("profile") or {}).get(k) or "").strip()[:2000]
                    for k in PROFILE_FIELDS},
        "references": [],
        "default": False,
        "archived": False,
        "created_iso": now,
        "updated_iso": now,
    }
    with _lock:
        store = _read_store()
        characters = store.get("characters") or []
        if payload.get("default") and not _default_in(characters):
            character["default"] = True
            store["default_character_id"] = character["id"]
        characters.append(character)
        store["characters"] = characters
        store["version"] = SCHEMA_VERSION
        store["updated_iso"] = _iso_now()
        _write_store(store)
    references = payload.get("references")
    if isinstance(references, list):
        for ref in references[:12]:
            try:
                add_reference(character["id"], (ref or {}).get("media_id"),
                              (ref or {}).get("view") or "sheet", (ref or {}).get("label") or "")
            except CharacterError:
                continue  # a bad reference never fails the character creation
    return _public(get_character(character["id"]))


def _default_in(characters):
    return any(c.get("default") and not c.get("archived") for c in characters)


def update_character(character_id, patch):
    if not isinstance(patch, dict):
        raise CharacterError("patch must be an object", "invalid_patch")
    with _lock:
        store = _read_store()
        characters = store.get("characters") or []
        for index, character in enumerate(characters):
            if character.get("id") != str(character_id or ""):
                continue
            if character.get("archived"):
                raise CharacterError("Archived characters cannot be edited.", "character_archived", 409)
            if "name" in patch and str(patch["name"] or "").strip():
                character["name"] = str(patch["name"]).strip()[:80]
            profile = character.get("profile") or {}
            incoming = patch.get("profile") if isinstance(patch.get("profile"), dict) else patch
            for key in PROFILE_FIELDS:
                if key in incoming and incoming[key] is not None:
                    profile[key] = str(incoming[key]).strip()[:2000]
            character["profile"] = profile
            if "archived" in patch:
                character["archived"] = bool(patch["archived"])
            character["updated_iso"] = _iso_now()
            store["characters"] = characters
            store["updated_iso"] = _iso_now()
            _write_store(store)
            return _public(character)
    raise CharacterError("Unknown character: %s" % character_id, "character_not_found", 404)


def remove_character(character_id):
    """Hard delete (UI confirms first). Clears a default pointing at it."""
    with _lock:
        store = _read_store()
        characters = store.get("characters") or []
        kept = [c for c in characters if c.get("id") != str(character_id or "")]
        if len(kept) == len(characters):
            raise CharacterError("Unknown character: %s" % character_id, "character_not_found", 404)
        store["characters"] = kept
        if store.get("default_character_id") == str(character_id):
            store["default_character_id"] = ""
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return True


def archive_character(character_id, archived=True):
    return update_character(character_id, {"archived": bool(archived)})


def duplicate_character(character_id, new_name=None):
    source = get_character(character_id)
    clone = {
        "name": (new_name or "").strip() or "%s (copy)" % source["name"],
        "profile": dict(source.get("profile") or {}),
        "references": [
            {"media_id": r.get("media_id"), "view": r.get("view"), "label": r.get("label")}
            for r in source.get("references") or []
        ],
    }
    return add_character(clone)


# ---------------------------------------------------------------------------
# References (multi-view character sheets)
# ---------------------------------------------------------------------------
def add_reference(character_id, media_id, view="sheet", label=""):
    media_id = str(media_id or "").strip()
    if not media_id:
        raise CharacterError("A media id is required.", "media_required")
    record = _validate_media_id(media_id)
    view = str(view or "sheet").strip()[:40]
    if view not in REFERENCE_VIEWS:
        view = "other"
    entry = {
        "id": "crf_" + __import__("uuid").uuid4().hex[:10],
        "media_id": media_id,
        "view": view,
        "label": str(label or record.get("title") or "").strip()[:120],
        "added_iso": _iso_now(),
    }
    with _lock:
        store = _read_store()
        characters = store.get("characters") or []
        for index, character in enumerate(characters):
            if character.get("id") != str(character_id or ""):
                continue
            refs = character.get("references") or []
            if any(r.get("media_id") == media_id for r in refs):
                raise CharacterError("That image is already a reference of this character.",
                                     "reference_exists", 409)
            if len(refs) >= 12:
                raise CharacterError("A character keeps at most 12 references.", "too_many_references", 409)
            refs.append(entry)
            character["references"] = refs
            character["updated_iso"] = _iso_now()
            store["characters"] = characters
            store["updated_iso"] = _iso_now()
            _write_store(store)
            return copy.deepcopy(entry)
    raise CharacterError("Unknown character: %s" % character_id, "character_not_found", 404)


def remove_reference(character_id, reference_id):
    with _lock:
        store = _read_store()
        characters = store.get("characters") or []
        for index, character in enumerate(characters):
            if character.get("id") != str(character_id or ""):
                continue
            refs = character.get("references") or []
            kept = [r for r in refs if r.get("id") != str(reference_id or "")]
            if len(kept) == len(refs):
                raise CharacterError("Unknown reference: %s" % reference_id, "reference_not_found", 404)
            character["references"] = kept
            character["updated_iso"] = _iso_now()
            store["characters"] = characters
            store["updated_iso"] = _iso_now()
            _write_store(store)
            return True
    raise CharacterError("Unknown character: %s" % character_id, "character_not_found", 404)


# ---------------------------------------------------------------------------
# Global default + subject mode + resolution hierarchy
# ---------------------------------------------------------------------------
def set_default(character_id):
    get_character(character_id)
    with _lock:
        store = _read_store()
        characters = store.get("characters") or []
        for character in characters:
            character["default"] = character.get("id") == str(character_id)
        store["characters"] = characters
        store["default_character_id"] = str(character_id)
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return {"default_character_id": str(character_id)}


def clear_default():
    with _lock:
        store = _read_store()
        store["default_character_id"] = ""
        for character in store.get("characters") or []:
            character["default"] = False
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return {"default_character_id": ""}


def get_default():
    with _lock:
        store = _read_store()
    default_id = store.get("default_character_id")
    if default_id:
        try:
            character = get_character(default_id)
            if not character.get("archived"):
                return character
        except CharacterError:
            pass
    for character in store.get("characters") or []:
        if character.get("default") and not character.get("archived"):
            return _public(character)
    return None


def set_subject_mode(mode):
    mode = str(mode or "").strip()
    if mode not in SUBJECT_MODES:
        raise CharacterError("Subject mode must be 'faceless' or 'character'.", "invalid_subject_mode")
    with _lock:
        store = _read_store()
        store["subject_mode"] = mode
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return {"subject_mode": mode}


def get_subject_mode():
    with _lock:
        store = _read_store()
    mode = store.get("subject_mode") or "faceless"
    return mode if mode in SUBJECT_MODES else "faceless"


def resolve_character(explicit_id=None, product_override=None):
    """Apply the selection hierarchy. Returns a frozen snapshot:

    {mode, character: {...}|None, source: "video"|"product"|"default"|"none"}
    """
    for value, source in ((explicit_id, "video"), (product_override, "product")):
        if value:
            try:
                character = get_character(value)
            except CharacterError:
                continue
            if not character.get("archived"):
                return {"mode": "character", "character": character, "source": source}
    default = get_default()
    if default:
        return {"mode": "character", "character": default, "source": "default"}
    return {"mode": "faceless", "character": None, "source": "none"}


def subject_mode_compatible(style, mode):
    """True when a style record supports the subject mode."""
    modes = style.get("subject_modes") if isinstance(style, dict) else None
    if not modes:
        return True
    return mode in modes


def character_brief(resolved):
    """Compose the character-consistency block injected into creative briefs.

    Faceless -> explicit faceless presentation rules. Character -> the
    frozen profile + reference ids the generation stages must reuse.
    """
    if not resolved or resolved.get("mode") != "character" or not resolved.get("character"):
        return {
            "mode": "faceless",
            "instructions": (
                "Faceless presentation: no persistent identifiable human character. Use product-only, "
                "hands-only, POV, body-only or silhouette techniques as the style allows. Hands, clothing "
                "and other non-identifying human elements are allowed when appropriate."
            ),
            "reference_media_ids": [],
            "character_id": None,
        }
    character = resolved["character"]
    profile = character.get("profile") or {}
    facts = []
    for key, label in (("face", "Face"), ("body_type", "Body"), ("hairstyle", "Hair"),
                       ("hair_color", "Hair color"), ("skin", "Skin"), ("outfit", "Outfit"),
                       ("accessories", "Accessories"), ("mask_preference", "Mask")):
        if profile.get(key):
            facts.append("%s: %s" % (label, profile[key]))
    refs = [r.get("media_id") for r in character.get("references") or [] if r.get("media_id")]
    instructions = (
        "Character Sheet mode: the attached references define the ONE presenter. Preserve facial "
        "characteristics, hairstyle, body proportions and skin appearance across every scene. "
        "Never substitute a different person."
    )
    if profile.get("restrictions"):
        instructions += " Owner restrictions: %s" % profile["restrictions"]
    return {
        "mode": "character",
        "character_id": character["id"],
        "character_name": character["name"],
        "instructions": instructions,
        "profile_facts": facts,
        "profile": profile,
        "reference_media_ids": refs,
    }
