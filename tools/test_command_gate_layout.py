"""Verify G1's extra byte, unchanged 40-byte pages and catalog-backed usage data."""
from pathlib import Path
import argparse
import re
import cmd_table


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", type=Path, help="check the six usage pointers in this build's generated C")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    source = (root/'src/user_cmds.c').read_text(encoding='utf-8')
    # The pre-BPE command source remains present verbatim within CMD_TABLE_SOURCE.
    items = cmd_table._array(source, 'USER_COMMANDS')
    gates, by_symbol = [], {}
    for item in items:
        match = re.fullmatch(r'CMD_GATED\((\w+),\s*(0x[0-9A-Fa-f]+)\)', item)
        gate = int(match[2], 16) if match else 0
        gates.append(gate)
        if match:
            by_symbol['_'+match[1]] = gate
    assert len(gates) == 52 and sum(bool(gate) for gate in gates) == 12
    assert '_cmd_part' not in by_symbol and '_cmd_msg' not in by_symbol and '_cmd_query' not in by_symbol
    chains = cmd_table.parse(str(root/'src/user_cmds.c'))
    base = 1729
    payload, starts, manifest = cmd_table.pack(chains, base, gates)
    plain, _, _ = cmd_table.pack(chains, base)
    assert len(payload) == len(plain) == 560
    assert starts == [1729, 2049]
    decoded, end = cmd_table.read_chains(bytes(base)+payload, base)
    zero, zero_end = cmd_table.read_chains(bytes(base)+plain, base)
    assert decoded == zero and end == zero_end == base+560
    for offset, symbol in manifest:
        assert payload[offset-base-1] == by_symbol.get(symbol, 0), (offset, symbol)
    # A nonzero recipe and nonzero metadata must retain their separate positions.
    block, _, offsets = cmd_table.pack([('!', [(b'x\xC1', 0x0205)])], 0, [27])
    assert block[:5] == b'x\xC1\x1B\x05\x02' and not offsets
    try:
        cmd_table.pack([('!', [(b'x\xC1', 0x0205)])], 0, [28])
    except SystemExit:
        pass
    else:
        raise AssertionError('unsafe usage index accepted')
    if args.build_dir is not None:
        final = args.build_dir/'bpe_final/user_cmds.c'
        text = final.read_text(encoding='utf-8')
        table = text[text.index('static const char *const cmd_gate_usage[]'):]
        table = table[:table.index('\n};')]
        refs = re.findall(r'CMD_USAGE\(CAT_REF\(0x([0-9A-Fa-f]+)\)\)', table)
        assert len(refs) == 6 and all(int(ref,16) < 0x800 for ref in refs), table
    print('PASS G1 layout: 52 extra metadata bytes use existing padding; block560, 40-byte pages, 2x488 cache chunks; exact action roundtrip, index bound')


if __name__ == '__main__':
    main()
