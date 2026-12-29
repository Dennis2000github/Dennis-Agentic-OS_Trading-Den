"""Drafted-topic script projects with ChatGPT, Claude, Grok or SCRIBE.

GENESIS exposes drafted YouTube topics from the Topic Backlog. This module
turns one drafted topic into a complete pre-production package in a single
server-side step:

* creates (or reuses) a YouTube Studio project record for the topic script;
* asks the selected provider to write the full script and three thumbnail
  concepts following the ``youtube-thumbnail-strategist`` skill;
* persists the script, attaches it to the topic and Studio project, and
  advances the topic to ``scripted`` so GENESIS can queue it for production.

Provider calls go through ``studio_llm.complete`` using explicit ``agent_id``
and ``model_id`` overrides, so a failing or unavailable provider reports the
real error and never falls back to fabricated output. The thumbnail strategist
produces concepts (headline, visual idea, background, attention strategy,
image prompt and rubric score) — actual thumbnail images are not generated
here and concepts are marked ``concept_only`` honestly.

The additive ``scribe`` provider (Phase 10) runs SCRIBE's full 16-stage
workflow through the central free-first framework router instead of a single
completion, then maps the validated stage artifacts onto the same JSON
contract. The ChatGPT/Claude/Grok providers and their routes are unchanged.
"""

from __future__ import annotations

import json
import os
import re

from . import studio_llm
from . import studio_workspaces
from . import youtube_channels as channels
from . import youtube_common as common
from . import youtube_scripts as scripts
from . import youtube_topics as topics

# Provider for drafted-topic script generation. The direct ChatGPT/Claude/Grok
# pinned paid providers were replaced (owner decision): generation now runs
# SCRIBE's 16-stage workflow through the central FREE-FIRST framework router,
# which automatically switches between free models when one hits its limit.
# Any free or paid model can still be pinned explicitly via the existing
# Agent/Model dropdown (per-division selection).
PROVIDERS = (
    {
        "id": "scribe",
        "label": "SCRIBE — Free-first auto",
        "vendor": "DENNIS SCRIBE",
        "agent_id": "opencode",
        "model": "",
        "model_prefixes": (),
        "kind": "workflow",
        "default": True,
        "description": (
            "16-stage SCRIBE workflow (brief intake through final validation) on "
            "the free-first framework router: free models first, automatic switch "
            "when one hits its limit, and never a silent paid fallback."
        ),
    },
)
_PROVIDER_MAP = {provider["id"]: provider for provider in PROVIDERS}

THUMBNAIL_SKILL = "youtube-thumbnail-strategist"
THUMBNAIL_CONCEPT_COUNT = 3
MAX_METADATA_CHARS = 9_000


class ScriptProjectError(scripts.ScriptError):
    pass


def providers():
    """Public provider catalog for the GENESIS script-project picker."""
    return [
        {
            "id": provider["id"],
            "label": provider["label"],
            "vendor": provider["vendor"],
            "agent_id": provider["agent_id"],
            "model": provider["model"],
            "kind": provider.get("kind") or "direct",
            "description": provider["description"],
        }
        for provider in PROVIDERS
    ]


def resolve_provider(provider_id, model_override=None):
    provider_id = str(provider_id or "").strip().lower() or "scribe"
    if provider_id not in _PROVIDER_MAP:
        raise ScriptProjectError(
            "invalid_provider",
            "Script generation runs on the SCRIBE free-first router. Legacy "
            "providers (chatgpt/claude/grok) were replaced; pin any model via "
            "the Agent/Model dropdown instead.",
            400,
        )
    provider = dict(_PROVIDER_MAP[provider_id])
    prefixes = tuple(prefix.lower() for prefix in provider.pop("model_prefixes"))
    if model_override:
        model = common.clean_text(model_override, "Model", 120)
        # Workflow providers (SCRIBE) delegate model choice to the central
        # router, so any explicit model id is accepted as a pin.
        if model and prefixes and not any(model.lower().startswith(prefix) for prefix in prefixes):
            raise ScriptProjectError(
                "invalid_provider_model",
                "%s cannot use model '%s'. Choose a model from that provider."
                % (provider["label"], model),
                400,
            )
        if model:
            provider["model"] = model
    return provider


# ---------------------------------------------------------------------------
# Prompt + response normalization
# ---------------------------------------------------------------------------
_THUMBNAIL_INSTRUCTIONS = """THUMBNAIL STRATEGIST (skill: youtube-thumbnail-strategist)
Apply the skill rules to this topic and include packaging in the SAME JSON object:
- thumbnail_concepts: an array of exactly THREE distinct, curiosity-driven concepts.
  Each concept object MUST contain:
    headline (short on-thumbnail text, under 6 words, accurate, not a repeat of the full title),
    main_image_idea (one unmistakable focal subject/action/expression),
    background (setting, lighting, contrast, atmosphere, color direction),
    attention_strategy (curiosity gap, emotional trigger, why it stands out),
    image_prompt (detailed 16:9 landscape prompt for 1280x720: subject, composition,
      camera angle, lighting, environment, color palette, visual hierarchy and clear
      space for the headline; no clutter or extra objects),
    rationale (why this concept fits the title and audience),
    score (object with instant_comprehension 0-25, curiosity 0-25,
      hierarchy_readability 0-20, differentiation 0-15, title_alignment 0-15,
      weaknesses string)
- thumbnail_notes: short string. No competitor thumbnail references were supplied,
  so mark competitive analysis as unavailable instead of inventing competitors.
Rules: communicate one idea in under a second; strong contrast and hierarchy; avoid
misleading visual claims or clickbait that the script does not deliver; scores are
design heuristics, never predicted CTR. Never claim an image file was generated."""


def _build_plan(channel, topic, target_duration_min=None):
    payload = {
        "topic_id": topic["id"],
        "subject": topic.get("title"),
        "angle": topic.get("angle"),
        "pillar": topic.get("pillar"),
        "audience_question": topic.get("audience_question"),
    }
    if target_duration_min is not None:
        payload["target_duration_min"] = target_duration_min
    plan = scripts.build_generation_prompt(channel["id"], payload)
    messages = [dict(message) for message in plan["messages"]]
    user_extra = [
        "Channel content niche: %s" % (channel.get("content_niche") or "unspecified"),
        "Channel target audience: %s" % (channel.get("target_audience") or "unspecified"),
    ]
    if channel.get("editorial_guidelines"):
        user_extra.append("Editorial guidelines: %s" % channel.get("editorial_guidelines"))
    user_extra.append(_THUMBNAIL_INSTRUCTIONS)
    user_extra.append(
        "The JSON response must therefore include BOTH the script keys already listed "
        "and the keys thumbnail_concepts (exactly 3 objects) and thumbnail_notes."
    )
    messages[-1]["content"] = (messages[-1].get("content") or "").rstrip() + "\n\n" + "\n".join(user_extra)
    plan["messages"] = messages
    return plan


def _bounded_int(value, maximum):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0
    if number != number:  # NaN
        return 0
    return int(round(max(0.0, min(float(maximum), number))))


def _clean_score(raw):
    raw = raw if isinstance(raw, dict) else {}
    instant = _bounded_int(raw.get("instant_comprehension"), 25)
    curiosity = _bounded_int(raw.get("curiosity"), 25)
    hierarchy = _bounded_int(raw.get("hierarchy_readability"), 20)
    differentiation = _bounded_int(raw.get("differentiation"), 15)
    alignment = _bounded_int(raw.get("title_alignment"), 15)
    weaknesses = common.clean_text(
        raw.get("weaknesses") or raw.get("weakness") or "Not provided by the model.",
        "Thumbnail score weaknesses",
        160,
    )
    return {
        "instant_comprehension": instant,
        "curiosity": curiosity,
        "hierarchy_readability": hierarchy,
        "differentiation": differentiation,
        "title_alignment": alignment,
        "total": instant + curiosity + hierarchy + differentiation + alignment,
        "max_total": 100,
        "weaknesses": weaknesses,
    }


def _clean_concept(raw, index):
    if not isinstance(raw, dict):
        raise ScriptProjectError(
            "generation_format",
            "Thumbnail concept %d from the model was not an object, so nothing was saved." % (index + 1),
        )
    fields = (
        ("headline", ("headline", "headline_text"), "Thumbnail headline", 60),
        ("main_image_idea", ("main_image_idea", "main_image"), "Thumbnail main image idea", 260),
        ("background", ("background", "background_idea"), "Thumbnail background", 260),
        ("attention_strategy", ("attention_strategy", "attention"), "Thumbnail attention strategy", 340),
        ("image_prompt", ("image_prompt", "image_generation_prompt"), "Thumbnail image prompt", 720),
    )
    concept = {"id": "thc_%d" % (index + 1)}
    for target, aliases, label, limit in fields:
        value = None
        for alias in aliases:
            if raw.get(alias) not in (None, ""):
                value = raw.get(alias)
                break
        cleaned = common.clean_text(value, label, limit, required=True)
        concept[target] = cleaned
    concept["rationale"] = common.clean_text(raw.get("rationale"), "Thumbnail rationale", 220)
    concept["score"] = _clean_score(raw.get("score"))
    concept["image_asset_id"] = None
    concept["image_status"] = "concept_only"
    concept["approved"] = False
    return concept


def _clean_thumbnail_strategy(data, provider):
    raw = data.get("thumbnail_concepts")
    if raw is None:
        nested = data.get("thumbnail_strategy")
        if isinstance(nested, dict):
            raw = nested.get("concepts")
    if not isinstance(raw, list) or len(raw) < THUMBNAIL_CONCEPT_COUNT:
        found = len(raw) if isinstance(raw, list) else 0
        raise ScriptProjectError(
            "generation_format",
            "The model returned %d thumbnail concept(s); the youtube-thumbnail-strategist "
            "requires %d. Nothing was saved." % (found, THUMBNAIL_CONCEPT_COUNT),
        )
    concepts = [
        _clean_concept(raw[index], index) for index in range(THUMBNAIL_CONCEPT_COUNT)
    ]
    notes = common.clean_text(
        data.get("thumbnail_notes") or data.get("thumbnail_strategy_notes"),
        "Thumbnail notes",
        400,
    ) or "No competitor thumbnail data was supplied; concepts use niche conventions only."
    strategy = {
        "version": 1,
        "skill": THUMBNAIL_SKILL,
        "generated_iso": common.iso(),
        "provider": {
            "id": provider["id"],
            "label": provider["label"],
            "vendor": provider.get("vendor"),
            "model": provider["model"],
        },
        "concepts": concepts,
        "selected_concept_id": None,
        "approval_status": "pending",
        "competitive_analysis": "unavailable",
        "notes": notes,
        "scoring_note": "Scores are design heuristics on a 100-point rubric, not predicted YouTube CTR.",
    }
    if len(json.dumps(strategy)) > MAX_METADATA_CHARS:
        raise ScriptProjectError(
            "generation_format",
            "The thumbnail strategy response was too large to store safely. Nothing was saved.",
        )
    return strategy


# ---------------------------------------------------------------------------
# Studio project file
# ---------------------------------------------------------------------------
def _project_metadata(topic, channel_id, provider, strategy, script=None):
    metadata = {
        "source": "genesis_draft",
        "script_project": True,
        "topic_id": topic["id"],
        "channel_id": channel_id,
        "created_via": "cosmos_genesis",
        "provider": {
            "id": provider["id"],
            "label": provider["label"],
            "vendor": provider.get("vendor"),
            "agent_id": provider["agent_id"],
            "model": provider["model"],
        },
        "thumbnail_strategy": strategy,
    }
    if script:
        metadata["script"] = {
            "id": script.get("id"),
            "title": script.get("title"),
            "status": script.get("status"),
            "version": script.get("version"),
            "word_count": script.get("word_count"),
            "est_duration_sec": script.get("est_duration_sec"),
            "sections": len(script.get("sections") or []),
        }
    return metadata


def _existing_project(topic):
    project_id = topic.get("project_id")
    if not project_id:
        return None
    try:
        project = studio_workspaces.get_project("youtube", project_id)
    except Exception:
        return None
    if project.get("archived") or project.get("deleted_at"):
        return None
    return project


def _prepare_project(topic, channel_id, provider, strategy):
    """Create or reuse the YouTube Studio project record for this script.

    Returns ``(project, created, previous)`` where ``previous`` snapshots a
    reused project so a failed script save can restore it untouched.
    """
    existing = _existing_project(topic)
    metadata = _project_metadata(topic, channel_id, provider, strategy)
    if existing:
        previous = {
            "metadata": dict(existing.get("metadata") or {}),
            "stage": existing.get("stage"),
            "status": existing.get("status"),
        }
        merged = dict(existing.get("metadata") or {})
        merged.update(metadata)
        patch = {"metadata": merged}
        if existing.get("stage") in ("research", "script"):
            patch["stage"] = "script"
        if existing.get("status") == "draft":
            patch["status"] = "in_progress"
        project = studio_workspaces.update_project("youtube", existing["id"], patch)
        return project, False, previous
    payload = {
        "title": common.clean_text(topic.get("title"), "Title", 160, required=True),
        "description": common.clean_text(topic.get("angle"), "Description", 4000)
        or "Topic script project generated from a drafted YouTube topic.",
        "content_pillar": common.clean_text(topic.get("pillar"), "Content pillar", 80),
        "status": "in_progress",
        "stage": "script",
        "channel_id": channel_id,
        "topic_id": topic["id"],
        "tags": ["script-project", provider["id"]],
        "metadata": metadata,
    }
    project = studio_workspaces.create_project("youtube", payload)
    return project, True, None


# ---------------------------------------------------------------------------
# SCRIBE workflow provider (additive, Phase 10)
# ---------------------------------------------------------------------------
def _artifact_section(text, heading):
    """Extract the body of one ``# <heading>`` section from an artifact.

    Heading level is 1-4 (`#`..`####`) — models vary the markdown depth, and
    the content, not the heading level, is what matters.
    """
    if not text:
        return ""
    pattern = re.compile(
        r"^#{1,4}\s+%s\s*$\n(.*?)(?=^#{1,4}\s+|\Z)" % re.escape(heading),
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    match = pattern.search(text)
    return match.group(1).strip() if match else ""


def _scribe_artifact(run, stage_id):
    for state in run.get("stages") or []:
        if state.get("stage_id") == stage_id:
            path = state.get("artifact_path")
            if state.get("artifact"):
                return str(state["artifact"])
            if path and os.path.isfile(path):
                with open(path, "r", encoding="utf-8", errors="replace") as fh:
                    return fh.read()
    return ""


_META_SECTION_NAMES = (
    "formatted script", "narration", "visuals", "delivery notes",
    "visual", "delivery", "title", "style", "estimated duration",
    "preserved elements", "style applied", "adapted script",
    "on-screen text", "on screen text",
)

_BOLD_HEADING_RE = re.compile(r"^\*\*\s*(.+?)\s*:?\s*\*\*\s*$", re.MULTILINE)
_MD_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$", re.MULTILINE)
_TIMESTAMP_RE = re.compile(r"\[\s*\d{1,2}:\d{2}")


def _parse_script_sections(formatted_text, draft_text=""):
    """Deterministically extract narration beats from SCRIBE artifacts.

    Models vary the markdown shape (level-2/3 headings, bold beat lines,
    timestamped beats). The layered strategy never fails while a validated
    artifact exists:

    1. bold beat lines (``**[00:00] The Hook**`` + body) — the most common
       production format;
    2. markdown headings (`#`..`####`), skipping meta sections like
       "Narration"/"Visuals"/"Delivery Notes";
    3. the narrative draft artifact, parsed the same way;
    4. last resort: the whole formatted artifact as one section — the script
       content is validated, so a heading variance must not kill the package.
    """
    def beats_from_bold(text):
        matches = list(_BOLD_HEADING_RE.finditer(text or ""))
        beats = []
        for index, match in enumerate(matches):
            body = text[match.end():(
                matches[index + 1].start() if index + 1 < len(matches) else len(text))]
            body = body.strip().lstrip("-").strip()
            heading = match.group(1).strip()
            if not body:
                continue
            # Skip metadata lines like **Title:** value captured with inline text.
            if len(heading) > 120:
                continue
            beats.append({"heading": heading[:120], "narration": body[:40_000]})
        return beats

    def beats_from_markdown(text):
        matches = list(_MD_HEADING_RE.finditer(text or ""))
        beats = []
        for index, match in enumerate(matches):
            body = text[match.end():(
                matches[index + 1].start() if index + 1 < len(matches) else len(text))]
            heading = match.group(2).strip()
            body = body.strip()
            if not body or not heading:
                continue
            if heading.lower().strip(": ") in _META_SECTION_NAMES:
                continue
            beats.append({"heading": heading[:120], "narration": body[:40_000]})
        return beats

    for source in (formatted_text or "", draft_text or ""):
        if not source.strip():
            continue
        beats = beats_from_bold(source)
        # Bold beats win when they look like timestamped script beats.
        if len(beats) >= 2 and sum(1 for b in beats if _TIMESTAMP_RE.search(b["heading"])) >= max(1, len(beats) // 2):
            return beats
        if not beats:
            beats = beats_from_markdown(source)
        if beats:
            return beats
    if formatted_text and formatted_text.strip():
        return [{"heading": "Full Script", "narration": formatted_text.strip()[:40_000]}]
    return []


def _parse_claims(text):
    """Parse VERIFIED/UNVERIFIED claim lines from the fact_check artifact."""
    claims = []
    for line in (text or "").splitlines():
        stripped = line.strip().lstrip("-*| ").strip()
        if not stripped:
            continue
        upper = stripped.upper()
        if "VERIFIED" not in upper and "HYPOTHESIS" not in upper:
            continue
        claim = stripped[:300]
        if "HYPOTHESIS" in upper:
            label = "HYPOTHESIS"
        elif "UNVERIFIED" in upper:
            label = "UNVERIFIED"
        else:
            label = "VERIFIED"
        claims.append({"claim": claim, "source_label": label})
        if len(claims) >= 12:
            break
    return claims


def _generate_thumbnail_image(concept, topic, channel):
    """Render one approved thumbnail concept as a real 1280x720 image.

    Free-first image chain, mirroring the video/text routers: the stored
    Gemini image model (free key) → Pollinations (keyless) → Hugging Face
    (free token). Every engine failure is recorded; the concept is marked
    ``generated`` with its engine, or stays ``concept_only`` with the real
    errors when all engines fail. Nothing is invented.
    """
    from . import studio_free

    prompt = common.clean_text(concept.get("image_prompt"), "Thumbnail prompt", 720, required=True)
    parts = [
        "YouTube thumbnail, 16:9, bold readable composition, high contrast, one focal subject,",
        "clear space for headline text. Headline idea: %s." % (concept.get("headline") or ""),
        "Visual: %s" % prompt,
        "Background: %s" % (concept.get("background") or ""),
    ]
    if channel.get("default_visual_style"):
        parts.append("Channel visual style: %s" % channel["default_visual_style"])
    full_prompt = " ".join(part for part in parts if part and part.strip())

    attempts = []
    data = None
    content_type = None
    engine = None

    def _try(engine_id, runner):
        nonlocal data, content_type, engine
        result = runner()
        data, content_type = result
        engine = engine_id

    if studio_free.google_available():
        try:
            _try("gemini_image", lambda: studio_free.gemini_image(full_prompt))
        except Exception as exc:
            attempts.append({"engine": "gemini_image",
                             "error": str(getattr(exc, "message", None) or exc)[:200]})
    if data is None:
        try:
            def _pollinations():
                url = studio_free.pollinations_url(full_prompt, aspect="16:9")
                return studio_free._fetch_bytes(url, studio_free._MAX_IMAGE_BYTES)
            _try("pollinations", _pollinations)
        except Exception as exc:
            attempts.append({"engine": "pollinations",
                             "error": str(getattr(exc, "message", None) or exc)[:200]})
    if data is None and studio_free.hf_available():
        try:
            _try("hf_image", lambda: studio_free.hf_image(full_prompt))
        except Exception as exc:
            attempts.append({"engine": "hf_image",
                             "error": str(getattr(exc, "message", None) or exc)[:200]})
    if data is None:
        return {
            "image_status": "concept_only",
            "image_error": "; ".join("%s: %s" % (a["engine"], a["error"]) for a in attempts)
            or "image generation failed",
        }

    stored = studio_free._store(
        data, content_type or "image/png", "thumbnail",
        "thumb_%s.png" % common.new_id("t")[-8:], None,
    )
    return {
        "image_status": "generated",
        "image_asset_id": stored.get("media_id"),
        "image_url": stored.get("url"),
        "image_engine": engine,
        "image_prompt": full_prompt[:720],
        "attempts": attempts,
    }


def _attach_generated_thumbnail(strategy, topic, channel):
    """Generate the real thumbnail image for the top-scored concept (honest)."""
    concepts = (strategy or {}).get("concepts") or []
    if not concepts:
        return strategy
    top = max(range(len(concepts)), key=lambda i: ((concepts[i].get("score") or {}).get("total") or 0))
    result = _generate_thumbnail_image(concepts[top], topic, channel)
    concepts[top].update(result)
    strategy["thumbnail_image"] = {
        "concept_id": concepts[top].get("id"),
        "status": result.get("image_status"),
        "media_id": result.get("image_asset_id"),
        "url": result.get("image_url"),
        "engine": result.get("image_engine"),
        "error": result.get("image_error"),
        "generated_iso": common.iso(),
    }
    return strategy


def _scribe_thumbnail_concepts(topic, channel, model, agent_id):
    """Router completion for thumbnail concepts (strategist skill rules).

    One repair attempt follows a malformed response — truncated or verbose
    free-model output gets a second, stricter try before the honest failure.
    """
    from . import framework_router

    base_prompt = [
        "Generate exactly three YouTube thumbnail concepts for this topic.",
        "Topic: %s" % (topic.get("title") or "untitled"),
        "Angle: %s" % (topic.get("angle") or "unspecified"),
        "Channel niche: %s" % (channel.get("content_niche") or "unspecified"),
        "Audience: %s" % (channel.get("target_audience") or "unspecified"),
        "",
        _THUMBNAIL_INSTRUCTIONS,
        "",
        "Respond with ONLY a compact JSON object (no prose, no markdown fences):",
        '{"thumbnail_concepts": [3 concept objects], "thumbnail_notes": "string"}',
        "Keep every string field under 25 words so the JSON completes within the",
        "token budget — truncation makes the whole response unusable.",
        "No competitor thumbnails were supplied; mark competitive analysis as unavailable.",
    ]
    messages = [{"role": "user", "content": "\n".join(base_prompt)}]
    result = None
    data = None
    for attempt_index in range(2):
        if attempt_index == 1:
            messages = [dict(messages[0])]
            messages[0]["content"] = (
                "Your previous response was not parsable JSON (likely truncated). "
                "Return ONLY the JSON object, shortest valid field values possible.\n\n"
                + messages[0]["content"]
            )
        result = framework_router.complete(
            task="scribe.thumbnail_concepts",
            role="scribe",
            intelligence="scribe",
            division="youtube",
            messages=messages,
            requested_model=model or None,
            requested_agent_id=agent_id or None,
            temperature=0.6,
            max_tokens=6000,
        )
        data = scripts._extract_json(result.get("content"))
        if data:
            break
    if not data:
        raise ScriptProjectError(
            "generation_format",
            "The thumbnail strategist response was not valid JSON, so nothing was saved. Preview: %s"
            % str((result or {}).get("content") or "")[:240],
        )
    return data, result


def _generate_with_scribe(topic, channel, provider, target_duration_min=None, style_skill_id=None, progress_hook=None):
    """Run the full SCRIBE workflow and map its artifacts to the script JSON."""
    from . import scribe as scribe_service

    wpm = channels.seed().get("narration_wpm") or 150
    minutes = target_duration_min or (channel.get("publishing") or {}).get("default_duration_min") or 12
    brief_lines = [
        "Write one complete long-form YouTube script.",
        "Subject: %s" % (topic.get("title") or "untitled"),
        "Content pillar: %s" % (topic.get("pillar") or "unspecified"),
        "Target narration duration: about %s minutes (%d words at %d wpm)." % (minutes, int(minutes) * int(wpm), int(wpm)),
    ]
    if topic.get("angle"):
        brief_lines.append("Educational angle: %s" % topic["angle"])
    if topic.get("audience_question"):
        brief_lines.append("Audience question to answer: %s" % topic["audience_question"])
    if channel.get("content_niche"):
        brief_lines.append("Channel content niche: %s" % channel["content_niche"])
    if channel.get("target_audience"):
        brief_lines.append("Channel target audience: %s" % channel["target_audience"])
    if channel.get("editorial_guidelines"):
        brief_lines.append("Editorial guidelines: %s" % channel["editorial_guidelines"])
    brief_lines.append(
        "Owner-supplied sources only: no invented statistics, links or citations. "
        "Mark every unverified fact UNVERIFIED and include the fact-check table."
    )

    run = scribe_service.create_run({
        "mode": "youtube",
        "title": topic.get("title") or "SCRIBE script project",
        "brief": "\n".join(brief_lines),
        "intelligence": "scribe",
        "model": provider.get("model") or None,
        "agent_id": provider.get("agent_id") or None,
        # Topic ↔ video style sync: the topic's chosen style wins; the
        # editorial profile's style is the fallback. The skill guides the
        # style_adaptation stage.
        "style_skill_id": style_skill_id or channel.get("style_template_id") or None,
    })
    outcome = scribe_service.run_workflow(
        run["id"], body={"stop_on_error": True}, progress_hook=progress_hook)
    fresh = outcome["run"]
    if fresh.get("status") != "completed":
        raise ScriptProjectError(
            "scribe_incomplete",
            "The SCRIBE workflow did not complete (status '%s')."
            % fresh.get("status"),
        )
    stage_model = next(
        (state.get("model") for state in fresh.get("stages") or [] if state.get("model")),
        provider.get("model") or None,
    )

    hook_text = _artifact_section(_scribe_artifact(fresh, "hook_writing"), "Selected Hook")
    formatted = _scribe_artifact(fresh, "script_formatting")
    draft_artifact = _scribe_artifact(fresh, "narrative_draft")
    platform_text = _scribe_artifact(fresh, "platform_optimization")
    fact_text = _scribe_artifact(fresh, "fact_check")
    compliance_text = _scribe_artifact(fresh, "compliance_review")

    sections = _parse_script_sections(formatted, draft_artifact)
    if not sections:
        raise ScriptProjectError(
            "scribe_parse_failed",
            "The SCRIBE formatted script artifact had no parsable sections.",
        )

    data = {
        "title": topic.get("title"),
        "alt_titles": [
            row.strip("-*0123456789. ")[:160]
            for row in _artifact_section(platform_text, "Title Options").splitlines()
            if row.strip() and len(sections) >= 0
        ][:3],
        "thumbnail_concept": None,
        "thumbnail_text": None,
        "hook": hook_text[:1200] or None,
        "sections": sections,
        "citations": [],
        "description": _artifact_section(platform_text, "Description")[:5000] or None,
        "chapters": _artifact_section(platform_text, "Cutdowns or Chapters")[:2000] or None,
        "fact_check_claims": _parse_claims(fact_text),
        "disclaimer": _artifact_section(compliance_text, "Disclosures")[:2000] or None,
    }

    strategy_data, strategy_result = _scribe_thumbnail_concepts(
        topic, channel, stage_model, provider.get("agent_id")
    )
    data["thumbnail_concepts"] = strategy_data.get("thumbnail_concepts")
    data["thumbnail_notes"] = strategy_data.get("thumbnail_notes")

    generation = {
        "provider": "scribe",
        "provider_label": provider["label"],
        "vendor": provider.get("vendor"),
        "agent_id": strategy_result.get("agent_id") or provider.get("agent_id"),
        "model": strategy_result.get("model") or stage_model,
        "usage": strategy_result.get("usage") or {},
        "generated_iso": common.iso(),
        "parsed": True,
        "scribe_run_id": fresh["id"],
        "workflow": "scribe_16_stage_free_first",
        "stages_completed": sum(1 for s in fresh.get("stages") or [] if s.get("status") == "completed"),
        "style_skill_id": style_skill_id or channel.get("style_template_id") or None,
    }
    plan = {
        "topic_id": topic["id"],
        "subject": topic.get("title"),
        "angle": topic.get("angle"),
        "pillar": topic.get("pillar"),
        "audience_question": topic.get("audience_question"),
        "duration": minutes,
        # The workflow used its own SCRIBE stage prompts, not a single plan
        # message; kept for the shared generation_payload normalization.
        "messages": [],
    }
    return data, generation, plan


def _refresh_project(project_id, topic, channel_id, provider, strategy, script):
    try:
        current = studio_workspaces.get_project("youtube", project_id)
        merged = dict(current.get("metadata") or {})
    except Exception:
        merged = {}
    merged.update(_project_metadata(topic, channel_id, provider, strategy, script=script))
    return studio_workspaces.update_project("youtube", project_id, {"metadata": merged})


# ---------------------------------------------------------------------------
# Main workflow
# ---------------------------------------------------------------------------
def generate_script_project(
    topic_id,
    provider_id,
    *,
    channel_id=None,
    model=None,
    target_duration_min=None,
    style_skill_id=None,
    progress_hook=None,
):
    if channel_id:
        channel = channels.get_channel(channel_id)
    else:
        channel = channels.active_channel()
        channel_id = channel["id"]
    topic = topics.get_topic(channel["id"], topic_id)
    if topic.get("archived"):
        raise ScriptProjectError("topic_archived", "Archived topics cannot create script projects.", 409)
    if topic.get("script_id"):
        raise ScriptProjectError(
            "already_scripted",
            "This topic already has a linked script (%s). Refine or remove it before generating another."
            % topic.get("script_id"),
            409,
        )
    if topic.get("status") not in ("idea", "researching", "validated", "approved"):
        raise ScriptProjectError(
            "invalid_topic_status",
            "Only drafted topics can create a script project. This topic is '%s'."
            % topic.get("status"),
            409,
        )
    provider = resolve_provider(provider_id, model_override=model)
    # The topic's own chosen video style wins; the profile default is the
    # fallback (applied inside _generate_with_scribe).
    style_skill_id = style_skill_id or topic.get("style_skill_id") or None
    if provider.get("kind") == "workflow":
        data, generation, plan = _generate_with_scribe(
            topic, channel, provider, target_duration_min,
            style_skill_id=style_skill_id, progress_hook=progress_hook)
    else:
        plan = _build_plan(channel, topic, target_duration_min=target_duration_min)
        result = studio_llm.complete(
            plan["messages"],
            model_id=provider["model"],
            agent_id=provider["agent_id"],
            temperature=0.6,
        )
        data = scripts._extract_json(result.get("content"))
        if not data:
            raise ScriptProjectError(
                "generation_format",
                "The model response was not valid JSON, so nothing was saved. Preview: %s"
                % str(result.get("content") or "")[:240],
            )
        generation = {
            "provider": provider["id"],
            "provider_label": provider["label"],
            "vendor": provider.get("vendor"),
            "agent_id": provider["agent_id"],
            "model": result.get("model") or provider["model"],
            "usage": result.get("usage") or {},
            "generated_iso": common.iso(),
            "parsed": True,
        }
    strategy = _clean_thumbnail_strategy(data, provider)
    # The thumbnail strategist skill produced the concepts; render the top
    # concept as a real 1280x720 image via the free image engines (honest
    # concept_only fallback when generation fails).
    strategy = _attach_generated_thumbnail(strategy, topic, channel)
    if strategy.get("thumbnail_image"):
        generation["thumbnail_image"] = strategy["thumbnail_image"]
    project, created, previous = _prepare_project(topic, channel["id"], provider, strategy)
    try:
        script_payload = scripts.generation_payload(
            channel,
            plan,
            data,
            {
                "project_id": project["id"],
                "thumbnail_strategy": strategy,
                "generation": generation,
            },
        )
        script = scripts.create_script(
            channel["id"], script_payload, allow_unapproved_topic=True
        )
    except Exception:
        try:
            if created:
                studio_workspaces.delete_project("youtube", project["id"])
            elif previous is not None:
                studio_workspaces.update_project("youtube", project["id"], previous)
        except Exception:
            pass
        raise
    final_project = _refresh_project(
        project["id"], topic, channel["id"], provider, strategy, script
    )
    final_topic = topics.link_script_project(
        channel["id"],
        topic["id"],
        script["id"],
        project_id=final_project["id"],
        thumbnail_strategy=strategy,
    )
    return {
        "provider": provider,
        "topic": final_topic,
        "script": script,
        "project": final_project,
        "thumbnail_strategy": strategy,
    }


def topic_strategy(channel_id, topic_id):
    """Read back the persisted thumbnail strategy for a topic (if any)."""
    topic = topics.get_topic(channel_id, topic_id)
    if isinstance(topic.get("thumbnail_strategy"), dict):
        return topic["thumbnail_strategy"]
    script_id = topic.get("script_id")
    if script_id:
        try:
            script = scripts.get_script(channel_id, script_id)
        except Exception:
            script = None
        if script and isinstance(script.get("thumbnail_strategy"), dict):
            return script["thumbnail_strategy"]
    return None
