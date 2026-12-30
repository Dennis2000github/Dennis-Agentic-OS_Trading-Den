"""Materials + engine-selection tests: the reference video, product images,
character sheet and accessories must actually reach the generation engines,
and Format-mode engine selection must be capability-based (no hardcoded
vendor, no silent text-clip fallback).

Run:  python3 -m unittest tests.test_ads_motion_materials
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import (ads_characters, ads_references,  # noqa: E402
                     ads_recommendations, genesis_render, studio_media,
                     studio_providers)

BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "agent-skill-builder", "bin", "ffmpeg")


class _NoThread:
    def __init__(self, *args, **kwargs):
        pass

    def start(self):
        pass


TIMELINE = [
    {"start": 0.0, "end": 3.0, "action": "Holds the blouse toward the camera",
     "intent": "present product", "product_interaction": True, "confidence": 0.9},
    {"start": 3.0, "end": 6.5, "action": "Spreads the blouse to display it fully",
     "intent": "display full product", "product_interaction": True, "confidence": 0.9},
    {"start": 6.5, "end": 12.0, "action": "Puts on the blouse and turns",
     "intent": "wear transition", "product_interaction": True, "confidence": 0.85},
]


class IsolatedTestCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        tmpdir = self.dir.name
        import backend.ads_motion_dna as mdna
        self.patches = [
            mock.patch.object(ads_references, "REFERENCES_FILE",
                              os.path.join(tmpdir, "ads_references.json")),
            mock.patch.object(ads_references, "_skills_root",
                              lambda: os.path.join(tmpdir, "vault", "Skills")),
            # MOTION DNA must never write reconstruction skills into the real
            # vault during tests.
            mock.patch.object(mdna, "_skills_root",
                              lambda: os.path.join(tmpdir, "vault", "Skills")),
            mock.patch.object(ads_characters, "DATA_DIR", os.path.join(tmpdir, "studio")),
            mock.patch.object(ads_characters, "CHARACTERS_FILE",
                              os.path.join(tmpdir, "studio", "ads_characters.json")),
            mock.patch.object(studio_media, "STUDIO_DIR", os.path.join(tmpdir, "studio")),
            mock.patch.object(studio_media, "MEDIA_DIR", os.path.join(tmpdir, "media")),
            mock.patch.object(studio_media, "INDEX_FILE",
                              os.path.join(tmpdir, "studio", "media.json")),
            mock.patch.object(ads_recommendations, "RECOMMENDATIONS_FILE",
                              os.path.join(tmpdir, "studio", "ads_recommendations.json")),
            mock.patch.object(ads_recommendations.threading, "Thread", _NoThread),
            mock.patch.object(ads_references.threading, "Thread", _NoThread),
        ]
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.dir.cleanup)

    def _add_media(self, name, kind="image"):
        data = b"\x89PNG fake-" + name.encode()
        with open(os.path.join(self.dir.name, name), "wb") as handle:
            handle.write(data)
        return studio_media.add_bytes(data, "image/png", kind=kind, filename=name)

    def _add_media_file(self, path, content_type, kind):
        with open(path, "rb") as handle:
            return studio_media.add_bytes(handle.read(), content_type, kind=kind,
                                          filename=os.path.basename(path))


class MaterializationTests(IsolatedTestCase):
    """Local studio media must become provider URLs through the provider's
    own upload capability — that is how product images, character sheets and
    the reference video reach the generation engine."""

    def test_local_media_uploaded_via_provider(self):
        media = self._add_media("pants.png")
        provider = mock.Mock()
        provider.id = "higgsfield"
        provider.upload.return_value = {"public_url": "https://cdn.example/pants.png"}

        params = genesis_render._materialize_provider_params(
            provider,
            {"image_urls": [media["id"], "/api/studio/media/" + media["id"]],
             "video_urls": ["https://already.example/ref.mp4"],
             "prompt": "x"},
            "gp_x", "gr_x")
        self.assertEqual(provider.upload.call_count, 2)
        # Both the bare id and the /api/studio/media/<id> path form resolve.
        self.assertEqual(params["image_urls"],
                         ["https://cdn.example/pants.png", "https://cdn.example/pants.png"])
        # Public URLs pass through untouched — no upload.
        self.assertEqual(params["video_urls"], ["https://already.example/ref.mp4"])

    def test_missing_media_fails_with_reason(self):
        provider = mock.Mock()
        with self.assertRaises(genesis_render.RenderError) as ctx:
            genesis_render._materialize_provider_params(
                provider, {"image_urls": ["med_missing"]}, "gp_x", "gr_x")
        self.assertEqual(ctx.exception.code, "materialize_failed")

    def test_upload_failure_raises_render_error(self):
        media = self._add_media("broken.png")
        provider = mock.Mock()
        provider.id = "higgsfield"
        provider.upload.side_effect = RuntimeError("quota exhausted")
        with self.assertRaises(genesis_render.RenderError) as ctx:
            genesis_render._materialize_provider_params(
                provider, {"image_urls": [media["id"]]}, "gp_x", "gr_x")
        self.assertEqual(ctx.exception.code, "materialize_failed")
        self.assertIn("quota exhausted", ctx.exception.message)


class EngineSelectionTests(IsolatedTestCase):
    """Capability-based engine selection: reference-driven models from the
    configured provider registry win; no registry → honest free fallback."""

    def _options(self):
        return [
            ("higgsfield", {"id": "bytedance/seedance-2.5/reference-to-video",
                            "label": "Seedance 2.5 — Reference to video"},
             "reference_to_video", 0),
            ("higgsfield_mcp", {"id": "fliq/kling-4.0", "label": "Kling 4.0 (fliq)"},
             "reference_to_video", 0),
            ("higgsfield", {"id": "kling-video/v3.0/pro/image-to-video",
                            "label": "Kling 3.0 Pro — Image to video"},
             "image_to_video", 2),
        ]

    def test_provider_reference_model_wins(self):
        with mock.patch.object(ads_recommendations, "_provider_engine_options",
                               return_value=self._options()):
            plan = ads_recommendations._motion_engine_plan({})
        self.assertEqual(plan["materials"], "full")
        self.assertNotEqual(plan["provider"], "free")
        self.assertEqual(plan["model_id"], "bytedance/seedance-2.5/reference-to-video")
        self.assertIn("reference", plan["mode"])

    def test_free_fallback_when_no_provider(self):
        with mock.patch.object(ads_recommendations, "_provider_engine_options",
                               return_value=[]):
            plan = ads_recommendations._motion_engine_plan({})
        self.assertEqual(plan["provider"], "free")
        self.assertEqual(plan["materials"], "prompt_only")
        self.assertTrue(plan["reason"])

    def test_review_options_ranked_with_free_last(self):
        with mock.patch.object(ads_recommendations, "_provider_engine_options",
                               return_value=self._options()):
            options = ads_recommendations._engine_options_for_review()
        self.assertTrue(options)
        self.assertEqual(options[-1]["provider"], "free")
        self.assertTrue(all(o["paid"] for o in options[:-1]))
        # Every option is provider|model — the review dropdown's value shape.
        for option in options[:-1]:
            self.assertTrue(option["provider"])
            self.assertTrue(option["model_id"])

    def test_options_dedupe_across_connectors(self):
        duplicated = self._options() + [
            ("higgsfield_mcp", {"id": "bytedance/seedance-2.5/reference-to-video",
                                "label": "Seedance 2.5 (MCP)"},
             "reference_to_video", 0)]
        # The real selector dedupes: one connector per model id, direct API first.
        with mock.patch("backend.studio_providers.REGISTRY") as registry:
            registry.list.return_value = [
                {"id": "higgsfield", "available": True,
                 "credentials": {"configured": True}},
                {"id": "higgsfield_mcp", "available": False,
                 "credentials": {"configured": True}},
            ]
            provider = mock.Mock()
            provider.models.return_value = [
                {"id": "bytedance/seedance-2.5/reference-to-video", "label": "Seedance 2.5",
                 "mode": "reference_to_video"},
                {"id": "fliq/kling-4.0", "label": "Kling 4.0", "mode": "reference_to_video"},
            ]
            registry.get.return_value = provider
            options = ads_recommendations._provider_engine_options()
        ids = [m.get("id") for _, m, _, _ in options]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("fliq/kling-4.0", ids)


class BeatSceneMaterialsTests(IsolatedTestCase):
    """Format mode with a motion timeline: beat scenes carry the FULL
    materials set — reference video (video_urls), product images and the
    character sheet (image_urls)."""

    def _rec(self, character=None):
        return {
            "id": "rec_mat", "product_id": "p1", "status": "ready",
            "title": "Jeans", "subject_mode": "character" if character else "faceless",
            "character": character or {}, "production_jobs": [],
            "creative_mode": "format",
            "reference_selection": {"reference_id": "ref_x", "format_id": "outfit-transition",
                                    "reference_name": "Ref", "fallback_notes": []},
            "creative_brief": {"hook": "Hook", "cta": "Buy", "aspect_ratio": "9:16"},
            "style": {"style_name": "Zack D. Films 3D Animation", "style_version": 1},
            "product": {"title": "Denim Jeans"},
            "original_images": [{"media_id": "med_product1"}, {"media_id": "med_product2"}],
            "crafted_images": [], "preferred_image_id": "med_product1",
            "character": character or {},
        }

    def _review(self, character=None):
        return {
            "usable": True, "motion_captured": True, "timeline": TIMELINE,
            "camera_sentence": "medium shot, slow push-in",
            "accessories": [{"type": "handbag", "appearance": "brown leather"}],
            "reference_media_id": "med_reference_video",
            "coverage_seconds": 12.0,
        }

    def test_beat_scenes_carry_reference_video_and_images(self):
        rec = self._rec()
        plan = {"provider": "higgsfield", "model_id": "bytedance/seedance-2.5/reference-to-video",
                "materials": "full", "mode": "reference_to_video"}
        scene = ads_recommendations._beat_scene(
            TIMELINE[0], 0, 3, self._review(), rec["product"], rec["creative_brief"],
            rec, plan)
        generation = scene["generation"]
        self.assertEqual(generation["provider"], "higgsfield")
        self.assertEqual(generation["model_id"], "bytedance/seedance-2.5/reference-to-video")
        params = generation["params"]
        # The reference video itself rides as a material.
        self.assertEqual(params["video_urls"], ["/api/studio/media/med_reference_video"])
        # Product images first (preferred first), accessories noted in the prompt.
        self.assertEqual(params["image_urls"][0], "/api/studio/media/med_product1")
        self.assertIn("handbag", scene["motion_prompt"])

    def test_character_sheet_joins_the_materials(self):
        character = {"reference_media_ids": ["med_sheet1", "med_sheet2"]}
        rec = self._rec(character=character)
        plan = {"provider": "higgsfield", "model_id": "x", "materials": "full"}
        scene = ads_recommendations._beat_scene(
            TIMELINE[0], 0, 3, self._review(), rec["product"], rec["creative_brief"],
            rec, plan)
        image_urls = scene["generation"]["params"]["image_urls"]
        self.assertIn("/api/studio/media/med_sheet1", image_urls)

    def test_full_payload_builds_beats_with_engine_plan(self):
        rec = self._rec()
        rec["duration_seconds"] = 12
        review_reference = self._review()
        plan = {"provider": "higgsfield", "model_id": "bytedance/seedance-2.5/reference-to-video",
                "materials": "full", "mode": "reference_to_video", "label": "Seedance 2.5"}
        with mock.patch.object(ads_recommendations, "get_recommendation",
                               return_value=rec), \
             mock.patch.object(ads_recommendations, "_reference_context",
                               return_value=("direction", review_reference)), \
             mock.patch.object(ads_recommendations, "_creative_mode",
                               return_value="format"), \
             mock.patch.object(ads_recommendations, "_motion_engine_plan",
                               return_value=plan), \
             mock.patch.object(ads_recommendations, "_engine_options_for_review",
                               return_value=[{"provider": "higgsfield",
                                              "model_id": plan["model_id"],
                                              "label": "Seedance 2.5", "mode": plan["mode"],
                                              "mode_label": "reference to video",
                                              "paid": True, "materials": "full"}]):
            payload = ads_recommendations.build_production_payload("rec_mat")
        beat_scenes = [s for s in payload["scenes"] if s.get("motion_prompt")]
        self.assertEqual(len(beat_scenes), 3)
        # The plan lands in the review context for the owner.
        self.assertEqual(payload["review_context"]["engine_plan"]["materials"], "full")
        self.assertTrue(payload["review_context"]["engine_options"])
        materials = payload["review_context"]["materials"]
        self.assertEqual(materials["reference_video_media_id"], "med_reference_video")
        self.assertIn("med_product1", materials["product_media_ids"])
        # DURATION SYNC: the total follows the reference coverage (12s), not
        # the generic 10s default.
        self.assertEqual(payload["review_context"]["duration_seconds"], 12.0)


class EngineOverrideTests(IsolatedTestCase):
    def test_start_production_applies_review_engine_choice(self):
        rec = self._rec = {
            "id": "rec_override", "product_id": "p1", "status": "ready",
            "title": "Jeans", "subject_mode": "faceless", "character": {},
            "creative_mode": "format", "production_jobs": [],
            "reference_selection": {"reference_id": "ref_x"},
            "creative_brief": {"aspect_ratio": "9:16"},
            "style": {}, "product": {"title": "Denim Jeans"},
            "original_images": [{"media_id": "med1"}], "crafted_images": [],
            "duration_seconds": 12,
        }
        review_reference = {
            "usable": True, "motion_captured": True, "timeline": TIMELINE,
            "camera_sentence": "", "accessories": [],
            "reference_media_id": "med_ref", "coverage_seconds": 12.0,
        }
        created = {}
        with mock.patch.object(ads_recommendations, "get_recommendation",
                               return_value=rec), \
             mock.patch.object(ads_recommendations, "_reference_context",
                               return_value=("d", review_reference)), \
             mock.patch.object(ads_recommendations, "_creative_mode",
                               return_value="format"), \
             mock.patch.object(ads_recommendations, "_motion_engine_plan",
                               return_value={"provider": "higgsfield",
                                             "model_id": "bytedance/seedance-2.5/reference-to-video",
                                             "materials": "full", "mode": "reference_to_video",
                                             "label": "Seedance 2.5"}), \
             mock.patch.object(ads_recommendations, "_read_store", return_value={
                 "schema_version": 1, "recommendations": [rec]}), \
             mock.patch.object(ads_recommendations, "_write_store", lambda s: None), \
             mock.patch("backend.genesis.create_project",
                        side_effect=lambda p: (created.update(payload=p),
                                               {"id": "gp_x", "scenes": p["scenes"]})[1]), \
             mock.patch("backend.genesis.store.find_active_by_source", return_value=None), \
             mock.patch("backend.genesis_render.create_render",
                        return_value={"id": "rnd_x"}):
            ads_recommendations.start_production("rec_override", confirmed=True, overrides={
                "settings": {"video_provider": "higgsfield_mcp",
                             "video_model": "fliq/kling-4.0"}})
        beat_generations = [s["generation"] for s in created["payload"]["scenes"]
                            if s.get("motion_prompt")]
        self.assertTrue(beat_generations)
        for generation in beat_generations:
            self.assertEqual(generation["provider"], "higgsfield_mcp")
            self.assertEqual(generation["model_id"], "fliq/kling-4.0")


class ImportFormatReferenceTests(IsolatedTestCase):
    """MOTION DNA must reuse the recommendation's already-selected Format
    Library reference — no re-attach, no second vision pass."""

    def _reference_with_timeline(self):
        ref = ads_references.create_reference({
            "source_type": "link", "url": "https://youtu.be/import1",
            "format_id": "outfit-transition", "name": "Imported ref"})
        ads_references._update(ref["id"], lambda r: r.update({
            "status": "ready", "duration": 12.0,
            "analysis": {"quality": "visual", "confidence": 0.9,
                         "scenes": [{"start": 0}],
                         "timeline": TIMELINE,
                         "camera": {"framing": "medium", "movement": "push-in"},
                         "environment": {"background": "studio"},
                         "accessories": [{"type": "handbag"}],
                         "summary": "Presents and wears the outfit."}}))
        return ads_references.get_reference(ref["id"])

    def _project_for(self, **kwargs):
        import subprocess
        import backend.ads_motion_dna as mdna
        path = os.path.join(self.dir.name, "ref_video.mp4")
        subprocess.run([BIN, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc=duration=12:size=128x128:rate=10",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", path], check=True)
        media = self._add_media_file(path, "video/mp4", "video")
        payload = {"source_type": "upload", "media_id": media["id"]}
        payload.update(kwargs)
        project = mdna.create_project(payload)
        mdna._update(project["id"], lambda p: p["reference"].update({"duration": 12.0}))
        return project

    def test_import_seeds_deconstruction_and_opens_mapping(self):
        import backend.ads_motion_dna as mdna
        ref = self._reference_with_timeline()
        project = self._project_for(recommendation_id="rec_x", name="Imported")
        updated = mdna.import_reference_analysis(project["id"], ref["id"])
        self.assertEqual(updated["status"], "deconstructed")
        d = updated["deconstruction"]
        self.assertEqual(len(d["timeline"]), 3)
        self.assertEqual(d["imported_from"]["reference_id"], ref["id"])
        self.assertEqual(d["vision_quality"], "visual")
        self.assertEqual(d["camera"]["movement"], "push-in")
        # Mapping opens immediately (the stage gate accepts the import).
        product = self._add_media("pants.png")
        mapped = mdna.set_mapping(project["id"], {
            "subject_mode": "faceless", "product_media_ids": [product["id"]]})
        self.assertEqual(mapped["status"], "mapped")

    def test_import_requires_a_captured_timeline(self):
        import backend.ads_motion_dna as mdna
        ref = ads_references.create_reference({
            "source_type": "link", "url": "https://youtu.be/import2",
            "format_id": "outfit-transition"})
        ads_references._update(ref["id"], lambda r: r.update({
            "status": "ready",
            "analysis": {"quality": "structural", "scenes": [{"start": 0}]}}))
        project = self._project_for()
        with self.assertRaises(mdna.MotionDnaError) as ctx:
            mdna.import_reference_analysis(project["id"], ref["id"])
        self.assertEqual(ctx.exception.code, "reference_timeline_missing")

    def test_import_route(self):
        import backend.ads_motion_dna as mdna
        from backend import ads_studio_api
        ref = self._reference_with_timeline()
        project = self._project_for()
        status, payload = ads_studio_api.handle(
            "POST", "/api/studio/ads/motion/%s/import" % project["id"],
            {}, {"reference_id": ref["id"]})
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "deconstructed")


class DurationSyncTests(IsolatedTestCase):
    def test_set_reference_syncs_duration_to_coverage(self):
        ref = ads_references.create_reference({
            "source_type": "link", "url": "https://youtu.be/sync1",
            "format_id": "outfit-transition", "name": "Sync"})
        ads_references._update(ref["id"], lambda r: r.update({
            "status": "ready", "duration": 13.0, "target_duration": 10,
            "analysis": {"quality": "visual", "confidence": 0.9,
                         "scenes": [{"start": 0}],
                         "timeline": TIMELINE}}))
        rec = {
            "id": "rec_sync", "subject_mode": "faceless", "character": {},
            "creative_brief": {"duration_hint": "10s"}, "duration_seconds": 10,
            "style": {}, "product": {},
        }
        with mock.patch.object(ads_recommendations, "_read_store", return_value={
                "schema_version": 1, "recommendations": [rec]}), \
             mock.patch.object(ads_recommendations, "_write_store", lambda s: None), \
             mock.patch.object(ads_recommendations, "get_recommendation", return_value=rec), \
             mock.patch.object(ads_recommendations, "_update",
                               lambda rec_id, mutator, **kw: (mutator(rec), rec)[1]):
            result = ads_recommendations.set_reference("rec_sync", {"reference_id": ref["id"]})
        # The timeline covers 12s — the Ads duration now follows it.
        self.assertEqual(result["duration_seconds"], 12)
        self.assertEqual(rec["duration_seconds"], 12)
        self.assertEqual(rec["creative_brief"]["duration_hint"], "12s")


class ZackDFilmsDefaultStyleTests(IsolatedTestCase):
    def test_zack_d_films_is_the_default_style(self):
        from backend import ads_styles, config
        # Isolate the styles store; the fallback chain must land on the
        # flagged default even with no stored owner preference.
        with mock.patch.object(ads_styles, "STYLES_FILE",
                               os.path.join(self.dir.name, "ads_styles.json")):
            default = ads_styles.get_default()
            self.assertEqual(default["id"], "zack-d-3d-animation")
            listed = {s["id"] for s in ads_styles.list_styles()}
            self.assertIn("zack-d-3d-animation", listed)
            # The recommendation fallback names it explicitly.
            result = ads_styles.recommend_style({"title": "mystery product"})
            self.assertEqual(result["style_id"], "zack-d-3d-animation")


class McpModeDerivationTests(IsolatedTestCase):
    def test_supports_derive_reference_and_image_modes(self):
        build = studio_providers._mcp_entry_model
        reference = build({"id": "x/ref", "kind": "video", "label": "R",
                           "supports": ["prompt", "image_urls", "video_urls"]}, "mcp")
        image = build({"id": "x/i2v", "kind": "video", "label": "I",
                       "supports": ["prompt", "image_url"]}, "mcp")
        text = build({"id": "x/t2v", "kind": "video", "label": "T",
                      "supports": ["prompt"]}, "mcp")
        self.assertEqual(reference["model"]["mode"], "reference_to_video")
        self.assertEqual(image["model"]["mode"], "image_to_video")
        self.assertEqual(text["model"]["mode"], "text_to_video")

    def test_models_from_session_resolves_tool_suffix(self):
        provider = studio_providers.REGISTRY.get("higgsfield_mcp")
        session = mock.Mock()
        session.call_tool.return_value = {"structuredContent": {
            "models": [{"id": "fliq/veo-3.1", "kind": "video",
                        "supports": ["prompt", "image_url"]}]}}
        with mock.patch.object(provider, "_session", return_value=session), \
             mock.patch.object(provider, "_tool", side_effect=lambda *names: names[0] + "_tool"), \
             mock.patch.object(studio_providers, "_MCP_TOOLS",
                               {"list_models_tool": {}}, create=True):
            entries = provider._models_from_session()
        self.assertEqual(entries[0]["id"], "fliq/veo-3.1")
        session.call_tool.assert_called_once_with("list_models_tool", {})


if __name__ == "__main__":
    unittest.main()
