# Dining Philosophers Problem Simulator

> **Student Attribution**
> - **Name:** `RASHI V KENI`
> - **SRN:** `02FE25BCS120`
> - **Course:** Operating Systems — Open Source Software Project (OSSP)
> - **License:** MIT

An interactive, genuinely multithreaded **Dining Philosophers Problem Simulator** built with Python OS synchronization primitives (`threading.Lock`, `threading.Semaphore`, `threading.Condition`, `threading.Barrier`) and a real-time **FastAPI + WebSocket** dashboard.

---

## Key Features

- **4 Live-Switchable Synchronization Modes (No Restart Required):**
  1. **Naive Mutex (`naive_mutex`):** Left fork `Lock` then right fork `Lock` — demonstrates circular wait and deadlock.
  2. **Resource Hierarchy (`resource_hierarchy`):** Odd-indexed philosophers pick left-then-right; even-indexed pick right-then-left — breaks circular wait.
  3. **Waiter / Arbitrator (`waiter_semaphore`):** `threading.Semaphore(N - 1)` bounds concurrent fork contenders — prevents deadlock.
  4. **Monitor Solution (`tanenbaum_monitor`):** Central mutex + per-philosopher `threading.Condition` + FIFO hungry-sequence aging — prevents both deadlock and starvation.
- **Live Circular SVG Table:** Real-time philosopher states (`THINKING`, `HUNGRY`, `EATING`, `STARVED`), animated fork ownership lines, wait-progress rings, and pulsing lock-contention arrows.
- **Automatic Deadlock & Starvation Detector:** Background monitor thread continuously inspects the wait-for graph for cycles and checks `time_to_die` starvation thresholds.
- **Interactive Controls:** Live sliders for Philosopher Count (`N = 3..10`), Think Time, Eat Time, Starvation Threshold (`time_to_die`), Simulation Speed (`0.25x..4.0x`), plus **Pause/Resume**, **Step (1 Phase)**, **Reset**, and **Force Deadlock**.
- **Telemetry & One-Click Exports:** Jain's Fairness Index, meal distribution chart, per-philosopher wait statistics, live event log, and **CSV / JSON** report downloads stamped with Student Name and SRN.

---

## Architecture

```mermaid
flowchart LR
    UI["Web Dashboard (HTML/CSS/SVG/JS)"] <-- "WebSocket /ws & REST /api/*" --> API["FastAPI Server (web/app.py)"]
    API --> ENG["DiningPhilosophersEngine (engine/simulator.py)"]
    ENG --> P["N Philosopher Threads (threading.Thread)"]
    ENG --> MON["Deadlock & Starvation Monitor Thread"]
    P -- "acquire/release" --> LOCKS["Fork Locks (threading.Lock[N])"]
    P -- "Mode 3" --> SEM["Waiter Semaphore (N - 1)"]
    P -- "Mode 4" --> COND["Monitor Lock + Condition[N]"]
    ENG --> EXP["JSON / CSV Telemetry Exporter"]
```

### Live Mode-Switching & Epoch Coordination

```mermaid
stateDiagram-v2
    [*] --> THINKING
    THINKING --> HUNGRY : Think timer expires
    HUNGRY --> EATING : Acquired both forks (under active strategy)
    HUNGRY --> STARVED : Wait time >= time_to_die
    STARVED --> EATING : Forks acquired / Strategy switched
    EATING --> THINKING : Eat timer expires & forks released
```

When a user switches synchronization strategies mid-run (even while deadlocked in Naive Mutex mode), `set_mode()` atomically increments the simulation `epoch` and broadcasts on the control and monitor `Condition` variables. Every worker thread cleanly releases any held fork locks in `finally` blocks and transitions immediately to the new strategy without restarting threads or the server.

---

## Operating Systems Theory Notes

### Coffman's Four Necessary Conditions for Deadlock
1. **Mutual Exclusion:** Each fork (`threading.Lock`) can be held by at most one philosopher at a time.
2. **Hold and Wait:** A philosopher holds one fork while waiting to acquire the second fork.
3. **No Preemption:** Forks cannot be forcibly taken away from a philosopher; they are released voluntarily after eating.
4. **Circular Wait:** `P0` waits for `P1`, `P1` waits for `P2`, ..., `P(N-1)` waits for `P0`.

### How Each Mode Behaves

| Mode | OS Primitive | Deadlock-Free? | Starvation-Free? | Mechanism |
| :--- | :--- | :--- | :--- | :--- |
| **1. Naive Mutex** | `threading.Lock` | **No** | **No** | Satisfies all 4 Coffman conditions; `Force Deadlock` uses a `threading.Barrier(N)` to trigger instant circular wait. |
| **2. Resource Hierarchy** | `threading.Lock` (asymmetric) | **Yes** | Scheduling-dependent | Odd threads acquire `(left, right)`, even threads acquire `(right, left)` — breaks **Circular Wait**. |
| **3. Waiter / Arbitrator** | `threading.Semaphore(N - 1)` | **Yes** | Scheduling-dependent | At most `N - 1` philosophers hold forks concurrently; by Pigeonhole Principle at least one can always acquire both. |
| **4. Tanenbaum Monitor** | Mutex + `Condition[N]` + aging | **Yes** | **Yes** | Philosopher enters `EATING` only when neither neighbor is `EATING` and no immediate neighbor has an older `hungry_seq` ticket. |

---

## Setup & Usage

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure Student Attribution (Optional Override)
By default, attribution is read from `engine/config.py` (`RASHI V KENI`, `02FE25BCS120`). You can edit `engine/config.py` directly or set environment variables:
```powershell
$env:STUDENT_NAME="Your Full Name"
$env:STUDENT_SRN="PES1UG24CS000"
```

### 3. Launch the Web Dashboard
```bash
python run.py
```
Then open `http://127.0.0.1:8000` in your browser.

### 4. Run Headless CLI Demo
```bash
python -m engine --mode tanenbaum_monitor --philosophers 5 --seconds 3
```

### 5. Run the `pytest` Concurrency & API Test Suite
```bash
pytest -v
```
