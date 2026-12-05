"""Command-line controls for the live repair-order simulator."""
import argparse
import logging
import threading

from ..db.connection import get_session_factory, shutdown_database
from .service import BackgroundSimulator, create_live_order


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Live repair-order simulator")
    commands = parser.add_subparsers(dest="command", required=True)

    once = commands.add_parser("once", help="generate one live repair order")
    once.add_argument("--idempotency-key")

    run = commands.add_parser("run", help="generate live orders continuously")
    run.add_argument("--interval-seconds", type=float)
    return parser


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = _parser().parse_args()
    if args.command == "once":
        try:
            with get_session_factory()() as session:
                result = create_live_order(
                    session,
                    idempotency_key=args.idempotency_key,
                )
                print(f"{'Created' if result.created else 'Already exists'} {result.order.ro_id}")
        finally:
            shutdown_database()
        return

    simulator = BackgroundSimulator()
    simulator.start(args.interval_seconds)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        print("Pausing live repair-order generation.")
    finally:
        simulator.pause()
        simulator.shutdown()
        shutdown_database()


if __name__ == "__main__":
    main()
