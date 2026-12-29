#!/usr/bin/env python3
"""REA Video local reference analysis helper (Video DNA JSON generator).

Safeguards:
  - Uses existing bundled ``agent-skill-builder/bin/{yt-dlp,ffmpeg,ffprobe}``.
  - Respects platform restrictions: never bypasses DRM, logins, or private videos.
  - Downloads (only when explicitly requested for public URLs) are isolated to
    ``work_dir`` and tagged ``reference_analysis_only_do_not_redistribute``.
  - Labels every finding honestly: ``observed``, ``transcript``, ``inferred``,
    or ``unknown`` (never invents camera moves or visual details it cannot prove).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BUNDLED_BIN = os.path.join(REPO_ROOT, "agent-skill-builder", "bin")


def find_binary(name: str) -> str | None:
    for folder in [os.environ.get("DENNIS_FFMPEG_DIR", ""), BUNDLED_BIN]:
        if folder:
            cand = os.path.join(folder, name)
            if os.path.isfile(cand) and os.access(cand, os.X_OK):
                return cand
    return shutil.which(name)


def ytdlp_argv() -> list[str] | None:
    exe = find_binary("yt-dlp")
    if not exe:
        return None
    try:
        with open(exe, "rb") as fh:
            if fh.read(2) == b"#!":
                return [sys.executable, exe]
    except OSError:
        pass
    return [exe]


def dominant_palette(image_path: str, k: int = 4) -> tuple[list[str], float]:
    im = Image.open(image_path).convert("RGB")
    im.thumbnail((160, 160))
    arr = np.asarray(im, dtype=np.float32)
    luma = float((0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]).mean())
    quantized = (im.quantize(colors=k, method=Image.Quantize.MEDIANCUT)).convert("RGB")
    colors = quantized.getcolors(maxcolors=256) or []
    colors.sort(key=lambda item: item[0], reverse=True)
    hexes = [f"#{r:02x}{g:02x}{b:02x}" for _, (r, g, b) in colors[:k]]
    return hexes, round(luma, 1)


def parse_vtt_or_srt(path: str) -> list[dict]:
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    pat = re.compile(r"(\d+):(\d+):(\d+)[.,](\d+)\s*-->\s*(\d+):(\d+):(\d+)[.,](\d+)")
    lines = text.splitlines()
    out = []
    i = 0
    while i < len(lines):
        m = pat.search(lines[i])
        if m:
            g = m.groups()
            s = int(g[0]) * 3600 + int(g[1]) * 60 + int(g[2]) + int(g[3].ljust(3, "0")[:3]) / 1000.0
            e = int(g[4]) * 3600 + int(g[5]) * 60 + int(g[6]) + int(g[7].ljust(3, "0")[:3]) / 1000.0
            i += 1
            body = []
            while i < len(lines) and lines[i].strip():
                cleaned = re.sub(r"<[^>]+>", "", lines[i]).strip()
                if cleaned and cleaned not in body:
                    body.append(cleaned)
                i += 1
            if body:
                out.append({"start": round(s, 3), "end": round(e, 3), "text": " ".join(body)})
        else:
            i += 1
    return out


def fetch_reference(url: str, work_dir: str, download: bool, max_seconds: int) -> dict:
    yt = ytdlp_argv()
    if not yt:
        raise RuntimeError("yt-dlp is not available.")
    os.makedirs(work_dir, exist_ok=True)
    meta_proc = subprocess.run(
        yt + ["--no-playlist", "--no-warnings", "--dump-single-json", "--skip-download", url],
        capture_output=True, text=True, timeout=60,
    )
    if meta_proc.returncode != 0:
        raise RuntimeError(f"yt-dlp metadata failed: {(meta_proc.stderr or '')[:300]}")
    meta = json.loads(meta_proc.stdout or "{}")
    if meta.get("availability") in ("private", "needs_auth", "subscriber_only", "premium_only"):
        raise RuntimeError(f"Refused: video availability is '{meta.get('availability')}' (access control safeguard).")
    if meta.get("drm"):
        raise RuntimeError("Refused: video is DRM-protected (copyright safeguard).")

    info = {
        "id": meta.get("id"),
        "title": meta.get("title"),
        "uploader": meta.get("uploader"),
        "duration_s": meta.get("duration"),
        "webpage_url": meta.get("webpage_url") or url,
        "upload_date": meta.get("upload_date"),
        "width": meta.get("width"),
        "height": meta.get("height"),
        "fps": meta.get("fps"),
        "local_video": None,
        "transcript": [],
    }

    # Try fetching public subtitles (never bypass auth)
    sub_proc = subprocess.run(
        yt + [
            "--no-playlist", "--no-warnings", "--skip-download",
            "--write-sub", "--write-auto-sub", "--sub-langs", "en.*,en",
            "--sub-format", "vtt/srt/best",
            "-o", os.path.join(work_dir, "subs.%(ext)s"),
            url,
        ],
        capture_output=True, text=True, timeout=60,
    )
    if sub_proc.returncode == 0:
        for name in sorted(os.listdir(work_dir)):
            if name.startswith("subs.") and name.endswith((".vtt", ".srt")):
                info["transcript"] = parse_vtt_or_srt(os.path.join(work_dir, name))
                break

    if download:
        ffmpeg = find_binary("ffmpeg")
        cmd = yt + [
            "--no-playlist", "--no-warnings", "--quiet",
            "-f", "bv*[height<=720]+ba/b[height<=720]/b",
            "--download-sections", f"*0-{max(5, min(300, max_seconds))}",
            "-o", os.path.join(work_dir, "reference.%(ext)s"),
        ]
        if ffmpeg:
            cmd += ["--ffmpeg-location", ffmpeg]
        dl_proc = subprocess.run(cmd + [url], capture_output=True, text=True, timeout=180)
        if dl_proc.returncode == 0:
            for name in sorted(os.listdir(work_dir)):
                if name.startswith("reference.") and not name.endswith(".part"):
                    info["local_video"] = os.path.join(work_dir, name)
                    break
    return info


def analyze_local(video_path: str, work_dir: str, threshold: float = 0.32, max_scenes: int = 24) -> dict:
    ffmpeg = find_binary("ffmpeg")
    ffprobe = find_binary("ffprobe")
    if not ffmpeg or not ffprobe:
        raise RuntimeError("ffmpeg/ffprobe unavailable.")
    os.makedirs(work_dir, exist_ok=True)
    probe_proc = subprocess.run(
        [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", video_path],
        capture_output=True, text=True, timeout=30,
    )
    probe = json.loads(probe_proc.stdout or "{}")
    vs = next((s for s in (probe.get("streams") or []) if s.get("codec_type") == "video"), {})
    aus = next((s for s in (probe.get("streams") or []) if s.get("codec_type") == "audio"), {})
    duration = float((probe.get("format") or {}).get("duration") or 0.0)
    width = int(vs.get("width") or 0)
    height = int(vs.get("height") or 0)

    # Cut detection
    sc_proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostats", "-i", video_path, "-an", "-sn",
         "-vf", f"select='gt(scene,{threshold})',showinfo", "-f", "null", "-"],
        capture_output=True, text=True, timeout=180,
    )
    cuts = [float(x) for x in re.findall(r"pts_time:([0-9.]+)", sc_proc.stderr or "") if float(x) > 0.08]
    cuts = sorted(set(round(c, 3) for c in cuts))[:max_scenes]
    bounds = [0.0] + [c for c in cuts if c < duration] + ([round(duration, 3)] if duration > 0 else [])

    kf_dir = os.path.join(work_dir, "frames")
    os.makedirs(kf_dir, exist_ok=True)
    scenes = []
    all_colors = []
    lumas = []
    for idx in range(max(0, len(bounds) - 1)):
        s, e = bounds[idx], bounds[idx + 1]
        if e - s <= 0.05:
            continue
        mid = round((s + e) / 2.0, 3)
        frame_path = os.path.join(kf_dir, f"scene_{idx:02d}.jpg")
        subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{mid:.3f}",
             "-i", video_path, "-frames:v", "1", "-vf", "scale='min(640,iw)':-2", "-q:v", "3", frame_path],
            timeout=30,
        )
        palette, luma = ([], None)
        if os.path.isfile(frame_path) and os.path.getsize(frame_path) > 0:
            palette, luma = dominant_palette(frame_path)
            all_colors.extend(palette)
            lumas.append(luma)
        scenes.append({
            "scene_index": idx,
            "start_s": round(s, 3),
            "end_s": round(e, 3),
            "duration_s": round(e - s, 3),
            "transition_in": "cut" if idx > 0 else "open",
            "keyframe": frame_path if os.path.isfile(frame_path) else None,
            "color_palette": palette,
            "mean_luma": luma,
            "camera_movement": "unknown (requires vision model or manual review)",
            "framing": "unknown (requires vision model or manual review)",
            "evidence_status": "observed_technical_only",
        })

    avg_shot = round(duration / max(1, len(scenes)), 3) if duration else 0.0
    cuts_per_min = round((max(0, len(scenes) - 1) / max(0.1, duration)) * 60.0, 2) if duration else 0.0
    overall_luma = round(sum(lumas) / len(lumas), 1) if lumas else None
    lighting_hint = (
        "high_key_bright" if (overall_luma or 0) > 160
        else "low_key_moody" if (overall_luma or 255) < 85
        else "balanced_mid_key"
    ) if overall_luma is not None else "unknown"

    return {
        "technical": {
            "width": width,
            "height": height,
            "aspect_ratio": "9:16" if height > width else ("16:9" if width > height else "1:1"),
            "duration_s": round(duration, 3),
            "video_codec": vs.get("codec_name"),
            "audio_codec": aus.get("codec_name"),
            "has_audio": bool(aus),
        },
        "scenes": scenes,
        "pacing": {
            "scene_count": len(scenes),
            "avg_shot_duration_s": avg_shot,
            "cuts_per_minute": cuts_per_min,
            "rhythm": "fast" if cuts_per_min > 25 else ("moderate" if cuts_per_min > 10 else "measured"),
        },
        "lighting": {"mean_luma": overall_luma, "hint": lighting_hint, "evidence_status": "inferred"},
        "color_palette": list(dict.fromkeys(all_colors))[:8],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze reference video into Video DNA JSON")
    parser.add_argument("--input", required=True, help="Local video file path or public URL")
    parser.add_argument("--work-dir", required=True, help="Isolated directory for reference analysis artifacts")
    parser.add_argument("--download", action="store_true", help="For URLs, download up to --max-seconds locally")
    parser.add_argument("--max-seconds", type=int, default=120)
    parser.add_argument("--scene-threshold", type=float, default=0.32)
    parser.add_argument("--out-json", default="")
    args = parser.parse_args()

    work_dir = os.path.abspath(args.work_dir)
    os.makedirs(work_dir, exist_ok=True)
    is_url = args.input.startswith(("http://", "https://"))

    meta = {}
    local_path = None
    transcript = []
    if is_url:
        meta = fetch_reference(args.input, work_dir, args.download, args.max_seconds)
        local_path = meta.get("local_video")
        transcript = meta.get("transcript") or []
    else:
        local_path = os.path.abspath(args.input)
        if not os.path.isfile(local_path):
            print(json.dumps({"ok": False, "error": f"File not found: {local_path}"}), file=sys.stderr)
            return 2

    analysis = analyze_local(local_path, work_dir, threshold=args.scene_threshold) if local_path else {
        "technical": {
            "width": meta.get("width") or 0,
            "height": meta.get("height") or 0,
            "duration_s": meta.get("duration_s") or 0,
        },
        "scenes": [],
        "pacing": {},
        "lighting": {"hint": "unknown", "evidence_status": "unknown"},
        "color_palette": [],
    }

    dna = {
        "schema": "cosmos.video_dna.v1",
        "ok": True,
        "source": {"input": args.input, "is_url": is_url, "metadata": {k: v for k, v in meta.items() if k != "transcript"}},
        **analysis,
        "transcript": transcript,
        "visual_style": {
            "palette": analysis.get("color_palette") or [],
            "lighting_hint": (analysis.get("lighting") or {}).get("hint", "unknown"),
            "animation_technique": "threejs_stylized_template_ready",
        },
        "production_profile": {
            "recommended_aspect": (analysis.get("technical") or {}).get("aspect_ratio") or "16:9",
            "recommended_fps": 30,
            "target_lufs": -14.0,
            "camera_direction_skill": "cinematic-skills",
            "renderer_skill": "threejs-skills",
            "originality_rule": "Create an original video inspired by pacing/structure only; never clone copyrighted content.",
        },
        "safeguards": {
            "usage": "reference_analysis_only_do_not_redistribute",
            "drm_bypass": False,
            "private_access": False,
            "auto_publish": False,
            "work_dir": work_dir,
        },
    }

    out_path = args.out_json or os.path.join(work_dir, "video_dna.json")
    Path(out_path).write_text(json.dumps(dna, indent=2, ensure_ascii=False), encoding="utf-8")
    dna["output_json"] = os.path.abspath(out_path)
    print(json.dumps(dna, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
