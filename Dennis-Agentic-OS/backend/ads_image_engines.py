"""Image engine routing for the Ads craft pipeline.

Capability-based selection over the engines already wired in this OS:

* ``auto`` / ``google`` — the free tier through ``backend.studio_free``
  (Gemini image edit with inline reference conditioning when the Google AI
  key exists — it does; Pollinations keyless otherwise).
* ``openai-gpt-image`` — OpenAI ``gpt-image-1`` (PAID, per image), activated
  the moment an OpenAI key is saved in Studio → Provider Setup (env
  ``OPENAI_API_KEY`` or the secrets store). Implemented here so adding the
  key needs zero code changes; Gemini stays as the automatic fallback.

Claude/Anthropic is intentionally NOT an engine: that API cannot generate
images. "Google Flow" (consumer Veo web app) has no public API — image work
uses the Gemini API instead.

Selection is honest: engines report availability and reference support; the
craft pipeline flags any fallback that loses product-reference conditioning.
"""

from __future__ import annotations

import base64
import json
import os
import re
import tempfile
import threading
import urllib.error
import urllib.request

from . import config

DATA_DIR = os.path.join(config.DATA_DIR, "studio")
SETTINGS_FILE = os.path.join(DATA_DIR, "ads_image_settings.json")

SCHEMA_VERSION = 1

OPENAI_IMAGES_URL = "https://api.openai.com/v1/images/edits"
OPENAI_IMAGE_MODEL = "gpt-image-1"
OPENAI_TIMEOUT_S = 180

_lock = threading.RLock()


class EngineError(Exception):
    def __init__(self, message, code="engine_error", status=400):
        super().__init__(message)
        self.code = code
        self.status = status


# ---------------------------------------------------------------------------
# Settings (which engine the craft pipeline prefers)
# ---------------------------------------------------------------------------
def _read_store():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) and data.get("version") == SCHEMA_VERSION else {}
    except (OSError, ValueError):
        return {}


def _write_store(data):
    data.setdefault("version", SCHEMA_VERSION)
    os.makedirs(DATA_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".ads-engines-", suffix=".json")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, SETTINGS_FILE)
        os.chmod(SETTINGS_FILE, 0o600)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _iso_now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_preferred_engine():
    with _lock:
        store = _read_store()
    engine = store.get("image_engine") or "auto"
    return engine if engine in ("auto", "openai-gpt-image") else "auto"


def set_preferred_engine(engine):
    engine = str(engine or "auto").strip()
    if engine not in ("auto", "openai-gpt-image"):
        raise EngineError("Engine must be 'auto' or 'openai-gpt-image'.", "invalid_engine")
    with _lock:
        store = _read_store()
        store["image_engine"] = engine
        store["updated_iso"] = _iso_now()
        _write_store(store)
    return {"image_engine": engine}


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------
def _openai_key():
    key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    if key:
        return key
    try:
        from . import studio_secrets
        resolved = studio_secrets.resolve("openai") if hasattr(studio_secrets, "resolve") else None
        if isinstance(resolved, dict):
            key = (resolved.get("api_key") or "").strip()
    except Exception:
        key = ""
    return key


def _google_configured():
    try:
        from . import studio_secrets
        return bool(studio_secrets.status("google_veo").get("configured"))
    except Exception:
        return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))


def list_engines():
    """Engine catalog for the UI + agent prompts. Honest availability."""
    return [
        {
            "id": "auto",
            "label": "Gemini (Google AI) — reference-conditioned",
            "kind": "free",
            "configured": _google_configured(),
            "reference_conditioning": True,
            "notes": "Craft default. Edits keep the real product from the original images.",
        },
        {
            "id": "openai-gpt-image",
            "label": "OpenAI gpt-image-1 (paid per image)",
            "kind": "paid",
            "configured": bool(_openai_key()),
            "reference_conditioning": True,
            "notes": "Activates automatically when an OpenAI key is saved in Provider Setup.",
        },
        {
            "id": "pollinations",
            "label": "Pollinations Flux (keyless, no references)",
            "kind": "free",
            "configured": True,
            "reference_conditioning": False,
            "notes": "Fallback only: cannot read local reference images — results are flagged.",
        },
    ]


# ---------------------------------------------------------------------------
# OpenAI gpt-image-1 (multipart edits with reference images)
# ---------------------------------------------------------------------------
def _multipart(fields, files):
    boundary = "----dennis-ads-" + os.urandom(12).hex()
    body = bytearray()
    for name, value in fields:
        body.extend(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                     % (boundary, name, value)).encode("utf-8"))
    for name, filename, content, content_type in files:
        body.extend(("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\n"
                     "Content-Type: %s\r\n\r\n" % (boundary, name, filename, content_type)).encode("utf-8"))
        body.extend(content)
        body.extend(b"\r\n")
    body.extend(("--%s--\r\n" % boundary).encode("utf-8"))
    return bytes(body), "multipart/form-data; boundary=%s" % boundary


def _openai_generate(prompt, reference_paths, aspect_ratio):
    """One gpt-image-1 edit call. Returns list of {media_id} outputs."""
    from . import studio_media
    key = _openai_key()
    if not key:
        raise EngineError("No OpenAI key configured. Save one in Provider Setup.", "openai_key_missing", 409)
    size = {"9:16": "1024x1536", "16:9": "1536x1024", "1:1": "1024x1024", "4:5": "1024x1280"}.get(
        str(aspect_ratio or "9:16"), "1024x1536")
    fields = [("model", OPENAI_IMAGE_MODEL), ("prompt", prompt[:32000]),
              ("n", "1"), ("size", size)]
    files = []
    for index, path in enumerate(reference_paths[:4]):
        with open(path, "rb") as handle:
            content = handle.read()
        if len(content) > 25 * 1024 * 1024:
            continue  # API cap per image; skip oversized references honestly
        ext = os.path.splitext(path)[1].lstrip(".") or "png"
        files.append(("image[]", "reference-%d.%s" % (index + 1, ext), content,
                      "image/png" if ext == "png" else "image/jpeg"))
    body, content_type = _multipart(fields, files)
    request = urllib.request.Request(
        OPENAI_IMAGES_URL, data=body, method="POST",
        headers={"Authorization": "Bearer %s" % key, "Content-Type": content_type})
    try:
        with urllib.request.urlopen(request, timeout=OPENAI_TIMEOUT_S) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = json.loads(exc.read().decode("utf-8")).get("error", {}).get("message", "")
        except Exception:
            detail = ""
        raise EngineError("OpenAI image edit failed: %s %s" % (exc.code, detail[:300]),
                          "openai_error", 502)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise EngineError("Could not reach OpenAI: %s" % str(exc)[:200], "openai_unreachable", 502)
    outputs = []
    for item in (payload or {}).get("data") or []:
        b64 = item.get("b64_json")
        if not b64:
            continue
        media = studio_media.add_bytes(
            base64.b64decode(b64), "image/png", kind="image",
            filename="ads-craft-openai.png",
            meta={"role": "output", "provider": "openai", "model_id": OPENAI_IMAGE_MODEL,
                  "title": "Ads craft image (gpt-image-1)"})
        outputs.append({"media_id": media.get("id")})
    if not outputs:
        raise EngineError("OpenAI returned no image data.", "openai_no_output", 502)
    return outputs


# ---------------------------------------------------------------------------
# Unified entry point used by the craft pipeline
# ---------------------------------------------------------------------------
def _free_engine_ids():
    return ("auto", "google", "pollinations")


def generate_image(prompt, reference_urls=(), aspect_ratio="9:16", engine=None):
    """Run one craft image. Returns {outputs: [{media_id}], engine, warning}.

    ``engine``: explicit id | None (use the saved preference). The free path
    delegates to ``studio_free`` jobs (Gemini with inline references when the
    key exists). The paid OpenAI path is direct + synchronous.
    """
    from . import studio_free
    engine = (engine or get_preferred_engine() or "auto").strip()
    references = [str(url) for url in (reference_urls or []) if url]

    if engine == "openai-gpt-image":
        if not _openai_key():
            # Honest fallback: paid engine not configured -> free tier.
            return _free_generate(prompt, references, aspect_ratio,
                                  warning="OpenAI key missing — used the free Gemini path instead.")
        paths = []
        for url in references:
            match = re.match(r"^/api/studio/media/(.+)$", str(url))
            if not match:
                continue
            try:
                from . import studio_media
                path, _record = studio_media.open_path(match.group(1))
                if path and os.path.isfile(path):
                    paths.append(path)
            except Exception:
                continue
        if not paths:
            return _free_generate(prompt, references, aspect_ratio,
                                  warning="No local reference files for OpenAI — used the free Gemini path.")
        outputs = _openai_generate(prompt, paths, aspect_ratio)
        return {"outputs": outputs, "engine": "gpt-image-1", "warning": None}

    if engine not in _free_engine_ids():
        engine = "auto"
    return _free_generate(prompt, references, aspect_ratio)


def _free_generate(prompt, references, aspect_ratio, warning=None, engine="auto"):
    """Free-tier path via studio_free jobs (submit + poll to completion)."""
    import time
    from . import studio_free
    plan = {"kind": "image", "engine": engine, "prompt": prompt,
            "image_urls": list(references), "aspect_ratio": aspect_ratio or "9:16"}
    job = studio_free.submit_job(plan)
    job_id = job.get("id")
    deadline = time.time() + 300
    while time.time() < deadline:
        time.sleep(2)
        snapshot = studio_free.job_status(job_id)
        state = snapshot.get("state")
        if state == "complete":
            outputs = [{"media_id": out.get("media_id")}
                       for out in (snapshot.get("outputs") or []) if out.get("media_id")]
            if not outputs:
                return {"outputs": [], "engine": snapshot.get("engine_label"),
                        "warning": warning or "Engine finished without an output image."}
            return {"outputs": outputs, "engine": snapshot.get("engine_label") or snapshot.get("engine"),
                    "warning": warning}
        if state == "failed":
            error = snapshot.get("error") or {}
            message = str(error.get("message") or error or "unknown error")
            if references and ("reference" in message.lower() or "key" in message.lower()):
                # Reference conditioning unavailable on this engine: retry
                # prompt-only ONCE and flag the limitation honestly.
                plan["image_urls"] = []
                retry = studio_free.submit_job(plan)
                warning = ("Reference conditioning unavailable (%s) — generated without product "
                           "reference; verify fidelity before use." % message[:120])
                deadline = time.time() + 300
                job_id = retry.get("id")
                references = []
                continue
            return {"outputs": [], "engine": snapshot.get("engine_label"),
                    "warning": warning or message, "error": message[:300]}
    return {"outputs": [], "engine": None, "warning": warning or "Image job timed out.",
            "error": "timeout"}
