"""Compare actual banked Earth playback (128K bank 6, 48K divMMC banks 12/13) with SD;
no physical hardware traffic."""
import argparse
from pathlib import Path

from gen_overlay_defs import parse_map
from test_about_entry_rx_cpu import AboutRun
from test_theme_cpu import ALTO, LEGACY, dat_layout


def packets(dat, delta):
    cursor = delta
    first_len = int.from_bytes(dat[cursor:cursor + 2], 'little')
    first_size = first_len + 3 + dat[cursor + 2 + first_len]
    compact = dat[delta + first_size:delta + first_size + 2] != b'\0\0'
    result = []
    for _ in range(24):
        size = int.from_bytes(dat[cursor:cursor + 2], 'little')
        size += 3 + dat[cursor + 2 + size]
        result.append((cursor, dat[cursor:cursor + size]))
        cursor += size if compact else 512
    return result


def assert_cached(run):
    for n, (_, packet) in enumerate(packets(run.files[2], run.delta)):
        if isinstance(run, DivmmcEarth):
            cached = run.cached(n)
        else:
            cached = run.banks[6][4096 + n * 512:4096 + (n + 1) * 512]
        assert cached[:len(packet)] == packet, ('cached packet', n)


class BankedEarth(AboutRun):
    ports = (0x10, 0x14, 0x16)

    def __init__(self, folder, ram, theme=1, fail_packet=None):
        self.seeks = []
        self.fail_packet = fail_packet
        super().__init__(folder, 'entry')
        self.ovl = parse_map(folder / 'SPCTLK2.map')
        self.delta = dat_layout(self.s, self.files[2])[1]  # first 512-byte Earth packet
        self.banks = {i: bytearray([0xA5]) * 16384 for i in range(8)}
        self.bank = 0
        if '_ovl_bank_ok' in self.s:
            self.m[self.s['_ovl_bank_ok']] = 255 if ram else 0
        self.m[self.s['_current_theme']] = theme
        self.m[self.s['_theme_attrs']:self.s['_theme_attrs'] + 20] = (*LEGACY, ALTO)[theme - 1][:20]
        self.lower_bank = bytes(self.banks[6][:4096])
        self.machine.set_read_callback(self.paged_read)
        self.machine.set_write_callback(self.paged_write)

    def output(self, port, value):
        if port != 0x7FFD:
            return super().output(port, value)
        assert not self.machine.iff1, 'paging outside DI'
        assert self.s['ovl_bank_ldir'] <= self.machine.pc <= self.s['ovl_bank_ldir_end']
        self.banks[self.bank][:] = self.m[0xC000:]
        self.bank = value & 7
        assert value in self.ports, value
        self.m[0xC000:] = self.banks[self.bank]
        marks = self.machine.READ_MARK | self.machine.WRITE_MARK
        if self.bank:
            self.machine.mark_addrs(0xC000, 16384, marks)
        else:
            self.machine.unmark_addrs(0xC000, 16384, marks)

    def paged_read(self, address):
        assert self.s['ovl_bank_ldir'] <= self.machine.pc <= self.s['ovl_bank_ldir_end'], hex(address)
        return self.m[address]

    def paged_write(self, address, value):
        assert self.s['ovl_bank_ldir'] <= self.machine.pc <= self.s['ovl_bank_ldir_end'], hex(address)
        self.m[address] = value

    def seek(self):
        self.seeks.append((self.m[self.s['_esx_handle']], self.machine.hl))
        super().seek()

    def read_file(self):
        offset = self.offsets[self.m[self.s['_esx_handle']]]
        fail = self.fail_packet is not None and offset == packets(self.files[2], self.delta)[self.fail_packet][0]
        self.failure = 'dat-read' if fail else ''
        super().read_file()
        self.failure = ''

    def open(self):
        self.run(b'')
        assert self.bank == 0

    def reopen(self):
        self.call('_overlay_call', 1)
        self.call('_overlay_exit_full')
        self.call('_sys_about')


class PreloadedEarth(BankedEarth):
    """128K after SPCTLK9: SPECTALK.DAT in banks 1/3/7 and the real resident
    _dat_open, _esx_fseek_set and _esx_fread over esxDOS at RST 8."""
    ports = BankedEarth.ports + (0x11, 0x13, 0x17)

    def __init__(self, folder, theme):
        super().__init__(folder, True, theme)
        dat = self.files[2]
        for n, bank in enumerate((1, 3, 7)):
            part = dat[n * 16384:(n + 1) * 16384]
            self.banks[bank][:len(part)] = part
        self.m[self.s['_dat_ram']] = 1
        self.word(self.s['_dat_len'], len(dat))
        self.m[self.s['_dat_keep']] = 2
        for name in ('_dat_open', '_esx_fseek_set', '_esx_fread'):
            del self.hooks[self.s[name]]
            self.machine.clear_breakpoint(self.s[name])
        self.hooks[0x0008] = self.esxdos
        self.machine.set_breakpoint(0x0008)
        self.dat_sd = []
        self.ovl_sd = []

    def esxdos(self):
        machine = self.machine
        at = self.word(machine.sp)
        code, handle = self.m[at], machine.a
        self.word(machine.sp, at + 1)
        if handle == 2:
            self.dat_sd.append(code)
        elif handle == 1:
            self.ovl_sd.append(code)
        if code == 0x9F:                                # F_SEEK, mode SET
            self.offsets[handle] = machine.bc << 16 | machine.de
        else:
            assert code == 0x9D, hex(code)              # F_READ
            offset = self.offsets[handle]
            data = self.files[handle][offset:offset + machine.bc]
            self.m[machine.ix:machine.ix + len(data)] = data
            self.offsets[handle] += len(data)
            machine.bc = len(data)
        machine.f &= 0xFE


DMC_SIGNATURE = b'IBXZ'
DMC_SIG_AT = 0x3DE0


class DivmmcEarth(BankedEarth):
    """48K with a 128 KiB divMMC: banks 11/12/13/14/15 claimed by dmc_bank_init."""

    def __init__(self, folder, theme=1, claimed=True, unsigned=()):
        self.dmc = {i: bytearray([0x5A]) * 8192 for i in range(16)}
        self.dmc_bank = None
        self.dmc_outs = 0
        super().__init__(folder, False, theme)
        self.rom = bytes(self.m[0x2000:0x4000])
        self.m[self.s['_dmc_bank_ok']] = 1 if claimed else 0
        for bank in (11, 12, 13, 14, 15):
            if bank not in unsigned:
                self.dmc[bank][DMC_SIG_AT - 0x2000:DMC_SIG_AT - 0x1FFC] = DMC_SIGNATURE
                self.dmc[bank][0x1DF9] = bank
        self.nmi_hits = 0
        self.initial = {bank: bytes(self.dmc[bank]) for bank in (11, 14, 15)}

    def open(self):
        super().open()
        # The first open caches SPCTLK2 (id 1) in bank 11 at $2800; nothing
        # else in the overlay/Inbox banks may change, preload included.
        slot = slice(0x0800, 0x1000)
        for bank, before in self.initial.items():
            after = bytearray(self.dmc[bank])
            if bank == 11:
                after[slot] = before[slot]
            assert bytes(after) == before, ('overlay/Inbox bank written by ABOUT', bank)
        self.kept = {bank: bytes(self.dmc[bank]) for bank in (11, 14, 15)}

    def output(self, port, value):
        if port & 0xFF != 0xE3:
            return super().output(port, value)
        assert not self.machine.iff1, 'divMMC paging outside DI'
        self.dmc_outs += 1
        if self.dmc_bank is not None:
            self.dmc[self.dmc_bank][:] = self.m[0x2000:0x4000]
        else:
            assert bytes(self.m[0x2000:0x4000]) == self.rom, 'write into ROM'
        if value & 0x80:
            self.dmc_bank = value & 0x0F
            self.m[0x2000:0x4000] = self.dmc[self.dmc_bank]
        else:
            assert value == 0, value
            self.dmc_bank = None
            self.m[0x2000:0x4000] = self.rom

    def lose_mapping(self):
        """NMI browser returned with the bank unmapped. AboutRun.call RETs after
        a hook, so push the current PC to resume at dmc_copied itself."""
        machine = self.machine
        address = machine.pc
        del self.hooks[address]
        machine.clear_breakpoint(address)
        self.output(0xE3, 0)
        self.nmi_hits += 1
        machine.sp -= 2
        self.word(machine.sp, address)

    def packets(self):
        return self.files[2][self.delta:self.delta + 12288]

    def cached(self, n):
        start = (0x20 + (n & 0xFE)) * 256 - 0x2000
        return bytes(self.dmc[12 + (n & 1)][start:start + 512])


def dmc_playback(dmc, sd, ticks, theme):
    """Tick both runs with identical screens; return the divMMC run's DAT reads."""
    reads = len(dmc.reads)
    for tick in range(ticks):
        assert playback(sd.m) == playback(dmc.m), (theme, tick)
        for run in (sd, dmc):
            run.call('_overlay_call_timed', 2)
            assert run.m[run.ovl['_earth_ready']] == 1
        assert dmc.dmc_bank is None, 'divMMC bank left mapped'
    return len(dmc.reads) - reads


def test_about_preloaded_dat(folder):
    """ABOUT and its ticks read SPECTALK.DAT from banks 1/3/7, never from the SD;
    photo ABOUT skips bank 6 copy and SPCTLK11 caches in bank 6 $D000."""
    for theme in (1, 2):
        sd, pre = BankedEarth(folder, True, theme), PreloadedEarth(folder, theme)
        for run in (sd, pre):
            run.open()
        if theme == 1:
            assert bytes(pre.banks[6][0x1000:]) == bytes([0xA5]) * 12288
        else:
            from test_classic_bank_cache_cpu import parse_atlas
            sp11 = parse_atlas(pre.files[1])[10]
            assert int.from_bytes(pre.m[pre.s['ovl_ext_len']:pre.s['ovl_ext_len'] + 2], 'little') == len(sp11)
            assert bytes(pre.banks[6][0x1000:0x1000 + len(sp11)]) == sp11
        for tick in range(48):
            assert bytes(pre.m[0x4000:0x5B00]) == bytes(sd.m[0x4000:0x5B00]), (theme, tick)
            for run in (sd, pre):
                run.call('_overlay_call_timed', 2)
                assert run.bank == 0
        assert pre.dat_sd == [] and any(handle == 2 for handle, *_ in sd.reads), theme
        pre.dat_sd.clear()
        pre.ovl_sd.clear()
        for reopen_theme in (1, 2):
            pre.m[pre.s['_current_theme']] = reopen_theme
            pre.m[pre.s['_theme_attrs']:pre.s['_theme_attrs'] + 20] = (*LEGACY, ALTO)[reopen_theme - 1][:20]
            pre.reopen()
        if theme == 2:
            assert pre.dat_sd == [] and pre.ovl_sd == [], (pre.dat_sd, pre.ovl_sd)
    print('Themes 1/2 / 48 frames: ABOUT from preloaded DAT matches SD with zero DAT SD calls; '
          'photo keeps bank 6 untouched; SPCTLK11 cached in bank 6 $D000 with zero OVL SD on reopen PASS')


def line1(m, scanline):
    """Character row 16 holds the ABOUT title line."""
    base = 0x5000 + scanline * 256
    return bytes(m[base:base + 32])


def playback(m):
    """Screen without the title line, which differs on 128K machines."""
    screen = bytearray(m[0x4000:0x5B00])
    for scanline in range(8):
        screen[0x1000 + scanline * 256:0x1000 + scanline * 256 + 32] = bytes(32)
    screen[0x1800 + 16 * 32:0x1800 + 17 * 32] = bytes(32)
    return bytes(screen)


def title_128k(sd, ram, theme):
    """SD (48K) centres 44 glyphs at column 10; RAM (128K) centres 51 at column 6,
    so the shared glyphs move left by two bytes and " (128K)" fills bytes 25..28."""
    for scanline in range(8):
        sd_line, ram_line = line1(sd.m, scanline), line1(ram.m, scanline)
        assert ram_line[3:25] == sd_line[5:27], ('128K title shifted by four columns', theme, scanline)
        assert ram_line[:3] == sd_line[:3] and ram_line[29:] == sd_line[29:], ('128K title bounds', theme, scanline)
    assert any(line1(ram.m, scanline)[25:29] != bytes(4) for scanline in range(8)), ('(128K) suffix missing', theme)
    attrs = ram.m[0x5800 + 16 * 32:0x5800 + 17 * 32]
    assert set(attrs[3:29]) == {sd.m[0x5800 + 16 * 32 + 5]}, ('(128K) suffix attribute', theme)


def title_row(m):
    """Pixels and attributes of character row 16, the ABOUT title line."""
    return b''.join(line1(m, scanline) for scanline in range(8)) + bytes(m[0x5800 + 16 * 32:0x5800 + 17 * 32])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--baseline', type=Path, help='earlier build whose title row must match byte for byte')
    args = parser.parse_args()
    folder = args.folder
    probe_run = BankedEarth(folder, False, 1)
    is_128 = '_ovl_bank_ok' in probe_run.s
    if not is_128:
        for theme in (1, 3):
            sd, dmc = BankedEarth(folder, False, theme), DivmmcEarth(folder, theme)
            sd.open()
            dmc.open()
            assert dmc.dmc_outs == 0 or dmc.dmc_bank is None
            assert dmc_playback(dmc, sd, 48, theme) == 48
            if args.baseline:
                dmc_base = DivmmcEarth(args.baseline, theme)
                dmc_base.open()
                assert title_row(dmc.m) == title_row(dmc_base.m) == title_row(sd.m), ('48K divMMC title row', theme)
        print('Classic 48K: photo ABOUT streams from DAT/SD cleanly across themes 1/3 and baseline title row matches PASS')
        return

    for theme in (1, 3):
        sd = BankedEarth(folder, False, theme)
        sd.open()
        if args.baseline:
            base = BankedEarth(args.baseline, True, theme)
            base.open()
            ram = BankedEarth(folder, True, theme)
            ram.open()
            assert title_row(ram.m) == title_row(base.m), ('title row differs from baseline', theme)
            title_128k(sd, ram, theme)
    test_about_preloaded_dat(folder)


if __name__ == '__main__':
    main()
