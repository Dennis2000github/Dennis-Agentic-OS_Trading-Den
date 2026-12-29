"""Style presets for the GENESIS local WebGL render engine.

Each of the 16 verified video-style skills maps to a machine-readable visual
preset the Three.js scene engine consumes (``scene_config.json``): palette,
camera language (cinematic-skills move keys), caption mood and look keywords.
Owner-cloned styles (reference-video analysis) persist their measured presets
in ``data/cosmos/style-presets.json`` and win over nothing — built-ins are
only defaults for their own skill ids.
"""

from __future__ import annotations

import json
import os
import threading

from . import config as dennis_config

PRESETS_FILE = os.path.join(dennis_config.DATA_DIR, "cosmos", "style-presets.json")

_LOCK = threading.Lock()

# Camera move keys must exist in youtube_production.CAMERA_MOVE_PRESETS.
_DEFAULT_PALETTE = {
    "bgTop": "#0b1428", "bgBottom": "#04060d",
    "primary": "#38bdf8", "accent": "#f59e0b", "ink": "#060912",
}

STYLE_PRESETS = {
    "video-rick-clips-3d-stickman": {
        "palette": {"bgTop": "#223055", "bgBottom": "#101a30", "primary": "#f5c451", "accent": "#e2683c", "ink": "#0a0f1c"},
        "camera_moves": ["tracking", "push_in", "dolly_arc"],
        "caption_mood": "warm painted-world pop",
        "look": "flat 2D comic stickmen in a richly painted, ink-outlined 3D world; deadpan pacing",
    },
    "video-vox-editorial-explainer": {
        "palette": {"bgTop": "#f4ecd9", "bgBottom": "#d8c9a6", "primary": "#e6b93f", "accent": "#29506d", "ink": "#1a1a1a"},
        "camera_moves": ["push_in", "hold_creep", "macro"],
        "caption_mood": "yellow highlighter swipe",
        "look": "tactile editorial mixed media: newsprint texture, cutout diagrams, kinetic maps, highlighter callouts",
    },
    "video-engineered-within-3d-cutaway": {
        "palette": {"bgTop": "#101418", "bgBottom": "#05070a", "primary": "#37b6c9", "accent": "#e8b23a", "ink": "#020409"},
        "camera_moves": ["macro", "push_in", "hold_creep"],
        "caption_mood": "crisp step callout tags",
        "look": "X-ray mechanical cutaway: meshed brass gears, glowing energy flows, slow-motion dives",
    },
    "video-pixelatepast-blocky-storytime": {
        "palette": {"bgTop": "#355070", "bgBottom": "#131b33", "primary": "#f4a261", "accent": "#e76f51", "ink": "#0b0e14"},
        "camera_moves": ["whip_zoom", "push_in", "dutch_angle"],
        "caption_mood": "bold blocky title pop",
        "look": "blocky 3D storytime town, expressive blocky characters, dramatic twist payoff",
    },
    "video-zelva-25d-parallax-story": {
        "palette": {"bgTop": "#2a2438", "bgBottom": "#0d0b14", "primary": "#c9a86a", "accent": "#7ea8be", "ink": "#07060b"},
        "camera_moves": ["push_in", "tracking", "pull_out"],
        "caption_mood": "hand-drawn ink caption",
        "look": "twilight-noir 2.5D hand-drawn ink-wash parallax, multi-plane depth, true-story cuts",
    },
    "video-zack-d-3d-explainer": {
        "palette": {"bgTop": "#e8edf4", "bgBottom": "#b9c4d4", "primary": "#2f6df6", "accent": "#f2a33c", "ink": "#101418"},
        "camera_moves": ["macro", "push_in", "whip_zoom"],
        "caption_mood": "clean callout",
        "look": "clean stylized PBR cutaway, instant cause-and-effect physics, tight visual payoff",
    },
    "video-fern-3d-noir-documentary": {
        "palette": {"bgTop": "#0a0d16", "bgBottom": "#03040a", "primary": "#8a93a6", "accent": "#c2273d", "ink": "#010203"},
        "camera_moves": ["push_in", "dutch_angle", "hold_creep"],
        "caption_mood": "case-file typewriter",
        "look": "cinematic 3D noir investigative diorama, atmospheric haze, crimson evidence accents",
    },
    "video-all-answers-science-paradox": {
        "palette": {"bgTop": "#0e2a4a", "bgBottom": "#06172b", "primary": "#4cc3ff", "accent": "#ffd166", "ink": "#020a14"},
        "camera_moves": ["push_in", "macro", "hold_creep"],
        "caption_mood": "tabular-nums counter",
        "look": "crisp blueprint-style visual science: naive trap vs winning proof, live counters",
    },
    "video-mythic-shadow-puppet-theater": {
        "palette": {"bgTop": "#3a2412", "bgBottom": "#140b04", "primary": "#f0c75e", "accent": "#d96e30", "ink": "#0a0502"},
        "camera_moves": ["hold_creep", "push_in", "dolly_arc"],
        "caption_mood": "small-caps sacred",
        "look": "backlit oil-lamp parchment glow, articulated folk puppets on control rods, silhouette drama",
    },
    "video-cgp-grey-stickman-essay": {
        "palette": {"bgTop": "#f5f5f0", "bgBottom": "#d9d9d2", "primary": "#33383f", "accent": "#d7263d", "ink": "#17191d"},
        "camera_moves": ["push_in", "hold_creep", "tracking"],
        "caption_mood": "deadpan flat label",
        "look": "minimalist vector stick-figure essay, pull-down lecture screens, flat personified icons",
    },
    "video-guldies-claymation-stopmotion": {
        "palette": {"bgTop": "#d8c7b8", "bgBottom": "#a58f7d", "primary": "#e2725b", "accent": "#7fb069", "ink": "#2e2620"},
        "camera_moves": ["macro", "hold_creep", "push_in"],
        "caption_mood": "handmade clay tag",
        "look": "matte plasticine stop-motion with thumbprint clay texture, squash-and-stretch morphs",
    },
    "video-minutephysics-whiteboard-doodle": {
        "palette": {"bgTop": "#faf8f2", "bgBottom": "#e8e4d8", "primary": "#2b6cb0", "accent": "#dd6b20", "ink": "#1a1a1a"},
        "camera_moves": ["hold_creep", "push_in"],
        "caption_mood": "marker annotation",
        "look": "whiteboard felt-tip live drawing with organic ink wobble, sparse color coding",
    },
    "video-paint-explainer-comic-listicle": {
        "palette": {"bgTop": "#ffffff", "bgBottom": "#e5e7eb", "primary": "#ef4444", "accent": "#facc15", "ink": "#111827"},
        "camera_moves": ["whip_zoom", "push_in", "hold_creep"],
        "caption_mood": "bold outlined stat callout",
        "look": "MS-Paint comic stickman listicle, oversized Wojak-adjacent heads, crude flat backdrops",
    },
    "video-three-d-series-civil-physics": {
        "palette": {"bgTop": "#10141c", "bgBottom": "#04060a", "primary": "#22d3ee", "accent": "#f87171", "ink": "#01030a"},
        "camera_moves": ["tracking", "push_in", "dolly_arc"],
        "caption_mood": "engineering field label",
        "look": "daylight construction dioramas and pitch-black physics lab with glowing field arrows",
    },
    "video-aimkid-rubber-hose-cartoon": {
        "palette": {"bgTop": "#ffd9e8", "bgBottom": "#f9a8c9", "primary": "#7c4dff", "accent": "#ff5c8a", "ink": "#241430"},
        "camera_moves": ["whip_zoom", "push_in", "tracking"],
        "caption_mood": "bouncy pop candy",
        "look": "kinetic rubber-hose noodle limbs, extreme squash-and-stretch smear frames, curved fisheye sets",
    },
    "video-ghibli-anime-cooking-asmr": {
        "palette": {"bgTop": "#f7e7c6", "bgBottom": "#caa06a", "primary": "#6b8f71", "accent": "#d9822b", "ink": "#2b2118"},
        "camera_moves": ["push_in", "hold_creep", "macro"],
        "caption_mood": "cozy recipe note",
        "look": "cozy gouache watercolor kitchen, curling volumetric steam, lantern flicker, rain ASMR",
    },
}

# Clone-style records land here (measured from reference videos).
_CUSTOM_PRESETS = None


def _custom_file():
    return PRESETS_FILE


def _load_custom():
    global _CUSTOM_PRESETS
    if _CUSTOM_PRESETS is not None:
        return _CUSTOM_PRESETS
    try:
        with open(_custom_file(), "r", encoding="utf-8") as handle:
            data = json.load(handle)
        _CUSTOM_PRESETS = data.get("presets") if isinstance(data, dict) and isinstance(data.get("presets"), dict) else {}
    except (OSError, ValueError):
        _CUSTOM_PRESETS = {}
    return _CUSTOM_PRESETS


def save_custom_preset(skill_id, preset):
    """Persist a measured preset for an owner-cloned style skill."""
    with _LOCK:
        presets = dict(_load_custom() or {})
        preset = dict(preset or {})
        preset["measured"] = True  # custom presets are always measured
        presets[skill_id] = preset
        global _CUSTOM_PRESETS
        _CUSTOM_PRESETS = presets
        payload = {"version": 1, "presets": presets, "updated_iso": None}
        try:
            from . import cosmos_common as common

            payload["updated_at"] = common.now()
            payload["updated_iso"] = common.iso()
            common.write_json(_custom_file(), payload)
        except Exception:
            with open(_custom_file(), "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2)
    return preset


def _clean_palette(value):
    if not isinstance(value, dict):
        return dict(_DEFAULT_PALETTE)
    cleaned = {}
    for key in ("bgTop", "bgBottom", "primary", "accent", "ink"):
        text = str(value.get(key) or "").strip()
        cleaned[key] = text if text.startswith("#") and 4 <= len(text) <= 9 else _DEFAULT_PALETTE[key]
    return cleaned


def _clean_moves(value):
    allowed = {"push_in", "pull_out", "dutch_angle", "macro", "whip_zoom", "tracking", "dolly_arc", "hold_creep"}
    moves = [str(m).strip() for m in (value or []) if str(m).strip() in allowed]
    return moves or ["push_in", "dolly_arc", "tracking"]


def normalize_preset(preset):
    """Coerce a preset (built-in or measured) to the engine contract."""
    preset = preset if isinstance(preset, dict) else {}
    return {
        "palette": _clean_palette(preset.get("palette")),
        "camera_moves": _clean_moves(preset.get("camera_moves")),
        "caption_mood": str(preset.get("caption_mood") or "clean caption"),
        "look": str(preset.get("look") or "consistent educational motion-graphics look"),
        "measured": bool(preset.get("measured")),
    }


def preset_for(skill_id):
    """Resolve the render preset for a style skill id (custom first)."""
    custom = _load_custom() or {}
    if skill_id and skill_id in custom:
        return normalize_preset(custom[skill_id])
    if skill_id and skill_id in STYLE_PRESETS:
        return normalize_preset(STYLE_PRESETS[skill_id])
    # Unknown / no style: derive a soft variation from the id so cloned and
    # unknown skills still render with an intentional (not random) look.
    preset = normalize_preset({"palette": dict(_DEFAULT_PALETTE)})
    if skill_id:
        seed = sum(ord(ch) for ch in str(skill_id))
        preset["look"] = "measured style variation of %s" % skill_id
        preset["camera_moves"] = _clean_moves(
            [["push_in", "dolly_arc", "tracking"],
             ["tracking", "push_in", "macro"],
             ["push_in", "hold_creep", "pull_out"]][seed % 3])
    return preset
