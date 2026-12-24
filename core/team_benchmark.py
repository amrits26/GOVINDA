"""Units-only, anonymized team-goal benchmarks."""

import csv
import math
import re
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine

from core.db import TeamGoalSnapshot, get_engine


_ALIAS_PATTERN = re.compile(r"(?:YOU|Rep-[0-9]+)\Z")
_MONTH_PATTERN = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])\Z")


@dataclass(frozen=True)
class UnitGoal:
    rep_alias: str
    units: int


@dataclass(frozen=True)
class RankedUnitGoal:
    rep_alias: str
    units: int
    rank: int
    top_quartile: bool


@dataclass(frozen=True)
class TeamUnitBenchmark:
    entries: tuple[RankedUnitGoal, ...]
    median_units: float
    top_quartile_threshold: int
    my_gap_to_top_tier: int


def load_unit_goals(csv_path: Optional[Path] = None) -> tuple[UnitGoal, ...]:
    """Load only allowed aliases and units from the sanitized goals CSV."""
    if csv_path is None:
        csv_path = (
            Path(__file__).resolve().parents[1]
            / "data"
            / "team_goals"
            / "goals_sanitized.csv"
        )

    entries = []
    with csv_path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not {"rep_alias", "units"}.issubset(reader.fieldnames):
            raise ValueError(f"{csv_path} must include rep_alias and units columns")

        seen_aliases = set()
        for line_number, row in enumerate(reader, start=2):
            alias = (row.get("rep_alias") or "").strip()
            raw_units = (row.get("units") or "").strip()
            if not _ALIAS_PATTERN.fullmatch(alias):
                raise ValueError(f"{csv_path}:{line_number} contains an invalid alias")
            if alias in seen_aliases:
                raise ValueError(f"{csv_path}:{line_number} contains a duplicate alias")
            if not raw_units:
                raise ValueError(f"{csv_path}:{line_number} is missing units")
            try:
                units = int(raw_units)
            except ValueError as error:
                raise ValueError(f"{csv_path}:{line_number} has invalid units") from error
            if units < 0:
                raise ValueError(f"{csv_path}:{line_number} has negative units")
            seen_aliases.add(alias)
            entries.append(UnitGoal(alias, units))

    return tuple(entries)


def calculate_team_unit_benchmark(
    entries: Sequence[UnitGoal],
) -> TeamUnitBenchmark:
    """Calculate competition ranks and a nearest-rank top tier including cutoff ties."""
    if not entries:
        raise ValueError("at least one team-goal row is required")

    aliases = [entry.rep_alias for entry in entries]
    if len(aliases) != len(set(aliases)):
        raise ValueError("team-goal aliases must be unique")
    if any(not _ALIAS_PATTERN.fullmatch(alias) for alias in aliases):
        raise ValueError("team-goal aliases must be anonymized")
    if sum(alias == "YOU" for alias in aliases) != 1:
        raise ValueError("exactly one YOU row is required")
    if any(entry.units < 0 for entry in entries):
        raise ValueError("units cannot be negative")

    ordered_units = sorted(entry.units for entry in entries)
    threshold_index = math.ceil(0.75 * len(ordered_units)) - 1
    top_quartile_threshold = ordered_units[threshold_index]
    you_units = next(entry.units for entry in entries if entry.rep_alias == "YOU")

    ranked = tuple(
        RankedUnitGoal(
            rep_alias=entry.rep_alias,
            units=entry.units,
            rank=1 + sum(other.units > entry.units for other in entries),
            top_quartile=entry.units >= top_quartile_threshold,
        )
        for entry in sorted(
            entries,
            key=lambda item: (
                -item.units,
                item.rep_alias.casefold(),
            ),
        )
    )
    return TeamUnitBenchmark(
        entries=ranked,
        median_units=statistics.median(ordered_units),
        top_quartile_threshold=top_quartile_threshold,
        my_gap_to_top_tier=max(0, top_quartile_threshold - you_units),
    )


def store_team_unit_snapshot(
    benchmark: TeamUnitBenchmark,
    snapshot_month: str,
    engine: Optional[Engine] = None,
) -> int:
    """Create the additive snapshot table if needed and insert missing aliases."""
    if not _MONTH_PATTERN.fullmatch(snapshot_month):
        raise ValueError("snapshot_month must use YYYY-MM format")

    owns_engine = engine is None
    if engine is None:
        engine = get_engine()

    try:
        TeamGoalSnapshot.__table__.create(engine, checkfirst=True)
        values = [
            {
                "snapshot_month": snapshot_month,
                "rep_alias": entry.rep_alias,
                "units": entry.units,
                "rank_position": entry.rank,
                "top_quartile": entry.top_quartile,
            }
            for entry in benchmark.entries
        ]
        statement = sqlite_insert(TeamGoalSnapshot.__table__).on_conflict_do_nothing(
            index_elements=["snapshot_month", "rep_alias"]
        )
        with engine.begin() as connection:
            result = connection.execute(statement, values)
        return int(result.rowcount or 0)
    finally:
        if owns_engine:
            engine.dispose()


def create_team_unit_snapshot(
    csv_path: Optional[Path] = None,
    snapshot_month: str = "2026-12",
    engine: Optional[Engine] = None,
) -> tuple[TeamUnitBenchmark, int]:
    """Load, rank, and persist one immutable monthly units snapshot."""
    benchmark = calculate_team_unit_benchmark(load_unit_goals(csv_path))
    inserted = store_team_unit_snapshot(benchmark, snapshot_month, engine)
    return benchmark, inserted
