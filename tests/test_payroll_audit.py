import csv
import sqlite3
from decimal import Decimal
from core.payroll_audit import (
    import_payroll,
    load_payroll_csvs,
    resolve_unverified_amounts,
)


def _period(start, gross, net="80.00"):
    from datetime import date, timedelta

    period_start = date.fromisoformat(start)
    return {
        "filename": f"paystub-{start}.pdf",
        "period_start": start,
        "period_end": (period_start + timedelta(days=6)).isoformat(),
        "pay_date": (period_start + timedelta(days=9)).isoformat(),
        "total_earnings_gross": gross,
        "net_pay": net,
    }


def _line(start, label, current, ytd, confidence):
    return {
        "filename": f"paystub-{start}.pdf",
        "period_start": start,
        "period_end": "",
        "label": label,
        "hours_or_units": "",
        "current_amount": current,
        "ytd_amount": ytd,
        "category": "other",
        "confidence": confidence,
    }


def _write_inputs(tmp_path, periods, lines):
    periods_path = tmp_path / "periods.csv"
    lines_path = tmp_path / "lines.csv"
    with periods_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=periods[0].keys())
        writer.writeheader()
        writer.writerows(periods)
    with lines_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=lines[0].keys())
        writer.writeheader()
        writer.writerows(lines)
    return periods_path, lines_path


def test_zero_proof_infers_unverified_commission_from_verified_lines(tmp_path):
    periods = [_period("2026-10-14", "912.08")]
    lines = [
        _line(
            "2026-10-14",
            "Regular",
            "600.00",
            "600.00",
            "current:OCR_AND_COORDINATES",
        ),
        _line(
            "2026-10-14",
            "Overtime",
            "312.08",
            "312.08",
            "current:OCR_AND_COORDINATES",
        ),
        _line(
            "2026-10-14",
            "Commission",
            "UNVERIFIED",
            "900.00",
            "current:UNVERIFIED",
        ),
        _line(
            "2026-10-14",
            "Bonus",
            "UNVERIFIED",
            "25.00",
            "current:UNVERIFIED",
        ),
    ]
    periods_path, lines_path = _write_inputs(tmp_path, periods, lines)

    parsed = load_payroll_csvs(periods_path, lines_path)
    resolve_unverified_amounts(parsed)

    commission = next(line for line in parsed[0].lines if line.category == "commission")
    bonus = next(line for line in parsed[0].lines if line.category == "bonus")
    assert commission.current_amount == Decimal("0.00")
    assert commission.confidence == "inferred_from_gross_minus_verified_lines"
    assert bonus.current_amount is None
    assert parsed[0].verified_line_sum == Decimal("912.08")


def test_ytd_delta_requires_nonnegative_amount_and_gross_equation(tmp_path):
    periods = [
        _period("2026-10-07", "100.00"),
        _period("2026-10-14", "95.00"),
    ]
    lines = [
        _line(
            "2026-10-07",
            "Regular",
            "80.00",
            "80.00",
            "current:OCR_AND_COORDINATES",
        ),
        _line(
            "2026-10-07",
            "Bonus",
            "20.00",
            "20.00",
            "current:OCR_AND_COORDINATES",
        ),
        _line(
            "2026-10-14",
            "Regular",
            "80.00",
            "160.00",
            "current:OCR_AND_COORDINATES",
        ),
        _line(
            "2026-10-14",
            "Bonus",
            "UNVERIFIED",
            "35.00",
            "current:UNVERIFIED",
        ),
    ]
    periods_path, lines_path = _write_inputs(tmp_path, periods, lines)

    parsed = load_payroll_csvs(periods_path, lines_path)
    resolve_unverified_amounts(parsed)

    bonus = next(line for line in parsed[1].lines if line.category == "bonus")
    assert bonus.current_amount == Decimal("15.00")
    assert bonus.confidence == "ytd_delta_derived"

    parsed = load_payroll_csvs(periods_path, lines_path)
    parsed[1].paycheck_gross = Decimal("96.00")
    resolve_unverified_amounts(parsed)
    bonus = next(line for line in parsed[1].lines if line.category == "bonus")
    assert bonus.current_amount is None
    assert bonus.confidence == "current:UNVERIFIED"


def test_import_is_idempotent_and_creates_required_backup(tmp_path):
    periods = [_period("2026-01-07", "100.00")]
    lines = [
        _line(
            "2026-01-07",
            "Regular",
            "100.00",
            "100.00",
            "current:OCR_AND_COORDINATES",
        ),
        _line(
            "2026-01-07",
            "Other earning (label redacted) private-marker",
            "UNVERIFIED",
            "0.00",
            "current:UNVERIFIED",
        ),
    ]
    periods_path, lines_path = _write_inputs(tmp_path, periods, lines)
    database_path = tmp_path / "test.db"

    first = import_payroll(database_path, periods_path, lines_path)
    second = import_payroll(database_path, periods_path, lines_path)

    assert first.backup_path.exists()
    assert second.backup_path.exists()
    with sqlite3.connect(database_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM pay_periods").fetchone()[0] == 1
        assert (
            connection.execute("SELECT COUNT(*) FROM pay_line_items").fetchone()[0]
            == 2
        )


def test_import_isolated_to_supplied_temporary_database(tmp_path):
    periods = [_period("2026-01-07", "100.00")]
    lines = [
        _line(
            "2026-01-07",
            "Regular",
            "100.00",
            "100.00",
            "current:OCR_AND_COORDINATES",
        ),
        _line(
            "2026-01-07",
            "Other earning (label redacted) private-marker",
            "UNVERIFIED",
            "0.00",
            "current:UNVERIFIED",
        ),
    ]
    periods_path, lines_path = _write_inputs(tmp_path, periods, lines)
    database_path = tmp_path / "isolated.db"
    with sqlite3.connect(database_path) as connection:
        connection.execute("CREATE TABLE conversations (id INTEGER PRIMARY KEY)")
        connection.execute("INSERT INTO conversations (id) VALUES (73)")

    import_payroll(database_path, periods_path, lines_path)

    with sqlite3.connect(database_path) as connection:
        assert connection.execute("SELECT id FROM conversations").fetchall() == [(73,)]
        assert connection.execute(
            "SELECT label, category FROM pay_line_items WHERE category = 'other_redacted'"
        ).fetchall() == [("Other earning (label redacted)", "other_redacted")]
        table_names = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert {"conversations", "pay_periods", "pay_line_items"} <= table_names
    assert database_path.parent == tmp_path
