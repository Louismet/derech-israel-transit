import base64
import binascii
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from .apple_app_attest_receipt import (
    AppleAppAttestReceiptError,
    AppleAppAttestReceiptVerifier,
    VerifiedAppAttestReceipt,
)

DEVELOPMENT_RISK_URL = (
    "https://data-development.appattest.apple.com/v1/attestationData"
)
PRODUCTION_RISK_URL = "https://data.appattest.apple.com/v1/attestationData"
MAXIMUM_RESPONSE_BYTES = 300_000


class AppleAppAttestRiskError(RuntimeError):
    def __init__(self, code: str, *, retryable: bool) -> None:
        super().__init__(code)
        self.code = code
        self.retryable = retryable


class AppleAppAttestRiskNotModified(AppleAppAttestRiskError):
    def __init__(self) -> None:
        super().__init__("AppleRiskNotModified", retryable=True)


@dataclass(frozen=True)
class AppleAppAttestRiskAssessment:
    receipt: bytes
    metric: int
    created_at: datetime
    not_before: datetime
    expires_at: datetime


class AppleAppAttestRiskClient:
    def __init__(
        self,
        *,
        team_id: str,
        key_id: str,
        private_key_path: str | Path,
        environment: Literal["development", "production"],
        receipt_verifier: AppleAppAttestReceiptVerifier,
        timeout_seconds: float = 15,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not (
            6 <= len(team_id.strip()) <= 64
            and team_id.strip().isascii()
            and team_id.strip().isalnum()
        ):
            raise ValueError("Apple Team ID was invalid")
        if not (
            6 <= len(key_id.strip()) <= 64
            and key_id.strip().isascii()
            and key_id.strip().isalnum()
        ):
            raise ValueError("Apple DeviceCheck key ID was invalid")
        self.team_id = team_id.strip()
        self.key_id = key_id.strip()
        self.environment = environment
        if receipt_verifier.environment != environment:
            raise ValueError("Apple receipt verifier environment did not match")
        self.receipt_verifier = receipt_verifier
        self.url = DEVELOPMENT_RISK_URL if environment == "development" else PRODUCTION_RISK_URL
        try:
            key = serialization.load_pem_private_key(
                Path(private_key_path).read_bytes(),
                password=None,
            )
        except (OSError, TypeError, ValueError) as error:
            raise ValueError("Apple DeviceCheck private key could not be loaded") from error
        if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(
            key.curve, ec.SECP256R1
        ):
            raise TypeError("Apple DeviceCheck private key must be P-256")
        self.private_key = key
        self.client = httpx.Client(timeout=timeout_seconds, transport=transport)

    def assess(
        self,
        receipt: bytes,
        *,
        expected_public_key_spki: bytes,
        expected_client_hash: bytes,
        now: datetime,
    ) -> AppleAppAttestRiskAssessment:
        instant = _aware_utc(now)
        try:
            response = self.client.post(
                self.url,
                headers={
                    "Authorization": self.authentication_token(now=instant),
                    "Content-Type": "application/octet-stream",
                    "Accept": "application/octet-stream",
                },
                content=base64.b64encode(receipt),
            )
        except httpx.TransportError as error:
            raise AppleAppAttestRiskError(
                "AppleRiskNetworkError",
                retryable=True,
            ) from error
        if response.status_code == 304:
            raise AppleAppAttestRiskNotModified()
        if response.status_code != 200:
            raise _http_error(response.status_code)
        body = response.content.strip()
        if not body or len(body) > MAXIMUM_RESPONSE_BYTES:
            raise AppleAppAttestRiskError(
                "AppleRiskInvalidResponse",
                retryable=True,
            )
        try:
            refreshed_receipt = base64.b64decode(body, validate=True)
        except (binascii.Error, ValueError) as error:
            raise AppleAppAttestRiskError(
                "AppleRiskInvalidResponse",
                retryable=True,
            ) from error
        try:
            verified = self.receipt_verifier.verify(
                refreshed_receipt,
                expected_public_key_spki=expected_public_key_spki,
                expected_client_hash=expected_client_hash,
                expected_type="RECEIPT",
                now=instant,
            )
        except AppleAppAttestReceiptError as error:
            raise AppleAppAttestRiskError(
                "AppleRiskReceiptInvalid",
                retryable=False,
            ) from error
        return _assessment(refreshed_receipt, verified)

    def authentication_token(self, *, now: datetime) -> str:
        instant = _aware_utc(now)
        header = _base64url_json(
            {
                "alg": "ES256",
                "kid": self.key_id,
                "typ": "JWT",
            }
        )
        payload = _base64url_json(
            {
                "iss": self.team_id,
                "iat": int(instant.timestamp()),
            }
        )
        signing_input = f"{header}.{payload}".encode()
        der_signature = self.private_key.sign(signing_input, ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der_signature)
        signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
        return f"{header}.{payload}.{_base64url(signature)}"


def _assessment(
    receipt: bytes,
    verified: VerifiedAppAttestReceipt,
) -> AppleAppAttestRiskAssessment:
    if (
        verified.receipt_type != "RECEIPT"
        or verified.risk_metric is None
        or verified.not_before is None
    ):
        raise AppleAppAttestRiskError(
            "AppleRiskReceiptInvalid",
            retryable=False,
        )
    return AppleAppAttestRiskAssessment(
        receipt=receipt,
        metric=verified.risk_metric,
        created_at=verified.created_at,
        not_before=verified.not_before,
        expires_at=verified.expires_at,
    )


def _http_error(status_code: int) -> AppleAppAttestRiskError:
    codes = {
        400: "AppleRiskBadRequest",
        401: "AppleRiskUnauthorized",
        404: "AppleRiskNoData",
        429: "AppleRiskRateLimited",
        500: "AppleRiskServerError",
        503: "AppleRiskUnavailable",
    }
    return AppleAppAttestRiskError(
        codes.get(status_code, f"AppleRiskHttp{status_code}"),
        retryable=status_code == 429 or status_code >= 500,
    )


def _base64url_json(value: dict[str, object]) -> str:
    encoded = json.dumps(value, separators=(",", ":"), sort_keys=True).encode()
    return _base64url(encoded)


def _base64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("Timestamp must include a timezone")
    return value.astimezone(UTC)
