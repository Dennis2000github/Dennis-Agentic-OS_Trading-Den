"""Per-topic recommended video styles and global style synchronization.

Run:  python3 -m unittest tests.test_recommendation_style_sync
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import cosmos_api  # noqa: E402
from backend import cosmos_backlog  # noqa: E402
from backend import cosmos_common as common  # noqa: E402
from backend import cosmos_config as config  # noqa: E402
from backend import cosmos_feedback  # noqa: E402
from backend import cosmos_store as store  # noqa: E402
from backend import youtube_channels  # noqa: E402
from backend import youtube_common  # noqa: E402
from backend import youtube_topics  # noqa: E402


STYLE_A = "video-zack-d-3d-explainer"
STYLE_B = "video-vox-editorial-explainer"
STYLE_C = "video-cgp-grey-stickman-essay"


def snapshot(template_id=STYLE_A):
    return {
        "domain": "youtube",
        "template_id": template_id,
        "template": {"name": "Test Style"},
        "channel": {"id": "ytch_test", "name": "Test Channel"},
        "channel_id": "ytch_test",
        "captured_at": 1,
        "captured_iso": "2026-11-15T00:00:00",
    }


def youtube_payload(title="How tax brackets work"):
    return {
        "title": title,
        "description": "A practical tax explainer.",
        "pillar": "Tax Intelligence",
        "reason": "Fits the channel.",
        "sources": [],
        "relevance_score": 86,
        "audience_question": "How do I file this?",
        "search_intent": "informational",
        "commercial_relevance": "medium",
        "evidence_status": "hypothesis",
        "thumbnail_status": "generated",
        "image_url": "/api/studio/media/med_topic_thumb",
        "thumbnail_image": {"status": "generated", "url": "/api/studio/media/med_topic_thumb"},
    }


def ads_payload(name="Tax planner notebook"):
    return {
        "name": name,
        "merchant": "Shopee",
        "description": "A notebook.",
        "category": "Stationery",
        "reason": "Fits the template.",
        "sources": [],
        "relevance_score": 84,
        "affiliate_status": "unvalidated",
        "evidence_status": "hypothesis",
    }


class RecommendationStyleSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.channel = {"id": "ytch_test", "name": "Test Channel"}
        self.patches = [
            mock.patch.object(common, "COSMOS_DIR", os.path.join(self.dir, "cosmos")),
            mock.patch.object(common, "CONFIG_FILE", os.path.join(self.dir, "cosmos", "config.json")),
            mock.patch.object(common, "EXECUTIONS_FILE", os.path.join(self.dir, "cosmos", "executions.json")),
            mock.patch.object(common, "RECOMMENDATIONS_FILE", os.path.join(self.dir, "cosmos", "recommendations.json")),
            mock.patch.object(common, "ADS_BACKLOG_FILE", os.path.join(self.dir, "cosmos", "ads", "backlog.json")),
            mock.patch.object(cosmos_feedback, "FEEDBACK_FILE", os.path.join(self.dir, "cosmos", "feedback.json")),
            mock.patch.object(youtube_common, "YOUTUBE_DIR", os.path.join(self.dir, "youtube")),
            mock.patch.object(config.studio_workspaces, "get_settings", return_value={}),
            mock.patch.object(config, "_resolve_channel", return_value=self.channel),
            mock.patch.object(youtube_channels, "update_channel", return_value=self.channel),
            mock.patch.object(youtube_channels, "get_channel", return_value=self.channel),
            mock.patch.object(youtube_channels, "active_channel", return_value=self.channel),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def _youtube_rec(self, title="How tax brackets work", style_skill_id=STYLE_A):
        payload = youtube_payload(title)
        template_id = style_skill_id or STYLE_A
        rec = store.create_recommendation(
            "andromeda", "youtube", "exe_1", "youtube.discovery", template_id,
            snapshot(template_id), title, "why", payload, [], 86,
            style_skill_id=style_skill_id,
        )
        return rec

    def _ads_rec(self):
        return store.create_recommendation(
            "andromeda", "ads", "exe_ads", "ads.discovery", "womens-apparel",
            {"domain": "ads", "template_id": "womens-apparel"}, "Tax planner notebook",
            "why", ads_payload(), [], 84,
        )

    def _strip_stored_style(self, rec_id):
        """Simulate a legacy recommendation record without style_skill_id."""
        data = common.read_json(common.RECOMMENDATIONS_FILE, {})
        for item in data.get("recommendations") or []:
            if item.get("id") == rec_id:
                item.pop("style_skill_id", None)
        common.write_json(common.RECOMMENDATIONS_FILE, data)

    def test_new_youtube_recommendation_defaults_to_snapshot_style(self):
        rec = self._youtube_rec(style_skill_id=None)
        self.assertEqual(rec["style_skill_id"], STYLE_A)
        ads = self._ads_rec()
        self.assertIsNone(ads["style_skill_id"])

    def test_per_topic_style_action_validates_and_persists(self):
        rec = self._youtube_rec(style_skill_id=STYLE_A)
        status, result = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/style" % rec["id"], {},
            {"style_skill_id": STYLE_B},
        )
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])
        updated = result["recommendation"]
        self.assertEqual(updated["style_skill_id"], STYLE_B)
        self.assertTrue(updated["payload"]["video_style"])
        stored = store.get_recommendation(rec["id"])
        self.assertEqual(stored["style_skill_id"], STYLE_B)
        self.assertEqual(stored["payload"]["video_style"], updated["payload"]["video_style"])

        status, error = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/style" % rec["id"], {},
            {"style_skill_id": "video-does-not-exist"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["code"], "invalid_style_skill")

        status, error = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/style" % rec["id"], {},
            {"style_skill_id": ""},
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["code"], "style_required")

        status, error = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/style" % rec["id"], {},
            {"style_skill_id": STYLE_C},
        )
        self.assertEqual(status, 200)
        self.assertEqual(error["recommendation"]["style_skill_id"], STYLE_C)

        status, error = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/rec_missing/style", {},
            {"style_skill_id": STYLE_B},
        )
        self.assertEqual(status, 404)
        self.assertEqual(error["code"], "recommendation_not_found")

    def test_per_topic_style_rejects_ads_and_non_editable_cards(self):
        ads = self._ads_rec()
        status, error = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/style" % ads["id"], {},
            {"style_skill_id": STYLE_B},
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["code"], "wrong_division")

        drafted = self._youtube_rec(title="Drafted topic", style_skill_id=STYLE_A)
        store.mark_drafted(drafted["id"], "youtube_topic", "ytt_1")
        status, error = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/style" % drafted["id"], {},
            {"style_skill_id": STYLE_B},
        )
        self.assertEqual(status, 409)
        self.assertEqual(error["code"], "recommendation_not_editable")

        rejected = self._youtube_rec(title="Rejected topic", style_skill_id=STYLE_A)
        cosmos_backlog.reject(rejected["id"], "Not a fit")
        status, error = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/style" % rejected["id"], {},
            {"style_skill_id": STYLE_B},
        )
        self.assertEqual(status, 409)
        self.assertEqual(error["code"], "recommendation_not_editable")

    def test_global_style_switch_synchronizes_active_youtube_recommendations(self):
        proposed_a = self._youtube_rec(title="Proposed A", style_skill_id=STYLE_A)
        proposed_b = self._youtube_rec(title="Proposed B", style_skill_id=STYLE_B)
        drafted = self._youtube_rec(title="Drafted C", style_skill_id=STYLE_B)
        store.mark_drafted(drafted["id"], "youtube_topic", "ytt_2")
        rejected = self._youtube_rec(title="Rejected D", style_skill_id=STYLE_B)
        cosmos_backlog.reject(rejected["id"], "Not a fit")
        ads = self._ads_rec()

        with mock.patch.object(youtube_channels, "update_channel", return_value=self.channel) as update:
            result = config.set_active_template("youtube", STYLE_B)

        self.assertEqual(result["active_youtube_template_id"], STYLE_B)
        update.assert_called_once()
        vox = next(
            t for t in config.config_public()["youtube_templates"] if t["id"] == STYLE_B
        )
        for rec in (proposed_a, proposed_b):
            stored = store.get_recommendation(rec["id"])
            self.assertEqual(stored["style_skill_id"], STYLE_B)
            self.assertEqual(stored["payload"]["video_style"], vox["video_style"])

        # Drafted/rejected/ads cards keep what they shipped with.
        self.assertEqual(store.get_recommendation(drafted["id"])["style_skill_id"], STYLE_B)
        self.assertEqual(store.get_recommendation(rejected["id"])["style_skill_id"], STYLE_B)
        self.assertIsNone(store.get_recommendation(ads["id"])["style_skill_id"])

        # A subsequent switch moves only the active proposed topics again.
        config.set_active_template("youtube", STYLE_C)
        self.assertEqual(store.get_recommendation(proposed_a["id"])["style_skill_id"], STYLE_C)
        self.assertEqual(store.get_recommendation(proposed_b["id"])["style_skill_id"], STYLE_C)
        self.assertEqual(store.get_recommendation(drafted["id"])["style_skill_id"], STYLE_B)

    def test_draft_resolves_explicit_stored_and_global_fallback_styles(self):
        config.set_active_template("youtube", STYLE_B)

        # Legacy card with no stored style follows the active global style.
        legacy = self._youtube_rec(title="Legacy topic", style_skill_id=STYLE_C)
        self._strip_stored_style(legacy["id"])
        topic = {"id": "ytt_legacy", "title": "Legacy topic", "status": "idea"}
        with mock.patch.object(youtube_topics, "create_topic", return_value=topic) as create:
            cosmos_backlog.draft(legacy["id"])
        payload = create.call_args.args[1]
        self.assertEqual(payload["style_skill_id"], STYLE_B)
        stored = store.get_recommendation(legacy["id"])
        self.assertEqual(stored["style_skill_id"], STYLE_B)
        self.assertEqual(stored["status"], "drafted")

        # Explicit per-topic style wins over the global style and persists.
        explicit = self._youtube_rec(title="Explicit topic", style_skill_id=STYLE_B)
        with mock.patch.object(
            youtube_topics, "create_topic",
            return_value={"id": "ytt_explicit", "title": "Explicit topic", "status": "idea"},
        ) as create:
            cosmos_backlog.draft(explicit["id"], style_skill_id=STYLE_C)
        self.assertEqual(create.call_args.args[1]["style_skill_id"], STYLE_C)
        self.assertEqual(store.get_recommendation(explicit["id"])["style_skill_id"], STYLE_C)

        # Invalid explicit style is rejected before anything is drafted.
        bad = self._youtube_rec(title="Bad style topic", style_skill_id=STYLE_B)
        with mock.patch.object(youtube_topics, "create_topic") as create:
            with self.assertRaises(common.CosmosError) as ctx:
                cosmos_backlog.draft(bad["id"], style_skill_id="not-a-style")
        self.assertEqual(ctx.exception.code, "invalid_style_skill")
        self.assertEqual(ctx.exception.status, 400)
        create.assert_not_called()
        self.assertEqual(store.get_recommendation(bad["id"])["status"], "proposed")

    def test_refine_uses_effective_topic_style(self):
        rec = self._youtube_rec(style_skill_id=STYLE_C)
        refined = self._youtube_rec(title="Refined topic", style_skill_id=STYLE_C)
        with mock.patch.object(
            cosmos_backlog.cosmos_engine, "run",
            return_value={"id": "exe_refine", "recommendation_ids": [refined["id"]]},
        ) as run:
            cosmos_backlog.refine(rec["id"], "Tighten the hook.")
        self.assertEqual(run.call_args.kwargs["template_id"], STYLE_C)


if __name__ == "__main__":
    unittest.main()
