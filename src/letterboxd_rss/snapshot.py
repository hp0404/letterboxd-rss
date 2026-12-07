"""The JSON snapshot: the whole archive as one diff-friendly file."""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from letterboxd_rss import db
from letterboxd_rss.utils import viewing_id


def build(conn: sqlite3.Connection, user: str, feed_url: str) -> dict[str, Any]:
    """Collect entries and lists (with films inline), newest first."""
    entries = sorted(db.entries(conn), key=_entry_order, reverse=True)
    lists = sorted(db.lists(conn), key=_list_order, reverse=True)
    return {
        "user": user,
        "feed_url": feed_url,
        "entries": entries,
        "lists": [
            film_list
            | {
                "films": [
                    {
                        "position": film["position"],
                        "title": film["film_title"],
                        "url": film["film_url"],
                    }
                    for film in db.list_films(conn, film_list["guid"])
                ]
            }
            for film_list in lists
        ],
    }


def write(path: Path, payload: dict[str, Any]) -> None:
    """Write pretty-printed JSON, so that git diffs stay readable."""
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _entry_order(entry: db.Row) -> tuple[datetime, int]:
    """Sort by pub_date, falling back to watched_date, then by viewing id.

    Backfilled entries have no pub_date; their watched_date puts them
    after all feed entries.
    """
    raw = entry["pub_date"] or entry["watched_date"]
    moment = datetime.fromisoformat(raw) if raw else datetime.min
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment, viewing_id(entry["guid"])


def _list_order(film_list: db.Row) -> tuple[datetime, str]:
    """Lists always have a pub_date."""
    return datetime.fromisoformat(film_list["pub_date"]), film_list["guid"]
