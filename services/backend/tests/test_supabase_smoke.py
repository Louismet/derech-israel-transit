import importlib
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

import transit_backend.supabase_smoke as smoke_module
from transit_backend.supabase_contract import (
    SUPABASE_SMOKE_VERSION,
    SUPABASE_TABLE_CONTRACT,
    supabase_project_ref_hash,
    supabase_schema_contract_hash,
)
from transit_backend.supabase_smoke import (
    SupabaseSmokeError,
    SupabaseSmokeReceipt,
    main,
    run_supabase_smoke,
    write_supabase_evidence,
)

NOW = datetime(2026, 8, 8, 12, tzinfo=UTC)
URL = "https://project.supabase.co"
SECRET = "service-role-secret-value-123456"


def test_supabase_smoke_verifies_schema_and_service_role_write_read(tmp_path) -> None:
    requests: list[httpx.Request] = []
    stored: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        if request.method == "DELETE":
            return httpx.Response(204)
        if request.method == "POST":
            stored.update(json.loads(request.content))
            return httpx.Response(
                201,
                json=[stored],
                headers={"Preference-Applied": "return=representation, handling=strict"},
            )
        if path.endswith("/release_smoke_receipts") and "id=eq." in str(request.url):
            return httpx.Response(200, json=[stored])
        return httpx.Response(200, json=[])

    receipt = run_supabase_smoke(
        URL,
        SECRET,
        now=NOW,
        transport=httpx.MockTransport(handler),
    )

    assert receipt.schema_contract_hash == supabase_schema_contract_hash()
    assert receipt.project_ref_hash == supabase_project_ref_hash(URL)
    assert receipt.table_count == len(SUPABASE_TABLE_CONTRACT)
    assert receipt.expires_at == NOW + timedelta(days=30)
    assert receipt.evidence_ref.startswith("smoke/supabase/20260808T120000Z-")
    assert receipt.as_evidence()["details"]["writeVerified"] is True
    assert URL not in json.dumps(receipt.as_evidence())
    assert stored["smoke_version"] == SUPABASE_SMOKE_VERSION
    assert len([request for request in requests if request.method == "GET"]) == (
        len(SUPABASE_TABLE_CONTRACT) + 1
    )
    assert all(request.headers["authorization"] == f"Bearer {SECRET}" for request in requests)

    evidence = tmp_path / "release-evidence.json"
    evidence.write_text(
        json.dumps(
            {
                "schemaVersion": 1,
                "checks": {"privacy_legal_review": {"status": "passed"}},
            }
        ),
        encoding="utf-8",
    )
    write_supabase_evidence(evidence, receipt)
    persisted = json.loads(evidence.read_text(encoding="utf-8"))
    assert "privacy_legal_review" in persisted["checks"]
    assert persisted["checks"]["supabase_migrations_applied"] == receipt.as_evidence()


def test_supabase_smoke_fails_closed_on_missing_table_or_mismatched_read() -> None:
    def missing_table(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text=SECRET)

    with pytest.raises(SupabaseSmokeError) as captured:
        run_supabase_smoke(
            URL,
            SECRET,
            now=NOW,
            transport=httpx.MockTransport(missing_table),
        )
    assert captured.value.code == "table_contract_failed"
    assert SECRET not in str(captured.value)

    stored: dict[str, object] = {}

    def mismatched(request: httpx.Request) -> httpx.Response:
        if request.method == "DELETE":
            return httpx.Response(204)
        if request.method == "POST":
            stored.update(json.loads(request.content))
            return httpx.Response(201, json=[stored])
        if "id=eq." in str(request.url):
            return httpx.Response(200, json=[{**stored, "schema_contract_hash": "0" * 64}])
        return httpx.Response(200, json=[])

    with pytest.raises(SupabaseSmokeError) as captured:
        run_supabase_smoke(
            URL,
            SECRET,
            now=NOW,
            transport=httpx.MockTransport(mismatched),
        )
    assert captured.value.code == "receipt_mismatch"


@pytest.mark.parametrize(
    ("failure", "expected_code"),
    (
        ("cleanup", "receipt_cleanup_failed"),
        ("write_status", "receipt_write_failed"),
        ("write_shape", "receipt_write_failed"),
        ("read_missing", "receipt_read_failed"),
    ),
)
def test_supabase_smoke_rejects_incomplete_write_read_cycle(failure, expected_code) -> None:
    stored: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "DELETE":
            return httpx.Response(500 if failure == "cleanup" else 204)
        if request.method == "POST":
            if failure == "write_status":
                return httpx.Response(403)
            stored.update(json.loads(request.content))
            return httpx.Response(201, json=[] if failure == "write_shape" else [stored])
        if "id=eq." in str(request.url):
            return httpx.Response(200, json=[] if failure == "read_missing" else [stored])
        return httpx.Response(200, json=[])

    with pytest.raises(SupabaseSmokeError) as captured:
        run_supabase_smoke(
            URL,
            SECRET,
            now=NOW,
            transport=httpx.MockTransport(handler),
        )

    assert captured.value.code == expected_code


def test_supabase_smoke_redacts_transport_and_invalid_json_failures() -> None:
    scenarios = (
        (
            lambda request: (_ for _ in ()).throw(httpx.ConnectError(SECRET)),
            "transport_failed",
        ),
        (lambda request: httpx.Response(200, text=SECRET), "invalid_json"),
    )
    for handler, expected_code in scenarios:
        with pytest.raises(SupabaseSmokeError) as captured:
            run_supabase_smoke(
                URL,
                SECRET,
                now=NOW,
                transport=httpx.MockTransport(handler),
            )
        assert captured.value.code == expected_code
        assert SECRET not in str(captured.value)


@pytest.mark.parametrize(
    "url",
    (
        "http://project.supabase.co",
        "https://user:secret@project.supabase.co",
        "https://project.supabase.co/rest/v1",
        "https://project.supabase.co?token=secret",
        "not-a-url",
    ),
)
def test_supabase_smoke_requires_safe_url_key_clock_and_timeout(url) -> None:
    with pytest.raises(ValueError):
        run_supabase_smoke(url, SECRET, now=NOW)
    with pytest.raises(ValueError):
        run_supabase_smoke(URL, "short", now=NOW)
    with pytest.raises(ValueError):
        run_supabase_smoke(URL, SECRET, now=NOW.replace(tzinfo=None))
    with pytest.raises(ValueError):
        run_supabase_smoke(URL, SECRET, now=NOW, timeout_seconds=0)


def test_supabase_writer_refuses_invalid_manifest(tmp_path) -> None:
    path = tmp_path / "evidence.json"
    path.write_text("not-json-secret", encoding="utf-8")

    with pytest.raises(SupabaseSmokeError) as captured:
        write_supabase_evidence(path, _receipt())

    assert captured.value.code == "evidence_invalid"
    assert path.read_text(encoding="utf-8") == "not-json-secret"

    path.write_text(json.dumps({"schemaVersion": 2, "checks": {}}), encoding="utf-8")
    with pytest.raises(SupabaseSmokeError) as captured:
        write_supabase_evidence(path, _receipt())
    assert captured.value.code == "evidence_invalid"


def test_supabase_writer_reports_atomic_write_failure(tmp_path, monkeypatch) -> None:
    path = tmp_path / "evidence.json"

    def fail_write(*args, **kwargs):
        raise OSError("private filesystem detail")

    def fail_cleanup(*args, **kwargs):
        raise OSError("private cleanup detail")

    monkeypatch.setattr(Path, "write_text", fail_write)
    monkeypatch.setattr(Path, "unlink", fail_cleanup)

    with pytest.raises(SupabaseSmokeError) as captured:
        write_supabase_evidence(path, _receipt())

    assert captured.value.code == "evidence_write_failed"
    assert "private" not in str(captured.value)


def test_supabase_smoke_cli_writes_safe_output(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(smoke_module, "run_supabase_smoke", lambda *args, **kwargs: _receipt())
    output = tmp_path / "evidence.json"

    assert main(["--output", str(output), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["status"] == "passed"
    assert output.is_file()
    assert SECRET not in json.dumps(payload)

    monkeypatch.setattr(
        smoke_module,
        "run_supabase_smoke",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            SupabaseSmokeError("table_contract_failed", "כשל בטוח")
        ),
    )
    assert main(["--output", str(output), "--json"]) == 1
    failure = json.loads(capsys.readouterr().out)
    assert failure == {
        "status": "failed",
        "code": "table_contract_failed",
        "message": "כשל בטוח",
    }

    monkeypatch.setattr(smoke_module, "run_supabase_smoke", lambda *args, **kwargs: _receipt())
    backend_env = tmp_path / "backend.env"
    backend_env.write_text("ENVIRONMENT=production\n", encoding="utf-8")
    assert main(
        [
            "--backend-env-file",
            str(backend_env),
            "--output",
            str(output),
        ]
    ) == 0
    assert "Supabase" in capsys.readouterr().out


def test_probe_validation_timestamp_parser_and_worker_import_fail_closed() -> None:
    with pytest.raises(SupabaseSmokeError) as captured:
        smoke_module._validate_probe([], {})
    assert captured.value.code == "receipt_mismatch"

    expected = {
        "verified_at": NOW.isoformat(),
        "expires_at": (NOW + timedelta(days=30)).isoformat(),
    }
    with pytest.raises(SupabaseSmokeError) as captured:
        smoke_module._validate_probe(
            {"verified_at": "invalid", "expires_at": expected["expires_at"]},
            expected,
        )
    assert captured.value.code == "receipt_mismatch"
    assert smoke_module._parse_timestamp(None) is None
    assert smoke_module._parse_timestamp("invalid") is None
    assert smoke_module._parse_timestamp("2026-08-08T12:00:00") is None

    sys.modules.pop("transit_backend.supabase_export_worker", None)
    assert importlib.import_module("transit_backend.supabase_export_worker") is not None


def test_release_smoke_migration_is_private_and_non_personal() -> None:
    workspace = Path(__file__).resolve().parents[3]
    migration = (
        workspace / "supabase/migrations/202608080009_release_smoke_receipts.sql"
    ).read_text(encoding="utf-8")
    normalized = migration.lower()

    assert "create table public.release_smoke_receipts" in normalized
    assert "enable row level security" in normalized
    assert "revoke all on table public.release_smoke_receipts" in normalized
    assert "from anon, authenticated" in normalized
    for forbidden in ("passenger", "actor", "device", "latitude", "longitude", "secret"):
        assert forbidden not in normalized


def _receipt() -> SupabaseSmokeReceipt:
    return SupabaseSmokeReceipt(
        verified_at=NOW,
        expires_at=NOW + timedelta(days=30),
        evidence_ref="smoke/supabase/test-receipt",
        schema_contract_hash=supabase_schema_contract_hash(),
        project_ref_hash=supabase_project_ref_hash(URL),
        write_receipt_hash="d" * 64,
        table_count=len(SUPABASE_TABLE_CONTRACT),
    )
