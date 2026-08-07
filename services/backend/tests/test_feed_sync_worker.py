import asyncio
from datetime import UTC, date, datetime
from types import SimpleNamespace

import transit_backend.feed_sync_worker as worker_module
from transit_backend.config import Settings
from transit_backend.feed_sync_worker import run_gtfs_sync
from transit_backend.schedule_index import INDEX_FILE


def test_worker_rebuilds_mismatched_index_and_materializes_daily_history(
    tmp_path,
    monkeypatch,
) -> None:
    settings = Settings(
        gtfs_data_dir=tmp_path,
        mot_gtfs_url="https://example.test/gtfs.zip",
        mot_trip_id_url="https://example.test/trips.zip",
    )
    gtfs_path = tmp_path / "gtfs.zip"
    trip_path = tmp_path / "trips.zip"
    gtfs_path.write_bytes(b"gtfs")
    trip_path.write_bytes(b"trips")
    observed = []

    async def sync_gtfs(url, data_dir, *, observed_at):
        observed.append((url, data_dir, observed_at))
        return SimpleNamespace(
            path=gtfs_path,
            sha256="a" * 64,
            changed=True,
        )

    async def sync_trip_ids(url, data_dir):
        assert url == settings.mot_trip_id_url
        assert data_dir == tmp_path
        return SimpleNamespace(
            path=trip_path,
            sha256="b" * 64,
            changed=False,
        )

    build_calls = []
    monkeypatch.setattr(worker_module, "sync_gtfs", sync_gtfs)
    monkeypatch.setattr(worker_module, "sync_trip_id_map", sync_trip_ids)
    monkeypatch.setattr(
        worker_module,
        "read_schedule_index_metadata",
        lambda data_dir: {"sourceSha256": "old", "tripIdSourceSha256": "old"},
    )
    monkeypatch.setattr(
        worker_module,
        "build_schedule_index",
        lambda source, data_dir, trip_source: build_calls.append(
            (source, data_dir, trip_source)
        ),
    )
    monkeypatch.setattr(
        worker_module,
        "materialize_gtfs_history",
        lambda data_dir, *, maximum_observations, now: SimpleNamespace(
            observations_materialized=1,
            latest_service_date=date(2026, 8, 7),
        ),
    )
    now = datetime(2026, 8, 7, 8)  # noqa: DTZ001 - verifies worker normalization
    normalized_now = datetime(2026, 8, 7, 8, tzinfo=UTC)

    result = asyncio.run(run_gtfs_sync(settings, now=now))

    assert observed == [(settings.mot_gtfs_url, tmp_path, normalized_now)]
    assert build_calls == [(gtfs_path, tmp_path, trip_path)]
    assert result.schedule_index_rebuilt is True
    assert result.gtfs_changed is True
    assert result.trip_id_changed is False
    assert result.history_observations_materialized == 1
    assert result.history_latest_service_date == "2026-08-07"


def test_worker_reuses_index_when_both_official_hashes_match(tmp_path, monkeypatch) -> None:
    settings = Settings(gtfs_data_dir=tmp_path)
    (tmp_path / INDEX_FILE).write_bytes(b"index")

    async def sync_gtfs(url, data_dir, *, observed_at):
        del url, data_dir, observed_at
        return SimpleNamespace(path=tmp_path / "gtfs.zip", sha256="a" * 64, changed=False)

    async def sync_trip_ids(url, data_dir):
        del url, data_dir
        return SimpleNamespace(path=tmp_path / "trips.zip", sha256="b" * 64, changed=False)

    monkeypatch.setattr(worker_module, "sync_gtfs", sync_gtfs)
    monkeypatch.setattr(worker_module, "sync_trip_id_map", sync_trip_ids)
    monkeypatch.setattr(
        worker_module,
        "read_schedule_index_metadata",
        lambda data_dir: {
            "sourceSha256": "a" * 64,
            "tripIdSourceSha256": "b" * 64,
        },
    )
    monkeypatch.setattr(
        worker_module,
        "build_schedule_index",
        lambda *args: (_ for _ in ()).throw(AssertionError("unexpected rebuild")),
    )
    monkeypatch.setattr(
        worker_module,
        "materialize_gtfs_history",
        lambda *args, **kwargs: SimpleNamespace(
            observations_materialized=0,
            latest_service_date=None,
        ),
    )

    result = asyncio.run(run_gtfs_sync(settings))

    assert result.schedule_index_rebuilt is False
    assert result.history_observations_materialized == 0
    assert result.history_latest_service_date is None
