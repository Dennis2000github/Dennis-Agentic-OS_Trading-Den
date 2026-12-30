"""Ads Studio API — pure dispatcher for the product-to-creative workflow.

Routes live under ``/api/studio/ads/*`` and are forwarded from ``app.py``.
The dispatcher is framework-free: ``handle(method, path, query, body)``
returns ``(status, payload)`` so it is directly unit-testable (the same
pattern as ``cosmos_api`` and ``integrations.api``).

Surfaces: overview, ads styles, video formats, characters + subject mode,
product submissions + craft queue, recommendations (with the explicit
production handoff), format reference videos (reverse-engineering memory),
and Drive organization status.
"""

from __future__ import annotations

from . import (ads_characters, ads_drive, ads_drive_links, ads_image_engines,
               ads_motion_dna, ads_products, ads_recommendations,
               ads_references, ads_seo, ads_styles, video_formats)


class AdsApiError(Exception):
    def __init__(self, message, code="ads_api_error", status=400):
        super().__init__(message)
        self.code = code
        self.status = status


PREFIX = "/api/studio/ads"


def _fail(module_error):
    return {
        "error": str(module_error),
        "code": getattr(module_error, "code", "ads_error"),
    }, int(getattr(module_error, "status", 500))


def _segments(path):
    return [seg for seg in str(path or "").split("/") if seg]


def _query_first(query, key):
    values = query.get(key) if isinstance(query, dict) else None
    if isinstance(values, list):
        return values[0] if values else None
    return values


def _body(body, key, default=None):
    if not isinstance(body, dict):
        return default
    return body.get(key, default)


def handle(method, path, query, body):
    """Route one /api/studio/ads/* request. Returns (status, payload)."""
    method = (method or "GET").upper()
    tail = str(path or "")
    if tail.startswith(PREFIX):
        tail = tail[len(PREFIX):]
    parts = _segments(tail)
    try:
        return _route(method, parts, query or {}, body)
    except (ads_styles.StyleError, video_formats.FormatError, ads_characters.CharacterError,
            ads_products.ProductError, ads_recommendations.RecommendationError,
            ads_references.ReferenceError, ads_motion_dna.MotionDnaError,
            AdsApiError) as exc:
        payload, status = _fail(exc)
        return status, payload
    except Exception as exc:  # noqa: BLE001 — dispatcher must always answer
        return 500, {"error": str(exc)[:400], "code": "ads_internal_error"}


def _route(method, parts, query, body):
    if not parts:
        raise AdsApiError("Unknown Ads Studio route.", "not_found", 404)
    head = parts[0]

    # -- overview -----------------------------------------------------------
    if head == "overview" and method == "GET":
        return _overview()

    # -- format reference videos (reverse-engineering memory) ----------------
    if head == "references":
        return _route_references(method, parts[1:], query, body)

    # -- styles ---------------------------------------------------------------
    if head == "styles":
        return _route_styles(method, parts[1:], query, body)

    # -- Vault skills created from Format Library reference videos ------------
    if head == "reference-skills":
        skills = ads_references.list_skills()
        return 200, {"skills": skills, "count": len(skills)}

    # -- formats ----------------------------------------------------------------
    if head == "formats":
        return _route_formats(method, parts[1:], query, body)

    # -- characters + subject mode ------------------------------------------------
    if head in ("characters", "subject-mode"):
        return _route_characters(head, method, parts[1:], query, body)

    # -- products + craft -----------------------------------------------------------
    if head in ("products", "craft"):
        return _route_products(head, method, parts[1:], query, body)

    # -- recommendations ------------------------------------------------------------
    if head == "recommendations":
        return _route_recommendations(method, parts[1:], query, body)

    # -- MOTION DNA reconstruction workflow ---------------------------------------------
    if head in ("motion", "motion-skills"):
        return _route_motion(head, method, parts[1:], query, body)

    # -- image engines + preference ---------------------------------------------------
    if head == "image-engines" and method == "GET":
        return 200, {"engines": ads_image_engines.list_engines(),
                     "preferred": ads_image_engines.get_preferred_engine()}
    if head == "image-engine":
        if method == "GET":
            return 200, {"preferred": ads_image_engines.get_preferred_engine()}
        if method == "POST":
            return 200, ads_image_engines.set_preferred_engine(_body(body, "engine"))
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)

    # -- creative-direction selection (3-level dropdown state) ------------------------
    if head == "creative-selection":
        if method == "GET":
            from . import ads_products as _products
            return 200, _products.get_creative_selection()
        if method == "POST":
            from . import ads_products as _products
            return 200, _products.set_creative_selection(
                _body(body, "mode"), _body(body, "format_id"), _body(body, "style_id"),
                duration_seconds=_body(body, "duration_seconds"))
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)

    # -- drive -----------------------------------------------------------------------
    if head == "drive":
        if method == "GET" and not parts[1:]:
            return 200, ads_drive.status()
        if method == "GET" and parts[1:2] == ["affiliate-links"]:
            return 200, ads_drive_links.list_links(
                force=_query_first(query, "refresh") in ("1", "true"))
        if method == "POST" and parts[1:2] == ["affiliate-folder"]:
            folder_id = ads_drive_links.set_folder_ref(_body(body, "url"))
            return 200, {"folder_id": folder_id, "saved": True}
        if method == "POST" and parts[1:2] == ["sync"]:
            return 200, ads_drive.sync_pending()
        raise AdsApiError("Unknown Drive route.", "not_found", 404)

    raise AdsApiError("Unknown Ads Studio route: %s" % "/".join(parts), "not_found", 404)


def _overview():
    queue = ads_products.queue_status()
    recs = ads_recommendations.list_recommendations()
    characters = ads_characters.list_characters()
    return 200, {
        "products": queue,
        "recommendations": {
            "total": len(recs),
            "in_production": len([r for r in recs if r.get("status") == "in_production"]),
        },
        "characters": {
            "total": len(characters),
            "default_character_id": (ads_characters.get_default() or {}).get("id"),
        },
        "subject_mode": ads_characters.get_subject_mode(),
        "default_style_id": (ads_styles.get_default() or {}).get("id"),
        "styles_total": len(ads_styles.list_styles()),
        "formats_total": len(video_formats.list_formats()),
        "drive": ads_drive.status(),
    }


# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------
def _route_styles(method, parts, query, body):
    if not parts:
        if method == "GET":
            styles = ads_styles.list_styles(
                category=_query_first(query, "category"),
                query=_query_first(query, "q"),
                subject_mode=_query_first(query, "subject_mode"),
                enabled_only=_query_first(query, "include_disabled") not in ("1", "true"),
            )
            return 200, {"styles": styles, "count": len(styles),
                         "default_style_id": (ads_styles.get_default() or {}).get("id")}
        if method == "POST":
            if _body(body, "duplicate_of"):
                return 201, ads_styles.duplicate_style(
                    _body(body, "duplicate_of"), _body(body, "name") or "")
            style = ads_styles.add_style(
                _body(body, "name") or "",
                summary=_body(body, "summary") or "",
                prompt=_body(body, "prompt") or "",
                platform=_body(body, "platform") or "",
                best_for=_body(body, "best_for"),
                keywords=_body(body, "keywords"),
                format_id=_body(body, "format_id") or "",
                subformat_id=_body(body, "subformat_id") or "",
                visual_aesthetic=_body(body, "visual_aesthetic") or "",
                presentation_style=_body(body, "presentation_style") or "",
                camera_direction=_body(body, "camera_direction") or "",
                subject_direction=_body(body, "subject_direction") or "",
                scene_design=_body(body, "scene_design") or "",
                lighting=_body(body, "lighting") or "",
                editing_direction=_body(body, "editing_direction") or "",
                story_structure=_body(body, "story_structure") or "",
                hook=_body(body, "hook") or "",
                product_presentation=_body(body, "product_presentation") or "",
                cta=_body(body, "cta") or "",
                audio_direction=_body(body, "audio_direction") or "",
                image_instructions=_body(body, "image_instructions") or "",
                video_instructions=_body(body, "video_instructions") or "",
                duration_hint=_body(body, "duration_hint") or "",
                aspect_ratio=_body(body, "aspect_ratio") or "",
                platforms=_body(body, "platforms"),
                subject_modes=_body(body, "subject_modes"),
                required_references=_body(body, "required_references"),
            )
            return 201, style
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)

    first = parts[0]
    if first == "recommend" and method == "POST":
        product = _body(body, "product") or {}
        selection = ads_styles.recommend_style(
            product,
            subject_mode=_body(body, "subject_mode"),
            platform=_body(body, "platform"),
        )
        return 200, selection
    if first == "default":
        if method == "GET":
            return 200, {"default": ads_styles.get_default()}
        if method == "POST":
            return 200, ads_styles.set_default(_body(body, "style_id"))
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)

    style_id = first
    if len(parts) == 1:
        if method == "GET":
            return 200, ads_styles.get_style(style_id)
        if method == "PATCH":
            return 200, ads_styles.update_style(style_id, body if isinstance(body, dict) else {})
        if method == "DELETE":
            return 200, {"deleted": style_id, "ok": ads_styles.remove_style(style_id)}
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)
    if parts[1] == "enabled" and method == "POST":
        return 200, ads_styles.set_enabled(style_id, bool(_body(body, "enabled", True)))
    raise AdsApiError("Unknown style route.", "not_found", 404)


# ---------------------------------------------------------------------------
# Video formats
# ---------------------------------------------------------------------------
def _route_formats(method, parts, query, body):
    if not parts:
        if method == "GET":
            formats = video_formats.list_formats(
                category_id=_query_first(query, "category"),
                query=_query_first(query, "q"),
                enabled_only=_query_first(query, "include_disabled") not in ("1", "true"),
            )
            return 200, {"formats": formats, "count": len(formats)}
        if method == "POST":
            return 201, video_formats.add_format(body if isinstance(body, dict) else {})
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)
    if parts[0] == "categories" and method == "GET":
        return 200, {"categories": video_formats.list_categories()}
    format_id = parts[0]
    if len(parts) == 1:
        if method == "GET":
            return 200, video_formats.get_format(format_id)
        if method == "PATCH":
            return 200, video_formats.update_format(format_id, body if isinstance(body, dict) else {})
        if method == "DELETE":
            return 200, {"deleted": format_id, "ok": video_formats.remove_format(format_id)}
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)
    if parts[1] == "enabled" and method == "POST":
        return 200, video_formats.set_enabled(format_id, bool(_body(body, "enabled", True)))
    raise AdsApiError("Unknown format route.", "not_found", 404)


# ---------------------------------------------------------------------------
# Characters + subject mode
# ---------------------------------------------------------------------------
def _route_characters(head, method, parts, query, body):
    if head == "subject-mode":
        if method == "GET":
            return 200, {"subject_mode": ads_characters.get_subject_mode()}
        if method == "POST":
            return 200, ads_characters.set_subject_mode(_body(body, "mode"))
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)

    if not parts:
        if method == "GET":
            characters = ads_characters.list_characters(
                include_archived=_query_first(query, "include_archived") in ("1", "true"),
                query=_query_first(query, "q"),
            )
            return 200, {
                "characters": characters,
                "count": len(characters),
                "subject_mode": ads_characters.get_subject_mode(),
                "default_character_id": (ads_characters.get_default() or {}).get("id"),
            }
        if method == "POST":
            return 201, ads_characters.add_character(body if isinstance(body, dict) else {})
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)

    character_id = parts[0]
    if character_id == "default" and len(parts) == 2 and parts[1] == "clear" and method == "POST":
        # POST /characters/default/clear — remove the global default so the
        # hierarchy falls through to Faceless.
        return 200, ads_characters.clear_default()
    if len(parts) == 1:
        if method == "GET":
            return 200, ads_characters.get_character(character_id)
        if method == "PATCH":
            return 200, ads_characters.update_character(character_id, body if isinstance(body, dict) else {})
        if method == "DELETE":
            return 200, {"deleted": character_id, "ok": ads_characters.remove_character(character_id)}
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)

    sub = parts[1]
    if sub == "default" and method == "POST":
        return 200, ads_characters.set_default(character_id)
    if sub == "duplicate" and method == "POST":
        return 201, ads_characters.duplicate_character(character_id, _body(body, "name") or "")
    if sub == "archive" and method == "POST":
        return 200, ads_characters.archive_character(character_id, bool(_body(body, "archived", True)))
    if sub == "references":
        if method == "POST":
            return 201, ads_characters.add_reference(
                character_id,
                _body(body, "media_id"),
                _body(body, "view") or "sheet",
                _body(body, "label") or "",
            )
        if method == "DELETE" and len(parts) >= 3:
            return 200, {"removed": parts[2],
                         "ok": ads_characters.remove_reference(character_id, parts[2])}
    raise AdsApiError("Unknown character route.", "not_found", 404)


# ---------------------------------------------------------------------------
# Products + craft
# ---------------------------------------------------------------------------
def _route_products(head, method, parts, query, body):
    if head == "craft" and not parts:
        if method == "POST":
            if _body(body, "all"):
                return 202, ads_products.craft_all()
            product_id = _body(body, "product_id")
            if not product_id:
                raise AdsApiError("product_id or all:true is required.", "missing_target")
            return 202, ads_products.craft_product(product_id)
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)

    if not parts:
        if method == "GET":
            products = ads_products.list_products(
                status=_query_first(query, "status"),
                query=_query_first(query, "q"),
            )
            return 200, {"products": products, "count": len(products),
                         "queue": ads_products.queue_status()}
        if method == "POST":
            return 201, ads_products.add_links(body if isinstance(body, dict) else {})
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)

    product_id = parts[0]
    if len(parts) == 1:
        if method == "GET":
            return 200, ads_products.get_product(product_id)
        if method == "PATCH":
            patch = body if isinstance(body, dict) else {}
            return 200, _patch_product(product_id, patch)
        if method == "DELETE":
            return 200, {"deleted": product_id, "ok": ads_products.remove_product(product_id)}
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)

    sub = parts[1]
    if sub == "craft" and method == "POST":
        return 202, ads_products.craft_product(product_id)
    if sub == "manual" and method == "POST":
        return 200, ads_products.set_manual_product(product_id, body if isinstance(body, dict) else {})
    raise AdsApiError("Unknown product route.", "not_found", 404)


def _patch_product(product_id, patch):
    """Per-product overrides: Subject Mode + Character."""
    from . import ads_characters
    with_lock = ads_products._lock
    with with_lock:
        store = ads_products._read_store()
        record = ads_products._get_locked(store, product_id)
        if not record:
            raise ads_products.ProductError("Unknown product: %s" % product_id, "product_not_found", 404)
        if "subject_mode_override" in patch:
            mode = patch.get("subject_mode_override")
            if mode not in (None,) + ads_characters.SUBJECT_MODES:
                raise ads_characters.CharacterError(
                    "subject_mode_override must be faceless or character.", "invalid_subject_mode")
            record["subject_mode_override"] = mode
        if "character_id_override" in patch:
            value = patch.get("character_id_override")
            record["character_id_override"] = str(value)[:40] if value else None
        record["updated_iso"] = ads_products._iso_now()
        store["updated_iso"] = record["updated_iso"]
        ads_products._write_store(store)
        return ads_products._public(dict(record))


# ---------------------------------------------------------------------------
# Recommendations
# ---------------------------------------------------------------------------
def _route_references(method, parts, query, body):
    if not parts:
        if method == "GET":
            refs = ads_references.list_references()
            return 200, {"references": refs, "count": len(refs)}
        if method == "POST":
            return 201, ads_references.create_reference(body if isinstance(body, dict) else {})
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)
    ref_id = parts[0]
    if len(parts) == 1:
        if method == "GET":
            return 200, ads_references.get_reference(ref_id)
        if method == "DELETE":
            return 200, {"deleted": ref_id, "ok": ads_references.delete_reference(ref_id)}
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)
    if parts[1] == "feedback" and method == "POST":
        return 200, ads_references.record_feedback(
            ref_id,
            _body(body, "verdict"),
            _body(body, "note"),
            _body(body, "recommendation_id"),
        )
    if parts[1] == "audio" and method == "POST":
        return 200, ads_references.set_audio_mode(ref_id, _body(body, "audio_mode"))
    if parts[1] == "reanalyze" and method == "POST":
        # Upgrade a structural-only analysis to a visual motion timeline
        # (bounded keyframes + vision). Runs in the background; poll the
        # reference back to "ready".
        return 202, ads_references.reanalyze_motion(ref_id)
    raise AdsApiError("Unknown reference route.", "not_found", 404)


def _route_recommendations(method, parts, query, body):
    if not parts:
        if method == "GET":
            recs = ads_recommendations.list_recommendations(
                include_archived=_query_first(query, "include_archived") in ("1", "true"),
                query=_query_first(query, "q"),
            )
            return 200, {"recommendations": recs, "count": len(recs)}
        raise AdsApiError("Recommendations are created by the craft pipeline.", "method_not_allowed", 405)

    rec_id = parts[0]
    if len(parts) == 1:
        if method == "GET":
            return 200, ads_recommendations.get_recommendation(rec_id)
        if method == "PATCH":
            return 200, ads_recommendations.edit_brief(rec_id, body if isinstance(body, dict) else {})
        if method == "DELETE":
            return 200, {"deleted": rec_id, "ok": ads_recommendations.remove(rec_id)}
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)

    sub = parts[1]
    if sub == "style" and method == "POST":
        return 200, ads_recommendations.change_style(rec_id, _body(body, "style_id"))
    if sub == "duration" and method == "POST":
        return 200, ads_recommendations.set_duration(rec_id, _body(body, "duration_seconds"))
    if sub == "creative-mode" and method == "POST":
        return 200, ads_recommendations.set_creative_mode(rec_id, _body(body, "mode"))
    if sub == "subject-mode" and method == "POST":
        return 200, ads_recommendations.change_subject_mode(
            rec_id, _body(body, "mode"), _body(body, "character_id"))
    if sub == "preferred-image" and method == "POST":
        return 200, ads_recommendations.select_preferred_image(rec_id, _body(body, "media_id"))
    if sub == "seo-title" and method == "POST":
        # SEO intelligence: recreate a short, informative, search-friendly
        # title from the product data (AI first, honest offline fallback).
        return 200, ads_seo.suggest(ads_recommendations.get_recommendation(rec_id))
    if sub == "title" and method == "POST":
        return 200, ads_recommendations.set_title(rec_id, _body(body, "title"))
    if sub == "reference" and method == "POST":
        return 200, ads_recommendations.set_reference(rec_id, body if isinstance(body, dict) else {})
    if sub == "regenerate-images" and method == "POST":
        return 202, ads_recommendations.regenerate_images(rec_id, _body(body, "variations"))
    if sub == "duplicate" and method == "POST":
        return 201, ads_recommendations.duplicate(rec_id)
    if sub == "archive" and method == "POST":
        return 200, ads_recommendations.archive(rec_id, bool(_body(body, "archived", True)))
    if sub == "drive" and method == "POST":
        rec = ads_recommendations.get_recommendation(rec_id)
        result = ads_drive.organize_product(rec)
        try:
            ads_recommendations.record_drive_sync(rec_id, result)
        except Exception:
            pass
        return 200, result
    if sub == "production-progress" and method == "GET":
        return 200, ads_recommendations.production_progress(rec_id)
    if sub == "production-cancel" and method == "POST":
        return 200, ads_recommendations.cancel_production(rec_id)
    if sub == "production":
        if method == "GET":
            # The production review screen payload (nothing runs).
            return 200, ads_recommendations.build_production_payload(rec_id)
        if method == "POST":
            result = ads_recommendations.start_production(
                rec_id,
                confirmed=bool(_body(body, "confirmed")),
                overrides=_body(body, "overrides") or {},
            )
            return 201, result
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)
    raise AdsApiError("Unknown recommendation route.", "not_found", 404)


# ---------------------------------------------------------------------------
# MOTION DNA — reference-video reconstruction workflow
# ---------------------------------------------------------------------------
def _route_motion(head, method, parts, query, body):
    if head == "motion-skills":
        if method != "GET":
            raise AdsApiError("Method not allowed.", "method_not_allowed", 405)
        skills = ads_motion_dna.list_skills()
        return 200, {"skills": skills, "count": len(skills)}

    if not parts:
        if method == "GET":
            projects = ads_motion_dna.list_projects()
            return 200, {"projects": projects, "count": len(projects)}
        if method == "POST":
            return 201, ads_motion_dna.create_project(body if isinstance(body, dict) else {})
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)

    project_id = parts[0]
    sub = parts[1] if len(parts) > 1 else None

    if sub is None:
        if method == "GET":
            return 200, ads_motion_dna.get_project(project_id)
        if method == "PATCH":
            return 200, ads_motion_dna.set_name(project_id, _body(body, "name"))
        if method == "DELETE":
            ads_motion_dna.delete_project(project_id)
            return 200, {"ok": True}
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)

    # -- workflow stages (each validates its own preconditions) -------------
    if sub == "analyze" and method == "POST":
        return 202, ads_motion_dna.analyze(project_id)
    if sub == "import" and method == "POST":
        # Seed the deconstruction from the recommendation's already-selected
        # Format Library reference (no re-attach, no second vision pass).
        return 200, ads_motion_dna.import_reference_analysis(
            project_id, _body(body, "reference_id"))
    if sub == "mapping" and method == "POST":
        return 200, ads_motion_dna.set_mapping(project_id, body if isinstance(body, dict) else {})
    if sub == "translate" and method == "POST":
        return 200, ads_motion_dna.translate(project_id)
    if sub == "compile" and method == "POST":
        updated = ads_motion_dna.compile_package(project_id)
        return 200, {"project": updated,
                     "package": updated.get("package"),
                     "guardrails": updated.get("guardrails"),
                     "pending_approvals": updated.get("pending_approvals")}
    if sub == "package" and method == "GET":
        project = ads_motion_dna.get_project(project_id)
        return 200, {"package": project.get("package"),
                     "guardrails": project.get("guardrails"),
                     "pending_approvals": project.get("pending_approvals")}
    if sub == "approvals":
        if method == "POST":
            return 200, ads_motion_dna.resolve_approval(
                project_id, _body(body, "kind"),
                _body(body, "decision"), _body(body, "note"))
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)
    if sub == "production":
        if method == "GET":
            # The production review payload (nothing runs).
            return 200, ads_motion_dna.build_production_payload(project_id)
        if method == "POST":
            result = ads_motion_dna.start_production(
                project_id, confirmed=bool(_body(body, "confirmed")))
            return 201, result
        raise AdsApiError("Method not allowed.", "method_not_allowed", 405)
    if sub == "evaluate" and method == "POST":
        return 200, ads_motion_dna.evaluate(project_id)
    if sub == "improve" and method == "POST":
        return 200, ads_motion_dna.apply_improvement(
            project_id, _body(body, "note"))
    if sub == "versions":
        if method == "POST":
            return 200, ads_motion_dna.validate_version(
                project_id, _body(body, "version"), _body(body, "verdict"),
                _body(body, "note"))
        project = ads_motion_dna.get_project(project_id)
        return 200, {"versions": project.get("versions") or []}
    if sub == "revert" and method == "POST":
        return 200, ads_motion_dna.revert_version(
            project_id, _body(body, "version", 1))
    if sub == "feedback" and method == "POST":
        return 200, ads_motion_dna.record_feedback(
            project_id, _body(body, "verdict"), _body(body, "note"),
            _body(body, "render_media_id"))
    raise AdsApiError("Unknown MOTION DNA route.", "not_found", 404)
