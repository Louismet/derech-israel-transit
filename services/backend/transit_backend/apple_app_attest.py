import base64
import binascii
import hashlib
import hmac
import io
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import cbor2
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ObjectIdentifier

from .apple_app_attest_receipt import (
    DEFAULT_RECEIPT_ROOT_CERTIFICATE,
    AppleAppAttestReceiptError,
    AppleAppAttestReceiptVerifier,
)

APPLE_NONCE_EXTENSION = ObjectIdentifier("1.2.840.113635.100.8.2")
APPLE_APP_ATTEST_EKU = ObjectIdentifier("1.2.840.113635.100.4.24")
APPLE_APP_ATTEST_ROOT_SHA256 = (
    "1cb9823ba28ba6ad2d33a006941de2ae4f513ef1d4e831b9f7e0fa7b6242c932"
)
DEFAULT_ROOT_CERTIFICATE = (
    Path(__file__).resolve().parent
    / "certificates"
    / "apple-app-attestation-root.pem"
)
PRODUCTION_AAGUID = b"appattest" + b"\x00" * 7
DEVELOPMENT_AAGUID = b"appattestdevelop"
ATTESTED_CREDENTIAL_DATA_FLAG = 0x40


class AppleAppAttestVerificationError(RuntimeError):
    pass


@dataclass(frozen=True)
class VerifiedAppAttestRegistration:
    public_key_spki: bytes
    receipt: bytes
    environment: Literal["development", "production"]
    client_data_hash: bytes = b""
    receipt_created_at: datetime | None = None
    receipt_expires_at: datetime | None = None


@dataclass(frozen=True)
class VerifiedAppAttestAssertion:
    counter: int


class AppleAppAttestVerifier:
    def __init__(
        self,
        *,
        app_id: str,
        environment: Literal["development", "production"],
        root_certificate_path: str | Path = DEFAULT_ROOT_CERTIFICATE,
        receipt_root_certificate_path: str | Path = DEFAULT_RECEIPT_ROOT_CERTIFICATE,
    ) -> None:
        if not app_id or "." not in app_id:
            raise ValueError("Apple App Attest app ID must include the App ID prefix and bundle ID")
        self.app_id = app_id
        self.environment = environment
        try:
            self.root_certificate = x509.load_pem_x509_certificate(
                Path(root_certificate_path).read_bytes()
            )
        except (OSError, ValueError) as error:
            raise ValueError("Apple App Attest root certificate could not be loaded") from error
        fingerprint = self.root_certificate.fingerprint(hashes.SHA256()).hex()
        if not hmac.compare_digest(fingerprint, APPLE_APP_ATTEST_ROOT_SHA256):
            raise ValueError("Apple App Attest root certificate fingerprint did not match")
        self.receipt_verifier = AppleAppAttestReceiptVerifier(
            app_id=app_id,
            environment=environment,
            root_certificate_path=receipt_root_certificate_path,
        )

    def verify_attestation(
        self,
        attestation_object: str,
        *,
        key_id: str,
        challenge: str,
        now: datetime,
    ) -> VerifiedAppAttestRegistration:
        return self._verify_attestation_client_data_hash(
            attestation_object,
            key_id=key_id,
            client_data_hash=hashlib.sha256(challenge.encode()).digest(),
            now=now,
        )

    def _verify_attestation_client_data_hash(
        self,
        attestation_object: str,
        *,
        key_id: str,
        client_data_hash: bytes,
        now: datetime,
    ) -> VerifiedAppAttestRegistration:
        decoded = _decode_cbor(attestation_object, maximum_bytes=100_000)
        if not isinstance(decoded, dict) or decoded.get("fmt") != "apple-appattest":
            raise AppleAppAttestVerificationError("Apple attestation format was invalid")
        statement = decoded.get("attStmt")
        auth_data = decoded.get("authData")
        if not isinstance(statement, dict) or not isinstance(auth_data, bytes):
            raise AppleAppAttestVerificationError("Apple attestation fields were invalid")
        certificate_chain = statement.get("x5c")
        receipt = statement.get("receipt")
        if (
            not isinstance(certificate_chain, list)
            or len(certificate_chain) != 2
            or not all(isinstance(value, bytes) for value in certificate_chain)
            or not isinstance(receipt, bytes)
            or not receipt
            or len(receipt) > 100_000
        ):
            raise AppleAppAttestVerificationError("Apple attestation statement was invalid")
        if not 87 <= len(auth_data) <= 8192:
            raise AppleAppAttestVerificationError("Apple authenticator data length was invalid")

        credential_certificate, intermediate_certificate = _load_certificate_chain(
            certificate_chain
        )
        self._verify_certificate_chain(
            credential_certificate,
            intermediate_certificate,
            now=now,
        )

        expected_nonce = hashlib.sha256(auth_data + client_data_hash).digest()
        try:
            extension = credential_certificate.extensions.get_extension_for_oid(
                APPLE_NONCE_EXTENSION
            ).value
        except x509.ExtensionNotFound as error:
            raise AppleAppAttestVerificationError(
                "Apple attestation nonce extension was missing"
            ) from error
        if not isinstance(extension, x509.UnrecognizedExtension):
            raise AppleAppAttestVerificationError("Apple attestation nonce extension was invalid")
        certificate_nonce = _decode_apple_nonce_extension(extension.value)
        if not hmac.compare_digest(certificate_nonce, expected_nonce):
            raise AppleAppAttestVerificationError("Apple attestation nonce did not match")

        public_key = credential_certificate.public_key()
        _require_p256_key(public_key)
        public_key_point = public_key.public_bytes(
            serialization.Encoding.X962,
            serialization.PublicFormat.UncompressedPoint,
        )
        decoded_key_id = _decode_key_id(key_id)
        if not hmac.compare_digest(hashlib.sha256(public_key_point).digest(), decoded_key_id):
            raise AppleAppAttestVerificationError("Apple App Attest key ID did not match")

        rp_id_hash, flags, counter = _parse_authenticator_header(auth_data)
        if not hmac.compare_digest(rp_id_hash, hashlib.sha256(self.app_id.encode()).digest()):
            raise AppleAppAttestVerificationError("Apple App Attest app ID did not match")
        if not flags & ATTESTED_CREDENTIAL_DATA_FLAG:
            raise AppleAppAttestVerificationError("Apple attested credential flag was missing")
        if counter != 0:
            raise AppleAppAttestVerificationError("Apple attestation counter was not zero")

        aaguid = auth_data[37:53]
        expected_aaguid = (
            DEVELOPMENT_AAGUID
            if self.environment == "development"
            else PRODUCTION_AAGUID
        )
        if not hmac.compare_digest(aaguid, expected_aaguid):
            raise AppleAppAttestVerificationError(
                "Apple App Attest environment did not match"
            )
        credential_length = int.from_bytes(auth_data[53:55], "big")
        credential_id = auth_data[55 : 55 + credential_length]
        if credential_length != 32 or len(credential_id) != 32:
            raise AppleAppAttestVerificationError("Apple credential ID length was invalid")
        if not hmac.compare_digest(credential_id, decoded_key_id):
            raise AppleAppAttestVerificationError("Apple credential ID did not match")

        public_key_spki = public_key.public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        try:
            verified_receipt = self.receipt_verifier.verify(
                receipt,
                expected_public_key_spki=public_key_spki,
                expected_client_hash=client_data_hash,
                expected_type="ATTEST",
                now=now,
            )
        except AppleAppAttestReceiptError as error:
            raise AppleAppAttestVerificationError(
                "Apple App Attest receipt did not verify"
            ) from error
        return VerifiedAppAttestRegistration(
            public_key_spki=public_key_spki,
            receipt=receipt,
            environment=self.environment,
            client_data_hash=client_data_hash,
            receipt_created_at=verified_receipt.created_at,
            receipt_expires_at=verified_receipt.expires_at,
        )

    def verify_assertion(
        self,
        assertion_object: str,
        *,
        public_key_spki: bytes,
        challenge: str,
        previous_counter: int,
    ) -> VerifiedAppAttestAssertion:
        decoded = _decode_cbor(assertion_object, maximum_bytes=20_000)
        if not isinstance(decoded, dict):
            raise AppleAppAttestVerificationError("Apple assertion format was invalid")
        signature = decoded.get("signature")
        auth_data = decoded.get("authenticatorData")
        if (
            not isinstance(signature, bytes)
            or not 64 <= len(signature) <= 80
            or not isinstance(auth_data, bytes)
            or not 37 <= len(auth_data) <= 8192
        ):
            raise AppleAppAttestVerificationError("Apple assertion fields were invalid")
        try:
            public_key = serialization.load_der_public_key(public_key_spki)
        except (TypeError, ValueError) as error:
            raise AppleAppAttestVerificationError("Stored Apple public key was invalid") from error
        _require_p256_key(public_key)

        client_data_hash = hashlib.sha256(challenge.encode()).digest()
        nonce = hashlib.sha256(auth_data + client_data_hash).digest()
        try:
            public_key.verify(signature, nonce, ec.ECDSA(hashes.SHA256()))
        except InvalidSignature as error:
            raise AppleAppAttestVerificationError(
                "Apple assertion signature was invalid"
            ) from error

        rp_id_hash, _flags, counter = _parse_authenticator_header(auth_data)
        if not hmac.compare_digest(rp_id_hash, hashlib.sha256(self.app_id.encode()).digest()):
            raise AppleAppAttestVerificationError("Apple assertion app ID did not match")
        if counter <= previous_counter:
            raise AppleAppAttestVerificationError("Apple assertion counter was replayed")
        return VerifiedAppAttestAssertion(counter=counter)

    def _verify_certificate_chain(
        self,
        credential_certificate: x509.Certificate,
        intermediate_certificate: x509.Certificate,
        *,
        now: datetime,
    ) -> None:
        instant = _aware_utc(now)
        for certificate in (
            credential_certificate,
            intermediate_certificate,
            self.root_certificate,
        ):
            if not certificate.not_valid_before_utc <= instant <= certificate.not_valid_after_utc:
                raise AppleAppAttestVerificationError(
                    "Apple attestation certificate was outside its validity window"
                )
        if credential_certificate.issuer != intermediate_certificate.subject:
            raise AppleAppAttestVerificationError("Apple credential issuer did not match")
        if intermediate_certificate.issuer != self.root_certificate.subject:
            raise AppleAppAttestVerificationError("Apple intermediate issuer did not match")
        _verify_certificate_signature(credential_certificate, intermediate_certificate)
        _verify_certificate_signature(intermediate_certificate, self.root_certificate)
        _verify_certificate_signature(self.root_certificate, self.root_certificate)
        try:
            credential_constraints = credential_certificate.extensions.get_extension_for_class(
                x509.BasicConstraints
            ).value
            intermediate_constraints = (
                intermediate_certificate.extensions.get_extension_for_class(
                    x509.BasicConstraints
                ).value
            )
            root_constraints = self.root_certificate.extensions.get_extension_for_class(
                x509.BasicConstraints
            ).value
            credential_usage = credential_certificate.extensions.get_extension_for_class(
                x509.KeyUsage
            ).value
            intermediate_usage = intermediate_certificate.extensions.get_extension_for_class(
                x509.KeyUsage
            ).value
            credential_extended_usage = (
                credential_certificate.extensions.get_extension_for_class(
                    x509.ExtendedKeyUsage
                ).value
            )
        except x509.ExtensionNotFound as error:
            raise AppleAppAttestVerificationError(
                "Apple attestation certificate constraints were missing"
            ) from error
        if (
            credential_constraints.ca
            or not intermediate_constraints.ca
            or not root_constraints.ca
            or not credential_usage.digital_signature
            or credential_usage.key_cert_sign
            or not intermediate_usage.key_cert_sign
            or APPLE_APP_ATTEST_EKU not in credential_extended_usage
        ):
            raise AppleAppAttestVerificationError(
                "Apple attestation certificate constraints were invalid"
            )


def _decode_cbor(encoded: str, *, maximum_bytes: int) -> Any:
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as error:
        raise AppleAppAttestVerificationError("Apple App Attest data was not Base64") from error
    if not raw or len(raw) > maximum_bytes:
        raise AppleAppAttestVerificationError("Apple App Attest data length was invalid")
    stream = io.BytesIO(raw)
    try:
        decoded = cbor2.CBORDecoder(stream).decode()
    except (cbor2.CBORDecodeError, EOFError, ValueError) as error:
        raise AppleAppAttestVerificationError("Apple App Attest CBOR was invalid") from error
    if stream.read(1):
        raise AppleAppAttestVerificationError("Apple App Attest CBOR had trailing data")
    return decoded


def _decode_key_id(key_id: str) -> bytes:
    try:
        decoded = base64.b64decode(key_id, validate=True)
    except (binascii.Error, ValueError) as error:
        raise AppleAppAttestVerificationError("Apple App Attest key ID was invalid") from error
    if len(decoded) != 32:
        raise AppleAppAttestVerificationError("Apple App Attest key ID length was invalid")
    return decoded


def _decode_apple_nonce_extension(value: bytes) -> bytes:
    sequence, remaining = _read_der_value(value, expected_tag=0x30)
    if remaining:
        raise AppleAppAttestVerificationError("Apple nonce extension had trailing data")
    context, remaining = _read_der_value(sequence, expected_tag=0xA1)
    if remaining:
        raise AppleAppAttestVerificationError("Apple nonce extension sequence was invalid")
    nonce, remaining = _read_der_value(context, expected_tag=0x04)
    if remaining or len(nonce) != 32:
        raise AppleAppAttestVerificationError("Apple nonce extension value was invalid")
    return nonce


def _read_der_value(value: bytes, *, expected_tag: int) -> tuple[bytes, bytes]:
    if len(value) < 2 or value[0] != expected_tag:
        raise AppleAppAttestVerificationError("Apple nonce extension DER tag was invalid")
    first_length = value[1]
    offset = 2
    if first_length & 0x80:
        length_bytes = first_length & 0x7F
        if not 1 <= length_bytes <= 2 or len(value) < offset + length_bytes:
            raise AppleAppAttestVerificationError("Apple nonce extension DER length was invalid")
        length = int.from_bytes(value[offset : offset + length_bytes], "big")
        offset += length_bytes
    else:
        length = first_length
    end = offset + length
    if end > len(value):
        raise AppleAppAttestVerificationError("Apple nonce extension DER was truncated")
    return value[offset:end], value[end:]


def _load_certificate_chain(values: list[bytes]) -> tuple[x509.Certificate, x509.Certificate]:
    try:
        return (
            x509.load_der_x509_certificate(values[0]),
            x509.load_der_x509_certificate(values[1]),
        )
    except ValueError as error:
        raise AppleAppAttestVerificationError(
            "Apple attestation certificate was invalid"
        ) from error


def _verify_certificate_signature(
    certificate: x509.Certificate,
    issuer: x509.Certificate,
) -> None:
    public_key = issuer.public_key()
    if not isinstance(public_key, ec.EllipticCurvePublicKey):
        raise AppleAppAttestVerificationError("Apple certificate key type was invalid")
    try:
        public_key.verify(
            certificate.signature,
            certificate.tbs_certificate_bytes,
            ec.ECDSA(certificate.signature_hash_algorithm),
        )
    except InvalidSignature as error:
        raise AppleAppAttestVerificationError(
            "Apple certificate signature was invalid"
        ) from error


def _require_p256_key(public_key: Any) -> None:
    if not isinstance(public_key, ec.EllipticCurvePublicKey) or not isinstance(
        public_key.curve, ec.SECP256R1
    ):
        raise AppleAppAttestVerificationError("Apple App Attest key was not P-256")


def _parse_authenticator_header(auth_data: bytes) -> tuple[bytes, int, int]:
    if len(auth_data) < 37:
        raise AppleAppAttestVerificationError("Apple authenticator data was truncated")
    return auth_data[:32], auth_data[32], int.from_bytes(auth_data[33:37], "big")


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("Timestamp must include a timezone")
    return value.astimezone(UTC)
