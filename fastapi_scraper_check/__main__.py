"""fastapi-scraper-check main:app update-lists | explain | report | kept-about"""
from __future__ import annotations

import argparse
import importlib
import sys
from typing import Optional

from scraper_check_core import cli

from . import current_check


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="fastapi-scraper-check", description="Your scraper check: its lists, and what it knows.")
    parser.add_argument("app", help="your app, as you give it to uvicorn: main:app")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("update-lists", help="download the newest address lists")
    one = commands.add_parser("explain", help="would this address be asked, and why?")
    one.add_argument("address")
    one.add_argument("--name", default="", help="the browser's name (User-Agent) it used")
    one = commands.add_parser("kept-about", help="everything kept about an address")
    one.add_argument("address")
    one.add_argument("--delete", action="store_true", help="delete it all; this can't be undone")
    one = commands.add_parser("report", help="who was asked, day by day")
    one.add_argument("--days", type=int, default=7)
    args = parser.parse_args(argv)
    module, _, name = args.app.partition(":")
    sys.path.insert(0, "")
    try:
        check = current_check(getattr(importlib.import_module(module), name or "app"))
    except (ImportError, AttributeError) as e:
        print(f"{args.app} isn't an app with a ScraperCheck: {e}", file=sys.stderr)
        return 2
    if args.command == "update-lists":
        return cli.update_lists(check)
    if args.command == "explain":
        return cli.explain(check, args.address, args.name)
    if args.command == "kept-about":
        return cli.kept_about(check, args.address, args.delete)
    return cli.report(check, args.days)


if __name__ == "__main__":
    sys.exit(main())
