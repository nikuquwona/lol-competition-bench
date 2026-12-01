import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from evaluation.cli.search import SearchSession, DeepSeekSearch
from forecasting.core import compile_task, question, score, prediction, settle, write_once, record_prediction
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
            self.assertIn(Q["as_of"], (case / "task/instruction.md").read_text())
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
            self.assertIn("1.0000", output.read_text())
            with self.assertRaises(FileExistsError):
                write_once(case / "outcome.json", outcome)


    def test_observed_trajectory(self):
        from forecasting.trajectory import observed_trajectory
        log = next(Path("evaluation/examples/featured-five-deepseek/jobs").rglob("trajectory.jsonl"))
        data = observed_trajectory(log, "question", {"cli": "codex", "version": "test", "requested_model": "deepseek-v4-pro"}, "test")
        self.assertEqual(data["schema_version"], "ATIF-v1.7")
        self.assertTrue(any(step.get("tool_calls") for step in data["steps"]))
        try:
            from harbor.models.trajectories import Trajectory
        except ImportError:
            return
        Trajectory.model_validate(data)
