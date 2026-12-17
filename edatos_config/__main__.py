"""Command line for the eDatos encryptor.

Replaces the Java `EncriptorApp`: it produces exactly the same format, so a value
generated here can be read by any eDatos application and the other way round.

    python -m edatos_config encrypt "my secret"
    python -m edatos_config decrypt "kcJPJPSutWqe8cTpWKXPOg..."
"""

from __future__ import annotations

import argparse
import sys

from edatos_config.encryptor import decrypt, encrypt
from edatos_config.errors import ConfigurationError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m edatos_config",
        description="Encrypt and decrypt eDatos configuration values (EDatosEncryptor format)",
    )
    parser.add_argument("command", choices=("encrypt", "decrypt"))
    parser.add_argument("text", help="value to encrypt, or Base64 ciphertext to decrypt")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = encrypt(args.text) if args.command == "encrypt" else decrypt(args.text)
    except ConfigurationError as error:
        print(error, file=sys.stderr)
        return 1
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
