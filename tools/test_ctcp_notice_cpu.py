#!/usr/bin/env python3
"""CTCP and NOTICE checks on one normal linked build.

HOSTPYTHON tools/test_ctcp_notice_cpu.py build/classic
Runs the real parser, h_privmsg_notice(), send_ctcp_reply(), format_hhmm(),
and the deferred renderer. Outgoing bytes go to the probe sink of
test_ignore_filter_cpu.py.
"""
import argparse
from pathlib import Path
import tempfile

from test_ignore_filter_cpu import Binary
import test_mention_cpu as mention
from test_autologin_cpu import target_kind
from test_theme_cpu import ALTO, LEGACY, text

CLOCK_INVALID = {'_sntp_queried': 0, '_sntp_tz': 1}


def c_string(memory, address):
    return bytes(memory[address:memory.index(0, address)])


def probe(binary, directory, command, target, body, options=CLOCK_INVALID):
    observed, _, _ = binary.probe(((), 'Alice', command, target, 0, body, True, dict(options)), directory)
    return bytes.fromhex(observed['sent']), observed


def ctcp(binary, directory):
    short = c_string(binary.memory, binary.s['_S_APPSHORT'])
    count = 0
    for target in ('ana', '#retro'):
        for command in ('PRIVMSG', 'privmsg'):
            for body, reply in ((b'\x01VERSION\x01', b'VERSION ' + short),
                                (b'\x01PING 123 456\x01', b'PING 123 456')):
                sent, _ = probe(binary, directory, command, target, body)
                assert sent == b'NOTICE Alice :\x01' + reply + b'\x01\r\n', ('PRIVMSG CTCP', command, target, body, sent)
                count += 1
        for command in ('NOTICE', 'nOtIcE'):
            for body in (b'\x01VERSION\x01', b'\x01VERSION Other 1.0\x01', b'\x01PING 123\x01',
                         b'\x01TIME\x01', b'\x01TIME Fri 12:00\x01', b'\x01CLIENTINFO\x01'):
                sent, observed = probe(binary, directory, command, target, body, {'_sntp_queried': 1})
                assert sent == b'', ('automatic reply to NOTICE', command, target, body, sent)
                assert (observed['_main_line'], observed['_main_col'], observed['_deferred_wrap_active']) == \
                    ('03', '00', '00'), ('NOTICE CTCP rendered', command, target, body)
                count += 1
            # ACTION is matched before the CTCP block and keeps rendering.
            sent, observed = probe(binary, directory, command, target, b'\x01ACTION waves\x01')
            assert sent == b'' and observed['_main_line'] == '04', ('NOTICE ACTION', command, target)
            count += 1
    for queried, zone, expected in ((0, 1, b'(no rtc)'), (0, 0xFD, b'(no rtc)'), (1, 1, b'12:34'),
                                    (1, 0xFD, b'12:34'), (0, 127, b'12:34'), (1, 127, b'12:34')):
        for target in ('ana', '#retro'):
            sent, _ = probe(binary, directory, 'PRIVMSG', target, b'\x01TIME\x01',
                            {'_sntp_queried': queried, '_sntp_tz': zone})
            assert sent == b'NOTICE Alice :\x01TIME ' + expected + b'\x01\r\n', ('CTCP TIME', queried, zone, target, sent)
            count += 1
    print(f'CTCP: {count} cases PASS; PRIVMSG VERSION/PING replies, no reply or render for NOTICE-borne CTCP, '
          'NOTICE ACTION still renders, TIME HH:MM only with SNTP sync or RTC mode')


def notice_render(binary, folder, directory):
    s, memory = binary.s, binary.memory
    dat = (folder / 'SPECTALK.DAT').read_bytes()
    font_offset = s.get('_font64_packed', s['font64_packed']) - s['font_lut']
    count = 0
    # srvlog_route (ccbe447): a server NOTICE to us outside window 0 goes to the server
    # log when one exists (always on native Next; unset bank/page flags here elsewhere).
    logs = target_kind(s) == 'next' or any(memory[s[name]] for name in
                                           ('_ovl_bank_ok', '_dmc_bank_ok', '_srvlog_page') if name in s)
    for theme, record in enumerate((*LEGACY, ALTO), 1):
        for sender, prefix in (('Alice', '-Alice- '), ('irc.test', '*** ')):
            for target, active, shown in (('ana', 1, True), ('ana', 0, True),
                                          ('#retro', 1, True), ('#retro', 0, False)):
                logged = bool(logs and sender == 'irc.test' and target == 'ana' and active)
                shown = shown and not logged
                for body in ('hello world', 'aa ' * 30 + 'end'):
                    result = mention.render(s, memory, record, 'ana', sender, body, False, 3, directory,
                                            binary.cpu, theme=theme, command='NOTICE', active=active,
                                            target=target)
                    expected = bytearray(6144)
                    if shown:
                        head = '12:34 ' + prefix
                        text(expected, dat, head, 0, 3 * 8 + 1, font_offset=font_offset)
                        for index, (column, row) in mention.positions(body, len(head), 3).items():
                            text(expected, dat, body[index], column * 4, row * 8 + 1, font_offset=font_offset)
                        assert result[0x5800 + 3 * 32 + 3] == record[9], ('NOTICE colour', theme, sender, target, active)
                    case = theme, sender, target, active, body
                    assert result[0x4000:0x5800] == expected, ('NOTICE pixels', case)
                    assert result[0x1809] == logged, ('server log capture', case)
                    assert bool(result[s['_channels'] + 30] & 4) == logged, ('Server unread marker', case)
                    assert result[s['_deferred_wrap_active']] == 0, ('NOTICE wrap left active', case)
                    count += 1
    print(f'NOTICE render: {count} cases PASS; four themes, private/active/inactive channel, wrapped body; '
          'user -nick- prefix, server *** prefix unchanged, ATTR_MSG_SERVER')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    binary = Binary(args.folder)
    with tempfile.TemporaryDirectory(prefix='ctcp-notice-cpu-') as temporary:
        directory = Path(temporary)
        ctcp(binary, directory)
        notice_render(binary, args.folder, directory)


if __name__ == '__main__':
    main()
