"""Compare linked channel-divider pixels, state, calls and ABI against C."""
import argparse
from pathlib import Path

from test_audit_fixes_cpu import load
from test_autologin_cpu import target_kind
from test_theme_cpu import ALTO, LEGACY, fixture, linked_machine, linked_run


BACKGROUND = bytes((i * 37 + 13) & 255 for i in range(6912))
MAX_STACK = {}
FIELDS = dict(enabled='_show_channel_separators', mode='_overlay_mode',
              pagination='_pagination_active', deferred='_deferred_wrap_active',
              slot='_current_channel_idx', row='_main_line', col='_main_col',
              next_row='_channel_context_next_row', pending='_channel_context_pending',
              anchor='_channel_context_anchor_idx', indent='_wrap_indent',
              coloured='_nick_color_mode', hour='_time_hour', minute='_time_minute')
DEFAULT = dict(enabled=1, mode=0, pagination=0, deferred=0, slot=1, row=8,
               col=0, next_row=0, pending=0, anchor=0, indent=0, coloured=1,
               hour=12, minute=34, name=b'#retro', flags=1)
STATE_NAMES = (*FIELDS.values(), '_last_ts_hour', '_last_ts_minute', '_current_attr',
               '_g_ps64_y', '_g_ps64_col', '_g_ps64_attr', '_pagination_lines')



def assign(memory, symbols, values):
    for key, name in FIELDS.items():
        if key in values:
            memory[symbols[name]] = values[key]
    for key, offset in (('bg', 5), ('status', 1)):
        if key in values:
            memory[symbols['_theme_attrs'] + offset] = values[key]
    if any(key in values for key in ('slot', 'name', 'flags')):
        slot = memory[symbols['_current_channel_idx']]
        base = symbols['_channels'] + slot * 32
        if 'name' in values:
            text = values['name'] + b'\0'
            memory[base:base + len(text)] = text
        if 'flags' in values:
            memory[base + 30] = values['flags']
        memory[symbols['_cur_chan_ptr']:symbols['_cur_chan_ptr'] + 2] = base.to_bytes(2, 'little')


def render(folder, symbols, image, record, theme, case):
    memory = fixture(image, symbols, record, theme)
    memory[0x4000:0x5B00] = BACKGROUND
    font = symbols['font_lut']
    dat = (folder / 'SPECTALK.DAT').read_bytes()
    memory[font:symbols['_bpe_dict_end']] = dat[:symbols['_bpe_dict_end'] - font]
    memory[symbols['_temp_input']:symbols['_temp_input'] + 128] = bytes([0xA5]) * 128
    memory[symbols['_net_pump_rx']] = 0xC9
    if target_kind(symbols) == 'next':
        # Same DMA transfer model as test_theme_cpu; the product helper is unchanged.
        address = symbols['smz_copy16n']
        memory[address:address + 3] = b'\xed\xb0\xc9'
    channels = symbols['_channels']
    memory[channels:channels + 320] = bytes(320)
    for name, value in (('_last_ts_hour', 0xA5), ('_last_ts_minute', 0x5A),
                        ('_current_attr', record[2]), ('_pagination_lines', 0)):
        memory[symbols[name]] = value
    assign(memory, symbols, DEFAULT | case)
    stops = {symbols[name]: name for name in ('_format_hhmm', '_channel_context_ink',
             '_clear_line', '_ikkle_draw', '_main_newline', '_net_pump_rx')}
    machine = linked_machine(memory, symbols['_channel_context_banner'], stops)
    lowest = [0xFF58]

    def stack_write(address, value):
        assert address >= 0xFD58, ('stack reserve exceeded', folder, case, address)
        lowest[0] = min(lowest[0], address)
        machine.memory[address] = value

    machine.set_write_callback(stack_write)
    machine.mark_addrs(0xFD00, 0xFF58 - 0xFD00, machine.WRITE_MARK)
    calls, snapshots = [], []

    def observe(machine, name, sp):
        if name == '_ikkle_draw':
            pointer = int.from_bytes(machine.memory[sp + 4:sp + 6], 'little')
            text = bytes(machine.memory[pointer:pointer + 128]).split(b'\0', 1)[0]
            calls.append((name, machine.memory[sp + 2], machine.memory[sp + 3], text,
                          machine.memory[sp + 6]))
        elif name == '_clear_line':
            calls.append((name, bytes(machine.memory[sp + 2:sp + 4])))
        elif name == '_channel_context_ink':
            calls.append((name, bytes(machine.memory[machine.hl:machine.hl + 32]).split(b'\0', 1)[0]))
        else:
            calls.append((name,))

    for updates in [{}] + case.get('then', []):
        assign(machine.memory, symbols, updates)
        linked_run(machine, stops, observe)
        snapshots.append((bytes(machine.memory[0x4000:0x5C00]),
                          bytes(machine.memory[symbols['_temp_input']:symbols['_temp_input'] + 128]),
                          bytes(machine.memory[symbols[name]] for name in STATE_NAMES),
                          bytes(machine.memory[channels:channels + 320])))
    MAX_STACK[str(folder)] = max(MAX_STACK.get(str(folder), 0), 0xFF58 - lowest[0])
    return snapshots, calls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    loaded = [(folder, *load(folder)) for folder in (args.baseline, args.candidate)]
    names = (b'', b'a', b'xy', b'#', b'&', b'@', b'Server', b'#retro', b'&a#b',
             b'ana', b'#[]{}^_@', b'#\x80\xff', b'x' * 21, b'x' * 26,
             b'x' * 27, b'x' * 28, b'x' * 29)
    cases = [dict(name=name, slot=slot, flags=flags, row=row, col=col, indent=indent,
                  anchor=anchor, next_row=next_row, coloured=coloured)
             for name in names for slot, flags in ((0, 3), (1, 1), (2, 3))
             for row, col, next_row, anchor, indent in
             ((3, 0, 0, 0, 0), (8, 0, 0, 0, 0), (8, 0, 8, 1, 0),
              (8, 0, 8, 2, 0), (19, 0, 0, 0, 0), (19, 6, 19, 1, 6), (18, 63, 0, 0, 0))
             for coloured in (0, 1)]
    cases += [dict(**values, pending=255, next_row=9) for values in
              (dict(enabled=0), dict(mode=1), dict(mode=7), dict(pagination=1),
               dict(deferred=1), dict(mode=255, pagination=1, deferred=1),
               dict(enabled=0, mode=7), dict(name=b''))]
    cases += [dict(bg=bg, status=bg ^ 0xA5, coloured=0, flags=3) for bg in range(256)]
    cases += [dict(hour=hour, minute=minute) for hour, minute in ((0, 0), (23, 59), (255, 255))]
    cases += [dict(mode=7, then=[dict(mode=0)]), dict(then=[dict(anchor=1)]),
              dict(then=[dict(slot=2, name=b'#other', flags=1), dict(slot=1, name=b'#retro', flags=1, anchor=1)]),
              dict(then=[dict(enabled=0), dict(enabled=1)]),
              dict(row=19, then=[dict(col=6), dict(anchor=1)])]
    for theme, record in enumerate((*LEGACY, ALTO), 1):
        for case in cases:
            before, after = [render(*item, record, theme, case) for item in loaded]
            assert before == after, ('channel divider differs', theme, case)
    print(f'Channel divider: {len(cases) * 4} paired cases; colours, labels, bounds, '
          'blocked/deferred/erase/replace/reopen/bottom-scroll states, exact pixels/calls/state '
          'and SP/IX/IY/IFF PASS; UART stubbed, Next DMA transfer modelled')
    print('Observed stack bytes (baseline/candidate):',
          MAX_STACK[str(args.baseline)], MAX_STACK[str(args.candidate)], '; reserve 512 B PASS')


if __name__ == '__main__':
    main()
