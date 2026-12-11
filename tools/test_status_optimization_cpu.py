"""Compare !status pixels, calls and ABI in two linked Classic artifact sets."""
import argparse
from pathlib import Path

from test_audit_fixes_cpu import load, string
from test_autologin_cpu import overlay_entry
from test_theme_cpu import ALTO, LEGACY, fixture, linked_machine, linked_run


def render(folder, symbols, image, record, theme, case):
    state, latency, uptime, active, queries, empty = case
    memory = fixture(image, symbols, record, theme)
    dat = (folder / 'SPECTALK.DAT').read_bytes()
    font = symbols['font_lut']
    memory[font:symbols['_bpe_dict_end']] = dat[:symbols['_bpe_dict_end'] - font]
    memory[symbols['_overlay_mode']] = 4
    memory[symbols['_connection_state']] = state
    memory[symbols['_ping_latency']] = latency
    memory[symbols['_uptime_minutes']:symbols['_uptime_minutes'] + 2] = uptime.to_bytes(2, 'little')
    for bit, name, value in ((1, '_irc_nick', 'StatusNick'),
                              (2, '_irc_server', 'irc.status.test'),
                              (4, '_network_name', 'StatusNet11')):
        string(memory, symbols[name], '' if empty & bit else value)
    base = symbols['_channels']
    memory[base:base + 320] = bytes(320)
    for index in range(10):
        string(memory, base + index * 32, ('Peer' if queries & (1 << index) else '#room') + str(index))
        memory[base + index * 32 + 30] = ((active >> index) & 1) | (((queries >> index) & 1) << 1)
    stops = {symbols[name]: name for name in ('_print_str64', '_overlay_header', '_notif_center', '_overlay_rx_release')}
    machine = linked_machine(memory, overlay_entry(memory, folder, symbols, 3, 0), stops)
    calls = []

    def word(address):
        return int.from_bytes(machine.memory[address:address + 2], 'little')

    def text(address):
        data = bytes(machine.memory[address:])
        return data[:data.index(0)]

    def observe(machine, name, sp):
        if name == '_print_str64':
            calls.append((name, machine.memory[sp + 2], machine.memory[sp + 3], text(word(sp + 4)), machine.memory[sp + 6]))
        elif name == '_overlay_header':
            calls.append((name, text(machine.hl)))
        elif name == '_notif_center':
            calls.append((name, text(word(sp + 2)), machine.memory[sp + 4]))
        else:
            calls.append((name,))
            machine.pc, machine.sp = word(sp), sp + 2  # the stub returns by hand
            return True

    linked_run(machine, stops, observe, ticks=30_000_000)
    assert sum(call[0] == '_overlay_rx_release' for call in calls) == 1
    return bytes(machine.memory[0x4000:0x5B00]), calls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    loaded = [(folder, *load(folder)) for folder in (args.baseline, args.candidate)]
    cases = [(state, latency, 1234, 1023, 0x2AA, state + latency)
             for state in range(4) for latency in range(3)]
    cases += [(state, 255, 65535, 1023, 0x155, 7) for state in (4, 255)]
    cases += [(3, 0, uptime, 0, 0, 0)
              for uptime in (0, 1, 9, 59, 60, 61, 599, 600, 3599, 3600, 65520, 65535)]
    cases += [(3, 2, 60, active, active, 0)
              for active in (0, 1023, 0x155, 0x2AA, *(1 << index for index in range(10)))]
    for theme, record in enumerate((*LEGACY, ALTO), 1):
        for case in cases:
            before, after = [render(*item, record, theme, case) for item in loaded]
            assert before == after, ('status pixels/calls differ', theme, case)
    print(f'!status: {len(cases) * 4} paired pixel/call cases; four themes, values, uptime, columns/query colours and ABI PASS')


if __name__ == '__main__':
    main()
