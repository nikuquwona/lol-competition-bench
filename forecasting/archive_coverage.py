"""Sample archival coverage of already-captured search results, without model calls."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from evaluation.cli.search import archived_document
from forecasting.audit import decode
from forecasting.core import load


def candidates(root, per_question=2):
    manifest = load(root / "batch.json")
    rows = []
    for item in manifest["cases"]:
        qid = item["id"]
        case = root / qid
        q = load(case / "question.json")
        receipt = case / "predictions" / (manifest["entrant"] + ".json")
        if not receipt.is_file():
            continue
        run = (case / load(receipt)["run"]).resolve()
        if not run.is_relative_to(case.resolve()):
            raise ValueError("Run path outside case")
        search_ids = set()
        seen = set()
        for line in (run / "gateway/model-context.jsonl").read_text().splitlines():
            row = json.loads(line)
            if row["type"] == "request" and row.get("route") == "/bench/search":
                search_ids.add(row["call_id"])
            if row["type"] != "response" or row["call_id"] not in search_ids or row.get("status") != 200:
                continue
            body = decode(row)
            if not body:
                continue
            for doc in body.get("results", []):
                url = doc.get("url")
                if not isinstance(url, str) or url in seen:
                    continue
                seen.add(url)
                rows.append({"question_id": qid, "as_of": q["as_of"], "url": url})
                if len(seen) >= per_question:
                    break
            if len(seen) >= per_question:
                break
    return rows


def sample(root, workers=3, per_question=2):
    if not 1 <= workers <= 4 or not 1 <= per_question <= 5:
        raise ValueError("Invalid coverage sample limits")
    rows = candidates(root, per_question)
    keys = sorted({(r["as_of"], r["url"]) for r in rows})

    def check(key):
        stamp, url = key
        doc = archived_document({"url": url}, stamp)
        return key, {"accepted": bool(doc), "capture_timestamp": (doc or {}).get("capture_timestamp"),
                     "content_chars": len((doc or {}).get("content", ""))}

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = dict(pool.map(check, keys))
    rows = [{**r, **results[r["as_of"], r["url"]]} for r in rows]
    return {"method": f"First {per_question} unique search results per question; strict earlier capture with Memento header, no live fallback",
            "sampled": len(rows), "accepted": sum(r["accepted"] for r in rows),
            "questions": len({r["question_id"] for r in rows}),
            "questions_with_capture": len({r["question_id"] for r in rows if r["accepted"]}), "rows": rows}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("store", type=Path)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--per-question", type=int, default=2)
    args = p.parse_args()
    root = args.store.resolve()
    result = sample(root, args.workers, args.per_question)
    output = root / "archive-coverage.json"
    pending = output.with_suffix(".json.pending")
    pending.write_text(json.dumps(result, indent=2) + "\n")
    pending.replace(output)
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=2))


if __name__ == "__main__":
    main()
