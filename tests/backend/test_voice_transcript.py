from backend.app.multiformat.transcript import TranscriptCatalog


def test_suggests_player_competition_and_metric_spellings_without_rewriting():
    catalog = TranscriptCatalog(
        ["Rohit Sharma", "Raoul Sharma", "Mitchell Starc"], ["Big Bash League"]
    )
    draft = "Rose Sharma's strike right in the Big Bash Leegue with at least 20 balls"
    suggestions = dict(catalog.suggestions(draft))
    assert set(suggestions["Rose Sharma"]) == {"Rohit Sharma", "Raoul Sharma"}
    assert "strike rate" in suggestions["strike right"]
    assert suggestions["Big Bash Leegue"] == ["Big Bash League"]
    assert not any("at least" in phrase or "20" in phrase for phrase in suggestions)


def test_keeps_exact_names_and_competitions_even_with_similar_catalog_entries():
    catalog = TranscriptCatalog(
        ["Mitchell Stark", "Mitchell Starc", "Rohit Sharma"],
        ["Indian Premier League", "Women's Premier League"],
    )
    assert catalog.suggestions(
        "Compare Mitchell Stark and Mitchell Starc in the IPL and WPL, minimum 20 balls."
    ) == []


def test_uses_competition_to_suggest_a_name_when_only_the_first_name_matches():
    def players_in_competitions(names, competitions):
        assert competitions == {"Indian Premier League"}
        return names & {"Dale Steyn", "Kagiso Rabada", "Rohit Sharma", "Rohit Singh"}

    catalog = TranscriptCatalog(
        ["Dale Steyn", "Dale Richards", "Kagiso Rabada", "Rohit Sharma", "Rohit Singh"],
        ["Indian Premier League"],
        players_in_competitions,
    )
    assert catalog.suggestions("Dale’s chain starts in IPL.") == [
        ("Dale’s chain", ["Dale Steyn's"]),
        ("starts", ["stats"]),
    ]
    assert catalog.suggestions("Kagiso Robot's economy in IPL.") == [
        ("Kagiso Robot's", ["Kagiso Rabada's"])
    ]
    assert catalog.suggestions("Dale Richards's stats in IPL.") == []
    assert catalog.suggestions("Rohit Murdoch's stats in IPL.") == []
    assert catalog.suggestions("Dale's chain starts tomorrow.") == []
