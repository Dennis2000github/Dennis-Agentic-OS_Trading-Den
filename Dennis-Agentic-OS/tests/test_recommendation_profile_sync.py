"""Editorial-profile synchronization for YouTube recommendations.

Regression coverage for the profile/niche boundary:
- recommendation records persist and resolve their editorial profile id
- store reads, counts, dedupe, board caps, style/duration sync and activity
  are scoped to one profile while Ads stays template-scoped
- API reads/counts default to the active profile (explicit channel_id still
  allows history inspection)
- config/profile switches sync only the targeted profile's cards
- engine prompt, qualification, history, feedback and dedupe use the active
  editorial profile's niche as the sole topic authority
- scheduler top-up/cap count only the active profile's board
- dashboard reloads profile-scoped cards after a profile switch

Run:  python3 -m unittest tests.test_recommendation_profile_sync
"""

import json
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
from backend import cosmos_engine as engine  # noqa: E402
from backend import cosmos_feedback  # noqa: E402
from backend import cosmos_registry  # noqa: E402
from backend import cosmos_scheduler  # noqa: E402
from backend import cosmos_shopee_pool  # noqa: E402
from backend import cosmos_store as store  # noqa: E402
from backend import framework_router  # noqa: E402
from backend import genesis  # noqa: E402
from backend import scribe  # noqa: E402
from backend import youtube_channels  # noqa: E402
from backend import youtube_common  # noqa: E402
from backend import youtube_topics  # noqa: E402

STYLE_A = "video-vox-editorial-explainer"
STYLE_B = "video-zack-d-3d-explainer"
STYLE_C = "video-cgp-grey-stickman-essay"

CHANNEL_A = {
    "id": "ytch_perfume",
    "name": "Scent Me",
    "content_niche": "How to apply perfume correctly",
    "target_audience": "Fragrance beginners",
    "content_pillars": [{"id": "apply", "label": "Perfume Application", "allocation": 100}],
    "publishing": {"preferred_format": "longform", "default_duration_min": 9, "shorts_duration_sec": 45},
}

CHANNEL_B = {
    "id": "ytch_finance",
    "name": "Business Money Blueprint",
    "content_niche": "Small business finance and tax education",
    "target_audience": "U.S. small business owners",
    "content_pillars": [{"id": "tax", "label": "Tax Intelligence", "allocation": 100}],
    "publishing": {"preferred_format": "shorts", "default_duration_min": 12, "shorts_duration_sec": 45},
}

YOUTUBE_TEMPLATE = {
    "id": STYLE_A,
    "name": "Vox — Editorial Explainer",
    "video_style": "Vox — Editorial Explainer",
    "format": "longform",
    "structure": ["Hook", "Explanation"],
    "audience_interests": ["Cooking recipes", "Celebrity trends"],
    "restrictions": [],
}

CAPABILITY = {
    "id": "youtube.discovery",
    "label": "Discovery",
    "kind": "recommendations",
    "min_items": 1,
    "item_contract": {"title": "string", "description": "string"},
}

ADS_TEMPLATE = {"id": "womens-apparel", "name": "Women's Apparel"}


def yt_snapshot(channel, template_id=STYLE_A, direct_channel_id=True):
    snapshot = {
        "domain": "youtube",
        "template_id": template_id,
        "template": YOUTUBE_TEMPLATE,
        "channel": channel,
        "backlog": {"counts": {}, "existing_titles": []},
        "source_priority": ["explicit user instruction"],
        "captured_at": 1,
        "captured_iso": "2026-11-15T00:00:00",
    }
    if direct_channel_id:
        snapshot["channel_id"] = channel["id"]
    return snapshot


def yt_payload(title, description, pillar, relevance=86, question="How should I do this?"):
    return {
        "title": title,
        "description": description,
        "pillar": pillar,
        "target_audience": "Fragrance beginners",
        "video_style": "Vox — Editorial Explainer",
        "reason": "Matches the editorial profile.",
        "sources": [],
        "relevance_score": relevance,
        "opportunity": "Clear audience question",
        "competition": None,
        "audience_question": question,
        "suggested_format": "longform",
        "search_intent": "informational",
        "commercial_relevance": "medium",
        "evidence_status": "hypothesis",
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


def create_yt(channel, title, agent="andromeda", template_id=STYLE_A,
              description="A practical profile topic.", pillar="Perfume Application",
              snapshot_channel=None):
    snapshot = yt_snapshot(snapshot_channel or channel, template_id=template_id)
    payload = yt_payload(title, description, pillar)
    return store.create_recommendation(
        agent, "youtube", "exe_1", "youtube.discovery", template_id,
        snapshot, title, "why", payload, [], 86,
        evidence_status="hypothesis",
    )


def create_ads(title="Tax planner notebook", agent="andromeda"):
    return store.create_recommendation(
        agent, "ads", "exe_ads", "ads.discovery", "womens-apparel",
        {"domain": "ads", "template_id": "womens-apparel", "template": ADS_TEMPLATE},
        title, "why", ads_payload(title), [], 84,
    )


def set_created_at(records):
    """Deterministic creation order for cap/oldest-newest assertions."""
    data = common.read_json(common.RECOMMENDATIONS_FILE, {})
    order = {record["id"]: index + 1 for index, record in enumerate(records)}
    for item in data.get("recommendations") or []:
        if item.get("id") in order:
            item["created_at"] = float(order[item["id"]])
    common.write_json(common.RECOMMENDATIONS_FILE, data)


class RecommendationStoreProfileScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.patches = [
            mock.patch.object(common, "EXECUTIONS_FILE", os.path.join(self.dir, "executions.json")),
            mock.patch.object(common, "RECOMMENDATIONS_FILE", os.path.join(self.dir, "recommendations.json")),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def test_channel_id_persists_and_legacy_snapshots_resolve_per_profile(self):
        a = create_yt(CHANNEL_A, "Perfume layering guide")
        b = create_yt(CHANNEL_B, "Small business tax guide", description="Tax education.",
                      pillar="Tax Intelligence")
        ads = create_ads()
        self.assertEqual(a["channel_id"], CHANNEL_A["id"])
        self.assertEqual(b["channel_id"], CHANNEL_B["id"])
        self.assertIsNone(ads["channel_id"])

        # Legacy records: no top-level channel_id. One keeps snapshot.channel_id,
        # the other only snapshot.channel.id.
        data = common.read_json(common.RECOMMENDATIONS_FILE, {})
        for item in data["recommendations"]:
            if item["id"] == a["id"]:
                item.pop("channel_id", None)
            if item["id"] == b["id"]:
                item.pop("channel_id", None)
                item["config_snapshot"].pop("channel_id", None)
        common.write_json(common.RECOMMENDATIONS_FILE, data)

        self.assertEqual(store.recommendation_channel_id(a), CHANNEL_A["id"])
        self.assertEqual(store.recommendation_channel_id(b), CHANNEL_B["id"])
        self.assertIsNone(store.recommendation_channel_id(ads))

        only_a = store.list_recommendations(
            division="youtube", channel_id=CHANNEL_A["id"],
        )["recommendations"]
        self.assertEqual([row["id"] for row in only_a], [a["id"]])
        only_b = store.list_recommendations(
            division="youtube", channel_id=CHANNEL_B["id"],
        )["recommendations"]
        self.assertEqual([row["id"] for row in only_b], [b["id"]])

        # Ads records are template-scoped and ignore the profile filter.
        ads_rows = store.list_recommendations(
            division="ads", channel_id=CHANNEL_A["id"],
        )["recommendations"]
        self.assertEqual([row["id"] for row in ads_rows], [ads["id"]])

        self.assertEqual(
            store.recommendation_counts(division="youtube", channel_id=CHANNEL_A["id"])["total"], 1,
        )
        self.assertEqual(
            store.recommendation_counts(division="youtube", channel_id=CHANNEL_B["id"])["total"], 1,
        )
        self.assertEqual(
            store.recommendation_counts(division="youtube", channel_id="ytch_missing")["total"], 0,
        )

    def test_find_active_recommendation_is_profile_scoped(self):
        a = create_yt(CHANNEL_A, "Same topic title")
        key = store.recommendation_key("youtube", {"title": "Same topic title"})
        self.assertEqual(
            store.find_active_recommendation(key, channel_id=CHANNEL_A["id"])["id"], a["id"],
        )
        self.assertIsNone(
            store.find_active_recommendation(key, channel_id=CHANNEL_B["id"])
        )
        b = create_yt(CHANNEL_B, "Same topic title")
        self.assertEqual(
            store.find_active_recommendation(key, channel_id=CHANNEL_B["id"])["id"], b["id"],
        )

    def test_proposed_cap_only_evicts_oldest_cards_of_target_profile(self):
        a_recs = [create_yt(CHANNEL_A, "Perfume topic %d" % index)
                  for index in range(6)]
        b_recs = [create_yt(CHANNEL_B, "Finance topic %d" % index,
                            description="Tax education.", pillar="Tax Intelligence")
                  for index in range(3)]
        set_created_at(a_recs + b_recs)

        archived = store.enforce_proposed_cap(
            "andromeda", "youtube", 5, channel_id=CHANNEL_A["id"],
        )
        self.assertEqual(archived, [a_recs[0]["id"]])
        a_live = store.list_recommendations(
            agent_id="andromeda", division="youtube", status="proposed", limit=50,
            channel_id=CHANNEL_A["id"],
        )["recommendations"]
        self.assertEqual(len(a_live), 5)
        self.assertNotIn(a_recs[0]["id"], [row["id"] for row in a_live])
        b_live = store.list_recommendations(
            agent_id="andromeda", division="youtube", status="proposed", limit=50,
            channel_id=CHANNEL_B["id"],
        )["recommendations"]
        self.assertEqual(len(b_live), 3)
        history = store.list_recommendations(
            agent_id="andromeda", division="youtube", status="archived", limit=50,
            channel_id=CHANNEL_A["id"],
        )["recommendations"]
        self.assertEqual([row["id"] for row in history], [a_recs[0]["id"]])

    def test_style_and_duration_sync_only_touch_target_profile(self):
        a = create_yt(CHANNEL_A, "Perfume topic")
        b = create_yt(CHANNEL_B, "Finance topic", description="Tax education.",
                      pillar="Tax Intelligence")
        self.assertEqual(a["style_skill_id"], STYLE_A)

        updated_style = store.sync_recommendation_styles(
            "youtube", STYLE_B, style_label="Zack D.", channel_id=CHANNEL_A["id"],
        )
        self.assertEqual(updated_style, [a["id"]])
        self.assertEqual(store.get_recommendation(a["id"])["style_skill_id"], STYLE_B)
        self.assertEqual(store.get_recommendation(b["id"])["style_skill_id"], STYLE_A)

        updated_duration = store.sync_recommendation_durations(
            "youtube", duration_min=7, channel_id=CHANNEL_A["id"],
        )
        self.assertEqual(updated_duration, [a["id"]])
        stored_a = store.get_recommendation(a["id"])
        stored_b = store.get_recommendation(b["id"])
        self.assertEqual(stored_a["target_duration_min"], 7)
        self.assertIsNone(stored_b["target_duration_min"])
        self.assertEqual(stored_b["target_duration_sec"], 45)

    def test_recent_execution_context_and_activity_are_profile_scoped(self):
        for channel, task in ((CHANNEL_A, "A perfume task"), (CHANNEL_B, "B finance task")):
            execution = store.start_execution(
                "andromeda", "youtube", "youtube.discovery", task,
                "test-model", "test-agent", yt_snapshot(channel), "sha",
            )
            store.finish_execution(execution["id"], "succeeded", result={"summary": "ok"})

        context = store.recent_execution_context(
            "andromeda", "youtube", channel_id=CHANNEL_A["id"],
        )
        self.assertEqual([row["task"] for row in context], ["A perfume task"])

        create_yt(CHANNEL_A, "Perfume one")
        create_yt(CHANNEL_A, "Perfume two")
        create_yt(CHANNEL_B, "Finance one", description="Tax education.", pillar="Tax Intelligence")
        counts_a = store.agent_activity("andromeda", channel_id=CHANNEL_A["id"])["recommendations"]
        counts_b = store.agent_activity("andromeda", channel_id=CHANNEL_B["id"])["recommendations"]
        self.assertEqual(counts_a["total"], 2)
        self.assertEqual(counts_b["total"], 1)


class RecommendationApiProfileScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.patches = [
            mock.patch.object(common, "CONFIG_FILE", os.path.join(self.dir, "config.json")),
            mock.patch.object(common, "EXECUTIONS_FILE", os.path.join(self.dir, "executions.json")),
            mock.patch.object(common, "RECOMMENDATIONS_FILE", os.path.join(self.dir, "recommendations.json")),
            mock.patch.object(common, "ADS_BACKLOG_FILE", os.path.join(self.dir, "backlog.json")),
            mock.patch.object(config, "_resolve_channel", return_value=CHANNEL_A),
            mock.patch.object(cosmos_api.studio_llm, "status",
                              return_value={"model": "t", "provider": "t", "configured": True}),
            mock.patch.object(cosmos_api.youtube_channels, "active_channel", return_value=CHANNEL_A),
            mock.patch.object(cosmos_api.youtube_channels, "list_channels",
                              return_value={"channels": [CHANNEL_A, CHANNEL_B]}),
            mock.patch.object(cosmos_api.youtube_topics, "list_topics",
                              return_value={"counts": {}, "topics": [], "total": 0}),
            mock.patch.object(cosmos_api.genesis, "overview_counts", return_value={}),
            mock.patch.object(cosmos_api.scribe, "summary", return_value={}),
        ]
        for patch in self.patches:
            patch.start()
        self.a1 = create_yt(CHANNEL_A, "Perfume application basics")
        self.a2 = create_yt(CHANNEL_A, "Where to spray perfume")
        self.b1 = create_yt(CHANNEL_B, "Small business tax deductions",
                            description="Tax education for business owners.", pillar="Tax Intelligence")
        self.ads = create_ads()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def test_recommendation_list_endpoints_default_to_active_profile(self):
        for path in (
            "/api/cosmos/agents/andromeda/recommendations",
            "/api/cosmos/recommendations",
        ):
            status, payload = cosmos_api.handle(
                "GET", path, {"division": ["youtube"], "limit": ["50"]},
            )
            self.assertEqual(status, 200)
            self.assertEqual(
                {row["id"] for row in payload["recommendations"]},
                {self.a1["id"], self.a2["id"]},
            )
            self.assertEqual(payload["total"], 2)

            status, payload = cosmos_api.handle(
                "GET", path,
                {"division": ["youtube"], "limit": ["50"], "channel_id": [CHANNEL_B["id"]]},
            )
            self.assertEqual(status, 200)
            self.assertEqual([row["id"] for row in payload["recommendations"]], [self.b1["id"]])
            self.assertEqual(payload["total"], 1)

            status, payload = cosmos_api.handle(
                "GET", path, {"division": ["ads"], "limit": ["50"]},
            )
            self.assertEqual(status, 200)
            self.assertEqual([row["id"] for row in payload["recommendations"]], [self.ads["id"]])

    def test_overview_detail_and_activity_counts_are_profile_scoped(self):
        status, overview = cosmos_api.handle("GET", "/api/cosmos/overview")
        self.assertEqual(status, 200)
        # 2 active-profile YouTube cards + 1 ads card (template-scoped).
        self.assertEqual(overview["counts"]["recommendations"]["total"], 3)

        status, detail = cosmos_api.handle("GET", "/api/cosmos/agents/andromeda")
        self.assertEqual(status, 200)
        self.assertEqual(detail["agent"]["recommendation_counts"]["total"], 3)
        self.assertEqual(detail["agent"]["activity"]["recommendations"]["total"], 3)

        status, activity = cosmos_api.handle(
            "GET", "/api/cosmos/agents/andromeda/activity",
        )
        self.assertEqual(status, 200)
        self.assertEqual(activity["recommendations"]["total"], 3)

        status, activity_b = cosmos_api.handle(
            "GET", "/api/cosmos/agents/andromeda/activity",
            {"channel_id": [CHANNEL_B["id"]]},
        )
        self.assertEqual(status, 200)
        # Explicit profile inspection still keeps template-scoped Ads cards.
        self.assertEqual(activity_b["recommendations"]["total"], 2)


class ProfileSwitchConfigTests(unittest.TestCase):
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
            mock.patch.object(youtube_channels, "_sync_connected_account", return_value=None),
            mock.patch("backend.script_auto.enqueue_pending_for_profile", return_value=[]),
        ]
        for patch in self.patches:
            patch.start()
        self.first = youtube_channels.create_channel({
            "name": "Scent Me",
            "content_niche": "How to apply perfume correctly",
            "target_audience": "Fragrance beginners",
            "content_pillars": [{"label": "Perfume Application", "allocation": 100}],
            "publishing": {"preferred_format": "longform", "default_duration_min": 9},
        })
        self.second = youtube_channels.create_channel({
            "name": "Business Money Blueprint",
            "content_niche": "Small business finance and tax education",
            "target_audience": "U.S. small business owners",
            "content_pillars": [{"label": "Tax Intelligence", "allocation": 100}],
            "publishing": {"preferred_format": "shorts", "shorts_duration_sec": 45},
        })
        config.set_active_channel(self.first["id"])

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def test_style_switch_syncs_only_active_profile_recommendations(self):
        a = create_yt(self.first, "Perfume application basics")
        b = create_yt(self.second, "Small business tax deductions",
                      description="Tax education.", pillar="Tax Intelligence")
        result = config.set_active_template("youtube", STYLE_B)
        self.assertEqual(result["active_youtube_template_id"], STYLE_B)
        self.assertEqual(store.get_recommendation(a["id"])["style_skill_id"], STYLE_B)
        self.assertEqual(store.get_recommendation(b["id"])["style_skill_id"], STYLE_A)
        self.assertEqual(
            youtube_channels.get_channel(self.first["id"])["style_template_id"], STYLE_B,
        )
        self.assertEqual(
            youtube_channels.get_channel(self.second["id"]).get("style_template_id"), None,
        )

    def test_duration_switch_syncs_only_active_profile_recommendations(self):
        a = create_yt(self.first, "Perfume application basics")
        b = create_yt(self.second, "Small business tax deductions",
                      description="Tax education.", pillar="Tax Intelligence")
        config.set_youtube_production_config({"duration_preset": "30s"})
        stored_a = store.get_recommendation(a["id"])
        stored_b = store.get_recommendation(b["id"])
        self.assertEqual(stored_a["target_duration_sec"], 30)
        self.assertIsNone(stored_a["target_duration_min"])
        self.assertIsNone(stored_b["target_duration_min"])
        self.assertEqual(stored_b["target_duration_sec"], 45)

    def test_profile_switch_syncs_only_new_profile_and_keeps_pointers_aligned(self):
        a = create_yt(self.first, "Perfume application basics")
        b = create_yt(self.second, "Small business tax deductions",
                      description="Tax education.", pillar="Tax Intelligence")
        config.set_active_template("youtube", STYLE_B)
        # Owner override on the old profile must survive switching away.
        store.set_recommendation_style(a["id"], STYLE_C, "CGP Grey")
        store.set_recommendation_duration(a["id"], duration_min=9)

        result = config.set_active_channel(self.second["id"])
        self.assertEqual(result["active_youtube_channel_id"], self.second["id"])
        stored_a = store.get_recommendation(a["id"])
        stored_b = store.get_recommendation(b["id"])
        self.assertEqual(stored_a["style_skill_id"], STYLE_C)
        self.assertEqual(stored_a["target_duration_min"], 9)
        self.assertEqual(stored_b["style_skill_id"], STYLE_B)
        self.assertEqual(stored_b["target_duration_sec"], 45)
        self.assertIsNone(stored_b["target_duration_min"])
        self.assertEqual(
            youtube_channels.get_channel(self.second["id"])["style_template_id"], STYLE_B,
        )
        self.assertEqual(config.active_youtube_channel_id(), self.second["id"])
        self.assertEqual(
            config.studio_workspaces.get_settings("youtube").get("active_channel_id"),
            self.second["id"],
        )

        # Simulate pointer drift: active_channel() converges COSMOS config back
        # to the workspace's active profile using the canonical config path.
        cfg = common.read_json(common.CONFIG_FILE, {})
        cfg["active_youtube_channel_id"] = self.first["id"]
        common.write_json(common.CONFIG_FILE, cfg)
        active = youtube_channels.active_channel()
        self.assertEqual(active["id"], self.second["id"])
        self.assertEqual(config.active_youtube_channel_id(), self.second["id"])


class EngineProfileAuthorityTests(unittest.TestCase):
    def test_qualification_rejects_template_vocabulary_off_profile_topics(self):
        cooking = yt_payload(
            "Celebrity cooking challenge",
            "A fun cooking competition with celebrity guests.",
            "Cooking",
            relevance=90,
            question="Who won the challenge?",
        )
        qualified, reason = engine._qualify("youtube", cooking, yt_snapshot(CHANNEL_A))
        self.assertFalse(qualified)
        self.assertIn("editorial profile niche", reason)

        perfume = yt_payload(
            "How to apply perfume correctly",
            "A beginner perfume application tutorial.",
            "Perfume Application",
        )
        qualified, reason = engine._qualify("youtube", perfume, yt_snapshot(CHANNEL_A))
        self.assertTrue(qualified, reason)

    def test_prompt_config_is_profile_authoritative_and_sections_reachable(self):
        snapshot = yt_snapshot(CHANNEL_A)
        cfg = engine._config_for_prompt(snapshot)
        self.assertIn("channel", cfg)
        self.assertIn("presentation_style_template", cfg)
        self.assertIn("scope_rule", cfg)
        self.assertNotIn("template", cfg)
        self.assertNotIn("audience_interests", json.dumps(cfg))
        self.assertNotIn("Cooking recipes", json.dumps(cfg))

        context = {
            "owner_feedback": [{"preset": "Wrong audience", "note": "avoid generic topics"}],
            "shared_integrations": {"available": False},
        }
        focus = {"recommendation": {"title": "Perfume layering"}, "owner_instruction": "Tighter niche"}
        prompt = engine._user_prompt(
            "andromeda", "youtube", CAPABILITY, snapshot, "Find perfume topics", "",
            context, focus, 1, shopee_pool=None,
        )
        self.assertIn("active editorial profile's content_niche", prompt)
        self.assertIn("presentation style template controls look", prompt)
        self.assertIn("OWNER FEEDBACK (learn from this)", prompt)
        self.assertIn("avoid generic topics", prompt)
        self.assertIn("REFINEMENT FOCUS", prompt)
        self.assertIn("Tighter niche", prompt)

    def test_run_scopes_history_feedback_and_executions_to_profile(self):
        self._engine_setup()
        try:
            a_rec = create_yt(CHANNEL_A, "Perfume history card")
            b_rec = create_yt(CHANNEL_B, "Finance history card",
                              description="Tax education.", pillar="Tax Intelligence")
            cosmos_feedback.record(
                "andromeda", "youtube", a_rec["id"], "reject",
                preset_id="wrong_audience", note="avoid floral clichés",
                channel_id=CHANNEL_A["id"],
            )
            cosmos_feedback.record(
                "andromeda", "youtube", b_rec["id"], "reject",
                preset_id="wrong_audience", note="avoid tax jargon",
                channel_id=CHANNEL_B["id"],
            )
            cosmos_feedback.record(
                "andromeda", "youtube", "rec_legacy", "reject",
                preset_id="wrong_audience", note="legacy unscoped note",
            )
            for channel, task in ((CHANNEL_A, "A perfume past task"), (CHANNEL_B, "B finance past task")):
                execution = store.start_execution(
                    "andromeda", "youtube", "youtube.discovery", task,
                    "test-model", "test-agent", yt_snapshot(channel), "sha",
                )
                store.finish_execution(execution["id"], "succeeded", result={"summary": "ok"})

            payload = {"summary": "One perfume topic.", "items": [yt_payload(
                "How to apply perfume correctly today",
                "A beginner perfume application tutorial.",
                "Perfume Application",
            )]}
            prompt_holder = {}

            def complete(**kwargs):
                prompt_holder["user"] = kwargs["messages"][1]["content"]
                return {"content": json.dumps(payload)}

            with mock.patch.object(framework_router, "complete", side_effect=complete):
                execution = engine.run(
                    "andromeda", "youtube", "Find perfume topics", expected_items=1,
                )
            self.assertEqual(execution["status"], "succeeded")
            user = prompt_holder["user"]
            self.assertIn("Perfume history card", user)
            self.assertNotIn("Finance history card", user)
            self.assertIn("avoid floral clichés", user)
            self.assertNotIn("avoid tax jargon", user)
            self.assertNotIn("legacy unscoped note", user)
            self.assertIn("A perfume past task", user)
            self.assertNotIn("B finance past task", user)
            self.assertNotIn("Cooking recipes", user)
            created = store.list_recommendations(
                agent_id="andromeda", division="youtube", channel_id=CHANNEL_A["id"],
            )["recommendations"]
            self.assertEqual(len(created), 2)
            self.assertTrue(all(row["channel_id"] == CHANNEL_A["id"] for row in created))
        finally:
            self._engine_teardown()

    def test_run_dedupe_and_qualification_are_profile_scoped(self):
        self._engine_setup()
        try:
            # Another profile's identical title must not block this profile.
            create_yt(CHANNEL_B, "How to apply perfume correctly",
                      description="Tax education.", pillar="Tax Intelligence")
            payload = {"summary": "Mixed.", "items": [
                yt_payload(
                    "How to apply perfume correctly",
                    "A beginner perfume application tutorial.",
                    "Perfume Application",
                ),
                yt_payload(
                    "Celebrity cooking challenge",
                    "A fun cooking competition with celebrity guests.",
                    "Cooking",
                    relevance=90,
                    question="Who won the challenge?",
                ),
            ]}
            with mock.patch.object(framework_router, "complete",
                                   return_value={"content": json.dumps(payload)}):
                execution = engine.run(
                    "andromeda", "youtube", "Find perfume topics", expected_items=1,
                )
            self.assertEqual(len(execution["recommendation_ids"]), 1)
            self.assertEqual(execution["duplicates_skipped"], 0)
            self.assertEqual(execution["result"]["filtered_out"], 1)
            reason = execution["result"]["filtered"][0]["reason"]
            self.assertIn("editorial profile niche", reason)
            new_rec = store.get_recommendation(execution["recommendation_ids"][0])
            self.assertEqual(new_rec["channel_id"], CHANNEL_A["id"])
        finally:
            self._engine_teardown()

    def _engine_setup(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.snapshot = yt_snapshot(CHANNEL_A)
        self.patches = [
            mock.patch.object(common, "EXECUTIONS_FILE", os.path.join(self.dir, "executions.json")),
            mock.patch.object(common, "RECOMMENDATIONS_FILE", os.path.join(self.dir, "recommendations.json")),
            mock.patch.object(common, "ADS_BACKLOG_FILE", os.path.join(self.dir, "backlog.json")),
            mock.patch.object(cosmos_feedback, "FEEDBACK_FILE", os.path.join(self.dir, "feedback.json")),
            mock.patch.object(engine.cosmos_llm, "resolve",
                              return_value={"agent_id": "test-agent", "model": "test-model"}),
            mock.patch.object(engine.cosmos_config, "effective",
                              side_effect=lambda domain, **kwargs: self.snapshot),
            mock.patch.object(cosmos_shopee_pool, "pool_for_run", return_value=([], [])),
            mock.patch.object(cosmos_registry, "shared_integrations", return_value={"available": False}),
            mock.patch.object(engine, "_prepare_youtube_thumbnail",
                              side_effect=lambda item, *args, **kwargs: item),
        ]
        for patch in self.patches:
            patch.start()

    def _engine_teardown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()


class FeedbackAndBacklogProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.patches = [
            mock.patch.object(common, "EXECUTIONS_FILE", os.path.join(self.dir, "executions.json")),
            mock.patch.object(common, "RECOMMENDATIONS_FILE", os.path.join(self.dir, "recommendations.json")),
            mock.patch.object(cosmos_feedback, "FEEDBACK_FILE", os.path.join(self.dir, "feedback.json")),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def test_feedback_records_profile_and_context_is_profile_scoped(self):
        a = create_yt(CHANNEL_A, "Perfume card")
        b = create_yt(CHANNEL_B, "Finance card", description="Tax education.", pillar="Tax Intelligence")
        cosmos_backlog.reject(a["id"], note="Perfume note", preset="wrong_audience")
        cosmos_backlog.reject(b["id"], note="Finance note", preset="wrong_audience")
        cosmos_feedback.record(
            "andromeda", "youtube", "rec_legacy", "reject",
            preset_id="wrong_audience", note="Legacy note",
        )
        cosmos_feedback.record(
            "andromeda", "ads", "rec_ads", "reject",
            preset_id="wrong_audience", note="Ads note",
        )

        entries = common.read_json(cosmos_feedback.FEEDBACK_FILE, {}).get("entries") or []
        by_note = {entry.get("note"): entry for entry in entries}
        self.assertEqual(by_note["Perfume note"]["channel_id"], CHANNEL_A["id"])
        self.assertEqual(by_note["Finance note"]["channel_id"], CHANNEL_B["id"])
        self.assertIsNone(by_note["Legacy note"]["channel_id"])

        a_context = cosmos_feedback.recent_context(
            "andromeda", "youtube", channel_id=CHANNEL_A["id"],
        )
        b_context = cosmos_feedback.recent_context(
            "andromeda", "youtube", channel_id=CHANNEL_B["id"],
        )
        self.assertEqual([row["note"] for row in a_context], ["Perfume note"])
        self.assertEqual([row["note"] for row in b_context], ["Finance note"])
        # Ads feedback is template-scoped and unaffected by profile filters.
        ads_context = cosmos_feedback.recent_context(
            "andromeda", "ads", channel_id=CHANNEL_A["id"],
        )
        self.assertEqual([row["note"] for row in ads_context], ["Ads note"])


class SchedulerProfileScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.patches = [
            mock.patch.object(common, "EXECUTIONS_FILE", os.path.join(self.dir, "executions.json")),
            mock.patch.object(common, "RECOMMENDATIONS_FILE", os.path.join(self.dir, "recommendations.json")),
            mock.patch.object(cosmos_scheduler.cosmos_config, "active_youtube_channel_id",
                              return_value=CHANNEL_A["id"]),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def test_topup_target_counts_only_active_profile_proposals(self):
        for index in range(2):
            create_yt(CHANNEL_A, "Perfume topic %d" % index)
        for index in range(3):
            create_yt(CHANNEL_B, "Finance topic %d" % index,
                      description="Tax education.", pillar="Tax Intelligence")
        create_ads()
        self.assertEqual(cosmos_scheduler._profile_channel_id("youtube"), CHANNEL_A["id"])
        self.assertIsNone(cosmos_scheduler._profile_channel_id("ads"))
        # Active profile has 2/5 cards; the other profile's 3 cards do not fill it.
        self.assertEqual(cosmos_scheduler._expected_items("andromeda", "youtube"), 3)
        # Ads boards stay template-scoped (1 card -> 4 missing).
        self.assertEqual(cosmos_scheduler._expected_items("andromeda", "ads"), 4)

    def test_run_division_enforces_cap_for_active_profile_only(self):
        with mock.patch.object(cosmos_scheduler.cosmos_modes, "try_claim", return_value=True), \
                mock.patch.object(cosmos_scheduler.cosmos_modes, "release"), \
                mock.patch.object(cosmos_scheduler.cosmos_modes, "record_run"), \
                mock.patch.object(cosmos_scheduler, "_llm_ready", return_value=True), \
                mock.patch.object(cosmos_scheduler, "_expected_items", return_value=3), \
                mock.patch.object(cosmos_scheduler.cosmos_engine, "run",
                                  return_value={"id": "exe_x"}) as run, \
                mock.patch.object(cosmos_scheduler.cosmos_store, "enforce_proposed_cap",
                                  return_value=[]) as cap:
            result = cosmos_scheduler.run_division("andromeda", "youtube", "cycle")
            self.assertEqual(result["id"], "exe_x")
            run.assert_called_once()
            cap.assert_called_once_with(
                "andromeda", "youtube", cosmos_scheduler.BOARD_SIZE,
                channel_id=CHANNEL_A["id"],
            )

        with mock.patch.object(cosmos_scheduler.cosmos_modes, "try_claim", return_value=True), \
                mock.patch.object(cosmos_scheduler.cosmos_modes, "release"), \
                mock.patch.object(cosmos_scheduler.cosmos_modes, "record_run"), \
                mock.patch.object(cosmos_scheduler, "_llm_ready", return_value=True), \
                mock.patch.object(cosmos_scheduler, "_expected_items", return_value=3), \
                mock.patch.object(cosmos_scheduler.cosmos_engine, "run",
                                  return_value={"id": "exe_ads"}), \
                mock.patch.object(cosmos_scheduler.cosmos_store, "enforce_proposed_cap",
                                  return_value=[]) as cap_ads:
            cosmos_scheduler.run_division("andromeda", "ads", "cycle")
            cap_ads.assert_called_once_with(
                "andromeda", "ads", cosmos_scheduler.BOARD_SIZE, channel_id=None,
            )


class DashboardProfileSyncSourceTests(unittest.TestCase):
    def test_dashboard_requests_profile_scoped_youtube_cards_and_reloads_on_switch(self):
        js_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "js", "cosmosDashboard.js",
        )
        with open(js_path, "r", encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn('var youtubeQuery = base + "/recommendations?division=youtube&limit=60";', source)
        self.assertIn('youtubeQuery += "&channel_id=" + encodeURIComponent(S.state.config.activeYoutubeChannelId);', source)
        start = source.index("function setActiveChannel(")
        end = source.index("\n  }", start)
        handler = source[start:end]
        self.assertIn("reloadCurrentAgent()", handler)
        self.assertIn("active_youtube_channel_id", handler)


if __name__ == "__main__":
    unittest.main()
