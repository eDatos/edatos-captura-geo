"""Python port of `org.siemac.edatos.core.common.util.EDatosEncryptor`.

The eDatos platform stores sensitive configuration values (anything whose key ends in
`.password`) encrypted with `PBEWithMD5AndDES`, a fixed passphrase and 100 iterations.
The 8 random salt bytes are prepended to the ciphertext and the whole thing is Base64
encoded. This module produces and consumes exactly that format, so values encrypted by
the Java tool can be read here and vice versa.

Algorithm, as specified by PKCS#5 PBES1:

    K    = md5^100(passphrase_bytes || salt)   (16 bytes)
    key  = K[0:8]                              (DES key)
    iv   = K[8:16]
    body = DES-CBC(key, iv) with PKCS#5 padding

`javax.crypto`'s `PBEKey` maps each password character to a byte with `& 0x7F`, so an
ASCII passphrase is simply its ASCII bytes.

Single DES is not exposed by `cryptography`, but TripleDES with K1 = K2 = K3 is
mathematically identical to it, which is how the DES cipher is built below.
"""

from __future__ import annotations

import base64
import hashlib
import os

from cryptography.hazmat.primitives.ciphers import Cipher, modes
from cryptography.hazmat.primitives.padding import PKCS7

from edatos_config.errors import DecryptionError


try:  # `cryptography` >= 43 moved the legacy ciphers out of the main namespace.
    from cryptography.hazmat.decrepit.ciphers.algorithms import TripleDES
except ImportError:  # pragma: no cover - depends on the installed version
    from cryptography.hazmat.primitives.ciphers.algorithms import TripleDES


# Same constants as the Java class. They are not a secret: they are baked into the
# platform library that every eDatos application ships.
_PASSPHRASE = b"3320c733-84ec-4264-b0eb-1076f01ad0df"
_ITERATIONS = 100
_SALT_LENGTH = 8
_BLOCK_BITS = 64


def encrypt(text: str) -> str:
    """Encrypt `text` into the Base64 format the configuration table expects."""
    salt = os.urandom(_SALT_LENGTH)
    key, iv = _derive_key_and_iv(salt)

    padder = PKCS7(_BLOCK_BITS).padder()
    padded = padder.update(text.encode("utf-8")) + padder.finalize()

    encryptor = _cipher(key, iv).encryptor()
    body = encryptor.update(padded) + encryptor.finalize()

    return base64.b64encode(salt + body).decode("ascii")


def decrypt(encoded_text: str) -> str:
    """Decrypt a value produced by `encrypt` or by the Java `EDatosEncryptor`."""
    try:
        raw = base64.b64decode(encoded_text, validate=False)
        if len(raw) <= _SALT_LENGTH:
            raise ValueError("ciphertext is shorter than the salt")

        salt, body = raw[:_SALT_LENGTH], raw[_SALT_LENGTH:]
        key, iv = _derive_key_and_iv(salt)

        decryptor = _cipher(key, iv).decryptor()
        padded = decryptor.update(body) + decryptor.finalize()

        unpadder = PKCS7(_BLOCK_BITS).unpadder()
        return (unpadder.update(padded) + unpadder.finalize()).decode("utf-8")
    except DecryptionError:
        raise
    except Exception as error:
        raise DecryptionError() from error


def _derive_key_and_iv(salt: bytes) -> tuple[bytes, bytes]:
    """PBKDF1 with MD5: hash `passphrase || salt` and then re-hash `_ITERATIONS` times."""
    digest = _PASSPHRASE + salt
    for _ in range(_ITERATIONS):
        digest = hashlib.md5(digest).digest()
    return digest[:8], digest[8:16]


def _cipher(key: bytes, iv: bytes) -> Cipher:
    """DES-CBC, expressed as TripleDES with the three subkeys equal."""
    return Cipher(TripleDES(key * 3), modes.CBC(iv))
