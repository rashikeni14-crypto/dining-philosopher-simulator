"""CLI entry point for running a quick headless simulation demo with startup banner."""

from __future__ import annotations

import argparse
import time

from .config import format_cli_banner
from .models import SimulationConfig, SyncMode
from .simulator import DiningPhilosophersEngine


def main() -> None:
    parser = argparse.ArgumentParser(description="Dining Philosophers CLI Simulator")
    parser.add_argument(
        "--mode",
        choices=[m.value for m in SyncMode],
        default=SyncMode.TANENBAUM_MONITOR.value,
        help="Synchronization strategy",
    )
    parser.add_argument("--philosophers", "-n", type=int, default=5, help="Philosopher count (3..10)")
    parser.add_argument("--seconds", "-t", type=float, default=3.0, help="Run duration in seconds")
    args = parser.parse_args()

    print(format_cli_banner())
    engine = DiningPhilosophersEngine(
        SimulationConfig(
            mode=SyncMode(args.mode),
            num_philosophers=args.philosophers,
            think_time_ms=150,
            eat_time_ms=150,
            time_to_die_ms=2000,
            speed=1.0,
        )
    )
    engine.start()
    try:
        time.sleep(args.seconds)
        snap = engine.get_snapshot()
        print(f"\nMode: {snap['config']['mode']} | Total Meals: {snap['summary']['total_meals']}")
        print(
            f"Avg Wait: {snap['summary']['avg_wait_ms']} ms | "
            f"Max Wait: {snap['summary']['max_wait_ms']} ms | "
            f"Fairness: {snap['summary']['fairness_index']} | "
            f"Overlap Violations: {snap['status']['overlap_violations']}"
        )
        for p in snap["philosophers"]:
            print(
                f"  P{p['id']} ({p['name']:10s}): state={p['state']:8s} "
                f"meals={p['meals_eaten']:3d} avg_wait={p['avg_wait_ms']:6.1f}ms"
            )
    finally:
        engine.stop()


if __name__ == "__main__":
    main()
