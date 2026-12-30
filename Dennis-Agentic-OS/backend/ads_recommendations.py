"""Recommendations — the inspectable creative packages between product
intelligence and manual video production.

A Recommendation is created ONLY by the craft pipeline (backend.ads_products)
and is the single handoff into GENESIS. Production NEVER starts implicitly:
``start_production`` builds the complete GENESIS intake payload, but the
project is created only when the caller (API/UI, after the owner's explicit
production review + confirmation) invokes it.

Integrity rules (goal Phase 10):
* A recommendation freezes the exact Ads Style id + version, Subject Mode,
  character snapshot, and both original + crafted image references at craft
  time. Later style edits bump the style version — old recommendations keep
  their frozen snapshot and only move when the owner explicitly updates them.
* Regenerating crafted images never touches original images.
* Production jobs accumulate under ``production_jobs`` with their GENESIS
  project id; the recommendation survives production intact.
* An optional ``reference_selection`` ties the recommendation to one Format
  Library reference video. Its reverse-engineered recipe (Vault skill) is
  folded into the production payload; when a character or the reference
  cannot be used, production falls back to Faceless with the format's
  original seeded prompt and an explicit note on the render.
* ``creative_mode`` is the exclusive source of truth for how the video is
  generated: "format" mirrors a reference video's motion (reverse-
  engineered recipe) with the new character/outfit; "style" lets the video
  AI generate freely from the Ads Style skill prompt presets. The two are
  mutually exclusive — switching modes clears the other selection and
  production folds in exactly one of the two.
"""

from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import threading
import time
import uuid

from . import config

DATA_DIR = os.path.join(config.DATA_DIR, "studio")
RECOMMENDATIONS_FILE = os.path.join(DATA_DIR, "ads_recommendations.json")

SCHEMA_VERSION = 1
MAX_RECOMMENDATIONS = 300

# Default Ads video duration. Every Ads recommendation owns its duration in
# whole seconds (mirroring the per-topic duration on YouTube topics): new
# recommendations start at the global Ads Duration (default 10s), the owner
# can change it per card, and the global switch synchronizes active cards.
DEFAULT_DURATION_SECONDS = 10
MIN_DURATION_SECONDS = 5
MAX_DURATION_SECONDS = 120
DURATION_PRESETS_SECONDS = (5, 10, 15, 20, 30, 45, 60)

_lock = threading.RLock()


class RecommendationError(Exception):
    def __init__(self, message, code="recommendation_error", status=400):
        super().__init__(message)
        self.code = code
        self.status = status


def _read_store():
    try:
        with open(RECOMMENDATIONS_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) and data.get("version") == SCHEMA_VERSION else {}
    except (OSError, ValueError):
        return {}


def _write_store(data):
    data.setdefault("version", SCHEMA_VERSION)
    os.makedirs(DATA_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".ads-recs-", suffix=".json")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, RECOMMENDATIONS_FILE)
        os.chmod(RECOMMENDATIONS_FILE, 0o600)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _iso_now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _public(rec):
    out = dict(rec)
    for image in (out.get("original_images") or []) + (out.get("crafted_images") or []):
        if image.get("media_id"):
            image["url"] = "/api/studio/media/%s" % image["media_id"]
    return out


def _get_locked(store, rec_id):
    for rec in store.get("recommendations") or []:
        if rec.get("id") == str(rec_id or ""):
            return rec
    return None


# ---------------------------------------------------------------------------
# Creation (called by the craft pipeline only)
# ---------------------------------------------------------------------------
def create_from_product(record, context):
    """Build the Recommendation from a finished craft run.

    ``context``: {style, analysis, subject_mode, character, character_block}.
    """
    product = record.get("product") or {}
    analysis = context.get("analysis") or {}
    inferred = analysis.get("inferred") or {}
    verified = analysis.get("verified") or {}
    style_snapshot = context.get("style") or {}
    character = context.get("character")
    character_block = context.get("character_block") or {}
    subject_mode = context.get("subject_mode") or "faceless"

    crafted = [dict(image) for image in record.get("crafted_images") or []
               if image.get("status") == "complete" and image.get("media_id")]
    preferred = crafted[0]["media_id"] if crafted else None
    # Duration: the global Ads Duration captured by the craft pipeline
    # (default 10s). Stored structured so the owner can change it per card
    # and production can split it across scenes.
    duration_seconds = clean_duration_seconds(context.get("duration_seconds"))

    price = verified.get("price") or {}
    brief = {
        "angle": (analysis.get("angles") or ["Honest hands-on demo."])[0],
        "angles_all": analysis.get("angles") or [],
        "concept": inferred.get("what_it_is", ""),
        "target_audience": inferred.get("audience", ""),
        "hook": style_snapshot.get("hook") or "",
        "story_structure": (record.get("style") or {}).get("story_structure") or "",
        "cta": style_snapshot.get("cta") or "",
        "format_id": style_snapshot.get("format_id", ""),
        "duration_hint": "%ss" % duration_seconds,
        "aspect_ratio": style_snapshot.get("aspect_ratio") or "9:16",
        "platforms": style_snapshot.get("platforms") or ["tiktok", "reels", "shorts"],
        "audio_direction": style_snapshot.get("audio_direction") or "",
        "image_instructions": style_snapshot.get("image_instructions") or "",
        "video_instructions": style_snapshot.get("video_instructions") or "",
    }
    now = _iso_now()
    rec = {
        "id": "rec_" + uuid.uuid4().hex[:16],
        "product_id": record["id"],
        "status": "ready",
        # "link" = owner paste; "autonomous" = the COSMOS discovery loop
        # (category search → craft → SEO title). The UI tags it on the card.
        "origin": "autonomous" if record.get("origin") == "autonomous" else "link",
        "title": verified.get("title") or product.get("title") or "Product recommendation",
        "product": {
            "title": verified.get("title"),
            "description": verified.get("description"),
            "category": inferred.get("category"),
            "price": price or None,
            "rating": verified.get("rating"),
            "sold_count": verified.get("sold_count"),
            "seller": verified.get("seller"),
            "variations": verified.get("variations") or [],
            "commission": verified.get("commission"),
            "availability": verified.get("availability"),
            "platform": record.get("platform"),
            "affiliate_url": record.get("raw_url"),
            "canonical_url": record.get("canonical_url"),
            "resolved_via": verified.get("resolved_via"),
            "data_gaps": analysis.get("data_gaps") or [],
        },
        "analysis": {
            "verified": verified,
            "inferred": inferred,
            "angles": analysis.get("angles") or [],
        },
        "style": {
            "style_id": style_snapshot.get("style_id"),
            "style_name": style_snapshot.get("style_name"),
            "style_version": style_snapshot.get("style_version", 1),
            "reason": style_snapshot.get("reason", ""),
            "alternates": style_snapshot.get("alternates") or [],
            "selected_by": style_snapshot.get("selected_by", "ai"),
            "frozen_iso": now,
        },
        "subject_mode": subject_mode,
        "creative_mode": "style",
        "duration_seconds": duration_seconds,
        "character": {
            "character_id": (character or {}).get("id"),
            "character_name": (character or {}).get("name"),
            "source": character_block.get("source") if isinstance(character_block, dict) else None,
            "reference_media_ids": character_block.get("reference_media_ids") or []
            if isinstance(character_block, dict) else [],
            "instructions": character_block.get("instructions") if isinstance(character_block, dict) else "",
            "frozen_iso": now,
        } if subject_mode == "character" else None,
        "creative_brief": brief,
        "brief_overrides": {},
        "original_images": [dict(image) for image in record.get("images") or []],
        "crafted_images": crafted,
        "preferred_image_id": preferred,
        "production_jobs": [],
        "archived": False,
        "created_at": time.time(),
        "created_iso": now,
        "updated_iso": now,
    }
    with _lock:
        store = _read_store()
        recs = store.get("recommendations") or []
        recs.insert(0, rec)
        # Cap: archive-oldest-first pruning of non-archived oldest records.
        if len(recs) > MAX_RECOMMENDATIONS:
            store["recommendations"] = recs[:MAX_RECOMMENDATIONS]
        else:
            store["recommendations"] = recs
        store["updated_iso"] = now
        _write_store(store)
    return _public(rec)


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------
def list_recommendations(include_archived=False, query=None):
    with _lock:
        store = _read_store()
    needle = str(query or "").strip().lower()
    out = []
    for rec in store.get("recommendations") or []:
        if not include_archived and rec.get("archived"):
            continue
        if needle:
            hay = " ".join([
                rec.get("title", ""), (rec.get("product") or {}).get("seller") or "",
                (rec.get("style") or {}).get("style_name") or "",
                (rec.get("product") or {}).get("category") or "",
            ]).lower()
            if needle not in hay:
                continue
        out.append(_public(rec))
    return out


def get_recommendation(rec_id):
    with _lock:
        store = _read_store()
    rec = _get_locked(store, rec_id)
    if not rec:
        raise RecommendationError("Unknown recommendation: %s" % rec_id, "recommendation_not_found", 404)
    return _public(rec)


def _update(rec_id, mutator, skip_archived=True):
    with _lock:
        store = _read_store()
        rec = _get_locked(store, rec_id)
        if not rec:
            raise RecommendationError("Unknown recommendation: %s" % rec_id, "recommendation_not_found", 404)
        if skip_archived and rec.get("archived") and mutator.__name__ != "_archive":
            raise RecommendationError("This recommendation is archived.", "recommendation_archived", 409)
        mutator(rec)
        rec["updated_iso"] = _iso_now()
        store["updated_iso"] = _iso_now()
        _write_store(store)
        return _public(rec)


# ---------------------------------------------------------------------------
# Owner actions
# ---------------------------------------------------------------------------
def edit_brief(rec_id, patch):
    """Edit the creative brief (angle, hook, concept, cta, duration...)."""
    if not isinstance(patch, dict) or not patch:
        raise RecommendationError("A brief patch is required.", "invalid_patch")
    allowed = ("angle", "concept", "target_audience", "hook", "story_structure", "cta",
               "duration_hint", "aspect_ratio", "audio_direction",
               "image_instructions", "video_instructions")
    platforms = patch.get("platforms")

    def _mutate(rec):
        overrides = rec.setdefault("brief_overrides", {})
        for key in allowed:
            if key in patch and patch[key] is not None:
                value = str(patch[key]).strip()[:4000]
                if value:
                    rec["creative_brief"][key] = value
                    overrides[key] = value
        if isinstance(platforms, list) and platforms:
            rec["creative_brief"]["platforms"] = [str(p)[:40] for p in platforms[:8]]
            overrides["platforms"] = rec["creative_brief"]["platforms"]
        rec["style"]["edited_iso"] = _iso_now()
    return _update(rec_id, _mutate)


def set_seo_suggestion(rec_id, seo):
    """Store the SEO intelligence suggestion (title + source) on the record.
    Suggestion only — the owner applies it explicitly via set_title."""
    if not isinstance(seo, dict) or not seo.get("suggested_title"):
        raise RecommendationError("An SEO suggestion with a title is required.", "invalid_seo")
    payload = {
        "suggested_title": str(seo["suggested_title"])[:140],
        "source": str(seo.get("source") or "fallback")[:20],
        "model": str(seo.get("model") or "")[:120],
        "note": str(seo.get("note") or "")[:300],
        "generated_iso": seo.get("generated_iso") or _iso_now(),
    }

    def _mutate(rec):
        rec["seo"] = payload
    return _update(rec_id, _mutate)


def set_title(rec_id, title):
    """Apply a new title (the SEO intelligence flow's Apply, or a manual
    edit). The previous title stays in history via title_history."""
    from . import ads_seo
    clean = ads_seo.clean_title_input(title)

    def _mutate(rec):
        if rec.get("title") and rec["title"] != clean:
            history = rec.setdefault("title_history", [])
            history.append({"title": rec["title"], "changed_iso": _iso_now()})
            rec["title_history"] = history[-10:]
        rec["title"] = clean
        rec["title_edited_iso"] = _iso_now()
    return _update(rec_id, _mutate)


def clean_duration_seconds(value, default=DEFAULT_DURATION_SECONDS):
    """Clamp a duration to the supported whole-second window (5–120s)."""
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        return int(default)
    return max(MIN_DURATION_SECONDS, min(MAX_DURATION_SECONDS, seconds))


def _recommendation_duration_seconds(rec):
    """Effective production duration for one recommendation: the structured
    ``duration_seconds`` field first; legacy records fall back to the first
    number in the brief's ``duration_hint`` ("12-25s" → 12); then the
    default 10s."""
    try:
        value = int(rec.get("duration_seconds"))
        if value > 0:
            return max(MIN_DURATION_SECONDS, min(MAX_DURATION_SECONDS, value))
    except (TypeError, ValueError):
        pass
    hint = str((rec.get("creative_brief") or {}).get("duration_hint") or "")
    match = re.search(r"(\d+)", hint)
    if match:
        return max(MIN_DURATION_SECONDS, min(MAX_DURATION_SECONDS, int(match.group(1))))
    return DEFAULT_DURATION_SECONDS


def set_duration(rec_id, seconds):
    """Owner picks the duration for one recommendation (whole seconds).

    The structured ``duration_seconds`` field is the source of truth; the
    brief's ``duration_hint`` text is kept in sync so every existing display
    and the GENESIS review context keep working.
    """
    try:
        value = int(seconds)
    except (TypeError, ValueError):
        raise RecommendationError("Duration must be a whole number of seconds.", "invalid_duration")
    if not MIN_DURATION_SECONDS <= value <= MAX_DURATION_SECONDS:
        raise RecommendationError(
            "Duration must be between %d and %d seconds."
            % (MIN_DURATION_SECONDS, MAX_DURATION_SECONDS),
            "invalid_duration")

    def _mutate(rec):
        rec["duration_seconds"] = value
        brief = rec.setdefault("creative_brief", {})
        brief["duration_hint"] = "%ss" % value
        overrides = rec.setdefault("brief_overrides", {})
        overrides["duration_hint"] = brief["duration_hint"]
        rec["duration_edited_iso"] = _iso_now()
    return _update(rec_id, _mutate)


def sync_creative(style_id=None, duration_seconds=None):
    """Global Ads creative switch → every active recommendation follows.

    * Style reaches style-mode recommendations only: format-mode ones are
      motion-controlled by their reference recipe, so restyling them would
      silently discard the owner's reference selection.
    * Duration reaches every non-archived recommendation.
    Each update is independent best-effort; unknown/archived records are
    skipped. Returns the updated ids for honest reporting.
    """
    synced = {"style_ids": [], "duration_ids": []}
    if style_id:
        with _lock:
            store = _read_store()
            targets = [rec["id"] for rec in store.get("recommendations") or []
                       if not rec.get("archived") and (rec.get("creative_mode") or "style") == "style"]
        for target in targets:
            try:
                change_style(target, style_id)
                synced["style_ids"].append(target)
            except RecommendationError:
                continue  # one stale record never blocks the sync
    if duration_seconds is not None:
        seconds = clean_duration_seconds(duration_seconds)
        # One batched store pass — a global switch must not rewrite the file
        # once per recommendation.
        with _lock:
            store = _read_store()
            changed = False
            for rec in store.get("recommendations") or []:
                if rec.get("archived"):
                    continue
                rec["duration_seconds"] = seconds
                brief = rec.setdefault("creative_brief", {})
                brief["duration_hint"] = "%ss" % seconds
                overrides = rec.setdefault("brief_overrides", {})
                overrides["duration_hint"] = brief["duration_hint"]
                rec["duration_edited_iso"] = _iso_now()
                rec["updated_iso"] = _iso_now()
                changed = True
                synced["duration_ids"].append(rec["id"])
            if changed:
                store["updated_iso"] = _iso_now()
                _write_store(store)
    return synced


def change_style(rec_id, style_id):
    """Owner-selected style change: freezes a NEW style snapshot (explicit
    update — existing frozen snapshots are never silently rewritten).
    Accepts a normal style id or a ``format:<format_id>`` reference."""
    from . import ads_styles
    style = ads_styles.resolve_style_or_format(style_id)

    def _mutate(rec):
        rec["style"] = {
            "style_id": style["id"],
            "style_name": style["name"],
            "style_version": style.get("version", 1),
            "reason": "Owner-selected style change.",
            "alternates": [],
            "selected_by": "owner",
            "frozen_iso": _iso_now(),
        }
        # Changing the style IS the Style decision — the modes are exclusive,
        # so the recommendation moves to Style mode and drops the reference.
        rec["creative_mode"] = "style"
        rec["reference_selection"] = None
        brief = rec["creative_brief"]
        brief["image_instructions"] = style.get("image_instructions") or brief.get("image_instructions", "")
        brief["video_instructions"] = style.get("video_instructions") or brief.get("video_instructions", "")
        brief["hook"] = style.get("hook") or brief.get("hook", "")
        brief["story_structure"] = style.get("story_structure") or brief.get("story_structure", "")
        brief["cta"] = style.get("cta") or brief.get("cta", "")
        if not rec.get("duration_seconds"):
            # An owner-set duration survives style changes (the same rule as
            # YouTube topics); only legacy records inherit the style's hint.
            brief["duration_hint"] = style.get("duration_hint") or brief.get("duration_hint", "")
        brief["aspect_ratio"] = style.get("aspect_ratio") or brief.get("aspect_ratio", "")
        brief["audio_direction"] = style.get("audio_direction") or brief.get("audio_direction", "")
        if style.get("platforms"):
            brief["platforms"] = list(style["platforms"])
    return _update(rec_id, _mutate)


def set_creative_mode(rec_id, mode):
    """Toggle how this video is generated — the two modes are exclusive:

    * "format": motion control — production mirrors a reference video's
      captured structure (reverse-engineered Vault recipe) with the new
      character and outfit. The style stays as imagery context only.
    * "style": prompt presets — the video AI generates freely from the
      frozen Ads Style skill preset. Any stored reference selection is
      cleared so exactly one source of truth remains.
    """
    if mode not in ("format", "style"):
        raise RecommendationError("Creative mode must be 'format' or 'style'.", "invalid_creative_mode")

    def _mutate(rec):
        rec["creative_mode"] = mode
        if mode == "style" and rec.get("reference_selection"):
            rec["reference_selection"] = None
        rec["updated_iso"] = _iso_now()
    return _update(rec_id, _mutate)


def change_subject_mode(rec_id, mode, character_id=None):
    """Change Subject Mode (and optionally the character) on a live
    recommendation. Character mode without any resolvable character is
    rejected instead of silently falling back."""
    from . import ads_characters
    if mode not in ads_characters.SUBJECT_MODES:
        raise RecommendationError("Subject mode must be 'faceless' or 'character'.", "invalid_subject_mode")

    def _mutate(rec):
        if mode == "character":
            resolved = ads_characters.resolve_character(
                explicit_id=character_id,
                product_override=(rec.get("character") or {}).get("character_id"),
            )
            if resolved["mode"] != "character":
                raise RecommendationError(
                    "Character mode needs a character. Save one in the Character Library first.",
                    "character_required", 400)
            block = ads_characters.character_brief(resolved)
            rec["subject_mode"] = "character"
            rec["character"] = {
                "character_id": resolved["character"]["id"],
                "character_name": resolved["character"]["name"],
                "source": resolved["source"],
                "reference_media_ids": block.get("reference_media_ids") or [],
                "instructions": block.get("instructions", ""),
                "frozen_iso": _iso_now(),
            }
        else:
            rec["subject_mode"] = "faceless"
            rec["character"] = None
    return _update(rec_id, _mutate)


def select_preferred_image(rec_id, media_id):
    def _mutate(rec):
        ids = [img.get("media_id") for img in rec.get("crafted_images") or []]
        if media_id not in ids:
            raise RecommendationError("That image is not one of this recommendation's crafted images.",
                                      "image_not_found", 404)
        rec["preferred_image_id"] = media_id
    return _update(rec_id, _mutate)


def regenerate_images(rec_id, variation_hints=None):
    """Re-run image crafting from the SAME original references. Originals
    are never touched; new variations are appended with fresh metadata."""
    from . import ads_characters, ads_products, ads_styles
    rec = get_recommendation(rec_id)
    style = ads_styles.get_style(rec["style"]["style_id"])
    references = ["/api/studio/media/%s" % img["media_id"]
                  for img in rec.get("original_images") or [] if img.get("media_id")]
    if not references:
        raise RecommendationError(
            "No original product images left to craft from. Re-craft the product.",
            "no_references", 409)
    resolved = ads_characters.resolve_character(
        explicit_id=(rec.get("character") or {}).get("character_id"))
    character_block = ads_characters.character_brief(resolved) if resolved["mode"] == "character" else {}
    analysis = rec.get("analysis") or {}
    fake_record = {
        "id": rec["product_id"],
        "product": rec.get("product") or {},
        "manual_data": None,
        "images": rec.get("original_images") or [],
    }
    new_images = []
    hints = variation_hints if isinstance(variation_hints, list) and variation_hints else [1, 2]
    for variation in hints[:2]:
        prompt = ads_products._compose_image_prompt(fake_record, analysis, style, variation,
                                                    character_block if character_block.get("mode") == "character" else None)
        try:
            result, warning = ads_products._run_image_job(prompt, references,
                                                          rec["creative_brief"].get("aspect_ratio"), "auto")
        except Exception as exc:  # noqa: BLE001
            new_images.append({"status": "failed", "variation": variation,
                               "error": str(exc)[:300], "created_iso": _iso_now()})
            continue
        outputs = result.get("outputs") or []
        complete = bool(outputs) and not result.get("error")
        entry = {
            "status": "complete" if complete else "failed",
            "variation": variation, "prompt": prompt,
            "engine": result.get("engine"),
            "references": list(references),
            "reference_conditioned": bool(references) and not warning, "warning": warning,
            "created_iso": _iso_now(), "media_id": outputs[0].get("media_id") if outputs else None,
            "regenerated": True,
        }
        if not complete:
            entry["error"] = result.get("error") or "Generation failed."
        new_images.append(entry)

    def _mutate(store_rec):
        produced = [img for img in new_images if img.get("status") == "complete"]
        store_rec["crafted_images"] = [img for img in store_rec.get("crafted_images") or []
                                       if img.get("status") == "complete"] + new_images
        if produced and not store_rec.get("preferred_image_id"):
            store_rec["preferred_image_id"] = produced[0].get("media_id")
    return _update(rec_id, _mutate)


def attach_crafted_images(rec_id, crafted):
    """Attach successfully AI-crafted images to an existing Recommendation
    (post-publish enhancement — the originals were already enough)."""
    good = [dict(image) for image in crafted or []
            if image.get("status") == "complete" and image.get("media_id")]
    if not good:
        raise RecommendationError("No completed crafted images to attach.", "no_crafted_images", 400)

    def _mutate(rec):
        existing = {img.get("media_id") for img in rec.get("crafted_images") or []}
        added = [img for img in good if img["media_id"] not in existing]
        rec["crafted_images"] = [img for img in rec.get("crafted_images") or []
                                 if img.get("status") == "complete"] + added
        if not rec.get("preferred_image_id"):
            rec["preferred_image_id"] = added[0]["media_id"]
        rec["enhanced_iso"] = _iso_now()
    return _update(rec_id, _mutate)


def duplicate(rec_id):
    source = get_recommendation(rec_id)
    clone = copy.deepcopy(source)
    clone["id"] = "rec_" + uuid.uuid4().hex[:16]
    clone["title"] = "%s (copy)" % source["title"]
    clone["created_iso"] = _iso_now()
    clone["updated_iso"] = _iso_now()
    clone["production_jobs"] = []
    clone["archived"] = False
    with _lock:
        store = _read_store()
        recs = store.get("recommendations") or []
        recs.insert(0, clone)
        store["recommendations"] = recs
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return _public(clone)


def archive(rec_id, archived=True):
    def _mutate(rec):
        rec["archived"] = bool(archived)
    return _update(rec_id, _mutate, skip_archived=False)


def remove(rec_id):
    with _lock:
        store = _read_store()
        rec = _get_locked(store, rec_id)
        if not rec:
            raise RecommendationError("Unknown recommendation: %s" % rec_id, "recommendation_not_found", 404)
        store["recommendations"] = [r for r in store["recommendations"] if r.get("id") != rec["id"]]
        store["updated_iso"] = _iso_now()
        _write_store(store)
    # The product stays in the pipeline — but it must stay VISIBLE and
    # re-craftable: reset it to pending and clear the dangling pointer so the
    # owner sees its card again (with a Craft button) instead of hitting a
    # "duplicate skipped" dead end when re-pasting the same link.
    product_id = rec.get("product_id")
    if product_id:
        try:
            from . import ads_products
            ads_products.reset_to_pending(product_id)
        except Exception:
            pass  # a missing product store must never block the deletion
    return True


# ---------------------------------------------------------------------------
# Format Library reference videos (reverse-engineering memory)
# ---------------------------------------------------------------------------
def set_reference(rec_id, payload):
    """Attach one Format Library reference video to a recommendation.

    The raw selection is stored; the effective subject mode + fallback notes
    are recomputed at production time (the reference may still be preparing,
    the character may change). Immediate feedback mirrors the production-time
    computation so the UI can show what will happen.
    """
    from . import ads_references
    from . import video_formats
    payload = payload if isinstance(payload, dict) else {}
    reference_id = str(payload.get("reference_id") or "").strip()
    if not reference_id:
        raise RecommendationError("A reference video is required.", "reference_required", 400)
    ref = ads_references.get_reference(reference_id)  # 404 when unknown
    rec = get_recommendation(rec_id)
    fmt = video_formats.get_format(ref.get("format_id") or "") or {}
    modes = fmt.get("subject_modes") or ["faceless"]
    rec_mode = rec.get("subject_mode") or "faceless"
    effective_mode = rec_mode
    notes = []
    if rec_mode == "character":
        if "character" not in modes:
            effective_mode = "faceless"
            notes.append("Format '%s' does not support Character mode — fell back to "
                         "Faceless with the format's original seeded prompt." % (fmt.get("name") or fmt.get("id")))
        elif not (rec.get("character") or {}).get("reference_media_ids"):
            effective_mode = "faceless"
            notes.append("No character sheet available for this recommendation — fell back "
                         "to Faceless with the format's original seeded prompt.")
    if ref.get("status") != "ready":
        notes.append("Reference video is %s — production will use the format's original "
                     "seeded prompt." % (ref.get("status") or "unknown"))
    selection = {
        "reference_id": ref.get("id"),
        "format_id": ref.get("format_id"),
        "reference_name": ref.get("name"),
        "reference_status": ref.get("status"),
        "selected_iso": _iso_now(),
        "effective_subject_mode": effective_mode,
        "fallback_notes": notes,
    }

    def _mutate(record):
        record["reference_selection"] = selection
        # Selecting a reference video IS the Format decision — the modes are
        # exclusive, so the recommendation moves to Format mode.
        record["creative_mode"] = "format"
        # DURATION SYNC: the Ads duration follows what the reference covers
        # (the captured motion span when available, else the clip target) so
        # the configured duration and the mirrored structure always agree.
        coverage = int(round(_reference_coverage_seconds(ref)))
        record["duration_seconds"] = coverage
        brief = record.setdefault("creative_brief", {})
        brief["duration_hint"] = "%ds" % coverage
        record.setdefault("brief_overrides", {})["duration_hint"] = brief["duration_hint"]
        record["duration_edited_iso"] = _iso_now()
        record["updated_iso"] = _iso_now()
    updated = _update(rec_id, _mutate)
    return {"reference_selection": updated.get("reference_selection"),
            "duration_seconds": updated.get("duration_seconds")}


def _reference_context(rec):
    """Resolve the selected reference into production context.

    Returns ``(direction_addition, review_reference)``. Applies the fallback
    contract: character/reference limitations degrade to Faceless with the
    format's original seeded prompt, with an explicit note.
    """
    from . import ads_references
    from . import video_formats
    selection = rec.get("reference_selection") or {}
    reference_id = selection.get("reference_id")
    if not reference_id:
        return "", None
    fmt = video_formats.get_format(selection.get("format_id") or "") or {}
    try:
        ref = ads_references.get_reference(reference_id)
    except Exception:
        ref = None
    notes = list(selection.get("fallback_notes") or [])
    rec_mode = rec.get("subject_mode") or "faceless"
    effective_mode = rec_mode
    if rec_mode == "character":
        if "character" not in (fmt.get("subject_modes") or ["faceless"]):
            effective_mode = "faceless"
            notes.append("Format '%s' does not support Character mode — fell back to "
                         "Faceless with the format's original seeded prompt."
                         % (fmt.get("name") or fmt.get("id")))
        elif not (rec.get("character") or {}).get("reference_media_ids"):
            effective_mode = "faceless"
            notes.append("No character sheet available for this recommendation — fell back "
                         "to Faceless with the format's original seeded prompt.")
    review = {
        "reference_id": reference_id,
        "format_id": selection.get("format_id"),
        "reference_name": (ref or {}).get("name") or selection.get("reference_name"),
        "skill_slug": (ref or {}).get("skill_slug"),
        "skill_version": (ref or {}).get("skill_version", 1),
        "status": (ref or {}).get("status") or selection.get("reference_status"),
        "duration": (ref or {}).get("duration"),
        "scene_count": (ref or {}).get("scene_count"),
        "target_duration": (ref or {}).get("target_duration"),
        "audio_mode": (ref or {}).get("audio_mode") or "sound",
        "effective_subject_mode": effective_mode,
    }
    direction_parts = []
    if ref and ref.get("status") == "ready":
        review["usable"] = True
        analysis = ref.get("analysis") or {}
        motion_direction = _motion_direction(ref)
        review["motion_captured"] = bool(motion_direction)
        review["timeline"] = analysis.get("timeline") or []
        review["camera_sentence"] = _camera_sentence(analysis)
        review["summary"] = analysis.get("summary")
        review["accessories"] = analysis.get("accessories") or []
        review["reference_media_id"] = ref.get("media_id")
        review["coverage_seconds"] = _reference_coverage_seconds(ref)
        if motion_direction:
            # Real motion control: the captured per-beat actions ARE the
            # direction — the video scenes mirror them beat by beat.
            direction_parts.append(
                "Reference motion recipe (v%s) for '%s': %s" % (
                    ref.get("skill_version", 1), ref.get("name") or ref.get("id"),
                    motion_direction))
        else:
            direction_parts.append(
                "Reference video recipe (v%s): mirror the captured structure of '%s' — "
                "first ~%ss of the structure%s" % (
                    ref.get("skill_version", 1), ref.get("name") or ref.get("id"),
                    ref.get("target_duration") or ads_references.DEFAULT_DURATION_SECONDS,
                    " — %s" % _beats_sentence(ref)))
        if review["audio_mode"] == "silent":
            direction_parts.append(
                "Note: SILENT render — the production must contain NO speech and "
                "NO music anywhere (owner's music-plagiarism guard).")
    else:
        review["usable"] = False
        review["seeded_prompt"] = True
        notes.append("Reference video could not be used (%s) — using the format's "
                     "original seeded prompt." % ((ref or {}).get("status") or "unavailable"))
    for note in notes:
        direction_parts.append("Note: %s" % note)
    review["fallback_notes"] = notes
    return " ".join(direction_parts).strip(), review


#: Beat scenes are capped so one production stays a bounded set of video
#: generations; the remaining beats merge into the last one's pacing.
MAX_BEAT_SCENES = 4

#: Engine preference for motion-controlled video scenes: models that accept
#: the reference video AND reference images (character sheet, product,
#: accessories) rank above image-only models. Matched against the live
#: provider registry — never hardcoded to one vendor.
_ENGINE_PREFERENCE = (
    ("reference_to_video", ("seedance-2.5", "seedance-2", "wan-3", "wan/v2.7",
                            "wan/v2.6", "kling-video/omni", "kling-video/o3",
                            "h3/reference", "grok")),
    ("motion_transfer", ("seedance", "kling", "wan", "genjutsu")),
    ("image_to_video", ("seedance-2.5", "kling-video/v3", "kling-video/v2.6",
                        "hailuo", "seedance", "kling")),
)


def _provider_engine_options():
    """Video models from configured providers, capability-ranked.

    Returns ``[(provider_id, model, mode, paid)]`` ordered best-first for
    reference-driven ads work. Only providers that are configured AND list
    live models contribute; nothing is hardcoded to one vendor.
    """
    options = []
    try:
        from . import studio_providers
        registry = studio_providers.REGISTRY
        entries = registry.list() or []
    except Exception:
        return options
    for entry in entries:
        provider_id = entry.get("id")
        if not (entry.get("credentials") or {}).get("configured"):
            continue
        try:
            provider = registry.get(provider_id)
            # models() connects lazily (MCP servers spawn on first use), so a
            # not-yet-connected provider still gets its chance here.
            models = provider.models(kind="video") or []
        except Exception:
            continue
        if not models:
            continue
        for rank, (mode, preferences) in enumerate(_ENGINE_PREFERENCE):
            matched = [m for m in models if m.get("mode") == mode]
            if not matched:
                continue

            def _preference_key(model):
                label = "%s %s" % (model.get("id") or "", model.get("label") or "")
                label = label.lower()
                for order, needle in enumerate(preferences):
                    if needle in label:
                        return (order, label)
                return (len(preferences), label)

            matched.sort(key=_preference_key)
            for model in matched:
                options.append((provider_id, model, mode, rank))
            break
    options.sort(key=lambda option: option[3])
    # Dedupe by model id across connectors (the official API and the MCP
    # server expose the same Higgsfield catalog): keep the first occurrence —
    # the direct API — and let MCP-only models (e.g. the fliq exclusives)
    # stand. Duplicate connectors remain selectable in the Model dropdown
    # (`/api/studio/models?provider=…`); production just prefers the robust one.
    seen = set()
    unique = []
    for option in options:
        model_id = option[1].get("id")
        if model_id in seen:
            continue
        seen.add(model_id)
        unique.append(option)
    return unique


def _engine_options_for_review():
    """Engine choices for the production review dropdown: the ranked provider
    models first (paid, materials-capable), then the free tier."""
    options = []
    for provider_id, model, mode, _rank in _provider_engine_options():
        options.append({
            "provider": provider_id,
            "model_id": model.get("id"),
            "label": model.get("label") or model.get("id"),
            "mode": mode,
            "mode_label": str(mode).replace("_", " "),
            "paid": provider_id != "free",
            "materials": "full",
        })
    options.append({
        "provider": "free",
        "model_id": "hf-wan2.1-t2v",
        "label": "Free tier (Veo / HF / kinetic fallback)",
        "mode": "text_to_video",
        "mode_label": "text to video",
        "paid": False,
        "materials": "prompt_only",
    })
    return options


def _motion_engine_plan(rec):
    """The engine plan for motion-controlled video scenes.

    A configured provider with reference/motion/image-to-video models can
    receive the FULL materials set (reference video + product images +
    character sheet + accessories). Without one, the free engines are
    prompt+image conditioned only — the plan says so honestly.
    """
    options = _provider_engine_options()
    if options:
        provider_id, model, mode, _rank = options[0]
        return {
            "provider": provider_id,
            "model_id": model.get("id"),
            "mode": mode,
            "materials": "full",
            "label": model.get("label") or model.get("id"),
            "paid": provider_id != "free",
            "reason": "Reference-driven engine selected from the configured "
                      "provider registry: it accepts the reference video and "
                      "the product/character images as materials.",
        }
    return {
        "provider": "free",
        "model_id": "hf-wan2.1-t2v",
        "mode": "text_to_video",
        "materials": "prompt_only",
        "label": "Free tier (Veo / HF / kinetic fallback)",
        "paid": False,
        "reason": "No configured provider offers reference-driven video — "
                  "the reference motion travels in the prompt only, and the "
                  "free engines may fall back to text-only clips.",
    }


def _reference_coverage_seconds(ref):
    """How much of the reference the production should cover.

    The captured motion timeline defines the span; structural references fall
    back to the owner's clip target, then the reference duration. Clamped to
    the generator's workable range.
    """
    from . import ads_references
    analysis = ref.get("analysis") or {}
    timeline = analysis.get("timeline") or []
    span = 0.0
    for action in timeline:
        try:
            span = max(span, float(action.get("end") or 0))
        except (TypeError, ValueError):
            continue
    if span <= 0:
        span = float(ref.get("target_duration") or 0) \
            or float(ref.get("duration") or 0)
    if span <= 0:
        return ads_references.DEFAULT_DURATION_SECONDS
    return round(max(float(ads_references.MIN_DURATION_SECONDS),
                     min(float(ads_references.MAX_DURATION_SECONDS), span)), 1)


def _beat_scene(action, index, count, review_reference, product, brief, rec,
                engine_plan=None):
    """One motion-controlled video scene mirroring a reference timeline beat.

    The prompt LEADS with the beat's captured action (that is the point of
    Format mode) — style and product constraints follow as supporting lines,
    never burying the motion instruction. When the engine plan is
    materials-capable (reference_to_video / motion_transfer), the scene's
    generation params carry the FULL materials set: the reference video
    itself (video_urls), the product images and the character sheet
    (image_urls).
    """
    start = float(action.get("start") or 0)
    end = float(action.get("end") or start)
    beat_seconds = max(2.0, min(8.0, round(end - start, 1) or 2.0))
    product_title = product.get("title") or rec.get("title") or "the product"
    style_name = (rec.get("style") or {}).get("style_name")
    parts = [
        "MOTION CONTROL — mirror the reference video, beat %d of %d "
        "(%.1f-%.1fs): %s." % (index + 1, count, start, end,
                               str(action.get("action") or "present the product")),
    ]
    camera_bits = (review_reference or {}).get("camera_sentence") or ""
    if camera_bits:
        parts.append("Camera (match the reference): %s." % camera_bits)
    parts.append(
        "The presenter wears %s exactly as dressed in the supplied product "
        "images — the images are the product's only source of truth."
        % product_title)
    accessories = (review_reference or {}).get("accessories") or []
    if accessories:
        accessory_bits = ", ".join(
            str(a.get("type") or "") for a in accessories[:4] if a.get("type"))
        if accessory_bits:
            parts.append(
                "The reference styling includes %s — keep the accessories "
                "consistent with the reference unless the product images "
                "replace them." % accessory_bits)
    if style_name:
        parts.append("Presentation look: %s style." % style_name)
    if index + 1 < count:
        parts.append("End the beat in a pose that flows into the next beat.")
    prompt = " ".join(parts)
    scene = {
        "title": "Beat %d — %s" % (index + 1,
                                   action.get("intent") or "product beat"),
        "description": str(action.get("action") or "")[:400],
        "kind": "video",
        "duration_hint": beat_seconds,
        "motion_prompt": prompt,
    }
    if engine_plan and engine_plan.get("materials") == "full":
        character = rec.get("character") or {}
        material_images = []
        primary = rec.get("preferred_image_id")
        image_ids = [img.get("media_id") for img in rec.get("original_images") or []
                     if img.get("media_id")]
        crafted = [img.get("media_id") for img in rec.get("crafted_images") or []
                   if img.get("media_id")]
        ordered = ([primary] if primary in (crafted + image_ids) else []) \
            + [m for m in (crafted + image_ids) if m != primary]
        material_images.extend(m for m in ordered[:4] if m)
        for media_id in (character.get("reference_media_ids") or [])[:2]:
            if media_id and media_id not in material_images:
                material_images.append(media_id)
        params = {}
        if material_images:
            params["image_urls"] = ["/api/studio/media/%s" % m for m in material_images]
        if (review_reference or {}).get("reference_media_id"):
            params["video_urls"] = ["/api/studio/media/%s"
                                    % review_reference["reference_media_id"]]
        scene["generation"] = {
            "provider": engine_plan.get("provider"),
            "model_id": engine_plan.get("model_id"),
        }
        if params:
            scene["generation"]["params"] = params
    return scene


def _creative_mode(rec):
    """Effective creative mode. Records created before the toggle default to
    Format when a reference video is attached, Style otherwise."""
    mode = rec.get("creative_mode")
    if mode in ("format", "style"):
        return mode
    return "format" if rec.get("reference_selection") else "style"


def _beats_sentence(ref):
    analysis = ref.get("analysis") or {}
    scenes = analysis.get("scenes") or []
    duration = ref.get("duration")
    if not scenes:
        return "%ss runtime; scene beats not captured — follow the format's seeded prompt." % (
            ("%0.1f" % float(duration)) if duration else "unknown")
    beats = " → ".join("%.1fs" % float(s.get("start") or 0) for s in scenes[:12])
    return "%d scene beat(s) over %ss: %s." % (len(scenes), duration or "?", beats)


def _camera_sentence(analysis):
    """One-line camera direction from a visual analysis (empty when unknown)."""
    camera = (analysis or {}).get("camera") or {}
    bits = ", ".join(str(camera.get(key) or "") for key in
                     ("framing", "angle", "movement", "zoom") if camera.get(key))
    return bits


def _motion_direction(ref):
    """Render the captured motion timeline into an explicit mirror direction.

    Returns "" for structural-only references — scene timestamps alone give a
    video model nothing to mirror, so those keep the structural recipe text.
    """
    analysis = ref.get("analysis") or {}
    timeline = analysis.get("timeline") or []
    if analysis.get("quality") != "visual" or not timeline:
        return ""
    beats = "; ".join(
        "%.1f-%.1fs %s" % (float(action.get("start") or 0),
                           float(action.get("end") or 0),
                           str(action.get("action") or "")[:120])
        for action in timeline[:8])
    parts = ["mirror it exactly: %s." % beats]
    camera_bits = _camera_sentence(analysis)
    if camera_bits:
        parts.append("Camera (from the reference): %s." % camera_bits)
    return " ".join(parts)


# ---------------------------------------------------------------------------
# GENESIS production handoff (explicit, never automatic)
# ---------------------------------------------------------------------------
def _freeze_engine_plan(rec_id, engine_plan):
    """Persist the reviewed engine plan on the recommendation (resolve-and-
    freeze, the same contract as the reference selection): what the owner saw
    and approved on the review screen is what production runs, even if a
    later registry hiccup would otherwise downgrade it."""
    if not engine_plan:
        return

    def _mutate(record):
        record["motion_engine_plan"] = engine_plan
        record["motion_engine_plan_iso"] = _iso_now()
    try:
        _update(rec_id, _mutate)
    except Exception:
        pass  # freezing is best-effort; the payload stands on its own


def build_production_payload(rec_id):
    """Compose the complete GENESIS intake payload from a recommendation.

    Returns the dict the owner reviews on the production screen. Nothing
    runs until ``start_production`` is called after explicit confirmation.
    """
    rec = get_recommendation(rec_id)
    # Creative mode decides the single source of truth for the video:
    # "format" mirrors the reference recipe, "style" generates freely from
    # the Ads Style preset — a stored reference is ignored outside Format.
    reference_direction, review_reference = ("", None)
    if _creative_mode(rec) == "format":
        reference_direction, review_reference = _reference_context(rec)
    # Fallback contract: a reference/format limitation that blocks the
    # character degrades this production to Faceless (payload only — the
    # stored recommendation is never silently mutated).
    if review_reference and review_reference.get("effective_subject_mode") == "faceless" \
            and (rec.get("subject_mode") or "faceless") != "faceless":
        rec = dict(rec)
        rec["subject_mode"] = "faceless"
        rec["character"] = {}
    brief = rec.get("creative_brief") or {}
    product = rec.get("product") or {}
    style = rec.get("style") or {}
    character = rec.get("character") or {}
    preferred = rec.get("preferred_image_id")
    product_media = [img.get("media_id") for img in rec.get("original_images") or [] if img.get("media_id")]
    crafted_media = [img.get("media_id") for img in rec.get("crafted_images") or [] if img.get("media_id")]
    # Production wears exactly ONE outfit; every other crafted/fetched look is
    # optional variety — fast outfit transitions in the video, browsable in
    # the Details modal (the preferred image is the primary outfit).
    outfit_media = crafted_media or product_media
    primary_media = preferred if preferred in outfit_media else (outfit_media[:1] or [None])[0]
    variety_media = [m for m in outfit_media if m != primary_media][:6]
    creative_direction = " ".join([
        "Ads Style: %s (v%s)." % (style.get("style_name"), style.get("style_version", 1)),
        "Angle: %s" % brief.get("angle", ""),
        "Hook: %s" % brief.get("hook", ""),
        "Story: %s" % brief.get("story_structure", ""),
        "Presentation: %s" % brief.get("video_instructions", ""),
        "Subject mode: %s%s" % (
            rec.get("subject_mode"),
            " — %s" % character.get("character_name") if rec.get("subject_mode") == "character" else "",
        ),
        "CTA: %s" % brief.get("cta", ""),
    ]).strip()
    if reference_direction:
        creative_direction = (creative_direction + " " + reference_direction).strip()[:3900]
    if variety_media:
        creative_direction = (creative_direction +
            " Variety outfits: after the main outfit showcase, cut between the "
            "other %d outfit image(s) as fast outfit transitions (0.3–0.5s each)."
            % len(variety_media)).strip()[:3900]
    scenes = []
    if brief.get("hook"):
        scenes.append({"title": "Hook", "description": brief["hook"], "kind": "image"})
    # MOTION CONTROL: a usable reference with a captured motion timeline is
    # mirrored BEAT BY BEAT — each beat becomes its own video scene whose
    # prompt leads with the beat's action. A structural-only reference keeps
    # the single showcase scene (timestamps alone cannot drive motion).
    timeline = (review_reference or {}).get("timeline") or []
    motion_controlled = (_creative_mode(rec) == "format"
                         and (review_reference or {}).get("usable")
                         and bool(timeline))
    engine_plan = _motion_engine_plan(rec) if motion_controlled else None
    if engine_plan and engine_plan.get("materials") != "full":
        # The live registry yielded nothing (transient failure) — fall back to
        # the plan frozen at a previous review so what the owner approved
        # still runs, visibly marked.
        frozen = rec.get("motion_engine_plan") or {}
        if frozen.get("materials") == "full":
            engine_plan = dict(frozen,
                               note="Reused the engine plan frozen at the "
                                    "previous review (the live provider "
                                    "registry was unreachable).")
    if engine_plan:
        _freeze_engine_plan(rec_id, engine_plan)
    if motion_controlled:
        capped = timeline[:4]
        for index, action in enumerate(capped):
            scenes.append(_beat_scene(action, index, len(capped),
                                      review_reference, product, brief, rec,
                                      engine_plan))
    else:
        scenes.append({
            "title": product.get("title") or "Product showcase",
            "description": brief.get("video_instructions") or brief.get("concept") or "Show the product honestly.",
            "kind": "video",  # the free tier always attempts video for the showcase
        })
    if brief.get("cta"):
        scenes.append({"title": "Call to action", "description": brief["cta"], "kind": "image"})
    # Duration: with motion control the ad covers exactly what the reference
    # covers (the synced recommendation duration); otherwise the
    # recommendation's own duration (default 10s) is split evenly. Beat
    # scenes carry their own beat-length hint — the reference's pacing IS
    # the target.
    total_seconds = _recommendation_duration_seconds(rec)
    if motion_controlled:
        coverage = (review_reference or {}).get("coverage_seconds")
        if coverage:
            total_seconds = float(coverage)
    if scenes:
        per_scene = max(1.0, round(total_seconds / len(scenes), 1))
        for scene in scenes:
            if scene.get("motion_prompt"):
                continue
            scene["duration_hint"] = per_scene
    payload = {
        "recommendation_id": rec["id"],
        "source_kind": "ads_recommendation",
        "source_id": rec["id"],
        "title": rec.get("title") or "Ads recommendation",
        "description": product.get("description") or brief.get("concept") or "",
        "creative_direction": creative_direction[:3900],
        "scenes": scenes,
        "settings": {
            "aspect_ratio": brief.get("aspect_ratio") or "9:16",
            "target_platforms": brief.get("platforms") or ["meta_ads"],
        },
        "model_media_ids": (character.get("reference_media_ids") or [])[:12],
        # Primary dressed outfit FIRST — the video engine image-conditions on
        # product_media_ids[0]; variety looks follow for transitions.
        "product_media_ids": ([primary_media] if primary_media else [])
                             + [m for m in (variety_media + product_media) if m != primary_media][:6],
        "publishing_metadata": {
            "title": rec.get("title") or "Ads recommendation",
            "description": brief.get("concept") or product.get("description") or "",
            "affiliate_url": product.get("affiliate_url") or "",
            "sponsored": True,
            "privacy_status": "private",
        },
        "review_context": {
            "style": style,
            "subject_mode": rec.get("subject_mode"),
            "creative_mode": _creative_mode(rec),
            "character": character,
            "reference": review_reference,
            "engine_plan": engine_plan,
            "engine_options": _engine_options_for_review() if motion_controlled else [],
            "materials": {
                "product_media_ids": ([primary_media] if primary_media else [])
                                     + [m for m in (variety_media + product_media)
                                        if m != primary_media][:6],
                "character_media_ids": character.get("reference_media_ids") or [],
                "reference_video_media_id": (review_reference or {}).get("reference_media_id"),
                "accessories": (review_reference or {}).get("accessories") or [],
            } if motion_controlled else None,
            "preferred_image_id": preferred,
            "primary_outfit_media_id": primary_media,
            "variety_media_ids": variety_media,
            "crafted_media_ids": crafted_media,
            "original_media_ids": product_media,
            "duration_hint": brief.get("duration_hint"),
            "duration_seconds": total_seconds,
            "platforms": brief.get("platforms"),
        },
    }
    return payload


def start_production(rec_id, confirmed=False, overrides=None):
    """Explicit production entry point. Creates the GENESIS project with the
    full recommendation context. Returns {recommendation, project}.

    ``confirmed`` must be True — the API layer enforces that the owner saw
    the production review screen; this double-check is the hard stop that
    keeps Craft from ever reaching GENESIS.
    """
    if not confirmed:
        raise RecommendationError(
            "Video production requires explicit confirmation on the production review screen.",
            "production_not_confirmed", 400)
    from . import genesis
    payload = build_production_payload(rec_id)
    overrides = overrides if isinstance(overrides, dict) else {}
    for key in ("title", "description", "creative_direction"):
        if overrides.get(key):
            payload[key] = str(overrides[key])[:4000]
    if isinstance(overrides.get("settings"), dict):
        payload["settings"].update({
            k: v for k, v in overrides["settings"].items() if v
        })
    # The production loop's generation specs: every scene is generated on the
    # free tier. Image scenes (hook / CTA) dress the character with the
    # product using the character sheet + crafted product images as inline
    # references (Gemini when a key exists); the video scene animates the
    # dressed character following the reference recipe on the owner-chosen
    # free video engine (Hugging Face Wan 2.1 or a Veo model).
    settings = payload.get("settings") or {}
    engine = str(settings.get("video_engine") or "").strip() or "hf-wan2.1-t2v"
    # The production review's engine dropdown can pin a materials-capable
    # provider model (reference-to-video / motion transfer) for the
    # motion-controlled beat scenes.
    override_provider = str(settings.get("video_provider") or "").strip()
    override_model = str(settings.get("video_model") or "").strip()
    if override_provider and override_model:
        for scene in payload.get("scenes") or []:
            if not scene.get("motion_prompt") or not scene.get("generation"):
                continue
            scene["generation"] = {
                "provider": override_provider,
                "model_id": override_model,
                **({"params": scene["generation"].get("params")}
                   if scene["generation"].get("params") else {}),
            }
    # Motion-controlled scenes that already carry a provider generation spec
    # get their compiled beat prompt attached — the render worker feeds
    # generation.prompt to the provider (params.setdefault keeps it).
    for scene in payload.get("scenes") or []:
        if scene.get("motion_prompt") and scene.get("generation"):
            scene["generation"].setdefault("prompt", scene["motion_prompt"])
    direction = str(payload.get("creative_direction") or "")[:4000]
    product_title = ((payload.get("publishing_metadata") or {}).get("title")
                     or payload.get("title") or "the product")
    for scene in payload.get("scenes") or []:
        if scene.get("generation"):
            continue
        motion_prompt = str(scene.get("motion_prompt") or "").strip()
        if scene.get("kind") == "video":
            if motion_prompt:
                # Motion-controlled beat: the captured reference action IS the
                # prompt — the style blob must not bury or dilute it.
                prompt = motion_prompt
            else:
                prompt = ("Animate the character wearing %s exactly as dressed in "
                          "the product images. Follow this direction precisely: %s"
                          % (product_title, direction))
            scene["generation"] = {
                "provider": "free",
                "model_id": engine,
                "prompt": prompt[:6000],
            }
        else:
            scene["generation"] = {
                "provider": "free",
                "model_id": "auto",
                "prompt": ("%s — dress the character in %s exactly as shown in the "
                           "reference product images; keep the character's face, "
                           "hair and identity; realistic studio look."
                           % (scene.get("description") or product_title,
                              product_title))[:6000],
            }
    if isinstance(overrides.get("model_media_ids"), list):
        payload["model_media_ids"] = [str(m)[:40] for m in overrides["model_media_ids"][:12]]
    if isinstance(overrides.get("product_media_ids"), list) and overrides["product_media_ids"]:
        payload["product_media_ids"] = [str(m)[:40] for m in overrides["product_media_ids"][:12]]
    # A new production supersedes the previous one for this recommendation —
    # otherwise the old project's quality_review state blocks every retry.
    try:
        old = genesis.store.find_active_by_source("ads_recommendation", rec_id)
        if old:
            genesis.store.update_project(old["id"], {
                "status": "superseded", "stage": "superseded",
                "updated_iso": _iso_now(),
            })
    except Exception:
        pass  # superseding is best-effort
    project = genesis.create_project(payload)
    # The render STARTS HERE — a project without a render would sit forever
    # in "queued" with no failure and no completion (the exact hang this
    # closes). Free-tier scenes (Gemini dressing, Veo/Wan video) execute in
    # the render worker.
    render = None
    render_error = None
    try:
        from . import genesis_render
        render = genesis_render.create_render(project)
    except Exception as exc:
        render_error = str(exc)[:300]
    # The reference video is now "added and used": the reverse-engineering
    # skill is stored/refreshed in the Vault so the next production reuses it
    # without analyzing the video again.
    review_reference = (payload.get("review_context") or {}).get("reference") or {}
    if review_reference.get("reference_id") and review_reference.get("usable"):
        try:
            from . import ads_references
            ads_references.mark_used(review_reference["reference_id"], rec_id)
        except Exception:
            pass  # usage bookkeeping is best-effort; production stands
    job_entry = {
        "project_id": project["id"],
        "started_iso": _iso_now(),
        "status": "rendering" if render else "render_failed",
        "division": project.get("division"),
        "render_id": (render or {}).get("id"),
        "error": None if render else render_error,
    }

    def _mutate(rec):
        rec.setdefault("production_jobs", []).append(job_entry)
        rec["status"] = "in_production"
    updated = _update(rec_id, _mutate)
    return {"recommendation": updated, "project": project}


def sync_production_status(rec_id, render_id, state, error=None, media_id=None):
    """Mirror a render's terminal state onto the production job entry.

    The card's progress strip reads this — without it a finished/failed
    render leaves the card spinning on "queued…" forever.
    """
    message = error.get("message") if isinstance(error, dict) else (str(error) if error else None)

    def _mutate(rec):
        jobs = rec.get("production_jobs") or []
        for job in reversed(jobs):
            if render_id and job.get("render_id") == render_id:
                job["status"] = state
                job["error"] = message
                job["media_id"] = media_id
                return
            if not render_id and not job.get("render_id"):
                job["status"] = state
                job["error"] = message
                job["media_id"] = media_id
                return

    try:
        return _update(rec_id, _mutate)
    except Exception:
        return None


def production_progress(rec_id):
    """Live production progress for the recommendation's latest project.

    Combines the project's scene readiness with the newest render record
    (status/stage/detail/provider jobs) so the card can show a real
    loading indicator instead of silence.
    """
    rec = get_recommendation(rec_id)
    jobs = rec.get("production_jobs") or []
    entry = jobs[-1] if jobs else None
    if not entry:
        return {"active": False, "state": "not_started", "project_id": None}
    project_id = entry.get("project_id")
    out = {
        "recommendation_id": rec_id,
        "project_id": project_id,
        "started_iso": entry.get("started_iso"),
        "state": entry.get("status") or "unknown",
        "render_id": entry.get("render_id"),
        "active": False,
    }
    if entry.get("error"):
        # The render never started (e.g. binaries missing) or was cancelled —
        # say so instead of spinning forever.
        out["error"] = entry["error"]
        out["state"] = entry.get("status") or "failed"
        out["active"] = False
        return out
    try:
        from . import genesis
        project = genesis.store.get_project(project_id)
        scenes = project.get("scenes") or []
        out["scenes_total"] = len(scenes)
        out["scenes_ready"] = sum(1 for s in scenes if s.get("media_id"))
    except Exception:
        pass
    try:
        from . import genesis_render
        from . import genesis_store as store
        renders = store.list_renders(project_id=project_id, limit=1)
        render = renders[0] if renders else None
        if render:
            error = render.get("error")
            out.update({
                "render_id": render.get("id"),
                "status": render.get("status"),
                "stage": render.get("stage"),
                "detail": render.get("detail"),
                "generation_jobs": len(render.get("provider_jobs") or []),
                "media_id": render.get("media_id"),
                "error": (error or {}).get("message") if isinstance(error, dict) else error,
                "created_iso": render.get("created_iso"),
                "finished_iso": render.get("finished_at"),
            })
            out["active"] = render.get("status") in genesis_render.ACTIVE_STATUSES
            out["state"] = render.get("status") or out["state"]
            started = render.get("started_at") or render.get("created_at")
            if started and not out.get("media_id"):
                try:
                    out["elapsed_seconds"] = int(max(0.0, time.time() - float(started)))
                except (TypeError, ValueError):
                    pass
    except Exception:
        pass
    if not out.get("render_id") and not out.get("media_id") and not entry.get("render_id"):
        # Pre-fix production: the project was created but a render never was.
        out["error"] = ("This production predates the render fix — no render was "
                        "started. Click Produce again to run it.")
        out["state"] = "failed"
        out["active"] = False
        # Persist once so the card shows the failure instead of re-detecting
        # it on every poll.
        sync_production_status(rec_id, None, "failed", out["error"])
    if out.get("media_id"):
        out["state"] = "succeeded"
        out["active"] = False
    return out


def cancel_production(rec_id):
    """Owner cancel on an in-flight production (the card's Cancel button).

    Idempotent: when the render already reached a terminal state (the card
    can lag the worker by a poll), the real state is mirrored onto the job
    entry and reported back instead of a confusing "cannot cancel" error.
    """
    rec = get_recommendation(rec_id)
    jobs = rec.get("production_jobs") or []
    entry = jobs[-1] if jobs else None
    if not entry:
        raise RecommendationError("No production to cancel.", "no_active_production", 409)
    if entry.get("status") in ("succeeded", "failed", "cancelled", "render_failed"):
        return {"ok": True, "render_id": entry.get("render_id"),
                "state": entry.get("status"), "already_finished": True}
    render_id = entry.get("render_id")
    if not render_id:
        raise RecommendationError(
            "No render is attached to this production — use Produce again.",
            "no_active_production", 409)
    try:
        from . import genesis_render
        record = genesis_render.cancel_render(render_id)
    except Exception as exc:
        raise RecommendationError("Could not cancel: %s" % str(exc)[:200], "cancel_failed", 409)
    status = (record or {}).get("status")
    if status in ("complete", "failed", "cancelled"):
        # The render finished while the card still showed a spinner — mirror
        # the truth so the card stops "producing" a dead job.
        error = (record or {}).get("error")
        message = error.get("message") if isinstance(error, dict) else (error if isinstance(error, str) else None)
        sync_production_status(
            rec_id, render_id,
            "succeeded" if status == "complete" else status,
            message, (record or {}).get("media_id"))
        return {"ok": True, "render_id": render_id, "state": status,
                "already_finished": True}
    # Immediate feedback; the render worker confirms the terminal state too.
    sync_production_status(rec_id, render_id, "cancelled", "Cancelled by the owner.", None)
    try:
        from . import genesis
        if entry.get("project_id"):
            genesis.store.update_project(entry["project_id"], {
                "status": "cancelled", "stage": "cancelled",
                "updated_iso": _iso_now(),
            })
    except Exception:
        pass
    return {"ok": True, "render_id": render_id, "state": "cancelled"}


def record_drive_sync(rec_id, sync_result):
    """Attach a Google Drive organization result (best-effort, honest)."""
    def _mutate(rec):
        rec.setdefault("drive_syncs", []).append({
            "iso": _iso_now(),
            "result": sync_result if isinstance(sync_result, dict) else {"status": str(sync_result)[:200]},
        })
    return _update(rec_id, _mutate, skip_archived=False)
