#!/usr/bin/env python3
"""Check linked append bounds and shared ring snapshot edges without hardware I/O."""
import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import abi, execute, load
from test_autologin_cpu import target_kind


def append(symbols, memory, directory, cpu):
    cases = (
        (0x4808, 0x480C, b"ABCDE\0tail"),
        (0x48FF, 0x48FF, b"ABC\0tail"),
        (0x4900, 0x48FF, b"ABC\0tail"),
        (0x48FF, 0x4901, b"ABCD\0tail"),
        (0x48FE, 0x49FE, b"ABCD\0tail"),
        (0x4901, 0x48FE, b"ABCD\0tail"),
        (0x48FE, 0x4901, b"\0tail"),
        (0x48FE, 0x4900, b"AB\0tail"),
        (0x49FF, 0x4A00, b"ABCD\0tail"),
        (0xFE00, 0x4900, b"ABCD\0tail"),
        (0x49FF, 0xFE00, b"ABCD\0tail"),
    )
    for dst, limit, source in cases:
        # Host unsigned address ordering is independent of the ASM subtraction.
        count = min(source.index(0), max(0, limit - dst))
        begin, end = dst - 2, dst + len(source) + 2
        expected = bytearray([0xA5]) * (end - begin)
        expected[2:2 + count] = source[:count]
        for carry in (False, True):
            sample = bytearray(memory)
            sample[begin:end] = bytes([0xA5]) * (end - begin)
            sample[0x5500:0x5500 + len(source)] = source
            result = execute(sample, f'''ld hl,{limit}
    push hl
    ld hl,$5500
    push hl
    ld hl,{dst}
    push hl
    ld a,$A5
    {'scf' if carry else 'or a'}
    call {symbols['_sb_append']}
    ld ($4200),hl
    push af
    pop bc
    ld ($4202),bc''', '', directory, cpu)
            label = (hex(dst), hex(limit), source, carry)
            abi(result)
            assert int.from_bytes(result[0x4200:0x4202], 'little') == dst + count, label
            assert result[begin:end] == expected, ('copy or guard changed', label)
            assert result[0x5500:0x5500 + len(source)] == source, ('source changed', label)
            assert not result[0x4202] & 1, ('carry must be clear on return', label)
    print(f'Append: {len(cases) * 2} linked cases, unsigned/page-borrow bounds, exact bytes/HL/carry and SP/IX/IY PASS')


def ring_snapshots(symbols, memory, directory, cpu):
    def word(sample, name, value):
        sample[symbols[name]:symbols[name] + 2] = value.to_bytes(2, 'little')

    def read(sample):
        result = execute(sample, f"call {symbols['_try_read_line_nodrain']}\nld ($4200),hl",
                         '', directory, cpu)
        abi(result)
        return bytearray(result[:65536])

    sample = bytearray(memory)
    partial = b'pre:'
    line = symbols['_rx_line']
    sample[line:line + 512] = bytes([0xA5]) * 512
    sample[line:line + len(partial)] = partial
    sample[symbols['_rx_overflow']] = 0
    for name, value in (('_rb_head', 2046), ('_rb_tail', 2046),
                        ('_rx_pos', len(partial)), ('_rx_last_len', 0x1234)):
        word(sample, name, value)
    sample = read(sample)
    assert sample[0x4200] == 0
    assert sample[symbols['_rb_head']:symbols['_rb_head'] + 2] == (2046).to_bytes(2, 'little')
    assert int.from_bytes(sample[symbols['_rb_tail']:symbols['_rb_tail'] + 2], 'little') == 2046
    assert int.from_bytes(sample[symbols['_rx_pos']:symbols['_rx_pos'] + 2], 'little') == len(partial)
    assert sample[line:line + 512] == partial + bytes([0xA5]) * (512 - len(partial))
    assert int.from_bytes(sample[symbols['_rx_last_len']:symbols['_rx_last_len'] + 2], 'little') == 0x1234

    for offset, byte in enumerate(b'ab\r'):
        sample[symbols['_ring_buffer'] + ((2046 + offset) & 2047)] = byte
    word(sample, '_rb_head', 1)
    sample = read(sample)
    assert sample[0x4200] == 0
    assert int.from_bytes(sample[symbols['_rb_tail']:symbols['_rb_tail'] + 2], 'little') == 1
    assert int.from_bytes(sample[symbols['_rx_pos']:symbols['_rx_pos'] + 2], 'little') == 6
    # A dropped CR may remain just past the live prefix; nothing reads it.
    assert sample[line:line + 6] == b'pre:ab' and sample[line + 7:line + 512] == bytes([0xA5]) * 505

    wire = b'c\nNEXT\n'
    sample[symbols['_ring_buffer'] + 1:symbols['_ring_buffer'] + 1 + len(wire)] = wire
    word(sample, '_rb_head', 1 + len(wire))
    for text, tail in ((b'pre:abc', 3), (b'NEXT', 8), (None, 8)):
        sample = read(sample)
        assert sample[0x4200] == int(text is not None)
        assert int.from_bytes(sample[symbols['_rb_tail']:symbols['_rb_tail'] + 2], 'little') == tail
        assert sample[symbols['_rb_head']:symbols['_rb_head'] + 2] == b'\x08\0'
        assert sample[symbols['_rx_pos']:symbols['_rx_pos'] + 2] == b'\0\0'
        assert sample[symbols['_rx_overflow']] == 0
        if text is not None:
            assert sample[line:line + len(text) + 1] == text + b'\0'
            assert int.from_bytes(sample[symbols['_rx_last_len']:symbols['_rx_last_len'] + 2], 'little') == len(text)
    print('Ring snapshot: empty partial, wrapped fragment exhaustion, CRLF continuation and queued-line boundary; SP/IX/IY PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    kind = target_kind(symbols)
    cpu = 'z80n' if kind == 'next' else 'z80'
    with tempfile.TemporaryDirectory(prefix='optimization-asm-cpu-') as temporary:
        directory = Path(temporary)
        append(symbols, memory, directory, cpu)
        ring_snapshots(symbols, memory, directory, cpu)


if __name__ == '__main__':
    main()
