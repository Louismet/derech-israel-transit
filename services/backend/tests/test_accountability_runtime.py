from pathlib import Path

import pytest

from transit_backend import accountability_runtime
from transit_backend.config import Settings
from transit_backend.schedule_index import INDEX_FILE


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        gtfs_data_dir=tmp_path / "data",
        siri_audit_path=tmp_path / "siri.sqlite3",
        report_store_path=tmp_path / "reports.sqlite3",
        outcome_store_path=tmp_path / "outcomes.sqlite3",
        report_actor_hash_key="server-secret-" * 4,
    )


def test_runtime_requires_an_existing_schedule_index(tmp_path) -> None:
    with pytest.raises(RuntimeError, match="Schedule index is missing"):
        accountability_runtime.build_accountability_pipeline(_settings(tmp_path))


def test_runtime_connects_only_available_evidence_stores(tmp_path, monkeypatch) -> None:
    settings = _settings(tmp_path)
    settings.gtfs_data_dir.mkdir()
    (settings.gtfs_data_dir / INDEX_FILE).touch()
    settings.siri_audit_path.touch()
    settings.report_store_path.touch()
    created = {}

    class Pipeline:
        def __init__(self, schedule, outcomes, *, siri_store, report_store):
            created.update(
                schedule=schedule,
                outcomes=outcomes,
                siri_store=siri_store,
                report_store=report_store,
            )

    monkeypatch.setattr(accountability_runtime, "ScheduleIndex", lambda path: ("schedule", path))
    monkeypatch.setattr(accountability_runtime, "OutcomeStore", lambda path: ("outcomes", path))
    monkeypatch.setattr(
        accountability_runtime,
        "SiriAuditStore",
        lambda path, **kwargs: ("siri", path, kwargs),
    )
    monkeypatch.setattr(
        accountability_runtime,
        "ReportStore",
        lambda path, **kwargs: ("reports", path, kwargs),
    )
    monkeypatch.setattr(accountability_runtime, "AccountabilityPipeline", Pipeline)

    accountability_runtime.build_accountability_pipeline(settings)

    assert created["schedule"] == ("schedule", settings.gtfs_data_dir / INDEX_FILE)
    assert created["siri_store"][0] == "siri"
    assert created["report_store"][0] == "reports"

    settings.siri_audit_path.unlink()
    settings.report_store_path.unlink()
    accountability_runtime.build_accountability_pipeline(settings)
    assert created["siri_store"] is None
    assert created["report_store"] is None
