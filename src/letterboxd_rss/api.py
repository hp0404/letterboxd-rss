"""The four things this project does. Each function is one CLI command.

    sync      feed -> SQLite -> JSON snapshot            (daily, in CI)
    backfill  saved HTML pages -> data/backfill/*.json   (one-off)
    merge     data/backfill/*.json -> SQLite -> JSON     (one-off)
    stats     SQLite -> printed summary

All of them work on a data directory holding letterboxd.sqlite (the
archive) and letterboxd.json (its snapshot, regenerated from SQLite).
"""

import json
import logging
import sqlite3
from pathlib import Path

from letterboxd_rss import db, feed, pages, snapshot, stats
from letterboxd_rss.utils import now_iso, user_from_feed_url, viewing_id

logger = logging.getLogger(__name__)

DEFAULT_FEED_URL = "https://letterboxd.com/bugfreedisco/rss/"
SQLITE_NAME = "letterboxd.sqlite"
JSON_NAME = "letterboxd.json"
BACKFILL_DIR_NAME = "backfill"


def sync(data_dir: Path, feed_url: str = DEFAULT_FEED_URL) -> None:
    """Merge the current feed into the archive and refresh the snapshot.

    The feed only holds the latest ~50 entries, so the archive grows by
    accumulation: new items are inserted, edited ones updated in place,
    nothing is deleted. Unchanged data leaves both files byte-identical.
    """
    data_dir.mkdir(exist_ok=True)
    logger.info("Fetching %s", feed_url)
    entries, lists = feed.parse(feed.fetch(feed_url))

    now = now_iso()
    with db.connect(data_dir / SQLITE_NAME) as conn:
        changed_entries = sum(db.upsert(conn, "entries", e, now) for e in entries)
        changed_lists = 0
        for row, films in lists:
            list_changed = db.upsert(conn, "lists", row, now)
            films_changed = db.replace_list_films(conn, row["guid"], films)
            changed_lists += list_changed or films_changed

        _write_snapshot(conn, data_dir, feed_url)
        total_entries, total_lists = len(db.entries(conn)), len(db.lists(conn))

    logger.info(
        "Done: %d entries (%d new/updated), %d lists (%d new/updated)",
        total_entries,
        changed_entries,
        total_lists,
        changed_lists,
    )


def backfill(
    data_dir: Path, page_paths: list[Path], feed_url: str = DEFAULT_FEED_URL
) -> int:
    """Parse saved review pages into data/backfill/<page>.json.

    Reviews already in the snapshot are skipped, so the output holds only
    history the feed never showed. Returns the number of reviews that
    could not be parsed (each one is logged).
    """
    snapshot_data = json.loads((data_dir / JSON_NAME).read_text(encoding="utf-8"))
    known_guids = {entry["guid"] for entry in snapshot_data["entries"]}
    out_dir = data_dir / BACKFILL_DIR_NAME
    out_dir.mkdir(parents=True, exist_ok=True)
    now = now_iso()

    total_errors = 0
    for path in page_paths:
        entries, errors = pages.parse_page(path, known_guids)
        total_errors += errors
        for entry in entries:
            entry["first_seen_at"] = now
            entry["updated_at"] = now
        out_path = out_dir / f"{path.stem}.json"
        payload = {
            "user": user_from_feed_url(feed_url),
            "source": path.name,
            "entries": entries,
        }
        snapshot.write(out_path, payload)
        logger.info("%s: %d entries -> %s", path.name, len(entries), out_path)
    return total_errors


def merge(data_dir: Path, feed_url: str = DEFAULT_FEED_URL) -> None:
    """Load data/backfill/page*.json into the archive and refresh the snapshot.

    Also writes data/backfill/all.json, the deduplicated union of the pages.
    Raises ValueError if there is nothing to merge or two pages disagree.
    """
    backfill_dir = data_dir / BACKFILL_DIR_NAME
    entries = _combine_backfill_pages(backfill_dir)
    if not entries:
        raise ValueError(f"No backfill entries found under {backfill_dir}")

    all_path = backfill_dir / "all.json"
    snapshot.write(all_path, {"user": user_from_feed_url(feed_url), "entries": entries})
    logger.info("Combined %d entries -> %s", len(entries), all_path)

    now = now_iso()
    with db.connect(data_dir / SQLITE_NAME) as conn:
        changed = 0
        for entry in entries:
            # Bookkeeping comes from the archive, not from the backfill files.
            row = {
                k: v
                for k, v in entry.items()
                if k not in ("first_seen_at", "updated_at")
            }
            changed += db.upsert(conn, "entries", row, now)
        _write_snapshot(conn, data_dir, feed_url)
        total = len(db.entries(conn))

    logger.info("Done: %d entries total (%d new/updated)", total, changed)


def summary(data_dir: Path) -> str:
    """A plain-text summary of the archive. Raises if there is no archive yet."""
    db_path = data_dir / SQLITE_NAME
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}, run `sync` first")
    with db.connect(db_path) as conn:
        return stats.report(db.entries(conn), db.lists(conn), db.list_films(conn))


def _write_snapshot(conn: sqlite3.Connection, data_dir: Path, feed_url: str) -> None:
    payload = snapshot.build(conn, user_from_feed_url(feed_url), feed_url)
    snapshot.write(data_dir / JSON_NAME, payload)


def _combine_backfill_pages(backfill_dir: Path) -> list[db.Row]:
    """Union of all page*.json entries, newest first; duplicates must agree."""
    by_guid: dict[str, db.Row] = {}
    for path in sorted(backfill_dir.glob("page*.json")):
        for entry in json.loads(path.read_text(encoding="utf-8"))["entries"]:
            guid = entry["guid"]
            if guid in by_guid and by_guid[guid] != entry:
                raise ValueError(f"{path.name}: conflicting duplicate for {guid}")
            by_guid[guid] = entry
    return sorted(by_guid.values(), key=lambda e: viewing_id(e["guid"]), reverse=True)
