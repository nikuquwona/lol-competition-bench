"""Reproduce the evidence from pinned Oracle's Elixir CSVs. No network or API keys."""
import argparse
import csv
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

PINS = {
    2024: ("3306039adfe59abbd637ba41922aa1b3dc05ec16026d610a0e92d51eda42ae9f", "14.08", "14.18"),
    2025: ("1adfa81d8ea54cd62b332d18f8a4089cb64331da448b11f0ff7084fac55ed406", "15.13", "15.20"),
}
SPLITS = {
    2024: {"LPL": "Summer", "LCK": "Summer", "LCS": "Summer"},
    2025: {"LPL": "Split 3", "LCK": "Rounds 3-5", "LEC": "Summer", "LCP": "Split 3"},
}
ROLES = ("top", "jng", "mid", "bot", "sup")


def number(row, key):
    return int(row[key]) if row[key] else None


def player(row):
    return dict(role=row["position"], side=row["side"].lower(), name=row["playername"],
                champion=row["champion"], k=int(row["kills"]), d=int(row["deaths"]), a=int(row["assists"]),
                gd15=number(row, "golddiffat15"), csd15=number(row, "csdiffat15"),
                damage=int(row["damagetochampions"]), vision=int(row["visionscore"]))


def side(row):
    fields = ("firstblood", "firstdragon", "firsttower", "firstbaron",
              "dragons", "void_grubs", "heralds", "barons", "towers")
    return dict(bans=[row[f"ban{i}"] or None for i in range(1, 6)],
                picks=[row[f"pick{i}"] for i in range(1, 6)],
                **{k: number(row, k) for k in fields})


def read_csv(path, year, regional=False):
    pin, msi, worlds = PINS[year]
    if hashlib.sha256(path.read_bytes()).hexdigest() != pin:
        raise ValueError(f"Unexpected source revision for {year}")
    games = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            # WLDs also includes regional qualifiers on other patches.
            if regional:
                if SPLITS[year].get(row["league"]) != row["split"]:
                    continue
            elif (row["league"], row["patch"]) not in {("MSI", msi), ("WLDs", worlds)}:
                continue
            games[row["gameid"]].append(row)
    series, active = [], {}
    for rows in sorted(games.values(), key=lambda rows: rows[0]["date"]):
        # League games can overlap in time. Game numbers reset per team pairing.
        pair = rows[0]["league"], frozenset(r["teamname"] for r in rows)
        if rows[0]["game"] == "1":
            active[pair] = []
            series.append(active[pair])
        active[pair].append(rows)
    return series


def schedule(year, league, ordinal, length):
    # BO is derived from the event format. A completed two-game series is a BO3.
    if league == "MSI":
        return f"M{ordinal:02}", "MSI", 3 if year == 2024 and ordinal <= 10 else 5
    playins = 10 if year == 2024 else 1
    if ordinal <= playins:
        return f"P{ordinal:02}", "play_in", 3 if year == 2024 else 5
    n = ordinal - playins
    if n <= 33:
        return f"S{n:02}", "swiss", 1 if length == 1 else 3
    return ("Q1", "Q2", "Q3", "Q4", "SF1", "SF2", "F")[n - 34], "knockout", 5


def extract(path, year, regional=False):
    counters = defaultdict(int)
    for series in read_csv(path, year, regional):
        league = series[0][0]["league"]
        counters[league] += 1
        if regional:
            key, stage = f"{league}{counters[league]:03}", league
            wins = [next(r["teamname"] for r in game if r["position"] == "team" and r["result"] == "1") for game in series]
            bo = 2 * wins.count(wins[-1]) - 1
            if bo not in (3, 5) or len(wins) > bo:
                raise ValueError(f"Incomplete regional series {year} {key}")
        else:
            key, stage, bo = schedule(year, league, counters[league], len(series))
        for n, rows in enumerate(series, 1):
            teams = {r["side"]: r for r in rows if r["position"] == "team"}
            blue, red = teams["Blue"], teams["Red"]
            players = [player(r) for r in rows if r["position"] != "team"]
            if (len(rows) != 12 or len(players) != 10 or any(int(r["game"]) != n for r in rows)
                    or int(blue["result"]) + int(red["result"]) != 1):
                raise ValueError(f"Invalid scoreboard {blue['gameid']}")
            for t in (blue, red):
                own = [p for p in players if p["side"] == t["side"].lower()]
                if (sorted(p["role"] for p in own) != sorted(ROLES)
                        or {p["champion"] for p in own} != set(side(t)["picks"])
                        or sum(p["k"] for p in own) != int(t["kills"])):
                    raise ValueError(f"Inconsistent team summary {t['gameid']}")
            start = datetime.fromisoformat(blue["date"]).replace(tzinfo=timezone.utc)
            yield dict(pool=str(year), source_id=blue["gameid"], started_at=start.isoformat(),
                       id=f"{key}-G{n}", series=key, n=n, stage=stage, patch=blue["patch"] or None, bo=bo,
                       duration=int(blue["gamelength"]), blue=blue["teamname"], red=red["teamname"],
                       blue_win=blue["result"] == "1", blue_gd15=number(blue, "golddiffat15"),
                       stats={"blue": side(blue), "red": side(red)}, players=players)


def build(source, regional=False):
    catalog = json.loads(Path(__file__).with_name("catalog.json").read_text())
    for year in PINS:
        if regional:
            teams = {t for item in catalog["tasks"] if item["pool"] == str(year) for t in item["teams"]}
            games = extract(source / f"{year}.csv", year, regional=True)
            for game in sorted(games, key=lambda g: g["started_at"]):
                if teams.intersection((game["blue"], game["red"])):
                    yield json.dumps(game, ensure_ascii=False, separators=(",", ":")) + "\n"
            continue
        games = list(extract(source / f"{year}.csv", year))
        if len(games) != {2024: 184, 2025: 164}[year] or games[-1]["series"] != "F":
            raise ValueError("Incomplete tournaments")
        for game in games:
            # The last forecast is before the final (2024) or its third game (2025).
            if game["series"] != "F" or (year == 2025 and game["n"] <= 2):
                yield json.dumps(game, ensure_ascii=False, separators=(",", ":")) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Directory containing 2024.csv and 2025.csv")
    parser.add_argument("output", type=Path, help="New JSONL file")
    parser.add_argument("--regional", action="store_true", help="Rebuild regional league games")
    args = parser.parse_args()
    with args.output.open("x") as f:
        f.writelines(build(args.source, args.regional))
