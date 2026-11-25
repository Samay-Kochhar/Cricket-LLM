"""Rules-only breakdowns across actual database format and delivery conventions."""

import duckdb
import pytest

from backend.app.multiformat.chat import MultiFormatChat
from backend.app.multiformat.investigation import RULES_PATH
from backend.app.multiformat.service import MultiFormatService
from tests.backend.multiformat_fixture import build_fixture_db


@pytest.fixture(scope="module")
def chat(tmp_path_factory):
    path = build_fixture_db(tmp_path_factory.mktemp("periods"))
    with duckdb.connect(str(path)) as conn:
        conn.execute("ALTER TABLE analytics.deliveries ADD COLUMN over_no INTEGER")
        conn.execute("ALTER TABLE analytics.deliveries ADD COLUMN is_super_over BOOLEAN")
        conn.execute("UPDATE analytics.deliveries SET over_no = 0, is_super_over = FALSE")
        conn.execute(
            """INSERT INTO analytics.coverage VALUES
            ('ODI', 'male', 'ODI', 1), ('ODI', 'female', 'ODI', 1), ('Test', 'male', 'Test', 1),
            ('The Hundred', 'male', 'The Hundred', 1),
            ('First-class domestic', 'male', 'County Championship', 1)"""
        )
        # Mark every boundary. The two early Hundred extras go into the phase
        # of their five-ball set, and the T20 super over is outside all phases.
        deliveries = [
            ("T20 domestic", "Indian Premier League", 2020, 5, 0, 0, False),
            ("T20 domestic", "Indian Premier League", 2020, 6, 2, 0, False),
            ("T20 domestic", "Indian Premier League", 2020, 14, 3, 0, False),
            ("T20 domestic", "Indian Premier League", 2020, 15, 4, 0, False),
            ("T20 domestic", "Indian Premier League", 2020, 0, 6, 0, True),
            ("ODI", "ODI", 2020, 9, 1, 0, False),
            ("ODI", "ODI", 2020, 10, 2, 0, False),
            ("ODI", "ODI", 2020, 39, 3, 0, False),
            ("ODI", "ODI", 2020, 40, 4, 0, False),
            ("The Hundred", "The Hundred", 2021, 4, 1, 0, False),
            ("The Hundred", "The Hundred", 2021, 5, 0, 1, False),
            ("The Hundred", "The Hundred", 2021, 5, 2, 0, False),
            ("The Hundred", "The Hundred", 2021, 14, 3, 0, False),
            ("The Hundred", "The Hundred", 2021, 15, 0, 1, False),
            ("The Hundred", "The Hundred", 2021, 15, 4, 0, False),
            ("Test", "Test", 2023, 49, 5, 0, False),
        ]
        conn.executemany(
            """INSERT INTO analytics.deliveries BY NAME
            SELECT 'periods-' || format || year AS match_id, 'male' AS gender,
                format, competition, year, make_date(year, 1, 1) AS match_date,
                over_no, 'bat' AS batter_id, 'bowl' AS bowler_id, runs_batter,
                runs_batter + wides AS runs_total, nullif(wides, 0) AS wides,
                (wides = 0) AS is_legal, is_super_over
            FROM (VALUES (?, ?, ?, ?, ?, ?, ?))
            AS d(format, competition, year, over_no, runs_batter, wides, is_super_over)""",
            deliveries,
        )
        conn.execute(
            """INSERT INTO analytics.deliveries
            SELECT * REPLACE ('female' AS gender, 'women-odi' AS match_id,
                              'bowl2' AS bowler_id, 7 AS runs_batter, 7 AS runs_total)
            FROM analytics.deliveries WHERE format = 'ODI' AND over_no = 9"""
        )
    return MultiFormatChat(MultiFormatService(path))


def results(answer, *columns):
    assert answer.query_response.status.value == "supported", answer.message
    assert answer.query_response.evidence_notes[0].detail == RULES_PATH
    return [
        [tuple(row[table.columns.index(col)] for col in columns) for row in table.rows]
        for table in answer.query_response.tables
    ]


def test_phase_boundaries_and_bowling_economy_across_formats(chat):
    answer = chat.answer("Compare B Bowler economy by phase in IPL, ODI and The Hundred in 2020 and 2021")
    assert answer.plan["phase"] is None
    assert results(answer, "phase", "balls", "runs_conceded", "economy") == [
        [("powerplay", 3, 6, 12), ("middle", 2, 5, 15), ("death", 1, 4, 24)],
        [("powerplay", 1, 1, 6), ("middle", 2, 6, 18), ("death", 1, 5, 30)],
        [("powerplay", 1, 1, 6), ("middle", 2, 5, 15), ("death", 1, 4, 24)],
    ]


def test_yearly_batting_preserves_non_striker_dismissals_and_sorts_by_year(chat):
    answer = chat.answer("A Batter IPL runs year-by-year from 2018 to 2020")
    assert results(answer, "year", "runs", "dismissals") == [
        [(2018, 4, 0), (2020, 21, 2)]
    ]


def test_yearly_run_totals_wording(chat):
    answer = chat.answer("Show the yearly Test run totals for A Batter since 2021.")
    assert results(answer, "year", "runs") == [[(2023, 5)]]


@pytest.mark.parametrize(
    "question, columns, expected",
    [
        ("How many runs did A Batter score in women's ODIs?", ("runs",), [(7,)]),
        ("A Batter runs by year in female ODIs", ("year", "runs"), [(2020, 7)]),
    ],
)
def test_explicit_womens_odi_uses_the_multi_format_database(chat, question, columns, expected):
    answer = chat.answer(question)
    assert answer.plan["scopes"][0]["gender"] == "female"
    assert results(answer, *columns) == [expected]


def test_unqualified_and_mens_odi_keep_the_existing_route(chat):
    assert chat.answer("A Batter ODI runs by year") is None
    assert chat.answer("A Batter runs in men's ODIs") is None


def test_joint_groups_and_explicit_sample(chat):
    answer = chat.answer("A Batter IPL runs by year and phase with at least 2 balls")
    assert results(answer, "year", "phase", "balls", "runs") == [
        [(2020, "powerplay", 3, 6), (2020, "middle", 2, 5)]
    ]


def test_year_breakdown_keeps_named_phase_filter(chat):
    answer = chat.answer("B Bowler IPL death-over economy by calendar year since 2019")
    assert answer.plan["phase"] == "death"
    assert results(answer, "year", "economy") == [[(2020, 24)]]


def test_rankings_apply_top_and_minimum_per_phase(chat):
    answer = chat.answer("Top 1 IPL wicket takers per phase (minimum 2 legal balls)")
    assert results(answer, "phase", "name", "wickets") == [
        [("powerplay", "B Bowler", 1), ("middle", "B Bowler", 0)]
    ]


@pytest.mark.parametrize("question, reason", [
    ("A Batter Test runs by phase", "phase"),
    ("A Batter County Championship runs by phase", "First-class domestic"),
    ("A Batter IPL runs before the powerplay by year", "relative to a phase"),
    ("A Batter IPL runs by season", "competition season"),
    ("A Batter IPL runs by year and by length", "combined with line or length"),
    ("A Batter IPL runs in powerplay and death overs", "selection of two phases"),
])
def test_unhandled_breakdowns_do_not_return_simpler_totals(chat, question, reason):
    answer = chat.answer(question)
    assert answer.query_response.status.value == "unsupported"
    assert not answer.query_response.tables
    assert reason.lower() in answer.message.lower()
