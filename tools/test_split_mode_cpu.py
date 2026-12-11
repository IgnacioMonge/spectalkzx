"""Split view, T5: mode, headers, focus, window changes and closing.

Resident split_action(7) toggles split view: with fewer than two windows it refuses
(pane_split stays 0); otherwise the left pane (focused) gets the current
window and the right pane the previous one from the navigation history,
both panes and their cursors start empty at row 4, row 3 carries the
headers in ATTR_MSG_TIME and the divider runs down byte 15 (mask $04) from
row 4 to row 19, never into the header row. Focus tags stay flush with the
screen edges with one pixel of padding around the visible glyphs at both ends.
split_action(6), TRUE VIDEO, moves the focus:
the current window, its pane's output context and the header tag follow; the
input keeps the theme's colours. Turning it off restores the 64-column layout.

Resident: switch_to_channel() in split view puts the window into the
focused pane (clearing it) or, when the other pane shows it, moves the
focus there; remove_channel() of a visible window leaves its pane for
split_refresh, which refills it (or ends split view with one window
left); clear_main() clears only the focused pane, overlay_exit_full()
rebuilds the whole layout; pagination pauses after 15 rows in a pane.
idle_poll refreshes pane_req even during queued or partial RX. Split controls
must never dispatch an overlay; the !theme sweep sets pane_req bit 0 in split only.
Spectranext runs the controls from the Inbox page copy of SPCTLK10 under the
Page B model of tools/spxn_page_model.py: still no overlay dispatch and no
atlas open, and every run must leave the ROM out and the shared page selected.

Usage: tools/test_split_mode_cpu.py BUILD_FOLDER
       tools/test_split_mode_cpu.py BUILD_FOLDER --case submit
"""
import argparse
from pathlib import Path
import tempfile

import spxn_page_model
from test_audit_fixes_cpu import jump, string
from test_autologin_cpu import overlay_entry, target_kind
from test_split_pane_cpu import Probe
from test_split_stamp_cpu import IKKLE
from test_theme_cpu import execute, linked_machine, linked_run

ACTIVE, QUERY, UNREAD, MENTION = 0x01, 0x02, 0x04, 0x08
TIME, INPUT, INPUT_BG = 12, 6, 7
DIVIDER = 0x04


def address(row, line, byte):
    y = row * 8 + line
    return 0x4000 | ((y & 0xC0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2) | byte


def header_model(names, focus, ikkle):
    """Row 3 bitmap (8 scanlines x 32 bytes) for the two pane names."""
    rows = [bytearray(32) for _ in range(8)]

    for pane, raw in enumerate(names):
        name = raw[1:] if raw[:1] in ("#", "&") else raw
        ink = []
        for i, ch in enumerate(name[:21]):
            code = ord(ch)
            if code >= 96:
                code -= 32
            if not 32 <= code < 96:
                continue
            glyph = ikkle[(code - 32) * 2 : (code - 32) * 2 + 2]
            for k in range(4):
                value = glyph[k // 2] >> 4 if k % 2 == 0 else glyph[k // 2] & 15
                ink.extend(
                    (4 * i + bit, k + 1) for bit in range(4) if value & (8 >> bit)
                )
        if not ink:
            continue
        left = min(x for x, _ in ink)
        right = max(x for x, _ in ink)
        offset = 1 - left if pane == 0 else 254 - right
        if pane == focus:
            for x in range(offset + left - 1, offset + right + 2):
                for line in range(6):
                    rows[line][x >> 3] |= 0x80 >> (x & 7)
        for x, line in ink:
            x += offset
            rows[line][x >> 3] ^= 0x80 >> (x & 7)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--case', choices=('all', 'submit'), default='all')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='split-mode-cpu-') as temporary:
        probe = Probe(args.folder, Path(temporary))
        s = probe.symbols
        for name in ('_pane_req', '_pane_switch'):
            assert name in s, f'build has no {name}'
        kind = target_kind(s)
        ikkle = bytes(probe.memory[s['ikkle_packed']:s['ikkle_packed'] + 128])
        assert ikkle[:52] == IKKLE[:52]
        record = probe.record
        if kind == 'next':
            from bpe_build import NEXT_THEME1_INPUT
            theme_input = (NEXT_THEME1_INPUT[0], record[INPUT_BG])
        else:
            theme_input = (record[INPUT], record[INPUT_BG])

        def setup(windows=('Server', '#b', '#a', 'carol'), current=1, history=(2,), stub_input=True):
            sample = probe.base(0, 64)
            for name in ('_badge_flash_on', '_net_pump_rx', '_mention_beep'):
                sample[s[name]] = 0xC9
            # ui_err/notify count into $1812; redraw_input_full into $1813.
            for name, counter in (('_ui_err', 0x1812), ('_redraw_input_full', 0x1813)):
                if name == '_redraw_input_full' and not stub_input:
                    continue
                at = s[name]
                sample[at:at + 8] = b'\x3a' + counter.to_bytes(2, 'little') + b'\x3c\x32' + \
                    counter.to_bytes(2, 'little') + b'\xc9'
            channels = s['_channels']
            sample[channels:channels + 320] = bytes(320)
            for slot, name in enumerate(windows):
                string(sample, channels + slot * 32, name)
                sample[channels + slot * 32 + 30] = ACTIVE | (QUERY if name[0] not in '#&' and slot else 0)
            sample[s['_channel_count']] = len(windows)
            sample[s['_current_channel_idx']] = current
            sample[s['_cur_chan_ptr']:s['_cur_chan_ptr'] + 2] = (channels + current * 32).to_bytes(2, 'little')
            sample[s['_nav_history']:s['_nav_history'] + len(history)] = bytes(history)
            sample[s['_nav_hist_ptr']] = len(history)
            sample[s['_theme_attrs'] + INPUT] = theme_input[0]
            sample[s['_theme_attrs'] + INPUT_BG] = theme_input[1]
            for a in range(0x4000, 0x5800):
                sample[a] = 0x5A
            return sample

        def run_split(sample, entry, before=''):
            if '_split_action' not in s:
                # Replay the original KICK against an overlay-based build too.
                target = overlay_entry(sample, args.folder, s, 7, entry)
                return probe.run(sample, f"{before}    call {target}\n")
            target = s['_split_refresh'] if entry == 8 else s['_split_action']
            argument = '' if entry == 8 else f'    ld l,{entry}\n'
            at = s['_overlay_exec']
            sample[at:at + 11] = bytes.fromhex('e1c1e53a15183c321518c9')
            if spxn_page_model.paged_split(s):
                spxn_page_model.fence(sample, s, '_ovl_open')   # no atlas load either
            result = probe.run(sample, f'''{before}{argument}    call {target}
''')
            assert result[0x1815] == 0, ('split dispatched overlay', entry)
            return result

        def check_header(result, names, focus):
            want = header_model(names, focus, ikkle)
            for line in range(8):
                for byte in range(32):
                    got = result[address(3, line, byte)]
                    assert got == want[line][byte], ('header', names, focus, line, byte, hex(got),
                                                     hex(want[line][byte]))
            # Measure the cut-out directly against its solid tag on scanline 0.
            tag = [x for x in range(256)
                   if result[address(3, 0, x >> 3)] & (0x80 >> (x & 7))]
            if tag:
                ink = [x for x in tag if any(
                    not result[address(3, line, x >> 3)] & (0x80 >> (x & 7))
                    for line in range(1, 5))]
                assert (tag[0] if focus == 0 else tag[-1]) == (0 if focus == 0 else 255), \
                    ('tag edge', names, focus, tag)
                assert ink and (min(ink) - tag[0], tag[-1] - max(ink)) == (1, 1), \
                    ('visible padding', names, focus, ink, tag)
            for cell in range(32):
                assert result[0x5800 + 3 * 32 + cell] == record[TIME], ('header attr', cell)

        def check_divider(result):
            for row in range(4, 20):
                for line in range(8):
                    assert result[address(row, line, 15)] & 0x0F == DIVIDER, ('divider', row, line)

        def pane_blank(result, pane, rows=range(4, 20)):
            first = 16 * pane
            for row in rows:
                for line in range(8):
                    for byte in range(first, first + 16):
                        value = result[address(row, line, byte)]
                        if byte == 15:
                            value &= 0xF0
                        if value:
                            return False
            return True

        done = []
        # AUD-01: KICK must not silently redirect a draft before its replacement
        # header is visible. Execute ENTER's real submission and parser paths.
        sample = bytearray(run_split(setup(windows=('Server', '#a', '#b', '#c')), 7))
        for name in ('_notify_nb', '_draw_status_bar', '_channel_context_banner', '_cursor_hide', '_cursor_show'):
            sample[s[name]] = 0xC9
        for name in ('_overlay_mode', '_show_names_list', '_sw_active', '_pagination_active',
                     '_channel_context_pending', '_auth_mode', '_autoaway_active', '_hist_count', '_hist_head'):
            sample[s[name]] = 0
        sample[s['_connection_state']] = 3
        string(sample, s['_irc_nick'], 'ana')
        draft = 'draft must wait'
        string(sample, s['_line_buffer'], draft)
        sample[s['_line_len']] = sample[s['_cursor_pos']] = len(draft)
        queued, partial = b'PING :queued\r\n', b':bob!u@h PRIV'
        sample[s['_ring_buffer']:s['_ring_buffer'] + len(queued)] = queued
        string(sample, s['_rx_line'], partial.decode())
        for name, value in (('_rb_head', len(queued)), ('_rb_tail', 0), ('_rx_pos', len(partial))):
            sample[s[name]:s[name] + 2] = value.to_bytes(2, 'little')
        sample[address(10, 3, 20)] = 0xA5
        other_before = bytes(sample[address(row, line, cell)]
                             for row in range(4, 20) for line in range(8) for cell in range(16, 32))
        string(sample, 0x1900, ':op!u@h KICK #a ana :bye')
        sample = bytearray(probe.run(sample, f"    ld hl,0x1900\n    call {s['_parse_irc_message']}\n"))
        assert sample[s['_pane_req']] & 2 and sample[s['_current_channel_idx']] == 2, 'KICK replacement target'
        assert int.from_bytes(sample[s['_cur_chan_ptr']:s['_cur_chan_ptr'] + 2], 'little') == s['_channels'] + 64
        assert bytes(sample[s['_channels'] + 64:s['_channels'] + 67]) == b'#c\0'
        assert sample[s['_pane_win'] + 1] == 1, 'KICK displaced the other pane'
        check_header(sample, ('#a', '#b'), 0)

        def input_call(sample, target):
            # ticks dumps may include banks after the CPU's 64K address space.
            # Keep ticks here too so Next executes with the z80n instruction set.
            sample = bytearray(sample[:0x10000])
            jump(sample, s['_net_send_string'], 0x1400)
            jump(sample, s.get('_net_send_line', s.get('_uart_send_line')), 0x1440)
            result = execute(sample, f'''    ld hl,$1b00
    ld ($1810),hl
    call {s[target]}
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
            end = int.from_bytes(result[0x1810:0x1812], 'little')
            assert 0x1B00 <= end <= 0x1C00, ('input wire capture pointer', end)
            assert result[0x1815] == 0, 'split/input dispatched overlay'
            return bytearray(result[:0x10000]), bytes(result[0x1B00:end])

        def waiting(sample):
            assert bytes(sample[s['_line_buffer']:s['_line_buffer'] + len(draft) + 1]) == draft.encode() + b'\0'
            assert (sample[s['_line_len']], sample[s['_cursor_pos']], sample[s['_hist_count']]) == (len(draft), len(draft), 0)
            assert bytes(sample[s['_ring_buffer']:s['_ring_buffer'] + len(queued)]) == queued
            assert bytes(sample[s['_rx_line']:s['_rx_line'] + len(partial)]) == partial
            assert int.from_bytes(sample[s['_rx_pos']:s['_rx_pos'] + 2], 'little') == len(partial)

        for _ in range(2):
            sample, wire = input_call(sample, '_submit_input')
            assert not wire, 'ENTER sent draft under stale header'
            waiting(sample)
        for _ in range(2):
            sample, wire = input_call(sample, '_idle_poll')
            assert not wire, 'header refresh automatically retried ENTER'
            waiting(sample)
        assert sample[s['_pane_req']] == 0 and tuple(sample[s['_pane_win']:s['_pane_win'] + 2]) == (2, 1)
        check_header(sample, ('#c', '#b'), 0)
        assert bytes(sample[address(row, line, cell)]
                     for row in range(4, 20) for line in range(8) for cell in range(16, 32)) == other_before
        sample, wire = input_call(sample, '_submit_input')
        assert wire == b'PRIVMSG #c :draft must wait\r\n', ('ENTER replacement wire', wire)
        assert sample[s['_line_len']] == 0 and sample[s['_hist_count']] == 1
        sample, wire = input_call(sample, '_submit_input')
        assert not wire and sample[s['_hist_count']] == 1, 'empty ENTER retried prior draft'
        done.append('AUD-01 KICK/real ENTER/busy idle/no automatic retry')

        # A single RX batch closes #a and immediately addresses its replacement.
        # Rendering must survive both the normal view and the open switcher.
        following = ':bob!u@h PRIVMSG #c :replacement line'
        reference = bytearray(run_split(setup(windows=('Server', '#b', '#c'), current=2, history=(1,)), 7))
        string(reference, s['_irc_nick'], 'ana')
        reference[s['_nick_color_mode']] = 0
        reference[s['_inbox_capture']] = 0xC9
        string(reference, 0x1900, following)
        finish_wrap = f'''batch_wrap:
    ld a,({s['_deferred_wrap_active']})
    or a
    jr z,batch_wrap_done
    call {s['_deferred_wrap_step']}
    jr batch_wrap
batch_wrap_done:
'''
        reference = probe.run(reference, f"    ld hl,0x1900\n    call {s['_parse_irc_message']}\n" + finish_wrap)
        for switcher in (0, 1):
            batch = bytearray(run_split(setup(windows=('Server', '#a', '#b', '#c')), 7))
            for name in ('_notify_nb', '_draw_status_bar', '_channel_context_banner', '_inbox_capture'):
                batch[s[name]] = 0xC9
            for name in ('_in_inkey', '_classic_clock_poll_rx', '_clock_poll_rx', '_net_take_closed'):
                if name in s:
                    batch[s[name]:s[name] + 4] = bytes.fromhex('210000c9')
            for name in ('_overlay_mode', '_show_names_list', '_pagination_active',
                         '_channel_context_pending', '_auth_mode', '_rx_overflow', '_disconnecting_in_progress',
                         '_show_timestamps', '_nick_color_mode'):
                batch[s[name]] = 0
            batch[s['_sw_active']] = switcher
            batch[s['_connection_state']] = 3
            string(batch, s['_irc_nick'], 'ana')
            pending = (':op!u@h KICK #a ana :bye\r\n' + following + '\r\n').encode()
            batch[s['_ring_buffer']:s['_ring_buffer'] + len(pending)] = pending
            for name, value in (('_rb_head', len(pending)), ('_rb_tail', 0), ('_rx_pos', 0)):
                batch[s[name]:s[name] + 2] = value.to_bytes(2, 'little')
            batch[address(10, 3, 20)] = 0xA5
            other_before = bytes(batch[address(row, line, cell)]
                                 for row in range(4, 20) for line in range(8) for cell in range(16, 32))
            other_attrs = bytes(batch[0x5800 + row * 32 + cell]
                                for row in range(4, 20) for cell in range(16, 32))
            for _ in range(8):
                batch = probe.run(bytearray(batch), f"    call {s['_process_irc_data']}\n" + finish_wrap +
                                  f"    call {s['_idle_poll']}\n")
                if (int.from_bytes(batch[s['_rb_tail']:s['_rb_tail'] + 2], 'little') == len(pending)
                        and not batch[s['_pane_req']] and not batch[s['_deferred_wrap_active']]):
                    break
            assert int.from_bytes(batch[s['_rb_tail']:s['_rb_tail'] + 2], 'little') == len(pending), ('batch RX left queued', switcher)
            assert not batch[s['_pane_req']] and tuple(batch[s['_pane_win']:s['_pane_win'] + 2]) == (2, 1), ('batch refill', switcher)
            check_header(batch, ('#c', '#b'), 0)
            assert not pane_blank(batch, 0), ('replacement PRIVMSG disappeared', switcher)
            assert batch[s['_main_line']] == reference[s['_main_line']] and not batch[s['_deferred_wrap_active']], \
                ('replacement PRIVMSG cursor', switcher, batch[s['_main_line']], reference[s['_main_line']])
            for row in range(4, 20):
                for line in range(8):
                    start = address(row, line, 0)
                    assert batch[start:start + 16] == reference[start:start + 16], ('replacement PRIVMSG pixels', switcher, row, line)
                start = 0x5800 + row * 32
                assert batch[start:start + 16] == reference[start:start + 16], ('replacement PRIVMSG attributes', switcher, row)
            assert bytes(batch[address(row, line, cell)]
                         for row in range(4, 20) for line in range(8) for cell in range(16, 32)) == other_before, \
                ('replacement PRIVMSG changed the other pane', switcher)
            assert bytes(batch[0x5800 + row * 32 + cell]
                         for row in range(4, 20) for cell in range(16, 32)) == other_attrs, \
                ('replacement PRIVMSG recoloured the other pane', switcher)
            assert batch[0x1815] == 0, ('batch refill dispatched overlay', switcher)
        done.append('AUD-01 KICK/PRIVMSG same batch/visible line/switcher')
        if args.case == 'submit':
            print(f"Split mode: {', '.join(done)} PASS")
            return

        # Refusal with a single window.
        sample = setup(windows=('Server',), current=0, history=())
        result = run_split(sample, 7)
        assert result[s['_pane_split']] == 0 and result[0x1812] == 1, 'one window must be refused'
        done.append('refusal')

        # Activation: left = current (#b), right = previous (#a).
        result = run_split(setup(), 7)
        assert result[s['_pane_split']] == 1
        assert tuple(result[s['_pane_win']:s['_pane_win'] + 2]) == (1, 2), 'pane windows'
        assert (result[s['_pane_focus']], result[s['_pane_cur']], result[s['_pane_x0']],
                result[s['_pane_w']]) == (0, 0, 0, 31)
        assert result[s['_main_line']] == 4 and result[s['_pane_saved']] == 4, 'both cursors on row 4'
        assert pane_blank(result, 0) and pane_blank(result, 1), 'panes not cleared'
        check_divider(result)
        check_header(result, ('#b', '#a'), 0)
        assert (result[s['_theme_attrs'] + INPUT], result[s['_theme_attrs'] + INPUT_BG]) == theme_input
        done.append('activation')

        # A header redraw keeps the top of a stamp that row 4 borrowed.
        sample = bytearray(run_split(setup(), 7))
        sample[address(3, 7, 0)] = 0xEE
        sample[address(3, 7, 16)] = 0x4A
        sample[s['_pane_req']] = 1
        result = run_split(sample, 8)
        assert (result[address(3, 7, 0)], result[address(3, 7, 16)]) == (0xEE, 0x4A), 'stamp top erased'
        assert result[address(3, 7, 15)] == 0 and result[s['_pane_req']] == 0
        done.append('stamp kept')

        # The right window falls back to the next one in selector order.
        result = run_split(setup(history=(1,)), 7)
        assert tuple(result[s['_pane_win']:s['_pane_win'] + 2]) == (1, 2), 'fallback window'
        done.append('fallback')

        # Focus to the right pane and back.
        active = bytearray(run_split(setup(), 7))
        active[0x1813] = 0
        result = run_split(bytearray(active), 6)
        assert (result[s['_pane_focus']], result[s['_pane_cur']], result[s['_current_channel_idx']],
                result[s['_pane_x0']], result[s['_pane_w']]) == (1, 1, 2, 32, 32), 'focus right'
        assert result[s['_cur_chan_ptr']] | result[s['_cur_chan_ptr'] + 1] << 8 == s['_channels'] + 64
        assert (result[s['_theme_attrs'] + INPUT], result[s['_theme_attrs'] + INPUT_BG]) == theme_input, \
            'input colour changed with the focus'
        assert result[0x1813], 'input not redrawn'
        check_header(result, ('#b', '#a'), 1)
        right = bytearray(result)
        result = run_split(bytearray(right), 6)
        assert (result[s['_pane_focus']], result[s['_current_channel_idx']]) == (0, 1)
        assert (result[s['_theme_attrs'] + INPUT], result[s['_theme_attrs'] + INPUT_BG]) == theme_input
        check_header(result, ('#b', '#a'), 0)
        done.append('focus')

        # EDIT owns row 2. Focus moves under the highlighted tab until it is confirmed.
        sample = bytearray(active)
        sample[s['_sw_active']] = 1
        sample[s['_sw_sel']] = 3
        for keypress, destination in ((1, (1, 3)), (2, (3, 2))):
            view = sample
            for _ in range(keypress):
                view = run_split(bytearray(view), 6)
            assert view[s['_sw_active']] and view[s['_sw_sel']] == 3
            check_header(view, ('#b', '#a'), keypress % 2)
            for line in range(8):
                start = address(2, line, 0)
                assert view[start:start + 32] == sample[start:start + 32], 'focus erased EDIT tabs'
            # ENTER and a digit both commit the chosen slot through switch_or_notify.
            view = probe.run(bytearray(view), f"    ld l,3\n    call {s['_switch_or_notify']}\n")
            assert tuple(view[s['_pane_win']:s['_pane_win'] + 2]) == destination
        single = setup()
        single[s['_sw_active']] = 1
        single = run_split(single, 6)
        assert not single[s['_pane_split']] and single[s['_current_channel_idx']] == 1
        done.append('focus and assignment with EDIT open')

        # Measure visible ink, including narrow and full-width end glyphs.
        for names in (('#M', '&W'), ('#AB', '&BA'), ('#C', '&I'), ('#IL', '&JI'),
                      ('#irc', '&Irc'), ('#iii', '&lll'), ('#IABCI', '&LXYZJ'),
                      ('#[]', '&()'), ('#a#b', '&c$d'), ('#', '&'), ('#   ', '&  I'),
                      ('#a&', '&b#'), ('#ab$', '&ab%'), ('#' + '%' * 21, '&' + '#' * 21),
                      ('#ABCDEFGHIJKLMNOPQRSTUVWX', '&W0123456789ABCDEFGHIJKLMN')):
            result = run_split(setup(windows=('Server', *names)), 7)
            check_header(result, names, 0)
            result = run_split(bytearray(result), 6)
            check_header(result, names, 1)
        done.append('flush tags, one pixel around ink, narrow/wide/long names')

        # Keep the real renderer: each control redraws once and invalidates
        # the cache through redraw_input_full itself.
        input_active = run_split(setup(stub_input=False), 7)
        for entry in (8, 6):
            sample = bytearray(input_active[:0x10000])  # ticks dumps can include extra memory.
            text = 'typed text crosses the input row boundary; keep every character and cursor'
            string(sample, s['_line_buffer'], text)
            for name, value in (('_line_len', len(text)), ('_cursor_pos', 64),
                                ('_cursor_visible', 1), ('_pane_req', 1)):
                sample[s[name]] = value
            cache = s['_input_cache_char']
            sample[cache:cache + 128] = b'X' * 128
            expected = probe.run(bytearray(sample), f"    call {s['_redraw_input_full']}\n")
            if '_split_action' not in s:
                target = overlay_entry(sample, args.folder, s, 7, entry)
            else:
                target = s['_split_refresh'] if entry == 8 else s['_split_action']
            stops = {s[name]: name for name in ('_redraw_input_full', '_input_cache_invalidate', '_overlay_exec')}
            calls = []
            machine = linked_machine(sample, target, stops)
            machine.l = entry
            linked_run(machine, stops, lambda machine, name, sp: calls.append(name))
            result = machine.memory
            assert calls == ['_redraw_input_full', '_input_cache_invalidate'], \
                ('split input invalidation', entry, calls)
            for row in (22, 23):
                for line in range(8):
                    start = address(row, line, 0)
                    assert result[start:start + 32] == expected[start:start + 32], \
                        ('split input pixels/cursor', entry, row, line)
                start = 0x5800 + row * 32
                assert result[start:start + 32] == expected[start:start + 32], ('split input attrs', entry, row)
            assert result[cache:cache + 128] == expected[cache:cache + 128], ('split input cache', entry)
            assert bytes(result[s['_line_buffer']:s['_line_buffer'] + len(text) + 1]) == text.encode() + b'\0'
            assert (result[s['_line_len']], result[s['_cursor_pos']], result[s['_cursor_visible']]) == \
                (len(text), 64, 1), ('split input state', entry)
        done.append('input redraw/invalidation')

        # switch_to_channel: a new window enters the focused pane, cleared.
        sample = bytearray(active)
        for row in range(4, 20):
            for line in range(8):
                sample[address(row, line, 3)] = 0xFF
        sample[s['_main_line']] = 12
        result = probe.run(sample, f'''    ld l,3
    call {s['_switch_to_channel']}
''')
        assert tuple(result[s['_pane_win']:s['_pane_win'] + 2]) == (3, 2) and result[s['_current_channel_idx']] == 3
        assert result[s['_main_line']] == 4 and pane_blank(result, 0), 'focused pane not reset'
        assert result[s['_pane_req']] & 1, 'header redraw not requested'
        check_divider(result)
        # ...and the window of the other pane moves the focus there.
        result = probe.run(bytearray(active), f'''    ld l,2
    call {s['_switch_to_channel']}
''')
        assert tuple(result[s['_pane_win']:s['_pane_win'] + 2]) == (1, 2)
        assert (result[s['_pane_focus']], result[s['_pane_cur']], result[s['_current_channel_idx']]) == (1, 1, 2)
        done.append('switch_to_channel')

        # Closing the right pane's window: resident refresh refills the pane.
        result = probe.run(bytearray(active), f'''    ld l,2
    call {s['_remove_channel']}
''')
        assert result[s['_pane_win'] + 1] == 0xFF and result[s['_pane_req']] & 2, 'closed pane not marked'
        closed_right = bytearray(result)
        result = run_split(bytearray(closed_right), 8)
        wins = tuple(result[s['_pane_win']:s['_pane_win'] + 2])
        assert wins[0] == 1 and wins[1] not in (0xFF, 1), ('refill', wins)
        assert result[s['_pane_req']] == 0
        done.append('close/refill')

        # idle_poll must redraw without borrowing queued or partial RX storage.
        for queued_length, partial_length in ((0, 0), (13, 0), (0, 9), (13, 9)):
            sample = bytearray(closed_right)
            for name in ('_overlay_mode', '_show_names_list', '_sw_active', '_deferred_wrap_active',
                         '_pagination_active', '_channel_context_pending', '_auth_mode'):
                sample[s[name]] = 0
            for name, value in (('_rb_head', queued_length), ('_rb_tail', 0), ('_rx_pos', partial_length)):
                sample[s[name]:s[name] + 2] = value.to_bytes(2, 'little')
            for name in ('_ring_buffer', '_rx_line'):
                sample[s[name]:s[name] + 16] = bytes(range(16))
            result = probe.run(sample, f"    call {s['_idle_poll']}\n")
            label = (queued_length, partial_length)
            assert result[0x1815] == 0, ('idle split dispatched overlay', label)
            assert result[s['_pane_req']] == 0, ('idle did not refresh busy RX', label)
            assert tuple(result[s['_pane_win']:s['_pane_win'] + 2]) == (1, 2), ('idle refill', label)
            check_header(result, ('#b', 'carol'), 0)
            for name in ('_ring_buffer', '_rx_line'):
                assert result[s[name]:s[name] + 16] == sample[s[name]:s[name] + 16], ('idle changed RX', label, name)
            for name in ('_rb_head', '_rb_tail', '_rx_pos'):
                assert result[s[name]:s[name] + 2] == sample[s[name]:s[name] + 2], ('idle changed RX cursor', label, name)
        done.append('resident idle refresh/queued and partial RX/no overlay')

        # TRUE VIDEO must finish a pending refill and still move the focus.
        # A PRIVMSG may arrive after remove_channel, before idle_poll refills.
        for closed in (1, 2):
            for deferred in (False, True):
                sample = bytearray(active)
                for name in ('_inbox_capture', '_draw_status_bar', '_channel_context_banner'):
                    sample[s[name]] = 0xC9
                string(sample, s['_irc_nick'], 'ana')
                sample[s['_nick_color_mode']] = 0
                sample = bytearray(probe.run(sample, f'''    ld l,{closed}
    call {s['_remove_channel']}
'''))
                assert sample[s['_pane_win'] + closed - 1] == 0xFF
                assert sample[s['_pane_req']] & 2
                if deferred:
                    target = '#a' if closed == 1 else '#b'
                    # Mention forces the normal deferred path even for short rows.
                    string(sample, 0x1900, f':bob!u@h PRIVMSG {target} :ana: pending text stays '
                           'in its original pane while the other pane is refilled')
                    sample = bytearray(probe.run(sample, f'''    ld hl,0x1900
    call {s['_parse_irc_message']}
'''))
                    assert sample[s['_deferred_wrap_active']], ('no pending PRIVMSG', closed)
                    assert sample[s['_pane_cur']] == (1 if closed == 1 else 0)
                drain_wrap = f'''pending_wrap:
    ld a,({s['_deferred_wrap_active']})
    or a
    jr z,pending_done
    call {s['_deferred_wrap_step']}
    jr pending_wrap
pending_done:
'''
                # Independent output reference: finish the parser's live pane
                # before asking resident split controls to refill or change focus.
                drained = bytearray(probe.run(bytearray(sample), drain_wrap))
                expected = run_split(drained, 6)
                if deferred:
                    assert not pane_blank(expected, 2 - closed), ('PRIVMSG reference blank', closed)
                    assert pane_blank(expected, closed - 1), ('PRIVMSG reference crossed pane', closed)
                result = run_split(bytearray(sample), 6)
                assert result[0x1813] == 1, ('focus refill redrew input twice', closed, deferred)
                # Also finish any wrap the key wrongly left pending: this exposes
                # text routed to the refilled pane rather than its original pane.
                result = probe.run(bytearray(result), drain_wrap)
                assert result[0x4000:0x5800] == expected[0x4000:0x5800], \
                    ('pending PRIVMSG changed pane', closed, deferred)
                wins = tuple(result[s['_pane_win']:s['_pane_win'] + 2])
                assert wins[0] < 10 and wins[1] < 10 and wins[0] != wins[1], wins
                assert (result[s['_pane_focus']], result[s['_pane_cur']],
                        result[s['_current_channel_idx']]) == (1, 1, wins[1]), \
                    ('focus after refill', closed, deferred, wins)
                assert int.from_bytes(result[s['_cur_chan_ptr']:s['_cur_chan_ptr'] + 2], 'little') == \
                    s['_channels'] + wins[1] * 32
                assert result[s['_pane_req']] == 0 and not result[s['_deferred_wrap_active']]
        done.append('focus after close/pending PRIVMSG')

        # Closing down to one window ends split view.
        sample = setup(windows=('Server', '#b'), current=1, history=(0,))
        sample = bytearray(run_split(sample, 7))
        assert tuple(sample[s['_pane_win']:s['_pane_win'] + 2]) == (1, 0)
        result = probe.run(sample, f'''    ld l,1
    call {s['_remove_channel']}
''')
        result = run_split(bytearray(result), 8)
        assert result[s['_pane_split']] == 0 and result[s['_pane_w']] == 64, 'split not ended'
        # The focus key takes the same safe split-off path with one window.
        sample = setup(windows=('Server', '#b'), current=1, history=(0,))
        sample = bytearray(run_split(sample, 7))
        sample = bytearray(probe.run(sample, f'''    ld l,1
    call {s['_remove_channel']}
'''))
        result = run_split(sample, 6)
        assert (result[s['_pane_split']], result[s['_pane_w']], result[s['_current_channel_idx']]) == \
            (0, 64, 0), 'focus did not end split with one window'
        done.append('last window')

        # A disconnect (reset_all_channels) ends split view at once: the text
        # printed next must survive the idle refresh of the same pass. Text
        # that names the cause is printed after split_end().
        def ink(result, rows):
            return sum(1 for row in rows for line in range(8) for byte in range(32)
                       if result[address(row, line, byte)])

        def disconnect(label, body):
            sample = bytearray(active)
            string(sample, 0x1A00, 'Connection closed by server')
            for name in ('_overlay_mode', '_show_names_list', '_deferred_wrap_active', '_pagination_active',
                         '_channel_context_pending', '_sw_active', '_auth_mode'):
                sample[s[name]] = 0
            result = probe.run(sample, body + f"    call {s['_idle_poll']}\n")
            assert (result[s['_pane_split']], result[s['_pane_x0']], result[s['_pane_w']],
                    result[s['_pane_cur']], result[s['_pane_req']]) == (0, 0, 64, 0, 0), ('disconnect state', label)
            assert result[s['_main_line']] == 4 and ink(result, (3,)) and not ink(result, range(4, 20)), \
                ('disconnect message lost', label)

        disconnect('printed after', f'''    call {s['_reset_all_channels']}
    ld hl,0x1A00
    call {s['_main_print']}
''')
        assert '_split_end' in s, 'build has no _split_end'
        disconnect('printed before', f'''    call {s['_split_end']}
    ld hl,0x1A00
    call {s['_main_print']}
    call {s['_reset_all_channels']}
''')
        # A full-screen overlay (help) or the silent NAMES dispatch owns the
        # screen: nothing is drawn, and the idle refresh ends split view later.
        for mode in (1, 8):
            sample = bytearray(active)
            sample[s['_overlay_mode']] = mode
            screen = bytes(sample[0x4000:0x5B00])
            result = probe.run(sample, f"    call {s['_reset_all_channels']}\n")
            assert bytes(result[0x4000:0x5B00]) == screen, ('disconnect drew under UI mode', mode)
            assert tuple(result[s['_pane_win']:s['_pane_win'] + 2]) == (0xFF, 0xFF) and \
                result[s['_pane_req']] & 2, ('disconnect left the panes', mode)
            sample = bytearray(result)
            sample[s['_overlay_mode']] = 0
            result = run_split(sample, 8)
            assert result[s['_pane_split']] == 0 and result[s['_pane_w']] == 64, 'split not ended after reset'
        # A wrap still pending in the right pane keeps pane_restore from
        # swapping; the left context must be live for the next activation.
        sample = bytearray(active)
        sample[s['_pane_cur']], sample[s['_pane_x0']], sample[s['_pane_w']] = 1, 32, 32
        sample[s['_deferred_wrap_active']] = 1
        result = probe.run(sample, f"    call {s['_reset_all_channels']}\n")
        assert (result[s['_pane_split']], result[s['_pane_x0']], result[s['_pane_w']],
                result[s['_pane_cur']]) == (0, 0, 64, 0), 'disconnect with a pending wrap'
        sample = bytearray(result)
        sample[s['_deferred_wrap_active']] = 0
        string(sample, s['_channels'] + 32, '#b')
        sample[s['_channels'] + 32 + 30] = ACTIVE
        sample[s['_channel_count']] = 2
        for a in range(0x4000, 0x5800):
            sample[a] = 0x5A
        result = run_split(sample, 7)
        assert (result[s['_pane_split']], result[s['_pane_x0']], result[s['_pane_w']],
                result[s['_pane_cur']]) == (1, 0, 31, 0), 'split on after a disconnect'
        assert pane_blank(result, 0) and pane_blank(result, 1), 'split on after a disconnect left a pane dirty'
        done.append('disconnect')

        # Turning split view off.
        result = run_split(bytearray(right), 7)
        assert (result[s['_pane_split']], result[s['_pane_x0']], result[s['_pane_w']]) == (0, 0, 64)
        assert result[s['_main_line']] == 3 and result[s['_current_channel_idx']] == 2
        assert (result[s['_theme_attrs'] + INPUT], result[s['_theme_attrs'] + INPUT_BG]) == theme_input
        for row in range(3, 20):
            for line in range(8):
                assert not any(result[address(row, line, b)] for b in range(32)), ('off: not cleared', row)
        done.append('off')

        # clear_main clears the focused pane only; overlay_exit_full rebuilds.
        sample = bytearray(active)
        for row in range(4, 20):
            for line in range(8):
                sample[address(row, line, 20)] = 0xFF
                sample[address(row, line, 3)] = 0xFF
        result = probe.run(bytearray(sample), f"    call {s['_clear_main']}\n")
        assert pane_blank(result, 0) and not pane_blank(result, 1), 'clear_main beyond the focused pane'
        sample[s['_overlay_mode']] = 1
        for name in ('_overlay_rx_release', '_notif_clear'):
            sample[s[name]] = 0xC9
        result = probe.run(bytearray(sample), f"    call {s['_overlay_exit_full']}\n")
        assert pane_blank(result, 0) and pane_blank(result, 1) and result[s['_pane_req']] & 1
        check_divider(result)
        done.append('clear_main/overlay exit')

        # Pagination: 15 rows in a pane, 16 in the normal layout.
        for split, lines, pause in ((1, 14, 1), (0, 14, 0), (0, 15, 1)):
            sample = bytearray(active) if split else setup()
            sample[s['_pagination_active']] = 1
            sample[s['_pagination_lines']] = lines
            sample[s['_main_line']] = 10
            at = s['_pagination_pause']
            sample[at:at + 8] = b'\x3e\x01\x32\x14\x18\x2e\x00\xc9'   # ld a,1 / ld ($1814),a / ld l,0 / ret
            result = probe.run(sample, f"    call {s['_main_newline']}\n")
            assert result[0x1814] == pause, ('pagination', split, lines)
        done.append('pagination')

        # !theme sweeps rows 2-20 to the chat background: in split view it
        # asks idle_poll for the headers and the input line again.
        for split in (0, 1):
            sample = bytearray(active)
            sample[s['_pane_split']] = split
            sample[s['_pane_req']] = 0
            result = probe.run(sample, f"    call {s['_reapply_screen_attributes']}\n")
            assert result[s['_pane_req']] & 1 == split, ('theme sweep pane_req', split)
        done.append('theme sweep')

        # Seed old glyphs in both panes, then run !theme with the real
        # theme confirmation overlay. Stub only the loader and unrelated fixed UI.
        dat = (args.folder / 'SPECTALK.DAT').read_bytes()
        theme_offset = s['_theme_raw'] - s['font_lut']
        for focus in (0, 1):
            for source, target_theme in ((4, 1), (1, 4), (2, 3), (3, 2)):
                sample = bytearray(active if focus == 0 else right)
                for name in ('_redraw_fixed_ui', '_overlay_rx_release'):
                    sample[s[name]] = 0xC9
                sample[s['_current_theme']] = source
                sample = bytearray(probe.run(sample, f"    call {s['_apply_theme']}\n"))
                sample[s['_main_line']], sample[s['_main_col']] = 10, 0
                sample[s['_wrap_indent']] = 0
                sample[s['_pane_req']], sample[s['_config_dirty']] = 0, 0
                sample[s['_pane_saved']:s['_pane_saved'] + 5] = bytes((12, 0, 0, 0xFF, 0xFF))
                old_attr = sample[s['_theme_attrs'] + 11]
                for row in (4, 6):
                    for cell in (2, 6, 18, 22):
                        for line, pixels in enumerate((0, 0x66, 0x99, 0x99, 0xFF, 0x99, 0, 0)):
                            sample[address(row, line, cell)] = pixels
                        sample[0x5800 + row * 32 + cell] = old_attr
                before = bytes(sample)
                target = overlay_entry(sample, args.folder, s, 0, 2)
                at = s['_overlay_exec']
                sample[at:at + 6] = bytes.fromhex('e1 c1 e5 c3') + target.to_bytes(2, 'little')
                string(sample, 0x1900, str(target_theme))
                result = probe.run(sample, f"    ld hl,0x1900\n    call {s['_cmd_theme']}\n")
                label = (focus, source, target_theme)
                assert result[s['_current_theme']] == target_theme and result[s['_config_dirty']], label
                if '_pending_theme' in s:
                    pattern = s['_search_pattern']
                    assert result[pattern:pattern + 2] == before[pattern:pattern + 2], label
                else:
                    assert result[s['_search_pattern']] == 1, label
                assert result[s['_pane_req']] & 1, label
                base_attr = dat[theme_offset + (target_theme - 1) * 25 + 5]
                assert base_attr & 7 != (base_attr >> 3) & 7, ('unreadable theme base', label)
                for row in range(4, 20):
                    for cell in range(32):
                        if row >= 10 and cell // 16 == focus:
                            continue  # New confirmation occupies the focused pane from row 10.
                        for line in range(8):
                            at = address(row, line, cell)
                            assert result[at] == before[at], ('!theme old pixels', label, row, cell, line)
                        assert result[0x5800 + row * 32 + cell] == base_attr, ('!theme old base attribute', label, row, cell)
                assert result[s['_main_line']] > 10, ('!theme confirmation cursor', label)
                assert any(result[address(10, line, cell)] != before[address(10, line, cell)]
                           for line in range(8) for cell in range(16 * focus, 16 * focus + 15)), ('!theme confirmation pixels', label)
                assert result[s['_pane_saved']:s['_pane_saved'] + 5] == before[s['_pane_saved']:s['_pane_saved'] + 5], ('!theme moved other cursor', label)
                assert result[s['_pane_focus']] == focus, ('!theme changed focus', label)
        done.append('theme preserves both panes/real confirmation')

        # !theme while the right pane has the focus, then TRUE VIDEO: the input
        # keeps the new theme's colours.
        sample = bytearray(right)
        sample[s['_redraw_fixed_ui']] = 0xC9
        sample[s['_current_theme']] = 2
        result = probe.run(sample, f"    call {s['_apply_theme']}\n")
        new_input = (result[s['_theme_attrs'] + INPUT], result[s['_theme_attrs'] + INPUT_BG])
        assert new_input != theme_input
        result = run_split(bytearray(result), 6)
        assert (result[s['_theme_attrs'] + INPUT], result[s['_theme_attrs'] + INPUT_BG]) == new_input, \
            ('input colour after !theme and focus', new_input)
        done.append('theme focus')

        # AUD-01: pane_switch when pane_cur != pane_focus must not clobber resident code via D.
        sample = bytearray(active)
        sample[s['_pane_cur']] = 1
        sample[s['_pane_x0']], sample[s['_pane_w']] = 32, 32
        sample[s['_pane_saved']:s['_pane_saved'] + 5] = bytes((5, 0, 0, 1, 2))
        corrupt_addr = (s['_pane_win'] + (s['_pane_saved'] & 0xFF00)) & 0xFFFF
        before_byte = sample[corrupt_addr]
        result = probe.run(sample, f'''    ld l,3
    call {s['_pane_switch']}
''')
        assert tuple(result[s['_pane_win']:s['_pane_win'] + 2]) == (3, 2), 'pane_switch corrupted pane_win'
        assert result[corrupt_addr] == before_byte, ('pane_switch wrote via stale D', hex(corrupt_addr))
        done.append('pane_switch D=0')

        # AUD-02: TRUE VIDEO before idle_poll when a pane holds $FF must refill/end safely.
        sample = bytearray(active)
        sample[s['_pane_win'] + 1] = 0xFF
        sample[s['_pane_req']] = 2
        result = run_split(sample, 6)
        wins = tuple(result[s['_pane_win']:s['_pane_win'] + 2])
        assert wins[0] < 10 and wins[1] < 10 and wins[0] != wins[1], ('focus guard refill', wins)
        assert result[s['_current_channel_idx']] < 10 and result[s['_pane_req']] == 0
        assert result[s['_pane_focus']] == 1 and result[s['_current_channel_idx']] == wins[1]
        # Invalid IDs other than $FF need the same guard even without pane_req.
        for invalid in (10, 254):
            sample = bytearray(active)
            sample[s['_pane_win']] = invalid
            sample[s['_pane_req']] = 0
            result = run_split(sample, 6)
            wins = tuple(result[s['_pane_win']:s['_pane_win'] + 2])
            assert wins[0] < 10 and wins[1] < 10 and wins[0] != wins[1], ('invalid refill', wins)
            assert (result[s['_pane_focus']], result[s['_current_channel_idx']]) == (1, wins[1])
        done.append('focus closed guard')

        # AUD-06: entering split view onto the only unread window clears other_channel_activity.
        sample = setup()
        sample[s['_channels'] + 2 * 32 + 30] |= UNREAD
        sample[s['_other_channel_activity']] = 1
        result = run_split(sample, 7)
        assert result[s['_other_channel_activity']] == 0, 'other_channel_activity stale on !split'
        done.append('activity cleared')

        # AUD-07: pagination_cancel_line in split mode stays inside the focused pane on row 19.
        for focus, x0, w, other_col in ((0, 0, 31, 20), (1, 32, 32, 3)):
            sample = bytearray(active) if focus == 0 else bytearray(right)
            sample[s['_theme_attrs'] + 15] = 0x42
            for line in range(8):
                sample[address(19, line, other_col)] = 0xA5
            sample[0x5800 + 19 * 32 + other_col] = 0x3C
            string(sample, 0x1A00, 'Cancelled')
            result = probe.run(sample, f'''    ld hl,0x1A00
    call {s['_pagination_cancel_line']}
''')
            for line in range(8):
                assert result[address(19, line, other_col)] == 0xA5, ('cancel touched other pane', focus)
            assert result[0x5800 + 19 * 32 + other_col] == 0x3C, ('cancel attr touched other pane', focus)
            check_divider(result)
            first = 16 * focus
            assert any(result[address(19, line, first)] for line in range(8)), 'cancel drew nothing'
        # Outside split view the row takes ATTR_ERROR and current_attr stays.
        sample = setup()
        sample[s['_theme_attrs'] + 15], sample[s['_current_attr']] = 0x42, 0x07
        string(sample, 0x1A00, 'Cancelled')
        result = probe.run(sample, f'''    ld hl,0x1A00
    call {s['_pagination_cancel_line']}
''')
        assert all(result[0x5800 + 19 * 32 + cell] == 0x42 for cell in range(32)), 'cancel row attribute'
        assert result[s['_current_attr']] == 0x07, 'cancel line changed current_attr outside split view'
        done.append('pagination cancel')

        # A warm restart keeps initialised data: init_screen() restores the
        # full width a pane left in pane_w.
        sample = setup()
        sample[s['_pane_w']] = 31
        for name in ('_draw_banner', '_draw_status_bar_real'):
            sample[s[name]] = 0xC9
        result = probe.run(sample, f"    call {s['_init_screen']}\n")
        assert (result[s['_pane_w']], result[s['_main_line']]) == (64, 3), 'init_screen left a pane width'
        done.append('restart width')
        print(f"Split mode: {', '.join(done)} PASS")


if __name__ == '__main__':
    main()
