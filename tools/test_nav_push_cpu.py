"""nav_push writes only nav_history[0..5] and nav_hist_ptr, wherever the linker puts them.

HOSTPYTHON tools/test_nav_push_cpu.py FOLDER
"""

import argparse
import tempfile
from pathlib import Path

from test_autologin_cpu import target_kind
from test_theme_cpu import execute, load


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    history, ptr = symbols["_nav_history"], symbols["_nav_hist_ptr"]
    sample = bytearray(memory)
    sample[history : history + 6] = bytes(6)
    sample[ptr] = 0
    # Append 1..6 (the repeated 3 is a duplicate of the top), then shift in 7.
    code = "".join(
        f"    ld hl,{idx}\n    call {symbols['_nav_push']}\n"
        for idx in (1, 2, 3, 3, 4, 5, 6, 7)
    )
    cpu = "z80n" if target_kind(symbols) == "next" else "z80"
    with tempfile.TemporaryDirectory() as tmp:
        result = execute(sample, code, Path(tmp), cpu)
    expected = bytearray(sample)
    expected[history : history + 6] = bytes((2, 3, 4, 5, 6, 7))
    expected[ptr] = 6
    window = slice(history - 256, history + 262)  # both pages the history can touch
    assert result[window] == expected[window], (
        "nav_push wrote outside its history",
        hex(history),
    )
    print(
        f"nav_push: append, duplicate and shift at {history:#06x}; neighbouring pages untouched PASS"
    )


if __name__ == "__main__":
    main()
