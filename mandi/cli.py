"""python -m mandi [--extractor auto|claude|offline] [--raw DIR] [--out DIR]"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from rich.console import Console

from .pipeline import run
from .policy import Policy
from .report import to_console, write_artifacts

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mandi", description=__doc__)
    parser.add_argument(
        "--extractor",
        default="auto",
        choices=["auto", "claude", "offline"],
        help="auto uses Claude when ANTHROPIC_API_KEY is set, else the offline baseline",
    )
    parser.add_argument("--raw", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--out", type=Path, default=ROOT / "out")
    parser.add_argument(
        "--max-vendor-share",
        type=float,
        default=None,
        help="override the single-vendor concentration limit, e.g. 1.0 for no limit",
    )
    parser.add_argument(
        "--min-confidence",
        type=float,
        default=None,
        help="override the extraction confidence needed to use a quote unattended",
    )
    args = parser.parse_args(argv)

    policy = Policy()
    if args.max_vendor_share is not None:
        policy.max_single_vendor_share = args.max_vendor_share
    if args.min_confidence is not None:
        policy.min_confidence_for_auto = args.min_confidence

    console = Console()
    if not (args.raw / "demand_plan.csv").exists():
        console.print(
            f"[red]No dataset at {args.raw}.[/red] Run: python scripts/generate_dataset.py"
        )
        return 1

    result = run(args.raw, policy=policy, extractor=args.extractor)
    to_console(result, console)

    written = write_artifacts(result, args.out)
    console.print("Wrote " + ", ".join(str(p.relative_to(ROOT)) for p in written))
    return 0


if __name__ == "__main__":
    sys.exit(main())
