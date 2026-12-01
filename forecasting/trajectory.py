"""Adapt the observed native stream to Harbor ATIF, without inventing hidden turns."""
from pathlib import Path
import json

from evaluation.traces import render_events


def text(value):
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def observed_trajectory(log, instruction, runtime, session_id):
    ids, locations = {}, {}
    sections, counts, usage = render_events(log, call_ids=ids, locations=locations)
    steps = [{"step_id": 1, "source": "user", "message": instruction}]
    pending = {}
    last_command = None

    def add(source, message, index, **fields):
        step = {"step_id": len(steps) + 1, "source": source, "message": message,
                "extra": {"native_line": locations.get(index)}, **fields}
        steps.append(step)
        return step

    for i, (label, value) in enumerate(sections):
        if label == "模型消息":
            add("agent", text(value), i)
        elif label.startswith(("终端命令", "工具调用 · ")):
            cid = ids.get(i) or f"observed-{i}"
            tool = "shell" if label.startswith("终端命令") else label.split(" · ", 1)[1]
            step = add("agent", "", i, tool_calls=[{
                "tool_call_id": f"{cid}-{i}", "function_name": tool,
                "arguments": value if isinstance(value, dict) else {"command" if tool == "shell" else "input": value}}])
            pending[cid] = step
            last_command = cid if tool == "shell" else None
        elif label.startswith(("命令结果", "命令输出", "工具结果")):
            cid = ids.get(i) or last_command
            step = pending.pop(cid, None)
            result = {"content": text(value), "extra": {"label": label, "native_line": locations.get(i)}}
            if step:
                result["source_call_id"] = step["tool_calls"][0]["tool_call_id"]
                step["observation"] = {"results": [result]}
            else:
                add("system", label, i, observation={"results": [result]})
            last_command = None
        else:
            add("system", text(value), i)
    return {"schema_version": "ATIF-v1.7", "session_id": session_id,
            "agent": {"name": runtime["cli"], "version": runtime["version"], "model_name": runtime["requested_model"]},
            "steps": steps, "notes": "Observed native CLI events only; not a complete provider context.",
            "extra": {"observability": "native_events", "counts": counts, "reported_usage": usage}}


def write_atif(log, instruction, runtime, session_id, out):
    from harbor.models.trajectories import Trajectory
    data = observed_trajectory(log, instruction, runtime, session_id)
    validated = Trajectory.model_validate(data)
    Path(out).write_text(validated.model_dump_json(exclude_none=True, indent=2) + "\n")
