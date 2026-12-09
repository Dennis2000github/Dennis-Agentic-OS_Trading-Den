"""Ads Style Templates — shared video-style catalog for Ads Studio and COSMOS.

The COSMOS Ads templates stay product-CATEGORY classifiers (womens-apparel,
gadgets, ...). Styles are a separate, additive selector that describes HOW the
video is shot: car POV, unboxing, product review, mirror shot, and a
"trending" entry that a live trend scan keeps current.

Everything here is plain data + small JSON stores, matching backend
conventions: stdlib only, atomic 0600 writes, honest errors.

The catalog is also published as ONE unified Vault skill
(``vault/Skills/ads-style-templates/SKILL.md``) so every agent — Studio,
COSMOS intelligences, CLI agents — reads the same style parameter contract.
"""

from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import threading

from . import config

DATA_DIR = os.path.join(config.DATA_DIR, "studio")
STYLES_FILE = os.path.join(DATA_DIR, "ads_styles.json")

SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------
# Curated defaults. "prompt" is the video-direction text appended to the
# generation prompt; "best_for" feeds the Step 2 / library style suggestion.
# ---------------------------------------------------------------------------
DEFAULT_STYLES = [
    {
        "id": "car-pov",
        "name": "Car POV",
        "group": "Proven styles",
        "summary": "Dashcam / passenger POV inside a car; product shown in the cabin or during a drive.",
        "platform": "TikTok, Reels, Shorts",
        "source": "curated",
        "best_for": ["automotive", "gadgets", "phone accessories", "audio", "mens apparel", "unisex accessories"],
        "keywords": ["car", "driving", "dashcam", "pov", "steering", "road trip", "interior"],
        "prompt": (
            "Handheld passenger-POV video shot inside a moving car during golden hour. "
            "Open on the steering wheel and dashboard, then the hand lifts the product into frame, "
            "rotating it slowly in natural window light; a quick cut to the product buckled into the "
            "passenger seat, then a closing close-up against the blurred windshield view. "
            "Shallow depth of field, soft engine ambience, 9:16 vertical, no dialogue, no subtitles."
        ),
    },
    {
        "id": "unboxing",
        "name": "Unboxing",
        "group": "Proven styles",
        "summary": "Satisfying package opening: sealed box, peel, reveal, first-use moment.",
        "platform": "TikTok, Reels, Shorts",
        "source": "curated",
        "best_for": ["gadgets", "electronics", "beauty", "skincare", "toys", "collectibles", "subscription boxes"],
        "keywords": ["unbox", "box", "package", "seal", "reveal", "new"],
        "prompt": (
            "Top-down macro unboxing on a clean matte desk. Manicured hands slide a sealed package into frame, "
            "tap it twice, slice the tape in one motion, and lift the lid toward camera; slow push-in on the "
            "product as protective film peels away in a single satisfying pull. Crisp paper and plastic crinkle "
            "sounds, soft key light, 9:16 vertical, no dialogue, no subtitles."
        ),
    },
    {
        "id": "product-review",
        "name": "Product Review",
        "group": "Proven styles",
        "summary": "Honest hands-on demo: close-ups, feature callouts, verdict moment.",
        "platform": "TikTok, Reels, YouTube Shorts",
        "source": "curated",
        "best_for": ["gadgets", "home", "kitchen", "beauty", "health", "tools"],
        "keywords": ["review", "demo", "honest", "test", "hands-on", "feature"],
        "prompt": (
            "Ugc-style seated review at a warm desk setup. The presenter holds the product to camera, "
            "demonstrates its two key features with tight cutaway close-ups, taps the text-space above it, "
            "and ends on a confident nod with the product placed center frame. Natural window light, "
            "shallow depth of field, 9:16 vertical, no dialogue, no subtitles."
        ),
    },
    {
        "id": "mirror-shot",
        "name": "Mirror Shot",
        "group": "Proven styles",
        "summary": "Full-body try-on filmed through a mirror; outfit flip and pose transitions.",
        "platform": "TikTok, Reels",
        "source": "curated",
        "best_for": ["womens apparel", "mens apparel", "shoes", "bags", "jewelry", "dresses", "jeans"],
        "keywords": ["outfit", "try on", "mirror", "ootd", "fit check", "clothing", "dress", "jeans"],
        "prompt": (
            "Vertical mirror-shot try-on in a softly lit bedroom corner. The model steps into frame checking "
            "their reflection, does a slow 360 turn, cinches the waist, then a quick outfit flip transition — "
            "jump cut into a second pose with the garment's drape and fit clearly readable. "
            "Phone-filmed realism with slight handheld sway, warm ring-light glow, 9:16, no dialogue, no subtitles."
        ),
    },
    {
        "id": "grwm",
        "name": "GRWM (Get Ready With Me)",
        "group": "Proven styles",
        "summary": "Talking-to-mirror routine where the product slots into a getting-ready sequence.",
        "platform": "TikTok, Reels",
        "source": "curated",
        "best_for": ["beauty", "skincare", "haircare", "fragrance", "watches", "accessories"],
        "keywords": ["grwm", "get ready", "routine", "morning", "makeup", "skincare"],
        "prompt": (
            "Get-Ready-With-Me sequence filmed mirror-style in a bright bathroom. The routine unfolds in three "
            "quick beats — prep, the featured product clicked into frame with a satisfying pump or click, and a "
            "finished look reveal with a small smile to the mirror. Speed-ramped cuts, morning daylight, "
            "9:16 vertical, no dialogue, no subtitles."
        ),
    },
    {
        "id": "haul",
        "name": "Haul Showcase",
        "group": "Proven styles",
        "summary": "Multiple items fanned out and styled one after another in quick rhythm.",
        "platform": "TikTok, Reels, Shorts",
        "source": "curated",
        "best_for": ["womens apparel", "bags", "shoes", "kids", "budget finds", "sale events"],
        "keywords": ["haul", "shopping", "bundle", "unboxing", "finds", "order"],
        "prompt": (
            "Fast-cut haul showcase on a bed or sofa. Shopping bags tip over and items fan out in a satisfying "
            "cascade; each product gets a two-second styled beat — held up, worn, or placed — before a snap "
            "transition to the next. Bright even lighting, punchy speed ramps, on-beat cuts, 9:16 vertical, "
            "no dialogue, no subtitles."
        ),
    },
    {
        "id": "before-after",
        "name": "Before / After",
        "group": "Proven styles",
        "summary": "Split or wipe transition from problem state to solved state using the product.",
        "platform": "TikTok, Reels, Shorts",
        "source": "curated",
        "best_for": ["home", "cleaning", "organisation", "skincare", "tools", "car care"],
        "keywords": ["before", "after", "transform", "makeover", "clean", "fix"],
        "prompt": (
            "Before/after transformation clip. Open on the honest problem state for a full second, then the "
            "product enters and works in one continuous take — a vertical wipe transition splits the frame and "
            "reveals the solved, satisfying end state held for two beats. Realistic home lighting, "
            "9:16 vertical, no dialogue, no subtitles."
        ),
    },
    {
        "id": "trending",
        "name": "Trending Now",
        "group": "Trending now",
        "summary": "Auto-refreshed from the live trend scan — the style moving hardest on platforms right now.",
        "platform": "Live scan",
        "source": "trending",
        "best_for": [],
        "keywords": ["trend", "viral", "popular"],
        "prompt": (
            "Trend-following short: quick-zoom intro on the product, a confident three-beat demonstration, and a "
            "satisfying end-card hold. Clean commercial lighting, punchy transitions, 9:16 vertical, "
            "no dialogue, no subtitles. Refresh this prompt with the live trend scan to match what is "
            "currently moving on TikTok, Reels and Shorts."
        ),
    },
]

DEFAULT_TRENDING = next(s for s in DEFAULT_STYLES if s["id"] == "trending")

_lock = threading.Lock()


class StyleError(Exception):
    def __init__(self, message, code="style_error", status=400):
        super().__init__(message)
        self.code = code
        self.status = status


# ---------------------------------------------------------------------------
# Store: custom styles + edits to the trending prompt live in a small JSON
# file; curated defaults always remain the base catalog.
# ---------------------------------------------------------------------------
def _read_store():
    try:
        with open(STYLES_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) and data.get("version") == SCHEMA_VERSION else {}
    except (OSError, ValueError):
        return {}


def _write_store(data):
    os.makedirs(DATA_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".ads-styles-", suffix=".json")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, STYLES_FILE)
        os.chmod(STYLES_FILE, 0o600)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _defaults():
    return copy.deepcopy(DEFAULT_STYLES)


# ---------------------------------------------------------------------------
# Catalog access
# ---------------------------------------------------------------------------
def list_styles():
    """Full catalog: curated defaults + saved edits + custom styles."""
    with _lock:
        store = _read_store()
    edits = store.get("edits") or {}
    custom = store.get("custom") or []
    styles = []
    for style in _defaults():
        merged = copy.deepcopy(style)
        patch = edits.get(style["id"])
        if isinstance(patch, dict):
            for key in ("name", "summary", "platform", "prompt", "best_for", "keywords"):
                if key in patch and patch[key] is not None:
                    merged[key] = patch[key]
            merged["source"] = patch.get("source") or merged["source"]
            if patch.get("trending_updated_iso"):
                merged["trending_updated_iso"] = patch["trending_updated_iso"]
        styles.append(merged)
    for style in custom:
        if isinstance(style, dict) and style.get("id"):
            styles.append(copy.deepcopy(style))
    return styles


def get_style(style_id):
    for style in list_styles():
        if style["id"] == str(style_id or ""):
            return style
    raise StyleError("Unknown ads style: %s" % style_id, "style_not_found", 404)


def style_text(style_id):
    try:
        return get_style(style_id).get("prompt") or ""
    except StyleError:
        return ""


def update_style(style_id, patch):
    """Edit prompt/summary/platform/name of a default style (stored as an edit)."""
    if not isinstance(patch, dict):
        raise StyleError("patch must be an object", "invalid_patch")
    known = {s["id"] for s in DEFAULT_STYLES}
    if style_id not in known:
        raise StyleError("Unknown ads style: %s" % style_id, "style_not_found", 404)
    with _lock:
        store = _read_store()
        edits = store.get("edits") or {}
        entry = edits.get(style_id) or {}
        for key in ("name", "summary", "platform", "prompt"):
            if key in patch and isinstance(patch[key], str) and patch[key].strip():
                entry[key] = patch[key].strip()[:4000]
        if isinstance(patch.get("best_for"), list):
            entry["best_for"] = [str(v)[:80] for v in patch["best_for"][:12]]
        if isinstance(patch.get("keywords"), list):
            entry["keywords"] = [str(v)[:60] for v in patch["keywords"][:16]]
        if patch.get("trending_updated_iso"):
            entry["trending_updated_iso"] = str(patch["trending_updated_iso"])
        if patch.get("source"):
            entry["source"] = str(patch["source"])[:20]
        edits[style_id] = entry
        store["version"] = SCHEMA_VERSION
        store["edits"] = edits
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return get_style(style_id)


def add_style(name, summary="", prompt="", platform="", best_for=None, keywords=None):
    """Add a custom style (owner-defined in the library UI or by an agent)."""
    title = (name or "").strip()[:80]
    if not title:
        raise StyleError("A style name is required.", "name_required")
    body = (prompt or "").strip()
    if not body:
        raise StyleError("A style prompt (video direction) is required.", "prompt_required")
    base = re.sub(r"[^a-z0-9-]+", "-", title.lower()).strip("-")[:48] or "style"
    existing = {s["id"] for s in list_styles()}
    style_id, counter = base, 2
    while style_id in existing:
        style_id = "%s-%d" % (base, counter)
        counter += 1
    style = {
        "id": style_id,
        "name": title,
        "group": "Custom",
        "summary": (summary or "").strip()[:300],
        "platform": (platform or "").strip()[:80] or "Custom",
        "source": "custom",
        "best_for": [str(v)[:80] for v in (best_for or [])][:12],
        "keywords": [str(v)[:60] for v in (keywords or [])][:16],
        "prompt": body[:4000],
        "created_iso": _iso_now(),
    }
    with _lock:
        store = _read_store()
        custom = store.get("custom") or []
        custom.append(style)
        store["version"] = SCHEMA_VERSION
        store["custom"] = custom
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return copy.deepcopy(style)


def remove_style(style_id):
    """Remove a CUSTOM style. Curated defaults cannot be removed."""
    with _lock:
        store = _read_store()
        custom = store.get("custom") or []
        kept = [s for s in custom if s.get("id") != style_id]
        if len(kept) == len(custom):
            raise StyleError("Only custom styles can be removed.", "style_not_removable", 404)
        store["custom"] = kept
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return True


# ---------------------------------------------------------------------------
# Style suggestion (keyword heuristics over product text; never a network call)
# ---------------------------------------------------------------------------
_MATCHERS = [
    ("car-pov", ["car", "vehicle", "automotive", "dashboard", "driving", "dash mount", "phone holder", "car mount"]),
    ("unboxing", ["gadget", "electronics", "toy", "collectible", "figure", "headset", "earbuds", "charger",
                  "power bank", "device", "smart home", "led", "lamp"]),
    ("product-review", ["kitchen", "appliance", "tool", "supplement", "vitamin", "fitness", "organizer",
                        "storage", "cleaner", "pet", "baby", "office"]),
    ("mirror-shot", ["dress", "jeans", "pants", "shirt", "blouse", "top", "jacket", "hoodie", "skirt",
                     "apparel", "outfit", "wear", "clothing", "shoes", "sneakers", "heels", "bag", "handbag",
                     "watch", "jewelry", "necklace", "leggings", "bra"]),
    ("grwm", ["makeup", "lipstick", "serum", "skincare", "cream", "toner", "sunscreen", "foundation",
              "perfume", "fragrance", "shampoo", "hair"]),
    ("haul", ["bundle", "set of", "pack", "variety", "assorted", "wholesale"]),
    ("before-after", ["cleaning", "stain", "repair", "whitening", "slimming", "organizing", "transformation"]),
]


def suggest_style(text_blob):
    """Return {style_id, reason, runner_up} from product title/description text."""
    blob = " ".join(str(text_blob or "").lower().split())
    if not blob:
        return {"style_id": "unboxing", "reason": "No product text yet — unboxing is the safe default.", "runner_up": None}
    scores = {}
    for style_id, needles in _MATCHERS:
        score = 0
        hits = []
        for needle in needles:
            if needle in blob:
                score += 2 if len(needle) > 5 else 1
                hits.append(needle)
        if score:
            scores[style_id] = (score, hits)
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1][0], kv[0]))
    if not ranked:
        return {"style_id": "product-review",
                "reason": "No strong category signal — an honest hands-on review fits any product.",
                "runner_up": "unboxing"}
    best_id, (score, hits) = ranked[0]
    reason = "Matched %s signal%s (%s)." % (
        best_id.replace("-", " "),
        "s" if len(hits) > 1 else "",
        ", ".join(sorted(set(hits))[:3]),
    )
    return {"style_id": best_id, "reason": reason, "runner_up": ranked[1][0] if len(ranked) > 1 else None}


# ---------------------------------------------------------------------------
# Unified Vault skill (one skill, style parameter) — readable by every agent.
# ---------------------------------------------------------------------------
SKILL_SLUG = "ads-style-templates"


def _skill_markdown(styles):
    lines = [
        "---",
        "name: " + SKILL_SLUG,
        "description: >-",
        "  Unified Ads Style Templates skill. Gives any agent (Ads Studio, COSMOS",
        "  Ads division, CLI agents) the shared style parameter for affiliate",
        "  product videos: pick a style id, use its prompt as the video direction,",
        "  and read product context from the shared Affiliate Library.",
        "---",
        "",
        "# Ads Style Templates (unified skill)",
        "",
        "One style parameter shared by every agent. Product CATEGORY templates",
        "(COSMOS Ads) classify WHAT is being sold; a STYLE from this catalog",
        "decides HOW the video is shot. Both compose: category for targeting,",
        "style for direction.",
        "",
        "## How to use",
        "",
        "1. Read the product from the shared Affiliate Library",
        "   (`GET /api/studio/affiliate/library` — one store surfaced in Ads",
        "   Studio Step 2 and the COSMOS Ads division).",
        "2. Choose `style_id` from the catalog below (or the product's stored",
        "   `style_id`; `suggest_style` heuristics match category keywords).",
        "3. Use the style's `prompt` text as the video-direction block of the",
        "   generation prompt. Keep 9:16 vertical, no dialogue, no subtitles.",
        "4. Never auto-generate or auto-publish: style + prompt are suggestions",
        "   until the owner presses Generate.",
        "",
        "## API surface",
        "",
        "- `GET /api/studio/ads-styles` — full catalog (curated + trending + custom).",
        "- `GET /api/studio/ads-styles` → `styles[].prompt` — direction text.",
        "- `POST /api/studio/ads-styles/trend-scan` — live scan; `apply: true`",
        "  refreshes the `trending` style prompt from what is moving now.",
        "- `POST /api/studio/ads-styles` — add a custom style.",
        "- `PATCH /api/studio/ads-styles/<id>` — tune a style's prompt.",
        "- Affiliate Library: `GET/POST /api/studio/affiliate/library`,",
        "  `PATCH/DELETE /api/studio/affiliate/library/<id>`,",
        "  `POST /api/studio/affiliate/resolve` for paste-link resolution.",
        "",
        "## Style catalog",
        "",
    ]
    for style in styles:
        lines.append("### %s (`%s`)" % (style["name"], style["id"]))
        if style.get("summary"):
            lines.append(style["summary"])
        lines.append("")
        lines.append("- Platforms: %s" % (style.get("platform") or "—"))
        if style.get("best_for"):
            lines.append("- Best for: %s" % ", ".join(style["best_for"][:8]))
        lines.append("- Prompt: %s" % style.get("prompt", ""))
        lines.append("")
    lines.append("_Regenerated by backend.ads_styles.ensure_vault_skill() — edits to")
    lines.append("styles happen through the API so this file stays in sync._")
    return "\n".join(lines) + "\n"


def vault_skill_path():
    try:
        from . import skill_access
        return os.path.join(skill_access.VAULT_SKILLS_ROOT(), SKILL_SLUG, "SKILL.md")
    except Exception:
        return os.path.join(config.VAULT_DIR, "Skills", SKILL_SLUG, "SKILL.md")


def ensure_vault_skill():
    """Write/refresh the unified skill. Cheap no-op when already current."""
    styles = list_styles()
    marker = {"version": SCHEMA_VERSION, "styles": [s["id"] for s in styles],
              "hash": _styles_hash(styles)}
    target = vault_skill_path()
    try:
        with open(target, "r", encoding="utf-8") as handle:
            current = handle.read()
        if marker["hash"] in current:
            return target
    except (OSError, ValueError):
        pass
    os.makedirs(os.path.dirname(target), exist_ok=True)
    fd, tmp = None, None
    import tempfile
    directory = os.path.dirname(target)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".skill-", suffix=".md")
    try:
        import os as _os
        with _os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(_skill_markdown(styles))
        _os.replace(tmp, target)
    except Exception:
        try:
            if tmp:
                _os.remove(tmp)
        except OSError:
            pass
        return None
    return target


def _styles_hash(styles):
    import hashlib
    payload = json.dumps([[s["id"], s.get("prompt", "")] for s in styles], sort_keys=True)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def _iso_now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# Keep the Vault skill current whenever the catalog is read after a change.
_ensure_done = False


def _ensure_once():
    global _ensure_done
    if _ensure_done:
        return
    _ensure_done = True
    try:
        ensure_vault_skill()
    except Exception:
        pass
