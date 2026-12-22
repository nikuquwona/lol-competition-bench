"""Project operator-only match logs into a task-specific, calendar-free game library."""
from datetime import timedelta
import json
import re

from forecasting.core import stamp

GAME = set("id series n stage patch bo duration blue red blue_win blue_gd15 stats players".split())
PLAYER = set("role side name champion k d a gd15 csd15 damage vision".split())
SIDE = set("bans picks firstblood firstdragon firsttower firstbaron dragons void_grubs heralds barons towers".split())
DRAFT = {
    "standard": "常规征召。各局独立选禁，英雄可以跨局重复选用。",
    "fearless": "无畏征召。同一系列赛内，任一方选过的英雄，双方均不能再选。仅被禁用的英雄不受此限制。",
}
# Only applies to reconstructed scoreboards, never a claim about provider upload time.
BUFFER = timedelta(minutes=3)


def read_log(path, pools):
    """Check the pinned schema before selecting any games. Never export raw provider fields."""
    logs = {p: [] for p in pools}
    seen = set()
    for line in path.read_text().splitlines():
        row = json.loads(line)
        pool, source = row.pop("pool"), row.pop("source_id")
        start = stamp(row.pop("started_at"))
        if (pool not in pools or (pool, row["id"]) in seen or source in seen
                or set(row) != GAME or row["id"] != f"{row['series']}-G{row['n']}"
                or type(row["duration"]) != int or row["duration"] <= 0
                or row["blue"] == row["red"] or type(row["blue_win"]) != bool
                or row["stage"] != "MSI" and row["patch"] != pools[pool]["patch"]
                or len(row["players"]) != 10 or any(set(p) != PLAYER for p in row["players"])
                or set(row["stats"]) != {"blue", "red"} or any(set(s) != SIDE for s in row["stats"].values())):
            raise ValueError("Invalid or duplicate game in match log")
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


def legacy_games(path):
    for line in path.read_text().splitlines():
        game = json.loads(line)
        for k in ("series_time", "replay_published"):
            game.pop(k)
        for k in ("id", "series"):
            game[k] = strip_calendar(game[k])
        yield game


def write_games(bundle, games):
    ids = set()
    with (bundle / "games.jsonl").open("x") as out:
        for game in games:
            if game["id"] in ids:
                raise ValueError("Ambiguous public game ID")
            ids.add(game["id"])
            out.write(json.dumps(game, ensure_ascii=False, separators=(",", ":")) + "\n")
