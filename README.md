# CPU Scheduling Simulator

An interactive simulator for the CPU scheduling algorithms covered in OS courses, with an animated Gantt chart, per-process metrics, and a side-by-side comparison of every algorithm.

https://scheduler-sim.streamlit.app/

**Algorithms:** FCFS · SJF (non-preemptive) · SRTF (preemptive SJF) · Priority (non-preemptive) · Priority (preemptive) · Round Robin · MLFQ

**Phase 2 additions:** aging for both Priority algorithms, a context-switch cost setting, and a three-level MLFQ.

## Run it

```bash
pip install -r requirements.txt
streamlit run app.py
```

Run the tests:

```bash
pytest
```

## Project structure

```
engine/              pure Python, no UI code
  models.py          Process, Slice, ProcessStats, ScheduleResult, Snapshot, Settings
  algorithms.py      the seven schedulers + run() dispatcher + input validation
  metrics.py         waiting / turnaround / response, CPU utilization, throughput, state_at()
app.py               Streamlit UI (input table, Gantt chart, playback, comparison, Phase 2 settings)
tests/
  test_algorithms.py Phase 1: Silberschatz textbook examples + edge cases
  test_phase2.py     Phase 2: aging, context-switch cost, MLFQ
```

**The contract between engine and UI:** `run(algorithm, processes, settings=Settings(...))` returns a `ScheduleResult`, which holds a list of `Slice(pid, start, end, switch)` plus all the metrics. `pid=None` means the CPU is idle, and `switch=True` marks time spent on a context switch. The UI never computes scheduling logic itself.

## Phase 2 features

**Aging** (`aging_interval = N`, 0 = off). Every N time units a process spends waiting in the ready queue, its priority number drops by 1 (never below 0). Applies to Priority (NP) and Priority (P). Try the "Starvation (try aging)" sample: with aging off, L finishes at 23; with N = 2 it finishes at 15.

**Context-switch cost** (`switch_cost = C`, 0 = off). Whenever the CPU moves straight from one process to a different one, it spends C time units on the switch (shown as dark "CS" blocks). No cost after the CPU was idle, and none when the same process continues. Switch time counts as waiting time for the processes, and it is not counted as useful CPU time, so CPU utilization drops.

**MLFQ** (`mlfq_quanta = (q0, q1)`). Three queues:

| Queue | Rule | Quantum |
|---|---|---|
| Q0 (highest) | Round Robin | q0 (default 2) |
| Q1 | Round Robin | q1 (default 4) |
| Q2 (lowest) | FCFS | runs to completion |

- Every new process starts in Q0.
- Using a whole quantum without finishing moves the process down one level.
- The CPU always serves the highest non-empty queue. If a process arrives in a higher queue, it preempts the running lower-queue process, which goes back to the tail of its own queue and keeps its level.

## Conventions (state these in the report)

- Lower priority number = higher priority.
- Tie-breaking: in preemptive modes, the running process keeps the CPU on a tie; after that, the earlier arrival wins, then input order.
- Round Robin: a process arriving at the same moment a quantum expires joins the ready queue **before** the preempted process.
- Context-switch cost is 0 unless set.
- CPU utilization = time spent running processes / [0, last completion]. Switch time and idle time are not useful work.

## Formulas

- Turnaround = Completion − Arrival
- Waiting = Turnaround − Burst
- Response = First run − Arrival
