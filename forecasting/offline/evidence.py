"""Project operator-only match logs into a task-specific, calendar-free game library."""
from datetime import timedelta
import json
import re

from forecasting.core import stamp, write_once
from forecasting.offline.scoring import unique

FIELDS = set("series n patch bo series_time replay_published blue red blue_win blue_gd15 bp players id".split())
NESTED = {"bp": set("champion turn side action".split()), "players": set("role k champion d name side a".split())}
GAME = set("id series n stage patch bo duration blue red blue_win blue_gd15 stats players".split())
PLAYER = set("role side name champion k d a gd15 csd15 damage vision".split())
SIDE = set("bans picks firstblood firstdragon firsttower firstbaron dragons void_grubs heralds barons towers".split())
DRAFT = {
    "standard": "常规征召。各局独立选禁，英雄可以跨局重复选用。",
    "fearless": "无畏征召。同一系列赛内，任一方选过的英雄，双方均不能再选。仅被禁用的英雄不受此限制。",
}
# Only applies to reconstructed scoreboards, never a claim about provider upload time.
BUFFER = timedelta(minutes=3)
REGIONS = {"LCK", "LPL", "LCS", "LEC", "LCP"}
SUPPLEMENTS = ("regional.jsonl", "ranked.jsonl", "patches.jsonl")
PUBLIC_EXTRAS = ("regional.jsonl", "ranked.jsonl", "patch.json")


def check_lineups(row):
    """Check each side’s roster against its draft and required positions."""
    players = row["players"]
    if len(players) != 10 or len({p["champion"] for p in players}) != 10:
        raise ValueError(f"{row['id']}: expected ten different champions")
    for side in ("blue", "red"):
        team = [p for p in players if p["side"] == side]
        if "stats" in row:
            roles = {"top", "jng", "mid", "bot", "sup"}
            picks = row["stats"][side]["picks"]
        else:
            roles = {"Top", "Jungle", "Mid", "Bot", "Support"}
            picks = [b["champion"] for b in row["bp"] if b["side"] == side and b["action"] == "pick"]
        if ({p["role"] for p in team} != roles or len(picks) != 5
                or set(picks) != {p["champion"] for p in team}):
            raise ValueError(f"{row['id']}: {side} lineup disagrees with positions or picks")


def read_log(path, pools, *, regional=False):
    """Check the pinned schema before selecting any games. Never export raw provider fields."""
    logs = {p: [] for p in pools}
    seen = set()
    for line in path.read_text().splitlines():
        row = json.loads(line, object_pairs_hook=unique)
        pool, source = row.pop("pool"), row.pop("source_id")
        start = stamp(row.pop("started_at"))
        if (pool not in pools or (pool, row["id"]) in seen or source in seen
                or set(row) != GAME or row["id"] != f"{row['series']}-G{row['n']}"
                or type(row["duration"]) != int or row["duration"] <= 0
                or row["blue"] == row["red"] or type(row["blue_win"]) != bool
                or (row["stage"] in REGIONS) != regional
                or not regional and row["stage"] != "MSI" and row["patch"] != pools[pool]["patch"]
                or any(set(p) != PLAYER for p in row["players"])
                or set(row["stats"]) != {"blue", "red"} or any(set(s) != SIDE for s in row["stats"].values())):
            raise ValueError("Invalid or duplicate game in match log")
        check_lineups(row)
        seen.update([source, (pool, row["id"])])
        logs[pool].append((start + timedelta(seconds=row["duration"]) + BUFFER, row))
    return logs


def select_games(log, pool, item, q):
    """Use completed games only. Independently verify the expected series prefix."""
    cutoff = stamp(q["as_of"])
    series = item["series"]
    teams = set(item["teams"])
    game = item.get("target_game")
    if (game is not None) != (q["category"] == "game_winner") or (
            game is not None and (type(game) != int or not 1 <= game <= 5)):
        raise ValueError("A game winner question must specify a BO5 game number")
    prefix = game - 1 if game else 0
    if (len(teams) != 2 or q["category"] != "series_length" and set(q["options"]) != teams
            or q["dimensions"]["phase"] != ("pre_game" if game else "pre_series")
            or cutoff >= stamp(item["target_start"])):
        raise ValueError("Mismatched teams, phase or target boundary")
    games = [row for available, row in log if available <= cutoff]
    current = [row for row in games if row["series"] == series]
    if (not games or [row["n"] for row in current] != list(range(1, prefix + 1))
            or any({g["blue"], g["red"]} != teams or g["bo"] != 5 for g in current)):
        raise ValueError("Wrong series prefix or target game exposed")
    context = f"比赛版本为 {pool['patch']}。{DRAFT[pool['draft']]}"
    if current:
        count = "一两三四"[prefix - 1]
        target = "一二三四五"[game - 1]
        context += f"\n\n本系列的{count}局记录为 " + "、".join(f"`{g['id']}`" for g in current)
        context += f"。第{target}局的选边和选禁未知。"
    return games, context


def strip_calendar(text):
    # Legacy releases include the season in names and identifiers.
    return re.sub(r"(?<=-)(?:19|20)\d{2}-|(?<=Worlds) (?:19|20)\d{2}\b", "", text)


def read_snapshot(path):
    """The pilot provides one shared snapshot with explicit publication times."""
    games = []
    available = []
    for line in path.read_text().splitlines():
        g = json.loads(line, object_pairs_hook=unique)
        if (set(g) != FIELDS or type(g["blue_win"]) != bool or g["blue"] == g["red"]
                or any(set(item) != keys for key, keys in NESTED.items() for item in g[key])):
            raise ValueError("Unexpected snapshot fields")
        check_lineups(g)
        published = stamp(g.pop("replay_published"))
        if published <= stamp(g.pop("series_time")):
            raise ValueError("Game published before its start")
        available.append(published)
        for k in ("id", "series"):
            g[k] = strip_calendar(g[k])
        games.append(g)
    if not games:
        raise ValueError("No evidence")
    return max(available), games


def write_games(bundle, games, filename="games.jsonl"):
    ids = set()
    with (bundle / filename).open("x") as out:
        for game in games:
            if game["id"] in ids:
                raise ValueError("Ambiguous public game ID")
            ids.add(game["id"])
            out.write(json.dumps(game, ensure_ascii=False, separators=(",", ":")) + "\n")


def read_supplements(folder, pools):
    regional = read_log(folder / "regional.jsonl", pools, regional=True)
    ranked, patches, samples = [], {}, {}
    fields = set("id server team player scope wins losses tier lp champions".split())
    for filename in ("patches.jsonl", "ranked.jsonl"):
        for line in (folder / filename).read_text().splitlines():
            row = json.loads(line, object_pairs_hook=unique)
            pool, source = row.pop("pool"), row.pop("source")
            when = stamp(row.pop("published_at"))
            if pool not in pools or not source.startswith("https://"):
                raise ValueError("Missing evidence provenance")
            if filename == "patches.jsonl":
                if (pool in patches or set(row) != {"patch", "changes"} or row["patch"] != pools[pool]["patch"]
                        or not row["changes"] or not all(isinstance(x, str) for x in row["changes"])):
                    raise ValueError("Invalid tournament patch")
                patches[pool] = when, row
            else:
                if (set(row) != fields or not re.fullmatch(r"R\d+", row["id"])
                        or any(set(x) != {"name", "games", "wins"} for x in row["champions"])):
                    raise ValueError("Invalid ranked observation")
                # Two players may appear in the same selected replay.
                row["sample"] = samples.setdefault(source, f"SRC{len(samples)+1}")
                ranked.append((pool, when, row))
    return regional, patches, ranked


def write_supplements(bundle, supplements, item, q, games):
    regional, patches, ranked = supplements
    pool, teams, cutoff = item["pool"], set(item["teams"]), stamp(q["as_of"])
    when, patch = patches[pool]
    if when > cutoff:
        raise ValueError("Patch notes unavailable at cutoff")
    write_once(bundle / "patch.json", patch)
    league_games = [g for at, g in regional[pool]
                    if at <= cutoff and teams.intersection((g["blue"], g["red"]))]
    if not all(any(t in (g["blue"], g["red"]) for g in league_games) for t in teams):
        raise ValueError("Missing regional games for a team")
    write_games(bundle, league_games, "regional.jsonl")
    roster = {(g[p["side"]], p["name"]) for g in games if g["stage"] != "MSI" for p in g["players"]}
    records = [dict(row, age_days=(cutoff-at).days) for season, at, row in ranked
               if season == pool and at <= cutoff and row["team"] in teams and (row["team"], row["player"]) in roster]
    write_games(bundle, records, "ranked.jsonl")
