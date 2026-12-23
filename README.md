# LoL Competition Bench

**Who wins Game 3 when all 20 champions from the first two games are off the table?**

In the [2025 Worlds final between KT and T1](datasets/offline/worlds-classics/questions/w2025-f-kt-t1-game3.question.json), KT led at 15 minutes in both opening games. The series was tied 1–1. Under Fearless Draft, both teams had to find new picks.

Which part of KT’s early advantage could survive a new draft? Six agents had access to the same 161 games. **Three picked KT for Game 3. Three picked T1.** All six ran the same model.

## What we measure

We evaluate each **model × harness** as an analyst. The harness is the software that lets the model inspect files, run code and submit its answer. A lucky guess can come with a bad argument. We score the forecast against the result and the argument against the evidence.

[Worlds Classics](datasets/offline/worlds-classics/) reconstructs 24 questions from 14 knockout series across two World Championships. They cover series winners, Game 3 winners and whether a series goes the distance. The 21 tasks that require a brief each have [five grading criteria](datasets/offline/worlds-classics/private/w2025-f-kt-t1-game3.rubric.json).

## How it works

![One frozen question, two independent evaluations](figures/benchmark-en.drawio.svg)

1. **[Freeze the evidence](forecasting/offline/dataset.py).** Each question gets a read-only log of games available at its cutoff. The analyst cannot see the target outcome, market prices or grading criteria.
2. **[Run the analyst](forecasting/native.py).** Harbor starts a fresh Docker sandbox for each question. The agent can run Python locally. Its only outside connection is an [inference gateway](forecasting/gateway/relay.py) that blocks web tools.
3. **[Seal the submission](forecasting/offline/jobs.py).** Record the submission time and file hashes for `prediction.json` and, when required, `brief.md`. Two independent checks can now use the same answer.

| What gets checked | Who checks it | How it earns points |
|---|---|---|
| Forecast | [Harbor verifier](forecasting/offline/scoring.py) | Accuracy rewards the top pick. Brier Reward measures how close the probabilities came to the result. Where available, Hybrid Log weights the result and a frozen market distribution equally. |
| Brief | [Three independent Pi sessions](forecasting/offline/review.py) using DeepSeek Flash by default | Judges quote the anonymous brief and can recompute statistics from the same game logs. They never see the outcome or prices. Each of five criteria earns 20 points with two or more votes. |

The [dashboard](forecasting/offline/report.py) shows both scores separately. Open an **ATIF** trace to replay the analyst’s or judge’s tool calls and see what they found.

Models may remember historical results. Contributors can also publish a question before a match, seal forecasts and add the result later without rerunning the agents.

## Leaderboard

**DeepSeek Flash · Worlds Classics · December 2026**

One run per harness. Accuracy and Brier Reward cover the **21 questions all six completed**. Hybrid Log covers the seven of those with market references. Higher is better.

| Harness | Submitted | Correct | Brier Reward | Hybrid Log |
|---|---:|---:|---:|---:|
| Pi | 24/24 | 18/21 | 0.8314 | −0.5938 |
| MiniMax Code | 24/24 | 18/21 | 0.8304 | −0.6096 |
| Claude Code | 22/24 | 16/21 | 0.8248 | −0.6235 |
| dsh | 24/24 | 17/21 | 0.8227 | −0.6079 |
| Kimi Code | 24/24 | 16/21 | 0.8121 | −0.6586 |
| Codex | 23/24 | 17/21 | 0.8030 | −0.6619 |

The [raw forecasts](docs/forecasts.csv) give the probability of the first option. Blank cells are failed submissions. Questions from the same series are correlated. Treat small gaps as tentative. The [offline dashboard](docs/protocol.md#compare-runs) lets you sort runs, plot any two scores and inspect individual forecasts.

## What surprised us

- **Getting the series right can hide a blind spot.** Every agent picked Gen.G to win its series against HLE. All six were right. They also gave Gen.G 62–72% to win Game 3. HLE took that game.
- **Confidence changes the ranking.** Claude Code picked one fewer winner than Codex but earned a higher Brier Reward. The size of a miss matters.
- **A correct pick can rest on a false claim.** Pi picked BLG to beat WBG and got it right. Its brief cited two WBG comebacks. WBG actually led by [3,409](datasets/offline/worlds-classics/evidence/games.jsonl#L150) and [2,082](datasets/offline/worlds-classics/evidence/games.jsonl#L160) gold at 15 minutes. The log measures blue minus red. WBG played red both times.

### Can the judge catch it?

An earlier judge called a 3,218-character brief empty. We now require a verbatim quote for each decision and give judges tools to check the game logs.

We tried one **Kimi Code × K3.1 Pro** review per brief. It caught the WBG error and challenged MiniMax Code’s claim that every T1 player was behind early in Game 1 against KT. At 15 minutes [T1 trailed by 2,087 gold](datasets/offline/worlds-classics/evidence/games.jsonl#L339) but Gumayusi led his counterpart by 87. All three earlier votes had passed that evidence check.

Three of 124 reviews timed out. On the **same 121 briefs**, the earlier model-only judge awarded **118** perfect scores by majority vote. Kimi Code awarded **78**. The model, tools and vote count all changed. A wider spread alone cannot establish better judging. Brief scores remain experimental until we compare them with human reviews.

## Run or contribute

[Quick start and scoring formulas](docs/protocol.md) · [Contribute a match](datasets/offline/worlds-2026/README.md) · [Architecture](docs/analyst-architecture.drawio) · [Harbor sequence](docs/harbor-sequence.drawio)
