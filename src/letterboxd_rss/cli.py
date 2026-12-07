"""Command line: `uv run letterboxd <command>`. Parses arguments, calls api."""

import argparse
import logging
import os
import sys
from pathlib import Path

from letterboxd_rss import api


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="letterboxd", description="Archive a Letterboxd RSS feed."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data"),
        help="where letterboxd.sqlite and letterboxd.json live (default: data)",
    )
    parser.add_argument(
        "--feed-url",
        default=os.environ.get("LETTERBOXD_RSS_URL", api.DEFAULT_FEED_URL),
        help="RSS feed to archive (default: $LETTERBOXD_RSS_URL or %(default)s)",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sync", help="merge the current feed into the archive")
    backfill = commands.add_parser(
        "backfill", help="parse saved review pages into data/backfill/"
    )
    backfill.add_argument("pages", nargs="+", type=Path, metavar="PAGE.html")
    commands.add_parser("merge", help="load data/backfill/ into the archive")
    commands.add_parser("stats", help="print a summary of the archive")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
    )
    logger = logging.getLogger("letterboxd")

    try:
        match args.command:
            case "sync":
                api.sync(args.data_dir, args.feed_url)
            case "backfill":
                errors = api.backfill(args.data_dir, args.pages, args.feed_url)
                if errors:
                    logger.error("%d reviews could not be parsed, see above", errors)
                    return 1
            case "merge":
                api.merge(args.data_dir, args.feed_url)
            case "stats":
                print(api.summary(args.data_dir))
    except (ValueError, FileNotFoundError) as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
