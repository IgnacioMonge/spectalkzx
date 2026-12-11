"""Build the minimum-divMMC virtual DAT map, excluding the wire animation."""

from pathlib import Path
import re


def _constants():
    source = (Path(__file__).resolve().parents[1] / "include/memory_map.inc").read_text()
    return {name: int(value[1:], 16) if value.startswith("$") else int(value)
            for name, value in re.findall(r"defc\s+(MM_\w+)\s*=\s*(\$[0-9a-fA-F]+|\d+)", source)}


def _subtract(start, end, occupied):
    cursor = start
    for left, right in sorted(occupied):
        if cursor < min(left, end):
            yield cursor, min(left, end)
        cursor = max(cursor, right)
    if cursor < end:
        yield cursor, end


def partial_layout(dat_size, wire_start, wire_end, cmd_base, cmd_chunks):
    """Return sorted (logical start, end, physical address, E3 value) rows."""
    mm = _constants()
    signature = mm["MM_DMC_SIG_ADDR"]
    cat_start = mm["MM_DMC_CAT_DAT"]
    cat_end = cat_start + mm["MM_DMC_CAT_SIZE"]
    cmd_start = cmd_base & 0xFF00
    cmd_size = cmd_chunks * (mm["MM_DMC_CAT_SIZE"] // 3)
    cmd_end = cmd_start + cmd_size
    if not (0 < wire_start < wire_end <= dat_size < 65536
            and cat_end <= wire_start and cmd_start >= cat_start
            and cmd_end <= wire_start and cmd_size > 0
            and (mm["MM_DMC_CMD_HI"] << 8) + cmd_size <= signature):
        raise ValueError("unsupported DAT/catalog/command boundaries")
    rows = [(cat_start, cat_end, mm["MM_DMC_CAT_HI"] << 8, mm["MM_DMC_PORT_CAT"])]
    for start, end in _subtract(cmd_start, cmd_end, [(cat_start, cat_end)]):
        rows.append((start, end, (mm["MM_DMC_CMD_HI"] << 8) + start - cmd_start,
                     mm["MM_DMC_PORT_CMD"]))
    occupied = [(start, end) for start, end, _, _ in rows]
    low, tail = mm["MM_DMC_WINDOW_HI"] << 8, mm["MM_DMC_INBOX_HI"] << 8
    # Keep overlay slots, both logs, catalog, command pages and NMI state intact.
    free = [
        (mm["MM_DMC_PORT_EARTH"], low, tail),
        (mm["MM_DMC_PORT_EARTH"] + 1, low, tail),
        (mm["MM_DMC_PORT_EARTH"], tail, signature),
        (mm["MM_DMC_PORT_OVL_A"], (mm["MM_DMC_INBOX_HI"] << 8) + mm["MM_INBOX_SIZE"], signature),
        (mm["MM_DMC_PORT_DATA"], (mm["MM_DMC_INBOX_HI"] << 8) + mm["MM_INBOX_SIZE"], signature),
        (mm["MM_DMC_PORT_CMD"], (mm["MM_DMC_CMD_HI"] << 8) + cmd_size, signature),
        (mm["MM_DMC_PORT_CAT"], (mm["MM_DMC_CAT_HI"] << 8) + mm["MM_DMC_CAT_SIZE"], signature),
    ]
    slot = 0
    for logical_start, logical_end in ((0, wire_start), (wire_end, dat_size)):
        for start, end in _subtract(logical_start, logical_end, occupied):
            while start < end:
                while slot < len(free) and free[slot][1] == free[slot][2]:
                    slot += 1
                if slot == len(free):
                    raise ValueError("non-wire DAT exceeds protected divMMC capacity")
                port, physical, limit = free[slot]
                size = min(end - start, limit - physical)
                rows.append((start, start + size, physical, port))
                free[slot] = port, physical + size, limit
                start += size
    return sorted(rows)


def write_partial_plan(build_dir, dat_size, wire_start, wire_end, cmd_base, cmd_chunks):
    """Emit one resident map include; unsupported future layouts disable this cache."""
    try:
        rows = partial_layout(dat_size, wire_start, wire_end, cmd_base, cmd_chunks)
    except ValueError as error:
        rows = []
        print(f"  divMMC partial DAT disabled: {error}")
    definitions = [f"DEFC DMC_PARTIAL_PLAN = {int(bool(rows))}",
             f"DEFC DMC_PARTIAL_COUNT = {len(rows)}",
             f"DEFC DMC_PARTIAL_SIZE = {dat_size}"]
    Path(build_dir, "dmc_partial_defs.inc").write_text("\n".join(definitions) + "\n")
    lines = ['INCLUDE "dmc_partial_defs.inc"', "PUBLIC dmc_partial_map", "dmc_partial_map:"]
    for start, end, physical, port in rows:
        lines += [f"    defw {start},{end},${physical:04X}", f"    defb ${port:02X}"]
    Path(build_dir, "dmc_partial_map.inc").write_text("\n".join(lines) + "\n")
    return rows
