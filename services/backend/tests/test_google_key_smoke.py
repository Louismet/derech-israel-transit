import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

import transit_backend.google_key_smoke as smoke_module
from transit_backend.google_key_smoke import (
    GoogleKeySmokeError,
    GoogleKeySmokeReceipt,
    main,
    run_google_key_smoke,
    write_google_key_evidence,
)
from transit_backend.release_contracts import (
    GOOGLE_KEY_API_TARGETS,
    GOOGLE_KEY_APPLICATION_ID,
    GOOGLE_KEY_RESTRICTION_KINDS,
)

NOW = datetime(2026, 8, 8, 18, tzinfo=UTC)
ANDROID_KEY = "android-google-key-value-1234567890"
IOS_KEY = "ios-google-key-value-12345678901234"
SERVER_KEY = "server-google-key-value-1234567890"
ACCESS_TOKEN = "oauth-access-token-value"
SHA1 = "AA:BB:CC:DD:EE:FF:00:11:22:33:44:55:66:77:88:99:AA:BB:CC:DD"
NORMALIZED_SHA1 = SHA1.replace(":", "")
SERVER_IP = "8.8.8.8"
PROJECT_NUMBER = "123456789012"
ROLE_BY_KEY = {ANDROID_KEY: "android", IOS_KEY: "ios", SERVER_KEY: "server"}
KEY_ID_BY_ROLE = {
    "android": "android-key-id",
    "ios": "ios-key-id-01",
    "server": "server-key-id",
}


def test_google_key_smoke_verifies_three_exact_restrictions_and_writes_receipt(
    tmp_path,
) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return _response_for(request)

    receipt = _run(transport=httpx.MockTransport(handler))

    evidence = receipt.as_evidence()
    serialized = json.dumps(evidence)
    assert receipt.expires_at == NOW + timedelta(days=30)
    assert receipt.evidence_ref.startswith("smoke/google-api-keys/20260808T180000Z-")
    assert evidence["details"]["apiTargets"] == GOOGLE_KEY_API_TARGETS
    assert evidence["details"]["restrictionKinds"] == GOOGLE_KEY_RESTRICTION_KINDS
    assert len(set(receipt.key_resource_hashes.values())) == 3
    assert all(secret not in serialized for secret in ROLE_BY_KEY)
    assert SERVER_IP not in serialized
    assert NORMALIZED_SHA1 not in serialized
    assert len(requests) == 6
    assert all(request.headers["authorization"] == f"Bearer {ACCESS_TOKEN}" for request in requests)

    path = tmp_path / "release-evidence.json"
    path.write_text(
        json.dumps(
            {
                "schemaVersion": 1,
                "checks": {"privacy_legal_review": {"status": "passed"}},
            }
        ),
        encoding="utf-8",
    )
    write_google_key_evidence(path, receipt)
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert "privacy_legal_review" in persisted["checks"]
    assert persisted["checks"]["google_key_restrictions"] == evidence


@pytest.mark.parametrize(
    ("role", "mutate"),
    (
        (
            "android",
            lambda value: value["androidKeyRestrictions"]["allowedApplications"][0].update(
                {"sha1Fingerprint": "0" * 40}
            ),
        ),
        (
            "android",
            lambda value: value.update(
                {"browserKeyRestrictions": {"allowedReferrers": ["*"]}}
            ),
        ),
        (
            "ios",
            lambda value: value["iosKeyRestrictions"].update(
                {"allowedBundleIds": [GOOGLE_KEY_APPLICATION_ID, "il.other.app"]}
            ),
        ),
        (
            "server",
            lambda value: value["serverKeyRestrictions"].update(
                {"allowedIps": ["8.8.8.0/24"]}
            ),
        ),
        (
            "server",
            lambda value: value.update(
                {"apiTargets": [{"service": "geocoding-backend.googleapis.com"}]}
            ),
        ),
    ),
)
def test_google_key_smoke_rejects_wrong_or_expansive_restrictions(role, mutate) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        response = _response_for(request)
        if not request.url.path.endswith(KEY_ID_BY_ROLE[role]):
            return response
        payload = response.json()
        mutate(payload["restrictions"])
        return httpx.Response(200, json=payload)

    with pytest.raises(GoogleKeySmokeError) as captured:
        _run(transport=httpx.MockTransport(handler))

    assert captured.value.code == "restriction_failed"


def test_google_key_smoke_rejects_cross_project_or_authorization_keys() -> None:
    def cross_project(request: httpx.Request) -> httpx.Response:
        response = _response_for(request)
        if request.url.path.startswith("/v2/projects/999999999999/"):
            payload = response.json()
            payload["name"] = payload["name"].replace(PROJECT_NUMBER, "999999999999")
            return httpx.Response(200, json=payload)
        if (
            request.url.path != "/v2/keys:lookupKey"
            or ROLE_BY_KEY[request.url.params["keyString"]] != "ios"
        ):
            return response
        payload = response.json()
        payload["parent"] = "projects/999999999999"
        payload["name"] = payload["name"].replace(PROJECT_NUMBER, "999999999999")
        return httpx.Response(200, json=payload)

    with pytest.raises(GoogleKeySmokeError) as captured:
        _run(transport=httpx.MockTransport(cross_project))
    assert captured.value.code == "key_set_mismatch"

    def authorization_key(request: httpx.Request) -> httpx.Response:
        response = _response_for(request)
        if request.url.path.endswith(KEY_ID_BY_ROLE["server"]):
            payload = response.json()
            payload["serviceAccountEmail"] = "unsafe@example.iam.gserviceaccount.com"
            return httpx.Response(200, json=payload)
        return response

    with pytest.raises(GoogleKeySmokeError) as captured:
        _run(transport=httpx.MockTransport(authorization_key))
    assert captured.value.code == "contract_failed"


def test_google_key_smoke_redacts_transport_http_and_json_failures() -> None:
    scenarios = (
        (lambda request: httpx.Response(403, text=SERVER_KEY), "key_lookup_failed"),
        (lambda request: httpx.Response(200, text=SERVER_KEY), "invalid_json"),
        (
            lambda request: (_ for _ in ()).throw(httpx.ConnectError(SERVER_KEY)),
            "transport_failed",
        ),
    )
    for handler, code in scenarios:
        with pytest.raises(GoogleKeySmokeError) as captured:
            _run(transport=httpx.MockTransport(handler))
        assert captured.value.code == code
        assert SERVER_KEY not in str(captured.value)


@pytest.mark.parametrize(
    ("overrides", "error"),
    (
        ({"ios_api_key": ANDROID_KEY}, "נפרדים"),
        ({"android_sha1": "short"}, "SHA-1"),
        ({"server_ip": "10.0.0.1"}, "ציבורית"),
        ({"server_ip": "2001:4860:4860::8888"}, "IPv4"),
        ({"timeout_seconds": 0}, "ההמתנה"),
        ({"now": NOW.replace(tzinfo=None)}, "אזור זמן"),
        ({"access_token": "short"}, "אסימון"),
    ),
)
def test_google_key_smoke_validates_safe_inputs(overrides, error) -> None:
    values = {
        "android_api_key": ANDROID_KEY,
        "ios_api_key": IOS_KEY,
        "server_api_key": SERVER_KEY,
        "android_sha1": SHA1,
        "server_ip": SERVER_IP,
        "access_token": ACCESS_TOKEN,
        "now": NOW,
    }
    values.update(overrides)
    with pytest.raises(ValueError, match=error):
        run_google_key_smoke(**values)


def test_google_access_token_loader_supports_default_file_and_safe_failure(
    tmp_path,
    monkeypatch,
) -> None:
    class Credentials:
        token = None

        def refresh(self, request) -> None:
            self.token = ACCESS_TOKEN

    default_credentials = Credentials()
    file_credentials = Credentials()
    monkeypatch.setattr(
        smoke_module.google.auth,
        "default",
        lambda **kwargs: (default_credentials, PROJECT_NUMBER),
    )
    monkeypatch.setattr(
        smoke_module.google.auth,
        "load_credentials_from_file",
        lambda *args, **kwargs: (file_credentials, PROJECT_NUMBER),
    )

    assert smoke_module._load_access_token(None) == ACCESS_TOKEN
    assert smoke_module._load_access_token(tmp_path / "credentials.json") == ACCESS_TOKEN

    monkeypatch.setattr(
        smoke_module.google.auth,
        "default",
        lambda **kwargs: (_ for _ in ()).throw(ValueError(SERVER_KEY)),
    )
    with pytest.raises(GoogleKeySmokeError) as captured:
        smoke_module._load_access_token(None)
    assert captured.value.code == "authentication_failed"
    assert SERVER_KEY not in str(captured.value)

    class EmptyCredentials:
        token = None

        def refresh(self, request) -> None:
            pass

    monkeypatch.setattr(
        smoke_module.google.auth,
        "default",
        lambda **kwargs: (EmptyCredentials(), PROJECT_NUMBER),
    )
    with pytest.raises(GoogleKeySmokeError) as captured:
        smoke_module._load_access_token(None)
    assert captured.value.code == "authentication_failed"


def test_google_key_writer_refuses_invalid_file_and_redacts_write_failure(
    tmp_path,
    monkeypatch,
) -> None:
    path = tmp_path / "evidence.json"
    path.write_text(SERVER_KEY, encoding="utf-8")
    with pytest.raises(GoogleKeySmokeError) as captured:
        write_google_key_evidence(path, _receipt())
    assert captured.value.code == "evidence_invalid"
    assert path.read_text(encoding="utf-8") == SERVER_KEY

    path.unlink()
    monkeypatch.setattr(
        Path,
        "write_text",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError(SERVER_KEY)),
    )
    with pytest.raises(GoogleKeySmokeError) as captured:
        write_google_key_evidence(path, _receipt())
    assert captured.value.code == "evidence_write_failed"
    assert SERVER_KEY not in str(captured.value)

    monkeypatch.undo()
    path.write_text(json.dumps({"schemaVersion": 2, "checks": {}}), encoding="utf-8")
    with pytest.raises(GoogleKeySmokeError) as captured:
        write_google_key_evidence(path, _receipt())
    assert captured.value.code == "evidence_invalid"


def test_google_key_cli_writes_safe_machine_output(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(smoke_module, "run_google_key_smoke", lambda *args, **kwargs: _receipt())
    backend = tmp_path / "backend.env"
    mobile = tmp_path / "mobile.env"
    output = tmp_path / "evidence.json"
    backend.write_text(f"GOOGLE_MAPS_SERVER_API_KEY={SERVER_KEY}\n", encoding="utf-8")
    mobile.write_text(
        f"GOOGLE_MAPS_ANDROID_API_KEY={ANDROID_KEY}\nGOOGLE_MAPS_IOS_API_KEY={IOS_KEY}\n",
        encoding="utf-8",
    )
    arguments = [
        "--backend-env-file",
        str(backend),
        "--mobile-env-file",
        str(mobile),
        "--android-sha1",
        SHA1,
        "--server-ip",
        SERVER_IP,
        "--output",
        str(output),
        "--json",
    ]
    assert main(arguments) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "passed"
    assert output.is_file()
    assert all(secret not in json.dumps(result) for secret in ROLE_BY_KEY)

    monkeypatch.setattr(
        smoke_module,
        "run_google_key_smoke",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            GoogleKeySmokeError("restriction_failed", "כשל בטוח")
        ),
    )
    assert main(arguments) == 1
    assert json.loads(capsys.readouterr().out)["code"] == "restriction_failed"

    monkeypatch.setattr(smoke_module, "run_google_key_smoke", lambda *args, **kwargs: _receipt())
    assert main(arguments[:-1]) == 0
    assert "שלושת מפתחות Google" in capsys.readouterr().out


def test_google_key_contract_helpers_fail_closed() -> None:
    with pytest.raises(GoogleKeySmokeError):
        smoke_module._validate_lookup([])
    with pytest.raises(GoogleKeySmokeError):
        smoke_module._validate_lookup(
            {
                "parent": f"projects/{PROJECT_NUMBER}",
                "name": "projects/wrong/locations/global/keys/key-id-123",
            }
        )
    with pytest.raises(GoogleKeySmokeError):
        smoke_module._validate_restrictions(
            "ios",
            {
                "apiTargets": [{"service": GOOGLE_KEY_API_TARGETS["ios"]}],
                "iosKeyRestrictions": [],
            },
            android_sha1=NORMALIZED_SHA1,
            server_ip=SERVER_IP,
        )
    assert smoke_module._valid_api_targets("ios", {"apiTargets": []}) is False
    assert smoke_module._safe_normalize_sha1(None) is None
    assert smoke_module._safe_normalize_sha1("bad") is None
    assert smoke_module._safe_normalize_allowed_ip(None) is None
    assert smoke_module._safe_normalize_allowed_ip("bad") is None
    with pytest.raises(ValueError, match="IPv4"):
        smoke_module._normalize_public_ipv4("bad")


def _run(*, transport: httpx.BaseTransport) -> GoogleKeySmokeReceipt:
    return run_google_key_smoke(
        ANDROID_KEY,
        IOS_KEY,
        SERVER_KEY,
        android_sha1=SHA1,
        server_ip=SERVER_IP,
        access_token=ACCESS_TOKEN,
        now=NOW,
        transport=transport,
    )


def _response_for(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/v2/keys:lookupKey":
        role = ROLE_BY_KEY[request.url.params["keyString"]]
        name = (
            f"projects/{PROJECT_NUMBER}/locations/global/keys/{KEY_ID_BY_ROLE[role]}"
        )
        return httpx.Response(
            200,
            json={"parent": f"projects/{PROJECT_NUMBER}", "name": name},
        )
    role = next(
        role
        for role, key_id in KEY_ID_BY_ROLE.items()
        if request.url.path.endswith(key_id)
    )
    restrictions: dict[str, object] = {
        "apiTargets": [{"service": GOOGLE_KEY_API_TARGETS[role]}],
    }
    if role == "android":
        restrictions["androidKeyRestrictions"] = {
            "allowedApplications": [
                {
                    "packageName": GOOGLE_KEY_APPLICATION_ID,
                    "sha1Fingerprint": NORMALIZED_SHA1,
                }
            ]
        }
    elif role == "ios":
        restrictions["iosKeyRestrictions"] = {
            "allowedBundleIds": [GOOGLE_KEY_APPLICATION_ID]
        }
    else:
        restrictions["serverKeyRestrictions"] = {"allowedIps": [f"{SERVER_IP}/32"]}
    return httpx.Response(
        200,
        json={
            "name": (
                f"projects/{PROJECT_NUMBER}/locations/global/keys/"
                f"{KEY_ID_BY_ROLE[role]}"
            ),
            "restrictions": restrictions,
        },
    )


def _receipt() -> GoogleKeySmokeReceipt:
    return GoogleKeySmokeReceipt(
        verified_at=NOW,
        expires_at=NOW + timedelta(days=30),
        evidence_ref="smoke/google-api-keys/test-receipt",
        project_number_hash="a" * 64,
        key_resource_hashes={"android": "b" * 64, "ios": "c" * 64, "server": "d" * 64},
        restriction_hashes={"android": "e" * 64, "ios": "f" * 64, "server": "1" * 64},
        android_certificate_hash="2" * 64,
        server_ip_hash="3" * 64,
    )
