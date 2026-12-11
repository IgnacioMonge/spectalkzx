#!/usr/bin/env python3
"""Server window: banked server log capture in linked builds (sjasmplus + z88dk-ticks).

HOSTPYTHON tools/test_server_window_cpu.py build/<set>-<target>
Classic sets run the 128K bank 6, divMMC bank 14 and SD-only configurations.
"""
import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import abi, execute, jump, load, string
from test_autologin_cpu import target_kind
from test_inbox_cpu import install, sample, word

# Where the test copiers put each buffer in flat test memory.
LOG_128 = 0x0400      # bank 6 $C400 (masked to $07FF)
LOG_DMC = 0x0800      # divMMC bank 11 (port $8B) $3800
LOG_PAGED = 0x0800    # paged copier stub adds $0800 for the log selector
SEL_LOG = 4           # inbox_sel value that selects the server log
SERVER = 'irc.example.net'

CLASSIC_RAM_STUBS = '''classic_ram_fetch:
    call srv_map_hl
    ldir
    ret
classic_ram_store:
    ex de,hl
    call srv_map_hl
    ex de,hl
    ldir
    ret
srv_map_hl:
    push af
    cp $8B
    ld a,h
    jr nz,srv_map_bank6
    and $07
    or $08
    jr srv_map_done
srv_map_bank6:
    and $07
srv_map_done:
    ld h,a
    pop af
    ret
'''


def server_install(m, s, folder):
    """Inbox stubs, with copiers that keep the bank/port selection visible."""
    extra = install(m, s, folder)
    old = extra[extra.index('classic_ram_fetch:'):extra.index('ram_init:')]
    extra = extra.replace(old, CLASSIC_RAM_STUBS)
    if target_kind(s) == 'classic':
        # install() hooks the bank copier only for 128K; divMMC uses it too.
        jump(m, s['ovl_bank_fetch'], 0x4336)
        jump(m, s['ovl_bank_store'], 0x4339)
    if target_kind(s) != 'classic':
        extra = extra.replace('''    ld a,h
    and $1F
    ld h,a
    ld de,''', f'''    ld a,h
    and $1F
    ld h,a
    ld a,({s['_inbox_sel']})
    or a
    jr z,ram_sel_inbox
    set 3,h
ram_sel_inbox:
    ld de,''')
    return extra


def configure(m, s, mode):
    if '_ovl_bank_ok' in s:
        m[s['_ovl_bank_ok']] = 255 if mode == '128' else 0
    if '_dmc_bank_ok' in s:
        m[s['_dmc_bank_ok']] = 255 if mode == 'dmc' else 0
    if '_srvlog_page' in s:
        m[s['_srvlog_page']] = 0xC4


def log_base(s, mode):
    if target_kind(s) != 'classic':
        return LOG_PAGED
    return LOG_128 if mode == '128' else LOG_DMC


def log_state(m, s):
    return tuple(m[s['_srvlog']:s['_srvlog'] + 6])


def log_entries(m, s, base):
    head, rows = m[s['_srvlog']], m[s['_srvlog'] + 1]
    assert head < 13 and rows <= 13, (head, rows)
    result = []
    while rows:
        height = m[base + head * 65]
        assert 1 <= height <= rows, (head, rows, height)
        entry = []
        for i in range(height):
            slot = (head + i) % 13
            assert m[base + slot * 65] == (height if i == 0 else 0)
            entry.append(bytes(m[base + slot * 65 + 1:base + slot * 65 + 65]))
        result.append(entry)
        rows -= height
        head = (head + height) % 13
    return result


def server_rows(sender, text):
    """Independent word-packing model of one logged server line."""
    lines, line = [], b'18:42  <' + sender[:38] + b'>'
    for token in text.split():
        if line and len(line) + 1 + len(token) > 64:
            lines.append(line)
            line = b''
        while len(token) > 64:
            lines.append(token[:64])
            token = token[64:]
        line += (b' ' if line else b'') + token
    if line:
        lines.append(line)
    return [x.ljust(64, b' ') for x in lines]


def prepared(s, memory, mode, sender=SERVER, text='hola \x7f'):
    m = sample(s, memory)
    configure(m, s, mode)
    m[s['_srvlog']:s['_srvlog'] + 6] = bytes(6)
    m[s['_inbox']:s['_inbox'] + 6] = bytes(6)
    m[s['_inbox_flags']] = 0
    string(m, 0x5040, sender)
    m[0x5200:0x5200 + len(text) + 1] = text.encode('latin-1') + b'\0'
    return m


class Runner:
    def __init__(self, s, folder, directory, cpu):
        self.s, self.folder, self.directory, self.cpu = s, folder, directory, cpu

    def call(self, m, body):
        result = execute(m, body, server_install(m, self.s, self.folder),
                         self.directory, self.cpu, cycles=4000000)
        abi(result)
        return bytearray(result)

    def capture(self, m):
        result = self.call(m, f"call {self.s['_srvlog_capture']}")
        assert result[0x5818] == 0, 'server log capture performed file I/O'
        assert result[self.s['_inbox_sel']] == 0, 'inbox_sel left on the log'
        return result


def modes(s):
    if target_kind(s) != 'classic':
        return ('paged',)
    return ('128',) if '_ovl_bank_ok' in s else ('dmc',)


def capture_lands_in_log(s, memory, run):
    for mode in modes(s):
        m = prepared(s, memory, mode)
        inbox_rows = bytes(m[0:845])
        result = run.capture(m)
        base = log_base(s, mode)
        assert log_entries(result, s, base) == [server_rows(SERVER.encode(), b'hola \x7f')], mode
        assert log_state(result, s)[1] == 1, (mode, log_state(result, s))
        assert bytes(result[0:845]) == inbox_rows, ('Inbox rows touched', mode)
        assert bytes(result[s['_inbox']:s['_inbox'] + 6]) == bytes(6), ('Inbox state touched', mode)
        assert result[s['_inbox_flags']] == 0, ('Inbox flags touched', mode)
    print('Log capture: server line at the log base in every RAM configuration, Inbox rows/state/flags untouched PASS')


def burst_evicts_whole(s, memory, run):
    for mode in modes(s):
        m = prepared(s, memory, mode)
        base, expected = log_base(s, mode), []
        for index, n in enumerate((5, 70, 4, 190, 30, 4, 4, 300, 4, 4, 60, 4, 4, 4, 120, 4, 4, 4, 4, 4)):
            text = f'notice {index} ' + ' '.join(['word'] * (n // 5))
            m[0x5200:0x5200 + len(text) + 1] = text.encode() + b'\0'
            m = run.capture(m)
            rows = server_rows(SERVER.encode(), text.encode())
            while sum(map(len, expected)) + len(rows) > 13:
                expected.pop(0)
            expected.append(rows)
            assert log_entries(m, s, base) == expected, (mode, index)
            assert log_state(m, s)[1] == sum(map(len, expected)) <= 13
        assert bytes(m[s['_inbox']:s['_inbox'] + 6]) == bytes(6)
    print('Log capacity: 20-line burst keeps at most 13 rows, evicts whole oldest notices, Inbox untouched PASS')


def long_sender(s, memory, run):
    name = 'a' * 12 + '.' + 'b' * 12 + '.' + 'example.net'
    assert len(name) == 37
    name += 'x'
    for mode in modes(s):
        m = run.capture(prepared(s, memory, mode, sender=name, text='short'))
        rows = log_entries(m, s, log_base(s, mode))
        assert rows == [server_rows(name.encode(), b'short')], mode
        assert rows[0][0].startswith(b'18:42  <' + name.encode() + b'> short'), mode
    print('Long sender: a 38-character server name keeps 64-column rows and the full sender PASS')


def viewer_open(s, memory, run):
    for mode in modes(s):
        m = prepared(s, memory, mode)
        m[s['_overlay_mode']] = 7
        inbox = bytes([3, 2, 1, 2, 0, 1])
        m[s['_inbox']:s['_inbox'] + 6] = inbox
        m[s['_inbox_flags']] = 8
        result = run.capture(m)
        assert bytes(result[s['_inbox']:s['_inbox'] + 6]) == inbox, mode
        assert result[s['_inbox_flags']] == 8, ('Inbox flag changed', mode, result[s['_inbox_flags']])
        assert log_state(result, s)[1] == 1
    print('Inbox viewer open: log capture leaves Inbox unread/added/shown and its rows unchanged PASS')


def reset_clears_both(s, memory, run):
    assert s['_srvlog'] == s['_inbox'] + 6, 'srvlog must follow inbox so one reset clears both'
    m = prepared(s, memory, modes(s)[0])
    m[s['_inbox']:s['_inbox'] + 12] = bytes(range(1, 13))
    result = run.call(m, f"call {s['_inbox_reset']}")
    assert bytes(result[s['_inbox']:s['_inbox'] + 12]) == bytes(12)
    print('Reset: startup/disconnect reset clears the Inbox and the server log PASS')


def ready_matrix(s, memory, run):
    kind = target_kind(s)
    cases = []
    if kind == 'classic':
        active = '128' if '_ovl_bank_ok' in s else 'dmc'
        cases = [(active, 0, 1), ('sd', 0, 0), (active, 2, 0)]
    elif kind == 'next':
        cases = [('paged', 0, 1), ('paged', 2, 0)]
    else:
        cases = [('paged', 0, 1), ('nopage', 0, 0), ('paged', 2, 0)]
    for mode, flags, expected in cases:
        m = prepared(s, memory, mode)
        if mode == 'nopage':
            m[s['_srvlog_page']] = 0
        m[s['_inbox_flags']] = flags
        m[s['_current_channel_idx']] = 1
        result = run.call(m, f"call {s['_srvlog_route']}\nld a,l\nld ($4200),a")
        # srvlog_route: 0 = logged, 1 = the caller prints.
        assert result[0x4200] == (0 if expected else 1), (mode, flags, result[0x4200])
        assert log_state(result, s)[1] == (1 if expected else 0), (mode, flags)
    print('Log availability: RAM configurations log; SD-only, missing page and INBOX_ERROR print as before PASS')


def paged_copier(s, memory, run):
    """Real Next/Spectranext copier: the selector picks the log page/address."""
    kind = target_kind(s)
    if kind == 'classic':
        return
    for sel in (0, SEL_LOG):
        m = bytearray(memory)
        m[0x2000:0x4000] = bytes(0x2000)
        m[0x5300:0x5341] = bytes(range(0x40, 0x81))
        word(m, s['_esx_buf'], 0x5300)
        word(m, s['_esx_count'], 65)
        m[s['_inbox_sel']] = sel
        extra = 'pg_record:\n    ld ($5830),a\n    ret\n'
        if kind == 'next':
            m[0x5831] = 0x31
            jump(m, s['nextreg_read'], 0x4300)
            jump(m, s['next_mmu1_write'], 0x4303)
            extra = '    jp pg_reg\n    jp pg_mmu\npg_reg:\n    ld a,17\n    ret\npg_mmu:\n' \
                    '    push hl\n    ld hl,$5831\n    inc (hl)\n    ld l,(hl)\n    ld h,$58\n    ld (hl),a\n    pop hl\n    ret\n'
        else:
            m[s['inbox_ram_page']] = 0xC3
            m[s['_srvlog_page']] = 0xC4
            m[s['_spxn_rom_held']] = 1
            for address in (0x3E8A, 0x3FF9, 0x007C):
                m[address] = 0xC9
            jump(m, 0x3E87, 0x4300)
            extra = '    jp pg_record\n' + extra
        result = execute(m, f"ld hl,130\ncall {s['_inbox_ram_write']}", extra,
                         run.directory, run.cpu, cycles=1000000)
        abi(result)
        if kind == 'next':
            target = (0x2800 if sel else 0x2000) + 130
            assert result[0x5832] == 84 and result[0x5833] == 17, ('MMU1 page sequence', sel, result[0x5832:0x5834])
        else:
            target = (0x2000 if sel else 0x2C00) + 130
            assert result[0x5830] == (0xC4 if sel else 0xC3), ('Page B page', sel, hex(result[0x5830]))
        assert bytes(result[target:target + 65]) == bytes(range(0x40, 0x81)), ('copier target', sel)
        other = (0x2000 if sel else 0x2800) + 130 if kind == 'next' else (0x2C00 if sel else 0x2000) + 130
        assert bytes(result[other:other + 65]) == bytes(65), ('wrong buffer written', sel)
    print('Paged copier: selector maps the log address/page and leaves the Inbox buffer untouched PASS')


def spectranext_reserve(s, memory, run):
    if target_kind(s) != 'spectranext':
        return
    for fail_second, expected in ((False, 0xC5), (True, 0)):
        m = bytearray(memory)
        m[s['inbox_ram_page']] = 0
        m[s['_srvlog_page']] = 0
        m[s['_spxn_rom_held']] = 1
        m[0x5840] = 0xC4
        m[0x5841] = 1 if fail_second else 0
        for address in (0x3E36, 0x3E87, 0x3E8A, 0x3FF9, 0x007C):
            m[address] = 0xC9
        jump(m, 0x3E9F, 0x4300)
        extra = '''    jp reserve
reserve:
    ld a,($5842)
    inc a
    ld ($5842),a
    cp 2
    jr nz,reserve_ok
    ld a,($5841)
    or a
    jr z,reserve_ok
    scf
    ret
reserve_ok:
    ld a,($5840)
    inc a
    ld ($5840),a
    or a
    ret
'''
        result = execute(m, f"call {s['_inbox_ram_init']}\nld a,l\nld ($4200),a", extra,
                         run.directory, run.cpu, cycles=4000000)
        abi(result)
        assert result[s['inbox_ram_page']] == 0xC5, hex(result[s['inbox_ram_page']])
        assert result[0x4200] == 1, 'Inbox init must succeed even without a log page'
        assert result[s['_srvlog_page']] == (0 if fail_second else 0xC6), ('log page', fail_second, hex(result[s['_srvlog_page']]))
    print('Spectranext: log page reserved after the Inbox page; a refused reservation keeps the Inbox PASS')


# ---------------------------------------------------------------- Task 2: routing
PRINTS = 0x5809   # output-primitive call counter
OUTPUT_FASTCALL = ('_main_print', '_main_puts', '_main_putc', '_main_newline', '_deferred_wrap_start',
                   '_main_print_time_prefix', '_main_print_wrapped_clean', '_print_topic_line')
OUTPUT_CALLEE4 = ('_main_puts2',)
COUNTERS = '''cnt_callee4:
    pop hl
    pop de
    pop de
    push hl
cnt_fast:
    push hl
    ld hl,$5809
    inc (hl)
    pop hl
    ret
'''
ROUTED = (
    ':irc.example.net NOTICE me :*** maintenance at midnight',
    ':NickServ!s@svc NOTICE me :You are now identified',
    ':Global!g@svc NOTICE me :network maintenance',
    ':ChanServ!c@svc NOTICE me :access list follows',
    ':MemoServ!m@svc NOTICE me :You have 1 new memo',
    ':infoserv!i@svc NOTICE me :network news',
    ':NickServ!s@svc NOTICE me :hello! there',
    ':ChanServ!c@svc NOTICE me :[#retro]no space',
    ':NickServ!s@svc PRIVMSG me :info reply',
    ':irc.example.net WALLOPS :rehashing',
)
SOLICITED = (
    ':irc.example.net 311 me Alice u host * :Alice Real',
    ':irc.example.net 312 me Alice irc.example.net :Example',
    ':irc.example.net 317 me Alice 12 1700000000 :seconds idle',
    ':irc.example.net 318 me Alice :End of /WHOIS list.',
    ':irc.example.net 301 me Alice :gone fishing',
    ':irc.example.net 482 me #retro :You are not channel operator',
    ':irc.example.net 372 me :- message of the day',
    ':ChanServ!c@svc NOTICE me :[#retro] welcome topic',
    ':irc.example.net NOTICE #retro :channel notice',
)
# Service notices dropped in every window: auth noise, "La..." and nick!user@host lines.
DROPPED = (
    ':NickServ!s@svc NOTICE me :*** auth noise',
    ':Global!g@svc NOTICE me :Last call',
    ':NickServ!s@svc NOTICE me :user!id@host logged in',
)


def parser_state(s, memory, mode, window, log_rows=0):
    m = prepared(s, memory, mode)
    for name in ('_badge_flash_on', '_mention_beep'):
        m[s[name]] = 0xC9
    m[s['_connection_state']] = 3
    string(m, s['_irc_nick'], 'me')
    string(m, s['_irc_server'], 'irc.example.net')
    string(m, s['_channels'], 'Server')
    m[s['_channels'] + 30] = 3                      # slot 0: ACTIVE | QUERY
    string(m, s['_channels'] + 32, '#retro')
    m[s['_channels'] + 62] = 1
    m[s['_channel_count']] = 2
    m[s['_current_channel_idx']] = window
    word(m, s['_cur_chan_ptr'], s['_channels'] + 32 * window)
    m[s['_other_channel_activity']] = 0
    m[s['_overlay_mode']] = 0
    m[PRINTS] = 0
    if log_rows:
        m[s['_srvlog']:s['_srvlog'] + 6] = bytes([0, 1, 1, 0, 0, 0])
        base = log_base(s, mode)
        m[base:base + 65] = b'\x01' + b'18:42  <irc.example.net> older'.ljust(64)
    return m


def parse(run, m, line):
    s = run.s
    extra = server_install(m, s, run.folder) + COUNTERS
    out_base = 0x4A00
    extra += f'    defs ${out_base:04x}-$,0\n    jp cnt_fast\n    jp cnt_callee4\n'
    # Patch the stubs only after install() placed its own jumps.
    for name in OUTPUT_FASTCALL:
        if name in s:
            jump(m, s[name], out_base)
    for name in OUTPUT_CALLEE4:
        if name in s:
            jump(m, s[name], out_base + 3)
    m[0x5000:0x5000 + len(line) + 1] = line.encode() + b'\0'
    result = execute(m, f"ld hl,$5000\ncall {s['_parse_irc_message']}", extra,
                     run.directory, run.cpu, cycles=4000000)
    abi(result)
    return bytearray(result)


def slot0_unread(m, s):
    return bool(m[s['_channels'] + 30] & 4)


def routed_on_window_1(s, memory, run):
    for mode in modes(s):
        for line in ROUTED:
            result = parse(run, parser_state(s, memory, mode, 1), line)
            assert result[PRINTS] == 0, ('routed line printed', mode, line, result[PRINTS])
            assert log_state(result, s)[1] >= 1, ('not logged', mode, line)
            assert slot0_unread(result, s) and result[s['_other_channel_activity']] == 1, ('no + on Server', mode, line)
    print('Routing: server NOTICE, NickServ/Global/ChanServ notices, service PRIVMSG and WALLOPS on window 1 are logged, not printed, and mark Server PASS')


def live_on_window_0(s, memory, run):
    for mode in modes(s):
        for line in ROUTED:
            result = parse(run, parser_state(s, memory, mode, 0), line)
            assert result[PRINTS] > 0, ('window 0 line not printed', mode, line)
            assert log_state(result, s)[1] == 0, ('window 0 line logged', mode, line)
    print('Routing: the same lines print live on window 0 with an empty log PASS')


def queued_behind_backlog(s, memory, run):
    for mode in modes(s):
        result = parse(run, parser_state(s, memory, mode, 0, log_rows=1), ROUTED[0])
        assert result[PRINTS] == 0 and log_state(result, s)[1] == 2, (mode, log_state(result, s))
        assert not slot0_unread(result, s)
    print('Routing: on window 0 a pending backlog keeps new lines in the log, in arrival order PASS')


def solicited_stay_live(s, memory, run):
    for mode in modes(s):
        for line in SOLICITED:
            result = parse(run, parser_state(s, memory, mode, 1), line)
            assert result[PRINTS] > 0, ('solicited reply not printed', mode, line)
            assert log_state(result, s)[1] == 0 and not slot0_unread(result, s), ('solicited reply routed', mode, line)
    print('Routing: WHOIS, away, error, MOTD numerics and ChanServ topic stay in the current window PASS')


def service_filters(s, memory, run):
    mode = modes(s)[0]
    for window in (0, 1):
        for line in DROPPED:
            result = parse(run, parser_state(s, memory, mode, window), line)
            assert result[PRINTS] == 0 and log_state(result, s)[1] == 0, ('dropped line shown', window, line)
            assert not slot0_unread(result, s), ('dropped line marks Server', window, line)
    # The learned login service matches without its @host part, case folded; other nicks do not.
    for nick, logged in (('aUTH', True), ('Authx', False), ('Aut', False)):
        m = parser_state(s, memory, mode, 1)
        string(m, s['_nickserv_nick'], 'Auth@services.test')
        result = parse(run, m, f':{nick}!u@host NOTICE me :identify reply')
        assert (log_state(result, s)[1] > 0) == logged, ('learned service', nick)
    # Window 0 colours: network services in ATTR_MSG_TOPIC (13), other ChanServ notices in ATTR_MSG_SERVER (9).
    for line, attr in ((':MemoServ!m@svc NOTICE me :memo', 13), (':ChanServ!c@svc NOTICE me :access list', 9)):
        m = parser_state(s, memory, mode, 0)
        m[s['_theme_attrs']:s['_theme_attrs'] + 20] = bytes(range(0x40, 0x54))
        result = parse(run, m, line)
        assert result[PRINTS] > 0 and result[s['_current_attr']] == 0x40 + attr, (line, result[s['_current_attr']])
    print('Routing: service noise dropped, learned service without @host, service colours on window 0 PASS')


def no_log_prints(s, memory, run):
    if target_kind(s) == 'classic':
        cases = ('sd',)
    elif target_kind(s) == 'spectranext':
        cases = ('nopage',)
    else:
        cases = ()
    for mode in cases:
        for line in ROUTED:
            m = parser_state(s, memory, mode, 1)
            if mode == 'nopage':
                m[s['_srvlog_page']] = 0
            result = parse(run, m, line)
            assert result[PRINTS] > 0 and log_state(result, s)[1] == 0, ('no log: line lost', mode, line)
    m = parser_state(s, memory, modes(s)[0], 1)
    m[s['_inbox_flags']] = 2
    result = parse(run, m, ROUTED[0])
    assert result[PRINTS] > 0 and log_state(result, s)[1] == 0, 'INBOX_ERROR: line lost'
    print('Routing: without a usable log (SD-only, no page, capture error) lines print as before PASS')


def channels_marker(s, memory, run):
    from test_autologin_cpu import overlay_entry
    m = parser_state(s, memory, modes(s)[0], 1)
    m[s['_channels'] + 30] = 3 | 4                  # Server unread
    extra = server_install(m, s, run.folder) + '''    defs $4A00-$,0
    jp out_char
    jp out_str
out_char:
    ld a,l
out_store:
    push hl
    ld hl,($5850)
    ld (hl),a
    inc hl
    ld ($5850),hl
    pop hl
    ret
out_str:
    ld a,(hl)
    or a
    ret z
    call out_store
    inc hl
    jr out_str
'''
    entry = overlay_entry(m, run.folder, s, 6, 2)   # after install(): it maps SPCTLK10 at $2000
    word(m, 0x5850, 0x5900)
    m[0x5900:0x5980] = bytes(128)
    jump(m, s['_main_putc'], 0x4A00)
    jump(m, s['_main_puts'], 0x4A03)
    for name in ('_main_newline', '_set_attr_sys', '_set_attr_priv', '_overlay_rx_release'):
        m[s[name]] = 0xC9
    result = execute(m, f'call {entry}', extra, run.directory, run.cpu, cycles=2000000)
    abi(result)
    text = bytes(result[0x5900:0x5980]).split(b'\0')[0]
    assert b' 0:+Server' in text and b'@Server' not in text, text
    assert b' *1:#retro' in text, text
    print('/channels: Server shows + while it holds unseen lines, never the query @ PASS')


# ---------------------------------------------------------------- Task 3: replay
OUT = 0x3600          # recorded replay events: 1+attr+len+bytes (span), 2 (newline), 0 (end)
OUT_PTR = 0x5852
LOADS = 0x5854        # overlay loads requested by the replay
LOAD_MODE = 0x5855    # overlay_mode when the load was requested
SYS_ATTR = 0x07
NICK_ATTR = 0x43
TIME_ATTR = 0x05


def nick_attr(nick, base=NICK_ATTR):
    d = 0
    for b in nick:
        d = ((d + b) & 0xFF)
        d = ((d << 3) | (d >> 5)) & 0xFF
    ink = (d % 6) + 1
    if ink == ((base >> 3) & 7):
        ink += 1
    return (base & 0xF8) | ink


def replay_state(s, memory, mode, rows, window=0, ts_mode=2, last_ts=(0xFF, 0),
                 rows_first=None):
    m = parser_state(s, memory, mode, window)
    base = log_base(s, mode)
    m[s['_srvlog']:s['_srvlog'] + 6] = bytes([11, len(rows), 1, 0, 0, 0])
    for i, row in enumerate(rows):
        slot = (11 + i) % 13
        first = (1 if rows_first is None else rows_first[i])
        m[base + slot * 65:base + slot * 65 + 65] = bytes([first]) + row.ljust(64)
    m[s['_rx_pos']:s['_rx_pos'] + 2] = bytes(2)
    word(m, s['_rb_head'], 0)
    word(m, s['_rb_tail'], 0)
    m[s['_pagination_active']] = 0
    m[s['_deferred_wrap_active']] = 0
    m[s['_channel_context_pending']] = 0
    if 'sw_active' in s:
        m[s['sw_active']] = 0
    if '_sw_active' in s:
        m[s['_sw_active']] = 0
    m[s['_theme_attrs'] + 9] = SYS_ATTR
    m[s['_theme_attrs'] + 11] = NICK_ATTR
    m[s['_theme_attrs'] + 12] = TIME_ATTR
    m[s['_nick_color_mode']] = 1
    m[s['_show_timestamps']] = ts_mode
    m[s['_last_ts_hour']], m[s['_last_ts_minute']] = last_ts
    m[s['_time_hour']] = 20
    m[s['_time_minute']] = 15
    return m


def poll(run, m, load_overlay=True):
    s = run.s
    from test_autologin_cpu import overlay_entry
    entry = overlay_entry(m if load_overlay else bytearray(m), run.folder, s, 9, 4)
    extra = server_install(m, s, run.folder) + f'''    defs $4A00-$,0
    jp out_line
    jp load_entry
    jp out_str
    jp out_char_entry
    jp out_indent6
out_indent6:
    ld de,indent6_str
    call out_span
    ld a,6
    ld ({s['_main_col']}),a
    ret
indent6_str:
    db "      ",0
out_char:
    ld de,($5856)
    ld hl,({OUT_PTR})
    ld (hl),1
    inc hl
    ld a,({s['_current_attr']})
    ld (hl),a
    inc hl
    ld (hl),1
    inc hl
    ld (hl),e
    inc hl
    ld (hl),0
    ld ({OUT_PTR}),hl
    ret
out_char_entry:
    push hl
    ld a,l
    ld ($5856),a
    call out_char
    pop hl
    ret
out_str:
    ex de,hl
out_span:
    ld hl,({OUT_PTR})
    ld (hl),1
    inc hl
    ld a,({s['_current_attr']})
    ld (hl),a
    inc hl
    push hl
    inc hl
    ld b,0
out_copy:
    ld a,(de)
    or a
    jr z,out_copied
    ld (hl),a
    inc hl
    inc de
    inc b
    jr out_copy
out_copied:
    pop de
    ld a,b
    ld (de),a
    ld (hl),0
    ld ({OUT_PTR}),hl
    ret
out_line:
    ex de,hl
    call out_span
    ld hl,({OUT_PTR})
    ld (hl),2
    inc hl
    ld (hl),0
    ld ({OUT_PTR}),hl
    xor a
    ld ({s['_wrap_indent']}),a
    ld ({s['_main_col']}),a
    ret
load_entry:
    ld a,({s['_overlay_mode']})
    ld ({LOAD_MODE}),a
    ld a,({LOADS})
    inc a
    ld ({LOADS}),a
'''
    if target_kind(s) == 'spectranext':
        extra += f'    jp {entry}\n'
        jump(m, s['_overlay_call'], 0x4A03)
    else:
        extra += f'    pop hl\n    pop bc\n    push hl\n    jp {entry}\n'
        jump(m, s['_overlay_exec'], 0x4A03)
    jump(m, s['_main_print'], 0x4A00)
    jump(m, s['_main_puts'], 0x4A06)
    jump(m, s['_main_putc'], 0x4A09)
    jump(m, s['_main_clear_indent6'], 0x4A0C)
    m[s['_overlay_rx_release']] = 0xC9
    word(m, OUT_PTR, OUT)
    m[OUT:OUT + 0x300] = bytes(0x300)
    m[LOADS] = m[LOAD_MODE] = 0
    result = execute(m, f"call {s['_idle_poll']}", extra, run.directory, run.cpu, cycles=4000000)
    abi(result)
    return bytearray(result)


def printed(result):
    lines, cur, raw, pos = [], [], bytes(result[OUT:OUT + 0x300]), 0
    while raw[pos]:
        tag = raw[pos]
        pos += 1
        if tag == 1:
            attr = raw[pos]
            n = raw[pos + 1]
            text = raw[pos + 2:pos + 2 + n]
            pos += 2 + n
            if cur and cur[-1][1] == attr:
                cur[-1] = (cur[-1][0] + text, attr)
            elif n:
                cur.append((text, attr))
        elif tag == 2:
            lines.append(cur)
            cur = []
    if cur:
        lines.append(cur)
    return lines


ROWS = (b'18:42  <irc.example.net> first', b'18:42  <NickServ> second \x7f', b'18:43  <irc.example.net> third')


def replay_order(s, memory, run):
    srv_attr = nick_attr(b'irc.example.net')
    nk_attr = nick_attr(b'NickServ')
    for mode in modes(s):
        # ts=2 (smart), divider just printed 18:42 -> first row suppresses ts, second suppresses ts, third prints 18:43
        result = poll(run, replay_state(s, memory, mode, ROWS, ts_mode=2, last_ts=(18, 42)))
        assert result[LOADS] == 1, (mode, result[LOADS])
        assert printed(result) == [
            [(b'      ', SYS_ATTR), (b'<irc.example.net> ', srv_attr), (b'first', SYS_ATTR)],
            [(b'      ', SYS_ATTR), (b'<NickServ> ', nk_attr), (b'second \x7f', SYS_ATTR)],
            [(b'18:43 ', TIME_ATTR), (b'<irc.example.net> ', srv_attr), (b'third', SYS_ATTR)],
        ], (mode, printed(result))
        assert (result[s['_time_hour']], result[s['_time_minute']]) == (20, 15), 'replay clobbered wall clock'
        assert log_state(result, s)[:2] == (0, 0), ('log not emptied', mode, log_state(result, s))
        assert result[s['_overlay_mode']] == 0 and result[s['_inbox_sel']] == 0, mode

        # ts=0 (off): no timestamp prefix or indent; continuation row prints full width in server attr
        cont_rows = (b'18:42  <NickServ> part one', b'part two wrapped')
        result0 = poll(run, replay_state(s, memory, mode, cont_rows, ts_mode=0, rows_first=(2, 0)))
        assert printed(result0) == [
            [(b'<NickServ> ', nk_attr), (b'part one', SYS_ATTR)],
            [(b'part two wrapped', SYS_ATTR)],
        ], (mode, printed(result0))

        # ts=1 (always): every first row gets ATTR_MSG_TIME even on repeated HH:MM
        result1 = poll(run, replay_state(s, memory, mode, ROWS[:2], ts_mode=1, last_ts=(18, 42)))
        assert printed(result1) == [
            [(b'18:42 ', TIME_ATTR), (b'<irc.example.net> ', srv_attr), (b'first', SYS_ATTR)],
            [(b'18:42 ', TIME_ATTR), (b'<NickServ> ', nk_attr), (b'second \x7f', SYS_ATTR)],
        ], (mode, printed(result1))
    print('Replay: window 0 respects ts (0/1/2), colors nicks, keeps server attr & wall clock, empties log PASS')


def replay_waits(s, memory, run):
    blockers = (
        ('ring', lambda m: word(m, s['_rb_head'], 5)),
        ('partial line', lambda m: word(m, s['_rx_pos'], 5)),
        ('overlay', lambda m: m.__setitem__(s['_overlay_mode'], 1)),
        ('pagination', lambda m: m.__setitem__(s['_pagination_active'], 1)),
        ('deferred wrap', lambda m: m.__setitem__(s['_deferred_wrap_active'], 1)),
        ('divider pending', lambda m: m.__setitem__(s['_channel_context_pending'], 1)),
        ('switcher', lambda m: m.__setitem__(s['sw_active'] if 'sw_active' in s else s['_sw_active'], 1)),
        ('window 1', lambda m: (m.__setitem__(s['_current_channel_idx'], 1),
                                word(m, s['_cur_chan_ptr'], s['_channels'] + 32))),
    )
    mode = modes(s)[0]
    for label, block in blockers:
        m = replay_state(s, memory, mode, ROWS)
        m[s['_ring_buffer']:s['_ring_buffer'] + 64] = bytes(range(1, 65))
        block(m)
        ring = bytes(m[s['_ring_buffer']:s['_ring_buffer'] + 64])
        result = poll(run, m, load_overlay=False)
        assert result[LOADS] == 0 and printed(result) == [], label
        assert log_state(result, s)[1] == 3, label
        assert bytes(result[s['_ring_buffer']:s['_ring_buffer'] + 64]) == ring, ('ring touched', label)
    print('Replay waits: queued RX, partial line, overlays, pagination, wrap, divider, switcher and other windows defer it, log and ring intact PASS')


def classic_no_pump(s, memory, run):
    if target_kind(s) != 'classic':
        return
    for mode in modes(s):
        result = poll(run, replay_state(s, memory, mode, ROWS))
        assert result[LOAD_MODE] == 7, ('Classic loader would pump RX into the ring', mode, result[LOAD_MODE])
    print('Classic replay: SPCTLK10 loads in UI mode 7, so the loader keeps new bytes in the UART PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--part', choices=('log', 'route', 'replay', 'all'), default='all',
                        help='log, route or replay checks only (all by default)')
    args = parser.parse_args()
    s, memory = load(args.folder)
    cpu = 'z80n' if target_kind(s) == 'next' else 'z80'
    with tempfile.TemporaryDirectory(prefix='server-window-cpu-') as temporary:
        run = Runner(s, args.folder, Path(temporary), cpu)
        for check in PARTS[args.part]:
            check(s, memory, run)


LOG_CHECKS = (reset_clears_both, ready_matrix, paged_copier, spectranext_reserve,
              capture_lands_in_log, burst_evicts_whole, long_sender, viewer_open)
ROUTE_CHECKS = (routed_on_window_1, live_on_window_0, queued_behind_backlog, solicited_stay_live,
                service_filters, no_log_prints, channels_marker)
REPLAY_CHECKS = (replay_order, replay_waits, classic_no_pump)
PARTS = {'log': LOG_CHECKS, 'route': ROUTE_CHECKS, 'replay': REPLAY_CHECKS,
         'all': LOG_CHECKS + ROUTE_CHECKS + REPLAY_CHECKS}


if __name__ == '__main__':
    main()
