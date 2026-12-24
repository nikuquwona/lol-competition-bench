# Evaluation protocol

## Quick start

Install Python 3.12+, uv and Docker Compose. Use a new store for each run. The CLI runs one Harbor trial at a time by default, including during review and settlement. Set `--workers` to a larger number to opt into concurrency. The [five-task pilot](../datasets/offline/worlds-2026/) needs no API key and uses uniform probabilities to test the pipeline.

```sh
uv venv --python 3.12
uv pip install -r pyproject.toml
./bench run --store .work/uniform
```

Set `DEEPSEEK_API_KEY` in your environment to run a DeepSeek Flash analyst on [Worlds Classics v2](../datasets/offline/worlds-classics/). The example makes paid inference calls, keeps failed attempts visible and runs only the rule-based verifier. Review is optional and billed separately.

```sh
./bench run --source datasets/offline/worlds-classics --store .work/codex \
  --agent codex --model deepseek-flash --record-failures
```

Harbor allows 3,600 seconds per analyst trial or Pi review vote and 30 seconds for the separate rule verifier. The gateway places no limit on the number of model calls. Provider limits and charges still apply.

Open `dashboard.html` for scores and `ATIF.html` for analyst actions in the store. After a review, `Judge.html` shows the judge’s calls. The HTML files work offline.

## Compare runs

Repeat the run with a new store and agent name for each entrant. Compare only identical frozen questions and compatible judge policies. This command rebuilds the first store’s reports without calling any models.

```sh
./bench report --store .work/codex --compare .work/pi --compare .work/kimi
```

Open `.work/codex/dashboard.html`. Click a column heading to sort or reverse the order. Missing scores stay last. **同题比较** restricts each metric to questions scored for every agent. The scatter plot uses each axis’s own question set. Token and turn coverage can differ from forecast coverage when a response lacks usage data.

Use the question-type selector to compare series picks, single-game picks or series length. It filters the ranking, plots and forecast list while preserving the original case numbers. **同题观察** compares the non-baseline entrants on their shared settled questions. Select the widest probability gap to inspect the forecasts side by side. The stability check removes one entire BO5 at a time and recomputes the Brier ranking on the remaining questions. Co-leaders each receive credit. This measures sensitivity to the matches included.

Select an agent to compare mean confidence with observed accuracy in ten percentage point bins. The heatmap follows the table order and keeps the original question numbers. Select a cell to inspect the submission or its rubric votes.

## Lifecycle

1. [冻结资料](../forecasting/offline/dataset.py) · Freeze the question, allowed games, rubric and optional market reference. The analyst sees the public question, field guide and eligible games. Classics v2 also includes regional games, tournament patch notes and selected ranked observations. See the [source and timing rules](../datasets/offline/worlds-classics/README.md).
2. [独立作答](../forecasting/native.py) · Each question runs in a separate Harbor trial. A local [gateway](../forecasting/gateway/relay.py) relays inference and blocks web tools. The sandbox has no external network. Calendar hints are suppressed where recognized, but model memory remains a limitation.
3. [封存与结算](../forecasting/offline/jobs.py) · Seal the probability distribution and any required brief. Keep hashes and the actual submission time. Later, Harbor regrades the same files in a separate verifier. No outcome means no outcome score.
4. [盲审](../forecasting/offline/review.py) · Optional. Three fresh Pi sessions use the same model and rubric. Each can examine all games available to the analyst and run Python. They receive the anonymized submission without the analyst trajectory, target outcome or prices. Invalid votes remain pending. Rerunning with the same configuration fills missing votes.

## 怎么算分 · Metrics

Let `p` be the submitted distribution, `y` the one-hot result and `R` the organizer's frozen reference. [Verifier source](../forecasting/offline/scoring.py).

| Metric | Rule |
|---|---|
| 首选命中率 · Accuracy | A correct pick tied for first among k options earns 1/k. Otherwise it earns zero. |
| Brier Reward | `1 − ½ Σᵢ (pᵢ − yᵢ)²` |
| Hybrid Log | `½ Σᵢ (yᵢ + Rᵢ) ln qᵢ`, where `q` is `p` floored at 10⁻⁶ and renormalized. Omit if there is no eligible reference. |
| 简报 · Rubric | Five task-specific checks. Each needs two votes and is worth 20 points. Each vote must quote the brief verbatim. In Classics v2, evidence can be located by a filter, a game or player identifier, or another reproducible method. Only legacy briefs retain the two-game-ID requirement. |
| Token efficiency | `1,000,000 × Σ Brier Reward / Σ (input + output tokens)` |
| Turn efficiency | `10 × Σ Brier Reward / Σ successful inference turns` |

### Reading the efficiency scores

For each efficiency metric, the reward and usage totals cover the same settled answers. Each metric requires its own usage counter. If a run earns 8 total Brier Reward in 2 million tokens and 100 turns, it earns 4 per million tokens and 0.8 per ten turns. A cheaper workflow can lead on efficiency and still make worse predictions. Check the submission count and Brier Reward alongside efficiency.

The [Gateway accounting code](../forecasting/offline/usage.py) counts a completed successful inference as one turn, including a final response with no tools. Several tool calls in that response still count as one turn. It includes cached input tokens once and reasoning tokens already counted in the output. For Pi and Codex, a truncated gateway capture can be reconciled with the hash-checked ATIF trace. The number of calls, every readable input and output count, and both ATIF totals must agree. At least one complete call is required. The `atif_turns` column counts the calls recovered this way. All other missing counts leave that question’s token total unavailable. Failed trials are visible and may cost money, but have no reward and are excluded from both efficiency ratios. Token counts use no cache discount or price weighting.

When a failed trial has an HTTP 402 in its local gateway journal, the dashboard labels the billing interruption separately. No provider error text or credentials enter the report. Archived stores without journals retain the original failure type.

The [first comparison](https://github.com/nikuquwona/lol-competition-bench/blob/53dad96c9f9c1924eeaeea742058f786e90cd81f/README.md#leaderboard) kept 109 original trials and reran 35 interrupted by HTTP 402. A Docker interruption required another 13 retries during recovery. The resulting 144 trials used a 600-second timeout and a 40-call gateway cap. MiniMax Code, dsh and Kimi Code submitted 24 answers each. Pi submitted 23, Claude Code and Codex 17 each.

Two of the 15 failed runs had already written valid probabilities and nonempty briefs. Both were Claude Code predictions for T1 vs Top Esports, one in each year. [Sealing](../forecasting/offline/jobs.py) records a Harbor exception before it checks the files, so those two trials failed even though they had answers on disk. The remaining 13 had no prediction file. The table consistently uses the replacement for all 15.

On 24 December we kept those 129 valid answers and reran each of the 15 failures once, serially, using the same frozen evidence, questions and grading policy. The retries used the current 3,600-second timeout and no gateway call cap. All 15 passed validation and 13 picked the winner. The [usage table](usage.csv) marks these rows with `rerun=1`. The dashboard links each replacement to its case. Scores and efficiency count only the final attempt per pair. The 15 superseded failures consumed 600 turns and 33,096,074 tokens. The replacements used 504 turns and 26,888,664 tokens, including cached input.

Four retries exceeded 40 calls. In three, the first successful prediction write came after call 40. All 15 finished within 600 seconds. Repeating only failures mixes two execution policies and gives some pairs a second sample. This run cannot isolate the effect of either limit.

The [December run](https://github.com/nikuquwona/lol-competition-bench/tree/61838f6be7c80239fdd42336797a65ae3dac3468/datasets/offline/worlds-classics) used the v2 frozen inputs. We later clarified two private rubric examples about Swiss win rates and champion rotations. Neither change affected any analyst packet or rule-based score. Use that revision to reproduce the complete original freeze, including its private rubrics.

### Interpretation

The [mixed log reward](https://thinkingmachines.ai/news/training-a-scalable-forecasting-agent/) inspired Hybrid Log. Using historical market prices and equal weights is a choice made here. Report means and coverage per metric. Related questions share a series, so 24 questions do not represent 24 independent series. The judge has yet to be calibrated against human analysts.

## 分步运行 · Run in stages

Use a new store for each analyst. Keep the same source for forecasting and settlement. Replace the example path with your release. The commands below incur model usage.

```sh
src=datasets/offline/worlds-classics
run=.work/event
./bench forecast --source "$src" --store "$run" --agent codex
# Add verified *.outcome.json files as results become available.
./bench settle --source "$src" --store "$run"

# Optional paid review of one sealed brief, with no analyst rerun.
./bench review --store "$run" --judge-case w2025-sf1-gen-kt-series
```

- **选手** · `codex`, `claude`, `pi`, `kimi`, `mcode` (MiniMax Code) and `dsh` use `DEEPSEEK_API_KEY`. The default [`deepseek-flash`](https://api-docs.deepseek.com/quick_start/pricing/) alias follows the latest Flash release. `oracle` is the credential-free uniform baseline.
- **裁判** · `run --judge` or `review` uses Pi with Flash. To select a pinned free model use `--judge openrouter/<vendor>/<model>:free` and `OPENROUTER_API_KEY`. Free trials run serially with no paid fallback. One vote may make several requests.
- **恢复** · If Harbor finished but sealing was interrupted, run `./bench seal --store "$run"`. Add `--record-failures` to retain failed trials without scoring them. A missing trial still blocks sealing.
- **对比** · Pi reviews live under `reviews-pi/`. Use `report --judge-harness direct` to read earlier `reviews/` without mixing the two judge protocols.
- **回放** · HTML reports show observable actions from [ATIF](https://github.com/harbor-framework/harbor/blob/main/rfcs/0001-trajectory-format.md). [Local converters](../forecasting/offline/trajectories.py) handle MiniMax Code and dsh. Raw gateway logs under `wire/` are private, may be truncated and are excluded from reports. Review all text before sharing.

[示例题与评分试算](kt-t1-game3.html) · [Harbor 执行细节](harbor-flow.html) · [架构源图](analyst-architecture.drawio) · [代码时序图](harbor-sequence.drawio) · [对照实验设计](tinkerbench.md)
