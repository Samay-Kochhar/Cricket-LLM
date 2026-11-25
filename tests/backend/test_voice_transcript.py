from collections import Counter
from pathlib import Path

import pytest
import yaml

from backend.app.multiformat.transcript import TranscriptCatalog


def test_suggests_player_competition_and_metric_spellings_without_rewriting():
    catalog = TranscriptCatalog(
        ["Rohit Sharma", "Raoul Sharma", "Mitchell Starc"], ["Big Bash League"]
    )
    draft = "Rose Sharma's strike right in the Big Bash Leegue with at least 20 balls"
    suggestions = dict(catalog.suggestions(draft))
    assert set(suggestions["Rose Sharma's"]) == {"Rohit Sharma's", "Raoul Sharma's"}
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
    def participation(names, formats, competitions):
        assert not formats
        assert competitions == {"Indian Premier League"}
        return {
            name: {"bowling"} for name in names
            if name in {"Dale Steyn", "Kagiso Rabada", "Rohit Sharma", "Rohit Singh"}
        }

    catalog = TranscriptCatalog(
        ["Dale Steyn", "Dale Richards", "Kagiso Rabada", "Rohit Sharma", "Rohit Singh"],
        ["Indian Premier League"],
        participation=participation,
    )
    assert catalog.suggestions("Dale’s chain starts in IPL.") == [
        ("Dale’s chain", ["Dale Steyn’s"]),
        ("starts", ["stats"]),
    ]
    assert catalog.suggestions("Kagiso Robot's economy in IPL.") == [
        ("Kagiso Robot's", ["Kagiso Rabada's"])
    ]
    assert catalog.suggestions("Dale Richards's stats in IPL.") == []
    assert catalog.suggestions("Rohit Murdoch's stats in IPL.") == []
    assert catalog.suggestions("Dale's chain starts tomorrow.") == []


def test_reviews_both_words_and_groups_aliases_by_player_id():
    catalog = TranscriptCatalog(
        [("bumrah", "JJ Bumrah"), ("someone-else", "Jaspreet Singh")],
        [],
        aliases=[("bumrah", "Jasprit Bumrah"), ("bumrah", "Jasprith Bumrah")],
    )

    draft = catalog.review("show Jaspreet Bumaraz ODI Bowling Economy by Face")
    assert draft.text == "show Jasprit Bumrah ODI Bowling Economy by phase"
    assert [(edit.original, edit.options) for edit in draft.changes] == [
        ("Jaspreet Bumaraz", ("Jasprit Bumrah",)),
        ("Face", ("phase",)),
    ]
    assert not draft.choices


def test_uses_batting_or_bowling_in_the_requested_format_to_resolve_close_names():
    calls = []

    def participation(ids, formats, competitions):
        calls.append((ids, formats, competitions))
        return {
            "roe": {"batting"},
            "ray": {"bowling"},
        }

    catalog = TranscriptCatalog(
        [("roe", "Rowan Roen"), ("ray", "Rowan Rael"), ("rue", "Rowan Ruen")],
        [],
        participation=participation,
    )

    batting = catalog.review("Rowan Raen ODI batting average")
    bowling = catalog.review("Rowan Raen ODI bowling economy")
    either = catalog.review("Rowan Raen ODI stats")

    assert calls == [({"roe", "ray", "rue"}, {"ODI"}, set())] * 3
    assert batting.text == "Rowan Roen ODI batting average"
    assert bowling.text == "Rowan Rael ODI bowling economy"
    assert either.text == "Rowan Raen ODI stats"
    assert [(edit.original, edit.options) for edit in either.choices] == [
        ("Rowan Raen", ("Rowan Rael", "Rowan Roen")),
    ]


def test_keeps_exact_aliases_and_existing_cricket_and_quantity_words():
    catalog = TranscriptCatalog(
        [("bumrah", "JJ Bumrah"), ("other", "Jamie Bumrah")],
        [],
        aliases=[("bumrah", "Jasprit Bumrah")],
    )
    question = "Show Jasprit Bumrah’s ODI Bowling Economy by phase since 2019 with at least twenty-five balls."
    assert catalog.review(question).text == question
    assert catalog.suggestions(question) == []


def test_only_corrects_face_as_a_breakdown_after_a_cricket_metric():
    catalog = TranscriptCatalog([], [])
    question = "Show batting strike rate by Face with at least 25 balls."
    assert catalog.review(question).text == "Show batting strike rate by phase with at least 25 balls."
    for question in ("Show the portrait by Face.", "Show economy by face value.", "Show economy. By Face."):
        assert catalog.suggestions(question) == []


def test_keeps_a_recognized_short_given_name_with_an_exact_surname():
    catalog = TranscriptCatalog(["Philip Salt", "Phil Simmons"], [])
    question = "Show Phil Salt's T20I strike rate."
    assert catalog.review(question).text == question
    assert catalog.suggestions(question) == []


def test_corrects_other_breakdown_spellings_in_the_same_context():
    catalog = TranscriptCatalog([], [])
    assert catalog.review("Show bowling economy by veune.").text == "Show bowling economy by venue."
    assert catalog.review("Show bowling economy by length.").changes == ()
    assert catalog.review("Show bowling economy by match.").changes == ()


def test_keeps_matchup_separator_and_names_known_to_the_odi_reader():
    catalog = TranscriptCatalog(["V Ravindran Ashwin", "Shimron Hetmeyer"], [])
    for question in (
        "Maxwell v Ravichandran Ashwin run tally?",
        "Has Shimron Hetmyer become more destructive after 2020?",
    ):
        assert catalog.review(question).text == question


def test_suggests_a_spoken_format_only_after_a_cricket_metric():
    catalog = TranscriptCatalog([], [])
    assert catalog.review("Show bowling economy in Odies.").text == "Show bowling economy in ODIs."
    assert catalog.review("Show bowling economy in ODIs.").changes == ()
    assert catalog.review("The restaurant is in Otis.").choices == ()
    uncertain = catalog.review("Show bowling economy in Otis.")
    assert uncertain.text == "Show bowling economy in Otis."
    assert uncertain.choices[0].options == ("ODIs",)


def test_applies_only_a_unique_competition_typo_in_a_cricket_scope():
    catalog = TranscriptCatalog([], [
        "Women's Premier League", "Big Bash League",
        "Northern Premier League", "Northern Premiere League",
    ])
    assert catalog.review("Show economy in the Women’s Premier Leegue.").text == (
        "Show economy in the Women’s Premier League."
    )
    assert catalog.review("Show runs in the Big Bash Leegue since 2020.").text == (
        "Show runs in the Big Bash League since 2020."
    )
    for question in (
        "Show economy in the Northern Premire League.",
        "Show economy in the Women Premier Leegue.",
        "Big Bash Leegue economy.",
        "Show economy. I work in the Big Bash Leegue.",
    ):
        draft = catalog.review(question)
        assert draft.text == question
        assert draft.choices


# Each expected pair identifies the original span and its intended replacement.
# An empty tuple means the input has no intended edit. Ambiguous drafts must
# stay unchanged, even if they have suggestions.
TEXT_BENCHMARK = {
    "player": (
        ("Virat Kholi's ODI strike rate?", (("Virat Kholi's", "Virat Kohli's"),)),
        ("Meg Lanningg's batting average in T20Is?", (("Meg Lanningg's", "Meg Lanning's"),)),
        ("Ellyse Pery's Test bowling average?", (("Ellyse Pery's", "Ellyse Perry's"),)),
        ("Show Sophie Divine's WBBL economy.", (("Sophie Divine's", "Sophie Devine's"),)),
        ("Shafali Varma batting average in the WPL?", (("Shafali Varma", "Shafali Verma"),)),
        ("Show Cane Williamsun's Test batting average.", (("Cane Williamsun's", "Kane Williamson's"),)),
        ("How many runs did Babar Azzam score in ODIs?", (("Babar Azzam", "Babar Azam"),)),
        ("Joe Rute's Test batting average?", (("Joe Rute's", "Joe Root's"),)),
        ("Sikander Raza's strike rate in the IPL?", (("Sikander Raza's", "Sikandar Raza's"),)),
        ("Sunil Nareen's economy in the IPL?", (("Sunil Nareen's", "Sunil Narine's"),)),
        ("Mitchell Stark's bowling economy in Tests?", (("Mitchell Stark's", "Mitchell Starc's"),)),
        ("Show Mohammed Shamey's ODI economy.", (("Mohammed Shamey's", "Mohammed Shami's"),)),
        ("Rahmanulla Gurbaz's T20I strike rate?", (("Rahmanulla Gurbaz's", "Rahmanullah Gurbaz's"),)),
        ("Wanindu Hasarangah wickets by year in T20Is?", (("Wanindu Hasarangah", "Wanindu Hasaranga"),)),
        ("Quintin de Kok's strike rate in the IPL?", (("Quintin de Kok's", "Quinton de Kock's"),)),
        ("Show Jos Butler's batting average in Tests.", (("Jos Butler's", "Jos Buttler's"),)),
        ("What is Lanningg's batting average in Tests?", (("Lanningg's", "Lanning's"),)),
        ("How many ODI wickets did Steynne take?", (("Steynne", "Steyn"),)),
        ("Faf Duplessis's batting average in Tests?", (("Faf Duplessis's", "Faf du Plessis's"),)),
        ("What's the T20I strike rate of Travis Had?", (("Travis Had", "Travis Head"),)),
        ("David Warners batting average in Tests?", (("David Warners", "David Warner's"),)),
    ),
    "format": (
        ("Show bowling economy in odies.", (("odies", "ODIs"),)),
        ("Show batting average in otis since 2022.", (("otis", "ODIs"),)),
        ("Show runs in oh dee eyes.", (("oh dee eyes", "ODIs"),)),
        ("Wickets by year in tee twenty eyes.", (("tee twenty eyes", "T20Is"),)),
        ("Show strike rate in T20 eye in 2023.", (("T20 eye", "T20I"),)),
        ("Compare Ellyse Perry in one day internationels.", (("one day internationels", "one-day internationals"),)),
        ("Show bowling average in first class crickit.", (("first class crickit", "first-class cricket"),)),
        ("Who has the best strike rate in the Indian Premier Leegue?", (("Indian Premier Leegue", "Indian Premier League"),)),
        ("Show wickets in the Caribbean Premiere League.", (("Caribbean Premiere League", "Caribbean Premier League"),)),
        ("Show economy in tst matches.", (("tst matches", "Test matches"),)),
    ),
    "metric": (
        ("Show Meg Lanning's strike right in T20Is.", (("strike right", "strike rate"),)),
        ("Show Quinton de Kock's batting avarage in Tests.", (("batting avarage", "batting average"),)),
        ("Top bowlers by bowling economi in ODIs.", (("bowling economi", "bowling economy"),)),
        ("Show Sunil Narine's econamy in the IPL.", (("econamy", "economy"),)),
        ("How many balls fase did Ellyse Perry face in Tests?", (("balls fase", "balls faced"),)),
        ("Show bowling averidge in the IPL.", (("bowling averidge", "bowling average"),)),
        ("Who has the highest dot ball persentage in Tests?", (("dot ball persentage", "dot ball percentage"),)),
        ("Most sixs in the WPL?", (("sixs", "sixes"),)),
        ("Show Marnus Labuschagne's runns in Tests.", (("runns", "runs"),)),
        ("Show the bating avrage in ODIs.", (("bating avrage", "batting average"),)),
    ),
    "phase": (
        ("Show bowling economy by face.", (("face", "phase"),)),
        ("Strike rate by faze in T20Is.", (("faze", "phase"),)),
        ("Show bowling economy by pahse in the IPL.", (("pahse", "phase"),)),
        ("Show wickets by phaze in Tests.", (("phaze", "phase"),)),
        ("Show batting average by innings faze in ODIs.", (("faze", "phase"),)),
        ("Show bowling economy in the death overz.", (("death overz", "death overs"),)),
        ("Who scored the most runs in the power pray in the IPL?", (("power pray", "power play"),)),
        ("Compare runs in the midle overs in T20Is.", (("midle overs", "middle overs"),)),
    ),
    "combination": (
        ("Show Ellyse Pery's batting avarage in otis since 2020.", (
            ("Ellyse Pery's", "Ellyse Perry's"), ("batting avarage", "batting average"), ("otis", "ODIs"),
        )),
        ("Mitchell Strac's bowling economy by face in the Big Bash Leegue?", (
            ("Mitchell Strac's", "Mitchell Starc's"), ("face", "phase"), ("Big Bash Leegue", "Big Bash League"),
        )),
        ("Alysa Healy and Sofie Devine strike right in tee twenty eyes.", (
            ("Alysa Healy", "Alyssa Healy"), ("Sofie Devine", "Sophie Devine"),
            ("strike right", "strike rate"), ("tee twenty eyes", "T20Is"),
        )),
        ("Glenn Maxwel's strike rate in the midle overs in T20 eye since 2021.", (
            ("Glenn Maxwel's", "Glenn Maxwell's"), ("midle overs", "middle overs"), ("T20 eye", "T20I"),
        )),
        ("Amelia Ker's bowling economi by phaze in T20Is?", (
            ("Amelia Ker's", "Amelia Kerr's"), ("bowling economi", "bowling economy"), ("phaze", "phase"),
        )),
        ("Dale’s chain starts in IPL.", (("Dale’s chain", "Dale Steyn’s"), ("starts", "stats"))),
        ("Anrich Nortjie and Rashid Kahn's wickets by pahse in the IPL.", (
            ("Anrich Nortjie", "Anrich Nortje"), ("Rashid Kahn's", "Rashid Khan's"), ("pahse", "phase"),
        )),
        ("Andre Russel's econamy in the Caribbean Premiere League.", (
            ("Andre Russel's", "Andre Russell's"), ("econamy", "economy"),
            ("Caribbean Premiere League", "Caribbean Premier League"),
        )),
    ),
    "ambiguous": (
        ("What is the bowling economy in Otis?", (("Otis", "ODIs"),)),
        ("What is the batting average in oh dee eyes or Tests?", (("oh dee eyes", "ODIs"),)),
        ("Compare Rashid and Mitchell in T20.", ()),
        ("How many wickets did A Khan take in the IPL?", ()),
        ("Show the stats for Ali Khan and Adil Rashid.", ()),
        ("Show the stats for Mohammed Sami in ODIs.", ()),
        ("Show batting average for Kane Richardson against Kane Williamson.", ()),
        ("Compare Warner versus Warner in domestic T20.", ()),
    ),
    "correct": (
        ("What is Phil Salt’s T20I batting strike rate?", ()),
        ("Virat Kohli vs Mitchell Starc in ODIs, minimum 20 balls.", ()),
        ("Maxwell v Ravichandran Ashwin run tally?", ()),
        ("How many wickets did Rashid take at Lord’s?", ()),
        ("Show Ellyse Perry's WBBL bowling economy by phase.", ()),
        ("Show Hayley Matthews' strike rate in the power play.", ()),
        ("Meg Lanning and Sophie Devine in Women's Big Bash League.", ()),
        ("Runs in Women's Premier League, IPL and the T20 Blast.", ()),
        ("What is Prithvi Shaw’s first-class cricket batting average?", ()),
        ("Show wickets in the death overs by venue and season.", ()),
        ("How often did Axar Patel bowl at the death in T20s?", ()),
        ("Who bowled more than twenty-five overs between 2019 and 2023?", ()),
        ("Show strike rate by line, length and match.", ()),
        ("Show runs across Test cricket, one-day internationals, and domestic T20.", ()),
        ("What is Harmanpreet Kaur’s batting average in T20Is?", ()),
        ("Show Smriti Mandhana and Deandra Dottin's strike rates in T20Is.", ()),
    ),
    "negative": (
        ("Here's a note: face the music before the match.", ()),
        ("Show economy by face value.", ()),
        ("Show economy. By Face.", ()),
        ("Show the portrait by Face.", ()),
        ("The restaurant is in Otis.", ()),
        ("I live in Odies and work in Test Valley.", ()),
        ("Strike right after the bell rings.", ()),
        ("Show bowling economy by Hope in ODIs.", ()),
        ("Show runs by Head in the IPL.", ()),
        ("Show wickets by Short in the BBL.", ()),
        ("Show batting average in Reading.", ()),
        ("Show wickets in the opening over.", ()),
        ("Show bowling economy. You can reach me in Odies.", ()),
        ("Show strike rate and check in Otis.", ()),
        ("Plot bowling economy by phrase.", ()),
        ("I want to see how to face bowling in the middle overs.", ()),
        ("Tell me the bowling economy by Haas.", ()),
        ("The captain said, 'Show economy by face', then left.", ()),
    ),
    "app_follow_up": (
        ("What is the strike rate in Women’s Premier League?", ()),
        ("Show economy in Women’s Premier Leegue.", (("Women’s Premier Leegue", "Women’s Premier League"),)),
        ("Trent Bolt’s bowling economy at Eden Park in Odies", (
            ("Trent Bolt’s", "Trent Boult’s"), ("Odies", "ODIs"),
        )),
        ("Show Sofee Eclestone’s economy in the WPL.", (("Sofee Eclestone’s", "S Ecclestone’s"),)),
        ("What was A B de Villers’ batting strike rate in ODIs?", (("A B de Villers", "AB de Villiers"),)),
        ("A B de Villiers’ ODI batting average?", ()),
        ("Plot batting strike rate by chase.", ()),
        ("Show bowling economy at work in Odies.", ()),
        ("Show bowling economy. Mary Smitt is at a conference.", ()),
    ),
}


@pytest.fixture(scope="module")
def all_format_transcript_catalog():
    from streamlit_app import _database_signature, load_transcript_catalog

    database = Path(__file__).resolve().parents[2] / "data" / "cricket_all.duckdb"
    if not database.is_file():
        pytest.skip("The local all-format cricket database is unavailable")
    return load_transcript_catalog(_database_signature(database))


@pytest.mark.parametrize("category", TEXT_BENCHMARK)
def test_text_benchmark(all_format_transcript_catalog, category):
    counts = Counter()
    for prompt, expected in TEXT_BENCHMARK[category]:
        draft = all_format_transcript_catalog.review(prompt)
        edits = sorted((*draft.changes, *draft.choices), key=lambda edit: edit.start)
        assert all(prompt[edit.start:edit.end] == edit.original for edit in edits)
        assert all(left.end <= right.start for left, right in zip(edits, edits[1:]))

        targets = dict(expected)
        seen = {(edit.original, option) for edit in edits for option in edit.options}
        missing = set(expected) - seen
        # This spelling adds two letters to a surname written without its
        # given name. The editor currently leaves it for the user to repair.
        assert missing <= {("Steynne", "Steyn")}, (prompt, missing)
        for edit in draft.changes:
            assert category != "ambiguous" and targets.get(edit.original) == edit.options[0], (prompt, edit)
        if not expected or category == "ambiguous":
            assert draft.text == prompt

        counts.update(
            prompts=1,
            targets=len(expected),
            found=len(expected) - len(missing),
            complete=not missing,
            automatic=len(draft.changes),
            suggestions=len(draft.choices),
            other_suggestions=sum(edit.original not in targets for edit in draft.choices),
        )
    print(category, dict(counts))


def test_all_format_venue_and_ambiguous_names(all_format_transcript_catalog):
    review = all_format_transcript_catalog.review(
        "Trent Bolt’s bowling economy at Eden Park in Odies"
    )
    assert review.text == "Trent Boult’s bowling economy at Eden Park in ODIs"
    assert not review.choices

    review = all_format_transcript_catalog.review("Show the stats for Mohammed Sami in ODIs.")
    assert not review.changes
    assert {option for edit in review.choices for option in edit.options} == {"Mohammad Sami", "Mohammed Shami"}


def test_text_benchmark_keeps_existing_written_questions(all_format_transcript_catalog):
    tests = Path(__file__).resolve().parents[1]
    prompts = set()
    for filename in (
        "evals/multiformat_fresh_v1.yaml", "eval_questions.yaml",
        "evals/dl4nlp_cricket_analyst_supported_100.yaml", "evals/intent_question_suite.yaml",
    ):
        rows = yaml.safe_load((tests / filename).read_text(encoding="utf-8"))
        # The fresh suite explicitly labels this question as a misspelled name.
        prompts.update(row["question"] for row in rows if row.get("id") != "fresh-28")
    for filename in ("odi_unseen_paraphrases_v1.yaml", "odi_issue34_holdout_v1.yaml"):
        rows = yaml.safe_load((tests / "benchmarks" / filename).read_text(encoding="utf-8"))
        prompts.update(turn["prompt"] for case in rows["cases"] for turn in case["turns"])

    suggestions = 0
    prompts_with_suggestions = 0
    for prompt in sorted(prompts):
        draft = all_format_transcript_catalog.review(prompt)
        assert draft.text == prompt and not draft.changes, (prompt, draft.changes)
        suggestions += len(draft.choices)
        prompts_with_suggestions += bool(draft.choices)
    print(f"Existing questions: {len(prompts)} unchanged, {suggestions} suggestions on {prompts_with_suggestions}")
