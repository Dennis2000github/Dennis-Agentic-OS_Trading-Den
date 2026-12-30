"""Unit tests for the GENESIS local WebGL render engine, readiness gate,
style presets, engine selection with stills fallback, and style cloning.

Run:  python3 -m unittest tests.test_genesis_webgl
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import genesis  # noqa: E402
from backend import genesis_render as render  # noqa: E402
from backend import genesis_style_clone as clone  # noqa: E402
from backend import genesis_style_presets as presets  # noqa: E402
from backend import genesis_webgl_render as webgl  # noqa: E402


def _ready_report(ready=True):
    return {
        "ok": True,
        "engine": "local-webgl",
        "webgl_ready": ready,
        "tools": {name: {"available": ready, "version": "1"} for name in webgl.CORE_TOOLS},
        "skills": {"required": list(webgl.CORE_SKILLS),
                   "installed": list(webgl.CORE_SKILLS) if ready else [],
                   "missing": [] if ready else ["threejs-skills"]},
        "missing_tools": [] if ready else ["node"],
        "max_duration_seconds": webgl.WEBGL_MAX_SECONDS,
    }


class ReadinessTests(unittest.TestCase):
    def test_ready_when_all_tools_and_skills_present(self):
        status = {"tools": {name: {"available": True, "version": "x"} for name in webgl.CORE_TOOLS}}
        skills = {"skills": [{"name": n} for n in webgl.CORE_SKILLS], "missing": []}
        with mock.patch("backend.youtube_production.tool_status", return_value=status), \
             mock.patch("backend.youtube_production.list_production_skills", return_value=skills):
            report = webgl.readiness()
        self.assertTrue(report["webgl_ready"])
        self.assertEqual(report["missing_tools"], [])

    def test_not_ready_when_a_tool_is_missing(self):
        status = {"tools": {name: {"available": True} for name in webgl.CORE_TOOLS}}
        status["tools"]["chrome"] = {"available": False}
        skills = {"skills": [{"name": n} for n in webgl.CORE_SKILLS], "missing": []}
        with mock.patch("backend.youtube_production.tool_status", return_value=status), \
             mock.patch("backend.youtube_production.list_production_skills", return_value=skills):
            report = webgl.readiness()
        self.assertFalse(report["webgl_ready"])
        self.assertIn("chrome", report["missing_tools"])


class PresetTests(unittest.TestCase):
    def test_builtin_preset_for_the_16_styles(self):
        preset = presets.preset_for("video-rick-clips-3d-stickman")
        self.assertEqual(preset["palette"]["primary"], "#f5c451")
        self.assertIn("tracking", preset["camera_moves"])

    def test_unknown_style_gets_a_deterministic_variation(self):
        first = presets.preset_for("video-style-clone-anything")
        second = presets.preset_for("video-style-clone-anything")
        self.assertEqual(first["camera_moves"], second["camera_moves"])

    def test_custom_persisted_preset_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(presets, "PRESETS_FILE", os.path.join(tmp, "presets.json")), \
                 mock.patch.object(presets, "_CUSTOM_PRESETS", None):
                presets.save_custom_preset("video-style-clone-x", {
                    "palette": {"primary": "#123456"}, "camera_moves": ["macro"],
                })
                preset = presets.preset_for("video-style-clone-x")
        self.assertEqual(preset["palette"]["primary"], "#123456")
        self.assertEqual(preset["camera_moves"], ["macro"])
        self.assertTrue(preset["measured"])

    def test_invalid_moves_fall_back(self):
        preset = presets.normalize_preset({"camera_moves": ["teleport"], "palette": {"primary": "nope"}})
        self.assertNotIn("teleport", preset["camera_moves"])
        self.assertTrue(preset["palette"]["primary"].startswith("#"))


class EngineSelectionTests(unittest.TestCase):
    """_try_webgl: WebGL first, honest stills fallback."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.patches = [
            mock.patch.object(render.store, "RENDERS_FILE", os.path.join(self.tmp.name, "renders.json")),
            mock.patch.object(render.store, "PROJECTS_FILE", os.path.join(self.tmp.name, "projects.json")),
        ]
        for patch in self.patches:
            patch.start()
        # A queued render record so engine selection can record provenance.
        render.store.insert_render({
            "id": "gr_x", "project_id": "gp_webgl", "division": "youtube",
            "status": "queued", "stage": "queued", "detail": "Queued.",
            "progress_percent": 0, "engine_path": None, "error": None,
            "warnings": [], "provider_jobs": [], "captions_burned": False,
            "media_id": None, "output_size": None, "duration_seconds": None,
            "cancel_requested": False,
            "created_at": 1, "created_iso": "2026-01-01T00:00:00Z",
            "started_at": None, "finished_at": None,
        })

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def _project(self, narration_words=200):
        narration = " ".join("word%d" % i for i in range(narration_words))
        return {
            "id": "gp_webgl",
            "division": "youtube",
            "title": "WebGL check",
            "settings": {"aspect_ratio": "16:9", "render_engine": "auto"},
            "source": {"style_skill_id": "video-rick-clips-3d-stickman",
                       "config_snapshot": {"voice": "en-US-TestVoice"}},
            "scenes": [{"id": "scene_1", "description": narration,
                        "kind": "image", "media_id": None}],
            "audio": {},
        }

    def test_falls_back_when_not_ready(self):
        with mock.patch.object(webgl, "readiness", return_value=_ready_report(ready=False)):
            outcome = render._try_webgl("gr_x", self._project())
        self.assertIsNone(outcome)
        record = render.store.get_render("gr_x")
        self.assertEqual(record["engine_path"], "stills-ffmpeg")
        self.assertTrue(any("missing" in w for w in record["warnings"]))

    def test_falls_back_for_long_form(self):
        with mock.patch.object(webgl, "readiness", return_value=_ready_report(True)):
            outcome = render._try_webgl("gr_x", self._project(narration_words=2000))
        self.assertIsNone(outcome)
        record = render.store.get_render("gr_x")
        self.assertTrue(any("stills pipeline" in w for w in record["warnings"]))

    def test_engine_choice_stills_is_honored(self):
        project = self._project()
        project["settings"]["render_engine"] = "stills"
        with mock.patch.object(webgl, "readiness", return_value=_ready_report(True)):
            outcome = render._try_webgl("gr_x", project)
        self.assertIsNone(outcome)

    def test_success_returns_render_payload(self):
        payload = {
            "data": b"mp4-bytes", "duration_s": 42.0, "frames": 1260,
            "style_skill_id": "video-rick-clips-3d-stickman",
            "qa": {"ok": True}, "srt": "1\n00:00:00,000 --> 00:00:01,000\nhi\n",
        }
        with mock.patch.object(webgl, "readiness", return_value=_ready_report(True)), \
             mock.patch.object(webgl, "render_webgl", return_value=payload):
            outcome = render._try_webgl("gr_x", self._project())
        self.assertIsInstance(outcome, dict)
        self.assertEqual(outcome["extra_meta"]["engine_path"], "local-webgl")
        record = render.store.get_render("gr_x")
        self.assertEqual(record["engine_path"], "local-webgl")

    def test_midflight_failure_falls_back_with_reason(self):
        from backend import genesis_render as render_module

        with mock.patch.object(webgl, "readiness", return_value=_ready_report(True)), \
             mock.patch.object(webgl, "render_webgl",
                               side_effect=render_module.RenderError("webgl_qa_failed", "QA failed", 422)):
            outcome = render._try_webgl("gr_x", self._project())
        self.assertIsNone(outcome)
        record = render.store.get_render("gr_x")
        self.assertTrue(any("webgl_qa_failed" in w for w in record["warnings"]))


class SettingsEngineTests(unittest.TestCase):
    def test_settings_accept_render_engine(self):
        settings = genesis._clean_settings({"render_engine": "webgl"})
        self.assertEqual(settings["render_engine"], "webgl")
        settings = genesis._clean_settings({"render_engine": "bogus"})
        self.assertEqual(settings["render_engine"], "auto")


class CloneStyleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.patches = [
            mock.patch.object(clone.presets, "PRESETS_FILE", os.path.join(self.tmp.name, "presets.json")),
            mock.patch.object(clone.presets, "_CUSTOM_PRESETS", None),
            mock.patch("backend.skill_access.VAULT_SKILLS_ROOT", return_value=self.tmp.name),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def _analysis(self, palette=None, avg_shot=3.0, scenes=8, luma=100.0):
        palette = palette or ["#1a2b4c", "#e6b93f", "#c0392b", "#f5f5f0"]
        return {
            "technical": {"width": 1080, "height": 1920},
            "scenes": [{"scene_index": i, "color_palette": palette, "mean_luma": luma,
                        "duration_s": avg_shot} for i in range(scenes)],
            "pacing": {"scene_count": scenes, "avg_shot_duration_s": avg_shot,
                       "cuts_per_minute": round(60.0 / avg_shot, 1)},
            "lighting": {"mean_luma": luma},
            "color_palette": palette,
        }

    def test_requires_three_references(self):
        with self.assertRaises(clone.StyleCloneError) as ctx:
            clone.clone_style({"name": "X", "reference_urls": ["https://youtu.be/a"]})
        self.assertEqual(ctx.exception.code, "references_required")

    def test_clone_creates_vault_skill_preset_and_registry_entry(self):
        urls = ["https://youtu.be/a", "https://youtu.be/b", "https://youtu.be/c"]
        registered = {}

        def fake_register(name, path, sources=None, meta=None, **kwargs):
            registered["name"] = name
            registered["meta"] = meta
            return {"name": name}

        with mock.patch("backend.youtube_production.analyze_reference",
                        side_effect=lambda url, **kw: self._analysis()), \
             mock.patch("backend.skill_access.ensure_registered", return_value={"name": "x"}) as ensure, \
             mock.patch("backend.skill_registry.register", side_effect=fake_register):
            result = clone.clone_style({"name": "Budget War", "reference_urls": urls})
        self.assertTrue(result["ok"])
        self.assertEqual(result["skill_id"], "video-style-clone-budget-war")
        skill_path = os.path.join(self.tmp.name, result["skill_id"], "SKILL.md")
        self.assertTrue(os.path.isfile(skill_path))
        with open(skill_path, encoding="utf-8") as handle:
            content = handle.read()
        for part in ("Storytelling formula", "Visual design", "Color system",
                     "Lighting & post", "Camera choreography", "Initial generation prompt"):
            self.assertIn(part, content)
        self.assertEqual(registered["meta"]["category"], "video_style_template")
        ensure.assert_called_once()
        # Preset lands in the style presets store with the measured flag.
        self.assertTrue(result["preset"]["measured"])
        self.assertIn(result["preset"]["palette"]["primary"], result["preset"]["palette"].values())

    def test_clone_fails_honestly_when_analysis_fails(self):
        urls = ["https://youtu.be/a", "https://youtu.be/b", "https://youtu.be/c"]
        with mock.patch("backend.youtube_production.analyze_reference",
                        side_effect=lambda url, **kw: {"error": "download blocked"}):
            with self.assertRaises(clone.StyleCloneError) as ctx:
                clone.clone_style({"name": "X", "reference_urls": urls})
        self.assertEqual(ctx.exception.code, "analysis_failed")


class ProcessCancelTests(unittest.TestCase):
    def test_cancelled_tool_subprocess_is_terminated(self):
        import time
        from backend import youtube_production

        seen = {}
        started = time.time()
        with self.assertRaises(youtube_production.ProductionError) as ctx:
            youtube_production._run_json_tool(
                [sys.executable, "-c", "import time; time.sleep(60)"],
                timeout=30,
                cancel_check=lambda: time.time() - started > 0.2,
                on_process=lambda proc: seen.__setitem__("proc", proc))
        self.assertEqual(ctx.exception.code, "cancelled")
        self.assertLess(time.time() - started, 10)
        self.assertIsNotNone(seen.get("proc"))
        self.assertIsNotNone(seen["proc"].poll())


if __name__ == "__main__":
    unittest.main()
