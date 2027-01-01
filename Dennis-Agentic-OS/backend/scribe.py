"""SCRIBE — Scriptwriting Intelligence for COSMOS.

SCRIBE is a shared, model-independent scriptwriting service that every COSMOS
intelligence can invoke for YouTube and Ads workflows. It is deliberately
*not* a sixth agent in ``cosmos_registry.AGENT_ORDER``: the five registered
intelligence contracts stay untouched and SCRIBE is exposed as a shared
capability alongside video templates and integrations.

Architecture
------------
* **16 owned stage contracts** — from brief intake through final validation.
  Each contract is a first-class, versioned SCRIBE artifact contract (not a
  renamed copy of an unrelated skill). Contracts live in this module and are
  executed in order, with prior artifacts carried forward as context.
* **Model-independent execution** — every stage routes through the central
  ``framework_router`` / ``studio_llm`` layer. Callers may pin a model per
  run or per stage; otherwise the router applies the FREE-FIRST policy and
  stops/report honestly when free options are exhausted (never silently
  spending on a paid model). Tests and integrations may inject a
  ``complete_fn`` hook.
* **Verified 16 video-style skills** — these skills have no executable
  commands (see docs/SCRIBE_IMPLEMENTATION_REPORT.md and Option A). They are
  selectable as style/template *hooks* that inject their SKILL.md guidance
  into the ``style_adaptation`` stage. Applying a hook runs the canonical
  ``skill_access`` pipeline (resolve -> load -> execute -> validate_output ->
  release) and records every field required for Phase 2 integration records.
* **Honest records** — text alone is never treated as completion. Each stage
  writes a validated artifact and an execution record (skill id, version,
  command, inputs, output artifact, status, model, dependencies, validation
  result, timestamp). Failures persist the error instead of fabricating
  output.

Store layout (under ``data/cosmos/scribe/``)::

    runs.json                      run headers + stage state
    records.json                   execution / skill-hook records
    artifacts/<run_id>/<NN-stage_id>.md
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
import time

from . import cosmos_common as common
from . import cosmos_registry
from . import skill_access
from . import skill_execution as execenv

SCRIBE_ID = "scribe"
SCRIBE_NAME = "SCRIBE — Scriptwriting Intelligence"
SCRIBE_VERSION = "1.0.0"
MODES = ("youtube", "ads")

SCRIBE_DIR = os.path.join(common.COSMOS_DIR, "scribe")
RUNS_FILE = os.path.join(SCRIBE_DIR, "runs.json")
RECORDS_FILE = os.path.join(SCRIBE_DIR, "records.json")
ARTIFACTS_DIR = os.path.join(SCRIBE_DIR, "artifacts")

MAX_RUNS = 300
MAX_RECORDS = 2000
MAX_BRIEF_CHARS = 12_000
MAX_SOURCES_CHARS = 20_000
MAX_ARTIFACT_PREVIEW = 1400
MAX_PRIOR_CONTEXT = 18_000
MAX_STYLE_INSTRUCTIONS = 9_000

STAGE_STATUSES = ("pending", "running", "completed", "failed")

# 16 stage contracts (Option A: SCRIBE-owned workflow contracts). The 16
# verified video-style skills are selectable hooks applied during style
# adaptation, never mislabelled as executable scriptwriting commands.
STAGE_DEFS = (
    {
        "id": "brief_intake",
        "label": "Brief Intake",
        "modes": MODES,
        "objective": "Convert the raw owner brief into a structured production brief: objective, deliverable, format, audience, constraints and explicit open questions.",
        "instructions": "Summarize only what the owner supplied. Mark every inference as an assumption. List missing facts as open questions instead of filling them in.",
        "required_sections": ("Objective", "Deliverable", "Audience", "Constraints", "Open Questions"),
        "min_words": 50,
    },
    {
        "id": "audience_research",
        "label": "Audience Research",
        "modes": MODES,
        "objective": "Define the audience segments, their pains, desires, questions, objections and knowledge level for this brief.",
        "instructions": "Derive audience insight from the supplied configuration and brief. Do not invent statistics, demographics or survey data; label hypotheses as hypotheses.",
        "required_sections": ("Primary Audience", "Pain Points", "Desires", "Questions and Objections", "Assumptions"),
        "min_words": 70,
    },
    {
        "id": "niche_positioning",
        "label": "Niche Positioning",
        "modes": MODES,
        "objective": "Define the niche angle, promise, differentiation and topic boundaries for the deliverable.",
        "instructions": "Position the script inside the supplied niche or ads template without claiming competitor research that was not provided.",
        "required_sections": ("Niche Angle", "Core Promise", "Differentiation", "Boundaries"),
        "min_words": 60,
    },
    {
        "id": "evidence_research",
        "label": "Evidence Research",
        "modes": MODES,
        "objective": "Build an evidence plan: claims needing proof, owner-supplied sources, verification steps and unknowns.",
        "instructions": "Only cite owner-supplied notes or sources. Never invent URLs, studies, statistics, quotes or citations. Anything unresearched stays UNVERIFIED.",
        "required_sections": ("Claims to Verify", "Owner-Supplied Sources", "Verification Steps", "Unknowns"),
        "min_words": 60,
    },
    {
        "id": "angle_selection",
        "label": "Angle Selection",
        "modes": MODES,
        "objective": "Propose distinct angles for the script and select the strongest one with explicit rationale.",
        "instructions": "List at least three candidate angles, choose one, and explain why it fits the audience, niche and objective. Note what was rejected.",
        "required_sections": ("Candidate Angles", "Selected Angle", "Rationale", "Rejected Angles"),
        "min_words": 70,
    },
    {
        "id": "structure_outline",
        "label": "Structure Outline",
        "modes": MODES,
        "objective": "Create a section-by-section structure with purpose, key beats, approximate timing and transitions.",
        "instructions": "Follow the active format (long-form YouTube, short-form YouTube or short-form Ads). Keep every section grounded in the brief and angle.",
        "required_sections": ("Structure", "Beats", "Timing", "Transitions"),
        "min_words": 80,
    },
    {
        "id": "hook_writing",
        "label": "Hook Writing",
        "modes": MODES,
        "objective": "Write multiple opening hook options and select one with a rationale.",
        "instructions": "Write at least three distinct hooks (curiosity, stakes, outcome). Avoid misleading clickbait or claims the script cannot deliver.",
        "required_sections": ("Hook Options", "Selected Hook", "Rationale"),
        "min_words": 50,
    },
    {
        "id": "narrative_draft",
        "label": "Narrative Draft",
        "modes": MODES,
        "objective": "Write the complete first script draft using the selected angle, hook and outline.",
        "instructions": "Write natural spoken narration with section headings. Do not invent facts; mark unverified details clearly so later stages can check them.",
        "required_sections": ("Script", "Narration", "On-Screen Text"),
        "min_words": 160,
    },
    {
        "id": "proof_and_examples",
        "label": "Proof and Examples",
        "modes": MODES,
        "objective": "Add proof, examples and demonstrations that support the script's claims.",
        "instructions": "Use only owner-supplied facts or clearly labelled illustrative examples. Never fabricate case studies, numbers or citations.",
        "required_sections": ("Proof", "Examples", "Unsupported Claims"),
        "min_words": 70,
    },
    {
        "id": "offer_and_cta",
        "label": "Offer and CTA",
        "modes": MODES,
        "objective": "Define the offer or next step and write a clear, honest call to action.",
        "instructions": "For Ads include the product offer and required disclosure placeholders without inventing prices or affiliate links. For YouTube align the next step with the editorial objective.",
        "required_sections": ("Offer", "Call to Action", "Disclosures"),
        "min_words": 50,
    },
    {
        "id": "script_formatting",
        "label": "Script Formatting",
        "modes": MODES,
        "objective": "Format the script for production with beat labels, narration, on-screen text, visual cues and delivery notes.",
        "instructions": (
            "Keep the narration identical in substance to the approved draft while adding "
            "production-friendly structure. Format every narration beat as its own bold "
            "heading line followed by the narration paragraph, e.g. "
            "'**[00:00 - 01:30] The Hook**' then the narration text. Group the beats under "
            "a 'Narration' section; keep 'Visuals' and 'Delivery Notes' as separate sections."
        ),
        "required_sections": ("Formatted Script", "Narration", "Visuals", "Delivery Notes"),
        "min_words": 120,
    },
    {
        "id": "style_adaptation",
        "label": "Style Adaptation",
        "modes": MODES,
        "objective": "Adapt pacing, rhetoric and production cues to the selected video style hook while preserving facts and the core promise.",
        "instructions": "Apply the selected style skill guidance if provided. Preserve the message, evidence labels and disclosures; describe the adaptation explicitly.",
        "required_sections": ("Style Applied", "Adapted Script", "Preserved Elements"),
        "min_words": 110,
    },
    {
        "id": "platform_optimization",
        "label": "Platform Optimization",
        "modes": MODES,
        "objective": "Optimize the script for its target platform: packaging, title options, description, chapters or short-form cutdowns and safe zones.",
        "instructions": "Stay truthful to the script; never promise performance or placeholder analytics. List concrete deliverables for the platform.",
        "required_sections": ("Platform", "Title Options", "Description", "Cutdowns or Chapters"),
        "min_words": 80,
    },
    {
        "id": "fact_check",
        "label": "Fact Check",
        "modes": MODES,
        "objective": "Audit every factual claim in the script and classify it with evidence status.",
        "instructions": "Create a claim table with status VERIFIED (owner source supplied), UNVERIFIED or HYPOTHESIS. Never invent citations. Flag anything that must be verified before publishing.",
        "required_sections": ("Claim Table", "Verified", "Unverified", "Required Fixes"),
        "min_words": 80,
    },
    {
        "id": "compliance_review",
        "label": "Compliance Review",
        "modes": MODES,
        "objective": "Review disclosures, platform policies, advertising claims and safety risks for the deliverable.",
        "instructions": "Identify required disclosures and risky claims. For Ads cover affiliate disclosure and restricted claims; for YouTube cover misleading claims and platform policy. Be explicit about unresolved risks.",
        "required_sections": ("Disclosures", "Policy Risks", "Claim Risks", "Required Changes"),
        "min_words": 70,
    },
    {
        "id": "final_validation",
        "label": "Final Validation",
        "modes": MODES,
        "objective": "Perform final quality-control on the complete script and state release readiness honestly.",
        "instructions": "Confirm completeness against the brief, evidence status, disclosures, formatting and platform fit. List every remaining gap. Do not declare ready-to-publish if unresolved issues remain.",
        "required_sections": ("Checklist", "Readiness", "Remaining Gaps", "Final Script Summary"),
        "min_words": 80,
    },
)

STAGES = tuple(STAGE_DEFS)
STAGE_IDS = tuple(stage["id"] for stage in STAGE_DEFS)
STAGE_BY_ID = {stage["id"]: stage for stage in STAGE_DEFS}
STAGE_ORDER = {stage["id"]: index for index, stage in enumerate(STAGE_DEFS, start=1)}

HONESTY_RULES = (
    "Never invent products, prices, merchants, affiliate links, statistics, "
    "analytics, URLs, quotes or citations. Use only the supplied brief, "
    "configuration and owner-supplied source notes. If a fact is unknown, "
    "write UNVERIFIED or null rather than guessing. Distinguish verified "
    "information, third-party claims, estimates and hypotheses. Do not claim "
    "that an external action, render, publication or verification happened."
)


class ScribeError(common.CosmosError):
    """Stable, user-facing SCRIBE failure."""

    def __init__(self, code, message, status=400, detail=None):
        super().__init__(code, message, status)
        self.detail = detail


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _now_iso():
    return common.iso()


def _write_artifact(run_id, file_name, text):
    directory = os.path.join(ARTIFACTS_DIR, run_id)
    common.ensure_dir(directory)
    path = os.path.join(directory, file_name)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".tmp-", suffix=".md")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(str(text))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        os.chmod(path, 0o600)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return path


def _read_runs():
    data = common.read_json(RUNS_FILE, {})
    if not data:
        return []
    if data.get("version") != common.SCHEMA_VERSION:
        raise ScribeError("store_version", "SCRIBE runs store uses an unsupported version.", 500)
    runs = data.get("runs")
    if not isinstance(runs, list):
        raise ScribeError("store_invalid", "SCRIBE runs store has an unsupported format.", 500)
    return [item for item in runs if isinstance(item, dict) and item.get("id")]


def _save_runs(runs):
    if len(runs) > MAX_RUNS:
        runs = sorted(runs, key=lambda item: item.get("updated_at") or 0, reverse=True)[:MAX_RUNS]
        runs.sort(key=lambda item: item.get("created_at") or 0)
    common.write_json(RUNS_FILE, {
        "version": common.SCHEMA_VERSION,
        "runs": runs,
        "updated_at": common.now(),
        "updated_iso": _now_iso(),
    })


def _read_records():
    data = common.read_json(RECORDS_FILE, {})
    if not data:
        return []
    if data.get("version") != common.SCHEMA_VERSION:
        raise ScribeError("store_version", "SCRIBE records store uses an unsupported version.", 500)
    records = data.get("records")
    if not isinstance(records, list):
        raise ScribeError("store_invalid", "SCRIBE records store has an unsupported format.", 500)
    return [item for item in records if isinstance(item, dict) and item.get("id")]


def _save_records(records):
    if len(records) > MAX_RECORDS:
        records = records[-MAX_RECORDS:]
    common.write_json(RECORDS_FILE, {
        "version": common.SCHEMA_VERSION,
        "records": records,
        "updated_at": common.now(),
        "updated_iso": _now_iso(),
    })


def _find_run(runs, run_id):
    for run in runs:
        if run.get("id") == str(run_id or ""):
            return run
    return None


def _find_stage(run, stage_id):
    for stage in run.get("stages") or []:
        if stage.get("stage_id") == stage_id:
            return stage
    return None


def _target_duration_seconds(run):
    """Return the requested runtime in seconds when the run carries one."""
    run = run if isinstance(run, dict) else {}
    fmt = str(run.get("target_format") or "").strip().lower()
    if fmt == "shorts":
        try:
            return max(5, min(180, int(run.get("target_duration_sec") or 0))) or None
        except (TypeError, ValueError):
            return None
    if fmt == "longform":
        try:
            minutes = float(run.get("target_duration_min") or 0)
        except (TypeError, ValueError):
            minutes = 0
        if minutes > 0:
            return max(30, min(7200, int(round(minutes * 60))))
    # Back-compat for callers that only supplied seconds.
    try:
        seconds = int(run.get("target_duration_sec") or 0)
    except (TypeError, ValueError):
        seconds = 0
    if seconds > 0:
        return max(5, min(7200, seconds))

    # Runs created before explicit duration fields still carry the target in
    # the brief/title (for example "15-second YouTube Short"). Infer it so the
    # validator does not apply a long-form word floor to a 15s script.
    text = "\n".join([str(run.get("title") or ""), str(run.get("brief") or "")])
    lowered = text.lower()
    if str(run.get("mode") or "").lower() == "youtube" and "short" in lowered:
        candidates = []
        for value in re.findall(r"(\d+)\s*(?:-|\s)?seconds?\b", text, flags=re.IGNORECASE):
            try:
                number = int(value)
            except (TypeError, ValueError):
                continue
            if 5 <= number <= 180:
                candidates.append(number)
        if candidates:
            return float(max(candidates))
    minute_candidates = []
    for value in re.findall(r"(\d+)\s*(?:-|\s)?minutes?\b", text, flags=re.IGNORECASE):
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if 1 <= number <= 120:
            minute_candidates.append(number)
    if minute_candidates:
        return float(max(minute_candidates) * 60)
    return None


def _effective_stage(stage, run=None):
    """Apply runtime-aware contract limits without weakening longform checks."""
    contract = dict(stage or {})
    if contract.get("id") == "narrative_draft" and isinstance(run, dict):
        seconds = _target_duration_seconds(run)
        target_format = str(run.get("target_format") or "").lower()
        brief_text = " ".join([str(run.get("title") or ""), str(run.get("brief") or "")]).lower()
        is_short = target_format == "shorts" or (
            str(run.get("mode") or "").lower() == "youtube"
            and "short" in brief_text
            and bool(seconds and seconds <= 180)
        )
        if seconds and is_short:
            # A Short's spoken narration is ~2.5 words/sec. The artifact also
            # contains headings, on-screen text and the fact table, so add a
            # fixed structural allowance while keeping the old 160-word floor
            # for 60s+ Shorts and all long-form runs.
            contract["min_words"] = max(70, min(160, int(round(seconds * 2.0)) + 55))
    return contract


def _validate_artifact(stage, text):
    """Deterministic artifact validation for one SCRIBE stage."""
    raw = "" if text is None else str(text)
    stripped = raw.strip()
    words = len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’_-]*", stripped))
    min_words = int(stage.get("min_words") or 1)
    checks = [
        {
            "name": "non_empty",
            "ok": bool(stripped),
            "detail": "%d characters" % len(stripped),
        },
        {
            "name": "min_words",
            "ok": words >= min_words,
            "detail": "%d words (minimum %d)" % (words, min_words),
        },
    ]
    secrets = []
    try:
        secrets = execenv.scan_for_secrets(raw)
    except Exception:
        secrets = []
    checks.append({
        "name": "no_secret_patterns",
        "ok": not secrets,
        "detail": "%d credential pattern(s)" % len(secrets) if secrets else "none found",
    })
    missing_sections = [
        section for section in stage.get("required_sections") or ()
        if section.lower() not in stripped.lower()
    ]
    report = {
        "stage_id": stage["id"],
        "contract_version": SCRIBE_VERSION,
        "ok": all(item["ok"] for item in checks),
        "checks": checks,
        "word_count": words,
        "char_count": len(raw),
        "section_check": {
            "expected": list(stage.get("required_sections") or ()),
            "missing": missing_sections,
            "complete": not missing_sections,
            "advisory": True,
        },
    }
    if secrets:
        report["quarantined"] = True
    return report


# ---------------------------------------------------------------------------
# Verified style hooks (16 video-style skills)
# ---------------------------------------------------------------------------
def _style_templates():
    from . import cosmos_video_templates

    listing = cosmos_video_templates.list_templates(category="video_style_template")
    return list(listing.get("templates") or [])


def styles(division=None):
    """Return the 16 verified video-style skills as selectable style hooks."""
    rows = []
    for template in _style_templates():
        rows.append({
            "skill_id": template["id"],
            "name": template.get("title") or template.get("name") or template["id"],
            "version": template.get("version") or "1.0.0",
            "description": template.get("description") or "",
            "category": template.get("category"),
            "template_pack": template.get("template_pack"),
            "enabled": bool(template.get("enabled", True)),
            "validation_status": template.get("validation_status"),
            "source": "canonical_skill_registry",
            "hook_mode": "instructions_only",
            "executable_command": None,
            "note": (
                "Verified video-style skill with no executable command. Used as a "
                "style hook: its SKILL.md instructions are applied to the "
                "style_adaptation stage and validated through skill_access."
            ),
        })
    return {
        "ok": True,
        "count": len(rows),
        "division": division or "all",
        "source": "vault/Skills + data/skill_registry.json",
        "styles": rows,
    }


def _require_style_skill(skill_id):
    from . import cosmos_video_templates

    skill_id = str(skill_id or "").strip()
    if not skill_id:
        raise ScribeError("style_skill_required", "style_skill_id is required.", 400)
    listing = cosmos_video_templates.list_templates(category="video_style_template")
    for template in listing.get("templates") or []:
        if template.get("id") == skill_id:
            return template
    raise ScribeError(
        "invalid_style_skill",
        "Choose one of the 16 verified video-style skills from GET /api/cosmos/scribe/styles.",
        400,
    )


# ---------------------------------------------------------------------------
# Public capability descriptors
# ---------------------------------------------------------------------------
def capabilities(agent_id=None, division=None):
    agent_id = (str(agent_id).strip().lower() if agent_id else None)
    division = (str(division).strip().lower() if division else None)
    if division and division not in MODES:
        division = None
    accessible = list(cosmos_registry.AGENT_ORDER) + ["genesis", "owner"]
    return {
        "ok": True,
        "id": SCRIBE_ID,
        "name": SCRIBE_NAME,
        "version": SCRIBE_VERSION,
        "role": "Shared Scriptwriting Intelligence",
        "description": (
            "Model-independent 16-stage scriptwriting workflow for YouTube and Ads "
            "deliverables. Available to every COSMOS intelligence without duplicating "
            "agents, skills or credentials."
        ),
        "model_independent": True,
        "shared": True,
        "division_scope": "shared",
        "accessible_by": accessible,
        "request_agent_id": agent_id,
        "request_division": division,
        "modes": list(MODES),
        "stage_count": len(STAGE_DEFS),
        "stages": stages(division=division),
        "style_hooks": {
            "count": len(_style_templates()),
            "endpoint": "/api/cosmos/scribe/styles",
            "note": "Verified 16 skill pack exposed as instructions-only style hooks.",
        },
        "model_policy": {
            "source": "central text model registry + free-first framework router",
            "default_policy": "free_first",
            "silent_paid_fallback": False,
            "stop_when_free_exhausted": True,
            "per_stage_models": True,
        },
        "skill_integration": {
            "canonical_flow": [
                "resolve_skill", "load_skill", "execute_skill",
                "validate_output", "release_skill_context",
            ],
            "verified_style_skills": len(_style_templates()),
            "records_endpoint": "/api/cosmos/scribe/records",
        },
        "endpoints": {
            "capabilities": "/api/cosmos/scribe",
            "stages": "/api/cosmos/scribe/stages",
            "styles": "/api/cosmos/scribe/styles",
            "runs": "/api/cosmos/scribe/runs",
            "records": "/api/cosmos/scribe/records",
        },
        "note": (
            "SCRIBE is a shared capability, not a sixth agent. Any intelligence can "
            "create a run, execute stages, apply style hooks and read records."
        ),
    }


def stages(division=None):
    norm = str(division or "").strip().lower()
    rows = []
    for index, stage in enumerate(STAGE_DEFS, start=1):
        if norm in MODES and norm not in stage["modes"]:
            continue
        rows.append({
            "id": stage["id"],
            "order": index,
            "label": stage["label"],
            "title": stage["label"],
            "objective": stage["objective"],
            "instructions": stage["instructions"],
            "modes": list(stage["modes"]),
            "required_sections": list(stage["required_sections"]),
            "min_words": stage["min_words"],
            "contract_version": SCRIBE_VERSION,
        })
    return rows


# summary() only needs totals, but the stores are large (runs.json is tens of
# MB) and were parsed on every COSMOS overview request. Cache the counts until
# the store file changes. Saves replace the file atomically (new inode,
# mtime and size), so the stat key detects every write.
_SUMMARY_CACHE_LOCK = threading.Lock()
_RUNS_COUNTS_CACHE = {"key": None, "value": (0, 0)}
_RECORDS_COUNT_CACHE = {"key": None, "value": 0}


def _store_version_key(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_ino, st.st_mtime_ns, st.st_size)


def _runs_counts():
    key = _store_version_key(RUNS_FILE)
    if key is not None:
        with _SUMMARY_CACHE_LOCK:
            if _RUNS_COUNTS_CACHE["key"] == key:
                return _RUNS_COUNTS_CACHE["value"]
    try:
        runs = _read_runs()
    except Exception:
        runs = []
    value = (len(runs), sum(1 for run in runs if run.get("status") == "completed"))
    if key is not None:
        with _SUMMARY_CACHE_LOCK:
            _RUNS_COUNTS_CACHE["key"] = key
            _RUNS_COUNTS_CACHE["value"] = value
    return value


def _records_count():
    key = _store_version_key(RECORDS_FILE)
    if key is not None:
        with _SUMMARY_CACHE_LOCK:
            if _RECORDS_COUNT_CACHE["key"] == key:
                return _RECORDS_COUNT_CACHE["value"]
    try:
        records = _read_records()
    except Exception:
        records = []
    value = len(records)
    if key is not None:
        with _SUMMARY_CACHE_LOCK:
            _RECORDS_COUNT_CACHE["key"] = key
            _RECORDS_COUNT_CACHE["value"] = value
    return value


def summary():
    """Compact summary for COSMOS overview / integration payloads."""
    runs_total, completed = _runs_counts()
    records_total = _records_count()
    return {
        "id": SCRIBE_ID,
        "name": SCRIBE_NAME,
        "version": SCRIBE_VERSION,
        "shared": True,
        "model_independent": True,
        "modes": list(MODES),
        "stage_count": len(STAGE_DEFS),
        "style_hooks_count": len(_style_templates()),
        "runs": runs_total,
        "completed_runs": completed,
        "records": records_total,
        "capabilities_endpoint": "/api/cosmos/scribe",
    }


# ---------------------------------------------------------------------------
# Context snapshots (mode-specific, self-contained per run)
# ---------------------------------------------------------------------------
def _youtube_context(channel_id):
    from . import cosmos_config
    from . import youtube_channels

    if channel_id:
        channel = youtube_channels.get_channel(channel_id)
    else:
        try:
            config = cosmos_config.config_public()
            chosen = config.get("active_youtube_channel_id")
        except Exception:
            chosen = None
        try:
            if chosen:
                channel = youtube_channels.get_channel(chosen)
            else:
                channel = youtube_channels.active_channel()
        except Exception:
            channel = youtube_channels.active_channel()
    templates = cosmos_config.config_public()
    template_id = templates.get("active_youtube_template_id")
    template = None
    try:
        template = cosmos_config.get_template("youtube", template_id) if template_id else None
    except Exception:
        template = None
    snapshot = {
        "domain": "youtube",
        "editorial_profile": {
            "id": channel.get("id"),
            "name": channel.get("name"),
            "tagline": channel.get("tagline"),
            "description": channel.get("description"),
            "content_niche": channel.get("content_niche"),
            "target_audience": channel.get("target_audience"),
            "audience_age_focus": channel.get("audience_age_focus"),
            "language": channel.get("language"),
            "content_pillars": common.public(channel.get("content_pillars") or []),
            "editorial_guidelines": channel.get("editorial_guidelines"),
            "content_cycle": common.public(channel.get("content_cycle") or {}),
            "default_voice": channel.get("default_voice"),
            "default_visual_style": channel.get("default_visual_style"),
            "narration_personality": channel.get("narration_personality"),
            "monetization_objective": channel.get("monetization_objective"),
            # Profile ↔ video-style sync: the profile carries the selected
            # video style so the style_adaptation stage can apply its skill.
            "style_template_id": channel.get("style_template_id"),
        },
        "video_template": {
            "id": (template or {}).get("id"),
            "name": (template or {}).get("name"),
            "description": (template or {}).get("description"),
            "format": (template or {}).get("format"),
            "video_style": (template or {}).get("video_style"),
            "script_direction": (template or {}).get("script_direction"),
            "visual_approach": (template or {}).get("visual_approach"),
        } if template else None,
        "connected_channel_mutated": False,
    }
    return snapshot, channel.get("id")


def _ads_context(template_id, product=None):
    from . import cosmos_config

    config = cosmos_config.config_public()
    chosen = template_id or config.get("active_ads_template_id")
    template = None
    try:
        template = cosmos_config.get_template("ads", chosen) if chosen else None
    except Exception:
        template = None
    snapshot = {
        "domain": "ads",
        "ads_template": common.public(template) if template else None,
        "product": common.public(product) if isinstance(product, dict) else (str(product).strip() if product else None),
        "platforms": common.public((template or {}).get("target_platforms") or []),
    }
    return snapshot, None


def _normalize_brief(body, mode):
    raw_brief = body.get("brief")
    if isinstance(raw_brief, dict):
        parts = []
        for key, value in raw_brief.items():
            if value in (None, "", [], {}):
                continue
            if isinstance(value, (dict, list)):
                value = json.dumps(value, ensure_ascii=False)
            parts.append("%s: %s" % (str(key).replace("_", " ").title(), value))
        brief_text = "\n".join(parts)
    else:
        brief_text = raw_brief
    brief_text = common.clean_text(brief_text, "Brief", MAX_BRIEF_CHARS)
    title = common.clean_text(body.get("title") or body.get("topic"), "Title", 240)
    if not brief_text and title:
        brief_text = title
    if not brief_text:
        raise ScribeError("brief_required", "A brief (or title) is required to start a SCRIBE run.", 400)
    if not title:
        first = brief_text.splitlines()[0].strip()
        title = (first[:80] + "…") if len(first) > 80 else (first or "Untitled SCRIBE run")
    return brief_text, title


def _normalize_stage_models(value):
    if value in (None, {}):
        return {}
    if not isinstance(value, dict):
        raise ScribeError("invalid_stage_models", "stage_models must be an object keyed by stage id.", 400)
    result = {}
    for stage_id, entry in value.items():
        stage_id = common.clean_text(stage_id, "Stage id", 60).lower()
        if stage_id not in STAGE_BY_ID:
            raise ScribeError(
                "invalid_stage", "Unknown stage '%s' in stage_models." % stage_id, 400,
            )
        if isinstance(entry, str):
            model = common.clean_text(entry, "Model", 200)
            if model:
                result[stage_id] = {"model": model, "agent_id": None}
            continue
        if not isinstance(entry, dict):
            raise ScribeError(
                "invalid_stage_models",
                "stage_models.%s must be a model string or {model, agent_id}." % stage_id,
                400,
            )
        model = common.clean_text(entry.get("model") or entry.get("model_id"), "Model", 200)
        agent_id = common.clean_text(entry.get("agent_id"), "Agent", 80).lower() or None
        if model or agent_id:
            result[stage_id] = {"model": model or None, "agent_id": agent_id}
    return result


def _validate_intelligence(value):
    text = common.clean_text(value, "Intelligence", 60).lower()
    if not text:
        return None
    allowed = set(cosmos_registry.AGENT_ORDER) | {"scribe", "genesis", "owner"}
    if text not in allowed:
        raise ScribeError(
            "unknown_intelligence",
            "intelligence must be a COSMOS intelligence or scribe/genesis/owner.",
            400,
        )
    return text


# ---------------------------------------------------------------------------
# Run lifecycle
# ---------------------------------------------------------------------------
def create_run(body):
    if not isinstance(body, dict):
        raise ScribeError("invalid_run", "Run payload must be a JSON object.", 400)
    mode = str(body.get("mode") or body.get("division") or "").strip().lower()
    if mode not in MODES:
        raise ScribeError("mode_required", "mode is required and must be youtube or ads.", 400)
    brief_text, title = _normalize_brief(body, mode)
    intelligence = _validate_intelligence(body.get("intelligence") or body.get("requested_by"))
    stage_models = _normalize_stage_models(body.get("stage_models"))
    style_skill_id = common.clean_text(body.get("style_skill_id") or body.get("style_id"), "Style skill", 120) or None
    if style_skill_id:
        _require_style_skill(style_skill_id)
    channel_id = common.clean_text(body.get("channel_id"), "Channel", 80) or None
    template_id = common.clean_text(body.get("template_id"), "Template", 120) or None
    if mode == "youtube":
        snapshot, channel_id = _youtube_context(channel_id)
        if template_id:
            from . import cosmos_config
            try:
                template = cosmos_config.get_template("youtube", template_id)
            except Exception:
                template = None
            if template:
                snapshot["video_template"] = {
                    "id": template.get("id"),
                    "name": template.get("name"),
                    "description": template.get("description"),
                    "format": template.get("format"),
                    "video_style": template.get("video_style"),
                    "script_direction": template.get("script_direction"),
                    "visual_approach": template.get("visual_approach"),
                }
    else:
        snapshot, channel_id = _ads_context(template_id, body.get("product"))

    # Profile ↔ video-style sync: a YouTube run without an explicit hook uses
    # the video style carried on the editorial profile (kept in step with the
    # selected video template by cosmos_config.set_active_template).
    if mode == "youtube" and not style_skill_id:
        sync_candidate = ((snapshot.get("editorial_profile") or {}).get("style_template_id")) or None
        if sync_candidate:
            try:
                _require_style_skill(sync_candidate)
                style_skill_id = sync_candidate
            except ScribeError:
                style_skill_id = None

    sources = common.clean_text(body.get("source_notes") or body.get("sources"), "Source notes", MAX_SOURCES_CHARS)
    model = common.clean_text(body.get("model") or body.get("model_id"), "Model", 200) or None
    agent_id = common.clean_text(body.get("agent_id"), "Agent", 80).lower() or None
    if agent_id and agent_id in cosmos_registry.AGENT_ORDER:
        # Intelligence ids are context, not execution runtime agents. Keep the
        # runtime agent blank so the router resolves it from the model.
        if not body.get("runtime_agent_id"):
            agent_id = None
    constraints = common.clean_str_list(body.get("constraints"), "Constraints", 20, 300)
    extra = common.clean_text(body.get("audience") or body.get("target_audience"), "Audience", 600)
    offer = common.clean_text(body.get("offer"), "Offer", 1200)
    target_format = common.clean_text(body.get("target_format") or body.get("format"), "Target format", 30).lower()
    if target_format not in ("", "youtube", "longform", "shorts"):
        target_format = ""
    if target_format == "youtube":
        target_format = "longform"
    target_duration_sec = None
    target_duration_min = None
    try:
        if body.get("target_duration_sec") not in (None, ""):
            target_duration_sec = max(5, min(180, int(body.get("target_duration_sec"))))
    except (TypeError, ValueError):
        target_duration_sec = None
    try:
        if body.get("target_duration_min") not in (None, ""):
            target_duration_min = max(1, min(120, int(body.get("target_duration_min"))))
    except (TypeError, ValueError):
        target_duration_min = None

    stamp = common.now()
    run = {
        "id": common.new_id("scr_"),
        "scribe_version": SCRIBE_VERSION,
        "mode": mode,
        "division": mode,
        "title": title,
        "brief": brief_text,
        "audience": extra,
        "offer": offer,
        "sources": sources,
        "constraints": constraints,
        "target_format": target_format or None,
        "target_duration_sec": target_duration_sec,
        "target_duration_min": target_duration_min,
        "intelligence": intelligence,
        "agent_id": agent_id,
        "channel_id": channel_id,
        "template_id": template_id,
        "style_skill_id": style_skill_id,
        "model": model,
        "stage_models": stage_models,
        "context_snapshot": snapshot,
        "status": "draft",
        "current_stage": STAGE_IDS[0],
        "stages": [
            {
                "stage_id": stage["id"],
                "order": index,
                "label": stage["label"],
                "status": "pending",
                "artifact": None,
                "artifact_path": None,
                "artifact_sha256": None,
                "artifact_bytes": None,
                "word_count": None,
                "model": None,
                "agent_id": None,
                "provider": None,
                "billing": None,
                "validation": None,
                "error": None,
                "skill_hook": None,
                "started_at": None,
                "started_iso": None,
                "completed_at": None,
                "completed_iso": None,
            }
            for index, stage in enumerate(STAGE_DEFS, start=1)
        ],
        "skill_hooks": [],
        "created_at": stamp,
        "created_iso": common.iso(stamp),
        "updated_at": stamp,
        "updated_iso": common.iso(stamp),
    }
    with common.acquire():
        runs = _read_runs()
        runs.append(run)
        _save_runs(runs)
    return common.public(run)


def list_runs(mode=None, status=None, limit=50):
    mode = str(mode or "").strip().lower() or None
    status = str(status or "").strip().lower() or None
    try:
        limit = max(1, min(200, int(limit)))
    except (TypeError, ValueError):
        limit = 50
    with common.acquire():
        runs = _read_runs()
    rows = []
    for run in sorted(runs, key=lambda item: item.get("created_at") or 0, reverse=True):
        if mode and run.get("mode") != mode:
            continue
        if status and run.get("status") != status:
            continue
        stages_state = run.get("stages") or []
        rows.append({
            "id": run.get("id"),
            "title": run.get("title"),
            "mode": run.get("mode"),
            "status": run.get("status"),
            "current_stage": run.get("current_stage"),
            "stage_count": len(stages_state),
            "completed_stages": sum(1 for stage in stages_state if stage.get("status") == "completed"),
            "style_skill_id": run.get("style_skill_id"),
            "model": run.get("model"),
            "intelligence": run.get("intelligence"),
            "created_iso": run.get("created_iso"),
            "updated_iso": run.get("updated_iso"),
        })
        if len(rows) >= limit:
            break
    return {"ok": True, "count": len(rows), "runs": rows}


def get_run(run_id):
    with common.acquire():
        run = _find_run(_read_runs(), run_id)
    if not run:
        raise ScribeError("run_not_found", "SCRIBE run not found.", 404)
    return common.public(run)


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------
def _mode_guidance(mode):
    if mode == "youtube":
        return (
            "MODE: YOUTUBE. Produce a YouTube script deliverable aligned with the "
            "editorial profile and video template below. Editorial profiles are "
            "independent from the connected YouTube account; never claim to change "
            "the channel, and never invent channel analytics or subscriber data."
        )
    return (
        "MODE: ADS. Produce a short-form advertising script aligned with the Ads "
        "template and product context below. Use only supplied product facts. "
        "Never invent prices, merchants, affiliate links, discounts, reviews or "
        "performance claims; keep required advertising/affiliate disclosures explicit."
    )


def _prior_context(run, stage_id):
    order = STAGE_ORDER[stage_id]
    chunks = []
    for stage_state in run.get("stages") or []:
        if stage_state.get("order", 0) >= order:
            continue
        if stage_state.get("status") != "completed" or not stage_state.get("artifact"):
            continue
        label = stage_state.get("label") or stage_state.get("stage_id")
        text = str(stage_state.get("artifact") or "").strip()
        preview = text[:MAX_ARTIFACT_PREVIEW]
        if len(text) > len(preview):
            preview += "\n[truncated — %d chars total]" % len(text)
        chunks.append("### %s (%s)\n%s" % (label, stage_state.get("stage_id"), preview))
    joined = "\n\n".join(chunks)
    if len(joined) > MAX_PRIOR_CONTEXT:
        joined = joined[-MAX_PRIOR_CONTEXT:]
    return joined


def _style_instruction_text(skill_id):
    if not skill_id:
        return ""
    try:
        from . import cosmos_video_templates

        template = cosmos_video_templates.get_template(skill_id, include_skill_md=True)
        skill_md = str(template.get("skill_md") or "").strip()
        if len(skill_md) > MAX_STYLE_INSTRUCTIONS:
            skill_md = skill_md[:MAX_STYLE_INSTRUCTIONS] + "\n[truncated]"
        return skill_md
    except Exception:
        return ""


def _build_messages(run, stage, style_instructions=""):
    stage = _effective_stage(stage, run)
    context_json = json.dumps(run.get("context_snapshot") or {}, ensure_ascii=False, indent=2)
    if len(context_json) > 9000:
        context_json = context_json[:9000] + "\n[truncated]"
    system = (
        "You are SCRIBE, the shared model-independent Scriptwriting Intelligence "
        "inside DENNIS Agent OS COSMOS (contract v%s).\n"
        "You are executing one stage contract: %s — %s (order %d of %d).\n\n"
        "Stage objective:\n%s\n\n"
        "Stage instructions:\n%s\n\n"
        "Hard honesty rules:\n%s\n\n"
        "Output contract:\n"
        "- Return a production-ready Markdown document for this stage only.\n"
        "- Use these section headings verbatim: %s.\n"
        "- Minimum length: roughly %d words (be concise but complete; never pad with filler).\n"
        "- Never claim external actions, renders, publishing or verification happened.\n"
        "- If the brief lacks a required fact, mark it UNVERIFIED or list it as an open question."
        % (
            SCRIBE_VERSION,
            stage["id"],
            stage["label"],
            STAGE_ORDER[stage["id"]],
            len(STAGE_DEFS),
            stage["objective"],
            stage["instructions"],
            HONESTY_RULES,
            ", ".join(stage["required_sections"]),
            stage["min_words"],
        )
    )
    lines = [
        _mode_guidance(run["mode"]),
        "RUN TITLE: %s" % run.get("title"),
        "REQUESTED BY INTELLIGENCE: %s" % (run.get("intelligence") or "owner/shared"),
        "",
        "OWNER BRIEF:",
        run.get("brief") or "",
    ]
    if run.get("audience"):
        lines.extend(["", "TARGET AUDIENCE (owner supplied):", run["audience"]])
    if run.get("offer"):
        lines.extend(["", "OFFER / CTA CONTEXT (owner supplied):", run["offer"]])
    if run.get("constraints"):
        lines.extend(["", "CONSTRAINTS:", "\n".join("- " + item for item in run["constraints"])])
    if run.get("sources"):
        lines.extend(["", "OWNER-SUPPLIED SOURCE NOTES:", run["sources"]])
    lines.extend(["", "CONFIGURATION SNAPSHOT:", context_json])
    prior = _prior_context(run, stage["id"])
    if prior:
        lines.extend(["", "PRIOR STAGE ARTIFACTS (maintain continuity; do not contradict verified facts):", prior])
    if stage["id"] == "style_adaptation":
        if run.get("style_skill_id"):
            lines.extend([
                "",
                "VERIFIED STYLE HOOK: %s" % run["style_skill_id"],
                "Apply the skill guidance below to the script style, pacing and production cues while preserving facts and disclosures:",
                style_instructions or "(skill guidance unavailable — describe the style adaptation from the selected video style template instead, and mark skill instructions as not loaded)",
            ])
        else:
            lines.extend([
                "",
                "No verified style hook was selected for this run. Adapt to the video template/format in the configuration snapshot and state that no style skill hook was applied.",
            ])
    if stage["id"] == "final_validation":
        completed = [
            item["stage_id"] for item in (run.get("stages") or [])
            if item.get("status") == "completed" and item.get("stage_id") != "final_validation"
        ]
        missing = [
            item["stage_id"] for item in (run.get("stages") or [])
            if item.get("status") != "completed" and item.get("stage_id") != "final_validation"
        ]
        lines.extend([
            "",
            "DETERMINISTIC WORKFLOW PRECHECK (authoritative):",
            "Completed prior stages: %s" % (", ".join(completed) or "none"),
            "Incomplete prior stages: %s" % (", ".join(missing) or "none"),
        ])
    lines.extend([
        "",
        "Now produce the Markdown artifact for stage '%s'." % stage["id"],
    ])
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n".join(lines)},
    ]


# ---------------------------------------------------------------------------
# Execution records (Phase 2 contract)
# ---------------------------------------------------------------------------
def _append_record(record):
    with common.acquire():
        records = _read_records()
        records.append(record)
        _save_records(records)
    return common.public(record)


def _stage_record(run, stage_state, stage_def, artifact_path, text, validation,
                  model_id, agent_id, provider, billing, status, error=None):
    stamp = common.now()
    artifact_hash = hashlib.sha256(str(text or "").encode("utf-8")).hexdigest() if text is not None else None
    inputs = {
        "run_id": run["id"],
        "stage_id": stage_def["id"],
        "mode": run.get("mode"),
        "brief_chars": len(run.get("brief") or ""),
        "source_chars": len(run.get("sources") or ""),
        "prior_completed": [
            item["stage_id"] for item in (run.get("stages") or [])
            if item.get("status") == "completed" and item.get("order", 0) < stage_state["order"]
        ],
        "style_skill_id": run.get("style_skill_id"),
    }
    return {
        "id": common.new_id("srec_"),
        "kind": "scribe_stage_contract",
        "skill_id": "scribe/%s" % stage_def["id"],
        "skill_version": SCRIBE_VERSION,
        "command": "stage_contract:generate+validate",
        "inputs": inputs,
        "output_artifact": artifact_path,
        "artifact_sha256": artifact_hash,
        "artifact_bytes": len(str(text or "").encode("utf-8")) if text is not None else 0,
        "status": status,
        "model": model_id,
        "agent_id": agent_id,
        "provider": provider,
        "billing": billing,
        "dependencies": [],
        "dependency_check": {"ok": True, "mandatory": [], "missing_mandatory": []},
        "validation_result": validation,
        "error": error,
        "run_id": run.get("id"),
        "stage_id": stage_def["id"],
        "order": stage_state.get("order"),
        "timestamp": common.iso(stamp),
        "timestamp_epoch": stamp,
    }


def _complete_stage(messages, *, run, stage_id, model_id=None, agent_id=None,
                    complete_fn=None, temperature=0.6, max_tokens=4000, timeout=240):
    """Route one stage completion.

    Model-independent by construction: explicit ``complete_fn`` hook wins
    (tests/integrations), otherwise the central free-first framework router
    is used with the task identity ``scribe.<stage_id>``.
    """
    if complete_fn is not None:
        return complete_fn(
            messages,
            model_id=model_id,
            agent_id=agent_id,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
        )
    from . import framework_router

    return framework_router.complete(
        task="scribe.%s" % stage_id,
        role="scribe",
        intelligence=run.get("intelligence"),
        division=run.get("mode"),
        messages=messages,
        requested_model=model_id,
        requested_agent_id=agent_id,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=timeout,
    )


def _style_hook_record(run, stage_state, stage_def, skill_id, artifact_path, text,
                       resolved, loaded, deps, execution, validation, released,
                       model_id, agent_id, status, error=None):
    stamp = common.now()
    dependencies = []
    for bucket in ("mandatory", "conditional", "external"):
        for item in deps.get(bucket) or []:
            row = dict(item)
            row["kind"] = row.get("kind") or bucket
            dependencies.append(row)
    return {
        "id": common.new_id("srec_"),
        "kind": "verified_style_skill_hook",
        "skill_id": skill_id,
        "skill_version": resolved.get("version") or "1.0.0",
        "command": "instruction_only" if (execution or {}).get("status") == "instructions_only" else "execute_skill",
        "inputs": {
            "run_id": run["id"],
            "stage_id": stage_def["id"],
            "style_skill_id": skill_id,
            "instruction_length": (execution or {}).get("instruction_length"),
            "artifact_sha256": hashlib.sha256(str(text or "").encode("utf-8")).hexdigest(),
        },
        "output_artifact": artifact_path,
        "artifact_sha256": hashlib.sha256(str(text or "").encode("utf-8")).hexdigest(),
        "artifact_bytes": len(str(text or "").encode("utf-8")),
        "status": status,
        "model": model_id,
        "agent_id": agent_id,
        "provider": None,
        "billing": None,
        "dependencies": dependencies,
        "dependency_check": {
            "ok": bool(deps.get("ok")),
            "missing_mandatory": list(deps.get("missing_mandatory") or []),
        },
        "validation_result": validation,
        "execution_result": {
            "status": (execution or {}).get("status"),
            "message": (execution or {}).get("message"),
            "instruction_length": (execution or {}).get("instruction_length"),
        },
        "skill_context": {
            "context_id": loaded.get("context_id"),
            "released": bool(released),
            "loaded_version": loaded.get("version"),
            "consumption": loaded.get("consumption") or [],
        },
        "error": error,
        "run_id": run.get("id"),
        "stage_id": stage_def["id"],
        "order": stage_state.get("order"),
        "timestamp": common.iso(stamp),
        "timestamp_epoch": stamp,
    }


def apply_style_hook(run_id, stage_id, skill_id, model_id=None, agent_id=None):
    """Run the canonical skill_access pipeline for one verified style hook.

    Flow: resolve_skill -> check_dependencies -> load_skill -> execute_skill
    (instructions-only; no executable command exists) -> validate_output on the
    stage artifact -> release_skill_context. A record with every Phase 2 field
    is persisted whether the validation passes or fails.
    """
    template = _require_style_skill(skill_id)
    skill_id = template["id"]
    with common.acquire():
        runs = _read_runs()
        run = _find_run(runs, run_id)
        if not run:
            raise ScribeError("run_not_found", "SCRIBE run not found.", 404)
        stage_state = _find_stage(run, stage_id)
        if not stage_state:
            raise ScribeError("stage_not_found", "SCRIBE stage not found.", 404)
        if stage_state.get("status") != "completed" or not stage_state.get("artifact_path"):
            raise ScribeError(
                "artifact_missing",
                "Run the stage first; a style hook validates an existing stage artifact.",
                409,
            )
        artifact_path = stage_state["artifact_path"]
    if not os.path.isfile(artifact_path):
        raise ScribeError("artifact_missing", "Stage artifact file is missing from disk.", 409)
    with open(artifact_path, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    stage_def = STAGE_BY_ID.get(stage_id)

    resolved = None
    loaded = None
    deps = {"ok": False, "mandatory": [], "conditional": [], "external": [], "missing_mandatory": []}
    execution = None
    validation = None
    context_id = None
    released = False
    error_text = None
    status = "failed"
    try:
        resolved = skill_access.resolve_skill(skill_id)
        deps = skill_access.check_dependencies(skill_id)
        loaded = skill_access.load_skill(skill_id, agent_id="scribe")
        context_id = loaded["context_id"]
        execution = skill_access.execute_skill(context_id)
        if execution.get("status") == "instructions_only":
            validation = skill_access.validate_output(context_id, artifact_text=text, contract=None)
            if validation.get("ok") and deps.get("ok"):
                status = "completed"
            else:
                status = "validation_failed"
        elif execution.get("status") == "approval_required":
            status = "approval_required"
            validation = {"ok": False, "checks": [], "detail": "Execution requires approval."}
        else:
            validation = skill_access.validate_output(context_id, artifact_text=text, contract=None)
            status = "completed" if validation.get("ok") else "validation_failed"
    except skill_access.SkillAccessError as exc:
        error_text = "%s: %s" % (exc.code, exc.message)
        if validation is None:
            validation = {"ok": False, "checks": [], "detail": error_text}
        if context_id:
            try:
                skill_access.release_skill_context(context_id)
                released = True
            except Exception:
                pass
            context_id = None
        record = _style_hook_record(
            run, stage_state, stage_def, skill_id, artifact_path, text,
            resolved or {"version": template.get("version") or "1.0.0"},
            {"context_id": loaded.get("context_id") if loaded else None,
             "version": (loaded or {}).get("version") or template.get("version"),
             "consumption": (loaded or {}).get("consumption") or []},
            deps, execution, validation, released,
            model_id or stage_state.get("model"),
            agent_id or stage_state.get("agent_id"),
            "failed", error_text,
        )
        _append_record(record)
        raise ScribeError(exc.code, exc.message, exc.status, detail={"record_id": record["id"]})
    finally:
        if context_id and not released:
            try:
                skill_access.release_skill_context(context_id)
                released = True
            except Exception:
                pass

    record = _style_hook_record(
        run, stage_state, stage_def, skill_id, artifact_path, text,
        resolved or {}, loaded or {}, deps, execution, validation or {"ok": False, "checks": []},
        released, model_id or stage_state.get("model"),
        agent_id or stage_state.get("agent_id"), status, error_text,
    )
    _append_record(record)
    with common.acquire():
        runs = _read_runs()
        saved = _find_run(runs, run_id)
        if saved:
            for item in saved.get("stages") or []:
                if item.get("stage_id") == stage_id:
                    item["skill_hook"] = {
                        "skill_id": skill_id,
                        "skill_version": record["skill_version"],
                        "status": status,
                        "record_id": record["id"],
                        "command": record["command"],
                        "validated": bool((validation or {}).get("ok")),
                        "timestamp": record["timestamp"],
                    }
                    item["style_skill_id"] = skill_id
                    break
            saved.setdefault("skill_hooks", []).append({
                "skill_id": skill_id,
                "skill_version": record["skill_version"],
                "stage_id": stage_id,
                "status": status,
                "record_id": record["id"],
                "command": record["command"],
                "validated": bool((validation or {}).get("ok")),
                "timestamp": record["timestamp"],
            })
            saved["updated_at"] = common.now()
            saved["updated_iso"] = _now_iso()
            _save_runs(runs)
    return {"ok": status == "completed", "record": record}


def run_stage(run_id, stage_id, body=None, complete_fn=None):
    """Execute one SCRIBE stage contract and persist artifact + records."""
    body = body if isinstance(body, dict) else {}
    stage_id = str(stage_id or "").strip().lower()
    if stage_id not in STAGE_BY_ID:
        raise ScribeError("stage_not_found", "Unknown SCRIBE stage '%s'." % stage_id, 404)
    stage_def = STAGE_BY_ID[stage_id]

    with common.acquire():
        runs = _read_runs()
        run = _find_run(runs, run_id)
        if not run:
            raise ScribeError("run_not_found", "SCRIBE run not found.", 404)
    stage_state = _find_stage(run, stage_id)
    rerun = bool(body.get("rerun"))
    if stage_state.get("status") == "completed" and not rerun:
        raise ScribeError(
            "stage_already_completed",
            "Stage '%s' already completed. Pass rerun=true to regenerate it." % stage_id,
            409,
        )
    if stage_state.get("status") == "running":
        raise ScribeError("stage_busy", "Stage '%s' is already running." % stage_id, 409)
    prior_incomplete = [
        item["stage_id"] for item in (run.get("stages") or [])
        if item.get("order", 0) < stage_state.get("order", 0) and item.get("status") != "completed"
    ]
    force = bool(body.get("force"))
    if prior_incomplete and not force:
        raise ScribeError(
            "prior_stage_incomplete",
            "Complete earlier stages first (or pass force=true): %s" % ", ".join(prior_incomplete),
            409,
        )

    # Per-stage model resolution: body override > stage_models > run model.
    override = _normalize_stage_models({stage_id: body}) if any(
        body.get(key) for key in ("model", "model_id", "agent_id")
    ) else {}
    configured = run.get("stage_models", {}).get(stage_id) or {}
    model_id = (
        (override.get(stage_id) or {}).get("model")
        or configured.get("model")
        or run.get("model")
    )
    agent_id = (
        (override.get(stage_id) or {}).get("agent_id")
        or configured.get("agent_id")
        or (run.get("agent_id") if not configured else None)
    )
    if body.get("agent_id") and body.get("runtime_agent_id"):
        agent_id = common.clean_text(body.get("agent_id"), "Agent", 80).lower() or None
    if body.get("runtime_agent_id"):
        agent_id = common.clean_text(body.get("runtime_agent_id"), "Runtime agent", 80).lower() or agent_id
    temperature = common.clamp_float(body.get("temperature", run.get("temperature", 0.6)), 0.0, 2.0, 0.6)
    max_tokens = common.clamp_int(body.get("max_tokens", 4000), 256, 16000, 4000)
    try:
        timeout = common.clamp_int(body.get("timeout", 240), 30, 600, 240)
    except ScribeError:
        timeout = 240

    style_instructions = ""
    if stage_id == "style_adaptation" and run.get("style_skill_id"):
        style_instructions = _style_instruction_text(run["style_skill_id"])

    messages = _build_messages(run, stage_def, style_instructions=style_instructions)

    started = common.now()
    with common.acquire():
        runs = _read_runs()
        target = _find_run(runs, run_id)
        state = _find_stage(target, stage_id)
        state["status"] = "running"
        state["started_at"] = started
        state["started_iso"] = common.iso(started)
        state["error"] = None
        state["validation"] = None
        state["artifact"] = None
        state["artifact_path"] = None
        state["artifact_sha256"] = None
        state["model"] = model_id
        state["agent_id"] = agent_id
        state["provider"] = None
        state["billing"] = None
        target["status"] = "in_progress"
        target["current_stage"] = stage_id
        target["updated_at"] = started
        target["updated_iso"] = common.iso(started)
        _save_runs(runs)

    error_payload = None
    try:
        result = _complete_stage(
            messages,
            run=run,
            stage_id=stage_id,
            model_id=model_id,
            agent_id=agent_id,
            complete_fn=complete_fn,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
        )
    except Exception as exc:  # persist honest failure state then surface
        code = getattr(exc, "code", None) or "stage_execution_failed"
        message = str(getattr(exc, "message", None) or exc)[:600]
        status_code = getattr(exc, "status", 502)
        error_payload = {
            "code": code,
            "message": message,
            "detail": getattr(exc, "detail", None),
            "status": status_code,
        }
        validation = {"ok": False, "checks": [{"name": "completion", "ok": False, "detail": message}]}
        with common.acquire():
            runs = _read_runs()
            target = _find_run(runs, run_id)
            state = _find_stage(target, stage_id)
            state["status"] = "failed"
            state["error"] = {"code": code, "message": message}
            state["validation"] = validation
            state["completed_at"] = common.now()
            state["completed_iso"] = _now_iso()
            target["status"] = "failed"
            target["last_error"] = {"stage_id": stage_id, "code": code, "message": message}
            target["updated_at"] = common.now()
            target["updated_iso"] = _now_iso()
            _save_runs(runs)
        record = _stage_record(
            run, stage_state, stage_def, None, None, validation,
            model_id, agent_id, None, None, "failed",
            error={"code": code, "message": message},
        )
        _append_record(record)
        if isinstance(exc, ScribeError):
            raise
        raise ScribeError(code, message, status_code if 400 <= status_code <= 599 else 502,
                          detail={"record_id": record["id"], **(getattr(exc, "detail", None) or {})})

    content = str((result or {}).get("content") or "").strip()
    selected_model = (result or {}).get("model") or model_id
    selected_agent = (result or {}).get("agent_id") or agent_id
    provider = (result or {}).get("provider")
    billing = (result or {}).get("billing")
    usage = (result or {}).get("usage") or {}
    routing = (result or {}).get("routing")

    validation = _validate_artifact(_effective_stage(stage_def, run), content)
    file_name = "%02d-%s.md" % (stage_state["order"], stage_id)
    artifact_path = _write_artifact(run_id, file_name, content)
    artifact_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()

    # A stage whose output failed hard validation is persisted but not marked
    # completed, and no hook can be applied on top of invalid text.
    stage_status = "completed" if validation["ok"] else "failed"
    error_payload = None if validation["ok"] else {
        "code": "artifact_validation_failed",
        "message": "The stage output failed deterministic validation checks.",
    }

    with common.acquire():
        runs = _read_runs()
        target = _find_run(runs, run_id)
        state = _find_stage(target, stage_id)
        state["status"] = stage_status
        state["artifact"] = content
        state["artifact_path"] = artifact_path
        state["artifact_sha256"] = artifact_hash
        state["artifact_bytes"] = len(content.encode("utf-8"))
        state["word_count"] = validation.get("word_count")
        state["model"] = selected_model
        state["agent_id"] = selected_agent
        state["provider"] = provider
        state["billing"] = billing
        state["validation"] = validation
        state["error"] = error_payload
        state["completed_at"] = common.now()
        state["completed_iso"] = _now_iso()
        if validation["ok"]:
            next_pending = next(
                (item["stage_id"] for item in target.get("stages") or []
                 if item.get("status") != "completed"),
                None,
            )
            target["current_stage"] = next_pending
            target["status"] = "completed" if next_pending is None else "in_progress"
            target.pop("last_error", None)
        else:
            target["status"] = "failed"
            target["last_error"] = {"stage_id": stage_id, **error_payload}
        target["updated_at"] = common.now()
        target["updated_iso"] = _now_iso()
        _save_runs(runs)

    record = _stage_record(
        run, stage_state, stage_def, artifact_path, content, validation,
        selected_model, selected_agent, provider, billing, stage_status,
        error=error_payload,
    )
    record["usage"] = usage
    if routing:
        record["routing"] = routing
    record = _append_record(record)

    hook_result = None
    if validation["ok"] and stage_id == "style_adaptation" and run.get("style_skill_id"):
        hook_result = apply_style_hook(
            run_id, stage_id, run["style_skill_id"],
            model_id=selected_model, agent_id=selected_agent,
        )

    if not validation["ok"]:
        raise ScribeError(
            "artifact_validation_failed",
            "Stage '%s' produced an artifact that failed validation; see record %s." % (stage_id, record["id"]),
            502,
            detail={"record_id": record["id"], "validation": validation,
                    "output_artifact": artifact_path},
        )

    fresh_run = get_run(run_id)
    stage_result = _find_stage(fresh_run, stage_id)
    return {
        "ok": True,
        "run": fresh_run,
        "stage": stage_result,
        "record": record,
        "style_hook": hook_result,
    }


def run_workflow(run_id, body=None, complete_fn=None, progress_hook=None):
    """Run pending stages in contract order until complete or first failure.

    ``body`` may contain ``to_stage`` to stop after a stage, ``stop_on_error``
    (default true), and completion options forwarded to each stage.

    ``progress_hook(stage_id, stages_done, stages_total)`` is called after
    every completed stage with REAL execution counts — callers (script_auto)
    surface it as live progress. Hook failures never break the workflow.
    """
    body = body if isinstance(body, dict) else {}
    to_stage = str(body.get("to_stage") or "").strip().lower() or None
    if to_stage and to_stage not in STAGE_BY_ID:
        raise ScribeError("stage_not_found", "Unknown to_stage '%s'." % to_stage, 404)
    stop_on_error = body.get("stop_on_error", True)
    with common.acquire():
        run = _find_run(_read_runs(), run_id)
    if not run:
        raise ScribeError("run_not_found", "SCRIBE run not found.", 404)
    executed = []
    stopped_at = None
    error = None
    total_stages = len(run.get("stages") or [])
    done_before = sum(
        1 for item in (run.get("stages") or []) if item.get("status") == "completed"
    )
    for item in list(run.get("stages") or []):
        stage_id = item["stage_id"]
        if item.get("status") == "completed":
            continue
        try:
            outcome = run_stage(run_id, stage_id, body=body, complete_fn=complete_fn)
            executed.append({"stage_id": stage_id, "status": "completed",
                             "record_id": (outcome.get("record") or {}).get("id")})
            if progress_hook:
                done_before += 1
                try:
                    progress_hook(stage_id, done_before, total_stages)
                except Exception:
                    pass  # progress surfacing must never break the workflow
        except ScribeError as exc:
            error = {"stage_id": stage_id, "code": exc.code, "message": exc.message,
                     "status": exc.status}
            executed.append({"stage_id": stage_id, "status": "failed", "code": exc.code})
            stopped_at = stage_id
            if stop_on_error:
                raise
            break
        if to_stage and stage_id == to_stage:
            break
    final_run = get_run(run_id)
    return {
        "ok": error is None and final_run.get("status") == "completed",
        "run": final_run,
        "executed": executed,
        "stopped_at": stopped_at,
        "error": error,
    }


# ---------------------------------------------------------------------------
# Records queries
# ---------------------------------------------------------------------------
def list_records(run_id=None, skill_id=None, kind=None, limit=200):
    try:
        limit = max(1, min(500, int(limit)))
    except (TypeError, ValueError):
        limit = 200
    with common.acquire():
        records = _read_records()
    rows = []
    for record in reversed(records):
        if run_id and record.get("run_id") != run_id:
            continue
        if skill_id and record.get("skill_id") != skill_id:
            continue
        if kind and record.get("kind") != kind:
            continue
        rows.append(record)
        if len(rows) >= limit:
            break
    return {"ok": True, "count": len(rows), "records": common.public(rows)}


def list_style_hook_records(limit=100):
    return list_records(kind="verified_style_skill_hook", limit=limit)
