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


def _create_youtube_topic_for_recommendation(
    channel_id,
    recommendation,
    *,
    style_skill_id=None,
    video_format="longform",
    duration_min=None,
    duration_sec=None,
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
        eff_duration_min = duration_min or publishing.get("default_duration_min") or 12
        eff_duration_sec = duration_sec or publishing.get("shorts_duration_sec") or 60
        eff_thumb_mode = thumbnail_mode or publishing.get("thumbnail_mode") or "strategist_style"
        extra_topics = []
        try:
            if requested_format == "both":
                long_topic = _create_youtube_topic_for_recommendation(
                    channel_id,
                    recommendation,
                    style_skill_id=style_skill_id,
                    video_format="longform",
                    duration_min=eff_duration_min,
                    thumbnail_mode=eff_thumb_mode,
                )
                short_topic = _create_youtube_topic_for_recommendation(
                    channel_id,
                    recommendation,
                    style_skill_id=style_skill_id,
                    video_format="shorts",
                    duration_sec=eff_duration_sec,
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
                    style_skill_id=style_skill_id,
                    video_format="shorts",
                    duration_sec=eff_duration_sec,
                    thumbnail_mode=eff_thumb_mode,
                    force=True,
                )
                extra_topics = [topic]
            else:
                topic = _create_youtube_topic_for_recommendation(
                    channel_id,
                    recommendation,
                    style_skill_id=style_skill_id,
                    video_format="longform",
                    duration_min=eff_duration_min,
                    thumbnail_mode=eff_thumb_mode,
                )
                extra_topics = [topic]
        except youtube_topics.TopicError as exc:
            cosmos_store.mark_draft_error(recommendation_id, exc.message)
            error = common.CosmosError(exc.code, exc.message, exc.status)
            error.recommendation_id = recommendation_id
            raise error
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
            recommendation_id, "reject", preset_id=preset, note=note)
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
            recommendation_id, "refine", preset_id=preset, note=instruction)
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
        template_id=recommendation.get("template_id"),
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
