"""Multithreaded Dining Philosophers simulation engine package."""

from .config import (
    COURSE_NAME,
    PROJECT_TITLE,
    PROJECT_VERSION,
    STUDENT_NAME,
    STUDENT_SRN,
    format_cli_banner,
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
from .simulator import DiningPhilosophersEngine

__all__ = [
    "COURSE_NAME",
    "DiagnosticAlert",
    "DiningPhilosophersEngine",
    "EventEntry",
    "ForkStatus",
    "MODE_METADATA",
    "PROJECT_TITLE",
    "PROJECT_VERSION",
    "PhilosopherState",
    "PhilosopherStatus",
    "STUDENT_NAME",
    "STUDENT_SRN",
    "SimulationConfig",
    "SyncMode",
    "format_cli_banner",
    "get_student_attribution",
]
