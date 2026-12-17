"""Central configuration and student attribution for the Dining Philosophers Simulator."""

from __future__ import annotations

import os

STUDENT_NAME: str = os.getenv("STUDENT_NAME", "RASHI V KENI")
STUDENT_SRN: str = os.getenv("STUDENT_SRN", "02FE25BCS120")
COURSE_NAME: str = "Operating Systems — Open Source Software Project (OSSP)"
PROJECT_TITLE: str = "Dining Philosophers Problem Simulator"
PROJECT_VERSION: str = "1.0.0"

MIN_PHILOSOPHERS: int = 3
MAX_PHILOSOPHERS: int = 10
DEFAULT_PHILOSOPHERS: int = 5
DEFAULT_THINK_TIME_MS: int = 900
DEFAULT_EAT_TIME_MS: int = 800
DEFAULT_TIME_TO_DIE_MS: int = 4500
DEFAULT_SPEED: float = 1.0


def get_student_attribution() -> dict[str, str]:
    """Return canonical student attribution metadata."""
    return {
        "name": STUDENT_NAME,
        "srn": STUDENT_SRN,
        "course": COURSE_NAME,
        "project": PROJECT_TITLE,
        "version": PROJECT_VERSION,
    }


def format_cli_banner(host: str | None = None, port: int | None = None) -> str:
    """Build the startup banner displayed in CLI invocations."""
    lines = [
        "=" * 72,
        f"  {PROJECT_TITLE} v{PROJECT_VERSION}",
        f"  Course : {COURSE_NAME}",
        f"  Student: {STUDENT_NAME}  |  SRN: {STUDENT_SRN}",
        "  Primitives: threading.Lock | threading.Semaphore | threading.Condition",
    ]
    if host is not None and port is not None:
        lines.append(f"  Dashboard : http://{host}:{port}")
    lines.append("=" * 72)
    return "\n".join(lines)
