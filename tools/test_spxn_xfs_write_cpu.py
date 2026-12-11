#!/usr/bin/env python3
"""Spectranext replace-write transaction against a scripted cartridge ROM.

HOSTPYTHON tools/test_spxn_xfs_write_cpu.py BUILD            checks one build
HOSTPYTHON tools/test_spxn_xfs_write_cpu.py BASE CANDIDATE   also compares them

Runs SPCTLK4's linked esx_replace_write() (overlay/xfs_write_ovl.asm) with the
real driver code behind it, wherever the build links it: resident or in the
overlay. Only the cartridge ROM entries are scripted. Every ROM call is
recorded with its registers and the bytes its pointers address, so two builds
that place the driver members differently must produce the same record.

esx_funlink runs the same way from SPCTLK8, its other caller.

The folder needs SpecTalkZX.map, SPCTLK4.map, SPCTLK8.map, SpecTalkZX.tap,
SPECTALK.OVL and SPECTALK.DAT. No pointer handed to the ROM may address the
overlay page. The scripted ROM does not model paging: that the ROM returns into
overlay code with Page B intact is a hardware check.
"""

import argparse
from pathlib import Path

import z80

from test_audit_fixes_cpu import load, string
from test_autologin_cpu import overlay_entry, target_kind
from gen_overlay_defs import parse_map

SP = 0xFF50
PATHS = 0x5800          # test paths, in the harness's unused screen attributes
DATA = 0x5A00           # bytes to write
COUNT = 37
ROM = {
    0x3EAE: "OPENDIR", 0x3EB1: "OPEN", 0x3EB4: "UNLINK", 0x3EB7: "MKDIR",
    0x3EC6: "CHMOD", 0x3EC9: "READ", 0x3ECC: "WRITE", 0x3ECF: "LSEEK",
    0x3ED2: "VCLOSE", 0x3ED8: "READDIR", 0x3EDB: "CLOSEDIR", 0x3EE1: "GETCWD",
    0x3EE4: "RENAME", 0x3EE7: "SETMOUNTPOINT",
}
HLCALL = {"READDIR", "CLOSEDIR", "VCLOSE", "GETCWD", "SETMOUNTPOINT", "READ", "LSEEK"}
PATH_IN_HL = {"OPENDIR", "OPEN", "UNLINK", "MKDIR", "CHMOD"}
EOF, ENOENT = 0x21, 0x02

# name, path, directory listing, {ROM entry: (0-based call to fail, error)},
# bytes the ROM accepts per write (None: all of them)
SCENARIOS = (
    ("existing file", "/CFG/SPECTALK.CFG", ("BOOK1.TXT", "SPECTALK.CFG"), {}, None),
    ("new file", "/CFG/SPECTALK.CFG", ("BOOK1.TXT",), {}, None),
    ("new file in an empty directory", "/CFG/SPECTALK.CFG", (), {}, None),
    ("new file, commit refused", "/CFG/SPECTALK.CFG", (), {"CHMOD": (0, 5)}, None),
    ("new file, short write", "/CFG/SPECTALK.CFG", (), {}, 20),
    ("existing file, short write", "/CFG/SPECTALK.CFG", ("SPECTALK.CFG",), {}, 20),
    ("existing file, write error", "/CFG/SPECTALK.CFG", ("SPECTALK.CFG",), {"WRITE": (0, 5)}, None),
    ("new file, close error", "/CFG/SPECTALK.CFG", (), {"VCLOSE": (0, 5)}, None),
    ("parent directory missing", "/CFG/SPECTALK.CFG", (), {"OPENDIR": (1, ENOENT)}, None),
    ("directory read error", "/CFG/SPECTALK.CFG", ("A",), {"READDIR": (1, 5)}, None),
    ("scan directory will not close", "/CFG/SPECTALK.CFG", ("SPECTALK.CFG",), {"CLOSEDIR": (1, 5)}, None),
    ("target open refused", "/CFG/SPECTALK.CFG", ("SPECTALK.CFG",), {"OPEN": (0, 13)}, None),
    ("create refused", "/CFG/SPECTALK.CFG", (), {"OPEN": (0, ENOENT)}, None),
    ("existing file, commit refused", "/CFG/SPECTALK.CFG", ("SPECTALK.CFG",), {"CHMOD": (0, 5)}, None),
    ("existing file, rename refused", "/CFG/SPECTALK.CFG", ("SPECTALK.CFG",), {"RENAME": (0, 5)}, None),
    ("existing file, verification read error", "/CFG/SPECTALK.CFG", ("SPECTALK.CFG",), {"READ": (0, 5)}, None),
    ("existing file, target read uncertain after promotion", "/CFG/SPECTALK.CFG", ("SPECTALK.CFG",), {"READ": (2, 5)}, None),
    ("existing file, target close uncertain after promotion", "/CFG/SPECTALK.CFG", ("SPECTALK.CFG",), {"VCLOSE": (2, 5)}, None),
    ("old flash layer shadows promoted file", "/CFG/SPECTALK.CFG", ("SPECTALK.CFG",), {"SHADOW": (0, 0)}, None),
    ("verification accepts positive short reads", "/CFG/SPECTALK.CFG", ("SPECTALK.CFG",), {"SHORT_READ": (0, 0)}, None),
    ("root child", "/BOOK.TXT", ("BOOK.TXT",), {}, None),
    ("new root child", "/BOOK.TXT", (), {}, None),
    ("bare name", "BOOK.TXT", ("X", "BOOK.TXT"), {}, None),
    ("new bare name", "BOOK.TXT", (), {}, None),
    ("bare name, no current directory", "BOOK.TXT", (), {"GETCWD": (0, 5)}, None),
    ("name longer than a listing row", "/CFG/A-LONG-BOOKMARK-NAME.TXT",
     ("A-LONG-BOOKMARK-NAME.TX", "A-LONG-BOOKMARK-NAME.TXT"), {}, None),
    ("path of 255 bytes", "/" + "D" * 250 + "/F.T", (), {}, None),
    ("path of 256 bytes", "/" + "D" * 251 + "/F.T", (), {}, None),
)


def cstring(memory, address, limit=300):
    end = address
    while memory[end] and end - address < limit:
        end += 1
    return bytes(memory[address:end]).decode("latin-1")


class Cartridge:
    """Scripted ROM: answers each entry and records what it was given."""

    def __init__(self, symbols, listing, faults, accept, path):
        self.symbols, self.listing, self.faults, self.accept = symbols, list(listing), faults, accept
        self.calls, self.seen, self.next_fd = [], {}, 4
        self.resident = range(symbols["__crt_org_code"], symbols["__BSS_END_tail"])
        self.files = {path: bytearray(b"original file bytes")} if path.rsplit("/", 1)[-1] in listing else {}
        self.descriptors = {}
        self.shadow, self.hidden = "SHADOW" in faults, {}

    def pointer(self, memory, value, name):
        assert not 0x2000 <= value < 0x3000, f"{name}: ROM pointer ${value:04X} is in the overlay page"
        return cstring(memory, value)

    def register(self, memory, value):
        # A resident address moves between builds; what it addresses does not.
        return ("resident", bytes(memory[value:value + 8]).hex()) if value in self.resident else value

    def __call__(self, machine):
        memory, name = machine.memory, ROM[machine.pc]
        index = self.seen.get(name, 0)
        self.seen[name] = index + 1
        record = {"rom": name, "a": machine.a}
        if name in PATH_IN_HL:
            record["path"] = self.pointer(memory, machine.hl, name)
        if name in ("OPEN", "CHMOD"):
            record["de"] = machine.de
        if name == "OPEN":
            record["bc"] = machine.bc
        if name == "WRITE":
            assert not 0x2000 <= machine.hl < 0x3000, "WRITE buffer is in the overlay page"
            record["data"] = bytes(memory[machine.hl:machine.hl + machine.bc]).hex()
        if name in ("READDIR", "GETCWD"):
            assert not 0x2000 <= machine.de < 0x3000, f"{name} buffer is in the overlay page"
            record["buffer"] = machine.de
        if name == "RENAME":
            record["source"] = self.pointer(memory, machine.hl, name)
            record["destination"] = self.pointer(memory, machine.de, name)
        # CHMOD's DE is the commit flag word, not an address.
        de = machine.de if name == "CHMOD" else self.register(memory, machine.de)
        raw = [machine.a, self.register(memory, machine.bc), de]
        if name not in HLCALL:
            raw.append(self.register(memory, machine.hl))
        record["raw"] = raw

        fault = self.faults.get(name)
        carry, a = 0, 0
        if fault and fault[0] == index:
            carry, a = 1, fault[1]
        elif name == "OPEN" and machine.de == 1 and record["path"] not in self.files:
            carry, a = 1, ENOENT
        elif name in ("OPENDIR", "OPEN"):
            a, self.next_fd = self.next_fd, self.next_fd + 1
            if name == "OPEN":
                path = record["path"]
                if machine.de != 1:
                    self.files[path] = bytearray()
                self.descriptors[a] = [path, 0]
        elif name == "READDIR":
            if self.listing:
                entry = self.listing.pop(0).encode() + b"\0"
                machine.set_memory_block(machine.de, entry)
            else:
                carry, a = 1, EOF
        elif name == "GETCWD":
            machine.set_memory_block(machine.de, b"/HOME\0")
        elif name == "WRITE":
            path, pos = self.descriptors[machine.a]
            count = machine.bc if self.accept is None else min(machine.bc, self.accept)
            self.files[path][pos:pos + count] = memory[machine.hl:machine.hl + count]
            self.descriptors[machine.a][1] += count
            machine.bc = count
        elif name == "READ":
            path, pos = self.descriptors[machine.a]
            count = min(machine.bc, 7) if "SHORT_READ" in self.faults else machine.bc
            data = self.files[path][pos:pos + count]
            machine.set_memory_block(machine.de, data)
            self.descriptors[machine.a][1] += len(data)
            machine.bc = len(data)
        elif name == "LSEEK":
            path, pos = self.descriptors[machine.a]
            pos = len(self.files[path]) if machine.bc == 2 else machine.hl
            self.descriptors[machine.a][1] = pos
            machine.hl, machine.de = pos, 0
        elif name == "UNLINK":
            path = record["path"]
            if path in self.hidden:
                self.files[path] = self.hidden.pop(path)
            else:
                self.files.pop(path, None)
        elif name == "RENAME":
            source, dest = record["source"], record["destination"]
            if source in self.files:
                if self.shadow and dest in self.files:
                    self.hidden[dest] = self.files.pop(source)
                else:
                    self.files[dest] = self.files.pop(source)
            else:
                carry, a = 1, ENOENT
        record["answer"] = (carry, a)
        self.calls.append(record)
        machine.a, machine.f = a, carry
        machine.pc = memory[machine.sp] | memory[machine.sp + 1] << 8
        machine.sp += 2


def run(symbols, base, entry, name, path, listing, faults, accept, active=None):
    memory = bytearray(base)
    string(memory, PATHS, path)
    memory[DATA:DATA + COUNT] = bytes(range(0x41, 0x41 + COUNT))
    state = symbols["_esx_handle"]
    memory[state:state + 20] = bytes(20)
    if active:                                  # a file or directory left open
        memory[state + 11], memory[state + 12], memory[state + 13] = active
        memory[state] = active[0] + 1
    memory[symbols["_esx_buf"]:symbols["_esx_buf"] + 2] = DATA.to_bytes(2, "little")
    memory[symbols["_esx_count"]:symbols["_esx_count"] + 2] = COUNT.to_bytes(2, "little")
    memory[symbols["_spxn_rom_held"]] = 1       # as inside an overlay: cartridge mapped
    scratch = symbols["_spxn_xfs_dir_scratch"]
    live = bytes((n * 7 + 3) & 0xFF for n in range(128))
    memory[scratch:scratch + 128] = live        # _line_buffer shares the directory scratch
    memory[SP:SP + 2] = b"\0\0"

    cartridge = Cartridge(symbols, listing, faults, accept, path)
    machine = z80.Z80Machine()
    machine.set_memory_block(0, memory)
    for address in ROM:
        machine.set_breakpoint(address)
    machine.set_breakpoint(0)
    machine.set_output_callback(lambda port, value: None)
    machine.set_input_callback(lambda port: 0xFF)
    machine.pc, machine.sp, machine.ix, machine.iy, machine.hl = entry, SP, 0x1234, 0x5678, PATHS
    machine.iff1 = machine.iff2 = 0
    spent = 0
    while machine.pc != 0:
        if machine.pc in ROM:
            cartridge(machine)
            continue
        machine.ticks_to_stop = 64
        machine.run()
        spent += 64
        assert spent < 4_000_000, f"{name}: did not return"
    after = machine.memory
    assert machine.sp == SP + 2 and machine.ix == 0x1234 and machine.iy == 0x5678, f"{name}: ABI"
    assert bytes(after[scratch:scratch + 128]) == live, f"{name}: input line not restored"
    assert bytes(after[DATA:DATA + COUNT]) == bytes(memory[DATA:DATA + COUNT]), f"{name}: data changed"
    return {"result": machine.l, "calls": cartridge.calls,
            "files": {name: bytes(data).hex() for name, data in cartridge.files.items()},
            "state": bytes(after[state:state + 7]).hex() + bytes(after[state + 11:state + 14]).hex()}


def check(name, outcome, listing, faults, accept, path):
    """Outcomes the transaction promises, whatever the build."""
    roms = [call["rom"] for call in outcome["calls"]]
    leaf = path.rsplit("/", 1)[-1]
    if len(path) > 30:
        assert outcome["result"] == 0 and "OPEN" not in roms and "WRITE" not in roms, name
        return
    exists = leaf in listing and not ({"OPENDIR", "READDIR", "GETCWD"} & set(faults))
    clean = not (set(faults) - {"SHADOW", "SHORT_READ"}) and accept is None
    assert outcome["result"] == (1 if clean else 0), (name, outcome["result"])
    opens = [call for call in outcome["calls"] if call["rom"] == "OPEN"]
    assert all(call["path"] != path or call["de"] == 1 for call in opens), f"{name}: target truncated"
    if opens:
        assert opens[0]["de"] == 0x0302, (name, hex(opens[0]["de"]))
        assert opens[0]["path"].endswith(".NEW"), (name, opens[0])
    target_unlinks = [call for call in outcome["calls"] if call["rom"] == "UNLINK" and call["path"] == path]
    assert len(target_unlinks) == int("SHADOW" in faults), name
    if clean:
        assert roms.index("WRITE") < roms.index("CHMOD") < roms.index("READ") < roms.index("RENAME"), name
        assert outcome["files"][path] == bytes(range(0x41, 0x41 + COUNT)).hex(), name
    elif exists:
        # A failed verification after successful RENAME can leave durable NEW
        # published, as the driver's atomic API documents. Never peel on I/O.
        promoted = any(call["rom"] == "RENAME" and call["answer"][0] == 0 for call in outcome["calls"])
        expected = bytes(range(0x41, 0x41 + COUNT)) if promoted else b"original file bytes"
        assert outcome["files"][path] == expected.hex(), name
    if opens and "WRITE" in roms and not exists and not clean:
        assert "UNLINK" in roms, f"{name}: a failed new file is removed"
    for call in outcome["calls"]:
        if call["rom"] == "WRITE":
            assert call["data"] == bytes(range(0x41, 0x41 + COUNT)).hex(), name


def transcript(folder):
    symbols, memory = load(folder)
    assert target_kind(symbols) == "spectranext", "Spectranext build required"
    overlay_entry(memory, folder, symbols, 3, 0)
    entry = parse_map(folder / "SPCTLK4.map")["_esx_replace_write"]
    assert 0x2000 <= entry < 0x3000
    outcomes = {}
    for name, path, listing, faults, accept in SCENARIOS:
        outcome = run(symbols, memory, entry, name, path, listing, faults, accept)
        check(name, outcome, listing, faults, accept, path)
        outcomes[name] = outcome
    return outcomes


# name, {ROM entry: (call to fail, error)}, (fd, kind, mode) left open before
DELETES = (
    ("delete", {}, None),
    ("delete refused", {"UNLINK": (0, 13)}, None),
    ("delete, mount primer refused", {"OPENDIR": (0, ENOENT)}, None),
    ("delete with a file open", {}, (9, 1, 1)),
    ("delete with a directory open", {}, (9, 2, 0)),
    ("delete, open file will not close", {"VCLOSE": (0, 5)}, (9, 1, 2)),
    ("delete with a kept descriptor bound", {}, (9, 3, 1)),
)


def deletes(folder):
    """esx_funlink as SPCTLK8 links it, or the resident entry of an older build."""
    symbols, memory = load(folder)
    overlay_entry(memory, folder, symbols, 7, 0)
    entry = symbols.get("_esx_funlink") or parse_map(folder / "SPCTLK8.map")["_esx_funlink"]
    outcomes = {}
    for name, faults, active in DELETES:
        outcome = run(symbols, memory, entry, name, "/CFG/BOOK3.TXT", (), faults, None, active)
        roms = [call["rom"] for call in outcome["calls"]]
        if active and active[1] != 3:
            assert roms[0] == ("CLOSEDIR" if active[1] == 2 else "VCLOSE"), (name, roms)
        if faults.get("VCLOSE"):
            assert "UNLINK" not in roms, f"{name}: no delete behind a file that stays open"
        else:
            assert roms[-1] == "UNLINK" and outcome["calls"][-1]["path"] == "/CFG/BOOK3.TXT", (name, roms)
        outcomes[name] = outcome
    return outcomes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("candidate", type=Path, nargs="?")
    args = parser.parse_args()
    base = transcript(args.folder)
    base.update(deletes(args.folder))
    calls = sum(len(outcome["calls"]) for outcome in base.values())
    if args.candidate is None:
        print(f"Spectranext replace-write: {len(base)} scripted ROM scenarios, {calls} ROM calls, "
              "no overlay-page pointer, promised outcomes PASS")
        return
    candidate = transcript(args.candidate)
    candidate.update(deletes(args.candidate))
    for name in base:
        assert base[name] == candidate[name], f"{name}: ROM transcript differs between the builds"
    print(f"Spectranext replace-write: {len(base)} scenarios, {calls} ROM calls with registers, "
          "paths, written bytes, results and adapter state identical in both builds PASS")


if __name__ == "__main__":
    main()
