"""Per-topic recommended topic durations and global duration synchronization.

The duration mirrors the per-topic video-style concept: every recommended
YouTube topic owns its own duration (a shorts preset in seconds or a
longform preset in minutes), switching the global Duration config
synchronizes every active proposed topic, and drafting resolves the
duration as explicit > card > global.

Run:  python3 -m unittest tests.test_recommendation_duration_sync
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
LONGFORM_PUBLISHING = {"preferred_format": "longform", "default_duration_min": 10}
SHORTS_PUBLISHING = {"preferred_format": "shorts", "shorts_duration_sec": 30}


def snapshot(template_id=STYLE_A, publishing=None):
    return {
        "domain": "youtube",
        "template_id": template_id,
        "template": {"name": "Test Style"},
        "channel": {"id": "ytch_test", "name": "Test Channel", "publishing": publishing or {}},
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


class RecommendationDurationSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.channel = {
            "id": "ytch_test",
            "name": "Test Channel",
            "publishing": {
                "preferred_format": "longform",
                "default_duration_min": 9,
                "shorts_duration_sec": 45,
            },
        }

        def _update_channel(channel_id, patch):
            # Behave like the real store: publish the patch onto the channel.
            if isinstance(patch, dict) and "publishing" in patch:
                self.channel["publishing"] = patch["publishing"]
            return self.channel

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
            mock.patch.object(youtube_channels, "update_channel", side_effect=_update_channel),
            mock.patch.object(youtube_channels, "get_channel", return_value=self.channel),
            mock.patch.object(youtube_channels, "active_channel", return_value=self.channel),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def _youtube_rec(self, title="How tax brackets work", publishing=None,
                     target_duration_min=None, target_duration_sec=None):
        payload = youtube_payload(title)
        return store.create_recommendation(
            "andromeda", "youtube", "exe_1", "youtube.discovery", STYLE_A,
            snapshot(STYLE_A, publishing), title, "why", payload, [], 86,
            style_skill_id=STYLE_A,
            target_duration_min=target_duration_min,
            target_duration_sec=target_duration_sec,
        )

    def _ads_rec(self):
        return store.create_recommendation(
            "andromeda", "ads", "exe_ads", "ads.discovery", "womens-apparel",
            {"domain": "ads", "template_id": "womens-apparel"}, "Tax planner notebook",
            "why", ads_payload(), [], 84,
        )

    def test_new_youtube_recommendation_defaults_to_snapshot_duration(self):
        rec = self._youtube_rec(publishing=LONGFORM_PUBLISHING)
        self.assertEqual(rec["target_duration_min"], 10)
        self.assertIsNone(rec["target_duration_sec"])

        shorts = self._youtube_rec(title="Shorts topic", publishing=SHORTS_PUBLISHING)
        self.assertEqual(shorts["target_duration_sec"], 30)
        self.assertIsNone(shorts["target_duration_min"])

        # Legacy snapshot without publishing config falls back to the system
        # default longform duration.
        legacy = self._youtube_rec(title="Legacy topic")
        self.assertEqual(legacy["target_duration_min"], 12)

        # Ads recommendations carry no topic duration at all.
        self.assertIsNone(self._ads_rec()["target_duration_min"])
        self.assertIsNone(self._ads_rec()["target_duration_sec"])

    def test_per_topic_duration_action_validates_and_persists(self):
        rec = self._youtube_rec(publishing=LONGFORM_PUBLISHING)

        status, result = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/duration" % rec["id"], {},
            {"duration_min": 20},
        )
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])
        stored = store.get_recommendation(rec["id"])
        self.assertEqual(stored["target_duration_min"], 20)
        self.assertIsNone(stored["target_duration_sec"])

        status, result = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/duration" % rec["id"], {},
            {"duration_sec": 45},
        )
        self.assertEqual(status, 200)
        stored = store.get_recommendation(rec["id"])
        self.assertEqual(stored["target_duration_sec"], 45)
        self.assertIsNone(stored["target_duration_min"])

        status, error = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/duration" % rec["id"], {}, {},
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["code"], "duration_required")

        status, error = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/duration" % rec["id"], {},
            {"duration_min": 500},
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["code"], "invalid_duration")

        status, error = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/duration" % rec["id"], {},
            {"duration_sec": 2},
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["code"], "invalid_duration")

        status, error = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/duration" % rec["id"], {},
            {"duration_min": "abc"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["code"], "invalid_duration")

        status, error = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/rec_missing/duration", {},
            {"duration_min": 10},
        )
        self.assertEqual(status, 404)
        self.assertEqual(error["code"], "recommendation_not_found")

    def test_per_topic_duration_rejects_ads_and_non_editable_cards(self):
        ads = self._ads_rec()
        status, error = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/duration" % ads["id"], {},
            {"duration_min": 10},
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["code"], "wrong_division")

        drafted = self._youtube_rec(title="Drafted topic", publishing=LONGFORM_PUBLISHING)
        store.mark_drafted(drafted["id"], "youtube_topic", "ytt_1")
        status, error = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/duration" % drafted["id"], {},
            {"duration_min": 10},
        )
        self.assertEqual(status, 409)
        self.assertEqual(error["code"], "recommendation_not_editable")

        rejected = self._youtube_rec(title="Rejected topic", publishing=LONGFORM_PUBLISHING)
        cosmos_backlog.reject(rejected["id"], "Not a fit")
        status, error = cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/duration" % rejected["id"], {},
            {"duration_min": 10},
        )
        self.assertEqual(status, 409)
        self.assertEqual(error["code"], "recommendation_not_editable")

    def test_global_duration_switch_synchronizes_active_youtube_recommendations(self):
        proposed_a = self._youtube_rec(title="Proposed A", publishing=LONGFORM_PUBLISHING)
        proposed_b = self._youtube_rec(title="Proposed B", publishing=SHORTS_PUBLISHING)
        drafted = self._youtube_rec(title="Drafted C", publishing=LONGFORM_PUBLISHING)
        store.mark_drafted(drafted["id"], "youtube_topic", "ytt_2")
        rejected = self._youtube_rec(title="Rejected D", publishing=SHORTS_PUBLISHING)
        cosmos_backlog.reject(rejected["id"], "Not a fit")
        ads = self._ads_rec()

        result = config.set_youtube_production_config({"duration_preset": "30s"})
        self.assertEqual(result["publishing"]["preferred_format"], "shorts")
        self.assertEqual(result["publishing"]["shorts_duration_sec"], 30)
        for rec in (proposed_a, proposed_b):
            stored = store.get_recommendation(rec["id"])
            self.assertEqual(stored["target_duration_sec"], 30)
            self.assertIsNone(stored["target_duration_min"])

        # A longform preset moves the axis back to minutes.
        config.set_youtube_production_config({"duration_preset": "8m"})
        for rec in (proposed_a, proposed_b):
            stored = store.get_recommendation(rec["id"])
            self.assertEqual(stored["target_duration_min"], 8)
            self.assertIsNone(stored["target_duration_sec"])

        # Drafted/rejected/ads cards keep what they shipped with.
        self.assertEqual(store.get_recommendation(drafted["id"])["target_duration_min"], 10)
        self.assertEqual(store.get_recommendation(rejected["id"])["target_duration_sec"], 30)
        self.assertIsNone(store.get_recommendation(ads["id"])["target_duration_min"])

        # Saving a NON-duration setting must not stomp per-card overrides.
        per_card = self._youtube_rec(title="Per-card topic", publishing=LONGFORM_PUBLISHING)
        cosmos_api.handle(
            "POST", "/api/cosmos/recommendations/%s/duration" % per_card["id"], {},
            {"duration_sec": 45},
        )
        config.set_youtube_production_config({"thumbnail_mode": "strategist_channel"})
        stored = store.get_recommendation(per_card["id"])
        self.assertEqual(stored["target_duration_sec"], 45)

    def test_draft_uses_card_duration_with_fallback_chain(self):
        topic = {"id": "ytt_new", "title": "Topic", "status": "idea"}

        # The card's own stored duration wins over the publishing default.
        card = self._youtube_rec(title="Card duration topic", publishing=LONGFORM_PUBLISHING,
                                 target_duration_min=20)
        with mock.patch.object(youtube_topics, "create_topic", return_value=topic) as create:
            cosmos_backlog.draft(card["id"])
        payload = create.call_args.args[1]
        self.assertEqual(payload["target_duration_min"], 20)

        # A shorts preset on the card flows into the extracted Short.
        short_card = self._youtube_rec(title="Card shorts topic", publishing=LONGFORM_PUBLISHING,
                                       target_duration_sec=45)
        with mock.patch.object(youtube_topics, "create_topic", return_value=topic) as create:
            cosmos_backlog.draft(short_card["id"], format="shorts")
        payload = create.call_args.args[1]
        self.assertEqual(payload["target_duration_sec"], 45)

        # The draft modal's explicit value wins over the card.
        explicit = self._youtube_rec(title="Explicit duration topic", publishing=LONGFORM_PUBLISHING,
                                     target_duration_min=20)
        with mock.patch.object(youtube_topics, "create_topic", return_value=topic) as create:
            cosmos_backlog.draft(explicit["id"], duration_min=7)
        self.assertEqual(create.call_args.args[1]["target_duration_min"], 7)

        # A legacy card without a stored duration follows the publishing
        # default (9 min longform / 45s shorts in the channel fixture).
        legacy = self._youtube_rec(title="Legacy duration topic", publishing=LONGFORM_PUBLISHING)
        legacy_shorts = self._youtube_rec(title="Legacy shorts topic", publishing=LONGFORM_PUBLISHING)
        data = common.read_json(common.RECOMMENDATIONS_FILE, {})
        for item in data.get("recommendations") or []:
            if item.get("id") in (legacy["id"], legacy_shorts["id"]):
                item["target_duration_min"] = None
                item["target_duration_sec"] = None
        common.write_json(common.RECOMMENDATIONS_FILE, data)
        with mock.patch.object(youtube_topics, "create_topic", return_value=topic) as create:
            cosmos_backlog.draft(legacy["id"])
        payload = create.call_args.args[1]
        self.assertEqual(payload["target_duration_min"], 9)
        with mock.patch.object(youtube_topics, "create_topic", return_value=topic) as create:
            cosmos_backlog.draft(legacy_shorts["id"], format="shorts")
        self.assertEqual(create.call_args.args[1]["target_duration_sec"], 45)


if __name__ == "__main__":
    unittest.main()
