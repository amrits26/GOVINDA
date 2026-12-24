import csv

import pytest
from sqlalchemy import URL, create_engine, select

from core.db import TeamGoalSnapshot
from core.team_benchmark import (
    UnitGoal,
    calculate_team_unit_benchmark,
    create_team_unit_snapshot,
)


def test_benchmark_uses_competition_ranks_and_nearest_rank_quartile():
    benchmark = calculate_team_unit_benchmark(
        [
            UnitGoal("YOU", 4),
            UnitGoal("Rep-01", 8),
            UnitGoal("Rep-02", 6),
            UnitGoal("Rep-03", 2),
        ]
    )

    assert [(entry.rep_alias, entry.rank) for entry in benchmark.entries] == [
        ("Rep-01", 1),
        ("Rep-02", 2),
        ("YOU", 3),
        ("Rep-03", 4),
    ]
    assert benchmark.median_units == 5
    assert benchmark.top_quartile_threshold == 6
    assert benchmark.my_gap_to_top_tier == 2
    assert [entry.rep_alias for entry in benchmark.entries if entry.top_quartile] == [
        "Rep-01",
        "Rep-02",
    ]


def test_benchmark_ties_share_rank_and_sort_stably():
    benchmark = calculate_team_unit_benchmark(
        [
            UnitGoal("YOU", 9),
            UnitGoal("Rep-02", 7),
            UnitGoal("Rep-01", 9),
            UnitGoal("Rep-03", 7),
            UnitGoal("Rep-04", 4),
        ]
    )

    assert [(entry.rep_alias, entry.rank) for entry in benchmark.entries] == [
        ("Rep-01", 1),
        ("YOU", 1),
        ("Rep-02", 3),
        ("Rep-03", 3),
        ("Rep-04", 5),
    ]
    assert benchmark.median_units == 7
    assert benchmark.top_quartile_threshold == 9
    assert benchmark.my_gap_to_top_tier == 0


def test_top_quartile_includes_all_aliases_tied_at_cutoff():
    benchmark = calculate_team_unit_benchmark(
        [
            UnitGoal("YOU", 8),
            UnitGoal("Rep-01", 7),
            UnitGoal("Rep-02", 7),
            UnitGoal("Rep-03", 7),
            UnitGoal("Rep-04", 4),
        ]
    )

    assert benchmark.top_quartile_threshold == 7
    assert [entry.rep_alias for entry in benchmark.entries if entry.top_quartile] == [
        "YOU",
        "Rep-01",
        "Rep-02",
        "Rep-03",
    ]
    assert benchmark.my_gap_to_top_tier == 0


def test_snapshot_is_alias_only_additive_and_idempotent(tmp_path):
    csv_path = tmp_path / "goals.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("rep_alias", "units", "front_gross", "gross_per_unit", "notes"))
        writer.writerows(
            [
                ("YOU", 4, "", "", ""),
                ("Rep-01", 8, "", "", ""),
                ("Rep-02", 6, "", "", ""),
                ("Rep-03", 2, "", "", ""),
            ]
        )

    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "goals.db")))
    benchmark, inserted = create_team_unit_snapshot(csv_path, engine=engine)
    _, duplicate_inserted = create_team_unit_snapshot(csv_path, engine=engine)

    with engine.connect() as connection:
        rows = connection.execute(
            select(
                TeamGoalSnapshot.rep_alias,
                TeamGoalSnapshot.units,
                TeamGoalSnapshot.rank_position,
            ).order_by(TeamGoalSnapshot.rep_alias)
        ).all()

    assert inserted == 4
    assert duplicate_inserted == 0
    assert len(rows) == 4
    assert rows == [
        ("Rep-01", 8, 1),
        ("Rep-02", 6, 2),
        ("Rep-03", 2, 4),
        ("YOU", 4, 3),
    ]
    assert benchmark.my_gap_to_top_tier == 2
    engine.dispose()


def test_benchmark_requires_anonymized_aliases_and_exactly_one_user():
    with pytest.raises(ValueError, match="exactly one YOU"):
        calculate_team_unit_benchmark([UnitGoal("Rep-01", 1)])
    with pytest.raises(ValueError, match="must be anonymized"):
        calculate_team_unit_benchmark(
            [UnitGoal("YOU", 1), UnitGoal("CustomerName", 1)]
        )
