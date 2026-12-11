#!/usr/bin/env python3
"""Fail before generators/tests run when Python build requirements are missing."""
import sys


def main():
    if sys.version_info < (3, 10):
        print("[ERR] Python >=3.10 required; select it with make PYTHON=python3.10", file=sys.stderr)
        return 2
    try:
        from PIL import Image, __version__
        if tuple(int(part) for part in __version__.split(".")[:2]) < (9, 1):
            raise ValueError("Pillow " + __version__ + " is too old")
        Image.Resampling.LANCZOS
        Image.Image.getdata
    except (ImportError, AttributeError, ValueError) as error:
        print("[ERR] Pillow >=9.1 with Image.Resampling and getdata required: " + str(error), file=sys.stderr)
        print("Install for the selected interpreter: " + sys.executable + " -m pip install -r requirements-build.txt", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
