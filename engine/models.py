from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Process:
    pid: str
    arrival: int
    burst: int
    priority: int = 0


@dataclass(frozen=True)
class Slice:
    pid: str | None
    start: int
    end: int
    switch: bool = False

    @property
    def length(self) -> int:
        return self.end - self.start

    @property
    def idle(self) -> bool:
        return self.pid is None and not self.switch

    @property
    def running(self) -> bool:
        return self.pid is not None


@dataclass(frozen=True)
class ProcessStats:
    pid: str
    arrival: int
    burst: int
    priority: int
    first_run: int
    completion: int
    turnaround: int
    waiting: int
    response: int


@dataclass(frozen=True)
class ScheduleResult:
    algorithm: str
    timeline: list[Slice]
    stats: list[ProcessStats]
    avg_waiting: float
    avg_turnaround: float
    avg_response: float
    cpu_utilization: float
    throughput: float
    makespan: int
    context_switches: int
    switch_time: int = 0


@dataclass(frozen=True)
class Snapshot:
    time: int
    running: str | None
    ready: list[str]
    done: list[str]
    not_arrived: list[str]


@dataclass(frozen=True)
class Settings:
    quantum: int = 2
    switch_cost: int = 0
    aging_interval: int = 0
    mlfq_quanta: tuple[int, int] = (2, 4)
