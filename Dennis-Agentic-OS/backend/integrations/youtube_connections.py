"""Unified list of YouTube channels the owner has connected.

A channel can be connected through three different connectors:

* ``composio`` — the shared Composio session link;
* ``google-oauth`` — Direct Google OAuth used by GENESIS publishing;
* ``youtube-login`` — a read-only Google sign-in for channel identity.

This store records every resolved channel regardless of connector. It is a
directory of *saved channels* only: it never holds tokens or credentials, and
it never proves a live connection by itself. Selecting a saved channel only
sets the active channel for the COSMOS YouTube division (no re-auth).

Storage follows the integrations conventions: one versioned JSON file under
``data/integrations/`` with atomic 0600 writes and a bounded list.
"""

from __future__ import annotations

import os

from . import store

CONNECTIONS_FILE = os.path.join(store.INTEGRATIONS_DIR, "youtube", "connected-channels.json")
MAX_CHANNELS = 50

PROVIDERS = ("composio", "google-oauth", "youtube-login")
PROVIDER_LABELS = {
    "composio": "Composio connector",
    "google-oauth": "Direct Google OAuth",
    "youtube-login": "YouTube login account",
}


class ConnectionsError(store.IntegrationError):
    pass


def _clean(value, limit):
    return store.clean_text(value, "Channel field", limit) or None


def public(row):
    """Return a sanitized channel row for the API (never credentials)."""
    return {
        "id": row.get("id"),
        "channel_id": row.get("channel_id"),
        "name": row.get("name"),
        "handle": row.get("handle"),
        "avatar_url": row.get("avatar_url"),
        "provider": row.get("provider"),
        "provider_label": PROVIDER_LABELS.get(row.get("provider"), row.get("provider")),
        "connection_id": row.get("connection_id"),
        "active": bool(row.get("active")),
        "connected_at_iso": row.get("connected_at_iso"),
        "last_used_at_iso": row.get("last_used_at_iso"),
    }


def _load():
    try:
        return store.load_store(CONNECTIONS_FILE, "channels")
    except store.IntegrationError:
        # A corrupt/unreadable store degrades to an empty directory; it never
        # blocks the Switch Channel menu.
        return []


def _save(items):
    store.save_store(CONNECTIONS_FILE, "channels", items[:MAX_CHANNELS])


def list_saved():
    """All saved channels, most recently used first."""
    with store.lock():
        rows = [public(row) for row in _load()]
    rows.sort(key=lambda row: (row.get("last_used_at_iso") or ""), reverse=True)
    return rows


def active_channel():
    """The channel currently selected for the division, or None."""
    with store.lock():
        for row in _load():
            if row.get("active"):
                return public(row)
    return None


def save_channel(provider, channel_id, name, *, handle=None, avatar_url=None,
                 connection_id=None, activate=True):
    """Upsert a resolved channel into the unified saved list.

    ``provider`` must be one of :data:`PROVIDERS`. A channel is keyed by
    provider + channel id (or connection id when YouTube did not return one),
    so re-authorizing the same channel updates it instead of duplicating it.
    """
    provider_value = store.clean_text(provider, "Provider", 30, required=True)
    if provider_value not in PROVIDERS:
        raise ConnectionsError(
            "invalid_provider", "Unknown channel provider: %s." % provider_value, 400
        )
    channel_value = _clean(channel_id, 80)
    connection_value = _clean(connection_id, 80)
    if not (channel_value or connection_value):
        raise ConnectionsError(
            "channel_required", "A channel id or connection id is required.", 400
        )
    name_value = _clean(name, 160)
    if not name_value:
        raise ConnectionsError("name_required", "A channel name is required.", 400)

    key = "%s:%s" % (provider_value, channel_value or connection_value)
    row = {
        "id": key,
        "channel_id": channel_value,
        "name": name_value,
        "handle": _clean(handle, 80),
        "avatar_url": _clean(avatar_url, 500),
        "provider": provider_value,
        "provider_label": PROVIDER_LABELS[provider_value],
        "connection_id": connection_value,
        "active": False,
        "connected_at_iso": store.iso(),
        "last_used_at_iso": store.iso(),
    }
    with store.lock():
        items = _load()
        index = next((i for i, item in enumerate(items) if item.get("id") == key), None)
        if index is None:
            items.insert(0, row)
        else:
            previous = items[index]
            row["connected_at_iso"] = previous.get("connected_at_iso") or row["connected_at_iso"]
            row["active"] = bool(previous.get("active"))
            items[index] = row
        if activate:
            for item in items:
                item["active"] = item.get("id") == key
            row["active"] = True
        _save(items)
    return public(row)


def set_active(record_id):
    """Mark one saved channel active. This never re-authenticates anything."""
    record = store.clean_text(record_id, "Channel", 200, required=True)
    with store.lock():
        items = _load()
        match = next((item for item in items if item.get("id") == record), None)
        if match is None:
            raise ConnectionsError("channel_not_found", "Saved channel not found.", 404)
        for item in items:
            item["active"] = item.get("id") == record
            if item.get("id") == record:
                item["last_used_at_iso"] = store.iso()
        _save(items)
        return public(match)
