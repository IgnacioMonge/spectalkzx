"""Compare command routes and actual moved overlay rendering with prior artifacts.

The baseline precedes the SPCTLK1 -> SPCTLK7 move. UART/storage boundaries
are not hardware-tested. Rendering comparisons execute the linked Z80 code.
"""
import argparse
from dataclasses import replace
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import load, string
from test_autologin_cpu import overlay_entry, target_kind
from test_command_dispatch_cpu import Command, bpe_dictionary, cases, expected, run_batch
from test_theme_cpu import ALTO, LEGACY, execute, fixture


def relocated(case):
    line, state, command = case
    if isinstance(command, Command):
        if command.names[0] == '/login':
            command = replace(command, group=6, entry=7)
        elif command.names[0] == '/channels':
            command = replace(command, group=6, entry=2)
    return line, state, command


def dispatch(folders, fixtures, directory):
    samples = cases()
    for start in range(0, len(samples), 8):
        before = samples[start:start + 8]
        after = [relocated(case) for case in before]
        results = []
        for folder, (symbols, memory), batch in zip(folders, fixtures, (before, after)):
            cpu = 'z80n' if target_kind(symbols) == 'next' else 'z80'
            records = run_batch(symbols, memory, batch, directory, cpu,
                                bpe_dictionary(folder, symbols))
            for record, case in zip(records, batch):
                expected(record, case, False)
            results.append(records)
        for old, new, case in zip(*results, after):
            if new[2] and isinstance(case[2], Command):
                old = old[:3] + bytes((case[2].group, case[2].entry)) + old[5:]
            assert old == new, ('dispatch behavior changed', case)
    results = []
    for folder, (symbols, memory), entry in zip(folders, fixtures, (3, 2)):
        sample = bytearray(memory)
        sample[symbols['_current_theme']] = 1  # unchanged theme: only the message overlay
        cpu = 'z80n' if target_kind(symbols) == 'next' else 'z80'
        record = run_batch(symbols, sample, [('!theme 1', 3, 'theme')], directory,
                           cpu, bpe_dictionary(folder, symbols))[0]
        assert record[2:5] == bytes((1, 0, entry)), ('theme route', record[:8])
        results.append(record[:4] + b'\x02' + record[5:])
    assert results[0] == results[1], 'theme dispatch behavior changed'
    print(f'{len(samples)} parser cases and !theme route: aliases, bounds, RX and ABI PASS')


def rendering(folders, fixtures, directory):
    for theme, attrs in enumerate((*LEGACY, ALTO), 1):
        for kind in ('empty', 'sparse', 'full', 'theme-current', 'theme-changed'):
            results = []
            for moved, folder, (symbols, memory) in zip((False, True), folders, fixtures):
                sample = fixture(memory, symbols, attrs, theme)
                start, end = symbols['font_lut'], symbols['_bpe_dict_end']
                sample[start:end] = (folder / 'SPECTALK.DAT').read_bytes()[:end - start]
                sample[symbols['_main_line']] = 3
                sample[symbols['_current_channel_idx']] = 4
                sample[symbols['_rx_pos']:symbols['_rx_pos'] + 2] = b'\x07\0'
                if kind.startswith('theme-'):
                    sample[symbols['_search_pattern']:symbols['_search_pattern'] + 2] = bytes((kind == 'theme-changed', theme))
                    group, entry_id = 0, 2 if moved else 3
                else:
                    for index in range(10):
                        channel = symbols['_channels'] + index * 32
                        if kind == 'empty' or (kind == 'sparse' and index not in (0, 4, 9)):
                            continue
                        string(sample, channel, f'#room{index}-abcdefghijkl')
                        sample[channel + 30] = 1 | (index % 8) * 2
                    group, entry_id = (6 if moved else 0), 2
                entry = overlay_entry(sample, folder, symbols, group, entry_id)
                cpu = 'z80n' if target_kind(symbols) == 'next' else 'z80'
                result = execute(sample, f'    call {entry}', directory, cpu)
                state = bytes(result[symbols[name]] for name in
                              ('_main_line', '_main_col', '_current_attr', '_rx_overflow'))
                results.append((bytes(result[0x4000:0x5B00]), state))
            assert results[0] == results[1], ('render differs', theme, kind)
    print('Four themes: empty/sparse/full /channels and both theme messages match pixels, attributes, cursor and RX; ABI PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    folders = (args.baseline, args.candidate)
    fixtures = tuple(load(folder) for folder in folders)
    with tempfile.TemporaryDirectory(prefix='cold-move-') as temporary:
        directory = Path(temporary)
        dispatch(folders, fixtures, directory)
        rendering(folders, fixtures, directory)


if __name__ == '__main__':
    main()
