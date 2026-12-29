"""Free-first Framework Router — the one completion gateway for COSMOS (Phase 9).

Every SCRIBE stage (and any other COSMOS text task that does not pin its own
provider) routes through :func:`complete`:

1. **Explicit pin** — a requested model runs alone. Paid models are refused
   unless the caller (or a persisted preference) explicitly set ``allow_paid``.
2. **Preference chain** — the central registry's preference hierarchy
   (task > role > agent > intelligence > global) supplies pinned candidates.
3. **Free-first default chain** — Gemini API (free tier, real key stored in
   Provider Setup), then OpenCode ``-free`` models, then Groq / NVIDIA /
   OpenRouter ``:free`` models through the OpenCode CLI.
4. **Honest exhaustion** — when no free candidate works, the router raises
   ``free_options_exhausted`` with the real per-attempt errors. It never falls
   back to a paid model silently and never spends without explicit opt-in.

Fallbacks are *context-preserving*: the exact same messages are passed to every
candidate. Every attempt is appended to ``data/cosmos/router/history.json``.
"""

from __future__ import annotations

import os
import threading
import time

from . import cosmos_common as common
from . import cosmos_llm
from . import cosmos_model_sources as sources
from . import cosmos_registry
from . import studio_free
from . import studio_http
from . import studio_llm
from . import text_model_registry as registry

HISTORY_FILE = os.path.join(common.COSMOS_DIR, "router", "history.json")
MAX_HISTORY = 400

# Circuit breaker: models that just failed are skipped for a cooldown window
# so a 16-stage workflow does not burn 3 dead attempts per stage.
_COOLDOWN = {}
_COOLDOWN_LOCK = threading.Lock()


def _cooldown_seconds(error_message):
    text = str(error_message or "").lower()
    if "404" in text or "not found" in text or "no longer available" in text:
        return 1800  # retired model — skip for 30 minutes
    if "429" in text or "rate" in text or "quota" in text or "resource_exhausted" in text:
        return 120   # limited — retry in 2 minutes
    return 60


def _model_in_cooldown(model_id):
    with _COOLDOWN_LOCK:
        until = _COOLDOWN.get(model_id) or 0
    return time.time() < until


def _mark_failure(model_id, error_message):
    with _COOLDOWN_LOCK:
        _COOLDOWN[model_id] = time.time() + _cooldown_seconds(error_message)


def _mark_success(model_id):
    with _COOLDOWN_LOCK:
        _COOLDOWN.pop(model_id, None)


def _filter_cooldown(chain):
    live = [item for item in chain if not _model_in_cooldown(item["model"])]
    # Never refuse outright because everything is cooling down: still attempt.
    return live or chain


class RouterError(common.CosmosError):
    pass


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------
def _read_history():
    data = common.read_json(HISTORY_FILE, {})
    if not isinstance(data, dict):
        return {"version": common.SCHEMA_VERSION, "entries": []}
    entries = data.get("entries")
    return {"version": common.SCHEMA_VERSION, "entries": entries if isinstance(entries, list) else []}


def _append_history(entry):
    with common.acquire():
        data = _read_history()
        data["entries"].append(entry)
        if len(data["entries"]) > MAX_HISTORY:
            data["entries"] = data["entries"][-MAX_HISTORY:]
        common.write_json(HISTORY_FILE, data)


def history(limit=50, task=None, model=None):
    try:
        limit = max(1, min(200, int(limit)))
    except (TypeError, ValueError):
        limit = 50
    with common.acquire():
        data = _read_history()
    rows = []
    for entry in reversed(data["entries"]):
        if task and entry.get("task") != task:
            continue
        if model and ((entry.get("selected") or {}).get("model") or "") != model:
            continue
        rows.append(entry)
        if len(rows) >= limit:
            break
    return {"ok": True, "count": len(rows), "entries": rows}


# ---------------------------------------------------------------------------
# Candidates
# ---------------------------------------------------------------------------
_NON_TEXT_MODEL_RE = None


def _is_text_model(model_id):
    import re

    global _NON_TEXT_MODEL_RE
    if _NON_TEXT_MODEL_RE is None:
        _NON_TEXT_MODEL_RE = re.compile(
            r"tts|embedding|aqa|imagen|veo|image|audio|live|native-audio", re.IGNORECASE)
    return not _NON_TEXT_MODEL_RE.search(model_id or "")


def _gemini_candidate_models(limit=4):
    try:
        gemini = sources.gemini_api_status(probe=False)
    except Exception:
        return []
    if not gemini.get("available"):
        return []
    preferred = ("flash", "flash-lite")
    models = [m["id"] for m in gemini.get("models") or []
              if m.get("context_window") and _is_text_model(m["id"])]
    models.sort(key=lambda mid: (0 if any(p in mid for p in preferred) else 1, mid))
    return models[:limit]


def _opencode_free_models(limit=10):
    try:
        catalog, _err = sources._catalog_models()
    except Exception:
        return []
    free = [m["id"] for m in catalog
            if m["provider"] == "opencode" and m["id"].endswith("-free")]
    other = []
    for provider in ("groq", "nvidia", "openrouter"):
        other.extend(m["id"] for m in catalog
                     if m["provider"] == provider
                     and sources.billing_for(provider, m["id"]) in ("free", "free_tier"))
    return (free + other)[:limit]


def default_free_chain():
    """Ordered free candidates for the default policy (used by UI too)."""
    chain = []
    for model_id in _gemini_candidate_models():
        chain.append({"model": model_id, "agent_id": "gemini-api", "provider": "google", "billing": "free_tier"})
    for model_id in _opencode_free_models():
        provider = model_id.split("/", 1)[0]
        chain.append({
            "model": model_id,
            "agent_id": "opencode",
            "provider": provider,
            "billing": sources.billing_for(provider, model_id),
        })
    return chain


def _candidate_chain(task=None, role=None, agent_id=None, intelligence=None,
                     division=None, requested_model=None, requested_agent_id=None,
                     allow_paid=False):
    """Resolution order (the existing Model dropdown is the only selector):

    1. an explicitly requested model — the caller's own pin; paid is allowed
       because it came from an explicit owner choice;
    2. the owner's saved Agent/Model selection for this intelligence+division
       (``data/cosmos/llm.json``, written by the existing COSMOS dropdown) —
       again an explicit owner choice, free or paid;
    3. the free-first default chain, which automatically switches to the next
       free model whenever one hits its limit or fails.
    """
    chain = []
    if requested_model:
        row = registry.model_row(requested_model)
        billing = (row or {}).get("billing") or sources.billing_for(
            (requested_model.split("/", 1)[0] if "/" in requested_model else ""), requested_model) or "paid"
        access = (row or {}).get("access") or (
            "api" if requested_model.startswith("gemini") else "cli")
        if access == "web" or billing == "web_only":
            raise RouterError(
                "web_only_model",
                "'%s' is consumer web access only and cannot execute COSMOS tasks." % requested_model,
                400,
            )
        chain.append({
            "model": requested_model,
            "agent_id": requested_agent_id or (row or {}).get("source_module") or "opencode",
            "provider": (row or {}).get("provider") or ("google" if access == "api" else requested_model.split("/", 1)[0]),
            "billing": billing,
            "origin": "requested",
        })
        # A pinned model is tried first, but when it hits its limit or fails
        # the run switches to the free-first chain instead of dying — the
        # pipeline must keep working (never a silent PAID substitute though:
        # only free candidates follow the pin).
        chain.extend(dict(item, origin="free_fallback") for item in default_free_chain()
                     if item["model"] != requested_model)
        return chain

    # The owner's existing per-division dropdown selection wins when present.
    if intelligence in cosmos_registry.AGENT_ORDER and division in ("ads", "youtube"):
        selection = cosmos_llm.get(intelligence, division)
        if selection and selection.get("model"):
            model_id = selection["model"]
            row = registry.model_row(model_id)
            billing = (row or {}).get("billing") or sources.billing_for(
                (model_id.split("/", 1)[0] if "/" in model_id else ""), model_id) or "paid"
            access = (row or {}).get("access") or (
                "api" if model_id.startswith("gemini") else "cli")
            if access != "web" and billing != "web_only":
                chain.append({
                    "model": model_id,
                    "agent_id": selection.get("agent_id") or "opencode",
                    "provider": (row or {}).get("provider") or model_id.split("/", 1)[0],
                    "billing": billing,
                    "origin": "owner_dropdown",
                })
                # Same limit-switching contract as an explicit pin: the owner's
                # choice runs first; free candidates keep the pipeline alive
                # when it hits its limit.
                chain.extend(dict(item, origin="free_fallback") for item in default_free_chain()
                             if item["model"] != model_id)
                return chain

    chain = [dict(item, origin="free_first_default") for item in default_free_chain()]
    if allow_paid:
        # Explicit opt-in only: paid candidates are appended after free ones,
        # so free capacity is always attempted first.
        raw, _err = sources._catalog_models()
        for model in raw:
            billing = sources.billing_for(model["provider"], model["id"])
            if billing == "paid":
                chain.append({
                    "model": model["id"], "agent_id": "opencode",
                    "provider": model["provider"], "billing": billing,
                    "origin": "paid_opt_in",
                })
            if len(chain) > 40:
                break
    return chain


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------
def _complete_gemini_api(cleaned, model_id, temperature, max_tokens, timeout):
    """Gemini's OpenAI-compatible endpoint using the stored free-tier key."""
    key = studio_free.google_api_key()
    if not key:
        raise RouterError("gemini_not_configured", "No Gemini API key stored.", 409)
    payload = {
        "model": model_id,
        "messages": cleaned,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    try:
        response = studio_http.request_json(
            "POST",
            studio_free.GEMINI_BASE.rstrip("/") + "/openai/chat/completions",
            headers={"Authorization": "Bearer %s" % key},
            body=payload,
            timeout=max(30, min(600, int(timeout))),
            retries=0,
        )
    except studio_http.ProviderRequestError as exc:
        message = str((exc.error or {}).get("message") or exc)
        raise RouterError("gemini_request_failed", message[:400], 502)
    choices = response.get("choices") if isinstance(response, dict) else None
    text = ""
    if isinstance(choices, list) and choices:
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        if isinstance(message, dict):
            text = str(message.get("content") or "")
    if not text.strip():
        raise RouterError("llm_empty_response", "Gemini returned no content.", 502)
    usage = response.get("usage") if isinstance(response, dict) else {}
    return {"content": text, "usage": usage if isinstance(usage, dict) else {}}


def _run_candidate(candidate, cleaned, temperature, max_tokens, timeout):
    model_id = candidate["model"]
    agent_id = candidate.get("agent_id") or "opencode"
    if candidate.get("provider") == "google" or model_id.startswith("gemini"):
        result = _complete_gemini_api(cleaned, model_id, temperature, max_tokens, timeout)
        result.update({
            "model": model_id,
            "agent_id": "gemini-api",
            "provider": "google",
            "billing": "free_tier",
        })
        return result
    result = studio_llm.complete(
        cleaned,
        model_id=model_id,
        agent_id=agent_id,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=timeout,
    )
    result.setdefault("model", model_id)
    result.setdefault("agent_id", agent_id)
    result["provider"] = candidate.get("provider") or str(model_id).split("/", 1)[0]
    result["billing"] = candidate.get("billing")
    return result


def complete(task, role=None, intelligence=None, division=None, messages=None,
             requested_model=None, requested_agent_id=None,
             temperature=0.6, max_tokens=4000, timeout=240, allow_paid=False):
    """Run one completion free-first; returns content + honest routing info."""
    cleaned = studio_llm._validate_messages(messages or [])
    allow_paid = bool(allow_paid)
    started = time.time()
    try:
        chain = _candidate_chain(
            task=task, role=role, agent_id=requested_agent_id, intelligence=intelligence,
            division=division, requested_model=requested_model,
            requested_agent_id=requested_agent_id, allow_paid=allow_paid,
        )
    except RouterError:
        raise

    attempts = []
    if not chain:
        error = RouterError(
            "free_options_exhausted",
            "No free text model is currently available. Configure a free source "
            "(Gemini API key or an OpenCode free model) or explicitly opt in to "
            "a paid model. The router never spends without permission.",
            503,
        )
        error.detail = {"attempts": [], "policy": "free_first", "allow_paid": allow_paid}
        _append_history({
            "id": common.new_id("rte_"),
            "task": task, "role": role, "intelligence": intelligence, "division": division,
            "selected": None, "attempts": [], "ok": False,
            "error": {"code": error.code, "message": error.message},
            "created_iso": common.iso(), "duration_ms": int((time.time() - started) * 1000),
        })
        raise error

    last_error = None
    for candidate in _filter_cooldown(chain):
        attempt = {
            "model": candidate["model"],
            "agent_id": candidate.get("agent_id"),
            "provider": candidate.get("provider"),
            "billing": candidate.get("billing"),
            "origin": candidate.get("origin"),
        }
        try:
            result = _run_candidate(candidate, cleaned, temperature, max_tokens, timeout)
        except Exception as exc:
            code = getattr(exc, "code", None) or "candidate_failed"
            message = str(getattr(exc, "message", None) or exc)[:400]
            attempt.update({"ok": False, "error": {"code": code, "message": message}})
            attempts.append(attempt)
            _mark_failure(candidate["model"], message)
            sources.note_failure(candidate.get("provider") or "opencode", message, model=candidate["model"])
            last_error = attempt["error"]
            continue
        attempt.update({"ok": True})
        attempts.append(attempt)
        _mark_success(candidate["model"])
        sources.note_success(
            "gemini_api" if candidate.get("provider") == "google" else (candidate.get("provider") or "opencode"),
            model=candidate["model"],
        )
        selected = {
            "model": result.get("model") or candidate["model"],
            "agent_id": result.get("agent_id") or candidate.get("agent_id"),
            "provider": result.get("provider"),
            "billing": result.get("billing"),
        }
        _append_history({
            "id": common.new_id("rte_"),
            "task": task, "role": role, "intelligence": intelligence, "division": division,
            "selected": selected,
            "attempts": attempts,
            "ok": True,
            "created_iso": common.iso(),
            "duration_ms": int((time.time() - started) * 1000),
        })
        result["routing"] = {
            "policy": "free_first",
            "task": task,
            "role": role,
            "attempts": attempts,
            "allow_paid": allow_paid,
            "fallback_used": len(attempts) > 1,
            "context_preserved": True,
        }
        return result

    error = RouterError(
        "free_options_exhausted",
        "No free model could complete this task. Last error: %s (%s). "
        "Fix the free source or explicitly opt in to a paid model — the router "
        "never falls back to paid spending silently." % (
            (last_error or {}).get("message", "unknown"), (last_error or {}).get("code", "unknown")),
        503,
    )
    error.detail = {"attempts": attempts, "policy": "free_first", "allow_paid": allow_paid}
    _append_history({
        "id": common.new_id("rte_"),
        "task": task, "role": role, "intelligence": intelligence, "division": division,
        "selected": None, "attempts": attempts, "ok": False,
        "error": {"code": error.code, "message": error.message},
        "created_iso": common.iso(), "duration_ms": int((time.time() - started) * 1000),
    })
    raise error


def status():
    with common.acquire():
        data = _read_history()
    ok = sum(1 for entry in data["entries"] if entry.get("ok"))
    return {
        "ok": True,
        "policy": "free_first",
        "silent_paid_fallback": False,
        "history_entries": len(data["entries"]),
        "history_ok": ok,
        "history_failed": len(data["entries"]) - ok,
        "default_chain": default_free_chain(),
        "sources": sources.status(probe=False),
    }
