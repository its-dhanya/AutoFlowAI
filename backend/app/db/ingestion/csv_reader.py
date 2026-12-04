"""CSV header and row-shape validation."""
import csv
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ValidationIssue


@dataclass(frozen=True)
class CsvRecord:
    row_number: int
    values: dict[str, str | None]
    issues: tuple[ValidationIssue, ...] = ()


@dataclass
class CsvReadResult:
    source_row_count: int
    records: list[CsvRecord] = field(default_factory=list)
    issues: list[ValidationIssue] = field(default_factory=list)
    rejected_rows: set[int] = field(default_factory=set)


def read_csv(path: Path, expected_columns: tuple[str, ...]) -> CsvReadResult:
    filename = path.name
    try:
        source = path.open("r", newline="", encoding="utf-8-sig")
    except OSError as exc:
        return CsvReadResult(
            source_row_count=0,
            issues=[
                ValidationIssue(
                    filename,
                    1,
                    "<file>",
                    str(path),
                    f"could not read CSV: {exc}",
                )
            ],
        )

    with source:
        reader = csv.DictReader(source)
        headers = reader.fieldnames
        if headers is None:
            return CsvReadResult(
                source_row_count=0,
                issues=[
                    ValidationIssue(
                        filename,
                        1,
                        "<header>",
                        None,
                        "CSV is empty and has no header row",
                    )
                ],
            )

        duplicates = sorted({header for header in headers if headers.count(header) > 1})
        missing = sorted(set(expected_columns) - set(headers))
        unexpected = sorted(set(headers) - set(expected_columns))
        if duplicates or missing or unexpected:
            source_row_count = sum(1 for _ in reader)
            details = []
            if duplicates:
                details.append(f"duplicate headers: {duplicates}")
            if missing:
                details.append(f"missing headers: {missing}")
            if unexpected:
                details.append(f"unexpected headers: {unexpected}")
            issue = ValidationIssue(
                filename,
                1,
                "<header>",
                headers,
                "CSV headers do not match ORM columns (" + "; ".join(details) + ")",
            )
            return CsvReadResult(
                source_row_count=source_row_count,
                issues=[issue],
                rejected_rows=set(range(2, source_row_count + 2)),
            )

        result = CsvReadResult(source_row_count=0)
        for row_number, raw_row in enumerate(reader, start=2):
            result.source_row_count += 1
            row_issues = []
            values = {name: raw_row.get(name) for name in expected_columns}

            extras = raw_row.get(None)
            if extras is not None:
                row_issues.append(
                    ValidationIssue(
                        filename,
                        row_number,
                        "<extra fields>",
                        extras,
                        "row has more values than the header",
                    )
                )
            for column, value in values.items():
                if value is None:
                    row_issues.append(
                        ValidationIssue(
                            filename,
                            row_number,
                            column,
                            None,
                            "row is missing a value for this column",
                        )
                    )
            result.records.append(
                CsvRecord(row_number=row_number, values=values, issues=tuple(row_issues))
            )
            if row_issues:
                result.issues.extend(row_issues)
                result.rejected_rows.add(row_number)
        return result
