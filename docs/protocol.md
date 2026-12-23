# Evaluation protocol

## Quick start

Install Python 3.12+, uv and Docker Compose. Use a new store for each run. The [five-task pilot](../datasets/offline/worlds-2026/) needs no API key and uses uniform probabilities to test the pipeline.

```sh
uv venv --python 3.12
uv pip install -r pyproject.toml
./bench run --store .work/uniform
```

Set `DEEPSEEK_API_KEY` in your environment to run an analyst and blind judge on [Worlds Classics](../datasets/offline/worlds-classics/). This command consumes API credits for Codex and the three Pi votes on each brief. Both use DeepSeek Flash.

```sh
./bench run --source datasets/offline/worlds-classics --store .work/classics --agent codex --judge
```

Open `dashboard.html` for scores, `ATIF.html` for analyst actions and `Judge.html` for each judge’s calls. These files live in the run directory and work offline.

## Compare runs

Use stores with the same frozen questions and judge protocol. This command rebuilds the first store’s reports without calling any models.

```sh
./bench report --store .work/codex --compare .work/pi --compare .work/kimi
```

Open `.work/codex/dashboard.html`. Click a column heading to sort or reverse the order. Missing scores stay last. **同题比较** restricts each metric to questions scored for every agent. The scatter plot uses each axis’s own question set.

Select an agent to compare mean confidence with observed accuracy in ten percentage point bins. The heatmap follows the table order and keeps the original question numbers. Select a cell to inspect the submission or its rubric votes.

## Lifecycle

1. [冻结资料](../forecasting/offline/dataset.py) · Freeze the question, allowed games, rubric and optional market reference. Only the public question, game log and field guide enter the analyst's read-only evidence directory.
2. [独立作答](../forecasting/native.py) · Each question runs in a separate Harbor trial. A local [gateway](../forecasting/gateway/relay.py) relays inference and blocks web tools. The sandbox has no external network. Calendar hints are suppressed where recognized, but model memory remains a limitation.
3. [封存与结算](../forecasting/offline/jobs.py) · Seal the probability distribution and any required brief. Keep hashes and the actual submission time. Later, Harbor regrades the same files in a separate verifier. No outcome means no outcome score.
4. [盲审](../forecasting/offline/review.py) · Three fresh Pi sessions use the same model and rubric. Each can examine all games available to the analyst and run Python. They receive the anonymized submission without the analyst trajectory, target outcome or prices. Invalid votes remain pending. Rerunning with the same configuration fills missing votes.

## 怎么算分 · Metrics

Let `p` be the submitted distribution, `y` the one-hot result and `R` the organizer's frozen reference. [Verifier source](../forecasting/offline/scoring.py).

| Metric | Rule |
|---|---|
| 首选命中率 · Accuracy | A correct pick tied for first among k options earns 1/k. Otherwise it earns zero. |
| Brier Reward | `1 − ½ Σᵢ (pᵢ − yᵢ)²` |
| Hybrid Log | `½ Σᵢ (yᵢ + Rᵢ) ln qᵢ`, where `q` is `p` floored at 10⁻⁶ and renormalized. Omit if there is no eligible reference. |
| 简报 · Rubric | Five task-specific checks. Each needs two votes and is worth 20 points. Each vote must quote the brief verbatim. The first check also requires at least two distinct, valid game IDs. |

The [mixed log reward](https://thinkingmachines.ai/news/training-a-scalable-forecasting-agent/) inspired Hybrid Log. Using historical market prices and equal weights is a choice made here. Report means and coverage per metric. Related questions share a series, so 24 questions do not represent 24 independent series. The judge has yet to be calibrated against human analysts.

## 分步运行 · Run in stages

Use a new store for each analyst. Keep the same source for forecasting and settlement. Replace the example path with your release. The commands below incur model usage.

```sh
src=datasets/offline/worlds-classics
run=.work/event
./bench forecast --source "$src" --store "$run" --agent codex
./bench review --store "$run" --judge-case w2025-sf1-gen-kt-series
# Add verified *.outcome.json files as results become available.
./bench settle --source "$src" --store "$run"
./bench report --store "$run"
```

- **选手** · `codex`, `claude`, `pi`, `kimi`, `mcode` (MiniMax Code) and `dsh` use `DEEPSEEK_API_KEY`. The default [`deepseek-flash`](https://api-docs.deepseek.com/quick_start/pricing/) alias follows the latest Flash release. `oracle` is the credential-free uniform baseline.
- **裁判** · `run --judge` or `review` uses Pi with Flash. To select a pinned free model use `--judge openrouter/<vendor>/<model>:free` and `OPENROUTER_API_KEY`. Free trials run serially with no paid fallback. One vote may make several requests.
- **恢复** · If Harbor finished but sealing was interrupted, run `./bench seal --store "$run"`. Add `--record-failures` to retain failed trials without scoring them. A missing trial still blocks sealing.
- **对比** · Pi reviews live under `reviews-pi/`. Use `report --judge-harness direct` to read earlier `reviews/` without mixing the two judge protocols.
- **回放** · HTML reports show observable actions from [ATIF](https://github.com/harbor-framework/harbor/blob/main/rfcs/0001-trajectory-format.md). [Local converters](../forecasting/offline/trajectories.py) handle MiniMax Code and dsh. Raw gateway logs under `wire/` are private, may be truncated and are excluded from reports. Review all text before sharing.

[示例题与评分试算](kt-t1-game3.html) · [Harbor 执行细节](harbor-flow.html) · [架构源图](analyst-architecture.drawio) · [代码时序图](harbor-sequence.drawio) · [对照实验设计](tinkerbench.md)
