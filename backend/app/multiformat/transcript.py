"""Suggest catalog spellings for a voice draft without changing the question."""

import re
from collections import defaultdict
from difflib import SequenceMatcher

from backend.app.multiformat.understanding import COMPETITIONS, STOP
from backend.app.services.metric_catalog import CATALOG

_TOKEN = re.compile(r"([^\W_]+(?:['’](?!s\b)[^\W_]+)*)(?:['’]s\b)?", re.I)
_PLAYER_STOP = STOP | {"least", "exactly", "fewer"}
_METRIC_TERMS = (
    "strike rate", "batting average", "bowling average", "bowling economy",
    "economy rate", "dot ball percentage", "boundary percentage", "runs",
    "wickets", "balls faced", "balls bowled", "fours", "sixes", "powerplay",
    "death overs", "stats",
)
def _tokens(text):
    return tuple(match[1].casefold().replace("’", "'") for match in _TOKEN.finditer(text))


class TranscriptCatalog:
    def __init__(self, players, competitions, players_in_competitions=None):
        self.exact = set()
        self.lengths = set()
        self.by_anchor = defaultdict(dict)
        self.players_in_competitions = players_in_competitions
        self.competition_names = {phrase: name for name in competitions if (phrase := _tokens(name))}
        for _, label, name in COMPETITIONS:
            if name in competitions:
                self.competition_names[_tokens(label)] = name
        for kind, labels in (
            ("player", players),
            ("competition", (*competitions, *(label for _, label, _ in COMPETITIONS))),
            ("metric", (*_METRIC_TERMS, *(metric.label for metric in CATALOG.values()))),
        ):
            for label in labels:
                phrase = _tokens(label)
                if not phrase:
                    continue
                self.exact.add(phrase)
                self.lengths.add(len(phrase))
                if len(phrase) < 2:
                    continue
                for index, token in enumerate(phrase):
                    if kind != "player" or len(token) >= 4:
                        key = (len(phrase), index, token)
                        self.by_anchor[key].setdefault(phrase, (label, kind))

    def suggestions(self, transcript):
        matches = list(_TOKEN.finditer(transcript))
        tokens = _tokens(transcript)
        protected = set()
        # Longer exact names take precedence over overlapping spelling guesses.
        for size in sorted(self.lengths, reverse=True):
            for start in range(len(tokens) - size + 1):
                if tokens[start:start + size] in self.exact:
                    # A known surname alone can still anchor a longer suggestion.
                    if size > 1:
                        protected.update(range(start, start + size))

        suggestions = []
        for size in sorted(self.lengths - {1}, reverse=True):
            for start in range(len(tokens) - size + 1):
                span = range(start, start + size)
                if protected.intersection(span):
                    continue
                phrase = tokens[start:start + size]
                candidates = {}
                for index, token in enumerate(phrase):
                    for candidate, entry in self.by_anchor.get((size, index, token), {}).items():
                        candidates[candidate] = entry
                ranked = []
                for candidate, (label, kind) in candidates.items():
                    differences = [(a, b) for a, b in zip(phrase, candidate) if a != b]
                    if len(differences) != 1:
                        continue
                    heard, expected = differences[0]
                    if any(char.isdigit() for char in heard + expected) or heard in {
                        "least", "most", "more", "less", "fewer", "minimum", "maximum", "exactly",
                    }:
                        continue
                    if kind == "player" and (heard in _PLAYER_STOP or min(len(heard), len(expected)) < 3):
                        continue
                    score = SequenceMatcher(None, heard, expected).ratio()
                    minimum = 0.42 if kind != "competition" and heard[0] == expected[0] else 0.70
                    if score >= minimum:
                        ranked.append((score, label))
                if ranked:
                    ranked.sort(key=lambda item: (-item[0], item[1].casefold()))
                    original = transcript[matches[start].start():matches[start + size - 1].end(1)]
                    options = [label for score, label in ranked[:3] if score >= ranked[0][0] - 0.16]
                    suggestions.append((start, original, options))
                    protected.update(span)
        if self.players_in_competitions:
            self._suggest_scoped_names(transcript, tokens, matches, protected, suggestions)
        return [(original, options) for _, original, options in sorted(suggestions)]

    def _suggest_scoped_names(self, transcript, tokens, matches, protected, suggestions):
        competitions = set()
        position = 0
        competition_lengths = sorted({len(phrase) for phrase in self.competition_names}, reverse=True)
        while position < len(tokens):
            for size in competition_lengths:
                name = self.competition_names.get(tokens[position:position + size])
                if name:
                    competitions.add(name)
                    position += size
                    break
            else:
                position += 1
        if not competitions:
            return
        for start, (first, surname) in enumerate(zip(tokens, tokens[1:])):
            if (
                start in protected or start + 1 in protected
                or first in _PLAYER_STOP or surname in _PLAYER_STOP
                or not surname.isalpha() or len(surname) < 3
            ):
                continue
            candidates = {
                label for label, kind in self.by_anchor.get((2, 0, first), {}).values()
                if kind == "player"
            }
            if not candidates:
                continue
            scoped = self.players_in_competitions(candidates, competitions)
            if len(scoped) != 1:
                continue
            name = next(iter(scoped))
            possessive = any(match.end() != match.end(1) for match in matches[start:start + 2])
            original = transcript[matches[start].start():matches[start + 1].end()]
            suggestions.append((start, original, [name + ("'s" if possessive else "")]))
            protected.update((start, start + 1))

            # A misplaced possessive can damage the metric immediately after
            # the name, too. Consider only a near match before a scope phrase.
            metric_position = start + 2
            if (
                metric_position in protected
                or metric_position + 1 >= len(tokens)
                or tokens[metric_position + 1] not in {"in", "for"}
                or (tokens[metric_position],) in self.exact
            ):
                continue
            metric = tokens[metric_position]
            options = [
                term for term in _METRIC_TERMS
                if term.isalpha() and SequenceMatcher(None, metric, term).ratio() >= 0.88
            ]
            if len(options) == 1:
                suggestions.append((metric_position, matches[metric_position][0], options))
                protected.add(metric_position)
