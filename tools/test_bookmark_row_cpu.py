"""Compare linked bookmark server-row C/ASM text, pixels, bounds and ABI."""
import argparse
from pathlib import Path

from gen_overlay_defs import parse_map
from test_audit_fixes_cpu import load
from test_autologin_cpu import overlay_entry
from test_theme_cpu import ALTO, LEGACY, fixture, linked_machine, linked_run


BACKGROUND = bytes((i * 37 + 13) & 255 for i in range(6912))


def render(folder, symbols, image, record, theme, case):
    slot, selected, active, row, value = case
    memory = fixture(image, symbols, record, theme)
    memory[0x4000:0x5B00] = BACKGROUND
    font = symbols['font_lut']
    dat = (folder / 'SPECTALK.DAT').read_bytes()
    memory[font:symbols['_bpe_dict_end']] = dat[:symbols['_bpe_dict_end'] - font]
    overlay_entry(memory, folder, symbols, 7, 0)
    address = parse_map(folder / 'SPCTLK8.map')['_bm_server_row']
    source = b'' if value is None else value
    memory[0x1800:0x1A00] = (source + b'\0').ljust(512, b'\xa5')
    memory[symbols['_bookmark_sel']] = selected
    memory[symbols['_bookmark_active_slot']] = active
    stops = {symbols[name]: name for name in ('_clear_line', '_print_str64')}
    tail = b'\xc1\xc1'  # caller pops the two cdecl argument words
    machine = linked_machine(memory, address, stops, tail)
    machine.memory[0xFF54:0xFF58] = bytes((slot, row)) + (0 if value is None else 0x1800).to_bytes(2, 'little')
    calls = []

    def observe(machine, name, sp):
        if name == '_clear_line':
            calls.append((name, bytes(machine.memory[sp + 2:sp + 4])))
        else:
            pointer = int.from_bytes(machine.memory[sp + 4:sp + 6], 'little')
            text = bytes(machine.memory[pointer:pointer + 64]).split(b'\0', 1)[0]
            assert len(text) <= 62, ('row bound', folder, case, text)
            expected = bytes((62 if slot == selected else 32, 49 + slot, 46))
            assert text.startswith(expected), ('slot prefix', folder, case, text)
            calls.append((name, machine.memory[sp + 2], machine.memory[sp + 3], text,
                          machine.memory[sp + 6]))

    linked_run(machine, stops, observe, sp=0xFF54, tail=tail)
    assert [item[0] for item in calls] == ['_clear_line', '_print_str64'], (folder, case, calls)
    assert calls[0][1] == bytes((row, record[5])), (folder, case, calls)
    assert (calls[1][1], calls[1][2], calls[1][4]) == (
        row, 0, record[12 if value is None else 10]), (folder, case, calls)
    assert bytes(machine.memory[0x1800:0x1A00]) == memory[0x1800:0x1A00], ('source changed', folder, case)
    assert machine.memory[symbols['_bookmark_sel']] == selected
    assert machine.memory[symbols['_bookmark_active_slot']] == active
    return bytes(machine.memory[0x4000:0x5B00]), calls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    loaded = [(folder, *load(folder)) for folder in (args.baseline, args.candidate)]
    values = [None, b'', b'\x1f', b'\x01', b'host\x1f\x1fpass',
              b'host\x1f6667\x1fsecret\x1f#chat', b'host\x01tail\x1f',
              b'\x80x\x1f\xff9\x1f\x80']
    values += [b'h' * size + ending for size in (0, 1, 40, 44, 45, 46, 47, 48, 49, 50, 51,
                                                52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 100)
               for ending in (b'', b'\x1f6667\x1fpass')]
    values += [b'host\x1f' + b'9' * size + b'\x1fpass' for size in (0, 1, 52, 53, 54, 55, 56, 57, 58, 59, 60, 80)]
    count = 0
    for theme, record in enumerate((*LEGACY, ALTO), 1):
        for slot in range(5):
            for active in (0, (slot + 1) % 5 + 1, slot + 1, (slot + 1) | 0x80,
                           (slot + 1) | 0x40, (slot + 1) | 0xC0, 0x80):
                for index, value in enumerate(values):
                    case = slot, (slot if index & 1 else (slot + 1) % 5), active, 6 + index % 13, value
                    before, after = [render(*item, record, theme, case) for item in loaded]
                    assert before == after, ('bookmark row differs', theme, case)
                    count += 1
    print(f'Bookmark row: {count} paired cases; five slots, four themes, empty/malformed/long '
          'fields, password/auto/inferred markers, exact text/pixels/calls and SP/IX/IY/IFF PASS')


if __name__ == '__main__':
    main()
