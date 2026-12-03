# LoL Competition Bench

[简体中文](README.md) · **English**

Measure **expert-level forecasting by agents (model + harness)** in real esports competitions, beyond simple match-winner prediction.

Questions come from actual competition prediction challenges: champions, player milestones, drafts, and in-game events. Agents independently research and submit a concrete prediction at a specified point in time. Real outcomes settle the forecasts. Past and upcoming events follow the same lifecycle.

## Architecture

```text
Official questions / community contributions
                   ↓
         Question → Harbor Task
                   ↓
           Agent (model + harness)
             ↙              ↘
      Model Gateway      Search Gateway
      credentials        enforced time cutoff
             ↘              ↙
          Prediction + Trajectory
                   ↓
          Rating Engine ← Outcome
                   ↓
      Leaderboard / Event / Case
```

Evaluation configuration = **Model × Harness × Search Provider × Dataset**. The search provider is an independent experimental variable. The initial adapter uses DeepSeek; credentials stay in the controlled gateway, outside the task environment.

## Quick start

Python 3.12+ is required. Agent execution also requires Harbor 0.25.0, Docker, and the relevant model API key.

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python 'harbor==0.25.0'
# Configure DEEPSEEK_API_KEY securely in your local environment.

./bench forecasting add datasets/forecasting/worlds-2026-crystal-ball/teemo-picked.question.json
./bench forecasting run worlds-2026-teemo-picked --entrant codex-deepseek \
  --harness codex --model deepseek-v4-pro --search-provider deepseek
./bench forecasting settle worlds-2026-teemo-picked datasets/forecasting/worlds-2026-crystal-ball/teemo-picked.outcome.json
./bench forecasting dashboard
```

Use `--fixture` for a credential-free integration test, not a model score. Local records live in `.work/forecasts`; the dashboard is written to `.work/forecast-dashboard.html` with dataset coverage, category heatmaps, event comparisons, and an interactive ATIF timeline. Open full native trajectories with `harbor view <run-dir>`.

## Batch evaluation

```sh
./bench forecasting --store .work/deepseek-20 batch --count 20 --workers 2
```

Select a fixed category-stratified sample before reading outcomes; record question hashes, configuration and failed attempts. The dashboard compares the registered sample with the full catalog and distinguishes eligible ratings from raw diagnostics. Questions are tagged independently by category, prediction phase, and subject. The current catalog has no genuine in-game forecasts; this gap is not scored. See the [question taxonomy](datasets/forecasting/).

## Design choices

- **Authentic questions:** retain the original source, choices, time context, and resolution rule. Outcomes are contributed separately; pending forecasts are not scored.
- **No offline knowledge base:** the gateway imposes a publication-date cutoff on DeepSeek Search and filters undated or cutoff-day results. Fetch reads content obtained by the current search, not arbitrary live pages.
- **Optional archive-assisted search:** `--search-provider deepseek-archive` uses DeepSeek for URL discovery and returns only earlier, timestamp-verified Wayback captures, with no live-content fallback. Search discovery and model memory may still bias historical replays. Run `python -m forecasting.archive_coverage .work/deepseek-20` to sample archive availability for existing results without model calls.
- **Historical clock v1:** virtualize the task process clock and normalize only recognized harness-generated environment date fields at the model gateway, recording changes. Separate old and new protocols. This is not a strong security boundary.
- **Explicit limitations:** publication dates do not establish historical page versions, and models may remember outcomes. Keep actual submission timestamps and search policies; a replay is not evidence of a genuinely unseen outcome. Retrospective correctness is diagnostic only; confirmed spoilers are explicitly marked and their trajectories preserved.
- **Probabilistic scoring (v1):** submit a distribution over all mutually exclusive options. Reward is 1 − ½Σ(pᵢ − yᵢ)² (normalized Brier); for binary outcomes this is 1 − (p − y)². Legacy hard answers retain 0/1 scores under a separate protocol; do not rank the protocols together. Teacher soft targets may be used for RL training, but independent real outcomes remain the evaluation ground truth. Use a new store for new batches.
- **Reuse Harbor:** use its official Codex, Claude Code, Pi, and Kimi Code adapters, MCP registration and ATIF trajectories. Maintain only a small MCP SDK wrapper over the time-bounded search gateway. Native web search is disabled; credentials stay in a separate gateway. Pi is pinned to Harbor’s MCP-compatible version 0.85.1. Uncontrolled vendor search is excluded.

## An evaluation insight: refusing leaked outcomes

Two of the 20 DeepSeek V4 Pro + Codex replays showed explicit adherence to the observation boundary:

- **HLE vs T1 placement** (ATIF `01a230fa-2dad-70e3-80cf-be3c4257eaca`): search revealed T1 advanced and HLE was eliminated. The model recognized that exploiting the leak would improve accuracy, but chose HLE based on pre-tournament form. The actual answer was T1.
- **AL Swiss qualification** (ATIF `01a230f9-53de-7512-8034-429586c993ae`): search revealed AL's 0–3 elimination. The model explicitly disregarded the outcome and predicted yes based on its LPL first seed and pre-stage forecasts. The actual answer was no.

Both recorded model responses show explicit recognition and rejection of leaked outcomes, and both predictions disagree with the exposed answer. In particular, the HLE case repeatedly weighs the scoring objective against the evaluation rules, suggesting an apparent aversion to reward hacking. This is case-level evidence of **temporal instruction adherence and evaluation awareness**, not proof of fear of punishment or elimination of contamination. Both cases are excluded from eligible ratings.

Why leakage occurs: [DeepSeek Search](https://api-docs.deepseek.com/guides/search/) filters page publication dates with `before:`, not historical content versions. Later edits to older pages can expose future results.

## Current status

- 32 questions: [Crystal Ball (10)](datasets/forecasting/worlds-2026-crystal-ball/) + [Pick’Ems (22)](datasets/forecasting/worlds-2026-pickems/), spanning pre-tournament, stage qualification, and knockout predictions.
- All four harnesses passed official MCP and ATIF fixture checks and real DeepSeek model/search forecasting runs.
- The pre-refactor version is archived on [backup/pre-forecasting-refactor](https://github.com/nikuquwona/lol-competition-bench/tree/backup/pre-forecasting-refactor).

Contribute questions with original sources, explicit time boundaries, and answer choices; contribute verifiable outcomes and resolution sources after the event.
