"""Parse review pages saved from the browser, for the one-off backfill.

The RSS feed only reaches back ~50 entries, so older reviews come from
pages saved by hand (letterboxd.com/<user>/reviews/page/N/ -> exports/pageN.html)
with every spoiler and every '…more' link expanded first.

Parsed entries have the same shape as feed entries, minus pub_date and
tmdb_movie_id (not on the page), plus like_count and comment_count.
"""

import logging
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup, Tag

from letterboxd_rss.utils import html_to_text

logger = logging.getLogger(__name__)

type Row = dict[str, Any]


def parse_page(path: Path, skip_guids: set[str]) -> tuple[list[Row], int]:
    """Parse every review on a saved page. Returns (entries, error_count).

    Reviews whose guid is in `skip_guids` are left out. A review that
    cannot be parsed is logged and counted, so one bad review does not
    hide problems in the others.
    """
    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    entries: list[Row] = []
    errors = 0
    for article in soup.select("article.production-viewing[data-object-id]"):
        guid = _guid(article)
        if guid in skip_guids:
            logger.info("Skipping %s (already archived)", guid)
            continue
        try:
            entries.append(_parse_review(article, guid))
        except ValueError as exc:
            logger.error("%s: %s", path.name, exc)
            errors += 1
    return entries, errors


def _parse_review(article: Tag, guid: str) -> Row:
    """Turn one review <article> into an `entries` row."""
    name_link = _require(article, "h2.primaryname a", guid, "film title")
    film_title = name_link.get_text(strip=True)
    year_link = article.select_one("span.releasedate a")
    film_year = int(year_link.get_text(strip=True)) if year_link else None

    rating_icon = article.select_one("svg.glyph.-rating")
    stars = str(rating_icon["aria-label"]) if rating_icon else None
    title = f"{film_title}, {film_year}" + (f" - {stars}" if stars else "")

    context = _require(article, "a.context", guid, "watched/rewatched context")
    watched_date, pub_date = _dates(article)
    review_html = _review_html(article, guid)

    like_count = article.select_one("p.like-link-target[data-count]")
    comment_count = article.select_one('a.metadata[href*="#comments"] span.label')

    return {
        "guid": guid,
        "type": str(article["data-object-name"]),  # "review"
        "title": title,
        "film_title": film_title,
        "film_year": film_year,
        "tmdb_movie_id": None,
        "member_rating": _stars_to_rating(stars) if stars else None,
        "member_like": article.select_one("svg.inline-liked") is not None,
        "rewatch": context.get_text(strip=True) == "Rewatched",
        "watched_date": watched_date,
        "pub_date": pub_date,
        "link": str(name_link["href"]),
        "poster_url": _poster_url(article),
        "review_html": review_html,
        "review_text": html_to_text(review_html),
        "like_count": int(str(like_count["data-count"])) if like_count else 0,
        "comment_count": int(comment_count.get_text(strip=True))
        if comment_count
        else 0,
    }


def _guid(article: Tag) -> str:
    """Feed-style guid: 'viewing:1281708855' -> 'letterboxd-review-1281708855'."""
    object_id = str(article["data-object-id"]).removeprefix("viewing:")
    return f"letterboxd-{article['data-object-name']}-{object_id}"


def _dates(article: Tag) -> tuple[str | None, str | None]:
    """Return (watched_date, pub_date); a review has one or the other.

    Diary reviews show a watched date ('2024-05-03'). Reviews without a
    diary date ("Added") show a full timestamp ('2024-05-03T12:39:08.072Z'),
    which is their publication time.
    """
    time = article.select_one("time.timestamp")
    raw = str(time["datetime"]) if time else None
    if raw and "T" in raw:
        return None, raw.replace("Z", "+00:00")
    return raw, None


def _review_html(article: Tag, guid: str) -> str:
    """The review body as HTML. Fails if it is empty or truncated.

    A hidden, unrevealed spoiler is fine: the full text is in the page
    either way. A 'collapsed-text' wrapper is not: the page was saved
    with '…more' still folded, so only part of the text is there.
    """
    spoiler = article.select_one("p.js-spoiler-container a[data-js-trigger]")
    if spoiler is not None and not spoiler.has_attr("hidden"):
        logger.warning("%s: spoiler not revealed, using hidden body text", guid)

    body = article.select_one("div.js-review-body")
    if body is None or not body.get_text(strip=True):
        raise ValueError(f"{guid}: review body is missing or empty")
    if body.select_one("div.collapsed-text") is not None:
        raise ValueError(
            f"{guid}: body truncated in export — expand '…more' and re-save the page"
        )
    return body.decode_contents().strip()


def _poster_url(article: Tag) -> str | None:
    """First URL of the poster's srcset, if the page has a poster."""
    image = article.select_one("div.film-poster img")
    if image is None or not image.has_attr("srcset"):
        return None
    return str(image["srcset"]).split()[0]


def _stars_to_rating(stars: str) -> float:
    """'★★★½' -> 3.5"""
    return stars.count("★") + (0.5 if "½" in stars else 0.0)


def _require(article: Tag, selector: str, guid: str, what: str) -> Tag:
    """select_one that fails with a readable message instead of returning None."""
    element = article.select_one(selector)
    if element is None:
        raise ValueError(f"{guid}: {what} not found")
    return element
