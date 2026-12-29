"""Editorial niche discovery from a raw owner prompt.

Owners can describe what they want to make in plain language ("I want videos
about specialty coffee brewing for busy home baristas…") and receive a
structured niche suggestion:

* niche name, profile name, tagline, description and target audience;
* editorial guidelines;
* 4–5 content pillars whose allocations sum to exactly 100;
* a repeatable long-term content cycle (12 weeks / 3 phases) with weekly
  themes, formats, process-based success signals and review checkpoints.

The suggestion is deterministic prompt analysis (no model call, no invented
analytics, no external research). The owner can review/edit it and then apply
it to an existing editorial profile or create a new one. Applying a niche only
touches the editorial profile store — the connected YouTube channel identity
and OAuth connection are never modified.
"""

from __future__ import annotations

import re

from . import cosmos_common as common
from . import youtube_channels

MAX_PROMPT_CHARS = 4000

_STOPWORDS = frozenset("""
a an the and or but if then so to of in on at for with from by about into over
after before between out against during without within along following across
behind beyond plus except up off down near around through onto inside outside
i me my we our you your he she they them it its is am are was were be been
being have has had do does did will would can could should may might must
want wanted make making create creating start starting build building grow
growing channel channels video videos content youtube tiktok instagram reels
shorts audience viewers people help helping teach teaching show showing learn
learning talk talking cover covering share sharing post posting upload
uploading niche topics topic stuff things thing best top new
""".split())

_DOMAIN_DEFS = (
    {
        "id": "finance_business",
        "label": "Money & Business",
        "short": "money and business",
        "keywords": (
            "money", "finance", "financial", "investing", "investment", "budget",
            "budgeting", "tax", "taxes", "wealth", "income", "profit", "cash",
            "cashflow", "business", "entrepreneur", "startup", "smallbusiness",
            "ecommerce", "sales", "affiliate", "freelance", "sidehustle", "bank",
            "credit", "debt", "savings", "retirement", "stock", "stocks",
        ),
        "audience": "Working adults, freelancers and small-business owners who want practical, evidence-based money decisions without hype.",
        "suffix": "practical breakdowns, templates and honest case studies for everyday decision-makers",
        "tagline": "Clear money decisions, backed by evidence",
        "guidelines": "Explain concepts in plain language. Separate verified facts, third-party claims and hypotheses. Never promise returns, profits or guaranteed income. Disclose affiliate relationships and cite only owner-supplied sources.",
        "pillars": (
            "Foundations & Money Basics",
            "Practical Step-by-Step Strategies",
            "Case Studies & Breakdowns",
            "Tools, Templates & Comparisons",
            "Myths, Mistakes & Risk Checks",
        ),
    },
    {
        "id": "technology_ai",
        "label": "Technology & AI",
        "short": "technology and AI",
        "keywords": (
            "ai", "artificial", "intelligence", "tech", "technology", "software",
            "coding", "code", "programming", "developer", "python", "javascript",
            "automation", "automate", "app", "apps", "saas", "gadget", "gadgets",
            "cybersecurity", "security", "data", "cloud", "robotics", "llm",
            "machinelearning", "hardware", "computer", "laptop", "smartphone",
        ),
        "audience": "Curious builders, professionals and beginners who want practical technology understanding without jargon or hype.",
        "suffix": "hands-on tutorials, plain-language explainers and honest tool comparisons",
        "tagline": "Technology explained through practical builds",
        "guidelines": "Test or demonstrate claims where possible. Distinguish documented specifications from assumptions. Never invent benchmarks, benchmarks results or compatibility. Keep tutorials reproducible and note prerequisites.",
        "pillars": (
            "Core Concepts Explained",
            "Hands-On Tutorials & Builds",
            "Tool Reviews & Comparisons",
            "News, Trends & Analysis",
            "Common Mistakes & Fixes",
        ),
    },
    {
        "id": "health_fitness",
        "label": "Health & Fitness",
        "short": "health and fitness",
        "keywords": (
            "fitness", "workout", "workouts", "exercise", "training", "gym",
            "health", "healthy", "nutrition", "diet", "wellness", "sleep",
            "recovery", "running", "yoga", "strength", "weight", "muscle",
        ),
        "audience": "Adults building sustainable health and fitness routines who want realistic guidance without medical guarantees.",
        "suffix": "beginner-friendly routines, habit systems and evidence-aware explainers",
        "tagline": "Sustainable routines, minus the hype",
        "guidelines": "Avoid medical claims, guaranteed outcomes and fear-based messaging. Encourage professional consultation where appropriate. Mark anecdotal experience as anecdotal and never fabricate studies or before/after results.",
        "pillars": (
            "Beginner Foundations",
            "Workouts & Daily Routines",
            "Nutrition & Recovery",
            "Myth-Busting & Safety",
            "Progress Tracking & Habits",
        ),
    },
    {
        "id": "food_cooking",
        "label": "Food & Cooking",
        "short": "food and cooking",
        "keywords": (
            "food", "cooking", "cook", "recipe", "recipes", "baking", "bake",
            "coffee", "espresso", "kitchen", "restaurant", "culinary", "chef",
            "meal", "meals", "brewing", "barista", "tea", "dessert", "bread",
        ),
        "audience": "Home cooks and food enthusiasts who want reliable, approachable techniques they can repeat in their own kitchen.",
        "suffix": "tested recipes, technique breakdowns and practical kitchen guidance",
        "tagline": "Better food through repeatable technique",
        "guidelines": "Give clear measurements, temperatures and timing. Note allergens and substitutions honestly. Do not invent origins, health benefits or restaurant facts; attribute owner-supplied sources.",
        "pillars": (
            "Simple Recipes & Formulas",
            "Techniques & Tips",
            "Ingredient Deep Dives",
            "Kitchen Gear & Comparisons",
            "Food Stories & Traditions",
        ),
    },
    {
        "id": "travel",
        "label": "Travel",
        "short": "travel",
        "keywords": (
            "travel", "destination", "destinations", "city", "itinerary",
            "vacation", "trip", "backpacking", "nomad", "flight", "hotel",
            "tourism", "roadtrip", "country", "island", "beach",
        ),
        "audience": "Independent travelers planning real trips who value practical logistics, honest costs and local context.",
        "suffix": "destination guides, itineraries and practical planning tips",
        "tagline": "Practical trips, planned with real details",
        "guidelines": "State when prices, schedules or entry rules are unverified and need checking before travel. Never invent reviews or sponsorships. Distinguish first-hand observations from researched claims.",
        "pillars": (
            "Destination Guides",
            "Itineraries & Planning",
            "Budget & Logistics",
            "Culture & Local Food",
            "Travel Gear & Tips",
        ),
    },
    {
        "id": "gaming",
        "label": "Gaming",
        "short": "gaming",
        "keywords": (
            "gaming", "game", "games", "gamer", "esports", "streamer",
            "streaming", "console", "playstation", "xbox", "nintendo", "steam",
            "minecraft", "fortnite", "rpg", "gameplay",
        ),
        "audience": "Players who want clear reviews, practical gameplay tips and thoughtful analysis of the games they play.",
        "suffix": "gameplay breakdowns, tips and honest reviews",
        "tagline": "Play smarter with clear breakdowns",
        "guidelines": "Label opinions as opinions and previews as previews. Do not invent patch notes, release dates, scores or rankings. Credit official sources and avoid spoilers without a warning.",
        "pillars": (
            "Game Reviews & First Looks",
            "Gameplay Breakdowns",
            "Tips, Builds & Guides",
            "Industry News & Analysis",
            "Community & Lore",
        ),
    },
    {
        "id": "education_science",
        "label": "Education & Science",
        "short": "science and learning",
        "keywords": (
            "science", "history", "education", "educational", "explain",
            "explained", "physics", "math", "mathematics", "biology",
            "chemistry", "psychology", "philosophy", "space", "astronomy",
            "geography", "economics", "literature", "language",
        ),
        "audience": "Curious learners and students who want clear explanations, accurate context and memorable examples.",
        "suffix": "clear explainers, deep dives and misconception checks",
        "tagline": "Complex ideas made clear",
        "guidelines": "Distinguish established consensus, contested theories and speculation. Cite owner-supplied sources only; flag anything unverified. Use analogies carefully and state their limits.",
        "pillars": (
            "Core Explanations",
            "Deep Dives & Context",
            "Common Misconceptions",
            "Visual Breakdowns & Examples",
            "Questions & Answers",
        ),
    },
    {
        "id": "home_diy",
        "label": "Home & DIY",
        "short": "home and DIY",
        "keywords": (
            "home", "diy", "decor", "decorating", "organize", "organization",
            "organizing", "cleaning", "garden", "gardening", "woodworking",
            "renovation", "furniture", "interior", "craft", "crafts",
        ),
        "audience": "Homeowners and renters who want practical, budget-aware home improvements and organization ideas.",
        "suffix": "step-by-step projects, makeovers and practical home checklists",
        "tagline": "Practical home projects, step by step",
        "guidelines": "Include safety notes and required tools. Never invent load limits, building-code compliance or product durability. Label estimates clearly and disclose affiliate links.",
        "pillars": (
            "Quick Fixes & Maintenance",
            "Step-by-Step Projects",
            "Product Comparisons",
            "Space Makeovers",
            "Seasonal Checklists",
        ),
    },
    {
        "id": "beauty_fashion",
        "label": "Beauty & Fashion",
        "short": "beauty and fashion",
        "keywords": (
            "beauty", "skincare", "skin", "makeup", "fashion", "style",
            "styling", "outfit", "outfits", "hair", "haircare", "cosmetics",
            "wardrobe", "clothing", "apparel",
        ),
        "audience": "Style-conscious viewers who want honest product guidance, wearable ideas and clear technique tutorials.",
        "suffix": "routines, honest reviews and wearable styling guidance",
        "tagline": "Everyday style, tested honestly",
        "guidelines": "Avoid guaranteed beauty or body outcomes and unverified before/after claims. Mark sponsored items and affiliate relationships. Be explicit about skin types and patch-test cautions.",
        "pillars": (
            "Everyday Routines",
            "Product Reviews & Comparisons",
            "Technique Tutorials",
            "Trends & Seasonal Looks",
            "Ingredient & Material Deep Dives",
        ),
    },
    {
        "id": "marketing_creator",
        "label": "Marketing & Creator Growth",
        "short": "marketing and creator growth",
        "keywords": (
            "marketing", "seo", "socialmedia", "social", "contentmarketing",
            "brand", "branding", "copywriting", "creator", "creators",
            "audience", "growth", "funnel", "advertising", "ads", "newsletter",
        ),
        "audience": "Creators, marketers and small teams who want repeatable content systems and honest growth lessons.",
        "suffix": "playbooks, experiments and practical content systems",
        "tagline": "Content systems that compound",
        "guidelines": "Never guarantee reach, conversions or revenue. Separate tested lessons from hypotheses, disclose sample limits, and never invent platform statistics or case-study results.",
        "pillars": (
            "Strategy Fundamentals",
            "Platform Playbooks",
            "Case Studies & Teardowns",
            "Tools & Workflows",
            "Experiments & Lessons",
        ),
    },
    {
        "id": "generic",
        "label": "General Interest",
        "short": "practical guides",
        "keywords": (),
        "audience": "Viewers who want practical, well-structured explanations and useful takeaways they can act on.",
        "suffix": "practical guides, clear breakdowns and useful examples",
        "tagline": "Useful ideas, clearly explained",
        "guidelines": "Use only owner-supplied facts or clearly labelled examples. Mark unknown facts UNVERIFIED. Never fabricate statistics, quotes, links or citations. Keep claims proportional to the evidence.",
        "pillars": (
            "Foundations & Core Ideas",
            "Practical How-To Guides",
            "Deep Dives & Context",
            "Tools, Examples & Comparisons",
            "Myths, Mistakes & FAQ",
        ),
    },
)

_LEAD_PATTERNS = (
    re.compile(r"^\s*(i\s+(really\s+)?)?(want|would\s+like|plan|hope|need)\s+(to\s+)?(make|create|start|build|grow|run|launch)?\s*(a\s+|an\s+|my\s+)?(youtube\s+)?(channel|videos?|content|series)?\s*(about|on|around|focused\s+on|covering|for|that\s+covers|to\s+teach)?\s*", re.I),
    re.compile(r"^\s*(make|create|start|build|launch)\s+(a\s+|an\s+|my\s+)?(youtube\s+)?(channel|videos?|content|series)\s*(about|on|around|covering|for)?\s*", re.I),
    re.compile(r"^\s*(channel|videos?|content|niche)\s+(about|on|around|for)\s+", re.I),
)
_FOR_AUDIENCE_RE = re.compile(r"\bfor\s+([a-z0-9][a-z0-9 ,\-\+/&]{2,70})", re.I)

_SPLIT_RE = re.compile(r"[^a-z0-9]+")


def _tokens(text):
    return [token for token in _SPLIT_RE.split(str(text or "").lower()) if token]


def _detect_domain(prompt):
    low = " %s " % " ".join(_tokens(prompt))
    best = _DOMAIN_DEFS[-1]
    best_score = 0
    for domain in _DOMAIN_DEFS:
        score = 0
        for keyword in domain["keywords"]:
            if (" %s " % keyword) in low:
                score += 1
        if score > best_score:
            best = domain
            best_score = score
    return best, best_score


def _keywords(prompt):
    seen = []
    for token in _tokens(prompt):
        if len(token) < 3 or token in _STOPWORDS or token.isdigit():
            continue
        if token not in seen:
            seen.append(token)
    return seen


def _extract_topic(prompt, domain, domain_score):
    text = " ".join(str(prompt or "").strip().split())
    first = re.split(r"[\n.!?;]+", text)[0].strip()
    topic = first
    for pattern in _LEAD_PATTERNS:
        updated = pattern.sub("", topic).strip(" ,:-—-")
        if updated:
            topic = updated
        if len(updated) < len(first) and updated:
            break
    topic = re.sub(r"^(a|an|the)\s+", "", topic, flags=re.I).strip(" ,:-—-")
    if not topic or len(_tokens(topic)) == 0:
        topic = domain["label"]
    words = topic.split()
    if len(words) > 10:
        topic = " ".join(words[:10])
    topic = topic[:90].rstrip(" ,:-—-")
    topic = topic[:1].upper() + topic[1:] if topic else domain["label"]
    if domain_score == 0 and len(topic.split()) <= 2:
        topic = "%s (%s)" % (topic, domain["label"])
    return topic


def _pillars(topic, domain):
    labels = list(domain["pillars"])
    if domain["id"] != "generic":
        first = topic[:42].strip()
        if first and first.lower() not in labels[0].lower():
            labels[0] = "%s Foundations" % first
    allocations = (35, 25, 18, 12, 10)
    pillars = []
    for index, (label, allocation) in enumerate(zip(labels, allocations), start=1):
        pillars.append({
            "id": "pillar_%d" % index,
            "label": label[:80],
            "allocation": allocation,
        })
    return pillars


def _content_cycles(topic, domain, pillars):
    short_topic = topic[:56]
    labels = [pillar["label"] for pillar in pillars]
    phases = [
        {
            "id": "phase_1_foundation",
            "name": "Phase 1 — Foundation & trust",
            "weeks": [1, 2, 3, 4],
            "focus": "Establish the promise, publish practical fundamentals and prove the channel is useful.",
            "weekly_themes": [
                "Week 1 — Why %s matters + one quick win" % short_topic,
                "Week 2 — %s: starter step-by-step guide" % labels[1],
                "Week 3 — %s: evidence-backed explainer" % labels[2],
                "Week 4 — %s: common mistakes and fixes" % labels[4],
            ],
            "formats": [
                "1 long-form flagship video per week",
                "2 short-form cutdowns per week",
            ],
            "success_signals": [
                "Every script passes SCRIBE final validation",
                "Every factual claim carries an evidence status",
                "Viewer questions are logged for the next phase",
            ],
        },
        {
            "id": "phase_2_depth",
            "name": "Phase 2 — Depth & authority",
            "weeks": [5, 6, 7, 8],
            "focus": "Go deeper with practical demonstrations, comparisons and transparent examples from the owner's niche.",
            "weekly_themes": [
                "Week 5 — %s: full walkthrough" % labels[0],
                "Week 6 — %s: comparison and decision guide" % labels[3],
                "Week 7 — %s: real example breakdown" % labels[1],
                "Week 8 — %s: myth-busting with evidence labels" % labels[4],
            ],
            "formats": [
                "1 long-form deep dive per week",
                "1 comparison or case-breakdown video",
                "2 short-form clips answering one question each",
            ],
            "success_signals": [
                "Series covers every pillar at least once",
                "Disclosures and compliance review completed before publishing",
                "Mid-cycle review completed at week 6 using real analytics only",
            ],
        },
        {
            "id": "phase_3_momentum",
            "name": "Phase 3 — Momentum & iteration",
            "weeks": [9, 10, 11, 12],
            "focus": "Strengthen the winning formats, answer audience questions and plan the next cycle from measured evidence.",
            "weekly_themes": [
                "Week 9 — %s: advanced practical tips" % labels[2],
                "Week 10 — %s: audience questions answered" % labels[4],
                "Week 11 — %s: tools and workflow showcase" % labels[3],
                "Week 12 — Cycle recap, lessons learned and next-cycle plan",
            ],
            "formats": [
                "1 flagship video per week",
                "1 experiment or behind-the-scenes format",
                "2 repurposed short-form clips per week",
            ],
            "success_signals": [
                "Week 12 retro completed with actual measured results",
                "Next 12-week cycle drafted with updated themes",
                "Top audience questions turned into backlog topics",
            ],
        },
    ]
    return {
        "version": 1,
        "name": "12-week %s content cycle" % domain["short"],
        "duration_weeks": 12,
        "repeatable": True,
        "cadence": {
            "videos_per_week": 3,
            "schedule": ["mon", "wed", "fri"],
            "short_form_cutdowns_per_week": 2,
        },
        "objective": "Build a consistent, evidence-led %s series that covers every content pillar." % short_topic,
        "phases": phases,
        "review_checkpoints": [
            {"week": 6, "name": "Mid-cycle review", "action": "Review real retention and audience questions; adjust formats only from measured evidence."},
            {"week": 12, "name": "Cycle review", "action": "Retro with actual analytics, retire weak formats and draft the next 12-week cycle."},
        ],
        "review": {
            "cadence": "week 6 and week 12",
            "metrics_to_review": ["retention", "click-through rate", "comments and questions", "production time per video"],
            "decision_rule": "Use measured analytics when available; never estimate or fabricate performance numbers.",
        },
        "repurposing": [
            "Cut 2 short-form clips from every long-form video",
            "Turn recurring audience questions into next-cycle topics",
        ],
    }


def _clean_bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off", ""):
        return False
    return default


def suggest(prompt, channel_id=None):
    """Return a structured niche suggestion derived from a raw prompt."""
    if prompt is None or not str(prompt).strip():
        raise common.CosmosError("prompt_required", "Describe the niche you want in a sentence or two.", 400)
    text = common.clean_text(prompt, "Niche prompt", MAX_PROMPT_CHARS)
    if len(text) < 4:
        raise common.CosmosError("prompt_required", "Describe the niche you want in a sentence or two.", 400)
    domain, score = _detect_domain(text)
    topic = _extract_topic(text, domain, score)
    pillars = _pillars(topic, domain)
    audience_match = _FOR_AUDIENCE_RE.search(text)
    audience = domain["audience"]
    if audience_match:
        extra = audience_match.group(1).strip(" ,.-")
        if extra and len(extra) >= 3 and extra.lower() not in audience.lower():
            audience = "%s Especially suited to %s." % (audience, extra[:160])
    suffix = domain["suffix"]
    if len(topic.split()) >= 4:
        content_niche = topic[:140]
    else:
        content_niche = ("%s — %s" % (topic, suffix))[:140]
    profile_name = topic[:80].strip() or domain["label"]
    if len(profile_name) < 4:
        profile_name = "%s %s" % (profile_name, "Studio")
    # Short, human-profile text: the description adds editorial direction,
    # never a niche repeat; the guidelines are three crisp editable rules.
    description = (
        "Practical %s videos on a repeatable 12-week cycle: one flagship per "
        "week, honest evidence labels, short-form cutdowns, review points at "
        "weeks 6 and 12." % domain["short"]
    )[:220]
    guidelines = (
        "1. Evidence first: mark unverified facts UNVERIFIED; never invent statistics or links. "
        "2. One clear takeaway per video, plain language, no hype. "
        "3. Disclose affiliate relationships; follow the 12-week cycle review points."
    )[:320]
    cycle = _content_cycles(topic, domain, pillars)
    extracted = _keywords(text)[:12]
    result = {
        "ok": True,
        "source": "deterministic_prompt_analysis",
        "prompt": text,
        "channel_id": (str(channel_id).strip() if channel_id else None),
        "domain": {"id": domain["id"], "label": domain["label"]},
        "keywords": extracted,
        "suggested_profile_name": profile_name[:120],
        "content_niche": content_niche,
        "target_audience": audience[:500],
        "tagline": (("%s — %s" % (topic[:120], domain["tagline"])) if len(topic) > 12 else domain["tagline"])[:200],
        "description": description,
        "editorial_guidelines": guidelines,
        "content_pillars": pillars,
        "content_cycle": cycle,
        "assumptions": [
            "Niche, audience and pillars are inferred from the raw prompt without external research or fabricated analytics.",
            "Content pillars are proposed allocations that the owner may edit before saving.",
        ],
        "notes": (
            "Review and edit this suggestion before applying it. Applying only changes "
            "the selected editorial profile; the connected YouTube channel and OAuth "
            "connection stay unchanged."
        ),
        "connected_channel_untouched": True,
    }
    return result


def _clean_pillars_for_apply(value):
    if not isinstance(value, list) or not value:
        raise common.CosmosError("invalid_suggestion", "content_pillars must be a non-empty list.", 400)
    if len(value) > 8:
        raise common.CosmosError("invalid_suggestion", "At most 8 content pillars are allowed.", 400)
    rows = []
    for index, pillar in enumerate(value, start=1):
        if not isinstance(pillar, dict):
            raise common.CosmosError("invalid_suggestion", "Each content pillar must be an object.", 400)
        label = common.clean_text(pillar.get("label"), "Pillar label", 80, required=True)
        try:
            allocation = int(pillar.get("allocation") or 0)
        except (TypeError, ValueError):
            allocation = 0
        rows.append({
            "id": common.clean_text(pillar.get("id"), "Pillar id", 60) or "pillar_%d" % index,
            "label": label,
            "allocation": max(0, min(100, allocation)),
        })
    total = sum(row["allocation"] for row in rows)
    if total <= 0:
        base = 100 // len(rows)
        for row in rows:
            row["allocation"] = base
        rows[0]["allocation"] += 100 - base * len(rows)
    elif total != 100:
        scaled = [max(0, int(round(row["allocation"] * 100.0 / total))) for row in rows]
        diff = 100 - sum(scaled)
        scaled[0] += diff
        for row, allocation in zip(rows, scaled):
            row["allocation"] = max(0, min(100, allocation))
        # Guard against clamping disturbing the sum.
        diff = 100 - sum(row["allocation"] for row in rows)
        rows[0]["allocation"] = max(0, min(100, rows[0]["allocation"] + diff))
    return rows


def _normalize_for_apply(suggestion, prompt):
    if not isinstance(suggestion, dict):
        suggestion = {}
    fallback = suggest(prompt) if prompt else {}
    data = dict(fallback)
    data.update({key: value for key, value in suggestion.items() if value not in (None, "", [], {})})
    name = common.clean_text(data.get("suggested_profile_name") or data.get("name"), "Profile name", 120, required=True)
    niche = common.clean_text(data.get("content_niche"), "Content niche", 300, required=True)
    audience = common.clean_text(data.get("target_audience"), "Target audience", 500)
    tagline = common.clean_text(data.get("tagline"), "Tagline", 200)
    description = common.clean_text(data.get("description"), "Description", 2000)
    guidelines = common.clean_text(data.get("editorial_guidelines"), "Editorial guidelines", 4000)
    pillars = _clean_pillars_for_apply(data.get("content_pillars"))
    try:
        cycle = youtube_channels.clean_content_cycle(data.get("content_cycle") or {})
    except youtube_channels.ChannelError as exc:
        raise common.CosmosError(exc.code, exc.message, exc.status)
    if not cycle:
        raise common.CosmosError("invalid_suggestion", "content_cycle must include a long-term content cycle.", 400)
    return {
        "suggested_profile_name": name,
        "content_niche": niche,
        "target_audience": audience,
        "tagline": tagline,
        "description": description,
        "editorial_guidelines": guidelines,
        "content_pillars": pillars,
        "content_cycle": cycle,
        "source": data.get("source") or "owner_supplied_suggestion",
        "connected_channel_untouched": True,
    }


def apply(body):
    """Create or update an editorial profile from a niche suggestion/prompt.

    The connected YouTube channel (identity, OAuth connection, saved channel
    directory) is never touched. When ``activate`` is true this sets the
    active editorial profile via ``cosmos_config.set_active_channel`` so every
    COSMOS intelligence and Studio backlog reads the same niche.
    """
    if not isinstance(body, dict):
        raise common.CosmosError("invalid_request", "Payload must be a JSON object.", 400)
    prompt = common.clean_text(body.get("prompt"), "Niche prompt", MAX_PROMPT_CHARS)
    suggestion = body.get("suggestion")
    if not prompt and not isinstance(suggestion, dict):
        raise common.CosmosError("prompt_required", "Provide a prompt or a suggestion.", 400)
    if not isinstance(suggestion, dict) or not suggestion:
        suggestion = suggest(prompt, channel_id=body.get("channel_id"))
    normalized = _normalize_for_apply(suggestion, prompt)
    profile_name = common.clean_text(body.get("profile_name") or body.get("name"), "Profile name", 120)
    create_profile = _clean_bool(body.get("create_profile"))
    if create_profile and not profile_name:
        # The channel profile name is the channel's identity and must not be
        # the content niche. The owner names it explicitly.
        raise common.CosmosError(
            "profile_name_required",
            "Name the channel profile yourself (e.g. 'The Business Money "
            "Blueprint') — the profile name is the channel identity, not the "
            "content niche.",
            400,
        )
    name = profile_name or normalized["suggested_profile_name"]
    channel_id = common.clean_text(body.get("channel_id") or body.get("profile_id"), "Profile", 80)
    activate = body.get("activate", True)
    activate = True if activate is None else _clean_bool(activate)
    patch = {
        "name": name,
        "content_niche": normalized["content_niche"],
        "target_audience": normalized["target_audience"],
        "tagline": normalized["tagline"],
        "description": normalized["description"],
        "editorial_guidelines": normalized["editorial_guidelines"],
        "content_pillars": normalized["content_pillars"],
        "content_cycle": normalized["content_cycle"],
    }
    mode = "update"
    # Updating an existing profile keeps its name unless the owner explicitly
    # supplies a new one; the suggestion's profile name only applies to creates.
    if mode == "update" and not profile_name:
        patch.pop("name", None)
    try:
        if create_profile:
            channel = youtube_channels.create_channel(patch)
            mode = "create"
        else:
            if not channel_id:
                try:
                    channel_id = youtube_channels.active_channel()["id"]
                except Exception:
                    raise common.CosmosError("channel_required", "No editorial profile is available to update.", 400)
            channel = youtube_channels.update_channel(channel_id, patch)
    except youtube_channels.ChannelError as exc:
        raise common.CosmosError(exc.code, exc.message, exc.status)
    activated = False
    if activate:
        from . import cosmos_config

        cosmos_config.set_active_channel(channel["id"])
        activated = True
    fresh = youtube_channels.get_channel(channel["id"])
    return {
        "ok": True,
        "mode": mode,
        "activated": activated,
        "channel": fresh,
        "profile": fresh,
        "suggestion_applied": normalized,
        "connected_channel_untouched": True,
        "note": "Editorial profile changed only. The connected YouTube channel is unchanged.",
    }
