#!/usr/bin/env python3
"""Pin the Spectranext ROM bridge interface used by the Spectranext build."""

import hashlib
from pathlib import Path
import sys


AUTHORITY_COMMIT = "4ac4565509101e4a0967e24f4d9f8de69c284681"  # v1.0.0
EXPECTED_SHA256 = {
    "spxn.h": "668734a06d9ffee262ff683b8f94a8ec3edde02631afa1e20b6944dce1ce9eb2",
    "spxn_rom.h": "d8a9daf8a52e21d99d7ce1ccfbe6f4dd5a4721c21acf34ae97ef4bccaa747644",
    "spxresolve.c": "a2cd6aed098e25f90ef3e7838a2f464dd7a196d5439c6197f474d0e1db50f0de",
    "spxn_rom.asm": "2a997686bf6e6bd5c5e2e4d134e4b0d32525e309b9697e78ec25b928a49eb3dc",
    "adapters/xfs_compat.asm": "e030c2839b5961401d913579fd969686ad298b56e4ba3e2626db7754a475f3a3",
    "lib/spxn_rom": "80c02415861a417bad8b04865b4ee806fb9379d2a3848fb753f0cd4e0027f61d",
    "lib/xfs_compat": "b10ff1de7041fff5b9e0fde1c14c1c6987221c8d003a7f177a0a2e647976a7f6",
}


def source_digest(path: Path) -> bytes:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).digest()


def driver_digest(path: Path) -> str:
    if not path.is_dir():
        return source_digest(path).hex()
    # Aggregate entry points INCLUDE these members. Bind names as well as bytes.
    digest = hashlib.sha256()
    for member in sorted(path.iterdir(), key=lambda p: p.name):
        if member.suffix in (".asm", ".inc"):
            digest.update(member.name.encode("ascii") + b"\0" + source_digest(member))
    return digest.hexdigest()


def main(argv=None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        raise SystemExit("usage: test_spectranext_driver_contract.py SPXN_DIR")

    for name, expected in EXPECTED_SHA256.items():
        path = Path(argv[0]) / name
        try:
            actual = driver_digest(path)
        except OSError as error:
            raise SystemExit(
                f"[FATAL] cannot read Spectranext driver file {path}: {error}"
            ) from error
        if actual != expected:
            raise SystemExit(
                f"[FATAL] Spectranext driver hash mismatch for {path}: "
                f"got {actual}, expected {expected} ({AUTHORITY_COMMIT}:driver/{name})"
            )
    print(f"Spectranext driver contract OK ({AUTHORITY_COMMIT}, ROM, DNS and XFS)")


if __name__ == "__main__":
    main()
