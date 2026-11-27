"""Dismissal-only batting appearances never become deliveries faced."""

import duckdb

from backend.app.multiformat.execution import aggregate
from backend.app.multiformat.service import DeliveryFilter, MultiFormatService
from tests.backend.multiformat_fixture import build_fixture_db


def test_nonstriker_dismissal_without_facing_counts_appearance_not_delivery(tmp_path):
    path = build_fixture_db(tmp_path)
    with duckdb.connect(str(path)) as conn:
        conn.execute(
            """INSERT INTO analytics.deliveries
            SELECT * REPLACE ('m4' AS match_id, 2021 AS year,
                              DATE '2021-05-01' AS match_date)
            FROM analytics.deliveries WHERE player_out_id='bat' AND batter_id <> 'bat'"""
        )
    result = aggregate(
        MultiFormatService(path),
        DeliveryFilter(competition="Indian Premier League"),
        "batting",
        "bat",
    )[0]
    assert result["runs"] == 10
    assert result["balls"] == 3
    assert result["delivery_rows"] == 4
    assert result["dismissals"] == 3
    assert result["matches"] == 3


def test_wagon_wheel_groups_recorded_directions_and_reports_partial_coverage(tmp_path):
    path = build_fixture_db(tmp_path)
    with duckdb.connect(str(path)) as conn:
        conn.execute("ALTER TABLE analytics.deliveries ADD COLUMN wagon_zone INTEGER")
        conn.execute("ALTER TABLE analytics.deliveries ADD COLUMN shot_angle DOUBLE")
        conn.execute("ALTER TABLE analytics.deliveries ADD COLUMN shot_magnitude DOUBLE")
        conn.execute("ALTER TABLE analytics.deliveries ADD COLUMN batter_hand VARCHAR DEFAULT 'RHB'")
        conn.execute("""
            UPDATE analytics.deliveries SET shot_angle = 340, shot_magnitude = 40 WHERE match_id = 'm1';
            UPDATE analytics.deliveries SET wagon_zone = 4, shot_angle = 340, shot_magnitude = 50
              WHERE match_id = 'm2' AND innings_delivery_seq = 1;
            UPDATE analytics.deliveries SET shot_angle = 130, shot_magnitude = 0
              WHERE match_id = 'm2' AND innings_delivery_seq = 2;
        """)

    service = MultiFormatService(path)
    result = service.wagon_wheel("bat", DeliveryFilter(competition="Indian Premier League"))
    assert result["handedness"] == "RHB"
    assert [(s["label"], s["balls"], s["runs"], s["run_share_percentage"]) for s in result["sectors"]] == [
        ("Deep Midwicket", 1, 4, 40.0),
        ("Long On", 1, 6, 60.0),
    ]
    assert result["coverage"]["total_balls"] == 3
    assert result["coverage"]["covered_balls"] == 2
    assert result["coverage"]["coverage_percentage"] == 66.67
    assert service.wagon_wheel("bat", DeliveryFilter(format="T20I"))["sectors"] == []
