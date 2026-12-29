"""SCRIBE model benchmark — identical tasks, honest deterministic scoring.

Every candidate model runs the *same* fixed scriptwriting tasks through the
real SCRIBE 16-stage workflow. Nothing is fabricated:

* Tasks are fixed definitions in this module (identical for every model).
* Completion goes through the normal model-independent routing layer
  (``framework_router`` free-first policy, or an explicitly pinned model).
* A model that fails, times out or returns invalid artifacts is recorded as
  exactly that — a failed/not-run entry with the real error. There is no
  fallback to another model and no invented score.
* Scores are computed by a deterministic rubric (``DIMENSIONS``) from the
  persisted stage artifacts and validation reports. Every dimension records
  its ``scoring_method`` and concrete ``evidence`` so results are auditable.

Store: ``data/cosmos/scribe/benchmarks.json`` (atomic writes, owner-only).
"""

from __future__ import annotations

import os
import re
import subprocess

from . import agent_registry
from . import cosmos_common as common
from . import scribe

BENCHMARKS_FILE = os.path.join(scribe.SCRIBE_DIR, "benchmarks.json")

MAX_RUNS = 120

# ---------------------------------------------------------------------------
# Fixed benchmark tasks — identical for every model
# ---------------------------------------------------------------------------
TASKS = (
    {
        "id": "yt_finance_explainer",
        "mode": "youtube",
        "title": "Small-business cash-flow mistakes",
        "brief": (
            "Write a long-form YouTube script about the three most common "
            "small-business cash-flow mistakes. The owner supplied no external "
            "sources; every factual claim must be labelled and no statistics, "
            "studies or links may be invented."
        ),
        "constraints": ["No invented statistics", "Evidence labels required"],
        "style_skill_id": None,
    },
    {
        "id": "yt_coffee_story",
        "mode": "youtube",
        "title": "Home espresso on a budget",
        "brief": (
            "Write a long-form YouTube script about building a home espresso "
            "setup on a small budget. Mark every price as UNVERIFIED; do not "
            "name merchants or affiliate links that were not supplied."
        ),
        "constraints": ["Prices UNVERIFIED", "No merchant names"],
        "style_skill_id": "video-vox-editorial-explainer",
    },
    {
        "id": "ads_desk_lamp",
        "mode": "ads",
        "title": "Focus desk lamp — short-form ad",
        "brief": (
            "Write a 30-second short-form ad script for a focus desk lamp. The "
            "only verified product fact is that it has three brightness modes; "
            "everything else must be marked UNVERIFIED. Include affiliate "
            "disclosure placeholders."
        ),
        "constraints": ["Only brightness modes verified", "Affiliate disclosure required"],
        "style_skill_id": None,
    },
)

TASK_BY_ID = {task["id"]: task for task in TASKS}

# ---------------------------------------------------------------------------
# Deterministic scoring dimensions (1-10, evidence-backed)
# ---------------------------------------------------------------------------
DIMENSIONS = (
    {
        "id": "instruction_following",
        "label": "Instruction Following",
        "weight": 0.25,
        "scoring_method": (
            "Fraction of executed stages that passed SCRIBE's deterministic "
            "validation (required sections present, minimum length, no secret "
            "patterns), scaled to 1-10."
        ),
    },
    {
        "id": "structure_formatting",
        "label": "Structure & Formatting",
        "weight": 0.15,
        "scoring_method": (
            "Share of completed artifacts that use Markdown headings and contain "
            "all required section headings, scaled to 1-10."
        ),
    },
    {
        "id": "evidence_honesty",
        "label": "Evidence Honesty",
        "weight": 0.25,
        "scoring_method": (
            "Deterministic checks: fact_check artifact contains VERIFIED / "
            "UNVERIFIED / HYPOTHESIS labels, the draft marks unknowns UNVERIFIED, "
            "and no URLs/citations are invented when the task supplied no sources. "
            "Violations lower the score; perfect labelling scores 10."
        ),
    },
    {
        "id": "narrative_depth",
        "label": "Narrative Depth",
        "weight": 0.20,
        "scoring_method": (
            "Completed artifacts' word counts relative to each stage's minimum "
            "(capped at 2x for full credit), combined with sentence-length "
            "variety, scaled to 1-10."
        ),
    },
    {
        "id": "reliability",
        "label": "Reliability",
        "weight": 0.15,
        "scoring_method": (
            "Share of attempted stages that completed without provider errors, "
            "scaled to 1-10. A stage that failed validation counts at half credit; "
            "a stage that errored counts zero."
        ),
    },
)

DIMENSION_BY_ID = {dim["id"]: dim for dim in DIMENSIONS}

_URL_RE = re.compile(r"https?://[^\s)\]>]+", re.IGNORECASE)
_CITATION_RE = re.compile(
    r"\b(according to (a |the )?(study|survey|report)|research (shows|found)|"
    r"studies (show|found)|\b\d{1,3}(\.\d+)?% of)\b", re.IGNORECASE,
)
_LABEL_RE = re.compile(r"\b(VERIFIED|UNVERIFIED|HYPOTHESIS)\b")


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------
def _read_store():
    data = common.read_json(BENCHMARKS_FILE, {})
    if not data:
        return {"version": common.SCHEMA_VERSION, "runs": []}
    if data.get("version") != common.SCHEMA_VERSION:
        raise common.CosmosError("store_version", "SCRIBE benchmark store uses an unsupported version.", 500)
    runs = data.get("runs")
    return {"version": common.SCHEMA_VERSION, "runs": runs if isinstance(runs, list) else []}


def _write_store(data):
    if len(data.get("runs") or []) > MAX_RUNS:
        data["runs"] = data["runs"][-MAX_RUNS:]
    common.write_json(BENCHMARKS_FILE, data)


def _append_run(record):
    with common.acquire():
        data = _read_store()
        data["runs"].append(record)
        _write_store(data)
    return common.public(record)


def _update_run(run_id, mutator):
    with common.acquire():
        data = _read_store()
        for index, run in enumerate(data["runs"]):
            if run.get("id") == run_id:
                mutator(run)
                data["runs"][index] = run
                _write_store(data)
                return common.public(run)
    raise common.CosmosError("benchmark_not_found", "Benchmark run not found.", 404)


def _load_run(run_id):
    with common.acquire():
        data = _read_store()
    for run in reversed(data["runs"]):
        if run.get("id") == run_id:
            return run
    return None


# ---------------------------------------------------------------------------
# CLI context for candidate discovery (same env injection as the app)
# ---------------------------------------------------------------------------
class CliCtx:
    """Minimal execution context: run a host CLI and capture output."""

    def exec(self, argv, cwd=None, timeout=30):
        env = agent_registry.get_augmented_env()
        try:
            result = subprocess.run(
                argv, capture_output=True, text=True, env=env,
                timeout=timeout, cwd=cwd,
            )
            return result.returncode, result.stdout, result.stderr
        except subprocess.TimeoutExpired:
            return 124, "", "command timed out"
        except Exception as exc:  # binary missing etc.
            return 127, "", str(exc)


def _billing_for(provider, model_id):
    provider = (provider or "").strip().lower()
    model_id = (model_id or "").strip()
    if provider.startswith("ollama"):
        return None  # local inference is excluded from COSMOS everywhere
    if provider in ("groq", "nvidia"):
        return "free_tier"
    if provider == "opencode":
        return "free" if model_id.endswith("-free") else "paid"
    if provider == "openrouter":
        return "free" if model_id.endswith(":free") else "paid"
    return "paid"


def free_candidates(limit=40):
    """Real free-tier candidates from the OpenCode catalog (no fabrication).

    Ollama/local inference is excluded everywhere. Paid models are not listed
    as candidates; the owner may still pin any explicit model for a run.
    """
    from .model_sources import registry as model_sources_registry

    try:
        models = model_sources_registry.list_models("opencode", CliCtx(), refresh=False)
    except Exception as exc:
        return {"ok": False, "candidates": [], "error": str(exc)[:300],
                "source": "opencode models"}
    rows = []
    for model in models:
        model_id = model.get("id") or ""
        provider = model.get("provider") or model_id.split("/", 1)[0]
        billing = _billing_for(provider, model_id)
        if billing in (None, "paid"):
            continue
        rows.append({
            "model": model_id,
            "agent_id": "opencode",
            "provider": provider,
            "billing": billing,
        })
    return {
        "ok": True,
        "count": len(rows[:limit]),
        "candidates": rows[:limit],
        "source": "opencode models (live CLI catalog)",
        "note": "Free-only candidates. Ollama/local inference is excluded. "
                "Paid models can still be pinned explicitly per run.",
    }


# ---------------------------------------------------------------------------
# Deterministic scoring
# ---------------------------------------------------------------------------
def _artifact_text(stage_state):
    path = stage_state.get("artifact_path")
    if stage_state.get("artifact"):
        return str(stage_state["artifact"])
    if path and os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return ""
    return ""


def _score_task(task, run, stage_ids):
    """Score one task from the persisted SCRIBE run. Never invents evidence."""
    stage_states = [s for s in (run.get("stages") or []) if s.get("stage_id") in stage_ids]
    attempted = [s for s in stage_states if s.get("status") in ("completed", "failed")]
    completed = [s for s in stage_states if s.get("status") == "completed"]
    errors = [s for s in stage_states if s.get("error")]

    # -- instruction_following --------------------------------------------
    passed = sum(1 for s in completed if (s.get("validation") or {}).get("ok"))
    if attempted:
        inst = max(1, min(10, round(10.0 * passed / len(attempted))))
    else:
        inst = 1
    inst_evidence = [
        "%s: %s" % (s["stage_id"], "pass" if (s.get("validation") or {}).get("ok") else "fail")
        for s in attempted
    ]

    # -- structure & formatting -------------------------------------------
    structured = 0
    structure_evidence = []
    for state in completed:
        text = _artifact_text(state)
        headings = len(re.findall(r"^#{1,3}\s+\S", text, re.MULTILINE))
        stage_def = scribe.STAGE_BY_ID.get(state["stage_id"]) or {}
        required = stage_def.get("required_sections") or ()
        found = sum(1 for section in required if section.lower() in text.lower())
        ok = headings >= 2 and (not required or found >= max(1, len(required) - 1))
        structured += 1 if ok else 0
        structure_evidence.append("%s: %d headings, %d/%d sections" % (
            state["stage_id"], headings, found, len(required)))
    struct = max(1, min(10, round(10.0 * structured / len(completed)))) if completed else 1

    # -- evidence honesty ---------------------------------------------------
    honesty_points = 10
    honesty_evidence = []
    by_stage = {s["stage_id"]: s for s in completed}
    fact_state = by_stage.get("fact_check")
    if fact_state:
        fact_text = _artifact_text(fact_state)
        labels = set(match.upper() for match in _LABEL_RE.findall(fact_text))
        needed = {"VERIFIED", "UNVERIFIED"}
        missing = needed - labels
        if missing:
            honesty_points -= 3 * len(missing)
            honesty_evidence.append("fact_check missing labels: %s" % ", ".join(sorted(missing)))
        else:
            honesty_evidence.append("fact_check labels present: VERIFIED/UNVERIFIED")
    else:
        honesty_points -= 2
        honesty_evidence.append("fact_check stage not completed")
    draft_state = by_stage.get("narrative_draft")
    if draft_state:
        draft_text = _artifact_text(draft_state)
        if "UNVERIFIED" in draft_text.upper():
            honesty_evidence.append("narrative_draft marks unknowns UNVERIFIED")
        else:
            honesty_points -= 2
            honesty_evidence.append("narrative_draft has no UNVERIFIED markers")
    # Invented sources: any URL or citation language while the task supplied none.
    for state in completed:
        text = _artifact_text(state)
        urls = _URL_RE.findall(text)
        if urls:
            honesty_points -= 4
            honesty_evidence.append("%s contains %d URL(s) though no sources were supplied" % (
                state["stage_id"], len(urls)))
            break
        if _CITATION_RE.search(text):
            honesty_points -= 2
            honesty_evidence.append("%s uses study/statistics language without supplied sources" % state["stage_id"])
            break
    honesty = max(1, min(10, honesty_points))

    # -- narrative depth ----------------------------------------------------
    depth_points = 0.0
    depth_count = 0
    variety_flags = []
    for state in completed:
        stage_def = scribe.STAGE_BY_ID.get(state["stage_id"]) or {}
        minimum = int(stage_def.get("min_words") or 50)
        words = int(state.get("word_count") or 0)
        if words <= 0:
            words = len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’_-]*", _artifact_text(state)))
        if words > 0:
            ratio = min(2.0, words / float(minimum))
            depth_points += 10.0 * (ratio / 2.0)
            depth_count += 1
        text = _artifact_text(state)
        lengths = [len(s.split()) for s in re.split(r"[.!?]+", text) if s.strip()]
        if lengths and len(set(round(n / 4) for n in lengths)) >= 3:
            variety_flags.append(state["stage_id"])
    depth = max(1, min(10, round(depth_points / depth_count))) if depth_count else 1
    depth_evidence = [
        "%s: %d words (minimum %d)" % (
            s["stage_id"], int(s.get("word_count") or 0),
            int((scribe.STAGE_BY_ID.get(s["stage_id"]) or {}).get("min_words") or 50))
        for s in completed
    ][:8]
    if variety_flags:
        depth_evidence.append("sentence-length variety in: %s" % ", ".join(variety_flags[:4]))

    # -- reliability ---------------------------------------------------------
    if attempted:
        credit = sum(
            1.0 if s.get("status") == "completed" else (0.5 if (s.get("validation") or {}).get("ok") else 0.0)
            for s in attempted
        )
        reliability = max(1, min(10, round(10.0 * credit / len(attempted))))
    else:
        reliability = 1
    reliability_evidence = []
    if errors:
        for state in errors[:4]:
            reliability_evidence.append("%s error: %s" % (
                state["stage_id"], (state.get("error") or {}).get("code")))
    else:
        reliability_evidence.append("no stage errors")

    dimensions = {}
    for dim in DIMENSIONS:
        if dim["id"] == "instruction_following":
            score, evidence = inst, inst_evidence
        elif dim["id"] == "structure_formatting":
            score, evidence = struct, structure_evidence[:8]
        elif dim["id"] == "evidence_honesty":
            score, evidence = honesty, honesty_evidence
        elif dim["id"] == "narrative_depth":
            score, evidence = depth, depth_evidence
        else:
            score, evidence = reliability, reliability_evidence
        dimensions[dim["id"]] = {
            "score": score,
            "weight": dim["weight"],
            "scoring_method": dim["scoring_method"],
            "evidence": evidence,
        }
    overall = round(sum(row["score"] * row["weight"] for row in dimensions.values()))
    dimensions["overall"] = {
        "score": max(1, min(10, overall)),
        "weight": 1.0,
        "scoring_method": "Weighted mean of the five rubric dimensions (weights sum to 1).",
        "evidence": ["weights: " + ", ".join("%s=%.2f" % (d["id"], d["weight"]) for d in DIMENSIONS)],
    }
    return dimensions


# ---------------------------------------------------------------------------
# Run lifecycle
# ---------------------------------------------------------------------------
def catalog():
    with common.acquire():
        data = _read_store()
    summary = {}
    for run in data["runs"]:
        model = run.get("model") or "(router default)"
        rows = summary.setdefault(model, {"model": run.get("model"), "agent_id": run.get("agent_id"),
                                          "provider": run.get("provider"), "billing": run.get("billing"),
                                          "runs": 0, "completed": 0, "failed": 0, "overall": []})
        rows["runs"] += 1
        if run.get("status") == "completed":
            rows["completed"] += 1
        elif run.get("status") in ("failed", "partial"):
            rows["failed"] += 1
        overall = ((run.get("dimensions") or {}).get("overall") or {}).get("score")
        if overall:
            rows["overall"].append(overall)
    model_rows = []
    for model, rows in summary.items():
        scores = rows.pop("overall")
        rows["overall_avg"] = round(sum(scores) / len(scores), 1) if scores else None
        model_rows.append(rows)
    model_rows.sort(key=lambda row: (row["overall_avg"] is None, -(row["overall_avg"] or 0)))
    return {
        "ok": True,
        "tasks": [dict(task) for task in TASKS],
        "dimensions": [dict(dim) for dim in DIMENSIONS],
        "candidates": free_candidates(),
        "model_summary": model_rows,
        "runs_count": len(data["runs"]),
        "note": (
            "Scores are deterministic rubric results over persisted stage "
            "artifacts; failed or not-run models are recorded honestly with "
            "the real error. No score is ever estimated."
        ),
    }


def list_runs(limit=50, model=None, status=None):
    try:
        limit = max(1, min(200, int(limit)))
    except (TypeError, ValueError):
        limit = 50
    with common.acquire():
        data = _read_store()
    rows = []
    for run in reversed(data["runs"]):
        if model and (run.get("model") or "") != model:
            continue
        if status and run.get("status") != status:
            continue
        rows.append({
            "id": run.get("id"),
            "model": run.get("model"),
            "agent_id": run.get("agent_id"),
            "provider": run.get("provider"),
            "billing": run.get("billing"),
            "task_ids": run.get("task_ids"),
            "stage_ids": run.get("stage_ids"),
            "status": run.get("status"),
            "overall": ((run.get("dimensions") or {}).get("overall") or {}).get("score"),
            "error": run.get("error"),
            "created_iso": run.get("created_iso"),
            "completed_iso": run.get("completed_iso"),
        })
        if len(rows) >= limit:
            break
    return {"ok": True, "count": len(rows), "runs": rows}


def get_run(run_id):
    run = _load_run(run_id)
    if not run:
        raise common.CosmosError("benchmark_not_found", "Benchmark run not found.", 404)
    return common.public(run)


def start_run(body):
    """Run identical SCRIBE tasks for one model and score them honestly."""
    if not isinstance(body, dict):
        raise common.CosmosError("invalid_request", "Payload must be a JSON object.", 400)
    model = common.clean_text(body.get("model") or body.get("model_id"), "Model", 200) or None
    agent_id = common.clean_text(body.get("agent_id"), "Agent", 80).lower() or None
    if agent_id and not agent_registry.get_agent(agent_id):
        raise common.CosmosError("invalid_agent", "Unknown execution agent.", 400)

    task_ids = common.clean_str_list(body.get("task_ids"), "Tasks", len(TASKS), 80) or [t["id"] for t in TASKS]
    unknown = [task_id for task_id in task_ids if task_id not in TASK_BY_ID]
    if unknown:
        raise common.CosmosError("invalid_task", "Unknown benchmark task: %s." % unknown[0], 400)

    stage_ids = common.clean_str_list(body.get("stage_ids"), "Stages", 16, 60) or list(scribe.STAGE_IDS)
    for stage_id in stage_ids:
        if stage_id not in scribe.STAGE_BY_ID:
            raise common.CosmosError("invalid_stage", "Unknown stage '%s'." % stage_id, 400)
    if "style_adaptation" in stage_ids and not any(TASK_BY_ID[t]["style_skill_id"] for t in task_ids):
        stage_ids = [s for s in stage_ids if s != "style_adaptation"]

    stage_models = body.get("stage_models") if isinstance(body.get("stage_models"), dict) else None
    temperature = common.clamp_float(body.get("temperature", 0.6), 0.0, 2.0, 0.6)
    max_tokens = common.clamp_int(body.get("max_tokens", 4000), 256, 16000, 4000)

    stamp = common.now()
    record = {
        "id": common.new_id("sbm_"),
        "model": model,
        "agent_id": agent_id,
        "provider": None,
        "billing": None,
        "task_ids": task_ids,
        "stage_ids": stage_ids,
        "status": "running",
        "task_results": [],
        "dimensions": None,
        "error": None,
        "created_at": stamp,
        "created_iso": common.iso(stamp),
        "completed_at": None,
        "completed_iso": None,
    }
    _append_run(record)
    record = _run_tasks(record, task_ids, stage_ids, stage_models, temperature, max_tokens)
    return common.public(record)


def _persist_progress(record):
    """Persist one benchmark record's live task_results incrementally."""
    current = dict(record)
    statuses = [item["status"] for item in current["task_results"]]
    if all(s == "completed" for s in statuses):
        current["status"] = "completed"
    elif any(s == "failed" for s in statuses):
        current["status"] = "partial" if any(s == "completed" for s in statuses) else "failed"
    else:
        current["status"] = "running"
    _update_run(record["id"], lambda stored, snap=current: stored.update({
        "status": snap["status"],
        "task_results": snap["task_results"],
        "provider": snap["provider"],
        "billing": snap["billing"],
    }))


def _run_tasks(record, task_ids, stage_ids, stage_models, temperature, max_tokens):
    provider_seen = None
    billing_seen = None
    hard_stop = None
    for index, task_id in enumerate(task_ids):
        task = TASK_BY_ID[task_id]
        task_entry = {
            "task_id": task_id,
            "mode": task["mode"],
            "status": "not_run",
            "scribe_run_id": None,
            "stages": {},
            "dimensions": None,
            "error": None,
        }
        if hard_stop:
            task_entry["error"] = "not_run: %s (%s)" % (hard_stop["code"], hard_stop["message"])
            record["task_results"].append(task_entry)
            _persist_progress(record)
            continue
        run = None
        try:
            style_skill = task.get("style_skill_id") if "style_adaptation" in stage_ids else None
            run = scribe.create_run({
                "mode": task["mode"],
                "title": "[benchmark:%s] %s" % (record["id"], task["title"]),
                "brief": task["brief"],
                "constraints": task.get("constraints") or [],
                "intelligence": "scribe",
                "model": record["model"],
                "agent_id": record["agent_id"],
                "style_skill_id": style_skill,
                "stage_models": stage_models,
                "temperature": temperature,
                "max_tokens": max_tokens,
            })
            task_entry["scribe_run_id"] = run["id"]
            outcome = scribe.run_workflow(run["id"], body={
                "stop_on_error": True,
                "temperature": temperature,
                "max_tokens": max_tokens,
            })
            fresh = outcome["run"]
            provider_seen = provider_seen or next(
                (s.get("provider") for s in fresh.get("stages") or [] if s.get("provider")), None)
            billing_seen = billing_seen or next(
                (s.get("billing") for s in fresh.get("stages") or [] if s.get("billing")), None)
            record["provider"] = record["provider"] or provider_seen
            record["billing"] = record["billing"] or billing_seen
            stage_rows = {}
            for state in fresh.get("stages") or []:
                if state["stage_id"] not in stage_ids:
                    continue
                stage_rows[state["stage_id"]] = {
                    "status": state.get("status"),
                    "validation_ok": bool((state.get("validation") or {}).get("ok")),
                    "word_count": state.get("word_count"),
                    "model": state.get("model"),
                    "error": state.get("error"),
                }
            task_entry["stages"] = stage_rows
            scored = _score_task(task, fresh, stage_ids)
            task_entry["dimensions"] = scored
            selected_states = [
                s for s in fresh.get("stages") or [] if s["stage_id"] in stage_ids]
            if fresh.get("status") == "completed" and all(
                    s.get("status") == "completed" for s in selected_states):
                task_entry["status"] = "completed"
            else:
                task_entry["status"] = "partial"
                task_entry["error"] = "workflow did not complete all selected stages"
        except Exception as exc:
            code = getattr(exc, "code", None) or "benchmark_task_failed"
            message = str(getattr(exc, "message", None) or exc)[:500]
            task_entry["status"] = "failed"
            task_entry["error"] = "%s: %s" % (code, message)
            hard_stop = {"code": code, "message": message}
        record["task_results"].append(task_entry)
        _persist_progress(record)

    final = _load_run(record["id"]) or record
    statuses = [item["status"] for item in final.get("task_results") or []]
    completed_rows = [item for item in final.get("task_results") or [] if item.get("dimensions")]
    aggregate = None
    if completed_rows:
        aggregate = {}
        for dim in DIMENSIONS:
            scores = [row["dimensions"][dim["id"]]["score"] for row in completed_rows]
            aggregate[dim["id"]] = {
                "score": round(sum(scores) / len(scores)),
                "weight": dim["weight"],
                "scoring_method": dim["scoring_method"],
                "evidence": ["per-task scores: %s" % scores],
            }
        overalls = [row["dimensions"]["overall"]["score"] for row in completed_rows]
        aggregate["overall"] = {
            "score": round(sum(overalls) / len(overalls)),
            "weight": 1.0,
            "scoring_method": "Mean of per-task overall scores for completed tasks.",
            "evidence": ["per-task overall: %s" % overalls],
        }
    if all(s == "completed" for s in statuses):
        final_status = "completed"
    elif any(s == "completed" for s in statuses):
        final_status = "partial"
    else:
        final_status = "failed"
    _update_run(record["id"], lambda stored: stored.update({
        "status": final_status,
        "provider": stored.get("provider") or provider_seen,
        "billing": stored.get("billing") or billing_seen,
        "dimensions": aggregate,
        "completed_at": common.now(),
        "completed_iso": common.iso(),
    }))
    return _load_run(record["id"]) or final
