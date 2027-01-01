"""Unit tests for COSMOS configuration templates and effective snapshots.

Run:  python3 -m unittest tests.test_cosmos_config
"""

import copy
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import cosmos_common as common  # noqa: E402
from backend import cosmos_config as config  # noqa: E402
from backend import youtube_channels  # noqa: E402
from backend import youtube_common  # noqa: E402


CHANNEL = {
    "id": "ytch_test",
    "name": "Test Channel",
    "tagline": "Testing",
    "description": "A channel for tests.",
    "content_niche": "Small business finance",
    "target_audience": "Small business owners",
    "audience_age_focus": "25-54",
    "language": "en-US",
    "country": "US",
    "content_pillars": [{"id": "tax", "label": "Tax Intelligence", "allocation": 50}],
    "publishing": {},
}


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.patches = [
            mock.patch.object(common, "CONFIG_FILE", os.path.join(self.dir, "config.json")),
            mock.patch.object(common, "ADS_BACKLOG_FILE", os.path.join(self.dir, "backlog.json")),
            mock.patch.object(config.studio_workspaces, "get_settings", return_value={}),
            mock.patch.object(config, "_resolve_channel", return_value=CHANNEL),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def test_defaults_are_five_ads_and_sixteen_youtube_style_templates(self):
        data = config.config_public()
        self.assertEqual(len(data["ads_templates"]), 5)
        self.assertEqual(len(data["youtube_templates"]), 16)
        self.assertEqual(
            [t["name"] for t in data["ads_templates"]],
            ["Women's Apparel", "Beauty & Skincare", "Electronics & Gadgets", "Home & Living", "Health & Lifestyle"],
        )
        expected_youtube_ids = {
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
        }
        self.assertEqual({t["id"] for t in data["youtube_templates"]}, expected_youtube_ids)
        self.assertIn(data["active_youtube_template_id"], expected_youtube_ids)
        for template in data["youtube_templates"]:
            self.assertIn(template["format"], ("longform", "shorts"))
            self.assertTrue(template["structure"])
            self.assertGreaterEqual(template["default_duration_min"], 1)
            self.assertTrue(template["name"])
            self.assertTrue(template["description"])
            self.assertNotEqual(template["description"].strip(), ">-")
            self.assertTrue(template["skill_path"])

    def test_legacy_youtube_templates_are_migrated_to_skill_templates(self):
        legacy = {
            "version": common.SCHEMA_VERSION,
            "ads_templates": copy.deepcopy(config.DEFAULT_ADS_TEMPLATES),
            "youtube_templates": [
                {
                    "id": "educational-video", "name": "Educational Video", "description": "x",
                    "video_style": "x", "format": "longform", "default_duration_min": 12,
                    "structure": ["Hook"], "visual_approach": "x", "script_direction": "x",
                    "audience_interests": [], "restrictions": [],
                },
                {
                    "id": "faceless-youtube", "name": "Faceless YouTube", "description": "x",
                    "video_style": "x", "format": "longform", "default_duration_min": 10,
                    "structure": ["Hook"], "visual_approach": "x", "script_direction": "x",
                    "audience_interests": [], "restrictions": [],
                },
            ],
            "active_ads_template_id": "womens-apparel",
            "active_youtube_template_id": "faceless-youtube",
            "active_youtube_channel_id": None,
        }
        with open(common.CONFIG_FILE, "w", encoding="utf-8") as fh:
            import json
            json.dump(legacy, fh)
        data = config.config_public()
        ids = {t["id"] for t in data["youtube_templates"]}
        self.assertEqual(len(ids), 16)
        self.assertNotIn("educational-video", ids)
        self.assertNotIn("faceless-youtube", ids)
        self.assertEqual(data["active_youtube_template_id"], "video-vox-editorial-explainer")
        with open(common.CONFIG_FILE, encoding="utf-8") as fh:
            persisted = json.load(fh)
        self.assertNotIn("faceless-youtube", {t["id"] for t in persisted["youtube_templates"]})

    def test_editing_a_template_persists_and_leaves_others(self):
        before = config.get_template("ads", "womens-apparel")
        updated = config.update_template("ads", "womens-apparel", {
            "name": "Women's Apparel PH",
            "product_interests": ["Dresses", "Linen sets"],
            "price_range": {"min": 500, "max": 900, "currency": "PHP"},
        })
        self.assertEqual(updated["name"], "Women's Apparel PH")
        self.assertEqual(updated["product_interests"], ["Dresses", "Linen sets"])
        again = config.get_template("ads", "womens-apparel")
        self.assertEqual(again["name"], "Women's Apparel PH")
        self.assertNotEqual(before["name"], again["name"])
        other = config.get_template("ads", "beauty-skincare")
        self.assertEqual(other["name"], "Beauty & Skincare")

    def test_template_edit_rejects_empty_name_and_bad_format(self):
        with self.assertRaises(common.CosmosError):
            config.update_template("ads", "womens-apparel", {"name": "  "})
        with self.assertRaises(common.CosmosError):
            config.update_template("youtube", "video-vox-editorial-explainer", {"format": "podcast"})

    def test_editing_a_youtube_skill_template_persists(self):
        updated = config.update_template("youtube", "video-vox-editorial-explainer", {
            "name": "Vox Editorial (House Style)",
            "structure": ["Cold open", "Proof", "Payoff"],
        })
        self.assertEqual(updated["name"], "Vox Editorial (House Style)")
        self.assertEqual(updated["structure"], ["Cold open", "Proof", "Payoff"])
        self.assertEqual(config.get_template("youtube", "video-vox-editorial-explainer")["name"], "Vox Editorial (House Style)")

    def test_active_template_selection_is_validated_and_persisted(self):
        result = config.set_active_template("ads", "home-living")
        self.assertEqual(result["active_ads_template_id"], "home-living")
        self.assertEqual(config.config_public()["active_ads_template_id"], "home-living")
        with self.assertRaises(common.CosmosError) as ctx:
            config.set_active_template("ads", "does-not-exist")
        self.assertEqual(ctx.exception.status, 404)

    def test_ads_snapshot_uses_active_template_and_freezes_on_edit(self):
        snapshot = config.effective("ads")
        self.assertEqual(snapshot["domain"], "ads")
        self.assertEqual(snapshot["template_id"], "womens-apparel")
        self.assertEqual(snapshot["template"]["name"], "Women's Apparel")
        frozen = copy.deepcopy(snapshot)

        config.update_template("ads", "womens-apparel", {"name": "Renamed Later"})
        self.assertEqual(frozen["template"]["name"], "Women's Apparel")
        refreshed = config.effective("ads")
        self.assertEqual(refreshed["template"]["name"], "Renamed Later")
        self.assertNotEqual(frozen["template"], refreshed["template"])

    def test_youtube_snapshot_includes_channel_and_template(self):
        snapshot = config.effective("youtube")
        self.assertEqual(snapshot["domain"], "youtube")
        self.assertEqual(snapshot["channel_id"], "ytch_test")
        self.assertEqual(snapshot["channel"]["content_niche"], "Small business finance")
        self.assertEqual(snapshot["template_id"], "video-vox-editorial-explainer")
        self.assertIn("captured_at", snapshot)

    def test_unknown_domain_rejected(self):
        with self.assertRaises(common.CosmosError) as ctx:
            config.effective("email")
        self.assertEqual(ctx.exception.status, 404)

    def test_set_active_channel_syncs_workspace_editorial_profile(self):
        with mock.patch("backend.youtube_channels.get_channel", return_value=CHANNEL), \
                mock.patch(
                    "backend.youtube_channels.activate_channel",
                    return_value={"active_channel_id": CHANNEL["id"]},
                ) as activate:
            result = config.set_active_channel(CHANNEL["id"])
        self.assertEqual(result["active_youtube_channel_id"], CHANNEL["id"])
        activate.assert_called_once_with(CHANNEL["id"])
        self.assertEqual(config.config_public()["active_youtube_channel_id"], CHANNEL["id"])

    def test_update_youtube_channel_persists_only_editorial_fields(self):
        updated = dict(CHANNEL, content_niche="Home coffee brewing")
        with mock.patch("backend.youtube_channels.update_channel", return_value=updated) as update:
            result = config.update_youtube_channel(CHANNEL["id"], {
                "content_niche": "Home coffee brewing",
                "target_audience": "Home baristas",
                "youtube_account": {"channel_id": "UCLive", "connected": True},
                "id": "ytch_other",
                "connected": True,
            })
        self.assertEqual(result["content_niche"], "Home coffee brewing")
        update.assert_called_once_with(CHANNEL["id"], {
            "content_niche": "Home coffee brewing",
            "target_audience": "Home baristas",
        })

    def test_update_youtube_channel_requires_editorial_fields_and_maps_errors(self):
        with self.assertRaises(common.CosmosError) as ctx:
            config.update_youtube_channel(CHANNEL["id"], {"youtube_account": {"channel_id": "UCLive"}})
        self.assertEqual(ctx.exception.status, 400)
        self.assertEqual(ctx.exception.code, "invalid_channel")

        with mock.patch(
            "backend.youtube_channels.update_channel",
            side_effect=youtube_common.YoutubeError("invalid_channel", "Niche is too long.", 400),
        ):
            with self.assertRaises(common.CosmosError) as ctx:
                config.update_youtube_channel(CHANNEL["id"], {"content_niche": "x" * 400})
        self.assertEqual(ctx.exception.status, 400)
        self.assertEqual(ctx.exception.message, "Niche is too long.")


if __name__ == "__main__":
    unittest.main()


class StyleSyncTests(unittest.TestCase):
    """Editorial profile ↔ selected video style synchronization."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.patches = [
            mock.patch.object(common, "COSMOS_DIR", os.path.join(self.dir, "cosmos")),
            mock.patch.object(common, "CONFIG_FILE", os.path.join(self.dir, "cosmos", "config.json")),
            mock.patch.object(common, "EXECUTIONS_FILE", os.path.join(self.dir, "cosmos", "executions.json")),
            mock.patch.object(common, "RECOMMENDATIONS_FILE", os.path.join(self.dir, "cosmos", "recommendations.json")),
            mock.patch.object(common, "ADS_BACKLOG_FILE", os.path.join(self.dir, "cosmos", "ads", "backlog.json")),
            mock.patch.object(youtube_common, "YOUTUBE_DIR", os.path.join(self.dir, "youtube")),
            mock.patch.object(config.studio_workspaces, "get_settings", return_value={}),
            mock.patch.object(config.studio_workspaces, "update_settings", return_value={}),
            mock.patch.object(youtube_channels, "_sync_connected_account", return_value=None),
            mock.patch("backend.script_auto.enqueue_pending_for_profile", return_value=[]),
        ]
        for patch in self.patches:
            patch.start()
        self.channel = youtube_channels.create_channel({
            "name": "Sync Lab",
            "content_niche": "Home coffee brewing",
        })
        config.set_active_channel(self.channel["id"])

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def test_selecting_a_video_style_syncs_the_active_profile(self):
        from backend import youtube_channels

        result = config.set_active_template("youtube", "video-vox-editorial-explainer")
        self.assertEqual(result["active_youtube_template_id"], "video-vox-editorial-explainer")
        profile = youtube_channels.get_channel(self.channel["id"])
        self.assertEqual(profile["style_template_id"], "video-vox-editorial-explainer")
        effective = config.effective_youtube(channel_id=self.channel["id"])
        self.assertEqual(effective["channel"]["style_template_id"], "video-vox-editorial-explainer")

        # Switching the style updates the profile again (sync, not drift).
        config.set_active_template("youtube", "video-rick-clips-3d-stickman")
        profile = youtube_channels.get_channel(self.channel["id"])
        self.assertEqual(profile["style_template_id"], "video-rick-clips-3d-stickman")

    def test_style_template_id_is_an_editable_editorial_field(self):
        from backend import youtube_channels

        patched = config.update_youtube_channel(self.channel["id"], {
            "style_template_id": "video-fern-3d-noir-documentary",
        })
        self.assertEqual(patched["style_template_id"], "video-fern-3d-noir-documentary")
        stored = youtube_channels.get_channel(self.channel["id"])
        self.assertEqual(stored["style_template_id"], "video-fern-3d-noir-documentary")


class ProfileSwitchSyncTests(unittest.TestCase):
    """Switching the editorial profile synchronizes every topic with it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.settings = {}
        test = self

        def update_settings(workspace_id, patch):
            block = test.settings.setdefault(workspace_id, {})
            for key, value in patch.items():
                if isinstance(value, dict) and isinstance(block.get(key), dict):
                    block[key].update(value)
                else:
                    block[key] = value
            return test.settings[workspace_id]

        def get_settings(workspace_id):
            return dict(test.settings.get(workspace_id, {}))

        self.patches = [
            mock.patch.object(common, "COSMOS_DIR", os.path.join(self.dir, "cosmos")),
            mock.patch.object(common, "CONFIG_FILE", os.path.join(self.dir, "cosmos", "config.json")),
            mock.patch.object(common, "EXECUTIONS_FILE", os.path.join(self.dir, "cosmos", "executions.json")),
            mock.patch.object(common, "RECOMMENDATIONS_FILE", os.path.join(self.dir, "cosmos", "recommendations.json")),
            mock.patch.object(common, "ADS_BACKLOG_FILE", os.path.join(self.dir, "cosmos", "ads", "backlog.json")),
            mock.patch.object(youtube_common, "YOUTUBE_DIR", os.path.join(self.dir, "youtube")),
            mock.patch.object(config.studio_workspaces, "get_settings", side_effect=get_settings),
            mock.patch.object(config.studio_workspaces, "update_settings", side_effect=update_settings),
        ]
        for patch in self.patches:
            patch.start()
        self.first = youtube_channels.create_channel({"name": "First Profile", "content_niche": "Coffee"})
        self.second = youtube_channels.create_channel({"name": "Second Profile", "content_niche": "Finance"})
        config.set_active_channel(self.first["id"])

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def test_switching_profiles_syncs_style_and_topics(self):
        from backend import youtube_topics as topics
        from backend import genesis

        # The active profile carries the selected video style.
        config.set_active_template("youtube", "video-vox-editorial-explainer")
        self.assertEqual(
            youtube_channels.get_channel(self.first["id"])["style_template_id"],
            "video-vox-editorial-explainer",
        )
        # Draft topics under the FIRST profile.
        topic_a = topics.create_topic(self.first["id"], {"title": "Coffee topic A"})
        # Switch to the SECOND profile: the style syncs onto it and its own
        # drafted topic is enqueued for generation.
        topic_b = topics.create_topic(self.second["id"], {"title": "Finance topic B"}, )
        result = config.set_active_channel(self.second["id"])
        self.assertEqual(result["active_youtube_channel_id"], self.second["id"])
        self.assertEqual(
            youtube_channels.get_channel(self.second["id"])["style_template_id"],
            "video-vox-editorial-explainer",
        )
        gen_b = youtube_channels.get_channel(self.second["id"]) and topics.get_topic(
            self.second["id"], topic_b["id"]).get("script_generation") or {}
        self.assertEqual(gen_b.get("status"), "queued")
        # Topic A (old profile) was enqueued when it was drafted (create-time
        # auto-generation), and the switch did not touch it.
        gen_a = topics.get_topic(self.first["id"], topic_a["id"]).get("script_generation") or {}
        self.assertEqual(gen_a.get("status"), "queued")
        self.assertEqual(gen_a.get("source"), "auto_draft")

        # GENESIS drafts follow the active profile: only topic B is visible.
        draft_ids = [row["id"] for row in genesis.drafts()["drafts"]]
        self.assertIn(topic_b["id"], draft_ids)
        self.assertNotIn(topic_a["id"], draft_ids)
