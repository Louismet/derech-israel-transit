import hashlib
import hmac
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import ClassVar, Literal

from asn1crypto import cms, core
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

APPLE_ROOT_CA_G3_SHA256 = (
    "63343abfb89a6a03ebb57e9b3f5fa7be7c4f5c756f3017b3a8c488c3653e9179"
)
DEFAULT_RECEIPT_ROOT_CERTIFICATE = (
    Path(__file__).resolve().parent / "certificates" / "apple-root-ca-g3.pem"
)
MAXIMUM_RECEIPT_BYTES = 200_000
MAXIMUM_FRESH_AGE = timedelta(minutes=5)
MAXIMUM_CLOCK_SKEW = timedelta(seconds=30)


class AppleAppAttestReceiptError(RuntimeError):
    pass


@dataclass(frozen=True)
class VerifiedAppAttestReceipt:
    receipt_type: Literal["ATTEST", "RECEIPT"]
    environment: Literal["development", "production"]
    created_at: datetime
    not_before: datetime | None
    expires_at: datetime
    risk_metric: int | None
    client_hash: bytes


class _ReceiptAttribute(core.Sequence):
    _fields: ClassVar = [
        ("type", core.Integer),
        ("version", core.Integer),
        ("value", core.OctetString),
    ]


class _ReceiptPayload(core.SetOf):
    _child_spec = _ReceiptAttribute


class AppleAppAttestReceiptVerifier:
    def __init__(
        self,
        *,
        app_id: str,
        environment: Literal["development", "production"],
        root_certificate_path: str | Path = DEFAULT_RECEIPT_ROOT_CERTIFICATE,
    ) -> None:
        if not app_id or "." not in app_id:
            raise ValueError("Apple App Attest app ID must include the App ID prefix")
        self.app_id = app_id
        self.environment = environment
        try:
            self.root_certificate = x509.load_pem_x509_certificate(
                Path(root_certificate_path).read_bytes()
            )
        except (OSError, ValueError) as error:
            raise ValueError("Apple receipt root certificate could not be loaded") from error
        fingerprint = self.root_certificate.fingerprint(hashes.SHA256()).hex()
        if not hmac.compare_digest(fingerprint, APPLE_ROOT_CA_G3_SHA256):
            raise ValueError("Apple receipt root certificate fingerprint did not match")

    def verify(
        self,
        receipt: bytes,
        *,
        expected_public_key_spki: bytes,
        expected_client_hash: bytes,
        expected_type: Literal["ATTEST", "RECEIPT"],
        now: datetime,
    ) -> VerifiedAppAttestReceipt:
        if not receipt or len(receipt) > MAXIMUM_RECEIPT_BYTES:
            raise AppleAppAttestReceiptError("Apple receipt length was invalid")
        signed_data = _decode_signed_data(receipt)
        content = _signed_content(signed_data)
        signer, signer_certificate = _verify_receipt_signature(signed_data, content)
        fields = _parse_receipt_payload(content)

        app_id = _required_text(fields, 2, "App ID")
        if not hmac.compare_digest(app_id, self.app_id):
            raise AppleAppAttestReceiptError("Apple receipt App ID did not match")
        receipt_type = _required_text(fields, 6, "receipt type")
        if receipt_type not in {"ATTEST", "RECEIPT"} or receipt_type != expected_type:
            raise AppleAppAttestReceiptError("Apple receipt type did not match")
        environment = _required_text(fields, 7, "environment")
        if environment not in {"development", "production"} or environment != self.environment:
            raise AppleAppAttestReceiptError("Apple receipt environment did not match")

        client_hash = _required_field(fields, 4, "client hash")
        if not hmac.compare_digest(client_hash, expected_client_hash):
            raise AppleAppAttestReceiptError("Apple receipt client hash did not match")
        receipt_public_key = _receipt_public_key(_required_field(fields, 3, "public key"))
        if not hmac.compare_digest(receipt_public_key, expected_public_key_spki):
            raise AppleAppAttestReceiptError("Apple receipt public key did not match")

        created_at = _receipt_time(fields, 12, "creation time")
        instant = _aware_utc(now)
        age = instant - created_at
        if age < -MAXIMUM_CLOCK_SKEW or age > MAXIMUM_FRESH_AGE:
            raise AppleAppAttestReceiptError("Apple receipt creation time was not fresh")
        _verify_receipt_chain(
            signer_certificate,
            signed_data,
            root_certificate=self.root_certificate,
            at=created_at,
        )

        expires_at = _receipt_time(fields, 21, "expiration time")
        if expires_at <= instant:
            raise AppleAppAttestReceiptError("Apple receipt was expired")
        not_before = None
        risk_metric = None
        if receipt_type == "RECEIPT":
            not_before = _receipt_time(fields, 19, "not-before time")
            if not created_at <= not_before < expires_at:
                raise AppleAppAttestReceiptError("Apple receipt refresh window was invalid")
            risk_metric_text = _required_text(fields, 17, "risk metric")
            if not risk_metric_text.isascii() or not risk_metric_text.isdecimal():
                raise AppleAppAttestReceiptError("Apple receipt risk metric was invalid")
            risk_metric = int(risk_metric_text)
            if risk_metric > 1_000_000:
                raise AppleAppAttestReceiptError("Apple receipt risk metric was out of range")

        del signer
        return VerifiedAppAttestReceipt(
            receipt_type=receipt_type,
            environment=environment,
            created_at=created_at,
            not_before=not_before,
            expires_at=expires_at,
            risk_metric=risk_metric,
            client_hash=client_hash,
        )


def _decode_signed_data(receipt: bytes) -> cms.SignedData:
    try:
        content_info = cms.ContentInfo.load(receipt, strict=True)
    except (ValueError, TypeError) as error:
        raise AppleAppAttestReceiptError("Apple receipt PKCS7 was invalid") from error
    if content_info["content_type"].native != "signed_data":
        raise AppleAppAttestReceiptError("Apple receipt was not signed data")
    signed_data = content_info["content"]
    if not isinstance(signed_data, cms.SignedData):
        raise AppleAppAttestReceiptError("Apple receipt signed data was invalid")
    return signed_data


def _signed_content(signed_data: cms.SignedData) -> bytes:
    encapsulated = signed_data["encap_content_info"]
    if encapsulated["content_type"].native != "data":
        raise AppleAppAttestReceiptError("Apple receipt content type was invalid")
    content = encapsulated["content"].native
    if not isinstance(content, bytes) or not content:
        raise AppleAppAttestReceiptError("Apple receipt content was missing")
    return content


def _verify_receipt_signature(
    signed_data: cms.SignedData,
    content: bytes,
) -> tuple[cms.SignerInfo, x509.Certificate]:
    signers = signed_data["signer_infos"]
    if len(signers) != 1:
        raise AppleAppAttestReceiptError("Apple receipt signer count was invalid")
    signer = signers[0]
    certificate = _signer_certificate(signed_data, signer)
    digest_algorithm = signer["digest_algorithm"]["algorithm"].native
    hash_algorithm = _hash_algorithm(digest_algorithm)
    signed_input = content
    signed_attributes = signer["signed_attrs"]
    if signed_attributes.native is not None:
        attributes = {
            attribute["type"].native: attribute["values"][0].native
            for attribute in signed_attributes
            if len(attribute["values"]) == 1
        }
        if attributes.get("content_type") != "data":
            raise AppleAppAttestReceiptError("Apple receipt signed content type was invalid")
        expected_digest = hashlib.new(digest_algorithm, content).digest()
        message_digest = attributes.get("message_digest")
        if not isinstance(message_digest, bytes) or not hmac.compare_digest(
            message_digest, expected_digest
        ):
            raise AppleAppAttestReceiptError("Apple receipt signed digest did not match")
        signed_input = signed_attributes.untag().dump()
    _verify_signature(
        certificate.public_key(),
        signer["signature"].native,
        signed_input,
        hash_algorithm,
    )
    return signer, certificate


def _signer_certificate(
    signed_data: cms.SignedData,
    signer: cms.SignerInfo,
) -> x509.Certificate:
    sid = signer["sid"]
    if sid.name != "issuer_and_serial_number":
        raise AppleAppAttestReceiptError("Apple receipt signer identifier was invalid")
    serial_number = sid.chosen["serial_number"].native
    issuer = sid.chosen["issuer"].dump()
    for choice in signed_data["certificates"]:
        if choice.name != "certificate":
            continue
        certificate = choice.chosen
        if certificate.serial_number == serial_number and certificate.issuer.dump() == issuer:
            try:
                return x509.load_der_x509_certificate(certificate.dump())
            except ValueError as error:
                raise AppleAppAttestReceiptError(
                    "Apple receipt signer certificate was invalid"
                ) from error
    raise AppleAppAttestReceiptError("Apple receipt signer certificate was missing")


def _parse_receipt_payload(content: bytes) -> dict[int, bytes]:
    try:
        payload = _ReceiptPayload.load(content, strict=True)
    except (ValueError, TypeError) as error:
        raise AppleAppAttestReceiptError("Apple receipt payload was invalid") from error
    fields: dict[int, bytes] = {}
    for attribute in payload:
        field_type = attribute["type"].native
        version = attribute["version"].native
        value = attribute["value"].native
        if not isinstance(field_type, int) or version != 1 or not isinstance(value, bytes):
            raise AppleAppAttestReceiptError("Apple receipt attribute was invalid")
        if field_type in fields:
            raise AppleAppAttestReceiptError("Apple receipt attribute was duplicated")
        fields[field_type] = value
    return fields


def _verify_receipt_chain(
    signer_certificate: x509.Certificate,
    signed_data: cms.SignedData,
    *,
    root_certificate: x509.Certificate,
    at: datetime,
) -> None:
    certificates = [root_certificate]
    for choice in signed_data["certificates"]:
        if choice.name != "certificate":
            continue
        try:
            certificates.append(x509.load_der_x509_certificate(choice.chosen.dump()))
        except ValueError as error:
            raise AppleAppAttestReceiptError("Apple receipt certificate was invalid") from error
    pinned_fingerprint = root_certificate.fingerprint(hashes.SHA256())
    current = signer_certificate
    seen: set[bytes] = set()
    depth = 0
    while True:
        fingerprint = current.fingerprint(hashes.SHA256())
        if fingerprint in seen or depth > 5:
            raise AppleAppAttestReceiptError("Apple receipt certificate chain was cyclic")
        seen.add(fingerprint)
        if not current.not_valid_before_utc <= at <= current.not_valid_after_utc:
            raise AppleAppAttestReceiptError(
                "Apple receipt certificate was outside its validity window"
            )
        try:
            constraints = current.extensions.get_extension_for_class(x509.BasicConstraints).value
            usage = current.extensions.get_extension_for_class(x509.KeyUsage).value
        except x509.ExtensionNotFound as error:
            raise AppleAppAttestReceiptError(
                "Apple receipt certificate constraints were missing"
            ) from error
        if depth == 0:
            if constraints.ca or not usage.digital_signature or usage.key_cert_sign:
                raise AppleAppAttestReceiptError(
                    "Apple receipt signer constraints were invalid"
                )
        elif not constraints.ca or not usage.key_cert_sign:
            raise AppleAppAttestReceiptError(
                "Apple receipt issuer constraints were invalid"
            )
        if hmac.compare_digest(fingerprint, pinned_fingerprint):
            _verify_certificate_signature(current, current)
            return
        issuer = next(
            (
                candidate
                for candidate in certificates
                if candidate.subject == current.issuer
                and candidate.fingerprint(hashes.SHA256()) not in seen
            ),
            None,
        )
        if issuer is None:
            raise AppleAppAttestReceiptError(
                "Apple receipt certificate chain did not reach the pinned root"
            )
        _verify_certificate_signature(current, issuer)
        current = issuer
        depth += 1


def _verify_certificate_signature(
    certificate: x509.Certificate,
    issuer: x509.Certificate,
) -> None:
    _verify_signature(
        issuer.public_key(),
        certificate.signature,
        certificate.tbs_certificate_bytes,
        certificate.signature_hash_algorithm,
    )


def _verify_signature(
    public_key: object,
    signature: bytes,
    content: bytes,
    hash_algorithm: hashes.HashAlgorithm,
) -> None:
    try:
        if isinstance(public_key, ec.EllipticCurvePublicKey):
            public_key.verify(signature, content, ec.ECDSA(hash_algorithm))
        elif isinstance(public_key, rsa.RSAPublicKey):
            public_key.verify(signature, content, padding.PKCS1v15(), hash_algorithm)
        else:
            raise AppleAppAttestReceiptError("Apple receipt key type was invalid")
    except InvalidSignature as error:
        raise AppleAppAttestReceiptError("Apple receipt signature was invalid") from error


def _hash_algorithm(name: str) -> hashes.HashAlgorithm:
    algorithms: dict[str, hashes.HashAlgorithm] = {
        "sha256": hashes.SHA256(),
        "sha384": hashes.SHA384(),
        "sha512": hashes.SHA512(),
    }
    algorithm = algorithms.get(name)
    if algorithm is None:
        raise AppleAppAttestReceiptError("Apple receipt digest algorithm was unsupported")
    return algorithm


def _required_field(fields: dict[int, bytes], field_type: int, label: str) -> bytes:
    value = fields.get(field_type)
    if not value:
        raise AppleAppAttestReceiptError(f"Apple receipt {label} was missing")
    return value


def _required_text(fields: dict[int, bytes], field_type: int, label: str) -> str:
    try:
        return _required_field(fields, field_type, label).decode("utf-8")
    except UnicodeDecodeError as error:
        raise AppleAppAttestReceiptError(f"Apple receipt {label} was invalid") from error


def _receipt_public_key(value: bytes) -> bytes:
    try:
        certificate = x509.load_der_x509_certificate(value)
    except ValueError as error:
        raise AppleAppAttestReceiptError("Apple receipt public key certificate was invalid") from error
    return certificate.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def _receipt_time(fields: dict[int, bytes], field_type: int, label: str) -> datetime:
    value = _required_text(fields, field_type, label)
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise AppleAppAttestReceiptError(f"Apple receipt {label} was invalid") from error
    if parsed.tzinfo is None:
        raise AppleAppAttestReceiptError(f"Apple receipt {label} lacked a timezone")
    return parsed.astimezone(UTC)


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("Timestamp must include a timezone")
    return value.astimezone(UTC)
