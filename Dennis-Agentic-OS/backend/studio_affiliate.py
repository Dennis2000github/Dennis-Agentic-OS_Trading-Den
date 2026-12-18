"""Affiliate link resolver + shared Affiliate Library (Ads division).

One workflow for the owner's affiliate links:

* Paste a Shopee / Lazada / TikTok Shop link (product URL or affiliate
  short-link). The resolver validates the domain against an allowlist,
  follows redirects to the canonical product page, extracts title,
  description, gallery images and a best-effort price, and returns a
  normalized product payload. NOTHING is generated or published here.

* The shared library (`data/studio/affiliate.json`) is the one store both
  Ads Studio (Step 2) and the COSMOS Ads division read and write, so a
  link pasted once is visible everywhere and agents can read it.

Extraction strategy (probed against live Shopee PH):

* Static fetch first — Lazada/TikTok usually expose og: meta statically.
* Shopee ships a JS shell with no og meta, so the resolver falls back to
  LOCAL headless Chrome via Playwright (channel="chrome"). Cloud fetchers
  are bot-blocked by Shopee; local Chrome is not. Price is best-effort:
  Shopee hides prices when logged out, so price is optional metadata.

All remote fetches go through the skill_sources SSRF guard; redirects are
re-validated. Downloads are never written to disk from here — the Studio
media library handles image import separately.
"""

from __future__ import annotations

import datetime
import html.parser
import json
import os
import re
import tempfile
import threading
import urllib.error
import urllib.parse

from . import config
from . import skill_sources

DATA_DIR = os.path.join(config.DATA_DIR, "studio")
LIBRARY_FILE = os.path.join(DATA_DIR, "affiliate.json")
PROFILE_DIR = os.path.join(DATA_DIR, "affiliate-profile")

SCHEMA_VERSION = 1
MAX_ITEMS = 500
MAX_IMAGES = 8
MAX_HTML_BYTES = 3 * 1024 * 1024
BROWSER_TIMEOUT_MS = 45000
BROWSER_SETTLE_SECONDS = 12

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_lock = threading.Lock()
_browser_lock = threading.Lock()

PLATFORMS = {
    "shopee": {"name": "Shopee", "label": "Shopee"},
    "lazada": {"name": "Lazada", "label": "Lazada"},
    "tiktok": {"name": "TikTok Shop", "label": "TikTok Shop"},
}

# Match any country/short-link host of each marketplace.
_HOST_PATTERNS = {
    "shopee": re.compile(r"(^|\.)shopee\.[a-z]{2}(\.[a-z]{2})?$"),
    "lazada": re.compile(r"(^|\.)lazada\.(co\.[a-z]{2}|[a-z]{2,})$"),
    "tiktok": re.compile(r"(^|\.)tiktok\.com$"),
}

_CURRENCY_BY_TLD = [
    (r"\.ph$", "PHP"), (r"\.com\.my$|\.my$", "MYR"), (r"\.co\.id$|\.id$", "IDR"),
    (r"\.co\.th$|\.th$", "THB"), (r"\.vn$", "VND"), (r"\.com\.sg$|\.sg$", "SGD"),
    (r"\.tw$", "TWD"), (r"\.com\.br$|\.br$", "BRL"),
]

# Query params dropped from canonical URLs (tracking / affiliate junk).
_TRACKING_PARAMS = re.compile(
    r"^(utm_[a-z_]*|affiliate|affid|spmid|spm|pid|af_siteid|af_click_lookback|"
    r"scenario|clickid|click_id|share_id|xptdk|gads_t_sig|uls_trackid|mmp_pid|"
    r"exp_group|adgroup|fbclid|gclid|__mobile__|abtest|platform|tc|ttgdpr|"
    r"checksum|cert|refer|referrer|src|smtt|tid)$",
    re.IGNORECASE,
)


class AffiliateError(Exception):
    def __init__(self, message, code="affiliate_error", status=400):
        super().__init__(message)
        self.code = code
        self.status = status


def _iso_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# Pure helpers (unit-testable, no network)
# ---------------------------------------------------------------------------
def detect_platform(url):
    """Return a platform key ("shopee"|"lazada"|"tiktok") or None."""
    raw = str(url or "").strip()
    if not re.match(r"^https?://", raw, re.IGNORECASE):
        return None
    try:
        host = (urllib.parse.urlparse(raw).hostname or "").lower()
    except ValueError:
        return None
    for platform, pattern in _HOST_PATTERNS.items():
        if pattern.search(host):
            return platform
    return None


def platform_label(platform):
    return PLATFORMS.get(platform, {}).get("label", (platform or "?").title())


def guess_currency(url):
    raw = str(url or "").lower()
    for pattern, currency in _CURRENCY_BY_TLD:
        if re.search(pattern, raw):
            return currency
    return None


def parse_marketplace_ids(url):
    """Recover (item_id, shop_id) from known marketplace URL shapes."""
    raw = str(url or "")
    item_id = shop_id = None
    try:
        parsed = urllib.parse.urlparse(raw)
    except ValueError:
        return None, None
    query = urllib.parse.parse_qs(parsed.query or "")
    for key in ("item_id", "itemId", "itemid"):
        if key in query and query[key][0].isdigit():
            item_id = query[key][0]
            break
    for key in ("shop_id", "shopId", "shopid"):
        if key in query and query[key][0].isdigit():
            shop_id = query[key][0]
            break
    path = (parsed.path or "").strip("/")
    parts = path.split("/") if path else []
    # Shopee canonical: /product/<shop>/<item> or legacy /<shop>/<item>.
    digits = [p for p in parts if p.isdigit()]
    if item_id is None and len(digits) >= 2:
        item_id = digits[-1]
        shop_id = digits[-2]
    elif item_id is not None and shop_id is None and digits:
        shop_id = digits[0] if digits[-1] == item_id and len(digits) > 1 else shop_id
    return (item_id, shop_id)


def canonicalize_url(url):
    """Strip tracking params from a product URL; keep marketplace path shape."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urllib.parse.urlparse(raw)
    except ValueError:
        return raw
    if not parsed.scheme or not parsed.hostname:
        return raw
    kept = [
        (key, value) for key, value in urllib.parse.parse_qsl(parsed.query or "", keep_blank_values=True)
        if not _TRACKING_PARAMS.match(key or "")
    ]
    query = urllib.parse.urlencode(kept, doseq=True)
    host = (parsed.hostname or "").lower()
    path = parsed.path or ""
    # Shopee legacy owner-slug paths (/opaanlp/1214173709/44423171163) collapse
    # to the stable /product/<shop>/<item> form.
    if _HOST_PATTERNS["shopee"].search(host):
        item_id, shop_id = parse_marketplace_ids(raw)
        if item_id and shop_id:
            path = "/product/%s/%s" % (shop_id, item_id)
    return urllib.parse.urlunparse((parsed.scheme, parsed.netloc, path, "", query, ""))


def full_res_image(url):
    """Normalize a marketplace CDN thumbnail to its full-size variant."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    # susercontent: .../file/<id>_tn and .../file/<id>@resize_w82_nl.webp
    cleaned = re.sub(r"@resize_[a-z0-9_]+\.(jpg|jpeg|png|webp)$", "", raw, flags=re.IGNORECASE)
    cleaned = re.sub(r"_tn$", "", cleaned)
    return cleaned


#: Video files (and stream manifests) are never product images.
_VIDEO_URL_RE = re.compile(r"\.(mp4|m3u8|mpd|webm|mov|ts)(\?|$)", re.IGNORECASE)


def dedupe_images(urls, exclude=None):
    """Dedupe candidate images and DROP anything video-derived: video files,
    stream manifests and the posters/thumbnails of listing videos. Craft uses
    real product photos only."""
    blocked = {str(u or "").strip().lower() for u in (exclude or []) if u}
    seen, out = set(), []
    for url in urls or []:
        full = full_res_image(url)
        if not full or not re.match(r"^https?://", full, re.IGNORECASE):
            continue
        key = full.lower()
        if key in seen or key in blocked or _VIDEO_URL_RE.search(full):
            continue
        seen.add(key)
        out.append(full)
        if len(out) >= MAX_IMAGES:
            break
    return out


_PRICE_PATTERNS = [
    re.compile(r"(?:₱|PHP\s?|Php\s?)\s?([0-9][0-9,]*(?:\.[0-9]{1,2})?)"),
    re.compile(r"(?:RM)\s?([0-9][0-9,]*(?:\.[0-9]{1,2})?)"),
    re.compile(r"(?:Rp)\s?([0-9][0-9,.]*(?:\.[0-9]{1,2})?)"),
    re.compile(r"(?:฿|THB\s?)\s?([0-9][0-9,]*(?:\.[0-9]{1,2})?)"),
    re.compile(r"(?:S\$|NT\$|\$)\s?([0-9][0-9,]*(?:\.[0-9]{1,2})?)"),
]


def _price_number(token):
    try:
        return float(str(token).replace(",", ""))
    except (TypeError, ValueError):
        return None


def extract_price_candidates(text):
    """Best-effort price tokens from page text; drops voucher noise (₱30 OFF)."""
    blob = " ".join(str(text or "").split())
    values = []
    for pattern in _PRICE_PATTERNS:
        for match in pattern.finditer(blob):
            token = match.group(1)
            tail = blob[match.end():match.end() + 6]
            if re.match(r"\s*(off|%|percent)", tail, re.IGNORECASE):
                continue
            number = _price_number(token)
            if number is None or number <= 1:
                continue
            values.append(number)
    return values


def build_price(text, url):
    values = extract_price_candidates(text)
    if not values:
        return None
    values.sort()
    low, high = values[0], values[-1]
    price = {
        "min": low,
        "max": high if high != low else low,
        "currency": guess_currency(url) or "PHP",
        "raw": "%s %s" % (guess_currency_symbol(guess_currency(url) or "PHP"), low),
        "best_effort": True,
    }
    return price


def guess_currency_symbol(currency):
    return {"PHP": "₱", "MYR": "RM", "IDR": "Rp", "THB": "฿", "SGD": "S$", "TWD": "NT$", "VND": "₫"}.get(currency, "")


class _MetaParser(html.parser.HTMLParser):
    """Collect og:/twitter: meta, <title>, and candidate product images."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.title = ""
        self._in_title = False
        self.images = []

    def handle_starttag(self, tag, attrs):
        pairs = dict(attrs or {})
        if tag == "meta":
            key = (pairs.get("property") or pairs.get("name") or "").lower()
            content = pairs.get("content") or ""
            if key and content:
                self.meta.setdefault(key, content)
        elif tag == "title":
            self._in_title = True
        elif tag == "img":
            src = pairs.get("src") or pairs.get("data-src") or ""
            if src and re.match(r"https?://", src, re.IGNORECASE):
                self.images.append(src)

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title and data.strip() and not self.title:
            self.title = data.strip()


def clean_title(title, platform):
    raw = str(title or "").strip()
    if platform:
        # Drop marketplace suffixes: "... | Shopee Philippines".
        raw = re.split(r"\s+\|\s+", raw)[0].strip()
    return raw[:300]


def normalize_product(source_url, final_url, title, description, images, price_text,
                      meta_url, resolved_via, platform=None, video_posters=None):
    """Shape the resolver output. Pure: no network, no store access."""
    platform = platform or detect_platform(final_url or source_url)
    if not platform:
        raise AffiliateError(
            "That link is not a Shopee, Lazada or TikTok Shop product URL.",
            "unsupported_domain",
        )
    canonical = canonicalize_url(meta_url or final_url or source_url)
    title = clean_title(title, platform)
    item_id, shop_id = parse_marketplace_ids(final_url or source_url)
    price = build_price(price_text or "", final_url or source_url)
    product = {
        "platform": platform,
        "platform_label": platform_label(platform),
        "source_url": source_url,
        "canonical_url": canonical,
        "title": title or "Untitled product",
        "description": (description or "").strip()[:4000],
        "images": dedupe_images(images, exclude=video_posters),
        "price": price,
        "item_id": item_id,
        "shop_id": shop_id,
        "resolved_via": resolved_via,
        "resolved_at": _iso_now(),
    }
    return product


# ---------------------------------------------------------------------------
# Network extraction
# ---------------------------------------------------------------------------
def _static_fetch(url):
    """Fetch a page and extract meta/title/images. Returns (final_url, parser)."""
    try:
        safe_url = skill_sources.validate_public_url(url)
    except skill_sources.SourceError as exc:
        raise AffiliateError(str(exc), "unsafe_url")
    response = None
    try:
        response = skill_sources.open_url(safe_url, timeout=25, headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
        })
        final_url = response.geturl()
        payload = b""
        total = 0
        while total < MAX_HTML_BYTES:
            chunk = response.read(64 * 1024)
            if not chunk:
                break
            payload += chunk
            total += len(chunk)
    except (urllib.error.URLError, OSError) as exc:
        raise AffiliateError("Could not reach that link: %s" % exc, "unreachable", 502)
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass
    text = payload.decode("utf-8", errors="replace")
    parser = _MetaParser()
    try:
        parser.feed(text)
    except Exception:
        pass
    return final_url, parser


def _playwright_module():
    # This Mac runs macOS 13; recent Playwright builds only ship mac14+
    # browser maps, so pin the host-platform override before the driver
    # starts (setdefault — an explicit owner setting always wins). Chromium
    # for mac14 runs fine on 13.7 (verified: launch + real page load).
    os.environ.setdefault("PLAYWRIGHT_HOST_PLATFORM_OVERRIDE", "mac14")
    try:
        from playwright.sync_api import sync_playwright
        return sync_playwright
    except ImportError:
        return None


def _chrome_launch_kwargs(pw):
    """Prefer installed Google Chrome (Shopee accepts it); fall back to bundled Chromium."""
    import shutil
    channel = None
    chrome_candidates = [
        os.environ.get("DENNIS_CHROME_PATH"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        shutil.which("google-chrome"),
        shutil.which("chrome"),
    ]
    executable = next((p for p in chrome_candidates if p and os.path.exists(p)), None)
    if not executable:
        for candidate in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",):
            if os.path.exists(candidate):
                executable = candidate
                break
    if executable:
        return {"executable_path": executable}
    if hasattr(pw.chromium, "executable_path"):
        channel = os.environ.get("DENNIS_CHROME_CHANNEL") or "chrome"
        return {"channel": channel}
    return {}


_BROWSER_EXTRACT_JS = r"""
() => {
  const meta = (name) => {
    const el = document.querySelector('meta[property="' + name + '"], meta[name="' + name + '"]');
    return el ? (el.content || '') : '';
  };
  const title = meta('og:title') || document.title || '';
  const description = meta('og:description') || meta('description') || '';
  const ogImage = meta('og:image') || meta('twitter:image') || '';
  const hostImages = [];
  const videoPosters = [];
  document.querySelectorAll('video[poster]').forEach((video) => {
    const poster = video.getAttribute('poster') || '';
    if (poster) videoPosters.push(poster);
  });
  document.querySelectorAll('img').forEach((img) => {
    const src = img.currentSrc || img.src || '';
    if (!src) return;
    // Listing videos: never take frames/posters from a video player block.
    if (img.closest('video, [class*="video" i], [data-testid*="video" i], [class*="player" i]')) return;
    if (/susercontent\.com\/file\/|lazcdn\.com|akamaized\.net|byteimg\.com|tiktokcdn/.test(src)) {
      hostImages.push(src);
    }
  });
  // Price: dedicated nodes first, then visible text.
  let priceText = '';
  document.querySelectorAll('[class*="price" i], [data-testid*="price" i]').forEach((el) => {
    const t = (el.innerText || el.textContent || '').trim();
    if (t && t.length < 40 && /[$₱฿₫]|PHP|RM|Rp|NT\$|S\$/.test(t)) priceText += ' ' + t;
  });
  if (!priceText) {
    const body = (document.body && document.body.innerText) || '';
    const matches = body.match(/(?:₱|RM|Rp|฿|S\$|NT\$|\$)\s?[0-9][0-9,]*(?:\.[0-9]{1,2})?/g) || [];
    priceText = matches.slice(0, 10).join(' ');
  }
  return {
    title: title,
    description: description,
    og_image: ogImage,
    og_url: meta('og:url'),
    images: [ogImage].concat(hostImages).filter(Boolean),
    video_posters: videoPosters,
    price_text: priceText.trim(),
    url: location.href
  };
}
"""


def _browser_extract(url):
    """Render the page in local headless Chrome and extract the product payload."""
    sync_playwright = _playwright_module()
    if sync_playwright is None:
        raise AffiliateError(
            "Headless Chrome is unavailable (Playwright is not installed in this environment).",
            "browser_unavailable",
            503,
        )
    try:
        safe_url = skill_sources.validate_public_url(url)
    except skill_sources.SourceError as exc:
        raise AffiliateError(str(exc), "unsafe_url")
    os.makedirs(PROFILE_DIR, exist_ok=True)
    try:
        with _browser_lock:
            with sync_playwright() as pw:
                kwargs = _chrome_launch_kwargs(pw)
                try:
                    context = pw.chromium.launch_persistent_context(
                        PROFILE_DIR, headless=True,
                        viewport={"width": 1280, "height": 900},
                        args=["--disable-blink-features=AutomationControlled"],
                        **kwargs,
                    )
                except Exception:
                    context = pw.chromium.launch_persistent_context(
                        PROFILE_DIR, headless=True,
                        viewport={"width": 1280, "height": 900},
                    )
                try:
                    page = context.pages[0] if context.pages else context.new_page()
                    try:
                        page.goto(safe_url, wait_until="domcontentloaded", timeout=BROWSER_TIMEOUT_MS)
                    except Exception:
                        pass  # slow product pages still render; poll below
                    data = {}
                    deadline = BROWSER_SETTLE_SECONDS
                    import time
                    waited = 0.0
                    while waited < deadline:
                        try:
                            data = page.evaluate(_BROWSER_EXTRACT_JS)
                        except Exception:
                            data = {}
                        if data.get("og_image") or (data.get("title") and data.get("images")):
                            break
                        time.sleep(1.5)
                        waited += 1.5
                    if not data:
                        try:
                            data = page.evaluate(_BROWSER_EXTRACT_JS)
                        except Exception:
                            data = {}
                    if not data.get("title") and not data.get("images"):
                        raise AffiliateError(
                            "The page did not expose any product data (bot wall or unsupported page).",
                            "extraction_failed", 502,
                        )
                    return data.get("url") or safe_url, data
                finally:
                    try:
                        context.close()
                    except Exception:
                        pass
    except AffiliateError:
        raise
    except Exception as exc:
        raise AffiliateError("Headless Chrome failed: %s" % exc, "browser_error", 502)


def resolve(url, use_browser=True):
    """Resolve any supported affiliate/product link into a product payload."""
    raw = str(url or "").strip()
    if not raw:
        raise AffiliateError("Paste a product or affiliate link first.", "missing_url")
    if not re.match(r"^https?://", raw, re.IGNORECASE):
        raw = "https://" + raw
    platform = detect_platform(raw)
    if not platform:
        raise AffiliateError(
            "Only Shopee, Lazada and TikTok Shop links are supported right now.",
            "unsupported_domain",
        )

    final_url, parser = _static_fetch(raw)
    title = parser.meta.get("og:title") or parser.title
    description = parser.meta.get("og:description") or parser.meta.get("description") or ""
    images = [parser.meta.get("og:image") or "", parser.meta.get("twitter:image") or ""] + parser.images
    price_text = ""
    looks_complete = bool(title and (images and any(images)) and "login" not in (description or "").lower())

    if use_browser and not looks_complete:
        final_url, data = _browser_extract(final_url if final_url else raw)
        title = data.get("title") or title
        description = data.get("description") or description
        images = list(data.get("images") or []) + list(images)
        video_posters = list(data.get("video_posters") or [])
        price_text = data.get("price_text") or ""
        meta_url = data.get("og_url") or ""
        resolved_via = "browser"
    else:
        video_posters = []
        meta_url = parser.meta.get("og:url") or ""
        resolved_via = "static"

    product = normalize_product(
        source_url=raw,
        final_url=final_url,
        title=title,
        description=description,
        images=images,
        price_text=price_text,
        meta_url=meta_url,
        resolved_via=resolved_via,
        platform=platform,
        video_posters=video_posters,
    )
    if not product["images"]:
        raise AffiliateError(
            "Resolved the product but no images were found — open the listing and use Upload Images instead.",
            "no_images", 502,
        )
    return product


# ---------------------------------------------------------------------------
# Shared library store (one store for Ads Studio + COSMOS)
# ---------------------------------------------------------------------------
def _read_index():
    try:
        with open(LIBRARY_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, dict) and data.get("version") == SCHEMA_VERSION:
            return data
    except (OSError, ValueError):
        pass
    return {"version": SCHEMA_VERSION, "items": []}


def _write_index(data):
    os.makedirs(os.path.dirname(LIBRARY_FILE), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(LIBRARY_FILE), prefix=".affiliate-", suffix=".json")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, LIBRARY_FILE)
        os.chmod(LIBRARY_FILE, 0o600)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _public(item):
    return dict(item)


def _new_id(payload):
    import hashlib
    basis = "%s|%s|%s" % (payload.get("platform"), payload.get("canonical_url"), payload.get("title"))
    return hashlib.sha1(basis.encode("utf-8")).hexdigest()[:16]


def validate_style(style_id):
    if not style_id:
        return ""
    from . import ads_styles
    try:
        return ads_styles.get_style(style_id)["id"]
    except ads_styles.StyleError:
        raise AffiliateError("Unknown style: %s" % style_id, "style_not_found", 404)


def add_product(payload, style_id="", notes="", status="new"):
    """Store (or refresh) one resolved product. Dedupes on canonical URL."""
    if not isinstance(payload, dict) or not payload.get("canonical_url"):
        raise AffiliateError("A resolved product payload is required.", "invalid_payload")
    with _lock:
        data = _read_index()
        items = data.get("items") or []
        key = payload["canonical_url"]
        existing = None
        for item in items:
            if item.get("canonical_url") == key:
                existing = item
                break
        now = _iso_now()
        if existing:
            for field in ("title", "description", "images", "price", "item_id", "shop_id",
                          "platform", "platform_label", "resolved_via", "source_url"):
                if payload.get(field):
                    existing[field] = payload[field]
            existing["updated_iso"] = now
            if style_id:
                existing["style_id"] = validate_style(style_id)
            item = existing
        else:
            if len(items) >= MAX_ITEMS:
                raise AffiliateError(
                    "The affiliate library is full (%d items). Remove some first." % MAX_ITEMS,
                    "library_full", 400,
                )
            item = {
                "id": _new_id(payload),
                "platform": payload.get("platform") or "shopee",
                "platform_label": payload.get("platform_label") or platform_label(payload.get("platform")),
                "title": payload.get("title") or "Untitled product",
                "description": payload.get("description") or "",
                "images": payload.get("images") or [],
                "price": payload.get("price"),
                "item_id": payload.get("item_id"),
                "shop_id": payload.get("shop_id"),
                "canonical_url": payload.get("canonical_url"),
                "source_url": payload.get("source_url") or payload.get("canonical_url"),
                "style_id": validate_style(style_id),
                "status": status if status in ("new", "ready", "archived") else "new",
                "notes": (notes or "")[:2000],
                "added_iso": now,
                "updated_iso": now,
            }
            items.insert(0, item)
        data["items"] = items
        data["updated_iso"] = now
        _write_index(data)
        return _public(item)


def resolve_and_add(url, style_id="", notes="", use_browser=True):
    product = resolve(url, use_browser=use_browser)
    return add_product(product, style_id=style_id, notes=notes)


def list_items(platform=None, search=None, status=None, limit=100):
    with _lock:
        items = list(_read_index().get("items") or [])
    needle = (search or "").strip().lower()
    out = []
    for item in items:
        if platform and item.get("platform") != platform:
            continue
        if status and item.get("status") != status:
            continue
        if needle and needle not in (item.get("title") or "").lower() \
                and needle not in (item.get("description") or "").lower():
            continue
        out.append(_public(item))
    try:
        limit = max(1, min(int(limit), MAX_ITEMS))
    except (TypeError, ValueError):
        limit = 100
    return out[:limit]


def get_item(item_id):
    with _lock:
        items = _read_index().get("items") or []
    for item in items:
        if item.get("id") == str(item_id):
            return _public(item)
    raise AffiliateError("Library item not found.", "item_not_found", 404)


def update_item(item_id, patch):
    if not isinstance(patch, dict):
        raise AffiliateError("patch must be an object.", "invalid_patch")
    with _lock:
        data = _read_index()
        items = data.get("items") or []
        item = None
        for candidate in items:
            if candidate.get("id") == str(item_id):
                item = candidate
                break
        if not item:
            raise AffiliateError("Library item not found.", "item_not_found", 404)
        if "title" in patch and str(patch["title"] or "").strip():
            item["title"] = str(patch["title"]).strip()[:300]
        if "description" in patch and patch["description"] is not None:
            item["description"] = str(patch["description"]).strip()[:4000]
        if "style_id" in patch:
            item["style_id"] = validate_style(patch["style_id"])
        if "status" in patch:
            status = str(patch["status"] or "")
            if status not in ("new", "ready", "archived"):
                raise AffiliateError("status must be new, ready or archived.", "invalid_status")
            item["status"] = status
        if "notes" in patch:
            item["notes"] = str(patch["notes"] or "")[:2000]
        item["updated_iso"] = _iso_now()
        data["updated_iso"] = item["updated_iso"]
        _write_index(data)
        return _public(item)


def remove_item(item_id):
    with _lock:
        data = _read_index()
        items = data.get("items") or []
        kept = [item for item in items if item.get("id") != str(item_id)]
        if len(kept) == len(items):
            raise AffiliateError("Library item not found.", "item_not_found", 404)
        data["items"] = kept
        data["updated_iso"] = _iso_now()
        _write_index(data)
    return True


def stats():
    with _lock:
        items = _read_index().get("items") or []
    by_platform = {}
    for item in items:
        by_platform[item.get("platform") or "?"] = by_platform.get(item.get("platform") or "?", 0) + 1
    return {"total": len(items), "by_platform": by_platform}
