#!/usr/bin/env python3
"""FFmpeg assembler for COSMOS YouTube Division / GENESIS.

Reuses the existing bundled ``agent-skill-builder/bin/{ffmpeg,ffprobe}``
binaries (or DENNIS_FFMPEG_DIR / PATH). Produces YouTube-compatible H.264/AAC
MP4 files in 16:9 (1920x1080) or 9:16 (1080x1920) with EBU R128 loudness
normalization targeting -14 LUFS and optional burned-in SRT captions.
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

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BUNDLED_BIN = os.path.join(REPO_ROOT, "agent-skill-builder", "bin")


def find_binary(name: str) -> str | None:
    for folder in [os.environ.get("DENNIS_FFMPEG_DIR", ""), BUNDLED_BIN]:
        if folder:
            cand = os.path.join(folder, name)
            if os.path.isfile(cand) and os.access(cand, os.X_OK):
                return cand
    return shutil.which(name)


def escape_filter_path(path: str) -> str:
    return str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def probe_media(ffprobe: str, path: str) -> dict:
    proc = subprocess.run(
        [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
        capture_output=True, text=True, timeout=30,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {proc.stderr.strip()[:300]}")
    return json.loads(proc.stdout or "{}")


def measure_lufs(ffmpeg: str, path: str) -> float | None:
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", path, "-af", "ebur128=framelog=verbose", "-f", "null", "-"],
        capture_output=True, text=True, timeout=120,
    )
    matches = re.findall(r"I:\s+(-?\d+(?:\.\d+)?)\s+LUFS", proc.stderr or "")
    return float(matches[-1]) if matches else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Assemble rendered frames + audio + captions into MP4")
    parser.add_argument("--frames-dir", required=True)
    parser.add_argument("--frame-pattern", default="f%04d.jpg")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--voiceover", default="", help="Narration audio file (mp3/wav)")
    parser.add_argument("--sfx", default="", help="Optional SFX audio bed")
    parser.add_argument("--sfx-gain", type=float, default=0.45)
    parser.add_argument("--music", default="", help="Optional background music bed")
    parser.add_argument("--music-gain", type=float, default=0.20)
    parser.add_argument("--srt", default="", help="Optional SRT captions to burn in")
    parser.add_argument("--lufs", type=float, default=-14.0, help="Target integrated loudness (LUFS)")
    parser.add_argument("--preset", default="medium")
    parser.add_argument("--crf", type=int, default=20)
    parser.add_argument("--out", required=True, help="Output MP4 path")
    parser.add_argument("--cleanup-frames", action="store_true", help="Remove frames-dir after verified export")
    args = parser.parse_args()

    ffmpeg = find_binary("ffmpeg")
    ffprobe = find_binary("ffprobe")
    if not ffmpeg or not ffprobe:
        print(json.dumps({"ok": False, "error": "ffmpeg or ffprobe not found"}), file=sys.stderr)
        return 2

    frames_dir = os.path.abspath(args.frames_dir)
    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    inputs = ["-framerate", str(args.fps), "-i", os.path.join(frames_dir, args.frame_pattern)]
    next_idx = 1
    filters: list[str] = []

    vf = (
        f"[0:v]scale={args.width}:{args.height}:force_original_aspect_ratio=decrease,"
        f"pad={args.width}:{args.height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p"
    )
    if args.srt and os.path.isfile(args.srt):
        # Adapt font size cleanly between landscape (16:9) and vertical (9:16).
        is_vertical = args.height > args.width
        font_size = 18 if is_vertical else 22
        margin_v = 72 if is_vertical else 34
        style = (
            f"FontSize={font_size},PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
            f"BorderStyle=1,Outline=2,Shadow=1,Alignment=2,MarginV={margin_v}"
        )
        vf += f",subtitles=filename='{escape_filter_path(os.path.abspath(args.srt))}':force_style='{style}'"
        captions_burned = True
    else:
        captions_burned = False
    filters.append(vf + "[vout]")

    audio_labels: list[str] = []
    if args.voiceover and os.path.isfile(args.voiceover):
        inputs += ["-i", os.path.abspath(args.voiceover)]
        filters.append(f"[{next_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[avoice]")
        audio_labels.append("[avoice]")
        next_idx += 1
    if args.sfx and os.path.isfile(args.sfx):
        inputs += ["-i", os.path.abspath(args.sfx)]
        filters.append(
            f"[{next_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"volume={args.sfx_gain:.3f}[asfx]"
        )
        audio_labels.append("[asfx]")
        next_idx += 1
    if args.music and os.path.isfile(args.music):
        inputs += ["-i", os.path.abspath(args.music)]
        filters.append(
            f"[{next_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"volume={args.music_gain:.3f}[amusic]"
        )
        audio_labels.append("[amusic]")
        next_idx += 1

    if not audio_labels:
        # Insert silent track so output is always a valid YouTube MP4 with audio stream.
        inputs += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
        filters.append(f"[{next_idx}:a]aformat=sample_fmts=fltp:channel_layouts=stereo[aout]")
        lufs_applied = False
    elif len(audio_labels) == 1:
        filters.append(f"{audio_labels[0]}loudnorm=I={args.lufs:.1f}:TP=-1.5:LRA=11[aout]")
        lufs_applied = True
    else:
        filters.append(
            f"{''.join(audio_labels)}amix=inputs={len(audio_labels)}:duration=first:normalize=0:dropout_transition=0,"
            f"loudnorm=I={args.lufs:.1f}:TP=-1.5:LRA=11[aout]"
        )
        lufs_applied = True

    cmd = [
        ffmpeg, "-hide_banner", "-y",
        *inputs,
        "-filter_complex", ";".join(filters),
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", args.preset, "-crf", str(args.crf),
        "-pix_fmt", "yuv420p", "-r", str(args.fps),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-shortest", "-movflags", "+faststart",
        out_path,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if proc.returncode != 0:
        print(json.dumps({
            "ok": False,
            "error": (proc.stderr or "ffmpeg failed").strip()[-800:],
        }, indent=2), file=sys.stderr)
        return 1

    probed = probe_media(ffprobe, out_path)
    streams = probed.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    a = next((s for s in streams if s.get("codec_type") == "audio"), {})
    v_dur = float(v.get("duration") or probed.get("format", {}).get("duration") or 0)
    a_dur = float(a.get("duration") or 0)
    lufs = measure_lufs(ffmpeg, out_path) if lufs_applied else None

    cleaned = False
    if args.cleanup_frames and os.path.isfile(out_path) and os.path.getsize(out_path) > 0:
        shutil.rmtree(frames_dir, ignore_errors=True)
        cleaned = True

    report = {
        "ok": True,
        "output_path": out_path,
        "size_bytes": os.path.getsize(out_path),
        "width": int(v.get("width") or 0),
        "height": int(v.get("height") or 0),
        "video_codec": v.get("codec_name"),
        "pix_fmt": v.get("pix_fmt"),
        "fps": v.get("avg_frame_rate"),
        "audio_codec": a.get("codec_name"),
        "sample_rate": int(a.get("sample_rate") or 0),
        "duration_s": round(float(probed.get("format", {}).get("duration") or 0), 3),
        "video_duration_s": round(v_dur, 3),
        "audio_duration_s": round(a_dur, 3),
        "av_sync_delta_s": round(abs(v_dur - a_dur), 3) if (v_dur and a_dur) else 0.0,
        "lufs_target": args.lufs if lufs_applied else None,
        "lufs_measured": lufs,
        "captions_burned": captions_burned,
        "frames_cleaned": cleaned,
        "ffmpeg": ffmpeg,
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
