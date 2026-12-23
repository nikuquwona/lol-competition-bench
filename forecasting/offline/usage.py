"""Summarize completed Gateway calls without exposing their private contents."""
import base64
import json
from pathlib import Path


def _usage(body):
    if body.lstrip().startswith(b"{"):
        data = json.loads(body)
        return data.get("response", data)["usage"]

    # Most SSE frames are text deltas. Work backwards from the final counters.
    final = None
    for frame in reversed(body.replace(b"\r\n", b"\n").split(b"\n\n")):
        if b'"usage"' not in frame:
            continue
        lines = frame.splitlines()
        data = b"\n".join(line[5:] for line in lines if line.startswith(b"data:"))
        event = json.loads(data)
        kind = event.get("type") or next(
            (line[6:].strip().decode() for line in lines if line.startswith(b"event:")), None)
        if kind == "message_delta":
            if final is None:
                final = event["usage"]
        elif kind == "message_start":
            # Anthropic can repeat input counts. Its output deltas are cumulative.
            if final is None or "output_tokens" not in final:
                raise ValueError("Missing final output count")
            return event["message"]["usage"] | final
        elif kind in ("response.completed", "response.incomplete"):
            return event["response"]["usage"]
        elif event.get("usage") is not None:  # Chat Completions
            return event["usage"]
    return final


def _counts(event):
    if event.get("truncated") or event.get("withheld"):
        raise ValueError("Incomplete capture")
    body = base64.b64decode(event["body_b64"], validate=True)
    if event.get("body_bytes", len(body)) != len(body):
        raise ValueError("Incomplete capture")
    usage = _usage(body)
    if not isinstance(usage, dict):
        raise ValueError("Missing final usage")
    if "prompt_tokens" in usage:
        inputs, output = [usage["prompt_tokens"]], usage["completion_tokens"]
    else:
        # Anthropic separates cache creation and reads. OpenAI's nested cache
        # and reasoning counts are already included in input/output totals.
        inputs = [usage["input_tokens"], usage.get("cache_creation_input_tokens", 0),
                  usage.get("cache_read_input_tokens", 0)]
        output = usage["output_tokens"]
    if any(type(n) is not int or n < 0 for n in (*inputs, output)):
        raise ValueError("Invalid token count")
    return sum(inputs), output


def payment_required(journal: Path) -> bool:
    """Distinguish an upstream HTTP 402 from an agent failure without publishing error bodies."""
    try:
        with journal.open("rb") as stream:
            for line in stream:
                if b"402" not in line:
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict) and event.get("type") == "response" and event.get("status") == 402:
                    return True
    except OSError:
        pass  # Archived runs may intentionally omit their private journals.
    return False


def _align_atif(trace, counts):
    """Fill only truncated captures after matching every readable call and both ATIF totals."""
    rows = [step.get("metrics") or {} for step in trace["steps"]]
    pairs = [(m.get("prompt_tokens"), m.get("completion_tokens")) for m in rows
             if m.get("prompt_tokens") or m.get("completion_tokens")]
    if len(pairs) != len(counts) or not any(counts):
        return None
    for (prompt, output), actual in zip(pairs, counts):
        if type(prompt) is not int or prompt <= 0 or type(output) is not int or output < 0:
            return None
        if actual is not None and actual != (prompt, output):
            return None
    totals = trace.get("final_metrics") or {}
    inputs, outputs = map(sum, zip(*pairs))
    if (inputs, outputs) != (totals.get("total_prompt_tokens"), totals.get("total_completion_tokens")):
        return None
    return dict(turns=len(counts), input_tokens=inputs, output_tokens=outputs,
                tokens=inputs + outputs, atif_turns=counts.count(None))


def measure(journal: Path, *, sealed_trace=None) -> dict[str, int | None]:
    """One turn per successful inference. Never publish a partial token sum."""
    turns = 0
    counts = []
    known = True
    excluded = set()
    try:
        with journal.open("rb") as stream:
            for line in stream:
                try:
                    event = json.loads(line)
                except ValueError:
                    known = False
                    continue
                if not isinstance(event, dict):
                    known = False
                    continue
                call_id = event.get("call_id")
                if event.get("type") == "request":
                    route = event.get("route") or ""
                    if route and not route.endswith(("/chat/completions", "/messages", "/responses")):
                        excluded.add(call_id)
                    continue
                status = event.get("status", 200)
                if (event.get("type") != "response" or event.get("state") != "complete"
                        or call_id in excluded or type(status) is not int or not 200 <= status < 300):
                    continue
                turns += 1
                if known:
                    if event.get("truncated") is True and not event.get("withheld"):
                        counts.append(None)
                        continue
                    try:
                        counts.append(_counts(event))
                    except (ValueError, KeyError, TypeError, AttributeError):
                        known = False
    except OSError:
        known = False
        turns = turns or None
    if known and None in counts and sealed_trace:
        recovered = _align_atif(sealed_trace, counts)
        if recovered:
            return recovered
    if not known or not turns or None in counts:
        return dict(turns=turns, input_tokens=None, output_tokens=None, tokens=None)
    inputs, outputs = map(sum, zip(*counts))
    return dict(turns=turns, input_tokens=inputs, output_tokens=outputs, tokens=inputs + outputs)


def efficiency(cases):
    """Return pooled reward per resource unit on settled, metered submissions."""
    result = {}
    for name, unit, scale in (("token_efficiency", "tokens", 1_000_000), ("turn_efficiency", "turns", 10)):
        pairs = [(c["rewards"]["brier_reward"], c["usage"][unit]) for c in cases
                 if c["rewards"].get("brier_reward") is not None and ((c.get("usage") or {}).get(unit) or 0) > 0]
        total = sum(cost for _, cost in pairs)
        reward = sum(score for score, _ in pairs)
        result[name] = dict(n=len(pairs), total=total, per_case=total / len(pairs) if pairs else None,
                            mean=scale * reward / total if total else None)
    return result
