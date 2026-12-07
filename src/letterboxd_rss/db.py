"""The SQLite archive: schema, upserts and reads.

Rows are plain dicts keyed by column name. Nothing is ever deleted except
a list's films, which are replaced as a whole when the list changes.

Entries come from two sources: the RSS feed and the one-off HTML backfill.
Backfilled entries have no pub_date or tmdb_movie_id (absent from the
pages), but carry like_count and comment_count (absent from the feed).
"""

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

type Row = dict[str, Any]

SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    guid VARCHAR NOT NULL,
    type VARCHAR NOT NULL,          -- 'review' | 'watch'
    title VARCHAR NOT NULL,
    film_title VARCHAR NOT NULL,
    film_year INTEGER,
    tmdb_movie_id INTEGER,
    member_rating FLOAT,            -- 0.5 to 5.0
    member_like BOOLEAN NOT NULL,
    rewatch BOOLEAN NOT NULL,
    watched_date VARCHAR,
    pub_date VARCHAR,
    link VARCHAR NOT NULL,
    poster_url VARCHAR,
    review_html VARCHAR,
    review_text VARCHAR,
    like_count INTEGER,
    comment_count INTEGER,
    first_seen_at VARCHAR NOT NULL,
    updated_at VARCHAR NOT NULL,
    PRIMARY KEY (guid)
);
CREATE TABLE IF NOT EXISTS lists (
    guid VARCHAR NOT NULL,
    title VARCHAR NOT NULL,
    link VARCHAR NOT NULL,
    description_html VARCHAR,
    pub_date VARCHAR NOT NULL,
    first_seen_at VARCHAR NOT NULL,
    updated_at VARCHAR NOT NULL,
    PRIMARY KEY (guid)
);
CREATE TABLE IF NOT EXISTS list_films (
    list_guid VARCHAR NOT NULL,
    position INTEGER NOT NULL,
    film_title VARCHAR NOT NULL,
    film_url VARCHAR NOT NULL,
    PRIMARY KEY (list_guid, position),
    FOREIGN KEY (list_guid) REFERENCES lists (guid)
);
"""

BOOLEAN_COLUMNS = ("member_like", "rewatch")


@contextmanager
def connect(path: Path) -> Generator[sqlite3.Connection]:
    """Open the database, create missing tables, commit on success."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def upsert(
    conn: sqlite3.Connection,
    table: Literal["entries", "lists"],
    row: Row,
    now: str,
) -> bool:
    """Insert a row, or update the columns that differ. True if anything changed.

    Only the columns present in `row` are compared and written, so a feed
    update never erases the backfill-only columns of an existing entry.
    """
    existing = conn.execute(
        f"SELECT * FROM {table} WHERE guid = ?", (row["guid"],)
    ).fetchone()

    if existing is None:
        row = row | {"first_seen_at": now, "updated_at": now}
        columns = ", ".join(row)
        placeholders = ", ".join("?" * len(row))
        conn.execute(
            f"INSERT INTO {table} ({columns}) VALUES ({placeholders})",
            list(row.values()),
        )
        return True

    changes = {key: value for key, value in row.items() if existing[key] != value}
    if not changes:
        return False
    changes["updated_at"] = now
    assignments = ", ".join(f"{key} = ?" for key in changes)
    conn.execute(
        f"UPDATE {table} SET {assignments} WHERE guid = ?",
        [*changes.values(), row["guid"]],
    )
    return True


def replace_list_films(
    conn: sqlite3.Connection, list_guid: str, films: list[tuple[str, str]]
) -> bool:
    """Store a list's films, in order, if they differ. True if anything changed."""
    current = [
        (row["film_title"], row["film_url"]) for row in list_films(conn, list_guid)
    ]
    if current == films:
        return False
    conn.execute("DELETE FROM list_films WHERE list_guid = ?", (list_guid,))
    conn.executemany(
        "INSERT INTO list_films (list_guid, position, film_title, film_url)"
        " VALUES (?, ?, ?, ?)",
        [
            (list_guid, position, title, url)
            for position, (title, url) in enumerate(films, start=1)
        ],
    )
    return True


def entries(conn: sqlite3.Connection) -> list[Row]:
    """All diary entries, booleans as bool."""
    rows = [dict(row) for row in conn.execute("SELECT * FROM entries")]
    for row in rows:
        for column in BOOLEAN_COLUMNS:
            row[column] = bool(row[column])
    return rows


def lists(conn: sqlite3.Connection) -> list[Row]:
    """All lists, without their films."""
    return [dict(row) for row in conn.execute("SELECT * FROM lists")]


def list_films(conn: sqlite3.Connection, list_guid: str | None = None) -> list[Row]:
    """Films of one list in list order, or of all lists when no guid is given."""
    if list_guid is None:
        query = conn.execute("SELECT * FROM list_films ORDER BY list_guid, position")
    else:
        query = conn.execute(
            "SELECT * FROM list_films WHERE list_guid = ? ORDER BY position",
            (list_guid,),
        )
    return [dict(row) for row in query]
