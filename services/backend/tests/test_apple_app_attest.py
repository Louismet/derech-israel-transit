import base64
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import cbor2
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from transit_backend.apple_app_attest import (
    APPLE_APP_ATTEST_EKU,
    APPLE_APP_ATTEST_ROOT_SHA256,
    AppleAppAttestVerificationError,
    AppleAppAttestVerifier,
    _aware_utc,
    _decode_apple_nonce_extension,
    _load_certificate_chain,
    _parse_authenticator_header,
    _read_der_value,
    _require_p256_key,
    _verify_certificate_signature,
)
from transit_backend.apple_app_attest_receipt import AppleAppAttestReceiptError

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "apple-app-attest-official.json"
APP_ID = "1234567890.com.example.myapp"
NOW = datetime(2026, 8, 7, 5, 30, tzinfo=UTC)


def _official_fixture() -> dict[str, str]:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def _encoded(value: object) -> str:
    return base64.b64encode(cbor2.dumps(value)).decode()


def _spki(private_key: ec.EllipticCurvePrivateKey) -> bytes:
    return private_key.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def _assertion(
    private_key: ec.EllipticCurvePrivateKey,
    *,
    challenge: str,
    app_id: str = APP_ID,
    counter: int = 1,
    flags: int = 0,
    extension: bytes = b"",
) -> str:
    auth_data = (
        hashlib.sha256(app_id.encode()).digest()
        + bytes([flags])
        + counter.to_bytes(4, "big")
        + extension
    )
    client_data_hash = hashlib.sha256(challenge.encode()).digest()
    nonce = hashlib.sha256(auth_data + client_data_hash).digest()
    signature = private_key.sign(nonce, ec.ECDSA(hashes.SHA256()))
    return _encoded({"signature": signature, "authenticatorData": auth_data})


def _nonce_extension(nonce: bytes) -> bytes:
    return b"\x30\x24\xa1\x22\x04\x20" + nonce


def _generated_attestation(
    *,
    challenge: str,
    app_id: str = APP_ID,
    environment: str = "development",
    flags: int = 0x40,
    counter: int = 0,
    credential_id: bytes | None = None,
    credential_length: int | None = None,
    nonce_override: bytes | None = None,
    include_nonce: bool = True,
    curve: ec.EllipticCurve | None = None,
) -> tuple[str, str]:
    private_key = ec.generate_private_key(curve or ec.SECP256R1())
    public_point = private_key.public_key().public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    key_id_bytes = hashlib.sha256(public_point).digest()
    key_id = base64.b64encode(key_id_bytes).decode()
    stored_credential_id = credential_id if credential_id is not None else key_id_bytes
    declared_length = (
        credential_length if credential_length is not None else len(stored_credential_id)
    )
    aaguid = b"appattestdevelop" if environment == "development" else b"appattest" + b"\0" * 7
    auth_data = (
        hashlib.sha256(app_id.encode()).digest()
        + bytes([flags])
        + counter.to_bytes(4, "big")
        + aaguid
        + declared_length.to_bytes(2, "big")
        + stored_credential_id
    )
    expected_nonce = hashlib.sha256(
        auth_data + hashlib.sha256(challenge.encode()).digest()
    ).digest()
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(private_key.public_key())
        .serial_number(1)
        .not_valid_before(NOW - timedelta(days=1))
        .not_valid_after(NOW + timedelta(days=1))
    )
    if include_nonce:
        builder = builder.add_extension(
            x509.UnrecognizedExtension(
                x509.ObjectIdentifier("1.2.840.113635.100.8.2"),
                _nonce_extension(nonce_override or expected_nonce),
            ),
            critical=False,
        )
    certificate = builder.sign(private_key, hashes.SHA256()).public_bytes(
        serialization.Encoding.DER
    )
    return (
        _encoded(
            {
                "fmt": "apple-appattest",
                "attStmt": {"x5c": [certificate, certificate], "receipt": b"receipt"},
                "authData": auth_data,
            }
        ),
        key_id,
    )


def test_official_apple_attestation_vector_validates_end_to_end() -> None:
    fixture = _official_fixture()
    verifier = AppleAppAttestVerifier(app_id=fixture["appId"], environment="production")

    # Apple's published vector passes the UTF-8 challenge directly as clientDataHash.
    registration = verifier._verify_attestation_client_data_hash(
        fixture["attestationObject"],
        key_id=fixture["keyId"],
        client_data_hash=fixture["challenge"].encode(),
        now=datetime.fromisoformat(fixture["validAt"]),
    )

    assert len(registration.public_key_spki) == 91
    assert len(registration.receipt) > 1_000
    assert registration.environment == "production"
    assert verifier.root_certificate.fingerprint(hashes.SHA256()).hex() == (
        APPLE_APP_ATTEST_ROOT_SHA256
    )


def test_public_attestation_path_matches_expo_hashing(monkeypatch) -> None:
    verifier = AppleAppAttestVerifier(app_id=APP_ID, environment="development")
    attestation, key_id = _generated_attestation(challenge="fresh-challenge")
    monkeypatch.setattr(verifier, "_verify_certificate_chain", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        verifier.receipt_verifier,
        "verify",
        lambda *_args, **_kwargs: SimpleNamespace(
            created_at=NOW,
            expires_at=NOW + timedelta(days=30),
        ),
    )

    registration = verifier.verify_attestation(
        attestation,
        key_id=key_id,
        challenge="fresh-challenge",
        now=NOW,
    )

    assert registration.environment == "development"
    assert registration.receipt == b"receipt"


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        ({"app_id": "wrong.app"}, "app ID"),
        ({"flags": 0}, "credential flag"),
        ({"counter": 1}, "counter"),
        ({"environment": "production"}, "environment"),
        ({"credential_length": 31}, "length"),
        ({"credential_id": b"x" * 32}, "credential ID"),
        ({"nonce_override": b"x" * 32}, "nonce"),
        ({"include_nonce": False}, "nonce extension"),
        ({"curve": ec.SECP384R1()}, "P-256"),
    ],
)
def test_generated_attestation_rejects_critical_mismatches(
    monkeypatch,
    overrides: dict[str, object],
    match: str,
) -> None:
    verifier = AppleAppAttestVerifier(app_id=APP_ID, environment="development")
    attestation, key_id = _generated_attestation(
        challenge="fresh-challenge",
        **overrides,
    )
    monkeypatch.setattr(verifier, "_verify_certificate_chain", lambda *_args, **_kwargs: None)
    with pytest.raises(AppleAppAttestVerificationError, match=match):
        verifier.verify_attestation(
            attestation,
            key_id=key_id,
            challenge="fresh-challenge",
            now=NOW,
        )


def test_attestation_rejects_invalid_key_id_and_certificate_time() -> None:
    fixture = _official_fixture()
    verifier = AppleAppAttestVerifier(app_id=fixture["appId"], environment="production")
    valid_at = datetime.fromisoformat(fixture["validAt"])

    with pytest.raises(AppleAppAttestVerificationError, match="key ID"):
        verifier._verify_attestation_client_data_hash(
            fixture["attestationObject"],
            key_id="x" * 44,
            client_data_hash=fixture["challenge"].encode(),
            now=valid_at,
        )
    with pytest.raises(AppleAppAttestVerificationError, match="validity"):
        verifier._verify_attestation_client_data_hash(
            fixture["attestationObject"],
            key_id=fixture["keyId"],
            client_data_hash=fixture["challenge"].encode(),
            now=NOW,
        )


def test_assertion_signature_app_and_counter_are_verified() -> None:
    private_key = ec.generate_private_key(ec.SECP256R1())
    verifier = AppleAppAttestVerifier(app_id=APP_ID, environment="development")
    assertion = _assertion(
        private_key,
        challenge="challenge-1",
        counter=4,
        extension=b"supported-newer-ios-extension",
    )

    result = verifier.verify_assertion(
        assertion,
        public_key_spki=_spki(private_key),
        challenge="challenge-1",
        previous_counter=3,
    )
    assert result.counter == 4

    with pytest.raises(AppleAppAttestVerificationError, match="signature"):
        verifier.verify_assertion(
            assertion,
            public_key_spki=_spki(private_key),
            challenge="different",
            previous_counter=3,
        )
    with pytest.raises(AppleAppAttestVerificationError, match="replayed"):
        verifier.verify_assertion(
            assertion,
            public_key_spki=_spki(private_key),
            challenge="challenge-1",
            previous_counter=4,
        )
    wrong_app_assertion = _assertion(
        private_key,
        challenge="challenge-1",
        app_id="wrong.app",
    )
    with pytest.raises(AppleAppAttestVerificationError, match="app ID"):
        verifier.verify_assertion(
            wrong_app_assertion,
            public_key_spki=_spki(private_key),
            challenge="challenge-1",
            previous_counter=0,
        )


@pytest.mark.parametrize(
    ("assertion", "match"),
    [
        ("not-base64", "Base64"),
        (base64.b64encode(b"\x1a").decode(), "CBOR"),
        (base64.b64encode(cbor2.dumps({}) + b"x").decode(), "trailing"),
        (_encoded([]), "format"),
        (_encoded({}), "fields"),
    ],
)
def test_assertion_rejects_malformed_encodings(assertion: str, match: str) -> None:
    verifier = AppleAppAttestVerifier(app_id=APP_ID, environment="development")
    with pytest.raises(AppleAppAttestVerificationError, match=match):
        verifier.verify_assertion(
            assertion,
            public_key_spki=b"bad",
            challenge="challenge",
            previous_counter=0,
        )


def test_assertion_rejects_invalid_stored_public_keys() -> None:
    private_key = ec.generate_private_key(ec.SECP256R1())
    assertion = _assertion(private_key, challenge="challenge")
    verifier = AppleAppAttestVerifier(app_id=APP_ID, environment="development")
    with pytest.raises(AppleAppAttestVerificationError, match="Stored Apple public key"):
        verifier.verify_assertion(
            assertion,
            public_key_spki=b"bad",
            challenge="challenge",
            previous_counter=0,
        )
    p384_key = ec.generate_private_key(ec.SECP384R1())
    with pytest.raises(AppleAppAttestVerificationError, match="P-256"):
        verifier.verify_assertion(
            assertion,
            public_key_spki=_spki(p384_key),
            challenge="challenge",
            previous_counter=0,
        )


def test_root_certificate_is_pinned_and_configuration_is_validated(tmp_path) -> None:
    with pytest.raises(ValueError, match="prefix"):
        AppleAppAttestVerifier(app_id="invalid", environment="development")
    with pytest.raises(ValueError, match="could not be loaded"):
        AppleAppAttestVerifier(
            app_id=APP_ID,
            environment="development",
            root_certificate_path=tmp_path / "missing.pem",
        )
    fake_root = tmp_path / "fake.pem"
    fake_root.write_bytes(
        x509.load_pem_x509_certificate(
            AppleAppAttestVerifier(
                app_id=APP_ID,
                environment="development",
            ).root_certificate.public_bytes(serialization.Encoding.PEM)
        ).public_bytes(serialization.Encoding.PEM).replace(b"A", b"B", 1)
    )
    with pytest.raises(ValueError):
        AppleAppAttestVerifier(
            app_id=APP_ID,
            environment="development",
            root_certificate_path=fake_root,
        )


def test_strict_der_and_authenticator_parsers_reject_ambiguous_data() -> None:
    nonce = b"n" * 32
    assert _decode_apple_nonce_extension(_nonce_extension(nonce)) == nonce
    assert _read_der_value(b"\x04\x81\x01x", expected_tag=4) == (b"x", b"")
    assert _parse_authenticator_header(b"r" * 32 + b"\x40" + b"\0\0\0\x05") == (
        b"r" * 32,
        0x40,
        5,
    )

    invalid_der = (
        b"",
        b"\x31\x00",
        b"\x30\x80",
        b"\x30\x83\x00\x00\x00",
        b"\x30\x02x",
        _nonce_extension(nonce) + b"x",
        b"\x30\x03\xa1\x01x",
        b"\x30\x05\xa1\x03\x04\x01x",
    )
    for value in invalid_der:
        with pytest.raises(AppleAppAttestVerificationError):
            _decode_apple_nonce_extension(value)
    with pytest.raises(AppleAppAttestVerificationError, match="truncated"):
        _parse_authenticator_header(b"short")
    with pytest.raises(AppleAppAttestVerificationError, match="certificate"):
        _load_certificate_chain([b"bad", b"bad"])
    with pytest.raises(AppleAppAttestVerificationError, match="P-256"):
        _require_p256_key(object())


@pytest.mark.parametrize(
    ("payload", "match"),
    [
        ({"fmt": "wrong"}, "format"),
        ({"fmt": "apple-appattest", "attStmt": {}, "authData": "wrong"}, "fields"),
        (
            {
                "fmt": "apple-appattest",
                "attStmt": {"x5c": [], "receipt": b""},
                "authData": b"x" * 87,
            },
            "statement",
        ),
        (
            {
                "fmt": "apple-appattest",
                "attStmt": {"x5c": [b"one", b"two"], "receipt": b"receipt"},
                "authData": b"short",
            },
            "authenticator data length",
        ),
    ],
)
def test_attestation_rejects_malformed_top_level_fields(payload: object, match: str) -> None:
    verifier = AppleAppAttestVerifier(app_id=APP_ID, environment="development")
    with pytest.raises(AppleAppAttestVerificationError, match=match):
        verifier._verify_attestation_client_data_hash(
            _encoded(payload),
            key_id=base64.b64encode(b"k" * 32).decode(),
            client_data_hash=b"hash",
            now=NOW,
        )


def test_attestation_rejects_public_key_and_receipt_mismatches(monkeypatch) -> None:
    verifier = AppleAppAttestVerifier(app_id=APP_ID, environment="development")
    attestation, _ = _generated_attestation(challenge="fresh-challenge")
    monkeypatch.setattr(verifier, "_verify_certificate_chain", lambda *_args, **_kwargs: None)
    with pytest.raises(AppleAppAttestVerificationError, match="key ID did not match"):
        verifier.verify_attestation(
            attestation,
            key_id=base64.b64encode(b"x" * 32).decode(),
            challenge="fresh-challenge",
            now=NOW,
        )

    _attestation, key_id = _generated_attestation(challenge="fresh-challenge")
    monkeypatch.setattr(
        verifier.receipt_verifier,
        "verify",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AppleAppAttestReceiptError("invalid")
        ),
    )
    with pytest.raises(AppleAppAttestVerificationError, match="receipt"):
        verifier.verify_attestation(
            _attestation,
            key_id=key_id,
            challenge="fresh-challenge",
            now=NOW,
        )


def test_attestation_certificate_failures_are_fail_closed(tmp_path) -> None:
    verifier = AppleAppAttestVerifier(app_id=APP_ID, environment="development")
    fixture = _official_fixture()
    decoded = cbor2.loads(base64.b64decode(fixture["attestationObject"]))
    credential, _intermediate = _load_certificate_chain(decoded["attStmt"]["x5c"])
    with pytest.raises(AppleAppAttestVerificationError, match="credential issuer"):
        verifier._verify_certificate_chain(
            credential,
            verifier.root_certificate,
            now=datetime.fromisoformat(fixture["validAt"]),
        )

    generated, _ = _generated_attestation(challenge="challenge")
    generated_values = cbor2.loads(base64.b64decode(generated))["attStmt"]["x5c"]
    self_signed, _ = _load_certificate_chain(generated_values)
    with pytest.raises(AppleAppAttestVerificationError, match="intermediate issuer"):
        verifier._verify_certificate_chain(self_signed, self_signed, now=NOW)

    verifier.root_certificate = self_signed
    with pytest.raises(AppleAppAttestVerificationError, match="constraints were missing"):
        verifier._verify_certificate_chain(self_signed, self_signed, now=NOW)

    constrained_key = ec.generate_private_key(ec.SECP256R1())
    constrained_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "invalid role")])
    constrained = (
        x509.CertificateBuilder()
        .subject_name(constrained_name)
        .issuer_name(constrained_name)
        .public_key(constrained_key.public_key())
        .serial_number(42)
        .not_valid_before(NOW - timedelta(days=1))
        .not_valid_after(NOW + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([APPLE_APP_ATTEST_EKU, ExtendedKeyUsageOID.CLIENT_AUTH]),
            critical=False,
        )
        .sign(constrained_key, hashes.SHA256())
    )
    verifier.root_certificate = constrained
    with pytest.raises(AppleAppAttestVerificationError, match="constraints were invalid"):
        verifier._verify_certificate_chain(constrained, constrained, now=NOW)

    with pytest.raises(AppleAppAttestVerificationError, match="key type"):
        _verify_certificate_signature(constrained, SimpleNamespace(public_key=lambda: object()))
    other_key = ec.generate_private_key(ec.SECP256R1())
    other = (
        x509.CertificateBuilder()
        .subject_name(constrained_name)
        .issuer_name(constrained_name)
        .public_key(other_key.public_key())
        .serial_number(43)
        .not_valid_before(NOW - timedelta(days=1))
        .not_valid_after(NOW + timedelta(days=1))
        .sign(other_key, hashes.SHA256())
    )
    with pytest.raises(AppleAppAttestVerificationError, match="signature"):
        _verify_certificate_signature(constrained, other)
    with pytest.raises(ValueError, match="timezone"):
        _aware_utc(NOW.replace(tzinfo=None))

    fake_root_key = ec.generate_private_key(ec.SECP256R1())
    fake_root = (
        x509.CertificateBuilder()
        .subject_name(constrained_name)
        .issuer_name(constrained_name)
        .public_key(fake_root_key.public_key())
        .serial_number(44)
        .not_valid_before(NOW - timedelta(days=1))
        .not_valid_after(NOW + timedelta(days=1))
        .sign(fake_root_key, hashes.SHA256())
    )
    fake_root_path = tmp_path / "valid-but-untrusted-root.pem"
    fake_root_path.write_bytes(fake_root.public_bytes(serialization.Encoding.PEM))
    with pytest.raises(ValueError, match="fingerprint"):
        AppleAppAttestVerifier(
            app_id=APP_ID,
            environment="development",
            root_certificate_path=fake_root_path,
        )
