# Contributing to Dining Philosophers Problem Simulator

Thank you for your interest in contributing to this Operating Systems Open Source Software Project (OSSP).

## Project Structure

- `engine/` — Pure Python multithreaded simulation engine (`threading.Lock`, `threading.Semaphore`, `threading.Condition`) and telemetry/export logic.
- `web/` — FastAPI server, WebSocket telemetry stream, REST control API, and static HTML/CSS/JS dashboard.
- `tests/` — `pytest` concurrency invariants and API integration tests.
- `run.py` — Unified CLI launcher with student attribution banner.

## Development Workflow

1. Create a virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   pip install -r requirements.txt
   ```
2. Run the concurrency & API test suite before and after making changes:
   ```bash
   pytest -v
   ```
3. Launch the interactive web dashboard locally:
   ```bash
   python run.py
   ```

## Concurrency & Code Guidelines

- Never hold `_state_lock` across blocking synchronization calls (`Lock.acquire`, `Semaphore.acquire`, `Condition.wait`, `Barrier.wait`, or `sleep`).
- Preserve mutual exclusion invariants (`overlap_violations == 0`) across all synchronization modes.
- Keep `engine/` decoupled from FastAPI/web concerns so it can be tested and invoked headlessly.
- Ensure all UI updates follow semantic HTML, WCAG contrast, and safe DOM manipulation (`textContent` instead of `innerHTML`).
