#!/usr/bin/env python3
"""Video QA / Watch Skill local inspection helper.

Inspects a rendered MP4 using FFmpeg/FFprobe + Pillow/numpy:
  - Technical stream & codec audit (H.264/AAC, resolution, fps, aspect, pix_fmt)
  - A/V sync delta check
  - EBU R128 loudness check (target ~-14 LUFS)
  - Freeze-frame and black-frame detection
  - Representative keyframe extraction + tiled contact sheet
  - Optional SRT caption timing validation
  - Outputs JSON + Markdown inspection report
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

from PIL import Image, ImageDraw

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BUNDLED_BIN = os.path.join(REPO_ROOT, "agent-skill-builder", "bin")


def find_binary(name: str) -> str | None:
    for folder in [os.environ.get("DENNIS_FFMPEG_DIR", ""), BUNDLED_BIN]:
        if folder:
            cand = os.path.join(folder, name)
            if os.path.isfile(cand) and os.access(cand, os.X_OK):
                return cand
    return shutil.which(name)


def parse_fps(rate: str | None) -> float:
    if not rate:
        return 0.0
    if "/" in str(rate):
        a, b = str(rate).split("/", 1)
        try:
            return round(float(a) / float(b), 3) if float(b) else 0.0
        except (TypeError, ValueError):
            return 0.0
    try:
        return round(float(rate), 3)
    except (TypeError, ValueError):
        return 0.0


def parse_srt_range(srt_path: str) -> tuple[int, float, float]:
    text = Path(srt_path).read_text(encoding="utf-8-sig", errors="replace")
    pat = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)")
    def _s(h, m, s, ms):
        return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")[:3]) / 1000.0
    starts, ends = [], []
    for match in pat.finditer(text):
        g = match.groups()
        starts.append(_s(*g[:4]))
        ends.append(_s(*g[4:]))
    if not starts:
        return 0, 0.0, 0.0
    return len(starts), min(starts), max(ends)


def build_contact_sheet(frame_paths: list[tuple[float, str]], out_path: str, cols: int = 3) -> str | None:
    if not frame_paths:
        return None
    thumbs = []
    for ts, fp in frame_paths:
        if not os.path.isfile(fp):
            continue
        im = Image.open(fp).convert("RGB")
        im.thumbnail((480, 480))
        draw = ImageDraw.Draw(im)
        draw.rectangle([0, 0, 92, 22], fill=(0, 0, 0))
        draw.text((6, 4), f"{ts:05.2f}s", fill=(255, 255, 255))
        thumbs.append(im)
    if not thumbs:
        return None
    tw = max(t.width for t in thumbs)
    th = max(t.height for t in thumbs)
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (tw * min(cols, len(thumbs)), th * rows), (18, 22, 30))
    for i, im in enumerate(thumbs):
        r, c = divmod(i, cols)
        sheet.paste(im, (c * tw + (tw - im.width) // 2, r * th + (th - im.height) // 2))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    sheet.save(out_path, quality=90)
    return os.path.abspath(out_path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect rendered MP4 and emit QA report")
    parser.add_argument("--video", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--expected-width", type=int, default=0)
    parser.add_argument("--expected-height", type=int, default=0)
    parser.add_argument("--expected-fps", type=float, default=0.0)
    parser.add_argument("--target-lufs", type=float, default=-14.0)
    parser.add_argument("--srt", default="")
    parser.add_argument("--keyframes", type=int, default=6)
    args = parser.parse_args()

    ffmpeg = find_binary("ffmpeg")
    ffprobe = find_binary("ffprobe")
    if not ffmpeg or not ffprobe:
        print(json.dumps({"ok": False, "error": "ffmpeg or ffprobe missing"}), file=sys.stderr)
        return 2

    video = os.path.abspath(args.video)
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)

    probe_proc = subprocess.run(
        [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", video],
        capture_output=True, text=True, timeout=30,
    )
    if probe_proc.returncode != 0:
        print(json.dumps({"ok": False, "error": probe_proc.stderr.strip()}), file=sys.stderr)
        return 1
    probe = json.loads(probe_proc.stdout or "{}")
    streams = probe.get("streams") or []
    vs = next((s for s in streams if s.get("codec_type") == "video"), None)
    aus = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = probe.get("format") or {}

    duration = float(fmt.get("duration") or 0.0)
    v_dur = float((vs or {}).get("duration") or duration)
    a_dur = float((aus or {}).get("duration") or 0.0)
    fps = parse_fps((vs or {}).get("avg_frame_rate") or (vs or {}).get("r_frame_rate"))
    width = int((vs or {}).get("width") or 0)
    height = int((vs or {}).get("height") or 0)

    checks: list[dict] = []
    suggestions: list[str] = []

    checks.append({
        "name": "video_stream",
        "status": "pass" if vs else "fail",
        "detail": f"{vs.get('codec_name')} {width}x{height} {vs.get('pix_fmt')} @ {fps}fps" if vs else "No video stream",
    })
    checks.append({
        "name": "audio_stream",
        "status": "pass" if aus else "fail",
        "detail": f"{aus.get('codec_name')} {aus.get('sample_rate')}Hz {aus.get('channels')}ch" if aus else "No audio stream",
    })
    if args.expected_width and args.expected_height:
        ok = (width == args.expected_width and height == args.expected_height)
        checks.append({
            "name": "resolution",
            "status": "pass" if ok else "fail",
            "detail": f"got {width}x{height}, expected {args.expected_width}x{args.expected_height}",
        })
        if not ok:
            suggestions.append(f"Re-render/assemble at {args.expected_width}x{args.expected_height}.")
    if args.expected_fps and fps:
        ok = abs(fps - args.expected_fps) <= 1.0
        checks.append({
            "name": "fps",
            "status": "pass" if ok else "warn",
            "detail": f"got {fps}, expected {args.expected_fps}",
        })
    if vs and aus and v_dur and a_dur:
        delta = abs(v_dur - a_dur)
        checks.append({
            "name": "av_sync",
            "status": "pass" if delta <= 0.5 else ("warn" if delta <= 1.5 else "fail"),
            "detail": f"video={v_dur:.3f}s audio={a_dur:.3f}s delta={delta:.3f}s",
        })
        if delta > 0.5:
            suggestions.append("Trim frames or audio so narration and picture lengths match within 0.5s.")

    # Freeze + black detect
    qa_proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", video, "-vf", "freezedetect=n=0.0005:d=0.6,blackdetect=d=0.1", "-an", "-f", "null", "-"],
        capture_output=True, text=True, timeout=180,
    )
    freezes = [float(x) for x in re.findall(r"freeze_start:\s*([0-9.]+)", qa_proc.stderr or "")]
    blacks = [float(x) for x in re.findall(r"black_start:([0-9.]+)", qa_proc.stderr or "")]
    checks.append({
        "name": "freeze_frames",
        "status": "pass" if not freezes else "warn",
        "detail": f"{len(freezes)} frozen span(s)" + (f" at {freezes[:5]}" if freezes else ""),
    })
    checks.append({
        "name": "black_frames",
        "status": "pass" if not blacks else "warn",
        "detail": f"{len(blacks)} black span(s)" + (f" at {blacks[:5]}" if blacks else ""),
    })
    if freezes:
        suggestions.append("Add subtle camera creep or idle motion so shots never freeze for >=0.6s.")
    if blacks:
        suggestions.append("Check scene transitions or canvas init for black frames.")

    # Loudness check
    lufs = None
    if aus:
        lu_proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-i", video, "-af", "ebur128=framelog=verbose", "-f", "null", "-"],
            capture_output=True, text=True, timeout=180,
        )
        m = re.findall(r"I:\s+(-?\d+(?:\.\d+)?)\s+LUFS", lu_proc.stderr or "")
        if m:
            lufs = float(m[-1])
            diff = abs(lufs - args.target_lufs)
            checks.append({
                "name": "loudness",
                "status": "pass" if diff <= 2.0 else "warn",
                "detail": f"measured {lufs:.1f} LUFS (target {args.target_lufs:.1f} LUFS)",
            })
            if diff > 2.0:
                suggestions.append(f"Re-normalize audio toward {args.target_lufs:.1f} LUFS with ffmpeg loudnorm.")

    # Optional SRT timing check
    if args.srt and os.path.isfile(args.srt):
        cue_count, first_t, last_t = parse_srt_range(args.srt)
        if cue_count == 0:
            checks.append({"name": "captions_srt", "status": "fail", "detail": "No valid SRT cues found"})
        elif duration and last_t > duration + 1.0:
            checks.append({"name": "captions_srt", "status": "warn", "detail": f"Last cue {last_t:.2f}s exceeds video {duration:.2f}s"})
            suggestions.append("Regenerate captions or extend video to cover the final spoken cue.")
        else:
            checks.append({"name": "captions_srt", "status": "pass", "detail": f"{cue_count} cue(s) spanning {first_t:.2f}s-{last_t:.2f}s"})

    # Keyframe extraction
    kf_dir = os.path.join(out_dir, "keyframes")
    os.makedirs(kf_dir, exist_ok=True)
    frame_pairs: list[tuple[float, str]] = []
    n_kf = max(1, min(12, args.keyframes))
    if duration > 0:
        for i in range(n_kf):
            ts = round(duration * (i + 0.5) / n_kf, 3)
            out_jpg = os.path.join(kf_dir, f"kf_{i:02d}.jpg")
            subprocess.run(
                [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{ts:.3f}",
                 "-i", video, "-frames:v", "1", "-q:v", "3", out_jpg],
                timeout=30,
            )
            if os.path.isfile(out_jpg) and os.path.getsize(out_jpg) > 0:
                frame_pairs.append((ts, out_jpg))

    contact_sheet = build_contact_sheet(frame_pairs, os.path.join(out_dir, "qa_sheet.jpg"))

    has_fail = any(c["status"] == "fail" for c in checks)
    has_warn = any(c["status"] == "warn" for c in checks)
    verdict = "fail" if has_fail else ("warn" if has_warn else "pass")

    report = {
        "ok": not has_fail,
        "verdict": verdict,
        "video": video,
        "technical": {
            "width": width,
            "height": height,
            "fps": fps,
            "duration_s": round(duration, 3),
            "video_codec": (vs or {}).get("codec_name"),
            "audio_codec": (aus or {}).get("codec_name"),
            "pix_fmt": (vs or {}).get("pix_fmt"),
            "lufs": lufs,
            "size_bytes": os.path.getsize(video),
        },
        "checks": checks,
        "freezes_at_s": freezes,
        "blacks_at_s": blacks,
        "keyframes": [{"t": t, "path": p} for t, p in frame_pairs],
        "contact_sheet": contact_sheet,
        "suggestions": suggestions,
    }
    json_path = os.path.join(out_dir, "qa_report.json")
    Path(json_path).write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_lines = [
        f"# Video QA Inspection Report — {verdict.upper()}",
        "",
        f"- **File:** `{os.path.basename(video)}` ({width}x{height}, {fps} fps, {duration:.2f}s)",
        f"- **Video / Audio:** `{(vs or {}).get('codec_name')}` / `{(aus or {}).get('codec_name')}`",
        f"- **Loudness:** `{lufs:.1f} LUFS`" if lufs is not None else "- **Loudness:** unavailable",
        f"- **Contact Sheet:** `{contact_sheet}`" if contact_sheet else "",
        "",
        "## Checks",
        "",
        "| Check | Status | Detail |",
        "|---|---|---|",
    ]
    for c in checks:
        md_lines.append(f"| {c['name']} | **{c['status'].upper()}** | {c['detail']} |")
    if suggestions:
        md_lines.extend(["", "## Suggested Corrections", ""])
        for s in suggestions:
            md_lines.append(f"- {s}")
    md_path = os.path.join(out_dir, "qa_report.md")
    Path(md_path).write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    report["report_json"] = json_path
    report["report_md"] = md_path
    print(json.dumps(report, indent=2))
    return 1 if has_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
