"""Omit ABOUT's initialized-at-open workspace from its stored overlay image.

The linked RAM layout is unchanged. Validate the full image and entry table
before writing; a smaller file must never hide a slot overflow.
"""
import argparse
from pathlib import Path

from gen_overlay_defs import parse_map


def payload(data, symbols, base, capacity):
    classic_wire = '_startup_header_ovl' in symbols and '_wire_tick' in symbols
    if classic_wire:
        # SPCTLK11 is reloaded for every entry. Only startup routines
        # and their strings may share the upper slot with the globe.
        head = base + len(data)
        cold_start = symbols['__code_compiler_head']
        cold_end = symbols['__code_compiler_tail']
        frame = symbols['_earth_frame_buffer']
        if not (symbols.get('wire_frame_over_startup') == 1 and
                base < symbols['__code_user_tail'] <= cold_start <= frame and
                frame + 608 == base + capacity and
                cold_end <= symbols['__rodata_compiler_head'] <=
                symbols['__rodata_compiler_tail'] == symbols['__tail'] == head <= base + capacity):
            raise ValueError('wire frame overlaps live code or escapes the overlay slot')
        cold_names = ['_startup_header_ovl', '_startup_status_ovl']
        if 'cat_cache_fill' in symbols:
            cold_names.append('cat_cache_fill')
        if not all(cold_start <= symbols[name] < cold_end for name in cold_names):
            raise ValueError('wire overlay startup code escaped its cold section')
    else:
        head = symbols['__bss_user_head']
        tail = symbols['__bss_user_tail']
        if not (base < head < tail <= base + capacity):
            raise ValueError('ABOUT RAM extent is outside its overlay slot')
        if head != symbols['_earth_frame_buffer'] or tail - base != len(data):
            raise ValueError('ABOUT BSS is not the complete trailing workspace')
        if symbols['__code_user_tail'] > head:
            raise ValueError('ABOUT initialized code overlaps the BSS cut')
        if '_wire_tick' in symbols:
            if tail - head != 608:
                raise ValueError('wire ABOUT workspace layout changed; review initialization')
        elif symbols['_earth_attr_buffer'] - head != 587 or tail - head != 647:
            raise ValueError('ABOUT workspace layout changed; review initialization')
        if any(data[head - base:]):
            raise ValueError('ABOUT trailing workspace contains initialized bytes')
    count = int.from_bytes(data[:2], 'little')
    table_end = 2 + 2 * count
    expected_count = 3
    if "_startup_status_ovl" in symbols:
        if "_startup_header_ovl" in symbols:
            expected_count = 6 if "cat_cache_fill" in symbols else 5
        else:
            expected_count = 4
    if count != expected_count or table_end > head - base:
        raise ValueError('invalid ABOUT entry table')
    for offset in range(2, table_end, 2):
        entry = int.from_bytes(data[offset:offset + 2], 'little')
        if classic_wire and offset in (2, 4, 6) and entry >= cold_start:
            raise ValueError('wire entry points into reusable startup storage')
        if classic_wire and 'cat_cache_fill' in symbols and offset == 10 and entry != symbols['cat_cache_fill']:
            raise ValueError('wire catalog entry must point to the cold preload routine')
        if not base + table_end <= entry < head:
            raise ValueError('ABOUT entry points outside the retained payload')
    return data[:head - base]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('map', type=Path)
    parser.add_argument('--base', type=lambda s: int(s, 0), required=True)
    parser.add_argument('--capacity', type=int, required=True)
    args = parser.parse_args()
    original = args.image.read_bytes()
    try:
        mapping = parse_map(args.map)
        trimmed = payload(original, mapping, args.base, args.capacity)
    except (KeyError, ValueError) as error:
        parser.exit(1, f'ABOUT trim refused: {error}\n')
    args.image.write_bytes(trimmed)
    frame_size = 608 if '_wire_tick' in mapping else 647
    ram_bytes = max(len(original), mapping['_earth_frame_buffer'] - args.base + frame_size)
    print(f'ABOUT stored {len(trimmed)} B; RAM {ram_bytes} B; '
          f'omitted {len(original) - len(trimmed)} B of workspace')


if __name__ == '__main__':
    main()
