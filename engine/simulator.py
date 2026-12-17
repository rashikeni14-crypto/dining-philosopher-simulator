"""Genuine multithreaded Dining Philosophers engine with live mode switching and deadlock/starvation monitoring."""

from __future__ import annotations

import csv
import io
import json
import random
import threading
import time
from collections import deque
from typing import Any

from .config import (
    DEFAULT_EAT_TIME_MS,
    DEFAULT_PHILOSOPHERS,
    DEFAULT_SPEED,
    DEFAULT_THINK_TIME_MS,
    DEFAULT_TIME_TO_DIE_MS,
    MAX_PHILOSOPHERS,
    MIN_PHILOSOPHERS,
    get_student_attribution,
)
from .models import (
    MODE_METADATA,
    DiagnosticAlert,
    EventEntry,
    ForkStatus,
    PhilosopherState,
    PhilosopherStatus,
    SimulationConfig,
    SyncMode,
)

PHILOSOPHER_NAMES = [
    "Aristotle",
    "Plato",
    "Socrates",
    "Descartes",
    "Kant",
    "Spinoza",
    "Locke",
    "Hume",
    "Leibniz",
    "Hypatia",
]

LOCK_POLL_S = 0.03
MONITOR_POLL_S = 0.04
MAX_EVENT_LOG = 180


class DiningPhilosophersEngine:
    """Thread-safe simulator supporting 4 live-switchable synchronization strategies."""

    def __init__(self, config: SimulationConfig | None = None, auto_start: bool = False) -> None:
        self._config = config or SimulationConfig(
            mode=SyncMode.TANENBAUM_MONITOR,
            num_philosophers=DEFAULT_PHILOSOPHERS,
            think_time_ms=DEFAULT_THINK_TIME_MS,
            eat_time_ms=DEFAULT_EAT_TIME_MS,
            time_to_die_ms=DEFAULT_TIME_TO_DIE_MS,
            speed=DEFAULT_SPEED,
        )
        self._validate_config(self._config)

        # Master state lock: NEVER held across blocking acquire/wait/sleep calls.
        self._state_lock = threading.RLock()
        self._control_cond = threading.Condition(self._state_lock)

        self._running = False
        self._paused = False
        self._stop_requested = False
        self._epoch = 0

        self._started_at = time.monotonic()
        self._pause_started_at: float | None = None
        self._total_paused_s = 0.0

        self._events: deque[EventEntry] = deque(maxlen=MAX_EVENT_LOG)
        self._event_seq = 0
        self._alerts: deque[DiagnosticAlert] = deque(maxlen=50)
        self._alert_seq = 0

        self._overlap_violations = 0
        self._deadlock_detected = False
        self._deadlock_episodes = 0
        self._total_starvation_events = 0
        self._total_lock_acquisitions = 0
        self._total_contentions = 0

        self._force_deadlock_active = False
        self._deadlock_barrier: threading.Barrier | None = None

        self._worker_threads: list[threading.Thread] = []
        self._monitor_thread: threading.Thread | None = None

        self._init_table_primitives(self._config.num_philosophers)

        if auto_start:
            self.start()

    @staticmethod
    def _validate_config(cfg: SimulationConfig) -> None:
        if not (MIN_PHILOSOPHERS <= cfg.num_philosophers <= MAX_PHILOSOPHERS):
            raise ValueError(
                f"num_philosophers must be between {MIN_PHILOSOPHERS} and {MAX_PHILOSOPHERS}"
            )
        if cfg.think_time_ms < 0 or cfg.eat_time_ms < 0:
            raise ValueError("think_time_ms and eat_time_ms must be >= 0")
        if cfg.time_to_die_ms < 100:
            raise ValueError("time_to_die_ms must be >= 100")
        if not (0.1 <= cfg.speed <= 10.0):
            raise ValueError("speed must be between 0.1 and 10.0")

    def _init_table_primitives(self, n: int) -> None:
        """Initialize N forks, locks, semaphore, monitor conditions, and telemetry."""
        self._fork_locks: list[threading.Lock] = [threading.Lock() for _ in range(n)]
        self._forks: list[ForkStatus] = [ForkStatus(id=i) for i in range(n)]
        self._philosophers: list[PhilosopherStatus] = [
            PhilosopherStatus(
                id=i,
                name=PHILOSOPHER_NAMES[i] if i < len(PHILOSOPHER_NAMES) else f"Philosopher {i}",
            )
            for i in range(n)
        ]
        self._step_tokens: list[int] = [0 for _ in range(n)]

        # Mode 3: Waiter / Arbitrator counting semaphore (N - 1)
        self._waiter_sem: threading.Semaphore = threading.Semaphore(max(1, n - 1))
        self._waiter_active: set[int] = set()

        # Mode 4: Tanenbaum Monitor mutex + per-philosopher Condition + FIFO aging seq
        self._monitor_lock: threading.Lock = threading.Lock()
        self._monitor_conds: list[threading.Condition] = [
            threading.Condition(self._monitor_lock) for _ in range(n)
        ]
        self._monitor_states: list[PhilosopherState] = [PhilosopherState.THINKING for _ in range(n)]
        self._monitor_hungry_seq: list[int] = [0 for _ in range(n)]
        self._hungry_seq_counter = 0

    def start(self) -> None:
        """Start philosopher worker threads and background deadlock/starvation monitor."""
        with self._state_lock:
            if self._running:
                return
            self._stop_requested = False
            self._running = True
            self._paused = False
            self._pause_started_at = None
            self._started_at = time.monotonic()
            self._total_paused_s = 0.0
            n = self._config.num_philosophers
            self._emit_event_locked(
                "INFO",
                "SIMULATION_STARTED",
                None,
                f"Simulation started with N={n} in {MODE_METADATA[self._config.mode.value]['label']} mode.",
            )
            self._spawn_threads_locked(n)

    def _spawn_threads_locked(self, n: int) -> None:
        self._worker_threads = []
        for i in range(n):
            t = threading.Thread(
                target=self._philosopher_loop,
                args=(i,),
                name=f"Philosopher-{i}",
                daemon=True,
            )
            t.start()
            self._worker_threads.append(t)

        self._monitor_thread = threading.Thread(
            target=self._monitor_loop,
            name="DeadlockStarvationMonitor",
            daemon=True,
        )
        self._monitor_thread.start()

    def stop(self) -> None:
        """Stop all worker and monitor threads cleanly."""
        threads_to_join: list[threading.Thread] = []
        with self._state_lock:
            if not self._running:
                return
            self._stop_requested = True
            self._running = False
            self._paused = False
            self._epoch += 1
            self._abort_barrier_locked()
            self._control_cond.notify_all()
            threads_to_join = list(self._worker_threads)
            if self._monitor_thread is not None:
                threads_to_join.append(self._monitor_thread)

        self._wake_monitor_conditions()
        for t in threads_to_join:
            t.join(timeout=1.5)

        with self._state_lock:
            self._worker_threads = []
            self._monitor_thread = None
            self._emit_event_locked("INFO", "SIMULATION_STOPPED", None, "Simulation stopped cleanly.")

    def reset(self) -> None:
        """Reset telemetry, alerts, and table state while preserving current configuration."""
        was_running = self._running
        if was_running:
            self.stop()

        with self._state_lock:
            self._epoch += 1
            self._overlap_violations = 0
            self._deadlock_detected = False
            self._deadlock_episodes = 0
            self._total_starvation_events = 0
            self._total_lock_acquisitions = 0
            self._total_contentions = 0
            self._force_deadlock_active = False
            self._deadlock_barrier = None
            self._events.clear()
            self._alerts.clear()
            self._init_table_primitives(self._config.num_philosophers)
            self._emit_event_locked(
                "INFO",
                "SIMULATION_RESET",
                None,
                f"Simulation reset (N={self._config.num_philosophers}, mode={self._config.mode.value}).",
            )

        if was_running:
            self.start()

    def pause(self) -> None:
        """Pause all philosopher threads at safe transition boundaries."""
        with self._state_lock:
            if not self._running or self._paused:
                return
            self._paused = True
            self._pause_started_at = time.monotonic()
            self._control_cond.notify_all()
            self._emit_event_locked("INFO", "SIMULATION_PAUSED", None, "Simulation paused.")

    def resume(self) -> None:
        """Resume paused philosopher threads and adjust hungry timers for pause duration."""
        with self._state_lock:
            if not self._running or not self._paused:
                return
            now = time.monotonic()
            if self._pause_started_at is not None:
                paused_delta = max(0.0, now - self._pause_started_at)
                self._total_paused_s += paused_delta
                for p in self._philosophers:
                    if p.hungry_since is not None:
                        p.paused_hungry_accum += paused_delta
                self._pause_started_at = None
            self._paused = False
            self._control_cond.notify_all()
            self._emit_event_locked("INFO", "SIMULATION_RESUMED", None, "Simulation resumed.")

    def step(self) -> None:
        """Advance each philosopher by one phase when paused."""
        with self._state_lock:
            if not self._running:
                self.start()
                self._paused = True
                self._pause_started_at = time.monotonic()
            elif not self._paused:
                self.pause()

            for i in range(len(self._step_tokens)):
                self._step_tokens[i] += 1
            self._control_cond.notify_all()
            self._emit_event_locked("INFO", "SIMULATION_STEP", None, "Stepped all philosophers by 1 phase.")

    def set_mode(self, mode: SyncMode | str) -> None:
        """Switch synchronization strategy live without restarting threads."""
        target_mode = SyncMode(mode) if isinstance(mode, str) else mode
        with self._state_lock:
            if self._config.mode == target_mode and not self._force_deadlock_active:
                return
            prev = self._config.mode
            self._config.mode = target_mode
            self._epoch += 1
            self._force_deadlock_active = False
            self._abort_barrier_locked()
            self._deadlock_detected = False
            for alert in self._alerts:
                if alert.kind == "DEADLOCK":
                    alert.active = False

            n = self._config.num_philosophers
            if target_mode == SyncMode.WAITER_SEMAPHORE:
                self._waiter_sem = threading.Semaphore(max(1, n - 1))
                self._waiter_active.clear()

            self._control_cond.notify_all()
            self._emit_event_locked(
                "INFO",
                "MODE_SWITCHED",
                None,
                f"Live mode switch: {prev.value} -> {target_mode.value} (threads preserved).",
            )
        self._wake_monitor_conditions()

    def force_deadlock(self) -> None:
        """Trigger a deterministic circular-wait deadlock in Naive Mutex mode."""
        with self._state_lock:
            if not self._running:
                self.start()
            if self._paused:
                self._paused = False
                self._pause_started_at = None

            self._config.mode = SyncMode.NAIVE_MUTEX
            self._epoch += 1
            self._deadlock_detected = False
            n = self._config.num_philosophers
            self._force_deadlock_active = True
            self._deadlock_barrier = threading.Barrier(n, timeout=3.0)
            self._control_cond.notify_all()
            self._emit_event_locked(
                "WARNING",
                "FORCE_DEADLOCK_TRIGGERED",
                None,
                f"Force-Deadlock triggered: synchronizing all {n} philosophers on left fork.",
            )
        self._wake_monitor_conditions()

    def update_config(
        self,
        *,
        mode: SyncMode | str | None = None,
        num_philosophers: int | None = None,
        think_time_ms: int | None = None,
        eat_time_ms: int | None = None,
        time_to_die_ms: int | None = None,
        speed: float | None = None,
    ) -> SimulationConfig:
        """Update simulation configuration; restarts worker pool only if N changes."""
        restart_for_n = False
        was_running = self._running

        with self._state_lock:
            candidate = SimulationConfig(
                mode=SyncMode(mode) if mode is not None else self._config.mode,
                num_philosophers=num_philosophers if num_philosophers is not None else self._config.num_philosophers,
                think_time_ms=think_time_ms if think_time_ms is not None else self._config.think_time_ms,
                eat_time_ms=eat_time_ms if eat_time_ms is not None else self._config.eat_time_ms,
                time_to_die_ms=time_to_die_ms if time_to_die_ms is not None else self._config.time_to_die_ms,
                speed=speed if speed is not None else self._config.speed,
            )
            self._validate_config(candidate)

            restart_for_n = candidate.num_philosophers != self._config.num_philosophers
            mode_changed = candidate.mode != self._config.mode

            self._config.think_time_ms = candidate.think_time_ms
            self._config.eat_time_ms = candidate.eat_time_ms
            self._config.time_to_die_ms = candidate.time_to_die_ms
            self._config.speed = candidate.speed
            self._control_cond.notify_all()

        if restart_for_n:
            if was_running:
                self.stop()
            with self._state_lock:
                self._config.num_philosophers = candidate.num_philosophers
                self._config.mode = candidate.mode
                self._deadlock_detected = False
                self._force_deadlock_active = False
                self._deadlock_barrier = None
                self._init_table_primitives(candidate.num_philosophers)
                self._emit_event_locked(
                    "INFO",
                    "TABLE_RESIZED",
                    None,
                    f"Table reconfigured for N={candidate.num_philosophers} philosophers.",
                )
            if was_running:
                self.start()
        elif mode_changed:
            self.set_mode(candidate.mode)

        with self._state_lock:
            return SimulationConfig(
                mode=self._config.mode,
                num_philosophers=self._config.num_philosophers,
                think_time_ms=self._config.think_time_ms,
                eat_time_ms=self._config.eat_time_ms,
                time_to_die_ms=self._config.time_to_die_ms,
                speed=self._config.speed,
            )

    def _abort_barrier_locked(self) -> None:
        if self._deadlock_barrier is not None:
            try:
                self._deadlock_barrier.abort()
            except Exception:
                pass
            self._deadlock_barrier = None

    def _wake_monitor_conditions(self) -> None:
        with self._monitor_lock:
            for cond in self._monitor_conds:
                cond.notify_all()

    def _emit_event_locked(
        self, level: str, event_type: str, philosopher_id: int | None, message: str
    ) -> None:
        self._event_seq += 1
        now = time.monotonic()
        self._events.append(
            EventEntry(
                seq=self._event_seq,
                timestamp=time.time(),
                elapsed_s=max(0.0, now - self._started_at - self._total_paused_s),
                level=level,
                event_type=event_type,
                philosopher_id=philosopher_id,
                message=message,
            )
        )

    def _raise_alert_locked(
        self, kind: str, severity: str, message: str, philosopher_ids: list[int]
    ) -> None:
        self._alert_seq += 1
        self._alerts.append(
            DiagnosticAlert(
                id=self._alert_seq,
                kind=kind,
                severity=severity,
                message=message,
                timestamp=time.time(),
                active=True,
                philosopher_ids=philosopher_ids,
            )
        )

    # ------------------------------------------------------------------
    # Philosopher thread lifecycle
    # ------------------------------------------------------------------

    def _wait_if_paused(self, pid: int, my_epoch: int) -> bool:
        """Wait while simulation is paused unless a step token is available.

        Returns True if the thread should proceed, False if stopped/epoch-changed.
        """
        with self._control_cond:
            while True:
                if self._stop_requested or self._epoch != my_epoch:
                    return False
                if not self._paused:
                    return True
                if self._step_tokens[pid] > 0:
                    self._step_tokens[pid] -= 1
                    return True
                self._control_cond.wait(timeout=0.05)

    def _interruptible_sleep(self, duration_ms: float, my_epoch: int) -> bool:
        """Sleep up to duration_ms / speed, waking immediately on epoch/stop/pause changes."""
        if duration_ms <= 0:
            with self._state_lock:
                return not self._stop_requested and self._epoch == my_epoch

        with self._state_lock:
            if self._paused:
                # In single-step mode, execute a brief visible beat instead of blocking full duration.
                target_s = min(0.08, (duration_ms / 1000.0) / max(0.1, self._config.speed))
            else:
                target_s = (duration_ms / 1000.0) / max(0.1, self._config.speed)

        deadline = time.monotonic() + target_s
        with self._control_cond:
            while True:
                if self._stop_requested or self._epoch != my_epoch:
                    return False
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return True
                self._control_cond.wait(timeout=min(remaining, 0.05))

    def _philosopher_loop(self, pid: int) -> None:
        while True:
            with self._state_lock:
                if self._stop_requested:
                    return
                my_epoch = self._epoch
                mode = self._config.mode
                think_ms = self._config.think_time_ms
                force_dl = self._force_deadlock_active
                n = self._config.num_philosophers

            if pid >= n:
                return

            if not self._wait_if_paused(pid, my_epoch):
                self._reset_philosopher_on_epoch(pid)
                continue

            # 1. THINKING
            self._set_thinking(pid)
            if not force_dl:
                jitter = random.uniform(0.8, 1.2)
                if not self._interruptible_sleep(think_ms * jitter, my_epoch):
                    self._reset_philosopher_on_epoch(pid)
                    continue

            if not self._wait_if_paused(pid, my_epoch):
                self._reset_philosopher_on_epoch(pid)
                continue

            # 2. HUNGRY -> Acquire forks according to active mode
            self._set_hungry(pid)

            if mode == SyncMode.NAIVE_MUTEX:
                self._run_naive_mutex(pid, my_epoch, n)
            elif mode == SyncMode.RESOURCE_HIERARCHY:
                self._run_resource_hierarchy(pid, my_epoch, n)
            elif mode == SyncMode.WAITER_SEMAPHORE:
                self._run_waiter_semaphore(pid, my_epoch, n)
            elif mode == SyncMode.TANENBAUM_MONITOR:
                self._run_tanenbaum_monitor(pid, my_epoch, n)

            self._reset_philosopher_on_epoch(pid)

    def _set_thinking(self, pid: int) -> None:
        with self._state_lock:
            p = self._philosophers[pid]
            p.state = PhilosopherState.THINKING
            p.held_forks.clear()
            p.waiting_fork = None
            p.hungry_since = None
            p.paused_hungry_accum = 0.0
            p.current_wait_ms = 0.0
            p.starved_in_episode = False

    def _set_hungry(self, pid: int) -> None:
        with self._state_lock:
            p = self._philosophers[pid]
            p.state = PhilosopherState.HUNGRY
            p.hungry_since = time.monotonic()
            p.paused_hungry_accum = 0.0
            p.current_wait_ms = 0.0
            p.starved_in_episode = False

    def _reset_philosopher_on_epoch(self, pid: int) -> None:
        with self._state_lock:
            if pid < len(self._philosophers):
                p = self._philosophers[pid]
                for f_id in list(p.held_forks):
                    if self._forks[f_id].owner == pid:
                        self._forks[f_id].owner = None
                p.held_forks.clear()
                p.waiting_fork = None
                for fork in self._forks:
                    if pid in fork.waiting_philosophers:
                        fork.waiting_philosophers.remove(pid)
                if p.state != PhilosopherState.THINKING:
                    p.state = PhilosopherState.THINKING
                p.hungry_since = None
                p.paused_hungry_accum = 0.0
                p.current_wait_ms = 0.0
                p.starved_in_episode = False

    def _acquire_fork(self, pid: int, fork_id: int, my_epoch: int) -> bool:
        """Acquire a fork's threading.Lock while keeping epoch/stop responsive."""
        lock = self._fork_locks[fork_id]
        marked_waiting = False

        while True:
            with self._state_lock:
                if self._stop_requested or self._epoch != my_epoch:
                    if marked_waiting and pid in self._forks[fork_id].waiting_philosophers:
                        self._forks[fork_id].waiting_philosophers.remove(pid)
                    if self._philosophers[pid].waiting_fork == fork_id:
                        self._philosophers[pid].waiting_fork = None
                    return False

            if lock.acquire(timeout=LOCK_POLL_S):
                with self._state_lock:
                    fork = self._forks[fork_id]
                    if pid in fork.waiting_philosophers:
                        fork.waiting_philosophers.remove(pid)
                    if fork.owner is not None and fork.owner != pid:
                        self._overlap_violations += 1
                    fork.owner = pid
                    fork.acquisitions += 1
                    self._total_lock_acquisitions += 1
                    p = self._philosophers[pid]
                    if fork_id not in p.held_forks:
                        p.held_forks.append(fork_id)
                    p.waiting_fork = None
                    p.lock_acquisitions += 1
                return True

            # Contention observed
            with self._state_lock:
                fork = self._forks[fork_id]
                p = self._philosophers[pid]
                p.waiting_fork = fork_id
                if not marked_waiting:
                    marked_waiting = True
                    fork.contentions += 1
                    self._total_contentions += 1
                    if pid not in fork.waiting_philosophers:
                        fork.waiting_philosophers.append(pid)

    def _release_fork(self, pid: int, fork_id: int) -> None:
        with self._state_lock:
            if pid < len(self._forks):
                fork = self._forks[fork_id]
                if fork.owner == pid:
                    fork.owner = None
                p = self._philosophers[pid]
                if fork_id in p.held_forks:
                    p.held_forks.remove(fork_id)
        try:
            self._fork_locks[fork_id].release()
        except RuntimeError:
            pass

    def _finish_eating_cycle(self, pid: int, my_epoch: int) -> None:
        """Transition HUNGRY/STARVED -> EATING, sleep eat_time, record telemetry."""
        with self._state_lock:
            if self._stop_requested or self._epoch != my_epoch:
                return
            p = self._philosophers[pid]
            now = time.monotonic()
            if p.hungry_since is not None:
                wait_ms = max(0.0, (now - p.hungry_since - p.paused_hungry_accum) * 1000.0)
                p.total_wait_ms += wait_ms
                p.wait_samples += 1
                p.max_wait_ms = max(p.max_wait_ms, wait_ms)
                p.current_wait_ms = 0.0
            p.hungry_since = None
            p.paused_hungry_accum = 0.0
            p.starved_in_episode = False
            p.state = PhilosopherState.EATING
            eat_ms = self._config.eat_time_ms
            self._emit_event_locked("INFO", "EATING_START", pid, f"{p.name} (P{pid}) started eating.")

        if not self._wait_if_paused(pid, my_epoch):
            return

        if not self._interruptible_sleep(eat_ms, my_epoch):
            return

        with self._state_lock:
            p = self._philosophers[pid]
            p.meals_eaten += 1
            p.last_meal_at = time.monotonic()
            self._emit_event_locked(
                "INFO",
                "MEAL_COMPLETED",
                pid,
                f"{p.name} (P{pid}) finished meal #{p.meals_eaten}.",
            )

    # ------------------------------------------------------------------
    # Strategy 1: Naive Mutex (Deadlock-Prone)
    # ------------------------------------------------------------------

    def _run_naive_mutex(self, pid: int, my_epoch: int, n: int) -> None:
        left = pid
        right = (pid + 1) % n
        held_left = False
        held_right = False
        try:
            if not self._acquire_fork(pid, left, my_epoch):
                return
            held_left = True

            with self._state_lock:
                barrier = self._deadlock_barrier if self._force_deadlock_active else None

            if barrier is not None:
                try:
                    barrier.wait()
                except (threading.BrokenBarrierError, TimeoutError):
                    pass
                with self._state_lock:
                    if self._epoch != my_epoch or self._stop_requested:
                        return
            else:
                # Brief yield window between left and right pick-up makes circular wait observable.
                if not self._interruptible_sleep(25.0, my_epoch):
                    return

            if not self._acquire_fork(pid, right, my_epoch):
                return
            held_right = True

            self._finish_eating_cycle(pid, my_epoch)
        finally:
            if held_right:
                self._release_fork(pid, right)
            if held_left:
                self._release_fork(pid, left)

    # ------------------------------------------------------------------
    # Strategy 2: Resource Hierarchy (Odd: left->right, Even: right->left)
    # ------------------------------------------------------------------

    def _run_resource_hierarchy(self, pid: int, my_epoch: int, n: int) -> None:
        left = pid
        right = (pid + 1) % n
        if pid % 2 == 1:
            first, second = left, right
        else:
            first, second = right, left

        held_first = False
        held_second = False
        try:
            if not self._acquire_fork(pid, first, my_epoch):
                return
            held_first = True

            if not self._acquire_fork(pid, second, my_epoch):
                return
            held_second = True

            self._finish_eating_cycle(pid, my_epoch)
        finally:
            if held_second:
                self._release_fork(pid, second)
            if held_first:
                self._release_fork(pid, first)

    # ------------------------------------------------------------------
    # Strategy 3: Waiter / Arbitrator (Counting Semaphore N - 1)
    # ------------------------------------------------------------------

    def _run_waiter_semaphore(self, pid: int, my_epoch: int, n: int) -> None:
        with self._state_lock:
            sem = self._waiter_sem

        acquired_sem = False
        held_left = False
        held_right = False
        left = pid
        right = (pid + 1) % n

        try:
            while True:
                with self._state_lock:
                    if self._stop_requested or self._epoch != my_epoch:
                        return
                if sem.acquire(timeout=LOCK_POLL_S):
                    acquired_sem = True
                    with self._state_lock:
                        self._waiter_active.add(pid)
                    break

            if not self._acquire_fork(pid, left, my_epoch):
                return
            held_left = True

            if not self._acquire_fork(pid, right, my_epoch):
                return
            held_right = True

            self._finish_eating_cycle(pid, my_epoch)
        finally:
            if held_right:
                self._release_fork(pid, right)
            if held_left:
                self._release_fork(pid, left)
            if acquired_sem:
                with self._state_lock:
                    self._waiter_active.discard(pid)
                sem.release()

    # ------------------------------------------------------------------
    # Strategy 4: Monitor Solution (Tanenbaum State Machine + FIFO Aging)
    # ------------------------------------------------------------------

    def _test_monitor_locked(self, idx: int, n: int) -> None:
        """Must be called with self._monitor_lock held."""
        if self._monitor_states[idx] != PhilosopherState.HUNGRY:
            return
        left_nb = (idx - 1) % n
        right_nb = (idx + 1) % n
        if (
            self._monitor_states[left_nb] == PhilosopherState.EATING
            or self._monitor_states[right_nb] == PhilosopherState.EATING
        ):
            return

        # Fairness aging guard: defer if an immediate hungry neighbor arrived earlier.
        my_seq = self._monitor_hungry_seq[idx]
        for nb in (left_nb, right_nb):
            if (
                self._monitor_states[nb] == PhilosopherState.HUNGRY
                and self._monitor_hungry_seq[nb] < my_seq
            ):
                return

        self._monitor_states[idx] = PhilosopherState.EATING
        self._monitor_conds[idx].notify()

    def _run_tanenbaum_monitor(self, pid: int, my_epoch: int, n: int) -> None:
        left = pid
        right = (pid + 1) % n
        first, second = (left, right) if left < right else (right, left)
        entered_eating = False
        held_first = False
        held_second = False

        try:
            with self._monitor_lock:
                self._hungry_seq_counter += 1
                self._monitor_states[pid] = PhilosopherState.HUNGRY
                self._monitor_hungry_seq[pid] = self._hungry_seq_counter
                self._test_monitor_locked(pid, n)

                while self._monitor_states[pid] != PhilosopherState.EATING:
                    with self._state_lock:
                        if self._stop_requested or self._epoch != my_epoch:
                            self._monitor_states[pid] = PhilosopherState.THINKING
                            return
                    self._monitor_conds[pid].wait(timeout=LOCK_POLL_S)
                entered_eating = True

            # Monitor guarantees neither neighbor is EATING; acquire real fork locks in canonical order.
            if not self._acquire_fork(pid, first, my_epoch):
                return
            held_first = True
            if not self._acquire_fork(pid, second, my_epoch):
                return
            held_second = True

            self._finish_eating_cycle(pid, my_epoch)
        finally:
            if held_second:
                self._release_fork(pid, second)
            if held_first:
                self._release_fork(pid, first)

            if entered_eating:
                with self._monitor_lock:
                    self._monitor_states[pid] = PhilosopherState.THINKING
                    left_nb = (pid - 1) % n
                    right_nb = (pid + 1) % n
                    self._test_monitor_locked(left_nb, n)
                    self._test_monitor_locked(right_nb, n)
                    # Also re-test 2-hop neighbors in case they deferred to our immediate neighbors.
                    self._test_monitor_locked((left_nb - 1) % n, n)
                    self._test_monitor_locked((right_nb + 1) % n, n)
            else:
                with self._monitor_lock:
                    if self._monitor_states[pid] == PhilosopherState.HUNGRY:
                        self._monitor_states[pid] = PhilosopherState.THINKING

    # ------------------------------------------------------------------
    # Background Deadlock & Starvation Detector Thread
    # ------------------------------------------------------------------

    def _monitor_loop(self) -> None:
        while True:
            time.sleep(MONITOR_POLL_S)
            with self._state_lock:
                if self._stop_requested:
                    return
                if not self._running:
                    continue
                self._inspect_health_locked()

    def _inspect_health_locked(self) -> None:
        n = len(self._philosophers)
        if n == 0:
            return

        now = self._pause_started_at if self._paused and self._pause_started_at is not None else time.monotonic()
        speed = max(0.1, self._config.speed)
        threshold_ms = float(self._config.time_to_die_ms)

        # 1. Check starvation threshold for every HUNGRY/STARVED philosopher.
        for p in self._philosophers:
            if p.state in (PhilosopherState.HUNGRY, PhilosopherState.STARVED) and p.hungry_since is not None:
                real_wait_ms = max(0.0, (now - p.hungry_since - p.paused_hungry_accum) * 1000.0)
                sim_wait_ms = real_wait_ms * speed
                p.current_wait_ms = real_wait_ms
                if sim_wait_ms >= threshold_ms:
                    p.state = PhilosopherState.STARVED
                    if not p.starved_in_episode:
                        p.starved_in_episode = True
                        p.starvation_count += 1
                        self._total_starvation_events += 1
                        msg = (
                            f"Starvation alert: {p.name} (P{p.id}) waited "
                            f"{sim_wait_ms:.0f} ms >= {threshold_ms:.0f} ms threshold."
                        )
                        self._emit_event_locked("ERROR", "STARVATION_DETECTED", p.id, msg)
                        self._raise_alert_locked("STARVATION", "warning", msg, [p.id])

        # 2. Check circular-wait deadlock across all N philosophers.
        all_holding_one = all(len(p.held_forks) == 1 and p.waiting_fork is not None for p in self._philosophers)
        circular_wait = False
        if all_holding_one:
            wait_targets_held = all(
                self._forks[p.waiting_fork].owner is not None
                and self._forks[p.waiting_fork].owner != p.id
                for p in self._philosophers
                if p.waiting_fork is not None
            )
            if wait_targets_held:
                # Trace cycle of length N in wait-for graph
                visited: set[int] = set()
                curr = 0
                for _ in range(n):
                    if curr in visited:
                        break
                    visited.add(curr)
                    wf = self._philosophers[curr].waiting_fork
                    assert wf is not None
                    next_owner = self._forks[wf].owner
                    assert next_owner is not None
                    curr = next_owner
                circular_wait = len(visited) == n and curr == 0

        if circular_wait and not self._deadlock_detected:
            self._deadlock_detected = True
            self._deadlock_episodes += 1
            pids = [p.id for p in self._philosophers]
            msg = (
                f"Circular-wait deadlock detected! All {n} philosophers hold 1 fork "
                f"and are blocked waiting for their neighbor's fork in {self._config.mode.value} mode."
            )
            self._emit_event_locked("CRITICAL", "DEADLOCK_DETECTED", None, msg)
            self._raise_alert_locked("DEADLOCK", "critical", msg, pids)
        elif not circular_wait and self._deadlock_detected:
            self._deadlock_detected = False
            for alert in self._alerts:
                if alert.kind == "DEADLOCK":
                    alert.active = False

    # ------------------------------------------------------------------
    # Telemetry Snapshots & Report Exports
    # ------------------------------------------------------------------

    @staticmethod
    def _compute_jains_fairness(meals: list[int]) -> float:
        total = sum(meals)
        if total == 0 or not meals:
            return 1.0
        sq_sum = sum(m * m for m in meals)
        return round((total * total) / (len(meals) * sq_sum), 4)

    def get_snapshot(self) -> dict[str, Any]:
        """Return an atomic, JSON-serializable snapshot of simulation state and telemetry."""
        with self._state_lock:
            now = self._pause_started_at if self._paused and self._pause_started_at is not None else time.monotonic()
            elapsed_s = max(0.001, now - self._started_at - self._total_paused_s) if self._running else 0.0

            philosophers_data = [p.to_dict() for p in self._philosophers]
            forks_data = [f.to_dict() for f in self._forks]
            meals_list = [p.meals_eaten for p in self._philosophers]
            total_meals = sum(meals_list)

            avg_waits = [p.avg_wait_ms for p in self._philosophers if p.wait_samples > 0]
            global_avg_wait = sum(avg_waits) / len(avg_waits) if avg_waits else 0.0
            global_max_wait = max((p.max_wait_ms for p in self._philosophers), default=0.0)

            active_alerts = [a.to_dict() for a in self._alerts if a.active]
            recent_events = [e.to_dict() for e in reversed(self._events)]
            n = len(self._philosophers)
            max_permits = max(1, n - 1)
            permits_used = len(self._waiter_active) if self._config.mode == SyncMode.WAITER_SEMAPHORE else 0

            return {
                "student": get_student_attribution(),
                "status": {
                    "running": self._running,
                    "paused": self._paused,
                    "epoch": self._epoch,
                    "elapsed_s": round(elapsed_s, 2),
                    "deadlock_detected": self._deadlock_detected,
                    "deadlock_episodes": self._deadlock_episodes,
                    "starvation_events": self._total_starvation_events,
                    "overlap_violations": self._overlap_violations,
                },
                "config": self._config.to_dict(),
                "modes": MODE_METADATA,
                "sync_detail": {
                    "waiter_max_permits": max_permits,
                    "waiter_permits_used": permits_used,
                    "waiter_permits_free": max(0, max_permits - permits_used),
                },
                "summary": {
                    "total_meals": total_meals,
                    "throughput_meals_per_s": round(total_meals / elapsed_s, 2) if elapsed_s > 0.05 else 0.0,
                    "avg_wait_ms": round(global_avg_wait, 1),
                    "max_wait_ms": round(global_max_wait, 1),
                    "lock_acquisitions": self._total_lock_acquisitions,
                    "contentions": self._total_contentions,
                    "fairness_index": self._compute_jains_fairness(meals_list),
                    "min_meals": min(meals_list, default=0),
                    "max_meals": max(meals_list, default=0),
                },
                "philosophers": philosophers_data,
                "forks": forks_data,
                "alerts": active_alerts,
                "events": recent_events[:80],
            }

    @property
    def overlap_violations(self) -> int:
        with self._state_lock:
            return self._overlap_violations

    @property
    def deadlock_detected(self) -> bool:
        with self._state_lock:
            return self._deadlock_detected

    def export_json_report(self) -> str:
        """Generate a complete JSON telemetry report including Student Name and SRN."""
        snapshot = self.get_snapshot()
        report = {
            "report_type": "Dining Philosophers Telemetry Report",
            "generated_at_epoch": time.time(),
            "student_attribution": snapshot["student"],
            "configuration": snapshot["config"],
            "status": snapshot["status"],
            "summary_metrics": snapshot["summary"],
            "philosophers": snapshot["philosophers"],
            "forks": snapshot["forks"],
            "active_alerts": snapshot["alerts"],
            "recent_events": snapshot["events"],
        }
        return json.dumps(report, indent=2)

    def export_csv_report(self) -> str:
        """Generate a structured CSV telemetry report containing Name, SRN, summary, and rows."""
        snapshot = self.get_snapshot()
        student = snapshot["student"]
        cfg = snapshot["config"]
        summary = snapshot["summary"]
        status = snapshot["status"]

        buf = io.StringIO()
        writer = csv.writer(buf)

        writer.writerow(["Report", "Dining Philosophers Problem Simulator Telemetry"])
        writer.writerow(["Student Name", student["name"]])
        writer.writerow(["Student SRN", student["srn"]])
        writer.writerow(["Course", student["course"]])
        writer.writerow(["Synchronization Mode", cfg["mode"]])
        writer.writerow(["Philosopher Count (N)", cfg["num_philosophers"]])
        writer.writerow(["Think Time (ms)", cfg["think_time_ms"]])
        writer.writerow(["Eat Time (ms)", cfg["eat_time_ms"]])
        writer.writerow(["Starvation Threshold (ms)", cfg["time_to_die_ms"]])
        writer.writerow(["Speed Multiplier", cfg["speed"]])
        writer.writerow(["Deadlock Detected", status["deadlock_detected"]])
        writer.writerow(["Starvation Events", status["starvation_events"]])
        writer.writerow(["Total Meals", summary["total_meals"]])
        writer.writerow(["Avg Wait (ms)", summary["avg_wait_ms"]])
        writer.writerow(["Max Wait (ms)", summary["max_wait_ms"]])
        writer.writerow(["Lock Acquisitions", summary["lock_acquisitions"]])
        writer.writerow(["Lock Contentions", summary["contentions"]])
        writer.writerow(["Jain Fairness Index", summary["fairness_index"]])
        writer.writerow([])

        writer.writerow(
            [
                "Philosopher ID",
                "Name",
                "State",
                "Meals Eaten",
                "Current Wait (ms)",
                "Avg Wait (ms)",
                "Max Wait (ms)",
                "Lock Acquisitions",
                "Starvation Count",
            ]
        )
        for p in snapshot["philosophers"]:
            writer.writerow(
                [
                    p["id"],
                    p["name"],
                    p["state"],
                    p["meals_eaten"],
                    p["current_wait_ms"],
                    p["avg_wait_ms"],
                    p["max_wait_ms"],
                    p["lock_acquisitions"],
                    p["starvation_count"],
                ]
            )

        return buf.getvalue()
