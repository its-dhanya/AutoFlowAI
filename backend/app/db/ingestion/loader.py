"""Prepare and atomically insert the initial generated source-data snapshot."""
from math import ceil
from pathlib import Path
from time import perf_counter
from typing import Callable

from sqlalchemy import func, insert, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.schema import Table

from ..connection import get_engine
from .csv_reader import CsvRecord, read_csv
from .errors import ExistingDataError, IngestionValidationError, ValidationIssue
from .schema import TABLE_ORDER, TABLE_SPECS
from .type_conversion import ValueConversionError, convert_value
from .validation import IngestionPlan, TableData, assert_dependency_order, validate_tables


_PROJECT_ROOT = Path(__file__).resolve().parents[4]
_INITIAL_LOAD_LOCK_NAMESPACE = 1096100684
_INITIAL_LOAD_LOCK_ID = 1
DEFAULT_BATCH_SIZE = 300

# Conservative limit below PostgreSQL's 32,767 signed Bind-protocol parameter cap.
POSTGRES_BIND_PARAMETER_LIMIT = 32700

# Transaction-local safeguards: a 30-second lock timeout, 120-second statement
# timeout, and 5-minute idle-in-transaction timeout.
_LOCK_TIMEOUT = "30s"
_STATEMENT_TIMEOUT = "120s"
_IDLE_IN_TRANSACTION_TIMEOUT = "5min"


def safe_batch_size(table: Table, requested_batch_size: int = DEFAULT_BATCH_SIZE) -> int:
    """Return a positive batch size that stays within PostgreSQL bind limits."""
    if requested_batch_size < 1:
        raise ValueError("batch size must be a positive integer")

    column_count = len(table.columns)
    if column_count < 1:
        raise ValueError(f"cannot insert into {table.name}: table has no columns")

    max_rows = POSTGRES_BIND_PARAMETER_LIMIT // column_count
    if max_rows < 1:
        raise ValueError(
            f"cannot safely insert into {table.name}: {column_count} columns exceed "
            f"the {POSTGRES_BIND_PARAMETER_LIMIT}-parameter statement limit"
        )
    return min(requested_batch_size, max_rows)


def prepare_ingestion(data_dir: str | Path | None = None) -> IngestionPlan:
    """Read, convert, and validate every expected CSV without contacting PostgreSQL."""
    source_dir = Path(data_dir) if data_dir is not None else _PROJECT_ROOT / "data" / "generated"
    assert_dependency_order()

    tables = {}
    plan = IngestionPlan(tables=tables)
    expected_files = {spec.filename for spec in TABLE_SPECS}
    try:
        actual_files = {path.name for path in source_dir.glob("*.csv")}
    except OSError as exc:
        plan.issues.append(
            ValidationIssue(
                str(source_dir),
                1,
                "<directory>",
                str(source_dir),
                f"could not inspect data directory: {exc}",
            )
        )
        return plan

    for extra_file in sorted(actual_files - expected_files):
        plan.issues.append(
            ValidationIssue(
                extra_file,
                1,
                "<file>",
                extra_file,
                "CSV file has no explicit ORM table mapping",
            )
        )

    for spec in TABLE_SPECS:
        table = TableData(spec=spec)
        tables[spec.table_name] = table
        expected_columns = tuple(column.name for column in spec.model.__table__.columns)
        csv_result = read_csv(source_dir / spec.filename, expected_columns)
        table.source_row_count = csv_result.source_row_count
        table.issues.extend(csv_result.issues)
        table.rejected_rows.update(csv_result.rejected_rows)

        for csv_record in csv_result.records:
            if csv_record.issues:
                continue

            converted = {}
            row_issues = []
            for column in spec.model.__table__.columns:
                raw_value = csv_record.values[column.name]
                try:
                    converted[column.name] = convert_value(raw_value, column)
                except ValueConversionError as exc:
                    row_issues.append(
                        ValidationIssue(
                            spec.filename,
                            csv_record.row_number,
                            column.name,
                            raw_value,
                            str(exc),
                        )
                    )

            if row_issues:
                table.issues.extend(row_issues)
                table.rejected_rows.add(csv_record.row_number)
                continue

            table.candidates.append(
                CsvRecord(row_number=csv_record.row_number, values=converted)
            )

    validate_tables(tables)
    return plan


def ingest_prepared(
    plan: IngestionPlan,
    engine: Engine | None = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    progress: Callable[[str], None] | None = None,
) -> dict[str, int]:
    """Insert atomically with bounded batches and transaction-local timeouts."""
    if not plan.valid:
        raise IngestionValidationError(plan.all_issues)
    if batch_size < 1:
        raise ValueError("batch size must be a positive integer")

    target_engine = engine or get_engine()
    inserted_counts = {}
    import_started = perf_counter()

    def report(message: str) -> None:
        if progress is not None:
            progress(message)

    with target_engine.begin() as connection:
        connection.execute(
            text(
                "SELECT "
                "set_config('lock_timeout', :lock_timeout, true), "
                "set_config('statement_timeout', :statement_timeout, true), "
                "set_config("
                "'idle_in_transaction_session_timeout', "
                ":idle_timeout, true)"
            ),
            {
                "lock_timeout": _LOCK_TIMEOUT,
                "statement_timeout": _STATEMENT_TIMEOUT,
                "idle_timeout": _IDLE_IN_TRANSACTION_TIMEOUT,
            },
        ).scalar()
        connection.execute(
            text("SELECT pg_advisory_xact_lock(:namespace, :lock_id)"),
            {
                "namespace": _INITIAL_LOAD_LOCK_NAMESPACE,
                "lock_id": _INITIAL_LOAD_LOCK_ID,
            },
        )

        existing_counts = {
            spec.table_name: connection.scalar(
                select(func.count()).select_from(spec.model.__table__)
            )
            for spec in TABLE_SPECS
        }
        existing_counts = {
            table_name: count
            for table_name, count in existing_counts.items()
            if count
        }
        if existing_counts:
            raise ExistingDataError(existing_counts)

        for table_name in TABLE_ORDER:
            table_data = plan.tables[table_name]
            spec = table_data.spec
            rows = table_data.records
            table_started = perf_counter()
            effective_batch_size = safe_batch_size(spec.model.__table__, batch_size)
            batch_count = ceil(len(rows) / effective_batch_size) if rows else 0
            report(
                f"Starting {table_name}: {len(rows)} rows in {batch_count} batches "
                f"(batch size {effective_batch_size}; "
                f"elapsed {perf_counter() - import_started:.1f}s)"
            )

            for batch_index, offset in enumerate(
                range(0, len(rows), effective_batch_size),
                start=1,
            ):
                batch = rows[offset : offset + effective_batch_size]
                batch_started = perf_counter()
                first_row = offset + 1
                last_row = offset + len(batch)
                report(
                    f"  {table_name} batch {batch_index}/{batch_count} starting "
                    f"(rows {first_row}-{last_row}/{len(rows)}; "
                    f"elapsed {perf_counter() - import_started:.1f}s)"
                )
                # Passing values on the Insert statement emits one multi-row
                # VALUES statement rather than pg8000's per-row executemany loop.
                connection.execute(insert(spec.model.__table__).values(batch))
                report(
                    f"  {table_name} batch {batch_index}/{batch_count} completed "
                    f"({len(batch)} rows in {perf_counter() - batch_started:.2f}s; "
                    f"table {perf_counter() - table_started:.1f}s; "
                    f"total {perf_counter() - import_started:.1f}s)"
                )

            actual_count = connection.scalar(
                select(func.count()).select_from(spec.model.__table__)
            )
            if actual_count != table_data.source_row_count:
                raise RuntimeError(
                    f"Inserted count verification failed for {table_data.spec.filename}: "
                    f"expected {table_data.source_row_count}, found {actual_count}"
                )
            inserted_counts[table_name] = actual_count
            report(
                f"Completed {table_name}: verified {actual_count} rows "
                f"(table {perf_counter() - table_started:.1f}s; "
                f"total {perf_counter() - import_started:.1f}s)"
            )

    return inserted_counts


def format_report(
    plan: IngestionPlan,
    inserted_counts: dict[str, int] | None = None,
    elapsed_seconds: float = 0.0,
) -> str:
    inserted_counts = inserted_counts or {}
    lines = [
        f"{'TABLE':<22} {'SOURCE':>8} {'INSERTED':>10} {'REJECTED':>9}  STATUS",
        "-" * 66,
    ]
    for table_name in TABLE_ORDER:
        table = plan.tables[table_name]
        inserted = inserted_counts.get(table_name, 0)
        status = "INVALID" if table.issues else (
            "INSERTED" if table_name in inserted_counts else "VALIDATED"
        )
        lines.append(
            f"{table_name:<22} {table.source_row_count:>8} {inserted:>10} "
            f"{len(table.rejected_rows):>9}  {status}"
        )

    lines.extend(
        [
            "-" * 66,
            f"TOTAL SOURCE ROWS: {plan.total_source_rows}",
            f"TOTAL INSERTED: {sum(inserted_counts.values())}",
            f"TOTAL REJECTED: {plan.total_rejected_rows}",
            f"EXECUTION DURATION: {elapsed_seconds:.2f}s",
        ]
    )
    return "\n".join(lines)
