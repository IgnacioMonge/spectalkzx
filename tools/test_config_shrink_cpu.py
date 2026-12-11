#!/usr/bin/env python3
"""Compare complete SP9 config parses in two linked builds of the same target."""
import argparse
from pathlib import Path
import tempfile

from gen_overlay_defs import parse_map
from test_audit_fixes_cpu import load
from test_autologin_cpu import overlay_entry, target_kind
from test_config_parse_perf_cpu import FIELDS, fixtures, initialized, measured


def run_build(folder, cases, temporary):
    symbols, resident = load(folder)
    target = target_kind(symbols)
    cpu = 'z80n' if target == 'next' else 'z80'
    parser = parse_map(folder / 'SPCTLK9.map')['_cfg_parse_buf']
    base = initialized(symbols, resident)
    overlay_entry(base, folder, symbols, 8, 0)
    ring = symbols['_ring_buffer']
    fields = dict(FIELDS, _autojoin_channels=198, _font_alt=1)
    for label, config in cases:
        assert len(config) <= 2046 and b'\0' not in config
        sample = bytearray(base)
        sample[ring:ring + 2048] = b'\xa5' * 2048
        sample[ring:ring + len(config) + 1] = config + b'\0'
        output, elapsed = measured(sample, parser, temporary, cpu=cpu)
        state = {key: output[symbols[key]:symbols[key] + size]
                 for key, size in fields.items()}
        state['input'] = output[ring:ring + 2048]
        yield target, label, state, elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    cases = [(label, value) for label, _, value in fixtures()]
    cases.extend([
        ('credentials', b': \r;ignored=\n \t#bad\n\r \t=xx\rnext =    \npass:\t secret \t \n'
                        b'\tnick\t  \t: me \t\r\n\nnickpass=secret  \rauthcmd=secret  \t\n'),
        ('nine-channels', b'channels=' + b','.join(b'#' + bytes([97 + i]) * 20 for i in range(9))
                          + b',#wont-fit\r\n'),
        ('delimiters', b':\r: \t\r\nx=\n  =  \t\r\r  nick : nickname\r\n  bad data  \r\n \t#comment:x\nfont=bow\n'),
        ('control-bytes', b''.join(bytes([i]) + b'nick=x\nnick=' + bytes([i]) + b'q\r\n'
                                   for i in range(1, 32))),
    ])
    with tempfile.TemporaryDirectory(prefix='linked-cfg-') as temporary:
        directory = Path(temporary)
        baseline = run_build(args.baseline, cases, directory)
        candidate = run_build(args.candidate, cases, directory)
        for (target, label, a, old_t), (new_target, new_label, b, new_t) in zip(baseline, candidate):
            assert (target, label) == (new_target, new_label)
            assert a == b, (label, [name for name in a if a[name] != b[name]])
            print(f'{target} {label} {old_t} {new_t}')
    print(f'{len(cases)} linked CFG cases passed, including the full receive buffer and SP/IX/IY')


if __name__ == '__main__':
    main()
