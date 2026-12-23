"""Unified event questions, immutable predictions and outcome-based scoring."""
import json
import os
import tempfile
import re
from datetime import datetime, timezone
from pathlib import Path

from forecasting.offline.scoring import unique

ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,119}\Z")


def now():
    return datetime.now(timezone.utc).isoformat()


def stamp(value):
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("Timestamp requires timezone")
    return t


def question(q):
    required = {"id", "dataset", "event", "category", "question", "options",
                "as_of", "cutoff", "source", "resolution_rule"}
    if not required <= set(q) or set(q) - required - {"dimensions"}:
        raise ValueError("Question fields must match the schema")
    for key in ("id", "dataset"):
        if not isinstance(q[key], str) or not ID.fullmatch(q[key]):
            raise ValueError("Invalid identifier")
    for key in required - {"options"}:
        if not isinstance(q[key], str) or not q[key].strip():
            raise ValueError("Question fields must be nonempty strings")
    dims = q.get("dimensions")
    if (not isinstance(dims, dict) or set(dims) != {"phase", "subject"}
            or dims["phase"] not in ("pre_tournament", "pre_stage", "pre_series", "pre_game", "in_game")
            or dims["subject"] not in ("team", "player", "champion", "game", "region", "objective")):
        raise ValueError("Invalid question dimensions")
    opts = q["options"]
    if not isinstance(opts, list) or len(opts) < 2 or any(not isinstance(x, str) or not x.strip() or len(x) > 300 for x in opts) or len(set(opts)) != len(opts):
        raise ValueError("Options must be distinct nonempty answer strings")
    if stamp(q["as_of"]) > stamp(q["cutoff"]):
        raise ValueError("Observation after cutoff")
    return q


def load(path):
    return json.loads(Path(path).read_text(), object_pairs_hook=unique)


def write_once(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Publish complete immutable files, including while a batch is rendering.
    fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.link(temporary, path)
    finally:
        os.unlink(temporary)


def settle(q, value):
    if set(value) != {"question_id", "answer", "source", "observed_at"} or value["question_id"] != q["id"] or value["answer"] not in q["options"]:
        raise ValueError("Outcome must match question and options")
    if not value["source"] or stamp(value["observed_at"]) < stamp(q["cutoff"]):
        raise ValueError("Invalid outcome provenance")
    return value
