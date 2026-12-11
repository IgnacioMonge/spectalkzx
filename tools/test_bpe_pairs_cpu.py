#!/usr/bin/env python3
"""Execute the linked 148-byte BPE validator and display decoder.

Usage: HOSTPYTHON tools/test_bpe_pairs_cpu.py ARTIFACT_FOLDER
Literal _main_puts calls are the pixel oracle. Only newline movement/cancellation
is stubbed; the real token decoder, glyph renderer and fixed return stack run.
"""
import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import jump, load
from test_autologin_cpu import target_kind
from test_theme_cpu import ALTO, LEGACY, NEXT_THEME1_INPUT, execute
from bpe_compress import TOKEN_START as T


def tok(*indexes):
    return bytes(T + i for i in indexes)


def guards(memory):
    return bytes(memory[0x5BD2:0x5BD3]), bytes(memory[0x5BE5:0x5C00])


def pointer(memory, address):
    return int.from_bytes(memory[address:address + 2], 'little')


def render(symbols, memory, data, cancel_at, directory, cpu, address=0x1900):
    sample = bytearray(memory[:65536])
    assert b'\0' not in data and len(data) < 512
    sample[address:address + len(data) + 1] = data + b'\0'
    jump(sample, symbols['_main_newline'], 0x1400)
    body = f'''    ld a,{cancel_at}
    ld ($1821),a
    ld hl,{address}
    call {symbols['_main_puts']}
    push af
    pop hl
    ld ($1810),hl
    ld a,i
    push af
    pop hl
    ld ($1812),hl
'''
    newline = f'''    ld hl,$1820
    inc (hl)
    ld a,($1821)
    or a
    jr z,newline_advance
    cp (hl)
    jr z,newline_cancel
newline_advance:
    ld hl,{symbols['_main_line']}
    inc (hl)
    xor a
    jr newline_store
newline_cancel:
    ld a,64
newline_store:
    ld ({symbols['_main_col']}),a
    ld a,$FF
    ld ({symbols['cache_row_y']}),a
    ld bc,$DEAD
    ld de,$BEEF
    ld hl,$CAFE
    xor a
    ret
'''
    return execute(sample, body, directory, cpu, newline, cycles=5000000)


def equivalent(symbols, original, outputs, expected, label):
    column, line, newlines, cancelled = expected
    for output in outputs:
        assert output[symbols['_main_col']] == column, (label, 'column')
        assert output[symbols['_main_line']] == line, (label, 'line')
        assert output[0x1820] == newlines, (label, 'newline count')
        assert bool(output[0x1810] & 0x40) == (not cancelled), (label, 'Z completion/cancellation')
        assert not output[0x1812] & 4, (label, 'interrupts enabled')
        assert guards(output) == guards(original), (label, 'fixed 16-byte BPE stack overflow')
        cursor = pointer(output, symbols['bpe_rsp'])
        assert 0x5BD3 <= cursor <= 0x5BE3 and not (cursor - 0x5BD3) & 1, (label, 'invalid BPE stack cursor')
        start, end = symbols['font_lut'], symbols['_bpe_dict_end']
        assert output[start:end] == original[start:end], (label, 'font/theme/dictionary changed')
        address = symbols['_current_attr']
        assert output[address] == original[address], (label, 'current colour changed')
    assert outputs[0][0x4000:0x5B00] == outputs[1][0x4000:0x5B00], (label, 'pixels/attributes differ from literal output')
    assert outputs[0][0x1810] == outputs[1][0x1810], (label, 'return flags differ')
    assert outputs[0][0x4000:0x5800] != original[0x4000:0x5800], (label, 'nothing was rendered')
    if not cancelled:
        assert pointer(outputs[0], symbols['bpe_rsp']) == 0x5BD3, (label, 'pending operands leaked')
        for output in outputs:
            continuation = pointer(output, symbols['puts_opt_cont'] + 1)
            assert continuation == symbols['puts_opt_loop'], (label, 'literal continuation still checks BPE stack')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    assert symbols['_bpe_dict_end'] - symbols['bpe_dict'] == 148
    assert symbols['bpe_rstack'] == 0x5BD3 and symbols['bpe_rsp'] == 0x5BE3
    start, end = symbols['font_lut'], symbols['_bpe_dict_end']
    dat = (args.folder / 'SPECTALK.DAT').read_bytes()
    assert end - start == 557 and len(dat) >= 557
    memory[start:end] = dat[:end - start]
    theme_offset = symbols['_theme_raw'] - start
    records = tuple(dat[theme_offset + i * 25:theme_offset + (i + 1) * 25] for i in range(4))
    expected = [*LEGACY, ALTO]
    if target_kind(symbols) == 'next':  # Next theme 1 input rows (bpe_build.py NEXT_THEME1_INPUT)
        expected[0] = expected[0][:6] + NEXT_THEME1_INPUT + expected[0][9:]
    assert records == tuple(expected)
    # puts_high (714e084) expands tokens only in resident constants; literals stay at $1900.
    constant = symbols['__rodata_compiler_head']
    assert symbols['__CODE_head'] <= constant and constant + 64 <= symbols['__DATA_head']
    cpu = 'z80n' if target_kind(symbols) == 'next' else 'z80'

    simple = bytearray(b'AB' * 74)
    simple[-2:] = b'CD'
    nested = bytearray(simple)
    for level in range(1, 8):
        nested[2 * level:2 * level + 2] = tok(level - 1) * 2
    too_deep = bytearray(nested)
    too_deep[16:18] = tok(7, 7)
    with_newline = bytearray(simple)
    with_newline[:8] = b'A\nBC' + tok(0, 1) + b'\nA'

    invalid = []
    for label, offset, value in (('zero-left', 0, 0), ('zero-right', 1, 0),
                                 ('zero-last', 147, 0), ('future', 2, T + 2),
                                 ('cycle', 0, T)):
        dictionary = bytearray(simple)
        dictionary[offset] = value
        invalid.append((label, dictionary, 0))
    validators = [('literal-pairs', simple, 1), ('depth-eight', nested, 1),
                  ('depth-nine-bounded-runtime', too_deep, 1), ('newline-pairs', with_newline, 1)] + invalid
    cases = (
        ('pair', simple, tok(0), b'AB', 1, 0, (3, 3, 0, False)),
        ('last-token', simple, tok(73), b'CD', 1, 0, (3, 3, 0, False)),
        ('mixed-literals', simple, b'hello ' + tok(0) + b'!', b'hello AB!', 1, 0, (10, 3, 0, False)),
        ('token-newline', with_newline, tok(2), b'A\nBC', 1, 0, (2, 4, 1, False)),
        ('wrap', simple, tok(0), b'AB', 63, 0, (1, 4, 1, False)),
        ('newline-at-full-column', with_newline, tok(3), b'\nA', 64, 0, (1, 4, 1, False)),
        ('exact-width', simple, tok(0) * 32, b'AB' * 32, 0, 0, (64, 3, 0, False)),
        ('both-children-depth-eight', nested, tok(7), b'AB' * 128, 0, 0, (64, 6, 3, False)),
        ('depth-eight-odd-wrap', nested, tok(7), b'AB' * 128, 1, 0, (1, 7, 4, False)),
        ('depth-nine-drop', too_deep, b'X' + tok(8) + b'Z', b'XZ', 1, 0, (3, 3, 0, False)),
        ('invalid-high-tokens', simple, b'X' + tok(74) + b'\xFFZ', b'XZ', 1, 0, (3, 3, 0, False)),
        ('cancel-wrap', simple, tok(0), b'AB', 63, 1, (64, 3, 1, True)),
        ('cancel-nested-wrap', nested, tok(7), b'AB' * 128, 1, 2, (64, 4, 2, True)),
        ('cancel-token-newline', with_newline, tok(2), b'A\nBC', 1, 1, (64, 3, 1, True)),
    )
    with tempfile.TemporaryDirectory(prefix='bpe-pairs-cpu-') as temporary:
        directory = Path(temporary)
        for label, dictionary, valid in validators:
            sample = bytearray(memory)
            address = symbols['bpe_dict']
            sample[address:address + 148] = dictionary
            result = execute(sample, f"    call {symbols['_bpe_validate']}\n    ld ($1810),hl",
                             directory, cpu)
            assert result[0x1810] == valid, (label, 'validator result')
            assert result[start:end] == sample[start:end], (label, 'validator changed resource data')
        comparisons = 0
        for label, dictionary, encoded, literal, column, cancel_at, expected in cases:
            for theme in (range(1, 5) if label == 'pair' else (4,)):
                sample = bytearray(memory)
                sample[0x4000:0x5800] = bytes([0xA5]) * 6144
                sample[0x5800:0x5B00] = bytes([0xA5]) * 768
                sample[0x5BD2] = 0xA6
                sample[0x5BD3:0x5BE3] = bytes([0xA5]) * 16
                sample[0x5BE3:0x5BE5] = (0x5BD3).to_bytes(2, 'little')
                sample[0x5BE5:0x5C00] = bytes(range(27))
                address = symbols['bpe_dict']
                sample[address:address + 148] = dictionary
                sample[symbols['_main_col']] = column
                sample[symbols['_main_line']] = 3
                sample[symbols['_overlay_mode']] = 0
                sample[symbols['_current_theme']] = theme
                sample[symbols['_current_attr']] = records[theme - 1][2]
                sample[symbols['_theme_attrs']:symbols['_theme_attrs'] + 20] = records[theme - 1][:20]
                sample[symbols['cache_row_y']] = 0xFF
                for name in ('_plf_start_byte', '_plf_pair_count'):
                    sample[symbols[name]] = 0
                outputs = [render(symbols, sample, text, cancel_at, directory, cpu, address)
                           for text, address in ((encoded, constant), (literal, 0x1900))]
                equivalent(symbols, sample, outputs, expected, (label, theme))
                if label == 'both-children-depth-eight':
                    assert outputs[0][0x5BE1:0x5BE3] == b'B\x08', 'depth eight did not use the final two stack bytes'
                if expected[3]:
                    resumed = [render(symbols, output, b'R', 0, directory, cpu) for output in outputs]
                    equivalent(symbols, outputs[0], resumed, (1, expected[1] + 1, 1, False), (label, 'resume'))
                comparisons += 1
    print(f'{target_kind(symbols)}: {len(validators)} linked BPE validator cases; {comparisons} token/literal screen+attribute+flag comparisons, four themes, depth8/9, newline/wrap/cancel/resume and fixed16B guards PASS; SP/IX/IY and DI preserved; HW PENDING')


if __name__ == '__main__':
    main()
