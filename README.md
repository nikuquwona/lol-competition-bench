# LoL Competition Bench

**Who wins Game 3 when all 20 champions from the first two games are off the table?**

In the [2025 Worlds final between KT and T1](datasets/offline/worlds-classics/questions/w2025-f-kt-t1-game3.question.json), KT led at 15 minutes in both opening games. The series was tied 1–1. Under Fearless Draft, both teams had to find new picks.

Could KT build that lead again without the same two jungle picks? An analyst can check which champions remain, look at both teams’ domestic games or test how often early leads turned into wins. Six agents can take six different paths through the same evidence.

## What we measure

We evaluate a **model × harness** as a League of Legends analyst. The harness lets a model read files, run code and submit its answer. We measure the probabilities against the result and, optionally, the argument against the evidence. We also track how many tokens and model calls the work took.

[Worlds Classics v2](datasets/offline/worlds-classics/) covers 14 knockout series across two World Championships. Its 24 questions ask who wins a series, who wins Game 3 or whether a series goes the distance. Each calls for a probability distribution and a short broadcast brief. The analyst chooses how to make the case. [See the KT–T1 task and rubric](docs/kt-t1-game3.html).

## How it works

![One frozen question, two independent evaluations](figures/benchmark-en.drawio.svg)

1. **[Freeze the evidence](forecasting/offline/dataset.py).** Each question gets 203–280 completed games, tournament patch notes and selected ranked observations. The packet excludes the target result, market prices and rubric.
2. **[Run the analyst](forecasting/native.py).** Harbor starts a fresh Docker sandbox and session for every question. Python and shell are available. A local [gateway](forecasting/gateway/relay.py) relays model calls, blocks web tools and records usage.
3. **[Seal the answer](forecasting/offline/jobs.py).** Keep the submission time and file hashes for `prediction.json` and `brief.md`. Contributors can publish a question before a match and settle those same files when the result arrives.

| Evaluation | How it works |
|---|---|
| Forecast | A [Harbor verifier](forecasting/offline/scoring.py) checks the top pick and scores the probabilities with Brier Reward. Hybrid Log gives equal weight to the result and a hidden historical market distribution where available. |
| Efficiency | The [gateway counters](forecasting/offline/usage.py) give Brier Reward earned per million tokens and per ten successful model calls. |
| Optional brief review | [Three independent Pi sessions](forecasting/offline/review.py) use DeepSeek Flash by default. They can recompute the claims in the anonymous brief from the same evidence, without the outcome or market prices. Each of [five criteria](datasets/offline/worlds-classics/private/w2025-f-kt-t1-game3.rubric.json) earns 20 points by majority vote. |

The [offline dashboard](docs/protocol.md#compare-runs) lets you sort by any metric, filter by question type, compare forecasts side by side and replay tool calls through ATIF. Models may remember historical results even with isolated evidence.

## Leaderboard

**DeepSeek Flash · Worlds Classics v2 · 23–24 December 2026 · Rule scores only**

**All six harnesses now have scores on the same 24 questions.** We kept 129 valid answers and reran the 15 failures once each with a longer timeout and no gateway call cap. The table measures the quality and efficiency of the final answers. See [first-pass coverage and retry costs](docs/protocol.md#reading-the-efficiency-scores) for reliability.

Hybrid Log covers the eight questions with a market reference. Every other column covers all 24. Higher is better.

| Harness | Submitted | Correct | Brier Reward | Hybrid Log | Per 1M tokens | Per 10 turns |
|---|---:|---:|---:|---:|---:|---:|
| MiniMax Code | 24/24 | 21/24 | 0.8386 | −0.5784 | 0.9680 | 0.4375 |
| Pi | 24/24 | 19/24 | 0.8270 | −0.6224 | 1.1987 | 0.4144 |
| dsh | 24/24 | 20/24 | 0.8264 | −0.6328 | 0.9224 | 0.3785 |
| Claude Code | 24/24 | 20/24 | 0.8145 | −0.6211 | 0.5037 | 0.2519 |
| Codex | 24/24 | 18/24 | 0.8090 | −0.6182 | 0.4663 | 0.2620 |
| Kimi Code | 24/24 | 19/24 | 0.8081 | −0.6514 | 0.7983 | 0.3390 |

[Forecasts](docs/forecasts.csv) give the probability of the first option. [Usage](docs/usage.csv) identifies each rerun and lists token and turn counts. Efficiency divides total Brier Reward by total usage. The [v1 leaderboard](https://github.com/nikuquwona/lol-competition-bench/blob/31c805d2fec6421ce6391ef2e5b7a35d79e958d9/README.md#leaderboard) used different evidence.

## What surprised us

- **The missing questions changed the winner.** Pi led on the original 12 shared questions. On the other 12, MiniMax Code picked 11 correctly and Pi picked nine. MiniMax Code kept the Brier lead in all 14 checks where we dropped one series at a time. Pi earned the most reward per token.
- **The same facts led to opposite picks.** Before [Gen.G vs KT, Game 3](datasets/offline/worlds-classics/questions/w2025-sf1-gen-kt-game3.question.json), KT was 8–1 on the patch. MiniMax Code favored KT at 55% on current form. Pi gave KT 40%, emphasizing Gen.G’s head-to-head record and Game 2 adjustments. KT won.
- **The harnesses shared two blind spots.** All six backed Gen.G at 67–74% in Game 3 against HLE. HLE won. They also gave the KT–T1 final just a 35–45% chance of going five games. It went five.

### Can the judge catch a bad argument?

In an **earlier v1 experiment**, Pi picked BLG to beat WBG correctly but cited two WBG comebacks. WBG had actually led by [3,409](datasets/offline/worlds-classics/evidence/games.jsonl#L150) and [2,082](datasets/offline/worlds-classics/evidence/games.jsonl#L160) gold at 15 minutes. The log measures blue minus red. WBG played red both times.

A Kimi Code × K3.1 Pro judge caught that mistake. On 121 shared briefs it awarded 78 perfect scores, compared with 118 from an earlier model-only panel. The model, tools and vote count all changed. Brief scores remain experimental pending human calibration.

## Run or contribute

[Quick start and scoring formulas](docs/protocol.md) · [Contribute a match](datasets/offline/worlds-2026/README.md) · [Architecture](docs/analyst-architecture.drawio) · [Harbor sequence](docs/harbor-sequence.drawio)
