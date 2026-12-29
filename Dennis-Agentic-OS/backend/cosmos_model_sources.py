"""COSMOS text-model sources: honest status for every provider (Phases 4-6).

One read-only module that answers, per source: availability, entitlement,
quota, execution method, credential presence (never secrets) and last success.

Rules enforced here:

* **Antigravity** is reached only through its official CLI (``agy``). Its
  Helium/Hydrogen Gemini models and weekly quota come from ``agy models`` and
  ``agy usage`` — never fabricated, and kept strictly separate from the Gemini
  API key used by Studio.
* **Claude** is always reported as three distinct, visible entries:
  ``Claude Free — Web Access Only`` (never treated as an API),
  ``Claude API — Billing required`` and
  ``Claude via Antigravity — entitlement-dependent``. Consumer web access is
  never relabelled as free API capacity, and no browser/cookie bypass exists.
* **Free providers** (Gemini API, Groq, OpenRouter, NVIDIA) reuse the
  credentials that already exist (Studio secrets store, OpenCode CLI auth).
  No duplicate credential stores are created.
* **Ollama / local inference is excluded** from every list.
* Disabled or unavailable sources stay visible with the real reason.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

from . import agent_registry
from . import cosmos_common as common
from . import studio_free
from . import studio_secrets

MODELS_DIR = os.path.join(common.COSMOS_DIR, "models")
STATE_FILE = os.path.join(MODELS_DIR, "state.json")

OPENCODE_AUTH_FILE = os.path.expanduser("~/.local/share/opencode/auth.json")

PROBE_TTL_SECONDS = 600
# CLI status caching: `agy models` / `agy usage` each spawn a full CLI run, so
# aggregated status is cached briefly instead of re-shelling out per request.
CLI_STATUS_TTL_SECONDS = 180

_status_cache = {}
_status_lock = threading.Lock()


class SourceError(common.CosmosError):
    pass


# ---------------------------------------------------------------------------
# Shared state (last success / probe cache) — never secrets
# ---------------------------------------------------------------------------
def _read_state():
    data = common.read_json(STATE_FILE, {})
    if not isinstance(data, dict):
        return {"version": common.SCHEMA_VERSION, "sources": {}}
    sources = data.get("sources")
    return {
        "version": common.SCHEMA_VERSION,
        "sources": sources if isinstance(sources, dict) else {},
    }


def _write_state(data):
    common.write_json(STATE_FILE, data)


def note_success(source, model=None, detail=None):
    """Record a real completion/probe success for one source (router calls this)."""
    with common.acquire():
        state = _read_state()
        entry = state["sources"].get(source) if isinstance(state["sources"].get(source), dict) else {}
        entry.update({
            "last_success": common.now(),
            "last_success_iso": common.iso(),
            "last_model": model or entry.get("last_model"),
            "last_error": None,
        })
        if isinstance(detail, dict):
            entry.update({key: value for key, value in detail.items() if key not in ("api_key", "key", "token")})
        state["sources"][source] = entry
        _write_state(state)


def note_failure(source, error, model=None):
    with common.acquire():
        state = _read_state()
        entry = state["sources"].get(source) if isinstance(state["sources"].get(source), dict) else {}
        entry.update({
            "last_error": str(error)[:400],
            "last_error_iso": common.iso(),
        })
        if model:
            entry["last_model"] = model
        state["sources"][source] = entry
        _write_state(state)


def _source_state(source):
    entry = _read_state()["sources"].get(source)
    return entry if isinstance(entry, dict) else {}


def reset_state():
    with common.acquire():
        common.write_json(STATE_FILE, {"version": common.SCHEMA_VERSION, "sources": {}})


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _cli_ctx():
    from .scribe_benchmark import CliCtx

    return CliCtx()


def _cached(key, ttl, builder, force=False):
    """Short-TTL cache for expensive CLI/API status builders."""
    now = time.time()
    with _status_lock:
        entry = _status_cache.get(key)
        if entry and not force and (now - entry["ts"]) < ttl:
            return entry["value"]
    value = builder()
    with _status_lock:
        _status_cache[key] = {"ts": time.time(), "value": value}
    return value


def _opencode_auth_sources():
    """Provider ids that have a stored OpenCode CLI credential (keys only)."""
    try:
        with open(OPENCODE_AUTH_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return set()
    if not isinstance(data, dict):
        return set()
    present = set()
    for provider, value in data.items():
        if isinstance(value, dict) and any(value.get(field) for field in ("key", "token", "api_key")):
            present.add(str(provider).strip().lower())
    return present


def _catalog_models():
    """Live OpenCode CLI catalog (excludes ollama everywhere)."""
    from .model_sources import registry as model_sources_registry

    try:
        models = model_sources_registry.list_models("opencode", _cli_ctx(), refresh=False)
    except Exception as exc:
        return [], str(exc)[:300]
    rows = []
    for model in models:
        model_id = model.get("id") or ""
        provider = (model.get("provider") or model_id.split("/", 1)[0] or "").strip()
        if provider.startswith("ollama"):
            continue
        rows.append({"id": model_id, "provider": provider})
    return rows, None


def billing_for(provider, model_id):
    provider = (provider or "").strip().lower()
    model_id = (model_id or "").strip()
    if provider.startswith("ollama"):
        return None
    if provider in ("groq", "nvidia"):
        return "free_tier"
    if provider == "opencode":
        return "free" if model_id.endswith("-free") else "paid"
    if provider == "openrouter":
        return "free" if model_id.endswith(":free") else "paid"
    return "paid"


# ---------------------------------------------------------------------------
# Phase 4 — Antigravity (official CLI only)
# ---------------------------------------------------------------------------
_AGY_USAGE_RE = re.compile(
    r"Weekly Limit Remaining\s*\t*\s*(\d{1,3})%\s*\t*\s*(\d{4}-\d{2}-\d{2}T[^\s]+)",
    re.IGNORECASE,
)


def antigravity_status(probe=False):
    return _cached("antigravity", CLI_STATUS_TTL_SECONDS,
                   lambda: _antigravity_status_uncached(), force=bool(probe))


def _antigravity_status_uncached():
    agent = agent_registry.get_agent("antigravity")
    available, reason = agent_registry.availability(agent) if agent else (False, "Agent not found")
    binary = agent_registry.resolve_binary(agent) if agent and available else None
    status = {
        "id": "antigravity",
        "label": "Antigravity (Gemini Helium/Hydrogen)",
        "provider": "Google DeepMind",
        "access": "cli",
        "billing": "free_tier",
        "execution_method": "official CLI one-shot (`agy --print` via agent_registry.one_shot_argv)",
        "cli_binary": binary,
        "available": False,
        "reason": reason if not available else None,
        "entitlement": "unknown",
        "models": [],
        "quota": None,
        "separate_from_gemini_api": True,
        "last_success": _source_state("antigravity").get("last_success_iso"),
        "last_model": _source_state("antigravity").get("last_model"),
        "last_error": _source_state("antigravity").get("last_error"),
    }
    if not available:
        status["reason"] = reason or "Antigravity CLI is not installed."
        return status

    from .model_sources.antigravity import AntigravityModelSource
    from .model_sources.base import ModelListError

    try:
        models = AntigravityModelSource().list_models(_cli_ctx())
        status["models"] = [{"id": m["id"], "name": m["name"]} for m in models]
        status["entitlement"] = "active" if models else "none"
        status["available"] = bool(models)
    except ModelListError as exc:
        status["reason"] = str(exc)
        status["entitlement"] = "unknown"
        return status

    # Quota is read from the CLI's own usage report; no numbers are invented.
    rc, out, err = _cli_ctx().exec(["agy", "usage"], timeout=30)
    usage_text = out or err or ""
    match = _AGY_USAGE_RE.search(usage_text.replace("\n", " "))
    if rc == 0 and match:
        percent = int(match.group(1))
        status["quota"] = {
            "weekly_limit_remaining_percent": percent,
            "resets_at": match.group(2),
            "source": "agy usage",
            "exhausted": percent <= 0,
        }
        if percent <= 0:
            status["available"] = False
            status["reason"] = "Weekly Gemini quota exhausted until %s (per `agy usage`)." % match.group(2)
    elif rc == 0:
        status["quota"] = {"raw": usage_text.strip()[:200], "source": "agy usage", "parsed": False}
    else:
        status["quota"] = {"error": (err or out or "agy usage failed").strip()[:200], "source": "agy usage"}
    return status


# ---------------------------------------------------------------------------
# Phase 5 — Claude: three distinct, always-visible entries
# ---------------------------------------------------------------------------
def claude_entries():
    agent = agent_registry.get_agent("claude-code")
    cli_available, cli_reason = agent_registry.availability(agent) if agent else (False, "Claude Code CLI not installed")
    agy = antigravity_status()
    agy_models = [m["id"] for m in agy.get("models") or []]
    claude_via_agy = [mid for mid in agy_models if "claude" in mid.lower()]
    return [
        {
            "id": "claude-free-web",
            "label": "Claude Free — Web Access Only",
            "provider": "Anthropic",
            "access": "web",
            "billing": "web_only",
            "available": False,
            "enabled": False,
            "reason": (
                "Consumer Claude Free is browser-only web access. It is never "
                "treated as API capacity and cannot be driven by COSMOS; no "
                "browser/cookie bypass exists."
            ),
            "credential": "consumer web account (not machine-usable)",
        },
        {
            "id": "claude-api",
            "label": "Claude API — Billing required",
            "provider": "Anthropic",
            "access": "api",
            "billing": "paid",
            "available": False,
            "enabled": True,
            "reason": (
                "No verified Anthropic API credential is configured. API usage "
                "bills per token; it is never started silently."
            ),
            "credential": "none verified",
            "setup_hint": "Add an Anthropic API key to use Claude via API (billing applies).",
        },
        {
            "id": "claude-via-antigravity",
            "label": "Claude via Antigravity — entitlement-dependent",
            "provider": "Anthropic via Google DeepMind",
            "access": "cli",
            "billing": "entitlement_dependent",
            "available": bool(claude_via_agy),
            "enabled": True,
            "reason": (
                ("Antigravity currently lists only %s. No Claude models are "
                 "exposed by the `agy models` entitlement." % (", ".join(agy_models) or "no models"))
                if not claude_via_agy else None
            ),
            "credential": "Antigravity (agy) sign-in" if cli_available else cli_reason,
            "depends_on": "antigravity",
        },
    ]


# ---------------------------------------------------------------------------
# Phase 6 — free providers (reuse existing credentials only)
# ---------------------------------------------------------------------------
def gemini_api_status(probe=False):
    return _cached("gemini_api", PROBE_TTL_SECONDS,
                   lambda: _gemini_api_status_uncached(probe=probe), force=bool(probe))


def _gemini_api_status_uncached(probe=False):
    key = studio_free.google_api_key()
    state = _source_state("gemini_api")
    status = {
        "id": "gemini_api",
        "label": "Gemini API (Google AI Studio key)",
        "provider": "Google",
        "access": "api",
        "billing": "free_tier",
        "available": bool(key),
        "enabled": True,
        "reason": None if key else "No Gemini API key stored. Add one in Provider Setup (free tier from aistudio.google.com).",
        "credential": ("stored (%s)" % (state.get("key_hint") or "hidden")) if key else "none",
        "credential_source": "studio secrets: google_veo",
        "models": [],
        "quota": "free tier — honest unprobed limits" if key else None,
        "separate_from_antigravity": True,
        "last_success": state.get("last_success_iso"),
        "last_probe": state.get("last_probe_iso"),
        "last_error": state.get("last_error"),
    }
    if not key:
        return status

    fresh = (
        state.get("last_probe_epoch")
        and (common.now() - state["last_probe_epoch"]) < PROBE_TTL_SECONDS
        and state.get("probe_ok")
    )
    if fresh and not probe:
        status["models"] = state.get("models") or []
        status["quota"] = state.get("quota_note") or status["quota"]
        return status

    # Live, real metadata from Google's models list (context window + tools).
    request = urllib.request.Request(
        studio_free.GEMINI_BASE + "/models?pageSize=200",
        headers={"x-goog-api-key": key, "User-Agent": studio_free.USER_AGENT, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = (json.loads(exc.read().decode("utf-8")).get("error") or {}).get("message", "")
        except Exception:
            pass
        status["reason"] = "Google AI rejected the key (%s)." % (detail or exc.code)
        note_failure("gemini_api", status["reason"])
        return status
    except (urllib.error.URLError, OSError) as exc:
        status["reason"] = "Could not reach Google AI: %s" % exc
        note_failure("gemini_api", status["reason"])
        return status

    rows = []
    for model in payload.get("models") or []:
        name = str(model.get("name") or "").replace("models/", "")
        methods = model.get("supportedGenerationMethods") or []
        if "generateContent" not in methods:
            continue
        rows.append({
            "id": name,
            "name": model.get("displayName") or name,
            "context_window": model.get("inputTokenLimit"),
            "tools": None,  # tool support is not reported by the list endpoint; never guessed
            "methods": methods,
        })
    status["models"] = rows
    status["available"] = True
    status["quota"] = "free tier — key accepted; per-model rate limits unprobed"
    note_success("gemini_api", detail={
        "models_count": len(rows),
        "last_probe_iso": common.iso(),
        "last_probe_epoch": common.now(),
        "probe_ok": True,
        "quota_note": status["quota"],
        "models": rows[:40],
    })
    return status


def cli_provider_status(provider_id, label, billing_note):
    """Status for a provider credentialled through the OpenCode CLI."""
    auth_sources = _opencode_auth_sources()
    configured = provider_id in auth_sources
    catalog, catalog_error = _catalog_models()
    provider_models = [m for m in catalog if m["provider"] == provider_id]
    state = _source_state(provider_id)
    free_rows = [m for m in provider_models if billing_for(provider_id, m["id"]) in ("free", "free_tier")]
    return {
        "id": provider_id,
        "label": label,
        "provider": provider_id,
        "access": "cli",
        "billing": billing_note,
        "available": configured and bool(provider_models),
        "enabled": True,
        "reason": None if (configured and provider_models) else (
            "No OpenCode credential for %s." % provider_id if not configured
            else ("No models listed by `opencode models`." if not provider_models else None)
        ),
        "credential": "OpenCode CLI auth (%s)" % provider_id if configured else "none",
        "credential_source": "opencode auth.json (presence only, secrets never read out)",
        "models": [{"id": m["id"]} for m in provider_models[:40]],
        "free_models": [m["id"] for m in free_rows][:40],
        "models_count": len(provider_models),
        "catalog_error": catalog_error,
        "last_success": state.get("last_success_iso"),
        "last_error": state.get("last_error"),
    }


# ---------------------------------------------------------------------------
# Public aggregate
# ---------------------------------------------------------------------------
def status(probe=False):
    """Provider-grouped, secret-free status of every text-model source."""
    catalog, catalog_error = _catalog_models()
    free_cli = []
    for model in catalog:
        billing = billing_for(model["provider"], model["id"])
        if billing in ("free", "free_tier"):
            free_cli.append({"id": model["id"], "provider": model["provider"], "billing": billing})
    return {
        "ok": True,
        "generated_iso": common.iso(),
        "catalog_error": catalog_error,
        "antigravity": antigravity_status(probe=probe),
        "claude": claude_entries(),
        "gemini_api": gemini_api_status(probe=probe),
        "groq": cli_provider_status("groq", "Groq (via OpenCode CLI)", "free_tier"),
        "openrouter": cli_provider_status("openrouter", "OpenRouter (via OpenCode CLI)", "free + paid variants"),
        "nvidia": cli_provider_status("nvidia", "NVIDIA NIM (via OpenCode CLI)", "free_tier"),
        "free_cli_models": free_cli[:80],
        "excluded": {
            "ollama": "Local inference (Ollama) is excluded from every COSMOS list, router and benchmark.",
        },
        "policy": {
            "free_first": True,
            "silent_paid_fallback": False,
            "never_treat_web_as_api": True,
            "disabled_entries_stay_visible": True,
        },
    }


def available_free_sources():
    """Orderd list of currently usable free sources for the router."""
    result = []
    try:
        gemini = gemini_api_status(probe=False)
        if gemini.get("available") and gemini.get("models"):
            result.append({"source": "gemini_api", "billing": "free_tier",
                           "models": [m["id"] for m in gemini["models"]][:10]})
    except Exception:
        pass
    for provider_id in ("opencode", "groq", "nvidia", "openrouter"):
        auth_sources = _opencode_auth_sources()
        if provider_id not in auth_sources and provider_id != "opencode":
            continue
        catalog, _err = _catalog_models()
        if _err:
            break
        if provider_id == "opencode":
            models = [m["id"] for m in catalog
                      if m["provider"] == "opencode" and m["id"].endswith("-free")]
            billing = "free"
        else:
            models = [m["id"] for m in catalog
                      if m["provider"] == provider_id and billing_for(provider_id, m["id"]) in ("free", "free_tier")]
            billing = "free_tier"
        if models:
            result.append({"source": provider_id, "billing": billing, "models": models[:10]})
    return result
