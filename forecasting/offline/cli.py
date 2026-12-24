"""Evaluate LoL analysts on frozen match evidence using Harbor."""
import argparse
from pathlib import Path

from forecasting.native import AGENTS, DEFAULT_MODEL
from forecasting.offline.dataset import DEFAULT
from forecasting.offline import jobs


def main():
    p = argparse.ArgumentParser(description=__doc__,
        epilog="run = forecast + optional review + settle + report. Use seal to resume after Harbor finishes.")
    p.add_argument("action", choices=["run", "forecast", "seal", "review", "settle", "report"])
    p.add_argument("--store", type=Path, required=True, help="New directory per entrant and attempt")
    p.add_argument("--source", type=Path, default=DEFAULT)
    p.add_argument("--agent", choices=["oracle", *AGENTS], default="oracle")
    p.add_argument("--model", default=DEFAULT_MODEL, help="Analyst model (default: %(default)s)")
    p.add_argument("--judge", nargs="?", const=f"deepseek/{DEFAULT_MODEL}", metavar="MODEL",
                   help="Enable Pi review. Defaults to DeepSeek Flash. Also accepts openrouter/<vendor>/<model>:free.")
    p.add_argument("--judge-harness", choices=["pi", "direct"],
                   help="Select Pi or archived direct reviews when rendering reports.")
    p.add_argument("--judge-case", help="Review just this question ID with Pi (three independent trials)")
    p.add_argument("--compare", type=Path, action="append", default=[])
    p.add_argument("--workers", type=int, default=1,
                   help="Concurrent Harbor trials per stage (default: %(default)s)")
    p.add_argument("--record-failures", action="store_true",
                   help="Keep terminal errors and invalid answers as unscored cases")
    args = p.parse_args()
    root = args.store.resolve()
    if args.workers < 1:
        p.error("--workers must be positive")
    if args.action == "review" and args.judge is None:
        args.judge = f"deepseek/{DEFAULT_MODEL}"
    if args.judge and args.action not in ("run", "review"):
        p.error("--judge is only used by run and review")
    if args.judge_harness == "direct" and args.judge:
        p.error("Archived direct reviews are read-only. Use report --judge-harness direct.")
    if args.judge_case is not None and (not args.judge_case.strip() or not args.judge):
        p.error("--judge-case requires a Pi review with --judge")
    if args.judge and args.action == "run":
        from forecasting.offline.pi_judge import required_key, route
        required_key(route(args.judge)[0])
    if args.action in ("run", "forecast"):
        jobs.launch(args.source.resolve(), root, args.agent, args.model, args.workers)
    if args.action in ("run", "forecast", "seal"):
        jobs.seal(root, record_failures=args.record_failures)
    if args.judge:
        from forecasting.offline.review import review
        review(root, args.judge, case=args.judge_case, workers=args.workers)
    if args.action in ("run", "settle"):
        jobs.regrade(root, args.source.resolve(), args.workers)
    from forecasting.offline.report import report
    print(report(root, args.compare, judge_harness=args.judge_harness))
