#!/usr/bin/env python3
"""Check the minimum-divMMC non-wire DAT map and linked mode-3 read path."""

import argparse
from pathlib import Path
import re

from dmc_dat_layout import partial_layout
import test_classic_bank_cache_cpu as cache
import test_classic_preload_cpu as preload
from test_classic_divmmc_preload_cpu import Machine


def plan(folder, symbols, dat):
    text = (folder / "wire_earth.inc").read_text()
    start = int(re.search(r"WIRE_DAT_OFFSET\s*=\s*(\d+)", text)[1])
    offsets = re.search(r"wire_patch_offsets:\s*defw\s*([\d, ]+)", text)[1]
    end = int(offsets.split(",")[-1])
    return partial_layout(len(dat), start, end, symbols["_cmd_dat_base"],
                          symbols["_cmd_dat_chunks"]), start, end


def check_layout(rows, wire_start, wire_end, size):
    expected = set(range(wire_start)) | set(range(wire_end, size))
    actual, physical = set(), set()
    for start, end, dest, port in rows:
        logical = set(range(start, end))
        target = {(port, address) for address in range(dest, dest + end - start)}
        assert not actual & logical and not physical & target
        assert 0x2000 <= dest < dest + end - start <= 0x3DE0
        actual |= logical
        physical |= target
    assert actual == expected
    try:
        partial_layout(65000, wire_start, wire_end, 0x066A, 2)
    except ValueError:
        pass
    else:
        raise AssertionError("oversized future DAT must disable this cache")


def check_reads(machine, rows, wire_start, wire_end, dat):
    assert preload.peek(machine, "_dat_ram") == 3
    assert preload.peek(machine, "_dat_len", 2) == len(dat)
    for start, end, dest, port in rows:
        bank = machine.banks["dmc", port & 63]
        assert bank[dest - 0x2000:dest - 0x2000 + end - start] == dat[start:end]
    before = machine.dat_reads
    # Cover every cached byte, plus requests spanning every physical row join.
    requests = [(offset, min(997, end - offset))
                for start, end in ((0, wire_start), (wire_end, len(dat)))
                for offset in range(start, end, 997)]
    for start, end, _, _ in rows:
        for boundary in (start, end):
            if 5 <= boundary < wire_start - 5 or wire_end + 5 <= boundary < len(dat) - 5:
                requests.append((boundary - 5, 10))
    requests += [(len(dat) - 4, 12), (len(dat), 12), (len(dat) + 1, 12), (0, 0)]
    for offset, count in requests:
        got = preload.dat_read(machine, offset, count)
        preload.check_read((offset, count), got, dat[offset:offset + count], count)
        assert preload.peek(machine, "_dat_pos", 2) == offset + len(got[0])
    assert machine.dat_reads == before, "a non-wire DAT read touched SD"
    print("Minimum 128KiB divMMC: every non-wire byte, physical joins, EOF/zero counts read exactly with zero SD PASS")

    for offset, count in ((wire_start, 13), (wire_start - 4, 12), (wire_end - 4, 12)):
        before = machine.dat_reads
        got = preload.dat_read(machine, offset, count)
        preload.check_read((offset, count), got, dat[offset:offset + count], count)
        assert machine.dat_reads == before + 1
        assert preload.peek(machine, "_dat_ram") == 3, "intentional wire miss lost partial cache"
        assert preload.peek(machine, "_dat_pos", 2) == offset + count
    print("Wire requests and gap crossings retry original logical request on SD while retaining mode 3 PASS")

    preload.resident(machine, "_dat_open")
    preload.resident(machine, "_esx_fseek_set", wire_start)
    machine.fail_read = machine.dat_reads + 1
    got = preload.fread(machine, 13)
    preload.check_read("wire SD error", got, b"", 13)
    assert preload.peek(machine, "_dat_pos", 2) == wire_start
    assert preload.peek(machine, "_dat_ram") == 3
    machine.fail_read = None
    machine.files[cache.DAT_HANDLE] = dat[:wire_start + 7]
    got = preload.dat_read(machine, wire_start, 13)
    preload.check_read("wire short SD read", got, dat[wire_start:wire_start + 7], 13)
    assert preload.peek(machine, "_dat_pos", 2) == wire_start + 7
    assert preload.peek(machine, "_dat_ram") == 3
    machine.files[cache.DAT_HANDLE] = dat

    machine.banks["dmc", 14][cache.DMC_SIG - 0x2000] ^= 255
    before = machine.dat_reads
    got = preload.dat_read(machine, 510, 12)  # first piece succeeds; second loses its bank
    preload.check_read("failed second piece", got, dat[510:522], 12)
    assert machine.dat_reads == before + 1
    assert preload.peek(machine, "_dat_ram") == 0
    assert preload.peek(machine, "_dat_len", 2) == 0
    assert preload.peek(machine, "_dat_pos", 2) == 522
    print("Lost signature after a partial copy: complete original SD retry, exact cursor, cache invalidated PASS")


class FaultyPreload(Machine):
    def __init__(self, *args, short=False, eof_error=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.short = short
        self.eof_error = eof_error
        self.failed = False

    def rst8(self):
        m = self.m
        eligible = (not self.failed and m.memory[self.word(m.sp)] == 0x9D
                    and m.a == cache.DAT_HANDLE and m.ix == self.symbols["_ring_buffer"])
        if eligible and self.eof_error:
            eligible = self.at[cache.DAT_HANDLE] == len(self.files[cache.DAT_HANDLE])
        if eligible:
            self.failed = True
            if self.eof_error:
                self.fail_read = self.dat_reads + 1
            elif self.short:
                m.bc -= 1
            else:
                self.banks["dmc", 12][cache.DMC_SIG - 0x2000] ^= 255
        super().rst8()


def check(image, symbols, atlas, dat, folder):
    rows, start, end = plan(folder, symbols, dat)
    check_layout(rows, start, end, len(dat))
    check_reads(Machine(image, symbols, atlas, dat).boot(), rows, start, end, dat)
    for short in (True, False):
        failed = FaultyPreload(image, symbols, atlas, dat, short=short).boot()
        assert failed.failed
        assert preload.peek(failed, "_dat_ram") == 0
        assert preload.peek(failed, "_dat_len", 2) == 0
    eof_error = FaultyPreload(image, symbols, atlas, dat, eof_error=True).boot()
    assert eof_error.failed and preload.peek(eof_error, "_dat_ram") == 0
    for changed in (dat[:-1], dat + b"X"):
        failed = Machine(image, symbols, atlas, changed).boot()
        assert preload.peek(failed, "_dat_ram") == 0
        assert preload.peek(failed, "_dat_len", 2) == 0
    print("Cold short read / failed store / EOF error / truncated or trailing DAT never publishes partial mode PASS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    folder = args.folder
    symbols = {match[1]: int(match[2], 16)
               for line in (folder / "SpecTalkZX.map").read_text().splitlines()
               if (match := re.match(r"^(\w+)\s+=\s+\$([0-9A-Fa-f]+)", line))}
    resident = cache.load_tap(folder / "SpecTalkZX.tap")
    image = bytearray([cache.FILLER]) * 65536
    origin = symbols["__crt_org_code"]
    image[origin:origin + len(resident)] = resident
    check(image, symbols, (folder / "SPECTALK.OVL").read_bytes(),
          (folder / "SPECTALK.DAT").read_bytes(), folder)


if __name__ == "__main__":
    main()
