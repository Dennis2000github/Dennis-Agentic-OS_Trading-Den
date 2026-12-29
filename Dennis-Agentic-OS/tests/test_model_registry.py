"""Tests for the central text-model registry, framework router and sources.

Phases 4-9: provider-grouped catalog, preference hierarchy, free-first routing
with honest exhaustion, paid opt-in enforcement and the HTTP routes. Live
providers are mocked; no network calls and no spending happen in tests.

Run:  python3 -m unittest tests.test_model_registry
"""

import json
import os
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import cosmos_api  # noqa: E402
from backend import cosmos_common as common  # noqa: E402
from backend import cosmos_model_sources as sources  # noqa: E402
from backend import framework_router  # noqa: E402
from backend import scribe  # noqa: E402
from backend import scribe_benchmark  # noqa: E402
from backend import text_model_registry as registry  # noqa: E402


class ModelTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.cosmos_dir = os.path.join(self.dir, "cosmos")
        self.scribe_dir = os.path.join(self.cosmos_dir, "scribe")
        self.patches = [
            mock.patch.object(common, "COSMOS_DIR", self.cosmos_dir),
            mock.patch.object(common, "CONFIG_FILE", os.path.join(self.cosmos_dir, "config.json")),
            mock.patch.object(common, "EXECUTIONS_FILE", os.path.join(self.cosmos_dir, "executions.json")),
            mock.patch.object(common, "RECOMMENDATIONS_FILE", os.path.join(self.cosmos_dir, "recommendations.json")),
            mock.patch.object(common, "ADS_BACKLOG_FILE", os.path.join(self.cosmos_dir, "ads", "backlog.json")),
            mock.patch.object(framework_router, "HISTORY_FILE", os.path.join(self.cosmos_dir, "router", "history.json")),
            mock.patch.object(sources, "STATE_FILE", os.path.join(self.cosmos_dir, "models", "state.json")),
            mock.patch.object(sources, "MODELS_DIR", os.path.join(self.cosmos_dir, "models")),
            mock.patch.object(sources, "OPENCODE_AUTH_FILE", os.path.join(self.dir, "auth.json")),
            mock.patch.object(framework_router.cosmos_llm, "LLM_FILE", os.path.join(self.cosmos_dir, "llm.json")),
            mock.patch.object(scribe, "SCRIBE_DIR", self.scribe_dir),
            mock.patch.object(scribe, "RUNS_FILE", os.path.join(self.scribe_dir, "runs.json")),
            mock.patch.object(scribe, "RECORDS_FILE", os.path.join(self.scribe_dir, "records.json")),
            mock.patch.object(scribe, "ARTIFACTS_DIR", os.path.join(self.scribe_dir, "artifacts")),
            mock.patch.object(scribe_benchmark, "BENCHMARKS_FILE", os.path.join(self.scribe_dir, "benchmarks.json")),
        ]
        for patch in self.patches:
            patch.start()
        # CLI/API status caches are process-global; isolate every test.
        sources._status_cache.clear()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        sources._status_cache.clear()
        self.tmp.cleanup()

    def write_auth(self, providers):
        with open(self.patches[8]._new_kwargs["new"] if False else os.path.join(self.dir, "auth.json"), "w") as fh:
            json.dump({name: {"key": "k-" + name, "type": "api"} for name in providers}, fh)

    @staticmethod
    def patch_catalog(rows):
        return mock.patch.object(sources, "_catalog_models", return_value=(rows, None))

    @staticmethod
    def patch_gemini_models(models):
        """Patch the Gemini API status source to a configured state."""
        def fake_status(probe=False):
            return {
                "available": True,
                "models": [{"id": mid, "name": mid, "context_window": 1_000_000,
                            "tools": None, "methods": ["generateContent"]}
                           for mid in models],
                "quota": "free tier",
            }
        return mock.patch.object(sources, "gemini_api_status", side_effect=fake_status)


class ModelSourceTests(ModelTestBase):
    def test_claude_entries_are_three_distinct_visible_rows(self):
        with mock.patch.object(sources, "antigravity_status", return_value={
            "available": True, "models": [{"id": "gemini-helium-high", "name": "Helium"}],
        }):
            entries = sources.claude_entries()
        self.assertEqual([entry["id"] for entry in entries],
                         ["claude-free-web", "claude-api", "claude-via-antigravity"])
        web = entries[0]
        self.assertEqual(web["billing"], "web_only")
        self.assertFalse(web["available"])
        self.assertIn("never", web["reason"].lower())
        api_entry = entries[1]
        self.assertEqual(api_entry["billing"], "paid")
        self.assertFalse(api_entry["available"])
        self.assertIn("No verified Anthropic API credential", api_entry["reason"])
        via_agy = entries[2]
        self.assertFalse(via_agy["available"])
        self.assertIn("only gemini-helium-high", via_agy["reason"])

    def test_claude_via_antigravity_available_only_when_agy_lists_claude(self):
        with mock.patch.object(sources, "antigravity_status", return_value={
            "available": True, "models": [{"id": "claude-opus-5.5", "name": "Opus"}],
        }):
            entries = sources.claude_entries()
        self.assertTrue(entries[2]["available"])
        self.assertIsNone(entries[2]["reason"])

    def test_antigravity_quota_parsing(self):
        fake_ctx_output = (0, "Gemini Models\tWeekly Limit Remaining\t0%\t2027-01-02T13:30:13Z\n", "")
        fake_models = (0, "gemini-helium-high\tGemini Helium High\ngemini-4-hydrogen-xhigh\tHydrogen XHigh\n", "")
        with mock.patch.object(sources, "_cli_ctx") as ctx:
            ctx.return_value.exec.side_effect = lambda argv, cwd=None, timeout=30: (
                fake_models if argv[:2] == ["agy", "models"] else fake_ctx_output)
            status = sources.antigravity_status()
        self.assertEqual(len(status["models"]), 2)
        self.assertEqual(status["quota"]["weekly_limit_remaining_percent"], 0)
        self.assertEqual(status["quota"]["resets_at"], "2027-01-02T13:30:13Z")
        self.assertTrue(status["quota"]["exhausted"])
        self.assertFalse(status["available"])
        self.assertIn("2027-01-02", status["reason"])
        self.assertTrue(status["separate_from_gemini_api"])

    def test_gemini_api_status_probes_real_models_endpoint(self):
        payload = {
            "models": [
                {"name": "models/gemini-2.5-flash", "displayName": "Gemini 2.5 Flash",
                 "inputTokenLimit": 1048576, "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/text-embedding-004", "displayName": "Embedding",
                 "inputTokenLimit": 2048, "supportedGenerationMethods": ["embedContent"]},
            ],
        }
        response = mock.MagicMock()
        response.read.return_value = json.dumps(payload).encode()
        response.__enter__.return_value = response
        response.__exit__.return_value = False
        with mock.patch.object(sources.studio_free, "google_api_key", return_value="key"), \
                mock.patch.object(sources.urllib.request, "urlopen", return_value=response):
            status = sources.gemini_api_status(probe=True)
        self.assertTrue(status["available"])
        self.assertEqual([m["id"] for m in status["models"]], ["gemini-2.5-flash"])
        self.assertEqual(status["models"][0]["context_window"], 1048576)
        state = sources._source_state("gemini_api")
        self.assertEqual(state["models_count"], 1)

    def test_gemini_api_status_without_key(self):
        with mock.patch.object(sources.studio_free, "google_api_key", return_value=""):
            status = sources.gemini_api_status()
        self.assertFalse(status["available"])
        self.assertIn("No Gemini API key", status["reason"])

    def test_cli_provider_status_uses_presence_only_auth(self):
        self.write_auth(["groq"])
        rows = [
            {"id": "groq/openai/gpt-oss-120b", "provider": "groq"},
            {"id": "opencode/big-pickle", "provider": "opencode"},
        ]
        with self.patch_catalog(rows):
            groq = sources.cli_provider_status("groq", "Groq", "free_tier")
            nvidia = sources.cli_provider_status("nvidia", "NVIDIA", "free_tier")
        self.assertTrue(groq["available"])
        self.assertEqual(groq["models_count"], 1)
        self.assertEqual(groq["free_models"], ["groq/openai/gpt-oss-120b"])
        self.assertIn("secrets never read out", groq["credential_source"])
        self.assertFalse(nvidia["available"])
        self.assertIn("No OpenCode credential", nvidia["reason"])

    def test_status_excludes_ollama_and_reports_policy(self):
        rows = [
            {"id": "ollama-cloud/gpt-oss", "provider": "ollama-cloud"},
            {"id": "opencode/mimo-v2.6-flash-free", "provider": "opencode"},
        ]
        with self.patch_catalog(rows), \
                mock.patch.object(sources, "antigravity_status", return_value={"available": False, "models": [], "quota": None}), \
                mock.patch.object(sources, "claude_entries", return_value=[]), \
                mock.patch.object(sources, "gemini_api_status", return_value={"available": False, "models": []}), \
                mock.patch.object(sources, "cli_provider_status", return_value={"available": False, "models": []}):
            payload = sources.status()
        self.assertIn("ollama", payload["excluded"])
        self.assertTrue(all(not mid.startswith("ollama") for mid in
                            [m["id"] for m in payload["free_cli_models"]]))
        self.assertTrue(payload["policy"]["free_first"])
        self.assertFalse(payload["policy"]["silent_paid_fallback"])
        self.assertTrue(payload["policy"]["never_treat_web_as_api"])


class RegistryTests(ModelTestBase):
    def test_catalog_groups_providers_and_excludes_ollama(self):
        rows = [
            {"id": "ollama-cloud/x", "provider": "ollama-cloud"},
            {"id": "opencode/big-pickle", "provider": "opencode"},
            {"id": "opencode/mimo-v2.6-flash-free", "provider": "opencode"},
            {"id": "groq/openai/gpt-oss-120b", "provider": "groq"},
        ]
        with self.patch_catalog(rows), self.patch_gemini_models(["gemini-2.5-flash"]), \
                mock.patch.object(sources, "antigravity_status", return_value={
                    "available": True,
                    "models": [{"id": "gemini-helium-high", "name": "Helium"}],
                    "quota": {"weekly_limit_remaining_percent": 40, "resets_at": "2027-01-02T00:00:00Z"},
                }):
            catalog = registry.catalog()
        ids = {row["id"] for group in catalog["groups"] for row in group["models"]}
        self.assertNotIn("ollama-cloud/x", ids)
        self.assertIn("opencode/mimo-v2.6-flash-free", ids)
        self.assertIn("gemini-2.5-flash", ids)
        self.assertIn("gemini-helium-high", ids)
        self.assertIn("claude-free-web", ids)  # disabled entries stay visible
        groups = {group["id"]: group for group in catalog["groups"]}
        self.assertEqual(groups["google"]["models"][0]["context_window"], 1_000_000)
        self.assertEqual(groups["google-deepmind"]["models"][0]["quota"],
                         "40% weekly limit remaining, resets 2027-01-02T00:00:00Z")
        claude_ids = {row["id"] for row in groups["anthropic"]["models"]}
        self.assertEqual(claude_ids, {"claude-free-web", "claude-api", "claude-via-antigravity"})
        # The gemini row is a real candidate in the free-first chain.
        self.assertIn("gemini-2.5-flash", catalog["free_first_default_chain"])
        self.assertEqual(catalog["policy"]["allow_paid_default"], False)

    def test_owner_dropdown_selection_pins_any_free_or_paid_model(self):
        """The existing per-division dropdown (cosmos_llm) is the only selector."""
        from backend import cosmos_llm

        cosmos_llm.configure("polaris", "youtube", "opencode", "openai/gpt-5.6")
        rows = [{"id": "openai/gpt-5.6", "provider": "openai"}]
        with self.patch_catalog(rows):
            resolved = cosmos_llm.resolve("polaris", "youtube")
        self.assertEqual(resolved["model"], "openai/gpt-5.6")
        self.assertEqual(resolved["agent_id"], "opencode")

        # Free selection works the same way.
        cosmos_llm.configure("polaris", "ads", "opencode", "opencode/mimo-v2.6-flash-free")
        resolved = cosmos_llm.resolve("polaris", "ads")
        self.assertEqual(resolved["model"], "opencode/mimo-v2.6-flash-free")


class FrameworkRouterTests(ModelTestBase):
    def _ok(self, model_id="opencode/bench-free"):
        return {
            "content": "ROUTER OK",
            "model": model_id,
            "agent_id": "opencode",
            "provider": "opencode",
            "billing": "free",
            "usage": {"total_tokens": 5},
        }

    def test_free_first_chain_falls_back_with_context_preserved(self):
        calls = []

        def fake_complete(cleaned, model_id=None, agent_id=None, **kwargs):
            calls.append({"model": model_id, "messages": [dict(m) for m in cleaned]})
            if model_id == "opencode/first-free":
                raise studio_llm_error("llm_request_failed", "rate limited")
            return self._ok(model_id)

        with mock.patch.object(framework_router.studio_llm, "complete", side_effect=fake_complete), \
                mock.patch.object(framework_router, "_gemini_candidate_models", return_value=[]), \
                mock.patch.object(framework_router, "_opencode_free_models",
                                  return_value=["opencode/first-free", "opencode/second-free"]):
            result = framework_router.complete(
                task="scribe.hook_writing", role="scribe", intelligence="polaris", division="youtube",
                messages=[{"role": "user", "content": "Write the hook."}],
            )
        self.assertEqual(result["model"], "opencode/second-free")
        self.assertEqual(result["routing"]["policy"], "free_first")
        self.assertTrue(result["routing"]["fallback_used"])
        self.assertTrue(result["routing"]["context_preserved"])
        attempts = result["routing"]["attempts"]
        self.assertEqual([(a["model"], a["ok"]) for a in attempts],
                         [("opencode/first-free", False), ("opencode/second-free", True)])
        # Same messages reached both candidates (context-preserving fallback).
        self.assertEqual(calls[0]["messages"], calls[1]["messages"])
        self.assertIn("Write the hook.", calls[1]["messages"][0]["content"])
        # Failures and successes land in the router history and source state.
        self.assertEqual(framework_router.history()["count"], 1)
        self.assertTrue(framework_router.history()["entries"][0]["ok"])
        state = sources._source_state("opencode")
        self.assertEqual(state["last_model"], "opencode/second-free")

    def test_exhaustion_raises_without_silent_paid_fallback(self):
        with mock.patch.object(framework_router.studio_llm, "complete",
                               side_effect=studio_llm_error("llm_timeout", "too slow")), \
                mock.patch.object(framework_router, "_gemini_candidate_models", return_value=[]), \
                mock.patch.object(framework_router, "_opencode_free_models",
                                  return_value=["opencode/slow-free"]):
            with self.assertRaises(common.CosmosError) as ctx:
                framework_router.complete(
                    task="scribe.narrative_draft", role="scribe",
                    messages=[{"role": "user", "content": "draft"}],
                )
        self.assertEqual(ctx.exception.code, "free_options_exhausted")
        self.assertEqual(ctx.exception.status, 503)
        attempts = ctx.exception.detail["attempts"]
        self.assertEqual(len(attempts), 1)
        self.assertEqual(attempts[0]["error"]["code"], "llm_timeout")
        entry = framework_router.history()["entries"][0]
        self.assertFalse(entry["ok"])
        self.assertEqual(entry["error"]["code"], "free_options_exhausted")
        # studio_llm.complete was called exactly once — no paid attempt followed.
        self.assertEqual(entry["attempts"][0]["model"], "opencode/slow-free")

    def test_requested_paid_model_runs_when_explicitly_pinned(self):
        """An explicitly requested model (the owner's dropdown pick) may be paid."""
        rows = [{"id": "openai/gpt-5.6", "provider": "openai"}]
        with self.patch_catalog(rows):
            with mock.patch.object(framework_router.studio_llm, "complete",
                                   return_value=self._ok("openai/gpt-5.6")):
                result = framework_router.complete(
                    task="t", messages=[{"role": "user", "content": "hi"}],
                    requested_model="openai/gpt-5.6",
                )
        self.assertEqual(result["model"], "openai/gpt-5.6")
        self.assertEqual(result["billing"], "paid")
        self.assertEqual(result["routing"]["attempts"][0]["origin"], "requested")

    def test_requested_web_only_model_is_refused(self):
        with self.assertRaises(common.CosmosError) as ctx:
            framework_router.complete(
                task="t", messages=[{"role": "user", "content": "hi"}],
                requested_model="claude-free-web",
            )
        self.assertEqual(ctx.exception.code, "web_only_model")

    def test_owner_dropdown_selection_is_used_before_free_first(self):
        from backend import cosmos_llm

        cosmos_llm.configure("polaris", "youtube", "opencode", "opencode/pinned-free")
        seen = []

        def fake_complete(cleaned, model_id=None, agent_id=None, **kwargs):
            seen.append(model_id)
            if model_id != "opencode/pinned-free":
                raise studio_llm_error("llm_request_failed", "nope")
            return self._ok(model_id)

        rows = [{"id": "opencode/pinned-free", "provider": "opencode"}]
        with self.patch_catalog(rows), \
                mock.patch.object(framework_router.studio_llm, "complete", side_effect=fake_complete), \
                mock.patch.object(framework_router, "_gemini_candidate_models", return_value=[]), \
                mock.patch.object(framework_router, "_opencode_free_models",
                                  return_value=["opencode/fallback-free"]):
            result = framework_router.complete(
                task="scribe.brief_intake", role="scribe", intelligence="polaris", division="youtube",
                messages=[{"role": "user", "content": "x"}],
            )
        self.assertEqual(result["model"], "opencode/pinned-free")
        self.assertEqual(result["routing"]["attempts"][0]["origin"], "owner_dropdown")

    def test_auto_flows_stay_free_first_without_a_dropdown_selection(self):
        with mock.patch.object(framework_router.studio_llm, "complete",
                               side_effect=studio_llm_error("llm_timeout", "too slow")), \
                mock.patch.object(framework_router, "_gemini_candidate_models", return_value=[]), \
                mock.patch.object(framework_router, "_opencode_free_models", return_value=[]):
            with self.assertRaises(common.CosmosError) as ctx:
                framework_router.complete(
                    task="scribe.narrative_draft", role="scribe", intelligence="scribe",
                    messages=[{"role": "user", "content": "draft"}],
                )
        self.assertEqual(ctx.exception.code, "free_options_exhausted")

    def test_gemini_api_candidate_runs_through_openai_compatible_adapter(self):
        payload = {"choices": [{"message": {"content": "GEMINI OK"}}], "usage": {"total_tokens": 3}}
        with mock.patch.object(framework_router, "_gemini_candidate_models",
                               return_value=["gemini-2.5-flash"]), \
                mock.patch.object(framework_router, "_opencode_free_models", return_value=[]), \
                mock.patch.object(framework_router.studio_http, "request_json", return_value=payload) as request_json, \
                mock.patch.object(framework_router.studio_free, "google_api_key", return_value="key"):
            result = framework_router.complete(
                task="t", role="scribe", messages=[{"role": "user", "content": "x"}],
            )
        self.assertEqual(result["model"], "gemini-2.5-flash")
        self.assertEqual(result["provider"], "google")
        self.assertEqual(result["billing"], "free_tier")
        self.assertEqual(result["content"], "GEMINI OK")
        url = request_json.call_args[0][1]
        self.assertIn("/openai/chat/completions", url)

    def test_router_status_reports_policy_and_chain(self):
        with mock.patch.object(framework_router, "_gemini_candidate_models", return_value=[]), \
                mock.patch.object(framework_router, "_opencode_free_models", return_value=[]):
            status = framework_router.status()
        self.assertEqual(status["policy"], "free_first")
        self.assertFalse(status["silent_paid_fallback"])
        self.assertEqual(status["default_chain"], [])


def studio_llm_error(code, message):
    from backend import studio_llm

    return studio_llm.LLMError(code, message, 502)


class ModelsHttpTests(ModelTestBase):
    def test_legacy_registry_endpoints_are_gone(self):
        status, _payload = cosmos_api.handle("GET", "/api/cosmos/models")
        self.assertEqual(status, 404)
        status, _payload = cosmos_api.handle("GET", "/api/cosmos/models/preferences")
        self.assertEqual(status, 404)
        status, _payload = cosmos_api.handle("GET", "/api/cosmos/router")
        self.assertEqual(status, 404)

    def test_scribe_still_exposed_as_shared_capability(self):
        status, payload = cosmos_api.handle("GET", "/api/cosmos/scribe", {"agent_id": ["quasar"]})
        self.assertEqual(status, 200)
        self.assertTrue(payload["shared"])
        self.assertEqual(payload["request_agent_id"], "quasar")
        self.assertEqual(payload["model_policy"]["default_policy"], "free_first")


if __name__ == "__main__":
    unittest.main()
