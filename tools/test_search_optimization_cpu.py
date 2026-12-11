"""Paired linked command routing and RFC1459 substring checks; no hardware I/O."""
import argparse
from pathlib import Path
from test_audit_fixes_cpu import load
from test_c_to_asm_leaves_cpu import fold, hooked_run, put, word

TICKS = 2000000


def run(memory, entry, hl=0, args=(), hooks=None):
    m = hooked_run(memory, entry, hl, hooks, b''.join(a.to_bytes(2, 'little') for a in args), ticks=TICKS)
    return m, TICKS - m.ticks_to_stop


def cstring(memory, address):
    return bytes(memory[address:]).split(b'\0', 1)[0] if address else b''


def command_table(s, memory):
    """([(prefix, name, alias)], [action]) from resident pools or DAT chains."""
    if '_cmd_dat_base' in s:
        import cmd_table
        chains, _ = cmd_table.read_chains(memory, s['_cmd_dat_base'], gate_bytes=int('_cmd_gate_usage' in s))
        rows = [(p.encode(), a, b, v) for p, entries in chains for a, b, v in entries]
        return [r[:3] for r in rows], [r[3] for r in rows]
    rows = []
    for prefix, pool in ((b'!', '_sys_cmd_pool'), (b'/', '_irc_cmd_pool')):
        entries, end = read_cmd_pool(memory, s[pool])
        assert memory[end] == 0, f'command pool terminator missing for {pool}'
        rows += [(prefix, first, second) for first, second in entries]
    return rows, [word(memory, s['_USER_COMMANDS'] + i * 2) for i in range(len(rows))]


def read_cmd_pool(memory, address):
    """Read (name, alias) records from either NUL-separated or bit-7/bit-5 packed pools."""
    probe = address
    while memory[probe] and not (memory[probe] & 0x80):
        probe += 1
    entries = []
    if memory[probe] == 0:
        p = address
        while memory[p] != 0:
            first = bytes(memory[p:memory.index(0, p)])
            p += len(first) + 1
            second = bytes(memory[p:memory.index(0, p)])
            p += len(second) + 1
            entries.append((first, second))
        return entries, p

    p = address
    while memory[p] != 0:
        buf = bytearray()
        while True:
            b = memory[p]
            p += 1
            if b & 0x80:
                buf.append((b & 0x7F) | 0x20)
                has_alias = bool(b & 0x20)
                break
            buf.append(b)
        first = bytes(buf)
        second = b''
        if has_alias:
            abuf = bytearray()
            while True:
                b = memory[p]
                p += 1
                if b & 0x80:
                    abuf.append((b & 0x7F) | 0x20)
                    break
                abuf.append(b)
            second = bytes(abuf)
        entries.append((first, second))
    return entries, p


def commands(s, base, names=None):
    """Parser cases for the command names of the build, or of `names` (the
    baseline's, so that a command added since does not change the cases)."""
    rows, actions = command_table(s, base)
    labels = [prefix + first for prefix, first, _ in rows]
    if names is None:
        names = []
        for prefix, first, second in rows:
            names.append(prefix + first)
            if second:
                names.append(prefix + second)
    cases = [(b'  ' + name.upper() + suffix, 3) for name in names
             for suffix in (b'', b' ', b'   value second', b' ' + b'X' * 128)]
    cases += [(line, state) for line in (b'', b'   ', b'/', b'!', b'/unknown x', b'!unknown',
              b'/beep 1', b'!login x', b'/noticeX x', b'!statusx', b'hello world',
              *(b'/' + bytes([48 + i]) for i in range(10))) for state in range(4)]
    outputs = []
    for line, state in cases:
        sample = bytearray(base)
        put(sample, 0x3000, line)
        sample[s['_connection_state']] = state
        sample[s['_current_channel_idx']] = 1
        sample[s['_cur_chan_ptr']:s['_cur_chan_ptr'] + 2] = (s['_channels'] + 32).to_bytes(2, 'little')
        put(sample, s['_channels'], b'Server')
        put(sample, s['_channels'] + 32, b'#room')
        for i in range(10):
            sample[s['_channels'] + 32 * i + 30] = int(i in (0, 1, 3))
        calls = []

        def dispatch(m):
            calls.append(('dispatch', labels[actions.index(word(m.memory, m.sp + 4))],
                          cstring(m.memory, word(m.memory, m.sp + 2))))
            return 4

        def send(m):
            calls.append(('send', *(cstring(m.memory, word(m.memory, m.sp + offset)) for offset in (2, 4))))
            return 4

        hooks = {s['_user_cmd_dispatch']: dispatch, s['_send_private']: send}
        for name in ('_switch_or_notify', '_main_puts', '_main_print', '_main_putc',
                     '_main_newline', '_ui_err', '_set_attr_err'):
            def hook(m, name=name):
                calls.append((name, m.hl & 255) if name in ('_main_putc', '_switch_or_notify') else (name,))
                return 0
            hooks[s[name]] = hook
        m, _ = run(sample, s['_parse_user_input'], 0x3000, hooks=hooks)
        outputs.append((calls, bytes(m.memory[0x3000:0x3000 + len(line) + 1])))
    return outputs


def substrings(s, base):
    cases = [(b'', None), (b'abc', None), (b'', b''), (b'abc', b''),
             (b'ababa', b'aba'), (b'aaaab', b'aaab'), (b'abc', b'abcd'),
             (b'[^]\\', b'{~}|'), (b'hello ME!', b'me'), (b'ab\0cd', b'cd')]
    for value in range(1, 256):
        byte = bytes([value])
        for hay in (byte, b'00' + byte + b'11', b'x' * 63 + byte):
            cases.append((hay, fold(byte)))
    cases += [(b'prefix ' * 30 + b'NEEDLE end', b'needle'),
              (b'chat text without mention ' * 15, b'mynick'),
              (b'a' * 255, b'aaaaab'), (b'a' * 255, b'A')]
    outputs, timings = [], []
    for hay, needle in cases:
        sample = bytearray(base)
        put(sample, 0x3000, hay)
        if needle is not None:
            put(sample, 0x3400, needle)
        m, ticks = run(sample, s['_st_stristr'], args=(0x3000, 0x3400 if needle is not None else 0))
        index = 0 if needle is None else fold(hay.split(b'\0', 1)[0]).find(fold(needle))
        expected = 0 if index < 0 else 0x3000 + index
        assert m.hl == expected, (hay, needle, hex(m.hl), hex(expected))
        assert bytes(m.memory[:0xFD58]) == sample[:0xFD58], 'substring stray write'
        outputs.append(m.hl)
        timings.append(ticks)
    return outputs, timings[-4:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    results = []
    names = None
    for folder in (args.baseline, args.candidate):
        s, base = load(folder)
        if names is None:
            rows, _ = command_table(s, base)
            names = [p + n for p, first, second in rows for n in (first, second) if n]
        result = commands(s, base, names), substrings(s, base)
        results.append(result)
        print(f'{folder}: {len(result[0])} parser and {len(result[1][0])} substring cases PASS')
    (base_calls, (base_hits, base_ticks)), (cand_calls, (cand_hits, cand_ticks)) = results
    assert base_calls == cand_calls, 'command routing/input mutation changed'
    assert base_hits == cand_hits, 'substring result changed'
    print('Substring T-states (late match, absent, repeated prefix, immediate match):')
    print(base_ticks, '->', cand_ticks)
    print('Paired search checks PASS; SP/IX/IY preserved')


if __name__ == '__main__':
    main()
