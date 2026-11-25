from __future__ import annotations

import re
from collections import defaultdict

from backend.app.domain.venues import matching_venues, resolve_venue


VENUE_ALIASES = {
    "wankhede": "Wankhede Stadium, Mumbai",
    "lord's": "Lord's, London",
    "lord’s": "Lord's, London",
    "lords": "Lord's, London",
    "mcg": "Melbourne Cricket Ground",
    "melbourne cricket ground": "Melbourne Cricket Ground",
    "the oval": "Kennington Oval, London",
    "kennington oval": "Kennington Oval, London",
}
_QUALIFIED_GROUND = re.compile(
    r"\b(?:at|in)\s+([^,?.!]+?)(?=\s+(?:at|in|since|from|between|during|against|with)\b|[?.!,]|$)"
)


def venue_alias_matches(message: str, available_venues: list[str] | tuple[str, ...]) -> list[str]:
    matches = matching_venues(message, available_venues)
    if matches:
        return matches
    lowered = message.lower()
    available_ids = {resolve_venue(name).id for name in available_venues}
    for alias, canonical in VENUE_ALIASES.items():
        if alias in lowered and (not available_ids or resolve_venue(canonical).id in available_ids):
            return [canonical]
    return []


def unique_short_ground_matches(message: str, available_venues: tuple[str, ...]) -> list[str]:
    # A ground can be stored as "ground, city" even when its short name is
    # absent from the nickname registry. Accept only a whole, unique name.
    lowered = message.casefold()
    mentions = {lowered.strip(" ?.!"), *_QUALIFIED_GROUND.findall(lowered)}
    by_short_name = defaultdict(dict)
    for name in available_venues:
        ground, city_separator, _ = name.rpartition(", ")
        if city_separator and len(ground.split()) >= 2 and ground.casefold() in mentions:
            venue = resolve_venue(name)
            by_short_name[ground.casefold()][venue.id] = venue.display_name
    return [next(iter(names.values())) for names in by_short_name.values() if len(names) == 1]


def same_venue_family(venues: list[str]) -> bool:
    return len({resolve_venue(venue).id for venue in venues}) == 1
