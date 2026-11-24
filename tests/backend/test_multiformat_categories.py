"""Explorer format categories group competitions the way cricket fans expect."""

import pytest

from backend.app.multiformat.categories import category_for


@pytest.mark.parametrize(
    ("stored_format", "competition", "expected"),
    [
        ("T20 domestic", "Indian Premier League", "T20 leagues"),
        ("T20 domestic", "Women's Big Bash League", "T20 leagues"),
        ("The Hundred", "The Hundred Men's Competition", "The Hundred"),
        ("T20 domestic", "Some New Premier League", "T20 leagues"),
        ("T20 domestic", "Syed Mushtaq Ali Trophy", "T20 domestic"),
        ("T20 domestic", "CSA T20 Challenge", "T20 domestic"),
        ("T20 domestic", "Charlotte Edwards Cup", "T20 domestic"),
        ("T20 domestic", "Pakistan in England Tour Matches 2019", None),
        ("T20 domestic", "Sri Lanka Development XI in England Tour Matches 2022", None),
        ("T20 (other international)", "ICC World Twenty20 Qualifier", "T20 other international"),
        ("T20I", "ICC Men's T20 World Cup", "T20I"),
        ("List A domestic", "One-Day Cup (England)", "List A"),
        ("List A (other international)", "CWC Challenge League", "List A"),
        ("First-class domestic", "County Championship", "First-class"),
        ("First-class domestic", "PM's XI v Pakistan - Men", "First-class"),
        ("Multi-day (other international)", "ICC Intercontinental Cup", "First-class"),
        ("ODI", "ICC Cricket World Cup", "ODI"),
        ("Test", None, "Test"),
    ],
)
def test_category_for(stored_format, competition, expected) -> None:
    assert category_for(stored_format, competition) == expected
