"""O2 differential parser/render/counter checks on two normal linked builds.

HOSTPYTHON tools/test_ignore_filter_cpu.py BASELINE CANDIDATE --output report.json [--same-filter]
BASELINE predates the early filter unless --same-filter says it already has it.
Real decoder, ignore lookup, renderer and notification state; shared mention probe
stubs only Inbox storage, beep, UART pumping and the outgoing byte sink.
"""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from test_audit_fixes_cpu import jump, load
from test_autologin_cpu import target_kind
import test_mention_cpu as mention
from test_theme_cpu import ALTO, LEGACY, execute
from test_config_parse_perf_cpu import counter

STATE = {'_channels': 320, '_channel_count': 1, '_current_channel_idx': 1,
         '_current_attr': 1, '_main_line': 1, '_main_col': 1,
         '_notif_buf': 64, '_notif_timeout': 1,
         '_status_bar_dirty': 1,
         '_count_sync_idle_frames': 1, '_search_saw_server_notice': 1,
         '_connection_state': 1, '_keepalive_ping_sent': 1,
         '_keepalive_timeout': 2, '_deferred_wrap_active': 1,
         '_auth_mode': 1, '_config_dirty': 1, '_badge_flashing': 1, '_flash_timer': 1,
         '_overlay_mode': 1, '_show_names_list': 1, '_away_reply_cd': 1}


def notification_target(symbols, memory):
    at = symbols.get('_notif_pm_nick')
    if at is None:
        if not memory[symbols['_notif_is_pm']]:
            return b''
        at = symbols['_last_pm_nick']
    return bytes(memory[at:memory.index(0, at, at + 22)])


def cases():
    result = []
    for ignores in ((), ('Alice',), ('Amy', 'Bob', 'Carl', 'Dan', 'Alice')):
        for sender in ('Alice', 'Amy', 'Allowed'):
            for command in ('PRIVMSG', 'nOtIcE'):
                for target, modal in (('#retro', 0), ('#retro', 7), ('ana', 0)):
                    result.append((ignores, sender, command, target, modal, b'ana: hello', True))
    for text in (b'', b'\x02\x0f\x16\x1f', b'\x0304,12', b'\x0304,12ana: red',
                 b'\x02ana: bold', b'\x01ACTION ana: waves\x01', b'\x01VERSION\x01',
                 b'\x01PING ana\x01', b'\x01TIME\x01', b'\x01XCTION ana\x01',
                 b'ana: caf\xc3\xa9 \xe2\x80\x99', b'ana: \xc3 x\xc4\xe9\xe2\x80',
                 b'\x80\x81ana', b'x' * 440,
                 b'x' * (510 - len(b':Alice!u@h PRIVMSG #retro :'))):
        for ignored in (False, True):
            result.append((('Alice',) if ignored else (), 'Alice', 'PRIVMSG', '#retro', 0, text, True))
    for command in ('PRIVMSG', 'NOTICE', 'PRIVMSGX', 'NOTICEEX', 'PR', 'NO', 'PING', '353', '356', '366'):
        result.append((('Alice',), 'Alice', command, '#retro', 0, b'ana: \xc3\xa9\x0304red', True))
    for sender in ('irc.test', 'NickServ', 'ChanServ', 'Global', 'MemoServ', 'InfoServ'):
        for modal in (0, 7):
            for ignores in ((), (sender,)):
                result.append((ignores, sender, 'NOTICE', '*', modal, b'[topic] ana: caf\xc3\xa9', True))
    for sender, ignored in (('{ALICE}', '[alice]'), ('AliCe', 'alice'), ('Al{ce', 'Al[ce')):
        result.append(((ignored,), sender, 'privmsg', '@#retro', 0, b'ana: folded', True))
    for ignored in (False, True):
        for text in (b'raw\xc3\xa9', b'\x0304'):
            result.append((('Alice',) if ignored else (), 'Alice', 'PRIVMSG', '#retro', 0, text, False))
    for ignores in ((), ('Alice',)):
        for command in ('NOTICE', 'PRIVMSG'):
            for text in (b'\x02\x0304', b'ana: caf\xc3\xa9'):
                result.append((ignores, 'Alice', command, '#retro', 0, text, True,
                               {'_show_names_list': 1}))
    for flush in (0, 1):
        result.append((('irc.test',), 'irc.test', 'NOTICE', '*', 0, b'Ident check', True,
                       {'_connection_state': 1, '_pagination_active': 1, '_search_flush_state': flush}))
    for ignores in ((), ('Alice',)):
        result.append((ignores, 'Alice', 'PRIVMSG', 'ana', 0, b'hello', True,
                       {'_irc_is_away': 1, '_away_message': 'Later', '_away_reply_cd': 0}))
    result.append(((), 'Alice', 'NOTICE', '', 0, b'\x02\x0304', True))
    return result


class Binary:
    def __init__(self, folder):
        self.s, self.memory = load(folder)
        self.kind = target_kind(self.s)
        self.max_stack = 0
        self.cpu = 'z80n' if self.kind == 'next' else 'z80'
        start, end = self.s['font_lut'], self.s.get('_bpe_dict_end', self.s['bpe_dict'] + 222)
        self.memory[start:end] = (folder / 'SPECTALK.DAT').read_bytes()[:end - start]

    def probe(self, case, directory, instrument=True, active=1, theme=4):
        ignores, sender, command, target, modal, text, colon = case[:7]
        options = case[7] if len(case) > 7 else {}
        s, seed = self.s, bytearray(self.memory)
        seed[s['_ignore_count']] = len(ignores)
        seed[s['_count_sync_enabled']] = 1
        seed[s['_count_sync_idle_frames']] = 99
        seed[s['_connection_state']] = 3
        seed[s['_pagination_active']] = sender == 'irc.test'
        for name, value in options.items():
            if isinstance(value, str):
                mention.string(seed, s[name], value)
            else:
                seed[s[name]] = value
        for index, nick in enumerate(ignores):
            mention.string(seed, s['_ignore_list'] + 16 * index, nick)
        wire = f':{sender}!u@h {command} {target} '.encode() + (b':' if colon else b'') + text + b'\0'
        original_string = mention.string
        def put_string(sample, address, value):
            if address == 0x1900:
                address = s['_rx_line']
                sample[address:address + len(wire)] = wire
                sample[s['_rx_last_len']:s['_rx_last_len'] + 2] = (len(wire) - 1).to_bytes(2, 'little')
            else:
                original_string(sample, address, value)
        def run(sample, body, directory, cpu, cycles):
            sample[0xfd58:0xff58] = bytes([0xa5]) * 512
            at = s['_badge_flash_on']
            sample[at:at + 8] = self.memory[at:at + 8]
            assert sample[at] == 0x3a, 'badge entry must begin with LD A,(marker)'
            badge_entry = bytes(sample[at:at + 3])
            if instrument:
                jump(sample, at, 0x1480)
            sample[s.get('_theme_badge_marker', s['_theme_raw'] + 21)] = 0x40
            sample[s['_theme_attrs']] = 7  # Enable the real black-background badge.
            sample[s['_flash_timer']] = 7
            # Restore real CTCP assembly over the shared mention probe's stub.
            at = s['_send_ctcp_reply']
            sample[at:at + 6] = self.memory[at:at + 6]
            prefix = '_net_send_' if '_net_send_line' in s else '_uart_send_'
            jump(sample, s[prefix + 'string'], 0x1500)
            jump(sample, s[prefix + 'line'], 0x1540)
            jump(sample, s['_net_send_byte' if '_net_send_line' in s else '_ay_uart_send'], 0x1520)
            body = body.replace('ld hl,$1900', f'ld hl,{s["_rx_line"]}')
            body = '    ld hl,$1d00\n    ld ($1810),hl\n' + body
            hooks = []
            if instrument:
                for name, address, counter in (('_utf8_to_ascii', 0x1400, 0x180c), ('_is_ignored', 0x1440, 0x180d)):
                    original = bytes(sample[s[name]:s[name] + 3])
                    jump(sample, s[name], address)
                    hooks.append(f'defs ${address:04x}-$,0\nld a,(${counter:04x})\ninc a\nld (${counter:04x}),a\n' +
                                 'db ' + ','.join(str(b) for b in original) + f'\njp {s[name] + 3}')
            if instrument:
                hooks.append('defs $1480-$,0\nld a,($180b)\ninc a\nld ($180b),a\n' +
                             'db ' + ','.join(str(b) for b in badge_entry) + f'\njp {s["_badge_flash_on"] + 3}')
            hooks.append('''defs $1500-$,0
ld de,($1810)
ignore_send_string:
ld a,(hl)
or a
jr z,ignore_send_done
ld (de),a
inc de
inc hl
jr ignore_send_string
ignore_send_done:
ld ($1810),de
ret
defs $1520-$,0
ld a,l
ld de,($1810)
ld (de),a
inc de
ld ($1810),de
ret
defs $1540-$,0
call $1500
ld l,13
call $1520
ld l,10
jp $1520''')
            return execute(sample, body, directory, cpu, '\n'.join(line if line.endswith(':') else '    ' + line for line in '\n'.join(hooks).splitlines()), cycles)
        mention.string, mention.execute = put_string, run
        try:
            result = mention.render(s, seed, (*LEGACY, ALTO)[theme - 1], 'ana', sender, 'placeholder', False, 3,
                                    directory, self.cpu, modal=modal, theme=theme,
                                    command=command, active=active, target=target)
        finally:
            mention.string, mention.execute = original_string, execute
        touched = [at for at in range(0xfd58, 0xff58) if result[at] != 0xa5]
        assert result[0xfd58] == 0xa5, 'parser exceeded the 512-byte stack reserve'
        self.max_stack = max(self.max_stack, 0xff58 - min(touched, default=0xff58))
        observed = {name: bytes(result[s[name]:s[name] + count]).hex() for name, count in STATE.items()}
        at = s['_last_pm_nick']
        observed['_last_pm_nick'] = bytes(result[at:result.index(0, at, at + 22)]).hex()
        observed['_notif_pm_nick'] = notification_target(s, result).hex()
        observed['screen'] = bytes(result[0x4000:0x5b00]).hex()
        observed['effects'] = bytes(result[0x1809:0x180c]).hex()
        sent_end = int.from_bytes(result[0x1810:0x1812], 'little')
        assert 0x1d00 <= sent_end < 0x2000, 'outgoing probe buffer overflow'
        observed['sent'] = bytes(result[0x1d00:sent_end]).hex()
        return observed, result[0x180c], result[0x180d]


def sanitized(binary, text):
    """text after the binary's own utf8_to_ascii, as the parser would leave it."""
    import test_msg_catalog_cpu as cat
    buffer = 0x5100
    sample = bytearray(binary.memory)
    sample[buffer:buffer + len(text) + 1] = text + b'\0'
    machine = cat.Machine(sample, binary.s, b'', False, binary.kind == 'next', None)
    machine.run(b'\x21' + buffer.to_bytes(2, 'little') +
                b'\xCD' + binary.s['_utf8_to_ascii'].to_bytes(2, 'little') +
                b'\xC3' + cat.DONE.to_bytes(2, 'little'))
    result = bytes(machine.m.memory[buffer:buffer + len(text) + 1])
    return result[:result.index(0)]


def cleaned_path(case):
    """Numeric 356 and a body without ':' reached the screen unsanitized before
    tools/test_runtime_text_cpu.py's fix; they now get utf8_to_ascii like any
    other text, so the baseline is shown the cleaned text instead."""
    return case[2] == '356' or not case[6]


def body(text):
    """A body without ':' as split_next_param hands it over: bytes below 33
    after the separator are skipped, so leading formatting never reaches it."""
    return text.lstrip(bytes(range(1, 33)))


def cleans(binary):
    """Builds with the runtime-text guard (puts_high) also clean those paths."""
    return 'puts_high' in binary.s


def ticks(binary, case, directory, active):
    binary.probe(case, directory, instrument=False, active=active)
    completed = subprocess.run(['z88dk-ticks', '-m' + binary.cpu, '-pc', '1000', '-start', '1000',
                                '-end', '0000', '-counter', '15000000', str(directory / 'input.bin')],
                               capture_output=True, text=True, check=True, timeout=30)
    printed = completed.stdout + completed.stderr
    return counter(printed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--same-filter', action='store_true', help='BASELINE already filters early: no call may differ')
    args = parser.parse_args()
    base, candidate = Binary(args.baseline), Binary(args.candidate)
    assert base.kind == candidate.kind
    measurements, skipped, count, cleaned = [], 0, 0, 0
    with tempfile.TemporaryDirectory(prefix='ignore-filter-cpu-') as temporary:
        directory = Path(temporary)
        fixtures = [(case, 4) for case in cases()]
        fixtures += [((('Alice',) if ignored else (), 'Alice', 'PRIVMSG', '#retro', 0, text, True), theme)
                     for theme in (1, 2, 3) for ignored in (False, True)
                     for text in (b'hello', b'caf\xc3\xa9', b'\x0304short', b'short\x02text', b'\x02\x0f\x16\x1f')]
        for case, theme in fixtures:
            for active in (0, 1):
                shown = case
                if cleaned_path(case) and cleans(candidate) and not cleans(base):
                    text = case[5] if case[6] else body(case[5])
                    shown = (*case[:5], sanitized(candidate, text), *case[6:])
                    cleaned += 1
                left, old_calls, old_scans = base.probe(shown, directory, active=active, theme=theme)
                right, new_calls, new_scans = candidate.probe(case, directory, active=active, theme=theme)
                assert left == right, (case, active, theme, [key for key in left if left[key] != right[key]])
                assert new_scans == old_scans <= 1, (case, 'ignore scans', old_scans, new_scans)
                if shown is not case:
                    continue
                assert new_calls <= old_calls,  (case, 'sanitize scans', old_calls, new_calls)
                skipped += old_calls - new_calls
                count += 1
        if args.same_filter:
            assert skipped == 0, 'normalization calls changed against a same-filter baseline'
        elif args.baseline.resolve() != args.candidate.resolve():
            assert skipped > 0, 'candidate did not avoid any normalization calls'
        for ignores in ((), ('Alice',), ('Amy', 'Bob', 'Carl', 'Dan', 'Alice')):
            for sender in ('Allowed', 'Alice'):
                for repeats in (1, 8):
                    for active in (0, 1):
                        text = b'hello world 123 ' * repeats
                        case = (ignores, sender, 'PRIVMSG', '#retro', 0, text, True)
                        old = ticks(base, case, directory, active)
                        new = ticks(candidate, case, directory, active)
                        measurements.append(dict(ignores=len(ignores), ignored=sender in ignores,
                                                 active=active, text_bytes=len(text), baseline=old,
                                                 candidate=new, delta=new - old))
    report = dict(target=base.kind, cases=count, cleaned_paths=cleaned, skipped_sanitize=skipped,
                  baseline_stack_bytes=base.max_stack, candidate_stack_bytes=candidate.max_stack,
                  measurements=measurements)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
