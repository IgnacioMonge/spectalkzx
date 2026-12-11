"""Linked normal Next RTC reader/ticker tests; firmware and unrelated I/O stubbed."""
from pathlib import Path
import sys
import tempfile

from test_audit_fixes_cpu import abi, execute, jump, load, string
from test_autologin_cpu import overlay_entry
from test_next_chat_budget_cpu import Probe, chat
from test_theme_cpu import execute as screen_execute


DATE = ((2026 - 1980) << 9) | (10 << 5) | 19


def firmware(hour=12, minute=34, second=56, *, date=DATE, carry=False,
             dos_second=56, counter=0x4210, sentinel=0x4212):
    packed = (hour << 11) | (minute << 5) | ((dos_second if second == 255 else second) // 2)
    return f'''
ld ({sentinel}),hl
ld hl,{counter}
inc (hl)
ld hl,$5b00
ld de,$5b01
ld bc,255
ld (hl),$a5
ldir
ld bc,{date}
ld de,{packed}
ld h,{second}
ld ix,$abcd
ld iy,$cdef
ei
{'scf' if carry else 'or a'}
ret
'''


def main():
    folder = Path(sys.argv[1])
    s, base = load(folder)
    assert '_rtc_diag_wall' not in s, 'test the normal production binary'
    jump(base, s['_next_rtc_getdate'], 0x4300)

    def byte(m, name, value):
        m[s[name]] = value

    def word(m, name, value):
        m[s[name]:s[name]+2] = value.to_bytes(2, 'little')

    def initial():
        m = bytearray(base)
        for name, value in (('_time_hour', 12), ('_time_minute', 33),
                            ('_time_second', 59), ('_rtc_seconds', 17)):
            byte(m, name, value)
        word(m, '_tick_accum', 777)
        word(m, '_uptime_minutes', 0x1234)
        word(m, '_pkt_txt', 0x5151)
        string(m, s['_rx_line'], 'live partially received IRC line')
        return m

    with tempfile.TemporaryDirectory(prefix='next-rtc-cpu-') as tmp:
        directory = Path(tmp)

        def reader(m, **kw):
            out = execute(bytearray(m), f'''call {s['_next_rtc_poll']}
ld ($4200),hl
ld a,i
push af
pop hl
ld ($4202),hl''', firmware(**kw), directory, 'z80n')
            abi(out)
            assert not out[0x4202] & 4, 'reader must return DI'
            assert out[0x4213] == 255, 'H sentinel not supplied to firmware'
            assert out[s['_input_cache_char']:s['_input_cache_char']+128] == b'\xff'*128
            for name, size in (('_time_second', 1), ('_tick_accum', 2),
                               ('_uptime_minutes', 2), ('_pkt_txt', 2), ('_rx_line', 40)):
                assert out[s[name]:s[name]+size] == m[s[name]:s[name]+size], name
            return bytearray(out[:65536])

        m = initial()
        out = reader(m)
        assert out[0x4200:0x4202] == b'\x03\0'
        assert (out[s['_time_hour']], out[s['_time_minute']], out[s['_rtc_seconds']]) == (12, 34, 56)
        out = reader(out, second=57)
        assert out[0x4200:0x4202] == b'\x01\0'
        assert out[s['_rtc_seconds']] == 57
        out = reader(out, hour=13, second=58)
        assert out[0x4200:0x4202] == b'\x03\0' and out[s['_time_hour']] == 13
        out = reader(m, second=255, dos_second=58)
        assert out[s['_rtc_seconds']] == 58
        failures = [dict(carry=True), dict(hour=24), dict(minute=60),
                    dict(second=60), dict(second=254), dict(second=255, dos_second=60),
                    dict(date=0), dict(date=(43 << 9) | 33), dict(date=(56 << 9) | 33),
                    dict(date=(46 << 9) | 1), dict(date=(46 << 9) | (13 << 5) | 1),
                    dict(date=(46 << 9) | (10 << 5))]
        for kw in failures:
            out = reader(m, **kw)
            assert out[0x4200:0x4202] == b'\0\0', kw
            for name in ('_time_hour', '_time_minute', '_rtc_seconds'):
                assert out[s[name]] == m[s[name]], (kw, name)

        # Cold seed and !tz rtc share this entry; both initialize wall phase.
        seed = initial()
        entry = overlay_entry(seed, folder, s, 4, 1)
        jump(seed, s['_next_rtc_drvapi'], 0x4300)
        byte(seed, '_sntp_tz', 127)
        out = execute(seed, f'call {entry}', firmware(), directory, 'z80n')
        abi(out)
        assert out[s['_rtc_seconds']] == out[s['_time_second']] == 56

        call = lambda name: b'\xcd' + s[name].to_bytes(2, 'little')
        threshold = base.find(call('_next_clock_second'), s['_main'])
        start = base.rfind(b'\x3a\x78\x5c', s['_main'], threshold)
        end = base.find(call('_classic_clock_init'), threshold)
        assert s['_main'] <= start < threshold < end

        def tick(*, ticks=3200, phase=59, software_second=59, tz=127,
                 modal=0, draft=0, active=0, disconnected=False,
                 wall_hour=12, wall_minute=34, **kw):
            m = initial()
            m[end] = 0xc9
            jump(m, s['_next_clock_second'], 0x4500)
            jump(m, s['_net_pump_rx'], 0x4600)
            jump(m, s['_draw_clock'], 0x4700)
            m[s['_inbox_draw']] = 0xc9
            m[s['_has_other_mention']:s['_has_other_mention']+4] = b'\x21\0\0\xc9'
            for name, value in (('_sntp_tz', tz), ('_overlay_mode', modal),
                                ('_line_len', draft), ('_rtc_seconds', phase),
                                ('_time_second', software_second), ('_time_hour', wall_hour),
                                ('_time_minute', wall_minute),
                                ('_deferred_wrap_active', active), ('_away_reply_cd', 5),
                                ('_connection_state', 0 if disconnected else 3)):
                byte(m, name, value)
            string(m, s['_line_buffer'], 'draft sentinel')
            word(m, '_tick_accum', ticks)
            extra = firmware(**kw) + '''
defs $4500-$,0
ld hl,3200
ret
defs $4600-$,0
ld hl,$4211
inc (hl)
ret
defs $4700-$,0
ld hl,$4214
inc (hl)
ret
'''
            out = execute(m, f'call {start}', extra, directory, 'z80n', cycles=3000000)
            abi(out)
            assert out[s['_line_buffer']:s['_line_buffer']+15] == m[s['_line_buffer']:s['_line_buffer']+15]
            assert out[s['_pkt_txt']:s['_pkt_txt']+2] == b'\x51\x51'
            elapsed, remaining = divmod(ticks, 3200)
            assert out[s['_time_second']] == (software_second + elapsed) % 60
            assert int.from_bytes(out[s['_uptime_minutes']:s['_uptime_minutes']+2], 'little') == 0x1234 + (software_second + elapsed)//60
            assert int.from_bytes(out[s['_tick_accum']:s['_tick_accum']+2], 'little') == remaining
            assert out[s['_away_reply_cd']] == max(0, 5-elapsed)
            return out

        out = tick(second=59)
        assert (out[s['_time_minute']], out[s['_rtc_seconds']], out[0x4214]) == (34, 59, 0)
        out = tick(minute=35, second=0)
        assert (out[s['_time_minute']], out[s['_rtc_seconds']], out[0x4214]) == (35, 0, 1)
        for kw in (dict(modal=1), dict(modal=2), dict(draft=5)):
            out = tick(**kw)
            assert out[0x4210] == out[0x4211] == 0, kw
            assert (out[s['_time_minute']], out[s['_rtc_seconds']], out[0x4214]) == (35, 0, 1)
        out = tick(carry=True)
        assert (out[s['_time_minute']], out[s['_rtc_seconds']], out[0x4210]) == (35, 0, 1)
        assert out[0x4214] == 1
        out = tick(wall_hour=23, wall_minute=59, carry=True)
        assert out[s['_time_hour']] == out[s['_time_minute']] == out[s['_rtc_seconds']] == 0
        out = tick(wall_hour=23, wall_minute=59, hour=0, minute=0, second=0)
        assert out[s['_time_hour']] == out[s['_time_minute']] == 0 and out[0x4214] == 1
        out = tick(tz=1)
        assert out[0x4210] == 0 and out[s['_time_minute']] == 35
        out = tick(ticks=9607, software_second=58, second=7)
        assert out[0x4210] == 1 and out[0x4211] == 2 and out[s['_rtc_seconds']] == 7
        out = tick(ticks=0)
        assert out[0x4210] == out[0x4214] == 0
        for kw in (dict(active=0x81), dict(disconnected=True)):
            out = tick(**kw)
            assert out[0x4210] == 1 and out[0x4211] == 2, kw

        # Resume real Alto nickname inversion after hostile firmware trashed Printer RAM.
        probe = Probe(folder)
        pending, _ = probe.run(probe.memory([chat(0, 'RTCTest ' * 35)], theme=4), once=True)
        assert pending[s['_deferred_wrap_active']] & 0x80
        control, _ = probe.run(pending)
        jump(pending, s['_next_rtc_getdate'], 0x1400)
        hostile = firmware(hour=9, minute=58, counter=0x1800, sentinel=0x1802)
        poisoned = screen_execute(pending, f"    call {s['_next_rtc_poll']}", directory, 'z80n',
                                  '\n'.join('    '+line for line in hostile.splitlines()),
                                  cycles=3000000)
        candidate, _ = probe.run(bytearray(poisoned[:65536]))
        assert candidate[0x4000:0x5b00] == control[0x4000:0x5b00], 'deferred mention pixels changed'

    print('Next RTC: 0/1/3 results, invalid dates/times, DOS seconds, hostile firmware/ABI/DI/cache, cold seed, timer phase, one poll per catch-up, input/modal gates, busy/idle RX and resumed mention pixels PASS')


if __name__ == '__main__':
    main()
