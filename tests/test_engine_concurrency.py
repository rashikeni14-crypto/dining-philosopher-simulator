"""Concurrency, mutual exclusion, deadlock, starvation, and recovery tests."""

from __future__ import annotations

import csv
import io
import json
import time

import pytest

from engine import (
    COURSE_NAME,
    STUDENT_NAME,
    STUDENT_SRN,
    DiningPhilosophersEngine,
    PhilosopherState,
    SimulationConfig,
    SyncMode,
)


def _wait_until(predicate, timeout_s: float = 3.0, interval_s: float = 0.04) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval_s)
    return predicate()


@pytest.mark.parametrize(
    "mode",
    [
        SyncMode.RESOURCE_HIERARCHY,
        SyncMode.WAITER_SEMAPHORE,
        SyncMode.TANENBAUM_MONITOR,
    ],
)
@pytest.mark.parametrize("n", [3, 5, 8])
def test_safe_modes_deadlock_free_and_mutual_exclusion(mode: SyncMode, n: int) -> None:
    """Safe strategies must enforce fork mutual exclusion and make progress without deadlock."""
    cfg = SimulationConfig(
        mode=mode,
        num_philosophers=n,
        think_time_ms=10,
        eat_time_ms=15,
        time_to_die_ms=3000,
        speed=2.0,
    )
    engine = DiningPhilosophersEngine(cfg)
    engine.start()
    try:
        all_ate = _wait_until(
            lambda: all(p["meals_eaten"] >= 1 for p in engine.get_snapshot()["philosophers"]),
            timeout_s=3.5,
        )
        snap = engine.get_snapshot()
        assert all_ate, f"Not all philosophers ate in {mode.value} (N={n}): {snap['philosophers']}"
        assert snap["status"]["overlap_violations"] == 0
        assert snap["status"]["deadlock_detected"] is False
    finally:
        engine.stop()


def test_tanenbaum_monitor_starvation_free_under_zero_think() -> None:
    """Even with 0ms think time, FIFO aging prevents neighbor starvation."""
    cfg = SimulationConfig(
        mode=SyncMode.TANENBAUM_MONITOR,
        num_philosophers=5,
        think_time_ms=0,
        eat_time_ms=20,
        time_to_die_ms=1500,
        speed=2.0,
    )
    engine = DiningPhilosophersEngine(cfg)
    engine.start()
    try:
        progressed = _wait_until(
            lambda: all(p["meals_eaten"] >= 3 for p in engine.get_snapshot()["philosophers"]),
            timeout_s=3.5,
        )
        snap = engine.get_snapshot()
        assert progressed, f"Expected all philosophers >= 3 meals: {snap['philosophers']}"
        assert snap["status"]["overlap_violations"] == 0
        assert snap["status"]["deadlock_detected"] is False
        assert snap["status"]["starvation_events"] == 0
        assert snap["summary"]["fairness_index"] >= 0.85
    finally:
        engine.stop()


def test_naive_mutex_force_deadlock_and_live_mode_recovery() -> None:
    """Force-deadlock creates circular wait detected by monitor; live switch recovers."""
    cfg = SimulationConfig(
        mode=SyncMode.NAIVE_MUTEX,
        num_philosophers=5,
        think_time_ms=30,
        eat_time_ms=30,
        time_to_die_ms=4000,
        speed=1.0,
    )
    engine = DiningPhilosophersEngine(cfg)
    engine.start()
    try:
        engine.force_deadlock()
        detected = _wait_until(lambda: engine.deadlock_detected, timeout_s=2.5)
        assert detected, "Background monitor failed to detect forced circular-wait deadlock"

        snap_dl = engine.get_snapshot()
        assert snap_dl["status"]["overlap_violations"] == 0
        assert any(a["kind"] == "DEADLOCK" for a in snap_dl["alerts"])
        meals_while_deadlocked = snap_dl["summary"]["total_meals"]

        # Switch live without restarting
        engine.set_mode(SyncMode.TANENBAUM_MONITOR)
        recovered = _wait_until(
            lambda: (
                not engine.deadlock_detected
                and engine.get_snapshot()["summary"]["total_meals"] >= meals_while_deadlocked + 5
            ),
            timeout_s=3.0,
        )
        assert recovered, "Engine did not recover and resume eating after live mode switch"
        assert engine.overlap_violations == 0
    finally:
        engine.stop()


def test_starvation_detector_flags_starved_philosophers() -> None:
    """Monitor marks hungry philosophers STARVED when wait exceeds time_to_die_ms."""
    cfg = SimulationConfig(
        mode=SyncMode.NAIVE_MUTEX,
        num_philosophers=4,
        think_time_ms=20,
        eat_time_ms=20,
        time_to_die_ms=220,
        speed=1.0,
    )
    engine = DiningPhilosophersEngine(cfg)
    engine.start()
    try:
        engine.force_deadlock()
        starved = _wait_until(
            lambda: engine.get_snapshot()["status"]["starvation_events"] > 0,
            timeout_s=2.5,
        )
        assert starved, "Starvation detector did not flag starved philosophers during deadlock"
        snap = engine.get_snapshot()
        assert any(p["state"] == PhilosopherState.STARVED.value for p in snap["philosophers"])
    finally:
        engine.stop()


def test_pause_step_and_resume() -> None:
    """Pause halts meal progression, step advances, and resume restores continuous execution."""
    cfg = SimulationConfig(
        mode=SyncMode.RESOURCE_HIERARCHY,
        num_philosophers=5,
        think_time_ms=25,
        eat_time_ms=25,
        time_to_die_ms=3000,
        speed=2.0,
    )
    engine = DiningPhilosophersEngine(cfg)
    engine.start()
    try:
        assert _wait_until(lambda: engine.get_snapshot()["summary"]["total_meals"] >= 3, timeout_s=2.0)
        engine.pause()
        time.sleep(0.12)
        paused_meals = engine.get_snapshot()["summary"]["total_meals"]
        time.sleep(0.25)
        assert engine.get_snapshot()["summary"]["total_meals"] == paused_meals

        # Step advances phases while paused
        for _ in range(4):
            engine.step()
            time.sleep(0.08)

        engine.resume()
        resumed = _wait_until(
            lambda: engine.get_snapshot()["summary"]["total_meals"] > paused_meals,
            timeout_s=2.0,
        )
        assert resumed
    finally:
        engine.stop()


def test_exports_include_student_attribution() -> None:
    """JSON and CSV telemetry exports must include Student Name, SRN, and Course."""
    engine = DiningPhilosophersEngine()
    engine.start()
    try:
        time.sleep(0.15)
        json_data = json.loads(engine.export_json_report())
        assert json_data["student_attribution"]["name"] == STUDENT_NAME
        assert json_data["student_attribution"]["srn"] == STUDENT_SRN
        assert json_data["student_attribution"]["course"] == COURSE_NAME

        csv_text = engine.export_csv_report()
        rows = list(csv.reader(io.StringIO(csv_text)))
        flat = {r[0]: r[1] for r in rows if len(r) >= 2}
        assert flat["Student Name"] == STUDENT_NAME
        assert flat["Student SRN"] == STUDENT_SRN
        assert flat["Course"] == COURSE_NAME
    finally:
        engine.stop()
