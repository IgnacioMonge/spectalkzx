#!/usr/bin/env python3
"""Command lookup tables in SPECTALK.DAT.

The '!' and '/' names, aliases and actions of src/user_cmds.c (sys_cmd_pool,
irc_cmd_pool, USER_COMMANDS) leave the resident image. bpe_build.py stores
them right after the message catalog as two chains of PAGE-byte pages, and
user_cmd_find() fetches one page at a time into cat_buf
(asm/spectalk_asm/50_main_output.asm: cmd_page_fetch).

A page holds whole records -- name, optional alias (pool encoding: last byte
bit 7, bit 5 of the name's last byte when an alias follows), gate byte, action word --
then 0x00 (go on with the next page) or 0xFF (end of the chain), then zero
padding. The '!' chain comes first, at cmd_dat_base. Recipe actions are
constants; resident handler addresses exist only after the link, so the
build writes zeros and --patch fills them from the linker map.

A 48K copies CMD_DMC_CHUNKS chunks of 488 DAT bytes from cmd_dat_base & $FF00
to divMMC bank 13 at MM_DMC_CMD_HI * 256 (SPCTLK11 entry 4, like the catalog).
Spectranext copies the catalog and the tables to one SRAM page (MM_SPXN_CAT_*).

  cmd_table.py --patch MAP SPECTALK.DAT MANIFEST
"""

import os
import re
import sys

PAGE = 40                   # cat_buf (msg_catalog.CAT_MAX)
NEXT_PAGE, END_CHAIN = 0x00, 0xFF

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _defines(path, names):
    text = open(path, encoding="utf-8", errors="replace").read()
    values = {}
    for name in names:
        m = re.search(r"^#define\s+%s\s+(\S+)" % name, text, re.M)
        if not m:
            raise SystemExit(f"[BPE ABORT] {name} missing from {path}")
        values[name] = int(m.group(1), 0)
    return values


def _array(text, name):
    m = re.search(r"\b%s\[\]\s*=\s*\{(.*?)\};" % name, text, re.S)
    if not m:
        raise SystemExit(f"[BPE ABORT] user_cmds.c: {name}[] not found")
    body = re.sub(r"//[^\n]*", "", m.group(1))
    items, depth, item = [], 0, ""
    for c in body:
        if c == "," and depth == 0:
            items.append(item.strip())
            item = ""
            continue
        depth += (c == "(") - (c == ")")
        item += c
    if item.strip():
        items.append(item.strip())
    return items


def _pool(text, name):
    """Records (encoded name + alias bytes) of a bit-7/bit-5 packed pool."""
    data = bytearray()
    for item in _array(text, name):
        m = re.fullmatch(r"(CA|CE)?\(?'(.)'\)?", item)
        if item == "0":
            data.append(0)
        elif m and m.group(1) == "CA":
            data.append(ord(m.group(2)) | 0x80)
        elif m and m.group(1) == "CE":
            data.append((ord(m.group(2)) & 0x5F) | 0x80)
        elif m:
            data.append(ord(m.group(2)))
        else:
            raise SystemExit(f"[BPE ABORT] {name}: unexpected item {item!r}")
    if data[-1:] != b"\0" or 0 in data[:-1]:
        raise SystemExit(f"[BPE ABORT] {name}: one terminating zero expected")
    records, p = [], 0
    while data[p]:
        start = p
        while not data[p] & 0x80:
            p += 1
        alias = data[p] & 0x20
        p += 1
        if alias:
            while not data[p] & 0x80:
                p += 1
            if data[p] & 0x20:
                raise SystemExit(f"[BPE ABORT] {name}: alias ends with bit 5 set")
            p += 1
        records.append(bytes(data[start:p]))
    return records


def _action(item, overlay, platform):
    """Recipe constant (int) or resident handler symbol (str)."""
    gate = re.fullmatch(r"CMD_GATED\((\w+),\s*(0x[0-9A-Fa-f]+|[0-9]+)\)", item)
    if gate:
        item = gate[1]
    cast = re.fullmatch(r"\(void\s*\(\*\)\s*\(const char \*\)\)\s*(\w+)", item)
    if cast:
        item = cast.group(1)
    if re.fullmatch(r"[A-Za-z_]\w*", item):
        return "_" + item

    def recipe(kind, group, entry):
        return (kind << 8) | (entry << 4) | group

    def value(arg):
        arg = arg.strip()
        return overlay[arg] if arg in overlay else int(arg, 0)

    m = re.fullmatch(r"CMD_SETTING\((.+)\)", item)
    if m:
        group, entry = (2, 1) if platform == "spectranext" else (9, 3)
        return recipe(16 + value(m.group(1)), group, entry)
    m = re.fullmatch(r"CMD_RECIPE\((.+),(.+),(.+)\)", item)
    if m:
        return recipe(*(value(a) for a in m.groups()))
    raise SystemExit(f"[BPE ABORT] USER_COMMANDS: unexpected action {item!r}")


def parse(user_cmds_c, platform="classic"):
    """[('!', records), ('/', records)]; record = (encoded names, action)."""
    text = open(user_cmds_c, encoding="utf-8", errors="replace").read()
    contract = open(os.path.join(ROOT, "include", "spectalk_contract.h"),
                    encoding="utf-8").read()
    overlay = {m[1]: int(m[2]) for m in re.finditer(r"^#define (OVERLAY_\w+)\s+(\d+)", contract, re.M)}
    sys_names, irc_names = _pool(text, "sys_cmd_pool"), _pool(text, "irc_cmd_pool")
    actions = [_action(item, overlay, platform) for item in _array(text, "USER_COMMANDS")]
    count = re.search(r"^#define SYS_CMDS_COUNT (\d+)", text, re.M)
    if not count or int(count[1]) != len(sys_names) or len(actions) != len(sys_names) + len(irc_names):
        raise SystemExit("[BPE ABORT] user_cmds.c: pools, SYS_CMDS_COUNT and USER_COMMANDS disagree")
    for value in actions:
        if isinstance(value, int) and not 0x100 <= value < 0x2000:
            raise SystemExit(f"[BPE ABORT] USER_COMMANDS: recipe {value:#x} outside $0100..$1FFF")
    return [("!", list(zip(sys_names, actions[:len(sys_names)]))),
            ("/", list(zip(irc_names, actions[len(sys_names):])))]


def pack(chains, base, gates=None):
    """(block, chain offsets, [(DAT offset, symbol)]) for a block at base."""
    block, starts, manifest = bytearray(), [], []
    flags = iter(gates) if gates is not None else None
    for _, records in chains:
        starts.append(base + len(block))
        page = bytearray()
        for i, (names, action) in enumerate(records):
            gate = next(flags) if flags is not None else 0
            if not 0 <= gate < 28:
                raise SystemExit("[BPE ABORT] command gate outside its usage table")
            record = len(names) + 3
            if record > PAGE - 1:
                raise SystemExit(f"[BPE ABORT] command record {names!r} exceeds a page")
            if len(page) + record > PAGE - 1:
                block += (page + bytes((NEXT_PAGE,))).ljust(PAGE, b"\0")
                page = bytearray()
            page += names
            page.append(gate)
            if isinstance(action, str):
                manifest.append((base + len(block) + len(page), action))
                page += b"\0\0"
            else:
                page += action.to_bytes(2, "little")
        block += (page + bytes((END_CHAIN,))).ljust(PAGE, b"\0")
    return bytes(block), starts, manifest


def build(user_cmds_c, base, build_dir, platform="classic"):
    """Block for SPECTALK.DAT at base and the defines for spectalk.h."""
    mm = _defines(os.path.join(ROOT, "include", "memory_map.h"),
                  ("MM_DMC_PORT_CMD", "MM_DMC_CMD_HI", "MM_DMC_SIG_ADDR", "MM_DMC_CAT_SIZE"))
    chunk = mm["MM_DMC_CAT_SIZE"] // 3      # SPCTLK11 dmc_fill reads through rx_line
    import msg_catalog
    if msg_catalog.CAT_MAX != PAGE:
        raise SystemExit("[BPE ABORT] command pages must match cat_buf (CAT_MAX)")
    text = open(user_cmds_c, encoding="utf-8").read()
    gates = []
    for item in _array(text, "USER_COMMANDS"):
        gate = re.fullmatch(r"CMD_GATED\(\w+,\s*(0x[0-9A-Fa-f]+|[0-9]+)\)", item)
        gates.append(int(gate[1], 0) if gate else 0)
    block, (sys_dat, irc_dat), manifest = pack(parse(user_cmds_c, platform), base, gates)
    end = base + len(block)
    chunks = -(-(end - (base & 0xFF00)) // chunk)   # from a whole DAT page
    if mm["MM_DMC_CMD_HI"] * 256 + chunks * chunk > mm["MM_DMC_SIG_ADDR"]:
        raise SystemExit(f"[BPE ABORT] command tables end at DAT {end:#x}: bank 13 window overflow")
    if end > 0x4000:
        raise SystemExit("[BPE ABORT] command tables must stay in the first 16 KiB of the DAT (bank 1)")
    with open(os.path.join(build_dir, "cmd_table.tsv"), "w", encoding="ascii", newline="\n") as f:
        for offset, symbol in manifest:
            f.write("%d\t%s\n" % (offset, symbol))
    page_delta = (mm["MM_DMC_CMD_HI"] - (base >> 8)) & 0xFF
    defines = {
        "CMD_SYS_DAT": sys_dat,
        "CMD_IRC_DAT": irc_dat,
        "CMD_DAT_END": end,
        "CMD_PAGE": PAGE,
        "CMD_FETCH_BC": mm["MM_DMC_PORT_CMD"] << 8 | page_delta,
        "CMD_DMC_CHUNKS": chunks,
        "CMD_DMC_CHUNK": chunk,
    }
    return block, defines


def patch_header(content, defines):
    anchor = "void notify(const char *msg, uint8_t attr) __z88dk_callee;"
    lines = "".join("#define %s 0x%04X\n" % item for item in defines.items())
    if content.count(anchor) != 1:
        raise SystemExit("[BPE ABORT] spectalk.h: notify() declaration not found")
    return content.replace(anchor, lines + anchor, 1)


def read_chains(dat, base, gate_bytes=1):
    """Decode both chains of a built DAT: [(prefix, [(name, alias, action)])]."""
    result, offset = [], base
    for prefix in "!/":
        entries = []
        while True:
            page, p = dat[offset:offset + PAGE], 0
            offset += PAGE
            while page[p] not in (NEXT_PAGE, END_CHAIN):
                words = []
                for _ in range(2):
                    word = bytearray()
                    while not page[p] & 0x80:
                        word.append(page[p])
                        p += 1
                    last = page[p]
                    word.append((last & 0x7F) | 0x20)
                    p += 1
                    words.append(bytes(word))
                    if len(words) == 2 or not last & 0x20:
                        break
                p += gate_bytes  # zero only when inspecting an older baseline
                action = int.from_bytes(page[p:p + 2], "little")
                p += 2
                entries.append((words[0], words[1] if len(words) == 2 else b"", action))
            if page[p] == END_CHAIN:
                break
        result.append((prefix, entries))
    return result, offset


def patch(map_path, dat_path, manifest_path):
    symbols = {}
    for line in open(map_path, encoding="utf-8", errors="replace"):
        m = re.match(r"^(\w+)\s+=\s+\$([0-9A-Fa-f]+) ; addr,", line)
        if m:
            symbols.setdefault(m.group(1), int(m.group(2), 16))
    dat = bytearray(open(dat_path, "rb").read())
    count = 0
    for line in open(manifest_path, encoding="ascii"):
        offset, symbol = line.split()
        offset = int(offset)
        if symbol not in symbols:
            raise SystemExit(f"[ERR] cmd_table: {symbol} not in {map_path}")
        address = symbols[symbol]
        if address < 0x5DC0:
            raise SystemExit(f"[ERR] cmd_table: {symbol} at {address:#x} looks like a recipe tag")
        current = int.from_bytes(dat[offset:offset + 2], "little")
        if current not in (0, address):
            raise SystemExit(f"[ERR] cmd_table: DAT {offset:#x} holds {current:#x}, not {symbol}")
        dat[offset:offset + 2] = address.to_bytes(2, "little")
        count += 1
    with open(dat_path, "wb") as f:
        f.write(dat)
    print(f"  cmd_table: {count} resident handlers patched into {os.path.basename(dat_path)}")


if __name__ == "__main__":
    if len(sys.argv) != 5 or sys.argv[1] != "--patch":
        raise SystemExit(__doc__)
    patch(*sys.argv[2:])
