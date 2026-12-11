"""Linked Classic frame-wait regression and paired chat timing (no hardware I/O).

Usage: HOSTPYTHON tools/test_classic_chat_wait_cpu.py NEW_FOLDER OLD_FOLDER [--same-gate]
Use --gate-only for Spectranext: check FRAMES and explicit frame waits without
the Classic chat/transport fixture.
Timing includes an IM1 frame stub and the real chat renderer, excluding contention,
UART I/O and unrelated main-loop work. The old binary is the negative control;
with --same-gate it already has the frame gate and only parity is checked.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

from test_audit_fixes_cpu import load, string, jump
from test_theme_cpu import fixture, LEGACY, ALTO, execute


def cpu(memory, assembly, directory):
    source, binary = directory/'probe.asm', directory/'probe.bin'
    source.write_text('    org $1000\n    di\n    ld sp,$ff58\n'
                      '    ld ix,$1234\n    ld iy,$5678\n' + assembly +
                      '\n    ld ($1802),sp\n    ld ($1804),ix\n'
                      '    ld ($1806),iy\n    jp 0\n')
    r = subprocess.run(['sjasmplus', '--nologo', '--dirbol', '--raw='+str(binary),
                        str(source)], capture_output=True, text=True, check=True)
    code = binary.read_bytes()
    assert len(code) < 0x400
    memory[0x1000:0x1000+len(code)] = code
    (directory/'in.bin').write_bytes(memory)
    r = subprocess.run(['z88dk-ticks', '-mz80', '-pc', '1000', '-start', '1000',
                        '-end', '0', '-int', '70000', '-counter', '100000000',
                        '-output', str(directory/'out.bin'), str(directory/'in.bin')],
                       capture_output=True, text=True, timeout=60, check=True)
    out = (directory/'out.bin').read_bytes()[:65536]
    assert out[0x1802:0x1808] == bytes.fromhex('58ff34127856'), 'SP/IX/IY or completion'
    return out, int(re.findall(r'\d+', r.stdout)[-1])


class Probe:
    def __init__(self, folder, gate_only=False):
        self.s, self.base = load(folder)
        s, m = self.s, self.base
        call = lambda name: b'\xcd'+s[name].to_bytes(2, 'little')
        gate = bytes.fromhex('3a785c21')+s['_last_frames_lo'].to_bytes(2, 'little')+b'\xbe\xcc'+s['_frame_wait'].to_bytes(2, 'little')
        if gate_only:
            boundary = call('_pane_restore')
            guarded = m.find(gate+boundary, s['_main'])
            plain = m.find(call('_frame_wait')+boundary, s['_main'])
            assert (guarded >= 0) != (plain >= 0), 'linked main-loop wait boundary missing or ambiguous'
            self.conditional = guarded >= 0
            address, length = (guarded, len(gate)) if self.conditional else (plain, 3)
        else:
            dat = (folder/'SPECTALK.DAT').read_bytes()
            lo, hi = s['font_lut'], s.get('_bpe_dict_end', s['bpe_dict'] + 222)
            m[lo:hi] = dat[:hi-lo]
            end = m.find(call('_count_sync_tick'), s['_main'])
            # Extra-row code may separate the parser call from this boundary.
            parser = m.rfind(call('_process_irc_data'), end-128, end)
            assert parser >= 0
            self.service = m.rfind(b'\x3a'+s['_deferred_wrap_active'].to_bytes(2, 'little'), parser-32, parser)
            assert self.service >= 0
            m[end] = 0xc9
            address = m.find(gate, s['_main'], end)
            self.conditional = address >= 0
            length = len(gate) if self.conditional else 3
            if not self.conditional:
                address = m.find(call('_frame_wait'), s['_main'], end)
                assert address >= 0, 'linked frame wait missing'
            m[s['_net_send_byte']:s['_net_send_byte']+2] = b'\xb7\xc9'
            m[s['_in_inkey']:s['_in_inkey']+4] = bytes.fromhex('210000c9')
        self.gate = bytes(m[address:address+length])
        m[0x1400:0x1400+len(self.gate)+1] = self.gate+b'\xc9'
        m[s['_net_pump_rx']] = 0xc9
        # ROM ISR stand-in advances FRAMES and keeps caller registers intact.
        m[0x38:0x38+12] = bytes.fromhex('e52a785c2322785ce1fbed4d')

    def gates(self, directory):
        s, m = self.s, bytearray(self.base)
        jump(m, s['_frame_wait'], 0x1480)
        m[0x1480:0x1485] = bytes.fromhex('21001934c9')  # count frame waits
        m[s['_last_frames_lo']] = 17
        out = execute(m, '''    ld e,0
loop:
    xor a
    ld ($1900),a
    ld a,e
    ld ($5c78),a
    call $1400
    ld a,($1900)
    ld h,$30
    ld l,e
    ld (hl),a
    inc e
    jr nz,loop''', directory, 'z80')
        expected = bytes(int(i == 17) if self.conditional else 1 for i in range(256))
        assert out[0x3000:0x3100] == expected
        assert out[s['_last_frames_lo']] == 17
        for previous, current in ((0, 0), (255, 255), (255, 0), (0, 255), (17, 18)):
            m = bytearray(self.base)
            m[s['_last_frames_lo']] = previous
            m[0x5c78] = current
            out, _ = cpu(m, '''    call $1400
    ld a,i
    jp po,disabled
    ld a,1
    ld ($180a),a
disabled:
''', directory)
            advances = (not self.conditional) or previous == current
            assert out[0x5c78] == (current+advances) % 256
            assert out[0x180a] == 0, 'must return DI'

    def chat(self, directory, theme, timestamps):
        s = self.s
        m = fixture(self.base, s, ALTO if theme == 4 else LEGACY[theme-1], theme)
        for key, value in (('_irc_nick', 'spectalk'), ('_irc_server', 'lab.test'), ('_channels', 'Server')):
            string(m, s[key], value)
        string(m, s['_channels']+32, '#test')
        m[s['_channels']+62] = 1
        m[s['_cur_chan_ptr']:s['_cur_chan_ptr']+2] = (s['_channels']+32).to_bytes(2, 'little')
        for key, value in (('_channel_count', 2), ('_current_channel_idx', 1), ('_connection_state', 3),
                           ('_main_line', 19), ('_show_timestamps', timestamps), ('_time_hour', 12), ('_time_minute', 30)):
            m[s[key]] = value
        data = b''.join(f':Alice!u@lab PRIVMSG #test :seq={i:06d} '.encode()+b'x'*60+b'\r\n' for i in range(10))
        m[s['_ring_buffer']:s['_ring_buffer']+len(data)] = data
        m[s['_rb_head']:s['_rb_head']+2] = len(data).to_bytes(2, 'little')
        out, ticks = cpu(m, f'''loop:
    call $1400
    ld a,($5c78)
    ld ({s['_last_frames_lo']}),a
    call {self.service}
    ld hl,($1800)
    inc hl
    ld ($1800),hl
    ld a,({s['_deferred_wrap_active']})
    or a
    jr nz,loop
    ld hl,({s['_rb_tail']})
    ld de,{len(data)}
    or a
    sbc hl,de
    jr nz,loop''', directory)
        assert out[s['_rx_pos']:s['_rx_pos']+2] == b'\0\0'
        return dict(ticks=ticks, passes=int.from_bytes(out[0x1800:0x1802], 'little'),
                    capacity_Bps=round(len(data)*3500000/ticks, 2)), out[0x4000:0x5b00]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('new', type=Path)
    ap.add_argument('old', type=Path)
    ap.add_argument('--same-gate', action='store_true', help='OLD already has the frame gate: check parity, not the gain')
    ap.add_argument('--gate-only', action='store_true', help='check the linked wait gate without the Classic chat fixture')
    args = ap.parse_args()
    if not args.gate_only:
        assert (args.new/"SPECTALK.DAT").read_bytes() == (args.old/"SPECTALK.DAT").read_bytes(), "frame-wait fix must retain the full DAT resources"
    new, old = Probe(args.new, args.gate_only), Probe(args.old, args.gate_only)
    assert new.conditional and old.conditional == args.same_gate, 'candidate gate or old negative control missing'
    rows = []
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        new.gates(directory)
        old.gates(directory)
        if args.gate_only:
            for probe in (new, old):
                s, m = probe.s, bytearray(probe.base)
                assert '_spxn_rom_held' in s, '--gate-only requires Spectranext'
                for previous, current in ((0, 0), (255, 255), (255, 0), (0, 255), (17, 18)):
                    m[s['_last_frames_lo']] = previous
                    m[0x5c78] = current
                    out, _ = cpu(m, f'    call {s["_net_frame_wait"]}', directory)
                    assert out[0x5c78] == (current + 1) % 256, 'explicit wait was skipped'
                    assert out[s['_last_frames_lo']] == previous
            print('PASS: Spectranext frame gate incl equal/advanced/wrap, DI/SP/IX/IY; explicit net_frame_wait remains unconditional.')
            return
        for theme in range(1, 5):
            for timestamps in (0, 1, 2):
                before, pixels_before = old.chat(directory, theme, timestamps)
                after, pixels_after = new.chat(directory, theme, timestamps)
                assert pixels_before == pixels_after, (theme, timestamps, 'screen changed')
                assert before['passes'] == after['passes'], 'receive service cadence changed'
                assert args.same_gate or after['ticks'] < before['ticks'] * 0.85, (theme, timestamps, before, after)
                rows.append(dict(theme=theme, timestamps=timestamps, old=before, new=after))
    print(json.dumps(rows, indent=2))
    gain = 'same gate on both builds' if args.same_gate else '>=15% fewer modeled cycles'
    print(f'PASS: frame gate incl wrap/idle, DI/SP/IX/IY; 12 identical chat screens, unchanged receive passes, {gain}.')


if __name__ == '__main__':
    main()
