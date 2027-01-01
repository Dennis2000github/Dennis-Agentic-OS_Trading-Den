"""Recommendation review and backlog routing for COSMOS.

Three explicit owner operations:

* **draft**  — insert into the correct backlog (Ads Product Backlog or the
  existing YouTube Topic Backlog). Idempotent per recommendation.
* **reject** — keep the recommendation in history, never insert it.
* **refine** — run the same agent/division again with the recommendation as
  focus; the refined result becomes a new card linked to the original.

Affiliate validation is a separate operation. Discovery never validates an
affiliate relationship, and this module never contacts a provider: it records
what the owner explicitly confirmed (or that confirmation is still pending).
"""

from __future__ import annotations

import json

from . import ads_backlog
from . import cosmos_common as common
from . import cosmos_engine
from . import cosmos_feedback
from . import cosmos_store
from . import youtube_channels
from . import youtube_topics


def _provenance_note(recommendation):
    sources = recommendation.get("sources") or []
    source_text = "; ".join(
        source.get("url") or source.get("label") or ""
        for source in sources[:6]
        if source.get("url") or source.get("label")
    ) or "none supplied"
    note = (
        "COSMOS %(agent)s · %(division)s · execution %(execution)s · recommendation %(recommendation)s · template %(template)s\n"
        "Reason: %(reason)s\nSources: %(sources)s"
        % {
            "agent": str(recommendation.get("agent_id") or "").upper(),
            "division": recommendation.get("division"),
            "execution": recommendation.get("execution_id"),
            "recommendation": recommendation.get("id"),
            "template": recommendation.get("template_id"),
            "reason": (recommendation.get("payload") or {}).get("reason")
            or recommendation.get("summary")
            or "",
            "sources": source_text,
        }
    )
    return note[:2000]


def _channel_for(recommendation):
    snapshot = recommendation.get("config_snapshot") or {}
    channel_id = snapshot.get("channel_id") or (snapshot.get("channel") or {}).get("id")
    if channel_id:
        return youtube_channels.get_channel(channel_id)["id"]
    return youtube_channels.active_channel()["id"]


def _style_label(style_skill_id):
    """Display label for a video-style skill id (falls back to the id)."""
    if not style_skill_id:
        return None
    try:
        from . import cosmos_video_templates

        template = cosmos_video_templates.get_template(style_skill_id, include_skill_md=False)
        return template.get("title") or template.get("video_style") or template.get("name") or style_skill_id
    except Exception:
        return style_skill_id


def _clean_recommendation_style(value):
    try:
        return youtube_topics._clean_style_skill(value)
    except youtube_topics.TopicError as exc:
        raise common.CosmosError(exc.code, exc.message, 400)


def _resolve_style_skill_id(recommendation, explicit=None):
    """Effective video style for drafting a recommended topic.

    Explicit choice wins; otherwise the topic keeps its stored style; legacy
    cards without one follow the active global Video Style config.
    """
    if explicit is not None and str(explicit).strip():
        return _clean_recommendation_style(explicit)
    allowed = youtube_topics._style_skill_ids()
    stored = recommendation.get("style_skill_id")
    if stored and stored in allowed:
        return stored
    try:
        from . import cosmos_config

        active = cosmos_config.config_public().get("active_youtube_template_id")
    except Exception:
        active = None
    if active and active in allowed:
        return active
    return None


def set_recommendation_style(recommendation_id, style_skill_id):
    """Owner picks the video style for one active recommended topic."""
    recommendation = cosmos_store.get_recommendation(recommendation_id)
    if recommendation.get("division") != "youtube":
        raise common.CosmosError("wrong_division", "Video style applies to YouTube recommended topics only.", 400)
    if recommendation.get("status") != "proposed" or recommendation.get("archived"):
        raise common.CosmosError(
            "recommendation_not_editable",
            "Only active recommended topics can change their video style.",
            409,
        )
    if not str(style_skill_id or "").strip():
        raise common.CosmosError("style_required", "Choose a video style.", 400)
    cleaned = _clean_recommendation_style(style_skill_id)
    return cosmos_store.set_recommendation_style(
        recommendation_id, cleaned, style_label=_style_label(cleaned),
    )


def set_recommendation_duration(recommendation_id, duration_min=None, duration_sec=None):
    """Owner picks the duration for one active recommended topic.

    Mirrors the global Duration preset: a shorts preset (``duration_sec``)
    or a longform preset (``duration_min``) — exactly one axis is stored so
    the card always shows one honest selection.
    """
    recommendation = cosmos_store.get_recommendation(recommendation_id)
    if recommendation.get("division") != "youtube":
        raise common.CosmosError("wrong_division", "Duration applies to YouTube recommended topics only.", 400)
    if recommendation.get("status") != "proposed" or recommendation.get("archived"):
        raise common.CosmosError(
            "recommendation_not_editable",
            "Only active recommended topics can change their duration.",
            409,
        )
    try:
        mins = int(duration_min) if duration_min not in (None, "") else None
    except (TypeError, ValueError):
        raise common.CosmosError("invalid_duration", "Longform duration must be a whole number of minutes.", 400)
    try:
        secs = int(duration_sec) if duration_sec not in (None, "") else None
    except (TypeError, ValueError):
        raise common.CosmosError("invalid_duration", "Shorts duration must be a whole number of seconds.", 400)
    if mins:
        secs = None
    if mins and not 1 <= mins <= 120:
        raise common.CosmosError("invalid_duration", "Longform duration must be between 1 and 120 minutes.", 400)
    if secs and not 5 <= secs <= 180:
        raise common.CosmosError("invalid_duration", "Shorts duration must be between 5 and 180 seconds.", 400)
    if not mins and not secs:
        raise common.CosmosError("duration_required", "Choose a duration for this topic.", 400)
    return cosmos_store.set_recommendation_duration(recommendation_id, duration_min=mins, duration_sec=secs)


def _create_youtube_topic_for_recommendation(
    channel_id,
    recommendation,
    *,
    style_skill_id=None,
    video_format="longform",
    duration_min=None,
    duration_sec=None,
    aspect_ratio=None,
    thumbnail_mode=None,
    parent_topic_id=None,
    force=False,
):
    payload = recommendation.get("payload") or {}
    intent = payload.get("search_intent") or "informational"
    if intent not in youtube_topics.SEARCH_INTENTS:
        intent = "informational"
    relevance = payload.get("commercial_relevance") or "unknown"
    if relevance not in youtube_topics.COMMERCIAL_RELEVANCE:
        relevance = "unknown"
    base_title = payload.get("title") or recommendation.get("title") or "Untitled topic"
    is_shorts = video_format == "shorts"
    title = base_title
    if is_shorts and "(short" not in base_title.lower():
        title = ("%s (Short)" % base_title[:150]).strip()
    topic_payload = {
        "title": title,
        "angle": payload.get("description") or payload.get("reason") or "",
        "audience_question": payload.get("audience_question") or "",
        "pillar": payload.get("pillar") or "",
        "priority": "P2",
        "search_intent": intent,
        "commercial_relevance": relevance,
        # Video style chosen on the suggestion card at draft time; None
        # inherits the active editorial profile's default style.
        "style_skill_id": style_skill_id,
        "format": "shorts" if is_shorts else "longform",
        "target_duration_min": None if is_shorts else duration_min,
        "target_duration_sec": duration_sec if is_shorts else None,
        "aspect_ratio": aspect_ratio or ("9:16" if is_shorts else "16:9"),
        "parent_topic_id": parent_topic_id,
        "thumbnail_mode": thumbnail_mode,
        # Discovery creates this before the topic enters the backlog. Carry it
        # forward so script generation can reuse the already-created image.
        "thumbnail_strategy": payload.get("thumbnail_strategy"),
        "notes": _provenance_note(recommendation),
    }
    return youtube_topics.create_topic(channel_id, topic_payload, force=force)


def draft(
    recommendation_id,
    style_skill_id=None,
    *,
    format=None,
    duration_min=None,
    duration_sec=None,
    aspect_ratio=None,
    thumbnail_mode=None,
):
    recommendation = cosmos_store.get_recommendation(recommendation_id)
    if recommendation.get("status") == "rejected":
        raise common.CosmosError("recommendation_rejected", "Rejected recommendations cannot be drafted.", 409)
    division = recommendation.get("division")
    requested_format = str(format or "longform").strip().lower()
    if division == "youtube" and requested_format not in ("longform", "shorts", "both"):
        raise common.CosmosError("invalid_format", "format must be longform, shorts, or both.", 400)
    if recommendation.get("status") == "drafted" and recommendation.get("destination"):
        return {
            "recommendation": recommendation,
            "destination": recommendation["destination"],
            "already_drafted": True,
        }
    if division == "youtube":
        package = recommendation.get("payload") or {}
        if package.get("thumbnail_status") != "generated" or not package.get("image_url"):
            raise common.CosmosError(
                "thumbnail_required",
                "This topic cannot be selected until its thumbnail is generated.",
                409,
            )
    if division == "ads":
        try:
            product = ads_backlog.create_from_recommendation(recommendation)
        except ads_backlog.BacklogError as exc:
            cosmos_store.mark_draft_error(recommendation_id, exc.message)
            error = common.CosmosError(exc.code, exc.message, exc.status)
            error.recommendation_id = recommendation_id
            raise error
        destination_type = "ads_product"
        destination_id = product["id"]
        destination = {"type": destination_type, "id": destination_id, "product": product}
        extra_topics = []
    else:
        channel_id = _channel_for(recommendation)
        channel = youtube_channels.get_channel(channel_id)
        publishing = channel.get("publishing") or {}
        # Duration priority: the draft modal's explicit value, then the
        # topic's own stored duration (per-card config), then the active
        # global publishing default.
        eff_duration_min = duration_min or recommendation.get("target_duration_min") \
            or publishing.get("default_duration_min") or 12
        eff_duration_sec = duration_sec or recommendation.get("target_duration_sec") \
            or publishing.get("shorts_duration_sec") or 60
        eff_aspect = aspect_ratio or publishing.get("aspect_ratio") or ("9:16" if requested_format == "shorts" else "16:9")
        if eff_aspect not in ("16:9", "9:16", "1:1", "4:5"):
            raise common.CosmosError("invalid_aspect_ratio", "Aspect ratio must be 16:9, 9:16, 1:1, or 4:5.", 400)
        eff_thumb_mode = thumbnail_mode or publishing.get("thumbnail_mode") or "strategist_style"
        effective_style = _resolve_style_skill_id(recommendation, style_skill_id)
        extra_topics = []
        try:
            if requested_format == "both":
                long_topic = _create_youtube_topic_for_recommendation(
                    channel_id,
                    recommendation,
                    style_skill_id=effective_style,
                    video_format="longform",
                    duration_min=eff_duration_min,
                    aspect_ratio=eff_aspect,
                    thumbnail_mode=eff_thumb_mode,
                )
                short_topic = _create_youtube_topic_for_recommendation(
                    channel_id,
                    recommendation,
                    style_skill_id=effective_style,
                    video_format="shorts",
                    duration_sec=eff_duration_sec,
                    # "Both" is intentionally two canvases: the longform
                    # topic keeps the selected/profile ratio and the extracted
                    # companion Short is always vertical.
                    aspect_ratio="9:16",
                    thumbnail_mode=eff_thumb_mode,
                    parent_topic_id=long_topic["id"],
                    force=True,
                )
                topic = long_topic
                extra_topics = [long_topic, short_topic]
            elif requested_format == "shorts":
                topic = _create_youtube_topic_for_recommendation(
                    channel_id,
                    recommendation,
                    style_skill_id=effective_style,
                    video_format="shorts",
                    duration_sec=eff_duration_sec,
                    aspect_ratio=eff_aspect,
                    thumbnail_mode=eff_thumb_mode,
                    force=True,
                )
                extra_topics = [topic]
            else:
                topic = _create_youtube_topic_for_recommendation(
                    channel_id,
                    recommendation,
                    style_skill_id=effective_style,
                    video_format="longform",
                    duration_min=eff_duration_min,
                    aspect_ratio=eff_aspect,
                    thumbnail_mode=eff_thumb_mode,
                )
                extra_topics = [topic]
        except youtube_topics.TopicError as exc:
            cosmos_store.mark_draft_error(recommendation_id, exc.message)
            error = common.CosmosError(exc.code, exc.message, exc.status)
            error.recommendation_id = recommendation_id
            raise error
        if effective_style and recommendation.get("style_skill_id") != effective_style:
            try:
                recommendation = cosmos_store.set_recommendation_style(
                    recommendation_id, effective_style, style_label=_style_label(effective_style),
                )
            except Exception:
                pass
        destination_type = "youtube_topic"
        destination_id = topic["id"]
        destination = {"type": destination_type, "id": destination_id, "topic": topic}

    updated = cosmos_store.mark_drafted(recommendation_id, destination_type, destination_id)
    result = {
        "recommendation": updated,
        "destination": {
            "type": destination_type,
            "id": destination_id,
        },
        "record": destination.get("product") or destination.get("topic"),
        "already_drafted": False,
        "format": requested_format if division == "youtube" else None,
    }
    if extra_topics:
        result["topics"] = extra_topics
    return result


def reject(recommendation_id, note=None, preset=None):
    updated = cosmos_store.mark_rejected(recommendation_id, note)
    recommendation = updated
    try:
        cosmos_feedback.record(
            recommendation.get("agent_id"), recommendation.get("division"),
            recommendation_id, "reject", preset_id=preset, note=note,
            channel_id=cosmos_store.recommendation_channel_id(recommendation))
    except common.CosmosError:
        pass  # feedback never blocks the owner's decision
    return {"recommendation": updated, "rejected": True}


def refine(recommendation_id, instruction=None, preset=None):
    recommendation = cosmos_store.get_recommendation(recommendation_id)
    if recommendation.get("status") == "rejected":
        raise common.CosmosError("recommendation_rejected", "Rejected recommendations cannot be refined.", 409)
    instruction = common.clean_text(instruction, "Refinement instruction", 2000)
    preset_label = None
    try:
        entry = cosmos_feedback.record(
            recommendation.get("agent_id"), recommendation.get("division"),
            recommendation_id, "refine", preset_id=preset, note=instruction,
            channel_id=cosmos_store.recommendation_channel_id(recommendation))
        preset_label = entry.get("preset_label")
    except common.CosmosError:
        pass  # feedback never blocks the refinement
    if preset_label:
        instruction = (instruction + "\n" if instruction else "") + "Owner selected refinement preset: " + preset_label + "."
    focus = {
        "recommendation": {
            "id": recommendation.get("id"),
            "title": recommendation.get("title"),
            "payload": recommendation.get("payload"),
            "sources": recommendation.get("sources"),
            "evidence_status": recommendation.get("evidence_status"),
        },
        "owner_instruction": instruction or "Tighten the recommendation while keeping it inside the active configuration.",
    }
    snapshot = recommendation.get("config_snapshot") or {}
    refine_template_id = recommendation.get("template_id")
    if recommendation.get("division") == "youtube":
        effective_style = _resolve_style_skill_id(recommendation)
        if effective_style:
            refine_template_id = effective_style
    task = (
        "Refine the focused recommendation below. Keep the same division and capability. "
        "Return one improved recommendation with a clearer reason, stronger configuration fit, "
        "and honest evidence. Do not create unrelated items.\n\n"
        + json.dumps(focus["recommendation"], indent=2, ensure_ascii=False)
        + "\n\nOwner refinement instruction: "
        + focus["owner_instruction"]
    )
    execution = cosmos_engine.run(
        recommendation.get("agent_id"),
        recommendation.get("division"),
        task,
        source_notes="",
        template_id=refine_template_id,
        channel_id=snapshot.get("channel_id") or (snapshot.get("channel") or {}).get("id"),
        expected_items=1,
        focus=focus,
    )
    new_ids = execution.get("recommendation_ids") or []
    if not new_ids:
        raise common.CosmosError(
            "refine_no_result",
            "The refinement run did not produce a qualified recommendation. Nothing was changed.",
            409,
        )
    refined = cosmos_store.get_recommendation(new_ids[0])
    original = cosmos_store.mark_refined(recommendation_id, refined["id"])
    return {"execution": execution, "recommendation": refined, "original": original}


def validate_affiliate(recommendation_id, payload):
    recommendation = cosmos_store.get_recommendation(recommendation_id)
    if recommendation.get("division") != "ads":
        raise common.CosmosError("wrong_division", "Affiliate validation applies to Ads recommendations only.", 400)
    data = payload if isinstance(payload, dict) else {}
    confirmed = data.get("confirmed") is True
    url = common.clean_text(data.get("url"), "Affiliate URL", 1000) or None
    program = common.clean_text(data.get("program"), "Affiliate program", 200) or None
    evidence = common.clean_text(data.get("evidence"), "Evidence", 1000) or None
    status = "requested"
    if confirmed:
        if not url or not url.lower().startswith(("http://", "https://")):
            raise common.CosmosError("affiliate_url_required", "A valid affiliate tracking URL is required to record validation.", 400)
        if not program:
            raise common.CosmosError("affiliate_program_required", "The affiliate program name is required.", 400)
        status = "validated"
    updated = cosmos_store.set_affiliate_validation(recommendation_id, {
        "status": status,
        "confirmed": confirmed,
        "url": url,
        "program": program,
        "evidence": evidence,
        "note": data.get("note"),
    })
    return {
        "recommendation": updated,
        "status": status,
        "note": (
            "Owner confirmation recorded. No external provider was contacted."
            if status == "validated"
            else "Validation requested. Add the program and tracking URL to confirm."
        ),
    }
