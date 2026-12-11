"""Compare linked input cursor/redraw pixels, cache, calls and ABI against C."""
import argparse
from pathlib import Path

from test_audit_fixes_cpu import load
from test_theme_cpu import ALTO, LEGACY, fixture, linked_machine, linked_run


def render(folder, symbols, image, record, theme, case):
    entry, position, length, previous, visible, show, caps, cached = case
    memory = fixture(image, symbols, record, theme)
    memory[0x4000:0x5B00] = bytes((i * 37 + 13) & 255 for i in range(6912))
    font = symbols['font_lut']
    dat = (folder / 'SPECTALK.DAT').read_bytes()
    memory[font:symbols['_bpe_dict_end']] = dat[:symbols['_bpe_dict_end'] - font]
    text = bytes(32 + (i * 17) % 95 for i in range(256))
    base = symbols['_line_buffer']
    memory[base:base + 256] = text
    memory[base + length] = 0
    cache = symbols['_input_cache_char']
    memory[cache:cache + 128] = (b'> ' + text[:126]) if cached else bytes([255]) * 128
    for name, value in (('_line_len', length), ('_input_prev_len', previous),
                        ('_cursor_pos', position), ('_cursor_visible', visible),
                        ('_caps_lock_mode', caps & 1), ('_cursor_shift_held', caps >> 1),
                        ('_current_channel_idx', 1)):
        memory[symbols[name]] = value
    channels = symbols['_channels']
    memory[channels + 30] = 3  # Query prompt on full redraw.
    memory[symbols['_cur_chan_ptr']:symbols['_cur_chan_ptr'] + 2] = channels.to_bytes(2, 'little')
    stops = {symbols[name]: name for name in
             ('_put_char64_input_cached', '_print_char64', '_draw_cursor_underline',
              '_redraw_input_full')}
    machine = linked_machine(memory, symbols['_' + entry], stops)
    machine.hl = position
    sp = 0xFF58
    if entry == 'refresh_cursor_char':
        sp -= 2
        machine.memory[sp:sp + 2] = bytes((position, show))
    calls = []

    def observe(machine, name, sp):
        count = {'_draw_cursor_underline': 2, '_redraw_input_full': 0}.get(name, 4)
        calls.append((name, bytes(machine.memory[sp + 2:sp + 2 + count])))

    linked_run(machine, stops, observe, sp=sp)
    if entry == 'refresh_cursor_char':
        on_screen = ((position + 2) & 255) < 128
        expected = []
        if on_screen:
            expected = (['_put_char64_input_cached', '_draw_cursor_underline']
                        if show and visible else ['_print_char64'])
        assert [name for name, _ in calls] == expected, ('cursor path', case, calls)
    names = ('_line_len', '_input_prev_len', '_cursor_pos', '_cursor_visible',
             '_caps_lock_mode', '_cursor_shift_held')
    state = bytes(machine.memory[symbols[name]] for name in names)
    return (bytes(machine.memory[0x4000:0x5B80]),
            bytes(machine.memory[base:base + 256]), state, calls)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    loaded = [(folder, *load(folder)) for folder in (args.baseline, args.candidate)]
    cases = [('refresh_cursor_char', index, 95, 126, visible, show, caps, index & 1)
             for index in range(256) for visible, show, caps in
             ((0, 1, 0), (1, 0, 1), (1, 1, 2), (255, 255, 3))]
    cases += [(entry, position, length, previous, 1, 1, position & 3, cached)
              for entry in ('redraw_input_from', 'cursor_show', 'cursor_hide')
              for position in (0, 1, 60, 61, 62, 63, 64, 124, 125, 126, 127, 128, 253, 254, 255)
              for length, previous in ((0, 0), (1, 0), (61, 63), (62, 126),
                                       (63, 61), (125, 126), (126, 126), (255, 255))
              for cached in (0, 1)]
    for theme, record in enumerate((*LEGACY, ALTO), 1):
        for case in cases:
            before, after = [render(*item, record, theme, case) for item in loaded]
            assert before == after, ('input pixels/cache/state/calls differ', theme, case)
    print(f'Input: {len(cases) * 4} paired cases; cursor byte domain, row/wrap bounds, '
          'insert/delete cleanup, full redraw, four themes, cache, caps and SP/IX/IY/IFF PASS')


if __name__ == '__main__':
    main()
