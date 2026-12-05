"""Validate parsed rows, keys, foreign keys, inventory and disruption targets."""
from dataclasses import dataclass, field
from types import SimpleNamespace

from ..models import Disruption, validate_disruption_target
from .csv_reader import CsvRecord
from .errors import ValidationIssue
from .schema import TABLE_ORDER, TABLE_SPECS, TableSpec


@dataclass
class TableData:
    spec: TableSpec
    source_row_count: int = 0
    candidates: list[CsvRecord] = field(default_factory=list)
    records: list[dict] = field(default_factory=list)
    row_numbers: list[int] = field(default_factory=list)
    rejected_rows: set[int] = field(default_factory=set)
    issues: list[ValidationIssue] = field(default_factory=list)


@dataclass
class IngestionPlan:
    tables: dict[str, TableData]
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.issues and all(not table.issues for table in self.tables.values())

    @property
    def all_issues(self) -> list[ValidationIssue]:
        return [
            issue
            for table in self.tables.values()
            for issue in table.issues
        ] + self.issues

    @property
    def total_source_rows(self) -> int:
        return sum(table.source_row_count for table in self.tables.values())

    @property
    def total_rejected_rows(self) -> int:
        return sum(len(table.rejected_rows) for table in self.tables.values())


def _issue(
    table: TableData,
    record: CsvRecord,
    column: str,
    value: object,
    message: str,
) -> ValidationIssue:
    return ValidationIssue(
        table.spec.filename,
        record.row_number,
        column,
        value,
        message,
    )


def _validate_inventory(table: TableData, record: CsvRecord, values: dict) -> list[ValidationIssue]:
    if table.spec.table_name != "dealer_inventory":
        return []

    issues = []
    quantity_columns = ("on_hand", "reserved", "damaged", "reorder_point")
    for column in quantity_columns:
        value = values[column]
        if value < 0:
            issues.append(_issue(table, record, column, value, "inventory quantity must be nonnegative"))

    if values["reserved"] + values["damaged"] > values["on_hand"]:
        issues.append(
            _issue(
                table,
                record,
                "reserved",
                {
                    "on_hand": values["on_hand"],
                    "reserved": values["reserved"],
                    "damaged": values["damaged"],
                },
                "reserved plus damaged quantity cannot exceed on_hand",
            )
        )
    return issues


def validate_tables(tables: dict[str, TableData]) -> None:
    """Validate keys and references in load order, retaining no invalid records."""
    known_values: dict[tuple[str, str], set[object]] = {}
    accepted_by_model: dict[type, dict[tuple[object, ...], dict]] = {}

    for spec in TABLE_SPECS:
        table = tables[spec.table_name]
        model_table = spec.model.__table__
        primary_key_columns = tuple(model_table.primary_key.columns)
        seen_primary_keys = set()
        accepted = []
        accepted_row_numbers = []

        for record in table.candidates:
            row_issues = []
            values = record.values
            primary_key = tuple(values[column.name] for column in primary_key_columns)
            if primary_key in seen_primary_keys:
                row_issues.append(
                    _issue(
                        table,
                        record,
                        ",".join(column.name for column in primary_key_columns),
                        primary_key,
                        "duplicate primary key",
                    )
                )

            for column in model_table.columns:
                value = values[column.name]
                for foreign_key in column.foreign_keys:
                    target_table = foreign_key.column.table.name
                    target_column = foreign_key.column.name
                    if value is not None and value not in known_values.get(
                        (target_table, target_column), set()
                    ):
                        row_issues.append(
                            _issue(
                                table,
                                record,
                                column.name,
                                value,
                                f"foreign-key target {target_table}.{target_column} was not found",
                            )
                        )

            row_issues.extend(_validate_inventory(table, record, values))
            if row_issues:
                table.issues.extend(row_issues)
                table.rejected_rows.add(record.row_number)
                continue

            seen_primary_keys.add(primary_key)
            accepted.append(values)
            accepted_row_numbers.append(record.row_number)
            accepted_by_model.setdefault(spec.model, {})[primary_key] = values
            for column in primary_key_columns:
                known_values.setdefault((spec.table_name, column.name), set()).add(
                    values[column.name]
                )

        table.records = accepted
        table.row_numbers = accepted_row_numbers

    disruption_table = tables["disruptions"]
    target_lookup = {}
    for model, records in accepted_by_model.items():
        target_lookup[model] = {
            key: SimpleNamespace(**values) for key, values in records.items()
        }

    class InMemorySession:
        def get(self, model, identity):
            primary_key = tuple(model.__table__.primary_key.columns)
            key = identity if len(primary_key) > 1 else (identity,)
            return target_lookup.get(model, {}).get(tuple(key))

    lookup_session = InMemorySession()
    valid_disruptions = []
    valid_disruption_rows = []
    for values, row_number in zip(
        disruption_table.records,
        disruption_table.row_numbers,
    ):
        record = CsvRecord(row_number=row_number, values=values)
        try:
            validate_disruption_target(lookup_session, Disruption(**values))
        except ValueError as exc:
            column = "type" if "Unsupported disruption type" in str(exc) else "target_id"
            issue = _issue(
                disruption_table,
                record,
                column,
                values[column],
                str(exc),
            )
            disruption_table.issues.append(issue)
            disruption_table.rejected_rows.add(row_number)
            continue
        valid_disruptions.append(values)
        valid_disruption_rows.append(row_number)

    disruption_table.records = valid_disruptions
    disruption_table.row_numbers = valid_disruption_rows


def assert_dependency_order() -> None:
    """Raise if a declared FK points to a table not loaded earlier."""
    positions = {table_name: index for index, table_name in enumerate(TABLE_ORDER)}
    for spec in TABLE_SPECS:
        for column in spec.model.__table__.columns:
            for foreign_key in column.foreign_keys:
                target = foreign_key.column.table.name
                if positions[target] >= positions[spec.table_name]:
                    raise RuntimeError(
                        f"Invalid ingestion order: {spec.table_name} depends on {target}"
                    )
