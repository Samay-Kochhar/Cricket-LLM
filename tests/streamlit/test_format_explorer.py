"""One explorer for every format: driven through the real app page with AppTest.

Men's ODIs (the default) must render the original approved ODI pages; any other
format must read the multi-format database; features the selected data cannot
support must say so; and there is no separate "All Formats" page any more.
"""

import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import streamlit_app
from backend.app.multiformat.categories import category
from backend.app.multiformat.service import DeliveryFilter, MultiFormatService, player_options

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "data" / "cricket_all.duckdb"
IPL = DeliveryFilter(formats=("T20 domestic",), gender="male", competition="Indian Premier League")
IPL_KEY = "T20 leagues|male|Indian Premier League"
TEST_KEY = "Test|male|"
needs_db = pytest.mark.skipif(not DB.exists(), reason="multi-format database not built")


class FakeOdiRepository:
    """Stands in for the ODI AnalyticsRepository; records that the ODI page used it."""

    def list_player_names(self):
        return ["Rohit Sharma", "Virat Kohli"]

    def list_venues(self):
        return ["Melbourne Cricket Ground"]


@pytest.fixture
def app_page(monkeypatch):
    monkeypatch.setattr(streamlit_app, "apply_cloud_secrets", lambda: None)
    repository = FakeOdiRepository()
    services = {"repository": repository, "player_names": tuple(repository.list_player_names())}
    monkeypatch.setattr(streamlit_app, "initialize_player_explorer_services", lambda *_: services)
    monkeypatch.setattr(streamlit_app, "initialize_services", lambda *_: services)

    def open_view(view: str) -> AppTest:
        app = AppTest.from_string("from streamlit_app import render_page\nrender_page()", default_timeout=180).run()
        assert not app.exception
        app.sidebar.radio[0].set_value(view).run()
        assert not app.exception
        return app

    return open_view


def _player(role: str, name: str, flt: DeliveryFilter = IPL) -> str:
    return next(r["player_id"] for r in player_options(MultiFormatService(DB), role, flt) if r["name"] == name)


def _choose_ipl(app: AppTest) -> AppTest:
    app.selectbox(key="explorer-format").set_value("T20 leagues").run()
    app.multiselect(key="explorer-competition-T20 leagues-male").set_value(["Indian Premier League"]).run()
    assert not app.exception
    return app


def _text(app: AppTest) -> str:
    parts = [m.value for m in app.markdown] + [c.value for c in app.caption] + [i.value for i in app.info]
    return "\n".join(parts)


def test_sidebar_has_one_set_of_explorers_and_no_all_formats_page(app_page) -> None:
    app = app_page("Ask Atlas")
    options = app.sidebar.radio[0].options
    assert options == ["Ask Atlas", "Player Explorer", "Compare", "Matchups", "Venue Explorer"]
    assert "All Formats" not in options
    sidebar_text = " ".join(c.value for c in app.sidebar.caption)
    assert "ODI-first" not in sidebar_text and "All formats" in sidebar_text


@pytest.mark.parametrize(
    ("view", "first_page_selectbox", "kicker"),
    [
        ("Player Explorer", "Player", "CricAtlas player explorer"),
        ("Compare", "Player one", "CricAtlas compare explorer"),
        ("Matchups", "Batter", "CricAtlas matchups"),
        ("Venue Explorer", "Venue", "CricAtlas venue explorer"),
    ],
)
def test_odi_is_the_default_and_renders_the_original_odi_page(app_page, view, first_page_selectbox, kicker) -> None:
    app = app_page(view)
    if DB.exists():
        assert app.selectbox(key="explorer-format").value == "ODI"
        assert app.selectbox(key="explorer-gender").value == "male"
        page_selectboxes = [s for s in app.selectbox if s.key not in {"explorer-format", "explorer-gender"}]
    else:
        page_selectboxes = [s for s in app.selectbox if s.key != "explorer-format"]
    # The approved ODI page follows, fed by the ODI repository (names, not multi-format IDs).
    assert page_selectboxes[0].label == first_page_selectbox
    if first_page_selectbox != "Venue":
        assert page_selectboxes[0].options == ["Rohit Sharma", "Virat Kohli"]
    else:
        assert page_selectboxes[0].options == ["Melbourne Cricket Ground"]
    assert kicker in _text(app)
    assert not any(key.startswith("mf-") for key in app.session_state.filtered_state)


@needs_db
def test_another_format_reads_the_multiformat_database(app_page) -> None:
    app = _choose_ipl(app_page("Player Explorer"))
    picker = app.selectbox(key=f"mf-player-batting-{IPL_KEY}")
    picker.set_value(_player("batting", "V Kohli")).run()
    assert not app.exception
    labels = {metric.label: metric.value for metric in app.metric}
    assert list(labels) == ["Runs", "Balls", "Average", "Strike rate", "Control", "Dot balls", "Boundaries"]
    assert int(labels["Runs"].replace(",", "")) > 8000
    assert "IPL" in app.selectbox(key="explorer-format").format_func("T20 leagues")
    app.button_group(key="mf-player-section").set_value("Line & length").run()
    assert not app.exception
    captions = " ".join(c.value for c in app.caption)
    assert "Length is recorded for" in captions and "Limitation:" in captions


@needs_db
def test_ipl_bowling_line_and_length_shows_the_recorded_zones(app_page) -> None:
    app = _choose_ipl(app_page("Player Explorer"))
    app.radio(key="mf-player-role").set_value("bowling").run()
    app.selectbox(key=f"mf-player-bowling-{IPL_KEY}").set_value(_player("bowling", "JJ Bumrah")).run()
    app.selectbox(key="mf-player-phase-T20 leagues").set_value("Powerplay (overs 1–6)").run()
    app.button_group(key="mf-player-section").set_value("Line & length").run()

    assert not app.exception
    chart = json.loads(app.get("plotly_chart")[0].proto.spec)
    assert chart["data"][0]["fill"] == "toself"
    assert any(shape["name"] == "crease-bowler" for shape in chart["layout"]["shapes"])
    line_labels = [a["text"] for a in chart["layout"]["annotations"] if a.get("name") == "pitch-line-label"]
    assert line_labels == ["Wide outside off", "Outside off", "On stumps", "Leg side", "Wide leg"]
    assert any("Wickets:" in trace["text"][0] for trace in chart["data"] if trace["name"].endswith(":WIDE_DOWN_LEG"))
    values = chart["layout"]["meta"]["colour_values"]
    assert any(value for row in values for value in row)
    assert any(value is None for row in values for value in row)
    assert any("Line/length coverage:" in caption.value for caption in app.caption)
    assert app.dataframe
    all_balls = next(c.value for c in app.caption if "Line/length coverage:" in c.value)
    app.radio(key="bowling-pitch-batter-hand").set_value("Left-handed").run()
    assert not app.exception
    left_chart = json.loads(app.get("plotly_chart")[0].proto.spec)
    assert left_chart["layout"]["meta"]["lines"] == chart["layout"]["meta"]["lines"][-2::-1]
    left_balls = next(c.value for c in app.caption if "Line/length coverage:" in c.value)
    assert left_balls != all_balls


@needs_db
def test_ipl_bowling_compare_uses_the_selected_phase(app_page) -> None:
    app = _choose_ipl(app_page("Compare"))
    app.radio(key="mf-compare-mode").set_value("bowling").run()
    app.selectbox(key=f"mf-compare-one-bowling-{IPL_KEY}").set_value(_player("bowling", "JJ Bumrah")).run()
    app.selectbox(key=f"mf-compare-two-bowling-{IPL_KEY}").set_value(_player("bowling", "SL Malinga")).run()
    app.selectbox(key="mf-compare-phase-T20 leagues").set_value("Powerplay (overs 1–6)")
    next(b for b in app.button if b.label == "Compare players").click().run()

    assert not app.exception
    chart = json.loads(app.get("plotly_chart")[1].proto.spec)
    economy = chart["data"][:2]
    table = app.dataframe[0].value
    assert [trace["x"] for trace in economy] == [["Powerplay"], ["Powerplay"]]
    assert [trace["y"][0] for trace in economy] == table["Economy"].tolist()
    assert [trace["customdata"][0] for trace in economy] == table["Legal balls"].tolist()


@needs_db
def test_ipl_batting_phase_analysis_filters_years_phase_and_metric(app_page) -> None:
    app = _choose_ipl(app_page("Player Explorer"))
    app.selectbox(key=f"mf-player-batting-{IPL_KEY}").set_value(_player("batting", "V Kohli")).run()
    app.button_group(key="mf-player-section").set_value("Phase analysis").run()
    assert not app.exception
    phase = app.selectbox(key="mf-player-phase-T20 leagues")
    phase.set_value("Powerplay (overs 1–6)").run()

    recent = app.dataframe[-1].value
    assert recent["Year"].nunique() == 3
    assert set(recent["Phase"]) == {"Powerplay (overs 1–6)"}
    assert "Strike rate" in recent and "Batting average" not in recent
    app.selectbox(key="mf-batting-phase-years").select("Last 4 years").run()
    app.selectbox(key="mf-batting-phase-metric").select("Batting average").run()
    four_years = app.dataframe[-1].value
    assert four_years["Year"].nunique() == 4
    assert "Batting average" in four_years and "Strike rate" not in four_years
    app.selectbox(key="mf-batting-phase-metric").select("Control %").run()
    control = app.dataframe[-1].value
    assert set(["Control %", "Balls with control recorded"]).issubset(control.columns)
    assert not app.exception


@needs_db
def test_test_cricket_shows_wagon_wheel_and_shots_but_has_no_phase_analysis(app_page) -> None:
    app = app_page("Player Explorer")
    app.selectbox(key="explorer-format").set_value("Test").run()
    assert app.selectbox(key="mf-player-phase-Test").disabled
    app.selectbox(key=f"mf-player-batting-{TEST_KEY}").set_value(
        _player("batting", "JE Root", DeliveryFilter(format="Test", gender="male"))
    ).run()
    assert not app.exception
    app.button_group(key="mf-player-section").set_value("Wagon wheel & shots").run()
    assert not app.exception
    charts = [json.loads(chart.proto.spec) for chart in app.get("plotly_chart")]
    assert [chart["data"][0]["type"] for chart in charts] == ["barpolar", "bar"]
    assert any("Wagon-wheel coverage:" in caption.value for caption in app.caption)
    app.button_group(key="mf-player-section").set_value("Phase analysis").run()
    assert any("Phase analysis is not available for this format" in i.value for i in app.info)


@needs_db
def test_rohit_t20i_phase_chart_leaves_a_gap_in_2023(app_page) -> None:
    app = app_page("Player Explorer")
    app.selectbox(key="explorer-format").set_value("T20I").run()
    app.selectbox(key="mf-player-batting-T20I|male|").set_value(
        _player("batting", "RG Sharma", DeliveryFilter(format="T20I", gender="male"))
    ).run()
    app.button_group(key="mf-player-section").set_value("Phase analysis").run()

    assert not app.exception
    chart = json.loads(app.get("plotly_chart")[0].proto.spec)
    powerplay = [trace for trace in chart["data"] if trace["name"] == "Powerplay (overs 1–6)"]
    assert powerplay[0]["x"] == [2022, 2023, 2024]
    assert powerplay[0]["y"] == [133.33, None, 134.11]
    assert len(powerplay) == 1
    assert not powerplay[0]["connectgaps"]
    assert 2023 not in app.dataframe[-1].value["Year"].tolist()
    assert "No batting record in this selection: 2023." in _text(app)
    assert "Death overs (16–20): no balls faced in 2022." in _text(app)

    app.selectbox(key="mf-batting-phase-years").set_value("Last 5 years").run()
    chart = json.loads(app.get("plotly_chart")[0].proto.spec)
    assert chart["data"][0]["x"] == [2020, 2021, 2022, 2023, 2024]
    assert chart["data"][0]["y"] == [159.18, 151.46, 133.33, None, 134.11]


@needs_db
def test_pollard_ipl_death_overs_control_chart_uses_a_tighter_scale(app_page) -> None:
    app = _choose_ipl(app_page("Player Explorer"))
    app.selectbox(key=f"mf-player-batting-{IPL_KEY}").set_value(_player("batting", "KA Pollard")).run()
    app.selectbox(key="mf-player-phase-T20 leagues").set_value("Death overs (16–20)").run()
    app.button_group(key="mf-player-section").set_value("Phase analysis").run()
    app.selectbox(key="mf-batting-phase-metric").set_value("Control %").run()

    assert not app.exception
    figure = json.loads(app.get("plotly_chart")[0].proto.spec)
    assert figure["data"][0]["y"] == [78.57, 70.89, 65.0]
    low, high = figure["layout"]["yaxis"]["range"]
    assert 60 <= low < 65 and 78.57 < high <= 85


@needs_db
def test_pollard_ipl_powerplay_explains_the_gap_and_keeps_earlier_stats_available(app_page) -> None:
    app = _choose_ipl(app_page("Player Explorer"))
    app.selectbox(key=f"mf-player-batting-{IPL_KEY}").set_value(_player("batting", "KA Pollard")).run()
    app.button_group(key="mf-player-section").set_value("Phase analysis").run()
    note = "Powerplay (overs 1–6): no balls faced in 2020–2022. Last recorded strike rate: 2019."
    assert note in _text(app)

    app.selectbox(key="mf-player-phase-T20 leagues").set_value("Powerplay (overs 1–6)").run()
    assert note in _text(app)
    assert not app.get("plotly_chart")

    app.selectbox(key="mf-batting-phase-years").set_value("Last 4 years").run()
    chart = json.loads(app.get("plotly_chart")[0].proto.spec)
    assert chart["data"][0]["x"] == [2019, 2020, 2021, 2022]
    assert chart["data"][0]["y"] == [100.0, None, None, None]
    assert not app.exception


@needs_db
def test_compare_matchup_and_venue_render_for_another_format(app_page) -> None:
    kohli, rohit, bumrah = _player("batting", "V Kohli"), _player("batting", "RG Sharma"), _player("bowling", "JJ Bumrah")

    app = _choose_ipl(app_page("Compare"))
    app.selectbox(key=f"mf-compare-one-batting-{IPL_KEY}").set_value(kohli).run()
    app.selectbox(key=f"mf-compare-two-batting-{IPL_KEY}").set_value(rohit).run()
    next(b for b in app.button if b.label == "Compare players").click().run()
    assert not app.exception
    assert any(m.value == "## V Kohli vs RG Sharma" for m in app.markdown)
    assert app.dataframe
    chart = json.loads(app.get("plotly_chart")[1].proto.spec)
    assert chart["data"][0]["x"] == ["Overall", "Powerplay", "Middle overs", "Death overs"]
    assert chart["data"][6]["y"][0] == app.dataframe[0].value.iloc[0]["False shot %"]

    app = _choose_ipl(app_page("Matchups"))
    app.selectbox(key=f"mf-matchup-batter-{IPL_KEY}").set_value(kohli).run()
    app.selectbox(key=f"mf-matchup-bowler-{IPL_KEY}").set_value(bumrah).run()
    next(b for b in app.button if b.label == "Show matchup").click().run()
    assert not app.exception
    assert any(m.value == "## V Kohli vs JJ Bumrah" for m in app.markdown)
    assert [m.label for m in app.metric] == [
        "Runs", "Balls", "Dismissals", "Batting Avg", "Batting SR", "Dot Ball %", "Boundary %", "False Shot %",
    ]
    assert "Compared with the batter's normal" in _text(app)

    app = _choose_ipl(app_page("Venue Explorer"))
    app.selectbox(key=f"mf-venue-name-{IPL_KEY}").set_value("M Chinnaswamy Stadium, Bengaluru").run()
    next(b for b in app.button if b.label == "Explore venue").click().run()
    assert not app.exception
    assert any(m.value == "## M Chinnaswamy Stadium, Bengaluru" for m in app.markdown)
    # Both recorded names of the ground are merged, as on the ODI page.
    assert "M Chinnaswamy Stadium, Bangalore" in _text(app)
    assert {m.label for m in app.metric} >= {"Matches", "Avg 1st innings", "Run rate"}
    assert any(m.value == "### Top Wicket Takers" for m in app.markdown)


@needs_db
def test_format_menu_groups_competitions_the_way_cricket_does(app_page) -> None:
    app = app_page("Player Explorer")
    formats = app.selectbox(key="explorer-format").options
    keys = ["ODI", "Test", "T20I", "T20 other international", "T20 leagues", "T20 domestic", "The Hundred",
            "List A", "First-class"]
    assert formats == [category(k).menu_label("male") for k in keys]

    app.selectbox(key="explorer-format").set_value("T20 leagues").run()
    leagues = app.multiselect(key="explorer-competition-T20 leagues-male").options
    assert "Indian Premier League" in leagues and "The Hundred Men's Competition" not in leagues
    assert "Syed Mushtaq Ali Trophy" not in leagues
    assert not any("Tour Matches" in name for name in leagues)

    app.selectbox(key="explorer-format").set_value("T20 domestic").run()
    domestic = app.multiselect(key="explorer-competition-T20 domestic-male").options
    assert "Syed Mushtaq Ali Trophy" in domestic and "T20 Blast" in domestic
    assert "Indian Premier League" not in domestic
    assert not any("Tour Matches" in name for name in domestic)

    app.selectbox(key="explorer-format").set_value("T20 other international").run()
    others = app.multiselect(key="explorer-competition-T20 other international-male").options
    assert "ICC World Twenty20 Africa Region Qualifier A" in others
    app.selectbox(key="explorer-format").set_value("T20I").run()
    assert "ICC World Twenty20 Africa Region Qualifier A" not in app.multiselect(key="explorer-competition-T20I-male").options
    assert not any("official T20I" in c.value for c in app.caption)  # limits live in the data notes
    app.selectbox(key="explorer-format").set_value("First-class").run()
    assert "ICC Intercontinental Cup" in app.multiselect(key="explorer-competition-First-class-male").options
    app.selectbox(key="explorer-format").set_value("List A").run()
    assert "CWC Challenge League" in app.multiselect(key="explorer-competition-List A-male").options
    assert not app.exception


@needs_db
def test_competition_picker_allows_several_competitions(app_page) -> None:
    app = app_page("Player Explorer")
    app.selectbox(key="explorer-format").set_value("T20 leagues").run()
    picker = app.multiselect(key="explorer-competition-T20 leagues-male")
    assert picker.value == [] and picker.placeholder == "All competitions"
    everything = next(c.value for c in app.caption if "matches ·" in c.value)

    picker.set_value(["Indian Premier League", "Big Bash League"]).run()
    assert not app.exception
    both = next(c.value for c in app.caption if "matches ·" in c.value)
    picker = app.multiselect(key="explorer-competition-T20 leagues-male")
    picker.set_value(["Indian Premier League"]).run()
    ipl = next(c.value for c in app.caption if "matches ·" in c.value)

    def matches(caption: str) -> int:
        return int(caption.split(" matches")[0].replace(",", ""))

    assert matches(ipl) < matches(both) < matches(everything)
    assert not app.exception


@needs_db
def test_gender_is_chosen_once_and_lists_only_that_genders_cricket(app_page) -> None:
    app = app_page("Player Explorer")
    app.selectbox(key="explorer-format").set_value("First-class").run()
    app.selectbox(key="explorer-gender").set_value("female").run()
    assert not app.exception
    formats = app.selectbox(key="explorer-format").options
    assert "IPL" not in " ".join(formats) and "Syed Mushtaq" not in " ".join(formats)
    assert category("First-class").label not in formats and app.selectbox(key="explorer-format").value == "ODI"
    app.selectbox(key="explorer-format").set_value("T20 leagues").run()
    leagues = app.multiselect(key="explorer-competition-T20 leagues-female").options
    assert "Women's Premier League" in leagues and "Indian Premier League" not in leagues
    app.sidebar.radio[0].set_value("Compare").run()
    assert app.selectbox(key="explorer-gender").value == "female"
    assert app.selectbox(key="explorer-format").value == "T20 leagues"
    assert not app.exception


@needs_db
def test_list_a_view_counts_domestic_and_non_odi_internationals_together() -> None:
    flt = DeliveryFilter(formats=("List A domestic", "List A (other international)"), gender="male")
    service = MultiFormatService(DB)
    player = _player("batting", "PR Stirling", flt)
    combined = service.player_stats(player, "batting", flt, combine_formats=True)
    per_format = service.player_stats(player, "batting", flt)
    assert len(combined) == 1 and len(per_format) == 2
    assert combined[0]["runs"] == sum(row["runs"] for row in per_format)
