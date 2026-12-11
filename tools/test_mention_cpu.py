"""Check Alto nick-only inversion through real IRC parsing and deferred output."""
import argparse
from pathlib import Path
import re
import tempfile

from test_audit_fixes_cpu import load, string
from test_autologin_cpu import target_kind
from test_theme_cpu import ALTO, LEGACY, execute, fixture, pixel_address


def folded(value):
    return value.lower().translate(str.maketrans('[]\\^', '{}|~'))


def positions(text, column, first_row):
    result, offset, row = {}, 0, first_row
    while offset < len(text):
        end = min(len(text), offset + 64 - column)
        next_offset = end
        if end < len(text):
            space = text.rfind(' ', offset, end)
            if space > offset:
                end, next_offset = space, space + 1
        for index in range(offset, end):
            result[index] = (column + index - offset, row)
        offset, column, row = next_offset, 6, row + 1
    scrolled = max(0, row - 19)
    return {index: (column, row - scrolled) for index, (column, row) in result.items()
            if row - scrolled >= 3}


def render(symbols, memory, record, nick, sender, text, action, row, directory, cpu,
           modal=0, theme=4, command='PRIVMSG', active=1, target='#retro', query_visible=False):
    sample = fixture(memory, symbols, record, theme)
    for name in ('_badge_flash_on', '_net_pump_rx'):
        sample[symbols[name]] = 0xC9
    for name, counter in (('_inbox_capture', 0x1809), ('_mention_beep', 0x180A)):
        address = counter.to_bytes(2, 'little')
        sample[symbols[name]:symbols[name] + 8] = b'\x3a' + address + b'\x3c\x32' + address + b'\xc9'
    # CTCP replies are outside this rendering probe; retain callee stack cleanup.
    at = symbols['_send_ctcp_reply']
    sample[at:at + 6] = bytes.fromhex('e1c1c1c1e9c9')
    if cpu == 'z80n':
        at = symbols['smz_copy16n']
        sample[at:at + 3] = bytes.fromhex('edb0c9')
    string(sample, symbols['_irc_nick'], nick)
    string(sample, symbols['_channels'], 'Server')
    string(sample, symbols['_channels'] + 32, sender if query_visible else '#retro')
    sample[symbols['_channels'] + 62] = 3 if query_visible else 1
    sample[symbols['_cur_chan_ptr']:symbols['_cur_chan_ptr'] + 2] = (symbols['_channels'] + 32).to_bytes(2, 'little')
    for name, value in (('_channel_count', 2), ('_current_channel_idx', active),
                        ('_main_line', row), ('_main_col', 0), ('_show_timestamps', 1),
                        ('_time_hour', 12), ('_time_minute', 34), ('_nick_color_mode', 0),
                        ('_overlay_mode', modal)):
        sample[symbols[name]] = value
    payload = '\x01ACTION ' + text + '\x01' if action else text
    string(sample, 0x1900, f':{sender}!test@local {command} {target} :{payload}')
    body = f'''    ld hl,$1900
    call {symbols['_parse_irc_message']}
    ld a,({symbols['_main_col']})
    ld ($1808),a
mention_step:
    call {symbols['_deferred_wrap_step']}
    ld a,({symbols['_deferred_wrap_active']})
    or a
    jr nz,mention_step
'''
    return execute(sample, body, directory, cpu, cycles=15000000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    dat = (args.folder / 'SPECTALK.DAT').read_bytes()
    start, end = symbols['font_lut'], symbols.get('_bpe_dict_end', symbols['bpe_dict'] + 222)
    memory[start:end] = dat[:end - start]
    cpu = 'z80n' if target_kind(symbols) == 'next' else 'z80'
    cases = [
        ('Z', 'ana: hola', False, 3),
        ('AB', 'XANA! Ana y ana.', False, 3),
        ('Codex', 'ana: este mensaje largo debe repartirse entre varias lineas sin cambiar el fondo de los margenes vacios. Otra vez ANA, cerca del final.', False, 3),
        ('AB', 'bananana', False, 3),
        ('AB', 'x' * 55 + ' ana al cambiar de linea', False, 3),
        ('Codex', 'x' * 49 + 'ANA' + 'y' * 90, False, 3),
        ('Z', 'ana aparece al principio y ANA al final ' * 4, False, 18),
        ('AB', 'saluda a ANA desde retro', True, 3),
        ('Codex', 'ana: ' + 'texto largo ' * 12 + 'ANA', True, 18),
        ('AB', 'mensaje normal sin destinatario', False, 3),
    ]
    cases = [(*case, 'ana') for case in cases] + [
        ('Z', 'x xx x!', False, 3, 'x'),
        ('Codex', 'spectalk: hola SPECTALK, mensaje de prueba.', False, 3, 'spectalk'),
        ('Codex', 'x' * 49 + 'ABCDEFGHIJKLMNO' + 'y' * 90, False, 3, 'abcdefghijklmno'),
        ('AB', '{ANA}: una mencion con equivalencia IRC.', False, 3, '[ana]'),
    ]
    with tempfile.TemporaryDirectory(prefix='mention-cpu-') as temporary:
        directory = Path(temporary)
        for sender, text, action, row, nick in cases:
            control = render(symbols, memory, ALTO, 'NoMatch', sender, text, action, row, directory, cpu)
            result = render(symbols, memory, ALTO, nick, sender, text, action, row, directory, cpu)
            assert result[0x1808] == control[0x1808]
            expected = bytearray(control[0x4000:0x5800])
            mapped = positions(text, control[0x1808], row)
            marked = set()
            for match in re.finditer('(?=' + re.escape(folded(nick)) + ')', folded(text)):
                marked.update(range(match.start(), match.start() + len(nick)))
            for index in marked:
                if index not in mapped:
                    continue
                column, line = mapped[index]
                mask = 0x0F if column & 1 else 0xF0
                for scan in range(8):
                    expected[pixel_address(column * 4, line * 8 + scan)] ^= mask
            assert result[0x4000:0x5800] == expected, ('only nickname pixels may change', sender, text, action, row)
            assert result[0x5800:0x5B00] == control[0x5800:0x5B00], 'mention changed attributes or empty margins'
            assert result[symbols['_deferred_wrap_active']] == 0
            assert result[symbols['_main_col']] == control[symbols['_main_col']]
            assert result[symbols['_current_attr']] == ALTO[2]
        for action in (False, True):
            result = render(symbols, memory, ALTO, 'ana', 'Codex', 'ana: modal mention', action, 3, directory, cpu, modal=7)
            assert result[symbols['_deferred_wrap_active']] == 0, 'modal capture started deferred screen output'
            assert result[0x4000:0x5800] == bytes(6144), 'mention overwrote the open Inbox'
        count = 0
        for theme, record in enumerate((*LEGACY, ALTO), 1):
            for active in (0, 1):
                for command, nick, text, action, mentioned in (
                    ('PRIVMSG', 'ana', 'hola ANA', False, True),
                    ('NOTICE', 'ana', 'hola ANA', False, False),
                    ('PRIVMSG', 'ana', 'saluda a ANA', True, True),
                    ('NOTICE', 'ana', 'saluda a ANA', True, False),
                    ('PRIVMSG', 'act', 'saluda', True, False),
                    ('PRIVMSG', 'version', '\x01VERSION\x01', False, False),
                    ('PRIVMSG', 'ana', '\x01PING ana\x01', False, False),
                    ('PRIVMSG', 'act', '\x01XCTION hola\x01', False, False),
                    ('PRIVMSG', 'ana', '\x01ACTION hola\x01 ana', False, False),
                    ('PRIVMSG', '', 'hola ANA', False, False),
                ):
                    result = render(symbols, memory, record, nick, 'Alice', text, action,
                                    3, directory, cpu, theme=theme, command=command, active=active)
                    case = theme, active, command, nick, text
                    assert result[0x1809] == mentioned, ('capture', case, result[0x1809])
                    assert result[0x180A] == mentioned, ('beep', case, result[0x180A])
                    assert bool(result[symbols['_channels'] + 62] & 8) == (mentioned and not active), ('flag', case)
                    if active and mentioned and theme < 4:
                        assert result[symbols['_current_attr']] == (record[2] | 0x40), ('BRIGHT', case)
                    count += 1
            result = render(symbols, memory, record, 'ana', 'Alice', 'saluda a ANA', True,
                            3, directory, cpu, theme=theme, target='ana')
            assert result[0x1809:0x180B] == b'\0\1', ('hidden private ACTION needs one PM alert and no channel mention', theme)
            assert not (result[symbols['_channels'] + 62] & 8), 'private action marked the channel as mentioned'
            result = render(symbols, memory, record, 'ana', 'Alice', 'saluda a ANA', True,
                            3, directory, cpu, theme=theme, target='ana', query_visible=True)
            assert result[0x1809:0x180B] == b'\0\0', ('visible private ACTION raised an alert', theme)
            assert result[symbols['_current_attr']] == record[4], ('visible private ACTION colour', theme)
        print(f'Mention eligibility: {count} cases PASS; four themes, active/inactive, NOTICE, ACTION body/tag, CTCP and ABI')
    print('Alto nick-only mentions: 16 parser/deferred cases PASS; 1/3/8/15-character nicknames, RFC1459 matching, exact 4px inversion, odd/even columns, repeated/overlapping matches, long-token split, word wrap, scrolling, ACTION, normal messages, unchanged attributes/margins, modal Inbox isolation and SP/IX/IY')


if __name__ == '__main__':
    main()
