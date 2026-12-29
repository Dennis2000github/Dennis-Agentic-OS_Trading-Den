"""Tests for COSMOS YouTube Division / GENESIS local video production integration."""

import json
import os
import sys
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from backend import genesis_api, skill_access, youtube_production


class TestYoutubeProductionIntegration(unittest.TestCase):
    def test_profiles_include_landscape_and_shorts_1080p(self):
        status, data = genesis_api.handle("GET", "/api/cosmos/genesis/youtube-production/profiles")
        self.assertEqual(status, 200)
        ids = {p["id"]: p for p in data["profiles"]}
        self.assertIn("youtube_landscape_1080p", ids)
        self.assertIn("youtube_shorts_1080p", ids)
        self.assertEqual((ids["youtube_landscape_1080p"]["width"], ids["youtube_landscape_1080p"]["height"]), (1920, 1080))
        self.assertEqual((ids["youtube_shorts_1080p"]["width"], ids["youtube_shorts_1080p"]["height"]), (1080, 1920))

    def test_all_five_new_skills_discoverable_and_validated(self):
        status, data = genesis_api.handle("GET", "/api/cosmos/genesis/youtube-production/skills")
        self.assertEqual(status, 200)
        self.assertEqual(data["missing"], [])
        by_name = {s["name"]: s for s in data["skills"]}
        for required in ("threejs-skills", "rea-video", "video-watch-qa", "cinematic-skills", "webapp-testing"):
            self.assertIn(required, by_name)
            self.assertTrue(by_name[required]["enabled"])
            self.assertTrue(by_name[required]["integrity_ok"])
            resolved = skill_access.resolve_skill(required)
            self.assertEqual(resolved.get("name"), required)

    def test_agent_role_map_reuses_existing_cosmos_agents(self):
        mapping = youtube_production.AGENT_ROLE_MAP
        self.assertEqual(mapping["argus"]["cosmos_agent"], "andromeda")
        self.assertEqual(mapping["oracle"]["cosmos_agent"], "polaris")
        self.assertEqual(mapping["daedalus"]["cosmos_agent"], "quasar")
        self.assertEqual(mapping["muse"]["cosmos_agent"], "pleiades")
        self.assertEqual(mapping["apollo"]["cosmos_agent"], "helios")
        self.assertEqual(mapping["genesis"]["cosmos_agent"], "genesis")

    def test_camera_plan_landscape_and_vertical(self):
        status, res_16 = genesis_api.handle(
            "POST", "/api/cosmos/genesis/youtube-production/camera-plan",
            body={"moves": ["push_in", "dutch_angle", "macro"], "aspect_ratio": "16:9"},
        )
        self.assertEqual(status, 200)
        keys_16 = res_16["camera_keys"]
        self.assertEqual(len(keys_16), 3)
        self.assertEqual(keys_16[0]["t"], 0.0)
        self.assertEqual(keys_16[-1]["t"], 1.0)
        self.assertLess(keys_16[0]["t"], keys_16[1]["t"])

        keys_9 = youtube_production.build_camera_plan(["push_in", "dutch_angle", "macro"], aspect_ratio="9:16")
        self.assertGreater(keys_9[0]["pos"][2], keys_16[0]["pos"][2])
        self.assertGreater(keys_9[0]["fov"], keys_16[0]["fov"])

    def test_tool_status_shape_is_honest(self):
        status, data = genesis_api.handle("GET", "/api/cosmos/genesis/youtube-production/status")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        tools = data["tools"]
        for key in ("node", "npm", "python_venv", "edge_tts", "ffmpeg", "chrome", "yt_dlp"):
            self.assertIn(key, tools)
            self.assertIn("available", tools[key])
        self.assertTrue(tools["ffmpeg"]["available"])
        self.assertTrue(tools["chrome"]["available"])
        self.assertTrue(tools["yt_dlp"]["available"])
        self.assertFalse(data["resource_profile"]["local_llm_required"])


if __name__ == "__main__":
    unittest.main()
