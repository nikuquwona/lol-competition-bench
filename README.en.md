# LoL Competition Bench

[简体中文](README.md) · **English**

Compare **model × harness** as League of Legends analysts. Each entrant works from the same evidence. Score probabilities against results, blind-review the analysis separately, and replay observable actions via ATIF.

[Architecture diagram (Chinese)](figures/analyst-architecture-zh.svg) · [KT vs T1 Game 3 and scoring demo (Chinese)](docs/kt-t1-game3.html) · [Interactive Harbor walkthrough (Chinese)](docs/harbor-flow.html) · [Worlds Classics](datasets/offline/worlds-classics/) · [Five-task pilot](datasets/offline/worlds-2026/)

**Worlds Classics** covers all 14 knockout series at Worlds 2024 and 2025. Its 24 questions ask who wins the series, who wins Game 3, or whether the series goes to five games. Each task exposes a subset of 340 games. For example, analysts forecasting Game 3 of T1 vs KT can study both opening games and assess which champions remain available under Fearless Draft. [How to test whether additional evidence helps (Chinese)](docs/tinkerbench.md)

## Run a benchmark

Use Python 3.12, Docker and Compose. Choose a fresh store per attempt. Oracle submits uniform probabilities and needs no credentials.

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python harbor==0.25.0 harbor-rewardkit==0.2.4
./bench offline run --store .work/uniform  # five tasks by default
./bench offline run --source datasets/offline/worlds-classics --store .work/classics-uniform

# Set DEEPSEEK_API_KEY first. Inference and optional judging use paid API calls.
./bench offline run --store .work/flash --agent codex --model deepseek-flash \
  --judge deepseek/deepseek-v4-pro --compare .work/uniform
```

When running Worlds Classics in stages, pass the same `--source` to `forecast` and `settle`. Open `.work/flash/dashboard.html` for comparisons, forecasts and blind review. Open `ATIF.html` directly to search recorded calls, inspect outputs and filter failures. Both pages work offline. Toggle between Markdown and source text for instructions, briefs, judge comments and agent messages. The structured export `summary.json` preserves original text. Inspect local reports before sharing model output. Keep raw inference logs private.

## Delayed outcomes

```sh
./bench offline forecast --store .work/event --agent codex --model deepseek-flash
./bench offline review --store .work/event --judge deepseek/deepseek-v4-pro
# Repeat as contributors supply *.outcome.json files
./bench offline settle --store .work/event
./bench offline report --store .work/event
```

Unresolved questions stay pending. A separate verifier grades the original artifacts without new predictions. Receipts record actual Harbor completion times and input and artifact hashes. New questions need a positive submission window. See the [contribution guide](datasets/offline/worlds-2026/README.md).

## Independent metrics

| Metric | Interpretation |
|---|---|
| Top choice accuracy | 1 for a correct top choice, 1/k if the winner shares the lead with k−1 others |
| Brier reward ↑ | 1 − ½Σ(pᵢ − yᵢ)² with one-hot outcome y |
| Hybrid log ↑ | ½ ln p(winner) + ½Σ Rᵢ ln pᵢ with frozen market reference R. Omitted if unavailable |
| Rubric | Five binary checks worth 20 points each. Majority of three blind reviews per check. Diagnostic until calibrated by human experts |

The pilot reports per-question means and coverage separately. The market reference and equal weights adapt [TML’s mixed log reward](https://thinkingmachines.ai/news/training-a-scalable-forecasting-agent/) for this experiment.

## Why offline

Online searches previously surfaced updates written after the event. In the HLE–T1 and AL qualification cases, the model explicitly rejected exposed outcomes and chose the opposite answers. Both runs remained contaminated. The [earlier protocol and incident notes](https://github.com/nikuquwona/lol-competition-bench/blob/db3072bb51de1a037eaad991bca8dacaead64224/README.en.md) describe the legacy `./bench forecasting` workflow.

Agents now receive the task and a frozen evidence pack. An isolated gateway handles inference. Market prices, outcomes and rubrics stay outside the agent workspace. The judge reads anonymous submissions and relevant evidence directly without an agent harness.

Offline tasks omit calendar dates but retain patches, game order and format. The gateway strips recognized harness date reminders. The organizer retains real timestamps for filtering and settlement. Historical reconstructions are diagnostic because models may recall the outcome.
