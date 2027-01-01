"""Configuration-driven domain adapters for COSMOS.

Two independent domains, one shared shape:

* **Ads** — five editable commerce templates. The effective configuration is
  the selected Ads template plus the Ads Studio workspace settings.
* **YouTube** — the selected channel configuration plus one of the sixteen
  imported video-style skill templates. The templates are projected from the
  canonical Universal Skill Registry (``cosmos_video_templates``), never
  duplicated here. Existing channels are managed by ``youtube_channels``.

Every execution stores the effective snapshot it ran with. Editing a template
changes subsequent executions only; historical records keep their snapshot.

Configuration priority (documented and enforced by the prompt builder):

1. explicit user instruction for the current task;
2. active channel / Ads configuration;
3. selected template defaults;
4. system defaults.
"""

from __future__ import annotations

import copy

from . import cosmos_common as common
from . import studio_workspaces

ADS_TEMPLATE_FIELDS = (
    "name",
    "description",
    "product_category",
    "target_market",
    "target_audience",
    "affiliate_strategy",
    "creative_style",
    "video_format",
    "language",
    "region",
)

ADS_LIST_FIELDS = (
    "product_attributes",
    "merchants",
    "marketplaces",
    "target_platforms",
    "product_restrictions",
    "product_interests",
    "creative_directions",
)

YOUTUBE_TEMPLATE_FIELDS = (
    "name",
    "description",
    "video_style",
    "format",
    "visual_approach",
    "script_direction",
)

YOUTUBE_LIST_FIELDS = (
    "structure",
    "audience_interests",
    "restrictions",
)

DEFAULT_ADS_TEMPLATES = [
    {
        "id": "womens-apparel",
        "name": "Women's Apparel",
        "description": "Fashion and apparel products for women, focused on wearable everyday and seasonal outfits.",
        "product_category": "Women's fashion and apparel",
        "target_market": "Philippines",
        "target_audience": "Women aged 18-35 who shop fashion on social commerce platforms and value affordable, wearable outfits.",
        "price_range": {"min": 200, "max": 2500, "currency": "PHP"},
        "product_attributes": ["breathable fabric", "true-to-size fit", "versatile styling", "easy care"],
        "merchants": ["Shopee", "Lazada", "TikTok Shop"],
        "marketplaces": ["Shopee", "Lazada", "TikTok Shop", "Facebook Marketplace"],
        "affiliate_strategy": "Only use affiliate links from programs the owner has explicitly joined and validated. A product listing is not an affiliate relationship.",
        "creative_style": "Warm, natural daylight; confident mirror try-on and outfit demonstration; no misleading body claims.",
        "video_format": "9:16 short-form try-on / outfit showcase",
        "target_platforms": ["TikTok", "Instagram Reels", "Facebook Reels"],
        "language": "en-PH",
        "region": "PH",
        "product_restrictions": ["No counterfeit goods", "No medical or guaranteed weight-loss claims", "No unverified celebrity endorsements"],
        "product_interests": ["Dresses", "Casual outfits", "Office wear", "Fashion accessories", "Seasonal apparel"],
        "creative_directions": ["Outfit demonstrations", "Mirror try-on", "Outfit comparisons", "Product showcases", "Fashion recommendations"],
    },
    {
        "id": "beauty-skincare",
        "name": "Beauty & Skincare",
        "description": "Skincare, makeup and personal-care products with a strong evidence and disclosure requirement.",
        "product_category": "Beauty and skincare",
        "target_market": "Philippines",
        "target_audience": "Adults aged 18-40 interested in accessible skincare routines and everyday makeup.",
        "price_range": {"min": 150, "max": 3000, "currency": "PHP"},
        "product_attributes": ["ingredient transparency", "skin-type suitability", "dermatologist-tested where documented", "local availability"],
        "merchants": ["Watsons", "Shopee", "Lazada", "TikTok Shop"],
        "marketplaces": ["Shopee", "Lazada", "TikTok Shop", "Watsons"],
        "affiliate_strategy": "Affiliate links require a validated program and an approved product. Never imply medical outcomes.",
        "creative_style": "Clean, well-lit vanity or bathroom setting; honest texture shots; no before/after manipulation.",
        "video_format": "9:16 short-form routine, texture and first-impression demo",
        "target_platforms": ["TikTok", "Instagram Reels", "YouTube Shorts"],
        "language": "en-PH",
        "region": "PH",
        "product_restrictions": ["No medical claims", "No guaranteed results", "No counterfeit or unregistered products", "No unverified before/after imagery"],
        "product_interests": ["Cleansers", "Sunscreen", "Moisturisers", "Makeup essentials", "Hair care"],
        "creative_directions": ["Routine demonstration", "Texture close-up", "Ingredient explainer", "Product comparison", "First-impression review"],
    },
    {
        "id": "electronics-gadgets",
        "name": "Electronics & Gadgets",
        "description": "Consumer electronics and practical gadgets with specification-led demonstration.",
        "product_category": "Consumer electronics and gadgets",
        "target_market": "Philippines",
        "target_audience": "Adults aged 20-45 who buy practical tech for work, travel or home use.",
        "price_range": {"min": 500, "max": 15000, "currency": "PHP"},
        "product_attributes": ["documented specifications", "warranty where available", "local compatibility", "value for money"],
        "merchants": ["Shopee", "Lazada", "Official brand stores"],
        "marketplaces": ["Shopee", "Lazada", "TikTok Shop"],
        "affiliate_strategy": "Only link to programs the owner has joined; use official product pages where possible.",
        "creative_style": "Clear desk or lifestyle demonstration; show the actual product; avoid impossible performance claims.",
        "video_format": "9:16 short-form unboxing, setup and real-use demonstration",
        "target_platforms": ["TikTok", "YouTube Shorts", "Facebook Reels"],
        "language": "en-PH",
        "region": "PH",
        "product_restrictions": ["No unverified performance claims", "No counterfeit products", "No warranty misrepresentation"],
        "product_interests": ["Phone accessories", "Audio", "Chargers and power banks", "Smart home", "Productivity gadgets"],
        "creative_directions": ["Unboxing", "Setup walkthrough", "Real-use test", "Comparison", "Value breakdown"],
    },
    {
        "id": "home-living",
        "name": "Home & Living",
        "description": "Home organisation, decor and practical living products for small spaces.",
        "product_category": "Home and living",
        "target_market": "Philippines",
        "target_audience": "Adults aged 22-45 setting up apartments, condos or family homes.",
        "price_range": {"min": 100, "max": 8000, "currency": "PHP"},
        "product_attributes": ["space efficiency", "durability", "easy assembly", "renter-friendly"],
        "merchants": ["Shopee", "Lazada", "IKEA", "TikTok Shop"],
        "marketplaces": ["Shopee", "Lazada", "TikTok Shop"],
        "affiliate_strategy": "Affiliate links require a validated program; do not imply installation services the merchant does not provide.",
        "creative_style": "Bright, lived-in home setting; before/after organisation; honest size and scale.",
        "video_format": "9:16 short-form makeover, organisation and product-in-use",
        "target_platforms": ["TikTok", "Instagram Reels", "Pinterest", "Facebook Reels"],
        "language": "en-PH",
        "region": "PH",
        "product_restrictions": ["No safety or structural claims without evidence", "No counterfeit brands"],
        "product_interests": ["Storage and organisation", "Kitchen tools", "Small-space furniture", "Decor", "Cleaning tools"],
        "creative_directions": ["Room makeover", "Organisation before/after", "Product-in-use", "Small-space solution", "Comparison"],
    },
    {
        "id": "health-lifestyle",
        "name": "Health & Lifestyle",
        "description": "Everyday wellness, fitness and lifestyle products with strict claim and disclosure controls.",
        "product_category": "Health and lifestyle",
        "target_market": "Philippines",
        "target_audience": "Adults aged 20-45 building sustainable everyday health and fitness routines.",
        "price_range": {"min": 200, "max": 6000, "currency": "PHP"},
        "product_attributes": ["ingredient or material transparency", "beginner-friendly", "local availability", "documented usage"],
        "merchants": ["Shopee", "Lazada", "Watsons", "Official brand stores"],
        "marketplaces": ["Shopee", "Lazada", "TikTok Shop", "Watsons"],
        "affiliate_strategy": "Affiliate links require a validated program. Health products may require regulatory review before promotion.",
        "creative_style": "Calm, realistic routine demonstration; no medical authority impression; no guaranteed outcomes.",
        "video_format": "9:16 short-form routine, usage demonstration and honest review",
        "target_platforms": ["TikTok", "Instagram Reels", "YouTube Shorts"],
        "language": "en-PH",
        "region": "PH",
        "product_restrictions": ["No medical advice", "No guaranteed health outcomes", "No unregistered supplements", "No fear-based claims"],
        "product_interests": ["Fitness accessories", "Hydration", "Sleep and recovery", "Meal preparation", "Everyday wellness"],
        "creative_directions": ["Routine demonstration", "Beginner walkthrough", "Honest review", "Comparison", "Habit-building story"],
    },
]

YOUTUBE_DEFAULT_TEMPLATE_ID = "video-vox-editorial-explainer"

# The five generic YouTube templates that shipped before the 16 imported
# video-style skills. Persisted configs are migrated off these ids lazily.
_LEGACY_YOUTUBE_TEMPLATE_IDS = (
    "educational-video",
    "documentary-explainer",
    "faceless-youtube",
    "entertainment-storytelling",
    "product-review",
)

_LEGACY_YOUTUBE_REMAP = {
    "educational-video": "video-all-answers-science-paradox",
    "documentary-explainer": "video-fern-3d-noir-documentary",
    "faceless-youtube": "video-vox-editorial-explainer",
    "entertainment-storytelling": "video-zelva-25d-parallax-story",
    "product-review": "video-vox-editorial-explainer",
}

# Domain metadata (format/duration) for the imported style templates. Any new
# style template added to the skill registry still projects with sensible
# defaults through _video_style_format().
_VIDEO_STYLE_FORMATS = {
    "video-vox-editorial-explainer": ("longform", 12),
    "video-fern-3d-noir-documentary": ("longform", 18),
    "video-cgp-grey-stickman-essay": ("longform", 10),
    "video-engineered-within-3d-cutaway": ("longform", 10),
    "video-mythic-shadow-puppet-theater": ("longform", 12),
    "video-ghibli-anime-cooking-asmr": ("longform", 10),
    "video-all-answers-science-paradox": ("shorts", 1),
    "video-aimkid-rubber-hose-cartoon": ("shorts", 1),
    "video-guldies-claymation-stopmotion": ("shorts", 1),
    "video-minutephysics-whiteboard-doodle": ("shorts", 1),
    "video-paint-explainer-comic-listicle": ("shorts", 2),
    "video-pixelatepast-blocky-storytime": ("shorts", 1),
    "video-rick-clips-3d-stickman": ("shorts", 1),
    "video-three-d-series-civil-physics": ("shorts", 1),
    "video-zack-d-3d-explainer": ("shorts", 1),
    "video-zelva-25d-parallax-story": ("shorts", 1),
}

_LONGFORM_STRUCTURE = [
    "Cold open hook",
    "Central question",
    "Context and evidence",
    "Main chapters",
    "Visual proof and data",
    "Synthesis",
    "Closing takeaway",
    "Next step",
]

_SHORTS_STRUCTURE = [
    "Frame-1 hook",
    "Setup",
    "Escalating visual beats",
    "Proof and turn",
    "Payoff",
    "Call to action",
]


def _video_style_format(template_id, item):
    if template_id in _VIDEO_STYLE_FORMATS:
        return _VIDEO_STYLE_FORMATS[template_id]
    haystack = " ".join([
        str(template_id or ""),
        str(item.get("title") or ""),
        str(item.get("description") or ""),
        " ".join(str(tag) for tag in (item.get("tags") or [])),
    ]).lower()
    if "short" in haystack or "reel" in haystack:
        return ("shorts", 2)
    return ("longform", 10)


def _project_youtube_template(item):
    """Project one canonical video-style skill into a YouTube config template."""
    template_id = str(item.get("id") or "").strip()
    title = str(item.get("title") or item.get("name") or template_id).strip()
    description = str(item.get("description") or "").strip()
    if not description or description in (">", ">-", ">+", "|", "|-", "|+"):
        description = "Imported video style skill pipeline for %s." % title
    fmt, duration = _video_style_format(template_id, item)
    tags = [str(tag) for tag in (item.get("tags") or []) if tag]
    style_tags = [tag for tag in tags if tag not in ("video-template", "video-style-16")]
    structure = _LONGFORM_STRUCTURE if fmt == "longform" else _SHORTS_STRUCTURE
    tag_text = ", ".join(style_tags) or "style-native visuals"
    try:
        from . import genesis_style_presets

        style_preset = genesis_style_presets.preset_for(template_id)
    except Exception:
        style_preset = None
    return {
        "id": template_id,
        "name": title,
        "description": description,
        "video_style": title,
        "format": fmt,
        "default_duration_min": duration,
        "structure": list(structure),
        "visual_approach": "Follow the imported \"%s\" skill's style bible (%s) with its deterministic, beat-driven visual pipeline and QA gates." % (title, tag_text),
        "script_direction": "Follow the \"%s\" skill's script, pacing and narration rules; pause for owner confirmation at Stage 1 and keep every claim sourced and honest." % title,
        "audience_interests": ["Style-faithful videos", "Reference-driven pacing"] + [tag.replace("-", " ") for tag in style_tags[:4]],
        "restrictions": [
            "No fabricated claims or statistics",
            "Follow the imported skill's environment and QA gates",
            "Do not render or publish without owner approval",
        ],
        "template_pack": item.get("template_pack") or "video-style-16",
        "skill_path": item.get("path") or "",
        "style_preset": style_preset,
    }


def _youtube_defaults():
    """Project the 16 video-style skill templates from the canonical registry."""
    from . import cosmos_video_templates

    listing = cosmos_video_templates.list_templates(category="video_style_template")
    rows = []
    seen = set()
    for item in listing.get("templates") or []:
        if not isinstance(item, dict):
            continue
        template_id = item.get("id")
        if not template_id or template_id in seen:
            continue
        seen.add(template_id)
        rows.append(_project_youtube_template(item))
    if not rows:
        raise common.CosmosError(
            "video_templates_unavailable",
            "No imported video style templates were found in the skill registry.",
            500,
        )
    return rows


def _default_youtube_active_id(templates):
    ids = [item.get("id") for item in templates or [] if item.get("id")]
    if YOUTUBE_DEFAULT_TEMPLATE_ID in ids:
        return YOUTUBE_DEFAULT_TEMPLATE_ID
    return ids[0] if ids else None


_TEMPLATE_FIELDS = {
    "ads": (ADS_TEMPLATE_FIELDS, ADS_LIST_FIELDS),
    "youtube": (YOUTUBE_TEMPLATE_FIELDS, YOUTUBE_LIST_FIELDS),
}


def _defaults(domain):
    if domain == "ads":
        return copy.deepcopy(DEFAULT_ADS_TEMPLATES)
    if domain == "youtube":
        return _youtube_defaults()
    raise common.CosmosError("unknown_domain", "Unknown intelligence domain.", 404)


def _validate_domain(domain):
    key = str(domain or "").strip().lower()
    if key not in common.DIVISIONS:
        raise common.CosmosError("unknown_domain", "Unknown intelligence domain.", 404)
    return key


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------
def _blank_config():
    youtube_templates = _defaults("youtube")
    return {
        "version": common.SCHEMA_VERSION,
        "ads_templates": _defaults("ads"),
        "youtube_templates": youtube_templates,
        "active_ads_template_id": DEFAULT_ADS_TEMPLATES[0]["id"],
        "active_youtube_template_id": _default_youtube_active_id(youtube_templates),
        "active_youtube_channel_id": None,
        "updated_at": common.now(),
        "updated_iso": common.iso(),
    }


def _load_config():
    data = common.read_json(common.CONFIG_FILE, {})
    if not data:
        data = _blank_config()
        common.write_json(common.CONFIG_FILE, data)
        return data
    if data.get("version") != common.SCHEMA_VERSION:
        raise common.CosmosError("config_version", "COSMOS configuration uses an unsupported version.", 500)
    changed = False
    for domain in ("ads", "youtube"):
        key = "%s_templates" % domain
        defaults = _defaults(domain)
        items = data.get(key)
        if not isinstance(items, list):
            data[key] = items = defaults
            changed = True
        else:
            if domain == "youtube":
                # Replace the five legacy generic templates with the 16
                # imported video-style skill templates (owner edits to skill
                # templates are preserved).
                filtered = [
                    item for item in items
                    if isinstance(item, dict) and item.get("id") not in _LEGACY_YOUTUBE_TEMPLATE_IDS
                ]
                if len(filtered) != len(items):
                    items = data[key] = filtered
                    changed = True
            known = {item.get("id") for item in items if isinstance(item, dict)}
            default_by_id = {
                default.get("id"): default
                for default in defaults if isinstance(default, dict) and default.get("id")
            }
            for default in defaults:
                if default["id"] not in known:
                    items.append(default)
                    known.add(default["id"])
                    changed = True
            if domain == "youtube":
                # Existing persisted style rows predate the machine-readable
                # style_preset projection; enrich them without overwriting any
                # owner-edited fields.
                for item in items:
                    if not isinstance(item, dict) or item.get("style_preset"):
                        continue
                    current_default = default_by_id.get(item.get("id"))
                    if current_default and current_default.get("style_preset"):
                        item["style_preset"] = copy.deepcopy(current_default["style_preset"])
                        changed = True
    ad_ids = _template_ids(data, "ads")
    if not ad_ids:
        data["ads_templates"] = _defaults("ads")
        ad_ids = _template_ids(data, "ads")
        changed = True
    youtube_ids = _template_ids(data, "youtube")
    if not youtube_ids:
        data["youtube_templates"] = _defaults("youtube")
        youtube_ids = _template_ids(data, "youtube")
        changed = True
    if data.get("active_ads_template_id") not in ad_ids:
        data["active_ads_template_id"] = ad_ids[0]
        changed = True
    active_youtube = data.get("active_youtube_template_id")
    if active_youtube in _LEGACY_YOUTUBE_REMAP:
        mapped = _LEGACY_YOUTUBE_REMAP[active_youtube]
        if mapped not in youtube_ids:
            mapped = YOUTUBE_DEFAULT_TEMPLATE_ID if YOUTUBE_DEFAULT_TEMPLATE_ID in youtube_ids else youtube_ids[0]
        data["active_youtube_template_id"] = mapped
        changed = True
    elif active_youtube not in youtube_ids:
        data["active_youtube_template_id"] = (
            YOUTUBE_DEFAULT_TEMPLATE_ID if YOUTUBE_DEFAULT_TEMPLATE_ID in youtube_ids else youtube_ids[0]
        )
        changed = True
    data.setdefault("active_youtube_channel_id", None)
    if changed:
        data["updated_at"] = common.now()
        data["updated_iso"] = common.iso()
        common.write_json(common.CONFIG_FILE, data)
    return data


def _template_ids(data, domain):
    items = data.get("%s_templates" % domain) or []
    return [item.get("id") for item in items if isinstance(item, dict) and item.get("id")]


def _find_template(data, domain, template_id):
    for item in data.get("%s_templates" % domain) or []:
        if item.get("id") == template_id:
            return item
    return None


def ensure_seed():
    with common.acquire():
        _load_config()


def config_public():
    with common.acquire():
        data = _load_config()
    return {
        "ads_templates": copy.deepcopy(data.get("ads_templates") or []),
        "youtube_templates": copy.deepcopy(data.get("youtube_templates") or []),
        "active_ads_template_id": data.get("active_ads_template_id"),
        "active_youtube_template_id": data.get("active_youtube_template_id"),
        "active_youtube_channel_id": data.get("active_youtube_channel_id"),
        "ads_platforms": copy.deepcopy(_load_platforms(data)),
        "updated_at": data.get("updated_at"),
        "updated_iso": data.get("updated_iso"),
    }


def list_templates(domain):
    domain = _validate_domain(domain)
    with common.acquire():
        data = _load_config()
    return copy.deepcopy(data.get("%s_templates" % domain) or [])


def get_template(domain, template_id):
    domain = _validate_domain(domain)
    with common.acquire():
        data = _load_config()
    found = _find_template(data, domain, str(template_id or ""))
    if not found:
        raise common.CosmosError("template_not_found", "Template not found.", 404)
    return copy.deepcopy(found)


def _clean_price_range(value):
    if not isinstance(value, dict):
        raise common.CosmosError("invalid_template", "price_range must be an object.")
    minimum = common.clamp_float(value.get("min"), 0, 10_000_000, 0)
    maximum = common.clamp_float(value.get("max"), 0, 10_000_000, minimum)
    if maximum < minimum:
        minimum, maximum = maximum, minimum
    currency = common.clean_text(value.get("currency"), "Currency", 8) or "PHP"
    return {"min": minimum, "max": maximum, "currency": currency}


def update_template(domain, template_id, patch):
    domain = _validate_domain(domain)
    if not isinstance(patch, dict):
        raise common.CosmosError("invalid_template", "Template payload must be a JSON object.")
    text_fields, list_fields = _TEMPLATE_FIELDS[domain]
    with common.acquire():
        data = _load_config()
        template = _find_template(data, domain, str(template_id or ""))
        if not template:
            raise common.CosmosError("template_not_found", "Template not found.", 404)
        for field in text_fields:
            if field in patch:
                limit = 120 if field == "name" else 2000
                value = common.clean_text(patch.get(field), field.replace("_", " ").title(), limit, required=field == "name")
                template[field] = value
        for field in list_fields:
            if field in patch:
                template[field] = common.clean_str_list(patch.get(field), field.replace("_", " ").title(), 30, 120)
        if "price_range" in patch:
            template["price_range"] = _clean_price_range(patch.get("price_range"))
        if "default_duration_min" in patch:
            template["default_duration_min"] = common.clamp_int(patch.get("default_duration_min"), 1, 120, 12)
        if "format" in patch:
            fmt = str(patch.get("format") or "").strip().lower()
            if fmt not in ("longform", "shorts"):
                raise common.CosmosError("invalid_template", "format must be longform or shorts.")
            template["format"] = fmt
        data["updated_at"] = common.now()
        data["updated_iso"] = common.iso()
        common.write_json(common.CONFIG_FILE, data)
    return copy.deepcopy(template)


def set_active_template(domain, template_id):
    domain = _validate_domain(domain)
    with common.acquire():
        data = _load_config()
        found = _find_template(data, domain, str(template_id or ""))
        if not found:
            raise common.CosmosError("template_not_found", "Template not found.", 404)
        data["active_%s_template_id" % domain] = found["id"]
        data["updated_at"] = common.now()
        data["updated_iso"] = common.iso()
        common.write_json(common.CONFIG_FILE, data)
    if domain == "youtube":
        channel_id = None
        # Profile ↔ video-style sync: the active editorial profile follows the
        # selected style so every generated script adapts to it automatically.
        try:
            from . import youtube_channels

            channel = _resolve_channel()
            if channel and channel.get("id"):
                channel_id = channel["id"]
                youtube_channels.update_channel(channel["id"], {"style_template_id": found["id"]})
        except Exception:
            pass  # sync is best-effort; the template switch itself succeeded
        # Global Video Style is master for the live recommendation boards:
        # every active recommended YouTube topic follows the switch so no
        # card keeps a stale per-topic style. Only the active editorial
        # profile's cards are touched; other profiles keep their own state.
        try:
            from . import cosmos_store

            if channel_id:
                style_label = found.get("video_style") or found.get("name") or found["id"]
                cosmos_store.sync_recommendation_styles(
                    "youtube", found["id"], style_label=style_label, channel_id=channel_id,
                )
        except Exception:
            pass  # sync is best-effort; recommendations also fall back on read
    return {"active_%s_template_id" % domain: found["id"]}


def set_active_channel(channel_id):
    from . import youtube_channels

    channel = youtube_channels.get_channel(channel_id)
    # Keep the Studio workspace's active editorial profile in lockstep with
    # the COSMOS config so topic/backlog APIs and recommendation snapshots
    # always resolve the same niche.
    youtube_channels.activate_channel(channel["id"])
    with common.acquire():
        data = _load_config()
        previous_channel_id = data.get("active_youtube_channel_id")
        data["active_youtube_channel_id"] = channel["id"]
        data["updated_at"] = common.now()
        data["updated_iso"] = common.iso()
        common.write_json(common.CONFIG_FILE, data)
    if previous_channel_id != channel["id"]:
        # Profile-switch synchronization: every topic follows the profile.
        # 1. The newly active profile inherits the currently selected video
        #    style, so generation under it adapts to the same style.
        # 2. Its active recommendations follow the same style and its own
        #    publishing duration defaults (other profiles are untouched).
        # 3. Its drafted topics that have no script yet are enqueued for
        #    automatic generation under this profile.
        active_template = data.get("active_youtube_template_id")
        try:
            if active_template and channel.get("style_template_id") != active_template:
                youtube_channels.update_channel(channel["id"], {"style_template_id": active_template})
        except Exception:
            pass
        try:
            from . import cosmos_store

            style_label = None
            for template in data.get("youtube_templates") or []:
                if isinstance(template, dict) and template.get("id") == active_template:
                    style_label = template.get("video_style") or template.get("name")
                    break
            if active_template:
                cosmos_store.sync_recommendation_styles(
                    "youtube", active_template, style_label=style_label, channel_id=channel["id"],
                )
            publishing = channel.get("publishing") or {}
            if publishing.get("preferred_format") == "shorts" and publishing.get("shorts_duration_sec"):
                cosmos_store.sync_recommendation_durations(
                    "youtube",
                    duration_sec=common.clamp_int(publishing.get("shorts_duration_sec"), 5, 180, 60),
                    channel_id=channel["id"],
                )
            elif publishing.get("default_duration_min"):
                cosmos_store.sync_recommendation_durations(
                    "youtube",
                    duration_min=common.clamp_int(publishing.get("default_duration_min"), 1, 120, 12),
                    channel_id=channel["id"],
                )
        except Exception:
            pass  # sync is best-effort; profile scope still filters the board
        try:
            from . import script_auto

            script_auto.enqueue_pending_for_profile(channel["id"])
        except Exception:
            pass
    return {"active_youtube_channel_id": channel["id"]}


# Fields the owner may edit on an editorial profile from COSMOS. Connected
# YouTube identity (``youtube_account``, OAuth tokens, saved channels) is
# deliberately not in this allowlist: an editorial profile's niche is stored
# independently from whichever live YouTube channel is connected.
EDITORIAL_PROFILE_FIELDS = (
    "name",
    "tagline",
    "handle",
    "description",
    "target_audience",
    "audience_age_focus",
    "language",
    "country",
    "content_niche",
    "editorial_guidelines",
    "default_voice",
    "default_visual_style",
    "narration_personality",
    "monetization_objective",
    "content_pillars",
    "content_cycle",
    "publishing",
    # Video-style sync: selecting a video style updates the active editorial
    # profile automatically so scripts adapt to the chosen style.
    "style_template_id",
)


def update_youtube_channel(channel_id, patch):
    """Update one editorial profile (niche, audience, guidelines...)."""
    from . import youtube_channels

    if not isinstance(patch, dict):
        raise common.CosmosError("invalid_channel", "Channel payload must be a JSON object.", 400)
    cleaned = {field: patch[field] for field in EDITORIAL_PROFILE_FIELDS if field in patch}
    if not cleaned:
        raise common.CosmosError(
            "invalid_channel",
            "Provide at least one editorial profile field to update.",
            400,
        )
    try:
        return youtube_channels.update_channel(channel_id, cleaned)
    except youtube_channels.common.YoutubeError as exc:
        raise common.CosmosError(exc.code, exc.message, exc.status)


SHORTS_DURATION_PRESETS_SEC = (15, 30, 45, 60)
LONGFORM_DURATION_PRESETS_MIN = (5, 8, 10, 12, 15, 20, 30)
THUMBNAIL_MODES = ("strategist_style", "strategist_channel", "disabled")


def set_youtube_production_config(payload, channel_id=None):
    """Update Andromeda's Step-1 format + production configuration."""
    if not isinstance(payload, dict):
        raise common.CosmosError("invalid_config", "Production config payload must be a JSON object.", 400)
    channel = _resolve_channel(channel_id)
    publishing = dict(channel.get("publishing") or {})
    previous_publishing = dict(publishing)
    preset = str(payload.get("duration_preset") or "").strip().lower()
    if preset:
        if preset.endswith("s") and preset[:-1].isdigit():
            sec = common.clamp_int(int(preset[:-1]), 5, 180, 60)
            publishing["shorts_duration_sec"] = sec
            publishing["preferred_format"] = "shorts"
        elif preset.endswith("m") and preset[:-1].isdigit():
            mins = common.clamp_int(int(preset[:-1]), 1, 120, 12)
            publishing["default_duration_min"] = mins
            publishing["preferred_format"] = "longform"
        else:
            raise common.CosmosError("invalid_duration", "Unsupported duration preset '%s'." % preset, 400)
    if payload.get("shorts_duration_sec") is not None:
        publishing["shorts_duration_sec"] = common.clamp_int(payload.get("shorts_duration_sec"), 5, 180, 60)
    if payload.get("default_duration_min") is not None:
        publishing["default_duration_min"] = common.clamp_int(payload.get("default_duration_min"), 1, 120, 12)
    if payload.get("preferred_format") in ("longform", "shorts"):
        publishing["preferred_format"] = payload["preferred_format"]
    if payload.get("aspect_ratio") is not None:
        aspect = str(payload.get("aspect_ratio") or "").strip()
        if aspect not in ("16:9", "9:16", "1:1", "4:5"):
            raise common.CosmosError("invalid_aspect_ratio", "Aspect ratio must be 16:9, 9:16, 1:1, or 4:5.", 400)
        publishing["aspect_ratio"] = aspect
    if payload.get("thumbnail_mode") is not None:
        mode = str(payload.get("thumbnail_mode") or "").strip().lower()
        if mode not in THUMBNAIL_MODES:
            raise common.CosmosError("invalid_thumbnail_mode", "Unknown thumbnail mode.", 400)
        publishing["thumbnail_mode"] = mode

    updated = update_youtube_channel(channel["id"], {"publishing": publishing})
    # Global Duration switch → every active recommended topic follows it.
    # Only a real duration change syncs; saving the thumbnail mode must not
    # stomp the durations the owner set per card. Drafted/rejected records
    # keep the duration they shipped with.
    duration_changed = (
        previous_publishing.get("default_duration_min") != publishing.get("default_duration_min")
        or previous_publishing.get("shorts_duration_sec") != publishing.get("shorts_duration_sec")
        or previous_publishing.get("preferred_format") != publishing.get("preferred_format")
    )
    if duration_changed:
        try:
            from . import cosmos_store

            shorts_now = publishing.get("preferred_format") == "shorts"
            cosmos_store.sync_recommendation_durations(
                "youtube",
                duration_min=None if shorts_now else publishing.get("default_duration_min"),
                duration_sec=publishing.get("shorts_duration_sec") if shorts_now else None,
                channel_id=channel["id"],
            )
        except Exception:
            pass  # sync is best-effort; cards also fall back on draft
    # Keep the active YouTube template's default_duration_min aligned when longform changes.
    if publishing.get("default_duration_min") and publishing.get("preferred_format") == "longform":
        with common.acquire():
            data = _load_config()
            active_id = data.get("active_youtube_template_id")
            tpl = _find_template(data, "youtube", active_id) if active_id else None
            if tpl:
                tpl["default_duration_min"] = publishing["default_duration_min"]
                data["updated_at"] = common.now()
                data["updated_iso"] = common.iso()
                common.write_json(common.CONFIG_FILE, data)
    return {
        "channel": updated,
        "publishing": updated.get("publishing") or publishing,
    }


# ---------------------------------------------------------------------------
# Ads platform registration
# ---------------------------------------------------------------------------
# The Ads division sources product candidates from registered commerce
# platforms. Registration records the owner's affiliate-program context so
# discovery and card verification use real, owner-confirmed handles and
# program links. No marketplace API credentials are stored here.
ADS_PLATFORM_IDS = ("shopee", "lazada", "tiktok_shop")
ADS_PLATFORM_FIELDS = ("handle", "program_url", "region", "notes")


def _load_platforms(data):
    platforms = data.get("ads_platforms")
    return platforms if isinstance(platforms, dict) else {}


def get_ads_platforms():
    with common.acquire():
        data = _load_config()
    return copy.deepcopy(_load_platforms(data))


def set_ads_platform(platform_id, payload):
    """Register (or update) one commerce platform for the Ads division."""
    platform_id = str(platform_id or "").strip().lower()
    if platform_id not in ADS_PLATFORM_IDS:
        raise common.CosmosError(
            "unknown_platform", "platform must be one of: %s." % ", ".join(ADS_PLATFORM_IDS), 400)
    payload = payload if isinstance(payload, dict) else {}
    record = {
        "platform": platform_id,
        "connected": bool(payload.get("connected", True)),
        "handle": common.clean_text(payload.get("handle"), "Affiliate handle", 200) or None,
        "program_url": common.clean_text(payload.get("program_url"), "Program URL", 500) or None,
        "region": common.clean_text(payload.get("region"), "Region", 40) or None,
        "notes": common.clean_text(payload.get("notes"), "Notes", 2000) or None,
        "updated_at": common.now(),
        "updated_iso": common.iso(),
    }
    with common.acquire():
        data = _load_config()
        platforms = _load_platforms(data)
        previous = platforms.get(platform_id)
        if isinstance(previous, dict) and previous.get("registered_iso"):
            record["registered_iso"] = previous["registered_iso"]
        else:
            record["registered_iso"] = common.iso()
        platforms[platform_id] = record
        data["ads_platforms"] = platforms
        data["updated_at"] = common.now()
        data["updated_iso"] = common.iso()
        common.write_json(common.CONFIG_FILE, data)
    return copy.deepcopy(record)


# ---------------------------------------------------------------------------
# Effective configuration snapshots
# ---------------------------------------------------------------------------
def _ads_backlog_summary():
    try:
        from . import ads_backlog

        counts = ads_backlog.counts()
        recent = ads_backlog.list_products(limit=12).get("products", [])
        return {
            "counts": counts,
            "active_titles": [item.get("name") for item in recent if item.get("name")],
        }
    except Exception:
        return {"counts": {}, "active_titles": []}


def effective_ads(template_id=None):
    with common.acquire():
        data = _load_config()
        active_id = template_id or data.get("active_ads_template_id")
        template = _find_template(data, "ads", active_id)
        if not template:
            raise common.CosmosError("template_not_found", "Active Ads template was not found.", 404)
        template = copy.deepcopy(template)
    try:
        settings = studio_workspaces.get_settings("ads")
    except Exception:
        settings = {}
    return {
        "domain": "ads",
        "template_id": template["id"],
        "template": template,
        "workspace_settings": settings,
        "backlog": _ads_backlog_summary(),
        "source_priority": [
            "explicit user instruction",
            "active Ads configuration",
            "selected template defaults",
            "system defaults",
        ],
        "captured_at": common.now(),
        "captured_iso": common.iso(),
    }


def _resolve_channel(channel_id=None):
    from . import youtube_channels

    if channel_id:
        return youtube_channels.get_channel(channel_id)
    with common.acquire():
        data = _load_config()
        stored = data.get("active_youtube_channel_id")
    if stored:
        try:
            return youtube_channels.get_channel(stored)
        except Exception:
            pass
    return youtube_channels.active_channel()


def active_youtube_channel_id():
    """Id of the editorial profile currently driving COSMOS YouTube work."""
    channel = _resolve_channel()
    return channel.get("id") if channel else None


def _youtube_backlog_summary(channel_id):
    try:
        from . import youtube_topics

        data = youtube_topics.list_topics(channel_id)
        topics = data.get("topics") or []
        return {
            "counts": data.get("counts") or {},
            "existing_titles": [item.get("title") for item in topics if item.get("title")][:40],
        }
    except Exception:
        return {"counts": {}, "existing_titles": []}


def effective_youtube(template_id=None, channel_id=None):
    channel = _resolve_channel(channel_id)
    with common.acquire():
        data = _load_config()
        active_id = template_id or data.get("active_youtube_template_id")
        template = _find_template(data, "youtube", active_id)
        if not template:
            raise common.CosmosError("template_not_found", "Active YouTube template was not found.", 404)
        template = copy.deepcopy(template)
    channel_snapshot = {
        "id": channel.get("id"),
        "name": channel.get("name"),
        "tagline": channel.get("tagline"),
        "description": channel.get("description"),
        "content_niche": channel.get("content_niche"),
        "target_audience": channel.get("target_audience"),
        "audience_age_focus": channel.get("audience_age_focus"),
        "language": channel.get("language"),
        "country": channel.get("country"),
        "content_pillars": copy.deepcopy(channel.get("content_pillars") or []),
        "content_cycle": copy.deepcopy(channel.get("content_cycle") or {}),
        "style_template_id": channel.get("style_template_id"),
        "editorial_guidelines": channel.get("editorial_guidelines"),
        "publishing": copy.deepcopy(channel.get("publishing") or {}),
        "default_voice": channel.get("default_voice"),
        "default_visual_style": channel.get("default_visual_style"),
    }
    return {
        "domain": "youtube",
        "template_id": template["id"],
        "template": template,
        "channel": channel_snapshot,
        "channel_id": channel["id"],
        "backlog": _youtube_backlog_summary(channel["id"]),
        "source_priority": [
            "explicit user instruction",
            "active channel configuration",
            "selected template defaults",
            "system defaults",
        ],
        "captured_at": common.now(),
        "captured_iso": common.iso(),
    }


def effective(domain, template_id=None, channel_id=None):
    if _validate_domain(domain) == "ads":
        return effective_ads(template_id=template_id)
    return effective_youtube(template_id=template_id, channel_id=channel_id)
