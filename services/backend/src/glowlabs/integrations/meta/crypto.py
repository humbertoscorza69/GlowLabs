"""Encryption of stored Meta access tokens: AES-256-GCM.

The key comes from the operator's configuration (``GLOWLABS_META_TOKEN_KEY``),
never from the database. Each token is bound to its organization and brand as
associated data: a ciphertext copied to another row does not decrypt.

Stored form: ``version (1 byte) || nonce (12 bytes) || ciphertext and tag``.
"""

from __future__ import annotations

import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

VERSION = b"\x01"


class TokenCipherError(Exception):
    """The stored token cannot be read with the configured key."""


def _key(encoded: str) -> bytes:
    try:
        key = base64.b64decode(encoded.strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise TokenCipherError("not base64") from exc
    if len(key) != 32:
        raise TokenCipherError("not 32 bytes")
    return key


def key_problem(encoded: str) -> str | None:
    if not encoded.strip():
        return "missing"
    try:
        _key(encoded)
    except TokenCipherError as exc:
        return str(exc)
    return None


def new_key() -> str:
    return base64.b64encode(os.urandom(32)).decode("ascii")


def _aad(org_id: object, brand_id: object) -> bytes:
    return f"glowlabs.meta.token|{org_id}|{brand_id}".encode("utf-8")


def encrypt_token(key: str, token: str, *, org_id: object, brand_id: object) -> bytes:
    nonce = os.urandom(12)
    sealed = AESGCM(_key(key)).encrypt(nonce, token.encode("utf-8"), _aad(org_id, brand_id))
    return VERSION + nonce + sealed


def decrypt_token(key: str, stored: bytes, *, org_id: object, brand_id: object) -> str:
    stored = bytes(stored)
    if len(stored) < 1 + 12 + 16 or stored[:1] != VERSION:
        raise TokenCipherError("unknown format")
    try:
        plain = AESGCM(_key(key)).decrypt(stored[1:13], stored[13:], _aad(org_id, brand_id))
    except InvalidTag as exc:
        raise TokenCipherError("wrong key or wrong owner") from exc
    return plain.decode("utf-8")
