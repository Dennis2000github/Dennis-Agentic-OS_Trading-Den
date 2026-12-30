"""Unit tests for the Ads Format Library reference videos (reverse-engineering
memory) — storage, validation, Vault skill writing, feedback versioning, and
the production payload integration (fallback to Faceless + seeded prompt).

Run:  python3 -m unittest tests.test_ads_references
"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import (  # noqa: E402
    ads_recommendations,
    ads_references,
    video_formats,
)


def _tmp_patch(module, attr, path):
    return mock.patch.object(module, attr, path)


class ReferenceStoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        store_path = os.path.join(self.dir.name, "ads_references.json")
        skills_root = os.path.join(self.dir.name, "vault", "Skills")
        for patcher in (
            _tmp_patch(ads_references, "REFERENCES_FILE", store_path),
            _tmp_patch(ads_references, "_skills_root", lambda: skills_root),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.skills_root = skills_root
        self.addCleanup(self.dir.cleanup)

    def test_link_platform_validation(self):
        with self.assertRaises(ads_references.ReferenceError):
            ads_references.create_reference({
                "source_type": "link", "url": "https://instagram.com/reel/xyz",
                "format_id": "mirror-selfie-showcase",
            })
        ref = ads_references.create_reference({
            "source_type": "link", "url": "https://www.tiktok.com/@user/video/123",
            "format_id": "mirror-selfie-showcase",
        })
        self.assertEqual(ref["source_platform"], "tiktok")
        self.assertEqual(ref["status"], "preparing")  # analysis runs in background
        self.assertTrue(ref["skill_slug"].startswith("ads-reference-"))

    def test_same_source_is_idempotent(self):
        payload = {"source_type": "link", "url": "https://youtu.be/abc123",
                   "format_id": "mirror-selfie-showcase"}
        first = ads_references.create_reference(dict(payload))
        second = ads_references.create_reference(dict(payload))
        self.assertEqual(first["id"], second["id"])

    def test_format_must_exist(self):
        with self.assertRaises(ads_references.ReferenceError):
            ads_references.create_reference({
                "source_type": "link", "url": "https://youtu.be/abc123",
                "format_id": "does-not-exist",
            })

    def test_feedback_bumps_skill_version_and_writes_vault_skill(self):
        ref = ads_references.create_reference({
            "source_type": "link", "url": "https://www.facebook.com/watch/?v=42",
            "format_id": "mirror-selfie-showcase",
        })
        ads_references.record_feedback(ref["id"], "rejected", "Too slow — cut the intro", "rec_x")
        ads_references.record_feedback(ref["id"], "refined", "Keep the CTA at the end", "rec_x")
        updated = ads_references.get_reference(ref["id"])
        self.assertEqual(updated["skill_version"], 3)
        self.assertEqual(len(updated["feedback"]), 2)
        skill_path = os.path.join(self.skills_root, updated["skill_slug"], "SKILL.md")
        self.assertTrue(os.path.isfile(skill_path))
        content = open(skill_path, encoding="utf-8").read()
        self.assertIn("cut the intro", content)
        self.assertIn("Keep the CTA at the end", content)
        self.assertIn("mirror-selfie-showcase", content)
        # the skill documents the fallback contract
        self.assertIn("fall back to Faceless", content)

    def test_delete_reference(self):
        ref = ads_references.create_reference({
            "source_type": "link", "url": "https://youtu.be/xyz789",
            "format_id": "mirror-selfie-showcase",
        })
        self.assertTrue(ads_references.delete_reference(ref["id"]))
        with self.assertRaises(ads_references.ReferenceError):
            ads_references.get_reference(ref["id"])


class ReferenceProductionTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        store_path = os.path.join(self.dir.name, "ads_references.json")
        skills_root = os.path.join(self.dir.name, "vault", "Skills")
        recs_path = os.path.join(self.dir.name, "ads_recommendations.json")
        for patcher in (
            _tmp_patch(ads_references, "REFERENCES_FILE", store_path),
            _tmp_patch(ads_references, "_skills_root", lambda: skills_root),
            _tmp_patch(ads_recommendations, "RECOMMENDATIONS_FILE", recs_path),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.dir.cleanup)
        # A ready reference with captured beats.
        self.ref = ads_references.create_reference({
            "source_type": "link", "url": "https://youtu.be/prod42",
            "format_id": "mirror-selfie-showcase", "name": "Test reference",
        })
        def _fake_analyze(ref_id):
            def mutate(record):
                record["status"] = "ready"
                record["duration"] = 14.2
                record["scene_count"] = 3
                record["analysis"] = {"quality": "structural", "scenes": [
                    {"start": 0}, {"start": 5.2}, {"start": 9.8}]}
            return ads_references._update(ref_id, mutate)
        _fake_analyze(self.ref["id"])

    def _seed_rec(self, subject_mode="faceless", character=None):
        rec = {
            "id": "rec_test1", "product_id": "prod_x", "status": "ready",
            "title": "Test product", "subject_mode": subject_mode,
            "character": character or {}, "production_jobs": [],
            "original_images": [{"media_id": "med1", "url": "/api/studio/media/med1"}],
            "crafted_images": [], "creative_brief": {"hook": "Hook line", "cta": "Buy now"},
            "style": {"style_id": "mirror-shot", "style_name": "Mirror Shot",
                      "style_version": 1, "reason": "fit"},
            "product": {"title": "Test product", "affiliate_url": "https://shopee.ph/x"},
        }
        with mock.patch.object(ads_recommendations, "_read_store", return_value={
                "schema_version": 1, "recommendations": [rec]}), \
             mock.patch.object(ads_recommendations, "_write_store", lambda store: None):
            yield  # setup only marker
        return rec

    def test_set_reference_stores_selection_with_feedback_notes(self):
        rec = {
            "id": "rec_test1", "subject_mode": "faceless", "character": {},
            "creative_brief": {}, "style": {}, "product": {},
        }
        with mock.patch.object(ads_recommendations, "_read_store", return_value={
                "schema_version": 1, "recommendations": [rec]}), \
             mock.patch.object(ads_recommendations, "_write_store", lambda store: None), \
             mock.patch.object(ads_recommendations, "get_recommendation", return_value=rec), \
             mock.patch.object(ads_recommendations, "_update",
                               lambda rec_id, mutator, **kw: (mutator(rec), rec)[1]):
            result = ads_recommendations.set_reference("rec_test1", {
                "reference_id": self.ref["id"]})
        selection = result["reference_selection"]
        self.assertEqual(selection["reference_id"], self.ref["id"])
        self.assertEqual(selection["effective_subject_mode"], "faceless")
        self.assertEqual(selection["fallback_notes"], [])

    def test_character_without_support_falls_back_to_faceless(self):
        # A character-only format + no character sheet → Faceless fallback note.
        char_only = None
        for fmt in video_formats.list_formats():
            if fmt["subject_modes"] == ["character"]:
                char_only = fmt
                break
        self.assertIsNotNone(char_only, "the seed library must include a character-only format")
        ref = ads_references.create_reference({
            "source_type": "link", "url": "https://youtu.be/charonly",
            "format_id": char_only["id"],
        })
        ads_references._update(ref["id"], lambda r: r.update({"status": "ready"}))
        rec = {
            "id": "rec_test2", "subject_mode": "character",
            "character": {},  # no reference_media_ids
            "creative_brief": {}, "style": {}, "product": {},
        }
        with mock.patch.object(ads_recommendations, "_read_store", return_value={
                "schema_version": 1, "recommendations": [rec]}), \
             mock.patch.object(ads_recommendations, "_write_store", lambda store: None), \
             mock.patch.object(ads_recommendations, "get_recommendation", return_value=rec), \
             mock.patch.object(ads_recommendations, "_update",
                               lambda rec_id, mutator, **kw: (mutator(rec), rec)[1]):
            result = ads_recommendations.set_reference("rec_test2", {"reference_id": ref["id"]})
        selection = result["reference_selection"]
        self.assertEqual(selection["effective_subject_mode"], "faceless")
        self.assertTrue(any("fell back" in note for note in selection["fallback_notes"]))

    def test_production_payload_carries_reference_recipe(self):
        rec = {
            "id": "rec_test3", "subject_mode": "faceless", "character": {},
            "reference_selection": {
                "reference_id": self.ref["id"], "format_id": self.ref["format_id"],
                "reference_name": "Test reference", "fallback_notes": [],
            },
            "creative_brief": {"hook": "Hook", "cta": "Buy", "aspect_ratio": "9:16",
                               "platforms": ["tiktok"]},
            "style": {"style_name": "Mirror Shot", "style_version": 1},
            "product": {"title": "P", "affiliate_url": "https://shopee.ph/x",
                        "description": "desc"},
            "original_images": [{"media_id": "med1"}], "crafted_images": [],
        }
        with mock.patch.object(ads_recommendations, "get_recommendation", return_value=rec):
            payload = ads_recommendations.build_production_payload("rec_test3")
        direction = payload["creative_direction"]
        self.assertIn("Reference video recipe", direction)
        self.assertIn("Test reference", direction)
        self.assertIn("scene beat(s)", direction)
        review_ref = payload["review_context"]["reference"]
        self.assertTrue(review_ref["usable"])
        self.assertEqual(review_ref["effective_subject_mode"], "faceless")

    def test_unready_reference_uses_seeded_prompt_with_note(self):
        ads_references._update(self.ref["id"], lambda r: r.update({"status": "preparing"}))
        rec = {
            "id": "rec_test4", "subject_mode": "faceless", "character": {},
            "reference_selection": {"reference_id": self.ref["id"],
                                    "format_id": self.ref["format_id"]},
            "creative_brief": {}, "style": {}, "product": {"title": "P"},
            "original_images": [], "crafted_images": [],
        }
        with mock.patch.object(ads_recommendations, "get_recommendation", return_value=rec):
            payload = ads_recommendations.build_production_payload("rec_test4")
        review_ref = payload["review_context"]["reference"]
        self.assertFalse(review_ref["usable"])
        self.assertTrue(review_ref["seeded_prompt"])
        self.assertTrue(any("seeded prompt" in note for note in review_ref["fallback_notes"]))
        self.assertIn("Note:", payload["creative_direction"])


class ReferenceMotionPassTests(unittest.TestCase):
    """The visual motion pass: a reference with a captured motion timeline
    (the actual fix for 'motion control not applied' — scene timestamps alone
    give production nothing to mirror)."""

    TIMELINE = [
        {"start": 0.0, "end": 2.5, "action": "Holds the blouse toward the camera",
         "intent": "present product", "product_interaction": True, "confidence": 0.9},
        {"start": 2.5, "end": 5.0, "action": "Spreads the blouse to display it fully",
         "intent": "display full product", "product_interaction": True, "confidence": 0.9},
        {"start": 5.0, "end": 10.0, "action": "Puts on the blouse and turns",
         "intent": "wear transition", "product_interaction": True, "confidence": 0.85},
    ]

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        store_path = os.path.join(self.dir.name, "ads_references.json")
        skills_root = os.path.join(self.dir.name, "vault", "Skills")
        for patcher in (
            _tmp_patch(ads_references, "REFERENCES_FILE", store_path),
            _tmp_patch(ads_references, "_skills_root", lambda: skills_root),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.skills_root = skills_root
        self.addCleanup(self.dir.cleanup)
        self.ref = ads_references.create_reference({
            "source_type": "link", "url": "https://youtu.be/motion1",
            "format_id": "mirror-selfie-showcase", "name": "Motion ref"})

    def _deconstruction(self, quality="visual"):
        return {
            "summary": "Presents a blouse, displays it, wears it.",
            "confidence": 0.85 if quality == "visual" else 0.3,
            "vision_quality": quality,
            "camera": {"framing": "medium shot", "angle": "eye level",
                       "movement": "slow push-in", "zoom": None, "confidence": 0.8},
            "environment": {"background": "studio wall", "lighting": "soft daylight",
                            "confidence": 0.85},
            "timeline": self.TIMELINE if quality == "visual" else [
                {"start": 0.0, "end": 10.0, "action": "Scene beat 1 (structure only)",
                 "intent": "opening", "product_interaction": False, "confidence": 0.3}],
        }

    def _mock_download(self):
        """A link reference's download pipeline, reduced to local fakes."""
        fake_video = os.path.join(self.dir.name, "fake.mp4")
        open(fake_video, "wb").write(b"\x00\x00\x00\x18ftypmp42isom")
        patchers = [
            mock.patch.object(ads_references.skill_media, "download_section",
                              return_value=(fake_video, "")),
            mock.patch.object(ads_references.skill_media, "stream_info",
                              return_value={"video_codec": "h264", "audio_codec": "aac",
                                            "width": 720, "height": 1280}),
            mock.patch.object(ads_references.skill_media, "probe",
                              return_value={"duration_seconds": 10.0, "width": 720,
                                            "height": 1280, "fps": 30.0}),
            mock.patch.object(ads_references.skill_media, "video_title",
                              return_value=("Mocked title", "")),
            mock.patch("backend.studio_media.add_bytes",
                       return_value={"id": "med_fake"}),
            mock.patch("backend.studio_media.open_path",
                       return_value=(fake_video, {"id": "med_fake"})),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        return fake_video

    def test_analyze_stores_visual_motion_timeline(self):
        self._mock_download()
        with mock.patch("backend.ads_motion_dna.deconstruct_video",
                        return_value=(self._deconstruction("visual"), None)):
            ads_references._analyze(self.ref["id"])
        ref = ads_references.get_reference(self.ref["id"])
        analysis = ref["analysis"]
        self.assertEqual(analysis["quality"], "visual")
        self.assertEqual(len(analysis["timeline"]), 3)
        self.assertEqual(analysis["timeline"][0]["action"],
                         "Holds the blouse toward the camera")
        self.assertEqual(analysis["camera"]["movement"], "slow push-in")
        self.assertIsNone(analysis.get("vision_note"))
        # The Vault skill carries the per-beat actions — the recipe IS motion now.
        content = open(os.path.join(self.skills_root, ref["skill_slug"], "SKILL.md"),
                       encoding="utf-8").read()
        self.assertIn("Motion timeline", content)
        self.assertIn("Holds the blouse toward the camera", content)
        self.assertIn("slow push-in", content)

    def test_vision_failure_degrades_to_structural_honestly(self):
        self._mock_download()
        with mock.patch("backend.ads_motion_dna.deconstruct_video",
                        side_effect=Exception("GEMINI_API_KEY is not configured.")):
            ads_references._analyze(self.ref["id"])
        ref = ads_references.get_reference(self.ref["id"])
        self.assertEqual(ref["status"], "ready")  # the attach still succeeds
        self.assertEqual(ref["analysis"]["quality"], "structural")
        self.assertIn("GEMINI_API_KEY", ref["analysis"]["vision_note"])

    def test_reanalyze_upgrades_structural_reference(self):
        self._mock_download()
        # A legacy structural reference...
        ads_references._update(self.ref["id"], lambda r: r.update({
            "media_id": "med_local", "status": "ready",
            "analysis": {"quality": "structural", "scenes": [{"start": 0}]}}))
        with mock.patch("backend.ads_motion_dna.deconstruct_video",
                        return_value=(self._deconstruction("visual"), None)) as decon:
            ads_references._analyze(self.ref["id"])
        decon.assert_called_once()
        ref = ads_references.get_reference(self.ref["id"])
        self.assertEqual(ref["analysis"]["quality"], "visual")

    def test_reanalyze_endpoint_returns_202_and_prepares(self):
        ads_references._update(self.ref["id"], lambda r: r.update({
            "media_id": "med_local", "status": "ready",
            "analysis": {"quality": "structural", "scenes": [{"start": 0}]}}))
        with mock.patch.object(ads_references, "_analyze", lambda ref_id: None):
            from backend import ads_studio_api
            status, payload = ads_studio_api.handle(
                "POST", "/api/studio/ads/references/%s/reanalyze" % self.ref["id"], {}, {})
        self.assertEqual(status, 202)
        self.assertEqual(payload["status"], "preparing")

    def test_reanalyze_without_local_media_fails_cleanly(self):
        with self.assertRaises(ads_references.ReferenceError) as ctx:
            ads_references.reanalyze_motion(self.ref["id"])
        self.assertEqual(ctx.exception.code, "no_local_media")


class ReferenceBeatProductionTests(unittest.TestCase):
    """Format mode with a captured motion timeline mirrors the reference
    BEAT BY BEAT — per-beat scenes whose prompts lead with the reference's
    actions instead of a style blob."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        store_path = os.path.join(self.dir.name, "ads_references.json")
        skills_root = os.path.join(self.dir.name, "vault", "Skills")
        for patcher in (
            _tmp_patch(ads_references, "REFERENCES_FILE", store_path),
            _tmp_patch(ads_references, "_skills_root", lambda: skills_root),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.dir.cleanup)
        self.ref = ads_references.create_reference({
            "source_type": "link", "url": "https://youtu.be/beats1",
            "format_id": "mirror-selfie-showcase", "name": "Beat ref"})
        ads_references._update(self.ref["id"], lambda r: r.update({
            "status": "ready", "duration": 10.0, "scene_count": 3,
            "aspect_ratio": "9:16",
            "analysis": {
                "quality": "visual", "confidence": 0.85,
                "scenes": [{"start": 0}, {"start": 5.0}],
                "timeline": [
                    {"start": 0.0, "end": 3.0, "action": "Holds the blouse toward the camera",
                     "intent": "present product", "product_interaction": True, "confidence": 0.9},
                    {"start": 3.0, "end": 6.5, "action": "Spreads the blouse to display it fully",
                     "intent": "display full product", "product_interaction": True, "confidence": 0.9},
                    {"start": 6.5, "end": 10.0, "action": "Puts on the blouse",
                     "intent": "wear transition", "product_interaction": True, "confidence": 0.85},
                ],
                "camera": {"framing": "medium shot", "angle": "eye level",
                           "movement": "slow push-in", "zoom": None, "confidence": 0.8},
            }}))

    def _rec(self):
        return {
            "id": "rec_beats", "subject_mode": "faceless", "character": {},
            "reference_selection": {
                "reference_id": self.ref["id"], "format_id": self.ref["format_id"],
                "reference_name": "Beat ref", "fallback_notes": [],
            },
            "creative_brief": {"hook": "Hook", "cta": "Buy", "aspect_ratio": "9:16",
                               "platforms": ["tiktok"], "video_instructions": "style text"},
            "style": {"style_name": "Mirror Shot", "style_version": 1},
            "product": {"title": "Denim Jeans", "affiliate_url": "https://shopee.ph/x"},
            "original_images": [{"media_id": "med1"}], "crafted_images": [],
        }

    def test_production_payload_builds_per_beat_scenes(self):
        rec = self._rec()
        with mock.patch.object(ads_recommendations, "get_recommendation", return_value=rec):
            payload = ads_recommendations.build_production_payload("rec_beats")
        video_scenes = [s for s in payload["scenes"] if s["kind"] == "video"]
        self.assertEqual(len(video_scenes), 3)  # one scene per timeline beat
        first = video_scenes[0]
        # The prompt LEADS with the captured action — motion control is the point.
        self.assertTrue(first["motion_prompt"].startswith("MOTION CONTROL"))
        self.assertIn("Holds the blouse toward the camera", first["motion_prompt"])
        self.assertIn("Denim Jeans", first["motion_prompt"])
        self.assertIn("slow push-in", first["motion_prompt"])
        # Beat pacing: the hint mirrors the beat's own length, clamped.
        self.assertEqual(first["duration_hint"], 3.0)
        self.assertEqual(video_scenes[1]["duration_hint"], 3.5)
        # Review context reports the motion state for the owner.
        review_ref = payload["review_context"]["reference"]
        self.assertTrue(review_ref["motion_captured"])
        self.assertEqual(len(review_ref["timeline"]), 3)

    def test_structural_reference_keeps_single_showcase(self):
        ads_references._update(self.ref["id"], lambda r: r["analysis"].update({
            "quality": "structural", "timeline": []}))
        rec = self._rec()
        with mock.patch.object(ads_recommendations, "get_recommendation", return_value=rec):
            payload = ads_recommendations.build_production_payload("rec_beats")
        video_scenes = [s for s in payload["scenes"] if s["kind"] == "video"]
        self.assertEqual(len(video_scenes), 1)
        self.assertNotIn("motion_prompt", video_scenes[0])
        self.assertFalse(payload["review_context"]["reference"]["motion_captured"])

    def test_start_production_uses_motion_prompt_for_beats(self):
        rec = self._rec()
        created = {}
        with mock.patch.object(ads_recommendations, "_read_store", return_value={
                "schema_version": 1, "recommendations": [rec]}), \
             mock.patch.object(ads_recommendations, "_write_store", lambda store: None), \
             mock.patch.object(ads_recommendations, "get_recommendation", return_value=rec), \
             mock.patch("backend.genesis.create_project",
                        side_effect=lambda p: (created.update(payload=p),
                                               {"id": "gp_beats", "scenes": p["scenes"]})[1]), \
             mock.patch("backend.genesis.store.find_active_by_source", return_value=None), \
             mock.patch("backend.genesis.store.update_project"), \
             mock.patch("backend.genesis_render.create_render",
                        return_value={"id": "rnd_beats"}):
            result = ads_recommendations.start_production("rec_beats", confirmed=True)
        project_payload = created["payload"]
        beat_scenes = [s for s in project_payload["scenes"]
                       if s.get("motion_prompt")]
        self.assertTrue(beat_scenes)
        for scene in beat_scenes:
            generation = scene["generation"]
            # The generation prompt IS the motion prompt — not the style blob —
            # and each scene carries its own beat's action.
            self.assertTrue(generation["prompt"].startswith("MOTION CONTROL"))
            self.assertIn(scene["description"].split(".")[0][:40],
                          generation["prompt"])
        self.assertIn("Holds the blouse toward the camera",
                      beat_scenes[0]["generation"]["prompt"])
        self.assertIn("Puts on the blouse",
                      beat_scenes[-1]["generation"]["prompt"])
        # Materials: without a configured reference-driven engine the beats
        # stay prompt-only; the reference video never disappears from the
        # compiled direction.
        self.assertTrue(beat_scenes[0]["motion_prompt"].startswith("MOTION CONTROL"))


class ReferenceSkillStyleTests(unittest.TestCase):
    """Target duration, audio-only detection, and the Vault-skill → Ads Style
    bridge (skills survive deleting the reference video)."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        store_path = os.path.join(self.dir.name, "ads_references.json")
        skills_root = os.path.join(self.dir.name, "vault", "Skills")
        recs_path = os.path.join(self.dir.name, "ads_recommendations.json")

        class _NoThread:  # create_reference spawns no analysis thread
            def __init__(self, *args, **kwargs):
                pass

            def start(self):
                pass

        for patcher in (
            _tmp_patch(ads_references, "REFERENCES_FILE", store_path),
            _tmp_patch(ads_references, "_skills_root", lambda: skills_root),
            mock.patch.object(ads_references.threading, "Thread", _NoThread),
            _tmp_patch(ads_recommendations, "RECOMMENDATIONS_FILE", recs_path),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.skills_root = skills_root
        self.addCleanup(self.dir.cleanup)

    def _ready_ref(self, target_duration=15):
        ref = ads_references.create_reference({
            "source_type": "link", "url": "https://youtu.be/skilltest",
            "format_id": "mirror-selfie-showcase", "target_duration": target_duration,
        })
        ads_references._update(ref["id"], lambda r: r.update({
            "status": "ready", "duration": 13.0, "scene_count": 3,
            "aspect_ratio": "9:16", "analysis": {"quality": "structural", "scenes": [
                {"start": 0}, {"start": 5}, {"start": 9}]},
        }))
        ads_references.write_skill(ads_references.get_reference(ref["id"]))
        return ads_references.get_reference(ref["id"])

    def test_target_duration_clamped_to_generator_range(self):
        ref = ads_references.create_reference({
            "source_type": "link", "url": "https://youtu.be/dur1",
            "format_id": "mirror-selfie-showcase", "target_duration": 5})
        self.assertEqual(ref["target_duration"], 10)  # minimum 10s
        ref = ads_references.create_reference({
            "source_type": "link", "url": "https://youtu.be/dur2",
            "format_id": "mirror-selfie-showcase", "target_duration": 999})
        self.assertEqual(ref["target_duration"], 60)  # ceiling 60s
        ref = ads_references.create_reference({
            "source_type": "link", "url": "https://youtu.be/dur3",
            "format_id": "mirror-selfie-showcase"})
        self.assertEqual(ref["target_duration"], 10)  # default

    def test_audio_only_download_fails_honestly(self):
        ref = ads_references.create_reference({
            "source_type": "link", "url": "https://youtu.be/audio1",
            "format_id": "mirror-selfie-showcase"})
        # A download that yields nothing at all fails cleanly...
        with mock.patch.object(ads_references.skill_media, "download_section",
                               return_value=(None, "nothing")):
            ads_references._analyze(ref["id"])
        self.assertEqual(ads_references.get_reference(ref["id"])["status"], "failed")
        # ...and an audio-only file (e.g. a TikTok photo post) fails with the
        # honest "no video stream" reason instead of ingesting a fake video.
        fake_mp3 = os.path.join(self.dir.name, "audio.mp3")
        open(fake_mp3, "wb").write(b"ID3")
        with mock.patch.object(ads_references.skill_media, "download_section",
                               return_value=(fake_mp3, "")), \
             mock.patch.object(ads_references.skill_media, "stream_info",
                               return_value={"video_codec": None, "audio_codec": "mp3",
                                             "width": 0, "height": 0}):
            ads_references._analyze(ref["id"])
        failed = ads_references.get_reference(ref["id"])
        self.assertEqual(failed["status"], "failed")
        self.assertIn("only contains audio", failed["reason"])

    def test_skill_survives_and_resolves_as_style(self):
        ref = self._ready_ref(target_duration=20)
        # Delete the reference — the Vault skill must stay and stay usable.
        ads_references.delete_reference(ref["id"])
        skills = ads_references.list_skills()
        self.assertEqual(len(skills), 1)
        self.assertEqual(skills[0]["slug"], ref["skill_slug"])
        self.assertEqual(skills[0]["clip_seconds"], 20)
        self.assertTrue(skills[0]["id"].startswith("skill:"))
        style = ads_references.skill_as_style(skills[0]["id"])
        self.assertEqual(style["id"], "skill:" + ref["skill_slug"])
        self.assertIn("Mirror the reverse-engineered reference recipe", style["video_instructions"])
        self.assertEqual(style["duration_hint"], "20s")

    def test_change_style_freezes_reference_skill_recipe(self):
        from backend import ads_styles
        ref = self._ready_ref(target_duration=15)
        rec = {"id": "rec_skill1", "subject_mode": "faceless", "character": {},
               "creative_mode": "format",
               "reference_selection": {"reference_id": ref["id"], "format_id": ref["format_id"]},
               "creative_brief": {}, "style": {}, "product": {}}
        with mock.patch.object(ads_recommendations, "_read_store", return_value={
                "schema_version": 1, "recommendations": [rec]}), \
             mock.patch.object(ads_recommendations, "_write_store", lambda store: None), \
             mock.patch.object(ads_recommendations, "get_recommendation", return_value=rec), \
             mock.patch.object(ads_recommendations, "_update",
                               lambda rec_id, mutator, **kw: (mutator(rec), rec)[1]):
            updated = ads_recommendations.change_style("rec_skill1", "skill:" + ref["skill_slug"])
        self.assertEqual(updated["style"]["style_id"], "skill:" + ref["skill_slug"])
        self.assertEqual(updated["creative_mode"], "style")
        self.assertIsNone(updated["reference_selection"])
        self.assertIn("Mirror the reverse-engineered reference recipe",
                      updated["creative_brief"]["video_instructions"])


class ReferenceApiTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        store_path = os.path.join(self.dir.name, "ads_references.json")
        skills_root = os.path.join(self.dir.name, "vault", "Skills")
        for patcher in (
            _tmp_patch(ads_references, "REFERENCES_FILE", store_path),
            _tmp_patch(ads_references, "_skills_root", lambda: skills_root),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.dir.cleanup)

    def test_dispatcher_routes(self):
        status, payload = ads_studio_api_handle("GET", "/api/studio/ads/references")
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 0)
        status, payload = ads_studio_api_handle("POST", "/api/studio/ads/references", body={
            "source_type": "link", "url": "https://youtu.be/api1",
            "format_id": "mirror-selfie-showcase",
        })
        self.assertEqual(status, 201)
        ref_id = payload["id"]
        status, payload = ads_studio_api_handle("POST", "/api/studio/ads/references/%s/feedback" % ref_id,
                                                body={"verdict": "refined", "note": "faster cuts"})
        self.assertEqual(status, 200)
        self.assertEqual(payload["skill_version"], 2)
        status, payload = ads_studio_api_handle("DELETE", "/api/studio/ads/references/" + ref_id)
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])


def ads_studio_api_handle(method, path, body=None):
    from backend import ads_studio_api
    return ads_studio_api.handle(method, path, {}, body)


if __name__ == "__main__":
    unittest.main()
