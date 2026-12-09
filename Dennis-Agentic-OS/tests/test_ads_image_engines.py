"""Unit tests for the Ads craft image-engine router.

Covers: honest engine availability, preference validation, the paid OpenAI
path falling back to the free tier when no key exists, and the OpenAI
gpt-image-1 call (HTTP fully mocked — no network) with reference files.

Run:  python3 -m unittest tests.test_ads_image_engines
"""

import base64
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import ads_image_engines, studio_media, studio_free  # noqa: E402


class EnginePreferenceTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(ads_image_engines, "SETTINGS_FILE",
                                    os.path.join(self.dir.name, "engines.json"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.dir.cleanup)

    def test_default_and_validation(self):
        self.assertEqual(ads_image_engines.get_preferred_engine(), "auto")
        ads_image_engines.set_preferred_engine("openai-gpt-image")
        self.assertEqual(ads_image_engines.get_preferred_engine(), "openai-gpt-image")
        with self.assertRaises(ads_image_engines.EngineError):
            ads_image_engines.set_preferred_engine("claude")  # not an image engine

    def test_engines_are_honest(self):
        engines = {engine["id"]: engine for engine in ads_image_engines.list_engines()}
        self.assertFalse(engines["openai-gpt-image"]["configured"])  # no key in test env
        self.assertTrue(engines["pollinations"]["configured"])
        self.assertFalse(engines["pollinations"]["reference_conditioning"])
        self.assertTrue(engines["auto"]["reference_conditioning"])

    def test_no_claude_engine(self):
        ids = {engine["id"] for engine in ads_image_engines.list_engines()}
        self.assertNotIn("claude", ids)  # Anthropic cannot generate images


class OpenAIPathTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.patchers = [
            mock.patch.object(ads_image_engines, "SETTINGS_FILE",
                              os.path.join(self.dir.name, "engines.json")),
        ]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.dir.cleanup)
        os.environ.pop("OPENAI_API_KEY", None)

    def test_missing_key_falls_back_to_free_tier(self):
        captured = {}

        def fake_free(prompt, refs, aspect, warning=None, engine="auto"):
            captured["warning"] = warning
            return {"outputs": [{"media_id": "med_free"}], "engine": "Gemini", "warning": warning}

        with mock.patch.object(ads_image_engines, "_free_generate", side_effect=fake_free):
            result = ads_image_engines.generate_image("prompt", ["/api/studio/media/med_1"], "9:16",
                                                      engine="openai-gpt-image")
        self.assertEqual(result["outputs"][0]["media_id"], "med_free")
        self.assertIn("OpenAI key missing", result["warning"])
        self.assertIn("OpenAI key missing", captured["warning"])

    def test_openai_call_with_references(self):
        os.environ["OPENAI_API_KEY"] = "test-key-123"
        self.addCleanup(os.environ.pop, "OPENAI_API_KEY", None)
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
        response_payload = {"data": [{"b64_json": base64.b64encode(png).decode("ascii")}]}
        captured = {}

        class FakeResponse(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(request, timeout=None):
            captured["url"] = request.full_url
            captured["headers"] = dict(request.headers)
            captured["body"] = request.data
            return FakeResponse(json.dumps(response_payload).encode("utf-8"))

        media_path = os.path.join(self.dir.name, "ref.png")
        with open(media_path, "wb") as handle:
            handle.write(png)
        with mock.patch.object(ads_image_engines.urllib.request, "urlopen", fake_urlopen), \
                mock.patch.object(studio_media, "open_path", lambda mid: (media_path, {"id": mid})), \
                mock.patch.object(studio_media, "add_bytes",
                                  return_value={"id": "med_openai"}) as add_bytes:
            result = ads_image_engines.generate_image(
                "craft this product", ["/api/studio/media/med_ref"], "9:16",
                engine="openai-gpt-image")
        self.assertEqual(result["engine"], "gpt-image-1")
        self.assertIsNone(result["warning"])
        self.assertEqual(result["outputs"][0]["media_id"], "med_openai")
        self.assertIn("images/edits", captured["url"])
        self.assertEqual(captured["headers"].get("Authorization"), "Bearer test-key-123")
        self.assertIn(b'name="image[]"', captured["body"])
        self.assertIn(b"1024x1536", captured["body"])  # 9:16 size mapping
        add_bytes.assert_called_once()

    def test_openai_no_local_refs_uses_free_path(self):
        os.environ["OPENAI_API_KEY"] = "test-key-123"
        self.addCleanup(os.environ.pop, "OPENAI_API_KEY", None)

        def fake_free(prompt, refs, aspect, warning=None, engine="auto"):
            return {"outputs": [{"media_id": "med_free"}], "engine": "Gemini", "warning": warning}

        with mock.patch.object(ads_image_engines, "_free_generate", side_effect=fake_free):
            result = ads_image_engines.generate_image("prompt", ["https://cdn.example/x.jpg"], "9:16",
                                                      engine="openai-gpt-image")
        self.assertIn("No local reference files", result["warning"])


class FreePathTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(ads_image_engines, "SETTINGS_FILE",
                                    os.path.join(self.dir.name, "engines.json"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.dir.cleanup)

    def test_free_engine_job_polling(self):
        complete = {"state": "complete", "engine_label": "Gemini",
                    "outputs": [{"media_id": "med_g"}]}
        with mock.patch.object(studio_free, "submit_job", return_value={"id": "free_x"}) as submit, \
                mock.patch.object(studio_free, "job_status", return_value=complete):
            result = ads_image_engines.generate_image("prompt", [], "9:16")
        self.assertEqual(result["outputs"][0]["media_id"], "med_g")
        self.assertEqual(result["engine"], "Gemini")
        submit.assert_called_once()

    def test_reference_unavailable_fallback_is_flagged(self):
        queue = [
            {"state": "failed", "error": {"message": "references_need_key: provide a key for references"}},
            {"state": "complete", "engine_label": "Pollinations", "outputs": [{"media_id": "med_p"}]},
        ]

        def job_status(job_id):
            return queue.pop(0) if len(queue) > 1 else queue[0]

        def submit(plan):
            return {"id": "free_%d" % (2 - len(queue))}

        with mock.patch.object(studio_free, "submit_job", side_effect=submit), \
                mock.patch.object(studio_free, "job_status", side_effect=job_status):
            result = ads_image_engines.generate_image("prompt", ["/api/studio/media/med_1"], "9:16")
        self.assertIn("Reference conditioning unavailable", result["warning"])
        self.assertEqual(result["outputs"][0]["media_id"], "med_p")


if __name__ == "__main__":
    unittest.main()
