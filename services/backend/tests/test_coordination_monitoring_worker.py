from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from transit_backend.coordination_monitoring import MonitoringMaintenance
from transit_backend.coordination_monitoring_worker import run_once

NOW = datetime(2026, 8, 7, 8, 37, tzinfo=UTC)


class _Monitor:
    def __init__(self) -> None:
        self.windows = []

    def evaluate(self, start, end, *, evaluated_at):
        self.windows.append((start, end, evaluated_at))
        statuses = ("learning", "observe", "review")
        return SimpleNamespace(status=statuses[len(self.windows) - 1])


class _Store:
    def maintain(self, *, now):
        assert now == NOW
        return MonitoringMaintenance(snapshots_removed=2, fingerprints_removed=3)


def test_worker_revisits_closed_hour_windows_and_reports_aggregate_counts() -> None:
    monitor = _Monitor()
    result = run_once(monitor, _Store(), now=NOW, revisit_hours=3)  # type: ignore[arg-type]

    assert [window[0] for window in monitor.windows] == [
        datetime(2026, 8, 7, 5, tzinfo=UTC),
        datetime(2026, 8, 7, 6, tzinfo=UTC),
        datetime(2026, 8, 7, 7, tzinfo=UTC),
    ]
    assert all(end - start == timedelta(hours=1) for start, end, _ in monitor.windows)
    assert result.evaluated == 3
    assert (result.learning, result.normal, result.observe, result.review) == (1, 0, 1, 1)
    assert (result.snapshots_removed, result.fingerprints_removed) == (2, 3)


def test_worker_rejects_invalid_revisit_and_naive_clock() -> None:
    with pytest.raises(ValueError, match="revisit"):
        run_once(_Monitor(), _Store(), now=NOW, revisit_hours=0)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="timezone"):
        run_once(
            _Monitor(),
            _Store(),
            now=NOW.replace(tzinfo=None),
            revisit_hours=1,
        )  # type: ignore[arg-type]
