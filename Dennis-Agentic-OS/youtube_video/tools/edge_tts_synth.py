#!/usr/bin/env python3
"""Edge TTS voiceover generator with verified WordBoundary timing metadata.

Designed for DENNIS Agent OS -> COSMOS YouTube Division -> GENESIS.
Runs inside the isolated ``youtube_video/.venv`` (no main-OS deps needed).

Outputs:
  - Audio file (MP3)
  - Timing JSON with real ``WordBoundary`` timestamps when provided by Edge TTS,
    or clearly labelled ``sentence_fallback`` syllable-distributed timings if
    the service only returns ``SentenceBoundary`` events.
  - SRT captions synchronized to the narration.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path

TICKS_PER_SECOND = 10_000_000.0  # 100-nanosecond units used by Edge TTS


def _syllables(word: str) -> int:
    cleaned = re.sub(r"[^a-z]", "", word.lower())
    if not cleaned:
        return 1
    if any(ch.isdigit() for ch in word):
        return 2
    groups = re.findall(r"[aeiouy]+", cleaned)
    count = len(groups)
    if cleaned.endswith("e") and count > 1 and not cleaned.endswith("le"):
        count -= 1
    return max(1, count)


def _format_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def _distribute_sentence_words(sentence: str, start: float, end: float) -> list[dict]:
    tokens = [tok for tok in sentence.strip().split() if tok]
    if not tokens:
        return []
    duration = max(0.05, end - start)
    weights = [_syllables(tok) for tok in tokens]
    total_w = float(sum(weights)) or 1.0
    cursor = start
    items = []
    for tok, weight in zip(tokens, weights):
        span = duration * (weight / total_w)
        items.append({
            "word": tok,
            "start": round(cursor, 3),
            "end": round(cursor + span, 3),
            "duration": round(span, 3),
            "source": "sentence_fallback",
        })
        cursor += span
    return items


def build_srt_cues(words: list[dict], max_words: int = 6, max_duration: float = 3.2) -> list[dict]:
    """Group word timestamps into readable YouTube / Shorts caption cues."""
    # Merge lone punctuation tokens (e.g. "." in "Three.js") onto the previous word.
    merged: list[dict] = []
    for word in words:
        tok = word["word"].strip()
        if not tok:
            continue
        if merged and re.fullmatch(r"[.,;:!?\"'”’)]+", tok):
            merged[-1] = {**merged[-1], "word": merged[-1]["word"] + tok, "end": word["end"]}
        else:
            merged.append(dict(word))

    cues: list[dict] = []
    bucket: list[dict] = []
    for idx, word in enumerate(merged):
        bucket.append(word)
        dur = bucket[-1]["end"] - bucket[0]["start"]
        ends_sentence = bool(re.search(r"[.!?][\"'”’)]*$", word["word"]))
        # Do not break on abbreviations like "Three.js" where Edge splits "."
        next_word = merged[idx + 1]["word"] if idx + 1 < len(merged) else ""
        if word["word"].endswith(".") and next_word and next_word[0].islower():
            ends_sentence = False
        if len(bucket) >= max_words or dur >= max_duration or ends_sentence:
            cues.append({
                "index": len(cues) + 1,
                "start": round(bucket[0]["start"], 3),
                "end": round(max(bucket[-1]["end"], bucket[0]["start"] + 0.12), 3),
                "text": " ".join(w["word"] for w in bucket),
            })
            bucket = []
    if bucket:
        cues.append({
            "index": len(cues) + 1,
            "start": round(bucket[0]["start"], 3),
            "end": round(max(bucket[-1]["end"], bucket[0]["start"] + 0.12), 3),
            "text": " ".join(w["word"] for w in bucket),
        })
    return cues


def cues_to_srt(cues: list[dict]) -> str:
    blocks = []
    for cue in cues:
        blocks.append(
            f"{cue['index']}\n"
            f"{_format_srt_time(cue['start'])} --> {_format_srt_time(cue['end'])}\n"
            f"{cue['text']}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


async def list_voices_async(lang_prefix: str = "") -> list[dict]:
    import edge_tts

    voices = await edge_tts.list_voices()
    prefix = (lang_prefix or "").strip().lower()
    out = []
    for v in voices:
        locale = str(v.get("Locale") or "")
        if prefix and not locale.lower().startswith(prefix):
            continue
        out.append({
            "short_name": v.get("ShortName"),
            "name": v.get("FriendlyName") or v.get("Name"),
            "locale": locale,
            "gender": v.get("Gender"),
            "categories": (v.get("VoiceTag") or {}).get("ContentCategories", []),
            "personalities": (v.get("VoiceTag") or {}).get("VoicePersonalities", []),
        })
    return out


async def synthesize_async(
    text: str,
    voice: str,
    out_audio: str,
    rate: str = "+0%",
    pitch: str = "+0Hz",
    volume: str = "+0%",
    words_per_cue: int = 6,
) -> dict:
    import edge_tts

    clean_text = (text or "").strip()
    if not clean_text:
        raise ValueError("Narration text is empty.")

    os.makedirs(os.path.dirname(os.path.abspath(out_audio)), exist_ok=True)

    # Edge TTS v7+ defaults to SentenceBoundary unless boundary="WordBoundary" is requested.
    try:
        communicate = edge_tts.Communicate(
            clean_text, voice, rate=rate, pitch=pitch, volume=volume, boundary="WordBoundary"
        )
        requested_boundary = "WordBoundary"
    except TypeError:
        communicate = edge_tts.Communicate(
            clean_text, voice, rate=rate, pitch=pitch, volume=volume
        )
        requested_boundary = "default"

    audio_bytes = bytearray()
    raw_words: list[dict] = []
    raw_sentences: list[dict] = []

    async for chunk in communicate.stream():
        ctype = chunk.get("type")
        if ctype == "audio":
            audio_bytes.extend(chunk.get("data") or b"")
        elif ctype == "WordBoundary":
            start = float(chunk.get("offset") or 0) / TICKS_PER_SECOND
            duration = float(chunk.get("duration") or 0) / TICKS_PER_SECOND
            raw_words.append({
                "word": str(chunk.get("text") or "").strip(),
                "start": round(start, 3),
                "end": round(start + max(duration, 0.02), 3),
                "duration": round(max(duration, 0.02), 3),
                "source": "word_boundary",
            })
        elif ctype == "SentenceBoundary":
            start = float(chunk.get("offset") or 0) / TICKS_PER_SECOND
            duration = float(chunk.get("duration") or 0) / TICKS_PER_SECOND
            raw_sentences.append({
                "text": str(chunk.get("text") or "").strip(),
                "start": round(start, 3),
                "end": round(start + max(duration, 0.05), 3),
                "duration": round(max(duration, 0.05), 3),
            })

    if not audio_bytes:
        raise RuntimeError("Edge TTS returned empty audio stream.")

    with open(out_audio, "wb") as fh:
        fh.write(audio_bytes)

    if raw_words:
        timing_mode = "word_boundary"
        words = [w for w in raw_words if w["word"]]
    elif raw_sentences:
        timing_mode = "sentence_fallback"
        words = []
        for s in raw_sentences:
            words.extend(_distribute_sentence_words(s["text"], s["start"], s["end"]))
    else:
        timing_mode = "unavailable"
        words = []

    total_duration = 0.0
    if words:
        total_duration = max(total_duration, words[-1]["end"])
    if raw_sentences:
        total_duration = max(total_duration, raw_sentences[-1]["end"])

    cues = build_srt_cues(words, max_words=words_per_cue) if words else []
    srt_text = cues_to_srt(cues)

    return {
        "ok": True,
        "engine": "edge-tts",
        "voice": voice,
        "rate": rate,
        "pitch": pitch,
        "volume": volume,
        "requested_boundary": requested_boundary,
        "timing_mode": timing_mode,
        "audio_path": os.path.abspath(out_audio),
        "audio_bytes": len(audio_bytes),
        "text": clean_text,
        "word_count": len(words),
        "sentence_count": len(raw_sentences),
        "duration_estimate_s": round(total_duration, 3),
        "words": words,
        "sentences": raw_sentences,
        "cues": cues,
        "srt": srt_text,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Edge TTS voiceover + WordBoundary timing tool")
    parser.add_argument("--list-voices", action="store_true", help="List available voices as JSON")
    parser.add_argument("--lang", default="", help="Locale prefix filter (e.g. en, en-US, tl)")
    parser.add_argument("--text", default="", help="Text to synthesize")
    parser.add_argument("--text-file", default="", help="Path to UTF-8 text file")
    parser.add_argument("--voice", default="en-US-AndrewMultilingualNeural", help="Edge TTS voice ShortName")
    parser.add_argument("--rate", default="+0%")
    parser.add_argument("--pitch", default="+0Hz")
    parser.add_argument("--volume", default="+0%")
    parser.add_argument("--words-per-cue", type=int, default=6)
    parser.add_argument("--out-audio", default="voice.mp3")
    parser.add_argument("--out-timing", default="")
    parser.add_argument("--out-srt", default="")
    args = parser.parse_args()

    if args.list_voices:
        voices = asyncio.run(list_voices_async(args.lang))
        print(json.dumps({"ok": True, "count": len(voices), "voices": voices}, ensure_ascii=False, indent=2))
        return 0

    text = args.text
    if args.text_file:
        text = Path(args.text_file).read_text(encoding="utf-8")
    if not text.strip():
        print(json.dumps({"ok": False, "error": "Provide --text or --text-file"}), file=sys.stderr)
        return 2

    try:
        result = asyncio.run(synthesize_async(
            text=text,
            voice=args.voice,
            out_audio=args.out_audio,
            rate=args.rate,
            pitch=args.pitch,
            volume=args.volume,
            words_per_cue=max(1, args.words_per_cue),
        ))
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1

    if args.out_timing:
        os.makedirs(os.path.dirname(os.path.abspath(args.out_timing)), exist_ok=True)
        Path(args.out_timing).write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    if args.out_srt:
        os.makedirs(os.path.dirname(os.path.abspath(args.out_srt)), exist_ok=True)
        Path(args.out_srt).write_text(result["srt"], encoding="utf-8")

    summary = {k: v for k, v in result.items() if k not in ("srt", "words", "sentences", "cues")}
    summary["out_timing"] = os.path.abspath(args.out_timing) if args.out_timing else None
    summary["out_srt"] = os.path.abspath(args.out_srt) if args.out_srt else None
    summary["sample_words"] = result["words"][:5]
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
