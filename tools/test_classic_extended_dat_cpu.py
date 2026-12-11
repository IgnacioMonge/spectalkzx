"""Execute linked Classic extended-divMMC probing, preload and DAT reads.

Firmware and bank geometry are simulated. No hardware I/O occurs.
"""
import argparse
from pathlib import Path
import struct

import z80

from gen_overlay_defs import parse_map
from test_audit_fixes_cpu import load


class ExtendedDat:
    def __init__(self, folder, banks=32, data=None, aliases=None):
        self.s, memory = load(folder)
        self.machine = z80.Z80Machine()
        self.m = self.machine.memory
        self.m[:] = memory
        self.dat = (folder / 'SPECTALK.DAT').read_bytes() if data is None else data
        self.banks = [bytearray([n]) * 8192 for n in range(banks)]
        self.aliases = aliases or {}
        self.bank = None
        self.rom = bytes(self.m[0x2000:0x4000])
        self.outputs, self.io = [], []
        self.physical_pos = 0
        self.read_error = None
        self.seek_error = False
        self.spin = 0
        self.mapping_faults = self.copy_checks = 0
        self.mapping_fault_kind = 'unmap'
        self.hooks = {8: self.esxdos, self.s['_input_cache_invalidate']: lambda: None,
                      self.s['pre_spin']: self.turn}
        self.machine.set_output_callback(self.output)
        self.machine.set_read_callback(self.copy_read)
        self.machine.mark_addr(self.s['dmc_copied'], self.machine.READ_MARK)
        for at in self.hooks.keys() | {0x1000}:
            self.machine.set_breakpoint(at)
        self.m[self.s['_dmc_bank_ok']] = 1
        self.m[self.s['_dat_keep']] = self.m[self.s['_esx_handle']] = 2
        self.m[self.s['_ovl_keep']] = 1
        for n in (11, 12, 13, 14, 15):
            self.banks[n][0x1DE0:0x1DE4] = b'IBXZ'
            self.banks[n][0x1DF9] = n
        atlas = (folder / 'SPECTALK.OVL').read_bytes()
        at, size = struct.unpack_from('<HH', atlas, 8 + 4 * 8)
        payload = atlas[at:at + size]
        sp9_map = parse_map(folder / 'SPCTLK9.map')
        self.preload_entry = sp9_map['preload_classic']
        self.m[0x4000:0x4000 + size] = payload
        self.m[self.s['_ring_buffer']:self.s['_ring_buffer'] + 64] = atlas[:64]

    def word(self, name, value=None):
        at = self.s[name] if isinstance(name, str) else name
        if value is None:
            return int.from_bytes(self.m[at:at + 2], 'little')
        self.m[at:at + 2] = int(value).to_bytes(2, 'little')

    def output(self, port, value):
        assert port & 255 == 0xE3, (hex(port), value)
        assert not self.machine.iff1, 'bank switch outside DI'
        if self.bank is not None:
            self.banks[self.bank][:] = self.m[0x2000:0x4000]
        else:
            assert bytes(self.m[0x2000:0x4000]) == self.rom, 'write into ROM'
        self.outputs.append(value)
        logical = value & 0x3F
        self.bank = self.aliases.get(logical, logical % len(self.banks)) if value & 0x80 else None
        self.m[0x2000:0x4000] = self.rom if self.bank is None else self.banks[self.bank]

    def copy_read(self, at):
        # Model an NMI return that changed CONMEM after LDIR, before validation.
        self.copy_checks += 1
        if self.mapping_faults:
            self.mapping_faults -= 1
            self.output(0xE3, 0 if self.mapping_fault_kind == 'unmap' else 0x9B)
        return self.m[at]

    def turn(self):
        self.spin += 1

    def esxdos(self):
        machine = self.machine
        at = self.word(machine.sp)
        code = self.m[at]
        self.word(machine.sp, at + 1)
        if machine.a == 1:
            if code == 0x9F:
                machine.f |= 1
            else:
                machine.f &= ~1
            return
        assert machine.a == 2, ('DAT handle', machine.a)
        machine.f &= ~1
        if code == 0x9F:
            self.io.append(('seek', machine.de))
            if self.seek_error:
                machine.f |= 1
            else:
                assert machine.bc == 0 and machine.ix == 0
                self.physical_pos = machine.de
        else:
            assert code == 0x9D, hex(code)
            self.io.append(('read', self.physical_pos, machine.bc))
            if self.read_error is not None and self.physical_pos >= self.read_error:
                machine.f |= 1
                machine.bc = 0
            else:
                data = self.dat[self.physical_pos:self.physical_pos + machine.bc]
                self.m[machine.ix:machine.ix + len(data)] = data
                machine.bc = len(data)
                self.physical_pos += len(data)

    def call(self, name, hl=None):
        machine = self.machine
        machine.pc = self.s[name] if isinstance(name, str) else name
        machine.sp = 0xFF00
        machine.ix, machine.iy = 0x1357, 0x2468
        if hl is not None:
            machine.hl = hl
        self.word(machine.sp, 0x1000)
        machine.ticks_to_stop = 100000
        for _ in range(1000):
            machine.run()
            if machine.pc == 0x1000:
                assert machine.sp == 0xFF02, ('stack', name, hex(machine.sp))
                assert self.bank is None, ('mapping left active', name)
                return
            if machine.pc in self.hooks:
                self.hooks[machine.pc]()
                machine.pc = self.word(machine.sp)
                machine.sp += 2
            machine.ticks_to_stop = 100000
        raise AssertionError(('timeout', name, hex(machine.pc)))

    def preload(self):
        self.call(self.preload_entry)
        assert (self.machine.ix, self.machine.iy) == (0x1357, 0x2468)

    def seek(self, offset):
        self.call('_esx_fseek_set', offset)
        return self.machine.l

    def read(self, count):
        self.word('_esx_buf', 0x4000)
        self.word('_esx_count', count)
        self.m[0x4000:0x5800] = b'\xDD' * 6144
        self.call('_esx_fread')
        assert (self.machine.ix, self.machine.iy) == (0x1357, 0x2468)
        actual = self.word('_esx_result')
        return bytes(self.m[0x4000:0x4000 + actual]), actual


def test_probe_aliases(factory):
    """Reject exotic aliases before seeding, with every physical byte restored."""
    geometries = [(24, {}), (20, {})]
    geometries += [(32, {16: protected}) for protected in range(16)]
    geometries += [(32, {candidate: candidate - 1}) for candidate in range(17, 32)]
    for banks, aliases in geometries:
        run = factory(banks=banks, aliases=aliases)
        original = [bytes(bank) for bank in run.banks]
        run.call('dmc_extended_init')
        assert run.m[run.s['_dmc_extended']] == 0, ('aliased banks accepted', banks, aliases)
        assert run.banks == [bytearray(bank) for bank in original], ('probe changed physical bank', banks, aliases)
        assert not run.io and run.bank is None
    for banks in (32, 64):
        run = factory(banks=banks)
        original = [bytes(bank) for bank in run.banks]
        run.call('dmc_extended_init')
        assert run.m[run.s['_dmc_extended']] == 1, ('independent banks rejected', banks)
        assert run.banks[:16] == [bytearray(bank) for bank in original[:16]]
        for bank in range(16, 32):
            expected = bytearray(original[bank])
            expected[0x1DE0:0x1DE4] = b'IBXZ'
            expected[0x1DF9] = bank
            assert run.banks[bank] == expected, ('unexpected seeding write', banks, bank)


def test_copy_mapping_loss(folder):
    for kind in ('unmap', 'wrong-bank'):
        for attempts in (1, 8):
            run = ExtendedDat(folder)
            run.preload()
            run.mapping_fault_kind, run.mapping_faults = kind, attempts
            run.copy_checks = 0
            run.seek(0)
            run.io.clear()
            assert run.read(400) == (run.dat[:400], 400), (kind, attempts)
            assert run.copy_checks == (2 if attempts == 1 else 8), (kind, attempts, run.copy_checks)
            assert run.mapping_faults == 0 and run.bank is None
            assert run.io == ([] if attempts == 1 else [('seek', 0), ('read', 0, 400)]), (kind, attempts, run.io)
            assert run.m[run.s['_dat_ram']] == (2 if attempts == 1 else 0)
            assert run.word('_dat_pos') == 400
    print('Extended copy: NMI unmap/wrong-shadow remap retries once; eight losses use exact SD fallback PASS')


def main(folder):
    test_copy_mapping_loss(folder)
    test_probe_aliases(lambda **kwargs: ExtendedDat(folder, **kwargs))
    alias = ExtendedDat(folder, banks=16)
    before = [bytes(bank) for bank in alias.banks]
    alias.call('dmc_extended_init')
    assert alias.m[alias.s['_dmc_extended']] == 0
    assert alias.banks == [bytearray(bank) for bank in before], '128KiB probe not reversible'
    assert alias.io == [] and all(value == 0 or 0x80 <= value < 0xA0 for value in alias.outputs)

    larger = ExtendedDat(folder, banks=64)
    larger.preload()
    assert larger.m[larger.s['_dmc_extended']] == 1 and larger.m[larger.s['_dat_ram']] == 2

    run = ExtendedDat(folder)
    original = [bytes(bank) for bank in run.banks]
    run.preload()
    assert run.m[run.s['_dmc_extended']] == 1 and run.m[run.s['_dat_ram']] == 2
    assert run.word('_dat_len') == len(run.dat)
    assert run.spin == (len(run.dat) + 2047) // 2048
    for bank in range(16, 32):
        assert run.banks[bank][0x1DE0:0x1DE4] == b'IBXZ'
        assert run.banks[bank][0x1DF9] == bank
        assert run.banks[bank][0x1000:0x1DE0] == original[bank][0x1000:0x1DE0]
        if bank >= 27:
            assert run.banks[bank][:0x1DE0] == original[bank][:0x1DE0], ('wire bank changed', bank)
    stored = b''.join(bank[:4096] for bank in run.banks[16:27])
    assert stored[:len(run.dat)] == run.dat
    for bank in range(16):
        assert run.banks[bank] == original[bank], ('low bank changed', bank)

    run.io.clear()
    cases = [(0, 0), (0, 1), (4095, 2), (4090, 4100), (8191, 514),
             (len(run.dat) - 7, 512), (len(run.dat), 1), (65535, 100)]
    for offset, count in cases:
        assert run.seek(offset) == 1
        data, actual = run.read(count)
        expected = run.dat[offset:offset + count]
        assert (data, actual) == (expected, len(expected)), (offset, count, actual)
        assert run.word('_dat_pos') == offset + actual
    assert not run.io, 'RAM reads used SD'
    run.seek(4090)
    first, _ = run.read(200)
    second, _ = run.read(200)
    assert first + second == run.dat[4090:4490]

    # The second bank fails after a valid first piece: the retry must replace
    # the complete original request, rather than returning mixed RAM and SD.
    run.m[run.s['_wire_bank_ready']] = 3  # independent frame banks
    run.banks[17][0x1DF9] = 16
    run.seek(4090)
    run.io.clear()
    assert run.read(400) == (run.dat[4090:4490], 400)
    assert run.io == [('seek', 4090), ('read', 4090, 400)], run.io
    assert run.m[run.s['_dat_ram']] == 0 and run.word('_dat_len') == 0
    assert run.word('_dat_pos') == 4490 and run.m[run.s['_wire_bank_ready']] == 3

    good = (folder / 'SPECTALK.DAT').read_bytes()
    for malformed in (good[:-1], good + b'X'):
        failed = ExtendedDat(folder, data=malformed)
        failed.preload()
        assert failed.m[failed.s['_dmc_extended']] == 1, 'ownership lost on bad DAT'
        assert failed.m[failed.s['_dat_ram']] == 0 and failed.word('_dat_len') == 0
    failed = ExtendedDat(folder)
    failed.read_error = 2048
    failed.preload()
    assert failed.m[failed.s['_dat_ram']] == 0 and failed.word('_dat_len') == 0
    for fault in ('seek', 'read'):
        failed = ExtendedDat(folder)
        failed.preload()
        failed.banks[17][0x1DE0] ^= 1
        failed.seek(4090)
        failed.seek_error = fault == 'seek'
        failed.read_error = 4090 if fault == 'read' else None
        assert failed.read(400)[1] == 0, ('failed physical retry returned bytes', fault)
        assert failed.word('_dat_pos') == 4090 and failed.m[failed.s['_dat_ram']] == 2
        failed.seek_error, failed.read_error = False, None
        assert failed.read(400) == (good[4090:4490], 400), 'sequential retry used stale physical cursor'
        assert failed.word('_dat_pos') == 4490 and failed.m[failed.s['_dat_ram']] == 0
    print('Extended DAT: reversible 128 KiB probe; 256/512 KiB ownership; strict preload; '
          '4 KiB boundaries; EOF; sequential reads; cache-loss SD retry PASS')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    main(parser.parse_args().folder)
