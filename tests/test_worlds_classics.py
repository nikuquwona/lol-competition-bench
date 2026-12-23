"""Audit against operator-side scoreboards, never with model output or API credentials."""
from collections import Counter
from datetime import timedelta
import csv
import json
from statistics import mean
from pathlib import Path
import tempfile
import unittest

from forecasting.gateway.clock_policy import normalize_context
from forecasting.core import load, settle, stamp, write_once
from forecasting.offline.dataset import DEFAULT, POLICY, freeze
from forecasting.offline.scoring import grade
from forecasting.offline.evidence import read_log, select_games
from forecasting.offline.review import references
from forecasting.offline.pi_judge import build_task

SOURCE = DEFAULT.parent / "worlds-classics"
BANK = SOURCE / "questions"


class WorldsClassics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.manifest = freeze(SOURCE, cls.root, "codex", "deepseek-flash")
        cls.catalog = load(SOURCE / "catalog.json")
        cls.scores = load(SOURCE / "private/scoreboards.json")

    def test_release_coverage_and_outcomes(self):
        categories = Counter()
        reviewed = reference = 0
        self.assertEqual(len(self.manifest["items"]), 24)
        self.assertEqual(len(self.scores), 14)
        for item in self.catalog["tasks"]:
            key = item["slug"]
            q = load(BANK / f"{key}.question.json")
            score = self.scores[key.rsplit("-", 1)[0]]
            winners = score["winners"]
            self.assertEqual(set(winners) | set(item["teams"]), set(score["teams"]))
            self.assertEqual(winners.count(winners[-1]), 3)
            self.assertEqual(max(Counter(winners[:-1]).values()), 2)
            category = q["category"]
            categories[category] += 1
            expected = dict(game_winner=winners[2], series_winner=winners[-1],
                            series_length="打满五局" if len(winners) == 5 else "不足五局")
            self.assertEqual(settle(q, load(BANK / f"{key}.outcome.json"))["answer"], expected[category])
            self.assertEqual(score["starts"][2 if category == "game_winner" else 0], item["target_start"])
            self.assertLess(stamp(q["as_of"]) + timedelta(minutes=15), stamp(item["target_start"]))
            bundle = self.root / "frozen" / key
            reviewed += int((bundle / "rubric.json").exists())
            if (bundle / "reference.json").exists():
                ref = load(bundle / "reference.json")
                self.assertNotEqual(category, "game_winner")
                self.assertLessEqual(stamp(q["as_of"]) - stamp(ref["observed_at"]), timedelta(days=1))
                reference += 1
        self.assertEqual(categories, dict(series_winner=14, game_winner=7, series_length=3))
        self.assertEqual((reviewed, reference), (21, 8))

    def test_exact_evidence_boundaries_and_public_fields(self):
        log = list(map(json.loads, (SOURCE / "evidence/games.jsonl").read_text().splitlines()))
        self.assertEqual(Counter(g["pool"] for g in log), {"2024": 179, "2025": 161})
        for item in self.catalog["tasks"]:
            key = item["slug"]
            q = load(BANK / f"{key}.question.json")
            task = self.root / "tasks" / key
            data = task / "environment/data"
            public = load(data / "question.json")
            self.assertEqual(set(public), {"question", "options", "resolution_rule"})
            self.assertEqual(public["options"], q["options"])
            self.assertEqual({p.name for p in data.iterdir()}, {"README.md", "games.jsonl", "question.json"})
            self.assertTrue((data / "question.json").stat().st_mode & 0o004)
            content = (task / "instruction.md").read_text() + "".join(p.read_text() for p in data.iterdir())
            self.assertNotRegex(content, r'20\d\d-\d\d-\d\d|as_of|cutoff|started_at|source_id|published|赛后|赔率|盘口|polymarket|https?://')
            self.assertNotRegex((task / "instruction.md").read_text(), r'20\d\d|日期|截止|未来|信息时点')
            self.assertNotIn(q["as_of"][:10], str(load(task / "environment/docker-compose.yaml")["services"]["main"]))
            rows = list(map(json.loads, (data / "games.jsonl").read_text().splitlines()))
            actual = [g["id"] for g in rows]
            expected = [g["id"] for g in log if g["pool"] == item["pool"]
                        and stamp(g["started_at"])+timedelta(seconds=g["duration"]+180) <= stamp(q["as_of"])]
            self.assertEqual(actual, expected)
            self.assertEqual({g["patch"] for g in rows if g["stage"] != "MSI"},
                             {self.catalog["pools"][item["pool"]]["patch"]})
            here = [g for g in rows if g["series"] == item["series"]]
            if q["category"] == "game_winner":
                self.assertEqual([g["n"] for g in here], [1, 2])
                self.assertEqual(len({p["champion"] for g in here for p in g["players"]}), 20)
                self.assertEqual([g["blue" if g["blue_win"] else "red"] for g in here],
                                 self.scores[key.rsplit("-", 1)[0]]["winners"][:2])
            else:
                self.assertFalse(here)
            self.assertEqual({t for t in item["teams"] if any(t in (g["blue"], g["red"]) for g in rows)},
                             set(item["teams"]))

    def test_inconsistent_roster_or_draft_is_rejected(self):
        game = json.loads((SOURCE / "evidence/games.jsonl").read_text().splitlines()[0])
        path = self.root / "invalid.jsonl"
        for field, value in [("role", "unknown"), ("side", "red"), ("champion", "unknown")]:
            changed = json.loads(json.dumps(game))
            player = next(p for p in changed["players"] if p["side"] == "blue")
            player[field] = value
            path.write_text(json.dumps(changed))
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "lineup"):
                read_log(path, self.catalog["pools"])

    def test_published_leaderboard_uses_common_questions(self):
        """Reproduce the public scores from forecasts, without private model logs."""
        repo = Path(__file__).resolve().parents[1]
        with (repo / "docs/forecasts.csv").open() as file:
            table = csv.DictReader(file)
            agents = table.fieldnames[4:]
            rows = list(table)
        self.assertEqual(len(rows), len(self.manifest["items"]))
        self.assertEqual({row["question_id"] for row in rows}, set(self.manifest["items"]))
        shared = [row for row in rows if all(row[a] for a in agents)]
        self.assertEqual(len(shared), 21)
        names = {"mcode": "MiniMax Code", "dsh": "dsh", "kimi": "Kimi Code", "claude": "Claude Code"}
        readme = (repo / "README.md").read_text()
        for agent in agents:
            key = agent.split("@")[0]
            scores = []
            for row in shared:
                qid = row["question_id"]
                q = load(BANK / f"{qid}.question.json")
                self.assertEqual(q["options"], [row["first_option"], row["second_option"]])
                outcome = load(BANK / f"{qid}.outcome.json")
                self.assertEqual(outcome["answer"], row["outcome"])
                ref = self.root / "frozen" / qid / "reference.json"
                cfg = dict(outcome=outcome, reference=load(ref) if ref.is_file() else None, **POLICY)
                p = float(row[agent])
                scores.append(grade(q, {"probabilities": dict(zip(q["options"], [p, 1-p]))}, cfg))
            n = sum(bool(r[agent]) for r in rows)
            correct = sum(s["accuracy"] for s in scores)
            brier = mean(s["brier_reward"] for s in scores)
            hybrid = [s["hybrid_log"] for s in scores if "hybrid_log" in s]
            self.assertEqual(len(hybrid), 7)
            line = f'| {names.get(key, key.title())} | {n}/24 | {correct:g}/21 | {brier:.4f} | {mean(hybrid):.4f} |'
            self.assertIn(line, readme.replace("−", "-"))

    def test_wrong_window_cannot_reveal_a_game(self):
        log = read_log(SOURCE / "evidence/games.jsonl", self.catalog["pools"])
        item = next(t for t in self.catalog["tasks"] if t["slug"].endswith("game3"))
        q = load(BANK / (item["slug"] + ".question.json"))
        for observation in ("2025-10-28T00:00:00Z", item["target_start"]):
            with self.assertRaises(ValueError):
                select_games(log["2025"], self.catalog["pools"]["2025"], item, dict(q, as_of=observation))

    def test_blind_packet_has_only_public_game_context(self):
        key = "w2025-f-kt-t1-game3"
        bundle = self.root / "frozen" / key
        app = self.root / "sample"
        write_once(app / "prediction.json", {"probabilities": {"KT Rolster": .5, "T1": .5}})
        (app / "brief.md").write_text("引用 F-G1，F-G20。")
        task = self.root / "vote"
        build_task(task, bundle, app, "test", "mock", "fixture")
        data = task / "environment/data"
        evidence = [(p.name, p.read_text()) for p in data.iterdir()]
        _, citations = references(bundle, (data / "brief.md").read_text())
        self.assertEqual(citations, ["F-G1"])
        self.assertNotRegex(json.dumps(evidence), r'2025-|F-G3|polymarket|observed_at|reference.json|source_id')


class OfflineClock(unittest.TestCase):
    def test_offline_removes_harness_dates_only(self):
        date = "2025-11-09"
        env = f"<environment_context>\n<cwd>/app</cwd><current_date>{date}</current_date><timezone>UTC</timezone>\n</environment_context>"
        system = "# Environment\nYou have been invoked in the following environment:\nToday's date is " + date + "."
        reminder = f"<system-reminder>\nToday's date is {date}, in the local client machine's timezone (UTC).\n</system-reminder>"
        body = dict(input=[dict(role="user", content=[dict(text=env)],
                         internal_chat_message_metadata_passthrough=dict(content_item_kinds=["environments.environment_context"]))],
                    messages=[dict(role="system", content=[dict(text=system)]), dict(role="user", content=reminder),
                              dict(role="tool", content=reminder), dict(role="user", content=env)])
        normalize_context(body)
        self.assertNotIn(date, str(body["messages"][:2]) + str(body["input"]))
        self.assertIn("/app", str(body["input"]))
        self.assertEqual(body["messages"][2]["content"], reminder)
        self.assertEqual(body["messages"][3]["content"], env)
