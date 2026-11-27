import json

import duckdb
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from streamlit_player_explorer import build_pitch_heatmap
from tests.backend.test_explorer_modes import repository  # noqa: F401


def app_for(repository, surface):
    app = AppTest.from_string(f'''import streamlit as st
from streamlit_{surface}_explorer import render_{surface}_explorer
render_{surface}_explorer({{'repository': st.session_state.repository}})
''')
    app.session_state.repository = repository
    return app.run()


def test_compare_mode_context_and_unavailable_chart(repository):
    app = app_for(repository, 'compare')
    app.selectbox[0].select('X').run()
    app.selectbox[1].select('Y').run()
    app.radio[0].set_value('bowling').run()
    app.selectbox[2].select('middle')
    app.selectbox[3].select('Arun Jaitley Stadium, Delhi')
    app.number_input[0].set_value(2022)
    app.number_input[1].set_value(2023)
    app.selectbox[4].select('bowling_average')
    app.button[0].click().run()
    assert not app.exception
    profile = app.session_state['compare-profile']
    assert profile['filters'] == dict(phase='middle', venue='Arun Jaitley Stadium, Delhi', year_start=2022, year_end=2023)
    assert [p['deliveries'] for p in profile['players']] == [8, 8]
    assert pd.isna(app.dataframe[0].value.iloc[1]['Bowling average'])
    assert any('Lower is preferable' in c.value for c in app.caption)
    assert len(app.warning) == 2
    figure = app.get('plotly_chart')[0].proto.spec
    assert 'null' in figure  # Missing average retained as a missing bar, never zero.
    app.radio[0].set_value('batting').run()
    assert not app.dataframe  # Mode changes cannot display the previous mode's evidence.
    app.selectbox[0].select('A').run()
    app.selectbox[1].select('B').run()
    app.button[0].click().run()
    assert not app.exception
    assert 'Batting average' in app.dataframe[0].value
    assert app.session_state['compare-profile']['filters']['phase'] == 'middle'


@pytest.mark.parametrize('mode,players,field', [
    ('batting', ('A', 'B'), 'Balls'),
    ('bowling', ('X', 'Y'), 'Legal balls'),
])
def test_compare_repeated_submits_update_year_evidence(repository, mode, players, field):
    app = app_for(repository, 'compare')
    app.radio[0].set_value(mode).run()
    app.selectbox[0].select(players[0]).run()
    app.selectbox[1].select(players[1]).run()
    app.selectbox[4].select('balls_faced' if mode == 'batting' else 'balls_bowled')
    for start, end, balls in [(2023, 2023, 10), (2022, 2023, 20), (2024, 2024, 10), (1800, 1800, 0)]:
        app.number_input[0].set_value(start)
        app.number_input[1].set_value(end)
        app.button[0].click().run()
        assert not app.exception
        assert not app.error
        assert app.session_state['compare-profile']['filters']['year_start'] == start
        assert app.session_state['compare-profile']['filters']['year_end'] == end
        assert app.dataframe[0].value[field].tolist() == [balls, balls]
        assert json.loads(app.get('plotly_chart')[0].proto.spec)['data'][0]['x'] == [balls, balls]
        assert any(f'{start}–{end}' in caption.value for caption in app.caption)
        app.button[0].click().run()
        assert not app.exception
        assert app.dataframe[0].value[field].tolist() == [balls, balls]

    # A reversed range must explain the validation error and allow the next
    # submission to recover, rather than retaining an old result or error.
    app.number_input[0].set_value(2024)
    app.number_input[1].set_value(2023)
    app.button[0].click().run()
    assert 'start year' in app.error[0].value
    assert not app.dataframe
    app.number_input[1].set_value(2024)
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert app.dataframe[0].value[field].tolist() == [10, 10]
    app.number_input[0].set_value(None)
    app.number_input[1].set_value(None)
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert app.dataframe[0].value[field].tolist() == [30, 30]
    assert app.session_state['compare-profile']['filters']['year_start'] is None


def test_compare_phase_labels_explain_odi_slices(repository):
    app = app_for(repository, 'compare')
    assert app.selectbox[2].options == [
        'All overs',
        'ODI powerplay (overs 1–10)', 'Middle overs (11–40)',
        'Death overs (after 40)',
    ]


def test_bowling_comparison_shows_all_phases_under_the_applied_year_and_venue(repository):
    app = app_for(repository, 'compare')
    app.radio[0].set_value('bowling').run()
    app.selectbox[0].select('X').run()
    app.selectbox[1].select('Y').run()
    app.selectbox[3].select('Arun Jaitley Stadium, Delhi')
    app.number_input[0].set_value(2023)
    app.button[0].click().run()

    assert not app.exception
    chart = json.loads(app.get('plotly_chart')[1].proto.spec)
    assert len(chart['data']) == 12
    economy_x, economy_y, wickets_x, wickets_y, average_x, average_y = chart['data'][:6]
    assert economy_x['x'] == ['Overall', 'Powerplay', 'Middle', 'Death']
    assert economy_x['customdata'] == [10, 4, 4, 2]
    assert economy_y['y'] == [0, 0, 0, 0]
    assert wickets_x['y'] == [10, 4, 4, 2]
    assert wickets_y['y'] == [0, 0, 0, 0]
    assert average_x['y'] == [4, 4, 4, 4]
    assert average_y['y'] == [None, None, None, None]


def test_batting_comparison_uses_recorded_control_for_false_shot_percentage(repository):
    with duckdb.connect(str(repository.db_path)) as conn:
        conn.execute("""UPDATE analytics.deliveries_v1
                        SET control = CASE WHEN over = 6 THEN 0 ELSE NULL END
                        WHERE bat = 'A' AND year = 2023 AND over <= 10
                        AND ground = 'Feroz Shah Kotla, Delhi'""")
    app = app_for(repository, 'compare')
    app.selectbox[0].select('A').run()
    app.selectbox[1].select('B').run()
    app.number_input[0].set_value(2023)
    app.button[0].click().run()

    assert not app.exception
    chart = json.loads(app.get('plotly_chart')[1].proto.spec)
    assert len(chart['data']) == 12
    false_shots_a, false_shots_b = chart['data'][6:8]
    assert false_shots_a['x'] == ['Overall', 'Powerplay', 'Middle', 'Death']
    assert false_shots_a['customdata'] == [9, 3, 4, 2]
    assert false_shots_a['y'] == pytest.approx([100 / 9, 100 / 3, 0, 0])
    assert false_shots_b['y'] == [None, None, None, None]


def test_odi_player_bowling_map_counts_legal_balls_and_charges_extras(repository):
    with duckdb.connect(str(repository.db_path)) as conn:
        conn.execute('ALTER TABLE analytics.deliveries_v1 ADD COLUMN line VARCHAR')
        conn.execute('ALTER TABLE analytics.deliveries_v1 ADD COLUMN length VARCHAR')
        conn.execute('ALTER TABLE analytics.deliveries_v1 ADD COLUMN bat_hand VARCHAR')
        conn.execute("""UPDATE analytics.deliveries_v1
                        SET line = 'ON_THE_STUMPS', length = 'YORKER',
                            bat_hand = CASE WHEN wide > 0 THEN NULL
                                            WHEN ground = 'Feroz Shah Kotla, Delhi' THEN 'RHB'
                                            ELSE 'LHB' END
                        WHERE bowl = 'Extra bowler'""")

    app = app_for(repository, 'player')
    app.radio(key='odi-player-role').set_value('bowling').run()
    app.selectbox[0].select('Extra bowler').run()
    app.selectbox[1].select('Powerplay').run()
    assert not app.exception
    cell = app.dataframe[0].value.iloc[0]
    assert cell['legal_balls'] == 2
    assert cell['runs_conceded'] == 7
    assert cell['economy'] == 21
    assert pd.isna(cell['average'])
    colour_picker = app.radio(key='bowling-pitch-colour')
    assert colour_picker.options == ['Wickets', 'Economy']
    assert colour_picker.value == 'Wickets'
    wickets_chart = json.loads(app.get('plotly_chart')[0].proto.spec)
    assert any('W 0</b><br>Avg n/a<br>SR n/a' in annotation['text']
               for annotation in wickets_chart['layout']['annotations'])
    assert wickets_chart['data'][-1]['marker']['colorscale'][-1][1] == '#1F7A46'
    colour_picker.set_value('Economy').run()
    chart = json.loads(app.get('plotly_chart')[0].proto.spec)
    yorker = next(trace for trace in chart['data'] if trace['name'] == 'YORKER:ON_THE_STUMPS')
    assert yorker['fill'] == 'toself'
    assert 'Economy: 21.00' in yorker['text'][0]
    assert 'Legal balls:' not in yorker['text'][0]
    assert any('Econ 21.0</b><br>Avg n/a<br>W 0' in annotation['text']
               for annotation in chart['layout']['annotations'])
    batting_chart = build_pitch_heatmap({'cells': []}).to_plotly_json()
    assert chart['layout']['shapes'] == batting_chart['layout']['shapes']
    assert chart['layout']['meta']['lines'] == [*batting_chart['layout']['meta']['lines'], 'Wide Down Leg']
    assert chart['layout']['meta']['line_weights'] == [0.5, 0.5, 0.6, 0.5, 0.5]
    assert yorker['x'] == list(next(trace for trace in batting_chart['data'] if trace['name'] == yorker['name'])['x'])
    colorscale = chart['data'][-1]['marker']['colorscale']
    assert [colorscale[i][1] for i in (0, 2, 4)] == ['#1F7A46', '#F2C94C', '#B83232']

    hand_picker = app.radio(key='bowling-pitch-batter-hand')
    assert hand_picker.options == ['All batters', 'Right-handed', 'Left-handed']
    assert any('4 of 4 balls' in caption.value for caption in app.caption)
    hand_picker.set_value('Right-handed').run()
    assert app.dataframe[0].value.iloc[0]['runs_conceded'] == 1
    assert any('1 of 1 balls' in caption.value for caption in app.caption)
    app.radio(key='bowling-pitch-batter-hand').set_value('Left-handed').run()
    assert app.dataframe[0].value.iloc[0]['runs_conceded'] == 5
    assert any('2 of 2 balls' in caption.value for caption in app.caption)
    left_chart = json.loads(app.get('plotly_chart')[0].proto.spec)
    assert left_chart['layout']['meta']['lines'] == batting_chart['layout']['meta']['lines'][::-1]


def test_compare_year_edits_apply_without_separate_opt_in(repository):
    app = app_for(repository, 'compare')
    app.selectbox[0].select('A').run()
    app.selectbox[1].select('B').run()
    app.button[0].click().run()
    assert app.dataframe[0].value['Balls'].tolist() == [30, 30]
    for year in (2022, 2023):
        app.number_input[0].set_value(year)
        app.number_input[1].set_value(year)
        app.button[0].click().run()
        assert not app.exception and not app.error
        assert app.session_state['compare-profile']['filters']['year_start'] == year
        assert app.dataframe[0].value['Balls'].tolist() == [10, 10]


@pytest.mark.parametrize('endpoint', [0, 1])
def test_compare_single_year_endpoint(repository, endpoint):
    app = app_for(repository, 'compare')
    app.selectbox[0].select('A').run()
    app.selectbox[1].select('B').run()
    app.number_input[endpoint].set_value(2022)
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert app.session_state['compare-profile']['filters']['year_start'] == 2022
    assert app.session_state['compare-profile']['filters']['year_end'] == 2022
    assert app.dataframe[0].value['Balls'].tolist() == [10, 10]


@pytest.mark.parametrize('mode', ['batting', 'bowling'])
def test_venue_filters_apply_on_first_explore_and_later_explores(repository, mode):
    app = app_for(repository, 'venue')
    assert app.expander[0].label == 'Filter bowlers'
    assert not app.dataframe
    app.radio[0].set_value(mode).run()
    app.selectbox[0].select('Arun Jaitley Stadium, Delhi').run()
    app.number_input[0].set_value(0)
    app.number_input[1].set_value(2022)
    app.number_input[2].set_value(2022)
    app.selectbox[3].select('middle')
    app.button[2].click().run()
    assert not app.exception and not app.error
    profile = app.session_state['venue-profile']
    assert profile['filters']['year_start'] == 2022
    assert profile['filters']['phase'] == 'middle'
    assert profile['filters']['minimum_sample'] == 0
    field, player = ('balls_faced', 'A') if mode == 'batting' else ('deliveries', 'X')
    assert next(row[field] for row in profile['leaderboard'] if row['player_name'] == player) == 4
    app.number_input[2].set_value(2023)
    app.button[2].click().run()
    profile = app.session_state['venue-profile']
    assert profile['filters']['year_end'] == 2023
    assert profile['filters']['phase'] == 'middle'
    assert next(row[field] for row in profile['leaderboard'] if row['player_name'] == player) == 8


@pytest.mark.parametrize('mode', ['batting', 'bowling'])
def test_venue_year_edits_apply_without_separate_opt_in(repository, mode):
    app = app_for(repository, 'venue')
    app.radio[0].set_value(mode).run()
    app.selectbox[0].select('Arun Jaitley Stadium, Delhi').run()
    app.button[2].click().run()
    app.number_input[0].set_value(0)
    app.button[0].click().run()
    for year in (2022, 2023, 2024):
        app.number_input[1].set_value(year)
        app.number_input[2].set_value(year)
        app.button[0].click().run()
        assert not app.exception and not app.error
        profile = app.session_state['venue-profile']
        assert profile['filters']['year_start'] == year
        assert profile['filters']['year_end'] == year
        field = 'balls_faced' if mode == 'batting' else 'deliveries'
        player = 'A' if mode == 'batting' else 'X'
        assert next(row[field] for row in profile['leaderboard'] if row['player_name'] == player) == 10
    app.number_input[1].set_value(None)
    app.number_input[2].set_value(None)
    app.button[0].click().run()
    assert app.session_state['venue-profile']['filters']['year_start'] is None
    assert next(row[field] for row in app.session_state['venue-profile']['leaderboard'] if row['player_name'] == player) == 30
    app.number_input[1].set_value(2022)
    app.button[0].click().run()
    assert app.session_state['venue-profile']['filters']['year_end'] == 2022

    # An empty year must remain the applied context on later reruns, rather
    # than resurrecting the previous year's leaderboard.
    app.number_input[1].set_value(1800)
    app.number_input[2].set_value(1800)
    app.button[0].click().run()
    assert app.error and not app.dataframe
    assert app.session_state['venue-profile']['filters']['year_start'] == 1800
    app.run()
    assert app.error and not app.dataframe


def test_venue_batting_mode_preserves_filters_and_reset(repository):
    app = app_for(repository, 'venue')
    app.selectbox[0].select('Arun Jaitley Stadium, Delhi').run()
    app.button[2].click().run()
    assert 'First 6 overs' not in app.selectbox[3].options
    app.number_input[0].set_value(1)
    app.selectbox[3].select('middle')
    app.number_input[1].set_value(2023)
    app.number_input[2].set_value(2024)
    app.button[0].click().run()
    app.radio[0].set_value('batting').run()
    assert not app.exception
    profile = app.session_state['venue-profile']
    assert profile['mode'] == 'batting' and profile['filters']['phase'] == 'middle'
    assert profile['filters']['year_start'] == 2023 and profile['filters']['minimum_sample'] == 1
    assert profile['filters']['sample_unit'] == 'balls_faced'
    assert 'Balls faced' in app.dataframe[0].value
    app.selectbox[2].select('batter_dot_percentage')
    app.button[0].click().run()
    assert app.dataframe[0].value.iloc[0]['Batter'] == 'A'
    elements = list(app.main)
    assert next(i for i,e in enumerate(elements) if e.type == 'plotly_chart') < elements.index(app.dataframe[0])
    app.button[1].click().run()
    assert app.session_state['venue-profile']['mode'] == 'batting'
    assert app.session_state['venue-profile']['filters']['metric'] == 'runs_scored'
    assert app.session_state['venue-profile']['filters']['minimum_sample'] == 24
    assert 'Batting average' in app.dataframe[0].value
    app.radio[0].set_value('bowling').run()
    assert 'Bowling average' in app.dataframe[0].value
