"""Run both About renderers against the exact banks left by the linked 48K startup."""
import argparse
from pathlib import Path

from gen_overlay_defs import parse_map
from test_about_entry_rx_cpu import AboutRun
from test_audit_fixes_cpu import load
import test_classic_bank_cache_cpu as cache
from test_classic_divmmc_preload_cpu import Machine
from test_classic_partial_dat_cpu import plan
from test_classic_preload_cpu import assert_indicator
from test_classic_earth_ram_cpu import PreloadedEarth
from test_theme_cpu import ALTO, LEGACY
from test_wire_about_cpu import Measured
from wire_earth import assets


class PreloadedAbout(AboutRun):
    def __init__(self, folder, boot, count):
        super().__init__(folder, 'entry')
        self.dmc = [bytearray(boot.banks['dmc', n]) for n in range(count)]
        self.bank = None
        self.rom = bytes(self.m[0x2000:0x4000])
        for name, size in (('_dmc_bank_ok', 1), ('_dmc_extended', 1), ('_dat_ram', 1),
                           ('_dat_len', 2), ('ovl_bank_len', 20), ('ovl_ext_len', 2)):
            at = self.s[name]
            self.m[at:at + size] = boot.m.memory[at:at + size]
        self.m[self.s['_dat_keep']], self.m[self.s['_ovl_keep']] = 2, 1
        for name in ('_ovl_open', '_dat_open', '_esx_fread', '_esx_fseek_set', '_esx_fclose'):
            del self.hooks[self.s[name]]
            self.machine.clear_breakpoint(self.s[name])
        self.dat_sd, self.physical = [], []
        self.fail_dat = None
        self.hooks[8] = self.esxdos
        self.machine.set_breakpoint(8)
        self.arrival = b''
        self.ovl_sd = []

    def esxdos(self):
        handle, code = self.machine.a, self.m[self.word(self.machine.sp)]
        self.physical.append((handle, code))
        if handle == 2 and code == self.fail_dat:
            self.word(self.machine.sp, self.word(self.machine.sp) + 1)
            self.machine.f |= 1
            return
        PreloadedEarth.esxdos(self)

    def output(self, port, value):
        if port & 255 != 0xE3:
            return super().output(port, value)
        assert not self.machine.iff1
        if self.bank is not None:
            self.dmc[self.bank][:] = self.m[0x2000:0x4000]
        self.bank = (value & 63) % len(self.dmc) if value & 128 else None
        self.m[0x2000:0x4000] = self.rom if self.bank is None else self.dmc[self.bank]

    def open(self, theme):
        self.m[self.s['_current_theme']] = theme
        self.m[self.s['_theme_attrs']:self.s['_theme_attrs'] + 20] = (*LEGACY, ALTO)[theme - 1][:20]
        self.call('_sys_about')


def check(folder, baseline):
    symbols, _ = load(folder)
    image = bytearray([cache.FILLER]) * 65536
    resident = cache.load_tap(folder / 'SpecTalkZX.tap')
    origin = symbols['__crt_org_code']
    image[origin:origin + len(resident)] = resident
    atlas, dat = [(folder / name).read_bytes() for name in ('SPECTALK.OVL', 'SPECTALK.DAT')]
    frames = assets()[0]
    payloads = cache.parse_atlas(atlas)
    wire_decode = parse_map(folder / 'SPCTLK11.map')['wire_load_frame']

    def unexpected_decode():
        raise AssertionError('cached wire tick entered the decoder')

    for count in (16, 32):
        boot = Machine(image, symbols, atlas, dat, bank_count=count).boot()
        rows, wire_start, _ = plan(folder, symbols, dat)
        blocks = sum((end - start + 2047) // 2048 for start, end, _, _ in rows)
        steps = (blocks if count == 16 else (len(dat) + 2047) // 2048) + len(frames)
        assert_indicator(boot, 10 + steps, f"{count * 8} KiB finished preload")
        run = PreloadedAbout(folder, boot, count)
        kept_banks = tuple(map(bytes, run.dmc))
        markers = (('_dat_ram', 1), ('_dat_len', 2), ('_dmc_bank_ok', 1),
                   ('_dmc_extended', 1), ('ovl_bank_len', 20), ('ovl_ext_len', 2))
        kept_markers = [bytes(run.m[symbols[name]:symbols[name] + size]) for name, size in markers]

        def preserved():
            assert tuple(map(bytes, run.dmc)) == kept_banks, (count, theme, 'ABOUT overwrote banked resources')
            assert [bytes(run.m[symbols[name]:symbols[name] + size]) for name, size in markers] == kept_markers, 'cache markers changed'

        def dat_reads():
            return sum(handle == 2 and code == 0x9D for handle, code in run.physical)
        assert run.m[symbols['_dat_ram']] == (3 if count == 16 else 2)
        assert run.m[symbols['_dmc_bank_ok']] == (7 if count == 16 else 3)
        assert run.m[symbols['_dmc_extended']] == (count == 32)
        assert run.m[symbols['_wire_bank_ready']] == 3
        wire_base = 5 if count == 16 else 27
        ovl11_bank = 10 if count == 16 else 16
        assert run.dmc[ovl11_bank][0x1000:0x1000 + len(payloads[10])] == payloads[10]
        assert int.from_bytes(run.m[symbols['ovl_ext_len']:symbols['ovl_ext_len'] + 2], 'little') == len(payloads[10])
        for n, frame in enumerate(frames):
            at = n % 10 * len(frame)
            assert run.dmc[wire_base + n // 10][at:at + len(frame)] == frame, (count, n)
        for theme in (1, 3, 2, 4, 1):
            ref = Measured(baseline, theme)
            # Both harnesses start each modal from the same chat pixels.
            run.m[0x4000:0x5B00] = bytes(0x1B00)
            ref.call('_overlay_call', 1)
            ref.call('_overlay_exit_full')
            ref.m[0x4000:0x5B00] = run.m[0x4000:0x5B00]
            ref.call('_sys_about')
            run.physical.clear()
            run.open(theme)
            preserved()
            open_io = len(run.physical)
            assert dat_reads() == 0, (count, theme, run.physical)
            assert open_io == 0, (count, theme, run.physical)
            run.physical.clear()
            if theme in (2, 4):
                run.hooks[wire_decode] = unexpected_decode
                run.machine.set_breakpoint(wire_decode)
            for tick in range(50):
                assert bytes(run.m[0x4000:0x5B00]) == bytes(ref.m[0x4000:0x5B00]), (count, theme, tick)
                run.call('_overlay_call_timed', 2)
                ref.call('_overlay_call_timed', 2)
            assert dat_reads() == 0, (count, theme, run.physical)
            assert not run.physical and run.bank is None
            preserved()
            if theme in (2, 4):
                del run.hooks[wire_decode]
                run.machine.clear_breakpoint(wire_decode)
            run.call('_overlay_call', 1)
            run.call('_overlay_exit_full')
            preserved()
            # Non-wire DAT ranges and preloaded overlays must still be hits.
            for start, end, _, _ in rows:
                run.physical.clear()
                size = min(23, end - start)
                run.call('_dat_open')
                run.call('_esx_fseek_set', start)
                scratch = symbols['_rx_line']
                run.word(symbols['_esx_buf'], scratch)
                run.word(symbols['_esx_count'], size)
                run.call('_esx_fread')
                assert bytes(run.m[scratch:scratch + size]) == dat[start:start + size]
                assert not run.physical, 'wire ABOUT lost a non-wire DAT hit'
            banks = cache.fresh_banks()
            banks.update({('dmc', n): bytearray(data) for n, data in enumerate(run.dmc)})
            for ovl_id in cache.CACHE_IDS:
                state, loaded = cache.call((bytearray(run.m), banks), '48K', symbols, atlas, ovl_id, 0,
                                           cls=cache.DivmmcSpectrum)
                payload = payloads[ovl_id]
                assert loaded['pc'] == symbols['ovl_enter'] and not loaded['esx'], (count, theme, ovl_id)
                assert state[0][cache.RING:cache.RING + len(payload)] == payload
            preserved()
            print(f'{count * 8} KiB theme {theme}: open {open_io} physical operations, 50 exact ticks, '
                  f'0 DAT reads; bank images, markers, DAT and overlay hits preserved')
        if count == 16:
            # Simulate an esxDOS 0.8.9 NMI overwriting banks 5..10; banks 11..15 stay intact.
            nmi_kept_11_15 = tuple(bytes(run.dmc[b]) for b in range(11, 16))
            for b in range(5, 11):
                run.dmc[b][:] = bytes([0xAA]) * 8192
            run.physical.clear()
            ref = Measured(baseline, 2)
            run.m[0x4000:0x5B00] = bytes(0x1B00)
            ref.call('_overlay_call', 1)
            ref.call('_overlay_exit_full')
            ref.m[0x4000:0x5B00] = run.m[0x4000:0x5B00]
            ref.call('_sys_about')
            run.open(2)
            assert run.m[symbols['_dmc_bank_ok']] == 3
            assert run.m[symbols['_wire_bank_ready']] == 0
            assert int.from_bytes(run.m[symbols['ovl_ext_len']:symbols['ovl_ext_len'] + 2], 'little') == 0x8000
            assert tuple(bytes(run.dmc[b]) for b in range(11, 16)) == nmi_kept_11_15
            run.physical.clear()
            for tick in range(50):
                assert bytes(run.m[0x4000:0x5B00]) == bytes(ref.m[0x4000:0x5B00]), ('post-NMI', tick)
                run.call('_overlay_call_timed', 2)
                ref.call('_overlay_call_timed', 2)
            assert dat_reads() == 100
            run.call('_overlay_call', 1)
            run.call('_overlay_exit_full')
            assert tuple(bytes(run.dmc[b]) for b in range(11, 16)) == nmi_kept_11_15
            # Re-snapshot degraded state for the SD streaming failure checks below.
            kept_banks = tuple(map(bytes, run.dmc))
            kept_markers = [bytes(run.m[symbols[name]:symbols[name] + size]) for name, size in markers]
            for failure in ('short-open', 'read-tick', 'seek-wrap'):
                if failure == 'short-open':
                    run.files[2] = dat[:wire_start + len(frames[0]) - 1]
                run.open(2)
                if failure == 'read-tick':
                    run.fail_dat = 0x9D
                    run.call('_overlay_call_timed', 2)
                elif failure == 'seek-wrap':
                    for _ in range(47):
                        run.call('_overlay_call_timed', 2)
                    run.fail_dat = 0x9F
                    run.call('_overlay_call_timed', 2)
                wire_map = parse_map(folder / 'SPCTLK11.map')
                assert run.m[wire_map['_earth_ready']] == 0, failure
                preserved()
                run.call('_overlay_call', 1)
                run.call('_overlay_exit_full')
                preserved()
                run.files[2], run.fail_dat = dat, None
            print('Minimum divMMC wire: short open/read failure/wrap seek failure close without revoking caches PASS')
        if count == 32:
            assert run.m[symbols['_dat_ram']] == 2
            # A failed cold DAT read can recover on the next wire open from SD.
            run.m[symbols['_dat_ram']] = run.m[symbols['_wire_bank_ready']] = 0
            run.physical.clear()
            run.open(2)
            assert run.physical and run.m[symbols['_wire_bank_ready']] == 3
            run.physical.clear()
            for _ in range(50):
                run.call('_overlay_call_timed', 2)
            assert not run.physical, 'extended cold failure lost the warm wire cache'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('baseline', type=Path)
    args = parser.parse_args()
    check(args.folder, args.baseline)
