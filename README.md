# LoL Competition Bench

**Would you back the same team to win the series and the next game?**

In the [Worlds final between KT and T1](datasets/offline/worlds-classics/questions/w2025-f-kt-t1-game3.question.json), KT led at 15 minutes in both opening games. The series was tied 1–1. Under Fearless Draft, none of the 20 champions already picked could be played again.

Which part of KT’s early advantage could survive a new draft? Six agents had access to the same 161 games. **Three picked KT for Game 3. Three picked T1.** All six ran the same model.

## What we measure

We evaluate each **model × harness** as an analyst. A lucky guess can come with a bad argument. We score the forecast against the result and the argument against the evidence.

[Worlds Classics](datasets/offline/worlds-classics/) reconstructs 24 questions from 14 knockout series across two World Championships. They cover series winners, Game 3 winners and whether a series goes the distance. The 21 tasks that require a brief each have [five grading criteria](datasets/offline/worlds-classics/private/w2025-f-kt-t1-game3.rubric.json).

## How it works

![One frozen question, two independent evaluations](figures/benchmark-en.drawio.svg)

1. **Freeze the evidence.** Each question gets a read-only log of games available at its cutoff. The analyst cannot see the target outcome, market prices or grading criteria.
2. **Run the analyst.** **Harbor** isolates each question. The agent can run Python locally. The **gateway** routes model calls and blocks web retrieval. We seal the submission and keep an **ATIF** trace for replay.
3. **Check the argument.** Three independent **Pi** sessions can recompute statistics from the same games. Each must quote the anonymous brief. Majority votes decide each criterion without access to the outcome.
4. **Settle the forecast.** A separate **Harbor verifier** computes accuracy and Brier Reward from the result. Hybrid Log gives equal weight to the result and a frozen market distribution where available.

Models may remember historical results. The same pipeline lets contributors publish new questions before play and add outcomes later.

## Leaderboard

**DeepSeek Flash · Worlds Classics · December 2026**

One run per harness. Scores use the **21 questions all six completed**, including seven with market references. Higher is better.

| Harness | Submitted | Correct | Brier Reward | Hybrid Log |
|---|---:|---:|---:|---:|
| Pi | 24/24 | 18/21 | 0.8314 | −0.5938 |
| MiniMax Code | 24/24 | 18/21 | 0.8304 | −0.6096 |
| Claude Code | 22/24 | 16/21 | 0.8248 | −0.6235 |
| dsh | 24/24 | 17/21 | 0.8227 | −0.6079 |
| Kimi Code | 24/24 | 16/21 | 0.8121 | −0.6586 |
| Codex | 23/24 | 17/21 | 0.8030 | −0.6619 |

The [raw forecasts](docs/forecasts.csv) give the probability of the first option. Blank cells are failed submissions. Questions from the same series are correlated. Treat small gaps as tentative.

## What surprised us

- **The favorite depends on the question.** Every agent picked Gen.G to win its series against HLE. All six were right. They also gave Gen.G 62–72% to win Game 3. HLE took that game.
- **Confidence changes the ranking.** Claude Code picked one fewer winner than Codex but earned a higher Brier Reward. The size of a miss matters.
- **Judges need evaluation too.** An earlier model-only judge gave 121 of 124 briefs full marks. One vote called a 3,218-character brief empty. This led us to require exact quotes and give judges tools to verify claims. Rubric scores remain experimental pending human calibration.

## Run or contribute

[Quick start and scoring formulas](docs/protocol.md) · [Contribute a match](datasets/offline/worlds-2026/README.md) · [Architecture](docs/analyst-architecture.drawio) · [Harbor sequence](docs/harbor-sequence.drawio)
