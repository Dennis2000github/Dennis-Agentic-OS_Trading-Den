"""GENESIS local WebGL render engine — the Antigravity-style pipeline.

Implements the three-part production system for YouTube-topic projects:

* Part 0 — readiness: honest audit of the six core tools (Node+npm, Python
  venv, edge-tts, FFmpeg, headless Chrome+Playwright, yt-dlp) and the five
  production skills (threejs-skills, rea-video, video-watch-qa,
  cinematic-skills, webapp-testing) already installed in the Vault.
* Part 1 — style: the project's chosen video-style skill resolves to a
  machine-readable preset (palette + cinematic camera language) that drives
  the Three.js scene engine.
* Part 2 — production: edge-tts voiceover with millisecond word timing →
  Three.js scene build (word-synced beats) → headless-Chrome WebGL QA gate
  (webapp-testing) → resumable frame capture → FFmpeg assembly mastered to
  −14 LUFS with burned captions → video QA (watch skill).

Every stage reports REAL progress; every failure is an honest RenderError so
the caller (genesis_render) can fall back to the stills pipeline visibly.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import time

from . import genesis_style_presets as presets
from . import studio_media

# Long-form narration is impractical for headless frame capture (a 12-minute
# 30fps video is ~21k frames). Above this cap the stills pipeline renders.
WEBGL_MAX_SECONDS = 180.0

CORE_TOOLS = ("node", "python_venv", "edge_tts", "ffmpeg", "chrome")
CORE_SKILLS = ("threejs-skills", "rea-video", "video-watch-qa", "cinematic-skills", "webapp-testing")


class WebGLUnavailable(Exception):
    """The local WebGL pipeline cannot run on this machine right now."""


def readiness():
    """Part Zero — the honest Ready/Missing checklist with versions."""
    from . import youtube_production

    status = youtube_production.tool_status()
    tools = status.get("tools") or {}
    missing_tools = []
    versions = {}
    for name in CORE_TOOLS:
        entry = tools.get(name) or {}
        versions[name] = entry.get("version") or entry.get("path")
        if not entry.get("available"):
            missing_tools.append(name)
    skills_report = youtube_production.list_production_skills()
    found = {row.get("name") for row in skills_report.get("skills") or []}
    missing_skills = [name for name in CORE_SKILLS if name not in found]
    return {
        "ok": True,
        "engine": "local-webgl",
        "webgl_ready": not missing_tools and not missing_skills,
        "tools": {name: {"available": bool((tools.get(name) or {}).get("available")),
                         "version": versions.get(name)} for name in CORE_TOOLS},
        "skills": {
            "required": list(CORE_SKILLS),
            "installed": [name for name in CORE_SKILLS if name in found],
            "missing": missing_skills,
        },
        "missing_tools": missing_tools,
        "max_duration_seconds": WEBGL_MAX_SECONDS,
    }


def _require_ready():
    report = readiness()
    if not report["webgl_ready"]:
        bits = []
        if report["missing_tools"]:
            bits.append("tools: %s" % ", ".join(report["missing_tools"]))
        if report["skills"]["missing"]:
            bits.append("skills: %s" % ", ".join(report["skills"]["missing"]))
        raise WebGLUnavailable(
            "The local WebGL pipeline is not ready — missing %s." % " | ".join(bits))
    return report


def _narration_of(project):
    from . import youtube_scripts

    return "\n\n".join(
        cleaned
        for cleaned in (
            youtube_scripts.clean_narration(scene.get("description"))
            for scene in (project.get("scenes") or [])
        )
        if cleaned
    ).strip()


def _narration_estimate_seconds(narration):
    words = len(str(narration or "").split())
    return words / 2.5  # ~150 spoken words per minute


def _project_style_skill(project):
    source = project.get("source") or {}
    snapshot = source.get("config_snapshot") or {}
    return (source.get("style_skill_id")
            or snapshot.get("style_skill_id")
            or None)


def _project_voice(project):
    from . import youtube_production

    snapshot = (project.get("source") or {}).get("config_snapshot") or {}
    return youtube_production.resolve_edge_voice(snapshot.get("voice"))


def _profile_for_aspect(aspect):
    from . import youtube_production

    if str(aspect or "").strip() == "9:16":
        return youtube_production.PROFILES["youtube_shorts_1080p"]
    return youtube_production.PROFILES["youtube_landscape_1080p"]


def render_webgl(render_id, project, progress):
    """Run the full local WebGL pipeline; returns the finished mp4 bytes.

    ``progress(percent, detail)`` receives real execution milestones. Raises
    WebGLUnavailable (pre-flight) or RenderError (mid-flight) honestly.
    """
    from . import genesis_render as base
    from . import youtube_production

    _require_ready()
    project_id = project["id"]
    title = project.get("title") or "Production"
    settings = project.get("settings") or {}
    aspect = settings.get("aspect_ratio") or "16:9"
    profile = _profile_for_aspect(aspect)
    width = int(settings.get("width") or profile["width"])
    height = int(settings.get("height") or profile["height"])
    fps = int(settings.get("fps") or profile["fps"])

    narration = _narration_of(project)
    if not narration:
        raise base.RenderError("webgl_no_narration", "The project has no narration text to render.")
    estimate = _narration_estimate_seconds(narration)
    if estimate > WEBGL_MAX_SECONDS:
        raise WebGLUnavailable(
            "Narration is ~%ds (cap %ds) — frame capture is impractical; the stills pipeline renders long-form."
            % (int(estimate), int(WEBGL_MAX_SECONDS)))

    job_id = "gp-%s-%d" % (project_id, int(time.time()))
    job_dir = os.path.join(youtube_production.OUTPUT_ROOT, "jobs", job_id)
    scene_dir = os.path.join(job_dir, "scene")
    frames_dir = os.path.join(job_dir, "frames")
    qa_dir = os.path.join(job_dir, "qa")
    os.makedirs(job_dir, exist_ok=True)

    selection = youtube_production.resolve_voiceover_selection(project)
    voice = str(selection.get("voice_id") or "")
    provider = str(selection.get("provider") or "edge")
    model_id = str(selection.get("model_id") or "")

    def _provider_label(pid):
        return "edge-tts" if pid == "edge" else str(pid or "tts")

    # Stage 2 — voiceover through the resolved TTS provider/model/voice.
    progress(12, "Synthesizing the narration voiceover (%s · %s · %s)." % (
        _provider_label(provider), model_id or "default model", voice or "default voice"))

    def _voice_progress(detail):
        progress(12, detail)

    audio_dir = os.path.join(job_dir, "audio")
    vo = youtube_production.synthesize_project_voiceover(
        project, narration[:30000], out_dir=audio_dir,
        on_progress=_voice_progress)
    selection = vo.get("selection") or selection
    provider = str(vo.get("provider") or selection.get("provider") or "edge")
    model_id = str(vo.get("model_id") or selection.get("model_id") or "")
    voice = str(vo.get("voice") or vo.get("requested_voice") or selection.get("voice_id") or "")
    vo_audio = vo.get("audio_path") or ""
    if not vo_audio or not os.path.isfile(vo_audio):
        vo_out_dir = vo.get("out_dir") or audio_dir
        for candidate_name in ("voice.mp3", "voice.wav", "voice.m4a", "voice.ogg"):
            candidate = os.path.join(vo_out_dir, candidate_name)
            if os.path.isfile(candidate):
                vo_audio = candidate
                break
    if not vo_audio or not os.path.isfile(vo_audio):
        raise base.RenderError("voiceover_failed", "Voiceover synthesis produced no audio file.")
    duration_s = max(1.0, float(vo.get("duration_estimate_s") or 3.0))
    total_frames = max(10, int(round(duration_s * fps)))

    # Attach the voiceover + SRT to the project first: a mid-pipeline failure
    # falls back to the stills engine WITHOUT re-synthesizing or losing audio.
    _attach_voiceover(
        project, vo_audio, vo.get("out_srt"),
        provider=provider, model_id=model_id, voice_id=voice,
        content_type=vo.get("content_type"))

    # Stage 3 — build the style-driven Three.js scene engine.
    progress(24, "Building the style scene engine (threejs-skills).")
    style_skill_id = _project_style_skill(project)
    preset = presets.preset_for(style_skill_id)
    if os.path.isdir(scene_dir):
        shutil.rmtree(scene_dir)
    shutil.copytree(youtube_production.YV_TEMPLATE_DIR, scene_dir)
    camera_keys = youtube_production.build_camera_plan(
        preset["camera_moves"], aspect_ratio=aspect)
    timing_words = []
    timing_path = vo.get("out_timing")
    if timing_path and os.path.isfile(timing_path):
        try:
            with open(timing_path, "r", encoding="utf-8") as handle:
                timing_words = json.load(handle).get("words", [])
        except (OSError, ValueError):
            timing_words = []
    beats = []
    for beat_index, scene in enumerate(project.get("scenes") or []):
        if not isinstance(scene, dict):
            continue
        beats.append({
            "index": beat_index,
            "id": str(scene.get("id") or "scene-%d" % (beat_index + 1)),
            "title": str(scene.get("title") or "")[:180],
            "text": str(scene.get("description") or "")[:1200],
            "kind": str(scene.get("kind") or "image"),
            "duration_hint": scene.get("duration_hint"),
        })
    scene_config = {
        "title": title[:80],
        "subtitle": preset["caption_mood"][:90],
        "style_id": style_skill_id or "default",
        "style_look": preset.get("look") or "",
        "caption_mood": preset.get("caption_mood") or "",
        "palette": preset["palette"],
        "duration_s": round(duration_s, 3),
        "camera_keys": camera_keys,
        "words": timing_words,
        "beats": beats,
    }
    with open(os.path.join(scene_dir, "scene_config.json"), "w", encoding="utf-8") as handle:
        json.dump(scene_config, handle, indent=2)

    # Stage 4 — headless-Chrome WebGL QA gate (webapp-testing).
    progress(34, "Running the WebGL beat QA gate (webapp-testing).")
    beats = "0,%d,%d" % (total_frames // 2, max(0, total_frames - 1))
    webapp_report = youtube_production.run_webapp_test(
        web_dir=scene_dir, width=width, height=height, fps=fps,
        beats=beats, screenshots_dir=os.path.join(qa_dir, "webapp"))
    if not webapp_report.get("ok"):
        raise base.RenderError(
            "webgl_qa_failed",
            "Pre-render WebGL QA failed: %s" % str(webapp_report.get("error") or "console/WebGL errors")[:300])

    # Stage 5a — resumable headless-Chrome frame capture with REAL progress
    # (frames written to disk are the execution signal).
    progress(38, "Capturing %d frames with headless Chrome (cinematic camera plan)." % total_frames)
    render_report_holder = {}
    capture_proc_holder = {}
    frame_spec = "0-%d" % (total_frames - 1)
    # Hardware-first capture adapts to frame count/resolution; the outer
    # deadline always leaves headroom over the tool's own timeout and never
    # drops below two hours for slow fallback runs.
    capture_budget = max(
        2 * 60 * 60,
        int(youtube_production.render_timeout_seconds(
            frame_spec, width=width, height=height)) + 300,
    )

    def _capture():
        try:
            render_report_holder["report"] = youtube_production.render_scene(
                web_dir=scene_dir, out_dir=frames_dir,
                frames=frame_spec,
                width=width, height=height, fps=fps,
                quality=0.90, resume=True, webgl_backend="auto",
                cancel_check=lambda: base._cancelled(render_id),
                on_process=lambda proc: capture_proc_holder.__setitem__("proc", proc))
        except Exception as exc:  # surfaced after the poll loop
            render_report_holder["error"] = str(getattr(exc, "message", None) or exc)

    capture_thread = threading.Thread(target=_capture, daemon=True, name="genesis-webgl-capture")
    capture_thread.start()
    deadline = time.time() + capture_budget
    last_count = -1
    while capture_thread.is_alive():
        if base._cancelled(render_id):
            # Reap the capture subprocess + its headless Chrome tree now;
            # otherwise a cancelled render keeps burning CPU in the background.
            youtube_production.terminate_process_tree(capture_proc_holder.get("proc"))
            raise base.RenderError("render_cancelled", "Cancelled during frame capture.")
        if time.time() > deadline:
            youtube_production.terminate_process_tree(capture_proc_holder.get("proc"))
            raise base.RenderError(
                "webgl_capture_timeout",
                "Frame capture exceeded the %d-minute adaptive budget." % (capture_budget // 60))
        done = sum(1 for name in os.listdir(frames_dir) if name.endswith((".jpg", ".jpeg", ".png"))) \
            if os.path.isdir(frames_dir) else 0
        if done != last_count:
            last_count = done
            percent = 38 + int(42 * done / max(1, total_frames))
            progress(min(80, percent), "Captured frame %d/%d." % (done, total_frames))
        time.sleep(2.0)
    capture_thread.join(timeout=1.0)
    if "error" in render_report_holder:
        raise base.RenderError("webgl_capture_failed", str(render_report_holder["error"])[:300])
    if not render_report_holder.get("report", {}).get("ok"):
        raise base.RenderError("webgl_capture_failed", "Headless Chrome frame capture did not succeed.")

    # Stage 5b — FFmpeg assembly, −14 LUFS mastered, captions burned.
    progress(84, "Assembling with ffmpeg (−14 LUFS, captions).")
    out_mp4 = os.path.join(job_dir, "%s.mp4" % job_id)
    assemble_report = youtube_production.assemble_video(
        frames_dir=frames_dir, out_path=out_mp4,
        width=width, height=height, fps=fps,
        voiceover=vo_audio, srt=vo.get("out_srt") or "",
        lufs=float(profile["target_lufs"]),
        cleanup_frames=True)
    if not assemble_report.get("ok") or not os.path.isfile(out_mp4):
        raise base.RenderError(
            "webgl_assemble_failed",
            str(assemble_report.get("error") or "ffmpeg assembly failed")[:300])

    # Stage 6 — post-render video QA (watch skill).
    progress(94, "Running the video QA pass (watch skill).")
    qa_report = {}
    try:
        qa_report = youtube_production.run_video_qa(
            video_path=out_mp4, out_dir=qa_dir,
            expected_width=width, expected_height=height, expected_fps=fps,
            srt=vo.get("out_srt") or "",
            target_lufs=float(profile["target_lufs"]))
    except Exception as exc:
        qa_report = {"ok": False, "error": str(getattr(exc, "message", None) or exc)[:300]}

    with open(out_mp4, "rb") as handle:
        data = handle.read()
    media_note = (
        "edge-tts %s" % voice if provider == "edge"
        else "%s · %s · %s" % (provider, model_id or "default model", voice or "default voice")
    )
    return {
        "data": data,
        "job_dir": job_dir,
        "duration_s": duration_s,
        "frames": total_frames,
        "style_skill_id": style_skill_id,
        "palette": preset["palette"],
        "camera_moves": preset["camera_moves"],
        "qa": qa_report,
        "srt": vo.get("out_srt") or "",
        "warnings": list(vo.get("warnings") or []),
        "voiceover_provider": provider,
        "voiceover_model_id": model_id or None,
        "voiceover_voice": voice or None,
        "voiceover_media_note": media_note,
    }


_AUDIO_CONTENT_TYPES = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".ogg": "audio/ogg",
}


def _attach_voiceover(project, vo_audio_path, srt_path, provider=None,
                      model_id=None, voice_id=None, content_type=None):
    """Persist the synthesized voiceover + captions onto the project audio."""
    from . import cosmos_common as common
    from . import genesis

    audio = dict(project.get("audio") or {})
    if not audio.get("voiceover_media_id"):
        try:
            with open(vo_audio_path, "rb") as handle:
                data = handle.read()
            ext = os.path.splitext(vo_audio_path)[1].lower()
            if ext not in _AUDIO_CONTENT_TYPES:
                ext = ".mp3" if str(provider or "edge") == "edge" else ".wav"
            ctype = str(content_type or "").split(";", 1)[0].strip().lower()
            if not ctype.startswith("audio/"):
                ctype = _AUDIO_CONTENT_TYPES.get(ext, "audio/mpeg")
            provider_id = str(provider or "edge")
            meta = {
                "title": "%s — narration voiceover" % (project.get("title") or "Production"),
                "role": "voiceover",
                "provider": "edge-tts" if provider_id == "edge" else provider_id,
                "model_id": model_id or (voice_id if provider_id == "edge" else None),
                "voice_id": voice_id or None,
                "job_id": project["id"],
            }
            record = studio_media.add_bytes(
                data, ctype, kind="audio",
                filename="%s-voiceover%s" % (project["id"], ext),
                meta={k: v for k, v in meta.items() if v is not None})
            audio["voiceover_media_id"] = record["id"]
        except Exception:
            return  # provenance is best-effort; the pipeline itself continues
    if srt_path and os.path.isfile(srt_path) and not audio.get("captions_srt"):
        try:
            if 0 < os.path.getsize(srt_path) <= 2 * 1024 * 1024:
                with open(srt_path, "r", encoding="utf-8", errors="replace") as handle:
                    text = handle.read()
                if "-->" in text:
                    audio["captions_srt"] = text.strip() + "\n"
        except OSError:
            pass
    try:
        genesis.store.update_project(project["id"], {
            "audio": audio,
            "updated_at": common.now(),
            "updated_iso": common.iso(),
        })
    except Exception:
        pass
    project["audio"] = audio
