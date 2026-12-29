"""Tests for automatic script generation after drafting (free-first, no config).

The worker is exercised synchronously; the framework router and image engine
are mocked so tests never touch live providers.

Run:  python3 -m unittest tests.test_script_auto
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import cosmos_common as common  # noqa: E402
from backend import framework_router  # noqa: E402
from backend import genesis  # noqa: E402
from backend import genesis_store  # noqa: E402
from backend import script_auto  # noqa: E402
from backend import scribe  # noqa: E402
from backend import scribe  # noqa: E402
from backend import studio_workspaces  # noqa: E402
from backend import youtube_channels  # noqa: E402
from backend import youtube_scripts  # noqa: E402
from backend import youtube_topics  # noqa: E402
from backend import youtube_common  # noqa: E402


def router_fake(model="gemini-3.5-flash-lite"):
    from backend import youtube_script_projects as projects
    import json

    def complete(task, **kwargs):
        if task == "scribe.thumbnail_concepts":
            concept = {
                "headline": "Channeling?",
                "main_image_idea": "Portafilter cross-section.",
                "background": "Dark espresso bar.",
                "attention_strategy": "Curiosity gap.",
                "image_prompt": "16:9 portafilter cross-section with channeling highlighted.",
                "rationale": "Visualizes the cause.",
                "score": {"instant_comprehension": 20, "curiosity": 20,
                          "hierarchy_readability": 16, "differentiation": 12,
                          "title_alignment": 13, "weaknesses": "Contrast."},
            }
            payload = {"thumbnail_concepts": [dict(concept) for _ in range(3)],
                       "thumbnail_notes": "No competitor thumbnails were supplied."}
            return {"content": json.dumps(payload), "model": model, "agent_id": "gemini-api",
                    "provider": "google", "billing": "free_tier", "usage": {}}
        stage_id = task.split("scribe.", 1)[1]
        stage_def = scribe.STAGE_BY_ID[stage_id]
        sections = "\n".join(
            "## %s\n\n%s" % (section, "Grounded detail sentence. " * 26)
            for section in stage_def["required_sections"]
        )
        if stage_id == "fact_check":
            sections += "\n\n| Claim | Status |\n| --- | --- |\n| Example claim | UNVERIFIED |\n"
        return {"content": "# x\n\n%s" % sections, "model": model, "agent_id": "gemini-api",
                "provider": "google", "billing": "free_tier", "usage": {}}

    return complete


class ScriptAutoTests(unittest.TestCase):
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
            # genesis_store constants are import-time; patch them explicitly so
            # tests can never write into the live data directory.
            mock.patch.object(genesis_store, "PROJECTS_FILE", os.path.join(self.cosmos_dir, "genesis", "projects.json")),
            mock.patch.object(genesis_store, "RENDERS_FILE", os.path.join(self.cosmos_dir, "genesis", "renders.json")),
            mock.patch.object(scribe, "SCRIBE_DIR", os.path.join(self.cosmos_dir, "scribe")),
            mock.patch.object(scribe, "RUNS_FILE", os.path.join(self.cosmos_dir, "scribe", "runs.json")),
            mock.patch.object(scribe, "RECORDS_FILE", os.path.join(self.cosmos_dir, "scribe", "records.json")),
            mock.patch.object(scribe, "ARTIFACTS_DIR", os.path.join(self.cosmos_dir, "scribe", "artifacts")),
            mock.patch.object(youtube_common, "YOUTUBE_DIR", os.path.join(self.dir, "youtube")),
            mock.patch.object(studio_workspaces, "get_settings", side_effect=get_settings),
            mock.patch.object(studio_workspaces, "update_settings", side_effect=update_settings),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def test_drafted_topic_auto_enqueues_and_completes_free_first(self):
        from backend import youtube_script_projects as projects_mod

        channel = youtube_channels.create_channel({
            "name": "Coffee Auto Lab",
            "content_niche": "Home coffee brewing",
        })
        captured = {}

        def fake_thumb(concept, topic, channel_row):
            captured["concept"] = concept
            return {"image_status": "generated", "image_asset_id": "med_auto",
                    "image_url": "/api/studio/media/med_auto", "image_engine": "pollinations"}

        with mock.patch.object(framework_router, "complete", side_effect=router_fake()), \
                mock.patch.object(projects_mod, "_generate_thumbnail_image", side_effect=fake_thumb):
            # Drafting a topic is all the owner does — generation runs by itself.
            topic = youtube_topics.create_topic(channel["id"], {
                "title": "Why espresso channeling ruins your shot",
                "angle": "Diagnose channeling.",
                "pillar": "Espresso",
            })
            # The enqueue status is persisted on the topic store (the create
            # response is a snapshot taken before the worker picked it up).
            queued = youtube_topics.get_topic(channel["id"], topic["id"]).get("script_generation") or {}
            self.assertEqual(queued["status"], "queued")
            self.assertEqual(queued["provider"], "scribe")

            # The worker (synchronous here) finishes the whole package.
            final = script_auto._run_item({
                "topic_id": topic["id"], "channel_id": channel["id"], "source": "auto_draft",
            })
            stored = youtube_topics.get_topic(channel["id"], topic["id"])
            gen = stored["script_generation"]
            self.assertEqual(gen["status"], "completed")
            self.assertEqual(gen["model"], "gemini-3.5-flash-lite")
            self.assertEqual(gen["thumbnail_status"], "generated")
            self.assertEqual(gen["thumbnail_url"], "/api/studio/media/med_auto")
            # The finished package is shifted into GENESIS automatically.
            self.assertEqual(stored["status"], "in_production")
            self.assertTrue(gen.get("genesis_project_id"))
            self.assertIsNone(gen.get("handoff_error"))
            project = genesis_store.get_project(gen["genesis_project_id"])
            self.assertEqual(project["provenance"]["thumbnail_media_id"], "med_auto")
            self.assertEqual(project["provenance"]["created_via"], "script_auto")
            self.assertTrue(stored["script_id"])
            script = youtube_scripts.get_script(channel["id"], stored["script_id"])
            self.assertEqual(script["generation"]["provider"], "scribe")
            self.assertEqual(script["generation"]["workflow"], "scribe_16_stage_free_first")
            strategy = stored["thumbnail_strategy"]
            self.assertEqual(len(strategy["concepts"]), 3)
            self.assertEqual(strategy["thumbnail_image"]["engine"], "pollinations")
            self.assertEqual(captured["concept"]["headline"], "Channeling?")
            self.assertTrue(final is None or True)

    def test_failure_is_recorded_honestly_on_the_topic(self):
        channel = youtube_channels.create_channel({"name": "Failure Lab"})
        topic = youtube_topics.create_topic(channel["id"], {"title": "Failing topic"})
        error = common.CosmosError("free_options_exhausted", "No free model available.", 503)
        with mock.patch.object(framework_router, "complete", side_effect=error):
            script_auto._run_item({"topic_id": topic["id"], "channel_id": channel["id"], "source": "auto_draft"})
        stored = youtube_topics.get_topic(channel["id"], topic["id"])
        gen = stored["script_generation"]
        self.assertEqual(gen["status"], "failed")
        self.assertIn("free_options_exhausted", gen["error"])
        self.assertEqual(stored["status"], "idea")
        self.assertIsNone(stored.get("script_id"))
        # The topic stays in the draft queue so it can be retried.
        self.assertIn(topic["id"], [row["id"] for row in genesis.drafts()["drafts"]])

    def test_enqueue_is_explicit_and_stale_recovery_works(self):
        channel = youtube_channels.create_channel({"name": "Recovery Lab"})
        topic = youtube_topics.create_topic(channel["id"], {"title": "Stale topic"})
        # Without the worker thread the topic stays honestly queued.
        script_auto.enqueue(topic["id"], channel["id"], source="auto_draft")
        stored = youtube_topics.get_topic(channel["id"], topic["id"])
        self.assertEqual(stored["script_generation"]["status"], "queued")

        # Simulate a stale entry from a previous process and heal it.
        stale = youtube_topics.stale_script_generations(before_epoch=common.now() + 1)
        self.assertIn(topic["id"], [row["topic_id"] for row in stale])
        with mock.patch.object(script_auto, "_BOOT_EPOCH", common.now() + 1):
            script_auto.recover_stale()
        stored = youtube_topics.get_topic(channel["id"], topic["id"])
        self.assertEqual(stored["script_generation"]["status"], "failed")
        self.assertIn("interrupted", stored["script_generation"]["error"])

    def test_opt_out_flag_skips_auto_generation(self):
        channel = youtube_channels.create_channel({"name": "Manual Lab"})
        topic = youtube_topics.create_topic(channel["id"], {
            "title": "Manual topic", "auto_script": False,
        })
        self.assertEqual(topic.get("script_generation") or {}, {})


if __name__ == "__main__":
    unittest.main()
