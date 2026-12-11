"""Linked public IRC command ABI and wire semantics; only transport I/O is mocked."""
import argparse
from pathlib import Path
from types import SimpleNamespace

from test_audit_fixes_cpu import load, string
from test_release_audit_cpu import SP, call, cstring, ret


def word(value):
    return value.to_bytes(2, 'little')


def check(folder):
    symbols, image = load(folder)
    checked = 0
    low = SP
    values = ((None, 0), ('', 0x5100), ('#room', 0x5120))
    for enabled in (False, True):
        for state in (0, 1, 2, 3, 255):
            for mode in ('cmd1', 'cmd2', 'asm1'):
                for p1, at1 in values:
                    for p2, at2 in (values if mode == 'cmd2' else ((None, 0),)):
                        sample = bytearray(image)
                        string(sample, 0x5000, 'TOPIC')
                        if p1 is not None:
                            string(sample, at1, p1)
                        if p2 is not None:
                            string(sample, at2 + 0x100, p2)
                            at2 += 0x100
                        sample[symbols['_connection_state']] = state
                        # A real C caller pushes packed pointer arguments right-to-left.
                        code = bytearray((0xFB if enabled else 0xF3,))
                        if mode == 'asm1':
                            code += b'\x11' + word(0x5000) + b'\x01' + word(at1)
                            entry = symbols['irc_send_cmd1_de_bc']
                        else:
                            for value in ((at2, at1, 0x5000) if mode == 'cmd2' else (at1, 0x5000)):
                                code += b'\x21' + word(value) + b'\xE5'
                            entry = symbols['_irc_send_' + mode]
                        code += b'\xCD' + word(entry) + b'\xC9'
                        sample[0x1000:0x1000 + len(code)] = code
                        sent = bytearray()

                        def transport(machine, kind):
                            nonlocal low
                            low = min(low, machine.sp)
                            if kind == 'string':
                                sent.extend(cstring(machine, machine.hl))
                            elif kind == 'byte':
                                sent.append(machine.l)
                            else:
                                sent.extend(b'\r\n')
                            # Legal caller-saved clobbers, including DE on Classic UART.
                            machine.af, machine.bc = 0xA501, 0xB6C7
                            machine.de, machine.hl = 0xD8E9, 0xFA0B
                            ret(machine)

                        hooks = {symbols[name]: (lambda m, k=kind: transport(m, k))
                                 for name, kind in (('_net_send_string', 'string'),
                                                    ('_net_send_byte', 'byte'),
                                                    ('_net_send_crlf', 'crlf'))}
                        machine, result = call(sample, 0x1000, wire=SimpleNamespace(hooks=hooks))
                        expected = b'' if state < 2 else (b'TOPIC' + (b' ' + p1.encode() if p1 else b'')
                                   + (b' :' + p2.encode() if p2 is not None else b'') + b'\r\n')
                        assert sent == expected, (mode, state, p1, p2, sent, expected)
                        assert (machine.ix, machine.iy) == (0x1234, 0x5678), (mode, 'IX/IY changed')
                        start, end = symbols['__crt_org_code'], symbols['__BSS_END_tail']
                        assert result[start:end] == sample[start:end], 'resident memory changed'
                        assert bool(machine.iff1) == enabled and bool(machine.iff2) == enabled, 'IFF changed'
                        checked += 1
    print(f'PASS: {checked} IRC ABI cases; null/empty/text, offline/connected, C/ASM, SP/IX/IY/IFF, destructive transport; deepest hooked SP={low:04X}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    check(parser.parse_args().folder)
