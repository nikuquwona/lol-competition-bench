"""Project observable CLI events into ATIF when the installed adapter has no exporter."""
import json
from datetime import datetime, timezone
from pathlib import Path

from forecasting.core import write_once


def _events(path):
    with path.open() as stream:
        for line in stream:
            if not line.startswith("{"):
                continue  # CLIs may also write diagnostic text to stderr.
            event = json.loads(line)
            # Streaming deltas can account for hundreds of thousands of lines.
            if event.get("type") not in ("item.updated", "item.started", "thinking"):
                yield event


def _text(value):
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _tool(call_id, name, args):
    return dict(tool_call_id=call_id, function_name=name, arguments=args)


def _result(call_id, value):
    return dict(source_call_id=call_id, content=_text(value))


def _mcode(events):
    # A run_code operation can contain several real child tool executions.
    for event in events:
        if event["type"] != "item.completed":
            continue
        item = event["item"]
        at = datetime.fromtimestamp(event["timestampMs"] / 1000, timezone.utc).isoformat()
        if item["type"] == "agent_message":
            yield dict(timestamp=at, message=_text(item["content"]))
        elif item["type"] == "tool_call":
            call = item["toolCall"]
            tool = _tool(call["id"], call["name"], call.get("input") or {})
            if call.get("parentToolCallId"):
                tool["extra"] = {"parent_id": call["parentToolCallId"]}
            output = call.get("output") or {}
            blocks = output.get("content") if isinstance(output, dict) else None
            text = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text") if blocks else _text(output)
            yield dict(timestamp=at, message="", tool_calls=[tool],
                       observation={"results": [_result(call["id"], text)]})


def _dsh(events):
    step = None
    for event in events:
        kind = event["type"]
        if kind == "status" and event.get("phase") == "step_start":
            step = dict(message="")
        elif step is not None:
            if kind == "text":
                step["message"] += event["text"]
            elif kind == "tool_call":
                step.setdefault("tool_calls", []).append(_tool(event["callId"], event["tool"], event["input"]))
            elif kind == "tool_result":
                step.setdefault("observation", {"results": []})["results"].append(
                    _result(event["callId"], event.get("result", event.get("status", ""))))
            elif kind == "status" and event.get("phase") == "step_end":
                usage = event.get("usage")
                if usage:
                    step["metrics"] = dict(prompt_tokens=usage.get("inputTokens"),
                                           completion_tokens=usage.get("outputTokens"))
                if step["message"] or step.get("tool_calls"):
                    yield step
                step = None
    if step and (step["message"] or step.get("tool_calls")):
        yield step


def export_cli_trace(folder: Path, agent, version, model, instruction):
    from harbor.models.trajectories import Trajectory
    path = folder / f"{agent}.jsonl"
    events = list(_events(path))
    session = next((e["sessionId"] for e in events if e.get("sessionId")), None)
    if not session:
        raise ValueError(f"Missing CLI session in {path}")
    steps = [dict(source="user", step_id=1, message=instruction)]
    for entry in {"mcode": _mcode, "dsh": _dsh}[agent](events):
        steps.append(dict(step_id=len(steps)+1, source="agent", **entry))
    if len(steps) == 1:
        raise ValueError(f"Missing observable actions in {path}")
    trace = Trajectory.model_validate(dict(
        schema_version="ATIF-v1.7", session_id=session,
        agent=dict(name=agent, version=version, model_name=model), steps=steps,
        extra=dict(origin=path.name, converter="forecasting.offline.trajectories")))
    write_once(folder / "trajectory.json", trace.model_dump(mode="json", exclude_none=True))
