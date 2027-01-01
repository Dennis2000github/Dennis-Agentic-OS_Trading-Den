"""Tests for the shared voiceover provider/model/voice resolution + synthesis.

Run:  python3 -m unittest tests.test_voiceover_selection

Covers live-studio → snapshot → legacy edge precedence, visible fallback
warnings, non-edge synthesis via the centralized TTS router with estimated
word timing/SRT, and runtime fallback to Edge TTS.
"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import tts as dennis_tts  # noqa: E402
from backend import youtube_production as yp  # noqa: E402


def _project(snapshot=None):
    return {
        "id": "gp_1",
        "division": "youtube",
        "title": "Voiceover test",
        "source": {"config_snapshot": snapshot or {}},
    }


class ResolveVoiceoverSelectionTests(unittest.TestCase):
    def test_live_studio_selection_wins_when_available(self):
        cfg = {
            "global_default_provider": "kokoro",
            "global_default_model_id": "kokoro-v1.0",
            "studios": {"youtube": {
                "provider": "elevenlabs",
                "model_id": "eleven_multilingual_v2",
                "voice_id": "pNInz6obpgDQGcFmaJgB",
            }},
        }
        with mock.patch.object(dennis_tts, "load_config", return_value=cfg), \
             mock.patch.object(dennis_tts, "provider_available",
                               side_effect=lambda pid: pid == "elevenlabs"), \
             mock.patch.object(dennis_tts, "resolve_voice",
                               return_value=("pNInz6obpgDQGcFmaJgB", None)):
            sel = yp.resolve_voiceover_selection(
                _project({"voice": "en-US-TestVoiceNeural"}))
        self.assertEqual(sel["provider"], "elevenlabs")
        self.assertEqual(sel["model_id"], "eleven_multilingual_v2")
        self.assertEqual(sel["voice_id"], "pNInz6obpgDQGcFmaJgB")
        self.assertEqual(sel["source"], "studio_config")
        self.assertFalse(sel["fallback"])
        self.assertIsNone(sel["warning"])

    def test_unavailable_live_falls_back_to_snapshot_tts_with_warning(self):
        cfg = {
            "global_default_provider": "kokoro",
            "studios": {"youtube": {
                "provider": "fish", "model_id": "s2.1-pro-free",
                "voice_id": None,
            }},
        }
        snapshot = {
            "voice": "en-US-TestVoiceNeural",
            "tts": {
                "provider": "elevenlabs",
                "model_id": "eleven_multilingual_v2",
                "voice_id": "voice-el",
            },
        }
        with mock.patch.object(dennis_tts, "load_config", return_value=cfg), \
             mock.patch.object(dennis_tts, "provider_available",
                               side_effect=lambda pid: pid == "elevenlabs"), \
             mock.patch.object(dennis_tts, "resolve_voice",
                               return_value=(None, None)):
            sel = yp.resolve_voiceover_selection(_project(snapshot))
        self.assertEqual(sel["provider"], "elevenlabs")
        self.assertEqual(sel["model_id"], "eleven_multilingual_v2")
        self.assertEqual(sel["voice_id"], "voice-el")
        self.assertEqual(sel["source"], "snapshot_tts")
        self.assertTrue(sel["fallback"])
        self.assertIn("Fish Audio", sel["warning"])
        self.assertIn("falling back", sel["warning"])

    def test_legacy_snapshot_voice_maps_to_edge(self):
        cfg = {
            "global_default_provider": "kokoro",
            "studios": {"youtube": {"provider": "fish", "model_id": None,
                                    "voice_id": None}},
        }
        with mock.patch.object(dennis_tts, "load_config", return_value=cfg), \
             mock.patch.object(dennis_tts, "provider_available",
                               side_effect=lambda pid: pid == "edge"), \
             mock.patch.object(dennis_tts, "resolve_voice",
                               return_value=(None, None)):
            sel = yp.resolve_voiceover_selection(
                _project({"voice": "en-US-TestVoiceNeural"}))
        self.assertEqual(sel["provider"], "edge")
        self.assertEqual(sel["model_id"], "edge-multilingual")
        self.assertEqual(sel["voice_id"], "en-US-TestVoiceNeural")
        self.assertEqual(sel["source"], "snapshot_voice")
        self.assertTrue(sel["fallback"])
        self.assertIn("falling back", sel["warning"])

    def test_voiceover_snapshot_shape(self):
        with mock.patch.object(yp, "resolve_voiceover_selection", return_value={
                "provider": "edge",
                "model_id": "edge-neural",
                "voice_id": "en-US-AvaMultilingualNeural"}) as resolve:
            snap = yp.voiceover_snapshot(
                studio="youtube", fallback_voice="en-US-TestVoiceNeural")
        self.assertEqual(snap, {
            "provider": "edge",
            "model_id": "edge-neural",
            "voice_id": "en-US-AvaMultilingualNeural",
        })
        resolve.assert_called_once()


class SynthesizeVoiceoverTests(unittest.TestCase):
    def test_non_edge_provider_uses_tts_router_and_builds_syllable_timing(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        calls = {}

        def fake_generate(text, **kwargs):
            calls.update(kwargs)
            calls["text"] = text
            return b"RIFF" + b"\x00" * 64, "audio/wav", 24000, {
                "provider": "elevenlabs",
                "voice_id": "voice-el",
                "model_id": "eleven_multilingual_v2",
            }

        with mock.patch.object(dennis_tts, "generate", side_effect=fake_generate), \
             mock.patch.object(yp, "_probe_audio_duration", return_value=None):
            res = yp.synthesize_voiceover(
                "Tax season is here for small business owners.",
                {"provider": "elevenlabs",
                 "model_id": "eleven_multilingual_v2",
                 "voice_id": "voice-el"},
                out_dir=tmp.name)
        self.assertEqual(calls.get("provider_override"), "elevenlabs")
        self.assertEqual(calls.get("model_id"), "eleven_multilingual_v2")
        self.assertEqual(calls.get("voice_id"), "voice-el")
        self.assertEqual(res["provider"], "elevenlabs")
        self.assertEqual(res["engine"], "elevenlabs")
        self.assertEqual(res["model_id"], "eleven_multilingual_v2")
        self.assertEqual(res["voice"], "voice-el")
        self.assertTrue(os.path.isfile(res["audio_path"]))
        self.assertIn("-->", res["srt"])
        with open(res["out_timing"], encoding="utf-8") as handle:
            timing = json.load(handle)
        self.assertEqual(timing["timing_mode"], "syllable_fallback")
        self.assertGreater(timing["word_count"], 0)
        self.assertIn("syllable_fallback",
                      {w["source"] for w in timing["words"]})
        self.assertTrue(os.path.isfile(res["out_srt"]))

    def test_runtime_failure_falls_back_to_edge_with_warning(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        audio_path = os.path.join(tmp.name, "voice.mp3")
        with open(audio_path, "wb") as handle:
            handle.write(b"mp3")
        srt_path = os.path.join(tmp.name, "captions.srt")
        with open(srt_path, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,000\nHello there.\n")
        edge_result = {
            "ok": True,
            "voice": "en-US-TestVoiceNeural",
            "audio_path": audio_path,
            "out_dir": tmp.name,
            "out_srt": srt_path,
            "duration_estimate_s": 1.5,
        }
        project = _project({"voice": "en-US-TestVoiceNeural"})

        def fake_generate(text, **kwargs):
            raise dennis_tts.TTSError("ElevenLabs request failed: 500")

        with mock.patch.object(yp, "resolve_voiceover_selection", return_value={
                "provider": "elevenlabs",
                "model_id": "eleven_multilingual_v2",
                "voice_id": "voice-el",
                "warning": None,
                "source": "studio_config"}), \
             mock.patch.object(dennis_tts, "generate", side_effect=fake_generate), \
             mock.patch.object(dennis_tts, "provider_available",
                               return_value=True), \
             mock.patch.object(yp, "generate_voiceover",
                               return_value=edge_result):
            res = yp.synthesize_project_voiceover(
                project, "Hello there.", out_dir=tmp.name)
        self.assertEqual(res["provider"], "edge")
        self.assertEqual(res["engine"], "edge-tts")
        self.assertEqual(res["model_id"], "edge-multilingual")
        self.assertEqual(res["voice"], "en-US-TestVoiceNeural")
        self.assertTrue(any("fell back to Edge TTS" in w
                            for w in res["warnings"]))
        self.assertIn("-->", res["srt"])


if __name__ == "__main__":
    unittest.main()
