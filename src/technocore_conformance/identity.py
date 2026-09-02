"""Ephemeral Ed25519 identities for local signed-protocol conformance checks."""

from __future__ import annotations

import base64
import unicodedata
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

_BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_ED25519_MULTICODEC = b"\xed\x01"
_INVISIBLE_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Zl", "Zp"})


def sweep_text(value: str) -> str:
    """Mirror upstream's pre-storage sweep used by its signed lanes."""
    return "".join(
        " " if unicodedata.category(character) in _INVISIBLE_CATEGORIES else character
        for character in value
    ).strip()


def _base58_encode(value: bytes) -> str:
    number = int.from_bytes(value, "big")
    encoded = ""
    while number:
        number, remainder = divmod(number, 58)
        encoded = _BASE58[remainder] + encoded
    return "1" * (len(value) - len(value.lstrip(b"\0"))) + encoded


def _base58_decode(value: str) -> bytes:
    number = 0
    for character in value:
        try:
            number = number * 58 + _BASE58.index(character)
        except ValueError as error:
            raise ValueError("did:key contains a non-base58 character") from error
    encoded = number.to_bytes((number.bit_length() + 7) // 8, "big")
    return b"\0" * (len(value) - len(value.lstrip("1"))) + encoded


@dataclass(frozen=True, slots=True)
class EphemeralIdentity:
    """An in-memory private key that is discarded after one conformance run."""

    did: str
    _private_key: Ed25519PrivateKey

    def sign(self, canonical: str) -> str:
        signature = self._private_key.sign(canonical.encode("utf-8"))
        return base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")


def verify_did_signature(did: str, canonical: str, signature: str) -> bool:
    """Verify a canonical signed-room record from public data only."""
    if not did.startswith("did:key:z"):
        return False
    try:
        material = _base58_decode(did.removeprefix("did:key:z"))
        if not material.startswith(_ED25519_MULTICODEC) or len(material) != 34:
            return False
        padded = signature + "=" * (-len(signature) % 4)
        raw_signature = base64.urlsafe_b64decode(padded.encode("ascii"))
        Ed25519PublicKey.from_public_bytes(material[2:]).verify(
            raw_signature, canonical.encode("utf-8")
        )
    except (InvalidSignature, ValueError):
        return False
    return True


def new_ephemeral_identity() -> EphemeralIdentity:
    """Create an Ed25519 did:key without reading or persisting user identity material."""
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    did = "did:key:z" + _base58_encode(_ED25519_MULTICODEC + public_key)
    return EphemeralIdentity(did=did, _private_key=private_key)
