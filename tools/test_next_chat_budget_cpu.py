"""Linked Next scheduler regressions; no hardware. UART/DMA models are explicit.

HOSTPYTHON tools/test_next_chat_budget_cpu.py NEW_FOLDER OLD_FOLDER [--same-budget]
OLD_FOLDER is the diagnostic binary from the single physical run; with --same-budget
it already has the scheduler and every pass trace must match.
"""
import argparse
import json
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import jump, load, string
from test_theme_cpu import ALTO, LEGACY, execute, fixture


def chat(i, text=None):
    if text is None:
        text = f'{i:05d} ' + ''.join(chr(33 + (i + j) % 90) for j in range(100))
    return f':rtc!u@lab PRIVMSG #rtctest :{text}\r\n'


class Probe:
    def __init__(self, folder):
        self.s, self.base = load(folder)
        s = self.s
        dat = (folder / 'SPECTALK.DAT').read_bytes()
        lo, hi = s['font_lut'], s.get('_bpe_dict_end', s['bpe_dict'] + 222)
        self.base[lo:hi] = dat[:hi-lo]
        call = lambda name: b'\xcd' + s[name].to_bytes(2, 'little')
        end = self.base.find(call('_count_sync_tick'), s['_main'])
        assert end > s['_main']
        if self.base[end-3:end] == call('_process_irc_data'):
            # Older main has a branch preceding this same call.
            old = self.base.rfind(b'\x3a' + s['_deferred_wrap_active'].to_bytes(2, 'little'),
                                 max(s['_main'], end-24), end)
            self.entry = old if old >= 0 else end-3
        else:
            raise AssertionError('main receive service boundary changed')
        self.base[end] = 0xc9
        self.parse_call = self.base.find(call('_parse_irc_message'), s['_process_irc_data'])
        assert 0 <= self.parse_call-s['_process_irc_data'] < 1024
        # The diagnostic-only hook is removed with its callee stack cleanup.
        if '_rtc_diag_wall' in s:
            self.base[s['_overlay_exec']:s['_overlay_exec']+4] = b'\xe1\xd1\xe9\xc9'

    def memory(self, lines, theme=1):
        s = self.s
        m = fixture(self.base, s, ALTO if theme == 4 else LEGACY[theme-1], theme)
        m[s['_next_uart_status']:s['_next_uart_status']+2] = b'\xaf\xc9'
        m[s['_ay_uart_send']:s['_ay_uart_send']+2] = b'\xb7\xc9'
        # ticks does not implement zxnDMA: preserve real screen copy geometry.
        m[s['smz_copy16n']:s['smz_copy16n']+3] = b'\xed\xb0\xc9'
        for name, value in (('_irc_nick', 'RTCTest'), ('_irc_server', 'lab.test'),
                            ('_channels', 'Server')):
            string(m, s[name], value)
        string(m, s['_channels']+32, '#rtctest')
        m[s['_channels']+62] = 1
        m[s['_cur_chan_ptr']:s['_cur_chan_ptr']+2] = (s['_channels']+32).to_bytes(2, 'little')
        for name, value in (('_channel_count', 2), ('_current_channel_idx', 1),
                            ('_connection_state', 3), ('_main_line', 19),
                            ('_show_timestamps', 1), ('_time_hour', 9), ('_time_minute', 58)):
            m[s[name]] = value
        data = ''.join(lines).encode('ascii')
        assert len(data) < 2048
        m[s['_ring_buffer']:s['_ring_buffer']+len(data)] = data
        m[s['_rb_head']:s['_rb_head']+2] = len(data).to_bytes(2, 'little')
        return m

    def run(self, memory, *, key_after=255, once=False, busy_uart=False, arrivals=b''):
        s, m = self.s, bytearray(memory)
        reader, row = s['_try_read_line_nodrain'], s['_deferred_wrap_step']
        m[reader:reader+4] = self.base[reader:reader+4]
        m[row:row+3] = self.base[row:row+3]
        if m[reader:reader+2] == b'\xed\x5b':
            reader_first, reader_rest = f"ld de,({s['_rb_tail']})", reader+4
        else:
            assert m[reader] == 0x2a
            reader_first, reader_rest = f"ld hl,({s['_rx_pos']})", reader+3
        assert m[row] == 0x3a
        jump(m, reader, 0x1400)
        jump(m, row, 0x1440)
        jump(m, s['_in_inkey'], 0x1480)
        m[self.parse_call+1:self.parse_call+3] = (0x14e0).to_bytes(2, 'little')
        if busy_uart:
            jump(m, s['_next_uart_status'], 0x14a0)
        # Stream source stays outside screen, resident and diagnostic overlay.
        assert len(arrivals) <= 0x4000-0x2000
        m[0x2000:0x2000+len(arrivals)] = arrivals
        extra = f'''
    ld a,({s['_deferred_wrap_active']})
    or a
    jp nz,0
    push hl
    ld hl,$1811
    inc (hl)
    pop hl
    {reader_first}
    jp {reader_rest}
    defs $1440-$,0
    push af
    push hl
    ld hl,$1810
    inc (hl)
    pop hl
    pop af
    ld a,({s['_deferred_wrap_active']})
    jp {row+3}
    defs $1480-$,0
    ld a,($1810)
    cp {key_after}
    ld hl,0
    ret c
    ld hl,12
    ret
    defs $14a0-$,0
    push hl
    ld hl,($1812)
    inc hl
    ld ($1812),hl
    pop hl
    ld a,1
    ret
    defs $14e0-$,0
    push hl
    ld hl,$181a
    inc (hl)
    pop hl
    jp {s['_parse_irc_message']}
'''
        body = f'''
    ld hl,$1a00
    ld ($180a),hl
    ld hl,$2000
    ld ($1814),hl
frame:
    xor a
    ld ($1810),a
    ld ($1811),a
'''
        if arrivals:
            # A deterministic host-rate model, 61 bytes/frame = 3050 B/s at 50Hz.
            # Uses the real rb_push; it is not a hardware FIFO simulation.
            body += f'''
    ld b,61
arrive:
    push bc
    ld hl,($1814)
    ld de,{0x2000+len(arrivals)}
    or a
    sbc hl,de
    jr z,arrived
    add hl,de
    ld a,(hl)
    inc hl
    ld ($1814),hl
    ld l,a
    call {s['_rb_push']}
arrived:
    pop bc
    djnz arrive
'''
        body += f'''
    call {self.entry}
    ld hl,$1808
    inc (hl)
    ld a,(hl)
    cp 220
    jp nc,0
    ld hl,($180a)
    ld de,({s['_rb_tail']})
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld a,($1810)
    ld (hl),a
    inc hl
    ld a,($1811)
    ld (hl),a
    inc hl
    ld ($180a),hl
'''
        if not once:
            if arrivals:
                body += f'''
    ld hl,($1814)
    ld de,{0x2000+len(arrivals)}
    or a
    sbc hl,de
    jr nz,frame
'''
            body += f'''
    ld a,({s['_deferred_wrap_active']})
    or a
    jr nz,frame
    ld hl,({s['_rb_head']})
    ld de,({s['_rb_tail']})
    or a
    sbc hl,de
    jr nz,frame
'''
        with tempfile.TemporaryDirectory(prefix='next-chat-cpu-') as tmp:
            out = execute(m, body, Path(tmp), 'z80n', extra, cycles=90000000)
        n = out[0x1808]
        trace = [dict(tail=int.from_bytes(out[0x1a00+i*4:0x1a02+i*4], 'little'),
                      rows=out[0x1a02+i*4], reads=out[0x1a03+i*4]) for i in range(n)]
        return bytearray(out[:65536]), trace


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('new', type=Path)
    ap.add_argument('old', type=Path)
    ap.add_argument('--output', type=Path)
    ap.add_argument('--same-budget', action='store_true', help='OLD already has the scheduler: traces must match')
    args = ap.parse_args()
    new, old = Probe(args.new), Probe(args.old)
    cases = {
        'original': [chat(i) for i in range(12)],
        'spaced': [chat(i, f'{i:05d} '+('abcde '*16)+'abcd') for i in range(12)],
        'short': [chat(i, f'{i:05d} hello') for i in range(40)],
        'long': [chat(i, f'{i:05d} '+'x'*450) for i in range(3)],
        'mixed': [line for i in range(8) for line in
                  (f':lab.test 372 RTCTest :- motd {i}\r\n', 'PING :check\r\n', chat(i))],
    }
    report = {}
    for name, lines in cases.items():
        before, bt = old.run(old.memory(lines))
        after, at = new.run(new.memory(lines))
        assert (at == bt) if args.same_budget else (len(at) < len(bt)), (name, len(bt), len(at))
        assert max(x['rows'] for x in at) <= 4, (name, at)
        assert after[0x4000:0x5b00] == before[0x4000:0x5b00], ('visible output changed', name)
        report[name] = dict(old_passes=len(bt), new_passes=len(at), trace=at)
    assert args.same_budget or report['original']['old_passes'] == 48

    # Low backlog and held keys preserve the old row/parse cadence and pixels.
    for lines, key in (([chat(0)], 255), (cases['original'], 0)):
        before, bt = old.run(old.memory(lines), key_after=key)
        after, at = new.run(new.memory(lines), key_after=key)
        assert at == bt, ('low/key-held cadence', key, bt, at)
        assert after[0x4000:0x5b00] == before[0x4000:0x5b00]
    _, trace = new.run(new.memory(cases['original']), key_after=1, once=True)
    assert trace[0]['rows'] == 1, 'key arriving during wrap did not yield'
    # Synchronous traffic still gets exactly one parser budget per outer pass.
    controls, trace = new.run(new.memory(['PING :x\r\n'] * 200), once=True)
    assert controls[0x181a] == trace[0]['reads'] == 32, 'parser budget multiplied'
    assert trace[0]['rows'] == 0
    report['synchronous_budget'] = dict(parsed=controls[0x181a], passes=1)

    # The actual resident drain executes against an always-ready status model;
    # all port reads/ring-full checks remain, instead of a constant-cost RET.
    busy, trace = new.run(new.memory(cases['original']), busy_uart=True, once=True)
    assert trace[0]['rows'] == 4
    status_reads = int.from_bytes(busy[0x1812:0x1814], 'little')
    assert status_reads >= 255, 'busy-UART case did not exercise the real drain budget'
    report['busy_uart'] = dict(status_reads=status_reads, rows=trace[0]['rows'],
                               scope='Actual resident drain with always-ready status and emulated input port')

    # A pending long message must progress with an empty ring or after disconnect.
    pending, _ = new.run(new.memory(cases['long']), once=True)
    s = new.s
    assert pending[s['_deferred_wrap_active']]
    pending[s['_rb_tail']:s['_rb_tail']+2] = pending[s['_rb_head']:s['_rb_head']+2]
    for modal, connected in ((0, 3), (0, 0), (1, 3)):
        m = bytearray(pending)
        m[s['_overlay_mode']], m[s['_connection_state']] = modal, connected
        after, trace = new.run(m, once=True)
        assert trace[0]['rows'] == (0 if modal else 1)
        assert trace[0]['reads'] == 0

    # Sustained arrivals at the observed host rate; finite ring loss is observable.
    stream = ''.join(chat(i) for i in range(50)).encode('ascii')
    after, trace = new.run(new.memory([]), arrivals=stream)
    assert after[0x181a] == 50, ('stream message count', after[0x181a])
    assert after[s['_rx_overflow']] == 0
    assert after[s['_search_data_lost']] == 0, 'stream overflowed software ring'
    before, _ = old.run(old.memory([]), arrivals=stream)
    assert args.same_budget or before[0x181a] < 50, 'negative control did not reproduce stream loss'
    report['stream'] = dict(bytes=len(stream), passes=len(trace), bytes_per_frame=61,
                            old_messages=before[0x181a], new_messages=after[0x181a],
                            scope='3050 B/s at 50 Hz; software ring model, not physical FIFO or cycle timing')
    print(json.dumps(report, indent=2))
    if args.output:
        args.output.write_text(json.dumps(report, indent=2)+'\n')
    print('Next chat scheduler: budgets, original pixels, key response and live rx_line ownership PASS')


if __name__ == '__main__':
    main()
