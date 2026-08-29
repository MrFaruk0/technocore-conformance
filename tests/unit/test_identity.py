from __future__ import annotations

import re
from base64 import urlsafe_b64decode

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from technocore_conformance.identity import new_ephemeral_identity, sweep_text


def test_ephemeral_identity_is_a_valid_ed25519_did_key() -> None:
    identity = new_ephemeral_identity()

    assert re.fullmatch(r"did:key:z6Mk[1-9A-HJ-NP-Za-km-z]{44}", identity.did)
    signature = identity.sign("room|1|verified")
    assert len(signature) == 86


def test_ephemeral_identity_signs_utf8_canonical_bytes() -> None:
    identity = new_ephemeral_identity()
    signature = urlsafe_b64decode(f"{identity.sign('room|1|verified')}==")

    identity._private_key.public_key().verify(signature, b"room|1|verified")
    assert isinstance(identity._private_key.public_key(), Ed25519PublicKey)


def test_sweep_text_matches_the_signed_protocol_contract() -> None:
    assert sweep_text("  signed\nvalue\u200b  ") == "signed value"
