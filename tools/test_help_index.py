#!/usr/bin/env python3
"""Check generated help positions against explicit padding and line fixtures."""
import tempfile
from pathlib import Path
import bpe_build as bpe


def main():
    for text, expected, pages in (
        (b"", b"", []),
        (b"tail", b"tail", []),
        (b"\n", b"\n", [0]),
        (b"A\r\nB\r\n", b"A\nB\n", [0]),
        (b"A\n" * 12 + b"tail", b"A\n" * 12 + b"tail", [0]),
        (b"A\n" * 13 + b"tail", b"A\n" * 13 + b"tail", [0, 24]),
        (b"A" * 500 + b"\nB" * 12 + b"\n",
         b"A" * 500 + b"\nB" * 5 + b"\n\0B" + b"\nB" * 6 + b"\n", [0, 524]),
    ):
        padded, index = bpe.build_help_index(text)
        assert padded == expected, (text[:20], len(padded), len(expected))
        assert index == pages, (text[:20], index, pages)
    # Page start exactly at a segment boundary; CRLF produces identical DAT bytes.
    text = b"A" * 488 + b"\n" + b"B\n" * 11 + b"C\nD\n"
    padded, pages = bpe.build_help_index(text)
    assert pages == [0, 512] and padded[511:516] == b"\0C\nD\n"
    assert bpe.build_help_index(text.replace(b"\n", b"\r\n")) == (padded, pages)
    # A blank LF at byte 511 is hidden by the existing scratch terminator.
    # Index the reader's bytes rather than inventing an extra line/page.
    padded, pages = bpe.build_help_index(b"A" * 510 + b"\n\n" + b"B\n" * 11)
    assert pages == [0]
    for invalid in (b"A" * 512, (b"A" * 500 + b"\n") * 5):
        try:
            bpe.build_help_index(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("unsupported help accepted")
    padded, pages = bpe.build_help_index(text)
    saved = bpe.BUILD_DIR
    try:
        with tempfile.TemporaryDirectory() as folder:
            bpe.BUILD_DIR = folder
            bpe.write_help_index(padded, pages)
            header = Path(folder, "help_index.h")
            first = header.read_bytes()
            bpe.write_help_index(padded, pages)
            assert header.read_bytes() == first
            assert b"help_page_offsets[] = {0, 512}" in first
            empty, starts = bpe.build_help_index(b"")
            bpe.write_help_index(empty, starts)
            assert b"HELP_PAGE_COUNT 0" in header.read_bytes()
    finally:
        bpe.BUILD_DIR = saved
    print("help index: exact padding, LF/CRLF, empty/unterminated/partial pages, boundary starts, limits and deterministic header PASS")


if __name__ == "__main__":
    main()
