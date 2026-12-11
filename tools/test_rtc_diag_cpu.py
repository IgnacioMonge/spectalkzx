"""Linked Next diagnostic checks. Only RTC firmware, UART output and drawing are stubbed."""
from pathlib import Path
import sys
import tempfile

from test_audit_fixes_cpu import abi, execute, jump, load, string
from test_autologin_cpu import overlay_entry
from rtc_single_run import PREFIX, checksum


def main():
    folder = Path(sys.argv[1])
    symbols, baseline = load(folder)
    entry = overlay_entry(baseline, folder, symbols, 4, 6)
    jump(baseline, symbols['_uart_send_string'], 0x4300)
    jump(baseline, symbols['_next_rtc_getdate'], 0x4400)
    jump(baseline, symbols['_draw_clock'], 0x4500)
    date = ((2026 - 1980) << 9) | (10 << 5) | 19

    with tempfile.TemporaryDirectory(prefix='rtc-diag-cpu-') as temporary:
        directory = Path(temporary)

        setup_memory = bytearray(baseline)
        setup_entry = overlay_entry(setup_memory, folder, symbols, 4, 7)
        for name in ('_main_puts', '_main_newline'):
            setup_memory[symbols[name]] = 0xc9
        for name in ('_irc_pass', '_nickserv_pass', '_nickserv_nick'):
            string(setup_memory, symbols[name], 'PRIVATE-SENTINEL')
        setup_memory[symbols['_config_dirty']] = 0x77
        setup = execute(setup_memory, f'call {setup_entry}', '', directory, 'z80n')
        abi(setup)
        for name in ('_irc_pass', '_nickserv_pass', '_nickserv_nick', '_auth_mode', '_auth_profile'):
            assert setup[symbols[name]] == 0, name
        for name, value in (('_irc_nick', 'RTCTest'), ('_irc_port', '16667'),
                            ('_autojoin_channels', '#rtctest')):
            assert setup[symbols[name]:symbols[name] + len(value) + 1] == value.encode() + b'\0'
        assert setup[symbols['_config_dirty']] == 0x77, 'test must not schedule CFG writes'

        def call(memory, line, *, h=12, m=34, s=56, carry=False):
            sample = bytearray(memory)
            string(sample, symbols['_rx_line'], line)
            extra = f'''push hl
ld de,($4210)
capture:
ld a,(hl)
or a
jr z,captured
ld (de),a
inc de
inc hl
jr capture
captured:
ld ($4210),de
pop hl
ret
defs $4400-$,0
ld ($4214),iy
ld bc,{date}
ld de,{(h << 11) | (m << 5) | ((s if s != 255 else 56) // 2)}
ld h,{s}
ld ix,$abcd
ld iy,$cdef
ei
{'scf' if carry else 'or a'}
ret
defs $4500-$,0
ld hl,$4212
inc (hl)
ret'''
            result = execute(sample, f'''ld hl,$5000
ld ($4210),hl
call {entry}
ld a,i
push af
pop hl
ld ($4216),hl''', extra, directory, 'z80n', cycles=3000000)
            abi(result)
            assert not result[0x4216] & 4, 'diagnostic returned with interrupts enabled'
            end = int.from_bytes(result[0x4210:0x4212], 'little')
            response = result[0x5000:end].decode('ascii')
            assert result[symbols['_rx_line']:symbols['_rx_line'] + len(line) + 1] == line.encode() + b'\0'
            return bytearray(result), response

        memory, response = call(baseline, 'PING :RD1 R000000')
        assert response.startswith('NOTICE rtclab :RD1 R000000 ')
        memory[symbols['_time_hour']] = 12
        memory[symbols['_time_minute']] = 33
        memory[symbols['_time_second']] = 59
        memory[symbols['_uptime_minutes']:symbols['_uptime_minutes'] + 2] = b'\x34\x12'
        lines = [PREFIX + '00000 hello', PREFIX + '00001 other payload']
        sums = (0, 0)
        for line in lines:
            memory, response = call(memory, line)
            sums = checksum(sums, line)
            assert response == ''
        memory, response = call(memory, 'PING :RD1 Q000001')
        fields = list(map(int, response.split()[4:]))
        assert fields == [1, 12, 34, 56, 1, 12, 34, 2, *sums, 0, 1], fields
        assert memory[symbols['_rtc_diag_wall']] == 1
        assert memory[symbols['_time_second']] == 59
        assert memory[symbols['_uptime_minutes']:symbols['_uptime_minutes'] + 2] == b'\x34\x12'
        assert memory[0x4212] == 1
        assert memory[0x4214:0x4216] == b'\x3a\x5c'
        assert memory[symbols['_input_cache_char']:symbols['_input_cache_char'] + 128] == b'\xff' * 128
        memory, response = call(memory, 'PING :RD1 Q000002')
        assert memory[0x4212] == 0, 'unchanged HH:MM redrawn'

        for failure in ({'carry': True}, {'h': 24}, {'m': 60}, {'s': 60}):
            result, response = call(memory, 'PING :RD1 Q000003', **failure)
            assert response.split()[4] == '0', response
            assert result[symbols['_time_hour']] == 12
            assert result[symbols['_time_minute']] == 34
        result, response = call(memory, 'PING :RD1 Q000004', s=255)
        assert list(map(int, response.split()[4:9])) == [1, 12, 34, 56, 2]
        for line in ('PING :RD1 Q00000', 'PING :RD1 Q000000x', 'PING :RD1 Q00000x',
                     'PING :RD1 X000000', 'PING :ordinary', ':Alice PRIVMSG #test :hello'):
            _, response = call(memory, line)
            assert response == '', line

        # Exercise the actual main-loop second rollover with the RTC wall flag set.
        sample = bytearray(memory)
        def calls(name):
            return b'\xcd' + symbols[name].to_bytes(2, 'little')
        threshold = sample.find(calls('_next_clock_second'), symbols['_main'])
        start = sample.rfind(b'\x3a\x78\x5c', symbols['_main'], threshold)
        end = sample.find(calls('_classic_clock_init'), threshold)
        assert symbols['_main'] <= start < threshold < end
        sample[end] = 0xc9
        sample[symbols['_next_clock_second']:symbols['_next_clock_second'] + 4] = b'\x21\x80\x0c\xc9'
        sample[symbols['_has_other_mention']:symbols['_has_other_mention'] + 4] = b'\x21\0\0\xc9'
        sample[symbols['_inbox_draw']] = 0xc9
        sample[symbols['_last_frames_lo']] = 0
        sample[23672] = 50
        result = execute(sample, f'call {start}', '', directory, 'z80n')
        abi(result)
        assert result[symbols['_time_second']] == 0
        assert result[symbols['_time_minute']] == 34, 'RTC wall phase advanced twice'
        assert result[symbols['_uptime_minutes']:symbols['_uptime_minutes'] + 2] == b'\x35\x12'
        # The actual fault entry's new sticky counter saturates instead of wrapping.
        fault = symbols['next_uart_rx_fault']
        for count, expected in ((0, 1), (65534, 65535), (65535, 65535)):
            sample = bytearray(baseline)
            address = symbols['_rtc_diag_faults']
            sample[address:address + 2] = count.to_bytes(2, 'little')
            end = sample.index(0xf1, fault, fault + 32)  # original POP AF follows diagnostic prefix
            sample[end] = 0xc9
            result = execute(sample, f'call {fault}', '', directory, 'z80n')
            abi(result)
            assert int.from_bytes(result[address:address + 2], 'little') == expected
    print('RTC diagnostic CPU: checksum, valid/failed RTC, exact/DOS seconds, RX preservation, SP/IX/IY/DI, cache, redraw and timer separation PASS')


if __name__ == '__main__':
    main()
