# SPDX-License-Identifier: MIT
"""Command line interface for Pani Jar Guard."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date

from . import __version__
from .core import audit, has_critical, read_customers, read_deliveries, render_csv, render_text


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pani-jar-guard",
        description="Offline audit for jar-water delivery: jars held, deposit coverage, dues, refill-due prediction, driver reconciliation.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("audit", help="Audit customers + deliveries CSVs")
    a.add_argument("customers", help="customers.csv path")
    a.add_argument("deliveries", help="deliveries.csv path")
    a.add_argument("--as-of", default=None, help="Audit date YYYY-MM-DD (default: today)")
    a.add_argument("--jar-cost", type=float, default=0.0,
                   help="Your replacement cost per jar in taka (for asset/uncovered value)")
    a.add_argument("--deposit-per-jar", type=float, default=0.0,
                   help="Deposit you expect to hold per jar in taka")
    a.add_argument("--stale-days", type=int, default=21,
                   help="Active customer with no delivery for this many days is stale")
    a.add_argument("--held-warn-jars", type=int, default=4,
                   help="Warn when a customer holds at least this many uncovered jars")
    a.add_argument("--lang", choices=["en", "bn"], default="en")
    a.add_argument("--format", choices=["text", "json", "csv"], default="text")
    a.add_argument("--strict", action="store_true",
                   help="Exit 2 when critical flags or unknown-customer rows exist")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "audit":
        as_of = date.fromisoformat(args.as_of) if args.as_of else None
        report = audit(read_customers(args.customers), read_deliveries(args.deliveries),
                       as_of=as_of, jar_cost=args.jar_cost,
                       deposit_per_jar=args.deposit_per_jar,
                       stale_days=args.stale_days, held_warn_jars=args.held_warn_jars)
        if args.format == "json":
            print(json.dumps(report, ensure_ascii=False, indent=2))
        elif args.format == "csv":
            sys.stdout.write(render_csv(report))
        else:
            print(render_text(report, lang=args.lang))
        if args.strict and has_critical(report):
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
