import csv
from copy import deepcopy
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import insert
from sqlalchemy.dialects.postgresql.pg8000 import PGDialect_pg8000
from sqlalchemy.sql.dml import Insert
from sqlalchemy.sql.elements import TextClause
from sqlalchemy.sql.selectable import Select

from backend.app.db.ingestion import cli
from backend.app.db.ingestion.csv_reader import read_csv
from backend.app.db.ingestion.errors import ExistingDataError
from backend.app.db.ingestion.loader import (
    TABLE_ORDER,
    POSTGRES_BIND_PARAMETER_LIMIT,
    DEFAULT_BATCH_SIZE,
    format_report,
    ingest_prepared,
    prepare_ingestion,
    safe_batch_size,
)
from backend.app.db.ingestion.schema import TABLE_SPECS
from backend.app.db.ingestion.type_conversion import ValueConversionError, convert_value
from backend.app.db.ingestion.validation import assert_dependency_order
from backend.app.db.models import (
    HistoryOrder,
    Part,
    RepairOrder,
    Technician,
    TransferMatrix,
)


TINY_DATASET = {
    "dealers": [
        {"dealer_id": "D1", "name": "Central", "type": "dealer", "x_km": "0", "y_km": "0"},
        {"dealer_id": "D2", "name": "North", "type": "dealer", "x_km": "8", "y_km": "16"},
    ],
    "parts": [
        {
            "part_id": "P1",
            "name": "Part one",
            "category": "CAT",
            "variant": "OE",
            "unit_price_inr": "100",
            "scope": "common",
            "unique_to_dealer": "",
        },
        {
            "part_id": "P2",
            "name": "Part two",
            "category": "CAT",
            "variant": "AM",
            "unit_price_inr": "80",
            "scope": "unique",
            "unique_to_dealer": "D2",
        },
    ],
    "vehicles": [
        {
            "vehicle_id": "V1",
            "make": "Make",
            "model": "Model",
            "model_code": "MOD",
            "year": "2022",
            "mileage_km": "12000",
            "home_dealer_id": "D1",
        }
    ],
    "technicians": [
        {
            "tech_id": "D1-T01",
            "dealer_id": "D1",
            "name": "Ravi",
            "skills": "brakes|general",
            "level_1to3": "2",
            "shift_start_min": "0",
            "shift_end_min": "540",
        }
    ],
    "bays": [{"bay_id": "D1-B01", "dealer_id": "D1", "bay_type": "lift"}],
    "transfer_matrix": [
        {
            "from_id": "D1",
            "to_id": "D2",
            "km": "18",
            "eta_min": "45",
            "fee_inr": "350",
            "reliability": "0.95",
        }
    ],
    "part_fitment": [
        {"part_id": "P1", "make": "Make", "model": "Model", "year_from": "2020", "year_to": "2024"}
    ],
    "interchange": [{"part_a": "P1", "part_b": "P2", "oem_approved": "1"}],
    "dealer_inventory": [
        {
            "location_id": "D1",
            "part_id": "P1",
            "on_hand": "10",
            "reserved": "1",
            "damaged": "1",
            "reorder_point": "2",
            "scope": "common",
        }
    ],
    "repair_orders": [
        {
            "ro_id": "RO-1",
            "dealer_id": "D1",
            "vehicle_id": "V1",
            "job": "Repair",
            "skill": "general",
            "duration_min": "60",
            "bay_types": "general|lift",
            "urgency_1to3": "2",
            "reason": "Scheduled",
            "day_index": "0",
            "date": "2026-12-08",
            "arrival_min": "30",
            "promised_min": "180",
        }
    ],
    "disruptions": [
        {
            "disruption_id": "X1",
            "period": "upcoming",
            "dealer_id": "D1",
            "type": "tech_absent",
            "target_id": "D1-T01",
            "day_index": "0",
            "date": "2026-12-08",
            "start_min": "0",
            "duration_min": "300",
            "cause": "Sick leave",
            "surprise": "0",
        }
    ],
    "ro_parts": [{"ro_id": "RO-1", "part_id": "P1", "qty": "2"}],
    "history_orders": [
        {
            "ro_id": "RO-H1",
            "dealer_id": "D1",
            "vehicle_id": "V1",
            "job": "Repair",
            "urgency_1to3": "2",
            "reason": "Scheduled",
            "date": "2026-12-07",
            "arrival_min": "20",
            "planned_duration_min": "60",
            "actual_duration_min": "75",
            "promised_min": "180",
            "completed_min": "200",
            "late_min": "20",
            "delay_cause": "technician_unavailable",
            "delay_min": "15",
            "disruption_id": "X1",
        },
        {
            "ro_id": "RO-H2",
            "dealer_id": "D1",
            "vehicle_id": "V1",
            "job": "Repair",
            "urgency_1to3": "1",
            "reason": "Scheduled",
            "date": "2026-12-04",
            "arrival_min": "20",
            "planned_duration_min": "60",
            "actual_duration_min": "60",
            "promised_min": "180",
            "completed_min": "170",
            "late_min": "0",
            "delay_cause": "none",
            "delay_min": "0",
            "disruption_id": "",
        },
    ],
}


@pytest.fixture
def tiny_dataset(tmp_path):
    for spec in TABLE_SPECS:
        columns = [column.name for column in spec.model.__table__.columns]
        with (tmp_path / spec.filename).open("w", newline="", encoding="utf-8") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=columns)
            writer.writeheader()
            writer.writerows(TINY_DATASET[spec.table_name])
    return tmp_path


def _read_rows(path):
    with path.open(newline="", encoding="utf-8") as csv_file:
        return list(csv.DictReader(csv_file))


def _write_rows(path, rows):
    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def test_csv_reader_checks_headers_and_keeps_source_row_numbers(tmp_path):
    path = tmp_path / "example.csv"
    path.write_text("first,second\none,two\n", encoding="utf-8")

    result = read_csv(path, ("first", "second"))

    assert result.source_row_count == 1
    assert result.records[0].row_number == 2
    assert result.records[0].values == {"first": "one", "second": "two"}
    assert result.issues == []

    path.write_text("first,unexpected\none,two\n", encoding="utf-8")
    result = read_csv(path, ("first", "second"))
    assert result.source_row_count == 1
    assert result.rejected_rows == {2}
    assert result.issues[0].row_number == 1
    assert "missing headers" in result.issues[0].message


def test_type_conversion_preserves_nullable_and_text_values():
    assert convert_value("7", RepairOrder.__table__.c.duration_min) == 7
    assert convert_value("2026-12-08", RepairOrder.__table__.c.date) == date(2026, 12, 8)
    assert convert_value("0.95", TransferMatrix.__table__.c.reliability) == Decimal("0.95")
    assert convert_value("1", Part.__table__.c.part_id) == "1"
    assert convert_value("brakes|general", Technician.__table__.c.skills) == "brakes|general"
    assert convert_value("", Part.__table__.c.unique_to_dealer) is None


def test_type_conversion_handles_booleans_and_invalid_values():
    from backend.app.db.models import Disruption, Interchange

    assert convert_value("1", Interchange.__table__.c.oem_approved) is True
    assert convert_value("0", Disruption.__table__.c.surprise) is False
    with pytest.raises(ValueConversionError):
        convert_value("2", Interchange.__table__.c.oem_approved)
    with pytest.raises(ValueConversionError):
        convert_value("not-a-date", RepairOrder.__table__.c.date)
    with pytest.raises(ValueConversionError):
        convert_value("", RepairOrder.__table__.c.ro_id)


def test_dataset_validation_converts_nullable_and_fk_values(tiny_dataset):
    plan = prepare_ingestion(tiny_dataset)

    assert plan.valid
    assert plan.total_rejected_rows == 0
    assert plan.tables["parts"].records[0]["unique_to_dealer"] is None
    assert plan.tables["parts"].records[1]["unique_to_dealer"] == "D2"
    assert plan.tables["history_orders"].records[0]["disruption_id"] == "X1"
    assert plan.tables["history_orders"].records[1]["disruption_id"] is None
    assert plan.tables["transfer_matrix"].records[0]["reliability"] == Decimal("0.95")
    assert plan.tables["repair_orders"].records[0]["date"] == date(2026, 12, 8)
    assert plan.tables["disruptions"].records[0]["surprise"] is False


def test_foreign_key_errors_include_file_row_column_and_value(tiny_dataset):
    path = tiny_dataset / "vehicles.csv"
    rows = _read_rows(path)
    rows[0]["home_dealer_id"] = "D404"
    _write_rows(path, rows)

    plan = prepare_ingestion(tiny_dataset)

    issue = next(issue for issue in plan.all_issues if issue.column == "home_dealer_id")
    assert issue.filename == "vehicles.csv"
    assert issue.row_number == 2
    assert issue.value == "D404"
    assert "dealers.dealer_id" in issue.message


def test_duplicate_composite_primary_key_is_rejected(tiny_dataset):
    path = tiny_dataset / "ro_parts.csv"
    rows = _read_rows(path)
    rows.append(dict(rows[0]))
    _write_rows(path, rows)

    plan = prepare_ingestion(tiny_dataset)

    duplicate = next(issue for issue in plan.all_issues if "duplicate primary key" in issue.message)
    assert duplicate.filename == "ro_parts.csv"
    assert duplicate.row_number == 3
    assert duplicate.column == "ro_id,part_id"
    assert plan.tables["ro_parts"].rejected_rows == {3}


def test_inventory_constraints_and_disruption_targets_are_validated(tiny_dataset):
    path = tiny_dataset / "dealer_inventory.csv"
    rows = _read_rows(path)
    rows[0].update(on_hand="2", reserved="2", damaged="1")
    _write_rows(path, rows)

    plan = prepare_ingestion(tiny_dataset)

    assert any("reserved plus damaged" in issue.message for issue in plan.all_issues)
    assert plan.tables["dealer_inventory"].rejected_rows == {2}

    path = tiny_dataset / "dealer_inventory.csv"
    rows = _read_rows(path)
    rows[0].update(on_hand="10", reserved="1", damaged="1")
    _write_rows(path, rows)
    path = tiny_dataset / "disruptions.csv"
    rows = _read_rows(path)
    rows[0]["target_id"] = "D2-T99"
    _write_rows(path, rows)

    plan = prepare_ingestion(tiny_dataset)
    issue = next(issue for issue in plan.all_issues if issue.filename == "disruptions.csv")
    assert issue.column == "target_id"
    assert issue.row_number == 2


def test_dependency_order_respects_model_foreign_keys():
    assert_dependency_order()
    assert TABLE_ORDER == (
        "dealers",
        "parts",
        "vehicles",
        "technicians",
        "bays",
        "transfer_matrix",
        "part_fitment",
        "interchange",
        "dealer_inventory",
        "repair_orders",
        "disruptions",
        "ro_parts",
        "history_orders",
    )


def test_batch_size_respects_table_bind_parameter_limit():
    history_table = HistoryOrder.__table__
    configured_size = safe_batch_size(history_table, DEFAULT_BATCH_SIZE)
    maximum_safe_size = safe_batch_size(history_table, 100000)

    assert configured_size == DEFAULT_BATCH_SIZE
    assert maximum_safe_size * len(history_table.columns) <= POSTGRES_BIND_PARAMETER_LIMIT
    assert (maximum_safe_size + 1) * len(history_table.columns) > POSTGRES_BIND_PARAMETER_LIMIT
    with pytest.raises(ValueError, match="positive integer"):
        safe_batch_size(history_table, 0)


def test_explicit_multirow_insert_compiles_for_pg8000(tiny_dataset):
    plan = prepare_ingestion(tiny_dataset)
    rows = plan.tables["history_orders"].records
    statement = insert(HistoryOrder.__table__).values(rows)

    compiled = statement.compile(dialect=PGDialect_pg8000())

    assert compiled.string.count("VALUES") == 1
    assert len(compiled.params) == len(rows) * len(HistoryOrder.__table__.columns)


def test_cli_batch_size_default_and_progress_flush(monkeypatch):
    args = cli._build_parser().parse_args(["--dry-run"])
    assert args.batch_size == DEFAULT_BATCH_SIZE

    printed = []
    monkeypatch.setattr(
        cli,
        "print",
        lambda *values, **kwargs: printed.append((values, kwargs)),
        raising=False,
    )
    cli._print_progress("batch started")

    assert printed == [(("batch started",), {"flush": True})]


def test_dry_run_does_not_call_database_ingestion(monkeypatch, tiny_dataset, capsys):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("database insertion must not run during a dry run")

    monkeypatch.setattr(cli, "ingest_prepared", fail_if_called)

    result = cli.main(["--data-dir", str(tiny_dataset), "--dry-run"])

    output = capsys.readouterr().out
    assert result == 0
    assert "TOTAL SOURCE ROWS: 16" in output
    assert "TOTAL INSERTED: 0" in output
    assert "Dry run passed. PostgreSQL was not accessed." in output


class FakeResult:
    def __init__(self, value=None):
        self.value = value

    def scalar(self):
        return self.value


class FakeConnection:
    def __init__(
        self,
        tables,
        fail_on=None,
        fail_with=RuntimeError,
        statements=None,
        execution_log=None,
    ):
        self.tables = tables
        self.fail_on = fail_on
        self.fail_with = fail_with
        self.statements = statements if statements is not None else []
        self.execution_log = execution_log if execution_log is not None else []
        self.batch_counts = {}

    def execute(self, statement, parameters=None):
        self.statements.append((statement, parameters))
        if isinstance(statement, TextClause):
            return FakeResult()
        if isinstance(statement, Select):
            table_name = statement.get_final_froms()[0].name
            return FakeResult(len(self.tables.get(table_name, [])))
        if isinstance(statement, Insert):
            table_name = statement.table.name
            assert statement._multi_values
            rows = list(statement._multi_values[0])
            self.tables.setdefault(table_name, []).extend(rows)
            batch_number = self.batch_counts.get(table_name, 0) + 1
            self.batch_counts[table_name] = batch_number
            self.execution_log.append((table_name, rows))
            if self.fail_on == table_name or self.fail_on == (table_name, batch_number):
                raise self.fail_with(f"simulated failure inserting {table_name}")
            return FakeResult(len(rows))
        raise AssertionError(f"unexpected SQL operation: {statement!r}")

    def scalar(self, statement):
        return self.execute(statement).scalar()


class FakeTransaction:
    def __init__(self, engine):
        self.engine = engine

    def __enter__(self):
        self.before = deepcopy(self.engine.tables)
        return FakeConnection(
            self.engine.tables,
            self.engine.fail_on,
            self.engine.fail_with,
            self.engine.statements,
            self.engine.execution_log,
        )

    def __exit__(self, exc_type, exc_value, traceback):
        if exc_type is not None:
            self.engine.tables.clear()
            self.engine.tables.update(self.before)
        return False


class FakeEngine:
    def __init__(self, tables=None, fail_on=None, fail_with=RuntimeError):
        self.tables = tables if tables is not None else {}
        self.fail_on = fail_on
        self.fail_with = fail_with
        self.statements = []
        self.execution_log = []

    def begin(self):
        return FakeTransaction(self)


def test_transaction_rolls_back_all_inserted_tables_on_failure(tiny_dataset):
    plan = prepare_ingestion(tiny_dataset)
    engine = FakeEngine(fail_on="repair_orders")

    with pytest.raises(RuntimeError, match="simulated failure"):
        ingest_prepared(plan, engine=engine)

    assert engine.tables == {}


def test_multi_row_batches_report_progress_and_set_local_timeouts(tiny_dataset):
    plan = prepare_ingestion(tiny_dataset)
    engine = FakeEngine()
    progress = []

    inserted = ingest_prepared(
        plan,
        engine=engine,
        batch_size=1,
        progress=progress.append,
    )

    assert sum(inserted.values()) == 16
    assert len(engine.execution_log) == 16
    assert all(len(rows) == 1 for _, rows in engine.execution_log)
    assert any("history_orders batch 1/2 starting" in item for item in progress)
    assert any("history_orders batch 2/2 completed" in item for item in progress)
    assert all("elapsed" in item or "total" in item for item in progress)
    assert "set_config('lock_timeout'" in str(engine.statements[0][0])
    assert "pg_advisory_xact_lock" in str(engine.statements[1][0])
    assert engine.statements[0][1] == {
        "lock_timeout": "30s",
        "statement_timeout": "120s",
        "idle_timeout": "5min",
    }


def test_keyboard_interrupt_rolls_back_the_whole_transaction(tiny_dataset):
    plan = prepare_ingestion(tiny_dataset)
    engine = FakeEngine(fail_on=("history_orders", 2), fail_with=KeyboardInterrupt)

    with pytest.raises(KeyboardInterrupt):
        ingest_prepared(plan, engine=engine, batch_size=1)

    assert engine.tables == {}


def test_successful_ingestion_reports_inserted_counts(tiny_dataset):
    plan = prepare_ingestion(tiny_dataset)
    engine = FakeEngine()

    inserted = ingest_prepared(plan, engine=engine)

    assert inserted == {
        spec.table_name: len(TINY_DATASET[spec.table_name]) for spec in TABLE_SPECS
    }
    assert sum(inserted.values()) == 16
    assert "TOTAL INSERTED: 16" in format_report(plan, inserted)


def test_existing_data_refuses_duplicate_initial_load(tiny_dataset):
    plan = prepare_ingestion(tiny_dataset)
    engine = FakeEngine(tables={"dealers": [{"dealer_id": "EXISTING"}]})

    with pytest.raises(ExistingDataError, match="dealers=1"):
        ingest_prepared(plan, engine=engine)

    assert engine.tables == {"dealers": [{"dealer_id": "EXISTING"}]}
