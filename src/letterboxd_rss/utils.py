"""Small helpers shared by the feed parser, the page parser and the snapshot."""

import html
import re
from datetime import UTC, datetime


def now_iso() -> str:
    """Current UTC time as an ISO string, e.g. '2026-12-07T04:17:00+00:00'."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def html_to_text(fragment: str) -> str:
    """Convert an HTML fragment to readable plain text."""
    text = re.sub(r"<br\s*/?>", "\n", fragment)
    text = re.sub(r"</p>\s*<p>", "\n\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


def viewing_id(guid: str) -> int:
    """Numeric id at the end of a guid: 'letterboxd-review-1281708855' -> 1281708855.

    Letterboxd assigns these ids in increasing order, so they break ties
    between entries logged on the same day.
    """
    return int(guid.rsplit("-", 1)[1])


def user_from_feed_url(feed_url: str) -> str:
    """'https://letterboxd.com/<user>/rss/' -> '<user>'."""
    return feed_url.rstrip("/").split("/")[-2]
