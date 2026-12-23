"""Audit against operator-side scoreboards, never with model output or API credentials."""
from collections import Counter
from datetime import timedelta
import csv
import json
import re
from statistics import mean
from pathlib import Path
import tempfile
import unittest

from forecasting.gateway.clock_policy import normalize_context
from forecasting.core import load, settle, stamp, write_once
from forecasting.offline.dataset import DEFAULT, POLICY, freeze
from forecasting.offline.scoring import grade
from forecasting.offline.evidence import read_log, read_supplements, select_games, write_supplements
from forecasting.offline.review import aggregate, references
from forecasting.offline.pi_judge import build_task

SOURCE = DEFAULT.parent / "worlds-classics"
BANK = SOURCE / "questions"
PUBLIC = {"README.md", "question.json", "games.jsonl", "regional.jsonl", "patch.json", "ranked.jsonl"}


def jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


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
        self.assertEqual(self.manifest["snapshot"], "worlds-classics-v2")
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
        self.assertEqual((reviewed, reference), (24, 8))

    def test_exact_evidence_boundaries_and_public_fields(self):
        log = jsonl(SOURCE / "evidence/games.jsonl")
        self.assertEqual(Counter(g["pool"] for g in log), {"2024": 179, "2025": 161})
        for item in self.catalog["tasks"]:
            key = item["slug"]
            q = load(BANK / f"{key}.question.json")
            task = self.root / "tasks" / key
            data = task / "environment/data"
            public = load(data / "question.json")
            self.assertEqual(set(public), {"question", "options", "resolution_rule"})
            self.assertEqual(public["options"], q["options"])
            self.assertEqual({p.name for p in data.iterdir()}, PUBLIC)
            self.assertTrue(all((data / name).stat().st_mode & 0o004 for name in PUBLIC))
            content = (task / "instruction.md").read_text() + "".join(p.read_text() for p in data.iterdir())
            self.assertNotRegex(content, r'20\d\d-\d\d-\d\d|as_of|cutoff|started_at|source_id|published|赛后|赔率|盘口|polymarket|https?://')
            self.assertNotRegex((task / "instruction.md").read_text(), r'20\d\d|日期|截止|未来|信息时点')
            self.assertNotIn(q["as_of"][:10], str(load(task / "environment/docker-compose.yaml")["services"]["main"]))
            rows = jsonl(data / "games.jsonl")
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

    def test_regional_patch_and_ranked_snapshots(self):
        evidence = SOURCE / "evidence"
        regional = jsonl(evidence / "regional.jsonl")
        patches = jsonl(evidence / "patches.jsonl")
        ranked = jsonl(evidence / "ranked.jsonl")
        self.assertEqual({g["stage"] for g in regional}, {"LCK", "LPL", "LCS", "LCP", "LEC"})
        self.assertEqual(len(regional), 516)
        self.assertEqual(len({(r["pool"], r["series"]) for r in regional}), 190)
        self.assertEqual(len(ranked), 53)
        self.assertEqual(len({r["id"] for r in ranked}), len(ranked))
        self.assertEqual(len({(r["source"], r["player"]) for r in ranked}), len(ranked))
        self.assertCountEqual([p["pool"] for p in patches], self.catalog["pools"])
        sources = {}
        for record in ranked:
            record["sample"] = sources.setdefault(record["source"], f"SRC{len(sources)+1}")
        self.assertEqual(len(sources), 35)
        for item in self.catalog["tasks"]:
            pool, key, teams = item["pool"], item["slug"], set(item["teams"])
            data = self.root / "tasks" / key / "environment/data"
            cutoff = stamp(load(BANK / f"{key}.question.json")["as_of"])
            games = jsonl(data / "games.jsonl")
            with self.subTest(case=key):
                eligible = [g for g in regional if g["pool"] == pool and teams & {g["red"], g["blue"]}
                            and stamp(g["started_at"]) + timedelta(seconds=g["duration"] + 180) <= cutoff]
                local = jsonl(data / "regional.jsonl")
                self.assertTrue(local)
                self.assertEqual(local, [{k: v for k, v in g.items() if k not in {"pool", "source_id", "started_at"}}
                                         for g in eligible])
                self.assertEqual(len({g["id"] for g in games + local}), len(games) + len(local))
                patch = next(p for p in patches if p["pool"] == pool)
                self.assertLessEqual(stamp(patch["published_at"]), cutoff)
                self.assertEqual(patch["patch"], self.catalog["pools"][pool]["patch"])
                self.assertTrue(patch["changes"])
                self.assertEqual(load(data / "patch.json"), {"patch": patch["patch"], "changes": patch["changes"]})
                roster = {(g[p["side"]], p["name"]) for g in games if g["stage"] != "MSI"
                          for p in g["players"] if g[p["side"]] in teams}
                expected = []
                for record in ranked:
                    age = cutoff - stamp(record["published_at"])
                    if (record["pool"] == pool and age.days >= 0
                            and (record["team"], record["player"]) in roster):
                        public = {k: v for k, v in record.items() if k not in {"pool", "published_at", "source"}}
                        expected.append(dict(public, age_days=age.days))
                self.assertEqual(jsonl(data / "ranked.jsonl"), expected)
                self.assertTrue(1 <= len(expected) <= 15)
                self.assertTrue(203 <= len(local) + len(games) <= 280)

    def test_missing_fields_and_team_gold_signs_match_the_guide(self):
        folder = SOURCE / "evidence"
        for game in jsonl(folder / "games.jsonl") + jsonl(folder / "regional.jsonl"):
            missing = game["stage"] == "LPL" or (game["pool"], game["stage"]) == ("2024", "MSI")
            with self.subTest(game=game["id"], pool=game["pool"]):
                self.assertEqual(game["blue_gd15"] is None, missing)
                for side, sign in (("blue", 1), ("red", -1)):
                    players = [p for p in game["players"] if p["side"] == side]
                    for player in players:
                        for field in ("gd15", "csd15"):
                            self.assertEqual(player[field] is None, missing)
                    if not missing:
                        self.assertEqual(sum(p["gd15"] for p in players), sign * game["blue_gd15"])
                    stats = game["stats"][side]
                    self.assertEqual(stats["firstbaron"] is None, missing)
                    for field in ("firstdragon", "firsttower", "void_grubs", "heralds"):
                        self.assertEqual(stats[field] is None, missing and game["pool"] == "2024")

    def test_supplements_exclude_future_and_unconfirmed_players(self):
        item = next(t for t in self.catalog["tasks"] if t["slug"] == "w2025-f-kt-t1-series")
        q = load(BANK / (item["slug"] + ".question.json"))
        cutoff = stamp(q["as_of"])
        future = cutoff + timedelta(seconds=1)
        games = jsonl(self.root / "frozen" / item["slug"] / "games.jsonl")
        regional, patches, ranked = read_supplements(SOURCE / "evidence", self.catalog["pools"])
        pool = item["pool"]
        # A player seen only at MSI does not establish a Worlds appearance for this team.
        name = "MSIOnly"
        msi = next(g for g in games if g["stage"] == "MSI" and "T1" in (g["blue"], g["red"]))
        next(p for p in msi["players"] if msi[p["side"]] == "T1")["name"] = name
        row = next(r for season, _, r in ranked if season == pool and r["team"] == "T1")
        examples = [(pool, future, row), (pool, cutoff, dict(row, player=name)),
                    (pool, cutoff, dict(row, team="KT Rolster"))]
        extra = dict(msi, id="LCK999-G1", stage="LCK")
        regional[pool].append((future, extra))
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            write_supplements(target, (regional, patches, examples), item, q, games)
            self.assertEqual(jsonl(target / "ranked.jsonl"), [])
            self.assertNotIn(extra["id"], {g["id"] for g in jsonl(target / "regional.jsonl")})
            patches[pool] = future, patches[pool][1]
            with self.assertRaisesRegex(ValueError, "Patch"):
                write_supplements(target, (regional, patches, examples), item, q, games)

    def test_open_briefs_and_private_case_specific_examples(self):
        self.assertEqual(self.manifest["min_game_ids"], 0)
        votes = [[{"pass_check": 1}] * 5 for _ in range(3)]
        self.assertEqual(aggregate(votes, [], self.manifest["min_game_ids"]), [20] * 5)
        tasks = self.catalog["tasks"]
        examples = {i: set() for i in (1, 2, 4)}
        submissions = set()
        for item in tasks:
            key = item["slug"]
            task = self.root / "tasks" / key
            data = task / "environment/data"
            prompt = (task / "instruction.md").read_text()
            self.assertIn("/app/brief.md", prompt)
            self.assertNotRegex(prompt, r"(?:至少|必须|不少于)\s*[2两二]\s*条|反证或条件|请从|切入")
            submissions.add(prompt.split("/app/prediction.json", 1)[-1].strip())
            rubric = load(self.root / "frozen" / key / "rubric.json")
            self.assertEqual(rubric["id"], key)
            self.assertRegex(rubric["scale"], r"示例.*(?:非|不).*必答|允许等价")
            self.assertEqual(len(set(rubric["criteria"])), 5)
            criteria = "\n".join(rubric["criteria"])
            self.assertNotRegex(criteria, r"至少\s*[2两二]\s*条|赔率|盘口|https?://")
            game_ids = {g["id"] for name in ("games.jsonl", "regional.jsonl") for g in jsonl(data / name)}
            cited = set(re.findall(r"(?<![A-Za-z0-9_-])[A-Z]+\d*-G\d+(?![A-Za-z0-9_-])", criteria))
            self.assertTrue(cited, key)
            self.assertFalse(cited - game_ids, key)
            for i, seen in examples.items():
                criterion = rubric["criteria"][i]
                self.assertNotIn(criterion, prompt)
                seen.add(criterion)
        self.assertEqual(len(submissions), 1)
        for seen in examples.values():
            self.assertEqual(len(seen), len(tasks))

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
        self.assertEqual(len(agents), 6)
        self.assertTrue(shared)
        with (repo / "docs/usage.csv").open() as file:
            usage = {(r["question_id"], r["agent"]): r for r in csv.DictReader(file)}
        self.assertEqual(set(usage), {(row["question_id"], a) for a in agents for row in rows})
        for row in rows:
            for a in agents:
                record = usage[row["question_id"], a]
                self.assertEqual(bool(row[a]), record["status"] == "settled")
                if record["tokens"]:
                    self.assertEqual(int(record["input_tokens"]) + int(record["output_tokens"]), int(record["tokens"]))
                else:
                    self.assertFalse(record["input_tokens"] or record["output_tokens"])

        def rate(unit, scale, agent, scores):
            metered = [(s["brier_reward"], int(usage[row["question_id"], agent][unit]))
                       for s, row in zip(scores, shared)
                       if all(int(usage[row["question_id"], a][unit] or 0) > 0 for a in agents)]
            return scale * sum(score for score, _ in metered) / sum(cost for _, cost in metered)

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
            tokens = rate("tokens", 1_000_000, agent, scores)
            turns = rate("turns", 10, agent, scores)
            line = (f'| {names.get(key, key.title())} | {n}/24 | {correct:g}/{len(shared)} | {brier:.4f} | '
                    f'{mean(hybrid):.4f} | {tokens:.4f} | {turns:.4f} |')
            self.assertIn(line, readme.replace("−", "-"))

    def test_wrong_window_cannot_reveal_a_game(self):
        log = read_log(SOURCE / "evidence/games.jsonl", self.catalog["pools"])
        item = next(t for t in self.catalog["tasks"] if t["slug"].endswith("game3"))
        q = load(BANK / (item["slug"] + ".question.json"))
        for observation in ("2025-10-28T00:00:00Z", item["target_start"]):
            with self.assertRaises(ValueError):
                select_games(log["2025"], self.catalog["pools"]["2025"], item, dict(q, as_of=observation))

    def test_blind_packet_has_only_public_game_context(self):
        for key in self.manifest["items"]:
            bundle = self.root / "frozen" / key
            analyst = self.root / "tasks" / key
            app = self.root / "sample" / key
            options = load(bundle / "question.json")["options"]
            write_once(app / "prediction.json", {"probabilities": dict.fromkeys(options, .5)})
            (app / "brief.md").write_text("核查赛前表现。")
            task = self.root / "vote" / key
            build_task(task, bundle, app, "test", "mock", "fixture")
            data = task / "environment/data"
            self.assertEqual({p.name for p in data.iterdir()}, PUBLIC | {"instruction.md", "prediction.json", "brief.md"})
            for name in PUBLIC:
                self.assertEqual((data / name).read_bytes(), (analyst / "environment/data" / name).read_bytes())
            self.assertEqual((data / "instruction.md").read_bytes(), (analyst / "instruction.md").read_bytes())

    def test_citation_boundaries(self):
        key = "w2025-f-kt-t1-game3"
        bundle = self.root / "frozen" / key
        data = self.root / "vote-ids/environment/data"
        app = self.root / "sample-ids"
        write_once(app / "prediction.json", {"probabilities": {"KT Rolster": .5, "T1": .5}})
        (app / "brief.md").write_text("引用 F-G1，F-G20。")
        build_task(self.root / "vote-ids", bundle, app, "test", "mock", "fixture")
        evidence = [(p.name, p.read_text()) for p in data.iterdir()]
        _, citations = references(bundle, (data / "brief.md").read_text())
        self.assertEqual(citations, ["F-G1"])
        extras = [jsonl(data / filename)[0]["id"] for filename in ("regional.jsonl", "ranked.jsonl")]
        self.assertEqual(references(bundle, "，".join(extras))[1], extras)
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
