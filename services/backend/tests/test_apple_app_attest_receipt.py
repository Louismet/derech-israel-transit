import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import cbor2
import pytest
from asn1crypto import cms
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID

import transit_backend.apple_app_attest_receipt as receipt_module
from transit_backend.apple_app_attest_receipt import (
    AppleAppAttestReceiptError,
    AppleAppAttestReceiptVerifier,
    _aware_utc,
    _decode_signed_data,
    _hash_algorithm,
    _parse_receipt_payload,
    _receipt_public_key,
    _receipt_time,
    _ReceiptAttribute,
    _ReceiptPayload,
    _required_text,
    _signed_content,
    _signer_certificate,
    _verify_receipt_chain,
    _verify_receipt_signature,
    _verify_signature,
)

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "apple-app-attest-official.json"
APP_ID = "1234567890.com.example.myapp"
NOW = datetime(2026, 8, 7, 5, 30, tzinfo=UTC)
CLIENT_HASH = b"client-hash-for-app-attest"


def _certificate(
    *,
    subject_name: str,
    key: ec.EllipticCurvePrivateKey,
    issuer_name: x509.Name,
    issuer_key: ec.EllipticCurvePrivateKey,
    ca: bool,
    serial: int,
) -> x509.Certificate:
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject_name)])
    return (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer_name)
        .public_key(key.public_key())
        .serial_number(serial)
        .not_valid_before(NOW - timedelta(days=365))
        .not_valid_after(NOW + timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=not ca,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=ca,
                crl_sign=ca,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(issuer_key, hashes.SHA256())
    )


def _time(value: datetime) -> bytes:
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z").encode()


def _generated_receipt(
    tmp_path,
    monkeypatch,
    *,
    receipt_type: str = "RECEIPT",
    app_id: str = APP_ID,
    environment: str = "development",
    client_hash: bytes = CLIENT_HASH,
    created_at: datetime = NOW,
    not_before: datetime | None = None,
    expires_at: datetime | None = None,
    risk_metric: bytes = b"5",
    field_overrides: dict[int, bytes | None] | None = None,
    include_chain: bool = True,
    intermediate_ca: bool = True,
) -> tuple[bytes, bytes, Path]:
    root_key = ec.generate_private_key(ec.SECP256R1())
    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test root")])
    root = _certificate(
        subject_name="test root",
        key=root_key,
        issuer_name=root_name,
        issuer_key=root_key,
        ca=True,
        serial=1,
    )
    intermediate_key = ec.generate_private_key(ec.SECP256R1())
    intermediate = _certificate(
        subject_name="test intermediate",
        key=intermediate_key,
        issuer_name=root.subject,
        issuer_key=root_key,
        ca=intermediate_ca,
        serial=2,
    )
    signing_key = ec.generate_private_key(ec.SECP256R1())
    signing = _certificate(
        subject_name="test receipt signer",
        key=signing_key,
        issuer_name=intermediate.subject,
        issuer_key=intermediate_key,
        ca=False,
        serial=3,
    )
    attested_key = ec.generate_private_key(ec.SECP256R1())
    attested = _certificate(
        subject_name="test attested key",
        key=attested_key,
        issuer_name=root.subject,
        issuer_key=root_key,
        ca=False,
        serial=4,
    )
    expected_spki = attested_key.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    fields: dict[int, bytes] = {
        2: app_id.encode(),
        3: attested.public_bytes(serialization.Encoding.DER),
        4: client_hash,
        5: b"opaque-token",
        6: receipt_type.encode(),
        7: environment.encode(),
        12: _time(created_at),
        21: _time(expires_at or NOW + timedelta(days=60)),
    }
    if receipt_type == "RECEIPT":
        fields[17] = risk_metric
        fields[19] = _time(not_before or NOW + timedelta(days=1))
    for field_type, value in (field_overrides or {}).items():
        if value is None:
            fields.pop(field_type, None)
        else:
            fields[field_type] = value
    payload = _ReceiptPayload(
        [
            _ReceiptAttribute({"type": field_type, "version": 1, "value": value})
            for field_type, value in fields.items()
        ]
    ).dump()
    builder = pkcs7.PKCS7SignatureBuilder().set_data(payload).add_signer(
        signing,
        signing_key,
        hashes.SHA256(),
    )
    if include_chain:
        builder = builder.add_certificate(intermediate).add_certificate(root)
    receipt = builder.sign(
        serialization.Encoding.DER,
        [pkcs7.PKCS7Options.Binary],
    )
    root_path = tmp_path / "root.pem"
    root_path.write_bytes(root.public_bytes(serialization.Encoding.PEM))
    monkeypatch.setattr(
        receipt_module,
        "APPLE_ROOT_CA_G3_SHA256",
        root.fingerprint(hashes.SHA256()).hex(),
    )
    return receipt, expected_spki, root_path


def test_official_apple_attest_receipt_validates_independently() -> None:
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    attestation = cbor2.loads(base64.b64decode(fixture["attestationObject"]))
    credential = x509.load_der_x509_certificate(attestation["attStmt"]["x5c"][0])
    expected_spki = credential.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    verifier = AppleAppAttestReceiptVerifier(
        app_id=fixture["appId"],
        environment="production",
    )

    result = verifier.verify(
        attestation["attStmt"]["receipt"],
        expected_public_key_spki=expected_spki,
        expected_client_hash=fixture["challenge"].encode(),
        expected_type="ATTEST",
        now=datetime.fromisoformat(fixture["validAt"]),
    )

    assert result.receipt_type == "ATTEST"
    assert result.risk_metric is None
    assert result.not_before is None
    assert result.expires_at == datetime(2026, 7, 20, 18, 13, 12, 153000, tzinfo=UTC)


def test_redeemed_receipt_signature_chain_fields_and_metric_validate(tmp_path, monkeypatch) -> None:
    receipt, expected_spki, root_path = _generated_receipt(tmp_path, monkeypatch)
    verifier = AppleAppAttestReceiptVerifier(
        app_id=APP_ID,
        environment="development",
        root_certificate_path=root_path,
    )

    result = verifier.verify(
        receipt,
        expected_public_key_spki=expected_spki,
        expected_client_hash=CLIENT_HASH,
        expected_type="RECEIPT",
        now=NOW,
    )

    assert result.risk_metric == 5
    assert result.not_before == NOW + timedelta(days=1)
    assert result.expires_at == NOW + timedelta(days=60)


@pytest.mark.parametrize(
    ("options", "verify_overrides", "match"),
    [
        ({"app_id": "wrong.app"}, {}, "App ID"),
        ({"receipt_type": "ATTEST"}, {}, "type"),
        ({"environment": "production"}, {}, "environment"),
        ({"client_hash": b"wrong"}, {}, "client hash"),
        ({"created_at": NOW - timedelta(minutes=6)}, {}, "fresh"),
        ({"created_at": NOW + timedelta(minutes=1)}, {}, "fresh"),
        ({"expires_at": NOW}, {}, "expired"),
        ({"risk_metric": b"not-a-number"}, {}, "risk metric"),
        ({"risk_metric": b"1000001"}, {}, "out of range"),
        (
            {"not_before": NOW + timedelta(days=70)},
            {},
            "refresh window",
        ),
        ({"field_overrides": {17: None}}, {}, "risk metric"),
        ({}, {"expected_client_hash": b"wrong"}, "client hash"),
        ({}, {"expected_public_key_spki": b"wrong"}, "public key"),
    ],
)
def test_redeemed_receipt_rejects_mismatches(
    tmp_path,
    monkeypatch,
    options: dict[str, object],
    verify_overrides: dict[str, bytes],
    match: str,
) -> None:
    receipt, expected_spki, root_path = _generated_receipt(
        tmp_path,
        monkeypatch,
        **options,
    )
    verifier = AppleAppAttestReceiptVerifier(
        app_id=APP_ID,
        environment="development",
        root_certificate_path=root_path,
    )
    arguments = {
        "expected_public_key_spki": expected_spki,
        "expected_client_hash": CLIENT_HASH,
        "expected_type": "RECEIPT",
        "now": NOW,
        **verify_overrides,
    }
    with pytest.raises(AppleAppAttestReceiptError, match=match):
        verifier.verify(receipt, **arguments)


def test_receipt_rejects_invalid_signature_and_untrusted_chain(tmp_path, monkeypatch) -> None:
    receipt, expected_spki, root_path = _generated_receipt(tmp_path, monkeypatch)
    parsed = cms.ContentInfo.load(receipt)
    signature = parsed["content"]["signer_infos"][0]["signature"]
    parsed["content"]["signer_infos"][0]["signature"] = b"x" * len(signature.native)
    verifier = AppleAppAttestReceiptVerifier(
        app_id=APP_ID,
        environment="development",
        root_certificate_path=root_path,
    )
    with pytest.raises(AppleAppAttestReceiptError, match="signature"):
        verifier.verify(
            parsed.dump(),
            expected_public_key_spki=expected_spki,
            expected_client_hash=CLIENT_HASH,
            expected_type="RECEIPT",
            now=NOW,
        )

    receipt, expected_spki, root_path = _generated_receipt(
        tmp_path,
        monkeypatch,
        include_chain=False,
    )
    verifier = AppleAppAttestReceiptVerifier(
        app_id=APP_ID,
        environment="development",
        root_certificate_path=root_path,
    )
    with pytest.raises(AppleAppAttestReceiptError, match="pinned root"):
        verifier.verify(
            receipt,
            expected_public_key_spki=expected_spki,
            expected_client_hash=CLIENT_HASH,
            expected_type="RECEIPT",
            now=NOW,
        )


@pytest.mark.parametrize(
    "receipt",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"not-pkcs7", id="malformed"),
        pytest.param(b"x" * 200_001, id="oversized"),
    ],
)
def test_receipt_rejects_invalid_envelopes(receipt: bytes) -> None:
    verifier = AppleAppAttestReceiptVerifier(app_id=APP_ID, environment="production")
    with pytest.raises(AppleAppAttestReceiptError):
        verifier.verify(
            receipt,
            expected_public_key_spki=b"key",
            expected_client_hash=b"hash",
            expected_type="ATTEST",
            now=NOW,
        )


def test_receipt_root_is_pinned(tmp_path) -> None:
    with pytest.raises(ValueError, match="prefix"):
        AppleAppAttestReceiptVerifier(app_id="invalid", environment="development")
    with pytest.raises(ValueError, match="could not be loaded"):
        AppleAppAttestReceiptVerifier(
            app_id=APP_ID,
            environment="development",
            root_certificate_path=tmp_path / "missing.pem",
        )
    fake_root = tmp_path / "fake.pem"
    fake_root.write_bytes(
        AppleAppAttestReceiptVerifier(
            app_id=APP_ID,
            environment="development",
        ).root_certificate.public_bytes(serialization.Encoding.PEM)
    )
    original = receipt_module.APPLE_ROOT_CA_G3_SHA256
    receipt_module.APPLE_ROOT_CA_G3_SHA256 = "0" * 64
    try:
        with pytest.raises(ValueError, match="fingerprint"):
            AppleAppAttestReceiptVerifier(
                app_id=APP_ID,
                environment="development",
                root_certificate_path=fake_root,
            )
    finally:
        receipt_module.APPLE_ROOT_CA_G3_SHA256 = original


def test_low_level_receipt_decoders_fail_closed_on_malformed_values() -> None:
    not_signed_data = cms.ContentInfo({"content_type": "data", "content": b"payload"}).dump()
    with pytest.raises(AppleAppAttestReceiptError, match="not signed data"):
        _decode_signed_data(not_signed_data)

    duplicate = _ReceiptPayload(
        [
            _ReceiptAttribute({"type": 2, "version": 1, "value": b"one"}),
            _ReceiptAttribute({"type": 2, "version": 1, "value": b"two"}),
        ]
    ).dump()
    with pytest.raises(AppleAppAttestReceiptError, match="duplicated"):
        _parse_receipt_payload(duplicate)

    wrong_version = _ReceiptPayload(
        [_ReceiptAttribute({"type": 2, "version": 2, "value": b"value"})]
    ).dump()
    with pytest.raises(AppleAppAttestReceiptError, match="attribute"):
        _parse_receipt_payload(wrong_version)
    with pytest.raises(AppleAppAttestReceiptError, match="payload"):
        _parse_receipt_payload(b"not-asn1")


def test_low_level_receipt_fields_reject_unsafe_encodings_and_times() -> None:
    with pytest.raises(AppleAppAttestReceiptError, match="missing"):
        _required_text({}, 2, "App ID")
    with pytest.raises(AppleAppAttestReceiptError, match="invalid"):
        _required_text({2: b"\xff"}, 2, "App ID")
    with pytest.raises(AppleAppAttestReceiptError, match="public key certificate"):
        _receipt_public_key(b"not-a-certificate")
    with pytest.raises(AppleAppAttestReceiptError, match="invalid"):
        _receipt_time({12: b"not-a-time"}, 12, "creation time")
    with pytest.raises(AppleAppAttestReceiptError, match="timezone"):
        _receipt_time({12: b"2026-08-07T05:30:00"}, 12, "creation time")
    with pytest.raises(ValueError, match="timezone"):
        _aware_utc(NOW.replace(tzinfo=None))


def test_low_level_receipt_crypto_rejects_unknown_algorithms_and_keys() -> None:
    with pytest.raises(AppleAppAttestReceiptError, match="unsupported"):
        _hash_algorithm("sha1")
    with pytest.raises(AppleAppAttestReceiptError, match="key type"):
        _verify_signature(object(), b"signature", b"content", hashes.SHA256())


def test_signed_receipt_envelope_rejects_missing_or_mismatched_attributes(
    tmp_path,
    monkeypatch,
) -> None:
    receipt, _, _ = _generated_receipt(tmp_path, monkeypatch)

    parsed = cms.ContentInfo.load(receipt)
    signed_data = parsed["content"]
    signed_data["encap_content_info"]["content_type"] = "1.2.3.4"
    with pytest.raises(AppleAppAttestReceiptError, match="content type"):
        _signed_content(signed_data)

    parsed = cms.ContentInfo.load(receipt)
    signed_data = parsed["content"]
    del signed_data["encap_content_info"]["content"]
    with pytest.raises(AppleAppAttestReceiptError, match="content was missing"):
        _signed_content(signed_data)

    parsed = cms.ContentInfo.load(receipt)
    signed_data = parsed["content"]
    signed_data["signer_infos"] = cms.SignerInfos([])
    with pytest.raises(AppleAppAttestReceiptError, match="signer count"):
        _verify_receipt_signature(signed_data, b"payload")

    parsed = cms.ContentInfo.load(receipt)
    signed_data = parsed["content"]
    content = _signed_content(signed_data)
    signed_attributes = signed_data["signer_infos"][0]["signed_attrs"]
    content_type = next(
        attribute for attribute in signed_attributes if attribute["type"].native == "content_type"
    )
    content_type["values"][0] = cms.ContentType("1.2.3.4")
    with pytest.raises(AppleAppAttestReceiptError, match="signed content type"):
        _verify_receipt_signature(signed_data, content)

    parsed = cms.ContentInfo.load(receipt)
    signed_data = parsed["content"]
    content = _signed_content(signed_data)
    signed_attributes = signed_data["signer_infos"][0]["signed_attrs"]
    digest = next(
        attribute for attribute in signed_attributes if attribute["type"].native == "message_digest"
    )
    digest["values"][0] = b"x" * 32
    with pytest.raises(AppleAppAttestReceiptError, match="signed digest"):
        _verify_receipt_signature(signed_data, content)


def test_receipt_certificate_failures_are_normalized_and_constraints_enforced(
    tmp_path,
    monkeypatch,
) -> None:
    receipt, _, root_path = _generated_receipt(tmp_path, monkeypatch)
    parsed = cms.ContentInfo.load(receipt)
    signed_data = parsed["content"]
    signer = signed_data["signer_infos"][0]
    signer_certificate = _signer_certificate(signed_data, signer)
    root = x509.load_pem_x509_certificate(root_path.read_bytes())

    original_loader = receipt_module.x509.load_der_x509_certificate
    monkeypatch.setattr(
        receipt_module.x509,
        "load_der_x509_certificate",
        lambda _value: (_ for _ in ()).throw(ValueError("invalid")),
    )
    with pytest.raises(AppleAppAttestReceiptError, match="signer certificate"):
        _signer_certificate(signed_data, signer)
    with pytest.raises(AppleAppAttestReceiptError, match="certificate was invalid"):
        _verify_receipt_chain(
            signer_certificate,
            signed_data,
            root_certificate=root,
            at=NOW,
        )
    monkeypatch.setattr(receipt_module.x509, "load_der_x509_certificate", original_loader)

    with pytest.raises(AppleAppAttestReceiptError, match="validity window"):
        _verify_receipt_chain(
            signer_certificate,
            signed_data,
            root_certificate=root,
            at=NOW + timedelta(days=400),
        )

    bare_key = ec.generate_private_key(ec.SECP256R1())
    bare_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "bare signer")])
    bare_signer = (
        x509.CertificateBuilder()
        .subject_name(bare_name)
        .issuer_name(bare_name)
        .public_key(bare_key.public_key())
        .serial_number(900)
        .not_valid_before(NOW - timedelta(days=1))
        .not_valid_after(NOW + timedelta(days=1))
        .sign(bare_key, hashes.SHA256())
    )
    with pytest.raises(AppleAppAttestReceiptError, match="constraints were missing"):
        _verify_receipt_chain(
            bare_signer,
            cms.ContentInfo.load(receipt)["content"],
            root_certificate=root,
            at=NOW,
        )

    receipt, expected_spki, root_path = _generated_receipt(
        tmp_path,
        monkeypatch,
        intermediate_ca=False,
    )
    verifier = AppleAppAttestReceiptVerifier(
        app_id=APP_ID,
        environment="development",
        root_certificate_path=root_path,
    )
    with pytest.raises(AppleAppAttestReceiptError, match="issuer constraints"):
        verifier.verify(
            receipt,
            expected_public_key_spki=expected_spki,
            expected_client_hash=CLIENT_HASH,
            expected_type="RECEIPT",
            now=NOW,
        )
