"""Shared COSMOS Video Template Registry & Video Configuration service.

Architectural rule:
    COSMOS intelligences (ANDROMEDA/Argus, POLARIS/Oracle, QUASAR/Daedalus,
    PLEIADES/Muse, HELIOS/Apollo, and any future agent) = configuration,
    discovery, recommendation, creative direction, and handoff.
    GENESIS = unified production execution engine.

Single source of truth:
    This module does NOT create a competing template registry. It projects
    video-capable templates directly from the canonical Universal Skill
    Registry (``vault/Skills/<name>/SKILL.md`` + ``data/skill_registry.json``)
    via ``backend.skill_access`` and ``backend.studio_videokit``. Any template
    added or imported into ``vault/Skills/`` appears automatically for every
    COSMOS intelligence.

Authoritative shared state:
    ``data/cosmos/video_configs.json`` stores one versioned configuration per
    production task (plus scoped defaults: project, YouTube channel, workspace),
    revision history, and handoff provenance. Configuration changes NEVER
    auto-trigger rendering or publishing.
"""

from __future__ import annotations

import copy
import os
import re
import threading
from typing import Any, Dict, List, Optional

from . import cosmos_common as common
from . import skill_access
from . import skill_registry
from . import studio_videokit

CONFIG_FILE = os.path.join(common.COSMOS_DIR, "video_configs.json")
_LOCK = threading.RLock()

SELECTION_SOURCES = ("user", "default", "ai_recommendation")
APPROVAL_STATUSES = ("draft", "awaiting_approval", "approved", "needs_review", "rejected")
SIGNIFICANT_FIELDS = (
    "template_id",
    "aspect_ratio",
    "resolution",
    "duration_s",
    "script_ref",
    "narration",
)
VALID_ASPECT_RATIOS = {
    "16:9": "1920x1080",
    "9:16": "1080x1920",
    "1:1": "1080x1080",
    "4:5": "1080x1350",
}

# Keywords used for transparent, explainable contextual recommendation scoring.
_COMPLEXITY_HINTS = {
    "high": ("threejs", "3d", "cartoon", "img2threejs", "cinematic", "shader", "postprocessing"),
    "medium": ("reference-video", "rea-video", "ads-reference", "storyboard", "transition"),
    "low": ("thumbnail", "webapp-testing", "video-watch-qa"),
}

_DIVISION_HINTS = {
    "youtube": ("youtube", "cartoon-audio-short", "threejs-skills", "cinematic-skills", "rea-video", "video-watch-qa", "img2threejs", "webapp-testing"),
    "ads": ("ads-reference", "ads-style", "reference-video-recreation", "genesis-product", "genesis-character"),
}


# ---------------------------------------------------------------------------
# Store helpers (reuses cosmos_common atomic 0600 JSON writes)
# ---------------------------------------------------------------------------
def _load_state() -> Dict[str, Any]:
    with _LOCK:
        raw = common.read_json(CONFIG_FILE, {}) if hasattr(common, "read_json") else None
        if raw is None:
            from . import config as dennis_config
            raw = dennis_config.read_json(CONFIG_FILE, {}) or {}
        if not isinstance(raw, dict):
            raw = {}
        raw.setdefault("version", 1)
        if not isinstance(raw.get("configs"), dict):
            raw["configs"] = {}
        if not isinstance(raw.get("defaults"), dict):
            raw["defaults"] = {"workspace": {}, "channels": {}, "projects": {}}
        raw["defaults"].setdefault("workspace", {})
        raw["defaults"].setdefault("channels", {})
        raw["defaults"].setdefault("projects", {})
        return raw


def _save_state(state: Dict[str, Any]) -> None:
    from . import config as dennis_config
    with _LOCK:
        os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
        dennis_config.write_json(CONFIG_FILE, state)


def _norm_aspect(aspect: Optional[str]) -> str:
    val = str(aspect or "16:9").strip()
    return val if val in VALID_ASPECT_RATIOS else "16:9"


def _norm_agent(agent_id: Optional[str]) -> str:
    text = str(agent_id or "owner").strip().lower()
    return re.sub(r"[^a-z0-9._-]+", "-", text)[:48] or "owner"


# ---------------------------------------------------------------------------
# 1. Centralized Video Template Registry (projects from canonical Skill Registry)
# ---------------------------------------------------------------------------
def _infer_category(name: str, description: str, tags: List[str], meta: Optional[Dict[str, Any]] = None) -> str:
    if isinstance(meta, dict) and (meta.get("category") == "video_style_template" or meta.get("template_pack") == "video-style-16"):
        return "video_style_template"
    if "video-style-16" in tags:
        return "video_style_template"
    hay = " ".join([name, description] + list(tags)).lower()
    if name.startswith("ads-reference-"):
        return "ads_reference_recipe"
    if any(k in hay for k in ("threejs", "3d", "webgl", "cartoon")):
        return "3d_animation"
    if any(k in hay for k in ("cinematic", "camera", "shot")):
        return "cinematography"
    if any(k in hay for k in ("reverse", "rea-video", "reference-video")):
        return "reference_analysis"
    if any(k in hay for k in ("qa", "watch", "webapp-testing", "testing")):
        return "qa_and_testing"
    if "thumbnail" in hay:
        return "packaging"
    return "general_video"


def _infer_companion_skills(name: str, category: str) -> List[str]:
    if category in ("3d_animation", "video_style_template"):
        comps = ["threejs-skills", "cinematic-skills", "webapp-testing", "video-watch-qa"]
    elif category == "cinematography":
        comps = ["threejs-skills", "video-watch-qa"]
    elif category == "reference_analysis":
        comps = ["cinematic-skills", "threejs-skills", "video-watch-qa"]
    elif category == "ads_reference_recipe":
        comps = ["reference-video-recreation", "cinematic-skills", "video-watch-qa"]
    else:
        comps = ["video-watch-qa"]
    return [c for c in comps if c != name]


def _infer_required_tools(name: str, category: str, meta: Dict[str, Any]) -> List[str]:
    deps = list(meta.get("mandatory_dependencies") or [])
    if category == "3d_animation":
        deps.extend(["node", "npm", "chrome", "ffmpeg", "edge_tts"])
    elif category in ("reference_analysis", "ads_reference_recipe"):
        deps.extend(["ffmpeg", "yt_dlp", "python_venv"])
    elif category == "qa_and_testing":
        deps.extend(["ffmpeg", "chrome", "python_venv"])
    else:
        deps.extend(["ffmpeg"])
    return sorted(set(str(d) for d in deps if d))


def _project_template(entry: Dict[str, Any], include_skill_md: bool = False) -> Dict[str, Any]:
    name = entry["name"]
    reg = skill_registry.record(name) or {}
    meta = reg.get("meta") if isinstance(reg.get("meta"), dict) else {}
    tags = list(meta.get("capability_tags") or [])
    desc = entry.get("description") or meta.get("description") or ""
    category = _infer_category(name, desc, tags, meta=meta)
    skill_md = ""
    if include_skill_md:
        try:
            loaded = skill_access.load_skill(name, agent_id="cosmos")
            skill_md = loaded.get("skill_md") or ""
            if loaded.get("context_id"):
                skill_access.release_skill_context(loaded["context_id"])
        except Exception:
            skill_md = ""
    row = {
        "id": name,
        "name": name,
        "title": entry.get("title") or name,
        "description": desc,
        "version": reg.get("current_version") or "1.0.0",
        "path": entry.get("path") or reg.get("path") or f"Skills/{name}/SKILL.md",
        "category": category,
        "template_pack": meta.get("template_pack"),
        "division_scope": "shared",  # accessible to ALL COSMOS intelligences
        "tags": tags,
        "source": "canonical_skill_registry",
        "source_url": meta.get("source_url"),
        "license": meta.get("license"),
        "enabled": bool(meta.get("enabled", True)),
        "validation_status": meta.get("validation_status") or "indexed",
        "compatible_agents": list(meta.get("compatible_agents") or [
            "andromeda", "polaris", "quasar", "pleiades", "helios", "genesis",
        ]),
        "required_tools": _infer_required_tools(name, category, meta),
        "companion_skills": _infer_companion_skills(name, category),
        "visual_profile": {
            "recommended_aspects": ["16:9", "9:16"],
            "default_fps": 30,
            "target_lufs": -14.0,
            "workflow": "cosmos_configure_then_genesis_execute",
        },
        "default_config": {
            "aspect_ratio": "9:16" if name == "cartoon-audio-short" or name.startswith("ads-reference-") else "16:9",
            "resolution": "1080x1920" if name == "cartoon-audio-short" or name.startswith("ads-reference-") else "1920x1080",
            "fps": 30,
        },
    }
    if include_skill_md:
        row["skill_md"] = skill_md
    return row


def list_templates(
    division: Optional[str] = None,
    category: Optional[str] = None,
    query: Optional[str] = None,
    include_disabled: bool = False,
) -> Dict[str, Any]:
    """Browse ALL video templates from the canonical Universal Skill Registry."""
    raw = studio_videokit.list_video_templates()
    items: List[Dict[str, Any]] = []
    q = common.normalize_key(query or "")
    for entry in raw.get("templates") or []:
        row = _project_template(entry, include_skill_md=False)
        if not include_disabled and not row["enabled"]:
            continue
        if category and row["category"] != category:
            continue
        if q:
            hay = common.normalize_key(
                f"{row['id']} {row['title']} {row['description']} {row['category']} {' '.join(row['tags'])}"
            )
            if q not in hay:
                continue
        items.append(row)

    # Sort: 16 imported video style templates FIRST, helper skills second, ads-reference recipes third.
    def _sort_key(r):
        if r["category"] == "video_style_template":
            return (0, r["id"])
        if r["id"].startswith("ads-reference-"):
            return (2, r["id"])
        return (1, r["id"])

    items.sort(key=_sort_key)
    by_cat: Dict[str, int] = {}
    for row in items:
        by_cat[row["category"]] = by_cat.get(row["category"], 0) + 1
    return {
        "ok": True,
        "count": len(items),
        "style_templates_count": by_cat.get("video_style_template", 0),
        "division_requested": division or "all",
        "scope": "shared_cosmos_registry",
        "source": "vault/Skills + data/skill_registry.json",
        "categories": by_cat,
        "templates": items,
    }


def get_template(template_id: str, include_skill_md: bool = True) -> Dict[str, Any]:
    tid = str(template_id or "").strip()
    if not tid:
        raise common.CosmosError("template_required", "template_id is required.", 400)
    raw = studio_videokit.list_video_templates()
    for entry in raw.get("templates") or []:
        if entry.get("name") == tid or entry.get("id") == tid:
            return _project_template(entry, include_skill_md=include_skill_md)
    # Also allow resolving directly from canonical skill registry if video-tagged later.
    rec = skill_registry.record(tid)
    if rec:
        return _project_template(
            {"name": tid, "title": tid, "description": (rec.get("meta") or {}).get("description", ""), "path": rec.get("path")},
            include_skill_md=include_skill_md,
        )
    raise common.CosmosError("template_not_found", f"Video template '{tid}' was not found in the central registry.", 404)


# ---------------------------------------------------------------------------
# 2. Selection Mode A — Inherited Defaults (project > channel > workspace)
# ---------------------------------------------------------------------------
def set_default(
    scope: str,
    scope_id: str,
    template_id: str,
    agent_id: str = "owner",
    overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    scope = str(scope or "").strip().lower()
    if scope not in ("workspace", "channel", "project"):
        raise common.CosmosError("invalid_scope", "scope must be workspace, channel, or project.", 400)
    if not scope_id:
        raise common.CosmosError("scope_id_required", "scope_id is required.", 400)
    tpl = get_template(template_id, include_skill_md=False)
    state = _load_state()
    bucket_name = {"workspace": "workspace", "channel": "channels", "project": "projects"}[scope]
    entry = {
        "scope": scope,
        "scope_id": str(scope_id),
        "template_id": tpl["id"],
        "template_version": tpl["version"],
        "aspect_ratio": _norm_aspect((overrides or {}).get("aspect_ratio") or tpl["default_config"]["aspect_ratio"]),
        "updated_by": _norm_agent(agent_id),
        "updated_at": common.now(),
        "updated_iso": common.iso(),
    }
    state["defaults"][bucket_name][str(scope_id)] = entry
    _save_state(state)
    return {"ok": True, "default": entry}


def resolve_effective_default(
    division: Optional[str] = None,
    project_id: Optional[str] = None,
    channel_id: Optional[str] = None,
    workspace: Optional[str] = None,
) -> Dict[str, Any]:
    """Resolve inherited default cleanly without leaking YouTube defaults."""
    state = _load_state()
    defaults = state["defaults"]
    div = str(division or "").strip().lower()

    if project_id and project_id in defaults["projects"]:
        return {"source_scope": "project", "default": copy.deepcopy(defaults["projects"][project_id])}
    # Channel default ONLY applies to YouTube division tasks!
    if div == "youtube" and channel_id and channel_id in defaults["channels"]:
        return {"source_scope": "channel", "default": copy.deepcopy(defaults["channels"][channel_id])}
    if workspace and workspace in defaults["workspace"]:
        return {"source_scope": "workspace", "default": copy.deepcopy(defaults["workspace"][workspace])}
    if div and div in defaults["workspace"]:
        return {"source_scope": "workspace", "default": copy.deepcopy(defaults["workspace"][div])}

    # Honest system fallback (only picks a real installed template).
    available = {t["id"]: t for t in list_templates()["templates"]}
    fallback_id = "threejs-skills" if "threejs-skills" in available else next(iter(available.keys()), None)
    return {
        "source_scope": "system_fallback",
        "default": {
            "scope": "system_fallback",
            "template_id": fallback_id,
            "template_version": available[fallback_id]["version"] if fallback_id else None,
            "aspect_ratio": "9:16" if div == "ads" else "16:9",
        },
    }


# ---------------------------------------------------------------------------
# 3. Selection Mode B — Contextual AI Recommendation (Top 3, explainable)
# ---------------------------------------------------------------------------
def recommend_templates(context: Dict[str, Any]) -> Dict[str, Any]:
    """Recommend the top 3 templates contextually for ANY COSMOS intelligence."""
    if not isinstance(context, dict):
        context = {}
    agent_id = _norm_agent(context.get("agent_id") or "cosmos")
    division = str(context.get("division") or "").strip().lower()
    aspect = str(context.get("aspect_ratio") or "").strip()
    complexity = str(context.get("visual_complexity") or "").strip().lower()
    text_blob = " ".join(str(context.get(k) or "") for k in (
        "objective", "audience", "niche", "topic", "script", "format", "prompt", "notes",
    )).lower()
    tokens = {tok for tok in re.findall(r"[a-z0-9]{3,}", text_blob)}

    # Check live local tool availability so recommendations stay grounded.
    try:
        from . import youtube_production
        tool_info = youtube_production.tool_status().get("tools") or {}
    except Exception:
        tool_info = {}

    catalog = list_templates(division=division or None)["templates"]
    scored = []
    for tpl in catalog:
        score = 10
        reasons: List[str] = []
        hay = f"{tpl['id']} {tpl['title']} {tpl['description']} {tpl['category']} {' '.join(tpl['tags'])}".lower()

        # Token overlap with task context
        matched = sorted(tok for tok in tokens if tok in hay)
        if matched:
            pts = min(40, len(matched) * 8)
            score += pts
            reasons.append(f"Matches task terms: {', '.join(matched[:5])}")

        # Division relevance boost (not exclusivity!)
        div_hints = _DIVISION_HINTS.get(division, ())
        if any(h in tpl["id"] or h in tpl["category"] for h in div_hints):
            score += 18
            reasons.append(f"Well-suited for {division} workflows")

        # Aspect fit
        if aspect and tpl["default_config"]["aspect_ratio"] == aspect:
            score += 12
            reasons.append(f"Native fit for {aspect} framing")

        # Visual complexity match
        if complexity in _COMPLEXITY_HINTS and any(h in hay for h in _COMPLEXITY_HINTS[complexity]):
            score += 14
            reasons.append(f"Matches {complexity} visual complexity")

        # Agent-specific contextual tie-breakers
        if agent_id in ("quasar", "daedalus") and tpl["category"] == "reference_analysis":
            score += 20
            reasons.append("Strong fit for reference analysis and Video DNA extraction")
        elif agent_id in ("pleiades", "muse") and tpl["category"] in ("3d_animation", "cinematography"):
            score += 16
            reasons.append("Supports creative direction, storyboards, and scene choreography")
        elif agent_id in ("andromeda", "argus") and not tpl["id"].startswith("ads-reference-"):
            score += 8
            reasons.append("Reusable format blueprint for content opportunities")
        elif agent_id in ("polaris", "oracle") and tpl["category"] in ("3d_animation", "reference_analysis", "cinematography"):
            score += 10
            reasons.append("Aligns with strategic format differentiation")

        # Tool readiness check (honest!)
        missing_tools = [t for t in tpl["required_tools"] if t in tool_info and not tool_info[t].get("available")]
        if not missing_tools:
            score += 10
            reasons.append("All required local production tools are ready")
        else:
            score -= 6
            reasons.append(f"Requires setup for: {', '.join(missing_tools)}")

        if not reasons:
            reasons.append("Available in the shared COSMOS video template registry")

        scored.append({
            "score": score,
            "template_id": tpl["id"],
            "title": tpl["title"],
            "version": tpl["version"],
            "category": tpl["category"],
            "description": tpl["description"][:220],
            "reasons": reasons,
            "required_tools": tpl["required_tools"],
            "missing_tools": missing_tools,
            "companion_skills": tpl["companion_skills"],
        })

    scored.sort(key=lambda r: (-r["score"], r["template_id"]))
    return {
        "ok": True,
        "agent_id": agent_id,
        "division": division or "shared",
        "selection_mode": "ai_recommendation",
        "auto_applied": False,  # recommendation never silently mutates config
        "recommendations": scored[:3],
    }


# ---------------------------------------------------------------------------
# 4. Shared Video Configuration CRUD + Conflict Protection + History + Handoff
# ---------------------------------------------------------------------------
def _record_revision(cfg: Dict[str, Any], actor: str, action: str, changes: Dict[str, Any], note: str = "") -> None:
    cfg.setdefault("revision_history", []).append({
        "version": cfg["version"],
        "at": common.now(),
        "iso": common.iso(),
        "actor": actor,
        "action": action,
        "changes": copy.deepcopy(changes),
        "note": common.clean_text(note, "Revision note", 500) if note else "",
    })
    cfg["revision_history"] = cfg["revision_history"][-100:]


def create_config(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise common.CosmosError("invalid_payload", "Configuration payload must be an object.", 400)
    project_id = common.clean_text(payload.get("project_id") or common.new_id("vproj_"), "Project id", 80)
    division = common.clean_text(payload.get("division") or "youtube", "Division", 40).lower()
    agent_id = _norm_agent(payload.get("selected_by_agent") or payload.get("agent_id") or "owner")
    source = str(payload.get("selection_source") or "user").strip().lower()
    if source not in SELECTION_SOURCES:
        source = "user"
    channel_id = common.clean_text(payload.get("channel_id"), "Channel id", 80) if payload.get("channel_id") else None
    workspace = common.clean_text(payload.get("workspace"), "Workspace", 80) if payload.get("workspace") else division

    if payload.get("template_id"):
        tpl = get_template(payload["template_id"], include_skill_md=False)
    else:
        inherited = resolve_effective_default(
            division=division, project_id=project_id, channel_id=channel_id, workspace=workspace,
        )
        tpl = get_template(inherited["default"]["template_id"], include_skill_md=False)
        source = "default"

    aspect = _norm_aspect(payload.get("aspect_ratio") or tpl["default_config"]["aspect_ratio"])
    resolution = str(payload.get("resolution") or VALID_ASPECT_RATIOS[aspect])
    now = common.now()
    cfg_id = common.clean_text(payload.get("config_id") or common.new_id("vcfg_"), "Config id", 80)

    record: Dict[str, Any] = {
        "config_id": cfg_id,
        "project_id": project_id,
        "division": division,
        "template_id": tpl["id"],
        "template_version": tpl["version"],
        "selected_by_agent": agent_id,
        "selection_source": source,
        "channel_id": channel_id,
        "workspace": workspace,
        "aspect_ratio": aspect,
        "resolution": resolution,
        "duration_s": float(payload.get("duration_s") or 10.0),
        "visual_direction": common.clean_text(payload.get("visual_direction"), "Visual direction", 2000),
        "narration": dict(payload.get("narration") or {"enabled": True, "voice": "en-US-AndrewMultilingualNeural", "language": "en-US"}),
        "audio": dict(payload.get("audio") or {"target_lufs": -14.0, "music": None, "sfx": None}),
        "script_ref": payload.get("script_ref"),
        "storyboard_ref": payload.get("storyboard_ref"),
        "required_tools": list(tpl["required_tools"]),
        "companion_skills": list(tpl["companion_skills"]),
        "production_status": "configured",
        "approval_status": "draft",
        "auto_execute": False,
        "version": 1,
        "created_at": now,
        "created_iso": common.iso(now),
        "updated_at": now,
        "updated_iso": common.iso(now),
        "revision_history": [],
        "handoff_log": [],
    }
    _record_revision(record, agent_id, "created", {"template_id": tpl["id"], "selection_source": source}, payload.get("note") or "")

    state = _load_state()
    state["configs"][cfg_id] = record
    _save_state(state)
    return copy.deepcopy(record)


def get_config(config_id: str) -> Dict[str, Any]:
    state = _load_state()
    rec = state["configs"].get(str(config_id or ""))
    if not rec:
        raise common.CosmosError("config_not_found", f"Video configuration '{config_id}' not found.", 404)
    return copy.deepcopy(rec)


def list_configs(division: Optional[str] = None, project_id: Optional[str] = None, channel_id: Optional[str] = None) -> Dict[str, Any]:
    state = _load_state()
    items = []
    for rec in state["configs"].values():
        if division and rec.get("division") != division:
            continue
        if project_id and rec.get("project_id") != project_id:
            continue
        if channel_id and rec.get("channel_id") != channel_id:
            continue
        items.append(copy.deepcopy(rec))
    items.sort(key=lambda r: r.get("updated_at") or 0, reverse=True)
    return {"ok": True, "count": len(items), "configs": items}


def update_config(config_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
    """Update the ONE authoritative shared config with conflict protection."""
    if not isinstance(patch, dict):
        raise common.CosmosError("invalid_payload", "Patch payload must be an object.", 400)
    with _LOCK:
        state = _load_state()
        rec = state["configs"].get(str(config_id or ""))
        if not rec:
            raise common.CosmosError("config_not_found", f"Video configuration '{config_id}' not found.", 404)

        expected = patch.get("expected_version")
        if expected is not None and int(expected) != int(rec.get("version") or 1):
            raise common.CosmosError(
                "version_conflict",
                f"Stale configuration update: expected version {expected}, current is {rec['version']}.",
                409,
            )

        actor = _norm_agent(patch.get("updated_by_agent") or patch.get("agent_id") or "owner")
        incoming_source = str(patch.get("selection_source") or rec.get("selection_source") or "user").strip().lower()
        if incoming_source not in SELECTION_SOURCES:
            incoming_source = "user"
        force_override = bool(patch.get("force_override", False))

        # Protect explicit user decisions from silent AI overwrites!
        changing_template = "template_id" in patch and patch["template_id"] and patch["template_id"] != rec.get("template_id")
        if changing_template and rec.get("selection_source") == "user" and incoming_source != "user" and not force_override:
            raise common.CosmosError(
                "user_selection_protected",
                "Current template was explicitly chosen by the user. AI cannot silently overwrite it.",
                409,
            )

        changes: Dict[str, Any] = {}
        if "template_id" in patch and patch["template_id"]:
            tpl = get_template(patch["template_id"], include_skill_md=False)
            if tpl["id"] != rec.get("template_id"):
                changes["template_id"] = {"from": rec.get("template_id"), "to": tpl["id"]}
                rec["template_id"] = tpl["id"]
                rec["template_version"] = tpl["version"]
                rec["required_tools"] = list(tpl["required_tools"])
                rec["companion_skills"] = list(tpl["companion_skills"])
            rec["selected_by_agent"] = actor
            rec["selection_source"] = incoming_source

        for field in (
            "aspect_ratio", "resolution", "duration_s", "visual_direction",
            "narration", "audio", "script_ref", "storyboard_ref",
            "channel_id", "workspace", "approval_status", "production_status",
        ):
            if field in patch:
                new_val = _norm_aspect(patch[field]) if field == "aspect_ratio" else patch[field]
                if field == "approval_status" and new_val not in APPROVAL_STATUSES:
                    raise common.CosmosError("invalid_approval_status", f"Unsupported approval_status: {new_val}", 400)
                if rec.get(field) != new_val:
                    changes[field] = {"from": rec.get(field), "to": new_val}
                    rec[field] = copy.deepcopy(new_val)
                if field == "aspect_ratio" and "resolution" not in patch:
                    rec["resolution"] = VALID_ASPECT_RATIOS[rec["aspect_ratio"]]

        # Guarded autonomy: significant changes after approval trigger review!
        significant_changed = any(f in changes for f in SIGNIFICANT_FIELDS)
        if significant_changed and rec.get("approval_status") == "approved" and "approval_status" not in patch:
            changes["approval_status"] = {"from": "approved", "to": "needs_review"}
            rec["approval_status"] = "needs_review"

        # Configuration updates NEVER auto-execute production!
        rec["auto_execute"] = False
        rec["version"] = int(rec.get("version") or 1) + 1
        rec["updated_at"] = common.now()
        rec["updated_iso"] = common.iso()
        _record_revision(rec, actor, "updated", changes, patch.get("note") or "")
        state["configs"][config_id] = rec
        _save_state(state)
        return copy.deepcopy(rec)


def handoff_config(config_id: str, from_agent: str, to_agent: str, note: str = "") -> Dict[str, Any]:
    """Hand off the authoritative shared config between any two COSMOS intelligences."""
    with _LOCK:
        state = _load_state()
        rec = state["configs"].get(str(config_id or ""))
        if not rec:
            raise common.CosmosError("config_not_found", f"Video configuration '{config_id}' not found.", 404)
        entry = {
            "at": common.now(),
            "iso": common.iso(),
            "from_agent": _norm_agent(from_agent),
            "to_agent": _norm_agent(to_agent),
            "config_version": rec.get("version"),
            "template_id": rec.get("template_id"),
            "note": common.clean_text(note, "Handoff note", 1000),
        }
        rec.setdefault("handoff_log", []).append(entry)
        rec["handoff_log"] = rec["handoff_log"][-100:]
        rec["updated_at"] = common.now()
        rec["updated_iso"] = common.iso()
        _record_revision(rec, entry["from_agent"], "handoff", {"to_agent": entry["to_agent"]}, note)
        state["configs"][config_id] = rec
        _save_state(state)
        return {"ok": True, "handoff": entry, "config": copy.deepcopy(rec)}
