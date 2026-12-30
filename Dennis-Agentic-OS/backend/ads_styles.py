"""Ads Styles — complete creative-direction presets for Ads Studio and COSMOS.

An Ads Style is a full creative recipe: video format + visual aesthetic +
camera/subject/scene/lighting/editing direction + story/hook/CTA + audio +
image-generation instructions + video-production instructions + duration,
aspect ratio, platform fit, and Subject-Mode compatibility (Faceless vs
Character Sheet). Agents and the UI can therefore produce an actionable
creative direction without the user hand-combining twenty parameters.

Relationship to other catalogs:
* ``backend.video_formats`` — the WHAT (format library, 11 categories).
  A style references a ``format_id`` (+ optional ``subformat_id``).
* COSMOS Ads templates (``backend.cosmos_config``) stay product-CATEGORY
  classifiers; styles decide HOW the creative is shot. Both compose.

Back-compat: the original 8 curated styles keep their ids and their legacy
``prompt`` field (kept in sync with ``video_instructions``). The public API
used by ``studio_affiliate`` (``list_styles``/``get_style``/``style_text``/
``update_style``/``add_style``/``remove_style``/``suggest_style``) is
preserved. Owner edits live in ``data/studio/ads_styles.json`` as an additive
overlay (atomic 0600 writes). The catalog is published as ONE Vault skill
(``ads-style-templates``) so every agent reads the same parameter contract.
"""

from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import threading

from . import config
from . import video_formats

DATA_DIR = os.path.join(config.DATA_DIR, "studio")
STYLES_FILE = os.path.join(DATA_DIR, "ads_styles.json")

SCHEMA_VERSION = 1

SUBJECT_MODES = ("faceless", "character")

# ---------------------------------------------------------------------------
# Curated default styles — complete recipes. `prompt` (legacy) mirrors
# `video_instructions` so old consumers keep working unchanged.
# ---------------------------------------------------------------------------
DEFAULT_STYLES = [
    {
        "id": "zack-d-3d-animation",
        "name": "Zack D. Films 3D Animation",
        "group": "Proven styles",
        "summary": "Stylized 3D animated product story — clean cutaway, physics-driven motion, ultra-tight hook. The default animation style; the video model stays switchable.",
        "platform": "TikTok, Reels, Shorts",
        "source": "curated",
        "default": True,
        "best_for": ["gadgets", "electronics", "beauty", "skincare", "grooming",
                     "home", "kitchen", "tools", "toys", "any product needing a visual 'how it works' story"],
        "keywords": ["animation", "3d", "explainer", "cutaway", "physics", "stylized",
                     "how it works", "zack d", "what happens if"],
        "format_id": "hero-reveal",
        "subformat_id": "product-story",
        "visual_aesthetic": (
            "Clean stylized 3D render world: soft studio backdrop, matte PBR materials, "
            "subtle depth of field, candy-clean color grade, no photorealism attempt."
        ),
        "presentation_style": (
            "Third-person product story: the product is the protagonist — cutaways, "
            "exploded views and one physics moment; presenter optional (faceless-safe)."
        ),
        "camera_direction": (
            "One deliberate camera move per beat: slow push-in on the hook, orbital "
            "move around the product, macro pass on the detail, settle on the payoff. "
            "No handheld shake — every move motivated."
        ),
        "subject_direction": (
            "Beat 1 hook: the product enters frame with its boldest feature visible. "
            "Beat 2: cutaway/exploded view showing what makes it work. "
            "Beat 3: the satisfying physics moment (snap, click, pour, glow). "
            "Beat 4: final hero pose, product centered, logo-clean."
        ),
        "scene_design": "Infinite soft-gradient studio backdrop; one accent prop max; room for text overlays.",
        "lighting": "Three-point studio with a strong key and cool rim; soft contact shadows under the product.",
        "editing_direction": "Cuts on motion, every 1.5-2.5s; no dead frames; final hero hold 1-1.5s.",
        "story_structure": "Hook (what is it?) -> cutaway (how it works) -> physics moment (why it feels good) -> hero payoff.",
        "hook": "Open on the product mid-action with its most surprising feature already visible — first frame is the thumbnail.",
        "product_presentation": (
            "Product geometry, color, material and proportions copied exactly from the "
            "supplied images; exploded/cutaway views invent no internal parts that the "
            "images cannot support."
        ),
        "cta": "End card: product hero + 'linked below' pin.",
        "audio_direction": "Punchy whoosh + soft impacts on transitions; no dialogue needed.",
        "image_instructions": (
            "Stylized 3D render of the product on a soft studio backdrop: matte PBR "
            "materials, three-point lighting with cool rim, subtle depth of field, "
            "candy-clean color grade. Product shape, color and proportions exactly as "
            "the supplied reference images."
        ),
        "video_instructions": (
            "Stylized 3D animated product story, 9:16 vertical: slow push-in onto the "
            "product as its boldest feature is already in view (hook), a clean cutaway "
            "or exploded beat showing how it works (only parts the reference images "
            "support), one satisfying physics moment (snap/click/pour), then a centered "
            "hero payoff. Smooth motivated camera moves, cuts on motion, no text "
            "subtitles, no dialogue."
        ),
        "duration_hint": "10-20s",
        "aspect_ratio": "9:16",
        "platforms": ["tiktok", "reels", "shorts"],
        "subject_modes": ["faceless", "character"],
        "required_references": ["product image"],
        "prompt": (
            "Stylized 3D animated product story in a soft studio world: slow push-in "
            "onto the product with its boldest feature visible, a clean cutaway beat "
            "showing how it works, one satisfying physics moment, then a centered hero "
            "payoff. Matte PBR materials, three-point lighting, candy-clean grade, 9:16 "
            "vertical, no dialogue."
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
        "format_id": "mirror-selfie-showcase",
        "subformat_id": "mirror-outfit-check",
        "visual_aesthetic": "Phone-filmed mirror realism, warm ring-light glow, lived-in bedroom corner.",
        "presentation_style": "Confident try-on presenter; fit and drape always readable.",
        "camera_direction": "Handheld phone through the mirror; 3/4 and full-body framings; quick push-ins on detail.",
        "subject_direction": "Steps into frame, checks reflection, slow 360, cinches waist, outfit-flip jump cut.",
        "scene_design": "Softly lit bedroom corner; wardrobe edge visible; clean floor line.",
        "lighting": "Ring light key at mirror height plus warm practical fill; no harsh shadows on the garment.",
        "editing_direction": "On-beat cuts every 1.5-2.5s; jump-cut transition on the outfit flip; hold final look 1.5s.",
        "story_structure": "Enter -> check reflection -> 2 pose beats -> feature detail -> approve look.",
        "hook": "Open mid-turn already in the outfit: 'wait for the flip' energy in the first second.",
        "product_presentation": "Garment fit shown full-body, then one macro beat on fabric/label.",
        "cta": "Point to the on-screen price tag: 'it's linked below'.",
        "audio_direction": "Trending upbeat track; cloth rustle kept; no dialogue.",
        "image_instructions": (
            "Full-body mirror-photo of the outfit on the character: phone-in-hand framing, warm ring-light glow, "
            "garment drape and fit perfectly readable, bedroom corner background softly blurred. Preserve the "
            "product's exact color, print, cut and proportions from the reference."
        ),
        "video_instructions": (
            "Vertical mirror-shot try-on: the model steps into frame checking their reflection, does a slow 360 turn, "
            "cinches the waist, then a jump-cut outfit flip into a second pose with the garment's drape and fit "
            "clearly readable. Phone-filmed realism with slight handheld sway, warm ring-light glow, 9:16."
        ),
        "duration_hint": "12-25s",
        "aspect_ratio": "9:16",
        "platforms": ["tiktok", "reels", "shorts"],
        "subject_modes": ["faceless", "character"],
        "required_references": ["product image", "character sheet (Character mode)"],
        "prompt": (
            "Vertical mirror-shot try-on in a softly lit bedroom corner. The model steps into frame checking "
            "their reflection, does a slow 360 turn, cinches the waist, then a quick outfit flip transition — "
            "jump cut into a second pose with the garment's drape and fit clearly readable. "
            "Phone-filmed realism with slight handheld sway, warm ring-light glow, 9:16 vertical, no dialogue, no subtitles."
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
        "format_id": "hero-reveal",
        "subformat_id": "box-open",
        "visual_aesthetic": "Top-down macro on a clean matte desk; crisp protective-film textures.",
        "presentation_style": "Faceless hands-only ASMR-adjacent presentation.",
        "camera_direction": "Locked top-down macro; one slow push-in on the reveal; 15° orbit for the detail pass.",
        "subject_direction": "Manicured hands slide the package in, tap twice, slice the tape, lift the lid toward camera.",
        "scene_design": "Clean matte desk, one neutral prop, uncluttered negative space for text overlays.",
        "lighting": "Soft key at 45° plus gentle fill; specular highlights on film edges.",
        "editing_direction": "Cut only on action beats; slow push during the peel; 2s hero hold at the end.",
        "story_structure": "Sealed package -> tape slice -> lid lift -> peel -> first-use moment.",
        "hook": "Start on the sealed box with the knife already at the tape — motion before attention fades.",
        "product_presentation": "Product centered from first reveal; film peel in one satisfying pull.",
        "cta": "End card: product + price/offer text, 'linked below'.",
        "audio_direction": "Crisp paper/plastic crinkle; soft room tone; subtle music bed.",
        "image_instructions": (
            "Top-down hero photo of the product just unboxed on a clean matte desk, lid ajar, protective film half "
            "peeled, soft key light with crisp specular highlights. Preserve the product's exact shape, color, "
            "materials, logos and port/button layout from the reference."
        ),
        "video_instructions": (
            "Top-down macro unboxing on a clean matte desk. Manicured hands slide a sealed package into frame, "
            "tap it twice, slice the tape in one motion, and lift the lid toward camera; slow push-in on the "
            "product as protective film peels away in a single satisfying pull. Crisp crinkle sounds, soft key "
            "light, 9:16 vertical."
        ),
        "duration_hint": "10-20s",
        "aspect_ratio": "9:16",
        "platforms": ["tiktok", "reels", "shorts"],
        "subject_modes": ["faceless", "character"],
        "required_references": ["product image"],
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
        "platform": "TikTok, YouTube Shorts",
        "source": "curated",
        "best_for": ["gadgets", "home", "kitchen", "beauty", "health", "tools"],
        "keywords": ["review", "demo", "honest", "test", "hands-on", "feature"],
        "format_id": "ugc-talking-review",
        "subformat_id": "honest-verdict",
        "visual_aesthetic": "UGC naturalism: warm desk setup, ring light, casual framing.",
        "presentation_style": "Presenter-led, honest verdict energy; products held to camera.",
        "camera_direction": "Selfie/tripod phone, talk-to-lens; tight cutaway close-ups per feature.",
        "subject_direction": "Presenter demonstrates the two key features, taps text-space above the product, confident nod.",
        "scene_design": "Desk setup with one plant and one book; product always center frame.",
        "lighting": "Natural window key plus ring fill; soft shadows.",
        "editing_direction": "Jump-cut tight; b-roll insert per feature; verdict beat held 1.5s.",
        "story_structure": "Hook -> feature 1 demo -> feature 2 demo -> honest verdict -> CTA.",
        "hook": "Open on the claim being tested: 'I used this for a week — here's the truth'.",
        "product_presentation": "Hands-on from the first frame; every claim backed by a visible demo.",
        "cta": "Verdict nod + 'check the link before it sells out'.",
        "audio_direction": "Voiceover or talking head; light music under; product sound kept.",
        "image_instructions": (
            "UGC-style photo of the presenter seated at a warm desk holding the product to camera, ring-light glow, "
            "shallow depth of field. Preserve the product's exact identity from the reference and the character's "
            "established visual identity from the character sheet."
        ),
        "video_instructions": (
            "UGC-style seated review at a warm desk setup. The presenter holds the product to camera, demonstrates "
            "its two key features with tight cutaway close-ups, taps the text-space above it, and ends on a "
            "confident nod with the product placed center frame. Natural window light, shallow depth of field, 9:16."
        ),
        "duration_hint": "20-40s",
        "aspect_ratio": "9:16",
        "platforms": ["tiktok", "shorts", "reels"],
        "subject_modes": ["faceless", "character"],
        "required_references": ["product image", "character sheet (for presenter)"],
        "prompt": (
            "Ugc-style seated review at a warm desk setup. The presenter holds the product to camera, "
            "demonstrates its two key features with tight cutaway close-ups, taps the text-space above it, "
            "and ends on a confident nod with the product placed center frame. Natural window light, "
            "shallow depth of field, 9:16 vertical, no dialogue, no subtitles."
        ),
    },
    {
        "id": "car-pov",
        "name": "Car POV",
        "group": "Proven styles",
        "summary": "Dashcam / passenger POV inside a car; product shown in the cabin or during a drive.",
        "platform": "TikTok, Reels, Shorts",
        "source": "curated",
        "best_for": ["automotive", "gadgets", "phone accessories", "audio", "mens apparel", "unisex accessories"],
        "keywords": ["car", "driving", "dashcam", "pov", "steering", "road trip", "interior"],
        "format_id": "car-pov",
        "subformat_id": "golden-hour-drive",
        "visual_aesthetic": "Golden-hour cabin light, dashboard textures, blurred road bokeh.",
        "presentation_style": "Calm first-person presentation; hands and product only.",
        "camera_direction": "Passenger-handheld; seatbelt-level framing; window light on the product.",
        "subject_direction": "Hand lifts the product into frame, rotates it slowly in window light, buckles it into the seat.",
        "scene_design": "Clean dashboard, visible windshield view, no clutter in the footwell.",
        "lighting": "Golden-hour window key; soft interior fill; no blown windshield highlights.",
        "editing_direction": "Cuts on motion; 3-4s beats; closing close-up against the blurred windshield.",
        "story_structure": "Drive ambience -> product lift -> in-use beat -> detail close-up.",
        "hook": "Open mid-drive with the product already glinting in the window light.",
        "product_presentation": "Product in real cabin context; one macro on its key surface.",
        "cta": "End card over the road shot: 'get yours — link below'.",
        "audio_direction": "Soft engine ambience; light music; no dialogue.",
        "image_instructions": (
            "Passenger-POV photo inside a car at golden hour: hand holding the product in warm window light, "
            "dashboard and blurred road bokeh behind. Preserve the product's exact form, color and materials "
            "from the reference."
        ),
        "video_instructions": (
            "Handheld passenger-POV video shot inside a moving car during golden hour. Open on the steering wheel "
            "and dashboard, then the hand lifts the product into frame, rotating it slowly in natural window light; "
            "a quick cut to the product buckled into the passenger seat, then a closing close-up against the "
            "blurred windshield view. Shallow depth of field, soft engine ambience, 9:16 vertical."
        ),
        "duration_hint": "10-20s",
        "aspect_ratio": "9:16",
        "platforms": ["tiktok", "reels", "shorts"],
        "subject_modes": ["faceless", "character"],
        "required_references": ["product image"],
        "prompt": (
            "Handheld passenger-POV video shot inside a moving car during golden hour. "
            "Open on the steering wheel and dashboard, then the hand lifts the product into frame, "
            "rotating it slowly in natural window light; a quick cut to the product buckled into the "
            "passenger seat, then a closing close-up against the blurred windshield view. "
            "Shallow depth of field, soft engine ambience, 9:16 vertical, no dialogue, no subtitles."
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
        "format_id": "beauty-routine",
        "subformat_id": "grwm-classic",
        "visual_aesthetic": "Bright bathroom mirror light, dewy textures, morning freshness.",
        "presentation_style": "Routine-led; the product is one satisfying step in a real sequence.",
        "camera_direction": "Mirror-angle medium; macro cutaway on application; slow push on the reveal.",
        "subject_direction": "Three beats: prep, product click/pump with a satisfying sound, finished-look reveal with a small smile.",
        "scene_design": "Bright bathroom/vanity; towel and one plant for warmth; clear counter space.",
        "lighting": "Cool-bright mirror light plus soft daylight fill; no color cast on skin or product.",
        "editing_direction": "Speed-ramp the routine middle; hold the finished look 2s.",
        "story_structure": "Prep -> product beat -> application macro -> finished look.",
        "hook": "Open mid-routine: 'the step nobody skips' energy on the first frame.",
        "product_presentation": "Product hero beat with its signature sound (pump/click/spritz).",
        "cta": "Finished look + 'linked below' text card.",
        "audio_direction": "Morning-pop track; product sounds kept; no dialogue.",
        "image_instructions": (
            "Bright bathroom mirror photo mid-routine: the character applying the product, dewy skin, product "
            "label legible toward camera. Preserve both the product identity and the character's established "
            "features from the references."
        ),
        "video_instructions": (
            "Get-Ready-With-Me sequence filmed mirror-style in a bright bathroom. The routine unfolds in three "
            "quick beats — prep, the featured product clicked into frame with a satisfying pump or click, and a "
            "finished look reveal with a small smile to the mirror. Speed-ramped cuts, morning daylight, 9:16."
        ),
        "duration_hint": "15-30s",
        "aspect_ratio": "9:16",
        "platforms": ["tiktok", "reels"],
        "subject_modes": ["character"],
        "required_references": ["product image", "character sheet"],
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
        "format_id": "catalogue-spotlight",
        "subformat_id": "",
        "visual_aesthetic": "Bed/sofa staging; bright even light; satisfying cascade of items.",
        "presentation_style": "Fast rhythm; every item gets a styled two-second beat.",
        "camera_direction": "Locked-off wide for the cascade; medium for per-item beats.",
        "subject_direction": "Bags tip over, items fan out; each product held up, worn, or placed, then snap to the next.",
        "scene_design": "Neutral bedspread or sofa; room for 3-5 items in frame.",
        "lighting": "Bright even daylight or soft-box wash; true colors.",
        "editing_direction": "Punchy speed ramps; on-beat cuts; 2s per item.",
        "story_structure": "Cascade reveal -> item beats -> best-item emphasis -> CTA.",
        "hook": "Open on the cascade itself — bags tipping, items fanning out.",
        "product_presentation": "Each item's best angle; one hero item gets a final hold.",
        "cta": "'Everything is linked below' end card with item count.",
        "audio_direction": "Upbeat trending track; snap/whoosh accents.",
        "image_instructions": (
            "Bright flat-lay or staged photo of the product(s) fanned out on a neutral bedspread, true-to-life "
            "colors, price-tag space above. Preserve each product's exact appearance from the references."
        ),
        "video_instructions": (
            "Fast-cut haul showcase on a bed or sofa. Shopping bags tip over and items fan out in a satisfying "
            "cascade; each product gets a two-second styled beat — held up, worn, or placed — before a snap "
            "transition to the next. Bright even lighting, punchy speed ramps, on-beat cuts, 9:16 vertical."
        ),
        "duration_hint": "15-30s",
        "aspect_ratio": "9:16",
        "platforms": ["tiktok", "reels", "shorts"],
        "subject_modes": ["faceless", "character"],
        "required_references": ["product images (one or more)"],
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
        "format_id": "before-after-wipe",
        "subformat_id": "",
        "visual_aesthetic": "Honest problem state vs satisfying end state; identical framing both sides.",
        "presentation_style": "Proof-first: the product visibly does the work.",
        "camera_direction": "Locked-off before/after match frame; macro on the working moment.",
        "subject_direction": "Struggle gestures on the problem; product enters and works in one continuous take; satisfied finish.",
        "scene_design": "Real home surface; the mess is honest but not disgusting; end state is genuinely clean.",
        "lighting": "Neutral realistic lighting; slightly brighter on the after state.",
        "editing_direction": "One hard vertical wipe at the midpoint; hold the solved state 2s.",
        "story_structure": "Problem (1-2s) -> product works -> wipe -> solved state -> CTA.",
        "hook": "Open on the honest problem for a full second — no fake messes.",
        "product_presentation": "The working moment is the hero; show contact between product and problem.",
        "cta": "Solved state + 'grab yours — link below'.",
        "audio_direction": "Upbeat after the wipe; product working sounds kept.",
        "image_instructions": (
            "Split-frame before/after photo: left shows the honest problem state, right the solved end state, "
            "identical framing, the product resting in the after frame. Preserve the product's exact identity "
            "from the reference."
        ),
        "video_instructions": (
            "Before/after transformation clip. Open on the honest problem state for a full second, then the "
            "product enters and works in one continuous take — a vertical wipe transition splits the frame and "
            "reveals the solved, satisfying end state held for two beats. Realistic home lighting, 9:16 vertical."
        ),
        "duration_hint": "10-20s",
        "aspect_ratio": "9:16",
        "platforms": ["tiktok", "reels", "shorts"],
        "subject_modes": ["faceless", "character"],
        "required_references": ["product image"],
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
        "format_id": "trend-remix",
        "subformat_id": "audio-sync",
        "visual_aesthetic": "Native platform energy; quick-zoom intro; punchy commercial beats.",
        "presentation_style": "Trend-shaped demonstration; loopable ending.",
        "camera_direction": "Handheld with quick-zoom accents; end-card hold.",
        "subject_direction": "Confident three-beat demonstration; end on a satisfying loop point.",
        "scene_design": "Clean commercial set or native-feel room.",
        "lighting": "Clean commercial key; punchy contrast.",
        "editing_direction": "Fast cuts on audio transients; loop-friendly final frame.",
        "story_structure": "Hook zoom -> 3 demo beats -> end-card hold.",
        "hook": "Quick-zoom on the product within the first 0.5s.",
        "product_presentation": "Three proof beats, each shorter than the last.",
        "cta": "End-card hold with offer text.",
        "audio_direction": "Current trending audio; punchy transitions.",
        "image_instructions": (
            "Native-platform photo of the product mid-use with energetic framing and clean text space. Preserve "
            "the product's exact identity from the reference."
        ),
        "video_instructions": (
            "Trend-following short: quick-zoom intro on the product, a confident three-beat demonstration, and a "
            "satisfying end-card hold. Clean commercial lighting, punchy transitions, 9:16 vertical. Refresh this "
            "direction with the live trend scan to match what is currently moving on TikTok, Reels and Shorts."
        ),
        "duration_hint": "7-15s",
        "aspect_ratio": "9:16",
        "platforms": ["tiktok", "reels", "shorts"],
        "subject_modes": ["faceless", "character"],
        "required_references": ["product image"],
        "prompt": (
            "Trend-following short: quick-zoom intro on the product, a confident three-beat demonstration, and a "
            "satisfying end-card hold. Clean commercial lighting, punchy transitions, 9:16 vertical, "
            "no dialogue, no subtitles. Refresh this prompt with the live trend scan to match what is "
            "currently moving on TikTok, Reels and Shorts."
        ),
    },
    {
        "id": "hands-pov-demo",
        "name": "Hands POV Demo",
        "group": "Proven styles",
        "summary": "First-person hands using the product at a desk or table to a real result.",
        "platform": "TikTok, Reels, Shorts",
        "source": "curated",
        "best_for": ["electronics", "kitchen", "tools", "office", "crafts", "storage"],
        "keywords": ["pov", "hands", "desk", "setup", "how to", "use", "tutorial"],
        "format_id": "hands-pov",
        "subformat_id": "desk-task-pov",
        "visual_aesthetic": "Over-the-shoulder honesty; task lighting; realistic workspace.",
        "presentation_style": "Faceless first-person task completion.",
        "camera_direction": "POV angles from head height; slight natural shake; top-down insert for small steps.",
        "subject_direction": "Purposeful hands: unbox/connect/use the product, then present the result.",
        "scene_design": "Real desk/table; one task in frame at a time; cable and clutter managed.",
        "lighting": "Task lamp key plus window fill; true colors.",
        "editing_direction": "Continuous takes preferred; cut only on task completion; 2s result hold.",
        "story_structure": "Task setup -> product use -> result reveal.",
        "hook": "Start with the end result visible, then reset: 'watch it happen'.",
        "product_presentation": "The product in genuine use — no staged beauty passes.",
        "cta": "Result on screen + 'linked below' text.",
        "audio_direction": "Real task sounds; light music bed; no dialogue.",
        "image_instructions": (
            "First-person POV photo of hands using the product at a tidy desk, task lighting, result visible in "
            "frame. Preserve the product's exact identity from the reference."
        ),
        "video_instructions": (
            "First-person hands POV at a desk: the hands set up the task, bring the product in, use it for real, "
            "and present the finished result with a brief hold. Slight natural shake, task lighting, 9:16 vertical."
        ),
        "duration_hint": "10-25s",
        "aspect_ratio": "9:16",
        "platforms": ["tiktok", "reels", "shorts"],
        "subject_modes": ["faceless"],
        "required_references": ["product image"],
        "prompt": (
            "First-person hands POV at a tidy desk: the hands set up the task, bring the product in, use it for "
            "real, and present the finished result with a brief hold. Slight natural shake, task lighting, "
            "9:16 vertical, no dialogue, no subtitles."
        ),
    },
    {
        "id": "cinematic-hero",
        "name": "Cinematic Hero",
        "group": "Proven styles",
        "summary": "Dramatic low-key product film: atmospheric reveal, slow orbit, signature end frame.",
        "platform": "TikTok, Reels, Meta Ads",
        "source": "curated",
        "best_for": ["premium goods", "audio", "watches", "perfume", "tech", "jewelry"],
        "keywords": ["cinematic", "premium", "luxury", "dramatic", "film", "moody"],
        "format_id": "cinematic-product-film",
        "subformat_id": "",
        "visual_aesthetic": "Low-key dramatic lighting, atmospheric haze, rich color grade.",
        "presentation_style": "Faceless product-as-hero; light does the acting.",
        "camera_direction": "Slow dolly/orbit; anamorphic-style framing; macro accents on edges.",
        "subject_direction": "None required; optional silhouette gestures.",
        "scene_design": "Dark set with one strong key; reflective floor or haze for depth.",
        "lighting": "Single hard key with rim light; deep falloff; controlled speculars.",
        "editing_direction": "Long deliberate takes; music swell at the reveal; signature end frame.",
        "story_structure": "Atmosphere tease -> build -> reveal -> signature end frame.",
        "hook": "Open in near-darkness with one glint moving across the product.",
        "product_presentation": "The reveal is the ad; details read in the orbit.",
        "cta": "Minimal end frame: product + wordmark + 'link below'.",
        "audio_direction": "Cinematic score; sub-bass swell at reveal.",
        "image_instructions": (
            "Dramatic low-key hero photo: the product on a dark set, single hard key with rim light, atmospheric "
            "haze, reflection floor. Preserve the product's exact geometry, materials and branding from the "
            "reference."
        ),
        "video_instructions": (
            "Cinematic product film: near-dark opening with a single glint crossing the product, slow orbit as "
            "the key light builds, macro passes on edges, ending on a signature hero frame with wordmark space. "
            "Deep falloff, atmospheric haze, 9:16 vertical."
        ),
        "duration_hint": "15-30s",
        "aspect_ratio": "9:16",
        "platforms": ["tiktok", "reels", "meta_ads"],
        "subject_modes": ["faceless"],
        "required_references": ["high-resolution product image"],
        "prompt": (
            "Cinematic product film: near-dark opening with a single glint crossing the product, slow orbit as "
            "the key light builds, macro passes on edges, ending on a signature hero frame. Deep falloff, "
            "atmospheric haze, 9:16 vertical, no dialogue, no subtitles."
        ),
    },
]

DEFAULT_TRENDING = next(s for s in DEFAULT_STYLES if s["id"] == "trending")

_lock = threading.RLock()


class StyleError(Exception):
    def __init__(self, message, code="style_error", status=400):
        super().__init__(message)
        self.code = code
        self.status = status


# ---------------------------------------------------------------------------
# Store: custom styles + edits live in a small JSON file; curated defaults
# always remain the base catalog. Additive keys (default_style_id, disabled)
# keep older stores valid.
# ---------------------------------------------------------------------------
def _read_store():
    try:
        with open(STYLES_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) and data.get("version") == SCHEMA_VERSION else {}
    except (OSError, ValueError):
        return {}


def _write_store(data):
    data.setdefault("version", SCHEMA_VERSION)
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


RECIPE_FIELDS = (
    "format_id", "subformat_id", "visual_aesthetic", "presentation_style",
    "camera_direction", "subject_direction", "scene_design", "lighting",
    "editing_direction", "story_structure", "hook", "product_presentation",
    "cta", "audio_direction", "image_instructions", "video_instructions",
    "duration_hint", "aspect_ratio", "platforms", "subject_modes",
    "required_references",
)
_TEXT_FIELDS = ("name", "summary", "platform", "prompt") + RECIPE_FIELDS[:-5]
_LIST_FIELDS = ("best_for", "keywords")


def _clean_recipe_patch(patch):
    """Whitelist + clamp an incoming edit/add payload."""
    entry = {}
    for key in _TEXT_FIELDS:
        if key in patch and patch[key] is not None:
            value = patch[key]
            if isinstance(value, str) and value.strip():
                entry[key] = value.strip()[:4000]
    if isinstance(patch.get("duration_hint"), str) and patch["duration_hint"].strip():
        entry["duration_hint"] = patch["duration_hint"].strip()[:40]
    if isinstance(patch.get("aspect_ratio"), str) and patch["aspect_ratio"].strip():
        entry["aspect_ratio"] = patch["aspect_ratio"].strip()[:10]
    for key in _LIST_FIELDS + ("platforms", "subject_modes", "required_references"):
        if isinstance(patch.get(key), list):
            limit = 8 if key in ("platforms", "subject_modes", "required_references") else 16
            entry[key] = [str(v)[:80] for v in patch[key][:limit]]
    if isinstance(patch.get("subject_modes"), list):
        modes = [m for m in patch["subject_modes"] if m in SUBJECT_MODES]
        if modes:
            entry["subject_modes"] = modes
    if isinstance(patch.get("format_id"), str):
        entry["format_id"] = patch["format_id"].strip()[:80]
    if isinstance(patch.get("subformat_id"), str):
        entry["subformat_id"] = patch["subformat_id"].strip()[:80]
    if patch.get("trending_updated_iso"):
        entry["trending_updated_iso"] = str(patch["trending_updated_iso"])
    if patch.get("source"):
        entry["source"] = str(patch["source"])[:20]
    return entry


def _ensure_recipe(style):
    """Guarantee every public style record carries the full recipe shape."""
    merged = {
        "format_id": "",
        "subformat_id": "",
        "visual_aesthetic": "",
        "presentation_style": "",
        "camera_direction": "",
        "subject_direction": "",
        "scene_design": "",
        "lighting": "",
        "editing_direction": "",
        "story_structure": "",
        "hook": "",
        "product_presentation": "",
        "cta": "",
        "audio_direction": "",
        "image_instructions": "",
        "video_instructions": style.get("prompt", ""),
        "duration_hint": "15-30s",
        "aspect_ratio": "9:16",
        "platforms": [],
        "subject_modes": list(SUBJECT_MODES),
        "required_references": [],
        "version": 1,
        "enabled": True,
    }
    merged.update(style)
    # Legacy prompt stays authoritative for older consumers; keep it in sync.
    if not merged.get("video_instructions"):
        merged["video_instructions"] = merged.get("prompt", "")
    return merged


# ---------------------------------------------------------------------------
# Catalog access
# ---------------------------------------------------------------------------
def list_styles(category=None, query=None, subject_mode=None, enabled_only=True):
    """Full catalog: curated defaults + saved edits + custom styles.

    Filters: category (video-format category), query (name/keywords/best_for
    substring), subject_mode ("faceless"|"character" — only styles that
    support it), enabled_only (skip disabled styles).
    """
    with _lock:
        store = _read_store()
    edits = store.get("edits") or {}
    custom = store.get("custom") or []
    disabled = set(store.get("disabled") or [])
    styles = []
    for style in _defaults():
        merged = copy.deepcopy(style)
        patch = edits.get(style["id"])
        if isinstance(patch, dict):
            for key, value in patch.items():
                if key in ("trending_updated_iso", "source", "version", "version_updated_iso"):
                    merged[key] = value
                elif value is not None:
                    merged[key] = copy.deepcopy(value)
        merged["enabled"] = style["id"] not in disabled
        styles.append(merged)
    for style in custom:
        if isinstance(style, dict) and style.get("id"):
            entry = copy.deepcopy(style)
            entry["enabled"] = entry["id"] not in disabled
            styles.append(entry)
    # Normalize every record to the full recipe shape.
    styles = [_ensure_recipe(s) for s in styles]
    needle = str(query or "").strip().lower()
    if needle:
        def _matches(style):
            haystack = " ".join([
                style.get("name", ""), style.get("summary", ""), style.get("platform", ""),
                " ".join(style.get("keywords") or []), " ".join(style.get("best_for") or []),
            ]).lower()
            return needle in haystack
        styles = [s for s in styles if _matches(s)]
    if subject_mode in SUBJECT_MODES:
        styles = [s for s in styles if subject_mode in (s.get("subject_modes") or [])]
    if category:
        formats_by_style = {}
        for style in styles:
            fmt = None
            if style.get("format_id"):
                try:
                    fmt = video_formats.get_format(style["format_id"])
                except video_formats.FormatError:
                    fmt = None
            formats_by_style[style["id"]] = (fmt or {}).get("category_id") or ""
        styles = [s for s in styles if formats_by_style.get(s["id"]) == category]
    if enabled_only:
        styles = [s for s in styles if s.get("enabled", True)]
    return styles


def get_style(style_id):
    for style in list_styles(enabled_only=False):
        if style["id"] == str(style_id or ""):
            return style
    raise StyleError("Unknown ads style: %s" % style_id, "style_not_found", 404)


def style_text(style_id):
    try:
        style = get_style(style_id)
    except StyleError:
        return ""
    return style.get("video_instructions") or style.get("prompt") or ""


def update_style(style_id, patch):
    """Edit any field of a default style (stored as an edit overlay) or a
    custom style. Bumps the style version so recommendations can freeze the
    exact version they were crafted with."""
    if not isinstance(patch, dict):
        raise StyleError("patch must be an object", "invalid_patch")
    with _lock:
        store = _read_store()
        custom = store.get("custom") or []
        for index, style in enumerate(custom):
            if style.get("id") == str(style_id or ""):
                entry = _clean_recipe_patch(patch)
                for key, value in entry.items():
                    custom[index][key] = value
                if entry.get("video_instructions"):
                    custom[index]["prompt"] = entry["video_instructions"]
                custom[index]["version"] = int(custom[index].get("version") or 1) + 1
                custom[index]["version_updated_iso"] = _iso_now()
                store["custom"] = custom
                store["version"] = SCHEMA_VERSION
                store["updated_iso"] = _iso_now()
                _write_store(store)
                return copy.deepcopy(custom[index])
        if str(style_id or "") not in {s["id"] for s in DEFAULT_STYLES}:
            raise StyleError("Unknown ads style: %s" % style_id, "style_not_found", 404)
        entry = _clean_recipe_patch(patch)
        current = edits_current = (store.get("edits") or {}).get(style_id) or {}
        merged = dict(current)
        merged.update(entry)
        if entry.get("video_instructions"):
            merged["prompt"] = entry["video_instructions"]
        prev_version = int(current.get("version") or 1)
        merged["version"] = prev_version + (1 if entry else 0)
        if entry:
            merged["version_updated_iso"] = _iso_now()
        edits_current = dict(store.get("edits") or {})
        edits_current[style_id] = merged
        store["edits"] = edits_current
        store["version"] = SCHEMA_VERSION
        store["updated_iso"] = _iso_now()
        _write_store(store)
    updated = get_style(style_id)
    return updated


def add_style(name, summary="", prompt="", platform="", best_for=None, keywords=None, **recipe):
    """Add a custom style (owner-defined in the library UI or by an agent).

    Signature-compatible with the original helper; recipe fields (format_id,
    lighting, hook, image_instructions, ...) ride in as keyword arguments.
    """
    title = (name or "").strip()[:80]
    if not title:
        raise StyleError("A style name is required.", "name_required")
    body = (prompt or "").strip()
    if not body:
        body = (recipe.get("video_instructions") or "").strip()
    if not body:
        raise StyleError("A style prompt (video direction) is required.", "prompt_required")
    base = re.sub(r"[^a-z0-9-]+", "-", title.lower()).strip("-")[:48] or "style"
    existing = {s["id"] for s in list_styles(enabled_only=False)}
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
    style.update({k: v for k, v in recipe.items() if v})
    if not style.get("video_instructions"):
        style["video_instructions"] = body[:4000]
    with _lock:
        store = _read_store()
        custom = store.get("custom") or []
        custom.append(style)
        store["custom"] = custom
        store["version"] = SCHEMA_VERSION
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return copy.deepcopy(style)


def duplicate_style(style_id, new_name=None):
    """Clone any style into a new editable custom style."""
    source = get_style(style_id)
    name = (new_name or "").strip() or "%s (copy)" % source["name"]
    clone = {
        key: copy.deepcopy(source.get(key)) for key in (
            "summary", "platform", "best_for", "keywords", "prompt",
        ) + RECIPE_FIELDS if source.get(key) is not None
    }
    clone["source"] = "custom"
    return add_style(name, **clone)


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


def set_enabled(style_id, enabled):
    """Enable/disable any style (disabled curated styles stay in the catalog)."""
    with _lock:
        store = _read_store()
        disabled = set(store.get("disabled") or [])
        if enabled:
            disabled.discard(str(style_id or ""))
        else:
            if str(style_id or "") not in {s["id"] for s in list_styles(enabled_only=False)}:
                raise StyleError("Unknown ads style: %s" % style_id, "style_not_found", 404)
            disabled.add(str(style_id))
        store["disabled"] = sorted(disabled)
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return {"id": str(style_id), "enabled": bool(enabled)}


def set_default(style_id):
    """Set the default Ads Style used when the agent has no better signal."""
    get_style(style_id)  # raises when unknown
    with _lock:
        store = _read_store()
        store["default_style_id"] = str(style_id)
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return {"default_style_id": str(style_id)}


def get_default():
    with _lock:
        store = _read_store()
    default_id = store.get("default_style_id")
    if default_id:
        try:
            style = get_style(default_id)
            if style.get("enabled", True):
                return style
        except StyleError:
            pass
    # Fallback: the curated style flagged as the catalog default (the Zack D.
    # Films 3D animation direction), then the first curated enabled style.
    for style in list_styles():
        if style.get("default") and style["source"] == "curated":
            return style
    for style in list_styles():
        if style["source"] == "curated":
            return style
    return list_styles()[0] if list_styles() else None


# ---------------------------------------------------------------------------
# AI style selection (deterministic, explainable — never random, no network)
# ---------------------------------------------------------------------------
def recommend_style(product, subject_mode=None, platform=None):
    """Score every style against a product context and explain the winner.

    ``product``: dict with any of title, description, category, price,
    platform, keywords. ``subject_mode``: "faceless"|"character"|None.
    Returns {style_id, style_name, reason, runner_up, alternates,
    subject_mode_note}.
    """
    blob_parts = []
    for key in ("title", "name", "description", "category", "product_category", "notes", "angle"):
        value = product.get(key) if isinstance(product, dict) else None
        if value:
            blob_parts.append(str(value))
    for key in ("keywords", "tags", "features"):
        value = product.get(key) if isinstance(product, dict) else None
        if isinstance(value, list):
            blob_parts.extend(str(v) for v in value)
    blob = " ".join(" ".join(blob_parts).lower().split())
    platform = str(platform or (product.get("platform") if isinstance(product, dict) else "") or "").lower()

    candidates = list_styles(subject_mode=subject_mode or None)
    if not candidates:
        candidates = list_styles()
    scored = []
    for style in candidates:
        score = 0
        hits = []
        for needle in [style.get("name", "").lower()] + [k.lower() for k in style.get("keywords") or []] \
                + [b.lower() for b in style.get("best_for") or []]:
            needle = needle.strip()
            if needle and needle in blob:
                score += 3 if len(needle) > 5 else 1
                hits.append(needle)
        # Format-level affinity via the Video Format Library.
        if style.get("format_id"):
            try:
                fmt = video_formats.get_format(style["format_id"])
            except video_formats.FormatError:
                fmt = None
            if fmt:
                for tag in fmt.get("tags") or []:
                    tag = str(tag).lower()
                    if tag and tag in blob:
                        score += 2
                        hits.append(tag)
                if platform and platform in [str(p).lower() for p in fmt.get("platforms") or []]:
                    score += 1
        scored.append((score, style, hits))
    scored.sort(key=lambda item: (-item[0], item[1]["id"]))

    top = [item for item in scored if item[0] > 0]
    chosen = top[0] if top else None
    if not chosen:
        fallback = get_default() or (candidates[0] if candidates else None)
        if not fallback:
            raise StyleError("No styles available.", "style_catalog_empty", 500)
        return {
            "style_id": fallback["id"],
            "style_name": fallback["name"],
            "reason": "No strong category signal — %s is the default safe direction." % fallback["name"],
            "runner_up": None,
            "alternates": [c[1]["id"] for c in scored[1:3]],
            "subject_mode_note": "",
        }
    score, style, hits = chosen
    reason = "Matched %s signal%s (%s)." % (
        style["name"].lower(), "s" if len(hits) > 1 else "",
        ", ".join(sorted(set(hits))[:4]),
    )
    note = ""
    if subject_mode and subject_mode not in (style.get("subject_modes") or []):
        note = "Selected style prefers %s presentation; %s mode is supported but check the fit." % (
            "/".join(style.get("subject_modes") or []), subject_mode)
    return {
        "style_id": style["id"],
        "style_name": style["name"],
        "reason": reason,
        "runner_up": top[1][1]["id"] if len(top) > 1 else None,
        "alternates": [c[1]["id"] for c in top[1:4]],
        "subject_mode_note": note,
    }


def style_from_format(format_record):
    """Synthesize a complete Ads Style recipe FROM a manually selected format.

    Level-2 manual selection in the UI picks a single format; the craft
    pipeline still needs full production direction, so the format's own
    metadata (visual traits, camera, scene structure, pacing, example)
    is expanded into a frozen-style-shaped recipe. The result is an
    in-memory style record — never persisted into the catalog — marked
    with ``id = "format:<format_id>"`` so recommendations can re-resolve it.
    """
    fmt = dict(format_record or {})
    if not fmt.get("id"):
        raise StyleError("A format record is required.", "format_required")
    look = fmt.get("visual_traits") or "Clean, honest presentation with soft key light."
    camera = fmt.get("camera") or "Steady, deliberate camera moves that keep the product readable."
    scene = fmt.get("scene_structure") or "Open on the product, one clear demonstration beat, hold the result."
    pacing = fmt.get("editing_pacing") or "Simple cuts that never hide the product."
    example = fmt.get("example_instructions") or ""
    identity = (
        "Preserve the product's exact identity from the reference images: shape, color, materials, "
        "proportions, logos and distinctive details. Do not redesign the product."
    )
    image_instructions = (example or look) + " " + identity
    video_instructions = ". ".join(part for part in (example, camera, pacing) if part) or look
    return {
        "id": "format:%s" % fmt["id"],
        "name": "%s (format)" % (fmt.get("name") or fmt["id"]),
        "group": "From format",
        "summary": fmt.get("description") or "",
        "platform": ", ".join(fmt.get("platforms") or []) or "TikTok, Reels",
        "source": "format",
        "best_for": list(fmt.get("intended_for") or []),
        "keywords": list(fmt.get("tags") or []),
        "format_id": fmt["id"],
        "subformat_id": "",
        "visual_aesthetic": look,
        "presentation_style": "%s presentation" % (fmt.get("name") or "format"),
        "camera_direction": camera,
        "subject_direction": fmt.get("subject_movement") or "",
        "scene_design": scene,
        "lighting": "Soft key light with honest color; product always readable.",
        "editing_direction": pacing,
        "story_structure": scene,
        "hook": "Open on the product already doing something interesting.",
        "product_presentation": "The product is the hero of every frame.",
        "cta": "Point to the link: 'check the price below'.",
        "audio_direction": "Light music bed; product sounds kept.",
        "image_instructions": image_instructions.strip()[:1900],
        "video_instructions": video_instructions.strip()[:1900],
        "duration_hint": fmt.get("duration_hint") or "10-25s",
        "aspect_ratio": fmt.get("aspect_ratio") or "9:16",
        "platforms": list(fmt.get("platforms") or ["tiktok", "reels", "shorts"]),
        "subject_modes": list(fmt.get("subject_modes") or SUBJECT_MODES),
        "required_references": ["product image"],
        "prompt": video_instructions.strip()[:1900],
        "version": 1,
        "enabled": True,
    }


def resolve_style_or_format(reference):
    """Resolve a style reference that may be a normal style id, a
    ``"format:<format_id>"`` reference, or a ``"skill:<slug>"`` reference to
    a Vault skill created from a Format Library reference video."""
    reference = str(reference or "")
    if reference.startswith("format:"):
        fmt = video_formats.get_format(reference[len("format:"):])
        return style_from_format(fmt)
    if reference.startswith("skill:") or reference.startswith("ads-reference-"):
        from . import ads_references
        return ads_references.skill_as_style(reference)
    return get_style(reference)


# Legacy one-shot matcher kept for callers (studio_affiliate) and quick checks.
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
        "  Unified Ads Style skill. Gives any agent (Ads Studio, COSMOS Ads",
        "  division, CLI agents) the complete creative-direction presets for",
        "  affiliate product ads: pick a style id, compose image and video",
        "  instructions from its recipe, and respect its Subject-Mode",
        "  compatibility (faceless vs character sheet).",
        "---",
        "",
        "# Ads Styles (complete creative presets)",
        "",
        "One style parameter shared by every agent. Product CATEGORY templates",
        "(COSMOS Ads) classify WHAT is being sold; a STYLE from this catalog",
        "decides HOW the ad is shot. The Video Format Library",
        "(``backend/video_formats.py``) holds the format vocabulary a style",
        "builds on.",
        "",
        "## How to use",
        "",
        "1. Read the product from the shared product intelligence layer",
        "   (`GET /api/studio/ads/products/<id>` or the Affiliate Library).",
        "2. Recommend a style with `POST /api/studio/ads/styles/recommend`",
        "   (product context in; explained winner + alternates out). Never",
        "   pick randomly; always tell the owner WHY.",
        "3. Compose image prompts from `image_instructions` and video prompts",
        "   from `video_instructions`, adding the product's verified details",
        "   only. Respect `subject_modes`: in Faceless mode avoid persistent",
        "   human characters; in Character Sheet mode carry the selected",
        "   character references into every generation.",
        "4. Freeze the exact style id + version into any recommendation you",
        "   create. Never auto-generate or auto-publish: style + prompt are",
        "   suggestions until the owner acts.",
        "",
        "## API surface",
        "",
        "- `GET /api/studio/ads/styles` — full catalog (curated + custom).",
        "- `GET /api/studio/ads/formats` — Video Format Library (11 categories).",
        "- `POST /api/studio/ads/styles/recommend` — explained style pick.",
        "- `POST /api/studio/ads/styles` — add a custom style.",
        "- `PATCH /api/studio/ads/styles/<id>` — tune a style (bumps version).",
        "- Affiliate Library: `GET/POST /api/studio/affiliate/library`,",
        "  `PATCH/DELETE /api/studio/affiliate/library/<id>`,",
        "  `POST /api/studio/affiliate/resolve` for paste-link resolution.",
        "",
        "## Style catalog",
        "",
    ]
    for style in styles:
        lines.append("### %s (`%s` v%s)" % (style["name"], style["id"], style.get("version", 1)))
        if style.get("summary"):
            lines.append(style["summary"])
        lines.append("")
        if style.get("format_id"):
            lines.append("- Format: `%s`" % style["format_id"])
        lines.append("- Platforms: %s" % (style.get("platform") or ", ".join(style.get("platforms") or []) or "—"))
        lines.append("- Subject modes: %s" % ", ".join(style.get("subject_modes") or ["faceless", "character"]))
        if style.get("best_for"):
            lines.append("- Best for: %s" % ", ".join(style["best_for"][:8]))
        lines.append("- Hook: %s" % style.get("hook", "—"))
        lines.append("- Image instructions: %s" % style.get("image_instructions", ""))
        lines.append("- Video instructions: %s" % style.get("video_instructions", ""))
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
    payload = json.dumps([[s["id"], s.get("version", 1), s.get("prompt", "")] for s in styles], sort_keys=True)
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
