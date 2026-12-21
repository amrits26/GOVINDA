"""Deterministic, additive import of reviewed 2026 ADP payroll CSVs."""

import argparse
import csv
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional


SOURCE_TAG = "adp_payroll_2026"
CENT = Decimal("0.01")
_MISSING_VALUES = {"", "UNVERIFIED", "UNKNOWN", "N/A", "NA"}
_TARGET_YTD_CATEGORIES = {
    "bonus",
    "other",
    "other_redacted",
    "overtime",
    "training",
    "sick",
}


@dataclass
class PayLine:
    label: str
    category: str
    current_amount: Optional[Decimal]
    ytd_amount: Optional[Decimal]
    confidence: str
    source_line_index: int
    _match_label: str = field(repr=False)
    _label_occurrence: int = field(repr=False)
    _verified_current: bool = field(repr=False)


@dataclass
class PayPeriod:
    period_start: str
    period_end: str
    pay_date: str
    paycheck_gross: Decimal
    net_pay: Optional[Decimal]
    source_file: str
    lines: list[PayLine] = field(default_factory=list)
    verified_line_sum: Decimal = Decimal("0.00")


@dataclass(frozen=True)
class ImportResult:
    backup_path: Path
    period_count: int
    line_count: int


def _amount(value: Optional[str]) -> Optional[Decimal]:
    if value is None:
        return None
    normalized = value.strip().replace("$", "").replace(",", "")
    if normalized.upper() in _MISSING_VALUES:
        return None
    try:
        return Decimal(normalized).quantize(CENT)
    except InvalidOperation as error:
        raise ValueError(f"Invalid payroll amount: {value!r}") from error


def _canonical_label(raw_label: str) -> tuple[str, str]:
    normalized = raw_label.strip().lower()
    if "redact" in normalized:
        return "Other earning (label redacted)", "other_redacted"
    for term, label, category in (
        ("regular", "Regular", "regular"),
        ("overtime", "Overtime", "overtime"),
        ("holiday", "Holiday", "holiday"),
        ("commission", "Commission", "commission"),
        ("bonus", "Bonus", "bonus"),
        ("training", "Training", "training"),
        ("sick", "Sick", "sick"),
    ):
        if term in normalized:
            return label, category
    return "Other earning (label redacted)", "other_redacted"


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames is None:
            raise ValueError(f"CSV has no header: {path.name}")
        return list(reader)


def load_payroll_csvs(
    periods_csv: Path, line_items_csv: Path
) -> list[PayPeriod]:
    """Load only 2026 periods and resolve safe, canonical line labels."""
    period_rows = _read_csv(Path(periods_csv))
    line_rows = _read_csv(Path(line_items_csv))
    periods: dict[str, PayPeriod] = {}

    for row in period_rows:
        start = row.get("period_start", "")
        if not start.startswith("2026-"):
            continue
        gross = _amount(row.get("total_earnings_gross"))
        if gross is None:
            raise ValueError(f"Missing gross pay for period: {start}")
        period = PayPeriod(
            period_start=start,
            period_end=row["period_end"],
            pay_date=row["pay_date"],
            paycheck_gross=gross,
            net_pay=_amount(row.get("net_pay")),
            source_file=row.get("filename") or Path(periods_csv).name,
        )
        if period.period_start in periods:
            raise ValueError(f"Duplicate payroll period: {period.period_start}")
        periods[period.period_start] = period

    if not periods:
        raise ValueError("No 2026 payroll periods found")

    occurrence_counts: Counter[tuple[str, str]] = Counter()
    for row in line_rows:
        start = row.get("period_start", "")
        if not start.startswith("2026-"):
            continue
        if start not in periods:
            raise ValueError(f"Line item has no matching payroll period: {start}")

        raw_label = (row.get("label") or "").strip()
        safe_label, category = _canonical_label(raw_label)
        occurrence_key = (start, raw_label)
        occurrence_counts[occurrence_key] += 1
        source_confidence = row.get("confidence") or "unverified"
        verified_current = (
            "current:UNVERIFIED" not in source_confidence.upper()
        )
        current_amount = (
            _amount(row.get("current_amount"))
            if verified_current
            else None
        )
        if current_amount is None:
            verified_current = False

        period = periods[start]
        period.lines.append(
            PayLine(
                label=safe_label,
                category=category,
                current_amount=current_amount,
                ytd_amount=_amount(row.get("ytd_amount")),
                confidence=source_confidence,
                source_line_index=len(period.lines) + 1,
                _match_label=raw_label,
                _label_occurrence=occurrence_counts[occurrence_key],
                _verified_current=verified_current,
            )
        )

    for period in periods.values():
        period.verified_line_sum = sum(
            (
                line.current_amount
                for line in period.lines
                if line._verified_current and line.current_amount is not None
            ),
            Decimal("0.00"),
        )

    return sorted(periods.values(), key=lambda period: period.period_start)


def resolve_unverified_amounts(periods: list[PayPeriod]) -> None:
    """Apply gross-equation commission proofs, then gated consecutive YTD deltas."""
    by_start = {period.period_start: period for period in periods}

    for period in periods:
        unknown_commissions = [
            line
            for line in period.lines
            if line.category == "commission" and line.current_amount is None
        ]
        verified_noncommission_sum = sum(
            (
                line.current_amount
                for line in period.lines
                if line.category != "commission"
                and line._verified_current
                and line.current_amount is not None
            ),
            Decimal("0.00"),
        )
        verified_commission_sum = sum(
            (
                line.current_amount
                for line in period.lines
                if line.category == "commission"
                and line._verified_current
                and line.current_amount is not None
            ),
            Decimal("0.00"),
        )
        if (
            unknown_commissions
            and verified_noncommission_sum == period.paycheck_gross
            and verified_commission_sum == Decimal("0.00")
        ):
            for line in unknown_commissions:
                line.current_amount = Decimal("0.00")
                line.confidence = "inferred_from_gross_minus_verified_lines"

    line_by_identity: dict[tuple[str, str, int], PayLine] = {}
    for period in periods:
        for line in period.lines:
            line_by_identity[
                (period.period_start, line._match_label, line._label_occurrence)
            ] = line

    candidates: dict[tuple[str, int], Decimal] = {}
    for period in periods:
        prior_date = date.fromisoformat(period.period_start) - timedelta(days=7)
        prior_start = prior_date.isoformat()
        if prior_start not in by_start:
            continue
        for line in period.lines:
            if (
                line.current_amount is not None
                or line.category not in _TARGET_YTD_CATEGORIES
                or line.ytd_amount is None
            ):
                continue
            prior_line = line_by_identity.get(
                (prior_start, line._match_label, line._label_occurrence)
            )
            if prior_line is None or prior_line.ytd_amount is None:
                continue
            delta = (line.ytd_amount - prior_line.ytd_amount).quantize(CENT)
            if delta >= Decimal("0.00"):
                candidates[(period.period_start, line.source_line_index)] = delta

    for period in periods:
        unknown_lines = [
            line for line in period.lines if line.current_amount is None
        ]
        if not unknown_lines:
            continue
        period_candidates = [
            (line, candidates.get((period.period_start, line.source_line_index)))
            for line in unknown_lines
        ]
        if any(candidate is None for _, candidate in period_candidates):
            continue
        verified_sum = sum(
            (
                line.current_amount
                for line in period.lines
                if line.current_amount is not None
            ),
            Decimal("0.00"),
        )
        candidate_sum = sum(
            (candidate for _, candidate in period_candidates if candidate is not None),
            Decimal("0.00"),
        )
        if verified_sum + candidate_sum != period.paycheck_gross:
            continue
        for line, candidate in period_candidates:
            line.current_amount = candidate
            line.confidence = "ytd_delta_derived"


def _backup_database(connection: sqlite3.Connection, database_path: Path) -> Path:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    backup_path = database_path.with_name(
        f"{database_path.name}.bak.{timestamp}"
    )
    with closing(sqlite3.connect(str(backup_path))) as backup:
        connection.backup(backup)
    return backup_path


def import_payroll(
    database_path: Path, periods_csv: Path, line_items_csv: Path
) -> ImportResult:
    """Back up a database, then idempotently import cleaned data into two new tables."""
    database_path = Path(database_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    periods = load_payroll_csvs(periods_csv, line_items_csv)
    resolve_unverified_amounts(periods)

    with closing(sqlite3.connect(str(database_path))) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        backup_path = _backup_database(connection, database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS pay_periods (
                    id INTEGER PRIMARY KEY,
                    period_start TEXT NOT NULL,
                    period_end TEXT NOT NULL,
                    pay_date TEXT NOT NULL,
                    paycheck_gross NUMERIC NOT NULL,
                    net_pay NUMERIC,
                    verified_line_sum NUMERIC NOT NULL,
                    source_file TEXT NOT NULL,
                    source_tag TEXT NOT NULL DEFAULT 'adp_payroll_2026',
                    UNIQUE (period_start, period_end, pay_date, source_tag)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS pay_line_items (
                    id INTEGER PRIMARY KEY,
                    period_id INTEGER NOT NULL
                        REFERENCES pay_periods(id) ON DELETE CASCADE,
                    label TEXT NOT NULL,
                    category TEXT NOT NULL,
                    current_amount NUMERIC,
                    ytd_amount NUMERIC,
                    confidence TEXT NOT NULL,
                    source_tag TEXT NOT NULL,
                    source_line_index INTEGER NOT NULL,
                    UNIQUE (period_id, source_line_index, source_tag)
                )
                """
            )

            for period in periods:
                connection.execute(
                    """
                    INSERT INTO pay_periods (
                        period_start, period_end, pay_date, paycheck_gross,
                        net_pay, verified_line_sum, source_file, source_tag
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(period_start, period_end, pay_date, source_tag)
                    DO UPDATE SET
                        paycheck_gross = excluded.paycheck_gross,
                        net_pay = excluded.net_pay,
                        verified_line_sum = excluded.verified_line_sum,
                        source_file = excluded.source_file
                    """,
                    (
                        period.period_start,
                        period.period_end,
                        period.pay_date,
                        str(period.paycheck_gross),
                        str(period.net_pay) if period.net_pay is not None else None,
                        str(period.verified_line_sum),
                        period.source_file,
                        SOURCE_TAG,
                    ),
                )
                period_id = connection.execute(
                    """
                    SELECT id FROM pay_periods
                    WHERE period_start = ? AND period_end = ? AND pay_date = ?
                        AND source_tag = ?
                    """,
                    (
                        period.period_start,
                        period.period_end,
                        period.pay_date,
                        SOURCE_TAG,
                    ),
                ).fetchone()[0]
                for line in period.lines:
                    connection.execute(
                        """
                        INSERT INTO pay_line_items (
                            period_id, label, category, current_amount, ytd_amount,
                            confidence, source_tag, source_line_index
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(period_id, source_line_index, source_tag)
                        DO UPDATE SET
                            label = excluded.label,
                            category = excluded.category,
                            current_amount = excluded.current_amount,
                            ytd_amount = excluded.ytd_amount,
                            confidence = excluded.confidence
                        """,
                        (
                            period_id,
                            line.label,
                            line.category,
                            (
                                str(line.current_amount)
                                if line.current_amount is not None
                                else None
                            ),
                            str(line.ytd_amount) if line.ytd_amount is not None else None,
                            line.confidence,
                            SOURCE_TAG,
                            line.source_line_index,
                        ),
                    )
            connection.commit()
        except Exception:
            connection.rollback()
            raise

        period_count = connection.execute(
            "SELECT COUNT(*) FROM pay_periods WHERE source_tag = ?", (SOURCE_TAG,)
        ).fetchone()[0]
        line_count = connection.execute(
            "SELECT COUNT(*) FROM pay_line_items WHERE source_tag = ?", (SOURCE_TAG,)
        ).fetchone()[0]

    return ImportResult(backup_path, period_count, line_count)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--periods-csv", type=Path, required=True)
    parser.add_argument("--line-items-csv", type=Path, required=True)
    args = parser.parse_args()
    result = import_payroll(
        args.database, args.periods_csv, args.line_items_csv
    )
    print(
        f"Backup created; imported {result.period_count} periods and "
        f"{result.line_count} line items."
    )


if __name__ == "__main__":
    main()
