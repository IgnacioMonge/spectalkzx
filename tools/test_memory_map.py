#!/usr/bin/env python3
"""The ASM and C memory maps agree and keep their layout invariants."""

import os
import re
import sys

import bpe_build as bpe

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INC = os.path.join(ROOT, "include", "memory_map.inc")
H = os.path.join(ROOT, "include", "memory_map.h")
CONTRACT = os.path.join(ROOT, "include", "spectalk_contract.h")


def number(text):
    text = text.strip()
    if text.startswith("$"):
        return int(text[1:], 16)
    return int(text, 0)


def parse(path, pattern):
    with open(path, encoding="utf-8") as f:
        return {
            m.group(1): number(m.group(2)) for m in re.finditer(pattern, f.read(), re.M)
        }


def asm_map():
    return parse(
        INC, r"^\s*defc\s+(MM_\w+)\s*=\s*(\$[0-9A-Fa-f]+|0x[0-9A-Fa-f]+|\d+)\b"
    )


def c_map():
    return parse(H, r"^\s*#define\s+(MM_\w+)\s+(0x[0-9A-Fa-f]+|\d+)\b")


def test_inc_and_h_agree():
    inc, h = asm_map(), c_map()
    assert inc, "no MM_ names in memory_map.inc"
    assert inc == h, sorted(set(inc.items()) ^ set(h.items()))


def test_relations():
    m = asm_map()
    packet, frames = bpe.EARTH_PACKET_SIZE_TARGET, bpe.EARTH_FRAME_COUNT
    assert m["MM_DMC_INBOX_HI"] * 256 + m["MM_INBOX_SIZE"] <= m["MM_DMC_SIG_ADDR"]
    assert m["MM_DMC_SIG_ADDR"] + 4 <= m["MM_DMC_RESERVED"] <= m["MM_DMC_NMI_BANK"]
    # Classic ROM system variables reused as RAM: none of the bytes the IM1 ISR
    # (KSTATE..REPPER, FLAGS, MODE, FLAGS2, FRAMES) or esx_detect's ROM error
    # path (ERR_NR, ERR_SP, X_PTR, STKBOT, STKEND, MEM, CH_ADD) reads or writes.
    rom_owned = set(range(0x5C00, 0x5C0B)) | {0x5C3A, 0x5C3B, 0x5C3D, 0x5C3E, 0x5C41}
    rom_owned |= set(range(0x5C5D, 0x5C61)) | set(range(0x5C63, 0x5C67))
    rom_owned |= {0x5C68, 0x5C69, 0x5C6A, 0x5C78, 0x5C79, 0x5C7A}
    blocks = [range(m[f"MM_SYSVAR_{k}"], m[f"MM_SYSVAR_{k}"] + m[f"MM_SYSVAR_{k}_SIZE"]) for k in "AB"]
    for block in blocks:
        assert block.start >= 0x5C00 and block.stop <= 0x5CB0 and not rom_owned & set(block)
    assert blocks[0].stop <= blocks[1].start

    # Message catalog: bank 14's tail, above its overlay slots, below the signature;
    # cat_fetch adds a whole page to the DAT offset.
    assert m["MM_DMC_PORT_CAT"] == m["MM_DMC_PORT_OVL_B"]
    assert m["MM_DMC_WINDOW_HI"] * 256 + 3 * 2048 <= m["MM_DMC_CAT_HI"] * 256
    assert m["MM_DMC_CAT_HI"] * 256 + m["MM_DMC_CAT_SIZE"] <= m["MM_DMC_SIG_ADDR"]
    assert m["MM_DMC_CAT_DAT"] & 0xFF == 0 and m["MM_DMC_CAT_SIZE"] % 3 == 0
    # Command tables: bank 13 (the odd Earth bank) above its 12 packets; the
    # build (tools/cmd_table.py) keeps the copied DAT range below the signature.
    assert m["MM_DMC_PORT_CMD"] == m["MM_DMC_PORT_EARTH"] + 1
    assert m["MM_DMC_EARTH_HI"] * 256 + frames // 2 * packet <= m["MM_DMC_CMD_HI"] * 256
    assert (
        m["MM_128_INBOX_HI"] * 256 + m["MM_INBOX_SIZE"]
        <= m["MM_128_SLOT_HI"] * 256 + 2048
    )
    assert m["MM_128_EARTH_HI"] * 256 + frames * packet == 0x10000
    # divMMC: packet n in bank 8 + (n & 1); 12 packets per bank below the signature.
    assert (
        m["MM_DMC_EARTH_HI"] * 256 + frames // 2 * packet <= m["MM_DMC_SIG_ADDR"]
    )
    assert m["MM_DMC_PORT_EARTH"] & 0x0F not in {
        m[name] & 0x0F
        for name in (
            "MM_DMC_PORT_ESX",
            "MM_DMC_PORT_OVL_A",
            "MM_DMC_PORT_OVL_B",
            "MM_DMC_PORT_DATA",
        )
    }
    # Entering the esxDOS NMI copies main RAM $4000..$FFFF into divMMC banks 5-10
    # (work/bank137-20261115/verification.md): core/mutable caches must stay in 11-15,
    # while 128 KiB boards put NMI-degradable wire frames (5-9) and SPCTLK11 (10) in 5-10.
    for name in ("MM_DMC_PORT_OVL_A", "MM_DMC_PORT_OVL_B", "MM_DMC_PORT_DATA", "MM_DMC_PORT_EARTH"):
        last = m[name] & 0x0F if name != "MM_DMC_PORT_EARTH" else (m[name] & 0x0F) + 1
        assert 11 <= m[name] & 0x0F and last <= 15, (name, hex(m[name]))
    assert (m["MM_DMC_PORT_WIRE_STD"] & 0x0F) == 5
    assert (m["MM_DMC_PORT_WIRE_STD"] & 0x0F) + 5 == (m["MM_DMC_PORT_OVL11"] & 0x0F) == 10
    assert (m["MM_DMC_PORT_OVL11"] & 0x0F) < (m["MM_DMC_PORT_OVL_A"] & 0x0F)
    assert 0x3000 + 2048 <= m["MM_DMC_SIG_ADDR"]
    assert m["MM_DMC_PORT_EARTH"] & 1 == 0, "Earth packet n uses bank EARTH + (n & 1)"
    assert m["MM_RING_BASE"] + m["MM_RING_SIZE"] <= m["MM_IGNORE_BASE"]
    # The ASM ring wrap (res 3,h / and 0x07) assumes 2048 bytes, as does C.
    assert m["MM_RING_SIZE"] == 2048
    with open(CONTRACT, encoding="utf-8") as f:
        ring = re.search(r"^#define RING_BUFFER_SIZE (\d+)$", f.read(), re.M)
    assert ring and int(ring.group(1)) == m["MM_RING_SIZE"]
    assert m["MM_SPXN_PAGE_B"] < m["MM_SPXN_INBOX_BUF"]
    assert (
        m["MM_SPXN_INBOX_BUF"] + m["MM_INBOX_SIZE"]
        <= m["MM_SPXN_PAGE_B"] + m["MM_SPXN_PAGE_SIZE"]
    )
    # Server log: same geometry, picked by inbox_sel without branches.
    sel, size = m["MM_SRVLOG_SEL"], m["MM_INBOX_SIZE"]
    assert m["MM_128_SRVLOG_HI"] == m["MM_128_INBOX_HI"] | sel
    assert m["MM_128_INBOX_HI"] * 256 + size <= m["MM_128_SRVLOG_HI"] * 256
    assert m["MM_128_SRVLOG_HI"] * 256 + size <= m["MM_128_SLOT_HI"] * 256 + 2048
    assert m["MM_DMC_PORT_SRVLOG"] == m["MM_DMC_PORT_DATA"] ^ sel
    assert 11 <= m["MM_DMC_PORT_SRVLOG"] & 0x0F <= 15 and m["MM_DMC_PORT_SRVLOG"] not in (
        m["MM_DMC_PORT_DATA"], m["MM_DMC_PORT_EARTH"], m["MM_DMC_PORT_EARTH"] + 1)
    assert m["MM_DMC_WINDOW_HI"] * 256 + 3 * 2048 <= m["MM_DMC_INBOX_HI"] * 256
    assert m["MM_NEXT_SRVLOG_HI"] == 0x20 | sel * 2
    assert 0x2000 + size <= m["MM_NEXT_SRVLOG_HI"] * 256 and m["MM_NEXT_SRVLOG_HI"] * 256 + size <= 0x4000
    assert m["MM_SPXN_SRVLOG_BUF"] == m["MM_SPXN_PAGE_B"]
    assert m["MM_SPXN_SRVLOG_BUF"] + size <= m["MM_SPXN_PAGE_B"] + m["MM_SPXN_PAGE_SIZE"]
    # Catalog and command-table copy: the same page, after the rows, in whole
    # 512-byte chunks, from the DAT offset the Classic bank copy starts at.
    copy = m["MM_SPXN_CAT_HI"] * 256 + m["MM_SPXN_CAT_DAT"]
    assert m["MM_SPXN_SRVLOG_BUF"] + size <= copy
    assert copy + m["MM_SPXN_CAT_SIZE"] <= m["MM_SPXN_PAGE_B"] + m["MM_SPXN_PAGE_SIZE"]
    assert m["MM_SPXN_CAT_SIZE"] % 512 == 0 and m["MM_SPXN_CAT_DAT"] == m["MM_DMC_CAT_DAT"]


def test_next_pages():
    """The ASM page names match the banks the NEX packer places."""
    import gen_next_nex as nex
    import next_banner as banner
    import next_earth as earth

    m = asm_map()
    assert m["MM_NEXT_OVL_PAGE"] == nex.OVERLAY_FIRST_BANK * 2
    assert m["MM_NEXT_OVL_PAGE_HI"] == nex.EXTRA_OVERLAY_BANK * 2
    assert m["MM_NEXT_DAT_PAGE"] == nex.DAT_FIRST_BANK * 2
    assert m["MM_NEXT_EARTH_PAGE"] == earth.FIRST_BANK * 2
    assert m["MM_NEXT_EARTH_TABLE_PAGE"] == earth.DELTA_TABLE_PAGE
    assert m["MM_NEXT_WIRE_PAGE"] == earth.WIRE_PAGE
    assert m["MM_NEXT_WIRE_TABLE"] == earth.WIRE_TABLE_OFFSET
    assert m["MM_NEXT_WIRE_BUFFER"] == earth.WIRE_BUFFER
    assert m["MM_NEXT_EARTH_PAGE"] < m["MM_NEXT_WIRE_PAGE"] < m["MM_NEXT_EARTH_BUFFER_PAGE"]
    assert m["MM_NEXT_WIRE_BUFFER"] == 0x4000 + earth.FRAME_SIZE
    assert m["MM_NEXT_WIRE_BUFFER"] + earth.WIRE_SIZE <= 0x6000
    assert m["MM_NEXT_EARTH_BUFFER_PAGE"] == earth.FRAME_BUFFER_PAGE
    assert m["MM_NEXT_STARFIELD_BANK"] == earth.STARFIELD_BANK
    assert m["MM_NEXT_BANNER_BANK"] == banner.FIRST_BANK
    # Overlays 16..23, DAT 24..27, Earth 28..59, banner 60..69, buffer, starfield,
    # SPCTLK9/10, Inbox.
    assert m["MM_NEXT_OVL_PAGE"] + 8 <= m["MM_NEXT_DAT_PAGE"]
    assert m["MM_NEXT_DAT_PAGE"] + 4 <= m["MM_NEXT_EARTH_PAGE"]
    assert m["MM_NEXT_EARTH_PAGE"] + 32 <= m["MM_NEXT_BANNER_BANK"] * 2
    assert m["MM_NEXT_BANNER_BANK"] * 2 + banner.BANK_COUNT * 2 <= m["MM_NEXT_EARTH_BUFFER_PAGE"]
    assert m["MM_NEXT_EARTH_BUFFER_PAGE"] < m["MM_NEXT_STARFIELD_BANK"] * 2
    assert m["MM_NEXT_STARFIELD_BANK"] * 2 + 6 <= m["MM_NEXT_OVL_PAGE_HI"]
    assert m["MM_NEXT_OVL_PAGE_HI"] + 2 <= m["MM_NEXT_INBOX_PAGE"]


def main():
    for test in (test_inc_and_h_agree, test_relations, test_next_pages):
        test()
    print("[OK] memory map: ASM/C names, layout relations and NEX pages agree")


if __name__ == "__main__":
    sys.exit(main())
