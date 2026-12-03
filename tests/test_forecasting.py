import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from evaluation.cli.search import SearchSession, DeepSeekSearch
from forecasting.core import compile_task, question, score, prediction, settle, write_once, record_prediction, PROBABILITY_PROTOCOL, LEGACY_PROTOCOL
from forecasting.cli import aggregate

Q = dict(id="test", dataset="test-dataset", event="Test event", category="winner",
         question="Who wins?", options=["a", "b"], as_of="2026-11-08T12:00:00Z",
         cutoff="2026-11-08T13:00:00Z", source="https://example.org/question",
         resolution_rule="Official winner")


class ForecastTests(unittest.TestCase):
    def test_contract(self):
        self.assertEqual(score({"answer": "a"}, Q["options"], "a"), 1)
        self.assertEqual(score({"answer": "b"}, Q["options"], "a"), 0)
        with self.assertRaises(ValueError):
            prediction({"answer": "c"}, Q["options"])
        with self.assertRaises(ValueError):
            prediction({"a": .8, "b": .2}, Q["options"])

    def test_probability_contract_and_proper_score(self):
        options = ["a", "b", "c"]
        forecast = {"probabilities": {"a": .7, "b": .2, "c": .1}}
        self.assertAlmostEqual(score(forecast, options, "a"), .93)
        self.assertAlmostEqual(score(forecast, options, "b"), .43)
        for invalid in [
            {"probabilities": {"a": 1, "b": 0}},
            {"probabilities": {"a": .7, "b": .2, "c": .2}},
            {"probabilities": {"a": True, "b": 0, "c": 0}},
            {"probabilities": {"a": float("nan"), "b": .2, "c": .8}},
            {"probabilities": {"a": 1.1, "b": -.1, "c": 0}},
            {"answer": "a"},
        ]:
            with self.assertRaises(ValueError):
                prediction(invalid, options, allow_legacy=False)
        def expected(p):
            pred = {"probabilities": {"a": p, "b": 1-p}}
            return .7*score(pred, ["a", "b"], "a") + .3*score(pred, ["a", "b"], "b")
        self.assertGreater(expected(.7), expected(.99))
        self.assertGreater(expected(.7), expected(.5))

    def test_probability_receipt_separate_from_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case = root / Q["id"]
            write_once(case / "question.json", Q)
            write_once(case / "outcome.json", {"question_id": Q["id"], "answer": "a",
                       "source": "https://example.org/result", "observed_at": "2026-11-08T14:00:00Z"})
            pred = case / "prediction.json"
            write_once(pred, {"probabilities": {"a": .7, "b": .3}})
            config = {"mode": "live", "prediction_protocol": PROBABILITY_PROTOCOL}
            receipt = record_prediction(Q, pred, config, "2026-11-08T12:30:00Z")
            write_once(case / "predictions/prob.json", receipt)
            legacy = {**receipt, "configuration": {"mode": "live"}, "prediction": {"answer": "a"}}
            write_once(case / "predictions/legacy.json", legacy)
            report = aggregate(root)
            groups = {g["configuration"]["prediction_protocol"]: g for g in report["leaderboard"] if g["dimension"] == "all"}
            self.assertEqual(groups[LEGACY_PROTOCOL]["mean_reward"], 1)
            self.assertAlmostEqual(groups[PROBABILITY_PROTOCOL]["mean_reward"], .91)
            self.assertEqual(len(groups), 2)

    def test_search(self):
        session = SearchSession("fixture", Q["as_of"])
        from evaluation.cli.search import FixtureSearch
        session.backend = Mock(wraps=FixtureSearch())
        session.backend.warning = FixtureSearch.warning
        session.backend.search.return_value = ({}, {"results": [
            {"title": "old", "date": "2026-11-07T00:00:00Z"},
            {"title": "same day", "date": "2026-11-08T00:00:00Z"},
            {"title": "unknown", "date": None}]})
        _, result = session.query({"query": "event"})
        self.assertEqual([r["title"] for r in result["results"]], ["old"])
        doc = result["results"][0]
        self.assertEqual(session.fetch({"id": doc["id"]})[1]["document"]["title"], "old")
        with self.assertRaises(ValueError):
            session.fetch({"id": "not-returned"})
        session.backend.search.assert_called_once_with("event", Q["as_of"])
        with self.assertRaises(ValueError):
            session.query({"query": "event", "before": "2099-01-01"})
        with self.assertRaises(ValueError):
            DeepSeekSearch("dummy").search("event before:2099", Q["as_of"])

    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case = root / Q["id"]
            write_once(case / "question.json", question(Q))
            compile_task(Q, case / "task")
            self.assertFalse((case / "task/tests").exists())
            instruction = (case / "task/instruction.md").read_text()
            self.assertIn(Q["as_of"], instruction)
            self.assertIn("professional League of Legends (LoL)", instruction)
            pred = case / "prediction.json"
            write_once(pred, {"answer": "a"})
            receipt = record_prediction(Q, pred, {"search_provider": "deepseek"}, "2026-11-08T12:30:00Z")
            write_once(case / "predictions/entrant.json", receipt)
            self.assertIsNone(aggregate(root)["cases"][0]["reward"])
            outcome = settle(Q, {"question_id": Q["id"], "answer": "a", "source": "https://example.org/result", "observed_at": "2026-11-08T14:00:00Z"})
            write_once(case / "outcome.json", outcome)
            self.assertEqual(aggregate(root)["cases"][0]["reward"], 1)
            from forecasting.dashboard import render
            output = root / "dashboard.html"
            render(root, output)
            self.assertIn("Who wins?", output.read_text())
            from forecasting.dashboard import collect
            payload = collect(root, output)
            row = next(r for r in payload["rows"] if r["question_id"] == Q["id"])
            self.assertEqual(row["reward"], 1)
            self.assertGreaterEqual(len(payload["questions"]), 20)
            self.assertIn('id="bench-data"', output.read_text())
            with self.assertRaises(FileExistsError):
                write_once(case / "outcome.json", outcome)


    def test_bundled_forecast_questions(self):
        from collections import Counter

        paths = sorted(Path("datasets/forecasting").rglob("*.question.json"))
        self.assertGreaterEqual(len(paths), 20)
        ids = set()
        categories = Counter()
        with tempfile.TemporaryDirectory() as tmp:
            for path in paths:
                q = question(json.loads(path.read_text()))
                self.assertNotIn(q["id"], ids)
                ids.add(q["id"])
                outcome_path = path.with_name(path.name.replace(".question.json", ".outcome.json"))
                settle(q, json.loads(outcome_path.read_text()))
                categories[q["category"]] += 1
                task = Path(tmp) / q["id"]
                compile_task(q, task)
                self.assertFalse((task / "tests").exists())
                self.assertNotIn(q["source"], (task / "environment/snapshot.json").read_text())
        self.assertEqual(categories["stage_qualification"], 16)
        self.assertEqual(categories["series_winner"], 4)

    def test_native_harbor_mcp_task(self):
        from forecasting.native import prepare
        import tomllib

        with tempfile.TemporaryDirectory() as tmp:
            task = prepare(Q, Path(tmp), "codex", "deepseek-v4-pro", "fixture", "fixture")
            config = tomllib.loads((task / "task.toml").read_text())
            self.assertEqual(config["environment"]["mcp_servers"][0]["name"], "benchmark_search")
            self.assertEqual(config["environment"]["mcp_servers"][0]["transport"], "stdio")
            try:
                from harbor.models.task.config import TaskConfig
            except ImportError:
                TaskConfig = None
            if TaskConfig:
                native_config = TaskConfig.model_validate_toml((task / "task.toml").read_text())
                self.assertEqual(native_config.environment.mcp_servers[0].name, "benchmark_search")
            compose = json.loads((task / "environment/docker-compose.yaml").read_text())
            self.assertEqual(compose["services"]["main"]["network_mode"], "none")
            self.assertEqual(compose["services"]["gateway"]["network_mode"], "none")
            self.assertNotIn("BENCH_SECRETS_DIR", json.dumps(compose["services"]["main"]))
            self.assertNotIn("BENCH_WIRE_DIR", json.dumps(compose["services"]["main"]))
            self.assertIn("benchmark_search MCP", (task / "instruction.md").read_text())


    def test_gateway_denies_uncontrolled_native_web_tools(self):
        from evaluation.cli.gateway import validate
        for name in ("WebSearch", "WebFetch", "FetchURL", "web_search"):
            with self.assertRaises(ValueError):
                validate({"model": "m", "tools": [{"type": "function", "name": name}]},
                         "m", controlled_search=True)
        validate({"model": "m", "reasoning_effort": "high"}, "m", controlled_search=True)
        validate({"model": "m", "tools": [{"type": "namespace", "name": "mcp__benchmark_search",
                 "tools": [{"type": "function", "name": "search"}]}]}, "m", controlled_search=True)

    def test_atif_dashboard_details(self):
        from forecasting.dashboard import run_details, safe_json

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            trace = {
                "schema_version": "ATIF-v1.7",
                "session_id": "sample",
                "agent": {"name": "codex", "version": "0.167.0", "model_name": "m"},
                "steps": [{"step_id": 1, "source": "agent", "message": "<script>test</script>",
                           "model_name": "m", "tool_calls": [{"tool_call_id": "c1", "function_name": "search", "arguments": {"query": "test"}}],
                           "observation": {"results": [{"source_call_id": "c1", "content": '{"results":[]}' }]},
                           "metrics": {"prompt_tokens": 10, "completion_tokens": 2}}],
                "final_metrics": {"total_steps": 1}
            }
            write_once(root / "agent/trajectory.json", trace)
            details = run_details(root, root / "dashboard.html")
            self.assertEqual(details["atif"]["schema_version"], "ATIF-v1.7")
            call = details["steps"][0]["tool_calls"][0]
            result = details["steps"][0]["observation"]["results"][0]
            self.assertEqual(call["tool_call_id"], result["source_call_id"])
            self.assertEqual(details["steps"][0]["metrics"]["prompt_tokens"], 10)
            self.assertNotIn("<script>", safe_json(details))

    def test_clock_normalization_preserves_user_and_tool_evidence(self):
        from evaluation.cli.clock_policy import normalize_context
        env = "<environment_context>\n<current_date>2026-12-01</current_date>\n</environment_context>"
        body = {"input": [
            {"role": "user", "content": [{"text": env}]},
            {"role": "user", "content": [{"text": env}], "internal_chat_message_metadata_passthrough": {"content_item_kinds": ["environments.environment_context"], "create_time": 123}},
            {"role": "tool", "content": [{"text": env}]},
        ], "messages": [
            {"role": "system", "content": "# Environment\nYou have been invoked in the following environment:\nToday's date is 2026-12-01."},
            {"role": "assistant", "content": "Today's date is 2026-12-01."},
        ]}
        self.assertEqual(normalize_context(body, Q["as_of"]), {"codex_environment": 1, "environment_reminder": 1, "client_trace_metadata_removed": 1})
        self.assertEqual(body["input"][0]["content"][0]["text"], env)
        self.assertEqual(body["input"][2]["content"][0]["text"], env)
        self.assertIn("2026-11-08", body["input"][1]["content"][0]["text"])
        self.assertNotIn("internal_chat_message_metadata_passthrough", body["input"][1])
        self.assertIn("2026-11-08", body["messages"][0]["content"])
        self.assertIn("2026-12-01", body["messages"][1]["content"])

    def test_batch_selection_and_dimensions(self):
        from forecasting.batch import select
        from forecasting.dashboard import CATALOG
        from collections import Counter
        from forecasting.core import load
        selected = select(CATALOG, 20)
        self.assertEqual(selected, select(CATALOG, 20))
        self.assertEqual(len(set(selected)), 20)
        qs = [question(load(path)) for path in selected]
        self.assertEqual(len({q["category"] for q in qs}), 11)
        self.assertEqual(Counter(q["dataset"] for q in qs), {
            "worlds-2026-crystal-ball": 10, "worlds-2026-pickems": 10})
        self.assertEqual({q["dimensions"]["phase"] for q in qs}, {"pre_tournament", "pre_stage", "pre_series"})
        with self.assertRaises(ValueError):
            question({**Q, "dimensions": {"phase": "missing", "subject": "team"}})

    def test_retrospective_diagnostic_and_contamination_not_ranked(self):
        from forecasting.integrity import classify
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            receipt_path = root / "predictions" / "entrant.json"
            q = {**Q, "as_of": "2026-10-14T00:00:00Z", "cutoff": "2026-10-15T00:00:00Z"}
            replay = {"configuration": {"mode": "live"}, "submitted_at": "2026-12-01T00:00:00Z"}
            self.assertEqual(classify(root, receipt_path, replay, q)["status"], "unverified_replay")
            self.assertFalse(classify(root, receipt_path, replay, q)["eligible"])
            live = {**replay, "submitted_at": "2026-10-14T12:00:00Z"}
            self.assertTrue(classify(root, receipt_path, live, q)["eligible"])
            write_once(root / "reviews" / receipt_path.name, {"status": "contaminated", "evidence": [{"reason": "later results", "call_id": 2}]})
            self.assertFalse(classify(root, receipt_path, live, q)["eligible"])
            self.assertEqual(classify(root, receipt_path, replay, q)["status"], "contaminated")

    def test_archive_assisted_search_fail_closed(self):
        from unittest.mock import patch
        from evaluation.cli.search import archived_document, ArchiveAssistedSearch, SearchSession
        candidate = {"url": "https://example.org/article", "date": "2026-10-13T00:00:00Z",
                     "title": "Current title", "snippet": "Post-event spoiler", "content": "Post-event spoiler"}
        before = "20261013000000"
        after = "20261022000000"
        as_of = "2026-10-14T00:00:00Z"
        capture = lambda when: json.dumps({"archived_snapshots": {"closest": {"status": "200", "available": True, "timestamp": when}}}).encode()
        with patch("evaluation.cli.search.archive_request", return_value=(capture(after), {})) as mock:
            self.assertIsNone(archived_document(candidate, as_of))
            self.assertEqual(mock.call_count, 1)
        headers = {"memento-datetime": "Tue, 13 Oct 2026 00:00:00 GMT", "content-type": "text/html; charset=utf-8"}
        html = b"<title>Archived title</title><p>Pre-event evidence</p><script>Post-event spoiler</script>"
        with patch("evaluation.cli.search.archive_request", side_effect=[(capture(before), {}), (html, headers)]):
            doc = archived_document(candidate, as_of)
            self.assertEqual(doc["title"], "Archived title")
            self.assertNotIn("spoiler", doc["content"])
            self.assertEqual(doc["capture_timestamp"], before)
        with patch("evaluation.cli.search.archive_request", side_effect=[(capture(before), {}), (html, {})]):
            self.assertIsNone(archived_document(candidate, as_of))
        with patch("evaluation.cli.search.DeepSeekSearch.search", return_value=({"query": "q"}, {"results": [candidate]})), patch("evaluation.cli.search.archived_document", return_value=None):
            session = SearchSession("deepseek-archive", as_of, "dummy")
            request, output = session.query({"query": "q"})
            self.assertEqual(output["results"], [])
            self.assertEqual(request["archive_candidates"], 1)
            self.assertEqual(request["archive_verified"], 0)
            self.assertNotIn("Post-event spoiler", json.dumps(output))
