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

    def test_descriptive_channel_voice_is_resolved_before_synthesis(self):
        project = self._project()
        project["source"]["config_snapshot"]["voice"] = (
            "Professional, calm American-English narration")
        calls = self._run(project, tts_result={"out_dir": self.dir})
        self.assertEqual(calls["voice"], "en-US-AndrewMultilingualNeural")

    def test_production_notes_are_not_spoken_in_the_voiceover(self):
        project = self._project()
        project["scenes"] = [
            {"id": "sec_1", "description": "Stop waiting until April to pay your taxes."},
            {"id": "sec_2", "description": (
                "Use Form 1040-ES to keep your cash flow steady.\n\n"
                "### Visuals\n\n* A 3D glass bucket leaks gold coins.\n\n"
                "### Delivery Notes\n\n* Tone: calm and authoritative.\n"
            )},
            {"id": "sec_3", "description": (
                "| Claim | Status | Source |\n| --- | --- | --- |\n"
                "| Form 1040-ES function | VERIFIED | IRS |\n"
            )},
        ]
        calls = self._run(project, tts_result={"out_dir": self.dir})
        self.assertIn("Stop waiting until April", calls["text"])
        self.assertIn("Use Form 1040-ES", calls["text"])
        self.assertNotIn("Visuals", calls["text"])
        self.assertNotIn("3D glass bucket", calls["text"])
        self.assertNotIn("Delivery Notes", calls["text"])
        self.assertNotIn("VERIFIED", calls["text"])


class RenderResilienceTests(unittest.TestCase):
    def test_merge_warnings_dedupes_and_preserves_order(self):
        merged = render._merge_warnings(
            ["engine fallback", "dup", ""],
            ["dup", "voiceover fallback", "   "])
        self.assertEqual(merged, ["engine fallback", "dup", "voiceover fallback"])

    def test_finalize_keeps_prior_warnings(self):
        project = {"id": "gp_1", "title": "T", "division": "youtube"}
        record = {"project_id": "gp_1"}
        saved = {}
        with mock.patch.object(render, "_update", return_value={}), \
             mock.patch.object(render.store, "get_render",
                               return_value={"warnings": ["engine fallback"]}), \
             mock.patch.object(render.studio_media, "add_bytes",
                               return_value={"id": "sm_1", "size": 10}), \
             mock.patch.object(render, "_complete",
                               side_effect=lambda rid, patch: saved.update(patch)), \
             mock.patch.object(render, "_link_render", return_value=None):
            render._finalize("gr_1", project, record, b"data",
                             ["new warning"], True, 12.0,
                             provider="genesis-ffmpeg")
        self.assertEqual(saved["warnings"], ["engine fallback", "new warning"])

    def test_fallback_still_png_is_valid_image(self):
        png = render._fallback_still_png(
            {"title": "Tax tips"}, {"id": "scene_1", "title": "Hook"})
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(len(png), 100)

    def test_failed_image_scene_gets_fallback_still_not_dropped(self):
        project = {"id": "gp_fb", "title": "Fallback",
                   "settings": {"aspect_ratio": "16:9"}}
        scene = {"id": "scene_1", "title": "Hook", "kind": "image"}
        attached = []
        updates = []
        with mock.patch.object(render.studio_media, "add_bytes",
                               return_value={"id": "sm_fb"}) as add, \
             mock.patch.object(render, "_attach_scene_media",
                               side_effect=lambda pid, sid, mid: attached.append((pid, sid, mid))), \
             mock.patch.object(render.store, "get_render",
                               return_value={"warnings": ["existing"]}), \
             mock.patch.object(render, "_update",
                               side_effect=lambda rid, **patch: updates.append(patch)):
            render._fallback_image_for_scene(
                "gr_fb", project, scene, "Hook", "quota exceeded")
        self.assertEqual(attached, [("gp_fb", "scene_1", "sm_fb")])
        self.assertEqual(add.call_args[0][1], "image/png")
        merged = updates[-1]["warnings"]
        self.assertIn("existing", merged)
        self.assertTrue(any("quota exceeded" in w for w in merged))
        self.assertTrue(any("fallback still" in w for w in merged))

    def test_voiceover_fallback_warning_merges_with_existing(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as out_dir:
            with open(os.path.join(out_dir, "voice.mp3"), "wb") as handle:
                handle.write(b"ID3")
            project = {
                "id": "gp_vo_warn", "division": "youtube", "title": "Warn",
                "source": {"config_snapshot": {"voice": "en-US-TestVoiceNeural"}},
                "scenes": [{"id": "s1", "title": "Hook",
                            "description": "Hello there."}],
                "audio": {},
            }
            updates = []
            with mock.patch.object(render, "_update",
                                   side_effect=lambda rid, **patch: updates.append(patch)), \
                 mock.patch.object(render.store, "get_render",
                                   return_value={"warnings": ["engine fallback"]}), \
                 mock.patch.object(render.studio_media, "add_bytes",
                                   return_value={"id": "sm_v", "size": 3}), \
                 mock.patch("backend.genesis.store.update_project", return_value={}), \
                 mock.patch("backend.youtube_production.resolve_voiceover_selection",
                           return_value={
                               "provider": "edge",
                               "model_id": "edge-multilingual",
                               "voice_id": "en-US-TestVoiceNeural"}), \
                 mock.patch("backend.youtube_production.synthesize_project_voiceover",
                           return_value={
                               "out_dir": out_dir,
                               "voice": "en-US-TestVoiceNeural",
                               "provider": "edge",
                               "model_id": "edge-multilingual",
                               "warnings": ["engine fallback",
                                            "Voiceover: fell back to Edge TTS."]}):
                render._ensure_voiceover("gr_warn", project)
        final = updates[-1]
        self.assertEqual(final["progress_percent"], 76)
        self.assertEqual(final["warnings"],
                         ["engine fallback", "Voiceover: fell back to Edge TTS."])


class EdgeVoiceResolutionTests(unittest.TestCase):
    def test_voice_short_names_pass_through(self):
        from backend import youtube_production
        self.assertEqual(
            youtube_production.resolve_edge_voice("en-US-TestVoiceNeural"),
            "en-US-TestVoiceNeural",
        )

    def test_descriptive_voices_resolve_to_valid_short_names(self):
        from backend import youtube_production
        self.assertEqual(
            youtube_production.resolve_edge_voice(
                "Professional, calm American-English narration"),
            youtube_production.EDGE_VOICE_DEFAULT,
        )
        self.assertEqual(
            youtube_production.resolve_edge_voice("Warm British female narrator"),
            "en-GB-HollieNeural",
        )
        self.assertEqual(
            youtube_production.resolve_edge_voice("Tagalog male voice"),
            "fil-PH-AngeloNeural",
        )
        resolved = youtube_production.resolve_edge_voice("calm narration")
        self.assertRegex(resolved, r"^[a-z]{2,}-[A-Z]{2}-.+Neural$")

    def test_generate_voiceover_falls_back_when_a_voice_fails(self):
        from backend import youtube_production
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        attempted = []

        def fake_run(argv, timeout=600):
            voice = argv[argv.index("--voice") + 1]
            attempted.append(voice)
            if len(attempted) == 1:
                raise youtube_production.ProductionError(
                    "tool_error", "The service closed the connection (close code 1006).", 500)
            return {"ok": True, "voice": voice}

        with mock.patch.object(youtube_production, "_pick_python", return_value="py"), \
             mock.patch.object(youtube_production, "_run_json_tool", side_effect=fake_run):
            result = youtube_production.generate_voiceover(
                "Narration text.",
                voice="Professional, calm American-English narration",
                out_dir=tmp.name,
            )
        self.assertEqual(attempted[0], "en-US-AndrewMultilingualNeural")
        self.assertEqual(attempted[1], "en-US-AndrewNeural")
        self.assertEqual(result["voice"], "en-US-AndrewNeural")
        self.assertEqual(result["requested_voice"], "en-US-AndrewMultilingualNeural")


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
