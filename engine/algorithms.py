from __future__ import annotations

from collections import deque
from typing import Callable

from .metrics import build_result
from .models import Process, ScheduleResult, Settings, Slice

SelectionKey = Callable[[Process, int, int], tuple]


def validate(processes: list[Process], settings: Settings | None = None) -> None:
    if not processes:
        raise ValueError("Add at least one process.")
    pids = [p.pid for p in processes]
    if len(set(pids)) != len(pids):
        raise ValueError("Process IDs must be unique.")
    for p in processes:
        if p.arrival < 0:
            raise ValueError(f"{p.pid}: arrival time can't be negative.")
        if p.burst < 1:
            raise ValueError(f"{p.pid}: burst time must be at least 1.")
    if settings:
        if settings.quantum < 1 or min(settings.mlfq_quanta) < 1:
            raise ValueError("Quantum must be at least 1.")
        if settings.switch_cost < 0:
            raise ValueError("Context-switch cost can't be negative.")
        if settings.aging_interval < 0:
            raise ValueError("Aging interval can't be negative.")


def _tick_simulation(
    processes: list[Process], key: SelectionKey, preemptive: bool, switch_cost: int = 0
) -> list[Slice]:
    """Advance one time unit at a time, picking the ready process with the smallest key.

    Ties break by: keep the running process (preemptive only), then earlier arrival,
    then input order. A context switch costs `switch_cost` units whenever the CPU
    moves straight from one process to a different one.
    """
    order = {p.pid: i for i, p in enumerate(processes)}
    remaining = {p.pid: p.burst for p in processes}
    waited = {p.pid: 0 for p in processes}
    pending = deque(sorted(processes, key=lambda p: (p.arrival, order[p.pid])))
    ready: list[Process] = []
    slices: list[Slice] = []
    current: Process | None = None
    last_pid: str | None = None
    time = 0
    finished = 0

    def admit() -> None:
        while pending and pending[0].arrival <= time:
            ready.append(pending.popleft())

    def tick(running_pid: str | None) -> None:
        nonlocal time
        for p in ready:
            if p.pid != running_pid:
                waited[p.pid] += 1
        time += 1
        admit()

    admit()
    while finished < len(processes):
        if not ready:
            next_arrival = pending[0].arrival
            slices.append(Slice(None, time, next_arrival))
            time = next_arrival
            last_pid = None
            admit()
            continue

        if current is None or preemptive:
            current = min(
                ready,
                key=lambda p: (key(p, remaining[p.pid], waited[p.pid]), p is not current, p.arrival, order[p.pid]),
            )

        if switch_cost and last_pid is not None and current.pid != last_pid:
            slices.append(Slice(None, time, time + switch_cost, switch=True))
            for _ in range(switch_cost):
                tick(None)

        slices.append(Slice(current.pid, time, time + 1))
        remaining[current.pid] -= 1
        last_pid = current.pid
        tick(current.pid)

        if remaining[current.pid] == 0:
            ready.remove(current)
            finished += 1
            current = None

    return slices


def _aged_priority(interval: int) -> SelectionKey:
    if interval <= 0:
        return lambda p, r, w: (p.priority,)
    return lambda p, r, w: (max(0, p.priority - w // interval),)


def fcfs(processes: list[Process], settings: Settings = Settings()) -> ScheduleResult:
    timeline = _tick_simulation(processes, lambda p, r, w: (p.arrival,), False, settings.switch_cost)
    return build_result("FCFS", processes, timeline)


def sjf(processes: list[Process], settings: Settings = Settings()) -> ScheduleResult:
    timeline = _tick_simulation(processes, lambda p, r, w: (p.burst,), False, settings.switch_cost)
    return build_result("SJF", processes, timeline)


def srtf(processes: list[Process], settings: Settings = Settings()) -> ScheduleResult:
    timeline = _tick_simulation(processes, lambda p, r, w: (r,), True, settings.switch_cost)
    return build_result("SRTF", processes, timeline)


def _priority_name(base: str, settings: Settings) -> str:
    return f"{base} + aging" if settings.aging_interval > 0 else base


def priority_np(processes: list[Process], settings: Settings = Settings()) -> ScheduleResult:
    key = _aged_priority(settings.aging_interval)
    timeline = _tick_simulation(processes, key, False, settings.switch_cost)
    return build_result(_priority_name("Priority (NP)", settings), processes, timeline)


def priority_p(processes: list[Process], settings: Settings = Settings()) -> ScheduleResult:
    key = _aged_priority(settings.aging_interval)
    timeline = _tick_simulation(processes, key, True, settings.switch_cost)
    return build_result(_priority_name("Priority (P)", settings), processes, timeline)


def round_robin(processes: list[Process], settings: Settings = Settings()) -> ScheduleResult:
    """Processes that arrive while a quantum is running join the queue
    before the preempted process is put back at the tail."""
    quantum, cost = settings.quantum, settings.switch_cost
    order = {p.pid: i for i, p in enumerate(processes)}
    pending = deque(sorted(processes, key=lambda p: (p.arrival, order[p.pid])))
    remaining = {p.pid: p.burst for p in processes}
    queue: deque[Process] = deque()
    slices: list[Slice] = []
    last_pid: str | None = None
    time = 0

    def admit() -> None:
        while pending and pending[0].arrival <= time:
            queue.append(pending.popleft())

    admit()
    while queue or pending:
        if not queue:
            next_arrival = pending[0].arrival
            slices.append(Slice(None, time, next_arrival))
            time = next_arrival
            last_pid = None
            admit()
            continue

        p = queue.popleft()
        if cost and last_pid is not None and p.pid != last_pid:
            slices.append(Slice(None, time, time + cost, switch=True))
            time += cost
            admit()

        run = min(quantum, remaining[p.pid])
        slices.append(Slice(p.pid, time, time + run))
        time += run
        remaining[p.pid] -= run
        last_pid = p.pid
        admit()
        if remaining[p.pid] > 0:
            queue.append(p)

    return build_result(f"Round Robin (q={quantum})", processes, slices)


def mlfq(processes: list[Process], settings: Settings = Settings()) -> ScheduleResult:
    """Three queues: Q0 is Round Robin with quanta[0], Q1 is Round Robin with quanta[1],
    Q2 is FCFS. New processes start in Q0. Using a whole quantum moves a process down
    one level. A higher queue always preempts a lower one; the preempted process goes
    back to the tail of its own queue and keeps its level."""
    q0, q1 = settings.mlfq_quanta
    quanta = [q0, q1, None]
    cost = settings.switch_cost
    order = {p.pid: i for i, p in enumerate(processes)}
    pending = deque(sorted(processes, key=lambda p: (p.arrival, order[p.pid])))
    remaining = {p.pid: p.burst for p in processes}
    level = {p.pid: 0 for p in processes}
    queues: list[deque[Process]] = [deque(), deque(), deque()]
    slices: list[Slice] = []
    current: Process | None = None
    used = 0
    last_pid: str | None = None
    time = 0
    finished = 0

    def admit() -> None:
        while pending and pending[0].arrival <= time:
            queues[0].append(pending.popleft())

    def top_level() -> int | None:
        return next((i for i, q in enumerate(queues) if q), None)

    admit()
    while finished < len(processes):
        if current is not None:
            top = top_level()
            if top is not None and top < level[current.pid]:
                queues[level[current.pid]].append(current)
                current = None

        if current is None:
            top = top_level()
            if top is None:
                next_arrival = pending[0].arrival
                slices.append(Slice(None, time, next_arrival))
                time = next_arrival
                last_pid = None
                admit()
                continue
            current = queues[top].popleft()
            used = 0
            if cost and last_pid is not None and current.pid != last_pid:
                slices.append(Slice(None, time, time + cost, switch=True))
                time += cost
                admit()

        slices.append(Slice(current.pid, time, time + 1))
        remaining[current.pid] -= 1
        used += 1
        last_pid = current.pid
        time += 1
        admit()

        if remaining[current.pid] == 0:
            finished += 1
            current = None
        elif quanta[level[current.pid]] is not None and used == quanta[level[current.pid]]:
            level[current.pid] += 1
            queues[level[current.pid]].append(current)
            current = None

    return build_result(f"MLFQ (q={q0}, {q1}, FCFS)", processes, slices)


ALGORITHMS: dict[str, str] = {
    "FCFS": "First-Come, First-Served. Runs processes in arrival order, no preemption.",
    "SJF": "Shortest Job First (non-preemptive). Picks the shortest burst among arrived processes.",
    "SRTF": "Shortest Remaining Time First (preemptive SJF). A shorter arrival preempts the running process.",
    "Priority (NP)": "Non-preemptive priority. Lower number = higher priority. Aging (if on) lifts waiting processes.",
    "Priority (P)": "Preemptive priority. A higher-priority arrival preempts the running process. Aging (if on) lifts waiting processes.",
    "Round Robin": "Each process gets a time quantum, then goes to the back of the ready queue.",
    "MLFQ": "Multilevel feedback queue: 3 queues (RR, RR, FCFS). Using a full quantum moves a process down a level.",
}

_DISPATCH = {
    "FCFS": fcfs,
    "SJF": sjf,
    "SRTF": srtf,
    "Priority (NP)": priority_np,
    "Priority (P)": priority_p,
    "Round Robin": round_robin,
    "MLFQ": mlfq,
}


def run(algorithm: str, processes: list[Process], quantum: int = 2, settings: Settings | None = None) -> ScheduleResult:
    settings = settings or Settings(quantum=quantum)
    validate(processes, settings)
    if algorithm not in _DISPATCH:
        raise ValueError(f"Unknown algorithm: {algorithm}")
    return _DISPATCH[algorithm](processes, settings)
