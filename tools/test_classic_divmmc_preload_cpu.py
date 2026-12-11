#!/usr/bin/env python3
"""Run linked Classic main() through its 48K divMMC probe and startup preload."""

import argparse
from pathlib import Path
import re

import test_classic_bank_cache_cpu as cache
import test_classic_preload_cpu as preload


class Machine(preload.Machine):
    def __init__(self, image, symbols, atlas, dat, bank_count=16,
                 short_id=None, lost_signature=False, aliases=None, blocked_writes=None):
        memory, banks = cache.probe("48K", image, symbols, atlas)
        for bank in range(max(16, bank_count)):
            banks["dmc", bank] = bytearray([0x50 + bank]) * 8192
        super().__init__(memory, banks, "48K", symbols, atlas, dat)
        self.cwd_moved = False
        self.bank_count = bank_count
        self.aliases = aliases or {}
        self.blocked_writes = blocked_writes or {}
        self.mapping_faults = 0
        self.mapping_fault_kind = "unmap"
        self.rom = bytes(self.m.memory[0x2000:0x4000])
        self.dmc_bank, self.dmc_outs = None, []
        self.short_id, self.lost_signature = short_id, lost_signature
        self.payload_offsets = [int.from_bytes(atlas[8 + 4*i:10 + 4*i], "little")
                                for i in range(atlas[5])]
        self.before = self.snapshot()
        self.m.mark_addrs(0x2000, 0x2000, self.m.WRITE_MARK)
        self.m.mark_addr(symbols["dmc_copied"], self.m.READ_MARK)

    def out(self, port, value):
        if port & 255 != 0xE3:
            return super().out(port, value)
        self.dmc_outs.append(value)
        if self.dmc_bank is not None:
            self.banks[self.dmc_bank][:] = self.m.memory[0x2000:0x4000]
        logical = value & 63
        physical = self.aliases.get(logical, logical % self.bank_count) if self.bank_count else 0
        self.dmc_bank = (("dmc", physical)
                         if value & 0x80 and self.bank_count else None)
        self.m.memory[0x2000:0x4000] = (self.banks[self.dmc_bank]
                                      if self.dmc_bank else self.rom)

    def read(self, addr):
        if addr == self.symbols["dmc_copied"] and self.mapping_faults:
            self.mapping_faults -= 1
            self.out(0xE3, 0 if self.mapping_fault_kind == "unmap" else 0x8E)
        return super().read(addr)

    def write(self, addr, value):
        if 0x2000 <= addr < 0x4000 and self.dmc_bank is None:
            return  # unmappable RAM exposes read-only ROM
        if self.dmc_bank is not None and addr in self.blocked_writes.get(self.dmc_bank[1], ()):
            return
        super().write(addr, value)

    def snapshot(self):
        assert self.dmc_bank is None, "returned with divMMC mapped"
        return super().snapshot()

    def rst8(self):
        assert self.dmc_bank is None, "esxDOS called with divMMC mapped"
        m = self.m
        if m.memory[self.word(m.sp)] == 0x9D and m.a == cache.OVL_HANDLE:
            offset = self.at[cache.OVL_HANDLE]
            if self.short_id is not None and offset == self.payload_offsets[self.short_id]:
                m.bc -= 1
            if self.lost_signature and offset == self.payload_offsets[0]:
                self.banks["dmc", 11][cache.DMC_SIG - 0x2000] ^= 255
                self.lost_signature = False
        super().rst8()

    def boot(self, stop_at_preload=False):
        m, s = self.m, self.symbols
        # Firmware detection itself is outside this RAM/SD model.
        m.memory[s["_esx_detect"]:s["_esx_detect"] + 3] = b"\x2e\x01\xc9"
        m.pc, m.sp = s["_main"], s["TAR__register_sp"]
        m.iff1 = m.iff2 = 0
        # Fixed Classic SP9 shim: header at $4000, CALL preload at $4004,
        # then CALL config_load at $4007. Stop before later boot resource work.
        stop = 0x4007 if stop_at_preload else s["_cls_fast"]
        assert self.run((stop, s["_fatal_msg"], s["_ui_err"]),
                        (s["_net_pump_rx"],)) == stop, hex(m.pc)
        assert not self.violations, self.violations
        assert self.cur == 0 and self.dmc_bank is None
        assert self.outs == [], ("48K startup wrote native paging", self.outs)
        assert not m.iff1
        return self


def check_slots(machine, payloads, skipped=()):
    lengths = preload.lengths(machine)
    assert lengths == [len(payloads[n]) if n in cache.DMC_SLOTS and n not in skipped else 0
                       for n in range(cache.BANK_IDS)], lengths
    for ovl_id, (bank, base) in cache.DMC_SLOTS.items():
        if ovl_id in skipped:
            continue
        actual = machine.banks["dmc", bank][base - 0x2000:base - 0x2000 + len(payloads[ovl_id])]
        assert actual == payloads[ovl_id], (ovl_id, "cached payload")
    if 10 not in skipped and not skipped:
        ovl11_bank = 10 if machine.bank_count == 16 else 16
        assert preload.peek(machine, "ovl_ext_len", 2) == len(payloads[10])
        assert machine.banks["dmc", ovl11_bank][0x1000:0x1000 + len(payloads[10])] == payloads[10]
        assert preload.peek(machine, "_dat_ram") == (3 if machine.bank_count == 16 else 2)


def check_probe_faults(image, symbols, atlas, dat):
    aliases = [(bank, lower) for bank in range(11, 16) for lower in range(bank)]
    for bank, lower in aliases:
        failed = Machine(image, symbols, atlas, dat, aliases={bank: lower}).boot(stop_at_preload=True)
        assert preload.peek(failed, "_dmc_bank_ok") == 0, (bank, lower, "alias accepted")
        assert preload.lengths(failed) == [0] * cache.BANK_IDS
        after = failed.snapshot()[1]
        assert all(after[key] == data for key, data in failed.before[1].items()
                   if isinstance(key, tuple)), (bank, lower, "rejected alias changed RAM")
    for bank in range(11, 16):
        for blocked in (range(0x2000, 0x4000), (0x3DE1,), (0x3DE2,), (0x3DE3,), (0x3DF9,)):
            failed = Machine(image, symbols, atlas, dat, blocked_writes={bank: blocked}).boot(stop_at_preload=True)
            assert preload.peek(failed, "_dmc_bank_ok") == 0, (bank, blocked, "unwritable bank accepted")
            assert preload.lengths(failed) == [0] * cache.BANK_IDS
            after = failed.snapshot()[1]
            assert all(after["dmc", n] == failed.before[1]["dmc", n] for n in range(11)), "protected bank changed"
    print("Base probe: 65 lower/claimed aliases restored; five unwritable banks and 20 signature/shadow faults fail closed PASS")


def check_copy_mapping_loss(image, symbols, atlas, dat):
    payload = cache.parse_atlas(atlas)[0]
    for kind in ("unmap", "wrong-bank"):
        for attempts in (1, 8):
            machine = Machine(image, symbols, atlas, dat).boot(stop_at_preload=True)
            machine.mapping_fault_kind, machine.mapping_faults = kind, attempts
            machine.esx_calls.clear()
            m = machine.m
            code = bytes((0x21, 0, 0, 0xE5, 0xCD)) + symbols["_overlay_exec"].to_bytes(2, "little")
            m.memory[cache.HARNESS:cache.HARNESS + len(code)] = code
            m.pc, m.sp = cache.HARNESS, symbols["TAR__register_sp"]
            m.ix, m.iy = 0x1234, 0x4321
            assert machine.run((symbols["ovl_enter"],), (symbols["_net_pump_rx"],)) == symbols["ovl_enter"]
            assert machine.mapping_faults == 0 and machine.dmc_bank is None, (kind, attempts, machine.mapping_faults, machine.dmc_bank, machine.esx_calls)
            assert bytes(m.memory[cache.RING:cache.RING + len(payload)]) == payload
            assert machine.esx_calls == ([] if attempts == 1 else cache.SD_LOAD), (kind, attempts, machine.esx_calls)
            assert not machine.violations and not m.iff1
    print("Base copy: NMI unmap/valid-signature wrong-shadow remap retries; eight losses reload exact overlay from SD PASS")


def check(image, symbols, atlas, dat, folder):
    check_copy_mapping_loss(image, symbols, atlas, dat)
    check_probe_faults(image, symbols, atlas, dat)
    payloads = cache.parse_atlas(atlas)
    from test_classic_partial_dat_cpu import plan
    rows, _, _ = plan(folder, symbols, dat)
    dat_blocks = sum((end - start + 2047) // 2048 for start, end, _, _ in rows)
    machine = Machine(image, symbols, atlas, dat).boot(stop_at_preload=True)
    assert preload.peek(machine, "_dmc_bank_ok") == 5
    check_slots(machine, payloads)
    for bank in tuple(range(5, 16)):
        assert machine.banks["dmc", bank][0x1DE0:0x1DE4] == b"IBXZ", bank
        assert machine.banks["dmc", bank][0x1DF9] == bank, bank
    preload.assert_indicator(machine, len(cache.DMC_SLOTS) + 1 + dat_blocks, "48K startup")
    for ovl_id in (*cache.DMC_SLOTS, 10):
        _, result = cache.call(machine.snapshot(), "48K", symbols, atlas, ovl_id, 0,
                               cls=cache.DivmmcSpectrum)
        assert result["pc"] == symbols["ovl_enter"] and result["esx"] == [], ovl_id
    print("48K + 128KiB divMMC: main -> SP10 probe -> SP9; ten exact slots + partial DAT, spinner, first calls skip SD PASS")

    for count in (0, 4, 8):
        rejected = Machine(image, symbols, atlas, dat, bank_count=count).boot(stop_at_preload=True)
        assert preload.peek(rejected, "_dmc_bank_ok") == 0, count
        assert preload.lengths(rejected) == [0] * cache.BANK_IDS
        after = rejected.snapshot()[1]
        assert all(after[key] == data for key, data in rejected.before[1].items()
                   if isinstance(key, tuple)), (count, "probe failed to restore banks")
        assert rejected.m.memory[0x4800:0x5B00] == rejected.before[0][0x4800:0x5B00]
        assert rejected.m.memory[0x2000:0x4000] == rejected.rom
    print("Unmappable/32KiB/64KiB divMMC: restored probe byte, no preload or spinner PASS")

    short = Machine(image, symbols, atlas, dat, short_id=0).boot(stop_at_preload=True)
    check_slots(short, payloads, (0,))
    preload.assert_indicator(short, len(cache.DMC_SLOTS) + dat_blocks, "short read")
    lost = Machine(image, symbols, atlas, dat, lost_signature=True).boot(stop_at_preload=True)
    check_slots(lost, payloads, (0, 1, 2))
    assert preload.peek(lost, "_dat_ram") == 0
    for failed in (short, lost):
        _, result = cache.call(failed.snapshot(), "48K", symbols, atlas, 0, 0,
                               cls=cache.DivmmcSpectrum)
        assert result["pc"] == symbols["ovl_enter"] and result["esx"] == cache.SD_LOAD
    print("Short SD read / lost bank signature: lengths unpublished, valid slots retained, SD fallback PASS")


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
