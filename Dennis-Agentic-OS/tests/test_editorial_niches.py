"""Tests for editorial niche discovery from a raw prompt.

Covers the deterministic suggestion engine (pillars sum to 100 + repeatable
12-week / 3-phase content cycle), applying suggestions to create/update/switch
editorial profiles independently of the connected YouTube channel, content
cycle persistence, and the COSMOS HTTP routes.

Run:  python3 -m unittest tests.test_editorial_niches
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import cosmos_api  # noqa: E402
from backend import cosmos_common as common  # noqa: E402
from backend import cosmos_config  # noqa: E402
from backend import editorial_niches  # noqa: E402
from backend import studio_workspaces  # noqa: E402
from backend import youtube_channels  # noqa: E402
from backend import youtube_common  # noqa: E402


class EditorialNicheTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.cosmos_dir = os.path.join(self.dir, "cosmos")
        self.youtube_dir = os.path.join(self.dir, "youtube")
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
            mock.patch.object(common, "COSMOS_DIR", self.cosmos_dir),
            mock.patch.object(common, "CONFIG_FILE", os.path.join(self.cosmos_dir, "config.json")),
            mock.patch.object(common, "EXECUTIONS_FILE", os.path.join(self.cosmos_dir, "executions.json")),
            mock.patch.object(common, "RECOMMENDATIONS_FILE", os.path.join(self.cosmos_dir, "recommendations.json")),
            mock.patch.object(common, "ADS_BACKLOG_FILE", os.path.join(self.cosmos_dir, "ads", "backlog.json")),
            mock.patch.object(youtube_common, "YOUTUBE_DIR", self.youtube_dir),
            mock.patch.object(studio_workspaces, "get_settings", side_effect=get_settings),
            mock.patch.object(studio_workspaces, "update_settings", side_effect=update_settings),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()


class NicheSuggestionTests(EditorialNicheTestBase):
    def assert_valid_suggestion(self, suggestion):
        self.assertTrue(suggestion["ok"])
        self.assertEqual(suggestion["source"], "deterministic_prompt_analysis")
        self.assertTrue(suggestion["content_niche"])
        self.assertTrue(suggestion["target_audience"])
        self.assertTrue(suggestion["tagline"])
        self.assertTrue(suggestion["description"])
        self.assertTrue(suggestion["editorial_guidelines"])
        self.assertTrue(suggestion["suggested_profile_name"])
        self.assertTrue(suggestion["connected_channel_untouched"])
        self.assertIn("domain", suggestion)

        pillars = suggestion["content_pillars"]
        self.assertGreaterEqual(len(pillars), 4)
        self.assertLessEqual(len(pillars), 5)
        for pillar in pillars:
            self.assertTrue(pillar["id"])
            self.assertTrue(pillar["label"])
            self.assertIsInstance(pillar["allocation"], int)
            self.assertGreaterEqual(pillar["allocation"], 0)
            self.assertLessEqual(pillar["allocation"], 100)
        self.assertEqual(sum(pillar["allocation"] for pillar in pillars), 100)

        cycle = suggestion["content_cycle"]
        self.assertTrue(cycle["name"])
        self.assertEqual(cycle["duration_weeks"], 12)
        self.assertTrue(cycle["repeatable"])
        self.assertEqual(cycle["cadence"]["videos_per_week"], 3)
        self.assertTrue(cycle["cadence"]["schedule"])
        self.assertTrue(cycle["objective"])
        phases = cycle["phases"]
        self.assertEqual(len(phases), 3)
        weeks = [week for phase in phases for week in phase["weeks"]]
        self.assertEqual(weeks, list(range(1, 13)))
        for phase in phases:
            self.assertTrue(phase["id"])
            self.assertTrue(phase["name"])
            self.assertTrue(phase["focus"])
            self.assertEqual(len(phase["weekly_themes"]), len(phase["weeks"]))
            self.assertTrue(phase["formats"])
            self.assertTrue(phase["success_signals"])
        checkpoints = cycle["review_checkpoints"]
        self.assertEqual([item["week"] for item in checkpoints], [6, 12])
        for item in checkpoints:
            self.assertTrue(item["name"])
            self.assertTrue(item["action"])
        self.assertTrue(cycle["review"]["metrics_to_review"])
        self.assertIn("never", cycle["review"]["decision_rule"].lower())
        self.assertTrue(cycle["repurposing"])
        self.assertTrue(suggestion["assumptions"])
        self.assertIn("connected YouTube channel", suggestion["notes"])

    def test_suggest_coffee_prompt(self):
        suggestion = editorial_niches.suggest(
            "I want to make videos about specialty coffee brewing for busy home baristas",
            channel_id="ytch_demo",
        )
        self.assert_valid_suggestion(suggestion)
        self.assertEqual(suggestion["domain"]["id"], "food_cooking")
        self.assertEqual(suggestion["channel_id"], "ytch_demo")
        self.assertIn("coffee", suggestion["content_niche"].lower())
        self.assertIn("barista", suggestion["target_audience"].lower())
        self.assertTrue(suggestion["keywords"])
        self.assertTrue(any("coffee" in word.lower() for word in suggestion["keywords"]))

    def test_suggest_finance_prompt(self):
        suggestion = editorial_niches.suggest(
            "Practical tax and budgeting advice for small business owners and freelancers"
        )
        self.assert_valid_suggestion(suggestion)
        self.assertEqual(suggestion["domain"]["id"], "finance_business")

    def test_suggest_multiple_domains_all_balanced_pillars(self):
        prompts = [
            "Home fitness workouts and beginner strength routines",
            "Learn Python programming and AI automation for developers",
            "Easy weeknight cooking recipes and baking tips",
            "Budget travel guides and packing tips",
            "Gardening and indoor plants care",
            "Something very generic without domain keywords zzz",
        ]
        for prompt in prompts:
            with self.subTest(prompt=prompt):
                self.assert_valid_suggestion(editorial_niches.suggest(prompt))

    def test_suggest_is_deterministic(self):
        prompt = "I want videos about specialty coffee brewing for busy home baristas"
        first = editorial_niches.suggest(prompt)
        second = editorial_niches.suggest(prompt)
        self.assertEqual(first, second)

    def test_suggest_requires_prompt(self):
        for value in ("", "  ", None):
            with self.assertRaises(common.CosmosError) as ctx:
                editorial_niches.suggest(value)
            self.assertEqual(ctx.exception.code, "prompt_required")


class NicheApplyTests(EditorialNicheTestBase):
    def setUp(self):
        super().setUp()
        self.original = youtube_channels.create_channel({
            "name": "Existing Breadth Channel",
            "content_niche": "Original niche",
            "target_audience": "Original audience",
            "editorial_guidelines": "Original guidelines",
        })
        cosmos_config.set_active_channel(self.original["id"])

    def test_apply_create_profile_from_prompt_and_activate(self):
        suggestion = editorial_niches.suggest("Videos about specialty coffee brewing for busy home baristas")
        result = editorial_niches.apply({
            "suggestion": suggestion,
            "create_profile": True,
            "profile_name": "Home Coffee Lab",
            "activate": True,
        })
        self.assertTrue(result["ok"])
        self.assertEqual(result["mode"], "create")
        self.assertTrue(result["activated"])
        self.assertTrue(result["connected_channel_untouched"])
        profile = result["channel"]
        self.assertEqual(profile["name"], "Home Coffee Lab")
        self.assertIn("coffee", profile["content_niche"].lower())
        self.assertEqual(profile["content_pillars"], suggestion["content_pillars"])
        self.assertEqual(sum(p["allocation"] for p in profile["content_pillars"]), 100)
        self.assertEqual(profile["content_cycle"]["duration_weeks"], 12)
        self.assertEqual(len(profile["content_cycle"]["phases"]), 3)
        self.assertTrue(profile["editorial_guidelines"])
        self.assertIsNone(profile["youtube_account"])

        # Active editorial profile switched; original profile untouched.
        listed = youtube_channels.list_channels()
        names = {row["name"] for row in listed["channels"]}
        self.assertEqual(names, {"Existing Breadth Channel", "Home Coffee Lab"})
        original = youtube_channels.get_channel(self.original["id"])
        self.assertEqual(original["content_niche"], "Original niche")
        self.assertEqual(original["target_audience"], "Original audience")
        self.assertEqual(original["content_cycle"], {})
        config = cosmos_config.config_public()
        self.assertEqual(config["active_youtube_channel_id"], profile["id"])
        active = youtube_channels.active_channel()
        self.assertEqual(active["id"], profile["id"])

    def test_apply_updates_existing_profile_and_can_skip_activation(self):
        other = youtube_channels.create_channel({
            "name": "Second Profile",
            "content_niche": "Second niche",
        })
        suggestion = editorial_niches.suggest(
            "Practical tax and budgeting advice for small business owners and freelancers",
            channel_id=other["id"],
        )
        result = editorial_niches.apply({
            "channel_id": other["id"],
            "suggestion": suggestion,
            "activate": False,
        })
        self.assertEqual(result["mode"], "update")
        self.assertFalse(result["activated"])
        profile = result["channel"]
        self.assertEqual(profile["id"], other["id"])
        self.assertEqual(profile["name"], "Second Profile")
        self.assertIn("tax", profile["content_niche"].lower())
        self.assertEqual(profile["content_cycle"]["duration_weeks"], 12)
        self.assertEqual(sum(p["allocation"] for p in profile["content_pillars"]), 100)
        # Active editorial profile unchanged when activate=false.
        self.assertEqual(cosmos_config.config_public()["active_youtube_channel_id"], self.original["id"])
        # Other profile unchanged.
        untouched = youtube_channels.get_channel(self.original["id"])
        self.assertEqual(untouched["content_niche"], "Original niche")

    def test_apply_with_prompt_only_updates_active_profile(self):
        result = editorial_niches.apply({
            "prompt": "Beginner home fitness routines and healthy habits",
            "profile_name": "Strong Start",
            "activate": True,
        })
        self.assertEqual(result["mode"], "update")
        profile = result["channel"]
        self.assertEqual(profile["id"], self.original["id"])
        self.assertEqual(profile["name"], "Strong Start")
        self.assertTrue(result["activated"])
        self.assertTrue(profile["content_cycle"]["phases"])

    def test_apply_scales_pillars_and_sanitizes_cycle(self):
        suggestion = editorial_niches.suggest("Home cooking recipes for busy families")
        suggestion["content_pillars"] = [
            {"id": "a", "label": "Quick Meals", "allocation": 10},
            {"id": "b", "label": "Budget Cooking", "allocation": 10},
            {"id": "c", "label": "Meal Prep", "allocation": 5},
        ]
        suggestion["content_cycle"] = {"name": "Custom", "duration_weeks": 12, "phases": [
            {"id": "p1", "name": "One", "weeks": [1, 2]},
        ]}
        result = editorial_niches.apply({
            "suggestion": suggestion,
            "create_profile": True,
            "profile_name": "Kitchen Custom",
            "activate": False,
        })
        profile = result["channel"]
        allocations = [p["allocation"] for p in profile["content_pillars"]]
        self.assertEqual(sum(allocations), 100)
        self.assertEqual(profile["content_cycle"]["name"], "Custom")
        self.assertEqual(profile["content_cycle"]["phases"][0]["id"], "p1")

    def test_apply_validation_errors(self):
        with self.assertRaises(common.CosmosError) as ctx:
            editorial_niches.apply("not-an-object")
        self.assertEqual(ctx.exception.code, "invalid_request")

        with self.assertRaises(common.CosmosError) as ctx:
            editorial_niches.apply({})
        self.assertEqual(ctx.exception.code, "prompt_required")

        with self.assertRaises(common.CosmosError) as ctx:
            editorial_niches.apply({
                "suggestion": {
                    "suggested_profile_name": "No Cycle",
                    "content_niche": "No cycle niche",
                    "content_pillars": [{"label": "One", "allocation": 100}],
                },
            })
        self.assertEqual(ctx.exception.code, "invalid_suggestion")

        # Creating a profile requires an explicit channel-profile name: the
        # profile name is the channel identity, never the content niche.
        suggestion = editorial_niches.suggest("Home cooking recipes for busy families")
        with self.assertRaises(common.CosmosError) as ctx:
            editorial_niches.apply({"suggestion": suggestion, "create_profile": True})
        self.assertEqual(ctx.exception.code, "profile_name_required")

        # Updating a missing profile reports the real error.
        suggestion = editorial_niches.suggest("Home cooking recipes")
        with self.assertRaises(common.CosmosError) as ctx:
            editorial_niches.apply({
                "channel_id": "ytch_missing",
                "suggestion": suggestion,
                "activate": False,
            })
        self.assertEqual(ctx.exception.code, "channel_not_found")

    def test_apply_never_calls_connected_channel_integration(self):
        from backend.integrations import youtube as integrations_youtube

        with mock.patch.object(
            integrations_youtube, "connected_channel",
            side_effect=AssertionError("connected channel must not be touched"),
        ), mock.patch.object(
            integrations_youtube, "connection_state",
            side_effect=AssertionError("connected channel state must not be touched"),
        ):
            suggestion = editorial_niches.suggest("Specialty coffee brewing for home baristas")
            result = editorial_niches.apply({
                "suggestion": suggestion,
                "create_profile": True,
                "profile_name": "Coffee Untouched",
                "activate": True,
            })
            self.assertTrue(result["connected_channel_untouched"])


class ContentCyclePersistenceTests(EditorialNicheTestBase):
    def test_content_cycle_round_trips_through_channel_store_and_effective_config(self):
        suggestion = editorial_niches.suggest("Specialty coffee brewing for home baristas")
        channel = youtube_channels.create_channel({
            "name": "Cycle Channel",
            "content_niche": "Coffee",
            "content_cycle": suggestion["content_cycle"],
        })
        stored = youtube_channels.get_channel(channel["id"])
        self.assertEqual(stored["content_cycle"]["duration_weeks"], 12)
        self.assertEqual(len(stored["content_cycle"]["phases"]), 3)
        self.assertEqual(stored["content_pillars"], [])

        updated = youtube_channels.update_channel(channel["id"], {
            "content_cycle": {"name": "Updated cycle", "duration_weeks": 8, "phases": [{"id": "p1"}]},
        })
        self.assertEqual(updated["content_cycle"]["name"], "Updated cycle")

        cosmos_config.set_active_channel(channel["id"])
        effective = cosmos_config.effective_youtube(channel_id=channel["id"])
        snapshot = effective["channel"]
        self.assertEqual(snapshot["id"], channel["id"])
        self.assertEqual(snapshot["content_cycle"]["name"], "Updated cycle")

        # Editing through the editorial profile allowlist preserves content_cycle.
        patched = cosmos_config.update_youtube_channel(channel["id"], {
            "content_niche": "Espresso at home",
            "content_cycle": suggestion["content_cycle"],
        })
        self.assertEqual(patched["content_niche"], "Espresso at home")
        self.assertEqual(patched["content_cycle"]["duration_weeks"], 12)

    def test_clean_content_cycle_validation(self):
        self.assertEqual(youtube_channels.clean_content_cycle(None), {})
        self.assertEqual(youtube_channels.clean_content_cycle({}), {})
        cleaned = youtube_channels.clean_content_cycle({"name": "  Cycle  ", "nested": {"weeks": [1, 2]}})
        self.assertEqual(cleaned["name"], "Cycle")
        self.assertEqual(cleaned["nested"]["weeks"], [1, 2])

        with self.assertRaises(youtube_channels.ChannelError) as ctx:
            youtube_channels.clean_content_cycle("not-an-object")
        self.assertEqual(ctx.exception.code, "invalid_channel")

        with self.assertRaises(youtube_channels.ChannelError) as ctx:
            youtube_channels.clean_content_cycle({"blob": "x" * 20000})
        self.assertEqual(ctx.exception.code, "invalid_channel")

        deep = {}
        cursor = deep
        for index in range(8):
            cursor["level"] = {}
            cursor = cursor["level"]
        with self.assertRaises(youtube_channels.ChannelError) as ctx:
            youtube_channels.clean_content_cycle(deep)
        self.assertEqual(ctx.exception.code, "invalid_channel")

        with self.assertRaises(youtube_channels.ChannelError) as ctx:
            youtube_channels.clean_content_cycle({"items": list(range(41))})
        self.assertEqual(ctx.exception.code, "invalid_channel")


class EditorialNicheHttpTests(EditorialNicheTestBase):
    def test_http_suggest_cycle_and_apply_routes(self):
        prompt = "I want to make videos about specialty coffee brewing for busy home baristas"
        status, payload = cosmos_api.handle(
            "GET", "/api/cosmos/editorial/niche/suggest", {"prompt": [prompt]}
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["source"], "deterministic_prompt_analysis")
        self.assertEqual(sum(p["allocation"] for p in payload["content_pillars"]), 100)
        self.assertEqual(payload["content_cycle"]["duration_weeks"], 12)

        status, payload = cosmos_api.handle(
            "GET", "/api/cosmos/editorial/niche/cycle", {"prompt": [prompt]}
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["content_cycle"]["duration_weeks"], 12)
        self.assertEqual(len(payload["content_cycle"]["phases"]), 3)

        status, payload = cosmos_api.handle(
            "POST", "/api/cosmos/editorial/niche/suggest", {},
            {"prompt": "Home fitness workouts for beginners"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["domain"]["id"], "health_fitness")

        status, payload = cosmos_api.handle(
            "POST", "/api/cosmos/editorial/niche/apply", {},
            {"prompt": "Home fitness workouts for beginners", "create_profile": True, "activate": True},
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["code"], "profile_name_required")

        status, payload = cosmos_api.handle(
            "POST", "/api/cosmos/editorial/niche/apply", {},
            {
                "prompt": "Home fitness workouts for beginners",
                "create_profile": True,
                "profile_name": "Beginner Fitness",
                "activate": True,
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["mode"], "create")
        self.assertEqual(payload["channel"]["name"], "Beginner Fitness")
        self.assertEqual(payload["channel"]["content_cycle"]["duration_weeks"], 12)
        self.assertTrue(payload["activated"])
        self.assertTrue(payload["connected_channel_untouched"])
        profile_id = payload["channel"]["id"]

        status, payload = cosmos_api.handle(
            "POST", "/api/cosmos/editorial/niche/apply", {},
            {"prompt": "Specialty coffee brewing", "channel_id": profile_id, "activate": False},
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["mode"], "update")
        self.assertFalse(payload["activated"])
        self.assertIn("coffee", payload["channel"]["content_niche"].lower())

        status, payload = cosmos_api.handle("GET", "/api/cosmos/editorial/niche/suggest", {})
        self.assertEqual(status, 400)
        self.assertEqual(payload["code"], "prompt_required")

        status, payload = cosmos_api.handle(
            "POST", "/api/cosmos/editorial/niche/nope", {}, {}
        )
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()


class NicheSuggestionBrevityTests(EditorialNicheTestBase):
    """Editorial profile text stays short and human — never a niche copy."""

    def test_suggestion_text_is_short_and_not_a_niche_repeat(self):
        suggestion = editorial_niches.suggest(
            "Practical tax and budgeting advice for small business owners"
        )
        self.assertLessEqual(len(suggestion["description"]), 240)
        self.assertLessEqual(len(suggestion["editorial_guidelines"]), 340)
        self.assertLessEqual(len(suggestion["content_niche"]), 150)
        self.assertLessEqual(len(suggestion["tagline"]), 200)
        # The description must not simply repeat the niche verbatim.
        self.assertNotIn(
            suggestion["content_niche"].lower(), suggestion["description"].lower()
        )
        # Guidelines read as crisp editable rules.
        self.assertTrue(suggestion["editorial_guidelines"].startswith("1."))
