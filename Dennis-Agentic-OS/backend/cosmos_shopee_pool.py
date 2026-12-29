"""Real Shopee product pool for the COSMOS Ads discovery runs.

The Ads-division LLM runs are one-shot text completions with no browsing and
no tool access — left alone they can only return unvalidated "opportunity"
hypotheses with empty product URLs, which the Ads board (Shopee-link filter)
then hides entirely. This module grounds those runs in REAL products:

1. **Shopee Affiliate Open API** (``integrations.shopee.products``) when the
   owner's credentials are configured (env or the Integrations store) — real
   offers with prices, commissions, ratings and product links.
2. **Headless-Chrome search interception** — the same local-Chrome mechanism
   the paste-a-link resolver uses (Shopee bot-walls plain HTTP and the search
   page, but the page's own frontend fires ``/api/v4/search/search_items``
   from a real browser context). We navigate to the search URL and capture
   that response (plus any rendered ``/product/`` anchors as a fallback).
   Best effort: when Shopee's wall holds, the failure is recorded honestly.

The pool is injected into the discovery prompt as the ONLY source the model
may select product URLs from. Nothing is ever fabricated here: when no
source yields items, the pool is empty and the prompt says so.

Runs cache the pool briefly (``CACHE_TTL_S``) so override retries and the
draft top-up do not hammer Shopee.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.parse

from . import config
from .integrations.shopee import auth as shopee_auth

DATA_DIR = os.path.join(config.DATA_DIR, "cosmos")
CACHE_FILE = os.path.join(DATA_DIR, "shopee_pool_cache.json")

CACHE_TTL_S = 30 * 60          # one fetch per keyword-set per 30 minutes
MAX_KEYWORDS = 3
PER_KEYWORD = 6                # offers/urls per keyword
MAX_POOL = 18                  # cap on the injected pool
CHROME_NAV_TIMEOUT_MS = 45_000
CHROME_SETTLE_S = 30           # how long to wait for the SPA's search response
CHROME_RELOADS = 1             # one reload retry — the wall is intermittent
PRODUCT_URL_RE = re.compile(r"(?:-i\.(\d+)\.(\d+)|/product/(\d+)/(\d+))")

_lock = threading.Lock()

# Chrome probe (per process): a missing/failed browser must fail FAST on
# every later call — repeated driver spawns in one process can wedge the
# sync-API transport (observed as a kevent hang). None = not probed yet.
_chrome_probe = {"available": None, "reason": ""}


def _mark_chrome_unavailable(reason):
    if _chrome_probe["available"] is not True:
        _chrome_probe["available"] = False
        _chrome_probe["reason"] = str(reason)[:220]


def _chrome_probe_note():
    return "Headless Chrome unavailable: %s" % _chrome_probe["reason"]


class PoolItem(dict):
    """Normalized pool entry (plain dict at runtime; named for clarity)."""


# ---------------------------------------------------------------------------
# keyword selection
# ---------------------------------------------------------------------------
def keywords_from_snapshot(snapshot, limit=MAX_KEYWORDS):
    """Discovery search keywords from the active Ads template.

    ``product_interests`` are the template's own product lines (e.g.
    "Dresses", "Sunscreen"); the category string is the fallback. Empty when
    the template carries neither.
    """
    template = (snapshot or {}).get("template") or {}
    interests = [str(k).strip() for k in (template.get("product_interests") or []) if str(k).strip()]
    keywords = []
    for interest in interests:
        if interest not in keywords:
            keywords.append(interest)
    category = str(template.get("product_category") or "").strip()
    if category and category not in keywords:
        keywords.append(category)
    return keywords[:limit]


# ---------------------------------------------------------------------------
# source 1: Shopee Affiliate Open API
# ---------------------------------------------------------------------------
def _api_available():
    try:
        return bool(shopee_auth.resolve_credentials())
    except Exception:  # noqa: BLE001 — pool must degrade honestly
        return False


def _items_from_api(keywords):
    """Real offers via the signed Affiliate API. Returns (items, notes)."""
    items, notes = [], []
    try:
        from .integrations.shopee import products as shopee_products
    except Exception as exc:  # noqa: BLE001
        return [], ["Shopee Affiliate API module unavailable: %s" % exc]
    for keyword in keywords:
        try:
            offers = shopee_products.search(keyword, limit=PER_KEYWORD) or []
        except Exception as exc:  # noqa: BLE001 — one keyword failing must not sink the pool
            notes.append("Shopee API search failed for \"%s\": %s" % (keyword, str(exc)[:160]))
            continue
        added = 0
        for offer in offers:
            normalized = (offer or {}).get("normalized") or {}
            link = normalized.get("product_link") or normalized.get("offer_link") or ""
            name = normalized.get("product_name") or ""
            if not link or not name:
                continue
            price_min, price_max = normalized.get("price_min"), normalized.get("price_max")
            price_text = ""
            if price_min or price_max:
                low, high = float(price_min or price_max), float(price_max or price_min)
                price_text = "₱%s" % ("%0.0f" % low if low == high else "%0.0f-%0.0f" % (low, high))
            items.append({
                "name": str(name)[:200],
                "price_text": price_text,
                "product_url": link,
                "image_url": normalized.get("image_url") or "",
                "rating": normalized.get("rating_star"),
                "sold": normalized.get("sales"),
                "commission_rate": normalized.get("commission_rate"),
                "keyword": keyword,
                "source": "affiliate_api",
            })
            added += 1
            if added >= PER_KEYWORD:
                break
        if not added:
            notes.append("Shopee API returned no usable offers for \"%s\"." % keyword)
    return items, notes


# ---------------------------------------------------------------------------
# source 2: headless-Chrome search interception
# ---------------------------------------------------------------------------
def _items_from_search_payload(body):
    """Parse one ``search_items`` JSON body into normalized pool items."""
    items = []
    if not isinstance(body, dict):
        return items
    for entry in body.get("items") or []:
        basic = (entry or {}).get("item_basic") or (entry or {})
        shop_id, item_id = basic.get("shopid"), basic.get("itemid")
        name = basic.get("name") or ""
        if not shop_id or not item_id or not name:
            continue
        price = basic.get("price_max") or basic.get("price") or 0
        try:
            price_text = "₱%0.0f" % (float(price) / 100000.0) if price else ""
        except (TypeError, ValueError):
            price_text = ""
        rating = ((basic.get("item_rating") or {}).get("rating_star")) if isinstance(basic.get("item_rating"), dict) else None
        image_hash = basic.get("image")
        items.append({
            "name": str(name)[:200],
            "price_text": price_text,
            "product_url": "https://shopee.ph/product/%s/%s" % (shop_id, item_id),
            "image_url": ("https://cf.shopee.ph/file/%s" % image_hash) if image_hash else "",
            "rating": rating,
            "sold": basic.get("historical_sold"),
            "keyword": "",
            "source": "chrome_search",
        })
    return items


def _items_from_dom_cards(cards):
    """Fallback: product anchors rendered on the page (no API JSON needed)."""
    items = []
    for card in cards or []:
        url = card.get("url") or ""
        match = PRODUCT_URL_RE.search(url or "")
        if not match:
            continue
        shop = match.group(1) or match.group(3)
        item = match.group(2) or match.group(4)
        canonical = "https://shopee.ph/product/%s/%s" % (shop, item)
        lines = card.get("text_lines") or []
        name = str(card.get("name") or (lines[0] if lines else "")).strip()[:200]
        if not name:
            continue
        price_text = ""
        for line in lines[1:3]:
            if "₱" in line:
                price_text = line.strip()[:40]
                break
        items.append({
            "name": name,
            "price_text": price_text,
            "product_url": canonical,
            "image_url": card.get("image") or "",
            "rating": None,
            "sold": None,
            "keyword": "",
            "source": "chrome_dom",
        })
    return items


def _chrome_headless():
    """Headless unless the owner explicitly asks for a visible window
    (DENNIS_SHOPEE_HEADFUL=1): Shopee's bot wall sometimes needs one
    interactive pass to clear; the shared profile keeps the clearance."""
    return os.environ.get("DENNIS_SHOPEE_HEADFUL", "").strip().lower() not in ("1", "true", "yes")


def _fetch_via_chrome(keywords):
    """Navigate the real search page in local Chrome and capture what the
    Shopee SPA itself returns. Returns (items, notes)."""
    notes = []
    if _chrome_probe["available"] is False:
        return [], [_chrome_probe_note()]
    try:
        from . import studio_affiliate as affiliate
        sync_playwright = affiliate._playwright_module()
    except Exception as exc:  # noqa: BLE001
        _mark_chrome_unavailable(exc)
        return [], ["Headless Chrome unavailable: %s" % str(exc)[:160]]
    if sync_playwright is None:
        _mark_chrome_unavailable("Playwright is not installed.")
        return [], ["Headless Chrome unavailable (Playwright is not installed)."]

    items = []
    dom_collect_js = """
    () => {
      const out = [];
      const seen = new Set();
      document.querySelectorAll('a[href*="/product/"], a[data-sqe="link"]').forEach((a) => {
        const href = a.getAttribute('href') || '';
        const m = href.match(/-i\\.(\\d+)\\.(\\d+)|\\/product\\/(\\d+)\\/(\\d+)/);
        if (!m) return;
        const url = 'https://shopee.ph/product/' + (m[1] || m[3]) + '/' + (m[2] || m[4]);
        if (seen.has(url)) return;
        seen.add(url);
        const img = a.querySelector('img');
        const text = ((a.closest('li, [data-sqe="link"], div') || a).innerText || '').split('\\n')
          .map((s) => s.trim()).filter(Boolean).slice(0, 5);
        out.push({
          url: url,
          name: (img && (img.getAttribute('alt') || '')) || text[0] || '',
          image: img ? (img.getAttribute('src') || img.getAttribute('data-src') || '') : '',
          text_lines: text
        });
      });
      return out.slice(0, 24);
    }
    """
    try:
        with affiliate._browser_lock:
            with sync_playwright() as pw:
                kwargs = affiliate._chrome_launch_kwargs(pw)
                try:
                    context = pw.chromium.launch_persistent_context(
                        affiliate.PROFILE_DIR, headless=_chrome_headless(),
                        viewport={"width": 1280, "height": 900},
                        args=["--disable-blink-features=AutomationControlled"], **kwargs)
                except Exception:
                    context = pw.chromium.launch_persistent_context(
                        affiliate.PROFILE_DIR, headless=_chrome_headless(),
                        viewport={"width": 1280, "height": 900})
                try:
                    for keyword in keywords:
                        captured = []

                        def on_response(resp, _kw=keyword):
                            try:
                                if "search_items" in resp.url and resp.status == 200:
                                    captured.append(_items_from_search_payload(resp.json()))
                            except Exception:  # noqa: BLE001 — capture is best effort
                                pass

                        page = context.pages[0] if context.pages else context.new_page()
                        page.on("response", on_response)
                        url = ("https://shopee.ph/search?keyword="
                               + urllib.parse.quote(keyword))
                        got = []
                        # The bot wall is intermittent: try the load, wait for
                        # the SPA's own search response (or rendered cards),
                        # reload once when nothing came through.
                        for attempt in range(CHROME_RELOADS + 1):
                            try:
                                if attempt:
                                    page.reload(wait_until="domcontentloaded", timeout=CHROME_NAV_TIMEOUT_MS)
                                else:
                                    page.goto(url, wait_until="domcontentloaded", timeout=CHROME_NAV_TIMEOUT_MS)
                            except Exception:  # noqa: BLE001 — slow pages still fire the API
                                pass
                            deadline = time.time() + CHROME_SETTLE_S
                            while time.time() < deadline:
                                if captured and captured[-1]:
                                    got = captured[-1]
                                    break
                                time.sleep(1.0)
                            if got:
                                break
                            # The SPA may not have fired the API — fall back to
                            # whatever product cards actually rendered.
                            try:
                                got = _items_from_dom_cards(page.evaluate(dom_collect_js))
                            except Exception:  # noqa: BLE001
                                got = []
                            if got:
                                break
                        for entry in got[:PER_KEYWORD]:
                            entry = dict(entry)
                            entry["keyword"] = keyword
                            items.append(entry)
                        try:
                            page.remove_listener("response", on_response)
                        except Exception:  # noqa: BLE001
                            pass
                        if not got:
                            notes.append("Shopee search page did not yield products for \"%s\" "
                                         "(bot wall or slow render)." % keyword)
                finally:
                    try:
                        context.close()
                    except Exception:  # noqa: BLE001
                        pass
    except Exception as exc:  # noqa: BLE001 — the pool must degrade honestly
        # A missing browser binary is deterministic — remember it so later
        # calls skip the driver spawn entirely (it can wedge the transport).
        _mark_chrome_unavailable(exc)
        notes.append("Headless Chrome search failed: %s" % str(exc)[:200])
    return items, notes


# ---------------------------------------------------------------------------
# dedupe + cap + cache
# ---------------------------------------------------------------------------
def _dedupe(items):
    seen, out = set(), []
    for item in items:
        key = item.get("product_url") or ""
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _cache_key(keywords):
    return "|".join(sorted(k.lower() for k in keywords))


def _cache_read(key):
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        entry = (data.get("pools") or {}).get(key) or {}
        if time.time() - float(entry.get("fetched_at") or 0) < CACHE_TTL_S:
            return entry.get("items") or [], entry.get("notes") or []
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None


def _cache_write(key, items, notes):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            if not isinstance(data, dict):
                data = {}
        except (OSError, ValueError):
            data = {}
        pools = data.setdefault("pools", {})
        pools[key] = {"fetched_at": time.time(), "items": items, "notes": notes}
        # keep the cache small
        for stale in sorted(pools, key=lambda k: pools[k].get("fetched_at") or 0)[:-8]:
            pools.pop(stale, None)
        data["updated_iso"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        tmp = CACHE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        os.replace(tmp, CACHE_FILE)
    except OSError:
        pass  # cache is best effort


def fetch_pool(keywords, use_cache=True):
    """Fetch the real-product pool. Returns ``(items, notes)`` — both honest:
    when nothing works, items is empty and notes explain why."""
    keywords = [str(k).strip() for k in (keywords or []) if str(k).strip()][:MAX_KEYWORDS]
    if not keywords:
        return [], ["No search keywords in the active Ads template."]
    key = _cache_key(keywords)
    if use_cache:
        cached = _cache_read(key)
        if cached is not None:
            return cached
    items, notes = [], []
    if _api_available():
        api_items, api_notes = _items_from_api(keywords)
        items.extend(api_items)
        notes.extend(api_notes)
        if api_items:
            notes.insert(0, "Pool sourced from the Shopee Affiliate API.")
    if not items:
        chrome_items, chrome_notes = _fetch_via_chrome(keywords)
        items.extend(chrome_items)
        notes.extend(chrome_notes)
        if chrome_items:
            notes.insert(0, "Pool sourced from Shopee search via local Chrome "
                            "(no affiliate API credentials configured).")
    if not items and not notes:
        notes.append("Shopee returned no products for the template keywords.")
    items = _dedupe(items)[:MAX_POOL]
    # Successes cache for the TTL; failures never do — the next run (or an
    # override retry) must be able to try Shopee again immediately.
    if items:
        _cache_write(key, items, notes)
    return items, notes


def pool_for_run(snapshot, use_cache=True, category=None):
    """Convenience wrapper for the engine: keywords from the snapshot.

    ``category`` is the owner's product-category selection (a Shopee
    category name, optionally with a numeric id) — it LEADS the keywords
    and, when the Affiliate API is configured and the id is known, a
    ``productCatId`` query runs first. Template interests stay as
    secondary keywords so a category with thin results still yields a pool.
    """
    keywords = keywords_from_snapshot(snapshot)
    cat_name = str((category or {}).get("name") or category or "").strip()
    cat_id = (category or {}).get("id") if isinstance(category, dict) else None
    if cat_name:
        keywords = [cat_name] + [k for k in keywords if k.lower() != cat_name.lower()]
    keywords = keywords[:MAX_KEYWORDS] if not cat_name else [cat_name] + keywords[:MAX_KEYWORDS - 1]
    items, notes = fetch_pool(keywords, use_cache=use_cache)
    if cat_name and cat_id and _api_available():
        api_items, api_notes = _items_from_category(cat_id, cat_name)
        if api_items:
            items = _dedupe(api_items + items)[:MAX_POOL]
            notes = api_notes + notes
    return items, notes


def _items_from_category(category_id, category_name):
    """Real offers via the Affiliate API's productCatId filter."""
    items, notes = [], []
    try:
        from .integrations.shopee import products as shopee_products
    except Exception as exc:  # noqa: BLE001
        return [], ["Shopee Affiliate API module unavailable: %s" % exc]
    try:
        result = shopee_products.offers_by_category(int(category_id), limit=PER_KEYWORD) or []
    except Exception as exc:  # noqa: BLE001 — one source failing must not sink the pool
        return [], ["Shopee category query failed for %s (%s): %s"
                    % (category_name, category_id, str(exc)[:160])]
    for offer in result:
        normalized = (offer or {}).get("normalized") or {}
        link = normalized.get("product_link") or normalized.get("offer_link") or ""
        name = normalized.get("product_name") or ""
        if not link or not name:
            continue
        price_min, price_max = normalized.get("price_min"), normalized.get("price_max")
        price_text = ""
        if price_min or price_max:
            low, high = float(price_min or price_max), float(price_max or price_min)
            price_text = "₱%s" % ("%0.0f" % low if low == high else "%0.0f-%0.0f" % (low, high))
        items.append({
            "name": str(name)[:200],
            "price_text": price_text,
            "product_url": link,
            "image_url": normalized.get("image_url") or "",
            "rating": normalized.get("rating_star"),
            "sold": normalized.get("sales"),
            "commission_rate": normalized.get("commission_rate"),
            "keyword": category_name,
            "source": "affiliate_api_category",
        })
    if items:
        notes.append("Shopee Affiliate API category query returned %d offer(s) for \"%s\"."
                     % (len(items), category_name))
    return items, notes


# ---------------------------------------------------------------------------
# Shopee category list (the Autonomous category dropdown)
# ---------------------------------------------------------------------------
CATEGORY_CACHE_TTL_S = 24 * 60 * 60
CATEGORIES_FILE = os.path.join(DATA_DIR, "shopee_categories.json")
# Discovered live (2026-12-18): the homepage SPA fetches its main category
# list from /api/v4/pages/get_homepage_category_list — /api/v4/category_list/get
# 404s. Navigating the API URL directly in the persistent Chrome context
# returns the JSON (data.category_list[] with catid + display_name).
CATEGORY_LIST_URL = ("https://shopee.ph/api/v4/pages/get_homepage_category_list"
                     "?language=en&countrycode=PH")

_cat_lock = threading.Lock()
_cat_cache = {"at": 0.0, "payload": None}


def _categories_from_payload(body):
    """Tolerant parse of a Shopee category-list JSON body."""
    if not isinstance(body, dict):
        return []
    blocks = []
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    for key in ("category_list", "categories", "list"):
        value = data.get(key)
        if isinstance(value, list):
            blocks = value
            break
    out = []
    for entry in blocks:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("display_name") or entry.get("name") or "").strip()
        raw_id = entry.get("catid") or entry.get("cat_id") or entry.get("id")
        if not name:
            continue
        try:
            category_id = int(raw_id) if raw_id is not None and str(raw_id).strip().isdigit() else None
        except (TypeError, ValueError):
            category_id = None
        if category_id is None:
            continue
        out.append({"id": category_id, "name": name[:80]})
    # dedupe by id, keep order
    seen, unique = set(), []
    for row in out:
        if row["id"] in seen:
            continue
        seen.add(row["id"])
        unique.append(row)
    return unique


def _fetch_categories_via_chrome():
    """Navigate the category-list API URL in local Chrome (the SPA's own
    endpoint — a real browser context passes the bot wall). Best effort."""
    if _chrome_probe["available"] is False:
        return [], [_chrome_probe_note()]
    try:
        from . import studio_affiliate as affiliate
        sync_playwright = affiliate._playwright_module()
    except Exception as exc:  # noqa: BLE001
        _mark_chrome_unavailable(exc)
        return [], ["Chrome unavailable: %s" % str(exc)[:160]]
    if sync_playwright is None:
        _mark_chrome_unavailable("Playwright is not installed.")
        return [], ["Chrome unavailable (Playwright is not installed)."]
    # User-facing request: never queue behind a running search (the shared
    # browser session is serialized) — fall back honestly instead.
    if not affiliate._browser_lock.acquire(blocking=False):
        return [], ["The Shopee browser session is busy (a search is in flight) — retry in a moment."]
    try:
        try:
            with sync_playwright() as pw:
                kwargs = affiliate._chrome_launch_kwargs(pw)
                try:
                    context = pw.chromium.launch_persistent_context(
                        affiliate.PROFILE_DIR, headless=_chrome_headless(),
                        viewport={"width": 1280, "height": 900},
                        args=["--disable-blink-features=AutomationControlled"], **kwargs)
                except Exception:
                    context = pw.chromium.launch_persistent_context(
                        affiliate.PROFILE_DIR, headless=_chrome_headless(),
                        viewport={"width": 1280, "height": 900})
                try:
                    page = context.pages[0] if context.pages else context.new_page()
                    page.goto(CATEGORY_LIST_URL, wait_until="domcontentloaded",
                              timeout=CHROME_NAV_TIMEOUT_MS)
                    body = page.evaluate("() => document.body ? document.body.innerText : ''")
                finally:
                    try:
                        context.close()
                    except Exception:  # noqa: BLE001
                        pass
        finally:
            affiliate._browser_lock.release()
    except Exception as exc:  # noqa: BLE001
        _mark_chrome_unavailable(exc)
        return [], ["Shopee category page failed: %s" % str(exc)[:200]]
    try:
        body_json = json.loads(body)
    except (TypeError, ValueError):
        return [], ["Shopee category page returned non-JSON content."]
    categories = _categories_from_payload(body_json)
    if not categories:
        return [], ["Shopee category page returned no usable categories."]
    return categories, ["Categories fetched live from Shopee PH via local Chrome."]


def _template_categories():
    """The Ads templates' own product categories — the honest fallback when
    Shopee's live list is unreachable (and never a fabrication: they are the
    owner's configured categories, labeled as such)."""
    try:
        from . import cosmos_config
        names = []
        for template in cosmos_config.list_templates("ads"):
            name = str(template.get("product_category") or "").strip()
            if name and name not in names:
                names.append(name)
        return [{"id": None, "name": name} for name in names]
    except Exception:  # noqa: BLE001
        return []


def _categories_cache_read():
    try:
        with open(CATEGORIES_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        entry = data if isinstance(data, dict) else {}
        if time.time() - float(entry.get("fetched_at") or 0) < CATEGORY_CACHE_TTL_S \
                and entry.get("categories"):
            return entry
    except (OSError, ValueError, TypeError):
        pass
    return None


def _categories_cache_write(payload):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        data = dict(payload)
        data["fetched_at"] = time.time()
        tmp = CATEGORIES_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        os.replace(tmp, CATEGORIES_FILE)
    except OSError:
        pass


def fetch_categories(force=False):
    """The category options for the Autonomous product-candidate search.
    Live Shopee first (local Chrome), then the owner's configured template
    categories. Both are real option sets; the source is reported honestly."""
    with _cat_lock:
        if not force and _cat_cache["payload"] and (time.time() - _cat_cache["at"]) < CATEGORY_CACHE_TTL_S:
            return dict(_cat_cache["payload"])
    payload = None
    if not force:
        cached = _categories_cache_read()
        if cached:
            payload = {
                "categories": cached.get("categories") or [],
                "source": cached.get("source") or "shopee_live",
                "notes": cached.get("notes") or [],
                "fetched_iso": cached.get("fetched_iso"),
            }
    if payload is None:
        categories, notes = _fetch_categories_via_chrome()
        source = "shopee_live"
        if not categories:
            fallback = _template_categories()
            if fallback:
                notes = notes + ["Shopee's live category list was unreachable — "
                                 "showing the categories configured in your Ads templates."]
                source = "templates"
            categories = fallback
        payload = {
            "categories": categories,
            "source": source,
            "notes": notes,
            "fetched_iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        if categories and source == "shopee_live":
            _categories_cache_write(payload)
    with _cat_lock:
        _cat_cache["at"] = time.time()
        _cat_cache["payload"] = dict(payload)
    return payload


# ---------------------------------------------------------------------------
# prompt rendering
# ---------------------------------------------------------------------------
def pool_prompt_section(items, notes):
    """The REAL PRODUCT POOL section for the discovery prompt (or the honest
    empty-state note)."""
    header = ["", "REAL PRODUCT POOL — SHOPEE PH (fetched live for this run)"]
    if not items:
        reason = "; ".join(dict.fromkeys(notes or [])) or "no source was available"
        return header + [
            "(UNAVAILABLE this run: %s)" % reason,
            "Do not invent product URLs — return items with product_url: null and keep",
            "evidence_status: \"hypothesis\".",
        ]
    lines = []
    for index, item in enumerate(items, 1):
        parts = ["%d. %s" % (index, item.get("name", ""))]
        if item.get("price_text"):
            parts.append("price %s" % item["price_text"])
        if item.get("sold") is not None:
            parts.append("%s sold" % item["sold"])
        if item.get("rating") is not None:
            try:
                parts.append("rating %0.1f" % float(item["rating"]))
            except (TypeError, ValueError):
                pass
        parts.append("url %s" % item.get("product_url", ""))
        lines.append(" | ".join(part for part in parts if part and part != "url "))
    return header + [
        "These are REAL, live Shopee PH listings fetched for you right now.",
        "RULES for this section:",
        "- Select the products you recommend ONLY from this pool (you may use fewer than %d)." % len(items),
        "- Copy each product_url EXACTLY as given — never alter, shorten or invent URLs.",
        "- Copy image_url when the pool provides one; otherwise use null.",
        "- Keep affiliate_status: \"unvalidated\" — the owner validates affiliate links.",
        "- Rank by genuine fit with the active Ads configuration, not by pool order.",
        "",
    ] + lines
