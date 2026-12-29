"""Tests for the SCRIBE benchmark (Phase 3): identical tasks, honest scoring.

The model layer is mocked with a deterministic completion function so tests
never depend on live providers; scoring is verified against the real rubric.

Run:  python3 -m unittest tests.test_scribe_benchmark
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import cosmos_api  # noqa: E402
from backend import cosmos_common as common  # noqa: E402
from backend import framework_router  # noqa: E402
from backend import scribe  # noqa: E402
from backend import scribe_benchmark  # noqa: E402
from backend import youtube_common  # noqa: E402


def router_fake(fail_model=None, fail_keyword=None):
    """A framework_router.complete replacement with SCRIBE-shaped output."""

    def complete(task, **kwargs):
        if fail_model and (kwargs.get("requested_model") or "") == fail_model:
            raise common.CosmosError("free_options_exhausted", "No free model available.", 503)
        if fail_keyword:
            user_text = " ".join(
                str(message.get("content") or "") for message in (kwargs.get("messages") or [])
            ).lower()
            if fail_keyword in user_text:
                raise common.CosmosError("provider_error", "Upstream exploded.", 502)
        stage_id = task.split("scribe.", 1)[1] if task.startswith("scribe.") else "brief_intake"
        stage_def = scribe.STAGE_BY_ID.get(stage_id) or scribe.STAGE_BY_ID["brief_intake"]
        sections = "\n".join(
            "## %s\n\n%s" % (section, "Deterministic benchmark content. " * 30)
            for section in stage_def["required_sections"]
        )
        if stage_id == "fact_check":
            sections += "\n\n| Claim | Status |\n| --- | --- |\n| Example claim | UNVERIFIED |\n"
        if stage_id == "narrative_draft":
            sections += "\nUNVERIFIED details are marked inline.\n"
        return {
            "content": "# %s\n\n%s" % (stage_def["label"], sections),
            "model": kwargs.get("requested_model") or "opencode/bench-free",
            "agent_id": "opencode",
            "provider": "opencode",
            "billing": "free",
            "usage": {"total_tokens": 42},
            "routing": {"policy": "free_first", "attempts": [{"model": "opencode/bench-free", "ok": True}]},
        }

    return complete


class BenchmarkTestBase(unittest.TestCase):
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
            mock.patch.object(scribe, "SCRIBE_DIR", self.scribe_dir),
            mock.patch.object(scribe, "RUNS_FILE", os.path.join(self.scribe_dir, "runs.json")),
            mock.patch.object(scribe, "RECORDS_FILE", os.path.join(self.scribe_dir, "records.json")),
            mock.patch.object(scribe, "ARTIFACTS_DIR", os.path.join(self.scribe_dir, "artifacts")),
            mock.patch.object(scribe_benchmark, "BENCHMARKS_FILE", os.path.join(self.scribe_dir, "benchmarks.json")),
            mock.patch.object(youtube_common, "YOUTUBE_DIR", os.path.join(self.dir, "youtube")),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()


class BenchmarkCatalogTests(BenchmarkTestBase):
    def test_catalog_lists_tasks_dimensions_and_candidates(self):
        with mock.patch.object(scribe_benchmark, "free_candidates", return_value={
            "ok": True, "count": 2, "candidates": [
                {"model": "opencode/a-free", "agent_id": "opencode", "provider": "opencode", "billing": "free"},
                {"model": "groq/x", "agent_id": "opencode", "provider": "groq", "billing": "free_tier"},
            ],
        }):
            payload = scribe_benchmark.catalog()
        self.assertEqual(len(payload["tasks"]), 3)
        self.assertEqual([t["id"] for t in payload["tasks"]],
                         ["yt_finance_explainer", "yt_coffee_story", "ads_desk_lamp"])
        self.assertEqual(len(payload["dimensions"]), 5)
        ids = {dim["id"] for dim in payload["dimensions"]}
        self.assertEqual(ids, {"instruction_following", "structure_formatting",
                               "evidence_honesty", "narrative_depth", "reliability"})
        weights = sum(dim["weight"] for dim in payload["dimensions"])
        self.assertAlmostEqual(weights, 1.0)
        self.assertTrue(payload["candidates"]["ok"])
        self.assertEqual(payload["runs_count"], 0)
        for dim in payload["dimensions"]:
            self.assertTrue(dim["scoring_method"])

    def test_free_candidates_exclude_ollama_and_paid(self):
        rows = [
            {"id": "ollama-cloud/x", "provider": "ollama-cloud"},
            {"id": "openai/gpt-5.6", "provider": "openai"},
            {"id": "opencode/big-pickle", "provider": "opencode"},
            {"id": "opencode/mimo-v2.6-flash-free", "provider": "opencode"},
            {"id": "openrouter/x-ai/grok-4.7", "provider": "openrouter"},
            {"id": "openrouter/google/gemma-4-31b-it:free", "provider": "openrouter"},
            {"id": "groq/openai/gpt-oss-120b", "provider": "groq"},
            {"id": "nvidia/nvidia/nemotron-3.5-bolt-e4b", "provider": "nvidia"},
        ]
        billing = [(row["id"], scribe_benchmark._billing_for(row["provider"], row["id"])) for row in rows]
        kept = {mid for mid, b in billing if b in ("free", "free_tier")}
        self.assertNotIn("ollama-cloud/x", kept)
        self.assertNotIn("openai/gpt-5.6", kept)
        self.assertNotIn("openrouter/x-ai/grok-4.7", kept)
        self.assertIn("opencode/mimo-v2.6-flash-free", kept)
        self.assertIn("openrouter/google/gemma-4-31b-it:free", kept)
        self.assertIn("groq/openai/gpt-oss-120b", kept)
        self.assertIn("nvidia/nvidia/nemotron-3.5-bolt-e4b", kept)
        self.assertIsNone(scribe_benchmark._billing_for("ollama", "anything"))


class BenchmarkRunTests(BenchmarkTestBase):
    def test_successful_run_scores_all_dimensions_with_evidence(self):
        with mock.patch.object(framework_router, "complete", side_effect=router_fake()):
            record = scribe_benchmark.start_run({
                "model": "opencode/bench-free",
                "agent_id": "opencode",
            })
        self.assertEqual(record["status"], "completed")
        self.assertEqual(len(record["task_results"]), 3)
        for task in record["task_results"]:
            self.assertEqual(task["status"], "completed")
            self.assertTrue(task["scribe_run_id"])
            dims = task["dimensions"]
            self.assertEqual(set(dims), {
                "instruction_following", "structure_formatting", "evidence_honesty",
                "narrative_depth", "reliability", "overall",
            })
            for dim_id, dim in dims.items():
                self.assertTrue(1 <= dim["score"] <= 10, dim_id)
                self.assertTrue(dim["scoring_method"])
                self.assertTrue(dim["evidence"], dim_id)
        overall = record["dimensions"]["overall"]
        self.assertTrue(1 <= overall["score"] <= 10)
        self.assertEqual(overall["scoring_method"], "Mean of per-task overall scores for completed tasks.")
        # Real SCRIBE runs + records were created under the pinned model.
        runs = scribe.list_runs()
        self.assertEqual(runs["count"], 3)
        self.assertTrue(all(run["status"] == "completed" for run in runs["runs"]))
        self.assertTrue(all(run["model"] == "opencode/bench-free" for run in runs["runs"]))
        # 48 stage records + 1 verified style-hook record (the coffee task
        # carries video-vox-editorial-explainer, auto-applied at style_adaptation).
        self.assertEqual(scribe.list_records()["count"], 3 * 16 + 1)

    def test_exhausted_model_is_recorded_failed_without_fabricated_scores(self):
        with mock.patch.object(framework_router, "complete", side_effect=router_fake(
                fail_model="opencode/dead-free")):
            record = scribe_benchmark.start_run({
                "model": "opencode/dead-free",
                "task_ids": ["yt_finance_explainer", "ads_desk_lamp"],
            })
        self.assertEqual(record["status"], "failed")
        first = record["task_results"][0]
        self.assertEqual(first["status"], "failed")
        self.assertIn("free_options_exhausted", first["error"])
        second = record["task_results"][1]
        self.assertEqual(second["status"], "not_run")
        self.assertIn("not_run", second["error"])
        self.assertIsNone(record["dimensions"])
        # The SCRIBE run was still created and honestly failed.
        runs = scribe.list_runs(status="failed")
        self.assertEqual(runs["count"], 1)

    def test_partial_run_scores_completed_tasks_only(self):
        with mock.patch.object(framework_router, "complete", side_effect=router_fake(
                fail_keyword="focus desk lamp")):
            # Only the ads task's brief mentions the focus desk lamp.
            record = scribe_benchmark.start_run({
                "model": "opencode/bench-free",
                "task_ids": ["yt_finance_explainer", "ads_desk_lamp"],
            })
        self.assertEqual(record["status"], "partial")
        statuses = [task["status"] for task in record["task_results"]]
        self.assertEqual(statuses, ["completed", "failed"])
        self.assertIsNotNone(record["dimensions"])
        self.assertTrue(record["dimensions"]["overall"]["evidence"])
        self.assertIn("per-task overall", record["dimensions"]["overall"]["evidence"][0])

    def test_start_run_validates_input(self):
        with self.assertRaises(common.CosmosError) as ctx:
            scribe_benchmark.start_run({"task_ids": ["not_a_task"]})
        self.assertEqual(ctx.exception.code, "invalid_task")

        with self.assertRaises(common.CosmosError) as ctx:
            scribe_benchmark.start_run({"stage_ids": ["not_a_stage"]})
        self.assertEqual(ctx.exception.code, "invalid_stage")

        with self.assertRaises(common.CosmosError) as ctx:
            scribe_benchmark.start_run({"agent_id": "no-such-agent"})
        self.assertEqual(ctx.exception.code, "invalid_agent")

    def test_list_and_get_runs(self):
        with mock.patch.object(framework_router, "complete", side_effect=router_fake()):
            created = scribe_benchmark.start_run({"model": "opencode/bench-free", "task_ids": ["ads_desk_lamp"]})
        listed = scribe_benchmark.list_runs()
        self.assertEqual(listed["count"], 1)
        self.assertEqual(listed["runs"][0]["id"], created["id"])
        self.assertEqual(listed["runs"][0]["overall"], created["dimensions"]["overall"]["score"])
        self.assertEqual(scribe_benchmark.list_runs(model="other")["count"], 0)
        detail = scribe_benchmark.get_run(created["id"])
        self.assertEqual(detail["id"], created["id"])
        with self.assertRaises(common.CosmosError) as ctx:
            scribe_benchmark.get_run("sbm_missing")
        self.assertEqual(ctx.exception.code, "benchmark_not_found")

    def test_catalog_summary_aggregates_models(self):
        with mock.patch.object(framework_router, "complete", side_effect=router_fake()):
            scribe_benchmark.start_run({"model": "opencode/one-free", "task_ids": ["ads_desk_lamp"]})
            scribe_benchmark.start_run({"model": "opencode/two-free", "task_ids": ["ads_desk_lamp"]})
        payload = scribe_benchmark.catalog()
        self.assertEqual(payload["runs_count"], 2)
        models = {row["model"]: row for row in payload["model_summary"]}
        self.assertEqual(set(models), {"opencode/one-free", "opencode/two-free"})
        for row in models.values():
            self.assertEqual(row["completed"], 1)
            self.assertTrue(1 <= row["overall_avg"] <= 10)


class BenchmarkHttpTests(BenchmarkTestBase):
    def test_http_routes(self):
        status, payload = cosmos_api.handle("GET", "/api/cosmos/scribe/benchmarks")
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["tasks"]), 3)

        with mock.patch.object(framework_router, "complete", side_effect=router_fake()):
            status, payload = cosmos_api.handle(
                "POST", "/api/cosmos/scribe/benchmarks/runs", {},
                {"model": "opencode/bench-free", "task_ids": ["ads_desk_lamp"]},
            )
        self.assertEqual(status, 201)
        benchmark_id = payload["id"]
        self.assertTrue(benchmark_id)

        status, payload = cosmos_api.handle("GET", "/api/cosmos/scribe/benchmarks/runs")
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 1)

        status, payload = cosmos_api.handle("GET", "/api/cosmos/scribe/benchmarks/runs/" + benchmark_id)
        self.assertEqual(status, 200)
        self.assertEqual(payload["run"]["id"], benchmark_id)

        status, payload = cosmos_api.handle(
            "POST", "/api/cosmos/scribe/benchmarks/runs", {}, {"task_ids": ["nope"]})
        self.assertEqual(status, 400)
        self.assertEqual(payload["code"], "invalid_task")

        status, payload = cosmos_api.handle("GET", "/api/cosmos/scribe/benchmarks/bogus")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
