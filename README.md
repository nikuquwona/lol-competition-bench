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

Six harnesses attempted 24 questions each. **129 of 144 attempts produced valid answers.** All 15 unsuccessful attempts reached the 40-call limit in effect for that run. We [retried infrastructure interruptions](docs/protocol.md#reading-the-efficiency-scores) and kept every analyst failure in the submission counts.

**12 questions from 10 series** had valid answers from all six harnesses. We compare correct picks, Brier Reward and both efficiency metrics on those 12 questions. Only four also had a market reference for Hybrid Log. Higher is better in every column.

| Harness | Submitted | Correct | Brier Reward | Hybrid Log | Per 1M tokens | Per 10 turns |
|---|---:|---:|---:|---:|---:|---:|
| Pi | 23/24 | 10/12 | 0.8336 | −0.6277 | 1.3331 | 0.4426 |
| MiniMax Code | 24/24 | 10/12 | 0.8264 | −0.6177 | 1.0196 | 0.4408 |
| Claude Code | 17/24 | 10/12 | 0.8127 | −0.6716 | 0.5443 | 0.2672 |
| dsh | 24/24 | 10/12 | 0.8023 | −0.6871 | 0.9453 | 0.3898 |
| Kimi Code | 24/24 | 9/12 | 0.7976 | −0.6738 | 0.8259 | 0.3443 |
| Codex | 17/24 | 8/12 | 0.7971 | −0.6639 | 0.4889 | 0.2679 |

[Forecasts](docs/forecasts.csv) give the first option’s probability. A blank means no valid answer. [Usage](docs/usage.csv) lists the status, tokens and turns for each attempt. Efficiency divides total Brier Reward by usage on the same questions. The [v1 leaderboard](https://github.com/nikuquwona/lol-competition-bench/blob/31c805d2fec6421ce6391ef2e5b7a35d79e958d9/README.md#leaderboard) used a different evidence packet.

## What surprised us

- **All six missed the length of the final.** They gave KT–T1 a 35–45% chance of going five games. It went five. Five of the six correctly picked KT in Game 3.
- **One upset can change the leader.** Pi gave KT a 58% chance to beat Gen.G in the semifinal. Claude Code gave KT 32%. KT won. Leave that series out and Claude Code takes the Brier lead. Pi stays first in eight of ten such checks.
- **The comparison set matters.** Pi led on the 12 shared questions, using about 625,000 tokens per answer including cached input. Of the three harnesses that finished all 24, MiniMax Code had the highest Brier Reward (0.8386) and picked 21 correctly.

### Can the judge catch a bad argument?

In an **earlier v1 experiment**, Pi picked BLG to beat WBG correctly but cited two WBG comebacks. WBG had actually led by [3,409](datasets/offline/worlds-classics/evidence/games.jsonl#L150) and [2,082](datasets/offline/worlds-classics/evidence/games.jsonl#L160) gold at 15 minutes. The log measures blue minus red. WBG played red both times.

A Kimi Code × K3.1 Pro judge caught that mistake. On 121 shared briefs it awarded 78 perfect scores, compared with 118 from an earlier model-only panel. The model, tools and vote count all changed. Brief scores remain experimental pending human calibration.

## Run or contribute

[Quick start and scoring formulas](docs/protocol.md) · [Contribute a match](datasets/offline/worlds-2026/README.md) · [Architecture](docs/analyst-architecture.drawio) · [Harbor sequence](docs/harbor-sequence.drawio)
