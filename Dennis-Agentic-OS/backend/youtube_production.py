"""COSMOS YouTube Division — local video production integration for GENESIS.

Connects the six core local tools (Node/npm+Vite, isolated Python venv, Edge TTS,
FFmpeg/FFprobe, headless Google Chrome + WebGL2 via Playwright, yt-dlp) and the
five production skills (``threejs-skills``, ``rea-video``, ``video-watch-qa``,
``cinematic-skills``, ``webapp-testing``) into the existing COSMOS + GENESIS
architecture WITHOUT duplicating agents, skill registries, or approval gates.

Logical role mapping onto existing COSMOS agents (no new agents created):
    Argus    -> andromeda  (Discovery & content opportunities)
    Oracle   -> polaris    (Content strategy & production direction)
    Daedalus -> quasar     (Reference analysis, evidence & Video DNA)
    Muse     -> pleiades   (Scripts, concepts, visual & camera direction)
    Apollo   -> helios     (Memory Galaxy / Vault learnings & performance loop)
    GENESIS  -> genesis.py (Production orchestration, render, QA, manual approval)

Resource optimizations for Intel macOS (8 GB RAM):
    - Single headless Chrome instance per job, sequential frame stepping.
    - Resumable rendering (``resume=True``).
    - Optional cleanup of intermediate frame JPEGs after verified MP4 export.
    - Zero local LLM inference; zero Docker containers.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from typing import Any, Callable, Dict, List, Optional

from . import config as dennis_config
from . import skill_access
from . import skill_media

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
WORKSPACE_ROOT = os.path.abspath(os.path.join(REPO_ROOT, ".."))
YV_DIR = os.path.join(REPO_ROOT, "youtube_video")
YV_TOOLS_DIR = os.path.join(YV_DIR, "tools")
YV_TEMPLATE_DIR = os.path.join(YV_DIR, "templates", "threejs_scene")
YV_VENV_PY = os.path.join(YV_DIR, ".venv", "bin", "python3")
OS_VENV_PY = os.path.join(WORKSPACE_ROOT, ".venv", "bin", "python3")
OUTPUT_ROOT = os.path.join(dennis_config.DATA_DIR, "cosmos", "youtube_production")
CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

PRODUCTION_SKILLS = (
    "threejs-skills",
    "rea-video",
    "video-watch-qa",
    "cinematic-skills",
    "webapp-testing",
    # Existing companion skills reused directly:
    "cartoon-audio-short",
    "img2threejs",
    "reference-video-recreation",
)

AGENT_ROLE_MAP = {
    "argus": {"cosmos_agent": "andromeda", "responsibility": "Research and content opportunities"},
    "oracle": {"cosmos_agent": "polaris", "responsibility": "Content strategy and production direction"},
    "daedalus": {"cosmos_agent": "quasar", "responsibility": "Reference analysis and Video DNA"},
    "muse": {"cosmos_agent": "pleiades", "responsibility": "Scripts, titles, concepts, visual direction"},
    "apollo": {"cosmos_agent": "helios", "responsibility": "Memory Galaxy, production knowledge, performance feedback"},
    "genesis": {"cosmos_agent": "genesis", "responsibility": "Production orchestration, rendering, assembly, QA"},
}

PROFILES = {
    "youtube_landscape_1080p": {
        "id": "youtube_landscape_1080p",
        "label": "YouTube Landscape 1080p (16:9)",
        "aspect_ratio": "16:9",
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "target_lufs": -14.0,
        "voice_default": "en-US-AndrewMultilingualNeural",
        "default_moves": ["push_in", "dolly_arc", "tracking"],
    },
    "youtube_shorts_1080p": {
        "id": "youtube_shorts_1080p",
        "label": "YouTube Shorts 1080p (9:16)",
        "aspect_ratio": "9:16",
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "target_lufs": -14.0,
        "voice_default": "en-US-AvaMultilingualNeural",
        "default_moves": ["whip_zoom", "dutch_angle", "pull_out"],
    },
}

EDGE_VOICE_DEFAULT = "en-US-AndrewMultilingualNeural"
_EDGE_VOICE_RE = re.compile(
    r"^[a-z]{2,}(?:-[A-Z][a-z]{3})?-[A-Z]{2,}-[A-Za-z0-9-]+Neural$"
)
_SPEECH_VOICE_RE = re.compile(
    r"^Microsoft Server Speech Text to Speech Voice\s*\(([^,]+),\s*([^)]+)\)$"
)
# Human-readable locale hints (as stored in channel profile voice descriptions)
# mapped to concrete edge-tts locale prefixes.
_EDGE_LOCALE_HINTS = (
    ("fil-PH", ("filipino", "tagalog", "fil-ph")),
    ("en-GB", ("british", "uk", "u.k.", "united kingdom", "england", "en-gb")),
    ("en-AU", ("australian", "australia", "en-au")),
    ("en-CA", ("canadian", "canada", "en-ca")),
    ("en-IN", ("indian", "india", "en-in")),
    ("en-IE", ("irish", "ireland", "en-ie")),
    ("en-NZ", ("new zealand", "new zealander", "kiwi", "en-nz")),
    ("en-ZA", ("south african", "south africa", "en-za")),
    ("en-SG", ("singaporean", "singapore", "en-sg")),
    ("en-PH", ("philippine", "philippines", "en-ph")),
)
_EDGE_VOICE_BY_LOCALE = {
    "fil-PH": {"female": "fil-PH-BlessicaNeural", "male": "fil-PH-AngeloNeural"},
    "en-GB": {"female": "en-GB-HollieNeural", "male": "en-GB-OliverNeural"},
    "en-AU": {"female": "en-AU-NatashaNeural", "male": "en-AU-WilliamMultilingualNeural"},
    "en-CA": {"female": "en-CA-ClaraNeural", "male": "en-CA-LiamNeural"},
    "en-IN": {"female": "en-IN-NeerjaNeural", "male": "en-IN-PrabhatNeural"},
    "en-IE": {"female": "en-IE-EmilyNeural", "male": "en-IE-ConnorNeural"},
    "en-NZ": {"female": "en-NZ-MollyNeural", "male": "en-NZ-MitchellNeural"},
    "en-ZA": {"female": "en-ZA-LeahNeural", "male": "en-ZA-LukeNeural"},
    "en-SG": {"female": "en-SG-LunaNeural", "male": "en-SG-WayneNeural"},
    "en-PH": {"female": "en-PH-RosaNeural", "male": "en-PH-JamesNeural"},
    "en-US": {"female": "en-US-AvaMultilingualNeural", "male": "en-US-AndrewMultilingualNeural"},
}
_EDGE_VOICE_NAMES = {
    "andrew": "en-US-AndrewMultilingualNeural",
    "ava": "en-US-AvaMultilingualNeural",
    "brian": "en-US-BrianMultilingualNeural",
    "emma": "en-US-EmmaMultilingualNeural",
    "aria": "en-US-AriaNeural",
    "guy": "en-US-GuyNeural",
    "jenny": "en-US-JennyNeural",
    "christopher": "en-US-ChristopherNeural",
    "michelle": "en-US-MichelleNeural",
    "roger": "en-US-RogerNeural",
    "steffan": "en-US-SteffanNeural",
    "eric": "en-US-EricNeural",
    "ana": "en-US-AnaNeural",
}


_EDGE_VOICE_FALLBACKS = {
    "en-US-AndrewMultilingualNeural": ("en-US-AndrewNeural", "en-US-BrianNeural"),
    "en-US-AvaMultilingualNeural": ("en-US-AvaNeural", "en-US-EmmaNeural"),
    "en-US-BrianMultilingualNeural": ("en-US-BrianNeural", "en-US-AndrewNeural"),
    "en-US-EmmaMultilingualNeural": ("en-US-EmmaNeural", "en-US-AvaNeural"),
}
_EDGE_FEMALE_VOICE_MARKERS = (
    "ava", "emma", "aria", "jenny", "michelle", "ana", "hollie", "natasha",
    "clara", "neerja", "emily", "molly", "leah", "luna", "rosa", "blessica",
    "sonia", "libby", "maisie", "samantha",
)


def _edge_voice_candidates(voice: Optional[str]) -> List[str]:
    """Ordered list of concrete voices to try for a voiceover."""
    primary = resolve_edge_voice(voice)
    candidates = [primary]
    for fallback in _EDGE_VOICE_FALLBACKS.get(primary, ()):
        if fallback not in candidates:
            candidates.append(fallback)
    lowered = primary.lower()
    if any(marker in lowered for marker in _EDGE_FEMALE_VOICE_MARKERS):
        generic = ("en-US-AvaNeural", "en-US-EmmaNeural")
    else:
        generic = ("en-US-AndrewNeural", "en-US-BrianNeural")
    for fallback in generic:
        if fallback not in candidates:
            candidates.append(fallback)
    return candidates


def resolve_edge_voice(voice: Optional[str], default: Optional[str] = None) -> str:
    """Resolve a stored voice setting to a valid edge-tts ShortName.

    Channel profiles can carry a human-readable voice direction such as
    "Professional, calm American-English narration" instead of an edge-tts
    ShortName like "en-US-AndrewMultilingualNeural". edge-tts rejects anything
    that is not a ShortName, so descriptive values are mapped onto a concrete
    neural voice (honouring named voices, locale, and gender hints) instead of
    letting voiceover synthesis fail.
    """
    fallback = str(default or "").strip()
    if not _EDGE_VOICE_RE.fullmatch(fallback):
        fallback = EDGE_VOICE_DEFAULT
    raw = str(voice or "").strip()
    if not raw:
        return fallback
    if _EDGE_VOICE_RE.fullmatch(raw):
        return raw
    long_form = _SPEECH_VOICE_RE.fullmatch(raw)
    if long_form:
        candidate = "%s-%s" % (long_form.group(1).strip(), long_form.group(2).strip())
        if _EDGE_VOICE_RE.fullmatch(candidate):
            return candidate
    lowered = raw.lower()
    for name, short_name in _EDGE_VOICE_NAMES.items():
        if re.search(r"(?<![a-z])%s(?:neural)?(?![a-z])" % re.escape(name), lowered):
            return short_name
    locale = "en-US"
    for prefix, hints in _EDGE_LOCALE_HINTS:
        if any(re.search(r"(?<![a-z])%s(?![a-z])" % re.escape(hint), lowered) for hint in hints):
            locale = prefix
            break
    female = bool(re.search(
        r"(?<![a-z])(female|woman|women|lady|feminine|she|her|girl|actress)(?![a-z])",
        lowered,
    ))
    voices = _EDGE_VOICE_BY_LOCALE.get(locale) or _EDGE_VOICE_BY_LOCALE["en-US"]
    return voices["female" if female else "male"]


CAMERA_MOVE_PRESETS = {
    "push_in": {"pos": [0.0, 2.2, 8.6], "look": [0.0, 1.1, 0.0], "fov": 44, "roll": 0.0},
    "pull_out": {"pos": [0.0, 2.8, 10.6], "look": [0.0, 1.1, 0.0], "fov": 48, "roll": 0.0},
    "dutch_angle": {"pos": [2.2, 2.0, 6.2], "look": [0.0, 1.15, 0.0], "fov": 40, "roll": -5.5},
    "macro": {"pos": [-0.7, 1.65, 4.4], "look": [0.0, 1.25, 0.0], "fov": 30, "roll": 0.8},
    "whip_zoom": {"pos": [0.3, 1.75, 5.0], "look": [0.0, 1.2, 0.0], "fov": 34, "roll": 2.4},
    "tracking": {"pos": [-2.8, 2.0, 6.8], "look": [0.0, 1.15, 0.0], "fov": 40, "roll": 0.0},
    "dolly_arc": {"pos": [2.6, 2.5, 6.1], "look": [0.0, 1.15, 0.0], "fov": 39, "roll": -2.0},
    "hold_creep": {"pos": [0.2, 2.1, 7.6], "look": [0.0, 1.15, 0.0], "fov": 41, "roll": 0.0},
}


class ProductionError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        self.code = code
        self.message = message
        self.status = int(status)
        super().__init__(message)


def _slug(value: str, fallback: str = "prod") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", str(value or "").strip().lower()).strip("-.")
    return (cleaned or fallback)[:64]


def _pick_python(require_edge_tts: bool = False, require_playwright: bool = False) -> str:
    candidates = []
    if require_edge_tts:
        candidates.extend([YV_VENV_PY, OS_VENV_PY, sys.executable])
    elif require_playwright:
        candidates.extend([OS_VENV_PY, YV_VENV_PY, sys.executable])
    else:
        candidates.extend([YV_VENV_PY, OS_VENV_PY, sys.executable])
    for py in candidates:
        if not py or not os.path.isfile(py):
            continue
        if require_edge_tts:
            r = subprocess.run([py, "-c", "import edge_tts"], capture_output=True, timeout=10)
            if r.returncode != 0:
                continue
        if require_playwright:
            r = subprocess.run([py, "-c", "import playwright"], capture_output=True, timeout=10)
            if r.returncode != 0:
                continue
        return py
    raise ProductionError(
        "runtime_missing",
        "No compatible Python runtime found for this operation.",
        409,
    )


def terminate_process_tree(proc) -> None:
    """Stop a tool subprocess and every child it spawned (Chrome, node…).

    Tools launch in their own session, so signalling the process group also
    reaps Playwright's browser tree instead of leaking headless Chrome after a
    render is cancelled.
    """
    if proc is None or proc.poll() is not None:
        return
    try:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGTERM)
        else:
            proc.terminate()
    except OSError:
        pass
    try:
        proc.wait(timeout=2)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except OSError:
        pass
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        pass


def _stop_tool(proc) -> None:
    terminate_process_tree(proc)
    try:
        proc.communicate(timeout=1)
    except Exception:
        pass


def _run_json_tool(
    argv: List[str],
    timeout: int = 600,
    cancel_check: Optional[Callable[[], bool]] = None,
    on_process: Optional[Callable[[Any], None]] = None,
) -> Dict[str, Any]:
    popen_kwargs: Dict[str, Any] = {}
    if os.name == "posix":
        popen_kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(
            argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            **popen_kwargs)
    except OSError as exc:
        raise ProductionError("tool_failed", f"Failed to run {argv[0]}: {exc}", 500)
    if on_process is not None:
        try:
            on_process(proc)
        except Exception:
            pass
    deadline = time.time() + timeout
    stdout = stderr = ""
    while True:
        try:
            stdout, stderr = proc.communicate(timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            if cancel_check is not None and cancel_check():
                _stop_tool(proc)
                raise ProductionError("cancelled", "Cancelled while the tool was running.", 499)
            if time.time() > deadline:
                _stop_tool(proc)
                raise ProductionError("tool_timeout", f"{os.path.basename(argv[1])} timed out.", 504)
    raw = (stdout or "").strip()
    if proc.returncode != 0:
        detail = (stderr or raw or f"exit {proc.returncode}").strip()[:600]
        raise ProductionError("tool_error", detail, 500)
    if not raw:
        return {"ok": True}
    try:
        return json.loads(raw)
    except ValueError:
        return {"ok": True, "raw": raw[:2000]}


def _probe_cmd(argv: List[str], timeout: int = 10) -> Optional[str]:
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        if r.returncode == 0:
            line = ((r.stdout or r.stderr) or "").strip().splitlines()
            return line[0].strip()[:120] if line else "ok"
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def tool_status() -> Dict[str, Any]:
    """Honest live status of all six core video production tools."""
    node = shutil.which("node")
    npm = shutil.which("npm")
    ffmpeg = skill_media.find_binary("ffmpeg")
    ffprobe = skill_media.find_binary("ffprobe")
    ytdlp_cmd = skill_media.ytdlp_command()
    py_yv = YV_VENV_PY if os.path.isfile(YV_VENV_PY) else None
    py_os = OS_VENV_PY if os.path.isfile(OS_VENV_PY) else None

    edge_version = None
    edge_py = None
    for cand in (py_yv, py_os):
        if cand:
            v = _probe_cmd([cand, "-c", "import edge_tts; print(getattr(edge_tts, '__version__', 'installed'))"])
            if v:
                edge_version = v
                edge_py = cand
                break

    pw_py = None
    for cand in (py_os, py_yv):
        if cand:
            v = _probe_cmd([cand, "-c", "import playwright; print('playwright-ok')"])
            if v:
                pw_py = cand
                break

    vite_bin = os.path.join(YV_DIR, "node_modules", ".bin", "vite")
    chrome_exists = os.path.isfile(CHROME_BIN)
    chrome_ver = _probe_cmd([CHROME_BIN, "--version"]) if chrome_exists else None

    return {
        "ok": True,
        "workspace": YV_DIR,
        "output_root": OUTPUT_ROOT,
        "tools": {
            "node": {"available": bool(node), "path": node, "version": _probe_cmd([node, "-v"]) if node else None},
            "npm": {"available": bool(npm), "path": npm, "version": _probe_cmd([npm, "-v"]) if npm else None},
            "vite": {"available": os.path.isfile(vite_bin), "path": vite_bin if os.path.isfile(vite_bin) else None},
            "python_venv": {
                "available": bool(py_yv),
                "path": py_yv,
                "version": _probe_cmd([py_yv, "-V"]) if py_yv else None,
            },
            "edge_tts": {
                "available": bool(edge_py),
                "python": edge_py,
                "version": edge_version,
            },
            "ffmpeg": {
                "available": bool(ffmpeg and ffprobe),
                "ffmpeg": ffmpeg,
                "ffprobe": ffprobe,
                "version": _probe_cmd([ffmpeg, "-version"]) if ffmpeg else None,
            },
            "chrome": {
                "available": chrome_exists,
                "path": CHROME_BIN if chrome_exists else None,
                "version": chrome_ver,
                "playwright_python": pw_py,
            },
            "yt_dlp": {
                "available": bool(ytdlp_cmd),
                "command": ytdlp_cmd,
                "version": _probe_cmd(ytdlp_cmd + ["--version"]) if ytdlp_cmd else None,
            },
        },
        "agent_role_map": AGENT_ROLE_MAP,
        "resource_profile": {
            "single_browser_instance": True,
            "sequential_rendering": True,
            "resumable": True,
            "local_llm_required": False,
        },
    }


def list_production_skills() -> Dict[str, Any]:
    """Discover YouTube video-production skills via the canonical skill registry.

    ``skill_access.resolve_skill`` returns ``id``/``name``, top-level
    ``validation_status``/``installation_status``, ``installed`` and an
    ``integrity`` block whose ``canonical_path`` is the Vault SKILL.md path —
    this maps that real shape instead of reading nonexistent keys.
    """
    found = []
    missing = []
    for name in PRODUCTION_SKILLS:
        try:
            resolved = skill_access.resolve_skill(name)
            integrity = resolved.get("integrity") or {}
            found.append({
                "name": resolved.get("name") or name,
                "skill_id": resolved.get("id") or resolved.get("skill_id"),
                "path": integrity.get("canonical_path") or resolved.get("path"),
                "version": resolved.get("version") or "",
                "enabled": bool(resolved.get("enabled", True)),
                "installed": bool(resolved.get("installed", integrity.get("skill_md_present", False))),
                "integrity_ok": bool(integrity.get("skill_md_present", True)),
                "path_matches": bool(integrity.get("path_matches", True)),
                "validation_status": resolved.get("validation_status") or "unvalidated",
                "installation_status": resolved.get("installation_status") or "",
                "categories": resolved.get("categories") or [],
                "extra_files": resolved.get("extra_files") or [],
            })
        except Exception as exc:
            missing.append({"name": name, "reason": str(exc)[:200]})
    return {"ok": True, "skills": found, "missing": missing, "count": len(found)}


def list_profiles() -> Dict[str, Any]:
    return {
        "ok": True,
        "profiles": list(PROFILES.values()),
        "camera_moves": sorted(CAMERA_MOVE_PRESETS.keys()),
        "agent_role_map": AGENT_ROLE_MAP,
    }


def build_camera_plan(moves: Optional[List[str]] = None, aspect_ratio: str = "16:9") -> List[Dict[str, Any]]:
    """Convert Cinematic Skills move names into normalized Three.js camera_keys."""
    chosen = [m for m in (moves or []) if m in CAMERA_MOVE_PRESETS]
    if not chosen:
        chosen = ["push_in", "dolly_arc", "hold_creep"]
    z_scale = 1.15 if aspect_ratio == "9:16" else 1.0
    fov_bias = 4 if aspect_ratio == "9:16" else 0
    if len(chosen) == 1:
        chosen = [chosen[0], "hold_creep"]
    keys = []
    denom = float(len(chosen) - 1)
    for idx, move in enumerate(chosen):
        base = CAMERA_MOVE_PRESETS[move]
        pos = [round(base["pos"][0], 3), round(base["pos"][1], 3), round(base["pos"][2] * z_scale, 3)]
        keys.append({
            "t": round(idx / denom, 3),
            "pos": pos,
            "look": list(base["look"]),
            "fov": base["fov"] + fov_bias,
            "roll": base["roll"],
            "move": move,
        })
    return keys


def generate_voiceover(
    text: str,
    voice: str = "en-US-AndrewMultilingualNeural",
    rate: str = "+0%",
    pitch: str = "+0Hz",
    words_per_cue: int = 6,
    out_dir: Optional[str] = None,
    on_progress: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    requested_voice = resolve_edge_voice(voice)
    py = _pick_python(require_edge_tts=True)
    target_dir = os.path.abspath(out_dir or os.path.join(OUTPUT_ROOT, "voiceovers", _slug(f"vo-{int(time.time())}")))
    os.makedirs(target_dir, exist_ok=True)
    out_audio = os.path.join(target_dir, "voice.mp3")
    out_timing = os.path.join(target_dir, "timing.json")
    out_srt = os.path.join(target_dir, "captions.srt")
    script = os.path.join(YV_TOOLS_DIR, "edge_tts_synth.py")
    res = None
    last_error = None
    # edge-tts occasionally drops a connection for one specific voice
    # (close code 1006) while other voices synthesize normally, so fall back
    # through same-gender English voices instead of failing the render.
    for candidate in _edge_voice_candidates(requested_voice):
        if on_progress is not None:
            on_progress("Synthesizing narration with edge-tts voice %s." % candidate)
        try:
            result = _run_json_tool([
                py, script,
                "--text", text,
                "--voice", candidate,
                "--rate", rate,
                "--pitch", pitch,
                "--words-per-cue", str(max(1, int(words_per_cue))),
                "--out-audio", out_audio,
                "--out-timing", out_timing,
                "--out-srt", out_srt,
            ], timeout=120)
            if result.get("ok") is False:
                raise ProductionError(
                    "tool_error",
                    str(result.get("error") or "Voiceover synthesis failed."),
                    500,
                )
            result["requested_voice"] = requested_voice
            result["voice"] = result.get("voice") or candidate
            res = result
            break
        except Exception as exc:
            last_error = exc
    if res is None:
        if last_error is not None:
            raise last_error
        raise ProductionError("tool_error", "Voiceover synthesis failed.", 500)
    res["out_dir"] = target_dir
    return res


# ---------------------------------------------------------------------------
# Shared TTS provider / model / voice selection + synthesis for voiceovers
# ---------------------------------------------------------------------------

_EDGE_SYNTH_MODULE = None


def _edge_synth_module():
    """Load ``edge_tts_synth.py`` (stdlib-only) for timing/SRT helpers."""
    global _EDGE_SYNTH_MODULE
    if _EDGE_SYNTH_MODULE is not None:
        return _EDGE_SYNTH_MODULE
    import importlib.util
    path = os.path.join(YV_TOOLS_DIR, "edge_tts_synth.py")
    spec = importlib.util.spec_from_file_location("_dennis_edge_tts_synth", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _EDGE_SYNTH_MODULE = module
    return module


def _probe_audio_duration(path: Optional[str]) -> Optional[float]:
    """Measured audio duration in seconds via ffprobe, or None."""
    if not path or not os.path.isfile(path):
        return None
    ffprobe = skill_media.find_binary("ffprobe")
    if not ffprobe:
        return None
    try:
        proc = subprocess.run(
            [
                ffprobe, "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=nw=1:nk=1",
                path,
            ],
            capture_output=True, text=True, timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    lines = [line.strip() for line in (proc.stdout or "").splitlines() if line.strip()]
    if not lines:
        return None
    try:
        value = float(lines[0])
    except ValueError:
        return None
    return value if value > 0 else None


def _build_estimated_timing(text: str, duration: float, max_words: int = 6):
    """Syllable-distributed word timings + caption cues for non-edge audio."""
    mod = _edge_synth_module()
    tokens = [tok for tok in str(text or "").split() if tok]
    if not tokens:
        return [], "", []
    duration = float(duration or 0) or (len(tokens) / 2.5)
    duration = max(0.25, duration)
    weights = [max(1, int(mod._syllables(tok))) for tok in tokens]
    total = float(sum(weights)) or 1.0
    cursor = 0.0
    words = []
    for token, weight in zip(tokens, weights):
        span = duration * (weight / total)
        words.append({
            "word": token,
            "start": round(cursor, 3),
            "end": round(cursor + max(span, 0.02), 3),
            "duration": round(max(span, 0.02), 3),
            "source": "syllable_fallback",
        })
        cursor += span
    cues = mod.build_srt_cues(words, max_words=max(1, int(max_words)))
    return words, mod.cues_to_srt(cues), cues


def resolve_voiceover_selection(project: Optional[Dict[str, Any]], studio: str = "youtube") -> Dict[str, Any]:
    """Resolve the TTS provider/model/voice used to narrate a project.

    Precedence:
      1. the live TTS studio selection (latest explicit picker choice) when
         its provider is available;
      2. the project snapshot's captured ``tts`` selection;
      3. the legacy snapshot ``voice`` (mapped to free Edge TTS) — keeps
         older projects and channel-default voiceovers working.

    If the first choice's provider is unavailable, the next available
    candidate wins and a human-readable ``warning`` is returned so the render
    records the fallback instead of hiding it.
    """
    from . import tts as dennis_tts

    project = project if isinstance(project, dict) else {}
    snapshot = ((project.get("source") or {}).get("config_snapshot") or {})
    snap_tts = snapshot.get("tts") if isinstance(snapshot.get("tts"), dict) else {}
    legacy_voice = snapshot.get("voice")

    def _label(provider):
        return str((dennis_tts.PROVIDERS.get(provider) or {}).get("label") or provider)

    def _default_model(provider):
        models = dennis_tts.MODEL_CATALOG.get(provider) or []
        ordered = sorted(
            models,
            key=lambda m: (dennis_tts.COST_ORDER.get(m.get("cost"), 9), str(m.get("id") or "")))
        return ordered[0]["id"] if ordered else None

    def _is_available(provider):
        if not provider or provider == "browser" or provider not in dennis_tts.PROVIDERS:
            return False
        try:
            return bool(dennis_tts.provider_available(provider))
        except Exception:
            return False

    candidates = []

    # 1) Live studio selection — the latest explicit user choice.
    try:
        cfg = dennis_tts.load_config()
    except Exception:
        cfg = {}
    if isinstance(cfg, dict) and cfg:
        studio_pref = (cfg.get("studios") or {}).get(studio) or {}
        global_provider = cfg.get("global_default_provider") or "kokoro"
        live_provider = str(studio_pref.get("provider") or global_provider)
        live_model = studio_pref.get("model_id")
        if live_provider == global_provider and not live_model:
            live_model = cfg.get("global_default_model_id")
        try:
            live_voice, _preset = dennis_tts.resolve_voice(
                live_provider, studio=studio, cfg=cfg)
        except Exception:
            live_voice = None
        if live_provider == "edge":
            live_voice = resolve_edge_voice(live_voice)
        candidates.append({
            "provider": live_provider,
            "model_id": live_model or _default_model(live_provider),
            "voice_id": live_voice,
            "source": "studio_config",
        })

    # 2) Provider/model/voice captured on the snapshot at intake.
    if snap_tts.get("provider"):
        snap_provider = str(snap_tts.get("provider"))
        snap_voice = snap_tts.get("voice_id")
        if snap_provider == "edge":
            snap_voice = resolve_edge_voice(snap_voice or legacy_voice)
        candidates.append({
            "provider": snap_provider,
            "model_id": snap_tts.get("model_id") or _default_model(snap_provider),
            "voice_id": snap_voice,
            "source": "snapshot_tts",
        })

    # 3) Legacy snapshot voice → free Edge TTS (always a valid fallback).
    edge_model = _default_model("edge") or "edge-multilingual"
    candidates.append({
        "provider": "edge",
        "model_id": edge_model,
        "voice_id": resolve_edge_voice(legacy_voice),
        "source": "snapshot_voice" if legacy_voice else "default",
    })

    chosen = None
    chosen_idx = None
    for idx, cand in enumerate(candidates):
        if _is_available(cand.get("provider")):
            chosen = dict(cand)
            chosen_idx = idx
            break

    if chosen is not None:
        chosen["available"] = True
        chosen["fallback"] = bool(chosen_idx and chosen_idx > 0)
        warning = None
        if chosen["fallback"]:
            first = candidates[0]
            if first.get("provider") != chosen.get("provider"):
                if first.get("provider") in dennis_tts.PROVIDERS:
                    reason = "%s is unavailable or not configured" % _label(first.get("provider"))
                else:
                    reason = "configured provider '%s' is unknown" % first.get("provider")
                where = {
                    "snapshot_tts": "the project snapshot selection",
                    "snapshot_voice": "the project snapshot voice",
                    "default": "the default voice",
                }.get(chosen.get("source"), chosen.get("source") or "fallback")
                warning = (
                    "Voiceover: %s — falling back to %s (%s) from %s."
                    % (reason, _label(chosen.get("provider")),
                       chosen.get("model_id") or "default model", where)
                )
        chosen["warning"] = warning
        chosen["voice"] = chosen.get("voice_id")
        return chosen

    fallback = dict(candidates[-1])
    fallback.update({
        "available": False,
        "fallback": True,
        "warning": "Voiceover: no TTS provider is currently available — attempted %s."
                   % _label(fallback.get("provider")),
        "voice": fallback.get("voice_id"),
    })
    return fallback


def voiceover_snapshot(studio: str = "youtube", fallback_voice: Optional[str] = None) -> Dict[str, Any]:
    """Capture the effective TTS selection for a project's config snapshot."""
    probe_project = {
        "source": {"config_snapshot": {"voice": fallback_voice or EDGE_VOICE_DEFAULT}},
    }
    selection = resolve_voiceover_selection(probe_project, studio=studio)
    return {
        "provider": selection.get("provider"),
        "model_id": selection.get("model_id"),
        "voice_id": selection.get("voice_id"),
    }


def synthesize_voiceover(
    text: str,
    selection: Optional[Dict[str, Any]] = None,
    out_dir: Optional[str] = None,
    on_progress: Optional[Callable[[str], None]] = None,
    words_per_cue: int = 6,
) -> Dict[str, Any]:
    """Synthesize narration with a resolved TTS selection.

    Edge TTS keeps the verified WordBoundary timing pipeline
    (``generate_voiceover``). Every other provider goes through the
    centralized TTS router (``tts.generate``) and receives deterministic
    syllable-distributed word timings + SRT captions so the WebGL scene and
    ffmpeg burns keep working regardless of provider.
    """
    selection = dict(selection or {})
    provider = str(selection.get("provider") or "edge")
    model_id = selection.get("model_id")
    voice_id = selection.get("voice_id")

    if provider == "edge":
        voice = resolve_edge_voice(voice_id or selection.get("voice"))
        if on_progress is not None:
            on_progress("Synthesizing narration with Edge TTS voice %s." % voice)
        result = generate_voiceover(
            text, voice=voice, out_dir=out_dir,
            words_per_cue=max(1, int(words_per_cue)),
            on_progress=on_progress)
        result = dict(result or {})
        result.setdefault("provider", "edge")
        result.setdefault("engine", "edge-tts")
        result.setdefault("model_id", model_id or "edge-multilingual")
        if not result.get("voice"):
            result["voice"] = voice
        result.setdefault("requested_voice", voice)
        if not result.get("out_dir") and out_dir:
            result["out_dir"] = os.path.abspath(out_dir)
        # Populate inline SRT text from the generated captions file when the
        # edge tool result only exposes ``out_srt``.
        if not result.get("srt"):
            srt_path = result.get("out_srt")
            if not srt_path and result.get("out_dir"):
                candidate = os.path.join(result["out_dir"], "captions.srt")
                if os.path.isfile(candidate):
                    srt_path = candidate
            if srt_path and os.path.isfile(srt_path):
                try:
                    with open(srt_path, "r", encoding="utf-8", errors="replace") as handle:
                        result["srt"] = handle.read()
                except OSError:
                    pass
            elif result.get("out_timing") and os.path.isfile(result["out_timing"]):
                try:
                    with open(result["out_timing"], "r", encoding="utf-8", errors="replace") as handle:
                        timing_data = json.load(handle)
                    if isinstance(timing_data, dict) and timing_data.get("srt"):
                        result["srt"] = timing_data["srt"]
                except (OSError, ValueError):
                    pass
        return result

    from . import tts as dennis_tts

    target_dir = os.path.abspath(out_dir or os.path.join(
        OUTPUT_ROOT, "voiceovers", _slug(f"vo-{int(time.time())}")))
    os.makedirs(target_dir, exist_ok=True)
    label = (dennis_tts.PROVIDERS.get(provider) or {}).get("label") or provider
    if on_progress is not None:
        on_progress("Synthesizing narration with %s (%s)." % (label, model_id or "default model"))
    try:
        audio, ctype, _rate, meta = dennis_tts.generate(
            text,
            studio="youtube",
            voice_id=voice_id,
            model_id=model_id,
            provider_override=provider,
            response_format="wav",
        )
    except dennis_tts.TTSError as exc:
        raise ProductionError("voiceover_failed", str(exc)[:400], 502)
    if not audio:
        raise ProductionError("voiceover_failed", "%s returned empty audio." % label, 502)
    meta = meta or {}
    stream_ctype = str(ctype or "audio/wav").split(";", 1)[0].strip().lower()
    ext = ".mp3" if (
        "mpeg" in stream_ctype or "mp3" in stream_ctype
        or stream_ctype in ("audio/mp4", "audio/mp4a-latm")
    ) else ".wav"
    audio_path = os.path.join(target_dir, "voice" + ext)
    with open(audio_path, "wb") as handle:
        handle.write(audio)
    actual_voice = str(meta.get("voice_id") or voice_id or "")
    actual_model = str(meta.get("model_id") or model_id or "")
    measured = _probe_audio_duration(audio_path)
    if measured is None:
        estimated = meta.get("duration_estimate_s")
        try:
            measured = float(estimated) if estimated else None
        except (TypeError, ValueError):
            measured = None
    if not measured:
        measured = max(0.25, len(str(text or "").split()) / 2.5)
    words, srt_text, cues = _build_estimated_timing(
        str(text or ""), measured, max_words=max(1, int(words_per_cue)))
    timing_path = os.path.join(target_dir, "timing.json")
    srt_path = os.path.join(target_dir, "captions.srt")
    timing_payload = {
        "ok": True,
        "engine": provider,
        "provider": provider,
        "model_id": actual_model,
        "voice": actual_voice,
        "timing_mode": "syllable_fallback",
        "audio_path": audio_path,
        "audio_bytes": len(audio),
        "content_type": stream_ctype,
        "text": str(text or ""),
        "word_count": len(words),
        "duration_estimate_s": round(float(measured), 3),
        "words": words,
        "cues": cues,
        "srt": srt_text,
    }
    try:
        with open(timing_path, "w", encoding="utf-8") as handle:
            json.dump(timing_payload, handle, ensure_ascii=False, indent=2)
        with open(srt_path, "w", encoding="utf-8") as handle:
            handle.write(srt_text)
    except OSError as exc:
        raise ProductionError("voiceover_failed", "Could not save voiceover metadata: %s" % exc, 500)
    return {
        "ok": True,
        "engine": provider,
        "provider": provider,
        "model_id": actual_model,
        "voice": actual_voice,
        "requested_voice": voice_id,
        "audio_path": audio_path,
        "audio_bytes": len(audio),
        "content_type": stream_ctype,
        "out_dir": target_dir,
        "out_timing": timing_path,
        "out_srt": srt_path,
        "timing_mode": "syllable_fallback",
        "word_count": len(words),
        "duration_estimate_s": round(float(measured), 3),
        "srt": srt_text,
    }


def synthesize_project_voiceover(
    project: Optional[Dict[str, Any]],
    text: str,
    out_dir: Optional[str] = None,
    on_progress: Optional[Callable[[str], None]] = None,
    words_per_cue: int = 6,
) -> Dict[str, Any]:
    """Resolve the project's TTS selection and synthesize with visible fallback.

    If an available non-edge provider fails at synthesis time, Edge TTS is
    tried as the runtime fallback and the fallback is recorded in
    ``result["warnings"]`` — never silent.
    """
    selection = resolve_voiceover_selection(project)
    warnings = []
    if selection.get("warning"):
        warnings.append(selection["warning"])
    try:
        result = synthesize_voiceover(
            text, selection, out_dir=out_dir,
            on_progress=on_progress, words_per_cue=words_per_cue)
    except Exception as exc:
        provider = selection.get("provider")
        if provider == "edge":
            raise
        from . import tts as dennis_tts
        try:
            edge_available = bool(dennis_tts.provider_available("edge"))
        except Exception:
            edge_available = False
        if not edge_available:
            raise
        snapshot = ((project or {}).get("source") or {}).get("config_snapshot") or {}
        snap_tts = snapshot.get("tts") if isinstance(snapshot.get("tts"), dict) else {}
        fallback_voice = resolve_edge_voice(
            (snap_tts.get("voice_id") if snap_tts.get("provider") == "edge" else None)
            or snapshot.get("voice"))
        fallback_selection = {
            "provider": "edge",
            "model_id": "edge-multilingual",
            "voice_id": fallback_voice,
            "source": "runtime_fallback",
        }
        try:
            result = synthesize_voiceover(
                text, fallback_selection, out_dir=out_dir,
                on_progress=on_progress, words_per_cue=words_per_cue)
        except Exception:
            raise exc
        label = (dennis_tts.PROVIDERS.get(provider) or {}).get("label") or provider
        warnings.append(
            "Voiceover: %s synthesis failed (%s) — fell back to Edge TTS (%s)." % (
                label, str(getattr(exc, "message", None) or exc)[:160], fallback_voice))
        selection = fallback_selection
    result = dict(result or {})
    result.setdefault("provider", selection.get("provider"))
    result.setdefault(
        "engine",
        "edge-tts" if selection.get("provider") == "edge" else selection.get("provider"))
    result.setdefault("model_id", selection.get("model_id"))
    if not result.get("voice"):
        result["voice"] = selection.get("voice_id")
    if not result.get("requested_voice"):
        result["requested_voice"] = selection.get("voice_id")
    result["selection"] = selection
    result["warnings"] = warnings
    return result


def analyze_reference(
    source: str,
    project_id: Optional[str] = None,
    download: bool = False,
    max_seconds: int = 120,
    scene_threshold: float = 0.32,
) -> Dict[str, Any]:
    py = _pick_python()
    ref_id = _slug(project_id or f"ref-{int(time.time())}")
    work_dir = os.path.join(OUTPUT_ROOT, "references", ref_id)
    script = os.path.join(YV_TOOLS_DIR, "rea_analyze.py")
    argv = [
        py, script,
        "--input", source,
        "--work-dir", work_dir,
        "--max-seconds", str(max(5, min(300, int(max_seconds)))),
        "--scene-threshold", str(float(scene_threshold)),
    ]
    if download:
        argv.append("--download")
    return _run_json_tool(argv, timeout=240)


def run_webapp_test(
    web_dir: Optional[str] = None,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    beats: str = "0,30,60",
    screenshots_dir: Optional[str] = None,
    check_vite_dir: str = "",
    webgl_backend: str = "auto",
) -> Dict[str, Any]:
    py = _pick_python(require_playwright=True)
    script = os.path.join(YV_TOOLS_DIR, "webapp_test.py")
    argv = [
        py, script,
        "--web-dir", os.path.abspath(web_dir or YV_TEMPLATE_DIR),
        "--width", str(int(width)),
        "--height", str(int(height)),
        "--fps", str(int(fps)),
        "--beats", str(beats),
    ]
    if screenshots_dir:
        argv += ["--screenshots-dir", os.path.abspath(screenshots_dir)]
    if check_vite_dir:
        argv += ["--check-vite-dir", os.path.abspath(check_vite_dir)]
    if webgl_backend and webgl_backend != "auto":
        argv += ["--webgl-backend", str(webgl_backend)]
    return _run_json_tool(argv, timeout=180)


def _count_frames(spec: Any) -> int:
    """Count frames in a render_scene spec like "0-589" or "0,30,60"."""
    total = 0
    for part in str(spec or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            try:
                total += max(1, int(b) - int(a) + 1)
            except ValueError:
                total += 1
        else:
            total += 1
    return total


def render_timeout_seconds(frames: Any = "0-89", width: int = 1920, height: int = 1080) -> int:
    """Adaptive render timeout covering both hardware and SwiftShader paths.

    Hardware Metal capture runs ~0.1s/frame at 1080p; the SwiftShader fallback
    runs ~4s/frame. Budgeting ~4.5s/frame (+180s launch/QA overhead) lets a
    GPU-less machine finish instead of timing out mid-capture and silently
    falling back to stills. Clamped to [600s, 7200s].
    """
    count = _count_frames(frames)
    pixels = max(1, int(width) * int(height))
    # 1080p is the reference point for the 4.5s/frame software budget.
    scale = max(0.35, min(2.5, pixels / float(1920 * 1080)))
    budget = 180 + count * 4.5 * scale
    return int(max(600, min(7200, budget)))


def render_scene(
    web_dir: Optional[str] = None,
    out_dir: Optional[str] = None,
    frames: str = "0-89",
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    quality: float = 0.90,
    resume: bool = True,
    cancel_check: Optional[Callable[[], bool]] = None,
    on_process: Optional[Callable[[Any], None]] = None,
    webgl_backend: str = "auto",
    timeout: Optional[int] = None,
) -> Dict[str, Any]:
    py = _pick_python(require_playwright=True)
    target_dir = os.path.abspath(out_dir or os.path.join(OUTPUT_ROOT, "renders", f"frames-{int(time.time())}"))
    script = os.path.join(YV_TOOLS_DIR, "render_scene.py")
    argv = [
        py, script,
        "--web-dir", os.path.abspath(web_dir or YV_TEMPLATE_DIR),
        "--out-dir", target_dir,
        "--frames", str(frames),
        "--width", str(int(width)),
        "--height", str(int(height)),
        "--fps", str(int(fps)),
        "--quality", str(float(quality)),
    ]
    if resume:
        argv.append("--resume")
    if webgl_backend and webgl_backend != "auto":
        argv += ["--webgl-backend", str(webgl_backend)]
    budget = int(timeout) if timeout else render_timeout_seconds(frames, width, height)
    return _run_json_tool(
        argv, timeout=budget, cancel_check=cancel_check, on_process=on_process)


def assemble_video(
    frames_dir: str,
    out_path: str,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    voiceover: str = "",
    sfx: str = "",
    music: str = "",
    srt: str = "",
    lufs: float = -14.0,
    cleanup_frames: bool = False,
) -> Dict[str, Any]:
    py = _pick_python()
    script = os.path.join(YV_TOOLS_DIR, "assemble_video.py")
    argv = [
        py, script,
        "--frames-dir", os.path.abspath(frames_dir),
        "--out", os.path.abspath(out_path),
        "--width", str(int(width)),
        "--height", str(int(height)),
        "--fps", str(int(fps)),
        "--lufs", str(float(lufs)),
    ]
    if voiceover:
        argv += ["--voiceover", os.path.abspath(voiceover)]
    if sfx:
        argv += ["--sfx", os.path.abspath(sfx)]
    if music:
        argv += ["--music", os.path.abspath(music)]
    if srt:
        argv += ["--srt", os.path.abspath(srt)]
    if cleanup_frames:
        argv.append("--cleanup-frames")
    return _run_json_tool(argv, timeout=1800)


def run_video_qa(
    video_path: str,
    out_dir: str,
    expected_width: int = 0,
    expected_height: int = 0,
    expected_fps: float = 0.0,
    srt: str = "",
    target_lufs: float = -14.0,
    keyframes: int = 6,
) -> Dict[str, Any]:
    py = _pick_python()
    script = os.path.join(YV_TOOLS_DIR, "video_qa.py")
    argv = [
        py, script,
        "--video", os.path.abspath(video_path),
        "--out-dir", os.path.abspath(out_dir),
        "--target-lufs", str(float(target_lufs)),
        "--keyframes", str(int(keyframes)),
    ]
    if expected_width and expected_height:
        argv += ["--expected-width", str(int(expected_width)), "--expected-height", str(int(expected_height))]
    if expected_fps:
        argv += ["--expected-fps", str(float(expected_fps))]
    if srt:
        argv += ["--srt", os.path.abspath(srt)]
    return _run_json_tool(argv, timeout=300)


def run_pipeline(brief: Dict[str, Any]) -> Dict[str, Any]:
    """Execute the end-to-end GENESIS YouTube local production pipeline.

    Stops cleanly at QA output (status ``awaiting_owner_approval``); NEVER
    auto-publishes or bypasses existing GENESIS approval gates.
    """
    if not isinstance(brief, dict):
        raise ProductionError("invalid_brief", "Production brief must be an object.")
    profile_id = str(brief.get("profile_id") or "youtube_landscape_1080p")
    profile = PROFILES.get(profile_id)
    if not profile:
        raise ProductionError("unknown_profile", f"Unknown production profile: {profile_id}")

    title = str(brief.get("title") or "COSMOS YouTube Production").strip()[:120]
    subtitle = str(brief.get("subtitle") or "Generated locally by GENESIS").strip()[:160]
    narration = str(brief.get("narration") or brief.get("script") or "").strip()
    if not narration:
        raise ProductionError("narration_required", "A narration script is required.")

    job_id = _slug(brief.get("job_id") or f"yt-{int(time.time())}")
    job_dir = os.path.join(OUTPUT_ROOT, "jobs", job_id)
    scene_dir = os.path.join(job_dir, "scene")
    frames_dir = os.path.join(job_dir, "frames")
    qa_dir = os.path.join(job_dir, "qa")
    os.makedirs(job_dir, exist_ok=True)

    width = int(brief.get("width") or profile["width"])
    height = int(brief.get("height") or profile["height"])
    fps = int(brief.get("fps") or profile["fps"])
    voice = str(brief.get("voice") or profile["voice_default"])

    # 1. Edge TTS voiceover + word timing + SRT
    vo = generate_voiceover(
        narration,
        voice=voice,
        rate=str(brief.get("rate") or "+0%"),
        out_dir=os.path.join(job_dir, "audio"),
    )
    duration_s = max(1.0, float(vo.get("duration_estimate_s") or 3.0))
    if brief.get("max_duration_s"):
        duration_s = min(duration_s, float(brief["max_duration_s"]))
    total_frames = max(10, int(round(duration_s * fps)))

    # 2. Prepare reusable Three.js scene directory + Cinematic camera keys
    if os.path.isdir(scene_dir):
        shutil.rmtree(scene_dir)
    shutil.copytree(YV_TEMPLATE_DIR, scene_dir)
    camera_keys = brief.get("camera_keys") or build_camera_plan(
        brief.get("camera_moves") or profile["default_moves"],
        aspect_ratio=profile["aspect_ratio"],
    )
    timing_words = []
    if vo.get("out_timing") and os.path.isfile(vo["out_timing"]):
        timing_words = json.loads(open(vo["out_timing"], encoding="utf-8").read()).get("words", [])

    scene_config = {
        "title": title,
        "subtitle": subtitle,
        "palette": brief.get("palette") or {
            "bgTop": "#0b1428", "bgBottom": "#04060d", "primary": "#38bdf8", "accent": "#f59e0b", "ink": "#060912"
        },
        "duration_s": round(duration_s, 3),
        "camera_keys": camera_keys,
        "words": timing_words,
    }
    with open(os.path.join(scene_dir, "scene_config.json"), "w", encoding="utf-8") as fh:
        json.dump(scene_config, fh, indent=2)

    # 3. Pre-render Webapp Testing gate
    beats = f"0,{total_frames // 2},{max(0, total_frames - 1)}"
    webapp_report = run_webapp_test(
        web_dir=scene_dir, width=width, height=height, fps=fps,
        beats=beats, screenshots_dir=os.path.join(qa_dir, "webapp"),
    )
    if not webapp_report.get("ok"):
        raise ProductionError("webapp_test_failed", "Pre-render Webapp Testing failed.", 422)

    # 4. Sequential, resumable headless Chrome rendering
    render_report = render_scene(
        web_dir=scene_dir,
        out_dir=frames_dir,
        frames=f"0-{total_frames - 1}",
        width=width, height=height, fps=fps,
        quality=float(brief.get("quality") or 0.90),
        resume=True,
    )

    # 5. FFmpeg assembly (-14 LUFS, H.264/AAC, captions)
    out_mp4 = os.path.join(job_dir, f"{job_id}.mp4")
    assemble_report = assemble_video(
        frames_dir=frames_dir,
        out_path=out_mp4,
        width=width, height=height, fps=fps,
        voiceover=vo.get("audio_path") or "",
        sfx=str(brief.get("sfx_path") or ""),
        music=str(brief.get("music_path") or ""),
        srt=vo.get("out_srt") or "",
        lufs=float(profile["target_lufs"]),
        cleanup_frames=bool(brief.get("cleanup_frames", True)),
    )

    # 6. Post-render Video QA / Watch Skill
    qa_report = run_video_qa(
        video_path=out_mp4,
        out_dir=qa_dir,
        expected_width=width, expected_height=height, expected_fps=fps,
        srt=vo.get("out_srt") or "",
        target_lufs=float(profile["target_lufs"]),
    )

    summary = {
        "ok": True,
        "status": "awaiting_owner_approval",
        "auto_published": False,
        "job_id": job_id,
        "job_dir": job_dir,
        "profile": profile,
        "output_mp4": out_mp4,
        "voiceover": vo,
        "camera_keys": camera_keys,
        "webapp_test": {"verdict": webapp_report.get("verdict"), "webgl": webapp_report.get("webgl")},
        "render": {
            "rendered_frames": render_report.get("rendered_frames"),
            "sec_per_frame": render_report.get("sec_per_frame"),
            "elapsed_s": render_report.get("elapsed_s"),
        },
        "assemble": assemble_report,
        "qa": {"verdict": qa_report.get("verdict"), "report_md": qa_report.get("report_md"), "contact_sheet": qa_report.get("contact_sheet")},
    }
    with open(os.path.join(job_dir, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)
    return summary


def run_from_video_config(config_id: str, overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """GENESIS unified executor: consume ANY shared COSMOS video config.

    Loads the authoritative configuration created by any COSMOS intelligence,
    reads the selected template's canonical SKILL.md, executes the production
    pipeline, runs QA, and updates ``production_status`` without bypassing
    manual owner approval or publishing gates.
    """
    from . import cosmos_video_templates

    cfg = cosmos_video_templates.get_config(config_id)
    tpl = cosmos_video_templates.get_template(cfg["template_id"], include_skill_md=True)
    ov = dict(overrides or {})
    aspect = str(ov.get("aspect_ratio") or cfg.get("aspect_ratio") or "16:9")
    profile_id = "youtube_shorts_1080p" if aspect == "9:16" else "youtube_landscape_1080p"
    narration_cfg = cfg.get("narration") or {}
    brief = {
        "job_id": ov.get("job_id") or f"cfg-{config_id}",
        "profile_id": ov.get("profile_id") or profile_id,
        "title": ov.get("title") or cfg.get("project_id") or tpl.get("title"),
        "subtitle": ov.get("subtitle") or f"Template: {tpl['id']} (v{tpl['version']})",
        "narration": ov.get("narration") or narration_cfg.get("text") or "",
        "voice": ov.get("voice") or narration_cfg.get("voice") or PROFILES[profile_id]["voice_default"],
        "max_duration_s": ov.get("max_duration_s") or cfg.get("duration_s"),
        "camera_moves": ov.get("camera_moves"),
        "cleanup_frames": ov.get("cleanup_frames", True),
    }
    cosmos_video_templates.update_config(config_id, {
        "production_status": "in_production",
        "updated_by_agent": "genesis",
        "note": f"GENESIS loaded template '{tpl['id']}' v{tpl['version']} ({len(tpl.get('skill_md') or '')} chars SKILL.md).",
    })
    result = run_pipeline(brief)
    cosmos_video_templates.update_config(config_id, {
        "production_status": "awaiting_owner_approval",
        "updated_by_agent": "genesis",
        "note": f"Render + QA complete: {result.get('output_mp4')}",
    })
    result["config_id"] = config_id
    result["template_id"] = tpl["id"]
    result["template_version"] = tpl["version"]
    return result

