"""Tests for the free-first video render chain (studio_free._run_video).

The historical failure: the hardcoded `veo-3.0-fast-generate-001` engine was
retired by Google ("is not found for API version"), failing every render. The
chain now resolves against the live model list and falls back to the free
Hugging Face Wan engine.

Run:  python3 -m unittest tests.test_video_chain
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import studio_free  # noqa: E402


def _kinetic():
    import importlib

    return importlib.import_module("backend.kinetic_render")


def fake_store(engine_capture):
    def _store(data, content_type, kind, filename, job_id):
        engine_capture.append(filename)
        return {"media_id": "med_x", "url": "/api/studio/media/med_x", "kind": kind}
    return _store


class VideoChainTests(unittest.TestCase):
    def test_retired_veo_falls_back_to_free_local_engine(self):
        """The exact live failure: pinned dead Veo → the local free engine renders."""
        calls = []

        with mock.patch.object(studio_free, "available_veo_models", return_value=[]), \
                mock.patch.object(studio_free, "hf_available", return_value=False), \
                mock.patch.object(_kinetic(), "render_kinetic_clip",
                                  return_value=(b"mp4-bytes", "video/mp4")) as kinetic, \
                mock.patch.object(studio_free, "_store", side_effect=fake_store(calls)):
            outputs = studio_free._run_video({
                "kind": "video",
                "engine": "veo-3.0-fast-generate-001",  # retired
                "prompt": "A stickman explaining cash flow",
                "aspect_ratio": "16:9",
                "duration": 5,
            }, "job_1")
        self.assertEqual(outputs[0]["media_id"], "med_x")
        self.assertEqual(outputs[0]["engine"], "local-kinetic")
        kinetic.assert_called_once()

    def test_dead_veo_and_dead_hf_fall_back_to_local_kinetic(self):
        """Live reproduction of the 2026-12-27 failure: Veo 404 + HF 400."""
        with mock.patch.object(studio_free, "available_veo_models", return_value=[]), \
                mock.patch.object(studio_free, "hf_available", return_value=True), \
                mock.patch.object(studio_free, "hf_generate",
                                  side_effect=studio_free.FreeError(
                                      "provider_error",
                                      "Hugging Face video failed (HTTP 400): "
                                      "Model not supported by provider hf-inference", 502)), \
                mock.patch.object(_kinetic(), "render_kinetic_clip",
                    return_value=(b"mp4", "video/mp4")), \
                mock.patch.object(studio_free, "_store", side_effect=fake_store([])):
            outputs = studio_free._run_video({
                "kind": "video", "engine": "veo-3.0-fast-generate-001",
                "prompt": "x", "aspect_ratio": "16:9",
            }, "job_1b")
        self.assertEqual(outputs[0]["engine"], "local-kinetic")

    def test_live_veo_is_preferred_newest_first(self):
        submitted = []

        def fake_veo_submit(engine_id, prompt, image=None, aspect="16:9", duration=None):
            submitted.append(engine_id)
            if engine_id == "veo-3.0-fast-generate-001":
                # The retired engine fails exactly like the live API did.
                raise studio_free.FreeError(
                    "provider_error", "models/veo-3.0-fast-generate-001 is not found", 502)
            return "op_1"

        def fake_poll(operation):
            return True, "https://uri", None

        with mock.patch.object(studio_free, "available_veo_models",
                               return_value=["veo-3.1-fast-generate-preview", "veo-2.0-generate-001"]), \
                mock.patch.object(studio_free, "hf_available", return_value=True), \
                mock.patch.object(studio_free, "google_available", return_value=True), \
                mock.patch.object(studio_free, "veo_submit", side_effect=fake_veo_submit), \
                mock.patch.object(studio_free, "veo_poll", side_effect=fake_poll), \
                mock.patch.object(studio_free, "veo_download", return_value=(b"mp4", "video/mp4")), \
                mock.patch.object(studio_free, "_store", side_effect=fake_store([])):
            outputs = studio_free._run_video({
                "kind": "video", "engine": "veo-3.0-fast-generate-001",
                "prompt": "x", "aspect_ratio": "16:9",
            }, "job_2")
        self.assertEqual(outputs[0]["engine"], "veo-3.1-fast-generate-preview")
        self.assertEqual(submitted, ["veo-3.0-fast-generate-001", "veo-3.1-fast-generate-preview"])

    def test_no_remote_engines_still_renders_locally(self):
        """No Veo + no HF token: the local kinetic engine is the free default."""
        captured = {}

        def fake_store(data, content_type, kind, filename, job_id):
            captured["filename"] = filename
            return {"media_id": "med_local", "url": "/api/studio/media/med_local", "kind": kind}

        with mock.patch.object(studio_free, "available_veo_models", return_value=[]), \
                mock.patch.object(studio_free, "hf_available", return_value=False), \
                mock.patch.object(_kinetic(), "render_kinetic_clip",
                    return_value=(b"mp4", "video/mp4")), \
                mock.patch.object(studio_free, "_store", side_effect=fake_store):
            outputs = studio_free._run_video({"kind": "video", "prompt": "x"}, "job_3")
        self.assertEqual(outputs[0]["engine"], "local-kinetic")
        self.assertEqual(captured["filename"], "kinetic-clip.mp4")

    def test_all_engines_failing_lists_attempts(self):
        def boom(*args, **kwargs):
            raise studio_free.FreeError("provider_error", "down", 502)

        with mock.patch.object(studio_free, "available_veo_models", return_value=["veo-2.0-generate-001"]), \
                mock.patch.object(studio_free, "hf_available", return_value=True), \
                mock.patch.object(studio_free, "google_available", return_value=True), \
                mock.patch.object(studio_free, "veo_submit", side_effect=boom), \
                mock.patch.object(studio_free, "hf_generate", side_effect=boom), \
                mock.patch.object(_kinetic(), "render_kinetic_clip",
                    side_effect=boom):
            with self.assertRaises(studio_free.FreeError) as ctx:
                studio_free._run_video({"kind": "video", "prompt": "x"}, "job_4")
        self.assertEqual(ctx.exception.code, "provider_job_failed")
        self.assertIn("veo-2.0-generate-001", ctx.exception.message)
        self.assertIn("local-kinetic", ctx.exception.message)
        self.assertIn("hf-wan2.1-t2v", ctx.exception.message)


if __name__ == "__main__":
    unittest.main()
