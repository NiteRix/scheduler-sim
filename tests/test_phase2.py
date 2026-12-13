import pytest

from engine import Process, Settings, run


def P(pid, arrival, burst, priority=0):
    return Process(pid, arrival, burst, priority)


def gantt(result):
    return [("CS" if s.switch else s.pid, s.start, s.end) for s in result.timeline]


def finish(result, pid):
    return next(s.completion for s in result.stats if s.pid == pid)


STARVATION = [
    P("L", 0, 3, 5),
    P("H1", 0, 4, 1),
    P("H2", 3, 4, 1),
    P("H3", 6, 4, 1),
    P("H4", 9, 4, 1),
    P("H5", 12, 4, 1),
]


def test_without_aging_low_priority_process_starves():
    r = run("Priority (P)", STARVATION)
    assert gantt(r)[-1] == ("L", 20, 23)
    assert finish(r, "L") == 23


def test_aging_lets_low_priority_process_run_earlier():
    r = run("Priority (P)", STARVATION, settings=Settings(aging_interval=2))
    assert ("L", 12, 15) in gantt(r)
    assert finish(r, "L") == 15
    assert r.algorithm == "Priority (P) + aging"


def test_aging_also_works_non_preemptive():
    off = run("Priority (NP)", STARVATION)
    on = run("Priority (NP)", STARVATION, settings=Settings(aging_interval=2))
    assert finish(on, "L") < finish(off, "L")


def test_aging_off_matches_phase1_results():
    ps = [P("P1", 0, 10, 3), P("P2", 0, 1, 1), P("P3", 0, 2, 4), P("P4", 0, 1, 5), P("P5", 0, 5, 2)]
    assert gantt(run("Priority (NP)", ps, settings=Settings(aging_interval=0))) == gantt(run("Priority (NP)", ps))


def test_switch_cost_round_robin():
    ps = [P("P1", 0, 24), P("P2", 0, 3), P("P3", 0, 3)]
    r = run("Round Robin", ps, settings=Settings(quantum=4, switch_cost=1))
    assert gantt(r) == [("P1", 0, 4), ("CS", 4, 5), ("P2", 5, 8), ("CS", 8, 9), ("P3", 9, 12), ("CS", 12, 13), ("P1", 13, 33)]
    assert r.switch_time == 3
    assert r.cpu_utilization == pytest.approx(30 / 33)


def test_small_quantum_wastes_more_time_on_switches():
    ps = [P("P1", 0, 24), P("P2", 0, 3), P("P3", 0, 3)]
    small = run("Round Robin", ps, settings=Settings(quantum=1, switch_cost=1))
    big = run("Round Robin", ps, settings=Settings(quantum=4, switch_cost=1))
    assert small.switch_time > big.switch_time
    assert small.cpu_utilization < big.cpu_utilization


def test_switch_cost_srtf():
    ps = [P("P1", 0, 8), P("P2", 1, 4), P("P3", 2, 9), P("P4", 3, 5)]
    r = run("SRTF", ps, settings=Settings(switch_cost=1))
    assert gantt(r) == [
        ("P1", 0, 1), ("CS", 1, 2), ("P2", 2, 6), ("CS", 6, 7), ("P4", 7, 12),
        ("CS", 12, 13), ("P1", 13, 20), ("CS", 20, 21), ("P3", 21, 30),
    ]


def test_no_switch_cost_after_idle_or_same_process():
    ps = [P("P1", 0, 2), P("P2", 5, 3)]
    r = run("FCFS", ps, settings=Settings(switch_cost=2))
    assert gantt(r) == [("P1", 0, 2), (None, 2, 5), ("P2", 5, 8)]
    assert r.switch_time == 0


@pytest.mark.parametrize("algo", ["FCFS", "SJF", "SRTF", "Priority (NP)", "Priority (P)", "Round Robin", "MLFQ"])
def test_zero_switch_cost_changes_nothing(algo):
    ps = [P("A", 0, 7, 2), P("B", 2, 4, 1), P("C", 4, 1, 3), P("D", 5, 4, 1)]
    assert gantt(run(algo, ps, settings=Settings(quantum=3))) == gantt(run(algo, ps, quantum=3))


MLFQ_SET = [P("A", 0, 10), P("B", 1, 2), P("C", 2, 6), P("D", 8, 1)]


def test_mlfq_demotes_and_preempts():
    r = run("MLFQ", MLFQ_SET, settings=Settings(mlfq_quanta=(2, 4)))
    assert gantt(r) == [
        ("A", 0, 2), ("B", 2, 4), ("C", 4, 6), ("A", 6, 8), ("D", 8, 9), ("C", 9, 13), ("A", 13, 19),
    ]


def test_mlfq_short_jobs_finish_in_top_queue():
    r = run("MLFQ", MLFQ_SET, settings=Settings(mlfq_quanta=(2, 4)))
    assert finish(r, "B") == 4
    assert finish(r, "D") == 9


def test_mlfq_with_switch_cost():
    r = run("MLFQ", MLFQ_SET, settings=Settings(mlfq_quanta=(2, 4), switch_cost=1))
    assert gantt(r) == [
        ("A", 0, 2), ("CS", 2, 3), ("B", 3, 5), ("CS", 5, 6), ("C", 6, 8), ("CS", 8, 9), ("D", 9, 10),
        ("CS", 10, 11), ("A", 11, 15), ("CS", 15, 16), ("C", 16, 20), ("CS", 20, 21), ("A", 21, 25),
    ]


def test_mlfq_single_process_drops_to_fcfs():
    r = run("MLFQ", [P("A", 0, 9)], settings=Settings(mlfq_quanta=(2, 4)))
    assert gantt(r) == [("A", 0, 9)]


@pytest.mark.parametrize(
    "settings, msg",
    [
        (Settings(switch_cost=-1), "negative"),
        (Settings(aging_interval=-1), "negative"),
        (Settings(mlfq_quanta=(0, 4)), "Quantum"),
    ],
)
def test_phase2_validation(settings, msg):
    with pytest.raises(ValueError, match=msg):
        run("FCFS", [P("P1", 0, 2)], settings=settings)
