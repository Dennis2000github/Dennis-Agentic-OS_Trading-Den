"""Unit tests for topic video-style selection, script progress, channel
sync (profile is master) and the profile-following publish destination.

Run:  python3 -m unittest tests.test_topic_style_and_progress
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import cosmos_backlog  # noqa: E402
from backend import cosmos_common as common  # noqa: E402
from backend import genesis  # noqa: E402
from backend import genesis_publish as publish  # noqa: E402
from backend import youtube_channels  # noqa: E402
from backend import youtube_common  # noqa: E402
from backend import cosmos_store as store  # noqa: E402
from backend import youtube_topics  # noqa: E402


STYLE_ID = "video-style-explainer"


def _fake_style_ids():
    return {STYLE_ID, "video-style-whiteboard"}


class TopicStyleTests(unittest.TestCase):
    """style_skill_id on topics: validation, defaults and draft passthrough."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.patches = [
            mock.patch.object(youtube_common, "YOUTUBE_DIR", self.dir),
            # Full store isolation: recommendations/executions must never
            # touch the real stores (a prior version leaked test rows into
            # the live recommendation feed).
            mock.patch.object(common, "RECOMMENDATIONS_FILE", os.path.join(self.dir, "recommendations.json")),
            mock.patch.object(common, "EXECUTIONS_FILE", os.path.join(self.dir, "executions.json")),
            mock.patch.object(youtube_channels, "get_channel",
                              return_value={"id": "ytch_test"}),
            mock.patch.object(youtube_channels, "active_channel",
                              return_value={"id": "ytch_test"}),
            mock.patch.object(youtube_topics, "_style_skill_ids", _fake_style_ids),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def test_topic_accepts_a_verified_style_skill(self):
        topic = youtube_topics.create_topic("ytch_test", {
            "title": "Styled topic", "style_skill_id": STYLE_ID,
        })
        self.assertEqual(topic["style_skill_id"], STYLE_ID)

    def test_topic_defaults_to_no_style_when_none_given(self):
        topic = youtube_topics.create_topic("ytch_test", {"title": "Default style"})
        self.assertIsNone(topic["style_skill_id"])

    def test_topic_rejects_unknown_style(self):
        with self.assertRaises(youtube_topics.TopicError) as ctx:
            youtube_topics.create_topic("ytch_test", {
                "title": "Bad style", "style_skill_id": "not-a-skill",
            })
        self.assertEqual(ctx.exception.code, "invalid_style_skill")

    def test_update_topic_changes_style(self):
        topic = youtube_topics.create_topic("ytch_test", {"title": "Restyle me"})
        updated = youtube_topics.update_topic("ytch_test", topic["id"], {
            "style_skill_id": "video-style-whiteboard",
        })
        self.assertEqual(updated["style_skill_id"], "video-style-whiteboard")

    def test_draft_passes_style_to_the_topic(self):
        created = {}

        def fake_create(channel_id, payload, force=False):
            created["channel_id"] = channel_id
            created["payload"] = payload
            return {"id": "ytt_new", "title": payload.get("title")}

        recommendation = store.create_recommendation(
            "andromeda", "youtube", "exec_1", "capability", "template",
            {}, "Draft me", "summary", {
                "title": "Draft me",
                "thumbnail_status": "generated",
                "image_url": "/api/studio/media/med_topic_thumb",
            }, [], 50)
        with mock.patch.object(cosmos_backlog.youtube_topics, "create_topic", fake_create), \
             mock.patch.object(cosmos_backlog.cosmos_store, "mark_drafted",
                               return_value=recommendation):
            cosmos_backlog.draft(recommendation["id"], style_skill_id=STYLE_ID)
        self.assertEqual(created["payload"]["style_skill_id"], STYLE_ID)


class ScriptProgressTests(unittest.TestCase):
    """_script_progress mirrors the real script_generation state."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.patches = [
            mock.patch.object(youtube_common, "YOUTUBE_DIR", self.dir),
            mock.patch.object(youtube_channels, "get_channel",
                              return_value={"id": "ytch_test"}),
            mock.patch.object(youtube_topics, "_style_skill_ids", _fake_style_ids),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def test_queued(self):
        progress = genesis._script_progress({"status": "queued"})
        self.assertEqual(progress["stage"], "script_queued")
        self.assertGreater(progress["percent"], 0)
        self.assertFalse(progress["error"])

    def test_running_uses_stage_counts(self):
        progress = genesis._script_progress({
            "status": "running",
            "progress": {"stages_done": 8, "stages_total": 16, "percent": 37},
        })
        self.assertEqual(progress["stage"], "script_writing")
        self.assertEqual(progress["percent"], 37)
        self.assertIn("8/16", progress["detail"])

    def test_completed_without_handoff_error(self):
        progress = genesis._script_progress({"status": "completed"})
        self.assertEqual(progress["percent"], 70)
        self.assertFalse(progress["error"])

    def test_completed_with_handoff_error_is_flagged(self):
        progress = genesis._script_progress({
            "status": "completed", "handoff_error": "boom",
        })
        self.assertTrue(progress["error"])
        self.assertIn("boom", progress["detail"])

    def test_failed_surfaces_error(self):
        progress = genesis._script_progress({
            "status": "failed", "error": "scribe_incomplete: stopped",
        })
        self.assertTrue(progress["error"])
        self.assertEqual(progress["percent"], 0)

    def test_draft_rows_carry_progress_duration_and_style(self):
        topic = youtube_topics.create_topic("ytch_test", {
            "title": "Progress topic", "style_skill_id": STYLE_ID,
        })
        with mock.patch.object(genesis.youtube_channels, "active_channel",
                               return_value={"id": "ytch_test", "name": "Test",
                                             "publishing": {"default_duration_min": 9}}), \
             mock.patch.object(genesis.youtube_topics, "list_topics",
                               return_value={"topics": [dict(topic)]}):
            rows = genesis.drafts()["drafts"]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertIn("progress", row)
        self.assertEqual(row["duration_min"], 9)
        self.assertEqual(row["style_skill_id"], STYLE_ID)


class ChannelSyncTests(unittest.TestCase):
    """Activating a profile synchronizes the saved connected channel."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.patches = [
            mock.patch.object(youtube_common, "YOUTUBE_DIR", self.dir),
            mock.patch.object(youtube_channels.studio_workspaces, "update_settings",
                              return_value={}),
        ]
        for patch in self.patches:
            patch.start()
        # A minimal profile store (ensure_seed is skipped by the direct write).
        common.write_json(os.path.join(self.dir, "channels.json"), {
            "version": 1,
            "channels": [{
                "id": "ytch_a", "name": "The Business Money Blueprint",
                "handle": "@money", "archived": False, "deleted_at": None,
            }],
        })

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def test_activate_links_matching_saved_channel(self):
        saved_rows = [{
            "id": "composio:UC1", "channel_id": "UC1", "name": "The Business Money Blueprint",
            "handle": "@money", "provider": "composio", "active": False,
        }]
        linked = {}
        with mock.patch("backend.integrations.youtube_connections.list_saved",
                        return_value=saved_rows), \
             mock.patch("backend.integrations.youtube_connections.set_active",
                        side_effect=lambda rid: linked.update({"set_active": rid})):
            account = youtube_channels._sync_connected_account(
                youtube_channels.get_channel("ytch_a"))
        self.assertIsNotNone(account)
        self.assertEqual(account["channel_id"], "UC1")
        self.assertEqual(linked.get("set_active"), "composio:UC1")
        stored = youtube_channels.get_channel("ytch_a")
        self.assertEqual((stored.get("youtube_account") or {}).get("channel_id"), "UC1")

    def test_activate_without_match_leaves_state_alone(self):
        with mock.patch("backend.integrations.youtube_connections.list_saved",
                        return_value=[{"id": "x", "channel_id": "UC9",
                                       "name": "Other", "handle": "@other"}]):
            account = youtube_channels._sync_connected_account(
                youtube_channels.get_channel("ytch_a"))
        self.assertIsNone(account)
        self.assertIsNone(youtube_channels.get_channel("ytch_a").get("youtube_account"))


class PublishDestinationTests(unittest.TestCase):
    """Publishing resolves the destination from the active editorial profile."""

    def test_mismatch_between_profile_and_oauth_token_is_rejected(self):
        with mock.patch.object(publish, "_tokens", return_value={
            "channel_title": "Other Channel", "channel_id": "UC_other",
            "granted_iso": "2026-01-01T00:00:00Z",
        }), mock.patch("backend.youtube_channels.active_channel", return_value={
            "id": "ytch_a", "name": "The Business Money Blueprint",
            "youtube_account": {"channel_id": "UC_bmb", "name": "The Business Money Blueprint",
                                "provider": "composio"},
        }):
            with self.assertRaises(publish.PublishError) as ctx:
                publish._destination_account()
        self.assertEqual(ctx.exception.code, "destination_mismatch")

    def test_destination_follows_the_profile_account(self):
        with mock.patch.object(publish, "_tokens", return_value={
            "channel_title": "The Business Money Blueprint",
            "channel_id": "UC_bmb",
            "granted_iso": "2026-01-01T00:00:00Z",
        }), mock.patch("backend.youtube_channels.active_channel", return_value={
            "id": "ytch_a", "name": "The Business Money Blueprint",
            "youtube_account": {"channel_id": "UC_bmb", "name": "The Business Money Blueprint",
                                "provider": "composio"},
        }):
            account = publish._destination_account()
        self.assertEqual(account["channel_id"], "UC_bmb")
        self.assertEqual(account["profile_id"], "ytch_a")

    def test_token_fallback_when_profile_has_no_link(self):
        with mock.patch.object(publish, "_tokens", return_value={
            "channel_title": "Token Channel", "channel_id": "UC_token",
            "granted_iso": "2026-01-01T00:00:00Z",
        }), mock.patch("backend.youtube_channels.active_channel", return_value={
            "id": "ytch_a", "name": "No Link Profile", "youtube_account": None,
        }):
            account = publish._destination_account()
        self.assertEqual(account["channel_id"], "UC_token")
        self.assertEqual(account["profile_id"], "ytch_a")


if __name__ == "__main__":
    unittest.main()
