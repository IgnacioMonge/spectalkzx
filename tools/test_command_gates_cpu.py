"""Compare linked baseline/candidate command guards, errors and body admission."""
from pathlib import Path
import argparse
import itertools
import re
import z80
from test_audit_fixes_cpu import load
from test_ui_protocol_validation import expand_bpe


def metadata(folder, symbols, dat):
    import cmd_table
    import test_cmd_lookup_cpu as lookup
    import test_msg_catalog_cpu as catalog
    root = folder.parent
    source = (root/'src/user_cmds.c').read_text(encoding='utf-8')
    gates = []
    for item in cmd_table._array(source, 'USER_COMMANDS'):
        match = re.fullmatch(r'CMD_GATED\(\w+,\s*(0x[0-9A-Fa-f]+)\)', item)
        gates.append(int(match[1],16) if match else 0)
    resident = catalog.load_tap(folder/'SpecTalkZX.tap')
    image = bytearray(65536)
    origin = symbols['__crt_org_code']
    image[origin:origin+len(resident)] = resident
    _, table = lookup.expected_table(folder, symbols)
    count = 0
    for (prefix, words, expected), gate in zip(table, gates):
        for name in words:
            for typed in (name, name.upper()):
                got, machine = lookup.lookup(image, symbols, dat, typed, int(prefix == '!'), dict(banked=True))
                assert got == expected and machine.m.de == gate, ('packet', prefix, typed, got, machine.m.de, expected, gate)
                count += 1
    for system in (0,1):
        for name in lookup.MISSES:
            got, machine = lookup.lookup(image, symbols, dat, name, system, dict(banked=True))
            assert got == 0 and machine.m.de == 0, ('missing packet', system, name, got, machine.m.de)
    print(f'PASS G1 metadata: {count} name/alias spellings return exact DE:HL gate/action; missing lookup returns full zero')


COMMANDS = ('join', 'part', 'msg', 'query', 'quit', 'me', 'raw', 'whois',
            'who', 'list', 'names', 'topic', 'mode', 'search', 'kick')
ARGUMENTS = (None, '', '   ', 'value second', '#room ', '+o nick')
CONTEXTS = ((0, 1, 'Server'), (1, 0, '#old'), (1, 1, '#room'), (1, 3, 'peer'))


def run_case(symbols, image, dat, command, args, state, context, direct=False):
    sample = bytearray(image)
    index, flags, name = context
    channel = symbols['_channels'] + index * 32
    sample[symbols['_channels']:symbols['_channels']+320] = bytes(320)
    sample[channel:channel+len(name)+1] = name.encode() + b'\0'
    sample[channel+30] = flags
    sample[symbols['_current_channel_idx']] = index
    sample[symbols['_cur_chan_ptr']:symbols['_cur_chan_ptr']+2] = channel.to_bytes(2, 'little')
    sample[symbols['_connection_state']] = state
    sample[symbols['_overlay_mode']] = 0
    line = '/' + command + ('' if args is None else ' ' + args)
    typed = (args or '') if direct else line
    encoded = typed.encode() + b'\0'
    sample[0x5100:0x5100+len(encoded)] = encoded
    target = symbols['_cmd_part'] if direct else symbols['_parse_user_input']
    sample[0x1000:0x1004] = b'\xcd' + target.to_bytes(2, 'little') + b'\0'
    machine = z80.Z80Machine()
    machine.set_memory_block(0, sample)
    machine.pc, machine.sp, machine.ix, machine.iy = 0x1000, 0xFF58, 0x1234, 0x5678
    machine.hl = 0x5100
    machine.iff1 = machine.iff2 = 0
    bodies = ('_split_at_space', '_confirm_disconnect', '_net_send_string', '_net_send_line',
              '_net_privmsg', '_net_send_byte', '_net_send_crlf', '_sys_puts_print',
              '_st_copy_n', '_st_copy_n_reg', '_irc_send_cmd1', '_irc_send_cmd2',
              '_set_attr_sys', '_notif_cancel_current', '_notify2', '_remove_channel', '_add_query')
    names = ('_check_status', '_ensure_args', '_ui_err', '_ui_usage', '_main_print', '_main_puts',
             '_main_putc', '_main_newline', '_cmd_' + command, *bodies)
    stops = {symbols[name]: name for name in names if name in symbols}
    for address in (*stops, 0x1003):
        machine.set_breakpoint(address)
    trace, entered, reached_body, returned = [], False, False, False

    def word(at):
        return int.from_bytes(bytes(machine.memory[at:at+2]), 'little')

    def raw(at):
        result = bytearray()
        if not at:
            return b''
        for offset in range(256):
            value = machine.memory[(at + offset) & 0xFFFF]
            if not value:
                return bytes(result)
            result.append(value)
        raise AssertionError(('unterminated text', hex(at)))

    def text(at):
        data = raw(at)
        return expand_bpe(data, dat[409:557]).decode('latin1')

    def ret():
        machine.pc = word(machine.sp)
        machine.sp += 2

    for _ in range(2000):
        machine.ticks_to_stop = 5_000_000
        event = machine.run()
        assert not event & machine._TICKS_LIMIT_HIT, ('tick limit', command, args, state, context, hex(machine.pc))
        if not event & machine._BREAKPOINT_HIT:
            continue
        if machine.pc == 0x1003:
            returned = True
            break
        name_ = stops[machine.pc]
        if name_ == '_cmd_' + command:
            entered = True
            # A gated tail call must leave a code return address, never its saved args/action.
            caller = word(machine.sp)
            assert caller == 0x1003 or symbols['__crt_org_code'] <= caller < symbols['__data_compiler_tail'], ('handler stack', hex(caller))
            machine.step_over_breakpoint()
        elif name_ == '_check_status':
            trace.append(('state', machine.l))
            machine.step_over_breakpoint()
        elif name_ == '_ensure_args':
            trace.append(('args', raw(word(machine.sp+2)).decode('latin1'), text(word(machine.sp+4))))
            machine.step_over_breakpoint()
        elif name_ in ('_ui_err', '_ui_usage', '_main_print', '_main_puts'):
            trace.append((name_, text(machine.hl)))
            ret()
        elif name_ == '_main_putc':
            trace.append((name_, machine.l))
            ret()
        elif name_ == '_main_newline':
            trace.append((name_,))
            ret()
        elif name_ in bodies:
            assert entered, ('body reached before handler', name_, command)
            trace.append(('body',))
            reached_body = True
            break
        else:
            raise AssertionError(name_)
    else:
        raise AssertionError(('did not finish', command, args, state, context))
    if returned:
        assert (machine.sp, machine.ix, machine.iy, machine.iff1, machine.iff2) == (0xFF58, 0x1234, 0x5678, 0, 0), ('ABI', command, args, state, context)
    assert returned or reached_body
    return trace, bytes(machine.memory[0x5100:0x5100+128]), reached_body


def font_packet(symbols, image, argument):
    sample = bytearray(image)
    encoded = argument.encode() + b'\0'
    sample[0x5100:0x5100+len(encoded)] = encoded
    slot = symbols['_overlay_slot']
    sample[slot:slot+64] = bytes([0xA5])*64
    sample[symbols['_font_alt']] = 0
    sample[0x1000:0x1004] = b'\xcd'+symbols['_cmd_font'].to_bytes(2,'little')+b'\0'
    machine = z80.Z80Machine()
    machine.set_memory_block(0,sample)
    machine.pc, machine.sp, machine.ix, machine.iy = 0x1000,0xFF58,0x1234,0x5678
    machine.hl, machine.iff1, machine.iff2 = 0x5100,0,0
    stops = {symbols[name]: name for name in ('_overlay_exec','_net_pump_rx','_channel_context_drain_wrap')}
    for address in (*stops,0x1003):
        machine.set_breakpoint(address)
    routes = []
    for _ in range(100):
        machine.ticks_to_stop = 1_000_000
        event=machine.run()
        assert not event & machine._TICKS_LIMIT_HIT,('font packet timeout',argument,hex(machine.pc))
        if not event & machine._BREAKPOINT_HIT:
            continue
        if machine.pc == 0x1003:
            break
        name=stops[machine.pc]
        word=lambda at:int.from_bytes(bytes(machine.memory[at:at+2]),'little')
        if name == '_overlay_exec':
            routes.append(word(machine.sp+2))
        return_to=word(machine.sp)
        machine.sp += 4 if name == '_overlay_exec' else 2
        machine.pc=return_to
    else:
        raise AssertionError('font packet did not return')
    expected_route = 0x0102 if "_spxn_overlay_page" in symbols else 0x0309
    assert routes == [expected_route],routes
    assert (machine.sp,machine.ix,machine.iy)==(0xFF58,0x1234,0x5678),'font ABI'
    expected=bytes((10,))+argument.encode()[:15]+b'\0'
    assert bytes(machine.memory[slot:slot+len(expected)]) == expected
    return bytes(machine.memory[slot:slot+64])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    fixtures = [(*load(folder), (folder/'SPECTALK.DAT').read_bytes()) for folder in (args.baseline, args.candidate)]
    metadata(args.candidate, fixtures[1][0], fixtures[1][2])
    cases = list(itertools.product(COMMANDS, ARGUMENTS, range(4), CONTEXTS))
    for case in cases:
        result = [run_case(*fixture, *case) for fixture in fixtures]
        assert result[0] == result[1], ('guard/argument/error/body mismatch', case, result)
    direct_cases = list(itertools.product(ARGUMENTS, range(4), CONTEXTS))
    for arguments, state, context in direct_cases:
        result = [run_case(*fixture, 'part', arguments, state, context, direct=True) for fixture in fixtures]
        assert result[0] == result[1], ('direct PART mismatch', arguments, state, context, result)
    for argument in ('','ikkle','alternate','X'*40):
        result=[font_packet(fixture[0],fixture[1],argument) for fixture in fixtures]
        assert result[0] == result[1],('direct font recipe',argument)
    print(f'PASS G1: {len(cases)} linked command cases + {len(direct_cases)} direct PART cases; actual check_status/ensure_args, exact order/usage/errors/input mutation/body admission; failure-return SP/IX/IY/IFF; HW PENDING')
    print('PASS G1 internal !font recipe: zero gate, selector10, copy16 boundaries, exact routing and SP/IX/IY')


if __name__ == '__main__':
    main()
