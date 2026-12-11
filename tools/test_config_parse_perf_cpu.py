#!/usr/bin/env python3
"""Compare two Classic SP9 parsers in the same resident using CPU T-states.

Arguments: RESIDENT_FOLDER A.OVL A.map B.OVL B.map. A must match the folder's
current SPCTLK9.OVL. Only the private parser is called; no storage or UI runs.
"""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

from gen_overlay_defs import parse_map
from test_audit_fixes_cpu import jump, load, string
from test_autologin_cpu import target_kind
from test_classic_bank_cache_cpu import parse_atlas


FIELDS = (
    ('_irc_nick', 18), ('_irc_server', 32), ('_irc_port', 6), ('_irc_pass', 24),
    ('_nickserv_pass', 64), ('_nickserv_nick', 32), ('_autojoin_channels', 64),
    ('_search_pattern', 64), ('_friend_nicks', 90), ('_ignore_list', 80),
    ('_friend_count', 1), ('_ignore_count', 1), ('_nick_color_mode', 1),
    ('_current_theme', 1), ('_autojoin', 1), ('_autoconnect', 1),
    ('_autoaway_minutes', 1), ('_count_sync_enabled', 1), ('_beep_enabled', 1),
    ('_keyclick_enabled', 1), ('_show_traffic', 1), ('_show_timestamps', 1),
    ('_sntp_tz', 1), ('_sntp_tz_last', 1), ('_show_channel_separators', 1),
    ('_notif_enabled', 1), ('_auth_mode', 1), ('_auth_profile', 1),
    ('_bookmark_active_slot', 1), ('_config_dirty', 1), ('_connection_state', 1),
    ('_overlay_mode', 1), ('_esx_handle', 1), ('_esx_buf', 2), ('_esx_count', 2),
    ('_esx_result', 2), ('_rb_head', 2), ('_rb_tail', 2), ('_rx_pos', 2),
    ('_rx_overflow', 1),
)

VALID = (
    ('nick', 'PerfNick'), ('nickpass', 'legacy-secret'), ('nickcolor', '0'),
    ('nickserv', 'AuthServ'), ('server', 'irc.perf.test'), ('port', '6697'),
    ('pass', 'server-secret'), ('theme', '4'), ('autojoin', '1'),
    ('autoconnect', '1'), ('autoaway', '60'), ('friends', 'Alice, Bob, Carol'),
    ('ignores', 'Noise, FLOOD,Other'), ('channels', '#alpha,#beta'),
    ('countsync', '0'), ('beep', '0'), ('click', '0'), ('traffic', '1'),
    ('timestamps', '2'), ('tz', '-3'), ('tzlast', '+2'), ('divider', '1'),
    ('notif', '1'), ('authcmd', 'AUTH PerfNick secret'), ('bookmark', '129'),
)


def fixtures():
    assert len(VALID) == len(dict(VALID)) == 25
    valid = ''.join(f'{key}={value}\r\n' for key, value in VALID).encode()
    mixed = b'; saved settings\r\n\r\n' + valid
    mixed += b' # comment\nunknown=value\nmissing separator\r\n'
    mixed += b' \t theme \t : 3 \t\r\nautoaway=17\n'
    return (
        ('empty', 'boundary', b''),
        ('blank-crlf', 'boundary', b'\r\n \t\r\n\n \t\n' * 100),
        ('invalid-no-separator', 'rare', b'not a setting\r\n' * 120 + b'last partial'),
        ('unknown-keys', 'rare', b'unknown=value\nnotnick:wrong\r\nnick_suffix=bad\n' * 35),
        ('valid-25-keys', 'common', valid),
        ('mixed', 'common', mixed),
        ('saturation-whitespace', 'boundary',
         b' \ttheme \t: 65536 \t\r\nautoaway=99999999999999999999\n'
         b'nickcolor=65535\nautoconnect=65536\nautojoin=65537\r\n'
         b'timestamps=65536\nbookmark=65536\ntz=-65536\ntzlast=+12\r\n'
         b' \t nick \t :  TrimmedNick \t\r\nchannels= #one,#two \t\r\n'),
        ('max-invalid-line', 'rare', b'x' * 2046),
    )


def counter(stdout):
    """Accept named or bare integer counters, never elapsed seconds or paths."""
    patterns = (
        r'\s*(?:(?:total|cpu)\s+)?(?:ticks|cycles|t[- ]?states)(?:\s+count)?\s*[:=]?\s*([0-9][0-9,]*)\s*',
        r'\s*([0-9][0-9,]*)\s*(?:ticks|cycles|t[- ]?states)?\s*',
    )
    for line in reversed(stdout.splitlines()):
        for pattern in patterns:
            match = re.fullmatch(pattern, line, re.IGNORECASE)
            if match:
                return int(match[1].replace(',', ''))
    raise AssertionError(f'cannot identify the z88dk-ticks CPU counter:\n{stdout}')


def measured(memory, entry, directory, cpu='z80'):
    source, binary = directory / 'probe.asm', directory / 'probe.bin'
    source.write_text(f'''    org $1000
    di
    ld sp,$FF58
    ld ix,$1234
    ld iy,$5678
    call {entry}
    ld ($1800),sp
    ld ($1802),ix
    ld ($1804),iy
    ld a,$A5
    ld ($1806),a
    jp 0
''')
    subprocess.run(
        ['sjasmplus', '--nologo', '--dirbol', '--raw=' + str(binary), str(source)],
        check=True, capture_output=True, text=True, timeout=30)
    code = binary.read_bytes()
    assert len(code) < 0x800, 'probe overlaps its results'
    memory[0x1000:0x1000 + len(code)] = code
    memory[0x1800:0x1807] = bytes(7)
    incoming, outgoing = directory / 'in.bin', directory / 'out.bin'
    incoming.write_bytes(memory)
    result = subprocess.run(
        ['z88dk-ticks', '-m' + cpu, '-pc', '1000', '-start', '1000', '-end', '0',
         '-counter', '100000000', '-output', str(outgoing), str(incoming)],
        check=True, capture_output=True, text=True, timeout=60)
    output = outgoing.read_bytes()
    assert len(output) >= 65536
    assert output[0x1800:0x1807] == bytes.fromhex('58ff34127856a5'), 'parser did not finish with SP/IX/IY intact'
    return output[:65536], counter(result.stdout)


def initialized(symbols, memory):
    sample = bytearray(memory)
    for name, size in FIELDS:
        sample[symbols[name]:symbols[name] + size] = bytes(size)
    for name, value in (('_irc_nick', 'seednick'), ('_irc_server', 'seed.server'),
                        ('_irc_port', '6667'), ('_irc_pass', 'seed-pass'),
                        ('_nickserv_nick', 'SeedServ'), ('_nickserv_pass', 'seed-secret'),
                        ('_autojoin_channels', '#seed'), ('_search_pattern', '#seed')):
        string(sample, symbols[name], value)
    for name, value in (('_current_theme', 2), ('_autoaway_minutes', 10),
                        ('_show_timestamps', 2), ('_bookmark_active_slot', 128),
                        ('_auth_profile', 4), ('_config_dirty', 0xA5),
                        ('_connection_state', 1)):
        sample[symbols[name]] = value
    # Unexpected UI/firmware entry stops before the completion marker.
    for name in ('_esx_detect', '_esx_fopen', '_esx_fread', '_esx_fclose',
                 '_esx_fwrite', '_overlay_exec', '_main_puts', '_main_print',
                 '_ui_err', '_notify', '_draw_status_bar', '_ay_uart_send', '_net_send_byte'):
        if name in symbols:
            jump(sample, symbols[name], 0)
    return sample


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('resident', type=Path)
    parser.add_argument('variant_a', type=Path)
    parser.add_argument('map_a', type=Path)
    parser.add_argument('variant_b', type=Path)
    parser.add_argument('map_b', type=Path)
    args = parser.parse_args()
    symbols, resident = load(args.resident)
    assert target_kind(symbols) == 'classic', 'this gate requires the Classic $4000 SP9 ABI'
    assert symbols['_ring_buffer'] == 0xF500
    variants = [(path.read_bytes(), parse_map(mapping)) for path, mapping in
                ((args.variant_a, args.map_a), (args.variant_b, args.map_b))]
    sp9 = args.resident / 'SPCTLK9.OVL'  # make packs it into SPECTALK.OVL, then deletes it
    current = sp9.read_bytes() if sp9.is_file() else parse_atlas((args.resident / 'SPECTALK.OVL').read_bytes())[8]
    assert variants[0][0] == current, 'A is not the current SP9 artifact'
    for payload, mapping in variants:
        assert 0 < len(payload) <= 2048
        assert 0x4000 <= mapping['_cfg_parse_buf'] < 0x4000 + len(payload)
        for name, _ in FIELDS:
            if name in mapping:
                assert mapping[name] == symbols[name], ('overlay uses a different resident ABI', name)
    base = initialized(symbols, resident)
    print(f'SP9 bytes: A(current)={len(variants[0][0])}; B={len(variants[1][0])}; A-B={len(variants[0][0]) - len(variants[1][0]):+d}')
    print('fixture                    class       input       A T-states       B T-states       A-B       A/B')
    totals = {}
    with tempfile.TemporaryDirectory(prefix='config-parse-perf-') as temporary:
        directory = Path(temporary)
        for label, kind, config in fixtures():
            assert len(config) <= 2046 and b'\0' not in config
            results, timings = [], []
            for payload, mapping in variants:
                sample = bytearray(base)
                sample[0x4000:0x4800] = bytes(2048)
                sample[0x4000:0x4000 + len(payload)] = payload
                sample[0xF500:0xFD00] = bytes([0xA5]) * 2048
                sample[0xF500:0xF500 + len(config) + 1] = config + b'\0'
                output, elapsed = measured(sample, mapping['_cfg_parse_buf'], directory)
                results.append(output)
                timings.append(elapsed)
            for name, size in FIELDS:
                address = symbols[name]
                assert results[0][address:address + size] == results[1][address:address + size], (label, name)
            assert results[0][0xF500:0xFD00] == results[1][0xF500:0xFD00], (label, 'parsed input differs')
            for name in ('_config_dirty', '_connection_state', '_overlay_mode', '_esx_handle',
                         '_esx_buf', '_esx_count', '_esx_result', '_rb_head', '_rb_tail', '_rx_pos', '_rx_overflow'):
                size = dict(FIELDS)[name]
                address = symbols[name]
                assert results[0][address:address + size] == base[address:address + size], (label, 'unexpected side effect', name)
            if label == 'valid-25-keys':
                expected = (('_current_theme', 4), ('_friend_count', 3), ('_ignore_count', 3),
                            ('_auth_mode', 2), ('_bookmark_active_slot', 129), ('_autoaway_minutes', 60))
                for name, value in expected:
                    assert results[0][symbols[name]] == value, ('valid config was not applied', name)
                assert results[0][symbols['_irc_nick']:symbols['_irc_nick'] + 9] == b'PerfNick\0'
            a, b = timings
            assert a > 0 and b > 0
            print(f'{label:26} {kind:10} {len(config):5} {a:16} {b:16} {a - b:+9} {a / b:9.6f}')
            previous = totals.get(kind, (0, 0))
            totals[kind] = (previous[0] + a, previous[1] + b)
    for kind, (a, b) in totals.items():
        print(f'{kind} fixture sum: A={a}, B={b}, A-B={a - b:+d}, A/B={a / b:.6f} (unweighted fixtures, not a workload estimate)')
    print('A/B public state, parsed buffer and SP/IX/IY identical; counters are CPU T-states, without hardware contention/I/O.')


if __name__ == '__main__':
    main()
