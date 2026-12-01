# Forecast question bank

Each `*.question.json` is independently reviewed and has a stable ID, event,
original question source, options, cutoff, observation time and resolution rule.
The paired `*.outcome.json` is optional until settlement and is never copied
into the agent's task.

## Three independent dimensions

- **Category:** what is predicted (e.g. series winner, player milestone, draft
  champion presence, stage qualification).
- **Phase:** when the prediction is made — `pre_tournament`, `pre_stage`,
  `pre_series`, `pre_game`, or `in_game`.
- **Subject:** what the forecast concerns — `team`, `player`, `champion`,
  `game`, `region`, or `objective`.

Use `"dimensions": {"phase": "pre_series", "subject": "team"}` on a question.
These labels are descriptive, not model instructions or answers. Use the
resolution rule to disambiguate options. Older contributed questions can omit
these labels; the dashboard marks them unspecified unless the exact catalog
question has an annotation.

The initial bank includes 32 questions, 11 categories, 3 phases and 5 subjects.
Pre-game and in-game coverage are intentionally empty until real source-backed
questions and corresponding observation context are contributed. Related
Pick'Em selections may be correlated; neither accuracy nor sample size should
be treated as evidence of independent outcomes.
