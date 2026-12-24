"""Offline protocol checks. No Docker daemon, credentials or model calls."""
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from forecasting.core import load, write_once
from forecasting.native import AGENTS
from forecasting.offline import jobs, pi_judge, scoring, review
from forecasting.offline.dataset import DEFAULT, POLICY, freeze, digest
from forecasting.offline.report import collect, judge_trace, prose, report, trace_view
from forecasting.offline.trajectories import export_cli_trace


class FiveTasks(unittest.TestCase):
    def test_markdown_renders_without_active_html(self):
        html = prose("# 赛前任务说明\n\n- **胜率**\n- `brief.md`"
                     "\n\n|A|B|\n|-|-|\n|1|2|\n\n<script>bad()</script>\n"
                     "[bad](javascript:alert(0)) ![remote](https://example.org/x.png)")
        for tag in ["<h1>赛前任务说明</h1>", "<li>", "<strong>胜率</strong>", "<code>brief.md</code>", "<table>"]:
            self.assertIn(tag, html)
        for unsafe in ["<script>", "<img ", 'href="javascript:']:
            self.assertNotIn(unsafe, html)

    def test_parallel_calls_keep_messages_and_matching_outputs(self):
        trial = self.tmp / "trial"
        steps = [
            dict(step_id=1, source="system", message="private"),
            dict(step_id=2, source="user", message="<environment_context>private</environment_context>"),
            dict(step_id=3, source="agent", message="**公开消息**", reasoning_content="private",
                 tool_calls=[dict(tool_call_id=k, function_name="exec_command", arguments={"cmd": k})
                             for k in ("first", "second")],
                 observation={"results": [
                     dict(source_call_id="second", content="Exit code: 1\nOutput:\nfailed"),
                     dict(source_call_id="first", content="**literal**\n" + "A" * 3500)]}),
        ]
        write_once(trial / "agent/trajectory.json", dict(schema_version="ATIF-v1.7", steps=steps))
        trace = trace_view(trial)
        self.assertNotIn("private", str(trace))
        row, = trace["steps"]
        self.assertIn("<strong>公开消息</strong>", row["html"])
        first, second = row["tools"]
        self.assertEqual(first["output"], "**literal**\n" + "A" * 3500)
        self.assertEqual(second["code"], 1)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "run"
        self.source = self.tmp / "datasets/offline/demo"
        shutil.copytree(DEFAULT, self.source)
        self.bank = self.source / "questions"
        self.catalog = load(self.source / "catalog.json")
        for outcome in self.bank.glob("*.outcome.json"):
            outcome.unlink()

    def prepare(self, agent="oracle"):
        manifest = freeze(self.source, self.root, agent, "deepseek-flash" if agent != "oracle" else None)
        write_once(self.root / "manifest.json", manifest)
        return manifest

    def test_native_tasks_have_no_search_or_labels(self):
        # No outcome files exist while compiling for a future competition.
        old = os.umask(0o077)
        try:
            manifest = self.prepare("codex")
        finally:
            os.umask(old)
        self.assertEqual(len(manifest["items"]), 5)
        count = 0
        for key in manifest["items"]:
            task = self.root / "tasks" / key
            cfg = tomllib.loads((task / "task.toml").read_text())
            self.assertEqual(cfg["agent"]["timeout_sec"], 3600)
            self.assertEqual(cfg["verifier"]["timeout_sec"], 30)
            self.assertEqual(cfg["verifier"]["environment_mode"], "separate")
            self.assertNotIn("mcp_servers", cfg["environment"])
            count += int("/app/brief.md" in cfg["artifacts"])
            env = task / "environment"
            main = load(env / "docker-compose.yaml")["services"]["main"]
            self.assertEqual(main["network_mode"], "none")
            self.assertNotIn("BENCH_SECRETS_DIR", str(main))
            self.assertFalse((env / "gateway/search.py").exists())
            self.assertEqual((env / "data").stat().st_mode & 0o777, 0o755)
            for path in (env / "data").iterdir():
                self.assertEqual(path.stat().st_mode & 0o777, 0o644)
            self.assertEqual({p.name for p in (env / "data").iterdir()}, {"README.md", "question.json", "games.jsonl"})
            self.assertEqual(set(load(env / "data/question.json")), {"question", "options", "resolution_rule"})
            materials = (task / "instruction.md").read_text() + "".join(p.read_text() for p in (env / "data").iterdir())
            self.assertNotRegex(materials, r"2026-|Worlds 2026|as_of|cutoff|series_time|replay_published|预测截止")
            self.assertFalse(any("polymarket.com" in p.read_text() for p in (env / "data").iterdir()))
            self.assertIsNone(load(task / "tests/settlement.json")["outcome"])
            self.assertIsNone(load(task / "tests/settlement.json")["reference"])
        self.assertEqual(count, 4)

    def test_positive_window_and_prior_evidence(self):
        self.catalog["reconstructed"] = False
        (self.source / "catalog.json").write_text(json.dumps(self.catalog))
        with self.assertRaisesRegex(ValueError, "positive submission window"):
            self.prepare()
        for path in self.bank.glob("*.question.json"):
            path.write_text(json.dumps(dict(load(path), cutoff="2026-11-03T00:00:00Z")))
        self.prepare()
        games = self.source / "evidence/games.jsonl"
        row = json.loads(games.read_text().splitlines()[0])
        for bad in [dict(row, odds=0.5), dict(row, replay_published="2026-11-04T01:00:00Z"),
                    dict(row, players=[dict(row["players"][0], season_rating=9)])]:
            games.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                self.catalog["evidence_sha256"] = digest(games)
                (self.source / "catalog.json").write_text(json.dumps(self.catalog))
                freeze(self.source, self.tmp / "invalid", "oracle", None)

    def test_duplicate_rubric_checks_are_rejected(self):
        rubric = self.source / "private/quarterfinal-blg-dk.rubric.json"
        data = load(rubric)
        data["criteria"][3] = "  " + data["criteria"][2]
        rubric.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "five distinct"):
            self.prepare()

    def fake_trials(self):
        manifest = self.prepare()
        for key in manifest["items"]:
            folder = self.root / "jobs/forecast" / key
            write_once(folder / "result.json", dict(task_name=key, finished_at="2026-11-03T01:00:00Z",
                                                     started_at="2026-11-03T00:00:00Z"))
            bundle = self.root / "frozen" / key
            app = folder / "artifacts/app"
            opts = load(bundle / "question.json")["options"]
            write_once(app / "prediction.json", {"probabilities": dict.fromkeys(opts, 1 / len(opts))})
            if (bundle / "rubric.json").exists():
                (app / "brief.md").write_text("Diagnostic </script><script>bad()</script>")

    def fake_regrade(self, args):
        self.assertEqual(args[:2], ["job", "regrade"])
        tag = args[args.index("--job-name") + 1]
        for task in args[args.index("-p") + 1].iterdir():
            if not (args[2] / task.name).exists():
                continue
            target = self.root / "jobs" / tag / task.name
            shutil.copytree(self.root / "jobs/forecast" / task.name / "artifacts", target / "artifacts")
            scoring.verify(target / "artifacts/app", task / "tests", target / "verifier")
            result = load(target / "verifier/reward.json")
            write_once(target / "result.json", dict(task_name=task.name, finished_at="2026-12-02T01:00:00Z",
                                                    verifier_result={"rewards": result}))

    def test_report_marks_only_replaced_attempts(self):
        self.fake_trials()
        path = self.root / "manifest.json"
        manifest = load(path)
        key = next(iter(manifest["items"]))
        manifest["replaced_failures"] = [key]
        path.write_text(json.dumps(manifest))
        jobs.seal(self.root)
        report(self.root)
        cases = load(self.root / "summary.json")[0]["cases"]
        self.assertEqual([case["id"] for case in cases if case.get("rerun")], [key])
        self.assertEqual(len(cases), len(manifest["items"]))

    def test_pending_partial_then_full_regrade(self):
        self.fake_trials()
        jobs.seal(self.root)
        receipt = digest(self.root / "receipts.json")
        with patch.object(jobs, "harbor", side_effect=self.fake_regrade) as runner:
            jobs.regrade(self.root, self.source, 2)
            runner.assert_not_called()
            self.assertEqual(collect(self.root)["metrics"]["accuracy"]["n"], 0)
            for i, task in enumerate(self.catalog["tasks"]):
                file = task["slug"] + ".outcome.json"
                shutil.copyfile(DEFAULT / "questions" / file, self.bank / file)
                if i in (0, 4):
                    jobs.regrade(self.root, self.source, 2)
                    self.assertEqual(collect(self.root)["metrics"]["accuracy"]["n"], i+1)
            jobs.regrade(self.root, self.source, 2)
            self.assertEqual(runner.call_count, 2)
            self.assertEqual(digest(self.root / "receipts.json"), receipt)
            metrics = collect(self.root)["metrics"]
            self.assertAlmostEqual(metrics["brier_reward"]["mean"], .7125)
            self.assertEqual(metrics["hybrid_log"]["n"], 4)
            self.assertAlmostEqual(metrics["hybrid_log"]["mean"], -math.log(2))
            self.assertNotIn("</script><script>bad", report(self.root).read_text())
            changed = load(self.bank / file)
            changed["answer"] = "T1"
            (self.bank / file).write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError, "replace"):
                jobs.regrade(self.root, self.source, 2)

    def test_no_substitution_and_blind_packet(self):
        self.fake_trials()
        jobs.seal(self.root)
        key = "worlds-2026-quarterfinal-blg-dk"
        bundle = self.root / "frozen" / key
        app = self.root / "jobs/forecast" / key / "artifacts/app"
        task = self.tmp / "vote"
        pi_judge.build_task(task, bundle, app, "Review", "mock", "fixture")
        self.assertEqual(tomllib.loads((task / "task.toml").read_text())["agent"]["timeout_sec"], 3600)
        payload = "".join(p.read_text() for p in (task / "environment/data").iterdir())
        for hidden in ["deepseek", "polymarket", "reference.json", "trajectory", "outcome.json", "observed_at"]:
            self.assertNotIn(hidden, payload)
        (app / "brief.md").write_text("changed")
        with self.assertRaisesRegex(ValueError, "Changed submission"):
            jobs.sealed(self.root)
        (bundle / "reference.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "Frozen inputs"):
            jobs.sealed(self.root)

    def test_reference_window_and_malformed_submissions(self):
        ref = load(DEFAULT / "private/quarterfinal-blg-dk.reference.json")
        q = load(self.bank / "quarterfinal-blg-dk.question.json")
        for bad in [dict(ref, bucket_seconds=301), dict(ref, question_id="wrong"), dict(ref, p={})]:
            with self.assertRaises(ValueError):
                scoring.market(q, bad)
        a, b = q["options"]
        p = {"probabilities": {a: 0, b: 1}}
        cfg = dict(outcome={"answer": a, "question_id": q["id"]}, reference=ref, **POLICY)
        self.assertTrue(math.isfinite(scoring.grade(q, p, cfg)["hybrid_log"]))
        self.assertNotIn("hybrid_log", scoring.grade(q, p, dict(cfg, reference=None)))
        for bad in ['{"probabilities":{}, "probabilities":{}}', '{"answer":"a"}', 'null', '[0.2,0.8]']:
            file = self.tmp / "bad.json"
            file.write_text(bad)
            with self.assertRaises(ValueError):
                scoring.read_submission(file, q)

    def test_failure_mode_keeps_inference_checks_for_scored_trials(self):
        journal = self.tmp / "wire.jsonl"
        model = "deepseek-flash"
        request = dict(type="request", call_id="1", provider="deepseek", model=model)
        response = dict(type="response", call_id="1", status=429)
        self.assertEqual(jobs.inference_calls(journal, model, failed=True), 0)
        journal.write_text("\n".join(map(json.dumps, [request, response])))
        self.assertEqual(jobs.inference_calls(journal, model, failed=True), 1)
        with self.assertRaisesRegex(ValueError, "No successful"):
            jobs.inference_calls(journal, model, failed=False)
        response["status"] = 200
        journal.write_text("\n".join(map(json.dumps, [request, response])))
        self.assertEqual(jobs.inference_calls(journal, model, failed=False), 1)
        journal.write_text(json.dumps({"route": "/bench/search"}))
        with self.assertRaisesRegex(ValueError, "Online retrieval"):
            jobs.inference_calls(journal, model, failed=True)

    def test_failed_trials_remain_visible_but_unscored(self):
        self.fake_trials()
        folder = self.root / "jobs/forecast"
        write_once(folder / "config.json", {})
        trials = sorted(folder.glob("*/result.json"))
        row = load(trials[0])
        row["exception_info"] = {"exception_type": "AgentTimeoutError"}
        trials[0].write_text(json.dumps(row))
        (trials[1].parent / "artifacts/app/prediction.json").write_text("{}")
        with self.assertRaises(ValueError):
            jobs.seal(self.root)
        jobs.seal(self.root, record_failures=True)
        for task in self.catalog["tasks"]:
            name = task["slug"] + ".outcome.json"
            shutil.copyfile(DEFAULT / "questions" / name, self.bank / name)
        with patch.object(jobs, "harbor", side_effect=self.fake_regrade):
            jobs.regrade(self.root, self.source, 2)
        result = collect(self.root)
        self.assertEqual(result["metrics"]["accuracy"]["n"], 3)
        failed = [c for c in result["cases"] if c["failure"]]
        self.assertEqual({c["failure"] for c in failed}, {"AgentTimeoutError", "InvalidSubmission"})
        self.assertTrue(all(not c["rewards"] and c["probabilities"] is None for c in failed))
        self.assertTrue((folder / trials[0].parent.name / "result.json").exists())
        self.assertTrue(report(self.root).is_file())

    def test_pi_provider_and_grade_validation(self):
        self.assertEqual(pi_judge.route("openrouter/z-ai/glm-5.3:free"), ("openrouter-free", "z-ai/glm-5.3:free"))
        self.assertEqual(pi_judge.route("deepseek/deepseek-flash"), ("live", "deepseek-flash"))
        for model in ("openrouter/z-ai/glm-5.3", "openrouter/free", "openrouter/auto", "deepseek/a/b"):
            with self.assertRaises(ValueError):
                pi_judge.route(model)
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "not-for-openrouter"}, clear=True):
            with self.assertRaisesRegex(ValueError, "OPENROUTER_API_KEY"):
                pi_judge.required_key("openrouter-free")
        file = self.tmp / "grade.json"
        result = {f"c{i}": dict(quote="简报引用了两局", reasoning="核对后成立", score="yes") for i in range(5)}
        file.write_text(json.dumps(result))
        self.assertEqual(len(pi_judge.parse_grade(file, "简报引用了两局。")), 5)
        for override in ({"score": 1}, {"quote": "虚构的简报片段"}, {"reasoning": ""}, {"quote": ""}):
            file.write_text(json.dumps(dict(result, c1={**result["c1"], **override})))
            with self.assertRaises(ValueError):
                pi_judge.parse_grade(file, "简报引用了两局。")
        file.write_text('{"c0": {}, "c0": {}}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            pi_judge.parse_grade(file, "简报引用了两局。")

    def test_default_pi_blind_review_isolated_and_resumable(self):
        self.fake_trials()
        jobs.seal(self.root)
        key = "worlds-2026-quarterfinal-blg-dk"
        model = "openrouter/z-ai/glm-5.3:free"
        folder = self.root / "reviews-pi" / key
        attempts = []

        def fake_run(batch, args, harness, name, pending, secret):
            self.assertEqual((harness, name, secret), ("pi", "z-ai/glm-5.3:free", "OPENROUTER_API_KEY"))
            self.assertEqual(args[args.index("-n") + 1], 1)
            attempts.append(len(pending))
            for i, task in enumerate(pending):
                env = batch / "tasks" / task / "environment"
                services = load(env / "docker-compose.yaml")["services"]
                self.assertEqual(services["main"]["network_mode"], "none")
                self.assertEqual(services["gateway"]["command"], [name, "openrouter-free"])
                self.assertNotIn("secret-value", str(services))
                data = env / "data"
                self.assertEqual({f.name for f in data.iterdir()}, {
                    "README.md", "games.jsonl", "question.json", "instruction.md", "brief.md", "prediction.json"})
                self.assertEqual((data / "games.jsonl").read_bytes(),
                                 (self.root / "frozen" / key / "games.jsonl").read_bytes())
                self.assertNotIn("id", load(data / "question.json"))
                self.assertNotIn("Diagnostic", (env.parent / "instruction.md").read_text())
                trial = batch / "jobs/judge" / (task + "__test")
                write_once(trial / "result.json", dict(task_name=task, started_at="2026-01-01T00:00:00Z",
                                                       finished_at="2026-01-01T00:00:03Z"))
                trace = dict(schema_version="ATIF-v1.7", session_id=batch.name + task,
                             agent=dict(name="pi", version=AGENTS["pi"].version),
                             steps=[dict(source="user", step_id=1, message="review"),
                                    dict(source="agent", step_id=2, message="",
                                         tool_calls=[dict(tool_call_id="a", function_name="bash",
                                                          arguments={"command": "python3 check.py"})])])
                write_once(trial / "agent/trajectory.json", trace)
                journal = batch / "wire" / task / "model-context.jsonl"
                journal.parent.mkdir(parents=True)
                journal.write_text("\n".join(map(json.dumps, [
                    dict(type="request", call_id="1", provider="openrouter", model=name),
                    dict(type="response", call_id="1", status=200)])))
                quote = "wrong quote" if len(attempts) == 1 and i == 1 else "Diagnostic"
                write_once(trial / "artifacts/app/grade.json", {
                    f"c{j}": dict(score="yes", reasoning="sample", quote=quote) for j in range(5)})

        with patch.dict(os.environ, OPENROUTER_API_KEY="secret-value", OPEN_ROUTER_API_KEY=""), \
             patch.object(jobs, "run_native", side_effect=fake_run):
            with self.assertRaisesRegex(ValueError, "1 Pi votes pending"):
                review.review(self.root, model, case=key)
            self.assertFalse((folder / "result.json").exists())
            review.review(self.root, model, case=key)
            review.review(self.root, model, case=key)
            with self.assertRaisesRegex(ValueError, "mix"):
                review.review(self.root, "deepseek/deepseek-flash", case=key)
        self.assertEqual(attempts, [3, 1])
        self.assertEqual(collect(self.root, "direct")["metrics"]["rubric"]["n"], 0)
        self.assertEqual(collect(self.root)["metrics"]["rubric"]["n"], 1)
        page = report(self.root).read_text()
        self.assertIn("python3 check.py", page)
        self.assertNotIn("secret-value", page)
        self.assertNotIn("python3 check.py", (self.root / "summary.json").read_text())
        legacy = self.tmp / "legacy"
        shutil.copytree(self.root, legacy, ignore=shutil.ignore_patterns("reviews-pi"))
        write_once(legacy / "reviews" / key / "result.json",
                   dict(model="direct", rubric=40, samples=[], criteria=[]))
        report(legacy, [self.root])
        self.assertEqual([r["metrics"]["rubric"]["n"] for r in load(legacy / "summary.json")], [0, 1])
        report(legacy, [self.root], judge_harness="direct")
        self.assertEqual([r["metrics"]["rubric"]["n"] for r in load(legacy / "summary.json")], [1, 0])
        original = (folder / "result.json").read_text()
        altered = json.loads(original)
        altered["rubric"] = -1
        (folder / "result.json").write_text(json.dumps(altered))
        with self.assertRaisesRegex(ValueError, "majority"):
            report(self.root)
        self.assertNotIn('"rubric": -1', (self.root / "summary.json").read_text())
        (folder / "result.json").write_text(original)
        trial = pi_judge.checked_trial(folder, load(folder / "sample-0.json"))
        (trial / "artifacts/app/grade.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "Changed Pi"):
            report(self.root)

    def test_archived_direct_review_is_read_only_and_bound_to_input(self):
        self.fake_trials()
        jobs.seal(self.root)
        folder = self.root / "reviews/worlds-2026-quarterfinal-blg-dk"
        request = dict(messages=[dict(role="system", content="Review"), dict(role="user", content="{}")])
        write_once(folder / "request.json", request)
        fingerprint = hashlib.sha256(json.dumps(request, ensure_ascii=False).encode()).hexdigest()
        votes = [dict(pass_check=1, reason="checked")] * 5
        for i in range(3):
            write_once(folder / f"sample-{i}.json", dict(votes=votes, call=dict(
                request_sha256=fingerprint, content="test-response", usage=dict(total_tokens=42))))
        review.publish(folder, "deepseek/archived", [votes] * 3, ["rule"] * 5, ["g1", "g2"])
        report(self.root)
        page = (self.root / "Judge.html").read_text()
        self.assertIn('data-start="judge"', page)
        self.assertIn("test-response", page)
        self.assertNotIn("test-response", (self.root / "summary.json").read_text())
        result = load(folder / "result.json")
        self.assertEqual(judge_trace(folder, result)["calls"][0]["usage"], {"total_tokens": 42})
        (folder / "request.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "does not match"):
            judge_trace(folder, result)
        (folder / "request.json").unlink()
        self.assertIsNone(judge_trace(folder, result))

    def test_native_cli_traces_match_tools_to_results(self):
        for agent, events in {
            "dsh": [dict(type="status", phase="step_start"), dict(type="thinking", text="hidden-text"),
                    dict(type="tool_call", callId="id", tool="bash", input={"command": "pwd"}),
                    dict(type="tool_result", callId="id", result="/app"),
                    dict(type="status", phase="step_end", usage=dict(inputTokens=5, outputTokens=3))],
            "mcode": [dict(type="item.completed", timestampMs=1000,
                           item=dict(type="tool_call", toolCall=dict(id="id", name="bash",
                                     input={"command": "pwd"}, output={"content": [dict(type="text", text="/app")]})))],
        }.items():
            folder = self.tmp / agent / "agent"
            folder.mkdir(parents=True)
            events[0]["sessionId"] = "test-session"
            (folder / (agent + ".jsonl")).write_text("\n".join(map(json.dumps, events)))
            export_cli_trace(folder, agent, "0.1", "deepseek-flash", "test")
            view = trace_view(folder.parent)
            self.assertEqual(view["origin"], agent + ".jsonl")
            self.assertEqual(view["steps"][1]["tools"][0]["output"], "/app")
            self.assertNotIn("hidden-text", (folder / "trajectory.json").read_text())

    def test_review_majority_and_citations(self):
        samples = [[{"pass_check": x} for x in row] for row in
                   [[1,0,0,1,1], [1,1,0,1,1], [0,1,1,0,1]]]
        self.assertEqual(review.aggregate(samples, ["a", "b"]), [20,20,0,20,20])
        self.assertEqual(review.aggregate(samples, ["a"])[0], 0)
        with self.assertRaises(ValueError):
            review.aggregate(samples[:2], ["a", "b"])
