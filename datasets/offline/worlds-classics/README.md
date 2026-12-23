# Worlds Classics v2

An analyst gets 203–280 professional games, tournament patch notes and a few ranked observations as files. Each question asks for probabilities and a short brief for the broadcast team. The analyst chooses how to investigate and explain the forecast. Readers should be able to check the key claims.

| Forecast | Questions | What the analyst knows |
|---|---:|---|
| Series winner | 14 | Everything in the packet before the BO5 |
| Game 3 winner | 7 | Also Games 1 and 2, before Game 3 side selection or draft |
| Will the series reach Game 5? | 3 | The same evidence as the corresponding series winner question |

Take [KT vs T1 in Game 3](questions/w2025-f-kt-t1-game3.question.json). The series is tied 1–1. All 20 champions picked so far are unavailable. The analyst can inspect 161 international games, 81 LCK games, 13 ranked observations and the patch. Did KT’s early leads depend on champions they can no longer pick? The [rubric](private/w2025-f-kt-t1-game3.rubric.json) accepts other explanations grounded in evidence.

## Match selection

Both [2024](https://escharts.com/tournaments/lol/2024-world-championship-lol) and [2025](https://escharts.com/news/worlds-2025-secures-spot-second-most-popular-esports-event-history) drew large audiences. We include every knockout series from both tournaments to avoid picking only close games or upsets. This sample represents top Worlds teams, with more questions from 2025.

| Round | 2024 · Standard | 2025 · Fearless |
|---|---|---|
| Quarterfinals | LNG–WBG, HLE–BLG, T1–TES, GEN–FLY | GEN–HLE, KT–CFO, G2–TES, AL–T1 |
| Semifinals | WBG–BLG, T1–GEN | GEN–KT, T1–TES |
| Finals | BLG–T1 | KT–T1 |

The [2024 Pick’Em rules](https://lolesports.com/en-US/news/worlds-2024-primer) and [knockout bracket](https://gol.gg/tournament/tournament-matchlist/Worlds%20Main%20Event%202024/) supply the first seven matchups. The 2025 tasks use actual Polymarket questions, including [the final](https://polymarket.com/event/lol-t1-kt-2025-11-09). Game 3 is guaranteed in a completed BO5, so asking about it reveals nothing about the series length. We apply [Fearless Draft](https://lolesports.com/en-PH/news/fearless-draft-takes-over-2025). Over 4.5 games means the series reaches Game 5. Each [question](questions/) preserves its source. We rewrote prompts in Chinese and added the probability and brief format.

We reconstructed outcomes from [game scoreboards](private/scoreboards.json) and checked series scores against [2024](https://gol.gg/tournament/tournament-matchlist/Worlds%20Main%20Event%202024/) and [2025](https://gol.gg/tournament/tournament-matchlist/Worlds%202025%20Main%20Event/) results and the corresponding settled 2025 markets. Outcome timestamps record when the data was assembled.

## Information boundaries

- These are historical reconstructions. The series and length questions freeze at 00:00 UTC on match day. Game 3 freezes three minutes after Game 2 ends. All cutoffs precede the target game by at least 15 minutes. The times are research assumptions. Actual publication and market close times may differ.
- Each game must satisfy `start in UTC + duration + 3 minutes ≤ as_of`. The new series contributes no games to pre-series questions and exactly Games 1 and 2 to a Game 3 question. Supplements must be available by the cutoff. The [public field guide](evidence/README.md) explains missing data.
- **Never mount this repository or the entire evidence directory.** A later task can contain the result of an earlier one. Use a fresh trial and only its generated `environment/data`. The six public files omit dates, provider IDs, source URLs, target results, prices and rubrics. Real names and patch numbers can still trigger model memory. The gateway removes some known harness date hints.
- Eight questions have an eligible reference, covering seven 2025 series winners and the final’s length. The two historical prices must be complementary and share a three-hour bucket starting within 24 hours of the cutoff and ending no later than it. See `private/*.reference.json` for sources and times. We did not verify liquidity or opening prices. Other questions omit Hybrid Log.
- The 24 questions form 14 `task_group` values. Split by event and time when holding out matches. The [catalog](catalog.json) also identifies an analytical angle for each task. Two rubric criteria cover evidence and probability justification. Three address the particular matchup. Examples guide verification and allow other sound arguments. Blind review is optional.

## Evidence and provenance

**Games.** [Oracle’s Elixir](https://oracleselixir.com/tools/downloads) is compiled by Tim Sevenhuysen. Match statistics belong to Riot Games. [rebuild.py](rebuild.py) pins the [2024](https://github.com/JianyunYe/League-of-Legends-data-analysis/blob/main/2024_LoL_esports_match_data_from_OraclesElixir.csv) and [2025](https://github.com/cbplexiglass/LoL-Esports-Regional-Analyses/blob/main/2025_LoL_esports_match_data_from_OraclesElixir.csv) CSV mirrors by SHA-256. Check source permissions before redistribution. The logs cover 158 MSI games, 182 Worlds games and 516 regional games from 190 series. A packet includes 136–179 international games plus 59–105 regional games involving either team. Some MSI and LPL fields are missing. Treat them as unknown.

**Patch notes.** [Selected changes](evidence/patches.jsonl) come from Riot’s [14.18](https://www.leagueoflegends.com/en-us/news/game-updates/patch-14-18-notes/) and [25.20](https://www.leagueoflegends.com/en-us/news/game-updates/patch-25-20-notes/) announcements. The match logs label the latter 15.20.

**Ranked play.** [53 observations from 35 sources](evidence/ranked.jsonl) cover 18 players across seven teams in 2024 and 13 players across six teams in 2025. A packet contains 1–15 observations from players already seen on either team at that Worlds. Source pages may have been edited.

- Fifteen records come from reports on [Korean server junglers](https://bbs.hupu.com/628091770.html), [supports](https://bbs.hupu.com/628127454.html) and [BLG on EUW](https://bbs.hupu.com/628318949.html). The reporting windows vary and solo and duo games are not always separated.
- The other 38 observations come from 32 selected LoLREC Ranked Solo 5v5 replays. A date-only publication counts as available at 23:59:59 UTC−12 that day. Publication can trail play. Two players in one replay share a `sample` value. The selection can document a champion pick but cannot estimate a player's win rate, practice volume or full champion pool.

## Reproduce the logs

Run from the repository root. To check the pinned CSVs, save them as `2024.csv` and `2025.csv` and use fresh output paths.

```sh
d=datasets/offline/worlds-classics
python3 "$d/rebuild.py" /path/to/csv /tmp/worlds-check.jsonl
cmp "$d/evidence/games.jsonl" /tmp/worlds-check.jsonl
python3 "$d/rebuild.py" --regional /path/to/csv /tmp/regional-check.jsonl
cmp "$d/evidence/regional.jsonl" /tmp/regional-check.jsonl
```

For a local uniform baseline, run `./bench run --source datasets/offline/worlds-classics --store .work/classics-uniform`. Open `.work/classics-uniform/dashboard.html`. The default five-question smoke test is a separate dataset. See the [protocol](../../../docs/protocol.md) to run an analyst.
