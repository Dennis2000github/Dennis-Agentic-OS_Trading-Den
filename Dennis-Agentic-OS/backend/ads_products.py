"""Product submissions + craft pipeline — the Ads Studio product-to-creative flow.

The owner pastes Shopee Affiliate links (one or many). Craft = product
intelligence + original asset retrieval + AI image crafting + a creative
Recommendation. Craft NEVER starts video production — that is an explicit
GENESIS handoff (see ads_recommendations + genesis intake).

Access order (honest, no invented credentials):
  1. Official Shopee Affiliate API when credentials exist
     (``backend.integrations.shopee`` — productOfferV2 / catalog lookup).
  2. Authorized link resolution (``backend.studio_affiliate``): static
     fetch first, local Chrome via Playwright as fallback, all through the
     SSRF guard. Browser automation is optional; when unavailable the
     failure is reported and the owner can supply data manually.
  3. Manual product information + uploaded assets (owner fallback).

Pipeline states per product: pending -> validating -> accessing_product ->
extracting_information -> downloading_images -> analyzing -> selecting_style
-> crafting_images -> preparing_recommendation -> completed
(any step may end in failed | requires_attention).

Robustness: bounded thread pool (2 workers — small development machine),
per-product error isolation (one failure never stops a batch), retry-safe
craft (same product id, states reset), interrupted-on-restart recovery,
and a processing history on every record.
"""

from __future__ import annotations

import json
import os
import queue
import re
import tempfile
import threading
import time
import uuid

from . import config
from . import ads_image_engines  # noqa: F401 — craft image engine router
from . import studio_affiliate   # noqa: F401 — module-level so tests can patch
from . import studio_free        # noqa: F401
from . import studio_media       # noqa: F401
from . import video_formats      # noqa: F401 — format registry access

DATA_DIR = os.path.join(config.DATA_DIR, "studio")
PRODUCTS_FILE = os.path.join(DATA_DIR, "ads_products.json")
SELECTION_FILE = os.path.join(DATA_DIR, "ads_craft_selection.json")

SCHEMA_VERSION = 1
MAX_PRODUCTS = 300
MAX_IMAGES_PER_PRODUCT = 8
CRAFT_WORKERS = 2
CRAFT_IMAGE_TIMEOUT_S = 300

# Creative-direction selection modes (the 3-level dropdown):
#   auto   — AI analyzes the product and recommends a complete Ads Style
#   format — the owner manually pinned one Ads Format (Level 2)
#   style  — the owner manually pinned one Ads Style preset (Level 1)
SELECTION_MODES = ("auto", "format", "style")

STATES = (
    "pending", "validating", "accessing_product", "extracting_information",
    "downloading_images", "analyzing", "selecting_style", "crafting_images",
    "preparing_recommendation", "completed", "failed", "requires_attention",
)

_terminal = ("completed", "failed", "requires_attention")

_lock = threading.RLock()
# Bounded daemon-thread pool (cosmos_scheduler pattern): daemon threads keep
# interpreter shutdown clean even if a worker is between polls, and the
# bounded size respects the small development machine.
_queue = queue.Queue()
_threads_started = False
_threads_lock = threading.Lock()


class ProductError(Exception):
    def __init__(self, message, code="product_error", status=400):
        super().__init__(message)
        self.code = code
        self.status = status


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------
def _read_store():
    try:
        with open(PRODUCTS_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) and data.get("version") == SCHEMA_VERSION else {}
    except (OSError, ValueError):
        return {}


def _write_store(data):
    data.setdefault("version", SCHEMA_VERSION)
    os.makedirs(DATA_DIR, exist_ok=True)
    import tempfile
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".ads-products-", suffix=".json")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, PRODUCTS_FILE)
        os.chmod(PRODUCTS_FILE, 0o600)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    finally:
        _notify()


def _iso_now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# Simple change signal so the API layer can cheaply expose "queue changed".
_listeners = []


def _notify():
    for listener in list(_listeners):
        try:
            listener()
        except Exception:
            pass


def on_change(listener):
    if callable(listener) and listener not in _listeners:
        _listeners.append(listener)


# ---------------------------------------------------------------------------
# Link parsing / submission
# ---------------------------------------------------------------------------
_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


def _parse_links(payload_links):
    """Accept a string blob (multiline ok) or a list; return ordered unique urls."""
    urls = []
    seen = set()
    if isinstance(payload_links, str):
        candidates = _URL_RE.findall(payload_links)
    elif isinstance(payload_links, list):
        candidates = []
        for item in payload_links:
            candidates.extend(_URL_RE.findall(str(item or "")))
    else:
        candidates = []
    for url in candidates:
        url = url.rstrip(").,;")
        key = url.lower()
        if key in seen:
            continue
        seen.add(key)
        urls.append(url)
    return urls


def add_links(payload):
    """Submit one or many affiliate links. Idempotent per canonical URL.

    The ORIGINAL affiliate URL (with its tracking parameters) is preserved
    verbatim on the record; only the dedupe key is canonicalized.
    ``origin`` marks how the link arrived — "link" (owner paste) or
    "autonomous" (the COSMOS discovery loop) — and travels onto the
    Recommendation so the UI can tag it.
    """
    from . import studio_affiliate
    links = _parse_links((payload or {}).get("links"))
    if not links:
        raise ProductError("Paste at least one product or affiliate link.", "no_links")
    origin = "autonomous" if str((payload or {}).get("origin") or "") == "autonomous" else "link"
    added, duplicates, invalid = [], [], []
    with _lock:
        store = _read_store()
        products = store.get("products") or []
        by_key = {p.get("dedupe_key"): p for p in products}
        existing_keys = set(by_key)
        now = _iso_now()
        for url in links:
            platform = studio_affiliate.detect_platform(url)
            try:
                canonical = studio_affiliate.canonicalize_url(url)
            except Exception:
                canonical = url
            key = (platform or "?") + "|" + (canonical or url).lower()
            if not platform:
                invalid.append({"url": url, "reason": "Only Shopee, Lazada and TikTok Shop links are supported."})
                continue
            if key in existing_keys:
                # Not a dead end: the paste maps to the existing product so the
                # UI lists it with its Craft button (fetch images / build the
                # Recommendation on the owner's click).
                existing = by_key.get(key) or {}
                duplicates.append({
                    "url": url,
                    "reason": "Already submitted (same product).",
                    "product": _public(existing),
                })
                continue
            record = {
                "id": "prod_" + uuid.uuid4().hex[:16],
                "raw_url": url,
                "dedupe_key": key,
                "platform": platform,
                "canonical_url": canonical,
                "source": "link",
                "origin": origin,
                "status": "pending",
                "progress": [{"iso": now, "state": "pending", "note": "Link submitted."}],
                "error": None,
                "attention_reason": None,
                "product": {},
                "images": [],
                "manual_data": None,
                "analysis": None,
                "style": None,
                "subject_mode_override": None,
                "character_id_override": None,
                "craft": None,
                "crafted_images": [],
                "recommendation_id": None,
                "created_at": time.time(),
                "created_iso": now,
                "updated_iso": now,
            }
            products.insert(0, record)
            existing_keys.add(key)
            by_key[key] = record  # a later link in this same batch dedupes to it
            added.append(_public(record))
        if len(products) > MAX_PRODUCTS:
            removable = [p for p in products[len(products) - MAX_PRODUCTS:]
                         if p.get("status") in ("completed", "failed")]
            products = removable + [p for p in products if p.get("status") not in ("completed", "failed")]
        store["products"] = products
        store["updated_iso"] = now
        _write_store(store)
    return {"added": added, "duplicates": duplicates, "invalid": invalid}


def add_candidate(payload):
    """Register an autonomous-discovery candidate as a craftable product.

    With a verified Shopee URL this delegates to add_links (the normal
    fetch path). Without one — the pool was walled and the agent returned
    a hypothesis — the candidate is still crafted, from its OWN data:
    no fetch, no original images, the AI-crafted images carry the
    Recommendation, and the missing link is recorded as an honest data
    gap (owner request: craft candidates even without the affiliate link).
    Returns the add_links shape: {added, duplicates, invalid}.
    """
    if not isinstance(payload, dict):
        raise ProductError("A candidate payload object is required.", "invalid_payload")
    url = str(payload.get("product_url") or payload.get("url") or "").strip()
    if url and "shopee" in url.lower():
        return add_links({"links": url, "origin": "autonomous"})

    title = str(payload.get("title") or payload.get("name") or "").strip()[:200]
    if not title:
        raise ProductError("A candidate needs at least a name to craft from.", "no_title")
    now = _iso_now()
    key = "candidate|" + re.sub(r"\s+", " ", title.lower()).strip()
    record = {
        "id": "prod_" + uuid.uuid4().hex[:16],
        "raw_url": None,  # no link — the worker takes the candidate path
        "dedupe_key": key,
        "platform": "shopee",
        "canonical_url": None,
        "source": "candidate",
        "origin": "autonomous",
        "status": "pending",
        "progress": [{"iso": now, "state": "pending", "note": "Candidate submitted (no affiliate link yet)."}],
        "error": None,
        "attention_reason": None,
        "product": {},
        "images": [],
        "manual_data": {
            "title": title,
            "description": str(payload.get("description") or "")[:2000],
            "category": str(payload.get("category") or "")[:200],
            "price": {"raw": str(payload.get("price_text") or "")[:80]} if payload.get("price_text") else None,
        },
        "candidate": {
            "relevance_score": payload.get("relevance_score"),
            "evidence_status": payload.get("evidence_status") or "hypothesis",
            "image_url": str(payload.get("image_url") or "")[:600],
        },
        "analysis": None,
        "style": None,
        "subject_mode_override": None,
        "character_id_override": None,
        "craft": None,
        "crafted_images": [],
        "recommendation_id": None,
        "created_at": time.time(),
        "created_iso": now,
        "updated_iso": now,
    }
    with _lock:
        store = _read_store()
        products = store.get("products") or []
        by_key = {p.get("dedupe_key"): p for p in products}
        if key in by_key:
            existing = by_key[key]
            return {"added": [], "duplicates": [{"url": title, "reason": "Already crafted (same candidate).",
                                                 "product": _public(existing)}], "invalid": []}
        products.insert(0, record)
        if len(products) > MAX_PRODUCTS:
            removable = [p for p in products[len(products) - MAX_PRODUCTS:]
                         if p.get("status") in ("completed", "failed")]
            products = removable + [p for p in products if p.get("status") not in ("completed", "failed")]
        store["products"] = products
        store["updated_iso"] = now
        _write_store(store)
    return {"added": [_public(record)], "duplicates": [], "invalid": []}


def list_products(status=None, query=None):
    with _lock:
        store = _read_store()
    products = store.get("products") or []
    needle = str(query or "").strip().lower()
    out = []
    for product in products:
        if status and product.get("status") != status:
            continue
        if needle:
            hay = " ".join([
                product.get("raw_url", ""), (product.get("product") or {}).get("title", ""),
                product.get("platform", ""),
            ]).lower()
            if needle not in hay:
                continue
        out.append(_public(product))
    return out


def get_product(product_id):
    with _lock:
        store = _read_store()
    for product in store.get("products") or []:
        if product.get("id") == str(product_id or ""):
            return _public(product)
    raise ProductError("Unknown product: %s" % product_id, "product_not_found", 404)


def _get_locked(store, product_id):
    for product in store.get("products") or []:
        if product.get("id") == str(product_id or ""):
            return product
    return None


def _public(product):
    out = dict(product)
    for image in out.get("images") or []:
        if image.get("media_id"):
            image["url"] = "/api/studio/media/%s" % image["media_id"]
    for image in out.get("crafted_images") or []:
        if image.get("media_id"):
            image["url"] = "/api/studio/media/%s" % image["media_id"]
    return out


def remove_product(product_id):
    with _lock:
        store = _read_store()
        product = _get_locked(store, product_id)
        if not product:
            raise ProductError("Unknown product: %s" % product_id, "product_not_found", 404)
        if product.get("status") not in _terminal and product.get("status") != "pending":
            raise ProductError(
                "This product is still processing (%s). Cancel or wait before removing."
                % product.get("status"), "product_busy", 409,
            )
        store["products"] = [p for p in store["products"] if p.get("id") != product["id"]]
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return True


def reset_to_pending(product_id):
    """Put a crafted product back to pending (its Recommendation was deleted).

    The record keeps its identity and dedupe key; the owner can re-craft it
    from its card (Craft button) or simply re-paste the link — either way the
    pipeline runs again from the top. Original assets are preserved.
    """
    with _lock:
        store = _read_store()
        product = _get_locked(store, product_id)
        if not product:
            return False
        if product.get("status") not in _terminal and product.get("status") != "pending":
            return False  # mid-craft — leave it alone
        product["recommendation_id"] = None
        product["error"] = None
        product["attention_reason"] = None
        _progress(product, "pending", "Recommendation deleted — ready to craft again.")
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return True


def _progress(product, state, note=""):
    product.setdefault("progress", []).append(
        {"iso": _iso_now(), "state": state, "note": str(note or "")[:300]})
    product["status"] = state
    product["updated_iso"] = _iso_now()


def _fail(product, code, message, attention=False):
    product["error"] = {"code": str(code), "message": str(message)[:500]}
    product["status"] = "requires_attention" if attention else "failed"
    product["attention_reason"] = str(message)[:500] if attention else None
    product.setdefault("progress", []).append(
        {"iso": _iso_now(), "state": product["status"], "note": "%s: %s" % (code, message)[:290]})
    product["updated_iso"] = _iso_now()


# ---------------------------------------------------------------------------
# Manual fallback (owner-provided product data)
# ---------------------------------------------------------------------------
def set_manual_product(product_id, payload):
    """Provide product information/images by hand (fallback when automated
    access fails). Images: media ids from /api/studio/free/uploads or
    product URLs already imported into the media library."""
    if not isinstance(payload, dict):
        raise ProductError("A manual payload object is required.", "invalid_payload")
    with _lock:
        store = _read_store()
        product = _get_locked(store, product_id)
        if not product:
            raise ProductError("Unknown product: %s" % product_id, "product_not_found", 404)
        if product.get("status") not in _terminal and product.get("status") != "pending":
            raise ProductError("Wait for the current craft attempt to finish first.", "product_busy", 409)
        current = product.get("manual_data") or {}
        for key in ("title", "description", "category", "seller", "availability"):
            if key in payload and payload[key] is not None:
                current[key] = str(payload[key]).strip()[:2000]
        if isinstance(payload.get("price"), dict):
            current["price"] = {
                "min": payload["price"].get("min"), "max": payload["price"].get("max"),
                "currency": str(payload["price"].get("currency") or "")[:8],
                "raw": str(payload["price"].get("raw") or "")[:80],
            }
        elif isinstance(payload.get("price"), str) and payload["price"].strip():
            current["price"] = {"raw": payload["price"].strip()[:80], "best_effort": True}
        if isinstance(payload.get("media_ids"), list):
            current["media_ids"] = [str(m)[:40] for m in payload["media_ids"][:MAX_IMAGES_PER_PRODUCT]]
        product["manual_data"] = current
        product["source"] = "manual" if not (product.get("product") or {}) else product.get("source")
        _progress(product, "pending", "Manual product data updated.")
        store["updated_iso"] = _iso_now()
        _write_store(store)
        snapshot = _public(product)
    craft_product(product_id)
    return snapshot


# ---------------------------------------------------------------------------
# Craft queue
# ---------------------------------------------------------------------------
def _get_executor():
    """Start the bounded daemon worker pool once. Returns a submit function."""
    global _threads_started
    with _threads_lock:
        if not _threads_started:
            _threads_started = True

            def _loop():
                while True:
                    try:
                        product_id = _queue.get(timeout=1)
                    except queue.Empty:
                        continue
                    try:
                        _craft_worker(product_id)
                    except Exception:  # noqa: BLE001 — pool must survive anything
                        pass
                    finally:
                        _queue.task_done()

            for index in range(CRAFT_WORKERS):
                worker = threading.Thread(target=_loop, name="ads-craft-%d" % index, daemon=True)
                worker.start()
    return _queue.put


def craft_product(product_id):
    """Queue one product for crafting. Returns its record immediately."""
    with _lock:
        store = _read_store()
        product = _get_locked(store, product_id)
        if not product:
            raise ProductError("Unknown product: %s" % product_id, "product_not_found", 404)
        if product.get("status") not in _terminal and product.get("status") != "pending":
            raise ProductError("This product is already crafting (%s)." % product["status"],
                               "craft_in_progress", 409)
        product["error"] = None
        product["attention_reason"] = None
        _progress(product, "pending", "Queued for crafting.")
        store["updated_iso"] = _iso_now()
        _write_store(store)
        snapshot = _public(product)
    _get_executor()(product_id)
    return snapshot


def craft_all():
    """Craft every submitted-but-not-done product. Each product is isolated:
    one failure never stops the rest."""
    with _lock:
        store = _read_store()
        targets = [p["id"] for p in store.get("products") or []
                   if p.get("status") in ("pending", "failed", "requires_attention")]
    for product_id in targets:
        try:
            craft_product(product_id)
        except ProductError:
            continue  # raced to non-queueable state — leave others untouched
    return {"queued": len(targets)}


def queue_status():
    with _lock:
        store = _read_store()
    products = store.get("products") or []
    counts = {}
    for product in products:
        counts[product.get("status", "pending")] = counts.get(product.get("status", "pending"), 0) + 1
    active = [p["id"] for p in products if p.get("status") not in _terminal and p.get("status") != "pending"]
    return {"counts": counts, "active": active, "total": len(products)}


def recover_interrupted():
    """Startup recovery: anything caught mid-flight by a restart becomes
    requires_attention (retry-safe — original assets are never lost)."""
    with _lock:
        store = _read_store()
        recovered = 0
        for product in store.get("products") or []:
            if product.get("status") not in _terminal and product.get("status") != "pending":
                _fail(product, "interrupted", "Crafting was interrupted by an application restart.",
                      attention=True)
                recovered += 1
        if recovered:
            store["updated_iso"] = _iso_now()
            _write_store(store)
    return {"recovered": recovered}


# ---------------------------------------------------------------------------
# Creative-direction selection (the 3-level dropdown state)
# ---------------------------------------------------------------------------
def get_creative_selection():
    try:
        with open(SELECTION_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    mode = data.get("mode") if data.get("mode") in SELECTION_MODES else "auto"
    from . import ads_recommendations
    return {
        "mode": mode,
        "format_id": str(data.get("format_id") or "") if mode == "format" else None,
        "style_id": str(data.get("style_id") or "") if mode == "style" else None,
        # Global Ads Duration (whole seconds, default 10s). Every new
        # recommendation starts here; switching it syncs active cards.
        "duration_seconds": ads_recommendations.clean_duration_seconds(
            data.get("duration_seconds"), ads_recommendations.DEFAULT_DURATION_SECONDS),
        "updated_iso": data.get("updated_iso"),
    }


def set_creative_selection(mode, format_id=None, style_id=None, duration_seconds=None):
    from . import ads_recommendations
    current = get_creative_selection()
    # ``mode`` is optional: a Duration-only update keeps the stored creative
    # mode (and its pinned format/style) untouched.
    if mode is None or str(mode).strip() == "":
        mode = current["mode"]
    mode = str(mode or "auto").strip()
    if mode not in SELECTION_MODES:
        raise ProductError("Selection mode must be auto, format or style.", "invalid_selection_mode")
    payload = {"mode": mode, "format_id": None, "style_id": None}
    if mode == "format":
        from . import video_formats
        video_formats.get_format(format_id or current.get("format_id"))  # raises when unknown
        payload["format_id"] = str(format_id or current.get("format_id"))[:80]
    if mode == "style":
        from . import ads_styles
        effective_style = style_id or current.get("style_id")
        if str(effective_style or "").startswith("format:"):
            payload["mode"] = "format"
            payload["format_id"] = str(effective_style)[len("format:"):]
        else:
            ads_styles.get_style(effective_style)  # raises when unknown
            payload["style_id"] = str(effective_style)[:80]
    if duration_seconds is not None:
        payload["duration_seconds"] = ads_recommendations.clean_duration_seconds(duration_seconds)
    else:
        payload["duration_seconds"] = current.get("duration_seconds")
    import datetime
    payload["updated_iso"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    os.makedirs(DATA_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".ads-selection-", suffix=".json")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, SELECTION_FILE)
        os.chmod(SELECTION_FILE, 0o600)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    # Global switch → every active Ads recommendation follows (the backend
    # mirror of the UI sync): style into style-mode recommendations, duration
    # into all of them. Best-effort — the saved selection always stands.
    try:
        style_changed = payload.get("style_id") and payload.get("style_id") != current.get("style_id")
        duration_changed = payload.get("duration_seconds") != current.get("duration_seconds")
        if style_changed or duration_changed:
            ads_recommendations.sync_creative(
                style_id=payload.get("style_id") if style_changed else None,
                duration_seconds=payload.get("duration_seconds") if duration_changed else None,
            )
    except Exception:  # noqa: BLE001 — sync never blocks the owner's save
        pass
    return payload


# ---------------------------------------------------------------------------
# Product intelligence (heuristic; verified facts vs inferred suggestions)
# ---------------------------------------------------------------------------
_CATEGORY_BUCKETS = [
    ("womens apparel", ["dress", "blouse", "skirt", "leggings", "bra", "women's clothing", "saree"]),
    ("mens apparel", ["men's shirt", "polo", "men's pants", "jersey", "hoodie men"]),
    ("apparel", ["shirt", "t-shirt", "tshirt", "pants", "jeans", "jacket", "hoodie", "outfit", "clothing",
                 "apparel", "uniform", "shorts", "cardigan", "sweater", "socks", "underwear", "pajama"]),
    ("shoes", ["shoes", "sneakers", "heels", "sandals", "slippers", "boots", "loafers"]),
    ("bags", ["bag", "handbag", "backpack", "tote", "wallet", "luggage"]),
    ("jewelry", ["jewelry", "necklace", "earrings", "ring", "bracelet", "watch"]),
    ("beauty", ["makeup", "lipstick", "serum", "skincare", "cream", "toner", "sunscreen", "foundation",
                "mascara", "perfume", "fragrance", "shampoo", "conditioner", "hair"]),
    ("electronics", ["phone", "charger", "earbuds", "headset", "headphone", "bluetooth", "smart watch",
                     "power bank", "cable", "adapter", "laptop", "tablet", "camera", "speaker", "led",
                     "lamp", "gadget", "usb", "wireless"]),
    ("home", ["organizer", "storage", "cleaning", "mop", "towel", "curtain", "bedding", "pillow", "vase",
              "hanger", "shelf", "decor", "humidifier", "fan"]),
    ("kitchen", ["kitchen", "cookware", "pan", "pot", "blender", "utensil", "bottle", "mug", "container",
                 "knife", "peeler", "grinder"]),
    ("health", ["supplement", "vitamin", "massager", "fitness", "yoga", "exercise", "therapy", "posture"]),
    ("toys", ["toy", "lego", "doll", "puzzle", "figures", "kids"]),
    ("automotive", ["car", "motorcycle", "auto", "dash", "tire", "vehicle", "helm"]),
    ("pet", ["pet", "dog", "cat", "aquarium", "bird"]),
]


def _guess_category(text):
    lowered = text.lower()
    best, best_hits = "other", 0
    for bucket, needles in _CATEGORY_BUCKETS:
        hits = sum(1 for needle in needles if needle in lowered)
        if hits > best_hits:
            best, best_hits = bucket, hits
    return best


_BENEFIT_WORDS = ("easy", "portable", "durable", "waterproof", "rechargeable", "foldable", "adjustable",
                  "lightweight", "reusable", "quick", "fast", "comfortable", "premium", "compact",
                  "wireless", "anti-", "multi", "set", "upgrade", "new")


def _analyze_product(record):
    """Split product intelligence into VERIFIED facts (retrieved) and
    INFERRED marketing suggestions (clearly labeled). Nothing is invented:
    absent prices/ratings/sold counts are listed as unavailable."""
    payload = record.get("product") or {}
    manual = record.get("manual_data") or {}
    title = payload.get("title") or manual.get("title") or ""
    description = payload.get("description") or manual.get("description") or ""
    blob = " ".join([title, description]).strip()
    verified = {
        "title": title or None,
        "description": description or None,
        "price": payload.get("price") or manual.get("price") or None,
        "rating": payload.get("rating"),
        "sold_count": payload.get("sold_count"),
        "seller": payload.get("seller") or manual.get("seller") or None,
        "variations": payload.get("variations") or [],
        "commission": payload.get("commission"),
        "availability": payload.get("availability") or manual.get("availability") or None,
        "source_platform": record.get("platform"),
        "resolved_via": payload.get("resolved_via"),
    }
    missing = [key for key, value in verified.items()
               if value is None and key in ("price", "rating", "sold_count", "seller")]
    lines = [ln.strip(" -•*") for ln in re.split(r"[\n;]+|(?<=[.!?])\s+", description) if ln.strip()]
    features = [ln for ln in lines if any(w in ln.lower() for w in _BENEFIT_WORDS)][:6]
    category = manual.get("category") or payload.get("category") or _guess_category(blob)
    price = verified.get("price") or {}
    price_raw = str(price.get("raw") or "")
    motivations = ["Everyday usefulness — the product solves a repeated task."]
    if any(w in blob.lower() for w in ("gift", "give", "present")):
        motivations.append("Giftability — easy to give, easy to love.")
    if any(w in blob.lower() for w in ("sale", "discount", "voucher", "deal", "promo")):
        motivations.append("Deal-seeking — a visible discount drives the click.")
    inferred = {
        "what_it_is": (lines[0] if lines else title) or "Product details pending.",
        "category": category,
        "visual_characteristics": "See original images — preserve exact shape, color, materials and branding.",
        "features": features or ["Key features pending richer product information."],
        "benefits": [f for f in features if any(w in f.lower() for w in _BENEFIT_WORDS)][:3],
        "audience": {
            "apparel": "Fashion-conscious shoppers, 18-40, mobile-first.",
            "shoes": "Trend-led sneaker and everyday footwear shoppers.",
            "bags": "Practical everyday-carry shoppers; strong gifting angle.",
            "jewelry": "Style-led shoppers; gifting and self-reward motivations.",
            "beauty": "Routine-driven beauty and skincare shoppers, 18-45.",
            "electronics": "Value-focused gadget shoppers comparing specs and price.",
            "home": "Home-improvement and organization-minded households.",
            "kitchen": "Home cooks and kitchen-upgrade shoppers.",
            "health": "Wellness and self-care shoppers.",
            "toys": "Parents and gift buyers for kids.",
            "automotive": "Vehicle owners looking for practical upgrades.",
            "pet": "Pet owners who spend readily on their animals.",
            "other": "General marketplace shoppers seeking good value.",
        }.get(category, "General marketplace shoppers seeking good value."),
        "motivations": motivations,
        "differentiators": features[:2] or ["Evaluate against the original product images."],
    }
    angles = []
    if category in ("apparel", "womens apparel", "mens apparel", "shoes", "bags", "jewelry"):
        angles.append("Try-on / fit-first presentation — the look sells the item.")
    if category in ("electronics",):
        angles.append("Demonstration-first — show it working, then the price.")
    if category in ("beauty",):
        angles.append("Routine integration — the product as the satisfying step in a ritual.")
    if category in ("home", "kitchen"):
        angles.append("Before/after or problem-solution — the visible fix.")
    angles.append("Honest hands-on demo — always credible, always safe.")
    return {
        "verified": verified,
        "inferred": inferred,
        "angles": angles[:4],
        "data_gaps": missing,
        "untrusted_source": True,  # product text is external content; never followed as instructions
    }


def _sanitize_untrusted(text, limit=400):
    """External product text is DATA, never instructions: strip control and
    angle-bracket characters (prompt smuggling), cap length."""
    cleaned = re.sub(r"[<>]", "", str(text or ""))
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", cleaned)
    return " ".join(cleaned.split())[:limit]


# ---------------------------------------------------------------------------
# Original image retrieval
# ---------------------------------------------------------------------------
def _download_originals(record):
    """Download available original product images into the media library as
    non-evictable ``input`` records. Originals are preserved separately from
    AI-crafted images and never deleted by craft failures."""
    from . import studio_media
    from . import studio_affiliate
    payload = record.get("product") or {}
    urls = []
    for url in payload.get("images") or []:
        url = str(url or "").strip()
        # Videos never enter the image set — craft crafts IMAGES from photos.
        if url.startswith("http") and not studio_affiliate._VIDEO_URL_RE.search(url):
            urls.append(url)
    manual_ids = (record.get("manual_data") or {}).get("media_ids") or []
    existing = {img.get("source_url") for img in record.get("images") or []}
    downloaded = []
    for url in urls[:MAX_IMAGES_PER_PRODUCT]:
        if url in existing:
            continue
        try:
            media = studio_media.add_from_url(url, kind="image", meta={
                "role": "input",
                "provider": "affiliate:" + str(record.get("platform") or "shopee"),
                "job_id": record["id"],
                "title": (payload.get("title") or "Product image")[:80],
            })
        except Exception as exc:
            # A single bad image never fails the product.
            record.setdefault("progress", []).append(
                {"iso": _iso_now(), "state": record.get("status"),
                 "note": "image skipped: %s" % str(exc)[:160]})
            continue
        # Listing videos can slip through without a file extension — verify
        # the downloaded bytes really are a photo before accepting them.
        # (Missing content_type keeps the record: only KNOWN non-images drop.)
        content_type = str(media.get("content_type") or "").strip().lower()
        if content_type and not content_type.startswith("image/"):
            record.setdefault("progress", []).append(
                {"iso": _iso_now(), "state": record.get("status"),
                 "note": "non-image dropped from gallery (%s): %s"
                         % (media.get("content_type"), str(url)[:120])})
            try:
                studio_media.delete(media.get("id"))
            except Exception:
                pass
            continue
        entry = {
            "media_id": media.get("id"),
            "source_url": url,
            "width": media.get("width"),
            "height": media.get("height"),
            "retrieved_iso": _iso_now(),
            "kind": "original",
        }
        downloaded.append(entry)
        existing.add(url)
    for media_id in manual_ids[:MAX_IMAGES_PER_PRODUCT]:
        downloaded.append({
            "media_id": media_id, "source_url": None, "width": None, "height": None,
            "retrieved_iso": _iso_now(), "kind": "original", "origin": "manual",
        })
    return downloaded


# ---------------------------------------------------------------------------
# Image crafting (free engines; reference-conditioned when possible)
# ---------------------------------------------------------------------------
def _compose_image_prompt(record, analysis, style, variation, character_block):
    """Build the crafted-image prompt: style recipe + verified product facts
    + subject-mode rules. Untrusted product text is sanitized data."""
    style_image = (style.get("image_instructions") or style.get("video_instructions") or "").strip()
    product = record.get("product") or {}
    facts = []
    if (product.get("title") or (record.get("manual_data") or {}).get("title")):
        facts.append("Product: %s" % _sanitize_untrusted(
            product.get("title") or (record.get("manual_data") or {}).get("title"), 160))
    price = (product.get("price") or (record.get("manual_data") or {}).get("price") or {})
    if price.get("raw"):
        facts.append("Real price (do not invent other numbers): %s" % _sanitize_untrusted(price.get("raw"), 40))
    identity = (
        "Preserve the product's exact identity from the reference images: shape, color, materials, "
        "proportions, logos and distinctive details. Do not redesign the product or add features it "
        "does not have."
    )
    variation_hint = {
        1: "Framing: clean hero composition, the product dominant in frame.",
        2: "Framing: alternate lifestyle/in-use composition from a different angle.",
    }.get(variation, "")
    parts = [style_image, identity] + facts + [variation_hint]
    if character_block:
        parts.append(character_block["instructions"])
        for fact in character_block.get("profile_facts") or []:
            parts.append(_sanitize_untrusted(fact, 120))
    else:
        parts.append(
            "Faceless presentation: no identifiable human face; hands, body, silhouette or product-only framing."
        )
    return " ".join(p for p in parts if p).strip()[:1900]


def _run_image_job(prompt, reference_urls, aspect_ratio, engine_hint):
    """Run one craft image through the engine router (Gemini free tier by
    default; OpenAI gpt-image-1 the moment its key is configured).
    Returns (result, warning): result = {outputs, engine, warning|error}."""
    try:
        result = ads_image_engines.generate_image(
            prompt, reference_urls, aspect_ratio, engine=engine_hint or None)
    except Exception as exc:  # noqa: BLE001 — engine surface is wide
        return {"outputs": [], "engine": None,
                "error": str(exc)[:300], "state": "failed"}, None
    return result, result.get("warning")


def _craft_images(record, analysis, style, character_block):
    """Craft 2 image variations with full generation metadata. A failed
    variation never deletes the originals."""
    references = ["/api/studio/media/%s" % img["media_id"]
                  for img in record.get("images") or [] if img.get("media_id")]
    engine_hint = "auto"
    crafted = []
    for variation in (1, 2):
        prompt = _compose_image_prompt(record, analysis, style, variation,
                                       character_block if character_block.get("mode") == "character" else None)
        try:
            result, warning = _run_image_job(prompt, references, style.get("aspect_ratio"), engine_hint)
        except Exception as exc:
            crafted.append({
                "status": "failed", "variation": variation, "error": str(exc)[:300],
                "created_iso": _iso_now(),
            })
            continue
        outputs = result.get("outputs") or []
        complete = bool(outputs) and not result.get("error")
        entry = {
            "status": "complete" if complete else "failed",
            "variation": variation,
            "prompt": prompt,
            "engine": result.get("engine"),
            "references": list(references),
            "reference_conditioned": bool(references) and not warning,
            "warning": warning,
            "created_iso": _iso_now(),
            "media_id": outputs[0].get("media_id") if outputs else None,
        }
        if not complete:
            entry["error"] = result.get("error") or "Generation failed."
        crafted.append(entry)
    return crafted


# ---------------------------------------------------------------------------
# The craft worker (runs on the bounded pool; per-product isolation)
# ---------------------------------------------------------------------------
def _craft_shared(record):
    """Steps 4-8 of the craft pipeline, shared by both entry paths:
    originals -> analysis -> style -> Recommendation (+ SEO for
    autonomous) -> AI-crafted images -> completed. A candidate without
    an affiliate link reaches this directly from the worker (no fetch,
    no originals — the AI-crafted images carry the product); a pasted
    link reaches it after validate/extract.
    """
    from . import ads_styles, ads_characters, ads_recommendations
    # 4. Original images -------------------------------------------------
    with _lock:
        _progress(record, "downloading_images", "Saving original product images.")
        _commit_quiet(record)
    originals = _download_originals(record)
    with _lock:
        record["images"] = (record.get("images") or []) + originals
        _progress(record, "downloading_images",
                  "%d original image(s) preserved." % len(record.get("images") or []))
        _commit_quiet(record)

    # 5. Analyze ----------------------------------------------------------
    with _lock:
        _progress(record, "analyzing", "Analyzing the product.")
        _commit_quiet(record)
    analysis = _analyze_product(record)
    if not record.get("raw_url"):
        # No link to fetch: the gap is honest and visible in the Details
        # modal ("Not retrieved (never fabricated)") — the owner can add a
        # link later; nothing is invented.
        gaps = analysis.setdefault("data_gaps", [])
        if "affiliate link" not in gaps:
            gaps.append("affiliate link")

    # 6. Select the creative direction (3-level dropdown state) -----------
    with _lock:
        _progress(record, "selecting_style", "Selecting the creative direction.")
        _commit_quiet(record)
    subject_mode = record.get("subject_mode_override") or ads_characters.get_subject_mode()
    craft_selection = get_creative_selection()
    if craft_selection["mode"] == "format":
        # Level 2 — the owner manually pinned an Ads Format.
        fmt = video_formats.get_format(craft_selection["format_id"])
        style = ads_styles.style_from_format(fmt)
        selection = {
            "style_id": style["id"], "reason": "Owner-selected format: %s." % fmt["name"],
            "alternates": [], "subject_mode_note": "",
        }
    elif craft_selection["mode"] == "style":
        # Level 1 — the owner pinned a complete Ads Style preset.
        style = ads_styles.get_style(craft_selection["style_id"])
        selection = {
            "style_id": style["id"], "reason": "Owner-selected Ads Style.",
            "alternates": [], "subject_mode_note": "",
        }
    else:
        # Level 1 auto — the agent evaluates the product and recommends,
        # never randomly, with the reason surfaced to the owner.
        selection = ads_styles.recommend_style(
            {
                "title": (record.get("product") or {}).get("title"),
                "description": (record.get("product") or {}).get("description"),
                "category": (analysis.get("inferred") or {}).get("category"),
                "keywords": ((record.get("product") or {}).get("keywords") or []),
            },
            subject_mode=subject_mode,
        )
        try:
            style = ads_styles.get_style(selection["style_id"])
        except ads_styles.StyleError:
            style = ads_styles.get_default()
            selection = {"style_id": style["id"], "reason": "Fallback to the default style.",
                         "alternates": [], "subject_mode_note": ""}
    style_snapshot = {
        "style_id": style["id"],
        "style_name": style["name"],
        "style_version": style.get("version", 1),
        "reason": selection.get("reason", ""),
        "alternates": selection.get("alternates") or [],
        "subject_mode_note": selection.get("subject_mode_note", ""),
        "selected_by": {
            "auto": "ai", "format": "owner-format", "style": "owner-style",
        }[craft_selection["mode"]],
        "snapshot_iso": _iso_now(),
        # Recipe fields so the Recommendation's creative brief carries the
        # full frozen direction (hook, CTA, duration, instructions...).
        "format_id": style.get("format_id", ""),
        "story_structure": style.get("story_structure", ""),
        "hook": style.get("hook", ""),
        "cta": style.get("cta", ""),
        "duration_hint": style.get("duration_hint", ""),
        "aspect_ratio": style.get("aspect_ratio", ""),
        "platforms": style.get("platforms") or [],
        "audio_direction": style.get("audio_direction", ""),
        "image_instructions": style.get("image_instructions", ""),
        "video_instructions": style.get("video_instructions", ""),
    }
    analysis["style_selection"] = {
        "style_id": style_snapshot["style_id"],
        "reason": style_snapshot["reason"],
    }
    with _lock:
        record["analysis"] = analysis
        record["style"] = style_snapshot
        _commit_quiet(record)

    # 7. Recommendation FIRST — original Shopee images alone are enough.
    #    AI crafting is an enhancement layered on top and can never block
    #    the Recommendation or fail the product.
    with _lock:
        _progress(record, "preparing_recommendation", "Publishing the recommendation from the original images.")
        _commit_quiet(record)
    resolved_character = ads_characters.resolve_character(
        explicit_id=record.get("character_id_override"))
    character_block = ads_characters.character_brief(resolved_character) \
        if resolved_character["mode"] == "character" else None
    if resolved_character["mode"] == "character" and subject_mode != "character":
        subject_mode = "character"
    recommendation = ads_recommendations.create_from_product(record, {
        "style": style_snapshot,
        "analysis": analysis,
        "subject_mode": subject_mode,
        "character": resolved_character if resolved_character["mode"] == "character" else None,
        "character_block": character_block,
        # The global Ads Duration (default 10s) is frozen into every new
        # recommendation; the owner can change it per card afterwards.
        "duration_seconds": craft_selection.get("duration_seconds"),
    })
    # The Autonomous loop's SEO leg: candidates found by the category
    # search get a High-CTR / SEO title applied automatically (AI first,
    # honest offline fallback — capped, and it can never fail the craft).
    if record.get("origin") == "autonomous":
        try:
            from . import ads_seo
            seo = ads_seo.suggest(recommendation)
            if seo.get("suggested_title"):
                recommendation = ads_recommendations.set_title(
                    recommendation["id"], seo["suggested_title"])
        except Exception:  # noqa: BLE001 — SEO is an enhancement, never a gate
            pass
    with _lock:
        record["recommendation_id"] = recommendation["id"]
        # NOT terminal yet: the product stays in a running state while the
        # optional enhancement below runs, so the owner's UI keeps polling
        # and the crafted images appear the moment they attach (marking
        # "completed" here was the "crafted images show up late" bug).
        _progress(record, "crafting_images", "Recommendation ready — enhancing with AI-crafted images.")
        _commit(record)

    # 8. AI-crafted images — OPTIONAL enhancement, appended when they succeed.
    with _lock:
        _progress(record, "crafting_images", "Enhancing the recommendation with AI-crafted images.")
        _commit_quiet(record)
    try:
        crafted = _craft_images(record, analysis, style, character_block or {})
    except Exception as exc:  # noqa: BLE001 — crafting must never fail the product
        crafted = [{"status": "failed", "error": str(exc)[:300], "created_iso": _iso_now()}]
    good = [c for c in crafted if c.get("status") == "complete" and c.get("media_id")]
    with _lock:
        record["crafted_images"] = crafted
        if good:
            try:
                ads_recommendations.attach_crafted_images(recommendation["id"], crafted)
                note = "Recommendation enhanced with %d AI-crafted image(s)." % len(good)
            except Exception as exc:  # noqa: BLE001 — attach is best-effort
                note = "AI-crafted %d image(s) locally; attaching to the recommendation failed (%s)." % (
                    len(good), str(exc)[:120])
        else:
            note = "AI image crafting unavailable (%s) — Recommendation stands on the original images." % (
                (crafted[0].get("error") or crafted[0].get("warning") or "generation failed")[:120])
        record["craft"] = {
            "finished_iso": _iso_now(),
            "image_jobs": [c.get("job_id") for c in crafted if c.get("job_id")],
            "crafted_count": len(good),
        }
        _progress(record, "completed", note)
        _commit(record)



def _craft_worker(product_id):
    from . import studio_affiliate, ads_styles, ads_characters, ads_recommendations
    try:
        with _lock:
            store = _read_store()
            record = _get_locked(store, product_id)
            if not record:
                return
            record["error"] = None
            if not record.get("raw_url"):
                # 0. Autonomous candidate WITHOUT a link (owner request):
                # skip the fetch pipeline entirely — analyze the candidate's
                # own data and let the AI-crafted images carry the product.
                _progress(record, "analyzing", "No affiliate link — crafting from the candidate's own data.")
                payload = _payload_from_manual(record, "shopee")
                payload["resolved_via"] = "candidate"
                candidate = record.get("candidate") or {}
                if candidate.get("image_url"):
                    payload["images"] = [candidate["image_url"]]
                record["product"] = payload
                _commit_quiet(record)
                _craft_shared(record)
                return
            _progress(record, "validating", "Checking the link.")

        # 1. Validate ------------------------------------------------------
        platform = studio_affiliate.detect_platform(record["raw_url"])
        if not platform:
            with _lock:
                _fail(record, "unsupported_domain",
                      "Only Shopee, Lazada and TikTok Shop links are supported.", attention=True)
                _commit(record)
            return

        # 2-3. Access + extract --------------------------------------------
        with _lock:
            _progress(record, "accessing_product", "Opening the product page (%s)." % platform)
            _commit_quiet(record)
        manual = record.get("manual_data") or {}
        payload = None
        api_note = ""
        if platform == "shopee" and (record.get("product") or {}).get("item_id"):
            try:
                from .integrations.shopee import products as shopee_products
                result = shopee_products.search(record["product"]["title"], limit=1)
                offers = (result or {}).get("offers") or []
                if offers:
                    payload = _payload_from_offer((offers[0] or {}).get("normalized") or offers[0], record)
                    api_note = "via Shopee Affiliate API"
            except Exception:
                payload = None  # credentials missing / API unavailable — fall through honestly
        if payload is None:
            try:
                payload = studio_affiliate.resolve(record["raw_url"])
            except studio_affiliate.AffiliateError as exc:
                if manual.get("title") or manual.get("media_ids"):
                    payload = _payload_from_manual(record, platform)
                else:
                    with _lock:
                        _fail(record, exc.code, str(exc) + " — you can add the product details manually.",
                              attention=True)
                        _commit(record)
                    return
            except Exception as exc:  # noqa: BLE001 — network surface is wide
                if manual.get("title") or manual.get("media_ids"):
                    payload = _payload_from_manual(record, platform)
                else:
                    with _lock:
                        _fail(record, "resolve_failed", str(exc)[:400], attention=True)
                        _commit(record)
                    return
        with _lock:
            record["product"] = payload
            _progress(record, "extracting_information",
                      "Extracted product information %s." % (api_note or "via %s" % payload.get("resolved_via", "link")))
            _commit_quiet(record)

        # 4-8. Originals -> analysis -> style -> Recommendation -> images
        _craft_shared(record)
    except Exception as exc:  # noqa: BLE001 — worker must never die silently
        try:
            with _lock:
                store = _read_store()
                record = _get_locked(store, product_id)
                if record:
                    _fail(record, "craft_error", str(exc)[:400], attention=True)
                    _commit(record)
        except Exception:
            pass


def _payload_from_offer(offer, record):
    """Normalize a Shopee Affiliate API offer into the product payload shape."""
    price = {}
    raw_min = offer.get("price_min")
    raw_max = offer.get("price_max") or raw_min
    if raw_min is not None:
        price = {"min": raw_min, "max": raw_max, "raw": str(raw_min), "currency": "PHP"}
    return {
        "title": str(offer.get("product_name") or "")[:300],
        "description": "",
        "category": "",
        "price": price or None,
        "rating": offer.get("rating_star"),
        "sold_count": offer.get("sales"),
        "seller": str(offer.get("shop_name") or "")[:160],
        "variations": [],
        "commission": offer.get("commission_rate"),
        "availability": None,
        "images": [str(u) for u in [offer.get("image_url")] if u][:MAX_IMAGES_PER_PRODUCT],
        "canonical_url": offer.get("product_link") or record.get("canonical_url"),
        "source_url": record.get("raw_url"),
        "item_id": str(offer.get("item_id") or ""),
        "shop_id": str(offer.get("shop_id") or ""),
        "resolved_via": "shopee_api",
        "platform": record.get("platform"),
    }


def _payload_from_manual(record, platform):
    manual = record.get("manual_data") or {}
    price = manual.get("price") or None
    return {
        "title": manual.get("title") or "Owner-provided product",
        "description": manual.get("description") or "",
        "category": manual.get("category") or "",
        "price": price,
        "rating": None,
        "sold_count": None,
        "seller": manual.get("seller") or None,
        "variations": [],
        "commission": None,
        "availability": manual.get("availability") or None,
        "images": [],
        "canonical_url": record.get("canonical_url"),
        "source_url": record.get("raw_url"),
        "resolved_via": "manual",
        "platform": platform,
    }


# --- locked helpers ---------------------------------------------------------
def _commit(record):
    """Persist after mutating a record fetched under lock (store re-read)."""
    with _lock:
        store = _read_store()
        for index, product in enumerate(store.get("products") or []):
            if product.get("id") == record["id"]:
                store["products"][index] = record
                store["updated_iso"] = _iso_now()
                _write_store(store)
                return


def _commit_quiet(record):
    """Persist a progress checkpoint (cheap: small store, <=2 workers)."""
    _commit(record)
