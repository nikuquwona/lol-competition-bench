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

**DeepSeek Flash · Worlds Classics v2 · 23 December 2026 · Partial run**

We attempted all 144 forecasts once. **103 were scored.** The API account ran out of credit, interrupting 35 attempts. Six others reached 40 calls without a valid submission. We skipped brief review. Submission counts reflect the interruption and cannot establish harness reliability.

The six harnesses share only **8 scored questions from 7 series**. Correct picks, Brier Reward and turn efficiency use those eight. Token efficiency uses seven with complete counters. Hybrid Log has only two eligible market references. Higher is better in each column.

| Harness | Submitted | Correct | Brier Reward | Hybrid Log | Per 1M tokens | Per 10 turns |
|---|---:|---:|---:|---:|---:|---:|
| Pi | 20/24 | 7/8 | 0.8431 | −0.5914 | 1.5134 | 0.4651 |
| Claude Code | 11/24 | 7/8 | 0.8355 | −0.6173 | 0.6226 | 0.2997 |
| dsh | 16/24 | 7/8 | 0.8324 | −0.6289 | 1.1844 | 0.4136 |
| MiniMax Code | 23/24 | 6/8 | 0.8263 | −0.5668 | 1.2037 | 0.4623 |
| Codex | 11/24 | 6/8 | 0.8236 | −0.5981 | 0.5590 | 0.2734 |
| Kimi Code | 22/24 | 6/8 | 0.8068 | −0.6408 | 0.9427 | 0.3753 |

[Forecasts](docs/forecasts.csv) give the first option’s probability. Blank cells have no valid submission. [Usage](docs/usage.csv) lists trial status, tokens and turns. The efficiency columns show pooled Brier Reward per unit of usage. The [previous v1 leaderboard](https://github.com/nikuquwona/lol-competition-bench/blob/31c805d2fec6421ce6391ef2e5b7a35d79e958d9/README.md#leaderboard) had 21 shared questions and a different evidence packet.

## What surprised us

- **Everyone missed the length of the final.** All six gave KT–T1 a 35–45% chance of going five games. It went five. Five of the six correctly picked KT in Game 3.
- **One series can change the leader.** LNG’s chances against WBG ranged from 38% to 56%. Remove that matchup and Claude Code takes the Brier lead from Pi. Pi stays first in the other six leave-one-series-out comparisons.
- **Similar accuracy can take very different amounts of work.** Pi and Claude Code both picked seven of eight correctly. On the seven questions with complete counts, Pi used about 577,000 tokens per question and Claude Code used 1.39 million, including repeated cached context.

### Can the judge catch a bad argument?

In an **earlier v1 experiment**, Pi picked BLG to beat WBG correctly but cited two WBG comebacks. WBG had actually led by [3,409](datasets/offline/worlds-classics/evidence/games.jsonl#L150) and [2,082](datasets/offline/worlds-classics/evidence/games.jsonl#L160) gold at 15 minutes. The log measures blue minus red. WBG played red both times.

A Kimi Code × K3.1 Pro judge caught that mistake. On 121 shared briefs it awarded 78 perfect scores, compared with 118 from an earlier model-only panel. The model, tools and vote count all changed. Brief scores remain experimental pending human calibration.

## Run or contribute

[Quick start and scoring formulas](docs/protocol.md) · [Contribute a match](datasets/offline/worlds-2026/README.md) · [Architecture](docs/analyst-architecture.drawio) · [Harbor sequence](docs/harbor-sequence.drawio)
