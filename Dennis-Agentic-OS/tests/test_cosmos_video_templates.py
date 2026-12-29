"""Acceptance tests for the shared COSMOS Video Template Registry & Config."""

import os
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from backend import cosmos_api, cosmos_video_templates


class TestSharedCosmosVideoTemplates(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg_path = os.path.join(self.tmp.name, "video_configs.json")
        self.patcher = mock.patch.object(cosmos_video_templates, "CONFIG_FILE", self.cfg_path)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def test_central_registry_lists_templates_without_genesis_prefix(self):
        status, data = cosmos_api.handle("GET", "/api/cosmos/video-templates")
        self.assertEqual(status, 200)
        self.assertEqual(data["scope"], "shared_cosmos_registry")
        self.assertEqual(data["style_templates_count"], 16)
        ids = {t["id"] for t in data["templates"]}
        expected_16 = (
            "video-rick-clips-3d-stickman",
            "video-vox-editorial-explainer",
            "video-engineered-within-3d-cutaway",
            "video-pixelatepast-blocky-storytime",
            "video-zelva-25d-parallax-story",
            "video-zack-d-3d-explainer",
            "video-fern-3d-noir-documentary",
            "video-all-answers-science-paradox",
            "video-mythic-shadow-puppet-theater",
            "video-cgp-grey-stickman-essay",
            "video-guldies-claymation-stopmotion",
            "video-paint-explainer-comic-listicle",
            "video-minutephysics-whiteboard-doodle",
            "video-aimkid-rubber-hose-cartoon",
            "video-three-d-series-civil-physics",
            "video-ghibli-anime-cooking-asmr",
        )
        for tid in expected_16:
            self.assertIn(tid, ids)
        for required in ("threejs-skills", "rea-video", "video-watch-qa", "cinematic-skills", "webapp-testing", "cartoon-audio-short", "reference-video-recreation"):
            self.assertIn(required, ids)
        # First 16 templates returned must be the 16 imported style templates
        self.assertTrue(all(t["category"] == "video_style_template" for t in data["templates"][:16]))

    def test_template_detail_returns_original_skill_md(self):
        status, data = cosmos_api.handle("GET", "/api/cosmos/video-templates/cinematic-skills")
        self.assertEqual(status, 200)
        self.assertIn("Cinematic Skills", data["template"]["skill_md"])

    def test_contextual_recommendations_return_top_3_without_auto_apply(self):
        status, data = cosmos_api.handle(
            "POST", "/api/cosmos/video-templates/recommend",
            body={"agent_id": "quasar", "division": "youtube", "topic": "reverse engineer pacing of a viral video"},
        )
        self.assertEqual(status, 200)
        self.assertFalse(data["auto_applied"])
        self.assertEqual(len(data["recommendations"]), 3)
        self.assertTrue(all(r["reasons"] for r in data["recommendations"]))
        self.assertEqual(data["recommendations"][0]["template_id"], "rea-video")

    def test_channel_default_does_not_leak_to_non_youtube_division(self):
        cosmos_video_templates.set_default("channel", "yt_ch_1", "cartoon-audio-short", agent_id="polaris")
        yt = cosmos_video_templates.resolve_effective_default(division="youtube", channel_id="yt_ch_1")
        self.assertEqual(yt["source_scope"], "channel")
        self.assertEqual(yt["default"]["template_id"], "cartoon-audio-short")

        ads = cosmos_video_templates.resolve_effective_default(division="ads", channel_id="yt_ch_1")
        self.assertNotEqual(ads["source_scope"], "channel")

    def test_shared_config_conflict_protection_and_user_guard(self):
        status, created = cosmos_api.handle(
            "POST", "/api/cosmos/video-templates/configs",
            body={"project_id": "proj_1", "division": "youtube", "template_id": "threejs-skills", "selected_by_agent": "andromeda", "selection_source": "user"},
        )
        self.assertEqual(status, 201)
        cfg = created["config"]
        self.assertFalse(cfg["auto_execute"])
        cid = cfg["config_id"]

        # AI cannot silently overwrite an explicit user template selection
        s_guard, err_guard = cosmos_api.handle(
            "PATCH", f"/api/cosmos/video-templates/configs/{cid}",
            body={"template_id": "rea-video", "updated_by_agent": "polaris", "selection_source": "ai_recommendation"},
        )
        self.assertEqual(s_guard, 409)
        self.assertEqual(err_guard["code"], "user_selection_protected")

        # Stale optimistic version is rejected
        s_ver, err_ver = cosmos_api.handle(
            "PATCH", f"/api/cosmos/video-templates/configs/{cid}",
            body={"aspect_ratio": "9:16", "expected_version": 99, "updated_by_agent": "pleiades", "selection_source": "user"},
        )
        self.assertEqual(s_ver, 409)
        self.assertEqual(err_ver["code"], "version_conflict")

        # User update succeeds, advances version, preserves history
        s_ok, updated = cosmos_api.handle(
            "PATCH", f"/api/cosmos/video-templates/configs/{cid}",
            body={"aspect_ratio": "9:16", "expected_version": 1, "updated_by_agent": "pleiades", "selection_source": "user"},
        )
        self.assertEqual(s_ok, 200)
        self.assertEqual(updated["config"]["version"], 2)
        self.assertEqual(updated["config"]["resolution"], "1080x1920")
        self.assertEqual(len(updated["config"]["revision_history"]), 2)

    def test_significant_change_after_approval_triggers_needs_review(self):
        cfg = cosmos_video_templates.create_config({
            "project_id": "proj_2", "division": "youtube", "template_id": "threejs-skills",
            "selected_by_agent": "owner", "selection_source": "user",
        })
        approved = cosmos_video_templates.update_config(cfg["config_id"], {"approval_status": "approved", "updated_by_agent": "owner"})
        self.assertEqual(approved["approval_status"], "approved")

        changed = cosmos_video_templates.update_config(cfg["config_id"], {
            "template_id": "cinematic-skills", "updated_by_agent": "owner", "selection_source": "user",
        })
        self.assertEqual(changed["approval_status"], "needs_review")

    def test_handoff_preserves_template_and_provenance(self):
        cfg = cosmos_video_templates.create_config({
            "project_id": "proj_3", "division": "youtube", "template_id": "cartoon-audio-short",
            "selected_by_agent": "andromeda", "selection_source": "user",
        })
        s, res = cosmos_api.handle(
            "POST", f"/api/cosmos/video-templates/configs/{cfg['config_id']}/handoff",
            body={"from_agent": "andromeda", "to_agent": "pleiades", "note": "Write script for selected style"},
        )
        self.assertEqual(s, 200)
        self.assertEqual(res["handoff"]["template_id"], "cartoon-audio-short")
        self.assertEqual(res["config"]["handoff_log"][0]["to_agent"], "pleiades")
        self.assertEqual(res["config"]["template_id"], "cartoon-audio-short")


if __name__ == "__main__":
    unittest.main()
