"""A plain-text summary of the archive."""

from collections import Counter

from letterboxd_rss.db import Row


def report(entries: list[Row], lists: list[Row], list_films: list[Row]) -> str:
    """Summarise diary entries, ratings, release years and lists."""
    lines: list[str] = []
    add = lines.append

    reviews = [e for e in entries if e["type"] == "review"]
    watched_dates = sorted(e["watched_date"] for e in entries if e["watched_date"])
    ratings = [e["member_rating"] for e in entries if e["member_rating"] is not None]

    add("=== Diary entries ===")
    add(f"Total:        {len(entries)}")
    add(f"  reviews:    {len(reviews)}")
    add(f"  watches:    {len(entries) - len(reviews)} (logged without review)")
    add(f"Rewatches:    {sum(e['rewatch'] for e in entries)}")
    add(f"Likes:        {sum(e['member_like'] for e in entries)}")
    if watched_dates:
        add(f"Oldest watch: {watched_dates[0]}")
        add(f"Newest watch: {watched_dates[-1]}")

    liked = sorted(
        (e for e in entries if e["member_like"]),
        key=lambda e: (e["member_rating"] or 0, e["watched_date"] or ""),
        reverse=True,
    )
    if liked:
        add(f"\n=== Liked films (top {min(len(liked), 10)} of {len(liked)}) ===")
        for e in liked[:10]:
            label = _stars(e["member_rating"]) if e["member_rating"] else "unrated"
            add(
                f"  {label:<6} {e['film_title']} ({e['film_year']}),"
                f" watched {e['watched_date']}"
            )

    if ratings:
        add("\n=== Ratings ===")
        add(f"Rated:        {len(ratings)} of {len(entries)}")
        add(f"Average:      {sum(ratings) / len(ratings):.2f}")
        histogram = Counter(ratings)
        for rating in sorted(histogram, reverse=True):
            count = histogram[rating]
            add(f"  {_stars(rating):<6} {rating:>3.1f}  {'#' * count} {count}")

    film_years = Counter(e["film_year"] for e in entries if e["film_year"])
    if film_years:
        add("\n=== Films by release year (top 10) ===")
        for year, count in film_years.most_common(10):
            add(f"  {year}: {count}")

    films_per_list = Counter(f["list_guid"] for f in list_films)
    add("\n=== Lists ===")
    add(f"Total:        {len(lists)} ({len(list_films)} films across all lists)")
    for film_list in sorted(lists, key=lambda x: x["pub_date"], reverse=True):
        add(
            f"  {film_list['title']} ({films_per_list[film_list['guid']]} films,"
            f" updated {film_list['pub_date'][:10]})"
        )

    return "\n".join(lines)


def _stars(rating: float) -> str:
    """3.5 -> '★★★½'"""
    return "★" * int(rating) + ("½" if rating % 1 else "")
