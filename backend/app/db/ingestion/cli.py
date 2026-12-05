"""Command-line entry point for validating or importing generated CSV datasets."""
import argparse
import sys
from time import perf_counter

from .errors import ExistingDataError, IngestionValidationError
from .loader import (
    DEFAULT_BATCH_SIZE,
    format_report,
    ingest_prepared,
    prepare_ingestion,
)


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def _print_progress(message: str) -> None:
    print(message, flush=True)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        default="data/generated",
        help="directory containing the 13 generated CSV files",
    )
    parser.add_argument(
        "--batch-size",
        type=_positive_int,
        default=DEFAULT_BATCH_SIZE,
        help=f"maximum rows per INSERT batch (default: {DEFAULT_BATCH_SIZE})",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="validate only; do not connect to PostgreSQL")
    mode.add_argument("--execute", action="store_true", help="request the initial transactional import")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    started = perf_counter()
    plan = prepare_ingestion(args.data_dir)
    print(format_report(plan, elapsed_seconds=perf_counter() - started))

    if plan.all_issues:
        print("\nValidation issues:", file=sys.stderr)
        for issue in plan.all_issues:
            print(f"  {issue}", file=sys.stderr)
        return 1

    if args.dry_run:
        print("\nDry run passed. PostgreSQL was not accessed.")
        return 0

    if not sys.stdin.isatty():
        print(
            "Import refused: --execute requires an interactive confirmation. "
            "Run it in a terminal and type IMPORT when prompted.",
            file=sys.stderr,
        )
        return 2

    confirmation = input(
        "\nThis will insert the initial source snapshot into empty tables. "
        "Type IMPORT to continue: "
    )
    if confirmation != "IMPORT":
        print("Import cancelled; no data was written.")
        return 2

    started = perf_counter()
    try:
        inserted_counts = ingest_prepared(
            plan,
            batch_size=args.batch_size,
            progress=_print_progress,
        )
    except ExistingDataError as exc:
        print(f"Import refused: {exc}", file=sys.stderr)
        return 2
    except IngestionValidationError as exc:
        print(f"Import refused:\n{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print(
            "Import interrupted; the active transaction was rolled back.",
            file=sys.stderr,
            flush=True,
        )
        return 130
    except Exception as exc:
        print(
            f"Import failed; the database transaction was rolled back: "
            f"{type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 1

    print(
        "\n"
        + format_report(
            plan,
            inserted_counts=inserted_counts,
            elapsed_seconds=perf_counter() - started,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
