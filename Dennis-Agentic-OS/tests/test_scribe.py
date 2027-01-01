"""Tests for SCRIBE — the shared, model-independent Scriptwriting Intelligence.

Covers the 16 owned stage contracts, YouTube and Ads context snapshots,
per-stage model routing, deterministic validation, honest failure persistence,
the canonical 16-skill style-hook integration records (Phase 2 fields) and the
COSMOS HTTP routes.

Run:  python3 -m unittest tests.test_scribe
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import cosmos_api  # noqa: E402
from backend import cosmos_common as common  # noqa: E402
from backend import cosmos_config  # noqa: E402
from backend import editorial_niches  # noqa: E402
from backend import scribe  # noqa: E402
from backend import studio_workspaces  # noqa: E402
from backend import youtube_channels  # noqa: E402
from backend import youtube_common  # noqa: E402

PHASE2_FIELDS = (
    "skill_id", "skill_version", "command", "inputs", "output_artifact",
    "status", "model", "dependencies", "validation_result", "timestamp",
)


def fake_completion(content=None):
    """Return an injectable completion function producing valid artifacts."""
    calls = []

    def complete(messages, *, model_id=None, agent_id=None, **kwargs):
        system = messages[0]["content"]
        stage_id = system.split("stage contract: ", 1)[1].split(" ", 1)[0]
        stage_def = scribe.STAGE_BY_ID[stage_id]
        calls.append({
            "stage_id": stage_id,
            "model_id": model_id,
            "agent_id": agent_id,
            "messages": messages,
            "kwargs": kwargs,
        })
        if content is not None:
            text = content(stage_id, stage_def) if callable(content) else content
        else:
            sections = []
            for section in stage_def["required_sections"]:
                sections.append("## %s\n\n%s\n" % (section, ("Specific grounded detail " * 34).strip()))
            text = "# %s — %s\n\n%s" % (stage_def["label"], stage_id, "\n".join(sections))
        return {
            "content": text,
            "model": model_id or "opencode/big-pickle",
            "agent_id": agent_id or "opencode",
            "provider": "opencode",
            "billing": "free",
            "usage": {"total_tokens": 123},
        }

    complete.calls = calls
    return complete


class ScribeTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = self.tmp.name
        self.cosmos_dir = os.path.join(self.dir, "cosmos")
        self.scribe_dir = os.path.join(self.cosmos_dir, "scribe")
        self.youtube_dir = os.path.join(self.dir, "youtube")
        self.settings = {}
        self.update_calls = []
        test = self

        def update_settings(workspace_id, patch):
            test.update_calls.append((workspace_id, patch))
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
            mock.patch.object(scribe, "SCRIBE_DIR", self.scribe_dir),
            mock.patch.object(scribe, "RUNS_FILE", os.path.join(self.scribe_dir, "runs.json")),
            mock.patch.object(scribe, "RECORDS_FILE", os.path.join(self.scribe_dir, "records.json")),
            mock.patch.object(scribe, "ARTIFACTS_DIR", os.path.join(self.scribe_dir, "artifacts")),
            mock.patch.object(youtube_common, "YOUTUBE_DIR", self.youtube_dir),
            mock.patch.object(studio_workspaces, "get_settings", side_effect=get_settings),
            mock.patch.object(studio_workspaces, "update_settings", side_effect=update_settings),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        self.tmp.cleanup()

    def make_youtube_run(self, **extra):
        body = {
            "mode": "youtube",
            "title": "Small business tax mistakes",
            "brief": "Explain the three most common small-business tax mistakes and how to avoid them.",
            "intelligence": "polaris",
        }
        body.update(extra)
        return scribe.create_run(body)

    def make_ads_run(self, **extra):
        body = {
            "mode": "ads",
            "title": "Desk lamp ad",
            "brief": "Write a short-form ad for a verified desk lamp product.",
            "intelligence": "andromeda",
            "product": {"name": "Focus Lamp", "price": "UNVERIFIED"},
        }
        body.update(extra)
        return scribe.create_run(body)


class ScribeCapabilityTests(ScribeTestBase):
    def test_capabilities_describe_shared_16_stage_intelligence(self):
        caps = scribe.capabilities("polaris", "youtube")
        self.assertTrue(caps["ok"])
        self.assertTrue(caps["model_independent"])
        self.assertTrue(caps["shared"])
        self.assertEqual(caps["stage_count"], 16)
        self.assertEqual(len(caps["stages"]), 16)
        self.assertEqual(caps["modes"], ["youtube", "ads"])
        self.assertEqual(
            [stage["id"] for stage in caps["stages"]],
            [
                "brief_intake", "audience_research", "niche_positioning",
                "evidence_research", "angle_selection", "structure_outline",
                "hook_writing", "narrative_draft", "proof_and_examples",
                "offer_and_cta", "script_formatting", "style_adaptation",
                "platform_optimization", "fact_check", "compliance_review",
                "final_validation",
            ],
        )
        self.assertEqual([stage["order"] for stage in caps["stages"]], list(range(1, 17)))
        for agent in ("andromeda", "polaris", "pleiades", "quasar", "helios"):
            self.assertIn(agent, caps["accessible_by"])
        self.assertIn("genesis", caps["accessible_by"])
        self.assertEqual(caps["request_agent_id"], "polaris")
        self.assertEqual(caps["request_division"], "youtube")
        self.assertEqual(caps["style_hooks"]["count"], 16)
        self.assertEqual(caps["model_policy"]["default_policy"], "free_first")
        self.assertFalse(caps["model_policy"]["silent_paid_fallback"])
        self.assertTrue(caps["model_policy"]["per_stage_models"])
        self.assertIn("resolve_skill", caps["skill_integration"]["canonical_flow"])

    def test_styles_exposes_16_verified_instructions_only_hooks(self):
        payload = scribe.styles()
        self.assertEqual(payload["count"], 16)
        ids = {row["skill_id"] for row in payload["styles"]}
        self.assertIn("video-vox-editorial-explainer", ids)
        self.assertIn("video-rick-clips-3d-stickman", ids)
        for row in payload["styles"]:
            self.assertEqual(row["hook_mode"], "instructions_only")
            self.assertIsNone(row["executable_command"])
            self.assertTrue(row["enabled"])
            self.assertEqual(row["source"], "canonical_skill_registry")
            self.assertEqual(row["version"], "1.0.0")

    def test_summary_and_stage_filtering(self):
        summary = scribe.summary()
        self.assertEqual(summary["id"], "scribe")
        self.assertEqual(summary["stage_count"], 16)
        self.assertEqual(summary["style_hooks_count"], 16)
        self.assertTrue(summary["model_independent"])
        self.assertEqual(len(scribe.stages("ads")), 16)
        self.assertEqual(len(scribe.stages("unknown")), 16)


class ScribeRunTests(ScribeTestBase):
    def test_create_youtube_run_snapshots_editorial_profile_and_content_cycle(self):
        channel = youtube_channels.create_channel({
            "name": "Coffee Lab",
            "content_niche": "Specialty coffee for home baristas",
            "content_cycle": {"name": "Coffee 12-week cycle", "duration_weeks": 12},
        })
        cosmos_config.set_active_channel(channel["id"])

        run = self.make_youtube_run()
        self.assertEqual(run["mode"], "youtube")
        self.assertEqual(run["status"], "draft")
        self.assertEqual(run["current_stage"], "brief_intake")
        self.assertEqual(len(run["stages"]), 16)
        self.assertEqual(run["intelligence"], "polaris")
        snapshot = run["context_snapshot"]
        self.assertEqual(snapshot["domain"], "youtube")
        self.assertEqual(snapshot["editorial_profile"]["content_niche"], "Specialty coffee for home baristas")
        self.assertEqual(snapshot["editorial_profile"]["content_cycle"]["duration_weeks"], 12)
        self.assertFalse(snapshot["connected_channel_mutated"])
        self.assertTrue(snapshot["video_template"])

    def test_create_ads_run_snapshots_template_and_product(self):
        run = self.make_ads_run()
        snapshot = run["context_snapshot"]
        self.assertEqual(snapshot["domain"], "ads")
        self.assertEqual(snapshot["product"]["name"], "Focus Lamp")
        self.assertEqual(snapshot["product"]["price"], "UNVERIFIED")
        self.assertTrue(snapshot["ads_template"])

    def test_create_run_validates_required_fields(self):
        with self.assertRaises(scribe.ScribeError) as ctx:
            scribe.create_run({"mode": "email", "brief": "x"})
        self.assertEqual(ctx.exception.code, "mode_required")

        with self.assertRaises(scribe.ScribeError) as ctx:
            scribe.create_run({"mode": "youtube"})
        self.assertEqual(ctx.exception.code, "brief_required")

        with self.assertRaises(scribe.ScribeError) as ctx:
            self.make_youtube_run(stage_models={"not_a_stage": "x"})
        self.assertEqual(ctx.exception.code, "invalid_stage")

        with self.assertRaises(scribe.ScribeError) as ctx:
            self.make_youtube_run(style_skill_id="not-a-verified-skill")
        self.assertEqual(ctx.exception.code, "invalid_style_skill")

        with self.assertRaises(scribe.ScribeError) as ctx:
            self.make_youtube_run(intelligence="unknown-agent")
        self.assertEqual(ctx.exception.code, "unknown_intelligence")

    def test_list_and_get_runs(self):
        run = self.make_youtube_run()
        listed = scribe.list_runs()
        self.assertEqual(listed["count"], 1)
        self.assertEqual(listed["runs"][0]["id"], run["id"])
        self.assertEqual(scribe.list_runs(mode="ads")["count"], 0)
        self.assertEqual(scribe.get_run(run["id"])["id"], run["id"])
        with self.assertRaises(scribe.ScribeError) as ctx:
            scribe.get_run("scr_missing")
        self.assertEqual(ctx.exception.code, "run_not_found")


class ScribeStageTests(ScribeTestBase):
    def test_run_stage_persists_artifact_and_phase2_record_fields(self):
        run = self.make_ads_run(stage_models={
            "brief_intake": {"model": "opencode/big-pickle", "agent_id": "opencode"},
        })
        complete = fake_completion()
        result = scribe.run_stage(run["id"], "brief_intake", complete_fn=complete)
        self.assertTrue(result["ok"])
        stage = result["stage"]
        self.assertEqual(stage["status"], "completed")
        self.assertEqual(stage["model"], "opencode/big-pickle")
        self.assertEqual(stage["agent_id"], "opencode")
        self.assertEqual(stage["provider"], "opencode")
        self.assertEqual(stage["billing"], "free")
        self.assertTrue(stage["validation"]["ok"])
        self.assertTrue(os.path.isfile(stage["artifact_path"]))
        self.assertEqual(complete.calls[0]["stage_id"], "brief_intake")
        self.assertEqual(complete.calls[0]["model_id"], "opencode/big-pickle")
        self.assertEqual(complete.calls[0]["agent_id"], "opencode")

        record = result["record"]
        for field in PHASE2_FIELDS:
            self.assertIn(field, record, field)
        self.assertEqual(record["skill_id"], "scribe/brief_intake")
        self.assertEqual(record["skill_version"], "1.0.0")
        self.assertEqual(record["command"], "stage_contract:generate+validate")
        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["model"], "opencode/big-pickle")
        self.assertEqual(record["output_artifact"], stage["artifact_path"])
        self.assertTrue(record["validation_result"]["ok"])
        self.assertEqual(record["inputs"]["run_id"], run["id"])
        self.assertEqual(record["inputs"]["mode"], "ads")
        self.assertEqual(record["usage"], {"total_tokens": 123})

        fresh = scribe.get_run(run["id"])
        self.assertEqual(fresh["status"], "in_progress")
        self.assertEqual(fresh["current_stage"], "audience_research")

    def test_stage_override_wins_over_run_stage_models(self):
        run = self.make_ads_run(
            model="opencode/run-default",
            stage_models={"brief_intake": "opencode/stage-default"},
        )
        complete = fake_completion()
        result = scribe.run_stage(
            run["id"], "brief_intake",
            body={"model": "groq/openai/gpt-oss-120b", "agent_id": "opencode"},
            complete_fn=complete,
        )
        self.assertEqual(complete.calls[0]["model_id"], "groq/openai/gpt-oss-120b")
        self.assertEqual(result["stage"]["model"], "groq/openai/gpt-oss-120b")  # completion-reported model wins
        self.assertEqual(result["record"]["model"], "groq/openai/gpt-oss-120b")

        scribe.run_stage(run["id"], "audience_research", complete_fn=complete)
        # audience_research falls back to the run-level model (not stage-pinned)
        self.assertEqual(complete.calls[1]["model_id"], "opencode/run-default")

    def test_prior_stage_guard_force_and_rerun(self):
        run = self.make_ads_run()
        complete = fake_completion()
        scribe.run_stage(run["id"], "brief_intake", complete_fn=complete)

        # Stage 3 cannot run while stage 2 is still pending.
        with self.assertRaises(scribe.ScribeError) as ctx:
            scribe.run_stage(run["id"], "niche_positioning", complete_fn=complete)
        self.assertEqual(ctx.exception.code, "prior_stage_incomplete")

        forced = scribe.run_stage(run["id"], "niche_positioning", body={"force": True}, complete_fn=complete)
        self.assertEqual(forced["stage"]["status"], "completed")

        with self.assertRaises(scribe.ScribeError) as ctx:
            scribe.run_stage(run["id"], "brief_intake", complete_fn=complete)
        self.assertEqual(ctx.exception.code, "stage_already_completed")

        rerun = scribe.run_stage(run["id"], "brief_intake", body={"rerun": True}, complete_fn=complete)
        self.assertEqual(rerun["stage"]["status"], "completed")
        self.assertEqual(rerun["record"]["status"], "completed")

    def test_unknown_stage_and_missing_run(self):
        run = self.make_ads_run()
        with self.assertRaises(scribe.ScribeError) as ctx:
            scribe.run_stage(run["id"], "not_a_stage")
        self.assertEqual(ctx.exception.code, "stage_not_found")
        with self.assertRaises(scribe.ScribeError) as ctx:
            scribe.run_stage("scr_missing", "brief_intake")
        self.assertEqual(ctx.exception.code, "run_not_found")

    def test_completion_failure_is_persisted_without_fabricating_output(self):
        run = self.make_ads_run()

        def failing(messages, **kwargs):
            exc = common.CosmosError("free_options_exhausted", "No free model available.", 503)
            exc.detail = {"tried": []}
            raise exc

        with self.assertRaises(scribe.ScribeError) as ctx:
            scribe.run_stage(run["id"], "brief_intake", complete_fn=failing)
        self.assertEqual(ctx.exception.code, "free_options_exhausted")
        self.assertIn("record_id", ctx.exception.detail)

        fresh = scribe.get_run(run["id"])
        self.assertEqual(fresh["status"], "failed")
        stage = fresh["stages"][0]
        self.assertEqual(stage["status"], "failed")
        self.assertEqual(stage["error"]["code"], "free_options_exhausted")
        self.assertIsNone(stage["artifact"])
        self.assertIsNone(stage["artifact_path"])
        self.assertEqual(fresh["last_error"]["stage_id"], "brief_intake")

        records = scribe.list_records(run_id=run["id"])
        self.assertEqual(records["count"], 1)
        record = records["records"][0]
        self.assertEqual(record["kind"], "scribe_stage_contract")
        self.assertEqual(record["status"], "failed")
        self.assertIsNone(record["output_artifact"])
        self.assertEqual(record["error"]["code"], "free_options_exhausted")
        self.assertFalse(record["validation_result"]["ok"])
        for field in PHASE2_FIELDS:
            self.assertIn(field, record)

        # Next stage cannot proceed while the prior stage is failed.
        with self.assertRaises(scribe.ScribeError) as ctx:
            scribe.run_stage(run["id"], "audience_research", complete_fn=fake_completion())
        self.assertEqual(ctx.exception.code, "prior_stage_incomplete")

    def test_validation_failure_persists_failed_stage_and_blocks_hook(self):
        run = self.make_ads_run(style_skill_id="video-vox-editorial-explainer")
        with self.assertRaises(scribe.ScribeError) as ctx:
            scribe.run_stage(run["id"], "brief_intake", complete_fn=fake_completion("Too short."))
        self.assertEqual(ctx.exception.code, "artifact_validation_failed")
        self.assertIn("output_artifact", ctx.exception.detail)

        fresh = scribe.get_run(run["id"])
        stage = fresh["stages"][0]
        self.assertEqual(stage["status"], "failed")
        self.assertFalse(stage["validation"]["ok"])
        self.assertTrue(os.path.isfile(stage["artifact_path"]))
        record = scribe.list_records(run_id=run["id"])["records"][0]
        self.assertEqual(record["status"], "failed")
        self.assertEqual(record["error"]["code"], "artifact_validation_failed")

        with self.assertRaises(scribe.ScribeError) as ctx:
            scribe.apply_style_hook(run["id"], "brief_intake", "video-vox-editorial-explainer")
        self.assertEqual(ctx.exception.code, "artifact_missing")

    def test_default_completion_routes_through_framework_router(self):
        run = self.make_ads_run(
            model="opencode/big-pickle",
            stage_models={"brief_intake": {"model": "opencode/big-pickle", "agent_id": "opencode"}},
        )
        captured = {}

        def complete(**kwargs):
            captured.update(kwargs)
            stage_def = scribe.STAGE_BY_ID["brief_intake"]
            text = "\n".join(
                "## %s\n\n%s" % (section, "Grounded detail sentence. " * 24)
                for section in stage_def["required_sections"]
            )
            return {
                "content": text,
                "model": "opencode/big-pickle",
                "agent_id": "opencode",
                "provider": "opencode",
                "billing": "free",
                "usage": {},
                "routing": {"policy": "free_first", "attempts": []},
            }

        from backend import framework_router

        with mock.patch.object(framework_router, "complete", side_effect=complete):
            result = scribe.run_stage(run["id"], "brief_intake")

        self.assertEqual(result["stage"]["status"], "completed")
        self.assertEqual(captured["task"], "scribe.brief_intake")
        self.assertEqual(captured["role"], "scribe")
        self.assertEqual(captured["intelligence"], "andromeda")
        self.assertEqual(captured["division"], "ads")
        self.assertEqual(captured["requested_model"], "opencode/big-pickle")
        self.assertEqual(captured["requested_agent_id"], "opencode")
        self.assertEqual(len(captured["messages"]), 2)
        self.assertIn("stage contract: brief_intake", captured["messages"][0]["content"])
        self.assertEqual(result["record"]["routing"]["policy"], "free_first")


class ScribeWorkflowAndHookTests(ScribeTestBase):
    def test_run_workflow_executes_all_16_stages_in_order(self):
        run = self.make_youtube_run()
        complete = fake_completion()
        outcome = scribe.run_workflow(run["id"], complete_fn=complete)
        self.assertTrue(outcome["ok"])
        self.assertEqual(outcome["run"]["status"], "completed")
        self.assertIsNone(outcome["run"]["current_stage"])
        self.assertEqual(len(outcome["executed"]), 16)
        self.assertEqual(
            [item["stage_id"] for item in outcome["executed"]],
            list(scribe.STAGE_IDS),
        )
        self.assertEqual([call["stage_id"] for call in complete.calls], list(scribe.STAGE_IDS))
        # Prior artifacts are passed forward as context.
        last_messages = complete.calls[-1]["messages"][1]["content"]
        self.assertIn("PRIOR STAGE ARTIFACTS", last_messages)
        self.assertIn("brief_intake", last_messages)
        records = scribe.list_records(run_id=run["id"])
        self.assertEqual(records["count"], 16)
        self.assertTrue(all(item["status"] == "completed" for item in records["records"]))
        for stage in outcome["run"]["stages"]:
            self.assertEqual(stage["status"], "completed")
            self.assertTrue(os.path.isfile(stage["artifact_path"]))

    def test_run_workflow_to_stage_and_stop_on_error(self):
        run = self.make_youtube_run()
        complete = fake_completion()
        outcome = scribe.run_workflow(run["id"], body={"to_stage": "hook_writing"}, complete_fn=complete)
        self.assertFalse(outcome["ok"])  # workflow not completed yet
        self.assertEqual(len(outcome["executed"]), 7)
        fresh = scribe.get_run(run["id"])
        self.assertEqual(fresh["current_stage"], "narrative_draft")
        self.assertIsNone(outcome["stopped_at"])

        def fail_at_narrative(messages, **kwargs):
            stage_id = messages[0]["content"].split("stage contract: ", 1)[1].split(" ", 1)[0]
            if stage_id == "narrative_draft":
                raise RuntimeError("provider unavailable")
            return fake_completion()(messages, **kwargs)

        outcome2 = scribe.run_workflow(run["id"], body={"stop_on_error": False}, complete_fn=fail_at_narrative)
        self.assertFalse(outcome2["ok"])
        self.assertEqual(outcome2["stopped_at"], "narrative_draft")
        self.assertEqual(outcome2["error"]["stage_id"], "narrative_draft")
        self.assertEqual(scribe.get_run(run["id"])["status"], "failed")

    def test_workflow_style_adaptation_auto_applies_selected_skill_hook(self):
        run = self.make_youtube_run(style_skill_id="video-vox-editorial-explainer")
        complete = fake_completion()
        outcome = scribe.run_workflow(run["id"], complete_fn=complete)
        self.assertTrue(outcome["ok"])
        self.assertEqual(len(complete.calls), 16)
        # The style_adaptation prompt includes the verified skill guidance.
        style_call = next(call for call in complete.calls if call["stage_id"] == "style_adaptation")
        self.assertIn("VERIFIED STYLE HOOK: video-vox-editorial-explainer", style_call["messages"][1]["content"])
        self.assertTrue(style_call["messages"][1]["content"].count("VERIFIED STYLE HOOK") >= 1)
        # Style instructions from the SKILL.md are included (non-trivial content).
        self.assertIn("SKILL", style_call["messages"][1]["content"].upper())

        records = scribe.list_style_hook_records()
        self.assertEqual(records["count"], 1)
        record = records["records"][0]
        self.assertEqual(record["kind"], "verified_style_skill_hook")
        self.assertEqual(record["skill_id"], "video-vox-editorial-explainer")
        self.assertEqual(record["skill_version"], "1.0.0")
        self.assertEqual(record["command"], "instruction_only")
        self.assertEqual(record["status"], "completed")
        for field in PHASE2_FIELDS:
            self.assertIn(field, record, field)
        self.assertTrue(record["validation_result"]["ok"])
        self.assertTrue(record["dependency_check"]["ok"])
        self.assertTrue(record["skill_context"]["released"])
        self.assertTrue(record["skill_context"]["context_id"].startswith("sxc_"))
        self.assertTrue(record["output_artifact"])
        self.assertTrue(os.path.isfile(record["output_artifact"]))

        fresh = scribe.get_run(run["id"])
        style_stage = next(s for s in fresh["stages"] if s["stage_id"] == "style_adaptation")
        self.assertEqual(style_stage["skill_hook"]["skill_id"], "video-vox-editorial-explainer")
        self.assertTrue(style_stage["skill_hook"]["validated"])
        self.assertEqual(fresh["skill_hooks"][-1]["skill_id"], "video-vox-editorial-explainer")

    def test_apply_style_hook_manually_and_validation_errors(self):
        run = self.make_ads_run()
        complete = fake_completion()
        scribe.run_stage(run["id"], "brief_intake", complete_fn=complete)

        with self.assertRaises(scribe.ScribeError) as ctx:
            scribe.apply_style_hook(run["id"], "brief_intake", "not-a-skill")
        self.assertEqual(ctx.exception.code, "invalid_style_skill")

        with self.assertRaises(scribe.ScribeError) as ctx:
            scribe.apply_style_hook(run["id"], "audience_research", "video-vox-editorial-explainer")
        self.assertEqual(ctx.exception.code, "artifact_missing")

        with self.assertRaises(scribe.ScribeError) as ctx:
            scribe.apply_style_hook("scr_missing", "brief_intake", "video-vox-editorial-explainer")
        self.assertEqual(ctx.exception.code, "run_not_found")

        hook = scribe.apply_style_hook(run["id"], "brief_intake", "video-rick-clips-3d-stickman")
        self.assertTrue(hook["ok"])
        record = hook["record"]
        for field in PHASE2_FIELDS:
            self.assertIn(field, record, field)
        self.assertEqual(record["skill_id"], "video-rick-clips-3d-stickman")
        self.assertEqual(record["command"], "instruction_only")
        self.assertEqual(record["status"], "completed")
        self.assertTrue(record["skill_context"]["released"])
        self.assertEqual(scribe.list_style_hook_records()["count"], 1)

    def test_records_filtering(self):
        run = self.make_ads_run()
        outcome = scribe.run_workflow(run["id"], body={"to_stage": "brief_intake"}, complete_fn=fake_completion())
        self.assertTrue(outcome["executed"])
        all_records = scribe.list_records()
        self.assertEqual(all_records["count"], 1)
        self.assertEqual(scribe.list_records(skill_id="scribe/brief_intake")["count"], 1)
        self.assertEqual(scribe.list_records(skill_id="scribe/other")["count"], 0)
        self.assertEqual(scribe.list_records(kind="verified_style_skill_hook")["count"], 0)


class ScribeHttpTests(ScribeTestBase):
    def test_http_routes_capabilities_stages_styles_runs_records(self):
        status, payload = cosmos_api.handle("GET", "/api/cosmos/scribe")
        self.assertEqual(status, 200)
        self.assertEqual(payload["id"], "scribe")
        self.assertEqual(payload["stage_count"], 16)

        status, payload = cosmos_api.handle("GET", "/api/cosmos/scribe", {"agent_id": ["quasar"], "division": ["youtube"]})
        self.assertEqual(status, 200)
        self.assertEqual(payload["request_agent_id"], "quasar")

        status, payload = cosmos_api.handle("GET", "/api/cosmos/scribe/stages")
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 16)

        status, payload = cosmos_api.handle("GET", "/api/cosmos/scribe/styles")
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 16)

        status, payload = cosmos_api.handle(
            "POST", "/api/cosmos/scribe/runs", {},
            {"mode": "ads", "title": "HTTP ad", "brief": "Write an ad for the verified lamp.", "intelligence": "andromeda"},
        )
        self.assertEqual(status, 201)
        run_id = payload["run"]["id"]

        status, payload = cosmos_api.handle("GET", "/api/cosmos/scribe/runs")
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 1)

        status, payload = cosmos_api.handle("GET", "/api/cosmos/scribe/runs/" + run_id)
        self.assertEqual(status, 200)
        self.assertEqual(payload["run"]["id"], run_id)

        fake_result = {"ok": True, "stage": {"stage_id": "brief_intake", "status": "completed"}, "record": {"id": "srec_x"}}
        with mock.patch.object(scribe, "run_stage", return_value=fake_result) as run_stage:
            status, payload = cosmos_api.handle(
                "POST", "/api/cosmos/scribe/runs/%s/stages/brief_intake/run" % run_id, {},
                {"model": "opencode/big-pickle"},
            )
        self.assertEqual(status, 200)
        self.assertEqual(payload["record"]["id"], "srec_x")
        self.assertEqual(run_stage.call_args[0][0], run_id)
        self.assertEqual(run_stage.call_args[0][1], "brief_intake")

        with mock.patch.object(scribe, "apply_style_hook", return_value={"ok": True, "record": {"id": "srec_h"}}) as hook:
            status, payload = cosmos_api.handle(
                "POST", "/api/cosmos/scribe/runs/%s/stages/style_adaptation/style-hook" % run_id, {},
                {"skill_id": "video-vox-editorial-explainer"},
            )
        self.assertEqual(status, 200)
        self.assertEqual(hook.call_args[0][2], "video-vox-editorial-explainer")

        with mock.patch.object(scribe, "run_workflow", return_value={"ok": True, "run": {"id": run_id}, "executed": []}) as wf:
            status, payload = cosmos_api.handle("POST", "/api/cosmos/scribe/runs/%s/run" % run_id, {}, {})
        self.assertEqual(status, 200)
        self.assertTrue(wf.called)

        status, payload = cosmos_api.handle("GET", "/api/cosmos/scribe/records")
        self.assertEqual(status, 200)
        self.assertIn("records", payload)

        status, payload = cosmos_api.handle("GET", "/api/cosmos/scribe/nope")
        self.assertEqual(status, 404)
        self.assertEqual(payload["code"], "not_found")

        status, payload = cosmos_api.handle("POST", "/api/cosmos/scribe/nope", {}, {})
        self.assertEqual(status, 404)

        status, payload = cosmos_api.handle("POST", "/api/cosmos/scribe/runs", {}, {"mode": "ads"})
        self.assertEqual(status, 400)
        self.assertEqual(payload["code"], "brief_required")

    def test_overview_and_agent_integrations_expose_scribe_selector(self):
        disconnected = {"status": "disconnected", "error": None}
        with mock.patch.object(cosmos_api.integrations_youtube, "connected_channel", return_value=disconnected), \
                mock.patch.object(cosmos_api, "_llm_status", return_value={"configured": False, "agent_id": "opencode", "model": ""}):
            status, overview = cosmos_api.handle("GET", "/api/cosmos/overview")
        self.assertEqual(status, 200)
        self.assertEqual(overview["scribe"]["id"], "scribe")
        self.assertEqual(overview["scribe"]["stage_count"], 16)

        status, payload = cosmos_api.handle("GET", "/api/cosmos/agents/helios")
        self.assertEqual(status, 200)
        agent = payload["agent"]
        self.assertEqual(agent["shared_capabilities"]["scribe"]["id"], "scribe")
        self.assertTrue(agent["shared_capabilities"]["scribe"]["selectable"])
        self.assertEqual(agent["shared_capabilities"]["scribe"]["available_to"], "helios")

        status, payload = cosmos_api.handle("GET", "/api/cosmos/integrations", {"agent_id": ["helios"]})
        self.assertEqual(status, 200)
        scribe_cap = payload["scribe"]
        self.assertEqual(scribe_cap["stage_count"], 16)
        self.assertEqual(scribe_cap["request_agent_id"], "helios")


class ScribeDurationContractTests(unittest.TestCase):
    def test_short_narrative_minimum_tracks_requested_duration(self):
        stage = scribe.STAGE_BY_ID["narrative_draft"]
        short_run = {
            "target_format": "shorts",
            "target_duration_sec": 15,
        }
        contract = scribe._effective_stage(stage, short_run)
        self.assertLess(contract["min_words"], stage["min_words"])
        self.assertEqual(contract["min_words"], 85)

        validation = scribe._validate_artifact(
            contract,
            "Script\nNarration\nOn-Screen Text\n" + ("word " * 140),
        )
        self.assertTrue(validation["ok"], validation)

        inferred = scribe._effective_stage(stage, {
            "mode": "youtube",
            "title": "A 15-second YouTube Short",
            "brief": "Format: Vertical 9:16 YouTube Shorts (15 seconds max).",
        })
        self.assertEqual(inferred["min_words"], 85)

    def test_longform_keeps_original_narrative_minimum(self):
        stage = scribe.STAGE_BY_ID["narrative_draft"]
        contract = scribe._effective_stage(stage, {
            "target_format": "longform",
            "target_duration_min": 12,
        })
        self.assertEqual(contract["min_words"], 160)


if __name__ == "__main__":
    unittest.main()


class ScribeStyleSyncTests(ScribeTestBase):
    """The editorial profile's synced video style drives the style hook."""

    def test_youtube_run_uses_the_profile_style_template_by_default(self):
        channel = youtube_channels.create_channel({
            "name": "Style Sync Lab",
            "content_niche": "Home coffee brewing",
            "style_template_id": "video-vox-editorial-explainer",
        })
        cosmos_config.set_active_channel(channel["id"])
        run = self.make_youtube_run()
        self.assertEqual(run["style_skill_id"], "video-vox-editorial-explainer")
        snapshot = run["context_snapshot"]
        self.assertEqual(snapshot["editorial_profile"]["style_template_id"], "video-vox-editorial-explainer")

        complete = fake_completion()
        outcome = scribe.run_workflow(run["id"], complete_fn=complete)
        self.assertTrue(outcome["ok"])
        # The style_adaptation stage prompt carried the synced skill guidance.
        style_call = next(c for c in complete.calls if c["stage_id"] == "style_adaptation")
        self.assertIn("VERIFIED STYLE HOOK: video-vox-editorial-explainer", style_call["messages"][1]["content"])
        hooks = scribe.list_style_hook_records()
        self.assertEqual(hooks["count"], 1)
        self.assertEqual(hooks["records"][0]["skill_id"], "video-vox-editorial-explainer")
        self.assertEqual(hooks["records"][0]["command"], "instruction_only")
