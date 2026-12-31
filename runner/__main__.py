import argparse
import asyncio
import logging

from runner.runner import run
from sourcing.source import adapters

# Starts one run from the terminal, from the repository root:
#   python -m runner --limit 1              every ATS, ranked together (a dry run: no records)
#   python -m runner lever --limit 1        only that ATS, for a quick test
#   python -m runner --limit 3 --real       content failures write exclusions
# Logging is configured here, not in run(): the program's entry point decides
# the level and format; the modules only log.


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m runner")
    # the ATSs with an adapter, so a new one is covered without a change here
    parser.add_argument("ats", nargs="?", choices=list(adapters), help="only this one")
    parser.add_argument("--limit", type=int, default=1, help="generate() attempts, any outcome")
    parser.add_argument("--duration", type=int, default=3 * 60 * 60, help="seconds (default 3 h)")
    parser.add_argument("--cap", type=int, default=0, help="submitted applications (unused yet)")
    parser.add_argument("--real", action="store_true", help="not a dry run: write exclusions")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    asyncio.run(run(
        [args.ats] if args.ats else list(adapters),
        run_duration=args.duration,
        application_cap=args.cap,
        generate_limit=args.limit,
        dry_run=not args.real,
    ))


if __name__ == "__main__":
    main()
