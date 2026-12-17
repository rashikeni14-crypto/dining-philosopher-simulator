"""Domain models and immutable snapshot structures for the simulation engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class PhilosopherState(str, Enum):
    """Lifecycle states of a dining philosopher."""

    THINKING = "THINKING"
    HUNGRY = "HUNGRY"
    EATING = "EATING"
    STARVED = "STARVED"


class SyncMode(str, Enum):
    """Available synchronization strategies, switchable live."""

    NAIVE_MUTEX = "naive_mutex"
    RESOURCE_HIERARCHY = "resource_hierarchy"
    WAITER_SEMAPHORE = "waiter_semaphore"
    TANENBAUM_MONITOR = "tanenbaum_monitor"


MODE_METADATA: dict[str, dict[str, str]] = {
    SyncMode.NAIVE_MUTEX.value: {
        "id": SyncMode.NAIVE_MUTEX.value,
        "label": "Naive Mutex (Deadlock-Prone)",
        "short_label": "Naive Mutex",
        "primitive": "threading.Lock (left -> right)",
        "deadlock_free": "No",
        "starvation_free": "No",
        "summary": (
            "Each philosopher acquires the left fork lock then the right fork lock. "
            "Satisfies all four Coffman conditions and can enter circular-wait deadlock."
        ),
    },
    SyncMode.RESOURCE_HIERARCHY.value: {
        "id": SyncMode.RESOURCE_HIERARCHY.value,
        "label": "Resource Hierarchy (Odd-Even)",
        "short_label": "Odd-Even Hierarchy",
        "primitive": "threading.Lock (asymmetric order)",
        "deadlock_free": "Yes",
        "starvation_free": "Bounded by scheduling",
        "summary": (
            "Odd-indexed philosophers acquire left-then-right while even-indexed "
            "acquire right-then-left, breaking the circular-wait Coffman condition."
        ),
    },
    SyncMode.WAITER_SEMAPHORE.value: {
        "id": SyncMode.WAITER_SEMAPHORE.value,
        "label": "Waiter / Arbitrator (Semaphore)",
        "short_label": "Waiter Semaphore",
        "primitive": "threading.Semaphore(N - 1) + Lock",
        "deadlock_free": "Yes",
        "starvation_free": "Bounded by semaphore",
        "summary": (
            "A counting Semaphore(N - 1) caps how many philosophers can compete for "
            "forks simultaneously, guaranteeing at least one philosopher can always eat."
        ),
    },
    SyncMode.TANENBAUM_MONITOR.value: {
        "id": SyncMode.TANENBAUM_MONITOR.value,
        "label": "Monitor Solution (Tanenbaum)",
        "short_label": "Tanenbaum Monitor",
        "primitive": "Mutex + per-philosopher Condition + aging",
        "deadlock_free": "Yes",
        "starvation_free": "Yes",
        "summary": (
            "Central monitor lock with per-philosopher Condition variables and FIFO "
            "hungry-sequence aging; transitions to EATING only when both neighbors "
            "are not eating and no older hungry neighbor is waiting."
        ),
    },
}


@dataclass
class SimulationConfig:
    """Mutable runtime parameters for the simulation."""

    mode: SyncMode = SyncMode.TANENBAUM_MONITOR
    num_philosophers: int = 5
    think_time_ms: int = 900
    eat_time_ms: int = 800
    time_to_die_ms: int = 4500
    speed: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode.value,
            "num_philosophers": self.num_philosophers,
            "think_time_ms": self.think_time_ms,
            "eat_time_ms": self.eat_time_ms,
            "time_to_die_ms": self.time_to_die_ms,
            "speed": self.speed,
        }


@dataclass
class ForkStatus:
    """Current ownership and contention telemetry for a single fork."""

    id: int
    owner: int | None = None
    acquisitions: int = 0
    contentions: int = 0
    waiting_philosophers: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "owner": self.owner,
            "acquisitions": self.acquisitions,
            "contentions": self.contentions,
            "waiting_philosophers": list(self.waiting_philosophers),
        }


@dataclass
class PhilosopherStatus:
    """Runtime telemetry tracked per philosopher thread."""

    id: int
    name: str
    state: PhilosopherState = PhilosopherState.THINKING
    meals_eaten: int = 0
    held_forks: list[int] = field(default_factory=list)
    waiting_fork: int | None = None
    hungry_since: float | None = None
    paused_hungry_accum: float = 0.0
    total_wait_ms: float = 0.0
    max_wait_ms: float = 0.0
    wait_samples: int = 0
    current_wait_ms: float = 0.0
    lock_acquisitions: int = 0
    starvation_count: int = 0
    starved_in_episode: bool = False
    last_meal_at: float | None = None

    @property
    def avg_wait_ms(self) -> float:
        return self.total_wait_ms / self.wait_samples if self.wait_samples > 0 else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "state": self.state.value,
            "meals_eaten": self.meals_eaten,
            "held_forks": list(self.held_forks),
            "waiting_fork": self.waiting_fork,
            "current_wait_ms": round(self.current_wait_ms, 1),
            "avg_wait_ms": round(self.avg_wait_ms, 1),
            "max_wait_ms": round(self.max_wait_ms, 1),
            "lock_acquisitions": self.lock_acquisitions,
            "starvation_count": self.starvation_count,
        }


@dataclass
class DiagnosticAlert:
    """Deadlock or starvation alert raised by the background monitor thread."""

    id: int
    kind: str  # "DEADLOCK" or "STARVATION"
    severity: str  # "critical" or "warning"
    message: str
    timestamp: float
    active: bool = True
    philosopher_ids: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "severity": self.severity,
            "message": self.message,
            "timestamp": round(self.timestamp, 3),
            "active": self.active,
            "philosopher_ids": list(self.philosopher_ids),
        }


@dataclass
class EventEntry:
    """Structured simulation event for the live log and report exports."""

    seq: int
    timestamp: float
    elapsed_s: float
    level: str
    event_type: str
    philosopher_id: int | None
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "timestamp": round(self.timestamp, 3),
            "elapsed_s": round(self.elapsed_s, 3),
            "level": self.level,
            "event_type": self.event_type,
            "philosopher_id": self.philosopher_id,
            "message": self.message,
        }
