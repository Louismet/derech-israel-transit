from datetime import UTC, datetime

from transit_backend.accountability import AccountabilityRun
from transit_backend.accountability_worker import (
    resolution_window,
    run_once,
    run_report_maintenance,
)
from transit_backend.report_store import ReportMaintenance


def test_worker_uses_closed_israel_hours_and_revisits_late_evidence() -> None:
    now = datetime(2026, 8, 7, 10, 37, tzinfo=UTC)
    start, end = resolution_window(now, 6)
    assert end.isoformat() == "2026-08-07T13:00:00+03:00"
    assert start.isoformat() == "2026-08-07T07:00:00+03:00"

    class Pipeline:
        def resolve_window(self, window_start, window_end, *, now):
            assert (window_start, window_end) == (start, end)
            return AccountabilityRun(window_start, window_end, 10, 8, 2, {"operated": 8})

    run = run_once(Pipeline(), now=now, revisit_hours=6)
    assert run.scheduled_count == 10
    assert run.revision_count == 2


def test_worker_treats_naive_clock_as_utc() -> None:
    naive = datetime(2026, 1, 1, 10, 15, tzinfo=UTC).replace(tzinfo=None)
    _, end = resolution_window(naive, 2)
    assert end.isoformat() == "2026-01-01T12:00:00+02:00"


def test_worker_runs_report_maintenance_with_the_same_instant() -> None:
    now = datetime(2026, 8, 7, 10, 37, tzinfo=UTC)

    class Store:
        def maintain(self, *, now):
            assert now == datetime(2026, 8, 7, 10, 37, tzinfo=UTC)
            return ReportMaintenance(1, 2, 3, 4)

    class Pipeline:
        report_store = Store()

    result = run_report_maintenance(Pipeline(), now=now)
    assert result is not None
    assert result.changed_count == 10


def test_worker_skips_report_maintenance_without_a_store() -> None:
    class Pipeline:
        report_store = None

    assert run_report_maintenance(Pipeline()) is None
