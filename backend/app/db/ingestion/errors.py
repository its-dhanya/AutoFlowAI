"""Shared ingestion errors and row-level validation issues."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ValidationIssue:
    filename: str
    row_number: int
    column: str
    value: object
    message: str

    def __str__(self) -> str:
        return (
            f"{self.filename}: row {self.row_number}, column {self.column}, "
            f"value={self.value!r}: {self.message}"
        )


class IngestionValidationError(ValueError):
    def __init__(self, issues: list[ValidationIssue]):
        self.issues = issues
        super().__init__("\n".join(str(issue) for issue in issues))


class ExistingDataError(RuntimeError):
    def __init__(self, existing_counts: dict[str, int]):
        self.existing_counts = existing_counts
        details = ", ".join(
            f"{table}={count}" for table, count in existing_counts.items() if count
        )
        super().__init__(
            "Initial load refused because source tables already contain data: " + details
        )
