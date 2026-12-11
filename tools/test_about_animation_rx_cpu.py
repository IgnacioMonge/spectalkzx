"""Compare complete linked ABOUT cycles with real IRC handlers and RTC/RX calls.

ROM storage/socket calls and hardware ports are simulated; rendering, parser,
Inbox capture, transport sender, RTC poller and overlay trampolines execute.
"""
import argparse
from pathlib import Path

from gen_overlay_defs import parse_map
from test_about_entry_rx_cpu import AboutRun
from test_theme_cpu import ALTO, LEGACY
from test_classic_bank_cache_cpu import parse_atlas


class AnimatedAbout(AboutRun):
    def __init__(self, folder, theme=4, notifications=0, cursor=0):
        super().__init__(folder, 'entry')
        wire = theme in (2, 4) and (folder / 'SPCTLK11.map').is_file()
        self.ovl = parse_map(folder / ('SPCTLK11.map' if wire else 'SPCTLK2.map'))
        self.m[self.s['_current_theme']] = theme
        attrs = (*LEGACY, ALTO)[theme - 1]
        self.m[self.s['_theme_attrs']:self.s['_theme_attrs'] + 20] = attrs[:20]
        self.m[self.s['_notif_enabled']] = notifications
        self.word(self.s['_rb_head'], cursor)
        self.word(self.s['_rb_tail'], cursor)
        if self.kind == 'spectranext':
            self.page = 0xB1
            self.pages = {0xB2: bytearray(4096)}
            ovl = folder / 'SPCTLK10.OVL'  # make packs it into SPECTALK.OVL, then deletes it
            payload = ovl.read_bytes() if ovl.is_file() else parse_atlas((folder / 'SPECTALK.OVL').read_bytes())[9]
            self.pages[0xB2][:len(payload)] = payload
            self.m[self.s['inbox_ram_page']] = 0xB2
            self.word(self.s['inbox_ram_code_len'], len(payload))
            self.hooks[0x3E36] = lambda: self.map_page(self.machine.a)
            self.hooks[0x3E87] = self.push_page
            self.hooks[0x3E8A] = self.pop_page
            for address in (0x3E87, 0x3E8A):
                self.machine.set_breakpoint(address)
        self.run(b'')

    def map_page(self, page):
        if self.page != page:
            self.pages[self.page] = bytearray(self.m[0x2000:0x3000])
            self.m[0x2000:0x3000] = self.pages.setdefault(page, bytearray(4096))
            self.page = page

    def push_page(self):
        ret = self.word(self.machine.sp)
        self.word(self.machine.sp, self.page << 8)
        self.machine.sp -= 2
        self.word(self.machine.sp, ret)
        self.map_page(self.machine.a)

    def pop_page(self):
        ret = self.word(self.machine.sp)
        page = self.word(self.machine.sp + 2) >> 8
        self.word(self.machine.sp + 2, ret)
        self.machine.sp += 2
        self.map_page(page)

    def input(self, port):
        if port == 0xFD3B and self.selector == 0xF8:
            return 0  # ACKs and a valid 00:00:00 RTC sample.
        return super().input(port)

    def output(self, port, value):
        if port == 0xFD3B and self.selector == 0xF8:
            return
        super().output(port, value)

    def image(self):
        if self.kind == 'spectranext' and self.page != 0xB1:
            return bytes(self.pages[0xB1])
        base = self.s['_ring_buffer'] if self.kind == 'classic' else 0x2000
        return bytes(self.m[base:base + (2048 if self.kind == 'classic' else 4096)])

    def rtc(self):
        if self.kind == 'classic':
            self.m[self.s['_classic_rtc_mask']] = 1
            self.m[self.s['_time_second']] = 1
            self.word(self.s['_tick_accum'], 0)
            self.call('_classic_clock_tick')

    def receive(self):
        for _ in range(2000):
            if not self.waiting:
                return
            self.call('_about_pump')
        raise AssertionError('ABOUT did not consume the bounded traffic')


def producer_guard(folder):
    sample = AnimatedAbout(folder)
    base = sample.s['_ring_buffer']
    cursors = ([0] + [sample.ovl[name] - base for name in
               ('_earth_frame_buffer', '_earth_attr_buffer', '_theme_attr_lut')
               if name in sample.ovl] + [2044]) if sample.kind == 'classic' else [0, 2044]
    for cursor in cursors:
        run = AnimatedAbout(folder, cursor=cursor)
        run.waiting.extend(b':peer!u@host PRIVMSG #room :hello from chat\r\nPING :rtc\r\n')
        before, waiting = run.image(), bytes(run.waiting)
        run.rtc()
        run.call('_net_pump_rx')
        assert run.image() == before, ('RX overwrote ABOUT image', run.kind, cursor)
        assert bytes(run.waiting) == waiting, ('ordinary RX consumed ABOUT-owned input', cursor)
        run.receive()
        assert run.parsed == [b':peer!u@host PRIVMSG #room :hello from chat', b'PING :rtc']
        assert run.sent == b'PONG irc.test :rtc\r\n'
    print(f'{sample.kind}: RTC/ordinary RX leave ABOUT image and transport intact at {len(cursors)} ring cursors PASS')


def cycles(folder):
    frames = 0
    for theme in range(1, 5):
        for notifications in (0, 1):
            quiet = AnimatedAbout(folder, theme, notifications)
            chat = AnimatedAbout(folder, theme, notifications)
            expected, outgoing = [], bytearray()
            lines = [b':peer!u@host PRIVMSG #room :ordinary chat',
                     b':peer!u@host PRIVMSG #room :\x01ACTION waves\x01',
                     b':peer!u@host PRIVMSG self :private text',
                     b':irc.test NOTICE self :server notice',
                     b':peer!u@host PRIVMSG #room :hello self',
                     b':peer!u@host PRIVMSG self :\x01PING ctcp-token\x01']
            for tick in range(50):
                line = lines[tick % len(lines)]
                wire = line + b'\r\n'
                cut = 1 + tick % 9
                chat.waiting.extend(wire[:cut])
                chat.receive()
                ping = b'PING :frame-' + str(tick).encode()
                chat.waiting.extend(wire[cut:] + ping + b'\r\n')
                quiet.call('_net_pump_rx')
                chat.call('_net_pump_rx')
                if tick % 25 == 0:
                    quiet.rtc()
                    chat.rtc()
                chat.receive()
                expected.extend((line, ping))
                if tick == 5:  # later CTCP PINGs fall in the reply cooldown: no seconds tick runs here
                    outgoing.extend(b'NOTICE peer :\x01PING ctcp-token\x01\r\n')
                outgoing.extend(b'PONG irc.test :frame-' + str(tick).encode() + b'\r\n')
                assert chat.parsed == expected, ('parser order', theme, notifications, tick)
                assert chat.sent == outgoing, ('PONG/CTCP bytes', theme, notifications, tick, chat.sent)
                assert chat.image() == quiet.image(), ('IRC changed overlay before tick', theme, notifications, tick)
                quiet.call('_overlay_call_timed', 2)
                chat.call('_overlay_call_timed', 2)
                assert chat.m[chat.ovl['_earth_ready']] == 1, ('animation stopped', theme, tick)
                assert chat.m[chat.s['_overlay_mode']] == 2
                assert chat.image() == quiet.image(), ('IRC changed overlay after tick', theme, notifications, tick)
                assert bytes(chat.m[0x4000:0x5B00]) == bytes(quiet.m[0x4000:0x5B00]), ('IRC changed pixels/attributes', theme, notifications, tick)
                if theme == 4:
                    assert bytes(chat.m[0x5840:0x5AA0]) == bytes([0x38]) * 608, ('Alto gained colour', tick)
                frames += 1
            assert chat.m[chat.s['_inbox'] + 2] == 1, 'real mention capture did not set unread'
            assert chat.word(chat.s['_rx_pos']) == 0 and not chat.m[chat.s['_rx_overflow']]
    print(f'{chat.kind}: {frames} frame comparisons, four themes, notifications on/off, two wraps, real channel/private/NOTICE/ACTION/mention/CTCP and exact PONG PASS; HW PENDING')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    producer_guard(args.folder)
    cycles(args.folder)


if __name__ == '__main__':
    main()
