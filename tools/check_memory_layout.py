#!/usr/bin/env python3
"""Fail-closed linker-map gate for SpecTalkZX fixed RAM contracts."""

import argparse
import re
from pathlib import Path

from test_memory_map import asm_map

# Fixed addresses and sizes come from include/memory_map.inc.
MM = asm_map()


EXPECTED = {
    "_input_cache_char": 0x5B00,
    "glyph_buffer": 0x5BC0,
    "_net_short_buf": 0x5BC0,
    "plf_attr_val": 0x5BD0,
    "plf_y_val": 0x5BD1,
    "bpe_rstack": 0x5BD3,
    "bpe_rsp": 0x5BE3,
    "mpwr_last_space": 0x5BE5,
    "FMT_BUF_ADDR": 0x5BE7,
    "_pkt_usr": 0x5BF0,
    "_pkt_par": 0x5BF2,
    "_pkt_rest": 0x5BF4,
    "_pkt_txt": 0x5BF6,
    "_pkt_cmd": 0x5BF8,
    "_last_cmd_id": 0x5BFA,
    "_nb_p": 0x5BFE,
    "_line_buffer": MM["MM_LINE_BUFFER"],
    "_temp_input": MM["MM_TEMP_INPUT"],
    "_ring_buffer": MM["MM_RING_BASE"],
    "_ignore_list": MM["MM_IGNORE_BASE"],
    "_user_mode": MM["MM_USER_MODE"],
    "TAR__register_sp": 0xFF58,
    "CRT_STACK_SIZE": 0x0200,
    "_friend_nicks": 0xFF58,
    "_away_message": 0xFFB2,
    "_names_target_channel": 0xFFD2,
}

ALIASES = ("_rx_line", "_overlay_slot")

SPECTRANEXT_EXPECTED = {
    "_esx_handle": 0x5B80,
    "_esx_buf": 0x5B81,
    "_esx_count": 0x5B83,
    "_esx_result": 0x5B85,
    "_spxn_xfs_state_end": 0x5B94,
    "_theme_attrs": 0x5B94,
    "_last_pm_nick": 0x5BA8,
    "_spxn_xfs_dir_scratch": 0x5CB6,
    "_spxn_xfs_scratch_preserve_base": 0x5CB6,
    "_spxn_xfs_scratch_preserve_size": 128,
    "_spxn_xfs_scratch_preserve_backup": 0x5B00,
}

# The XFS adapter's 256-byte directory scratch intentionally preserves only
# the live 128-byte source subrange.  Its backup aliases the 128-byte input
# cache, while input_cache_invalidate() remains the caller-owned boundary.
SPECTRANEXT_PRESERVE_SIZE = 128

CLASSIC_ROW_CACHE = {
    "cache_scr_base": MM["MM_CLASSIC_ROW_CACHE"],
    "cache_atr_base": MM["MM_CLASSIC_ROW_CACHE"] + 2,
    "cache_row_y": MM["MM_CLASSIC_ROW_CACHE"] + 4,
}

PERSISTENT_SIZES = {
    "cache_scr_base": 2,
    "cache_atr_base": 2,
    "cache_row_y": 1,
    "_notif_buf": 64,
    "_names_friend_pos": 1,
    "_pkt_empty": 1,
    "_plf_start_byte": 1,
    "_plf_pair_count": 1,
}

# Classic 128K overlay cache: the LDIR that pages a bank must run below the
# banked window and the probe flag must sit inside it; the bounce is the
# Classic-free Printer Buffer gap between the input cache and render scratch.
CLASSIC_BANK = ("ovl_bank_ldir", "ovl_bank_ldir_end", "_ovl_bank_ok")
CLASSIC_BOUNCE = (MM["MM_OVL_BOUNCE"], 64)

# auth_backup keeps and restores these three as one AUTH_LOGIN_SIZE block
# (include/spectalk_contract.h): AUTH_COMMAND_SIZE 64, AUTH_SERVICE_SIZE 32, 1.
AUTH_LOGIN = (("_nickserv_pass", 0), ("_nickserv_nick", 64), ("_auth_mode", 96))

REQUIRED = ("__BSS_END_tail", "__data_user_size", *EXPECTED, *ALIASES, *PERSISTENT_SIZES,
            *(name for name, _ in AUTH_LOGIN))
MAP_SYMBOLS = (*REQUIRED, *SPECTRANEXT_EXPECTED, *CLASSIC_BANK)

SIZES = {
    "_ring_buffer": MM["MM_RING_SIZE"],
    "_ignore_list": 80,
    "_friend_nicks": 90,
    "_away_message": 32,
    "_names_target_channel": 32,
}

MAP_SYMBOL = re.compile(r"^(\S+)\s*=\s*\$([0-9A-Fa-f]+)\s*;")


def read_symbols(path):
    symbols = {}
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        match = MAP_SYMBOL.match(line)
        if not match:
            continue
        name, value = match.group(1), int(match.group(2), 16)
        if name not in MAP_SYMBOLS:
            continue
        if name in symbols and symbols[name] != value:
            raise ValueError(f"conflicting map values for {name}")
        symbols[name] = value
    c_source = Path(__file__).resolve().parents[1] / "src" / "spectalk.c"
    match = re.search(r"^#define FMT_BUF_ADDR\s+0x([0-9A-Fa-f]+)",
                      c_source.read_text(encoding="utf-8", errors="replace"), re.MULTILINE)
    if match:
        symbols["FMT_BUF_ADDR"] = int(match.group(1), 16)
    return symbols


def validate(symbols, bss_guard=96, bss_warn=128, platform="classic"):
    if platform not in ("classic", "classic48", "classic128", "next", "spectranext"):
        raise ValueError(f"unsupported platform: {platform}")
    is_classic48 = platform in ("classic", "classic48")
    is_classic128 = platform == "classic128"
    is_classic = is_classic48 or is_classic128

    missing = [name for name in REQUIRED if name not in symbols]
    if missing:
        raise ValueError("missing map symbols: " + ", ".join(missing))

    errors = []
    for name, expected in EXPECTED.items():
        actual = symbols[name]
        if actual != expected:
            errors.append(f"{name}=0x{actual:04X}, expected 0x{expected:04X}")

    bss_end = symbols["__BSS_END_tail"]
    ring = symbols["_ring_buffer"]
    ignore = symbols["_ignore_list"]
    stack_top = symbols["TAR__register_sp"]
    stack_low = stack_top - symbols["CRT_STACK_SIZE"]
    friend = symbols["_friend_nicks"]
    away = symbols["_away_message"]
    names = symbols["_names_target_channel"]
    gap = ring - bss_end

    fixed = symbols

    if platform == "spectranext":
        missing_target = [name for name in SPECTRANEXT_EXPECTED if name not in symbols]
        if missing_target:
            errors.append("missing Spectranext map symbols: " + ", ".join(missing_target))
        else:
            for name, expected in SPECTRANEXT_EXPECTED.items():
                actual = symbols[name]
                if actual != expected:
                    errors.append(f"{name}=0x{actual:04X}, expected 0x{expected:04X}")
            checks = (
                (fixed["_input_cache_char"] + 128 <= symbols["_esx_handle"],
                 "XFS state overlaps input cache"),
                (symbols["_spxn_xfs_state_end"] <= fixed["glyph_buffer"],
                 "XFS state overlaps render scratch"),
                (symbols["_theme_attrs"] == symbols["_spxn_xfs_state_end"],
                 "Spectranext persistent Printer tail no longer follows XFS state"),
                (symbols["_last_pm_nick"] + 22 <= fixed["glyph_buffer"],
                 "Spectranext persistent Printer tail overlaps render scratch"),
                (symbols["_spxn_xfs_dir_scratch"] == fixed["_line_buffer"],
                 "XFS directory scratch no longer aliases line/temp input"),
                (symbols["_spxn_xfs_dir_scratch"] + 256 == fixed["_temp_input"] + 128,
                 "XFS directory scratch exceeds CHANS workspace"),
                (symbols["_spxn_xfs_scratch_preserve_base"] ==
                 symbols["_spxn_xfs_dir_scratch"],
                 "XFS preserve source no longer aliases directory scratch"),
                (symbols["_spxn_xfs_scratch_preserve_size"] ==
                 SPECTRANEXT_PRESERVE_SIZE,
                 "XFS preserve size must remain 128B"),
                (symbols["_spxn_xfs_scratch_preserve_backup"] ==
                 fixed["_input_cache_char"],
                 "XFS preserve backup no longer aliases input cache"),
                (symbols["_spxn_xfs_dir_scratch"] <=
                 symbols["_spxn_xfs_scratch_preserve_base"] and
                 symbols["_spxn_xfs_scratch_preserve_base"] +
                 symbols["_spxn_xfs_scratch_preserve_size"] <=
                 symbols["_spxn_xfs_dir_scratch"] + 256,
                 "XFS preserve source exceeds directory scratch"),
                (0x4000 <= symbols["_spxn_xfs_scratch_preserve_backup"] and
                 symbols["_spxn_xfs_scratch_preserve_backup"] +
                 symbols["_spxn_xfs_scratch_preserve_size"] <= 0x10000,
                 "XFS preserve backup exceeds writable RAM"),
                (symbols["_spxn_xfs_scratch_preserve_backup"] +
                 symbols["_spxn_xfs_scratch_preserve_size"] <=
                 symbols["_spxn_xfs_dir_scratch"] or
                 symbols["_spxn_xfs_dir_scratch"] + 256 <=
                 symbols["_spxn_xfs_scratch_preserve_backup"],
                 "XFS preserve backup overlaps directory scratch"),
                (symbols["_spxn_xfs_scratch_preserve_backup"] +
                 symbols["_spxn_xfs_scratch_preserve_size"] <=
                 symbols["_esx_handle"] or
                 symbols["_spxn_xfs_state_end"] <=
                 symbols["_spxn_xfs_scratch_preserve_backup"],
                 "XFS preserve backup overlaps adapter state"),
                (symbols["_spxn_xfs_scratch_preserve_base"] +
                 symbols["_spxn_xfs_scratch_preserve_size"] <=
                 symbols["_spxn_xfs_scratch_preserve_backup"] or
                 symbols["_spxn_xfs_scratch_preserve_backup"] +
                 symbols["_spxn_xfs_scratch_preserve_size"] <=
                 symbols["_spxn_xfs_scratch_preserve_base"],
                 "XFS preserve source overlaps backup"),
            )
            errors.extend(message for ok, message in checks if not ok)

    if is_classic128:
        missing_target = [name for name in CLASSIC_BANK if name not in symbols]
        if missing_target:
            errors.append("missing Classic 128K map symbols: " + ", ".join(missing_target))
        else:
            bounce, bounce_size = CLASSIC_BOUNCE
            checks = (
                (symbols["ovl_bank_ldir"] < symbols["ovl_bank_ldir_end"] <= 0xC000,
                 "128K bank LDIR is not entirely below 0xC000"),
                (symbols["_ovl_bank_ok"] >= 0xC000,
                 "128K probe flag is below the banked window"),
                (fixed["_input_cache_char"] + 128 <= bounce and
                 bounce + bounce_size <= fixed["glyph_buffer"],
                 "128K bounce overlaps Printer Buffer owners"),
            )
            errors.extend(message for ok, message in checks if not ok)
    elif is_classic48:
        leaked = [name for name in CLASSIC_BANK if name in symbols]
        if leaked:
            errors.append("unexpected Classic 128K map symbols in 48K build: " + ", ".join(leaked))

    persistent_floor = fixed["_rx_line"] + 512
    persistent = sorted((fixed[name], fixed[name] + size, name)
                        for name, size in PERSISTENT_SIZES.items())
    for start, end, name in persistent:
        if is_classic and name in CLASSIC_ROW_CACHE:
            if (start != CLASSIC_ROW_CACHE[name] or start < fixed["_temp_input"] + 128
                    or end > 24000):
                errors.append(f"{name} is outside the Classic row cache")
        elif start < persistent_floor or end > bss_end:
            errors.append(
                f"{name}=0x{start:04X}-0x{end - 1:04X} is outside persistent BSS")
    for (_, previous_end, previous_name), (start, _, name) in zip(persistent, persistent[1:]):
        if previous_end > start:
            errors.append(f"persistent BSS overlap: {previous_name}/{name}")

    checks = (
        (fixed["_input_cache_char"] + 128 <= fixed["glyph_buffer"], "input cache overlaps render scratch"),
        (fixed["glyph_buffer"] + 7 <= fixed["plf_attr_val"], "glyph scratch overlaps PLF scratch"),
        (fixed["plf_attr_val"] + 1 <= fixed["plf_y_val"], "PLF attr overlaps row scratch"),
        (fixed["plf_y_val"] + 1 <= fixed["bpe_rstack"], "PLF row overlaps BPE stack"),
        # The status bar is rebuilt inside main_puts (pagination pause), so its
        # scratch shares the per-glyph buffer and never the pending BPE operands.
        (fixed["_net_short_buf"] == fixed["glyph_buffer"] and
         fixed["_net_short_buf"] + 12 <= fixed["plf_attr_val"],
         "net scratch is not contained in the glyph scratch and its unused tail"),
        (fixed["bpe_rstack"] + 16 <= fixed["bpe_rsp"], "BPE stack overlaps pointer"),
        (fixed["bpe_rsp"] + 2 <= fixed["mpwr_last_space"], "BPE pointer overlaps wrap scratch"),
        (fixed["mpwr_last_space"] + 2 <= fixed["FMT_BUF_ADDR"], "wrap scratch overlaps fmt buffer"),
        (fixed["FMT_BUF_ADDR"] + 8 <= fixed["_pkt_usr"], "fmt buffer overlaps parser state"),
        # The TAP trim and the NEX resident cut at __data_compiler_tail; data_user links after it.
        (symbols["__data_user_size"] == 0,
         "data_user holds bytes beyond the image cut point: use SECTION data_compiler"),
        (all(symbols[name] == symbols["_nickserv_pass"] + offset for name, offset in AUTH_LOGIN),
         "nickserv_pass, nickserv_nick and auth_mode are no longer the block auth_backup copies"),
        (fixed["_nb_p"] + 2 <= 0x5C00, "parser state exceeds Printer Buffer"),
        (fixed["_line_buffer"] >= 0x5CB6, "line buffer overlaps ROM system variables"),
        (fixed["_line_buffer"] + 128 <= fixed["_temp_input"], "line buffer overlaps temp input"),
        (fixed["_temp_input"] + 128 <= 0x5DB6, "temp input exceeds CHANS workspace"),
        (fixed["_temp_input"] + 128 <= fixed["_rx_line"], "CHANS workspace overlaps rx_line"),
        (fixed["_rx_line"] == fixed["_overlay_slot"], "rx_line/overlay_slot alias moved"),
        (fixed["_overlay_slot"] + 512 <= bss_end, "overlay slot exceeds linked BSS"),
        (gap >= bss_guard, f"BSS/ring gap {gap}B < required {bss_guard}B"),
        (ring + SIZES["_ring_buffer"] <= ignore, "ring overlaps ignore list"),
        (fixed["_user_mode"] == ignore + SIZES["_ignore_list"],
         "user mode no longer follows ignore storage"),
        (fixed["_user_mode"] + 6 <= stack_low, "user mode overlaps stack"),
        (ignore + SIZES["_ignore_list"] <= stack_low, "ignore list overlaps stack"),
        (stack_low >= 0, "stack low address underflows"),
        (stack_top <= friend, "stack overlaps friend_nicks"),
        (friend + SIZES["_friend_nicks"] <= away, "friend_nicks overlaps away_message"),
        (away + SIZES["_away_message"] <= names, "away_message overlaps NAMES target"),
        (names + SIZES["_names_target_channel"] <= 0x10000, "NAMES target exceeds RAM"),
    )
    errors.extend(message for ok, message in checks if not ok)
    if errors:
        raise ValueError("; ".join(errors))

    return {
        "bss_end": bss_end,
        "gap": gap,
        "warn": gap < bss_warn,
        "ring_end": ring + SIZES["_ring_buffer"],
        "ignore_end": ignore + SIZES["_ignore_list"],
        "stack_low": stack_low,
        "stack_top": stack_top,
        "fixed_end": names + SIZES["_names_target_channel"],
        "printer_end": fixed["_nb_p"] + 2,
        "chans_end": fixed["_temp_input"] + 128,
    }


def self_test():
    persistent = {
        "cache_scr_base": 0xEA44,
        "cache_atr_base": 0xEA46,
        "cache_row_y": 0xEA48,
        "_notif_buf": 0xEA00,
        "_names_friend_pos": 0xEA40,
        "_pkt_empty": 0xEA41,
        "_plf_start_byte": 0xEA42,
        "_plf_pair_count": 0xEA43,
    }
    symbols = {
        "__BSS_END_tail": 0xEF4A,
        "__data_user_size": 0,
        **EXPECTED,
        "_rx_line": 0xE800,
        "_overlay_slot": 0xE800,
        **persistent,
        **{name: 0xED11 + offset for name, offset in AUTH_LOGIN},
    }
    classic_bank = {**CLASSIC_ROW_CACHE, "ovl_bank_ldir": 0x5E66, "ovl_bank_ldir_end": 0x5E73,
                    "_ovl_bank_ok": 0xEF00}
    validate({**symbols, **CLASSIC_ROW_CACHE}, platform="classic")
    validate({**symbols, **CLASSIC_ROW_CACHE}, platform="classic48")
    validate({**symbols, **classic_bank}, platform="classic128")
    for name, value in (("ovl_bank_ldir_end", 0xC001), ("_ovl_bank_ok", 0xBFFF),
                        ("cache_row_y", 24000), ("cache_scr_base", 0x5DB5)):
        try:
            validate({**symbols, **classic_bank, name: value}, platform="classic128")
        except ValueError:
            pass
        else:
            raise AssertionError(f"Classic 128K mutation was accepted: {name}")
    # Bytes past the image cut point, the status scratch back on the BPE stack,
    # and a variable linked into the middle of the login block.
    for name, value in (("__data_user_size", 1), ("_net_short_buf", EXPECTED["bpe_rstack"]),
                        ("_auth_mode", 0xED11 + 97)):
        try:
            validate({**symbols, **classic_bank, name: value}, platform="classic128")
        except ValueError:
            pass
        else:
            raise AssertionError(f"layout mutation was accepted: {name}")
    try:
        validate(symbols, platform="classic128")
    except ValueError as error:
        assert str(error).startswith("missing Classic 128K map symbols:"), error
    else:
        raise AssertionError("missing Classic 128K map symbols were accepted")
    try:
        validate({**symbols, **classic_bank}, platform="classic48")
    except ValueError as error:
        assert str(error).startswith("unexpected Classic 128K map symbols in 48K build:"), error
    else:
        raise AssertionError("Classic 128K map symbols were accepted in classic48")
    symbols.update(classic_bank)
    validate({**symbols, **persistent}, platform="next")
    target_symbols = {**symbols, **persistent, **SPECTRANEXT_EXPECTED}
    validate(target_symbols, platform="spectranext")
    try:
        validate(symbols, platform="spectranext")
    except ValueError as error:
        assert str(error).startswith("missing Spectranext map symbols:"), error
    else:
        raise AssertionError("missing all Spectranext map symbols was accepted")
    for name, value in (
        ("_esx_handle", 0x5B70),
        ("_spxn_xfs_state_end", 0x5BC1),
        ("_spxn_xfs_dir_scratch", 0x5CB7),
        ("_spxn_xfs_scratch_preserve_base", 0x5D37),
        ("_spxn_xfs_scratch_preserve_size", 256),
        ("_spxn_xfs_scratch_preserve_backup", 0x5CB6),
    ):
        broken = dict(target_symbols)
        broken[name] = value
        try:
            validate(broken, platform="spectranext")
        except ValueError:
            pass
        else:
            raise AssertionError(f"Spectranext mutation was accepted: {name}")
    for name, value in (
        ("_ignore_list", 0xFCF0),
        ("CRT_STACK_SIZE", 0x0210),
        ("_friend_nicks", 0xFF50),
        ("_names_target_channel", 0xFFF0),
    ):
        broken = dict(symbols)
        broken[name] = value
        try:
            validate(broken)
        except ValueError:
            pass
        else:
            raise AssertionError(f"mutation was accepted: {name}")
    for name, value in (("_notif_buf", 0x5B80), ("_pkt_empty", 0xEA40)):
        broken = dict(symbols)
        broken[name] = value
        try:
            validate(broken)
        except ValueError:
            pass
        else:
            raise AssertionError(f"persistent-state mutation was accepted: {name}")
    broken = dict(symbols)
    broken["_overlay_slot"] += 1
    try:
        validate(broken)
    except ValueError:
        pass
    else:
        raise AssertionError("rx_line/overlay_slot alias mutation was accepted")
    broken = dict(symbols)
    broken["_rx_line"] = broken["_overlay_slot"] = 0x5D00
    try:
        validate(broken)
    except ValueError:
        pass
    else:
        raise AssertionError("CHANS/rx_line overlap mutation was accepted")
    broken = dict(symbols)
    del broken["_away_message"]
    try:
        validate(broken)
    except ValueError:
        pass
    else:
        raise AssertionError("missing symbol was accepted")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("map", nargs="?")
    parser.add_argument("--platform", choices=("classic", "classic48", "classic128", "next", "spectranext"), default="classic")
    parser.add_argument("--bss-guard", type=lambda value: int(value, 0), default=96)
    parser.add_argument("--bss-warn", type=lambda value: int(value, 0), default=128)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        print("Memory layout checker self-test OK")
        return
    if not args.map:
        parser.error("map is required unless --self-test is used")

    try:
        result = validate(read_symbols(args.map), args.bss_guard, args.bss_warn,
                          platform=args.platform)
    except (OSError, ValueError) as error:
        raise SystemExit(f"[FATAL] Memory layout: {error}") from error

    level = "WARN" if result["warn"] else "OK"
    print(f"[{level}] Memory layout: BSS 0x{result['bss_end']:04X}, "
          f"{result['gap']}B to ring; ring ends 0x{result['ring_end']:04X}; "
          f"ignore ends 0x{result['ignore_end']:04X}; "
          f"stack 0x{result['stack_low']:04X}-0x{result['stack_top'] - 1:04X}; "
          f"fixed data ends 0x{result['fixed_end']:04X}; "
          f"Printer/CHANS end 0x{result['printer_end']:04X}/0x{result['chans_end']:04X}")


if __name__ == "__main__":
    main()
