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
import tempfile
import threading
import time
import uuid

from . import config

DATA_DIR = os.path.join(config.DATA_DIR, "studio")
RECOMMENDATIONS_FILE = os.path.join(DATA_DIR, "ads_recommendations.json")

SCHEMA_VERSION = 1
MAX_RECOMMENDATIONS = 300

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
        "duration_hint": style_snapshot.get("duration_hint") or "15-30s",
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
        record["updated_iso"] = _iso_now()
    updated = _update(rec_id, _mutate)
    return {"reference_selection": updated.get("reference_selection")}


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
        "effective_subject_mode": effective_mode,
    }
    direction_parts = []
    if ref and ref.get("status") == "ready":
        review["usable"] = True
        direction_parts.append(
            "Reference video recipe (v%s): mirror the captured structure of '%s' — "
            "%s" % (ref.get("skill_version", 1), ref.get("name") or ref.get("id"), _beats_sentence(ref)))
    else:
        review["usable"] = False
        review["seeded_prompt"] = True
        notes.append("Reference video could not be used (%s) — using the format's "
                     "original seeded prompt." % ((ref or {}).get("status") or "unavailable"))
    for note in notes:
        direction_parts.append("Note: %s" % note)
    review["fallback_notes"] = notes
    return " ".join(direction_parts).strip(), review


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


# ---------------------------------------------------------------------------
# GENESIS production handoff (explicit, never automatic)
# ---------------------------------------------------------------------------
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
    scenes = []
    if brief.get("hook"):
        scenes.append({"title": "Hook", "description": brief["hook"], "kind": "image"})
    scenes.append({
        "title": product.get("title") or "Product showcase",
        "description": brief.get("video_instructions") or brief.get("concept") or "Show the product honestly.",
        "kind": "video" if preferred else "image",
    })
    if brief.get("cta"):
        scenes.append({"title": "Call to action", "description": brief["cta"], "kind": "image"})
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
        "product_media_ids": (crafted_media[:6] or product_media[:6]),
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
            "preferred_image_id": preferred,
            "crafted_media_ids": crafted_media,
            "original_media_ids": product_media,
            "duration_hint": brief.get("duration_hint"),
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
    if isinstance(overrides.get("model_media_ids"), list):
        payload["model_media_ids"] = [str(m)[:40] for m in overrides["model_media_ids"][:12]]
    if isinstance(overrides.get("product_media_ids"), list) and overrides["product_media_ids"]:
        payload["product_media_ids"] = [str(m)[:40] for m in overrides["product_media_ids"][:12]]
    project = genesis.create_project(payload)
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
        "status": project.get("status"),
        "division": project.get("division"),
    }

    def _mutate(rec):
        rec.setdefault("production_jobs", []).append(job_entry)
        rec["status"] = "in_production"
    updated = _update(rec_id, _mutate)
    return {"recommendation": updated, "project": project}


def record_drive_sync(rec_id, sync_result):
    """Attach a Google Drive organization result (best-effort, honest)."""
    def _mutate(rec):
        rec.setdefault("drive_syncs", []).append({
            "iso": _iso_now(),
            "result": sync_result if isinstance(sync_result, dict) else {"status": str(sync_result)[:200]},
        })
    return _update(rec_id, _mutate, skip_archived=False)
