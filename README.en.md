# LoL Competition Bench

[简体中文](README.md) · **English**

Can an analyst pick the winner for the wrong reasons? Give each **model × harness** the same match evidence. Score probabilities against results, blind-review the analysis separately, and replay observable actions via ATIF.

Architecture in Chinese · [Four editable draw.io pages](figures/analyst-architecture.drawio) · [Overview](figures/analyst-architecture-zh.svg) · [Trial isolation](figures/analyst-trial-zh.svg) · [Grading](figures/analyst-scoring-zh.svg) · [Model inputs and ATIF](figures/analyst-trace-zh.svg)

**Code walkthrough (Chinese)**　[Job scheduling](figures/harbor-job-zh.svg) → [Container and model calls](figures/harbor-trial-zh.svg) → [Review and settlement](figures/harbor-eval-zh.svg) · [Edit all three pages in draw.io](figures/harbor-sequence.drawio)

[KT vs T1 Game 3 and scoring demo (Chinese)](docs/kt-t1-game3.html) · [Interactive Harbor walkthrough (Chinese)](docs/harbor-flow.html) · [Worlds Classics](datasets/offline/worlds-classics/) · [Five-task pilot](datasets/offline/worlds-2026/)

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

Offline runs support `codex`, `claude`, `pi`, `kimi`, `mcode` (MiniMax Code) and `dsh`. Use a separate `--store` per run. When running Worlds Classics in stages, pass the same `--source` to `forecast` and `settle`.

- `dashboard.html` shows completion rates and individual forecasts. Use `--compare` with matching runs to compare each metric on questions completed by every entrant.
- `ATIF.html` replays analyst actions and tool outputs. MiniMax Code and dsh use labeled conversions from native events.
- `Judge.html` replays each Pi judge session, including tool calls, outputs, quoted evidence and verdicts.

All three pages work offline. Inspect embedded evidence, judge prompts and model output before sharing. Raw gateway logs stay separate and private.

Sealing requires valid submissions for every question by default. After all trials finish, `./bench offline seal --record-failures --store <original-directory>` keeps failures visible and excludes them from scoring.

## Blind review with Pi

Pass `--judge` to opt in. Pi is the default judge harness. Each of three votes uses the same model in a separate Harbor trial. Pi can query the full frozen evidence and recompute statistics with Python. Every verdict must quote the brief verbatim. Invalid submissions remain in the trial logs. Resuming runs only the missing votes.

```sh
# After sealing Worlds Classics and setting OPENROUTER_API_KEY, try one case
./bench offline review --store .work/classics-uniform --judge-case w2025-sf1-gen-kt-series \
  --judge openrouter/z-ai/glm-5.3:free
```

Pi accepts only pinned `:free` OpenRouter models and runs them serially without paid fallback. A vote can consume several [rate-limited requests](https://openrouter.ai/docs/api/reference/limits).

Pi writes to `reviews-pi/`. When any run in a comparison uses Pi, the dashboard shows only Pi rubric scores across all rows. Use `--judge-harness direct` to view or resume legacy reviews in `reviews/`.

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

Each question starts a fresh Harbor trial and session, even within a series. Analysts read the frozen evidence on demand. The [isolation test](tests/harbor_isolation_smoke.py) checks files and prompts across two concurrent trials using the real Codex CLI with a simulated model. Market prices, target outcomes and rubrics stay outside the agent workspace. The [Harbor Pi judge](forecasting/offline/pi_judge.py) receives anonymous submissions without entrant identities, analyst traces, outcomes or market prices.

[ATIF](https://github.com/harbor-framework/harbor/blob/main/rfcs/0001-trajectory-format.md) captures the steps the adapter preserves. The dashboard omits the optional `reasoning_content` field. For the messages sent to the model, inspect the private `wire/<question-id>/model-context.jsonl` journal. It stores request and response bodies after gateway processing, subject to size limits.

Offline tasks omit calendar dates but retain patches, game order and format. The gateway strips recognized harness date reminders. The organizer retains real timestamps for filtering and settlement. Historical reconstructions are diagnostic because models may recall the outcome.
