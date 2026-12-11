"""Direct linked C/ASM differential checks for the resident leaf batch.

HOSTPYTHON tools/test_c_to_asm_leaves_cpu.py FOLDER --record golden.json
HOSTPYTHON tools/test_c_to_asm_leaves_cpu.py FOLDER --compare golden.json
Uses the installed z80 module; only outbound ISON and numeric handlers are stubbed.
"""
import argparse
import itertools
import json
from pathlib import Path
import z80
from gen_overlay_defs import parse_map
from test_audit_fixes_cpu import load
from test_autologin_cpu import overlay_entry


def word(m, p):
    return int.from_bytes(m[p:p+2], "little")


def put(m, p, value):
    m[p:p+len(value)+1] = value + b"\0"


def hooked_run(memory, entry, hl=0, hooks=None, stack=b"", sp_end=0xFF58, ticks=2000000):
    """Run entry to its return address 0 under z80; each hook replaces its callee and
    returns the argument bytes it consumed. stack holds caller-pushed arguments."""
    m = z80.Z80Machine()
    m.set_memory_block(0, memory)
    m.pc, m.sp, m.hl, m.ix, m.iy = entry, 0xFF56 - len(stack), hl, 0x1234, 0x5678
    m.memory[m.sp:m.sp + 2 + len(stack)] = b"\0\0" + stack
    hooks = hooks or {}
    for stop in (0, *hooks):
        m.set_breakpoint(stop)
    m.ticks_to_stop = ticks
    while m.pc:
        event = m.run()
        assert not event & m._TICKS_LIMIT_HIT, ("timeout", hex(m.pc))
        if m.pc in hooks:
            consumed = hooks[m.pc](m) or 0
            m.pc, m.sp = word(m.memory, m.sp), m.sp + 2 + consumed
    assert (m.sp, m.ix, m.iy) == (sp_end, 0x1234, 0x5678), "SP/IX/IY"
    return m


def run_memory(*args, **kwargs):
    """Copy hooked_run memory while its machine is alive; .memory is a view into it."""
    m = hooked_run(*args, **kwargs)
    return bytearray(m.memory)


def run(memory, address, hl=0, hooks=None):
    m = hooked_run(memory, address, hl, hooks)
    return bytearray(m.memory), m.hl & 255


def unchanged(actual, expected):
    assert actual[:0xFD58] == expected[:0xFD58], "unexpected memory write below stack"
    assert actual[0xFF58:] == expected[0xFF58:], "unexpected memory write above stack"


def auth(s, base):
    cases = {b"", b"identify", b"auth", b"login", b"x AUTH pass", b" AUTH pass"}
    for verb in (b"IDENTIFY", b"AUTH", b"LOGIN"):
        for mask in range(1 << len(verb)):
            cases.add(bytes(c + (32 if mask >> i & 1 else 0) for i,c in enumerate(verb)) + b" secret")
        token = verb + b" "
        for i in range(len(token)):
            cases.add(token[:i])
            for value in range(256):
                cases.add(token[:i] + bytes([value]) + token[i+1:] + b"secret")
        cases.update((token, token+b"\0ignored", token+b"x"*255))
    outputs=[]
    for name in sorted(cases):
        memory=bytearray(base); put(memory,0x3000,name)
        result,value=run(memory,s['_auth_verb'],0x3000)
        text=name.split(b"\0",1)[0].lower()
        assert value == int(text.startswith((b"identify ",b"auth ",b"login "))), name
        unchanged(result,memory); outputs.append(value)
    return outputs


def activity(s,base):
    outputs=[]
    masks=(0,1023,341,682,*(1<<i for i in range(10)))
    for count,current,mask in itertools.product(range(11),range(11),masks):
        memory=bytearray(base)
        flags=[5 if mask>>i&1 else (1 if i%2 else 4) for i in range(10)]
        for i,flag in enumerate(flags): memory[s['_channels']+32*i+30]=flag
        memory[s['_channel_count']]=count; memory[s['_current_channel_idx']]=current
        memory[s['_other_channel_activity']]=0xA5
        expected=bytearray(memory)
        value=int(any(i!=current and f&5==5 for i,f in enumerate(flags[:count])))
        expected[s['_other_channel_activity']]=value
        result,_=run(memory,s['_refresh_other_channel_activity'])
        unchanged(result,expected); outputs.append(value)
    return outputs


def switcher(s,base):
    outputs=[]
    for mask,old_count,selected,current in itertools.product(range(1024),(0,10),(0,4,9),(0,5,9)):
        memory=bytearray(base); p=s['_search_pattern']
        memory[p:p+64]=bytes(range(64))
        for i in range(10): memory[s['_channels']+32*i+30]=1 if mask>>i&1 else 4
        memory[s['_sw_count']]=old_count;memory[s['_sw_sel']]=selected
        memory[s['_current_channel_idx']]=current
        old=selected if old_count else current
        slots=[i for i in range(10) if mask>>i&1]
        expected=bytearray(memory);expected[p:p+len(slots)]=bytes(slots)
        expected[s['_sw_count']]=len(slots)
        expected[s['_sw_sel']]=slots.index(old) if old in slots else 0
        result,_=run(memory,s['_switcher_rebuild_map'])
        unchanged(result,expected)
        outputs.append(bytes([result[s['_sw_count']],result[s['_sw_sel']]]) .hex()+result[p:p+10].hex())
    return outputs


def builder(s,base):
    outputs=[];p=s['_temp_input'];ptr=s['_nb_p']
    for fn,enabled,offset,length in itertools.product(('_nb','_nb_init'),(0,1,255),(0,55,56,57,126,127,128),(0,1,55,56,57,126,127,255)):
        memory=bytearray(base);memory[p:p+128]=b'Z'*128
        memory[s['_notif_enabled']]=enabled;memory[ptr:ptr+2]=(p+offset).to_bytes(2,'little')
        put(memory,0x3000,b'a'*length)
        expected=bytearray(memory);d=p if fn=='_nb_init' else p+offset;src=0x3000
        end=p+(56 if enabled else 127)
        while expected[src] and d<end:
            expected[d]=expected[src];d+=1;src+=1
        expected[ptr:ptr+2]=d.to_bytes(2,'little')
        result,_=run(memory,s[fn],0x3000);unchanged(result,expected)
        outputs.append([d-p,result[p:p+128].hex()])
    return outputs


def fold(value):
    return bytes(c+32 if 65<=c<=94 else c for c in value)


def ignores(s,base,folder):
    outputs=[];p=s['_ignore_list'];names=(b'Alice',b'bOB',b'[Hi]^',b'x'*15,b'last')
    if '_remove_ignore' in s:
        entry = s['_remove_ignore']
    else:
        base = bytearray(base)
        overlay_entry(base, folder, s, 6, 0)
        entry = parse_map(folder / 'SPCTLK7.map')['_remove_ignore']
    for count,nick in itertools.product(range(6),(*names,b'alICE',b'{hi}~',b'',b'absent',b'x'*16)):
        memory=bytearray(base);memory[p:p+80]=bytes(range(80))
        for i,name in enumerate(names):put(memory,p+i*16,name)
        memory[s['_ignore_count']]=count;put(memory,0x3000,nick)
        expected=bytearray(memory);match=next((i for i,n in enumerate(names[:count]) if fold(n)==fold(nick)),None)
        if match is not None:
            for j in range(match,count-1):put(expected,p+16*j,names[j+1][:15])
            expected[s['_ignore_count']]=count-1
        result,value=run(memory,entry,0x3000)
        assert value==int(match is not None);unchanged(result,expected)
        outputs.append([value,result[s['_ignore_count']],result[p:p+80].hex()])
    return outputs


def friends(s,base):
    outputs=[];p=s['_rx_line'];names=(b'A',b'B'*17,b'C^',b'D'*18,b'Elena')
    for mask,state,sent in itertools.product(range(32),range(4),(0,1)):
        memory=bytearray(base);memory[p:p+512]=b'Z'*512
        for i,name in enumerate(names):
            address=s['_friend_nicks']+18*i
            memory[address:address+18]=(name if mask>>i&1 else b'').ljust(18,b'\0')
        memory[s['_connection_state']]=state;memory[s['_friends_ison_sent']]=sent
        expected=bytearray(memory);calls=[]
        sends=not sent and state>=2
        if sends:
            payload=b' '.join(name[:17] for i,name in enumerate(names) if mask>>i&1)
            put(expected,p,payload)
            if payload: expected[s['_friends_ison_sent']]=1
        def record(m,args):
            calls.append([bytes(m.memory[a:]).split(b'\0',1)[0].hex() for a in args])
            assert m.memory[s['_friends_ison_sent']]==1
        def send(m):
            record(m,[word(m.memory,m.sp+offset) for offset in (2,4)])
            return 4
        def send_regs(m):  # ASM entry: DE = cmd, BC = p1, no stacked arguments
            record(m,[m.de,m.bc])
            return 0
        hooks={s['_irc_send_cmd1']:send}
        if 'irc_send_cmd1_de_bc' in s:hooks[s['irc_send_cmd1_de_bc']]=send_regs
        result,_=run(memory,s['_irc_check_friends_online'],hooks=hooks)
        expected_calls=[[b'ISON'.hex(),payload.hex()]] if sends and mask else []
        assert calls==expected_calls,(mask,state,sent,calls)
        unchanged(result,expected);outputs.append([calls,result[p:p+512].hex(),result[s['_friends_ison_sent']]])
    return outputs


def numerics(s,base):
    table={};p=s['_CMD_TABLE']
    while word(base,p):
        table[word(base,p)]=word(base,p+2);p+=4
    outputs=[]
    for number,names,mode in itertools.product(range(1000),(0,1),(0,3)):
        memory=bytearray(base);put(memory,0x3000,f':server {number:03d}'.encode())
        memory[s['_show_names_list']]=names;memory[s['_overlay_mode']]=mode
        calls=[]
        def handler(m):
            calls.append([m.pc,m.memory[s['_overlay_mode']]])
            return 0
        hooks={address:handler for address in (*table.values(),s['_h_numeric_default'])}
        result,_=run(memory,s['_parse_irc_message'],0x3000,hooks)
        expected=[]
        if number in table:
            active_mode=8 if names and not mode and number not in (353,366) else mode
            expected=[[table[number],active_mode]]
        elif not names:expected=[[s['_h_numeric_default'],mode]]
        assert calls==expected,(number,names,mode,calls,expected)
        assert word(result,s['_last_cmd_id'])==number and result[s['_overlay_mode']]==mode
        outputs.append([len(calls),calls[0][1] if calls else 0])
    return outputs


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('folder',type=Path)
    parser.add_argument('--record',type=Path);parser.add_argument('--compare',type=Path)
    args=parser.parse_args();s,m=load(args.folder)
    results={}
    for check in (auth,activity,switcher,builder,ignores,friends,numerics):
        results[check.__name__]=check(s,m,args.folder) if check is ignores else check(s,m)
        print(f'{check.__name__}: {len(results[check.__name__])} direct linked cases PASS',flush=True)
    if args.compare:assert results==json.loads(args.compare.read_text()),'C baseline differs'
    if args.record:args.record.write_text(json.dumps(results,separators=(',',':')))
    print('Resident leaf batch PASS; SP/IX/IY checked on every call',flush=True)


if __name__=='__main__':main()
