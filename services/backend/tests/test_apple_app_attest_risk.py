import base64
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from transit_backend.apple_app_attest_receipt import (
    AppleAppAttestReceiptError,
    VerifiedAppAttestReceipt,
)
from transit_backend.apple_app_attest_risk import (
    DEVELOPMENT_RISK_URL,
    PRODUCTION_RISK_URL,
    AppleAppAttestRiskClient,
    AppleAppAttestRiskError,
    AppleAppAttestRiskNotModified,
)

NOW = datetime(2026, 8, 7, 5, 30, tzinfo=UTC)


class _ReceiptVerifier:
    def __init__(self, environment: str = "development") -> None:
        self.environment = environment
        self.error = False
        self.received = b""

    def verify(self, receipt, **kwargs):
        self.received = receipt
        assert kwargs["expected_public_key_spki"] == b"public-key"
        assert kwargs["expected_client_hash"] == b"client-hash"
        assert kwargs["expected_type"] == "RECEIPT"
        assert kwargs["now"] == NOW
        if self.error:
            raise AppleAppAttestReceiptError("invalid")
        return VerifiedAppAttestReceipt(
            receipt_type="RECEIPT",
            environment=self.environment,
            created_at=NOW,
            not_before=NOW + timedelta(days=1),
            expires_at=NOW + timedelta(days=60),
            risk_metric=4,
            client_hash=b"client-hash",
        )


def _private_key(tmp_path, key=None):
    private_key = key or ec.generate_private_key(ec.SECP256R1())
    suffix = "RSA" if isinstance(private_key, rsa.RSAPrivateKey) else "TEST"
    path = tmp_path / f"AuthKey_{suffix}.p8"
    path.write_bytes(
        private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return private_key, path


def _decode_part(value: str) -> dict[str, object]:
    padded = value + "=" * (-len(value) % 4)
    return json.loads(base64.urlsafe_b64decode(padded))


def test_risk_client_signs_request_and_validates_refreshed_receipt(tmp_path) -> None:
    private_key, path = _private_key(tmp_path)
    receipt_verifier = _ReceiptVerifier()

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == DEVELOPMENT_RISK_URL
        assert request.headers["content-type"] == "application/octet-stream"
        assert request.content == base64.b64encode(b"encrypted-original-receipt")
        token = request.headers["authorization"]
        assert not token.startswith("Bearer ")
        header, payload, signature = token.split(".")
        assert _decode_part(header) == {"alg": "ES256", "kid": "KEY123", "typ": "JWT"}
        assert _decode_part(payload) == {
            "iat": int(NOW.timestamp()),
            "iss": "TEAM123456",
        }
        raw_signature = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
        assert len(raw_signature) == 64
        r = int.from_bytes(raw_signature[:32], "big")
        s = int.from_bytes(raw_signature[32:], "big")
        private_key.public_key().verify(
            encode_dss_signature(r, s),
            f"{header}.{payload}".encode(),
            ec.ECDSA(hashes.SHA256()),
        )
        return httpx.Response(200, content=base64.b64encode(b"refreshed-receipt"))

    client = AppleAppAttestRiskClient(
        team_id="TEAM123456",
        key_id="KEY123",
        private_key_path=path,
        environment="development",
        receipt_verifier=receipt_verifier,  # type: ignore[arg-type]
        transport=httpx.MockTransport(handler),
    )
    result = client.assess(
        b"encrypted-original-receipt",
        expected_public_key_spki=b"public-key",
        expected_client_hash=b"client-hash",
        now=NOW,
    )

    assert receipt_verifier.received == b"refreshed-receipt"
    assert result.metric == 4
    assert result.not_before == NOW + timedelta(days=1)
    assert result.expires_at == NOW + timedelta(days=60)


def test_production_client_uses_production_endpoint(tmp_path) -> None:
    _, path = _private_key(tmp_path)
    requested = {"url": ""}

    def handler(request: httpx.Request) -> httpx.Response:
        requested["url"] = str(request.url)
        return httpx.Response(503)

    client = AppleAppAttestRiskClient(
        team_id="TEAM123456",
        key_id="KEY123",
        private_key_path=path,
        environment="production",
        receipt_verifier=_ReceiptVerifier("production"),  # type: ignore[arg-type]
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(AppleAppAttestRiskError):
        client.assess(
            b"receipt",
            expected_public_key_spki=b"public-key",
            expected_client_hash=b"client-hash",
            now=NOW,
        )
    assert requested["url"] == PRODUCTION_RISK_URL


@pytest.mark.parametrize(
    ("status", "code", "retryable"),
    [
        (400, "AppleRiskBadRequest", False),
        (401, "AppleRiskUnauthorized", False),
        (404, "AppleRiskNoData", False),
        (429, "AppleRiskRateLimited", True),
        (500, "AppleRiskServerError", True),
        (503, "AppleRiskUnavailable", True),
        (418, "AppleRiskHttp418", False),
    ],
)
def test_risk_client_classifies_apple_http_errors(
    tmp_path,
    status: int,
    code: str,
    retryable: bool,
) -> None:
    _, path = _private_key(tmp_path)
    client = AppleAppAttestRiskClient(
        team_id="TEAM123456",
        key_id="KEY123",
        private_key_path=path,
        environment="development",
        receipt_verifier=_ReceiptVerifier(),  # type: ignore[arg-type]
        transport=httpx.MockTransport(lambda _request: httpx.Response(status)),
    )
    with pytest.raises(AppleAppAttestRiskError) as caught:
        client.assess(
            b"receipt",
            expected_public_key_spki=b"public-key",
            expected_client_hash=b"client-hash",
            now=NOW,
        )
    assert caught.value.code == code
    assert caught.value.retryable is retryable


def test_risk_client_handles_not_modified_network_and_invalid_responses(tmp_path) -> None:
    _, path = _private_key(tmp_path)

    def client_for(handler, verifier=None):
        return AppleAppAttestRiskClient(
            team_id="TEAM123456",
            key_id="KEY123",
            private_key_path=path,
            environment="development",
            receipt_verifier=verifier or _ReceiptVerifier(),  # type: ignore[arg-type]
            transport=httpx.MockTransport(handler),
        )

    with pytest.raises(AppleAppAttestRiskNotModified):
        client_for(lambda _request: httpx.Response(304)).assess(
            b"receipt",
            expected_public_key_spki=b"public-key",
            expected_client_hash=b"client-hash",
            now=NOW,
        )

    def network_failure(_request):
        raise httpx.ConnectError("offline")

    with pytest.raises(AppleAppAttestRiskError, match="AppleRiskNetworkError"):
        client_for(network_failure).assess(
            b"receipt",
            expected_public_key_spki=b"public-key",
            expected_client_hash=b"client-hash",
            now=NOW,
        )

    for body in (b"", b"not-base64", b"x" * 300_001):
        with pytest.raises(AppleAppAttestRiskError, match="AppleRiskInvalidResponse"):
            client_for(lambda _request, body=body: httpx.Response(200, content=body)).assess(
                b"receipt",
                expected_public_key_spki=b"public-key",
                expected_client_hash=b"client-hash",
                now=NOW,
            )

    invalid_verifier = _ReceiptVerifier()
    invalid_verifier.error = True
    with pytest.raises(AppleAppAttestRiskError, match="AppleRiskReceiptInvalid"):
        client_for(
            lambda _request: httpx.Response(200, content=base64.b64encode(b"receipt")),
            invalid_verifier,
        ).assess(
            b"receipt",
            expected_public_key_spki=b"public-key",
            expected_client_hash=b"client-hash",
            now=NOW,
        )


def test_risk_client_rejects_invalid_credentials_and_timestamps(tmp_path) -> None:
    _, path = _private_key(tmp_path)
    with pytest.raises(ValueError, match="environment"):
        AppleAppAttestRiskClient(
            team_id="TEAM123456",
            key_id="KEY123",
            private_key_path=path,
            environment="production",
            receipt_verifier=_ReceiptVerifier(),  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="Team ID"):
        AppleAppAttestRiskClient(
            team_id="bad",
            key_id="KEY123",
            private_key_path=path,
            environment="development",
            receipt_verifier=_ReceiptVerifier(),  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="key ID"):
        AppleAppAttestRiskClient(
            team_id="TEAM123456",
            key_id="bad",
            private_key_path=path,
            environment="development",
            receipt_verifier=_ReceiptVerifier(),  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="could not be loaded"):
        AppleAppAttestRiskClient(
            team_id="TEAM123456",
            key_id="KEY123",
            private_key_path=tmp_path / "missing.p8",
            environment="development",
            receipt_verifier=_ReceiptVerifier(),  # type: ignore[arg-type]
        )
    _, rsa_path = _private_key(tmp_path, rsa.generate_private_key(65537, 2048))
    with pytest.raises(TypeError, match="P-256"):
        AppleAppAttestRiskClient(
            team_id="TEAM123456",
            key_id="KEY123",
            private_key_path=rsa_path,
            environment="development",
            receipt_verifier=_ReceiptVerifier(),  # type: ignore[arg-type]
        )

    client = AppleAppAttestRiskClient(
        team_id="TEAM123456",
        key_id="KEY123",
        private_key_path=path,
        environment="development",
        receipt_verifier=_ReceiptVerifier(),  # type: ignore[arg-type]
    )
    naive = NOW.replace(tzinfo=None)
    with pytest.raises(ValueError, match="timezone"):
        client.authentication_token(now=naive)
    with pytest.raises(ValueError, match="timezone"):
        client.assess(
            b"receipt",
            expected_public_key_spki=b"public-key",
            expected_client_hash=b"client-hash",
            now=naive,
        )
