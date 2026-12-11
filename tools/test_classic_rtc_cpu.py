"""Linked DivTIESUS RTC checks; capture port instructions, never real hardware."""
from pathlib import Path
import sys
import tempfile

from test_audit_fixes_cpu import load, jump
from test_autologin_cpu import overlay_entry
from gen_next_nex import parse_map
from test_theme_cpu import execute


def transcript():
    values = [3, 2]
    for index, byte in enumerate((0xa2, 2, 0xa3)):
        if index == 2:
            values += [3, 2]
        for bit in range(7, -1, -1):
            low = (byte >> bit) & 1
            values += [low, low | 2, low]
        values += [1, 3, 1]
    for byte in range(3):
        values += [1, 3, 1] * 8
        values += [1, 3, 1] if byte == 2 else [0, 2, 0]
    values += [0, 2, 3]
    return bytes([0xfc, 0x3b, 0xf8] + [v for a in values for v in (0xfd, 0x3b, a)])


def main():
    folder = Path(sys.argv[1])
    symbols, base = load(folder)
    assert symbols['_time_minute'] == symbols['_time_hour'] + 1
    start, end = symbols['_classic_clock_tick'], symbols['classic_i2c_pulse'] + 11
    for pos in range(start, end - 1):
        if base[pos:pos+2] == b'\xed\x78':
            base[pos:pos+2] = b'\xef\0'  # RST $28 / NOP: IN A,(C)
        elif base[pos:pos+2] == b'\xed\x79':
            base[pos:pos+2] = b'\xf7\0'  # RST $30 / NOP: OUT (C),A
        elif base[pos:pos+2] == b'\xed\x51':
            base[pos:pos+2] = b'\xff\0'  # RST $38 / NOP: OUT (C),D
    jump(base, 0x28, 0x1400)
    jump(base, 0x30, 0x1420)
    jump(base, 0x38, 0x1470)
    jump(base, symbols['_net_pump_rx'], 0x1450)
    jump(base, symbols['_draw_clock'], 0x1460)
    hooks = '''    push hl
    ld hl,($1902)
    ld a,(hl)
    inc hl
    ld ($1902),hl
    pop hl
    ret
    defs $1420-$,0
    push af
    push hl
    ld hl,($1900)
    ld (hl),b
    inc hl
    ld (hl),c
    inc hl
    ld (hl),a
    inc hl
    ld ($1900),hl
    pop hl
    pop af
    ret
    defs $1450-$,0
    ld hl,$1904
    inc (hl)
    ret
    defs $1460-$,0
    ld hl,$1905
    inc (hl)
    ret
    defs $1470-$,0
    push af
    ld a,d
    call $1420
    pop af
    ret
'''
    with tempfile.TemporaryDirectory(prefix='classic-rtc-') as tmp:
        for bound in (0x60, 0x24):
            result = execute(bytearray(base), f'''    ld hl,$3000
    ld d,{bound}
    ld e,0
decode_loop:
    ld (hl),e
    call {symbols['classic_rtc_bcd']}
    ld a,0
    adc a,0
    inc hl
    ld (hl),a
    inc hl
    inc e
    jr nz,decode_loop''', Path(tmp), 'z80', hooks)
            for raw in range(256):
                valid = raw < bound and (raw & 15) < 10
                value, error = result[0x3000+2*raw:0x3002+2*raw]
                assert error == (not valid), (bound, raw)
                if valid:
                    assert value == (raw >> 4)*10 + (raw & 15), (bound, raw)

        def run(raw=(0x56, 0x34, 0x12), *, mask=128, tz=127, ticks=0,
                second=17, hour=12, minute=33, main_ticks=None):
            m = bytearray(base)
            if tz != 127:
                mask = 0  # Numeric !tz clears the cached mask in its cold overlay.
            for key, length in (('_rx_line', 128), ('_ring_buffer', 2048), ('_line_buffer', 128)):
                address = symbols[key]
                m[address:address+length] = b'\xa5' * length
            m[symbols['_pkt_txt']:symbols['_pkt_txt']+2] = b'\x51\x51'
            for key, value in (('_classic_rtc_mask', mask), ('_sntp_tz', tz),
                               ('_time_second', second), ('_time_hour', hour),
                               ('_time_minute', minute)):
                m[symbols[key]] = value
            m[symbols['_tick_accum']:symbols['_tick_accum']+2] = ticks.to_bytes(2, 'little')
            m[0x1900:0x1904] = b'\0\x25\0\x20'
            m[0x2000:0x2018] = bytes((mask if byte & (1 << bit) else 0) | (0x55 & ~mask)
                                        for byte in raw for bit in range(7, -1, -1))
            entry = start
            if main_ticks is not None:
                call = lambda name: b'\xcd' + symbols[name].to_bytes(2, 'little')
                tick_call = m.find(call('_classic_clock_tick'), symbols['_main'])
                stop = m.find(call('_classic_clock_init'), tick_call)
                assert tick_call >= symbols['_main']
                entry = m.rfind(b'\x3a\x78\x5c', symbols['_main'], tick_call)
                assert symbols['_main'] <= entry < tick_call < stop
                m[stop] = 0xc9
                m[symbols['_inbox_draw']] = 0xc9
                m[symbols['_has_other_mention']:symbols['_has_other_mention']+4] = b'\x21\0\0\xc9'
                m[symbols['_tick_accum']:symbols['_tick_accum']+2] = main_ticks.to_bytes(2, 'little')
                m[symbols['_away_reply_cd']] = 5
            result = execute(m, f'    call {entry}', Path(tmp), 'z80', hooks)
            sampled = bool(mask and tz == 127 and (ticks < 50 if main_ticks is None else main_ticks >= 50))
            assert result[0x1904] == (2 if sampled else 0)
            assert int.from_bytes(result[0x1902:0x1904], 'little') == 0x2000 + (24 if sampled else 0)
            actual = result[0x2500:int.from_bytes(result[0x1900:0x1902], 'little')]
            assert actual == (transcript() if sampled else b''), 'I2C transaction changed'
            for key, length in (('_time_second', 1), ('_tick_accum', 2),
                                ('_uptime_minutes', 2), ('_rx_line', 128),
                                ('_ring_buffer', 2048), ('_line_buffer', 128),
                                ('_pkt_txt', 2)):
                address = symbols[key]
                if main_ticks is not None and key in ('_time_second', '_tick_accum', '_uptime_minutes'):
                    continue
                assert result[address:address+length] == m[address:address+length], key
            if main_ticks is not None:
                elapsed, remaining = divmod(main_ticks, 50)
                assert result[symbols['_time_second']] == (second + elapsed) % 60
                assert int.from_bytes(result[symbols['_uptime_minutes']:symbols['_uptime_minutes']+2], 'little') == (second+elapsed)//60
                assert int.from_bytes(result[symbols['_tick_accum']:symbols['_tick_accum']+2], 'little') == remaining
                assert result[symbols['_away_reply_cd']] == max(0, 5-elapsed)
            return result[symbols['_time_hour']], result[symbols['_time_minute']], result[0x1905]

        for mask in (1, 2, 4, 8, 16, 32, 64, 128):
            assert run(mask=mask) == (12, 34, 1)
        assert run(minute=34) == (12, 34, 0)
        assert run((0, 0, 0), hour=23, minute=59, second=0) == (0, 0, 1)
        for raw in ((0x80, 0, 0), (0xff,)*3, (0x60, 0, 0), (0x1a, 0, 0),
                    (0, 0x60, 0), (0, 0x4a, 0), (0, 0, 0x24), (0, 0, 0x1a)):
            assert run(raw) == (12, 33, 0), raw
            assert run(raw, hour=23, minute=59, second=0) == (0, 0, 1), raw
        for kw in (dict(mask=0), dict(tz=1), dict(ticks=50), dict(ticks=254)):
            assert run(**kw) == (12, 33, 0), kw
            assert run(hour=23, minute=59, second=0, **kw) == (0, 0, 1), kw
        assert run(main_ticks=0) == (12, 33, 0)
        assert run(main_ticks=50, second=59) == (12, 34, 1)
        assert run(main_ticks=150, second=59)[:2] == (12, 34)
        assert run(main_ticks=304, second=58)[:2] == (12, 34)
        assert run(main_ticks=50, second=59, tz=1, hour=23, minute=59) == (0, 0, 1)

        for argument, expected in (('+1', (1, 0)), ('+13', (127, 128)), ('', (127, 128))):
            m = bytearray(base)
            entry = overlay_entry(m, folder, symbols, 4, 3)
            for name in ('_sys_puts', '_main_puts', '_main_putc', '_main_newline',
                         '_puts_u8_nolz', '_ui_err', '_overlay_rx_release'):
                m[symbols[name]] = 0xc9
            m[symbols['_sntp_tz']] = 127
            m[symbols['_classic_rtc_mask']] = 128
            address = symbols['_overlay_slot']
            m[address:address+len(argument)+1] = argument.encode()+b'\0'
            result = execute(m, f'    call {entry}', Path(tmp), 'z80', hooks)
            assert (result[symbols['_sntp_tz']], result[symbols['_classic_rtc_mask']]) == expected

        cold = parse_map(folder/'SPCTLK5.map')
        valid = bytes((0x56, 0x34, 0x12, 0x19, 1, 0x10, 0x26))
        for failures in (0, 7, 8):
            m = bytearray(base)
            entry = overlay_entry(m, folder, symbols, 4, 1)
            for name in ('rtc_try_drvapi', 'rtc_try_getdate'):
                m[cold[name]:cold[name]+2] = b'\x37\xc9'
            jump(m, cold['i2c_read_byte'], 0x1400)
            m[symbols['_classic_rtc_mask']] = 128
            m[symbols['_sntp_tz']] = 127
            m[symbols['_sntp_tz_last']] = 1
            m[0x1902:0x1904] = b'\0\x20'
            samples = b'\xff' * (7*failures) + valid
            m[0x2000:0x2000+len(samples)] = samples
            # Only the old cold byte reader is replaced; real validation decides the mask.
            result = execute(m, f'    call {entry}', Path(tmp), 'z80', hooks)
            assert result[symbols['_classic_rtc_mask']] == (1 << failures if failures < 8 else 0)
            assert result[symbols['_sntp_tz']] == (127 if failures < 8 else 1)
            if failures < 8:
                assert result[symbols['_time_hour']:symbols['_time_second']+1] == bytes((12, 34, 56))
    print('Classic RTC: cold mask detection/reset, 512 BCD cases, exact I2C waveform, invalid VL, midnight, fallback, real ticker/catch-up, timers/RX/draft and SP/IX/IY PASS')


if __name__ == '__main__':
    main()
