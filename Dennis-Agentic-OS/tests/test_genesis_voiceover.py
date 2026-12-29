"""Unit tests for the GENESIS narrated-render pipeline.

Run:  python3 -m unittest tests.test_genesis_voiceover

Covers the edge-tts voiceover stage (attachment + honest failure), the
style-skill prompt enrichment, and the real progress percent bookkeeping.
Everything external (edge-tts tool, media library, store) is mocked.
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import genesis_render as render  # noqa: E402


class EnsureVoiceoverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.updates = []
        self.project_patches = []

    def tearDown(self):
        self.tmp.cleanup()
        for patch in reversed(self.project_patches):
            patch.stop()

    def _project(self, division="youtube", with_voice=False):
        audio = {"voiceover_media_id": "sm_existing"} if with_voice else {}
        return {
            "id": "gp_vo",
            "division": division,
            "title": "Narrated production",
            "source": {"config_snapshot": {"voice": "en-US-TestVoiceNeural"}},
            "scenes": [
                {"id": "scene_1", "title": "Hook", "description": "Here is the hook narration."},
                {"id": "scene_2", "title": "Body", "description": "And the body narration."},
            ],
            "audio": audio,
        }

    def _run(self, project, tts_result=None, tts_error=None):
        calls = {}

        def fake_update(render_id, **patch):
            calls.setdefault("patches", []).append(patch)
            return patch

        def fake_voiceover(text, voice="en-US-AndrewMultilingualNeural", **kwargs):
            calls["text"] = text
            calls["voice"] = voice
            if tts_error:
                raise RuntimeError(tts_error)
            return tts_result

        media_record = {"id": "sm_voice", "kind": "audio", "size": 1234}
        out_dir = self.dir
        with open(os.path.join(out_dir, "voice.mp3"), "wb") as handle:
            handle.write(b"ID3fakeaudio")
        with open(os.path.join(out_dir, "captions.srt"), "w") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\nHere is the hook narration.\n")

        saved = {}

        def fake_update_project(project_id, patch):
            saved["patch"] = patch
            return patch

        self.project_patches = [
            mock.patch.object(render, "_update", side_effect=fake_update),
            mock.patch.object(render.studio_media, "add_bytes", return_value=media_record),
            mock.patch("backend.youtube_production.generate_voiceover",
                       side_effect=fake_voiceover),
            mock.patch("backend.genesis.store.update_project",
                       side_effect=fake_update_project),
        ]
        for patch in self.project_patches:
            patch.start()
        render._ensure_voiceover("gr_1", project)
        self.project_patches.reverse()
        for patch in self.project_patches:
            patch.stop()
        self.project_patches = []
        calls["saved"] = saved
        return calls

    def test_voiceover_is_synthesized_and_attached(self):
        project = self._project()
        calls = self._run(project, tts_result={"out_dir": self.dir})
        self.assertEqual(calls["voice"], "en-US-TestVoiceNeural")
        self.assertIn("hook narration", calls["text"])
        audio = calls["saved"]["patch"]["audio"]
        self.assertEqual(audio["voiceover_media_id"], "sm_voice")
        # Synced SRT travels with the voiceover as burned captions.
        self.assertIn("-->", audio.get("captions_srt", ""))
        # The stage reports real progress on the render record.
        percents = [p.get("progress_percent") for p in calls["patches"]
                    if p.get("progress_percent") is not None]
        self.assertTrue(percents)
        self.assertGreaterEqual(max(percents), 68)
        self.assertLessEqual(max(percents), 76)

    def test_ads_projects_are_left_alone(self):
        project = self._project(division="ads")
        calls = self._run(project, tts_result={"out_dir": self.dir})
        self.assertNotIn("text", calls)  # no TTS call was made
        self.assertEqual(calls["saved"], {})

    def test_existing_voiceover_is_kept(self):
        project = self._project(with_voice=True)
        calls = self._run(project, tts_result={"out_dir": self.dir})
        self.assertNotIn("text", calls)
        self.assertEqual(calls["saved"], {})

    def test_synthesis_failure_fails_the_render_honestly(self):
        project = self._project()
        with mock.patch.object(render, "_update", return_value={}), \
             mock.patch("backend.youtube_production.generate_voiceover",
                        side_effect=RuntimeError("network down")):
            with self.assertRaises(render.RenderError) as ctx:
                render._ensure_voiceover("gr_1", project)
        self.assertEqual(ctx.exception.code, "voiceover_failed")
        self.assertIn("network down", ctx.exception.message)


class StyleNoteTests(unittest.TestCase):
    def test_style_skill_shapes_the_scene_prompts(self):
        project = {
            "id": "gp_style",
            "division": "youtube",
            "title": "Styled",
            "source": {"style_skill_id": "video-style-explainer",
                       "config_snapshot": {}},
            "settings": {"aspect_ratio": "16:9"},
            "scenes": [{"id": "scene_1", "kind": "image", "title": "Hook",
                        "description": "A piggy bank on a desk.", "media_id": None}],
        }
        template = {
            "id": "video-style-explainer", "title": "Explainer Motion",
            "skill_md": "# Explainer Motion\nUse bold flat shapes and warm palette.",
        }
        submitted = {}

        class FakeFree:
            class FreeError(Exception):
                def __init__(self, code, message, status=400):
                    self.code = code
                    self.message = message

            @staticmethod
            def submit_job(plan):
                submitted["plan"] = plan
                return {"id": "free_1"}

        fake_free = mock.MagicMock()
        fake_free.submit_job = FakeFree.submit_job
        fake_free.FreeError = FakeFree.FreeError
        fake_free.job_status = lambda job_id: {
            "state": "succeeded", "outputs": [{"media_id": "sm_scene"}]}
        runner = mock.MagicMock()
        import backend as backend_package
        with mock.patch.object(render, "_update", return_value={}), \
             mock.patch.object(render, "_cancelled", return_value=False), \
             mock.patch.object(render, "_attach_scene_media", return_value=None), \
             mock.patch.object(render, "_runner", runner), \
             mock.patch("backend.cosmos_video_templates.get_template",
                        return_value=template), \
             mock.patch.object(backend_package, "studio_free", fake_free, create=True), \
             mock.patch.dict("sys.modules", {"backend.studio_free": fake_free}):
            render._generate_missing_media("gr_2", project)
        plan = submitted["plan"]
        self.assertEqual(plan["kind"], "image")
        self.assertIn("Explainer Motion", plan["prompt"])
        self.assertIn("bold flat shapes", plan["prompt"])
        self.assertIn("piggy bank", plan["prompt"])


class ProgressRecordTests(unittest.TestCase):
    def test_render_records_start_with_zero_progress(self):
        """create_render stamps progress_percent=0 on the queued record."""
        with mock.patch.object(render, "_require_binaries",
                               return_value=("ffmpeg", "ffprobe")), \
             mock.patch.object(render, "build_manifest", return_value={}), \
             mock.patch.object(render.store, "acquire"), \
             mock.patch.object(render.store, "list_renders", return_value=[]), \
             mock.patch.object(render.store, "insert_render") as insert, \
             mock.patch.object(render, "availability", return_value={"version": "n"}), \
             mock.patch("backend.genesis.store.update_project", return_value={}), \
             mock.patch.object(render, "_remember_thread", return_value=None), \
             mock.patch.object(render.store, "get_render", side_effect=lambda rid: {
                 "id": rid}), \
             mock.patch("backend.genesis_render.threading.Thread") as thread_cls:
            thread_cls.return_value = mock.MagicMock()
            record = render.create_render({
                "id": "gp_p", "division": "ads", "title": "P",
                "scenes": [], "render_ids": [],
            })
        inserted = insert.call_args[0][0]
        self.assertEqual(inserted["progress_percent"], 0)
        self.assertEqual(inserted["project_id"], "gp_p")


if __name__ == "__main__":
    unittest.main()
