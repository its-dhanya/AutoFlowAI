"""Run a live Cloud SQL connectivity check without creating or changing schema."""
import sys

from .connection import test_connection


def main() -> int:
    try:
        test_connection()
    except Exception as exc:
        print(
            f"Cloud SQL connectivity check failed: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 1
    print("Cloud SQL connectivity check passed: SELECT 1 returned 1.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
