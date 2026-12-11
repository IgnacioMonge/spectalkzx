"""Split view, T4: routing channel traffic to the panes.

pane_show(idx) is nonzero when window idx is on screen: in normal mode the
current window; in split view the window of either pane, whose output
context (main_line, main_col, wrap_indent, last_ts_hour/minute, pane_x0,
pane_w) it then makes live, keeping the other pane's in pane_saved.
pane_restore() brings back the focused pane's context unless a deferred wrap
is still printing; parse_irc_message starts with it.

Through parse_irc_message and the deferred wrap: a PRIVMSG to the window in
the unfocused pane prints there and marks nothing; one to the focused pane
prints there; one to a third window prints nowhere and sets CH_FLAG_UNREAD,
or CH_FLAG_MENTION when it names us. In normal mode the same lines keep
today's behaviour.

AUD-03 checks outgoing /msg wire bytes and the echo's pane without changing
focus or input target. AUD-04 checks /digit's unread rescan against focus.

Usage: tools/test_split_route_cpu.py BUILD_FOLDER
       tools/test_split_route_cpu.py BUILD_FOLDER --case outgoing|activity
"""
import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import jump, string
from test_autologin_cpu import overlay_entry
from test_split_pane_cpu import Probe
from test_theme_cpu import execute

ACTIVE, UNREAD, MENTION = 0x01, 0x04, 0x08
CONTEXT = ('_main_line', '_main_col', '_wrap_indent', '_last_ts_hour', '_last_ts_minute')
LINE = 0x1900


def pixels(memory, row, first, last):
    """Nonzero bitmap bytes of a row between byte columns first..last."""
    total = 0
    for line in range(8):
        y = row * 8 + line
        base = 0x4000 | ((y & 0xC0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2)
        total += sum(1 for b in range(first, last + 1) if memory[base + b])
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--case', choices=('all', 'outgoing', 'activity'), default='all')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='split-route-cpu-') as temporary:
        probe = Probe(args.folder, Path(temporary))
        s = probe.symbols
        for name in ('_pane_show', '_pane_restore', '_pane_win', '_pane_focus', '_pane_cur', '_pane_saved'):
            assert name in s, f'build has no {name}'

        def setup(split):
            sample = probe.base(0, 31) if split else probe.base(0, 64)
            sample[0x4000:0x5800] = bytes(6144)
            for name in ('_inbox_capture', '_mention_beep', '_badge_flash_on', '_net_pump_rx'):
                sample[s[name]] = 0xC9
            at = s['_send_ctcp_reply']
            sample[at:at + 6] = bytes.fromhex('e1c1c1c1e9c9')
            string(sample, s['_irc_nick'], 'ana')
            channels = s['_channels']
            for slot, name in enumerate(('Server', '#left', '#right', '#third')):
                string(sample, channels + slot * 32, name)
                sample[channels + slot * 32 + 30] = ACTIVE if slot else 0
            sample[s['_cur_chan_ptr']:s['_cur_chan_ptr'] + 2] = (channels + 32).to_bytes(2, 'little')
            for name, value in (('_channel_count', 4), ('_current_channel_idx', 1), ('_main_line', 10),
                                ('_main_col', 0), ('_show_timestamps', 0), ('_nick_color_mode', 0),
                                ('_wrap_indent', 0), ('_last_ts_hour', 1), ('_last_ts_minute', 2)):
                sample[s[name]] = value
            if split:
                sample[s['_pane_win']:s['_pane_win'] + 2] = bytes((1, 2))
                sample[s['_pane_focus']] = 0
                sample[s['_pane_cur']] = 0
                sample[s['_pane_saved']:s['_pane_saved'] + 5] = bytes((7, 0, 0, 3, 4))
            return sample

        def parse(sample, line, then_restore=False):
            string(sample, LINE, line)
            restore = f"    call {s['_pane_restore']}\n" if then_restore else ''
            body = f'''    ld hl,{LINE}
    call {s['_parse_irc_message']}
route_wrap:
    call {s['_deferred_wrap_step']}
    ld a,({s['_deferred_wrap_active']})
    or a
    jr nz,route_wrap
{restore}'''
            return probe.run(sample, body)

        def flags(memory, slot):
            return memory[s['_channels'] + slot * 32 + 30]

        def context(memory):
            live = tuple(memory[s[name]] for name in CONTEXT)
            saved = tuple(memory[s['_pane_saved']:s['_pane_saved'] + 5])
            return live, saved, memory[s['_pane_cur']], memory[s['_pane_x0']], memory[s['_pane_w']]

        checked = []

        def focused(split, focus=0):
            sample = setup(split)
            if split and focus:
                sample[s['_pane_focus']] = sample[s['_pane_cur']] = 1
                sample[s['_pane_x0']], sample[s['_pane_w']] = 32, 32
                sample[s['_main_line']], sample[s['_last_ts_hour']], sample[s['_last_ts_minute']] = 7, 3, 4
                sample[s['_pane_saved']:s['_pane_saved'] + 5] = bytes((10, 0, 0, 1, 2))
                sample[s['_current_channel_idx']] = 2
                sample[s['_cur_chan_ptr']:s['_cur_chan_ptr'] + 2] = (s['_channels'] + 64).to_bytes(2, 'little')
            return sample

        if args.case in ('all', 'outgoing'):
            # AUD-03: /msg routes its echo to either visible channel without
            # changing focus/input target. Hidden/unknown and normal keep their echo.
            for split, focus in ((True, 0), (True, 1), (False, 0)):
                for slot, target in ((1, '#left'), (2, '#right'), (3, '#third'), (None, '#missing')):
                    sample = focused(split, focus)
                    string(sample, LINE, target + ' hola')
                    string(sample, s['_line_buffer'], 'draft stays here')
                    sample[s['_connection_state']] = 3
                    sample[s['_autoaway_active']] = 0
                    sample[s['_other_channel_activity']] = 1
                    jump(sample, s['_net_send_string'], 0x1400)
                    jump(sample, s.get('_net_send_line', s.get('_uart_send_line')), 0x1440)
                    result = execute(sample, f'''    ld hl,$1b00
    ld ($1810),hl
    ld hl,{LINE}
    call {s['_cmd_msg']}
''', probe.directory, probe.cpu, extra='''    ld de,($1810)
capture_text:
    ld a,(hl)
    or a
    jr z,capture_done
    ld (de),a
    inc hl
    inc de
    jr capture_text
capture_done:
    ld ($1810),de
    ret
    defs $1440-$,0
    call $1400
    ld de,($1810)
    ld a,13
    ld (de),a
    inc de
    ld a,10
    ld (de),a
    inc de
    ld ($1810),de
    ret
''')
                    label = (split, focus, target)
                    wire_end = int.from_bytes(result[0x1810:0x1812], 'little')
                    assert result[0x1B00:wire_end] == f'PRIVMSG {target} :hola\r\n'.encode(), ('outgoing wire', label)
                    shown = slot - 1 if split and slot in (1, 2) else focus
                    row = (10, 7)[shown] if split else 10
                    first, last = (16 * shown, 16 * shown + 15) if split else (0, 31)
                    assert pixels(result, row, first, last), ('outgoing echo missing', label)
                    if split:
                        other = 1 - shown
                        assert not any(pixels(result, r, 16 * other, 16 * other + 15) for r in range(4, 20)), \
                            ('outgoing echo leaked', label)
                        assert result[s['_pane_focus']] == result[s['_pane_cur']] == focus, ('outgoing focus', label)
                        assert tuple(result[s['_pane_win']:s['_pane_win'] + 2]) == (1, 2)
                        assert (result[s['_main_line']], result[s['_pane_saved']]) == \
                            ((10, 7)[focus] + int(shown == focus), (10, 7)[1 - focus] + int(shown != focus)), \
                            ('outgoing cursors', label)
                        assert (result[s['_pane_x0']], result[s['_pane_w']]) == (32 * focus, 31 + focus)
                    else:
                        assert result[s['_main_line']] == 11, ('normal outgoing cursor', label)
                    assert result[s['_current_channel_idx']] == sample[s['_current_channel_idx']], ('outgoing input window', label)
                    at = s['_cur_chan_ptr']
                    assert result[at:at + 2] == sample[at:at + 2], ('outgoing input target', label)
                    at = s['_line_buffer']
                    assert result[at:at + 17] == sample[at:at + 17], ('outgoing draft', label)
                    assert result[s['_other_channel_activity']] == 1
                    assert tuple(flags(result, i) for i in (1, 2, 3)) == (ACTIVE,) * 3
            checked.append('AUD-03 outgoing echo/wire/legacy')

        if args.case in ('all', 'activity'):
            # AUD-04: /2 and selector's shared switch_to_channel must retain
            # third-window activity, matching TRUE VIDEO focus in either direction.
            for split, focus in ((True, 0), (True, 1), (False, 0)):
                for hidden in (0, UNREAD, UNREAD | MENTION):
                    sample = focused(split, focus)
                    target = 1 if focus else 2
                    sample[s['_channels'] + target * 32 + 30] |= UNREAD | MENTION
                    sample[s['_channels'] + 3 * 32 + 30] |= hidden
                    sample[s['_other_channel_activity']] = 1
                    sample[s['_show_channel_separators']] = 1
                    sample[s['_nav_hist_ptr']] = 0
                    sample[s['_redraw_input_full']] = 0xC9
                    string(sample, LINE, '/' + str(target))
                    result = probe.run(bytearray(sample), f'''    ld hl,{LINE}
    call {s['_parse_user_input']}
''')
                    label = (split, focus, hidden)
                    assert flags(result, target) == ACTIVE, ('switch seen flags', label)
                    assert flags(result, 3) == ACTIVE | hidden, ('switch hidden flags', label)
                    assert result[s['_other_channel_activity']] == bool(hidden & UNREAD), ('switch activity', label)
                    assert result[s['_current_channel_idx']] == target, ('switch input window', label)
                    if split and hidden:
                        if '_split_action' in s:
                            focus_call = f"    ld l,6\n    call {s['_split_action']}\n"
                        else:
                            entry = overlay_entry(sample, args.folder, s, 7, 6)
                            focus_call = f'    call {entry}\n'
                        alternate = probe.run(sample, focus_call)
                        assert alternate[s['_other_channel_activity']] == bool(hidden & UNREAD), ('focus activity', label)
                        for name in ('_pane_focus', '_pane_cur', '_current_channel_idx', '_other_channel_activity'):
                            assert result[s[name]] == alternate[s[name]], ('switch/focus differ', label, name)
                        assert tuple(flags(result, i) for i in (1, 2, 3)) == tuple(flags(alternate, i) for i in (1, 2, 3))
            checked.append('AUD-04 switch activity/focus/normal')

        if args.case != 'all':
            print(f"Pane routing: {', '.join(checked)} PASS")
            return

        # pane_show units: the live pane, the other pane, a hidden window.
        for idx, shown, swapped in ((1, 1, False), (2, 1, True), (3, 0, False), (0, 0, False)):
            sample = setup(True)
            result = probe.run(sample, f'''    ld l,{idx}
    call {s['_pane_show']}
    ld a,l
    ld ($1810),a
''')
            assert result[0x1810] == shown, ('pane_show', idx, result[0x1810])
            want = (((7, 0, 0, 3, 4), (10, 0, 0, 1, 2), 1, 32, 32) if swapped else
                    ((10, 0, 0, 1, 2), (7, 0, 0, 3, 4), 0, 0, 31))
            assert context(result) == want, ('pane_show context', idx, context(result))
        checked.append('pane_show')

        # pane_restore: back to the focused pane, but not during a deferred wrap.
        for deferred in (0, 1):
            sample = setup(True)
            sample[s['_pane_cur']] = 1
            sample[s['_pane_x0']], sample[s['_pane_w']] = 32, 32
            sample[s['_main_line']], sample[s['_last_ts_hour']], sample[s['_last_ts_minute']] = 7, 3, 4
            sample[s['_pane_saved']:s['_pane_saved'] + 5] = bytes((10, 0, 0, 1, 2))
            sample[s['_deferred_wrap_active']] = deferred
            result = probe.run(sample, f"    call {s['_pane_restore']}\n")
            want = (((7, 0, 0, 3, 4), (10, 0, 0, 1, 2), 1, 32, 32) if deferred else
                    ((10, 0, 0, 1, 2), (7, 0, 0, 3, 4), 0, 0, 31))
            assert context(result) == want, ('pane_restore', deferred, context(result))
        checked.append('pane_restore')

        # Traffic through the parser.
        sample = setup(True)
        result = parse(sample, ':bob!u@h PRIVMSG #right :hola desde el panel derecho', then_restore=True)
        assert pixels(result, 7, 16, 31) and not pixels(result, 7, 0, 15), 'right pane line not at row 7'
        assert not any(pixels(result, row, 0, 31) for row in range(4, 20) if row != 7), 'stray output'
        assert not flags(result, 2) & (UNREAD | MENTION), ('right pane window marked', flags(result, 2))
        assert context(result) == ((10, 0, 0, 1, 2), (8, 0, 0, 3, 4), 0, 0, 31), context(result)
        checked.append('unfocused pane')

        sample = setup(True)
        result = parse(sample, ':bob!u@h PRIVMSG #left :hola, panel izquierdo')
        assert pixels(result, 10, 0, 15) and not pixels(result, 10, 16, 31), 'left pane line not at row 10'
        assert result[s['_main_line']] == 11 and result[s['_pane_cur']] == 0
        assert not flags(result, 1) & (UNREAD | MENTION)
        checked.append('focused pane')

        # Empty ACTION ends the prefix row once, including an exact pane fit.
        # A following body still wraps, and a prefix already over the edge
        # still consumes its second row.
        for slot, width in ((1, 31), (2, 32)):
            for nick_length in (width - 4, width - 3, width - 2):
                for body in ('', 'x'):
                    sample = setup(True)
                    sample[s['_main_line']] = 4
                    sample[s['_pane_saved']] = 4
                    channel = '#left' if slot == 1 else '#right'
                    nick = 'b' * nick_length
                    result = parse(sample, f':{nick}!u@h PRIVMSG {channel} :\x01ACTION {body}\x01')
                    rows = 1 + int(nick_length + 3 + len(body) > width)
                    want = (4 + rows, 0, 0)
                    actual = tuple(result[s[name]] for name in CONTEXT[:3])
                    assert actual == want, ('ACTION cursor', slot, nick_length, body, actual, want)
                    assert result[s['_deferred_wrap_active']] == 0, 'ACTION wrap still active'
                    other_first, other_last = (16, 31) if slot == 1 else (0, 15)
                    assert not any(pixels(result, row, other_first, other_last) for row in range(4, 20)), \
                        ('ACTION leaked to other pane', slot, nick_length, body)
        checked.append('ACTION prefix boundary')

        # Finishing an empty full prefix clears indentation before the final
        # newline; column 64 remains the cancellation sentinel in either pane.
        for width in (31, 32):
            for column in (width, 64):
                sample = setup(True)
                sample[s['_pane_w']] = width
                sample[s['_main_line']] = 4
                sample[s['_main_col']] = column
                sample[s['_wrap_indent']] = 3
                sample[s['_deferred_wrap_active']] = 1
                sample[s['_deferred_wrap_p']:s['_deferred_wrap_p'] + 2] = LINE.to_bytes(2, 'little')
                string(sample, LINE, '')
                result = probe.run(sample, f"    call {s['_deferred_wrap_step']}\n")
                want = (4, 64, 0) if column == 64 else (5, 0, 0)
                actual = tuple(result[s[name]] for name in CONTEXT[:3])
                assert actual == want, ('empty prefix finish', width, column, actual, want)
                assert result[s['_deferred_wrap_active']] == 0
        checked.append('empty wrap indent/sentinel')

        for text, flag in (('nadie te nombra', UNREAD), ('ana: mira esto', MENTION)):
            sample = setup(True)
            result = parse(sample, f':bob!u@h PRIVMSG #third :{text}')
            assert not any(pixels(result, row, 0, 31) for row in range(4, 20)), ('third window printed', text)
            assert flags(result, 3) & flag, ('third window flag', text, flags(result, 3))
            assert context(result)[:3] == ((10, 0, 0, 1, 2), (7, 0, 0, 3, 4), 0), context(result)
        checked.append('third window')

        # The parser starts from the focused pane: a line that prints nothing
        # still brings it back after output in the other pane.
        sample = setup(True)
        sample[s['_pane_cur']] = 1
        sample[s['_pane_x0']], sample[s['_pane_w']] = 32, 32
        sample[s['_main_line']], sample[s['_last_ts_hour']], sample[s['_last_ts_minute']] = 7, 3, 4
        sample[s['_pane_saved']:s['_pane_saved'] + 5] = bytes((10, 0, 0, 1, 2))
        result = parse(sample, ':irc.example PONG irc.example :token')
        assert context(result)[2:] == (0, 0, 31), ('parse entry restore', context(result))
        checked.append('parser restore')

        # Normal mode keeps today's routing.
        sample = setup(False)
        result = parse(sample, ':bob!u@h PRIVMSG #right :no se ve')
        assert not any(pixels(result, row, 0, 31) for row in range(3, 20)), 'normal mode printed a hidden window'
        assert flags(result, 2) & UNREAD
        sample = setup(False)
        result = parse(sample, ':bob!u@h PRIVMSG #left :se ve')
        assert pixels(result, 10, 0, 31) and result[s['_main_line']] == 11
        checked.append('normal mode')

        # AUD-06: NICK on a visible query requests a header redraw in split mode.
        sample = setup(True)
        string(sample, s['_channels'] + 2 * 32, 'bob')
        sample[s['_channels'] + 2 * 32 + 30] = ACTIVE | 0x02
        sample[s['_pane_req']] = 0
        result = parse(sample, ':bob!u@h NICK :bobby', then_restore=True)
        assert result[s['_pane_req']] & 1, 'NICK on visible query did not request header redraw'
        checked.append('nick header req')

        # AUD-05: srvlog_route returns 1 when srvlog.rows != 0 and INBOX_ERROR is set.
        sample = setup(True)
        sample[s['_srvlog'] + 1] = 1
        sample[s['_inbox_flags']] = 2  # INBOX_ERROR
        result = probe.run(sample, f'''    call {s['_srvlog_route']}
    ld a,l
    ld ($1810),a
''')
        assert result[0x1810] == 1, ('srvlog_route INBOX_ERROR L', result[0x1810])
        checked.append('srvlog_route error')
        print(f"Pane routing: {', '.join(checked)} PASS")


if __name__ == '__main__':
    main()
