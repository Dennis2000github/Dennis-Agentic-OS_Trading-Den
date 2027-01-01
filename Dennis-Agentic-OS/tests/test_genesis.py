"""Unit tests for the GENESIS production workflow.

Run:  python3 -m unittest tests.test_genesis

Covers the production gates, provenance, the real FFmpeg render adapter
(when ffmpeg is installed), quality review, approval gates and the
publishing flow with mocked HTTP. No provider credits are spent and no
real upload happens: the Google endpoints are mocked, and the render
adapter uses locally generated fixture clips.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import ads_backlog  # noqa: E402
from backend import cosmos_common as common  # noqa: E402
from backend import genesis  # noqa: E402
from backend import genesis_api  # noqa: E402
from backend import genesis_publish as publish  # noqa: E402
from backend import genesis_render as render  # noqa: E402
from backend import genesis_store as store  # noqa: E402
from backend import cosmos_api  # noqa: E402
from backend import studio_llm  # noqa: E402
from backend import studio_media  # noqa: E402
from backend import studio_workspaces  # noqa: E402
from backend import youtube_channels  # noqa: E402
from backend import youtube_common  # noqa: E402
from backend import youtube_research  # noqa: E402
from backend import youtube_script_projects  # noqa: E402
from backend import youtube_scripts  # noqa: E402
from backend import youtube_topics  # noqa: E402


class GenesisTestBase(unittest.TestCase):
    """Every store path is redirected into a throwaway directory."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.patches = [
            mock.patch.object(common, "ADS_BACKLOG_FILE", os.path.join(self.dir, "ads-backlog.json")),
            mock.patch.object(studio_media, "MEDIA_DIR", os.path.join(self.dir, "media")),
            mock.patch.object(studio_media, "INDEX_FILE", os.path.join(self.dir, "media.json")),
            mock.patch.object(store, "GENESIS_DIR", os.path.join(self.dir, "genesis")),
            mock.patch.object(store, "PROJECTS_FILE", os.path.join(self.dir, "genesis", "projects.json")),
            mock.patch.object(store, "RENDERS_FILE", os.path.join(self.dir, "genesis", "renders.json")),
            mock.patch.object(store, "PUBLICATIONS_FILE", os.path.join(self.dir, "genesis", "publications.json")),
            mock.patch.object(store, "TOKENS_FILE", os.path.join(self.dir, "genesis", "oauth-tokens.json")),
            mock.patch.object(store, "TMP_DIR", os.path.join(self.dir, "genesis", "tmp")),
            mock.patch.object(studio_workspaces, "WORKSPACES_FILE", os.path.join(self.dir, "studio", "workspaces.json")),
            mock.patch.object(studio_workspaces, "WORKSPACES_DIR", os.path.join(self.dir, "studio", "workspaces")),
            mock.patch.object(youtube_common, "YOUTUBE_DIR", os.path.join(self.dir, "studio", "youtube")),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()
        self.tmp.cleanup()

    # ------------------------------------------------------------------
    def _approved_product(self, name="Floral midi dress"):
        product = ads_backlog.create_product({
            "name": name,
            "merchant": "Shopee",
            "description": "A floral dress.",
            "category": "Dresses",
        })
        ads_backlog.set_status(product["id"], "approved")
        return ads_backlog.get_product(product["id"])

    def _approved_studio_project(self, workspace="youtube", **extra):
        payload = {
            "title": "Approved %s project" % workspace,
            "description": "A Studio project ready for production.",
            "status": "approved",
            "stage": "assets",
        }
        payload.update(extra)
        return studio_workspaces.create_project(workspace, payload)

    def _clip_media(self, duration=1.0, with_audio=True):
        """Generate a real tiny video clip with the installed ffmpeg."""
        engine = render.availability()
        if not engine["available"]:
            self.skipTest("ffmpeg/ffprobe is not installed")
        path = os.path.join(self.dir, "clip-%s.mp4" % common.new_id(""))
        audio = ["-f", "lavfi", "-i", "sine=frequency=440:duration=%.1f" % duration] if with_audio else []
        cmd = [engine["ffmpeg"], "-hide_banner", "-y",
               "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=%.1f" % duration]
        cmd += audio
        cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
        if with_audio:
            cmd += ["-c:a", "aac", "-shortest"]
        cmd.append(path)
        subprocess.run(cmd, check=True, capture_output=True)
        with open(path, "rb") as handle:
            return studio_media.add_bytes(handle.read(), "video/mp4", kind="video",
                                          filename=os.path.basename(path), meta={"role": "input"})

    def _project_with_media(self, with_audio=True):
        product = self._approved_product()
        media = self._clip_media(with_audio=with_audio)
        payload = {
            "source_kind": "ads_product",
            "source_id": product["id"],
            "title": "Genesis Test Production",
            "scenes": [{"title": "Scene 1", "media_id": media["id"]}],
            "settings": {"aspect_ratio": "16:9", "target_platforms": ["meta_ads"]},
            "publishing_metadata": {
                "title": "Genesis Test Ad",
                "description": "A test ad.",
                "sponsored": True,
                "disclosure": "Includes an affiliate link.",
            },
        }
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, payload)
        assert status == 201, body
        return body["project"], media, product


class IntakeTests(GenesisTestBase):
    def test_approved_product_enters_production_and_advances_lifecycle(self):
        project, _, product = self._project_with_media()
        self.assertTrue(project["id"].startswith("gp_"))
        self.assertEqual(project["status"], "in_production")
        self.assertEqual(ads_backlog.get_product(product["id"])["status"], "in_production")

    def test_provenance_links_back_to_the_source_record(self):
        project, _, product = self._project_with_media()
        provenance = project["provenance"]
        self.assertEqual(provenance["backlog_kind"], "ads_product")
        self.assertEqual(provenance["backlog_item_id"], product["id"])
        self.assertEqual(provenance["product_id"], product["id"])
        self.assertEqual(provenance["division"], "ads")
        source = project["source"]
        self.assertEqual(source["status_at_intake"], "approved")

    def test_draft_product_cannot_bypass_the_production_gate(self):
        product = ads_backlog.create_product({"name": "Draft only", "merchant": "X"})
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "ads_product", "source_id": product["id"],
        })
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "not_eligible")

    def test_archived_product_cannot_enter_production(self):
        product = self._approved_product()
        ads_backlog.set_status(product["id"], "archived")
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "ads_product", "source_id": product["id"],
        })
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "not_eligible")

    def test_duplicate_active_project_is_blocked(self):
        project, _, _ = self._project_with_media()
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "ads_product", "source_id": project["source"]["id"],
        })
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "duplicate_project")

    def test_unknown_source_kind_rejected(self):
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "tiktok_video", "source_id": "x",
        })
        self.assertEqual(status, 400)

    def test_approved_studio_projects_enter_production(self):
        youtube = self._approved_studio_project(
            "youtube", channel_id="ytch_test", topic_id="ytt_1",
        )
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "youtube_project", "source_id": youtube["id"],
        })
        self.assertEqual(status, 201, body)
        production = body["project"]
        self.assertEqual(production["division"], "youtube")
        self.assertEqual(production["source"]["kind"], "youtube_project")
        self.assertEqual(production["source"]["channel_id"], "ytch_test")
        self.assertEqual(
            studio_workspaces.get_project("youtube", youtube["id"])["status"], "in_progress"
        )

        ads = self._approved_studio_project("ads")
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "ads_project", "source_id": ads["id"],
        })
        self.assertEqual(status, 201, body)
        self.assertEqual(body["project"]["division"], "ads")

    def test_unapproved_studio_project_is_rejected(self):
        project = studio_workspaces.create_project("youtube", {
            "title": "Not approved yet", "status": "review",
        })
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "youtube_project", "source_id": project["id"],
        })
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "not_eligible")

    def test_project_and_its_production_cannot_duplicate(self):
        project = self._approved_studio_project("ads")
        status, _ = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "ads_project", "source_id": project["id"],
        })
        self.assertEqual(status, 201)
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "ads_project", "source_id": project["id"],
        })
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "duplicate_project")


def _router_mod():
    from backend import framework_router

    return framework_router


def _projects_mod():
    from backend import youtube_script_projects

    return youtube_script_projects


class YoutubeTopicSnapshotTests(GenesisTestBase):
    def test_topic_snapshot_captures_tts_selection_alongside_voice(self):
        topic = {
            "id": "topic_1",
            "status": genesis.YOUTUBE_ELIGIBLE_STATUS,
            "script_id": "script_1",
            "style_skill_id": "video-zack-d-3d-explainer",
        }
        channel = {
            "id": "chan_1",
            "name": "Snapshot Lab",
            "default_voice": "en-US-TestVoiceNeural",
            "publishing": {},
        }
        tts = {"provider": "edge", "model_id": "edge-neural",
               "voice_id": "en-US-TestVoiceNeural"}
        with mock.patch.object(youtube_topics, "get_topic", return_value=topic), \
             mock.patch.object(youtube_scripts, "get_script", return_value={}), \
             mock.patch.object(youtube_channels, "get_channel",
                               return_value=channel), \
             mock.patch("backend.youtube_production.voiceover_snapshot",
                        return_value=tts) as snapshot_call:
            source = genesis._source_youtube_topic("topic_1", "chan_1")
        snapshot = source["source"]["config_snapshot"]
        self.assertEqual(snapshot["voice"], "en-US-TestVoiceNeural")
        self.assertEqual(snapshot["tts"], tts)
        snapshot_call.assert_called_once_with(
            studio="youtube", fallback_voice="en-US-TestVoiceNeural")


class DraftedVideoTests(GenesisTestBase):
    """Drafted YouTube topics stay visible in GENESIS without bypassing intake."""

    CRITERIA = {
        key: {"score": 5} for key in (
            "rpm_potential", "proven_demand", "geographic_audience",
            "content_sustainability", "content_gap",
        )
    }

    def _channel(self, name="Coffee Niche Lab", niche="Home coffee brewing"):
        return youtube_channels.create_channel({
            "name": name,
            "content_niche": niche,
            "target_audience": "Home baristas",
        })

    def _validate_and_approve(self, channel_id, title):
        validation = youtube_research.create_validation(
            channel_id, {"subject": title, "criteria": self.CRITERIA}
        )
        topic = youtube_topics.create_topic(
            channel_id, {"title": title, "validation_id": validation["id"]}
        )
        return youtube_topics.set_status(channel_id, topic["id"], "approved")

    def test_idea_topic_is_a_draft_but_blocked_from_production(self):
        channel = self._channel()
        topic = youtube_topics.create_topic(channel["id"], {
            "title": "Espresso dial-in basics",
            "angle": "Why sour and bitter shots happen",
            "pillar": "Brewing",
            "audience_question": "How do I dial in espresso?",
        })

        result = genesis.drafts()
        ids = [row["id"] for row in result["drafts"]]
        self.assertIn(topic["id"], ids)
        row = [item for item in result["drafts"] if item["id"] == topic["id"]][0]
        self.assertEqual(row["division"], "youtube")
        self.assertEqual(row["source_kind"], "youtube_topic")
        self.assertEqual(row["status"], "idea")
        self.assertEqual(row["origin"], "YouTube Topic Backlog")
        self.assertEqual(row["channel_id"], channel["id"])
        self.assertEqual(row["channel_name"], "Coffee Niche Lab")
        self.assertEqual(row["channel_niche"], "Home coffee brewing")
        self.assertIn("Coffee Niche Lab", row["destination"])
        self.assertIn("script", row["next_step"].lower())
        self.assertIsNone(row["script_id"])

        # Not in the eligible queue, and the production intake gate still holds.
        queue = genesis.queue()
        self.assertNotIn(topic["id"], [item["source_id"] for item in queue["queue"]])
        self.assertIn(topic["id"], [item["id"] for item in queue["drafts"]])
        self.assertEqual(queue["draft_total"], len(queue["drafts"]))

        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "youtube_topic",
            "source_id": topic["id"],
            "channel_id": channel["id"],
        })
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "not_eligible")

    def test_drafts_follow_the_active_editorial_profile(self):
        """Profile-switch synchronization: GENESIS drafts follow the profile."""
        coffee = self._channel("Coffee Niche Lab", "Home coffee brewing")
        tax = self._channel("Tax Niche Lab", "Small business tax")
        from backend import cosmos_config

        cosmos_config.set_active_channel(coffee["id"])
        coffee_topic = youtube_topics.create_topic(coffee["id"], {"title": "Pour-over water temperature"})
        tax_topic = youtube_topics.create_topic(tax["id"], {"title": "Quarterly tax checklist"})

        # The active profile's topic is visible; the other profile's is not.
        ids = {row["id"] for row in genesis.drafts()["drafts"]}
        self.assertIn(coffee_topic["id"], ids)
        self.assertNotIn(tax_topic["id"], ids)

        # Switching the profile switches the visible topic set.
        cosmos_config.set_active_channel(tax["id"])
        ids = {row["id"] for row in genesis.drafts()["drafts"]}
        self.assertIn(tax_topic["id"], ids)
        self.assertNotIn(coffee_topic["id"], ids)

        self.assertEqual(genesis.drafts(division="ads")["drafts"], [])
        self.assertEqual(
            [row["id"] for row in genesis.drafts(query="quarterly")["drafts"]],
            [tax_topic["id"]],
        )

    def test_approved_topic_stays_draft_until_scripted_then_enters_queue(self):
        channel = self._channel()
        approved = self._validate_and_approve(channel["id"], "Grinder burr alignment")
        draft = [row for row in genesis.drafts()["drafts"] if row["id"] == approved["id"]][0]
        self.assertEqual(draft["status"], "approved")
        self.assertIsNone(draft["script_id"])
        self.assertNotIn(approved["id"], [row["source_id"] for row in genesis.queue()["queue"]])

        script = youtube_scripts.create_script(channel["id"], {
            "topic_id": approved["id"],
            "title": "Grinder burr alignment script",
        })
        topic = youtube_topics.get_topic(channel["id"], approved["id"])
        self.assertEqual(topic["status"], "scripted")
        self.assertNotIn(approved["id"], [row["id"] for row in genesis.drafts()["drafts"]])
        queue_ids = [row["source_id"] for row in genesis.queue()["queue"]]
        self.assertIn(approved["id"], queue_ids)

        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "youtube_topic",
            "source_id": approved["id"],
            "channel_id": channel["id"],
        })
        self.assertEqual(status, 201, body)
        self.assertEqual(body["project"]["provenance"]["script_id"], script["id"])

    def test_drafts_exclude_rejected_and_active_production_topics(self):
        channel = self._channel()
        rejected = youtube_topics.create_topic(channel["id"], {"title": "Rejected topic"})
        youtube_topics.set_status(channel["id"], rejected["id"], "rejected", "Off niche")
        in_production = youtube_topics.create_topic(channel["id"], {"title": "Already producing"})
        store.insert_project({
            "id": "gp_active_draft_guard",
            "division": "youtube",
            "title": "Already producing",
            "status": "in_production",
            "source": {"kind": "youtube_topic", "id": in_production["id"]},
            "provenance": {},
            "history": [],
        })
        deleted = youtube_topics.create_topic(channel["id"], {"title": "Deleted topic"})
        youtube_topics.delete_topic(channel["id"], deleted["id"])

        ids = {row["id"] for row in genesis.drafts()["drafts"]}
        self.assertNotIn(rejected["id"], ids)
        self.assertNotIn(in_production["id"], ids)
        self.assertNotIn(deleted["id"], ids)

    def test_api_overview_queue_and_drafts_endpoint_expose_drafts(self):
        channel = self._channel()
        topic = youtube_topics.create_topic(channel["id"], {"title": "Milk steaming science"})

        status, body = genesis_api.handle("GET", "/api/cosmos/genesis/drafts", {}, {})
        self.assertEqual(status, 200)
        self.assertIn(topic["id"], [row["id"] for row in body["drafts"]])
        self.assertEqual(body["total"], len(body["drafts"]))

        status, body = genesis_api.handle("GET", "/api/cosmos/genesis/overview", {}, {})
        self.assertEqual(status, 200)
        self.assertIn(topic["id"], [row["id"] for row in body["drafts"]])
        self.assertEqual(body["counts"]["drafted_videos"], len(body["drafts"]))

        status, body = genesis_api.handle("GET", "/api/cosmos/genesis/queue", {"division": ["youtube"]}, {})
        self.assertEqual(status, 200)
        self.assertIn(topic["id"], [row["id"] for row in body["drafts"]])
        self.assertEqual(body["draft_total"], len(body["drafts"]))
        self.assertNotIn(topic["id"], [row["source_id"] for row in body["queue"]])

        status, body = genesis_api.handle("GET", "/api/cosmos/genesis/queue", {"division": ["ads"]}, {})
        self.assertEqual(status, 200)
        self.assertEqual(body["drafts"], [])

    # ------------------------------------------------------------------
    # Drafted-topic script projects + refine/remove actions
    # ------------------------------------------------------------------
    def _concept(self, index):
        return {
            "headline": "Channeling? %d" % index,
            "main_image_idea": "A cross-section of a portafilter basket showing water channeling through the coffee puck.",
            "background": "Dark espresso bar counter with warm rim light and a shallow depth of field.",
            "attention_strategy": "Shows the hidden flaw inside the puck, creating a curiosity gap about why shots pull fast.",
            "image_prompt": "16:9 landscape photo-real illustration of a portafilter cross-section, water channels in the coffee puck highlighted, warm rim light, dark background, clear space for a short headline.",
            "rationale": "Directly visualizes the invisible cause behind the topic and matches the home-barista audience.",
            "score": {
                "instant_comprehension": 22,
                "curiosity": 21,
                "hierarchy_readability": 17,
                "differentiation": 12,
                "title_alignment": 14,
                "weaknesses": "Needs strong contrast between water channels and coffee puck.",
            },
        }

    def _llm_json(self, *, title="Espresso channeling fixes", concepts=3):
        payload = {
            "title": title,
            "alt_titles": ["Why your espresso shots run fast"],
            "thumbnail_concept": "Portafilter cross-section showing channeling",
            "thumbnail_text": "Channeling?",
            "hook": "Your shot pulls fast because of one small flaw in the puck.",
            "sections": [
                {
                    "heading": "The hidden flaw",
                    "narration": "Water always finds the path of least resistance through the coffee puck.",
                    "on_screen_text": ["Channeling"],
                    "animation_notes": "Cutaway of the portafilter basket.",
                    "sound_design": "Low espresso machine hum.",
                }
            ],
            "fact_check_claims": [
                {"claim": "Water follows the path of least resistance through a coffee puck.", "source_label": "Espresso fundamentals"},
            ],
            "citations": [
                {"label": "Espresso fundamentals", "url": "https://example.com/espresso", "note": "Reference"},
            ],
            "description": "A practical guide to fixing espresso channeling.",
            "chapters": "0:00 Intro",
            "thumbnail_notes": "No competitor thumbnails were supplied.",
        }
        if concepts is not None:
            payload["thumbnail_concepts"] = [self._concept(i) for i in range(concepts)]
        return json.dumps(payload)

    def test_script_providers_catalog_is_exposed(self):
        status, body = genesis_api.handle("GET", "/api/cosmos/genesis/script-providers", {}, {})
        self.assertEqual(status, 200)
        providers = {row["id"]: row for row in body["providers"]}
        # The pinned paid providers (ChatGPT/Claude/Grok) were replaced: the
        # single provider is SCRIBE on the free-first framework router.
        self.assertEqual(set(providers), {"scribe"})
        self.assertEqual(providers["scribe"]["kind"], "workflow")
        self.assertEqual(providers["scribe"]["label"], "SCRIBE — Free-first auto")
        self.assertTrue(providers["scribe"]["description"])

        status, body = genesis_api.handle("GET", "/api/cosmos/genesis/overview", {}, {})
        self.assertEqual(status, 200)
        self.assertEqual({row["id"] for row in body["script_providers"]}, {"scribe"})

    def _router_fake(self, model="gemini-3.5-flash-lite", thumbnail_image=None):
        """framework_router.complete replacement for the SCRIBE free-first flow."""
        from backend import scribe as scribe_service

        def complete(task, **kwargs):
            if task == "scribe.thumbnail_concepts":
                payload = {
                    "thumbnail_concepts": [self._concept(i) for i in range(3)],
                    "thumbnail_notes": "No competitor thumbnails were supplied.",
                }
                return {
                    "content": json.dumps(payload),
                    "model": model, "agent_id": "gemini-api",
                    "provider": "google", "billing": "free_tier",
                    "usage": {"total_tokens": 9},
                }
            stage_id = task.split("scribe.", 1)[1]
            stage_def = scribe_service.STAGE_BY_ID[stage_id]
            sections = "\n".join(
                "## %s\n\n%s" % (section, "Grounded detail sentence. " * 26)
                for section in stage_def["required_sections"]
            )
            if stage_id == "fact_check":
                sections += "\n\n| Claim | Status |\n| --- | --- |\n| Example claim | UNVERIFIED |\n"
            return {
                "content": "# %s\n\n%s" % (stage_def["label"], sections),
                "model": model, "agent_id": "gemini-api",
                "provider": "google", "billing": "free_tier",
                "usage": {"total_tokens": 5},
            }

        return complete

    def test_draft_script_project_links_script_project_topic_and_thumbnail_strategy(self):
        from backend import framework_router
        from backend import youtube_script_projects as projects

        with mock.patch.object(framework_router, "complete",
                               side_effect=self._router_fake()) as router_complete, \
                mock.patch.object(projects, "_generate_thumbnail_image", return_value={
                    "image_status": "generated", "image_asset_id": "med_test",
                    "image_url": "/api/studio/media/med_test", "image_engine": "pollinations",
                }):
            channel = self._channel(name="Coffee Lab Free", niche="Home coffee brewing")
            topic = youtube_topics.create_topic(channel["id"], {
                "title": "Why espresso channeling ruins your shot free",
                "angle": "Diagnose channeling with a bottomless portafilter.",
                "audience_question": "Why does my espresso pull fast and taste sour?",
                "pillar": "Espresso",
                "priority": "P1",
                "auto_script": False,  # generation runs explicitly below
            })
            status, body = genesis_api.handle(
                "POST",
                "/api/cosmos/genesis/drafts/%s/script" % topic["id"],
                {},
                {"provider": "scribe", "channel_id": channel["id"]},
            )
        self.assertEqual(status, 201, body)
        self.assertTrue(body["ok"])
        self.assertEqual(body["provider"]["id"], "scribe")
        self.assertTrue(router_complete.called)
        tasks = {call.kwargs.get("task") for call in router_complete.call_args_list}
        self.assertIn("scribe.thumbnail_concepts", tasks)
        self.assertIn("scribe.final_validation", tasks)

        script = body["script"]
        project = body["project"]
        strategy = body["thumbnail_strategy"]
        self.assertEqual(strategy["skill"], "youtube-thumbnail-strategist")
        self.assertEqual(len(strategy["concepts"]), 3)
        # The top concept was rendered as a real image via the free engine.
        top_image = strategy["thumbnail_image"]
        self.assertEqual(top_image["status"], "generated")
        self.assertEqual(top_image["engine"], "pollinations")
        self.assertEqual(top_image["media_id"], "med_test")
        rendered = [c for c in strategy["concepts"] if c.get("image_status") == "generated"]
        self.assertEqual(len(rendered), 1)
        self.assertEqual(rendered[0]["image_asset_id"], "med_test")
        self.assertEqual(strategy["competitive_analysis"], "unavailable")

        self.assertEqual(script["topic_id"], topic["id"])
        self.assertEqual(script["project_id"], project["id"])
        self.assertEqual(script["generation"]["provider"], "scribe")
        self.assertEqual(script["generation"]["workflow"], "scribe_16_stage_free_first")
        self.assertEqual(script["generation"]["model"], "gemini-3.5-flash-lite")
        # Sections come from the formatted-script artifact's ## headings.
        self.assertGreaterEqual(len(script["sections"]), 1)

        stored_script = youtube_scripts.get_script(channel["id"], script["id"])
        self.assertEqual(stored_script["thumbnail_strategy"]["concepts"][0]["headline"], "Channeling? 0")
        stored_topic = youtube_topics.get_topic(channel["id"], topic["id"])
        self.assertEqual(stored_topic["status"], "scripted")
        self.assertEqual(stored_topic["script_id"], script["id"])
        self.assertEqual(stored_topic["project_id"], project["id"])
        self.assertEqual(len(stored_topic["thumbnail_strategy"]["concepts"]), 3)

        stored_project = studio_workspaces.get_project("youtube", project["id"])
        self.assertEqual(stored_project["topic_id"], topic["id"])
        self.assertEqual(stored_project["channel_id"], channel["id"])
        self.assertEqual(stored_project["stage"], "script")
        metadata = stored_project["metadata"]
        self.assertEqual(metadata["provider"]["id"], "scribe")
        self.assertEqual(metadata["script"]["id"], script["id"])
        self.assertEqual(len(metadata["thumbnail_strategy"]["concepts"]), 3)

        self.assertNotIn(topic["id"], [row["id"] for row in genesis.drafts()["drafts"]])
        queue_row = [
            row for row in genesis.queue()["queue"]
            if row["source_id"] == topic["id"]
        ][0]
        self.assertEqual(queue_row["assets"]["script_id"], script["id"])
        self.assertEqual(queue_row["assets"]["thumbnail_concepts"], 3)

        status, started = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "youtube_topic",
            "source_id": topic["id"],
            "channel_id": channel["id"],
        })
        self.assertEqual(status, 201, started)
        self.assertEqual(started["project"]["provenance"]["script_id"], script["id"])

    def test_draft_script_project_reuses_existing_studio_project(self):
        channel = self._channel()
        topic = youtube_topics.create_topic(channel["id"], {"title": "Reuse my project"})
        existing = studio_workspaces.create_project("youtube", {
            "title": "Reuse my project",
            "description": "Existing project",
            "status": "draft",
            "stage": "research",
            "channel_id": channel["id"],
            "topic_id": topic["id"],
        })
        items = youtube_topics._load_topics()
        for item in items:
            if item["id"] == topic["id"]:
                item["project_id"] = existing["id"]
        youtube_topics._save_topics(items)
        with mock.patch.object(_router_mod(), "complete", side_effect=self._router_fake()), \
                mock.patch.object(_projects_mod(), "_generate_thumbnail_image", return_value={
                    "image_status": "concept_only", "image_error": "offline",
                }):
            status, body = genesis_api.handle(
                "POST", "/api/cosmos/genesis/drafts/%s/script" % topic["id"], {},
                {"provider": "scribe", "channel_id": channel["id"]},
            )
        self.assertEqual(status, 201, body)
        self.assertEqual(body["project"]["id"], existing["id"])
        projects = studio_workspaces.list_projects("youtube")["projects"]
        self.assertEqual(len(projects), 1)
        self.assertEqual(projects[0]["stage"], "script")
        self.assertEqual(projects[0]["status"], "in_progress")
        self.assertEqual(projects[0]["metadata"]["script"]["id"], body["script"]["id"])

    def test_draft_script_project_invalid_script_restores_reused_project(self):
        channel = self._channel()
        topic = youtube_topics.create_topic(channel["id"], {"title": "Bad script body"})
        existing = studio_workspaces.create_project("youtube", {
            "title": "Bad script body",
            "description": "Existing project",
            "status": "draft",
            "stage": "research",
            "channel_id": channel["id"],
            "topic_id": topic["id"],
        })
        items = youtube_topics._load_topics()
        for item in items:
            if item["id"] == topic["id"]:
                item["project_id"] = existing["id"]
        youtube_topics._save_topics(items)
        payload = json.loads(self._llm_json())
        payload["sections"] = []
        with mock.patch.object(_router_mod(), "complete", side_effect=self._router_fake()), \
                mock.patch.object(_projects_mod(), "_generate_thumbnail_image", return_value={
                    "image_status": "concept_only", "image_error": "offline",
                }), \
                mock.patch.object(_projects_mod().scripts, "generation_payload",
                                  side_effect=_projects_mod().scripts.ScriptError(
                                      "invalid_script", "sections must be a non-empty list.")):
            status, body = genesis_api.handle(
                "POST", "/api/cosmos/genesis/drafts/%s/script" % topic["id"], {},
                {"provider": "scribe", "channel_id": channel["id"]},
            )
        self.assertEqual(status, 400, body)
        self.assertEqual(body["code"], "invalid_script")
        self.assertEqual(youtube_scripts.list_scripts(channel["id"])["scripts"], [])
        restored = studio_workspaces.get_project("youtube", existing["id"])
        self.assertEqual(restored["status"], "draft")
        self.assertEqual(restored["stage"], "research")
        self.assertEqual(restored["metadata"], {})
        stored = youtube_topics.get_topic(channel["id"], topic["id"])
        self.assertEqual(stored["status"], "idea")
        self.assertIsNone(stored.get("script_id"))

    def test_draft_script_project_malformed_thumbnail_response_saves_nothing(self):
        channel = self._channel()
        topic = youtube_topics.create_topic(channel["id"], {"title": "Missing concepts"})
        for concepts in (1, None):
            payload = {
                "thumbnail_concepts": [self._concept(i) for i in range(concepts)] if concepts else None,
                "thumbnail_notes": "No competitor thumbnails were supplied.",
            }
            with mock.patch.object(_router_mod(), "complete", side_effect=self._router_fake()), \
                    mock.patch.object(_projects_mod(), "_scribe_thumbnail_concepts",
                                      return_value=(payload, {"content": "x", "model": "m", "usage": {}})), \
                    mock.patch.object(_projects_mod(), "_generate_thumbnail_image", return_value={
                        "image_status": "concept_only", "image_error": "offline",
                    }):
                status, body = genesis_api.handle(
                    "POST", "/api/cosmos/genesis/drafts/%s/script" % topic["id"], {},
                    {"provider": "scribe", "channel_id": channel["id"]},
                )
            self.assertEqual(status, 400, body)
            self.assertEqual(body["code"], "generation_format")
        self.assertEqual(youtube_scripts.list_scripts(channel["id"])["scripts"], [])
        self.assertEqual(studio_workspaces.list_projects("youtube")["projects"], [])
        stored = youtube_topics.get_topic(channel["id"], topic["id"])
        self.assertEqual(stored["status"], "idea")
        self.assertIsNone(stored.get("script_id"))
        self.assertIsNone(stored.get("project_id"))
        self.assertIsNone(stored.get("thumbnail_strategy"))

    def test_draft_script_project_provider_failure_is_honest_and_atomic(self):
        channel = self._channel()
        topic = youtube_topics.create_topic(channel["id"], {"title": "Provider down"})
        failure = studio_llm.LLMError(
            "llm_unavailable", "OpenCode CLI is not available on this machine.", 503
        )
        with mock.patch.object(_router_mod(), "complete", side_effect=failure):
            status, body = genesis_api.handle(
                "POST", "/api/cosmos/genesis/drafts/%s/script" % topic["id"], {},
                {"provider": "scribe", "channel_id": channel["id"]},
            )
        self.assertEqual(status, 503)
        self.assertEqual(body["code"], "llm_unavailable")
        self.assertIn("not available", body["error"])
        self.assertEqual(youtube_scripts.list_scripts(channel["id"])["scripts"], [])
        self.assertEqual(studio_workspaces.list_projects("youtube")["projects"], [])
        stored = youtube_topics.get_topic(channel["id"], topic["id"])
        self.assertEqual(stored["status"], "idea")
        self.assertIsNone(stored.get("script_id"))

    def test_draft_script_project_validates_provider_and_model(self):
        channel = self._channel()
        topic = youtube_topics.create_topic(channel["id"], {"title": "Validation test"})
        with mock.patch.object(_router_mod(), "complete") as complete:
            status, body = genesis_api.handle(
                "POST", "/api/cosmos/genesis/drafts/%s/script" % topic["id"], {},
                {"provider": "gemini", "channel_id": channel["id"]},
            )
            self.assertEqual(status, 400)
            self.assertEqual(body["code"], "invalid_provider")
            complete.assert_not_called()

    def test_draft_script_project_rejects_duplicate_scripted_and_rejected(self):
        channel = self._channel()
        topic = youtube_topics.create_topic(channel["id"], {"title": "Already scripted"})
        with mock.patch.object(_router_mod(), "complete", side_effect=self._router_fake()), \
                mock.patch.object(_projects_mod(), "_generate_thumbnail_image", return_value={
                    "image_status": "concept_only", "image_error": "offline",
                }):
            status, _ = genesis_api.handle(
                "POST", "/api/cosmos/genesis/drafts/%s/script" % topic["id"], {},
                {"provider": "scribe", "channel_id": channel["id"]},
            )
            self.assertEqual(status, 201)
            status, body = genesis_api.handle(
                "POST", "/api/cosmos/genesis/drafts/%s/script" % topic["id"], {},
                {"provider": "scribe", "channel_id": channel["id"]},
            )
            self.assertEqual(status, 409)
            self.assertEqual(body["code"], "already_scripted")

        rejected = youtube_topics.create_topic(channel["id"], {"title": "Rejected topic"})
        youtube_topics.set_status(channel["id"], rejected["id"], "rejected", "Off niche")
        status, body = genesis_api.handle(
            "POST", "/api/cosmos/genesis/drafts/%s/script" % rejected["id"], {},
            {"provider": "scribe", "channel_id": channel["id"]},
        )
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "invalid_topic_status")

    def test_draft_refine_and_remove_go_through_cosmos_api(self):
        channel = self._channel()
        topic = youtube_topics.create_topic(channel["id"], {"title": "Original title"})

        status, body = cosmos_api.handle(
            "PATCH",
            "/api/cosmos/backlog/youtube/%s" % topic["id"],
            {},
            {
                "channel_id": channel["id"],
                "title": "Refined espresso title",
                "angle": "A tighter, more practical angle.",
                "audience_question": "How do I stop channeling?",
                "pillar": "Espresso",
                "priority": "P1",
                "notes": "Lead with the bottomless portafilter demo.",
            },
        )
        self.assertEqual(status, 200, body)
        refined = body["topic"]
        self.assertEqual(refined["title"], "Refined espresso title")
        self.assertEqual(refined["angle"], "A tighter, more practical angle.")
        self.assertEqual(refined["audience_question"], "How do I stop channeling?")
        self.assertEqual(refined["priority"], "P1")
        self.assertEqual(refined["notes"], "Lead with the bottomless portafilter demo.")
        draft = [row for row in genesis.drafts()["drafts"] if row["id"] == topic["id"]][0]
        self.assertEqual(draft["title"], "Refined espresso title")
        self.assertEqual(draft["notes"], "Lead with the bottomless portafilter demo.")

        status, body = cosmos_api.handle(
            "DELETE",
            "/api/cosmos/backlog/youtube/%s" % topic["id"],
            {"channel_id": [channel["id"]]},
            None,
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(body["deleted"], topic["id"])
        self.assertNotIn(topic["id"], [row["id"] for row in genesis.drafts()["drafts"]])
        status, body = cosmos_api.handle(
            "GET",
            "/api/cosmos/backlog/youtube/%s" % topic["id"],
            {"channel_id": [channel["id"]]},
            None,
        )
        self.assertEqual(status, 404)


class QueueTests(GenesisTestBase):
    def test_queue_lists_only_eligible_records(self):
        approved = self._approved_product()
        ads_backlog.create_product({"name": "Draft only", "merchant": "X"})
        result = genesis.queue()
        ids = [row["source_id"] for row in result["queue"]]
        self.assertIn(approved["id"], ids)
        self.assertNotIn("draft-only", ids)

    def test_queue_includes_studio_projects_with_context(self):
        youtube = self._approved_studio_project("youtube", channel_id="ytch_test")
        ads = self._approved_studio_project("ads")
        result = genesis.queue()
        by_kind = {(row["source_kind"], row["source_id"]): row for row in result["queue"]}
        self.assertIn(("youtube_project", youtube["id"]), by_kind)
        self.assertIn(("ads_project", ads["id"]), by_kind)
        youtube_row = by_kind[("youtube_project", youtube["id"])]
        self.assertEqual(youtube_row["origin"], "YouTube Studio project")
        self.assertIn("ytch_test", youtube_row["destination"])
        ads_row = by_kind[("ads_project", ads["id"])]
        self.assertEqual(ads_row["origin"], "Ads Studio project")

    def test_queue_hides_sources_already_in_active_production(self):
        product = self._approved_product()
        status, _ = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "ads_product", "source_id": product["id"],
        })
        self.assertEqual(status, 201)
        ids = [row["source_id"] for row in genesis.queue()["queue"]]
        self.assertNotIn(product["id"], ids)

        project = self._approved_studio_project("ads", title="Second production")
        status, _ = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "ads_project", "source_id": project["id"],
        })
        self.assertEqual(status, 201)
        queue_ids = [row["source_id"] for row in genesis.queue()["queue"]]
        self.assertNotIn(project["id"], queue_ids)

    def test_active_source_index_and_source_projects_are_cross_store(self):
        project = self._approved_studio_project("ads")
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "ads_project", "source_id": project["id"],
        })
        self.assertEqual(status, 201)
        production = body["project"]
        index = genesis.active_source_index("ads_project")
        self.assertEqual(index[project["id"]]["id"], production["id"])
        projects = genesis.source_projects("ads_project", project["id"])
        self.assertEqual([item["id"] for item in projects], [production["id"]])
        self.assertEqual(projects[0]["provenance"]["studio_project_id"], project["id"])


class CaptionTests(GenesisTestBase):
    SRT = (
        "1\n00:00:00,000 --> 00:00:01,000\nHello there\n\n"
        "2\n00:00:01,200 --> 00:00:02,000\nSecond cue\n"
    )

    def _srt_media(self, text=None):
        return studio_media.add_bytes(
            (text or self.SRT).encode("utf-8"),
            "application/x-subrip",
            filename="captions.srt",
            meta={"role": "input", "title": "captions.srt"},
        )

    def test_caption_text_reads_attached_srt_media(self):
        media = self._srt_media()
        text = render.caption_text({"captions_media_id": media["id"]})
        self.assertIn("Hello there", text)
        self.assertEqual(media["kind"], "file")
        self.assertTrue(media["filename"].endswith(".srt"))

    def test_missing_or_invalid_caption_media_is_a_real_error(self):
        with self.assertRaises(render.RenderError) as ctx:
            render.caption_text({"captions_media_id": "med_missing"})
        self.assertEqual(ctx.exception.code, "captions_missing")

        invalid = studio_media.add_bytes(
            b"not an srt file", "text/plain", filename="captions.txt",
        )
        with self.assertRaises(render.RenderError) as ctx:
            render.caption_text({"captions_media_id": invalid["id"]})
        self.assertEqual(ctx.exception.code, "captions_invalid")

    def test_caption_sync_checks_real_cue_timings(self):
        self.assertEqual(render.caption_sync(self.SRT, 10.0)[0], "pass")
        status, detail = render.caption_sync(self.SRT, 0.5)
        self.assertEqual(status, "warn")
        self.assertIn("late cues", detail)
        self.assertEqual(render.caption_sync("no cues", 10.0)[0], "fail")

    def test_quality_review_includes_caption_sync_when_captions_burn(self):
        project, _, _ = self._project_with_media()
        media = self._srt_media()
        status, body = genesis_api.handle("PATCH", "/api/cosmos/genesis/projects/" + project["id"], {}, {
            "audio": {"captions_media_id": media["id"]},
        })
        self.assertEqual(status, 200, body)
        status, body = genesis_api.handle(
            "POST", "/api/cosmos/genesis/projects/%s/render" % project["id"], {}, {}
        )
        self.assertEqual(status, 201)
        record_id = body["render"]["id"]
        deadline = time.time() + 120
        while time.time() < deadline:
            record = store.get_render(record_id)
            if record["status"] in ("complete", "failed"):
                break
            time.sleep(0.5)
        if record["status"] == "failed" and record.get("error", {}).get("code") == "captions_missing":
            self.skipTest("this ffmpeg build cannot read the captions sidecar")
        self.assertEqual(record["status"], "complete", record.get("error"))
        if not record["captions_burned"]:
            self.skipTest("this ffmpeg build has no subtitles filter")
        status, body = genesis_api.handle(
            "POST", "/api/cosmos/genesis/projects/%s/quality-review" % project["id"], {}, {}
        )
        self.assertEqual(status, 200)
        checks = {check["id"]: check for check in body["review"]["checks"]}
        self.assertIn("caption_sync", checks)
        self.assertEqual(checks["caption_sync"]["status"], "pass")


class RenderTests(GenesisTestBase):
    def test_scene_without_media_fails_validation_precisely(self):
        product = self._approved_product()
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "ads_product",
            "source_id": product["id"],
            "scenes": [{"title": "Empty scene"}],
        })
        self.assertEqual(status, 201)
        project = body["project"]
        with self.assertRaises(render.RenderError) as ctx:
            render.build_manifest(project)
        self.assertEqual(ctx.exception.code, "scene_without_media")

    def test_render_produces_a_real_file_in_the_media_library(self):
        project, _, _ = self._project_with_media()
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects/%s/render" % project["id"], {}, {})
        self.assertEqual(status, 201)
        record = body["render"]
        self.assertEqual(record["status"], "queued")
        deadline = time.time() + 120
        while time.time() < deadline:
            record = store.get_render(record["id"])
            if record["status"] in ("complete", "failed"):
                break
            time.sleep(0.5)
        self.assertEqual(record["status"], "complete", record.get("error"))
        self.assertTrue(record["media_id"])
        media = studio_media.get(record["media_id"])
        self.assertEqual(media["kind"], "video")
        self.assertTrue(record["duration_seconds"] > 0.5)
        # The project links the finished render.
        updated = store.get_project(project["id"])
        self.assertIn(record["id"], updated["render_ids"])
        self.assertEqual(updated["media_id"], record["media_id"])
        self.assertEqual(updated["status"], "quality_review")

    def test_render_without_ffmpeg_reports_unavailable(self):
        project, _, _ = self._project_with_media()
        with mock.patch.object(render, "availability", return_value={
            "engine": "ffmpeg", "available": False, "ffmpeg": None, "ffprobe": None,
            "version": None, "runner": False,
        }):
            status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects/%s/render" % project["id"], {}, {})
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "renderer_unavailable")

    def test_render_failure_is_reported_as_a_failure(self):
        project, _, _ = self._project_with_media()
        # Corrupt the manifest path: point the clip at a missing file.
        broken = studio_media.add_bytes(b"not a video", "video/mp4", kind="video",
                                        filename="broken.mp4", meta={"role": "input"})
        scenes = [{"title": "Broken", "media_id": broken["id"]}]
        genesis_api.handle("PATCH", "/api/cosmos/genesis/projects/" + project["id"], {}, {"scenes": scenes})
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects/%s/render" % project["id"], {}, {})
        self.assertEqual(status, 201)
        record_id = body["render"]["id"]
        deadline = time.time() + 60
        while time.time() < deadline:
            record = store.get_render(record_id)
            if record["status"] in ("complete", "failed"):
                break
            time.sleep(0.5)
        self.assertEqual(record["status"], "failed")
        self.assertTrue(record["error"]["message"], "a failed render must carry the real error")


class QualityReviewTests(GenesisTestBase):
    def test_quality_review_passes_a_good_render_and_blocks_approval_after_failure(self):
        project, _, _ = self._project_with_media()
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects/%s/render" % project["id"], {}, {})
        record_id = body["render"]["id"]
        deadline = time.time() + 120
        while time.time() < deadline:
            record = store.get_render(record_id)
            if record["status"] in ("complete", "failed"):
                break
            time.sleep(0.5)
        self.assertEqual(record["status"], "complete")

        status, body = genesis_api.handle(
            "POST", "/api/cosmos/genesis/projects/%s/quality-review" % project["id"], {}, {})
        self.assertEqual(status, 200)
        review = body["review"]
        self.assertNotEqual(review["verdict"], "fail", review["checks"])
        ids = [check["id"] for check in review["checks"]]
        for expected in ("render_exists", "file_exists", "video_stream", "audio_stream",
                         "resolution", "aspect_ratio", "missing_assets", "disclosure"):
            self.assertIn(expected, ids)
        # The failing review on a broken project cannot be approved.
        empty_project = None
        product = ads_backlog.create_product({"name": "No media", "merchant": "X"})
        ads_backlog.set_status(product["id"], "approved")
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
            "source_kind": "ads_product", "source_id": product["id"],
            "title": "No media production",
        })
        empty_project = body["project"]
        status, body = genesis_api.handle(
            "POST", "/api/cosmos/genesis/projects/%s/quality-review" % empty_project["id"], {}, {})
        self.assertEqual(body["review"]["verdict"], "fail")
        status, body = genesis_api.handle(
            "POST", "/api/cosmos/genesis/projects/%s/approval" % empty_project["id"], {}, {"approved": True})
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "quality_review_required")


class PublishingTests(GenesisTestBase):
    def _approved_project(self):
        project, _, _ = self._project_with_media()
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects/%s/render" % project["id"], {}, {})
        record_id = body["render"]["id"]
        deadline = time.time() + 120
        while time.time() < deadline:
            record = store.get_render(record_id)
            if record["status"] in ("complete", "failed"):
                break
            time.sleep(0.5)
        self.assertEqual(record["status"], "complete")
        genesis_api.handle("POST", "/api/cosmos/genesis/projects/%s/quality-review" % project["id"], {}, {})
        genesis_api.handle("POST", "/api/cosmos/genesis/projects/%s/approval" % project["id"], {}, {"approved": True})
        return project

    def test_publish_without_explicit_approval_flag_is_rejected(self):
        project = self._approved_project()
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects/%s/publish" % project["id"], {}, {
            "destination": "youtube",
        })
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "approval_required")

    def test_publish_before_approval_is_rejected(self):
        project, _, _ = self._project_with_media()
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects/%s/publish" % project["id"], {}, {
            "destination": "youtube", "approved": True,
        })
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "project_not_approved")

    def test_unimplemented_destination_never_publishes(self):
        project = self._approved_project()
        status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects/%s/publish" % project["id"], {}, {
            "destination": "tiktok", "approved": True,
        })
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "destination_unavailable")

    def test_successful_upload_stores_remote_id_and_blocks_duplicates(self):
        project = self._approved_project()
        calls = []

        def fake_http(method, url, headers=None, payload=None, data=None, timeout=30):
            calls.append(method)
            if method == "POST" and "oauth2.googleapis.com/token" in url:
                return 200, {"access_token": "at", "expires_in": 3600}, {}
            if method == "POST" and "upload/youtube/v3/videos" in url:
                return 200, {"id": "zzz"}, {"Location": "https://upload.example/session"}
            if method == "PUT":
                return 200, {"id": "test_video_id", "status": {"privacyStatus": "private"}}, {}
            raise AssertionError("unexpected %s %s" % (method, url))

        tokens = {"access_token": "old", "refresh_token": "rt", "expires_at": time.time() + 9999}
        with mock.patch.object(publish, "_http_json", side_effect=fake_http), \
             mock.patch.object(publish, "_tokens", return_value=tokens):
            status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects/%s/publish" % project["id"], {}, {
                "destination": "youtube", "approved": True,
                "metadata": {"title": "Genesis Test Ad"},
            })
            self.assertEqual(status, 201)
            publication = body["publication"]
            deadline = time.time() + 20
            while time.time() < deadline:
                publication = store.get_publication(publication["id"])
                if publication["status"] in ("succeeded", "failed"):
                    break
                time.sleep(0.25)
            self.assertEqual(publication["status"], "succeeded", publication.get("error"))
            self.assertEqual(publication["remote_id"], "test_video_id")
            self.assertEqual(publication["remote_url"], "https://youtu.be/test_video_id")
            # The project and the source record advanced to published. The
            # worker thread links the confirmation back after the publication
            # record flips, so poll for the final source transition instead of
            # assuming instantaneous ordering.
            deadline = time.time() + 20
            while time.time() < deadline:
                if ads_backlog.get_product(project["source"]["id"])["status"] == "published":
                    break
                time.sleep(0.25)
            self.assertEqual(store.get_project(project["id"])["status"], "published")
            product = ads_backlog.get_product(project["source"]["id"])
            self.assertEqual(product["status"], "published")
            # Duplicate requests are rejected.
            status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects/%s/publish" % project["id"], {}, {
                "destination": "youtube", "approved": True,
            })
            self.assertEqual(status, 409)
            self.assertEqual(body["code"], "already_published")
        self.assertIn("PUT", calls, "the upload must actually PUT the video bytes")

    def test_upload_failure_is_recorded_and_retryable(self):
        project = self._approved_project()

        def fake_http(method, url, headers=None, payload=None, data=None, timeout=30):
            if method == "POST" and "upload/youtube/v3/videos" in url:
                return 403, {"error": {"message": "quotaExceeded"}}, {}
            raise AssertionError("unexpected %s %s" % (method, url))

        tokens = {"access_token": "old", "refresh_token": "rt", "expires_at": time.time() + 9999}
        with mock.patch.object(publish, "_http_json", side_effect=fake_http), \
             mock.patch.object(publish, "_tokens", return_value=tokens):
            status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects/%s/publish" % project["id"], {}, {
                "destination": "youtube", "approved": True,
            })
            publication = body["publication"]
            deadline = time.time() + 20
            while time.time() < deadline:
                publication = store.get_publication(publication["id"])
                if publication["status"] in ("succeeded", "failed"):
                    break
                time.sleep(0.25)
            self.assertEqual(publication["status"], "failed")
            self.assertEqual(publication["error"]["code"], "upload_init_failed")
            # The source record must NOT claim published.
            self.assertEqual(ads_backlog.get_product(project["source"]["id"])["status"], "in_production")

        def fixed_http(method, url, headers=None, payload=None, data=None, timeout=30):
            if method == "POST" and "oauth2.googleapis.com/token" in url:
                return 200, {"access_token": "at", "expires_in": 3600}, {}
            if method == "POST" and "upload/youtube/v3/videos" in url:
                return 200, {"id": "zzz"}, {"Location": "https://upload.example/session"}
            if method == "PUT":
                return 200, {"id": "retried_video_id"}, {}
            raise AssertionError("unexpected %s %s" % (method, url))

        with mock.patch.object(publish, "_http_json", side_effect=fixed_http), \
             mock.patch.object(publish, "_tokens", return_value=tokens):
            status, body = genesis_api.handle(
                "POST", "/api/cosmos/genesis/publications/%s/retry" % publication["id"], {}, {})
            self.assertEqual(status, 200)
            retried = body["publication"]
            deadline = time.time() + 20
            while time.time() < deadline:
                retried = store.get_publication(publication["id"])
                if retried["status"] in ("succeeded", "failed"):
                    break
                time.sleep(0.25)
            self.assertEqual(retried["status"], "succeeded", retried.get("error"))

    def test_scheduled_publication_is_not_published_immediately(self):
        project = self._approved_project()
        future = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 3600))
        tokens = {"access_token": "old", "refresh_token": "rt", "expires_at": time.time() + 9999}
        with mock.patch.object(publish, "_tokens", return_value=tokens):
            status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects/%s/publish" % project["id"], {}, {
                "destination": "youtube", "approved": True, "schedule_at": future,
            })
        self.assertEqual(status, 201)
        self.assertEqual(body["publication"]["status"], "scheduled")
        self.assertTrue(body["publication"]["remote_id"] is None)
        self.assertEqual(ads_backlog.get_product(project["source"]["id"])["status"], "in_production")

    def test_oauth_status_is_honest_without_configuration(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GOOGLE_OAUTH_CLIENT_ID", None)
            os.environ.pop("GOOGLE_OAUTH_CLIENT_SECRET", None)
            with mock.patch.object(publish, "OAUTH_CLIENT_FILE", os.path.join(self.dir, "missing-oauth.json")):
                data = publish.destinations()
        youtube = data["destinations"][0]
        self.assertEqual(youtube["id"], "youtube")
        self.assertFalse(youtube["configured"])
        self.assertFalse(youtube["authorized"])
        self.assertTrue(youtube["reason"])
        tiktok = [d for d in data["destinations"] if d["id"] == "tiktok"][0]
        self.assertFalse(tiktok["available"])

    def test_tokens_are_never_exposed_through_the_api(self):
        data = genesis_api.handle("GET", "/api/cosmos/genesis/publishing/destinations", {}, {})[1]
        raw = str(data)
        self.assertNotIn("access_token", raw)
        self.assertNotIn("refresh_token", raw)


class ApiSurfaceTests(GenesisTestBase):
    def test_overview_reports_real_counts(self):
        project, _, _ = self._project_with_media()
        status, body = genesis_api.handle("GET", "/api/cosmos/genesis/overview", {}, {})
        self.assertEqual(status, 200)
        self.assertEqual(body["counts"]["projects"]["in_production"], 1)
        self.assertTrue(body["engine"])

    def test_project_crud_and_archive(self):
        project, _, _ = self._project_with_media()
        status, body = genesis_api.handle("PATCH", "/api/cosmos/genesis/projects/" + project["id"], {}, {
            "title": "Renamed production",
        })
        self.assertEqual(body["project"]["title"], "Renamed production")
        status, body = genesis_api.handle(
            "POST", "/api/cosmos/genesis/projects/%s/archive" % project["id"], {}, {})
        self.assertEqual(body["project"]["archived"], True)
        status, body = genesis_api.handle("GET", "/api/cosmos/genesis/projects", {}, {})
        self.assertEqual(body["projects"], [])

    def test_awaiting_approval_stays_editable_for_iteration(self):
        project, _, _ = self._project_with_media()
        store.update_project(project["id"], {"status": "awaiting_approval"})
        status, body = genesis_api.handle("PATCH", "/api/cosmos/genesis/projects/" + project["id"], {}, {
            "audio": {"captions_srt": "1\n00:00:00,000 --> 00:00:01,000\nHello\n"},
        })
        self.assertEqual(status, 200)
        self.assertTrue(body["project"]["audio"]["captions_srt"])

    def test_approved_project_locks_edits(self):
        project, _, _ = self._project_with_media()
        store.update_project(project["id"], {"status": "approved"})
        status, body = genesis_api.handle("PATCH", "/api/cosmos/genesis/projects/" + project["id"], {}, {
            "title": "Should fail",
        })
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "project_locked")

    def test_cosmos_dispatch_routes_genesis_subtree(self):
        from backend import cosmos_api
        status, body = cosmos_api.handle("GET", "/api/cosmos/genesis/overview", {}, None)
        self.assertEqual(status, 200)
        self.assertIn("counts", body)

    def test_overview_returns_more_than_twelve_projects_and_publications(self):
        for index in range(14):
            product = ads_backlog.create_product({
                "name": "Overview product %d" % index, "merchant": "Shopee",
            })
            ads_backlog.set_status(product["id"], "approved")
            status, body = genesis_api.handle("POST", "/api/cosmos/genesis/projects", {}, {
                "source_kind": "ads_product", "source_id": product["id"],
                "title": "Overview production %d" % index,
            })
            self.assertEqual(status, 201, body)
        for index in range(13):
            store.insert_publication({
                "id": "gpb_overview_%02d" % index,
                "project_id": "gp_missing",
                "division": "youtube",
                "destination": "youtube",
                "status": "scheduled",
                "metadata": {"title": "Scheduled %d" % index},
                "schedule_at": time.time() + 3600 + index,
                "scheduled_iso": time.strftime(
                    "%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 3600 + index)),
                "created_at": time.time(),
                "created_iso": common.iso(),
                "updated_iso": common.iso(),
            })
        status, body = genesis_api.handle("GET", "/api/cosmos/genesis/overview", {}, {})
        self.assertEqual(status, 200)
        self.assertEqual(len(body["projects"]), 14)
        self.assertEqual(len(body["publications"]), 13)
        self.assertEqual(body["counts"]["publications"]["scheduled"], 13)

    def test_reopen_superseded_project_returns_it_to_production(self):
        project, _, _ = self._project_with_media()
        store.update_project(project["id"], {
            "status": "superseded",
            "quality_review": {"verdict": "pass", "media_id": project["id"]},
            "approval": {"approved": True},
        })
        status, body = genesis_api.handle(
            "POST", "/api/cosmos/genesis/projects/%s/reopen" % project["id"], {}, {})
        self.assertEqual(status, 200, body)
        reopened = body["project"]
        self.assertEqual(reopened["status"], "in_production")
        self.assertEqual(reopened["stage"], "assets")
        self.assertIsNone(reopened["quality_review"])
        self.assertIsNone(reopened["approval"])

        store.update_project(project["id"], {"status": "published"})
        status, body = genesis_api.handle(
            "POST", "/api/cosmos/genesis/projects/%s/reopen" % project["id"], {}, {})
        self.assertEqual(status, 409)
        self.assertEqual(body["code"], "reopen_not_allowed")


if __name__ == "__main__":
    unittest.main()
