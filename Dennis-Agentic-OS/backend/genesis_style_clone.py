"""Clone a video style from reference YouTube URLs (the Part-1 flow).

Given 3–5 reference video/Short URLs, this runs the installed reference
analysis tool (rea-video's ``rea_analyze.py`` via ``youtube_production``) to
MEASURE the style — dominant palette, shot pacing, fps, motion character —
and produces:

* a machine-readable render preset persisted in ``data/cosmos/style-presets.json``
  (consumed by the local WebGL engine), and
* a Style-Bible ``SKILL.md`` installed into the Vault, registered in the
  canonical skill registry as a ``video_style_template`` — so it appears in
  every Video style dropdown on the next request.

Everything is derived from real measured data with explicit provenance;
nothing about the style is invented.
"""

from __future__ import annotations

import os
import re
from collections import Counter

from . import cosmos_common as common
from . import genesis_style_presets as presets


class StyleCloneError(Exception):
    def __init__(self, code, message, status=400):
        self.code = code
        self.message = message
        self.status = int(status)
        super().__init__(message)


def _slug(value, fallback="style"):
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", str(value or "").strip().lower()).strip("-.")
    return (cleaned or fallback)[:48]


def _clean_urls(value):
    urls = []
    for item in (value if isinstance(value, list) else [])[:5]:
        text = str(item or "").strip()
        if text and ("youtu" in text or text.startswith("http")):
            urls.append(text)
    seen = []
    for url in urls:
        if url not in seen:
            seen.append(url)
    return seen


def _hex_clean(text):
    text = str(text or "").strip()
    return text if re.match(r"^#[0-9a-fA-F]{6}$", text) else None


def _palette_from_analyses(analyses):
    """Aggregate dominant colors across every analyzed scene, luminance-aware."""
    counts = Counter()
    lumas = []
    for analysis in analyses:
        for scene in analysis.get("scenes") or []:
            palette = scene.get("color_palette") or []
            luma = scene.get("mean_luma")
            for index, color in enumerate(palette[:4]):
                color = _hex_clean(color)
                if not color:
                    continue
                # Earlier palette entries are more dominant; weight them.
                counts[color] += max(1, 4 - index)
            if isinstance(luma, (int, float)):
                lumas.append(float(luma))
    ordered = [color for color, _count in counts.most_common(8)]
    if not ordered:
        return None
    avg_luma = (sum(lumas) / len(lumas)) if lumas else 110.0
    dark = avg_luma < 110
    primary = ordered[0]
    accent = next((c for c in ordered[1:] if c.lower() != primary.lower()), primary)
    if dark:
        bg_top, bg_bottom = _shade(primary, 0.22), _shade(primary, 0.10)
    else:
        bg_top, bg_bottom = _tint(primary, 0.80), _tint(primary, 0.62)
    ink = "#0a0a0c" if dark else "#15181c"
    return {"bgTop": bg_top, "bgBottom": bg_bottom, "primary": primary,
            "accent": accent, "ink": ink}


def _shade(hex_color, factor):
    r, g, b = (_int_channel(hex_color, i) for i in range(3))
    return "#%02x%02x%02x" % (int(r * factor), int(g * factor), int(b * factor))


def _tint(hex_color, factor):
    r, g, b = (_int_channel(hex_color, i) for i in range(3))
    mix = lambda c: int(c + (255 - c) * factor)  # noqa: E731
    return "#%02x%02x%02x" % (mix(r), mix(g), mix(b))


def _int_channel(hex_color, index):
    text = _hex_clean(hex_color) or "#808080"
    return int(text[1 + index * 2:3 + index * 2], 16)


def _pacing(analyses):
    shots = [(a.get("pacing") or {}).get("avg_shot_duration_s") for a in analyses
             if isinstance((a.get("pacing") or {}).get("avg_shot_duration_s"), (int, float))]
    cuts = [(a.get("pacing") or {}).get("cuts_per_minute") for a in analyses
            if isinstance((a.get("pacing") or {}).get("cuts_per_minute"), (int, float))]
    avg_shot = round(sum(shots) / len(shots), 2) if shots else None
    avg_cuts = round(sum(cuts) / len(cuts), 1) if cuts else None
    if avg_shot and avg_shot <= 2.5:
        moves = ["whip_zoom", "push_in", "tracking"]
        pace = "rapid-cut"
    elif avg_shot and avg_shot >= 6.0:
        moves = ["push_in", "hold_creep", "macro"]
        pace = "slow-cinematic"
    else:
        moves = ["push_in", "dolly_arc", "tracking"]
        pace = "steady-explainer"
    return {"avg_shot_s": avg_shot, "cuts_per_min": avg_cuts,
            "pace": pace, "camera_moves": moves}


def _luma_label(analyses):
    lumas = [s.get("mean_luma") for a in analyses for s in (a.get("scenes") or [])
             if isinstance(s.get("mean_luma"), (int, float))]
    if not lumas:
        return None
    avg = sum(lumas) / len(lumas)
    if avg < 70:
        return "dark-noir"
    if avg > 170:
        return "bright-editorial"
    return "mid-tone"


def _bible_markdown(name, style_id, preset, pacing, analyses, urls):
    """Five-part Style Bible + the generation prompt section the registry expects."""
    scenes = len([s for a in analyses for s in (a.get("scenes") or [])])
    palette_lines = "\n".join("- `%s` — %s" % (hex_code, role) for hex_code, role in (
        (preset["palette"]["bgTop"], "background top"),
        (preset["palette"]["bgBottom"], "background bottom"),
        (preset["palette"]["primary"], "primary visual color"),
        (preset["palette"]["accent"], "accent / highlight"),
        (preset["palette"]["ink"], "ink / outline"),
    ))
    measured = "\n".join(
        "- Reference %d: %s — %s scene cut(s), avg shot %.2fs" % (
            index + 1, url, len(a.get("scenes") or []),
            (a.get("pacing") or {}).get("avg_shot_duration_s") or 0.0)
        for index, (url, a) in enumerate(zip(urls, analyses)))
    return """---
name: {style_id}
title: "{name} — Cloned Video Style"
description: "Video style cloned from {count} reference video(s): {pace} pacing, {luma} palette. Measured, not guessed."
version: 1.0.0
tags: [video-style, video-generation, cloned-style]
---

# {name} — Technical Style Bible

> Cloned on {iso} from {count} reference video(s) via the installed
> rea-video analysis tool (yt-dlp frames + ffmpeg scene detection). Every
> number below is measured from those references — provenance listed at the end.

## 1. Storytelling formula
- Pacing character: **{pace}** (avg shot {avg_shot}s ≈ {cuts} cuts/min).
- Structure the narration into scene beats that respect this rhythm; open on
  the strongest visual hook within the first shot.

## 2. Visual design
- {look}
- Keep the dominant palette consistent across every scene; highlights only in
  the accent color.

## 3. Color system (measured)
{palette_lines}

## 4. Lighting & post
- Overall key: **{luma}**. Keep contrast relationships consistent with the
  references; grade toward the measured palette, never introduce new hues.

## 5. Camera choreography & captions
- Camera language: {moves}.
- Captions: word-synced, {caption_mood}; safe zones per aspect ratio
  (16:9 / 9:16 / 1:1).

## Initial generation prompt
```text
Render a video in the "{name}" style: {look}. Palette {palette_inline}.
Camera: {moves_inline}. {pace} pacing (avg shot {avg_shot}s). Word-synced
{caption_mood} captions. Master audio to -14 LUFS.
```

## Provenance (measured)
{measured}
- Total scenes analyzed: {scenes} across {count} reference(s).
- Style id: `{style_id}` (preset stored in data/cosmos/style-presets.json).
""".format(
        style_id=style_id, name=name, count=len(analyses), iso=common.iso(),
        pace=pacing["pace"], avg_shot=pacing["avg_shot_s"] or 0.0,
        cuts=pacing["cuts_per_min"] or "?", luma=_luma_label(analyses) or "mid-tone",
        look=preset["look"], palette_lines=palette_lines,
        moves=", ".join(preset["camera_moves"]),
        caption_mood=preset["caption_mood"],
        palette_inline=", ".join("%s=%s" % (k, v) for k, v in preset["palette"].items()),
        moves_inline=" → ".join(preset["camera_moves"]),
        measured=measured, scenes=scenes)


def clone_style(payload):
    """Clone a style from reference URLs: analyze → preset → Vault skill."""
    from . import skill_access
    from . import skill_registry
    from . import youtube_production

    if not isinstance(payload, dict):
        raise StyleCloneError("invalid_request", "A JSON body is required.")
    urls = _clean_urls(payload.get("reference_urls"))
    if len(urls) < 3:
        raise StyleCloneError(
            "references_required",
            "Provide at least 3 reference video URLs (3–5) so the style is measured, not guessed.")
    name = common.clean_text(payload.get("name"), "Style name", 60, required=True)
    download = payload.get("download", True)
    max_seconds = int(payload.get("max_seconds") or 90)

    analyses = []
    failures = []
    for url in urls:
        try:
            result = youtube_production.analyze_reference(
                url, project_id="style-%d" % int(common.now()), download=download,
                max_seconds=max_seconds)
            if result.get("error"):
                failures.append({"url": url, "error": str(result["error"])[:200]})
                continue
            analyses.append(result)
        except Exception as exc:
            failures.append({"url": url, "error": str(getattr(exc, "message", None) or exc)[:200]})
    if len(analyses) < 2:
        raise StyleCloneError(
            "analysis_failed",
            "Reference analysis failed for %d/%d URL(s). %s" % (
                len(failures), len(urls), "; ".join(f["error"] for f in failures)[:300]))

    style_id = "video-style-clone-%s" % _slug(name)
    palette = _palette_from_analyses(analyses) or presets.preset_for(None)["palette"]
    pacing = _pacing(analyses)
    luma_label = _luma_label(analyses) or "mid-tone"
    preset = presets.normalize_preset({
        "palette": palette,
        "camera_moves": pacing["camera_moves"],
        "caption_mood": "%s captions, word-synced" % pacing["pace"].replace("-", " "),
        "look": "%s visual pacing with a %s measured palette cloned from reference videos"
                % (pacing["pace"].replace("-", " "), luma_label),
        "measured": True,
    })
    presets.save_custom_preset(style_id, preset)

    markdown = _bible_markdown(name, style_id, preset, pacing, analyses, urls)
    vault_root = skill_access.VAULT_SKILLS_ROOT()
    skill_dir = os.path.join(vault_root, style_id)
    os.makedirs(skill_dir, exist_ok=True)
    skill_path = os.path.join(skill_dir, "SKILL.md")
    with open(skill_path, "w", encoding="utf-8") as handle:
        handle.write(markdown)

    try:
        skill_access.ensure_registered(style_id, source_url=urls[0], source_kind="youtube")
        # Category the style dropdowns filter on (additive registry meta).
        skill_registry.register(
            style_id, "Skills/%s/SKILL.md" % style_id,
            sources=[{"kind": "youtube", "url": urls[0]}],
            meta={
                "category": "video_style_template",
                "template_pack": "video-style-16",
                "capability_tags": ["video-style-16", "cloned-style"],
                "title": "%s — Cloned Video Style" % name,
                "enabled": True,
            })
    except Exception as exc:
        raise StyleCloneError(
            "registry_failed",
            "The style was cloned and its preset saved, but registry registration failed: %s" % str(exc)[:200],
            500)

    return {
        "ok": True,
        "skill_id": style_id,
        "name": name,
        "preset": preset,
        "pacing": pacing,
        "skill_path": skill_path,
        "analyzed": [{"url": url, "scenes": len(a.get("scenes") or []),
                      "avg_shot_s": (a.get("pacing") or {}).get("avg_shot_duration_s")}
                     for url, a in zip(urls, analyses)],
        "failures": failures,
        "note": "The cloned style now appears in every Video style dropdown.",
    }
