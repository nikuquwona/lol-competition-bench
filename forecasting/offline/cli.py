"""CLI for running and resuming a frozen forecast job."""
import argparse
from pathlib import Path

from forecasting.native import AGENTS
from forecasting.offline.dataset import DEFAULT
from forecasting.offline import jobs


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["run", "forecast", "seal", "review", "settle", "report"])
    p.add_argument("--store", type=Path, required=True, help="New directory per entrant and attempt")
    p.add_argument("--source", type=Path, default=DEFAULT)
    p.add_argument("--agent", choices=["oracle", *AGENTS], default="oracle")
    p.add_argument("--model", default="deepseek-flash")
    p.add_argument("--judge", help="Optional independent judge, e.g. deepseek/deepseek-v4-pro")
    p.add_argument("--compare", type=Path, action="append", default=[])
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--record-failures", action="store_true",
                   help="Keep terminal errors and invalid answers as unscored cases")
    args = p.parse_args()
    root = args.store.resolve()
    if args.workers < 1:
        p.error("--workers must be positive")
    if args.action in ("run", "forecast"):
        jobs.launch(args.source.resolve(), root, args.agent, args.model, args.workers)
    if args.action in ("run", "forecast", "seal"):
        jobs.seal(root, record_failures=args.record_failures)
    if args.action == "review" or (args.action == "run" and args.judge):
        from forecasting.offline.review import review
        review(root, args.judge)
    if args.action in ("run", "settle"):
        jobs.regrade(root, args.source.resolve(), args.workers)
    from forecasting.offline.report import report
    print(report(root, args.compare))
