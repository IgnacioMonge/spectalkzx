"""Check real Inbox pixels, attribute scrolling and write bounds on Classic."""
import argparse
from pathlib import Path

import test_classic_inbox_ram_cpu as inbox_cpu
from test_audit_fixes_cpu import load, string
from test_autologin_cpu import overlay_entry
from test_classic_bank_cache_cpu import probe
from test_inbox_cpu import formatted
from test_theme_cpu import LEGACY, ALTO, pixel_address, text

# Rendering owns ULA RAM; keep the inherited call harness below the screen.
inbox_cpu.HARNESS = 0x1000


class ScreenInbox(inbox_cpu.InboxSpectrum):
    def __init__(self, *args):
        super().__init__(*args)
        self.writes = []
        self.m.mark_addrs(0x4000, 0x1B00, self.m.WRITE_MARK)

    def write(self, address, value):
        if 0x4000 <= address < 0x5B00:
            self.writes.append(address)
            self.m.memory[address] = value
        else:
            super().write(address, value)


def check(folder, model, theme, record):
    symbols, image = load(folder)
    atlas = (folder / 'SPECTALK.OVL').read_bytes()
    machine = ScreenInbox(probe(model, image, symbols, atlas), model, symbols, atlas)
    m, s = machine.m.memory, symbols
    dat = (folder / 'SPECTALK.DAT').read_bytes()
    font = s['font_lut']
    m[font:s['_bpe_dict_end']] = dat[:s['_bpe_dict_end'] - font]
    m[s['_theme_attrs']:s['_theme_attrs'] + 20] = record[:20]
    m[s['_current_theme']], m[s['_overlay_mode']] = theme, 7
    m[s['_time_hour']], m[s['_time_minute']] = 18, 42
    string(m, 0x1600, '#retro')
    string(m, 0x1680, 'Alice')
    m[s['_pkt_usr']:s['_pkt_usr'] + 2] = (0x1680).to_bytes(2, 'little')
    m[s['_pkt_txt']:s['_pkt_txt'] + 2] = (0x1800).to_bytes(2, 'little')
    machine.invoke('_inbox_reset')
    colours = [record[i] for i in (2, 12, 4, 11, 3)]
    notices, visible, colour = [], {}, 0
    serial = 0

    def capture(body):
        nonlocal serial
        serial += 1
        string(m, 0x1800, body.decode())
        machine.invoke('_inbox_capture', 0x1600)
        lines = formatted(body)
        while sum(len(rows) for _, rows in notices) + len(lines) > 13:
            notices.pop(0)
        notices.append((serial, lines))

    def render(full=False, check_pixels=True):
        nonlocal visible, colour
        if full:
            m[s['_inbox_flags']] |= 8
            visible, colour = {}, 0
        s['_render'] = overlay_entry(m, folder, s, 9, 0)
        machine.writes.clear()
        machine.invoke('_render')
        if not full:
            allowed = {0x4000 + pixel_address(x, y)
                       for y in range(48, 152) for x in range(0, 256, 8)}
            allowed.update(range(0x58C0, 0x5A60))
            assert set(machine.writes) <= allowed, 'incremental refresh repainted header/footer or other screen area'
        if not check_pixels:
            return
        bitmap, attrs, row = bytearray(6144), bytearray([record[5]]) * 416, 0
        next_visible = {}
        for identity, lines in notices:
            if identity in visible:
                attr = visible[identity]
            else:
                attr = colours[colour]
                colour = (colour + 1) % 5
            next_visible[identity] = attr
            for line in lines:
                text(bitmap, dat, line.decode(), 0, (6 + row) * 8 + 1,
                     font_offset=s['_font64_packed'] - font)
                attrs[row * 32:(row + 1) * 32] = bytes([attr]) * 32
                row += 1
        for y in range(48, 152):
            at = pixel_address(0, y)
            assert bytes(m[0x4000 + at:0x4020 + at]) == bitmap[at:at + 32], (model, theme, serial, y)
        assert bytes(m[0x58C0:0x5A60]) == attrs, (model, theme, serial, 'attribute scroll or colour changed')
        assert m[s['_inbox'] + 2] == 0
        visible = next_visible

    render(full=True, check_pixels=False)
    capture(b'first arrival')
    render()
    capture(b'second arrival')
    render()
    # Appending must not even write the retained first row.
    old_row = {0x4000 + pixel_address(x, y) for y in range(48, 56) for x in range(0, 256, 8)}
    old_row.update(range(0x58C0, 0x58E0))
    assert not set(machine.writes) & old_row, 'append repainted an unchanged message'
    render()
    assert not machine.writes, 'unchanged Inbox touched the screen'
    for i in range(18):
        capture(f'notice {i:02d}'.encode())
        render()
    for body in (b'word ' * 70, b'short', b'long ' * 100, b'next',
                 b'x' * 511, (b'a' * 33 + b' ') * 15, b'end'):
        capture(body)
        render()
    for i in range(30):
        capture(f'coalesced {i}'.encode())
    render()
    if model == '48K':
        capture(b'after a failed display')
        machine.short = True
        render(check_pixels=False)
        assert m[s['_inbox'] + 2] == 1 and m[s['_inbox_flags']] & 8
        machine.short = False
    render(full=True)  # reopening starts a complete view with a fresh colour cycle
    assert b'AUTO REFRESH' not in atlas, 'unnecessary footer text remains'
    print(f'{model} theme {theme}: append-only writes, 13-row eviction/wrap, multiline/oversized messages, burst, reopen, exact pixels/attributes PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    for model in ('48K', '128K/+2'):
        for theme, record in enumerate((*LEGACY, ALTO), 1):
            check(args.folder, model, theme, record)


if __name__ == '__main__':
    main()
