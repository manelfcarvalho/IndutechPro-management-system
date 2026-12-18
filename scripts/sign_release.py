"""Assinar localmente o executável Windows aprovado, após verificar a CI."""

from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from updater import EXE, payload, verify
from version import VERSION

if __name__ == "__main__":
    file = Path("dist") / EXE
    key = Ed25519PrivateKey.from_private_bytes(Path(".signing/release.key").read_bytes())
    signature = key.sign(payload(VERSION, file))
    verify(VERSION, file, signature)
    file.with_suffix(".exe.sig").write_bytes(signature)
