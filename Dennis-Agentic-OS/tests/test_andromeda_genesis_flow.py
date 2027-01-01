"""Tests for Andromeda config (Switch Profile, Duration presets, Thumbnail Strategist),
Longform/Short/Both draft extraction, and GENESIS auto-render & division filtering.

Run:  python3 -m unittest tests.test_andromeda_genesis_flow
"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import cosmos_api  # noqa: E402
from backend import cosmos_common as common  # noqa: E402
from backend import cosmos_config as config  # noqa: E402
from backend import cosmos_store as store  # noqa: E402
from backend import framework_router  # noqa: E402
from backend import genesis  # noqa: E402
from backend import genesis_render  # noqa: E402
from backend import genesis_store  # noqa: E402
from backend import script_auto  # noqa: E402
from backend import scribe  # noqa: E402
from backend import studio_workspaces  # noqa: E402
from backend import youtube_channels  # noqa: E402
from backend import youtube_common  # noqa: E402
from backend import youtube_scripts  # noqa: E402
from backend import youtube_topics  # noqa: E402


def _router_fake(model="gemini-3.5-flash-lite"):
    def complete(task, **kwargs):
        if task == "scribe.thumbnail_concepts":
            concept = {
                "headline": "Why?",
                "main_image_idea": "Close-up focal visual.",
                "background": "Clean studio gradient.",
                "attention_strategy": "Curiosity gap.",
                "image_prompt": "Bold composition matching the selected style.",
                "rationale": "Strong focal point.",
                "score": {
                    "instant_comprehension": 21,
                    "curiosity": 20,
                    "hierarchy_readability": 17,
                    "differentiation": 12,
                    "title_alignment": 13,
                    "weaknesses": "Minor contrast.",
                },
            }
            payload = {
                "thumbnail_concepts": [dict(concept) for _ in range(3)],
                "thumbnail_notes": "No competitor thumbnails were supplied.",
            }
            return {
                "content": json.dumps(payload),
                "model": model,
                "agent_id": "gemini-api",
                "provider": "google",
                "billing": "free_tier",
                "usage": {},
            }
        if task == "scribe.shorts_extract":
            payload = {
                "hook": "Stop doing this in 3 seconds.",
                "sections": [
                    {"heading": "Hook", "narration": "Most people miss this critical espresso step."},
                    {"heading": "Fix", "narration": "Distribute evenly and tamp level for even extraction."},
                ],
                "description": "Quick espresso fix.",
                "fact_check_claims": [],
            }
            return {
                "content": json.dumps(payload),
                "model": model,
                "agent_id": "gemini-api",
                "provider": "google",
                "billing": "free_tier",
                "usage": {},
            }
        stage_id = task.split("scribe.", 1)[1]
        stage_def = scribe.STAGE_BY_ID[stage_id]
        sections = "\n".join(
            "## %s\n\n%s" % (section, "Grounded detail sentence. " * 26)
            for section in stage_def["required_sections"]
        )
        if stage_id == "fact_check":
            sections += "\n\n| Claim | Status |\n| --- | --- |\n| Example claim | UNVERIFIED |\n"
        return {
            "content": "# x\n\n%s" % sections,
            "model": model,
            "agent_id": "gemini-api",
            "provider": "google",
            "billing": "free_tier",
            "usage": {},
        }

    return complete


class AndromedaGenesisFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.cosmos_dir = os.path.join(self.dir, "cosmos")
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
            mock.patch.object(genesis_store, "GENESIS_DIR", os.path.join(self.cosmos_dir, "genesis")),
            mock.patch.object(genesis_store, "PROJECTS_FILE", os.path.join(self.cosmos_dir, "genesis", "projects.json")),
            mock.patch.object(genesis_store, "RENDERS_FILE", os.path.join(self.cosmos_dir, "genesis", "renders.json")),
            mock.patch.object(genesis_store, "PUBLICATIONS_FILE", os.path.join(self.cosmos_dir, "genesis", "publications.json")),
            mock.patch.object(scribe, "SCRIBE_DIR", os.path.join(self.cosmos_dir, "scribe")),
            mock.patch.object(scribe, "RUNS_FILE", os.path.join(self.cosmos_dir, "scribe", "runs.json")),
            mock.patch.object(scribe, "RECORDS_FILE", os.path.join(self.cosmos_dir, "scribe", "records.json")),
            mock.patch.object(scribe, "ARTIFACTS_DIR", os.path.join(self.cosmos_dir, "scribe", "artifacts")),
            mock.patch.object(youtube_common, "YOUTUBE_DIR", os.path.join(self.dir, "youtube")),
            mock.patch.object(studio_workspaces, "get_settings", side_effect=get_settings),
            mock.patch.object(studio_workspaces, "update_settings", side_effect=update_settings),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def test_andromeda_production_config_duration_presets_and_thumbnail_mode(self):
        channel = youtube_channels.create_channel({"name": "Coffee Lab"})
        youtube_channels.activate_channel(channel["id"])
        config.set_active_channel(channel["id"])

        status, res = cosmos_api.handle("POST", "/api/cosmos/config/youtube/production", body={
            "duration_preset": "30s",
            "thumbnail_mode": "strategist_style",
        })
        self.assertEqual(status, 200)
        pub = res["publishing"]
        self.assertEqual(pub["shorts_duration_sec"], 30)
        self.assertEqual(pub["preferred_format"], "shorts")
        self.assertEqual(pub["thumbnail_mode"], "strategist_style")
        self.assertEqual(pub["default_duration_min"], 12)

        status2, res2 = cosmos_api.handle("POST", "/api/cosmos/config/youtube/production", body={
            "duration_preset": "15m",
            "thumbnail_mode": "strategist_channel",
        })
        self.assertEqual(status2, 200)
        pub2 = res2["publishing"]
        self.assertEqual(pub2["default_duration_min"], 15)
        self.assertEqual(pub2["shorts_duration_sec"], 30)  # preserved
        self.assertEqual(pub2["preferred_format"], "longform")
        self.assertEqual(pub2["thumbnail_mode"], "strategist_channel")

    def test_draft_both_extracts_short_from_longform_and_triggers_render(self):
        from backend import youtube_script_projects as projects_mod

        channel = youtube_channels.create_channel({
            "name": "Brew Science",
            "content_niche": "Specialty coffee",
            "style_template_id": "video-vox-editorial-explainer",
        })
        youtube_channels.activate_channel(channel["id"])
        config.set_active_channel(channel["id"])

        rec = store.create_recommendation(
            "andromeda",
            "youtube",
            "exec_1",
            "youtube.discovery",
            "video-vox-editorial-explainer",
            {},
            "Why grinder alignment transforms espresso",
            "Deep dive into burr alignment.",
            {
                "title": "Why grinder alignment transforms espresso",
                "description": "Longform deep dive on burr alignment and extraction.",
                "pillar": "Espresso",
                "thumbnail_status": "generated",
                "image_url": "/api/studio/media/med_thumb1",
            },
            [],
            90,
        )

        status, draft_res = cosmos_api.handle(
            "POST",
            "/api/cosmos/recommendations/%s/draft" % rec["id"],
            body={
                "format": "both",
                "duration_min": 10,
                "duration_sec": 30,
                "thumbnail_mode": "strategist_style",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(draft_res["format"], "both")
        topics = draft_res["topics"]
        self.assertEqual(len(topics), 2)
        long_topic, short_topic = topics[0], topics[1]
        self.assertEqual(long_topic["format"], "longform")
        self.assertEqual(long_topic["target_duration_min"], 10)
        self.assertEqual(short_topic["format"], "shorts")
        self.assertEqual(short_topic["target_duration_sec"], 30)
        self.assertEqual(short_topic["parent_topic_id"], long_topic["id"])

        thumb_media = {"id": "med_thumb1", "kind": "image"}
        captured_prompts = []
        render_calls = []

        def fake_thumb(concept, topic_row, channel_row):
            captured_prompts.append(channel_row.get("_style_visual_note"))
            return {
                "image_status": "generated",
                "image_asset_id": "med_thumb1",
                "image_url": "/api/studio/media/med_thumb1",
                "image_engine": "pollinations",
            }

        def fake_create_render(project):
            render_calls.append(project["id"])
            return {"id": "gr_" + project["id"][-6:], "project_id": project["id"], "status": "queued", "progress_percent": 0}

        with mock.patch.object(framework_router, "complete", side_effect=_router_fake()), \
                mock.patch.object(projects_mod, "_generate_thumbnail_image", side_effect=fake_thumb), \
                mock.patch.object(genesis, "_media", return_value=thumb_media), \
                mock.patch.object(genesis_render, "availability", return_value={"available": True, "runner": True}), \
                mock.patch.object(genesis_render, "create_render", side_effect=fake_create_render):
            script_auto._run_item({"topic_id": long_topic["id"], "channel_id": channel["id"], "source": "auto_draft"})
            script_auto._run_item({"topic_id": short_topic["id"], "channel_id": channel["id"], "source": "auto_draft"})

        long_done = youtube_topics.get_topic(channel["id"], long_topic["id"])
        short_done = youtube_topics.get_topic(channel["id"], short_topic["id"])
        self.assertEqual(long_done["script_generation"]["status"], "completed")
        self.assertEqual(short_done["script_generation"]["status"], "completed")
        self.assertTrue(long_done["script_generation"]["render_id"])
        self.assertTrue(short_done["script_generation"]["render_id"])
        self.assertEqual(len(render_calls), 2)

        short_script = youtube_scripts.get_script(channel["id"], short_done["script_id"])
        self.assertEqual(short_script["generation"]["workflow"], "scribe_shorts_from_longform")
        self.assertEqual(short_script["generation"]["source_longform_script_id"], long_done["script_id"])
        self.assertEqual(short_script["generation"]["target_duration_sec"], 30)

        long_proj = genesis_store.get_project(long_done["script_generation"]["genesis_project_id"])
        short_proj = genesis_store.get_project(short_done["script_generation"]["genesis_project_id"])
        self.assertEqual(long_proj["settings"]["aspect_ratio"], "16:9")
        self.assertEqual(short_proj["settings"]["aspect_ratio"], "9:16")
        self.assertEqual(short_proj["settings"]["target_platforms"], ["youtube_shorts"])
        self.assertEqual(long_proj["publishing_metadata"]["thumbnail_media_id"], "med_thumb1")
        self.assertEqual(short_proj["publishing_metadata"]["thumbnail_media_id"], "med_thumb1")
        self.assertTrue(all(note and "Vox" in note for note in captured_prompts))

    def test_frontend_ui_contracts(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "js", "cosmosDashboard.js"), encoding="utf-8") as fh:
            dash = fh.read()
        with open(os.path.join(root, "js", "cosmosGenesis.js"), encoding="utf-8") as fh:
            gen = fh.read()

        # Editorial Profile replaced with Switch Profile in configBlock
        self.assertNotIn("<span>Editorial Profile</span>", dash)
        self.assertIn("<span>Switch profile</span><select data-cosmos-channel>", dash)
        # Andromeda-only Video Style dropdown list, Duration & Thumbnail config
        self.assertIn('<span>Video Style</span><select data-cosmos-config="youtube">', dash)
        self.assertIn("data-cosmos-duration", dash)
        self.assertIn("data-cosmos-thumbnail", dash)
        self.assertIn("Draft to GENESIS", dash)
        # GENESIS division filter defaulting to all (mixed newest first), combined progress, no Render button
        self.assertIn('divisionFilter: "all"', gen)
        self.assertIn('data-cg-div="ads"', gen)
        self.assertIn('data-cg-div="youtube"', gen)
        self.assertIn("combinedProgressForProject", gen)
        self.assertIn("data-cg-render", gen)
        # GENESIS never fakes an active render when none exists (the old
        # cancelled-project card claimed "Rendering 70%" forever).
        self.assertNotIn("basePct = isYoutube ? 70 : 0", gen)
        self.assertIn("Render cancelled", gen)
        self.assertIn("is-cancelled", gen)
        # Per-topic YouTube video style controls exist on recommendation cards
        # and the draft modal, and global switching syncs them.
        self.assertIn("data-cosmos-rec-style", dash)
        self.assertIn("data-draft-style", dash)
        self.assertIn('+ "/style"', dash)
        self.assertIn("syncYoutubeRecommendationStyles", dash)
        # Per-topic YouTube duration mirrors the style concept: a per-card
        # select, a global switch that syncs every active card, and a draft
        # modal that leads with the card's own duration.
        self.assertIn("data-cosmos-rec-duration", dash)
        self.assertIn('+ "/duration"', dash)
        self.assertIn("syncYoutubeRecommendationDurations", dash)
        self.assertIn("youtubeDurationOptions", dash)
        # Override mode can explore the active profile niche without a prompt.
        self.assertIn("data-cosmos-niche-explore", dash)
        self.assertIn("explore_niche", dash)
        # Video styles are selectable through a visual image grid, not only a
        # text dropdown.
        self.assertIn("data-cosmos-style-grid", dash)
        self.assertIn("openStyleGridPicker", dash)
        self.assertIn("cosmos-style-grid", dash)
        # GENESIS must not replace a playing <video> during background polls.
        self.assertIn("activePlayingVideo", gen)
        self.assertIn("deferWhenPlaying", gen)
        self.assertIn("data-media-id", gen)
        with open(os.path.join(root, "js", "cosmosState.js"), encoding="utf-8") as fh:
            state_js = fh.read()
        self.assertIn("recommendationDuration", state_js)
        self.assertIn("applyRecommendationDuration", state_js)
        # The WebGL template has a beat-aware style director for all 16 skills.
        scene_path = os.path.join(root, "youtube_video", "templates", "threejs_scene", "scene.js")
        director_path = os.path.join(root, "youtube_video", "templates", "threejs_scene", "style_director.js")
        with open(scene_path, encoding="utf-8") as fh:
            scene_js = fh.read()
        with open(director_path, encoding="utf-8") as fh:
            director_js = fh.read()
        self.assertIn("drawStyleLayer", scene_js)
        for style_id in (
            "video-all-answers-science-paradox",
            "video-zack-d-3d-explainer",
            "video-cgp-grey-stickman-essay",
            "video-aimkid-rubber-hose-cartoon",
            "video-ghibli-anime-cooking-asmr",
        ):
            self.assertIn(style_id, director_js)
        # The Ads division carries the same concept: a global Ads Duration
        # (10s default) in the craft panel and per-card Duration selects.
        # The Ads Style selects were removed by owner request — style is
        # configured in the Details modal (Format | Style + Change Ads Style).
        with open(os.path.join(root, "js", "cosmosAdsCraft.js"), encoding="utf-8") as fh:
            craft = fh.read()
        self.assertIn('id="cosmos-craft-duration"', craft)
        self.assertNotIn('id="cosmos-craft-style"', craft)
        self.assertIn("data-adsflow-rec-duration", craft)
        self.assertNotIn("data-adsflow-rec-styleselect", craft)
        self.assertIn("data-cosmos-cand-duration", dash)
        self.assertNotIn("data-cosmos-cand-style", dash)
        self.assertIn("setCandidateCreative", craft)
        self.assertIn("setCandidateCreative", dash)


if __name__ == "__main__":
    unittest.main()
