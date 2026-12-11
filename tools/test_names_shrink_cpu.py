"""Differential linked 353 counting/friend scan, delimiter restoration, ABI and T-states.

Only grid/pagination rendering leaves are stubbed; friend matching and parsing run.
Usage: HOSTPYTHON -B tools/test_names_shrink_cpu.py BASELINE CANDIDATE [--output JSON]
"""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from test_audit_fixes_cpu import load, string
from test_autologin_cpu import target_kind
from test_config_parse_perf_cpu import counter

FIELDS = {"_names_count_acc": 2, "_names_timeout_frames": 2,
          "_names_pending": 1, "_counting_new_users": 1,
          "_names_friend_pos": 1, "_names_friend_buf": 47,
          "_pagination_timeout": 1, "_channels": 320}


def probe(folder, case, directory):
    s, m = load(folder)
    cpu = "z80n" if target_kind(s) == "next" else "z80"
    text, pos, options = case
    for name, size in FIELDS.items():
        m[s[name]:s[name] + size] = bytes(size)
    values = {"_names_pending": 1, "_counting_new_users": 0,
              "_show_names_list": 0, "_pagination_active": 0,
              "_search_data_lost": 0, "_overlay_mode": 0,
              "_friend_count": 5, "_irc_params_dirty": 0,
              "_irc_param_count": 3, "_channel_count": 2,
              "_names_friend_pos": pos}
    values.update({k: v for k, v in options.items() if k.startswith("_")})
    for name, value in values.items():
        m[s[name]] = value
    m[s["_names_timeout_frames"]:s["_names_timeout_frames"] + 2] = b"\x34\x12"
    m[s["_names_count_acc"]:s["_names_count_acc"] + 2] = b"\xfa\xff"
    m[s["_pagination_timeout"]] = 0x78
    m[s["_names_friend_buf"]:s["_names_friend_buf"] + 47] = b"x" * 46 + b"\0"
    string(m, s["_names_target_channel"], "#room")
    string(m, 0x1900, "#other" if options.get("other") else "#room")
    m[s["_irc_params"] + 4:s["_irc_params"] + 6] = (0x1900).to_bytes(2, "little")
    string(m, 0x1A00, text)
    m[s["_pkt_txt"]:s["_pkt_txt"] + 2] = (0x1A00).to_bytes(2, "little")
    string(m, s["_channels"] + 32, "#other")
    m[s["_channels"] + 32 + 30] = 0x11  # ACTIVE | NAMING
    m[s["_friend_nicks"]:s["_friend_nicks"] + 90] = bytes(90)
    for i, nick in enumerate(("Alice", "Bob", "Carol", "dan", "abcdefghijklmnopq")):
        string(m, s["_friend_nicks"] + i * 18, nick)
    for name, result in (("_names_render_grid", options.get("grid", 0)),
                         ("_pagination_inc", options.get("page", 0))):
        m[s[name]:s[name] + 3] = bytes((0x2E, result, 0xC9))
    # Record summary calls/argument without touching counting or friend scratch.
    m[s["_names_print_summary"]:s["_names_print_summary"] + 6] = bytes.fromhex("7d321018c9c9")
    code = bytes.fromhex("f33158ffdd213412fd217856cd") + s["_h_numeric_353"].to_bytes(2, "little")
    code += bytes.fromhex("ed730018dd220218fd2204183ea5320618c30000")
    m[0x1000:0x1000 + len(code)] = code
    m[0x1800:0x1811] = bytes(17)
    incoming, outgoing = directory / "in.bin", directory / "out.bin"
    incoming.write_bytes(m)
    result = subprocess.run(["z88dk-ticks", "-m" + cpu, "-pc", "1000", "-start", "1000",
                             "-end", "0", "-counter", "10000000", "-output", str(outgoing),
                             str(incoming)], check=True, capture_output=True, text=True, timeout=30)
    result_m = outgoing.read_bytes()
    assert result_m[0x1800:0x1807] == bytes.fromhex("58ff34127856a5"), ("ABI", case)
    restored = bytes(result_m[0x1A00:0x1A00 + len(text) + 1])
    assert restored == text.encode() + b"\0", ("NAMES mutated", case, restored)
    state = {name: bytes(result_m[s[name]:s[name] + size]).hex() for name, size in FIELDS.items()}
    state["summary"] = result_m[0x1810]
    return state, counter(result.stdout)


def cases():
    texts = ("", " ", "@+~%&", "@Alice", "Bob Carol dan", "ALICE bob DAN", "AliceX Other Bob",
             "  @+Alice   ~%&Bob  ", "Alice Alice Carol Bob dan", "abcdefghijklmnopq",
             "Alicelongerthanconfigured Bob", "Other " * 70 + "Bob")
    for text in texts:
        for pos in (0, 1, 42, 43, 44, 45, 46, 47, 255):
            yield text, pos, {}
    for options in ({"_overlay_mode": 3}, {"_friend_count": 0}, {"_names_pending": 0},
                    {"_counting_new_users": 1}, {"other": 1},
                    {"_show_names_list": 1},
                    {"_show_names_list": 1, "_pagination_active": 1},
                    {"_show_names_list": 1, "_pagination_active": 1, "grid": 1},
                    {"_show_names_list": 1, "_pagination_active": 1, "page": 1},
                    {"_show_names_list": 1, "_pagination_active": 1, "_search_data_lost": 1}):
        for pos in (0, 43, 47):
            yield "@Alice Bob Carol Other", pos, options


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = []
    with tempfile.TemporaryDirectory(prefix="names-shrink-") as temporary:
        for case in cases():
            before, old_ticks = probe(args.baseline, case, Path(temporary))
            after, new_ticks = probe(args.candidate, case, Path(temporary))
            assert before == after, (case, before, after)
            report.append({"case": case, "before": old_ticks, "after": new_ticks})
    old = sum(row["before"] for row in report)
    new = sum(row["after"] for row in report)
    print(f"353: {len(report)} differential cases PASS; total {old} -> {new} T-states ({100 * (new / old - 1):+.2f}%)")
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
