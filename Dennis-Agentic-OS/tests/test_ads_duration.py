"""Ads recommendation durations — the Ads mirror of per-topic durations.

Every Ads recommendation owns its duration in whole seconds (default 10s):
craft freezes the global Ads Duration into the recommendation, the owner can
change it per card, the global switch synchronizes active recommendations,
and the GENESIS production payload splits the duration across scenes.

Run:  python3 -m unittest tests.test_ads_duration
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import ads_products  # noqa: E402
from backend import ads_recommendations  # noqa: E402


def _record(product_id="prod_1", title="Test dress"):
    return {
        "id": product_id, "platform": "shopee", "raw_url": "https://shopee.ph/x",
        "canonical_url": "https://shopee.ph/x",
        "product": {"title": title, "description": "floral", "price": {"raw": "299"},
                    "resolved_via": "static"},
        "images": [{"media_id": "med_1", "kind": "original"}],
        "crafted_images": [],
        "style": {"style_id": "mirror-shot"},
    }


def _context(duration_seconds=None, style_hint="12-25s"):
    context = {
        "style": {"style_id": "mirror-shot", "style_name": "Mirror Shot", "style_version": 3,
                  "reason": "dress", "alternates": [], "subject_mode_note": "", "selected_by": "ai",
                  "format_id": "mirror-selfie-showcase", "duration_hint": style_hint,
                  "aspect_ratio": "9:16", "platforms": ["tiktok"], "audio_direction": "",
                  "image_instructions": "image dir", "video_instructions": "video dir",
                  "hook": "hook", "cta": "cta", "story_structure": "s"},
        "analysis": {"inferred": {"what_it_is": "dress", "category": "apparel",
                                  "audience": "women", "features": []},
                     "verified": {"title": "Test dress", "price": {"raw": "299"}},
                     "angles": ["fit-first"], "data_gaps": []},
        "subject_mode": "faceless", "character": None, "character_block": {},
    }
    if duration_seconds is not None:
        context["duration_seconds"] = duration_seconds
    return context


class AdsDurationTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.patchers = [
            mock.patch.object(ads_products, "PRODUCTS_FILE", os.path.join(self.dir.name, "products.json")),
            mock.patch.object(ads_products, "SELECTION_FILE", os.path.join(self.dir.name, "selection.json")),
            mock.patch.object(ads_recommendations, "RECOMMENDATIONS_FILE",
                              os.path.join(self.dir.name, "recs.json")),
        ]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.dir.cleanup)

    def _rec(self, product_id="prod_1", duration_seconds=10):
        return ads_recommendations.create_from_product(
            _record(product_id), _context(duration_seconds=duration_seconds))

    def test_default_duration_is_ten_seconds(self):
        self.assertEqual(ads_recommendations.DEFAULT_DURATION_SECONDS, 10)
        self.assertEqual(ads_recommendations.clean_duration_seconds(None), 10)
        # The global selection starts at the 10s default on a fresh store.
        self.assertEqual(ads_products.get_creative_selection()["duration_seconds"], 10)

    def test_craft_freezes_the_global_duration_not_the_style_hint(self):
        rec = self._rec(duration_seconds=10)
        self.assertEqual(rec["duration_seconds"], 10)
        self.assertEqual(rec["creative_brief"]["duration_hint"], "10s")

        # A different global duration is frozen verbatim (clamped).
        rec = self._rec(product_id="prod_2", duration_seconds=15)
        self.assertEqual(rec["duration_seconds"], 15)
        self.assertEqual(rec["creative_brief"]["duration_hint"], "15s")

        # No duration in the context still lands on the 10s default.
        rec = ads_recommendations.create_from_product(_record("prod_3"), _context())
        self.assertEqual(rec["duration_seconds"], 10)

    def test_set_duration_persists_and_syncs_the_hint(self):
        rec = self._rec()
        updated = ads_recommendations.set_duration(rec["id"], 20)
        self.assertEqual(updated["duration_seconds"], 20)
        self.assertEqual(updated["creative_brief"]["duration_hint"], "20s")
        self.assertEqual(updated["brief_overrides"]["duration_hint"], "20s")

        with self.assertRaises(ads_recommendations.RecommendationError):
            ads_recommendations.set_duration(rec["id"], 3)
        with self.assertRaises(ads_recommendations.RecommendationError):
            ads_recommendations.set_duration(rec["id"], "soon")
        # The failed writes never touched the stored value.
        stored = ads_recommendations.get_recommendation(rec["id"])
        self.assertEqual(stored["duration_seconds"], 20)

    def test_change_style_keeps_the_owner_duration(self):
        rec = self._rec()
        ads_recommendations.set_duration(rec["id"], 10)
        updated = ads_recommendations.change_style(rec["id"], "unboxing")
        self.assertEqual(updated["style"]["style_id"], "unboxing")
        self.assertEqual(updated["duration_seconds"], 10)
        self.assertEqual(updated["creative_brief"]["duration_hint"], "10s")

    def test_production_payload_splits_duration_across_scenes(self):
        rec = self._rec(duration_seconds=10)
        payload = ads_recommendations.build_production_payload(rec["id"])
        scenes = payload["scenes"]
        self.assertTrue(scenes)
        per_scene = round(10 / len(scenes), 1)
        for scene in scenes:
            self.assertEqual(scene["duration_hint"], per_scene)
        self.assertEqual(payload["review_context"]["duration_seconds"], 10)

        # A per-card duration change flows into the next production payload.
        ads_recommendations.set_duration(rec["id"], 30)
        payload = ads_recommendations.build_production_payload(rec["id"])
        self.assertEqual(payload["review_context"]["duration_seconds"], 30)
        for scene in payload["scenes"]:
            self.assertEqual(scene["duration_hint"], round(30 / len(scenes), 1))

    def test_global_duration_switch_synchronizes_active_recommendations(self):
        style_rec = self._rec("prod_style", duration_seconds=10)
        format_rec = self._rec("prod_format", duration_seconds=10)
        # One recommendation is motion-controlled by a reference recipe —
        # global restyles must not silently discard that reference.
        format_rec = ads_recommendations.set_creative_mode(format_rec["id"], "format")

        result = ads_products.set_creative_selection(
            None, None, None, duration_seconds=15)
        self.assertEqual(result["duration_seconds"], 15)
        # The stored creative mode survived the Duration-only update.
        self.assertEqual(result["mode"], "auto")

        # Duration reached every non-archived recommendation…
        for rec in (style_rec, format_rec):
            stored = ads_recommendations.get_recommendation(rec["id"])
            self.assertEqual(stored["duration_seconds"], 15)
            self.assertEqual(stored["creative_brief"]["duration_hint"], "15s")
        # …while the format-mode recommendation kept its reference ownership.
        stored = ads_recommendations.get_recommendation(format_rec["id"])
        self.assertEqual(stored["creative_mode"], "format")

        # A global style switch restyles only style-mode recommendations.
        result = ads_products.set_creative_selection("style", None, "haul")
        self.assertEqual(result["mode"], "style")
        restyled = ads_recommendations.get_recommendation(style_rec["id"])
        self.assertEqual(restyled["style"]["style_id"], "haul")
        self.assertEqual(restyled["duration_seconds"], 15)
        untouched = ads_recommendations.get_recommendation(format_rec["id"])
        self.assertEqual(untouched["style"]["style_id"], "mirror-shot")
        self.assertEqual(untouched["duration_seconds"], 15)

    def test_craft_pipeline_carries_the_selection_duration(self):
        ads_products.set_creative_selection(None, None, None, duration_seconds=12)
        selection = ads_products.get_creative_selection()
        self.assertEqual(selection["duration_seconds"], 12)
        # _craft_shared reads the same field for create_from_product.
        from backend import ads_styles
        style = ads_styles.get_style("mirror-shot")
        style_snapshot = {
            "style_id": style["id"], "style_name": style["name"],
            "style_version": style.get("version", 1), "duration_hint": style.get("duration_hint", ""),
        }
        self.assertEqual(
            ads_recommendations.clean_duration_seconds(selection["duration_seconds"]), 12)
        # Sanity: the style's own range hint never becomes the frozen value.
        self.assertNotEqual(style_snapshot["duration_hint"], "12s")


if __name__ == "__main__":
    unittest.main()
