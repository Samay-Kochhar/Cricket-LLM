"""Explorer format categories: how a cricket fan expects competitions grouped.

The records file stores Cricsheet's own labels, which group by who played
(country sides or clubs), not by kind of cricket. That put IPL next to the Syed
Mushtaq Ali Trophy and a Pakistan tour warm-up, split The Hundred off on its
own, and gave associate qualifiers separate "other international" buckets.

Each explorer category below lists the stored formats it reads, and
``category_for`` decides which category a single competition belongs to:

- T20I holds only official T20Is. Country-v-country T20s without T20I status
  (before 2019 both teams needed it) have their own category.
- T20 franchise leagues hold IPL, BBL, PSL, SA20 and the women's leagues;
  T20 domestic holds state/county/provincial competitions; The Hundred, a
  100-ball game, stays on its own.
- List A and First-class hold domestic, associate-international and tour games
  of that status together, but not ODIs or Tests.
- T20 tour warm-ups are neither a league nor a domestic competition, so the
  explorer leaves them out (the chat still counts them).
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    formats: tuple[str, ...]
    # True when the category shares a stored format with another category, so
    # reading it must also be limited to its own competitions.
    by_competition: bool = False
    # Example competitions per gender for the menu, so the women's menu never
    # names men's competitions such as the IPL.
    examples: tuple[tuple[str, str], ...] = ()

    def menu_label(self, gender: str) -> str:
        example = dict(self.examples).get(gender)
        return f"{self.label} ({example})" if example else self.label


CATEGORIES: tuple[Category, ...] = (
    Category("ODI", "ODI", ("ODI",)),
    Category("Test", "Test", ("Test",)),
    Category("T20I", "T20I", ("T20I",)),
    Category("T20 other international", "Other international T20s (not official T20Is)", ("T20 (other international)",)),
    Category("T20 leagues", "T20 leagues", ("T20 domestic",), True,
             (("male", "IPL, BBL, PSL, …"), ("female", "WPL, WBBL, …"))),
    Category("T20 domestic", "T20 domestic", ("T20 domestic",), True,
             (("male", "Syed Mushtaq Ali, T20 Blast, …"), ("female", "Women's T20 Blast, Super Smash, …"))),
    Category("The Hundred", "The Hundred", ("The Hundred",)),
    Category("List A", "List A one-day", ("List A domestic", "List A (other international)")),
    Category("First-class", "First-class", ("First-class domestic", "Multi-day (other international)")),
)
BY_KEY = {c.key: c for c in CATEGORIES}

# Franchise and invitational leagues, plus a name pattern so a new league in a
# later refresh lands in the right place without editing this list.
FRANCHISE_LEAGUES = frozenset(
    {
        "Indian Premier League",
        "Big Bash League",
        "Pakistan Super League",
        "Caribbean Premier League",
        "Bangladesh Premier League",
        "Lanka Premier League",
        "SA20",
        "International League T20",
        "Major League Cricket",
        "Nepal Premier League",
        "Mzansi Super League",
        "European T20 Premier League",
        "Global Super League",
        "Tamil Nadu Premier League",
        "Women's Big Bash League",
        "Women's Premier League",
        "Women's Caribbean Premier League",
        "Women's Cricket Super League",
        "Women's T20 Challenge",
        "FairBreak Invitational Tournament",
    }
)
_LEAGUE_PATTERN = re.compile(r"premier league|super league|big bash|league t20|\bsa20\b", re.I)
_TOUR_PATTERN = re.compile(r"\btour\b|\bXI\b|\bv\b", re.I)


def is_tour_match(competition: str | None) -> bool:
    return bool(competition and _TOUR_PATTERN.search(competition))


def is_franchise_league(competition: str | None) -> bool:
    return bool(competition) and (competition in FRANCHISE_LEAGUES or bool(_LEAGUE_PATTERN.search(competition)))


def category_for(stored_format: str, competition: str | None) -> str | None:
    """The explorer category for one competition, or None when it is left out."""
    if stored_format == "T20 domestic":
        if is_tour_match(competition):
            return None
        return "T20 leagues" if is_franchise_league(competition) else "T20 domestic"
    for category in CATEGORIES:
        if stored_format in category.formats:
            return category.key
    return stored_format  # a stored format added later still shows on its own


def category(key: str) -> Category:
    return BY_KEY.get(key) or Category(key, key, (key,))


T20_COMPETITIONS_COLUMN = (
    "list(DISTINCT d.competition) FILTER (WHERE d.format = 'T20 domestic')"
    " AS t20_competitions"
)


def label_t20_formats(rows):
    """Use the explorer's T20 categories for the competitions in each result."""
    for row in rows:
        competitions = row.pop("t20_competitions", None)
        formats = row.get("format", "").split(" + ")
        if competitions and "T20 domestic" in formats:
            categories = {
                category_for("T20 domestic", competition) or "Other T20s"
                for competition in competitions
            }
            row["format"] = " + ".join(sorted((set(formats) - {"T20 domestic"}) | categories))
    return rows
