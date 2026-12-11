#!/usr/bin/env python3
"""Exercise the linked Classic Inbox with real 0x7FFD banking and esxDOS fixtures."""
import argparse
from pathlib import Path

from test_audit_fixes_cpu import load, string
from test_classic_bank_cache_cpu import (
    BANK_IDS, BOUNCE, HARNESS, MODELS, RING, Spectrum, call, parse_atlas, probe,
)
from test_inbox_cpu import entries, formatted

INBOX_HANDLE = 7
BUFFER = 0x5201


class InboxSpectrum(Spectrum):
    def __init__(self, state, model, symbols, atlas):
        super().__init__(*state, model, symbols, atlas)
        self.ram = MODELS[model][3]
        self.file = bytearray(b"old temporary inbox")
        self.file_pos = 0
        self.file_open = False
        self.short = False
        self.done = None

    def rst8(self):
        m = self.m
        code = m.memory[self.word(m.sp)]
        if code == 0xAD or (code == 0x9A and m.memory[m.ix] == ord('/')) or m.a == INBOX_HANDLE:
            assert not self.ram, f"128K Inbox performed esxDOS {code:#x}"
            assert self.cur == 0
            self.esx_calls.append(code)
            m.memory[m.sp:m.sp + 2] = (self.word(m.sp) + 1).to_bytes(2, "little")
            self.ret()
            error = 0
            if code in (0xAD, 0x9A):
                assert bytes(m.memory[m.ix:m.ix + 18]) == b'/SYS/SPTINBOX.DAT\0'
                if code == 0xAD:
                    self.file = None
                    self.file_open = False
                elif m.b == 0x0E:
                    self.file, self.file_pos, m.a = bytearray(), 0, INBOX_HANDLE
                    self.file_open = True
                elif self.file is None:
                    m.a, error = 5, 1
                else:
                    self.file_pos, m.a = 0, INBOX_HANDLE
                    self.file_open = True
            elif code == 0x9F:
                assert self.file_open, 'seek on a closed Inbox handle'
                self.file_pos = (m.bc << 16) | m.de
            elif code in (0x9D, 0x9E):
                assert self.file_open, 'transfer on a closed Inbox handle'
                n = max(0, m.bc - self.short)
                if code == 0x9D:
                    data = self.file[self.file_pos:self.file_pos + n]
                    n = len(data)
                    m.memory[m.ix:m.ix + n] = data
                else:
                    end = self.file_pos + n
                    if end > len(self.file):
                        self.file.extend(bytes(end - len(self.file)))
                    self.file[self.file_pos:end] = m.memory[m.ix:m.ix + n]
                self.file_pos += n
                m.bc = n
            elif code == 0x9B:
                assert self.file_open, 'Inbox handle closed twice'
                self.file_open = False
            else:
                raise AssertionError(f"unexpected Inbox esxDOS {code:#x}")
            m.f = (m.f & 0xFE) | error
        else:
            super().rst8()

    def invoke(self, name, value=None, count=None, nmi=False):
        m, s = self.m, self.symbols
        if self.done is not None:
            m.clear_breakpoint(self.done)
        body = bytearray()
        if count is not None:
            body += b'\x21' + count.to_bytes(2, 'little') + b'\xE5'
        if value is not None:
            body += b'\x21' + value.to_bytes(2, 'little')
            if count is not None:
                body += b'\xE5'
        body += b'\xCD' + s[name].to_bytes(2, 'little')
        done = HARNESS + len(body)
        self.done = done
        m.memory[HARNESS:done] = body
        m.pc, m.sp, m.ix, m.iy = HARNESS, s['TAR__register_sp'], 0x1234, 0x4321
        m.iff1 = m.iff2 = 0
        self.allowed = range(0xC000, 0xC000 + 845)
        self.esx_calls.clear()
        if nmi:
            start, end = s['ovl_bank_ldir'], s['ovl_bank_ldir_end']
            self.nmi_at = start + bytes(m.memory[start:end]).index(b'\xED\xB0')
            m.set_breakpoint(self.nmi_at)
        assert self.run((done,)) == done
        assert (m.sp, m.ix, m.iy, self.cur, m.iff1) == (s['TAR__register_sp'], 0x1234, 0x4321, 0, 0)
        assert not self.violations, self.violations[:8]
        return m.hl & 255

    def notices(self):
        m = bytearray(self.m.memory)
        m[:845] = self.snapshot()[1][6][:845] if self.ram else self.file[:845].ljust(845, b'\0')
        return entries(m, self.symbols)


def check(model, image, symbols, atlas):
    state = probe(model, image, symbols, atlas)
    # Populate both overlay banks before Inbox accesses them.
    for ovl_id in (0, 7, 9, 1):
        state, _ = call(state, model, symbols, atlas, ovl_id, 0)
    machine = InboxSpectrum(state, model, symbols, atlas)
    s, m = symbols, machine.m.memory
    banks_before = machine.snapshot()[1]
    ring_before = bytes(m[RING:RING + 2048])
    scratch_before = bytes(m[BOUNCE + 64:0x5C00])
    machine.invoke('_inbox_reset')
    assert machine.file == (b'old temporary inbox' if machine.ram else None)
    pattern = bytes((i * 37 + 11) & 255 for i in range(845))
    assert machine.invoke('_inbox_open', 1) == 1
    for n in (0, 1, 63, 64, 65, 255, 256, 512, 845):
        for writing in (True, False):
            m[BUFFER - 1:BUFFER + 846] = bytes([0xA5]) * 847
            if writing:
                m[BUFFER:BUFFER + n] = pattern[:n]
            assert machine.invoke('_inbox_seek', 0) == 1
            result = machine.invoke('_inbox_write' if writing else '_inbox_read', BUFFER, n,
                                    nmi=machine.ram and n == 845)
            assert result == 1
            assert bytes(m[BUFFER:BUFFER + n]) == pattern[:n]
            assert m[BUFFER - 1] == m[BUFFER + 845] == 0xA5
            if machine.ram:
                assert not machine.esx_calls
                assert machine.snapshot()[1][6][:n] == pattern[:n]
    assert bytes(m[BOUNCE + 64:0x5C00]) == scratch_before
    assert machine.invoke('_inbox_seek', 780) == 1
    m[BUFFER:BUFFER + 65] = pattern[780:]
    assert machine.invoke('_inbox_write', BUFFER, 65) == 1
    assert machine.invoke('_inbox_seek', 845) == 1
    assert machine.invoke('_inbox_read', BUFFER, 0) == 1
    assert machine.invoke('_inbox_seek', 0) == 1
    assert machine.invoke('_inbox_read', BUFFER, 64) == 1
    assert machine.invoke('_inbox_read', BUFFER, 1) == 1
    assert m[BUFFER] == pattern[64], 'read did not advance the Inbox position'
    if machine.ram:
        assert machine.nmi_stack
        assert bytes(m[s['_input_cache_char']:s['_input_cache_char'] + 128]) == b'\xFF' * 128
    else:
        machine.short = True
        machine.invoke('_inbox_seek', 0)
        assert machine.invoke('_inbox_read', BUFFER, 65) == 0
        machine.short = False
    assert machine.invoke('_inbox_close') == 1

    # Full resident capture, formatting, eviction, reset and active DAT ownership.
    machine.invoke('_inbox_reset')
    m[s['_overlay_mode']] = 2  # ABOUT's code and buffers remain live in the ring.
    m[s['_esx_handle']] = 6
    string(m, 0x5200, '#retro')
    string(m, 0x5240, 'Alice')
    m[s['_pkt_usr']:s['_pkt_usr'] + 2] = (0x5240).to_bytes(2, 'little')
    m[s['_pkt_txt']:s['_pkt_txt'] + 2] = (0x5400).to_bytes(2, 'little')
    m[s['_time_hour']], m[s['_time_minute']] = 18, 42
    expected = []
    for index, text in enumerate((b'short', b'word ' * 102, b'x' * 511,
                                  *((b'notice %d' % i) for i in range(18)),
                                  b'a' * 44, b'\x01ACTION waves\x01')):
        m[0x5400:0x5400 + len(text) + 1] = text + b'\0'
        context = bytes(m[s['_pkt_usr']:s['_pkt_usr'] + 16])
        machine.invoke('_inbox_capture', 0x5200)
        lines = formatted(text[8:-1] if text.startswith(b'\x01ACTION ') else text)
        while sum(map(len, expected)) + len(lines) > 13:
            expected.pop(0)
        expected.append(lines)
        assert machine.notices() == expected, (model, index)
        assert bytes(m[s['_pkt_usr']:s['_pkt_usr'] + 16]) == context
        assert m[s['_esx_handle']] == 6
    assert bytes(m[RING:RING + 2048]) == ring_before
    banks_after = machine.snapshot()[1]
    for bank in (4, 6):
        start = 845 if bank == 6 and machine.ram else 0
        assert banks_after[bank][start:] == banks_before[bank][start:], (model, bank)
    # Cached SPCTLK10 survives repeated writes and still loads without SD.
    _, loaded = call(machine.snapshot(), model, symbols, atlas, 9, 0)
    assert loaded['esx'] == ([] if machine.ram else [0x9F, 0x9D, 0x9F, 0x9D])
    machine.invoke('_inbox_reset')
    assert tuple(m[s['_inbox']:s['_inbox'] + 3]) == (0, 0, 0)
    print(f'{model}: {"RAM / no Inbox SD calls" if machine.ram else "SD fallback"}; '
          'transfer boundaries, ABI, NMI, 13-row capture/eviction/reset, DAT and overlay isolation PASS')


DMC_SIG = 0x3DE0


class DivmmcInbox(InboxSpectrum):
    """48K whose divMMC banks SPCTLK10 claimed: port $E3 maps bank n at $2000."""

    def __init__(self, state, symbols, atlas):
        super().__init__(state, '48K', symbols, atlas)
        self.rom = bytes(self.m.memory[0x2000:0x4000])
        self.dmc = {n: bytearray([0x5A]) * 0x2000 for n in range(16)}
        for n in (11, 12, 13, 14, 15):
            self.dmc[n][DMC_SIG - 0x2000:DMC_SIG - 0x1FFC] = b'IBXZ'
            self.dmc[n][0x1DF9] = n
        self.dmc_bank, self.dmc_outs = None, 0
        self.m.memory[symbols['_dmc_bank_ok']] = 1

    def out(self, port, value):
        if port & 0xFF != 0xE3:
            return super().out(port, value)
        assert value & 0x80 or value == 0, value
        self.dmc_outs += 1
        if self.dmc_bank is None:
            assert bytes(self.m.memory[0x2000:0x4000]) == self.rom, 'write into ROM'
        else:
            self.dmc[self.dmc_bank][:] = self.m.memory[0x2000:0x4000]
        self.dmc_bank = value & 0x0F if value & 0x80 else None
        self.m.memory[0x2000:0x4000] = self.rom if self.dmc_bank is None else self.dmc[self.dmc_bank]

    def invoke(self, *args, **kwargs):
        self.dmc_outs = 0
        result = super().invoke(*args, **kwargs)
        assert self.dmc_bank is None and not self.esx_calls, (self.dmc_bank, self.esx_calls)
        return result


def divmmc(image, symbols, atlas):
    state = probe('48K', image, symbols, atlas)
    machine = DivmmcInbox(state, symbols, atlas)
    m, rows = machine.m.memory, 0x3800 - 0x2000
    others = {n: bytes(machine.dmc[n]) for n in (11, 12, 13, 14)}
    pattern = bytes((i * 37 + 11) & 255 for i in range(845))
    machine.invoke('_inbox_reset')
    assert machine.invoke('_inbox_open', 1) == 1
    for n in (0, 1, 64, 65, 845):
        for writing in (True, False):
            m[BUFFER - 1:BUFFER + 846] = bytes([0xA5]) * 847
            if writing:
                m[BUFFER:BUFFER + n] = pattern[:n]
            assert machine.invoke('_inbox_seek', 0) == 1
            assert machine.invoke('_inbox_write' if writing else '_inbox_read', BUFFER, n) == 1
            assert machine.dmc_outs == (2 if n else 0), (n, machine.dmc_outs)
            assert bytes(m[BUFFER:BUFFER + n]) == pattern[:n]
            assert m[BUFFER - 1] == m[BUFFER + 845] == 0xA5
            assert machine.dmc[15][rows:rows + n] == pattern[:n]
    assert machine.invoke('_inbox_seek', 0) == 1
    assert machine.invoke('_inbox_read', BUFFER, 64) == 1
    assert machine.invoke('_inbox_read', BUFFER, 1) == 1
    assert m[BUFFER] == pattern[64], 'read did not advance the Inbox position'
    assert {n: bytes(machine.dmc[n]) for n in others} == others
    # A lost bank-15 signature: eight copies, then the transfer reports failure.
    machine.dmc[15][DMC_SIG - 0x2000] ^= 0xFF
    for name in ('_inbox_write', '_inbox_read'):
        assert machine.invoke('_inbox_seek', 0) == 1
        assert machine.invoke(name, BUFFER, 65) == 0, name
        assert machine.dmc_outs == 16, (name, machine.dmc_outs)
    assert machine.invoke('_inbox_close') == 1
    print('48K + divMMC: Inbox rows in bank 15 at $3800 without esxDOS, transfer boundaries, '
          'position, other banks untouched, lost-signature failure PASS')


def live_loader(image, symbols, atlas):
    models = ('48K', '128K/+2') if '_ovl_bank_ok' in symbols else ('48K',)
    for model in models:
        state = probe(model, image, symbols, atlas)
        for _ in range(2):
            state, loaded = call(state, model, symbols, atlas, 9, 0,
                                 lambda m: m.__setitem__(symbols['_overlay_mode'], 7),
                                 forbid_pump=True)
            assert loaded['pc'] == symbols['ovl_enter']
            memory = state[0]
            for name in ('_rx_pos', '_rb_head', '_rb_tail'):
                assert memory[symbols[name]:symbols[name] + 2] == bytes(2)
            assert memory[symbols['_rx_overflow']] == 0
    print('Live Inbox loader: SD and cached reloads leave new transport bytes outside the drained ring PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    symbols, image = load(args.folder)
    atlas = (args.folder / 'SPECTALK.OVL').read_bytes()
    assert len(parse_atlas(atlas)) == atlas[5] > BANK_IDS
    live_loader(image, symbols, atlas)
    if '_dmc_bank_ok' in symbols:
        divmmc(image, symbols, atlas)
    if '_ovl_bank_ok' in symbols:
        for model in MODELS:
            check(model, image, symbols, atlas)
    else:
        check('48K', image, symbols, atlas)


if __name__ == '__main__':
    main()
