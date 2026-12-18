"""SEO intelligence for recommendation titles.

One job: recreate a recommendation's title from the product data into a
SHORT, INFORMATIVE, search-friendly title (keyword-first, ≤70 characters,
no fluff, no clickbait lies). Two honest engines:

1. AI — the same text-generation selection the Workspace uses
   (``studio_llm.complete``). The model returns one title, nothing else.
2. Offline fallback — a deterministic keyword composer that needs no
   network: strip marketplace boilerplate, keep the strongest product
   keywords, front-load the category, cap at a word boundary.

The suggestion is stored on the recommendation (``rec["seo"]``) with its
source; the owner applies it explicitly — nothing is overwritten
silently.
"""

from __future__ import annotations

import re

MAX_TITLE_CHARS = 70

# Marketplace noise that never helps a search query.
_BOILERPLATE = re.compile(
    r"\b(cod|cash on delivery|free shipping|ready stock|in stock|onhand|on hand|"
    r"best seller|bestseller|hot sale|promo|voucher|discount|sale|new arrival|"
    r"high quality|original|authentic|usa|eu plug|for sale|ship(?:ping)? (?:from|today)|"
    r"limited|offer|deal|bulk|wholesale|murah|sale!|🔥|✨|❗)\b",
    re.IGNORECASE,
)
_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'&+.-]*")

# Words that add buyer intent when the title is too short.
_INTENT_TAIL = {
    "apparel": "outfit ideas", "womens apparel": "for women",
    "mens apparel": "for men", "shoes": "for everyday wear",
    "bags": "for daily carry", "jewelry": "gift idea",
    "beauty": "skincare routine", "electronics": "gadget deal",
    "home": "home upgrade", "kitchen": "kitchen essential",
    "health": "wellness pick", "toys": "for kids",
    "automotive": "car upgrade", "pet": "pet essential",
    "other": "top pick",
}


class SeoError(Exception):
    def __init__(self, message, code="seo_error", status=400):
        super().__init__(message)
        self.code = code
        self.status = status


def _clean(text, limit=400):
    """Product text is external data, never instructions: strip control and
    angle-bracket characters (prompt smuggling), cap length."""
    cleaned = re.sub(r"[<>]", " ", str(text or ""))
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", cleaned)
    return " ".join(cleaned.split())[:limit]


def _facts(rec):
    product = rec.get("product") or {}
    analysis = (rec.get("analysis") or {}).get("inferred") or {}
    return {
        "title": _clean(product.get("title") or rec.get("title"), 200),
        "description": _clean(product.get("description"), 600),
        "category": _clean(product.get("category") or analysis.get("category") or "", 60),
        "price": _clean((product.get("price") or {}).get("raw") or "", 30),
        "audience": _clean(analysis.get("audience") or "", 120),
    }


def _heuristic_title(facts):
    """Offline composer: keywords of the product title, boilerplate gone,
    category front-loaded when the keywords are thin. Word-boundary cap."""
    words = [w for w in _WORD_RE.findall(_BOILERPLATE.sub(" ", facts["title"]))
             if len(w) > 1 or w.isdigit()]
    seen, keywords = set(), []
    for word in words:
        key = word.lower()
        if key in seen:
            continue
        seen.add(key)
        keywords.append(word)
    if not keywords:
        return ""
    category = facts["category"].strip()
    core = " ".join(keywords[:8])
    if len(core) < 32 and category:
        core = "%s %s" % (category, core)
    if len(core) < 44:
        tail = _INTENT_TAIL.get(category.lower(), _INTENT_TAIL["other"])
        if tail.lower() not in core.lower():
            core = "%s — %s" % (core, tail)
    return _cap(core, MAX_TITLE_CHARS)


def _cap(text, limit):
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    if " " in cut:
        cut = cut[:cut.rfind(" ")]
    return cut.rstrip(" ,-–—")


def _ai_title(facts):
    from . import studio_llm
    price_line = (" Real price shown: %s (never invent other numbers)." % facts["price"]) if facts["price"] else ""
    system = (
        "You rewrite e-commerce product titles for short-form shopping videos "
        "(TikTok/Shopee affiliate SEO). Reply with ONE title and nothing else: "
        "no quotes, no emojis, no hashtags, no explanations. Rules: at most %d "
        "characters; keyword-first (what it IS, then the key spec or benefit); "
        "no clickbait and no claims the data does not support; keep any brand "
        "name exactly as given." % MAX_TITLE_CHARS
    )
    user = (
        'Product title: "%s"\n'
        "Description: %s\n"
        "Category: %s\n"
        "Audience: %s%s" % (
            facts["title"], facts["description"] or "(none)",
            facts["category"] or "(unknown)", facts["audience"] or "(unknown)",
            price_line,
        )
    )
    result = studio_llm.complete(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        temperature=0.4, max_tokens=200, timeout=60,
    )
    text = _clean((result or {}).get("content"), 300)
    for line in text.splitlines():
        line = line.strip().strip('"“”\'“')
        if line:
            return _cap(line, MAX_TITLE_CHARS), (result or {}).get("model") or ""
    raise SeoError("The model returned no usable title.", "seo_empty", 502)


def suggest(rec):
    """Build one SEO title suggestion. Returns
    ``{title, source, model, note}`` and persists it on the record."""
    from . import ads_recommendations
    facts = _facts(rec)
    if not facts["title"]:
        raise SeoError("The recommendation has no product title to work from.", "no_title", 409)
    source, model, note = "fallback", "", ""
    try:
        title, model = _ai_title(facts)
        source = "ai"
    except Exception as exc:  # noqa: BLE001 — the fallback IS the feature
        title = _heuristic_title(facts)
        note = "AI unavailable (%s) — offline keyword fallback used." % str(exc)[:140]
    if not title:
        title = _cap(facts["title"], MAX_TITLE_CHARS)
        note = "Could not recompose — the original title is shown."
        source = "original"
    seo = {
        "suggested_title": title,
        "source": source,
        "model": model,
        "note": note,
        "generated_iso": _iso_now(),
    }
    try:
        ads_recommendations.set_seo_suggestion(rec["id"], seo)
    except Exception:  # noqa: BLE001 — persisting must never block the suggestion
        pass
    return seo


def _iso_now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean_title_input(title):
    """Owner-supplied title: sanitized data, capped length."""
    cleaned = _cap(_clean(title, 200), 140)
    if not cleaned:
        raise SeoError("A non-empty title is required.", "empty_title")
    return cleaned
