"""Video Format Library — the shared, expandable catalog of ad video formats.

A Video Format describes WHAT shape the ad takes (mirror try-on, unboxing,
POV drive, problem/solution demo...). An Ads Style (backend.ads_styles)
references a format and adds the complete creative recipe on top: lighting,
story, hook, CTA, audio, duration, and the actual image/video generation
instructions.

Structure: 11 fixed categories -> formats -> optional subformats. The
defaults live in code; owner/agent additions and edits live in
``data/studio/video_formats.json`` as an additive overlay (atomic 0600
writes, honest errors — same conventions as ads_styles).

Nothing here performs generation. The library is plain data + lookups so
Ads Studio, COSMOS intelligences and agents can share one vocabulary.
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
FORMATS_FILE = os.path.join(DATA_DIR, "video_formats.json")

SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------
# Categories (fixed vocabulary — 11, per the creative-system spec)
# ---------------------------------------------------------------------------
CATEGORIES = [
    {"id": "fashion-appearance", "name": "Fashion & Appearance",
     "description": "Worn items presented on a body: apparel, shoes, bags, jewelry, watches, beauty looks.",
     "icon": "shirt"},
    {"id": "product-showcase", "name": "Product Showcase",
     "description": "The object is the star: hero shots, detail passes, 360 spins, staged reveals.",
     "icon": "package"},
    {"id": "ugc-influencer", "name": "UGC & Influencer",
     "description": "Creator-voice content: talking to camera, honest reactions, casual framing.",
     "icon": "user"},
    {"id": "pov-perspective", "name": "POV & Perspective",
     "description": "First-person camera: hands, dashboards, desks, mirrors — the viewer IS the user.",
     "icon": "eye"},
    {"id": "demo-educational", "name": "Demonstration & Educational",
     "description": "Show how it works, step by step: features, setup, usage, results.",
     "icon": "wrench"},
    {"id": "story-advertising", "name": "Storytelling & Advertising",
     "description": "Narrative spots: mini-stories, problem-solution arcs, emotional beats.",
     "icon": "film"},
    {"id": "transformation", "name": "Transformation",
     "description": "Before/after, makeover, glow-up, repair — visible change driven by the product.",
     "icon": "sparkles"},
    {"id": "cinematic-creative", "name": "Cinematic & Creative",
     "description": "High-production looks: cinematic lighting, macro artistry, stylized worlds.",
     "icon": "clapperboard"},
    {"id": "social-viral", "name": "Social & Viral",
     "description": "Trend-shaped, fast, meme-aware formats built for shares and remixes.",
     "icon": "trending-up"},
    {"id": "lifestyle", "name": "Lifestyle",
     "description": "The product inside real life: morning routines, homes, travel, work, family.",
     "icon": "home"},
    {"id": "specialized-commercial", "name": "Specialized Commercial",
     "description": "Sales-driven commercial structures: offers, bundles, live-shopping, catalogue spots.",
     "icon": "megaphone"},
]

_CATEGORY_IDS = {c["id"] for c in CATEGORIES}


def _fmt(fid, name, category_id, description, *, subformats=None, intended_for=None,
         visual_traits="", camera="", subject_movement="", scene_structure="",
         editing_pacing="", duration_hint="15-30s", aspect_ratio="9:16",
         platforms=None, image_compatible=True, video_compatible=True,
         example_instructions="", required_assets=None, subject_modes=None, tags=None):
    """Build one normalized format record."""
    subs = []
    for sub in subformats or []:
        if isinstance(sub, dict) and sub.get("id") and sub.get("name"):
            subs.append({
                "id": str(sub["id"]),
                "name": str(sub["name"]),
                "description": str(sub.get("description") or "")[:400],
            })
    return {
        "id": fid,
        "name": name,
        "category_id": category_id,
        "description": description,
        "subformats": subs,
        "intended_for": [str(v) for v in (intended_for or [])][:16],
        "visual_traits": visual_traits,
        "camera": camera,
        "subject_movement": subject_movement,
        "scene_structure": scene_structure,
        "editing_pacing": editing_pacing,
        "duration_hint": duration_hint,
        "aspect_ratio": aspect_ratio,
        "platforms": [str(v) for v in (platforms or ["tiktok", "reels", "shorts"])][:8],
        "image_compatible": bool(image_compatible),
        "video_compatible": bool(video_compatible),
        "example_instructions": example_instructions,
        "required_assets": [str(v) for v in (required_assets or [])][:8],
        "subject_modes": [m for m in (subject_modes or ["faceless", "character"]) if m in ("faceless", "character")],
        "tags": [str(v).lower() for v in (tags or [])][:20],
        "source": "curated",
    }


# ---------------------------------------------------------------------------
# Curated defaults. Compact on purpose — every field is overridable via the
# edit overlay, and new formats can be added at runtime.
# ---------------------------------------------------------------------------
DEFAULT_FORMATS = [
    # -- 1. Fashion & Appearance -------------------------------------------
    _fmt("mirror-selfie-showcase", "Mirror Selfie Showcase", "fashion-appearance",
         "Full-body try-on filmed through a mirror, phone-in-hand realism.",
         subformats=[
             {"id": "mirror-outfit-check", "name": "Mirror Outfit Check",
              "description": "Quick fit check beats: step in, turn, adjust, approve the look."},
             {"id": "mirror-try-on", "name": "Mirror Try-On",
              "description": "Garment goes on camera — unboxing-to-wearing inside the mirror frame."},
             {"id": "mirror-full-body", "name": "Full-Body Mirror Showcase",
              "description": "Head-to-toe reads with slow 360 turns and drape moments."},
             {"id": "mirror-pov", "name": "Mirror POV",
              "description": "Phone-raised first-person angle; the reflection leads the frame."},
             {"id": "mirror-product-demo", "name": "Mirror Product Demonstration",
              "description": "Accessory or garment feature demoed against the reflection."},
         ],
         intended_for=["womens apparel", "mens apparel", "shoes", "bags", "dresses", "jewelry", "watches"],
         visual_traits="Phone-filmed mirror realism, soft ring-light or daylight, wardrobe visible at frame edges.",
         camera="Handheld phone; slight sway; 3/4 and full-body framings; quick push-ins on detail.",
         subject_movement="Steps into frame, 360 turn, cinch/adjust gestures, outfit flips via jump cut.",
         scene_structure="Enter -> check reflection -> 2-3 pose beats -> feature detail -> approve look.",
         editing_pacing="On-beat cuts every 1.5-2.5s; optional speed ramp on the outfit flip.",
         duration_hint="12-25s", aspect_ratio="9:16",
         platforms=["tiktok", "reels", "shorts"],
         example_instructions="Mirror-shot try-on: model steps into a softly lit corner, checks the reflection, "
                              "slow 360, waist cinch, jump-cut outfit flip, closing full-body hold.",
         required_assets=["product image", "character sheet (for Character mode)"],
         tags=["mirror", "try-on", "ootd", "fit check", "outfit", "clothing"],
         ),
    _fmt("outfit-transition", "Outfit Transition", "fashion-appearance",
         "Snap transitions between styled looks of the same product family.",
         subformats=[
             {"id": "snap-dress", "name": "Snap Dress Change", "description": "Finger-snap or hand-swipe cuts between outfits."},
             {"id": "walk-transition", "name": "Walk-Through Transition", "description": "Model walks past a door/wall and re-emerges restyled."},
         ],
         intended_for=["apparel", "dresses", "co-ords", "streetwear"],
         visual_traits="Same location restyled; punchy jump cuts; consistent lighting per look.",
         camera="Locked-off or micro-handheld so transitions read cleanly.",
         subject_movement="Pose -> snap -> new outfit pose; walk-in/walk-out variants.",
         scene_structure="Look 1 -> transition -> Look 2 -> transition -> Look 3 -> hold on favorite.",
         editing_pacing="Beat-matched cuts; 0.5-1s per transition beat.",
         duration_hint="10-20s", aspect_ratio="9:16",
         image_compatible=True, video_compatible=True,
         required_assets=["product images per look"],
         tags=["transition", "outfit", "ootd", "grwm adjacent"],
         ),
    _fmt("beauty-routine", "Beauty Routine", "fashion-appearance",
         "Skincare/makeup application sequence with the product as the hero step.",
         subformats=[
             {"id": "grwm-classic", "name": "GRWM Classic", "description": "Get-ready-with-me narration-free routine beats."},
             {"id": "skin-prep", "name": "Skin Prep Focus", "description": "Close-up texture shots: drops, cream, pat, glow."},
         ],
         intended_for=["skincare", "beauty", "cosmetics", "haircare", "fragrance"],
         visual_traits="Bright bathroom/vanity light, dewy textures, macro skin detail.",
         camera="Mirror-angle + macro cutaways; slow push on application.",
         subject_movement="Ritual gestures: pump, dab, blend, pat, admire.",
         scene_structure="Prep -> product beat -> application macro -> finished-look reveal.",
         editing_pacing="Calm rhythm; speed-ramp only the routine middle.",
         duration_hint="15-30s", aspect_ratio="9:16",
         required_assets=["product image", "character sheet (optional)"],
         tags=["grwm", "skincare", "makeup", "routine", "beauty"],
         ),

    # -- 2. Product Showcase ------------------------------------------------
    _fmt("hero-reveal", "Hero Reveal", "product-showcase",
         "Staged product reveal: covered item, dramatic uncover, hero hold.",
         subformats=[
             {"id": "cloth-pull", "name": "Cloth Pull", "description": "Velvet cloth swept off the product."},
             {"id": "box-open", "name": "Box-Open Reveal", "description": "Lid lifts toward camera; product glows."},
         ],
         intended_for=["gadgets", "home", "collectibles", "premium goods"],
         visual_traits="Studio-clean backdrop, controlled key light, gentle haze or glow.",
         camera="Slow push-in on reveal; 15-25° orbit after uncover.",
         subject_movement="Hands-only (faceless-friendly) performing the uncover.",
         scene_structure="Mystery cover -> uncover -> 360/detail pass -> logo-hold end card.",
         editing_pacing="Slow, deliberate; cut only on reveal beats.",
         duration_hint="8-15s", aspect_ratio="9:16",
         example_instructions="Hands pull the cloth in one smooth sweep; light blooms as the product is revealed; "
                              "slow orbit shows every edge; end on a 2s hero hold.",
         required_assets=["product image"],
         subject_modes=["faceless", "character"],
         tags=["reveal", "hero", "premium", "studio"],
         ),
    _fmt("detail-macro-pass", "Detail Macro Pass", "product-showcase",
         "Extreme close-ups touring materials, stitching, ports, textures.",
         intended_for=["leather goods", "electronics", "jewelry", "tools", "fabrics"],
         visual_traits="Macro lens feel, rack focus, tactile textures, shallow depth.",
         camera="Slider moves across the surface; focus pulls between details.",
         subject_movement="None or hands-only rotation.",
         scene_structure="3-5 macro beats ordered by selling point -> wide hero end.",
         editing_pacing="Slow dissolves or match cuts on texture.",
         duration_hint="10-20s", aspect_ratio="9:16",
         required_assets=["high-resolution product images"],
         subject_modes=["faceless"],
         tags=["macro", "details", "texture", "closeup"],
         ),
    _fmt("spin-360", "360 Spin", "product-showcase",
         "Turntable-style full rotation on clean background.",
         intended_for=["gadgets", "sneakers", "bottles", "collectibles"],
         visual_traits="Seamless background, even product lighting, reflection floor optional.",
         camera="Fixed camera, product rotates (or camera orbits).",
         scene_structure="Entry angle -> full 360 -> settle on hero angle.",
         editing_pacing="Single continuous move; no cuts.",
         duration_hint="6-12s", aspect_ratio="1:1",
         platforms=["reels", "shorts", "marketplace"],
         required_assets=["product image(s)"],
         subject_modes=["faceless"],
         tags=["360", "spin", "turntable", "clean"],
         ),

    # -- 3. UGC & Influencer -------------------------------------------------
    _fmt("ugc-talking-review", "UGC Talking Review", "ugc-influencer",
         "Creator-to-camera honest review with product in hand.",
         subformats=[
             {"id": "first-impressions", "name": "First Impressions", "description": "Fresh-open reaction and verdict beats."},
             {"id": "honest-verdict", "name": "Honest Verdict", "description": "Pros/cons rhythm ending in a trusted recommendation."},
         ],
         intended_for=["gadgets", "beauty", "supplements", "home", "toys"],
         visual_traits="Bedroom/desk naturalism, ring light, casual wardrobe.",
         camera="Selfie-arm or tripod phone; talk-to-lens; cutaway inserts.",
         subject_movement="Talking head, hand gestures, product lifts to camera.",
         scene_structure="Hook line -> 2 feature demos with proof -> honest verdict -> CTA.",
         editing_pacing="Jump-cut tight; b-roll inserts every 2-3s.",
         duration_hint="20-45s", aspect_ratio="9:16",
         example_instructions="Seated creator holds the product up: 'okay, I did not expect this' hook, two tight "
                              "cutaway demos, honest verdict nod, point-down CTA.",
         required_assets=["product image", "character sheet (for Character mode)"],
         subject_modes=["faceless", "character"],
         tags=["ugc", "review", "talking head", "honest"],
         ),
    _fmt("voiceover-showcase", "Voiceover Showcase", "ugc-influencer",
         "B-roll led showcase with voiceover narration and text overlays.",
         intended_for=["any product with clear benefits"],
         visual_traits="Natural environments; clean text-overlay space.",
         camera="Mixed handheld b-roll; one stable hero shot.",
         subject_movement="Hands and product only; no presenter required.",
         scene_structure="Hook b-roll -> 3 benefit beats (VO + text) -> offer/CTA card.",
         editing_pacing="Cut on VO phrases; 2-3s per beat.",
         duration_hint="15-30s", aspect_ratio="9:16",
         subject_modes=["faceless", "character"],
         required_assets=["product image"],
         tags=["voiceover", "b-roll", "narration"],
         ),

    # -- 4. POV & Perspective -------------------------------------------------
    _fmt("car-pov", "Car POV", "pov-perspective",
         "Dashcam/passenger POV inside a car; product in cabin context.",
         subformats=[
             {"id": "dash-mount-demo", "name": "Dash Mount Demo", "description": "Mounting and using a car accessory mid-drive."},
             {"id": "golden-hour-drive", "name": "Golden Hour Drive", "description": "Ambient drive b-roll with product beauty moments."},
         ],
         intended_for=["automotive", "phone accessories", "audio", "car care"],
         visual_traits="Golden hour window light, dashboard textures, blurred road bokeh.",
         camera="Passenger-handheld or fixed dash angle; seatbelt-level framing.",
         subject_movement="Hand lifts product, rotates in light, seats it into mount.",
         scene_structure="Drive ambience -> product lift -> in-use beat -> detail close-up.",
         editing_pacing="Calm cuts on motion; 3-4s beats.",
         duration_hint="10-20s", aspect_ratio="9:16",
         required_assets=["product image"],
         subject_modes=["faceless", "character"],
         tags=["car", "pov", "driving", "dashcam", "mount"],
         ),
    _fmt("hands-pov", "Hands POV", "pov-perspective",
         "First-person hands using the product at a desk/table.",
         subformats=[
             {"id": "desk-task-pov", "name": "Desk Task POV", "description": "Working hands: unbox, connect, use, result."},
             {"id": "kitchen-pov", "name": "Kitchen POV", "description": "Cook/prep first-person with the product in task."},
         ],
         intended_for=["electronics", "kitchen", "tools", "office", "crafts"],
         visual_traits="Over-the-shoulder honesty; task lighting; realistic workspace.",
         camera="Head-mounted/tablet POV angles; slight natural shake.",
         subject_movement="Purposeful hands; product enters/exits frame naturally.",
         scene_structure="Task setup -> product use -> result reveal.",
         editing_pacing="Continuous takes preferred; cut only on task completion.",
         duration_hint="10-25s", aspect_ratio="9:16",
         subject_modes=["faceless"],
         tags=["pov", "hands", "task", "first person"],
         ),

    # -- 5. Demonstration & Educational --------------------------------------
    _fmt("step-by-step-demo", "Step-by-Step Demo", "demo-educational",
         "Numbered steps showing setup or usage to a real result.",
         subformats=[
             {"id": "setup-guide", "name": "Setup Guide", "description": "Unbox-to-installed in 3-4 numbered steps."},
             {"id": "usage-tutorial", "name": "Usage Tutorial", "description": "How to use it well: settings, techniques, tips."},
         ],
         intended_for=["electronics", "appliances", "DIY", "beauty devices", "fitness gear"],
         visual_traits="Clean workspace; numbered text overlays; consistent top light.",
         camera="Static tripod + top-down insert for small steps.",
         subject_movement="Hands perform each step; brief pause on numbered cards.",
         scene_structure="Step 1..N -> finished result -> where-to-buy CTA.",
         editing_pacing="Even 3-5s per step; text holds readable.",
         duration_hint="20-45s", aspect_ratio="9:16",
         required_assets=["product image", "step list from product info"],
         subject_modes=["faceless", "character"],
         tags=["tutorial", "steps", "how to", "setup"],
         ),
    _fmt("problem-solution", "Problem & Solution", "demo-educational",
         "Open on the frustration, demonstrate the fix, show the relief.",
         intended_for=["cleaning", "organization", "health", "car care", "pet"],
         visual_traits="Honest messy 'before' vs clean 'after'; same framing both sides.",
         camera="Fixed angle for the match cut; insert close-up of the fix working.",
         subject_movement="Struggle gestures -> product use -> satisfied finish.",
         scene_structure="Problem (1-2s) -> product enters -> fix montage -> relief + CTA.",
         editing_pacing="Hard cut on the match; upbeat after the fix.",
         duration_hint="12-25s", aspect_ratio="9:16",
         subject_modes=["faceless", "character"],
         tags=["problem", "solution", "fix", "pain point"],
         ),

    # -- 6. Storytelling & Advertising ----------------------------------------
    _fmt("mini-story-spot", "Mini Story Spot", "story-advertising",
         "A 3-beat narrative where the product enables the payoff.",
         intended_for=["gifts", "family", "pets", "food", "apparel"],
         visual_traits="Warm graded scenes; expressive moments; product naturally placed.",
         camera="Shot-reverse-shot simplicity; one emotive close-up.",
         subject_movement="Acted beats: want -> obstacle -> product -> joy.",
         scene_structure="Setup -> tension -> product enters -> payoff -> logo/CTA.",
         editing_pacing="Story rhythm; hold the payoff 1.5s.",
         duration_hint="20-40s", aspect_ratio="9:16",
         subject_modes=["character"],
         required_assets=["product image", "character sheet"],
         tags=["story", "narrative", "emotional", "spot"],
         ),
    _fmt("vignette-montage", "Vignette Montage", "story-advertising",
         "Wordless montage of life moments tied together by the product.",
         intended_for=["lifestyle brands", "apparel", "home", "travel"],
         visual_traits="Golden light, lived-in spaces, candid framing.",
         camera="Handheld vignettes; match cuts between moments.",
         subject_movement="Everyday gestures; product woven through scenes.",
         scene_structure="3-4 vignettes -> unifying product shot -> CTA.",
         editing_pacing="Music-driven; 1.5-2.5s vignettes.",
         duration_hint="15-30s", aspect_ratio="9:16",
         subject_modes=["faceless", "character"],
         tags=["montage", "vignette", "moments"],
         ),

    # -- 7. Transformation ------------------------------------------------------
    _fmt("before-after-wipe", "Before/After Wipe", "transformation",
         "Split or wipe transition from problem state to solved state.",
         intended_for=["cleaning", "skincare", "fitness", "repair", "organization"],
         visual_traits="Identical framing before/after; satisfying end-state shine.",
         camera="Locked-off before and after; macro on the working moment.",
         subject_movement="Product does the work in one continuous take.",
         scene_structure="Honest before (1s) -> product works -> vertical wipe -> after hold.",
         editing_pacing="One hard transition; hold the after 2s.",
         duration_hint="10-20s", aspect_ratio="9:16",
         subject_modes=["faceless", "character"],
         tags=["before after", "wipe", "transform", "makeover"],
         ),
    _fmt("glow-up-sequence", "Glow-Up Sequence", "transformation",
         "Progressive reveals (weeks/days/steps) culminating in the final look.",
         intended_for=["skincare", "fitness", "haircare", "apparel styling"],
         visual_traits="Consistent light/angle per checkpoint so change reads honestly.",
         camera="Fixed checkpoint framing; quick zoom on the finale.",
         subject_movement="Checkpoint poses; hair/outfit/skin state changes.",
         scene_structure="Day 1 -> checkpoints -> final reveal -> CTA.",
         editing_pacing="Speed-ramped checkpoint cuts.",
         duration_hint="12-25s", aspect_ratio="9:16",
         subject_modes=["character"],
         tags=["glow up", "progress", "journey"],
         ),

    # -- 8. Cinematic & Creative -------------------------------------------------
    _fmt("cinematic-product-film", "Cinematic Product Film", "cinematic-creative",
         "High-production look: graded imagery, dramatic light, slow reveals.",
         intended_for=["premium goods", "audio", "watches", "perfume", "tech"],
         visual_traits="Low-key dramatic lighting, atmospheric haze, rich color grade.",
         camera="Slow dolly/orbit; anamorphic-style framing; macro accents.",
         subject_movement="Minimal; light and product do the acting.",
         scene_structure="Atmosphere tease -> build -> product reveal -> signature end frame.",
         editing_pacing="Long deliberate takes; music swell at reveal.",
         duration_hint="15-30s", aspect_ratio="9:16",
         platforms=["tiktok", "reels", "shorts", "meta_ads"],
         subject_modes=["faceless"],
         required_assets=["high-resolution product images"],
         tags=["cinematic", "premium", "film", "dramatic"],
         ),
    _fmt("surreal-concept", "Surreal Concept", "cinematic-creative",
         "Imaginative metaphor world built around the product's promise.",
         intended_for=["distinctive brands", "tech", "beauty", "beverage"],
         visual_traits="Stylized sets, impossible scales, dreamlike physics.",
         camera="Creative transitions; forced perspective; match cuts.",
         subject_movement="Choreographed to the metaphor.",
         scene_structure="Metaphor world -> product as hero object -> payoff line/CTA.",
         editing_pacing="Seamless transition chain.",
         duration_hint="12-25s", aspect_ratio="9:16",
         subject_modes=["faceless", "character"],
         tags=["surreal", "concept", "metaphor", "creative"],
         ),

    # -- 9. Social & Viral ---------------------------------------------------------
    _fmt("trend-remix", "Trend Remix", "social-viral",
         "Rides a current audio/meme template with the product as the punchline.",
         subformats=[
             {"id": "audio-sync", "name": "Audio Sync", "description": "Product beats land on trending audio hits."},
             {"id": "meme-format", "name": "Meme Format", "description": "Recognizable meme structure, product twist."},
         ],
         intended_for=["impulse buys", "gadgets", "beauty", "snacks", "toys"],
         visual_traits="Native platform feel; lo-fi acceptable; text-first hooks.",
         camera="Selfie/handheld; quick zooms; on-trend framing.",
         subject_movement="Template-driven beats; expressive reactions.",
         scene_structure="Hook (0-1s) -> template beats -> product payoff -> loopable end.",
         editing_pacing="Fast; cut on audio transients; loop-friendly.",
         duration_hint="7-15s", aspect_ratio="9:16",
         subject_modes=["faceless", "character"],
         tags=["trend", "viral", "meme", "audio"],
         ),
    _fmt("satisfying-loop", "Satisfying Loop", "social-viral",
         "ASMR-adjacent perfect-repeat action (pour, click, peel, snap).",
         intended_for=["kitchen", "stationery", "toys", "beauty tools", "storage"],
         visual_traits="Macro cleanliness; crisp sound design; seamless loop point.",
         camera="Fixed macro; one slow move max.",
         subject_movement="Single repeated satisfying action.",
         scene_structure="Action -> perfect reset -> loop.",
         editing_pacing="None visible — the loop is the edit.",
         duration_hint="6-12s", aspect_ratio="9:16",
         subject_modes=["faceless"],
         tags=["asmr", "loop", "satisfying", "oddly"],
         ),

    # -- 10. Lifestyle ---------------------------------------------------------------
    _fmt("day-in-life", "Day in the Life", "lifestyle",
         "Routine vlog beats where the product earns its slot.",
         intended_for=["home", "wellness", "coffee", "productivity", "baby"],
         visual_traits="Sunrise-to-evening light arc; cozy realistic spaces.",
         camera="Casual handheld b-roll; time-stamped overlays optional.",
         subject_movement="Routine actions; product used naturally in flow.",
         scene_structure="Morning -> midday -> evening slots; product in 2+ slots.",
         editing_pacing="Gentle cuts; ambient audio bed.",
         duration_hint="20-40s", aspect_ratio="9:16",
         subject_modes=["faceless", "character"],
         tags=["routine", "day in life", "vlog", "lifestyle"],
         ),
    _fmt("home-tour-feature", "Home Tour Feature", "lifestyle",
         "Room-to-room tour; the product upgrades one featured corner.",
         intended_for=["furniture", "home", "organization", "lighting"],
         visual_traits="Bright airy interiors; before-corner vs after-corner.",
         camera="Walking POV glide; settle on the featured corner.",
         subject_movement="Tour gestures; reveal gestures at the feature.",
         scene_structure="Tour beats -> feature corner reveal -> lifestyle use -> CTA.",
         editing_pacing="Walking-paced cuts.",
         duration_hint="15-30s", aspect_ratio="9:16",
         subject_modes=["faceless", "character"],
         tags=["home", "tour", "interior", "room"],
         ),

    # -- 11. Specialized Commercial -----------------------------------------------------
    _fmt("offer-spot", "Offer Spot", "specialized-commercial",
         "Price/offer-led commercial: value stack, urgency, coupon CTA.",
         subformats=[
             {"id": "flash-sale", "name": "Flash Sale", "description": "Countdown urgency and price flash cards."},
             {"id": "value-stack", "name": "Value Stack", "description": "What-you-get stack with prices struck through."},
         ],
         intended_for=["budget finds", "bundles", "sale events", "marketplace"],
         visual_traits="Bold text cards, price badges, brand-color flashes.",
         camera="Product cards + energetic push-ins.",
         subject_movement="Hands stage the stack; price cards animate.",
         scene_structure="Hook -> stack beats -> price reveal -> urgency -> CTA.",
         editing_pacing="Punchy; every beat lands on audio hit.",
         duration_hint="10-20s", aspect_ratio="9:16",
         subject_modes=["faceless"],
         required_assets=["product image", "price info (real, not fabricated)"],
         tags=["offer", "sale", "price", "coupon", "deal"],
         ),
    _fmt("catalogue-spotlight", "Catalogue Spotlight", "specialized-commercial",
         "Multi-product line spot: one brand, several items, quick spotlight beats.",
         intended_for=["stores", "multi-item sellers", "seasonal collections"],
         visual_traits="Consistent backdrop per item; category label cards.",
         camera="Uniform framing per item; seamless swap transitions.",
         subject_movement="Hands re-dress the set between items.",
         scene_structure="Intro -> item spotlights (2s each) -> best-seller emphasis -> CTA.",
         editing_pacing="Metronomic 2s beats.",
         duration_hint="15-30s", aspect_ratio="9:16",
         subject_modes=["faceless"],
         tags=["catalog", "multi product", "lineup", "store"],
         ),
]

_DEFAULT_IDS = {f["id"] for f in DEFAULT_FORMATS}

_lock = threading.RLock()


class FormatError(Exception):
    def __init__(self, message, code="format_error", status=400):
        super().__init__(message)
        self.code = code
        self.status = status


# ---------------------------------------------------------------------------
# Store overlay: {"version": 1, "edits": {id: patch}, "custom": [format...]}
# ---------------------------------------------------------------------------
def _read_store():
    try:
        with open(FORMATS_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) and data.get("version") == SCHEMA_VERSION else {}
    except (OSError, ValueError):
        return {}


def _write_store(data):
    os.makedirs(DATA_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".video-formats-", suffix=".json")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, FORMATS_FILE)
        os.chmod(FORMATS_FILE, 0o600)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


_EDITABLE_FIELDS = (
    "name", "description", "subformats", "intended_for", "visual_traits", "camera",
    "subject_movement", "scene_structure", "editing_pacing", "duration_hint",
    "aspect_ratio", "platforms", "image_compatible", "video_compatible",
    "example_instructions", "required_assets", "subject_modes", "tags",
)


def _iso_now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def list_categories():
    """The fixed 11 categories, each with a live count of formats."""
    formats = list_formats()
    counts = {}
    for fmt in formats:
        counts[fmt["category_id"]] = counts.get(fmt["category_id"], 0) + 1
    out = []
    for cat in CATEGORIES:
        entry = dict(cat)
        entry["format_count"] = counts.get(cat["id"], 0)
        out.append(entry)
    return out


def list_formats(category_id=None, query=None, enabled_only=True):
    """Full catalog: curated defaults + edit overlay + custom additions."""
    with _lock:
        store = _read_store()
    edits = store.get("edits") or {}
    custom = store.get("custom") or []
    disabled = set(store.get("disabled") or [])
    formats = []
    for fmt in DEFAULT_FORMATS:
        merged = copy.deepcopy(fmt)
        patch = edits.get(fmt["id"])
        if isinstance(patch, dict):
            for key in _EDITABLE_FIELDS:
                if key in patch and patch[key] is not None:
                    merged[key] = copy.deepcopy(patch[key])
        formats.append(merged)
    for fmt in custom:
        if isinstance(fmt, dict) and fmt.get("id"):
            formats.append(copy.deepcopy(fmt))
    needle = str(query or "").strip().lower()
    if needle:
        def _matches(item):
            haystack = " ".join([
                item.get("name", ""), item.get("description", ""), " ".join(item.get("tags") or []),
                " ".join(item.get("intended_for") or []),
                " ".join(s.get("name", "") for s in item.get("subformats") or []),
            ]).lower()
            return needle in haystack
        formats = [f for f in formats if _matches(f)]
    if category_id:
        formats = [f for f in formats if f.get("category_id") == category_id]
    if enabled_only:
        formats = [f for f in formats if f["id"] not in disabled]
    return formats


def get_format(format_id):
    for fmt in list_formats(enabled_only=False):
        if fmt["id"] == str(format_id or ""):
            return fmt
    raise FormatError("Unknown video format: %s" % format_id, "format_not_found", 404)


def suggest_formats(text_blob, limit=3):
    """Rank formats against product/category text. Deterministic, no network."""
    blob = " ".join(str(text_blob or "").lower().split())
    if not blob:
        return []
    scored = []
    for fmt in list_formats():
        score = 0
        hits = []
        for needle in [fmt.get("name", "").lower()] + list(fmt.get("tags") or []) + list(fmt.get("intended_for") or []):
            needle = needle.strip().lower()
            if needle and needle in blob:
                score += 3 if len(needle) > 6 else 1
                hits.append(needle)
        for sub in fmt.get("subformats") or []:
            name = str(sub.get("name", "")).lower()
            if name and name in blob:
                score += 2
        if score:
            scored.append((score, fmt["id"], hits))
    scored.sort(key=lambda item: (-item[0], item[1]))
    out = []
    for score, fmt_id, hits in scored[:limit]:
        out.append({"format_id": fmt_id, "score": score, "matched": sorted(set(hits))[:4]})
    return out


def update_format(format_id, patch):
    """Edit a default (stored as overlay) or a custom format."""
    if not isinstance(patch, dict):
        raise FormatError("patch must be an object", "invalid_patch")
    with _lock:
        store = _read_store()
        custom = store.get("custom") or []
        for index, fmt in enumerate(custom):
            if fmt.get("id") == str(format_id or ""):
                for key in _EDITABLE_FIELDS:
                    if key in patch and patch[key] is not None:
                        custom[index][key] = copy.deepcopy(patch[key])
                custom[index]["updated_iso"] = _iso_now()
                store["custom"] = custom
                store["version"] = SCHEMA_VERSION
                store["updated_iso"] = _iso_now()
                _write_store(store)
                return copy.deepcopy(custom[index])
        if str(format_id or "") not in _DEFAULT_IDS:
            raise FormatError("Unknown video format: %s" % format_id, "format_not_found", 404)
        edits = store.get("edits") or {}
        entry = edits.get(format_id) or {}
        for key in _EDITABLE_FIELDS:
            if key in patch and patch[key] is not None:
                entry[key] = copy.deepcopy(patch[key])
        edits[format_id] = entry
        store["edits"] = edits
        store["version"] = SCHEMA_VERSION
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return get_format(format_id)


def add_format(payload):
    """Add a custom format (owner-defined or agent-generated)."""
    if not isinstance(payload, dict):
        raise FormatError("A format payload is required.", "invalid_payload")
    name = str(payload.get("name") or "").strip()
    if not name:
        raise FormatError("A format name is required.", "name_required")
    category_id = str(payload.get("category_id") or "").strip()
    if category_id not in _CATEGORY_IDS:
        raise FormatError(
            "category_id must be one of: %s" % ", ".join(sorted(_CATEGORY_IDS)),
            "invalid_category",
        )
    base = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")[:48] or "format"
    existing = {f["id"] for f in list_formats(enabled_only=False)}
    format_id, counter = base, 2
    while format_id in existing:
        format_id = "%s-%d" % (base, counter)
        counter += 1
    fmt = _fmt(
        format_id, name, category_id,
        str(payload.get("description") or "").strip()[:800],
        subformats=payload.get("subformats"),
        intended_for=payload.get("intended_for"),
        visual_traits=str(payload.get("visual_traits") or "")[:600],
        camera=str(payload.get("camera") or "")[:600],
        subject_movement=str(payload.get("subject_movement") or "")[:600],
        scene_structure=str(payload.get("scene_structure") or "")[:600],
        editing_pacing=str(payload.get("editing_pacing") or "")[:400],
        duration_hint=str(payload.get("duration_hint") or "15-30s")[:40],
        aspect_ratio=str(payload.get("aspect_ratio") or "9:16")[:10],
        platforms=payload.get("platforms"),
        image_compatible=payload.get("image_compatible", True),
        video_compatible=payload.get("video_compatible", True),
        example_instructions=str(payload.get("example_instructions") or "")[:2000],
        required_assets=payload.get("required_assets"),
        subject_modes=payload.get("subject_modes"),
        tags=payload.get("tags"),
    )
    fmt["source"] = "custom"
    fmt["created_iso"] = _iso_now()
    with _lock:
        store = _read_store()
        custom = store.get("custom") or []
        custom.append(fmt)
        store["custom"] = custom
        store["version"] = SCHEMA_VERSION
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return copy.deepcopy(fmt)


def remove_format(format_id):
    """Remove a CUSTOM format. Curated defaults can only be disabled."""
    with _lock:
        store = _read_store()
        custom = store.get("custom") or []
        kept = [f for f in custom if f.get("id") != str(format_id or "")]
        if len(kept) == len(custom):
            raise FormatError(
                "Only custom formats can be removed. Curated formats can be disabled.",
                "format_not_removable", 404,
            )
        store["custom"] = kept
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return True


def set_enabled(format_id, enabled):
    """Enable/disable any format (disabled curated formats stay in the catalog)."""
    with _lock:
        store = _read_store()
        disabled = set(store.get("disabled") or [])
        if enabled:
            disabled.discard(str(format_id or ""))
        else:
            if str(format_id or "") not in {f["id"] for f in list_formats(enabled_only=False)}:
                raise FormatError("Unknown video format: %s" % format_id, "format_not_found", 404)
            disabled.add(str(format_id))
        store["disabled"] = sorted(disabled)
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return {"id": str(format_id), "enabled": bool(enabled)}
