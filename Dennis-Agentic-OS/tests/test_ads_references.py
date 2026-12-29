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
