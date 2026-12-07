"""Download and parse a Letterboxd RSS feed.

The feed mixes two kinds of items, told apart by their guid prefix:

- diary entries: 'letterboxd-review-<id>' (with review text) and
  'letterboxd-watch-<id>' (logged without a review);
- lists: 'letterboxd-list-<id>', whose description holds the films as links.

Parsing returns plain dicts whose keys are the database columns.
"""

import html
import logging
import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Any

import requests

from letterboxd_rss.utils import html_to_text

logger = logging.getLogger(__name__)

NAMESPACES = {
    "letterboxd": "https://letterboxd.com",
    "tmdb": "https://themoviedb.org",
    "dc": "http://purl.org/dc/elements/1.1/",
}

type Row = dict[str, Any]
type Film = tuple[str, str]  # (film_title, film_url)


def fetch(url: str) -> str:
    """Download the feed and return its XML text."""
    response = requests.get(
        url, headers={"User-Agent": "letterboxd-rss-archiver/1.0"}, timeout=30
    )
    response.raise_for_status()
    return response.text


def parse(xml_text: str) -> tuple[list[Row], list[tuple[Row, list[Film]]]]:
    """Split the feed into diary entries and lists (each with its films)."""
    channel = ET.fromstring(xml_text).find("channel")
    if channel is None:
        raise ValueError("Feed has no <channel> element")

    entries: list[Row] = []
    lists: list[tuple[Row, list[Film]]] = []
    for item in channel.iter("item"):
        guid = _text(item, "guid") or ""
        if guid.startswith("letterboxd-list-"):
            lists.append(_parse_list(item))
        elif guid.startswith(("letterboxd-review-", "letterboxd-watch-")):
            entries.append(_parse_entry(item, guid))
        else:
            logger.warning("Skipping item with unknown guid: %s", guid)
    return entries, lists


def _parse_entry(item: ET.Element, guid: str) -> Row:
    """Turn a diary item into an `entries` row."""
    entry_type = "review" if guid.startswith("letterboxd-review-") else "watch"
    rating = _text(item, "letterboxd:memberRating")
    year = _text(item, "letterboxd:filmYear")
    tmdb_id = _text(item, "tmdb:movieId")
    poster_url, review_html = _split_description(_text(item, "description"))
    if entry_type == "watch":  # auto-generated "Watched on ..." text, not a review
        review_html = None
    return {
        "guid": guid,
        "type": entry_type,
        "title": _text(item, "title") or "",
        "film_title": _text(item, "letterboxd:filmTitle") or "",
        "film_year": int(year) if year else None,
        "tmdb_movie_id": int(tmdb_id) if tmdb_id else None,
        "member_rating": float(rating) if rating else None,
        "member_like": _text(item, "letterboxd:memberLike") == "Yes",
        "rewatch": _text(item, "letterboxd:rewatch") == "Yes",
        "watched_date": _text(item, "letterboxd:watchedDate"),
        "pub_date": _pub_date(item),
        "link": _text(item, "link") or "",
        "poster_url": poster_url,
        "review_html": review_html,
        "review_text": html_to_text(review_html) if review_html else None,
    }


def _parse_list(item: ET.Element) -> tuple[Row, list[Film]]:
    """Turn a list item into a `lists` row plus its films in list order."""
    description = _text(item, "description") or ""
    films = [
        (html.unescape(match.group(2)).strip(), match.group(1))
        for match in re.finditer(r'<a href="([^"]+)">\s*([^<]+?)\s*</a>', description)
    ]
    row = {
        "guid": _text(item, "guid") or "",
        "title": _text(item, "title") or "",
        "link": _text(item, "link") or "",
        "description_html": description.strip() or None,
        "pub_date": _pub_date(item),
    }
    return row, films


def _text(item: ET.Element, tag: str) -> str | None:
    """Stripped text of a child tag, or None if the tag is absent or empty."""
    element = item.find(tag, NAMESPACES)
    if element is None or not element.text:
        return None
    return element.text.strip()


def _pub_date(item: ET.Element) -> str:
    """The item's RFC 822 pubDate as an ISO string."""
    return parsedate_to_datetime(_text(item, "pubDate") or "").isoformat()


def _split_description(description: str | None) -> tuple[str | None, str | None]:
    """Split an entry description into (poster_url, review_html).

    The feed puts the poster as a leading '<p><img src=...></p>' in front
    of the review body.
    """
    if not description:
        return None, None
    poster_url = None
    match = re.search(r'<p><img src="([^"]+)"\s*/?\s*></p>', description)
    if match:
        poster_url = match.group(1)
        description = description.replace(match.group(0), "", 1)
    return poster_url, description.strip() or None
