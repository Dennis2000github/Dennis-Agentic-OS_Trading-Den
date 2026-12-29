"""Text-model helpers for the framework router.

There is exactly ONE model selector in the product: the existing Agent/Model
dropdown (``/api/agents/<id>/models`` plus the per-division COSMOS selection in
``data/cosmos/llm.json``). This module adds no second registry and no second
selector — it only gives the router honest billing labels, access types and
availability for candidate models:

* ``free`` (no cost) / ``free_tier`` (free, quota unprobed) / ``paid`` /
  ``web_only`` (consumer web access, never machine-usable) /
  ``entitlement_dependent``;
* capabilities only where a real source reports them (Gemini input token
  limits); everything else stays ``not_probed`` instead of being guessed.

Ollama / local inference is excluded from every list.
"""

from __future__ import annotations

from . import agent_registry
from . import cosmos_model_sources as sources

AGENT_ID = "opencode"


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------
def _gemini_rows():
    rows = []
    try:
        gemini = sources.gemini_api_status(probe=False)
    except Exception:
        gemini = {"available": False, "models": []}
    for model in gemini.get("models") or []:
        rows.append({
            "id": model["id"],
            "provider": "google",
            "label": model.get("name") or model["id"],
            "billing": "free_tier",
            "access": "api",
            "available": bool(gemini.get("available")),
            "enabled": True,
            "context_window": model.get("context_window"),
            "capabilities": {"writing": None, "reasoning": None, "tools": None,
                             "source": "google models list (context window real; quality not probed)"},
            "quota": gemini.get("quota"),
            "source_module": "gemini_api",
            "notes": "Free tier from aistudio.google.com key stored in Provider Setup.",
        })
    return rows


def _antigravity_rows():
    try:
        agy = sources.antigravity_status()
    except Exception:
        agy = {"available": False, "models": [], "quota": None}
    quota = agy.get("quota")
    quota_note = None
    if isinstance(quota, dict) and "weekly_limit_remaining_percent" in quota:
        quota_note = "%d%% weekly limit remaining, resets %s" % (
            quota["weekly_limit_remaining_percent"], quota.get("resets_at"))
    rows = []
    for model in agy.get("models") or []:
        rows.append({
            "id": model["id"],
            "provider": "google-deepmind",
            "label": model.get("name") or model["id"],
            "billing": "free_tier",
            "access": "cli",
            "available": bool(agy.get("available")),
            "enabled": True,
            "context_window": None,
            "capabilities": {"writing": None, "reasoning": None, "tools": None, "source": "not_probed"},
            "quota": quota_note,
            "source_module": "antigravity",
            "notes": "Official `agy` CLI only. Entitlement- and quota-dependent; separate from the Gemini API key.",
        })
    return rows


def _claude_rows():
    rows = []
    for entry in sources.claude_entries():
        rows.append({
            "id": entry["id"],
            "provider": "anthropic",
            "label": entry["label"],
            "billing": entry["billing"],
            "access": entry["access"],
            "available": bool(entry.get("available")),
            "enabled": bool(entry.get("enabled", True)),
            "context_window": None,
            "capabilities": {"writing": None, "reasoning": None, "tools": None, "source": "not_probed"},
            "quota": None,
            "source_module": "claude",
            "notes": entry.get("reason") or "Disabled entries stay visible with the real reason.",
        })
    return rows


def _cli_rows(catalog):
    agent = agent_registry.get_agent(AGENT_ID)
    cli_ok, cli_reason = agent_registry.availability(agent) if agent else (False, "OpenCode CLI not installed")
    auth_sources = sources._opencode_auth_sources()
    rows = []
    seen = set()
    for model in catalog:
        model_id = model["id"]
        if model_id in seen:
            continue
        seen.add(model_id)
        provider = model["provider"]
        if str(provider).startswith("ollama"):
            continue  # local inference is excluded everywhere, defense in depth
        billing = sources.billing_for(provider, model_id)
        provider_configured = provider in auth_sources
        rows.append({
            "id": model_id,
            "provider": provider,
            "label": model_id,
            "billing": billing or "paid",
            "access": "cli",
            "available": bool(cli_ok and (provider_configured or provider == "opencode")),
            "enabled": True,
            "context_window": None,
            "capabilities": {"writing": None, "reasoning": None, "tools": None, "source": "not_probed"},
            "quota": "free tier — quota unprobed" if billing in ("free", "free_tier") else None,
            "source_module": "opencode",
            "notes": None if cli_ok else cli_reason,
        })
    return rows


def catalog(refresh=False):
    """Full provider-grouped catalog (internal helper; no secrets, no Ollama)."""
    raw, catalog_error = sources._catalog_models()
    rows = []
    rows.extend(_gemini_rows())
    rows.extend(_antigravity_rows())
    rows.extend(_cli_rows(raw))
    rows.extend(_claude_rows())

    groups = {}
    for row in rows:
        group = groups.setdefault(row["provider"], {
            "id": row["provider"],
            "label": _PROVIDER_LABELS.get(row["provider"], row["provider"]),
            "models": [],
        })
        group["models"].append(row)
    order = ["google", "google-deepmind", "anthropic", "opencode", "groq", "nvidia", "openrouter", "openai"]
    grouped = []
    for provider in order:
        if provider in groups:
            grouped.append(groups.pop(provider))
    for provider in sorted(groups):
        grouped.append(groups[provider])
    for group in grouped:
        group["model_count"] = len(group["models"])
        group["free_count"] = sum(1 for m in group["models"] if m["billing"] in ("free", "free_tier"))
    free_rows = [row for row in rows if row["billing"] in ("free", "free_tier") and row["available"] and row["enabled"]]
    return {
        "ok": True,
        "generated_iso": sources.common.iso(),
        "catalog_error": catalog_error,
        "groups": grouped,
        "total_models": len(rows),
        "free_first_default_chain": [row["id"] for row in free_rows][:25],
        "excluded": {"ollama": "Local inference (Ollama) is excluded from COSMOS."},
        "policy": {
            "allow_paid_default": False,
            "silent_paid_fallback": False,
            "never_treat_web_as_api": True,
        },
    }


_PROVIDER_LABELS = {
    "google": "Google (Gemini API)",
    "google-deepmind": "Google DeepMind (Antigravity)",
    "anthropic": "Anthropic (Claude)",
    "opencode": "OpenCode",
    "groq": "Groq",
    "nvidia": "NVIDIA NIM",
    "openrouter": "OpenRouter",
    "openai": "OpenAI",
}


def model_row(model_id):
    """Find one model row across all live sources (used for validation/routing)."""
    model_id = str(model_id or "").strip()
    if not model_id:
        return None
    # Gemini API ids resolve without a provider prefix ("gemini-...").
    if model_id.startswith("gemini"):
        for row in _gemini_rows():
            if row["id"] == model_id:
                return row
    if model_id.startswith("claude-"):
        for row in _claude_rows():
            if row["id"] == model_id:
                return row
    raw, _err = sources._catalog_models()
    for model in raw:
        if model["id"] == model_id:
            billing = sources.billing_for(model["provider"], model["id"]) or "paid"
            return {
                "id": model["id"],
                "provider": model["provider"],
                "label": model["id"],
                "billing": billing,
                "access": "cli",
                "available": True,
                "enabled": True,
                "context_window": None,
                "capabilities": {"writing": None, "reasoning": None, "tools": None, "source": "not_probed"},
                "quota": None,
                "source_module": "opencode",
                "notes": None,
            }
    return None

