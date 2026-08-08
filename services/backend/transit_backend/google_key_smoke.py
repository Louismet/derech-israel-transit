import argparse
import hashlib
import ipaddress
import json
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import google.auth
import httpx
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleAuthRequest

from .release_contracts import (
    GOOGLE_KEY_API_TARGETS,
    GOOGLE_KEY_APPLICATION_ID,
    GOOGLE_KEY_RESTRICTION_KINDS,
    GOOGLE_KEY_SMOKE_VERSION,
)
from .release_readiness import (
    configure_utf8_console,
    load_backend_settings,
    load_mobile_environment,
)

API_KEYS_BASE_URL = "https://apikeys.googleapis.com"
READ_ONLY_SCOPE = "https://www.googleapis.com/auth/cloud-platform.read-only"
CLIENT_RESTRICTION_FIELDS = frozenset(GOOGLE_KEY_RESTRICTION_KINDS.values()) | {
    "browserKeyRestrictions"
}


@dataclass(frozen=True)
class GoogleKeySmokeReceipt:
    verified_at: datetime
    expires_at: datetime
    evidence_ref: str
    project_number_hash: str
    key_resource_hashes: dict[str, str]
    restriction_hashes: dict[str, str]
    android_certificate_hash: str
    server_ip_hash: str

    def as_evidence(self) -> dict[str, object]:
        return {
            "status": "passed",
            "verifiedAt": self.verified_at.isoformat(),
            "expiresAt": self.expires_at.isoformat(),
            "evidenceRef": self.evidence_ref,
            "details": {
                "smokeVersion": GOOGLE_KEY_SMOKE_VERSION,
                "verifiedKeyCount": 3,
                "distinctKeys": True,
                "applicationId": GOOGLE_KEY_APPLICATION_ID,
                "projectNumberHash": self.project_number_hash,
                "keyResourceHashes": self.key_resource_hashes,
                "restrictionHashes": self.restriction_hashes,
                "androidCertificateHash": self.android_certificate_hash,
                "serverIpHash": self.server_ip_hash,
                "apiTargets": GOOGLE_KEY_API_TARGETS,
                "restrictionKinds": GOOGLE_KEY_RESTRICTION_KINDS,
            },
        }


class GoogleKeySmokeError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def run_google_key_smoke(
    android_api_key: str,
    ios_api_key: str,
    server_api_key: str,
    *,
    android_sha1: str,
    server_ip: str,
    credentials_path: str | Path | None = None,
    access_token: str | None = None,
    now: datetime | None = None,
    timeout_seconds: float = 30,
    transport: httpx.BaseTransport | None = None,
) -> GoogleKeySmokeReceipt:
    instant = _aware_utc(now or datetime.now(UTC))
    keys = {
        "android": android_api_key.strip(),
        "ios": ios_api_key.strip(),
        "server": server_api_key.strip(),
    }
    if any(len(value) < 20 for value in keys.values()) or len(set(keys.values())) != 3:
        raise ValueError("נדרשים שלושה מפתחות Google תקינים ונפרדים")
    certificate = _normalize_sha1(android_sha1)
    allowed_ip = _normalize_public_ipv4(server_ip)
    if not 1 <= timeout_seconds <= 60:
        raise ValueError("זמן ההמתנה חייב להיות בין שנייה אחת ל-60 שניות")
    token = (access_token or _load_access_token(credentials_path)).strip()
    if len(token) < 10:
        raise ValueError("אסימון Google Cloud אינו תקין")

    resources: dict[str, str] = {}
    restrictions_by_role: dict[str, dict[str, object]] = {}
    project_numbers: set[str] = set()
    with httpx.Client(
        base_url=API_KEYS_BASE_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": f"DerechGoogleKeySmoke/{GOOGLE_KEY_SMOKE_VERSION}",
        },
        timeout=timeout_seconds,
        follow_redirects=False,
        transport=transport,
    ) as client:
        for role, key_string in keys.items():
            lookup = _get_json(
                client,
                "/v2/keys:lookupKey",
                params={"keyString": key_string},
                failure_code="key_lookup_failed",
            )
            resource_name, project_number = _validate_lookup(lookup)
            metadata = _get_json(
                client,
                f"/v2/{resource_name}",
                failure_code="key_metadata_failed",
            )
            restrictions = _validate_metadata(metadata, resource_name)
            _validate_restrictions(
                role,
                restrictions,
                android_sha1=certificate,
                server_ip=allowed_ip,
            )
            resources[role] = resource_name
            restrictions_by_role[role] = restrictions
            project_numbers.add(project_number)

    if len(set(resources.values())) != 3 or len(project_numbers) != 1:
        raise GoogleKeySmokeError(
            "key_set_mismatch",
            "שלושת מפתחות Google חייבים להיות משאבים נפרדים באותו פרויקט.",
        )
    project_number = next(iter(project_numbers))
    resource_hashes = {role: _sha256(value) for role, value in resources.items()}
    restriction_hashes = {
        role: _sha256(_canonical_json(value))
        for role, value in restrictions_by_role.items()
    }
    details = {
        "version": GOOGLE_KEY_SMOKE_VERSION,
        "verifiedAt": instant.isoformat(),
        "projectNumberHash": _sha256(project_number),
        "keyResourceHashes": resource_hashes,
        "restrictionHashes": restriction_hashes,
        "androidCertificateHash": _sha256(certificate),
        "serverIpHash": _sha256(allowed_ip),
    }
    digest = _sha256(_canonical_json(details))[:16]
    reference_time = instant.strftime("%Y%m%dT%H%M%SZ")
    return GoogleKeySmokeReceipt(
        verified_at=instant,
        expires_at=instant + timedelta(days=30),
        evidence_ref=f"smoke/google-api-keys/{reference_time}-{digest}",
        project_number_hash=_sha256(project_number),
        key_resource_hashes=resource_hashes,
        restriction_hashes=restriction_hashes,
        android_certificate_hash=_sha256(certificate),
        server_ip_hash=_sha256(allowed_ip),
    )


def write_google_key_evidence(
    path: str | Path,
    receipt: GoogleKeySmokeReceipt,
) -> None:
    destination = Path(path)
    if destination.exists():
        try:
            payload = json.loads(destination.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise _evidence_error() from error
        if (
            not isinstance(payload, dict)
            or payload.get("schemaVersion") != 1
            or not isinstance(payload.get("checks"), dict)
        ):
            raise _evidence_error()
    else:
        payload = {"schemaVersion": 1, "checks": {}}

    checks = payload["checks"]
    assert isinstance(checks, dict)
    checks["google_key_restrictions"] = receipt.as_evidence()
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
        raise GoogleKeySmokeError(
            "evidence_write_failed",
            "לא ניתן היה לשמור את קבלת מפתחות Google באופן אטומי.",
        ) from error


def main(argv: list[str] | None = None) -> int:
    configure_utf8_console()
    parser = argparse.ArgumentParser(
        description="בדיקת הגבלות Google Maps ו-Places בלי לשמור או להדפיס מפתחות",
    )
    parser.add_argument("--backend-env-file", required=True, type=Path)
    parser.add_argument("--mobile-env-file", required=True, type=Path)
    parser.add_argument("--android-sha1", required=True)
    parser.add_argument("--server-ip", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--timeout-seconds", type=float, default=30)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    try:
        settings = load_backend_settings(args.backend_env_file)
        mobile = load_mobile_environment(args.mobile_env_file)
        receipt = run_google_key_smoke(
            mobile.get("GOOGLE_MAPS_ANDROID_API_KEY", ""),
            mobile.get("GOOGLE_MAPS_IOS_API_KEY", ""),
            settings.google_maps_server_api_key or "",
            android_sha1=args.android_sha1,
            server_ip=args.server_ip,
            credentials_path=settings.google_application_credentials,
            timeout_seconds=args.timeout_seconds,
        )
        write_google_key_evidence(args.output, receipt)
    except (GoogleKeySmokeError, ValueError) as error:
        code = error.code if isinstance(error, GoogleKeySmokeError) else "invalid_input"
        result = {"status": "failed", "code": code, "message": str(error)}
        print(json.dumps(result, ensure_ascii=False) if args.as_json else f"[✗] {error}")
        return 1

    result = {
        "status": "passed",
        "evidenceRef": receipt.evidence_ref,
        "verifiedAt": receipt.verified_at.isoformat(),
        "expiresAt": receipt.expires_at.isoformat(),
        "verifiedKeyCount": 3,
    }
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"[✓] שלושת מפתחות Google מוגבלים; הקבלה תקפה עד {receipt.expires_at.isoformat()}.")
    return 0


def _load_access_token(credentials_path: str | Path | None) -> str:
    try:
        if credentials_path is not None:
            credentials, _ = google.auth.load_credentials_from_file(
                str(credentials_path),
                scopes=[READ_ONLY_SCOPE],
            )
        else:
            credentials, _ = google.auth.default(scopes=[READ_ONLY_SCOPE])
        credentials.refresh(GoogleAuthRequest())
    except (GoogleAuthError, OSError, ValueError) as error:
        raise GoogleKeySmokeError(
            "authentication_failed",
            "לא ניתן לאמת הרשאת קריאה ל-Google Cloud API Keys.",
        ) from error
    token = credentials.token
    if not isinstance(token, str) or len(token) < 10:
        raise GoogleKeySmokeError(
            "authentication_failed",
            "לא התקבל אסימון קריאה תקין מ-Google Cloud.",
        )
    return token


def _get_json(
    client: httpx.Client,
    path: str,
    *,
    params: dict[str, str] | None = None,
    failure_code: str,
) -> object:
    try:
        response = client.get(path, params=params)
    except httpx.HTTPError as error:
        raise GoogleKeySmokeError(
            "transport_failed",
            "לא ניתן היה להגיע ל-Google Cloud API Keys.",
        ) from error
    if response.status_code != 200:
        raise GoogleKeySmokeError(
            failure_code,
            "Google Cloud לא החזיר מטא-נתונים מורשים לאחד המפתחות.",
        )
    try:
        return response.json()
    except ValueError as error:
        raise GoogleKeySmokeError(
            "invalid_json",
            "Google Cloud החזיר תשובה שאינה JSON תקין.",
        ) from error


def _validate_lookup(payload: object) -> tuple[str, str]:
    if not isinstance(payload, dict):
        raise _contract_error()
    name = payload.get("name")
    parent = payload.get("parent")
    match = re.fullmatch(
        r"projects/(\d{6,20})/locations/global/keys/[A-Za-z0-9-]{8,128}",
        name or "",
    )
    if match is None or parent != f"projects/{match.group(1)}":
        raise _contract_error()
    return str(name), match.group(1)


def _validate_metadata(payload: object, expected_name: str) -> dict[str, object]:
    if (
        not isinstance(payload, dict)
        or payload.get("name") != expected_name
        or payload.get("deleteTime") is not None
        or bool(payload.get("serviceAccountEmail"))
        or not isinstance(payload.get("restrictions"), dict)
    ):
        raise _contract_error()
    return payload["restrictions"]


def _validate_restrictions(
    role: str,
    restrictions: dict[str, object],
    *,
    android_sha1: str,
    server_ip: str,
) -> None:
    expected_kind = GOOGLE_KEY_RESTRICTION_KINDS[role]
    present_kinds = CLIENT_RESTRICTION_FIELDS.intersection(restrictions)
    if present_kinds != {expected_kind} or not _valid_api_targets(role, restrictions):
        raise _restriction_error()
    client = restrictions.get(expected_kind)
    if not isinstance(client, dict):
        raise _restriction_error()
    if role == "android":
        applications = client.get("allowedApplications")
        valid = (
            isinstance(applications, list)
            and len(applications) == 1
            and isinstance(applications[0], dict)
            and applications[0].get("packageName") == GOOGLE_KEY_APPLICATION_ID
            and _safe_normalize_sha1(applications[0].get("sha1Fingerprint"))
            == android_sha1
        )
    elif role == "ios":
        valid = client.get("allowedBundleIds") == [GOOGLE_KEY_APPLICATION_ID]
    else:
        allowed_ips = client.get("allowedIps")
        valid = (
            isinstance(allowed_ips, list)
            and len(allowed_ips) == 1
            and _safe_normalize_allowed_ip(allowed_ips[0]) == server_ip
        )
    if not valid:
        raise _restriction_error()


def _valid_api_targets(role: str, restrictions: dict[str, object]) -> bool:
    targets = restrictions.get("apiTargets")
    if not isinstance(targets, list) or len(targets) != 1 or not isinstance(targets[0], dict):
        return False
    methods = targets[0].get("methods")
    return bool(
        str(targets[0].get("service", "")).lower() == GOOGLE_KEY_API_TARGETS[role]
        and (methods is None or methods == [])
    )


def _normalize_sha1(value: str) -> str:
    normalized = value.replace(":", "").strip().upper()
    if not re.fullmatch(r"[0-9A-F]{40}", normalized):
        raise ValueError("טביעת SHA-1 של Android חייבת להכיל 40 ספרות הקסדצימליות")
    return normalized


def _safe_normalize_sha1(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return _normalize_sha1(value)
    except ValueError:
        return None


def _normalize_public_ipv4(value: str) -> str:
    try:
        address = ipaddress.ip_address(value.strip())
    except ValueError as error:
        raise ValueError("כתובת השרת חייבת להיות IPv4 ציבורית קבועה") from error
    if not isinstance(address, ipaddress.IPv4Address) or not address.is_global:
        raise ValueError("כתובת השרת חייבת להיות IPv4 ציבורית קבועה")
    return str(address)


def _safe_normalize_allowed_ip(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        network = ipaddress.ip_network(value.strip(), strict=False)
    except ValueError:
        return None
    if not isinstance(network, ipaddress.IPv4Network) or network.prefixlen != 32:
        return None
    return str(network.network_address)


def _restriction_error() -> GoogleKeySmokeError:
    return GoogleKeySmokeError(
        "restriction_failed",
        "אחד ממפתחות Google אינו מוגבל בדיוק ליישום ול-API הנדרשים.",
    )


def _contract_error() -> GoogleKeySmokeError:
    return GoogleKeySmokeError(
        "contract_failed",
        "Google Cloud החזיר מבנה מפתח שאינו תואם לחוזה המאובטח.",
    )


def _evidence_error() -> GoogleKeySmokeError:
    return GoogleKeySmokeError(
        "evidence_invalid",
        "קובץ קבלות האימות הקיים אינו תקין ולכן לא שונה.",
    )


def _canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("חותמת הזמן חייבת לכלול אזור זמן")
    return value.astimezone(UTC)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
