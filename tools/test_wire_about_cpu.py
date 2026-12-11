"""Linked Classic/Spectranext line-only ABOUT: exact pixels, failures and CPU cost.

Storage calls are simulated; reported T-states exclude firmware latency/contention.
"""
import argparse
import json
from pathlib import Path

from gen_overlay_defs import parse_map
from mockup_wireframe import COUNT, X, Y, address, globe
from test_about_animation_rx_cpu import AnimatedAbout
from test_about_cadence_cpu import TimedAbout
from test_classic_earth_ram_cpu import BankedEarth, DivmmcEarth, PreloadedEarth, title_128k
from test_theme_cpu import ALTO, LEGACY
from wire_earth import assets, plan_128_cache


class Measured(AnimatedAbout):
    call, step, now = TimedAbout.call, TimedAbout.step, TimedAbout.now

    def __init__(self, *args, **kwargs):
        self.ticks = self.slice_start = self.slice_budget = 0
        super().__init__(*args, **kwargs)


def raster(run):
    return bytes(run.m[0x4000 + address(X + x * 8, Y + y)]
                 for y in range(80) for x in range(10))


def dat_memory(run):
    return b''.join(bytes(run.banks[n]) for n in (1, 3, 7))


def startup_entry(run, entry=5):
    run.arrival = b''
    code = bytes((0x21, 10, entry, 0xE5, 0xCD)) + run.s['_overlay_exec'].to_bytes(2, 'little') + b'\xC9'
    run.m[0x1800:0x1800 + len(code)] = code
    run.s['startup_probe'] = 0x1800
    run.call('startup_probe')


def check_128_preparation(folder, frames, tail, patches):
    wire_map = parse_map(folder / 'SPCTLK11.map')
    raw_frames, _, _ = assets()
    offsets = [tail + 4 * len(raw_frames[0])]
    for patch in patches:
        offsets.append(offsets[-1] + len(patch))
    boot = PreloadedEarth(folder, 2)
    original = boot.files[2]
    slots, _ = plan_128_cache(offsets, len(original))
    startup_entry(boot, 4)
    assert boot.m[wire_map['_wire_bank_ready']] == 1
    assert boot.m[wire_map['_earth_ready']] == boot.m[wire_map['_frame_idx']] == 0
    expanded = dat_memory(boot)
    assert expanded[:offsets[0]] == original[:offsets[0]]
    assert expanded[offsets[-1]:len(original)] == original[offsets[-1]:]
    assert all(expanded[at:at + 608] == raw_frames[n] for n, at in enumerate(slots))
    startup_entry(boot, 4)
    assert dat_memory(boot) == expanded, 'second startup header expanded again'
    assert boot.dat_sd == [], 'startup preparation used SD for DAT'

    # A bad late patch has already consumed writable source slots. Reopening
    # must read the intact SD file rather than the partially expanded DAT RAM.
    broken = PreloadedEarth(folder, 2)
    bad_at, bad_end = offsets[40:42]
    damaged = bytes([127]) * (bad_end - bad_at - 1) + b'\0'
    for n, value in enumerate(damaged, bad_at):
        broken.banks[(1, 3, 7)[n // 16384]][n % 16384] = value
    broken.open()
    assert broken.m[broken.s['_dat_ram']] == broken.m[wire_map['_wire_bank_ready']] == 0
    assert broken.m[wire_map['_earth_ready']] == 0
    assert dat_memory(broken)[:offsets[0]] == original[:offsets[0]]
    assert dat_memory(broken)[offsets[-1]:len(original)] == original[offsets[-1]:]
    broken.reopen()
    for n in range(50):
        assert raster(broken) == frames[max(0, n - 1) % COUNT]
        broken.call('_overlay_call_timed', 2)
    assert broken.dat_sd, 'late failure did not restore direct SD fallback'

    extended = PreloadedEarth(folder, 2)
    extra = b'\nExtended HELP remains readable.\n'
    extended.files[2] += extra
    for n, bank in enumerate((1, 3, 7)):
        chunk = extended.files[2][n * 16384:(n + 1) * 16384]
        extended.banks[bank][:len(chunk)] = chunk
    extended.word(extended.s['_dat_len'], len(extended.files[2]))
    unchanged = dat_memory(extended)
    extended.open()
    assert extended.m[wire_map['_wire_bank_ready']] == 0, 'extended DAT expanded into HELP'
    for n in range(50):
        assert raster(extended) == frames[max(0, n - 1) % COUNT]
        extended.call('_overlay_call_timed', 2)
    assert dat_memory(extended) == unchanged and extended.dat_sd == []
    extended.call('_esx_fseek_set', len(original))
    scratch = extended.s['_rx_line']
    extended.word(extended.s['_esx_buf'], scratch)
    extended.word(extended.s['_esx_count'], len(extra))
    extended.call('_esx_fread')
    assert bytes(extended.m[scratch:scratch + len(extra)]) == extra
    print('128K cold expansion: exact cached frames, two startup headers, decoder-free ticks, late-error SD recovery, appended HELP preserved PASS')


def check(folder, baseline):
    frames = [globe(n).tobytes() for n in range(COUNT)]
    packed, _, _ = assets()
    dat = (folder / 'SPECTALK.DAT').read_bytes()
    from wire_earth import wire_masks
    from about_earth_polish import encode_delta
    masks = wire_masks(packed)
    patches = [encode_delta(masks[n % 4], frame) for n, frame in enumerate(packed)]
    compact_wire = b''.join(masks + patches)
    if compact_wire in dat:
        tail = dat.index(compact_wire)
        wire_size = len(compact_wire)
    else:
        tail = dat.index(b''.join(packed))
        wire_size = sum(map(len, packed))
    assert wire_size <= sum(map(len, packed))
    result = {}
    for theme in range(1, 5):
        run = Measured(folder, theme)
        old = Measured(baseline, theme) if theme in (1, 3) else None
        initial = bytes(run.m[0x4000:0x5B00])
        costs, reads = [], []
        for frame in range(50):
            if old:
                assert bytes(run.m[0x4000:0x5B00]) == bytes(old.m[0x4000:0x5B00]), (theme, frame, 'legacy image changed')
                old.call('_overlay_call_timed', 2)
            else:
                assert raster(run) == frames[max(0, frame - 1) % COUNT], (theme, frame, 'line pixels/trails')
                mask = bytearray(run.m[0x4000:0x5B00])
                for y in range(80):
                    for x in range(10):
                        at = address(X + x * 8, Y + y)
                        mask[at] = initial[at]
                assert bytes(mask) == initial, (theme, frame, 'background/logo/attributes changed')
                attr = 0x44 if theme == 2 else 0x38
                assert all(run.m[0x5800 + y * 32 + x] == attr for y in range(3, 13) for x in range(11, 21))
            start = len(run.reads)
            costs.append(run.call('_overlay_call_timed', 2))
            reads.append(sum(n for handle, _, n in run.reads[start:] if handle == 2))
            assert run.m[run.ovl['_earth_ready']] == 1
        result[theme] = dict(min_t=min(costs), max_t=max(costs), mean_t=sum(costs)/len(costs),
                             dat_bytes_per_tick=sorted(set(reads)))

    # Reuse one process across themes: no zero-filled overlay workspace assumed.
    run = Measured(folder, 1)
    for theme in (2, 3, 4, 2):
        run.call('_overlay_call', 1)
        run.call('_overlay_exit_full')
        run.m[run.s['_current_theme']] = theme
        run.m[run.s['_theme_attrs']:run.s['_theme_attrs'] + 20] = (*LEGACY, ALTO)[theme - 1][:20]
        run.ovl = parse_map(folder / ('SPCTLK11.map' if theme in (2, 4) else 'SPCTLK2.map'))
        run.call('_sys_about')
        assert run.m[run.ovl['_earth_ready']] == 1
        if theme in (2, 4):
            assert raster(run) == frames[0]

    for theme in (2, 4):
        run = Measured(folder, theme)
        run.call('_overlay_call', 1)
        run.files[1] = run.files[1][:-1]  # Short final SPCTLK11 payload.
        run.call('_sys_about')
        assert run.m[run.s['_overlay_mode']] == 0, 'partial wire overlay executed'
        run.waiting.extend(b'PING :failed-overlay\r\n')
        for _ in range(20):
            run.call('_process_irc_data')
        assert run.sent == b'PONG irc.test :failed-overlay\r\n'
        for failure in ('first-read', 'tick-read', 'wrap-seek'):
            run = Measured(folder, theme)
            if failure == 'first-read':
                run.call('_overlay_call', 1)
                run.files[2] = run.files[2][:tail + len(packed[0]) - 1]
                run.call('_sys_about')
            elif failure == 'tick-read':
                run.failure = 'dat-read'
                run.call('_overlay_call_timed', 2)
                before = raster(run)
                run.call('_overlay_call_timed', 2)
                assert raster(run) == before == frames[0], 'partial frame displayed'
            else:
                for _ in range(47):
                    run.call('_overlay_call_timed', 2)
                run.hooks[run.s['_esx_fseek_set']] = lambda: setattr(run.machine, 'hl', 0)
                run.call('_overlay_call_timed', 2)
            assert run.m[run.ovl['_earth_ready']] == 0, (theme, failure)
            run.waiting.extend(b'PING :failed-frame\r\n')
            run.receive()
            assert run.sent == b'PONG irc.test :failed-frame\r\n'
            run.call('_overlay_call', 1)
            run.call('_overlay_exit_full')
    if run.kind == 'classic':
        patch_at = tail + 4 * len(packed[0]) + len(patches[0])
        for malformed in (bytes([127]) * (len(patches[1]) - 1) + b'\0',
                          bytes([1]) * len(patches[1]),
                          bytes([255]) * len(patches[1])):
            broken = Measured(folder, 2)
            damaged = bytearray(broken.files[2])
            damaged[patch_at:patch_at + len(malformed)] = malformed
            broken.files[2] = bytes(damaged)
            start = broken.ovl['_earth_frame_buffer']
            guards = bytes((broken.m[start - 1], broken.m[start + len(packed[0])]))
            broken.call('_overlay_call_timed', 2)
            assert broken.m[broken.ovl['_earth_ready']] == 0, 'malformed patch stayed active'
            assert bytes((broken.m[start - 1], broken.m[start + len(packed[0])])) == guards
            assert raster(broken) == frames[0], 'malformed patch was presented'
        is_128 = '_ovl_bank_ok' in run.s
        cached_targets = (PreloadedEarth(folder, 1),) if is_128 else (DivmmcEarth(folder),)
        for cached in cached_targets:
            cached.open()
            if isinstance(cached, DivmmcEarth):
                snapshot = lambda: {n: bytes(v[0x1800:]) for n, v in cached.dmc.items()}
            else:
                snapshot = lambda: (bytes(cached.banks[4]), bytes(cached.banks[6][:0x1000]),
                                    bytes(cached.banks[6][0x1800:]))
            before = snapshot()
            for theme in (2, 4, 1):
                cached.m[cached.s['_current_theme']] = theme
                cached.m[cached.s['_theme_attrs']:cached.s['_theme_attrs'] + 20] = (*LEGACY, ALTO)[theme - 1][:20]
                cached.reopen()
                if theme == 2 and isinstance(cached, PreloadedEarth):
                    sp11_cache = bytes(cached.banks[6][0x1000:0x1800])
                elif theme == 4 and isinstance(cached, PreloadedEarth):
                    assert bytes(cached.banks[6][0x1000:0x1800]) == sp11_cache
                if theme in (2, 4):
                    assert raster(cached) == frames[0]
                    if not isinstance(cached, DivmmcEarth):
                        sd = Measured(folder, theme)
                        title_128k(sd, cached, theme)
                first = len(cached.reads)
                decoder_stops = []
                if isinstance(cached, PreloadedEarth) and theme in (2, 4):
                    wire_map = parse_map(folder / 'SPCTLK11.map')
                    assert cached.m[wire_map['_wire_bank_ready']] == 1
                    def decoder_called():
                        raise AssertionError('128K tick entered the wire decoder')
                    for name in ('wire_load_frame', 'earth_validate_delta', 'earth_apply_delta'):
                        at = wire_map[name]
                        cached.hooks[at] = decoder_called
                        cached.machine.set_breakpoint(at)
                        decoder_stops.append(at)
                for frame in range(50):
                    if theme in (2, 4):
                        assert raster(cached) == frames[max(0, frame - 1) % COUNT]
                    cached.call('_overlay_call_timed', 2)
                expected_reads = (100 if theme in (2, 4) else 50) if isinstance(cached, DivmmcEarth) else 0
                assert len(cached.reads) - first == expected_reads, (theme, len(cached.reads) - first, expected_reads)
                assert snapshot() == before, 'wire cache changed a protected tail or 128K overlay bank'
                if isinstance(cached, PreloadedEarth):
                    assert cached.dat_sd == [], 'preloaded DAT fell through to SD'
                for at in decoder_stops:
                    del cached.hooks[at]
                    cached.machine.clear_breakpoint(at)
        if is_128:
            check_128_preparation(folder, frames, tail, patches)
        else:
            wire_map = parse_map(folder / 'SPCTLK11.map')
            dmc = DivmmcEarth(folder, 2)
            dmc.run(b'')
            dmc.call('_overlay_call', 1)
            dmc.call('_overlay_exit_full')
            startup_entry(dmc, 4)
            assert dmc.m[dmc.s['_dmc_bank_ok']] & 2
            cat_size = wire_map['MM_DMC_CAT_SIZE']
            areas = ((14, wire_map['MM_DMC_CAT_DAT'], cat_size),
                     (13, wire_map['_cmd_dat_base'] & 0xFF00, wire_map['_cmd_dat_chunks'] * (cat_size // 3)))
            for bank, start, size in areas:
                assert dmc.dmc[bank][0x1800:0x1800 + size] == dmc.files[2][start:start + size]
    print(json.dumps(result, indent=2))
    print('PASS: exact 48 line frames/wrap, unchanged themes 1/3, stable background, reopen, short reads/seek failure, PONG and exit; HW PENDING')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('baseline', type=Path)
    args = parser.parse_args()
    check(args.folder, args.baseline)
