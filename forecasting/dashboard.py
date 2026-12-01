"""Generate a local, static overview linking each case to its recorded artifacts."""
import html
import json
from pathlib import Path
import os

from forecasting.cli import aggregate
from forecasting.core import load
from evaluation.traces import render_events


def esc(value):
    return html.escape(str(value))


def render(root, output):
    report = aggregate(root)
    parts = ['<!doctype html><html lang="en"><meta charset="utf-8"><title>Agent Forecasts</title>',
             '<style>body{font:15px system-ui;max-width:1150px;margin:32px auto;padding:0 20px;color:#243348;background:#f6f8fb}h1,h2{color:#15243b}table{border-collapse:collapse;width:100%;background:white}td,th{padding:10px;border-bottom:1px solid #dae0e9;text-align:left}article{background:white;padding:18px;margin:12px 0;border-radius:10px}pre{white-space:pre-wrap;overflow-wrap:anywhere}a{color:#315ab6}small{color:#52677b}</style>',
             '<h1>Agent Forecasts</h1><p>Model + harness · search provider · dataset · category</p>',
             '<h2>Results by dimension</h2><p>Descriptive scores; compare agents on identical question coverage. Fixture runs are not model results.</p>',
             '<table><tr><th>Configuration</th><th>Dimension</th><th>Submitted / scored</th><th>Accuracy</th></tr>']
    for g in report["leaderboard"]:
        c = g["configuration"]
        name = " / ".join(str(c.get(k, "?")) for k in ("model", "harness", "search_provider", "mode"))
        reward = "Pending" if g["mean_reward"] is None else f'{g["mean_reward"]:.4f}'
        parts.append(f'<tr><td>{esc(name)}</td><td>{esc(g["dimension"])}: {esc(g["value"])}</td><td>{g["submitted"]} / {g["settled"]}</td><td>{reward}</td></tr>')
    parts.append('</table><h2>Events and cases</h2>')
    by_question = {}
    for row in report["cases"]:
        by_question.setdefault(row["question_id"], []).append(row)
    for path in sorted(root.glob("*/question.json")):
        q = load(path)
        parts.append(f'<article><small>{esc(q["event"])} · {esc(q["category"])} · {esc(q["as_of"])}</small><h3>{esc(q["question"])}</h3>')
        outcome = path.parent / "outcome.json"
        parts.append(f'<p>Outcome: {esc(load(outcome)["answer"] if outcome.exists() else "Pending")}</p>')
        for row in by_question.get(q["id"], []):
            c = row["configuration"]
            parts.append(f'<details><summary>{esc(c.get("model"))} / {esc(c.get("harness"))} / {esc(c.get("search_provider"))} · {esc(row["reward"])}</summary><pre>{esc(json.dumps(row["prediction"], indent=2))}</pre>')
            run = row.get("run")
            if run:
                directory = (path.parent / run).resolve()
                if directory.is_relative_to(path.parent.resolve()):
                    for filename in ("trajectory.json", "cli-events.log", "model-context.jsonl"):
                        for artifact in directory.rglob(filename):
                            href = Path(os.path.relpath(artifact, output.parent)).as_posix()
                            parts.append(f'<p><a href="{esc(href)}">{esc(filename)}</a></p>')
                            if filename == "cli-events.log":
                                sections, counts, usage = render_events(artifact)
                                parts.append(f'<details><summary>Observed trajectory · {esc(counts)} · {esc(usage)}</summary>')
                                for label, content in sections:
                                    parts.append(f'<h4>{esc(label)}</h4><pre>{esc(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=2))}</pre>')
                                parts.append('</details>')
            parts.append('</details>')
        parts.append('</article>')
    parts.append('</html>')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(parts))
