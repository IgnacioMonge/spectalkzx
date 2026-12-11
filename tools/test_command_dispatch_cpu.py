#!/usr/bin/env python3
"""Compare actual linked command parsers, stubbing only overlay/UI boundaries.

HOSTPYTHON tools/test_command_dispatch_cpu.py BASELINE CANDIDATE
Eight independent cases share each CPU invocation. No hardware I/O occurs.
"""
import argparse
from dataclasses import dataclass
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import abi, execute, jump, load, string
from test_search_optimization_cpu import command_table, read_cmd_pool
from test_ui_protocol_validation import expand_bpe


@dataclass(frozen=True)
class Command:
    names: tuple
    group: int
    entry: int
    size: int = 0
    ready: bool = False
    selector: int = -1
    mode: int = 0
    friend: bool = False


COMMANDS = (
    Command(("/pass",), 6, 1, 128),
    Command(("/ignore",), 6, 0, 128),
    Command(("/id",), 6, 5, 128, True),
    Command(("/reply",), 6, 6, 128, True),
    Command(("/notice",), 5, 2, 128, True),
    Command(("/away",), 5, 3, 128, True),
    Command(("/login",), 6, 7, 128, True),
    Command(("!autoaway", "!aa"), 6, 3, 16),
    Command(("!tz",), 4, 3, 8),
    Command(("!friend",), 6, 4, 18, friend=True),
    Command(("!status", "!s"), 3, 0, mode=4),
    Command(("!config", "!cfg"), 4, 0, mode=3),
    Command(("!changelog",), 2, 0, mode=5),
    Command(("/channels", "/w"), 6, 2),
    Command(("!beep",), 9, 3, 16, selector=0),
    Command(("!click",), 9, 3, 16, selector=1),
    Command(("!nickcolor", "!nc"), 9, 3, 16, selector=2),
    Command(("!traffic",), 9, 3, 16, selector=3),
    Command(("!notif", "!nf"), 9, 3, 16, selector=4),
    Command(("!timestamps", "!ts"), 9, 3, 16, selector=5),
    Command(("!autoconnect", "!ac"), 9, 3, 16, selector=6),
    Command(("!autojoin",), 9, 3, 16, selector=7),
    Command(("!divider",), 9, 3, 16, selector=8),
    Command(("!countsync", "!cs"), 9, 3, 16, selector=9),
)


def cases():
    result = []
    for command in COMMANDS:
        for name in command.names:
            for suffix in ("", " ", "   value second"):
                result.append(("  " + name.upper() + suffix, 3, command))
        if command.size:
            for length in (command.size - 2, command.size - 1,
                           command.size, command.size + 1):
                result.append((command.names[0] + " " + "X" * length, 3, command))
        if command.ready:
            for state in (0, 1, 2):
                result.append((command.names[0] + " secret", state, command))
    result += [("!clear ABCD", 3, "normal"), ("!cls", 3, "normal"),
               ("/3", 3, "numeric"), ("!3", 3, "numeric"),
               ("/4", 3, "missing-window"), ("/unknown foo", 3, "unknown"),
               ("!unknown foo", 3, "unknown"), ("/beep 1", 3, "unknown"),
               ("!login foo", 3, "unknown"), ("/", 3, "unknown"),
               ("!", 3, "unknown"), ("!statusx", 3, "unknown"),
               ("/noticeX hi", 3, "unknown"), ("   ", 3, "blank")]
    return result


def fixture(symbols, memory):
    sample = bytearray(memory)
    for name, label in (("_overlay_exec", "route"), ("_clear_main", "normal"),
                        ("_switch_or_notify", "numeric"),
                        ("_main_puts", "text"), ("_main_print", "text"),
                        ("_ui_err", "error"), ("_main_putc", "putc"),
                        ("_main_newline", "newline"), ("_set_attr_err", "attr")):
        # Filled with final label addresses by the assembler's fixed stubs.
        target = {"route": 0x4300, "normal": 0x4320, "numeric": 0x4350,
                  "text": 0x4370, "error": 0x43A0, "putc": 0x43B0,
                  "newline": 0x43D0, "attr": 0x43E0}[label]
        jump(sample, symbols[name], target)
    sample[symbols["_channels"]:symbols["_channels"] + 320] = bytes(320)
    sample[symbols["_channels"] + 3 * 32 + 30] = 1
    return sample


STUBS = """
route:
    pop bc
    pop de
    push bc
    ld ($4203),de
    ld hl,$4202
    inc (hl)
    ret
    defs $4320-$,0
normal:
    ld a,1
    ld ($4205),a
    ld a,h
    or l
    ret z
    ld de,$4208
    ld bc,4
    ldir
    ret
    defs $4350-$,0
numeric:
    ld a,2
    ld ($4205),a
    ld a,l
    ld ($4206),a
    ret
    defs $4370-$,0
text:
    ld de,($4200)
text_loop:
    ld a,(hl)
    or a
    jr z,text_done
    ld (de),a
    inc hl
    inc de
    jr text_loop
text_done:
    ld ($4200),de
    ret
    defs $43A0-$,0
error:
    ld a,1
    ld ($4207),a
    jp text
    defs $43B0-$,0
putc:
    ld a,l
    ld hl,($4200)
    ld (hl),a
    inc hl
    ld ($4200),hl
    ret
    defs $43D0-$,0
newline:
    ld l,10
    jp putc
    defs $43E0-$,0
attr:
    ld a,1
    ld ($4207),a
    ret
batch:
"""


def run_batch(symbols, memory, batch, directory, cpu, dictionary):
    sample = fixture(symbols, memory)
    body = []
    for index, (line, state, _) in enumerate(batch):
        address, record = 0x5000 + index * 256, 0x1800 + index * 576
        string(sample, address, line)
        body += [
            # All state/output buffers are reset between cases, including tail
            # sentinels: a shorter copy must not erase the rest of the slot.
            "ld hl,$4200", "ld de,$4201", "ld bc,31", "ld (hl),0", "ldir",
            "ld hl,$4E00", "ld ($4200),hl", "ld de,$4E01", "ld bc,127",
            "ld (hl),0", "ldir",
            f"ld hl,{symbols['_overlay_slot']}",
            "ld (hl),$A5", "ld d,h", "ld e,l", "inc de", "ld bc,127", "ldir",
            f"ld a,{state}", f"ld ({symbols['_connection_state']}),a",
            "xor a", f"ld ({symbols['_overlay_mode']}),a",
            f"ld ({symbols['_rx_overflow']}),a",
            "ld a,1", f"ld ({symbols['_cursor_visible']}),a",
            "ld hl,7", f"ld ({symbols['_rx_pos']}),hl",
            f"ld hl,{address}", f"call {symbols['_parse_user_input']}",
            "ld ($4210),sp", "ld ($4212),ix", "ld ($4214),iy",
        ]
        for offset, name in ((24, "_overlay_mode"), (25, "_cursor_visible"),
                             (26, "_rx_overflow"), (27, "_connection_state")):
            body += [f"ld a,({symbols[name]})", f"ld (${0x4200 + offset:04X}),a"]
        for source, dest, size in ((0x4200, record, 32),
                                   (symbols['_overlay_slot'], record + 32, 128),
                                   (address, record + 160, 256),
                                   (0x4E00, record + 416, 128)):
            body += [f"ld hl,{source}", f"ld de,{dest}", f"ld bc,{size}", "ldir"]
    extra = STUBS + "\n".join(body) + "\nret\nassert $ < $4E00\n"
    result = execute(sample, "call batch", extra, directory, cpu, cycles=4000000)
    abi(result)
    records = []
    for i in range(len(batch)):
        record = bytearray(result[0x1800 + i * 576:0x1800 + i * 576 + 544])
        text = expand_bpe(bytes(record[416:]).split(b"\0", 1)[0], dictionary)
        assert len(text) < 128, "UI capture overflow"
        record[416:] = text.ljust(128, b"\0")
        record[:2] = (0x4E00 + len(text)).to_bytes(2, "little")
        records.append(bytes(record))
    return records


def bpe_dictionary(folder, symbols):
    offset = symbols["bpe_dict"] - symbols["font_lut"]
    end = symbols.get("_bpe_dict_end", symbols["bpe_dict"] + 222) - symbols["font_lut"]
    dictionary = (folder / "SPECTALK.DAT").read_bytes()[offset:end]
    assert len(dictionary) == (148 if "_bpe_dict_end" in symbols else 222)
    return dictionary


# Commands added since the baseline: (name, alias) -> recipe action word.
SPLIT = (b"split", b"sp")
OLD_SPLIT_RECIPE = (7 << 8) | (7 << 4) | 7


def table_contract(baseline, candidate):
    old, old_memory = baseline
    new, new_memory = candidate

    new_rows, new_actions = command_table(new, new_memory)
    new_entries = [(name, alias) for _, name, alias in new_rows]
    old_rows_probe, _ = command_table(old, old_memory) if "_cmd_pool" not in old else ([], [])
    known = {(name, alias) for _, name, alias in old_rows_probe}
    kept = []
    for index, entry in enumerate(new_entries):
        if entry == SPLIT:
            assert new_actions[index] == new.get("_split_toggle", OLD_SPLIT_RECIPE), ("split action", entry)
        if entry == SPLIT and entry not in known:
            continue
        kept.append(index)
    added = len(new_entries) - len(kept)
    new_entries = [new_entries[i] for i in kept]
    new_actions = [new_actions[i] for i in kept]

    if "_cmd_pool" in old:
        def cstring(memory, address):
            end = memory.index(0, address)
            return bytes(memory[address:end]), end + 1

        old_names = []
        cursor = old["_cmd_pool"]
        for _ in range(72):
            value, cursor = cstring(old_memory, cursor)
            old_names.append(value)
        old_entries = []
        for index in range(len(new_entries)):
            record = old["_USER_COMMANDS"] + 4 * index
            name, alias = old_memory[record:record + 2]
            old_entries.append((old_names[name], b"" if alias == 255 else old_names[alias]))
        old_actions = [int.from_bytes(old_memory[old["_USER_COMMANDS"] + 4 * i + 2:
                                                 old["_USER_COMMANDS"] + 4 * i + 4], "little")
                       for i in range(len(old_entries))]
    else:
        old_rows, old_actions = command_table(old, old_memory)
        old_entries = [(name, alias) for _, name, alias in old_rows]

    assert len(old_entries) == len(new_entries), ("command count", len(old_entries), len(new_entries))
    name_total = sum(1 + bool(alias) for _, alias in new_entries)
    for index, (expected_names, actual_names) in enumerate(zip(old_entries, new_entries)):
        assert actual_names == expected_names, ("name/alias/domain", index, expected_names, actual_names)
        previous = old_actions[index]
        current = new_actions[index]
        if actual_names == SPLIT:
            assert previous == old.get("_split_toggle", OLD_SPLIT_RECIPE), ("baseline split action", index)
        elif previous < 0x2000:
            if "_spxn_overlay_page" in new and 16 <= previous >> 8 <= 26:
                assert previous & 0xff in (0x39, 0x12)
                previous = previous & 0xff00 | 0x12
            assert current == previous, ("recipe", index)
        else:
            names = [name for name, value in old.items() if value == previous and name in new]
            assert any(new[name] == current for name in names), ("resident action", index)
    print(f"Command table: all {len(new_entries)} actions, {name_total} names/aliases and both domains unchanged"
          + ("; split added" if added else ""))


def expected(record, case, baseline, cartridge):
    line, state, command = case
    meta, slot = record[:32], record[32:160]
    label = (line, state, "baseline" if baseline else "candidate")
    assert meta[16:22] == bytes.fromhex("56ff34127856"), ("call ABI", label, meta[16:22])
    assert meta[27] == state, ("connection state", label)
    mutated = bytearray(line.encode() + b"\0")
    start = len(line) - len(line.lstrip(" "))
    split = line.find(" ", start)
    argument = None
    if split >= 0:
        mutated[split] = 0
        argument = line[split + 1:].lstrip(" ")
    wanted = bytearray(b"\xA5" * 128)
    if isinstance(command, Command):
        rejected = command.ready and state < 3
        assert meta[2] == (0 if rejected else 1), ("dispatch count", label, meta[:8])
        if rejected:
            assert meta[7] == 1 and b"Not connected" in record[416:], ("status rejection", label, record[416:])
        else:
            route = bytes((command.group, command.entry))
            if cartridge and command.selector >= 0:
                route = bytes((2, 1))
            if baseline and command.selector >= 0:
                assert meta[3:5] in (bytes((6, 2)), bytes((9, 3)), route), ("baseline settings route", label, meta[3:5])
            else:
                assert meta[3:5] == route, ("overlay route", label, meta[3:5])
            if command.size:
                argument = argument or ""
                if command.friend and " " in argument:
                    position = line.find(argument) + argument.index(" ")
                    mutated[position] = 0
                    argument = argument.split(" ", 1)[0]
                offset = int(command.selector >= 0)
                if offset:
                    wanted[0] = command.selector
                copied = argument.encode()[:command.size - 1] + b"\0"
                wanted[offset:offset + len(copied)] = copied
        assert meta[24] == (0 if rejected else command.mode), ("modal state", label)
        assert meta[25] == (0 if command.mode and not rejected else 1), ("cursor", label)
        assert meta[26] == int(not rejected and not command.mode), ("partial RX", label)
    else:
        assert meta[2] == 0, ("unexpected overlay", label)
        if command == "normal":
            assert meta[5] == 1, ("function pointer", label)
            if argument:
                assert meta[8:12] == argument[:4].encode(), ("fastcall argument", label)
        elif command == "numeric":
            assert meta[5:7] == bytes((2, 3)), ("numeric selection", label)
        elif command == "unknown":
            assert b"Unknown command: " in record[416:], ("unknown message", label)
        elif command == "missing-window":
            assert b"No window 4" in record[416:], ("missing-window message", label)
        if command == "blank":
            mutated = line.encode() + b"\0"
    assert slot == wanted, ("copy/truncation", label, slot, wanted)
    assert record[160:160 + len(mutated)] == mutated, ("input mutation", label)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    fixtures = [load(folder) for folder in (args.baseline, args.candidate)]
    table_contract(*fixtures)
    all_cases = cases()
    with tempfile.TemporaryDirectory(prefix="dispatch-cpu-") as temporary:
        directory = Path(temporary)
        for start in range(0, len(all_cases), 8):
            batch = all_cases[start:start + 8]
            results = []
            for baseline, folder, (symbols, memory) in zip(
                    (True, False), (args.baseline, args.candidate), fixtures):
                cpu = "z80n" if "_next_uart_status" in symbols else "z80"
                records = run_batch(symbols, memory, batch, directory, cpu,
                                    bpe_dictionary(folder, symbols))
                for record, case in zip(records, batch):
                    expected(record, case, baseline, "_spxn_overlay_page" in symbols)
                results.append(records)
            for old, new, case in zip(*results, batch):
                if isinstance(case[2], Command) and case[2].selector >= 0:
                    old = old[:3] + new[3:5] + old[5:]
                assert old == new, ("baseline/candidate mismatch", case)
    print(f"Command dispatch: {len(all_cases)} linked parser cases PASS; 24 converted commands, aliases, copy boundaries, status/UI, modal/RX, pointer and numeric routes, SP/IX/IY")


if __name__ == "__main__":
    main()
