"""Check linked local settings, side effects, RX ownership and SP/IX/IY.

HOSTPYTHON tools/test_local_settings_cpu.py build/classic
Use --legacy for a pre-move artifact (SPCTLK7 entry 2). Only UI is mocked.
Cases run in batches to avoid a compiler/emulator process per setting.
"""
import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import abi, execute, jump, load
from test_autologin_cpu import overlay_entry, target_kind


FLAGS = ("beep_enabled", "keyclick_enabled", "nick_color_mode", "show_traffic",
         "notif_enabled", "show_timestamps", "autoconnect", "autojoin",
         "show_channel_separators", "count_sync_enabled")
FIELDS = tuple((name, 0) for name in FLAGS) + (
    ("config_dirty", 0), ("bookmark_active_slot", 0),
    ("last_ts_hour", 0), ("last_ts_minute", 0),
    ("autojoin_channels", 0), ("autojoin_channels", 1),
    ("search_pattern", 0), ("search_pattern", 1),
    ("channel_context_next_row", 0), ("channel_context_pending", 0),
    ("count_sync_idle_frames", 0), ("count_sync_quits", 0),
    ("rx_pos", 0), ("rx_pos", 1), ("rx_overflow", 0),
    ("rb_head", 0), ("rb_head", 1), ("rb_tail", 0), ("rb_tail", 1),
    ("usage", 0))


def cases(kind):
    for setting in (*range(10), 11, 255):
        for initial in range(3):
            for args in ("", "on", "off", "1", "0", "bad", "smart", "2",
                         "ON", "oFf", "1tail", "0tail"):
                before = {(name, offset): 0 for name, offset in FIELDS}
                for name in FLAGS:
                    before[name, 0] = initial % 2
                before["show_timestamps", 0] = initial
                for name, value in (("config_dirty", 7), ("bookmark_active_slot", 0x83),
                        ("last_ts_hour", 13), ("last_ts_minute", 42),
                        ("autojoin_channels", 97), ("search_pattern", 120),
                        ("channel_context_next_row", 9), ("channel_context_pending", 1),
                        ("count_sync_idle_frames", 11), ("count_sync_quits", 12)):
                    before[name, 0] = value
                before["autojoin_channels", 1] = 98
                before["search_pattern", 1] = 121
                # Clean, partial, already-discarding and queued receive states.
                rx = (setting + initial + len(args)) % 4
                before["rx_pos", 0] = 17 if rx == 1 else 0
                before["rx_overflow", 0] = int(rx == 2)
                before["rb_head", 0] = 10 if rx == 3 else 3
                before["rb_tail", 0] = 3
                after = before.copy()
                if setting <= 9:
                    timestamp = setting == 5
                    if not args:
                        value = (initial + 1) % 3 if timestamp else 1 - initial % 2
                    elif args[0] in "01":
                        value = int(args[0])
                    elif args.lower() in ("off", "on"):
                        value = int(args.lower() == "on")
                    elif timestamp and (args[0] == "2" or args.lower() == "smart"):
                        value = 2
                    else:
                        value = None
                    if value is None:
                        after["usage", 0] = 1
                    else:
                        after[FLAGS[setting], 0] = value
                        after["config_dirty", 0] = 1
                        if timestamp and value == 2:
                            after["last_ts_hour", 0] = after["last_ts_minute", 0] = 255
                        if setting in (6, 7):
                            after["bookmark_active_slot", 0] = 0
                        if setting == 6 and not value:
                            for name in ("autojoin", "autojoin_channels", "search_pattern"):
                                after[name, 0] = 0
                        if setting == 7 and value:
                            after["autoconnect", 0] = 1
                        if setting == 8 and not value:
                            after["channel_context_next_row", 0] = 0
                            after["channel_context_pending", 0] = 0
                        if setting == 9 and not value:
                            after["count_sync_idle_frames", 0] = 0
                            after["count_sync_quits", 0] = 0
                if kind != "next":
                    after["rb_tail", 0] = after["rb_head", 0]
                if rx in (1, 2) or (rx == 3 and kind != "next"):
                    after["rx_pos", 0] = 0
                    after["rx_overflow", 0] = 1
                yield (setting, initial, args, rx), bytes((setting,)) + args.encode().ljust(8, b"\0") + bytes(
                    before[field] for field in FIELDS) + bytes(after[field] for field in FIELDS)


def check(folder, legacy):
    symbols, memory = load(folder)
    kind = target_kind(symbols)
    if not legacy:
        if kind == "classic":
            reserved = overlay_entry(memory, folder, symbols, 9, 2)
            assert memory[reserved] == 0xC9, "Classic capture index must stay reserved"
    route = (6, 2) if legacy else (2, 1) if kind == "spectranext" else (9, 3)
    entry = overlay_entry(memory, folder, symbols, *route)
    jump(memory, symbols["_sys_puts_print"], 0x4300)
    jump(memory, symbols["_ui_usage"], 0x4305)
    addresses = [0x41F0 if name == "usage" else symbols["_" + name] + offset
                 for name, offset in FIELDS]
    records = list(cases(kind))
    with tempfile.TemporaryDirectory(prefix="local-settings-cpu-") as temporary:
        for start in range(0, len(records), 64):
            batch = records[start:start + 64]
            sample = bytearray(memory)
            data = b"".join(record for _, record in batch)
            assert 0x4800 + len(data) <= 0x5B00
            sample[0x4800:0x4800 + len(data)] = data
            extra = f"""
    pop bc
    pop hl
    pop de
    push bc
    ret
    ld a,1
    ld ($41F0),a
    ret
runner:
    ld hl,0
    add hl,sp
    ld ($41F4),hl
    ld de,$4800
next_case:
    ld a,($41F1)
    inc a
    ld ($41F1),a
    ld hl,{symbols['_overlay_slot']}
    ex de,hl
    ld bc,9
    ldir
    ex de,hl
    ld hl,fields
    ld b,{len(FIELDS)}
initialize:
    ld c,(hl)
    inc hl
    ld a,(hl)
    inc hl
    push hl
    ld h,a
    ld l,c
    ld a,(de)
    inc de
    ld (hl),a
    pop hl
    djnz initialize
    ld ($41F6),de
    call {entry}
    ld hl,0
    add hl,sp
    ld de,($41F4)
    or a
    sbc hl,de
    jp nz,failed
    push ix
    pop hl
    ld de,$1234
    or a
    sbc hl,de
    jp nz,failed
    push iy
    pop hl
    ld de,$5678
    or a
    sbc hl,de
    jp nz,failed
    ld de,($41F6)
    ld hl,fields
    ld b,{len(FIELDS)}
compare:
    ld a,b
    ld ($41F3),a
    ld c,(hl)
    inc hl
    ld a,(hl)
    inc hl
    push hl
    ld h,a
    ld l,c
    ld a,(de)
    cp (hl)
    pop hl
    jp nz,failed
    inc de
    djnz compare
    ld a,($41F1)
    cp {len(batch)}
    jp nz,next_case
    ld a,1
    ld ($41F2),a
    ret
failed:
    jp 0
fields:
    dw {','.join(str(address) for address in addresses)}
"""
            result = execute(sample, "call runner", extra, Path(temporary),
                             "z80n" if kind == "next" else "z80", cycles=10000000)
            case_index = result[0x41F1] - 1
            remaining = result[0x41F3]
            field = FIELDS[len(FIELDS) - remaining] if 1 <= remaining <= len(FIELDS) else "ABI"
            assert result[0x41F2] == 1, (batch[max(0, case_index)][0], field)
            abi(result)
    print(f"Local settings: {len(records)} cases PASS on {kind}; flags, timestamps, "
          "bookmark/autojoin/context/count-sync side effects, RX and SP/IX/IY")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--legacy", action="store_true")
    args = parser.parse_args()
    check(args.folder, args.legacy)


if __name__ == "__main__":
    main()
