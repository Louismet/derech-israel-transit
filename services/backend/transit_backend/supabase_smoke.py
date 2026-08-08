import argparse
import hashlib
import json
import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx

from .config import Settings
from .release_readiness import configure_utf8_console, load_backend_settings
from .supabase_contract import (
    SUPABASE_SMOKE_VERSION,
    SUPABASE_TABLE_CONTRACT,
    supabase_project_ref_hash,
    supabase_schema_contract_hash,
)


@dataclass(frozen=True)
class SupabaseSmokeReceipt:
    verified_at: datetime
    expires_at: datetime
    evidence_ref: str
    schema_contract_hash: str
    project_ref_hash: str
    write_receipt_hash: str
    table_count: int

    def as_evidence(self) -> dict[str, object]:
        return {
            "status": "passed",
            "verifiedAt": self.verified_at.isoformat(),
            "expiresAt": self.expires_at.isoformat(),
            "evidenceRef": self.evidence_ref,
            "details": {
                "smokeVersion": SUPABASE_SMOKE_VERSION,
                "schemaContractHash": self.schema_contract_hash,
                "projectRefHash": self.project_ref_hash,
                "writeReceiptHash": self.write_receipt_hash,
                "tableCount": self.table_count,
                "writeVerified": True,
            },
        }


class SupabaseSmokeError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def run_supabase_smoke(
    url: str,
    service_role_key: str,
    *,
    now: datetime | None = None,
    timeout_seconds: float = 30,
    transport: httpx.BaseTransport | None = None,
) -> SupabaseSmokeReceipt:
    instant = _aware_utc(now or datetime.now(UTC))
    normalized_url = _supabase_base_url(url)
    normalized_key = service_role_key.strip()
    if len(normalized_key) < 20:
        raise ValueError("נדרש מפתח service role תקין מהשרת")
    if not 1 <= timeout_seconds <= 60:
        raise ValueError("זמן ההמתנה חייב להיות בין שנייה אחת ל-60 שניות")

    schema_hash = supabase_schema_contract_hash()
    project_hash = supabase_project_ref_hash(normalized_url)
    probe_id = str(uuid.uuid4())
    expires_at = instant + timedelta(days=30)
    probe = {
        "id": probe_id,
        "smoke_version": SUPABASE_SMOKE_VERSION,
        "schema_contract_hash": schema_hash,
        "project_ref_hash": project_hash,
        "verified_at": instant.isoformat(),
        "expires_at": expires_at.isoformat(),
    }

    with httpx.Client(
        base_url=f"{normalized_url}/rest/v1",
        headers={
            "apikey": normalized_key,
            "Authorization": f"Bearer {normalized_key}",
            "User-Agent": f"DerechSupabaseSmoke/{SUPABASE_SMOKE_VERSION}",
        },
        timeout=timeout_seconds,
        follow_redirects=False,
        transport=transport,
    ) as client:
        for table, columns in SUPABASE_TABLE_CONTRACT.items():
            _verify_table_contract(client, table, columns)
        _delete_expired_receipts(client, instant)
        created = _write_probe(client, probe)
        _validate_probe(created, probe)
        persisted = _read_probe(client, probe_id)
        _validate_probe(persisted, probe)

    digest_payload = json.dumps(
        {
            "version": SUPABASE_SMOKE_VERSION,
            "verifiedAt": instant.isoformat(),
            "schemaContractHash": schema_hash,
            "projectRefHash": project_hash,
            "writeReceiptId": probe_id,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    digest = hashlib.sha256(digest_payload).hexdigest()
    write_receipt_hash = hashlib.sha256(probe_id.encode()).hexdigest()
    reference_time = instant.strftime("%Y%m%dT%H%M%SZ")
    return SupabaseSmokeReceipt(
        verified_at=instant,
        expires_at=expires_at,
        evidence_ref=f"smoke/supabase/{reference_time}-{digest[:16]}",
        schema_contract_hash=schema_hash,
        project_ref_hash=project_hash,
        write_receipt_hash=write_receipt_hash,
        table_count=len(SUPABASE_TABLE_CONTRACT),
    )


def write_supabase_evidence(path: str | Path, receipt: SupabaseSmokeReceipt) -> None:
    destination = Path(path)
    if destination.exists():
        try:
            payload = json.loads(destination.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise SupabaseSmokeError(
                "evidence_invalid",
                "קובץ קבלות האימות הקיים אינו תקין ולכן לא שונה.",
            ) from error
        if (
            not isinstance(payload, dict)
            or payload.get("schemaVersion") != 1
            or not isinstance(payload.get("checks"), dict)
        ):
            raise SupabaseSmokeError(
                "evidence_invalid",
                "קובץ קבלות האימות הקיים אינו תקין ולכן לא שונה.",
            )
    else:
        payload = {"schemaVersion": 1, "checks": {}}

    checks = payload["checks"]
    assert isinstance(checks, dict)
    checks["supabase_migrations_applied"] = receipt.as_evidence()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(destination)
    except OSError as error:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise SupabaseSmokeError(
            "evidence_write_failed",
            "לא ניתן היה לשמור את קבלת Supabase באופן אטומי.",
        ) from error


def main(argv: list[str] | None = None) -> int:
    configure_utf8_console()
    parser = argparse.ArgumentParser(
        description="בדיקת schema וכתיבה-קריאה ב-Supabase ללא נתוני נוסעים",
    )
    parser.add_argument("--backend-env-file", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--timeout-seconds", type=float, default=30)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    settings = load_backend_settings(args.backend_env_file) if args.backend_env_file else Settings()
    try:
        receipt = run_supabase_smoke(
            settings.supabase_url or "",
            settings.supabase_service_role_key or "",
            timeout_seconds=args.timeout_seconds,
        )
        write_supabase_evidence(args.output, receipt)
    except (SupabaseSmokeError, ValueError) as error:
        code = error.code if isinstance(error, SupabaseSmokeError) else "invalid_input"
        result = {"status": "failed", "code": code, "message": str(error)}
        print(json.dumps(result, ensure_ascii=False) if args.as_json else f"[✗] {error}")
        return 1

    result = {
        "status": "passed",
        "evidenceRef": receipt.evidence_ref,
        "verifiedAt": receipt.verified_at.isoformat(),
        "expiresAt": receipt.expires_at.isoformat(),
        "tableCount": receipt.table_count,
    }
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"[✓] Supabase אומת; הקבלה תקפה עד {receipt.expires_at.isoformat()}.")
    return 0


def _verify_table_contract(
    client: httpx.Client,
    table: str,
    columns: tuple[str, ...],
) -> None:
    response = _request(
        client,
        "GET",
        f"/{quote(table, safe='')}",
        params={"select": ",".join(columns), "limit": "0"},
    )
    if response.status_code != 200 or not isinstance(_json(response), list):
        raise SupabaseSmokeError(
            "table_contract_failed",
            "מבנה טבלאות הייצוא ב-Supabase אינו תואם לגרסת השרת.",
        )


def _delete_expired_receipts(client: httpx.Client, instant: datetime) -> None:
    response = _request(
        client,
        "DELETE",
        "/release_smoke_receipts",
        params={"expires_at": f"lt.{instant.isoformat()}"},
        headers={"Prefer": "return=minimal,handling=strict"},
    )
    if response.status_code not in {200, 204}:
        raise SupabaseSmokeError(
            "receipt_cleanup_failed",
            "לא ניתן היה להחיל את מדיניות השמירה של קבלות Supabase.",
        )


def _write_probe(client: httpx.Client, probe: dict[str, str]) -> object:
    response = _request(
        client,
        "POST",
        "/release_smoke_receipts",
        headers={"Prefer": "return=representation,handling=strict"},
        json=probe,
    )
    if response.status_code not in {200, 201}:
        raise SupabaseSmokeError(
            "receipt_write_failed",
            "כתיבת קבלת Supabase נכשלה.",
        )
    payload = _json(response)
    if not isinstance(payload, list) or len(payload) != 1:
        raise SupabaseSmokeError(
            "receipt_write_failed",
            "Supabase לא החזיר אישור כתיבה תקין.",
        )
    return payload[0]


def _read_probe(client: httpx.Client, probe_id: str) -> object:
    response = _request(
        client,
        "GET",
        "/release_smoke_receipts",
        params={
            "select": (
                "id,smoke_version,schema_contract_hash,project_ref_hash,"
                "verified_at,expires_at"
            ),
            "id": f"eq.{probe_id}",
            "limit": "1",
        },
    )
    payload = _json(response) if response.status_code == 200 else None
    if not isinstance(payload, list) or len(payload) != 1:
        raise SupabaseSmokeError(
            "receipt_read_failed",
            "קריאת קבלת Supabase לאחר הכתיבה נכשלה.",
        )
    return payload[0]


def _validate_probe(value: object, expected: dict[str, str]) -> None:
    if not isinstance(value, dict):
        raise SupabaseSmokeError("receipt_mismatch", "קבלת Supabase שנקראה אינה תקינה.")
    for field, expected_value in expected.items():
        actual = value.get(field)
        if field in {"verified_at", "expires_at"}:
            actual_time = _parse_timestamp(actual)
            expected_time = _parse_timestamp(expected_value)
            if actual_time != expected_time:
                raise SupabaseSmokeError(
                    "receipt_mismatch",
                    "קבלת Supabase שנקראה אינה תואמת לכתיבה.",
                )
        elif actual != expected_value:
            raise SupabaseSmokeError(
                "receipt_mismatch",
                "קבלת Supabase שנקראה אינה תואמת לכתיבה.",
            )


def _request(client: httpx.Client, method: str, path: str, **kwargs) -> httpx.Response:
    try:
        return client.request(method, path, **kwargs)
    except httpx.HTTPError as error:
        raise SupabaseSmokeError(
            "transport_failed",
            "לא ניתן היה להגיע ל-Supabase.",
        ) from error


def _json(response: httpx.Response) -> object:
    try:
        return response.json()
    except ValueError as error:
        raise SupabaseSmokeError(
            "invalid_json",
            "Supabase החזיר תשובה שאינה JSON תקין.",
        ) from error


def _supabase_base_url(value: str) -> str:
    parsed = urlparse(value.strip())
    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        raise ValueError("נדרשת כתובת Supabase מאובטחת ללא פרטי גישה")
    return f"https://{parsed.netloc.lower()}"


def _parse_timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("חותמת הזמן חייבת לכלול אזור זמן")
    return value.astimezone(UTC)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
