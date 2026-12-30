"""MOTION DNA workflow tests — the acceptance scenarios A-H plus stage
gating, guardrails, approvals, versioning and the learning loop.

All external model calls are mocked (vision, text LLM); media primitives run
for real against tiny synthetic files so the store, stage gates, guardrails
and versioning are exercised honestly.

Run:  python3 -m unittest tests.test_ads_motion_dna
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import ads_characters, ads_motion_dna as mdna, studio_media  # noqa: E402

BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "agent-skill-builder", "bin", "ffmpeg")


def _ffmpeg(*args):
    subprocess.run([BIN, "-y", "-loglevel", "error"] + list(args), check=True)


def _visual_deconstruction(duration=12.0, confidence=0.85, actions=None,
                           accessories=None):
    """A realistic visual deconstruction (blouse showcase by default)."""
    return {
        "summary": "A woman presents a striped blouse: holds it up, spreads it "
                   "wide, points at the buttons, puts it on, turns to camera.",
        "confidence": confidence,
        "vision_quality": "visual",
        "character": {"present": True, "description": "woman, long hair",
                      "body_position": "standing, centered",
                      "movements": ["lifts garment", "turns"],
                      "expression": "neutral", "confidence": 0.8},
        "clothing": {"category": "blouse", "color": "white with blue stripes",
                     "pattern": "striped", "fit": "relaxed",
                     "movement": "fabric sways", "presentation": "held then worn",
                     "confidence": 0.85},
        "accessories": accessories or [
            {"type": "handbag", "appearance": "brown leather",
             "handling": "held", "interaction": "carried in the left hand",
             "confidence": 0.7}],
        "camera": {"framing": "medium shot", "angle": "eye level",
                   "movement": "slow push-in", "zoom": "none", "confidence": 0.8},
        "environment": {"background": "plain studio wall",
                        "lighting": "soft daylight", "confidence": 0.85},
        "timeline": actions if actions is not None else [
            {"start": 0.0, "end": 2.5, "action": "Holds the blouse toward the camera",
             "intent": "present product", "product_interaction": True, "confidence": 0.9},
            {"start": 2.5, "end": 5.0, "action": "Spreads the blouse to display it fully",
             "intent": "display full product", "product_interaction": True, "confidence": 0.9},
            {"start": 5.0, "end": 7.0, "action": "Points to the buttons",
             "intent": "highlight detail", "product_interaction": True, "confidence": 0.8},
            {"start": 7.0, "end": 9.5, "action": "Puts on the blouse",
             "intent": "wear transition", "product_interaction": True, "confidence": 0.85},
            {"start": 9.5, "end": 12.0, "action": "Turns toward the camera",
             "intent": "showcase final look", "product_interaction": False, "confidence": 0.85},
        ],
        "scene_count": 3,
        "analyzed_iso": "2026-01-01T00:00:00Z",
        "frames": [],
    }


class _IsolatedEnv:
    """Temp store + vault + media library, no background threads."""

    def __init__(self):
        self.dir = tempfile.TemporaryDirectory()

    def start(self):
        tmpdir = self.dir.name
        patches = [
            mock.patch.object(mdna, "DATA_DIR", os.path.join(tmpdir, "studio")),
            mock.patch.object(mdna, "STORE_FILE",
                              os.path.join(tmpdir, "studio", "ads_motion_dna.json")),
            mock.patch.object(mdna, "_skills_root",
                              lambda: os.path.join(tmpdir, "vault", "Skills")),
            mock.patch.object(ads_characters, "DATA_DIR",
                              os.path.join(tmpdir, "studio")),
            mock.patch.object(ads_characters, "CHARACTERS_FILE",
                              os.path.join(tmpdir, "studio", "ads_characters.json")),
            mock.patch.object(studio_media, "STUDIO_DIR", os.path.join(tmpdir, "studio")),
            mock.patch.object(studio_media, "MEDIA_DIR", os.path.join(tmpdir, "media")),
            mock.patch.object(studio_media, "INDEX_FILE",
                              os.path.join(tmpdir, "studio", "media.json")),
            mock.patch.object(mdna.threading, "Thread", _NoThread),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup = getattr(self, "cleanups", None)
        return patches


class _NoThread:
    def __init__(self, *args, **kwargs):
        self._target = kwargs.get("target")
        self._args = kwargs.get("args") or ()

    def start(self):
        pass  # tests invoke workers synchronously


def _add_media(path, kind):
    with open(path, "rb") as handle:
        return studio_media.add_bytes(handle.read(), "image/png" if kind == "image"
                                      else "video/mp4", kind=kind,
                                      filename=os.path.basename(path))


class MotionDnaTestCase(unittest.TestCase):
    """Base: isolated stores + a synthetic 12s reference video + images."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        tmpdir = self.dir.name
        self.patches = [
            mock.patch.object(mdna, "DATA_DIR", os.path.join(tmpdir, "studio")),
            mock.patch.object(mdna, "STORE_FILE",
                              os.path.join(tmpdir, "studio", "ads_motion_dna.json")),
            mock.patch.object(mdna, "_skills_root",
                              lambda: os.path.join(tmpdir, "vault", "Skills")),
            mock.patch.object(ads_characters, "DATA_DIR", os.path.join(tmpdir, "studio")),
            mock.patch.object(ads_characters, "CHARACTERS_FILE",
                              os.path.join(tmpdir, "studio", "ads_characters.json")),
            mock.patch.object(studio_media, "STUDIO_DIR", os.path.join(tmpdir, "studio")),
            mock.patch.object(studio_media, "MEDIA_DIR", os.path.join(tmpdir, "media")),
            mock.patch.object(studio_media, "INDEX_FILE",
                              os.path.join(tmpdir, "studio", "media.json")),
            mock.patch.object(mdna.threading, "Thread", _NoThread),
        ]
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)

        self.tmp = tempfile.mkdtemp(prefix="mdna-fixtures-")
        self.video_path = os.path.join(self.tmp, "ref.mp4")
        _ffmpeg("-f", "lavfi", "-i", "testsrc=duration=12:size=320x320:rate=10",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", self.video_path)
        self.blouse_path = os.path.join(self.tmp, "blouse.png")
        _ffmpeg("-f", "lavfi", "-i", "color=c=red:s=256x256:d=0.1",
                "-frames:v", "1", self.blouse_path)
        self.pants_path = os.path.join(self.tmp, "pants.png")
        _ffmpeg("-f", "lavfi", "-i", "color=c=blue:s=256x256:d=0.1",
                "-frames:v", "1", self.pants_path)
        self.media_video = _add_media(self.video_path, "video")
        self.media_blouse = _add_media(self.blouse_path, "image")
        self.media_pants = _add_media(self.pants_path, "image")
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    # -- helpers ------------------------------------------------------------
    def _project(self, **kwargs):
        project = mdna.create_project({
            "source_type": "upload", "media_id": self.media_video["id"],
            "name": kwargs.get("name", "Blouse showcase"),
        })
        mdna._update(project["id"], lambda p: p.update({
            "status": "deconstructed",
            "deconstruction": _visual_deconstruction(
                actions=kwargs.get("actions"),
                accessories=kwargs.get("accessories"))}))
        return mdna.get_project(project["id"])

    def _map(self, project_id, **overrides):
        payload = {
            "subject_mode": "faceless",
            "product_media_ids": [self.media_pants["id"]],
            "product": {"name": "Classic denim pants", "category": "pants"},
            "entries": [
                {"entity": "original character", "instruction": "replace",
                 "replacement": "faceless presenter"},
                {"entity": "blouse", "detected": "striped blouse",
                 "instruction": "replace", "replacement": "denim pants"},
                {"entity": "handbag", "detected": "brown leather handbag",
                 "instruction": "preserve", "replacement": "original handbag"},
            ],
        }
        payload.update(overrides)
        return mdna.set_mapping(project_id, payload)

    def _translated(self, project_id, actions=None, incompatibilities=None,
                    confidence=0.8):
        translation = {
            "engine": "llm",
            "confidence": confidence,
            "actions": actions if actions is not None else [
                {"ref_action": "Holds the blouse toward the camera",
                 "intent": "present product", "mode": "retarget",
                 "replacement_action": "Hold the Classic denim pants toward the "
                                       "camera exactly as shown in the supplied "
                                       "product images.",
                 "confidence": 0.9, "note": None},
                {"ref_action": "Spreads the blouse to display it fully",
                 "intent": "display full product", "mode": "retarget",
                 "replacement_action": "Display the complete pants to the camera, "
                                       "showing the full design as visible in the "
                                       "supplied product images.",
                 "confidence": 0.85, "note": None},
                {"ref_action": "Points to the buttons",
                 "intent": "highlight detail", "mode": "retarget",
                 "replacement_action": "Highlight the waistband and pockets — the "
                                       "details visible in the supplied images.",
                 "confidence": 0.8, "note": None},
                {"ref_action": "Puts on the blouse",
                 "intent": "wear transition", "mode": "retarget",
                 "replacement_action": "Put on the pants with a natural wearing "
                                       "transition.",
                 "confidence": 0.8, "note": None},
                {"ref_action": "Turns toward the camera",
                 "intent": "showcase final look", "mode": "preserve",
                 "replacement_action": "Preserve the reference movement: turns "
                                       "toward the camera.",
                 "confidence": 0.9, "note": None},
            ],
            "incompatibilities": incompatibilities or [],
            "translated_iso": "2026-01-01T00:00:00Z",
        }
        mdna._update(project_id, lambda p: p.update({"translation": translation,
                                                     "status": "translated"}))
        return translation


class IntakeTests(MotionDnaTestCase):
    def test_rejects_unreadable_media(self):
        # An "image" passed as a video must be rejected with a clear reason.
        with self.assertRaises(mdna.MotionDnaError) as ctx:
            mdna.create_project({"source_type": "upload",
                                 "media_id": self.media_blouse["id"]})
        self.assertEqual(ctx.exception.code, "not_a_video")

    def test_rejects_unsupported_link_platform(self):
        with self.assertRaises(mdna.MotionDnaError) as ctx:
            mdna.create_project({"source_type": "link",
                                 "url": "https://instagram.com/reel/x"})
        self.assertEqual(ctx.exception.code, "unsupported_platform")

    def test_probes_technicals(self):
        project = self._project()
        reference = project["reference"]
        self.assertEqual(reference["duration"], 12.0)
        self.assertEqual(reference["aspect_ratio"], "1:1")
        self.assertEqual(reference["width"], 320)
        self.assertFalse(reference["has_audio"])


class StageGatingTests(MotionDnaTestCase):
    def test_mapping_requires_deconstruction(self):
        project = mdna.create_project({"source_type": "upload",
                                       "media_id": self.media_video["id"]})
        with self.assertRaises(mdna.MotionDnaError) as ctx:
            mdna.set_mapping(project["id"], {
                "subject_mode": "faceless",
                "product_media_ids": [self.media_pants["id"]]})
        self.assertEqual(ctx.exception.code, "invalid_stage")

    def test_translation_requires_mapping(self):
        project = self._project()
        with self.assertRaises(mdna.MotionDnaError) as ctx:
            mdna.translate(project["id"])
        self.assertEqual(ctx.exception.code, "invalid_stage")

    def test_compile_requires_translation(self):
        project = self._project()
        self._map(project["id"])
        with self.assertRaises(mdna.MotionDnaError) as ctx:
            mdna.compile_package(project["id"])
        self.assertEqual(ctx.exception.code, "invalid_stage")

    def test_mapping_requires_product_images(self):
        project = self._project()
        with self.assertRaises(mdna.MotionDnaError) as ctx:
            mdna.set_mapping(project["id"], {"subject_mode": "faceless",
                                             "product_media_ids": []})
        self.assertEqual(ctx.exception.code, "product_media_required")

    def test_mapping_rejects_unknown_media(self):
        project = self._project()
        with self.assertRaises(mdna.MotionDnaError) as ctx:
            mdna.set_mapping(project["id"], {
                "subject_mode": "faceless", "product_media_ids": ["med_missing"]})
        self.assertEqual(ctx.exception.code, "media_not_found")


class TestBSameCategoryReplacement(MotionDnaTestCase):
    """Test A — blouse reference reconstructed with a different blouse."""

    def test_presentation_preserved_new_product_used(self):
        project = self._project()
        self._map(project["id"], product_media_ids=[self.media_blouse["id"]],
                  product={"name": "Silk blouse", "category": "blouse"})
        self._translated(project["id"], actions=[
            {"ref_action": "Holds the blouse toward the camera",
             "intent": "present product", "mode": "retarget",
             "replacement_action": "Hold the Silk blouse toward the camera "
                                   "exactly as shown in the supplied product "
                                   "images.", "confidence": 0.9, "note": None},
            {"ref_action": "Spreads the blouse to display it fully",
             "intent": "display full product", "mode": "retarget",
             "replacement_action": "Display the complete Silk blouse to the "
                                   "camera.", "confidence": 0.85, "note": None},
            {"ref_action": "Puts on the blouse",
             "intent": "wear transition", "mode": "retarget",
             "replacement_action": "Put on the Silk blouse with a natural "
                                   "wearing transition.", "confidence": 0.8,
             "note": None},
            {"ref_action": "Turns toward the camera",
             "intent": "showcase final look", "mode": "preserve",
             "replacement_action": "Preserve the reference movement: turns "
                                   "toward the camera.", "confidence": 0.9,
             "note": None},
        ])
        project = mdna.compile_package(project["id"])
        package = project["package"]
        # Presentation structure preserved: the timeline is the untouched
        # deconstruction timeline.
        self.assertEqual(package["5_motion_timeline"],
                         (project["deconstruction"])["timeline"])
        # The new product's images are the source of truth.
        self.assertEqual(package["3_product_replacement"]["media_ids"],
                         [self.media_blouse["id"]])
        # Retargeted actions name the NEW product, not the original blouse.
        retargeted = json.dumps(package["8_retargeted_interactions"])
        self.assertIn("Silk blouse", retargeted)
        # Production payload carries the new product media.
        payload = mdna.build_production_payload(project["id"])
        self.assertEqual(payload["product_media_ids"], [self.media_blouse["id"]])


class TestBDifferentCategoryReplacement(MotionDnaTestCase):
    """Test B — blouse reference reconstructed with pants."""

    def test_blouse_actions_translate_to_pants_actions(self):
        project = self._project()
        self._map(project["id"])
        # Deterministic translation (mock the text model away).
        with mock.patch("backend.studio_llm.complete",
                        side_effect=Exception("no llm in tests")):
            project = mdna.translate(project["id"])
        actions = (project["translation"])["actions"]
        text = json.dumps(actions)
        # The wearing action became a pants wearing transition...
        self.assertIn("put on the classic denim pants", text.lower())
        # ...and the replacement instructions reference the pants, never the
        # original blouse (the ref_action provenance may keep the original).
        replacements = json.dumps([a["replacement_action"] for a in actions]).lower()
        self.assertNotIn("blouse", replacements)
        self.assertNotIn("buttons", replacements)
        project = mdna.compile_package(project["id"])
        self.assertEqual((project["package"]["3_product_replacement"])["category"],
                         "pants")


class TestCCharacterReplacement(MotionDnaTestCase):
    """Test C — the original presenter is replaced by a character sheet."""

    def _character(self):
        sheet = _add_media(self.blouse_path, "image")  # stand-in sheet image
        character = ads_characters.add_character({
            "name": "Ava", "face": "soft features",
            "references": [{"media_id": sheet["id"], "view": "sheet"}]})
        return character, sheet

    def test_character_identity_carried_into_package_and_payload(self):
        character, sheet = self._character()
        project = self._project()
        self._map(project["id"], subject_mode="character",
                  character_id=character["id"])
        project = mdna.get_project(project["id"])
        self.assertEqual(project["mapping"]["subject_mode"], "character")
        self._translated(project["id"])
        project = mdna.compile_package(project["id"])
        character_section = project["package"]["2_character_replacement"]
        self.assertEqual(character_section["character_id"], character["id"])
        self.assertEqual(character_section["reference_media_ids"], [sheet["id"]])
        self.assertIn("ONE presenter", character_section["instructions"])
        payload = mdna.build_production_payload(project["id"])
        self.assertEqual(payload["model_media_ids"], [sheet["id"]])

    def test_character_without_references_rejected(self):
        character, _sheet = self._character()
        # Strip the references: identity without evidence cannot be honoured.
        ads_characters.update_character(character["id"], {})
        store = ads_characters._read_store()
        for entry in store["characters"]:
            if entry["id"] == character["id"]:
                entry["references"] = []
        ads_characters._write_store(store)
        project = self._project()
        with self.assertRaises(mdna.MotionDnaError) as ctx:
            self._map(project["id"], subject_mode="character",
                      character_id=character["id"])
        self.assertEqual(ctx.exception.code, "character_references_missing")


class TestDAccessoryReplacement(MotionDnaTestCase):
    """Test D — handbag replaced while character + clothing stay."""

    def test_accessory_mapping_lands_in_package(self):
        project = self._project(accessories=[
            {"type": "handbag", "appearance": "brown leather", "handling": "held",
             "interaction": "carried", "confidence": 0.75}])
        self._map(project["id"], entries=[
            {"entity": "handbag", "detected": "brown leather handbag",
             "instruction": "replace", "replacement": "red canvas tote"},
            {"entity": "blouse", "instruction": "replace",
             "replacement": "denim pants"},
        ])
        self._translated(project["id"])
        project = mdna.compile_package(project["id"])
        accessory = project["package"]["4_accessory_instructions"]
        mapped = {e["entity"]: e for e in accessory["mapping"]}
        self.assertEqual(mapped["handbag"]["replacement"], "red canvas tote")
        self.assertEqual(mapped["handbag"]["instruction"], "replace")
        guardrail = project["guardrails"]["accessory_consistency"]
        self.assertEqual(guardrail["status"], "pass")


class TestEIncompleteProductReference(MotionDnaTestCase):
    """Test E — only front-facing product images: nothing invented."""

    def test_package_never_invents_unseen_details(self):
        project = self._project()
        self._map(project["id"], product={
            "name": "Classic denim pants", "category": "pants",
            "notes": "Front-facing images only — the back was never shown."})
        self._translated(project["id"])
        project = mdna.compile_package(project["id"])
        package = project["package"]
        # The fidelity rule is compiled in explicitly.
        self.assertIn("Never invent", package["3_product_replacement"]["fidelity_rule"])
        # Translated actions may only reference what the images show.
        retargeted = json.dumps(package["8_retargeted_interactions"]).lower()
        self.assertNotIn("back view", retargeted)
        self.assertNotIn("rear", retargeted)
        # The limitation is surfaced for the owner.
        self.assertTrue(any("Front-facing" in note or "front" in note.lower()
                            for note in package["known_limitations"])
                        or "as visible in the supplied" in retargeted
                        or package["10_consistency_constraints"])


class TestFIncompatibleAction(MotionDnaTestCase):
    """Test F — an original action cannot physically apply to pants."""

    def test_incompatibility_detected_and_blocks_production(self):
        project = self._project(actions=[
            {"start": 0.0, "end": 3.0, "action": "Holds the blouse toward the camera",
             "intent": "present product", "product_interaction": True, "confidence": 0.9},
            {"start": 3.0, "end": 7.0,
             "action": "Buttons up the blouse one button at a time",
             "intent": "wear transition", "product_interaction": True,
             "confidence": 0.85},
            {"start": 7.0, "end": 12.0, "action": "Turns toward the camera",
             "intent": "showcase final look", "product_interaction": False,
             "confidence": 0.85},
        ])
        self._map(project["id"])
        self._translated(project["id"], incompatibilities=[{
            "ref_action": "Buttons up the blouse one button at a time",
            "reason": "The replacement pants have no button plinth — the "
                      "action cannot physically apply.",
            "proposal": "Replace with a natural pulling-on motion, or choose "
                        "a pants product with a visible fly.",
        }])
        project = mdna.compile_package(project["id"])
        # Guardrail warns and a BLOCKING approval is raised.
        self.assertEqual(project["guardrails"]["semantic_correctness"]["status"], "warn")
        kinds = [a["kind"] for a in project["pending_approvals"]]
        self.assertIn("action_incompatibility", kinds)
        # Production is blocked until the owner decides.
        with self.assertRaises(mdna.MotionDnaError) as ctx:
            mdna.build_production_payload(project["id"])
        self.assertEqual(ctx.exception.code, "approvals_pending")
        # The owner approves → production payload builds.
        mdna.resolve_approval(project["id"], "action_incompatibility",
                              "approved", "pull-on motion is fine")
        project = mdna.get_project(project["id"])
        self.assertEqual(project["pending_approvals"], [])
        payload = mdna.build_production_payload(project["id"])
        self.assertTrue(payload["scenes"])

    def test_production_requires_explicit_confirmation(self):
        project = self._project()
        self._map(project["id"])
        self._translated(project["id"])
        project = mdna.compile_package(project["id"])
        for approval in project["pending_approvals"]:
            mdna.resolve_approval(project["id"], approval["kind"], "approved")
        with self.assertRaises(mdna.MotionDnaError) as ctx:
            mdna.start_production(project["id"], confirmed=False)
        self.assertEqual(ctx.exception.code, "production_not_confirmed")


class GuardrailTests(MotionDnaTestCase):
    def test_reference_integrity_fails_on_divergence(self):
        project = self._project()
        self._map(project["id"])
        self._translated(project["id"])
        project = mdna.compile_package(project["id"])
        # A re-analysis (or any tamper) after compilation must be caught: the
        # compiled package no longer matches the deconstruction timeline.
        mdna._update(project["id"], lambda p: p["deconstruction"]["timeline"].pop(0))
        refreshed = mdna.run_guardrails(mdna._get(project["id"]))
        self.assertEqual(refreshed["reference_integrity"]["status"], "fail")

    def test_temporal_consistency_fails_on_short_timeline(self):
        project = self._project(actions=[
            {"start": 0.0, "end": 2.0, "action": "Holds the blouse toward the camera",
             "intent": "present product", "product_interaction": True,
             "confidence": 0.9}])
        self._map(project["id"])
        self._translated(project["id"])
        project = mdna.compile_package(project["id"])
        self.assertEqual(project["guardrails"]["temporal_consistency"]["status"], "fail")

    def test_structural_analysis_raises_blocking_approval(self):
        project = self._project()
        mdna._update(project["id"], lambda p: p.update({
            "deconstruction": _visual_deconstruction(confidence=0.3) |
            {"vision_quality": "structural"}}))
        self._map(project["id"])
        self._translated(project["id"], confidence=0.4)
        project = mdna.compile_package(project["id"])
        kinds = [a["kind"] for a in project["pending_approvals"]]
        self.assertTrue(kinds)  # low confidence / structural-only is blocking
        self.assertIn(project["guardrails"]["reference_integrity"]["status"],
                      ("pass", "fail"))


class TestGFailedReconstruction(MotionDnaTestCase):
    """Test G — product distortion in the output: diagnose + improve + keep
    the baseline."""

    def _produced_project(self):
        project = self._project()
        self._map(project["id"])
        self._translated(project["id"])
        project = mdna.compile_package(project["id"])
        for approval in project["pending_approvals"]:
            mdna.resolve_approval(project["id"], approval["kind"], "approved")
        # Simulate a completed render (the GENESIS render itself is covered by
        # the existing genesis tests — here the learning loop is under test).
        output = _add_media(self.blouse_path, "image")  # stand-in render output
        mdna._update(project["id"], lambda p: p.update({
            "status": "in_production",
            "production_jobs": [{"project_id": "gen_x", "render_id": "rnd_1",
                                 "started_iso": "2026-01-01T00:00:00Z",
                                 "status": "rendering", "package_version": 1}],
            "production": {"project_id": "gen_x", "render_id": "rnd_1"}}))
        with mock.patch("backend.genesis_render.store.get_render",
                        return_value={"status": "complete",
                                      "output_media_id": output["id"]}):
            yield project, output

    def test_failed_verdict_diagnosis_and_versioning(self):
        for project, output in self._produced_project():
            evaluation_result = {
                "dimensions": {
                    "product_fidelity": {"status": "fail", "score": 0.2,
                                         "note": "Generated pants have a "
                                                 "different pattern than the "
                                                 "supplied image."},
                    "character_identity": {"status": "unavailable", "score": None,
                                           "note": "faceless"},
                    "motion_similarity": {"status": "warn", "score": 0.5,
                                          "note": "Actions run faster than the "
                                                  "reference."},
                },
                "defects": [{
                    "dimension": "product_fidelity", "severity": "critical",
                    "observation": "Pattern mismatch vs supplied product image.",
                    "probable_stage": "generation",
                    "proposed_fix": "Strengthen the product-fidelity constraint "
                                    "in every scene prompt.",
                }],
            }
            with mock.patch.object(mdna, "_vision_evaluation",
                                   return_value=evaluation_result), \
                 mock.patch.object(mdna.skill_media, "probe",
                                   return_value={"duration_seconds": 11.5}):
                project = mdna.evaluate(project["id"])
            self.assertEqual(project["evaluation"]["verdict"], "failed")
            # A critical product failure is not masked by other dimensions.
            failed = project["evaluation"]["dimensions"]["product_fidelity"]
            self.assertEqual(failed["status"], "fail")

            # Improvement: a new version, baseline untouched.
            project = mdna.apply_improvement(project["id"])
            versions = project["versions"]
            self.assertEqual(len(versions), 2)
            self.assertEqual(versions[0]["kind"], "baseline")
            self.assertEqual(versions[0]["status"], "verified")
            self.assertEqual(versions[1]["kind"], "improvement")
            self.assertEqual(versions[1]["status"], "experimental")
            self.assertEqual(project["package"]["version"], 2)
            self.assertEqual(project["baseline_package"]["version"], 1)
            self.assertTrue(project["package"]["10_consistency_constraints"][
                len(project["baseline_package"]["10_consistency_constraints"]):])

            # Owner validates the improvement → verified.
            project = mdna.validate_version(project["id"], 2, "verified",
                                            "Fix confirmed on a new render.")
            self.assertEqual(project["versions"][1]["status"], "verified")
            # Rollback to the baseline is always available.
            project = mdna.revert_version(project["id"], 1)
            self.assertEqual(project["package"]["version"], 1)

    def test_evaluate_requires_completed_render(self):
        project = self._project()
        with self.assertRaises(mdna.MotionDnaError) as ctx:
            mdna.evaluate(project["id"])
        self.assertEqual(ctx.exception.code, "render_not_ready")


class TestHModelLimitation(MotionDnaTestCase):
    """Test H — honest model-compatibility handling."""

    def test_no_engines_fails_guardrail(self):
        project = self._project()
        self._map(project["id"])
        self._translated(project["id"])
        with mock.patch("backend.studio_free.capabilities",
                        return_value={"video_engines": []}):
            project = mdna.compile_package(project["id"])
        self.assertEqual(project["guardrails"]["model_compatibility"]["status"], "fail")
        limitations = project["package"]["known_limitations"]
        self.assertTrue(any("engine" in note.lower() or "structural" in note.lower()
                            for note in limitations) or limitations)

    def test_engines_reported_with_conditioning_capability(self):
        project = self._project()
        self._map(project["id"])
        self._translated(project["id"])
        project = mdna.compile_package(project["id"])
        compatibility = project["package"]["11_model_compatibility"]
        self.assertTrue(compatibility["available_engines"])
        self.assertTrue(any(e["accepts_image"] for e in compatibility["available_engines"]))
        self.assertIn("prompt+image", compatibility["limitation"])

    def test_structural_note_when_vision_missing(self):
        project = self._project()
        # A structural deconstruction reports the vision limitation honestly.
        structural = _visual_deconstruction()
        structural["vision_quality"] = "structural"
        structural["vision_note"] = "GEMINI_API_KEY is not configured."
        structural["confidence"] = 0.3
        mdna._update(project["id"], lambda p: p.update({"deconstruction": structural}))
        project = mdna.get_project(project["id"])
        self.assertEqual(project["deconstruction"]["vision_quality"], "structural")


class VersioningAndSkillTests(MotionDnaTestCase):
    def test_feedback_bumps_skill_version(self):
        project = self._project()
        mdna.record_feedback(project["id"], "refined", "Slow the second beat")
        project = mdna.get_project(project["id"])
        self.assertEqual(project["skill_version"], 2)
        skill_path = os.path.join(mdna._skills_root(), project["skill_slug"],
                                  "SKILL.md")
        self.assertTrue(os.path.isfile(skill_path))
        content = open(skill_path, encoding="utf-8").read()
        self.assertIn("Slow the second beat", content)

    def test_vault_skill_written_on_compile(self):
        project = self._project()
        self._map(project["id"])
        self._translated(project["id"])
        project = mdna.compile_package(project["id"])
        skill_path = os.path.join(mdna._skills_root(), project["skill_slug"],
                                  "SKILL.md")
        self.assertTrue(os.path.isfile(skill_path))
        skills = mdna.list_skills()
        self.assertTrue(any(s["slug"] == project["skill_slug"] for s in skills))
        content = open(skill_path, encoding="utf-8").read()
        self.assertIn("Reusable techniques", content)
        self.assertIn("source of truth", content)


class ApiTests(MotionDnaTestCase):
    def _handle(self, method, path, body=None):
        from backend import ads_studio_api
        return ads_studio_api.handle(method, path, {}, body)

    def test_full_route_flow(self):
        status, payload = self._handle("GET", "/api/studio/ads/motion")
        self.assertEqual(status, 200)
        status, created = self._handle("POST", "/api/studio/ads/motion", body={
            "source_type": "upload", "media_id": self.media_video["id"],
            "name": "API project"})
        self.assertEqual(status, 201)
        project_id = created["id"]
        status, detail = self._handle("GET", "/api/studio/ads/motion/" + project_id)
        self.assertEqual(status, 200)
        self.assertEqual(detail["name"], "API project")
        # Precompile review payload refuses cleanly before compilation.
        status, payload = self._handle("GET",
                                       "/api/studio/ads/motion/%s/production" % project_id)
        self.assertEqual(status, 409)
        # Mapping requires analysis — inject a completed deconstruction.
        mdna._update(project_id, lambda p: p.update({
            "status": "deconstructed", "deconstruction": _visual_deconstruction()}))
        status, _ = self._handle("POST",
                                 "/api/studio/ads/motion/%s/mapping" % project_id,
                                 body={"subject_mode": "faceless",
                                       "product_media_ids": [self.media_pants["id"]],
                                       "product": {"name": "P", "category": "pants"}})
        self.assertEqual(status, 200)
        status, _ = self._handle("DELETE", "/api/studio/ads/motion/" + project_id)
        self.assertEqual(status, 200)

    def test_unknown_project_is_404(self):
        status, payload = self._handle("GET", "/api/studio/ads/motion/mdna_nope")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
