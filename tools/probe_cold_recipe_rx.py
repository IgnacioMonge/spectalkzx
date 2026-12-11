
"""Exercise a kind-2 recipe before the target overlay entry, with pending RX.
The selected existing entry is only a loader witness: no command body executes.
"""
import argparse,json
from pathlib import Path
from test_audit_fixes_cpu import load,string
from test_classic_bank_cache_cpu import Spectrum, fresh_banks, OVL_HANDLE, DAT_HANDLE

def probe(folder):
    symbols, image=load(folder)
    atlas=(folder/'SPECTALK.OVL').read_bytes()
    results=[]
    for queued in (b'',b'PING :queued\r\n'):
        for partial in (b'',b':peer!u@host PRIVMSG #room :frag',b'x'*510, b'x'*511):
            machine=Spectrum(image,fresh_banks(),'48K',symbols,atlas)
            m=machine.m
            m.set_input_callback(lambda port: 0 if port==0xFD3B else 255)
            def word(name,value):
                a=symbols[name]; m.memory[a:a+2]=value.to_bytes(2,'little')
            m.memory[symbols['_ovl_keep']]=OVL_HANDLE
            m.memory[symbols['_dat_keep']]=DAT_HANDLE
            m.memory[symbols['_connection_state']]=3
            m.memory[symbols['_ring_buffer']:symbols['_ring_buffer']+len(queued)]=queued
            word('_rb_head',len(queued))
            word('_rb_tail',0)
            a=symbols['_rx_line']
            m.memory[a:a+len(partial)]=partial
            word('_rx_pos',len(partial))
            args=symbols['_line_buffer']
            string(m.memory,args,'peer')
            # user_cmd_dispatch(args, CMD_RECIPE(2,6,2)), callee cleanup.
            m.sp=0xFF50
            m.memory[m.sp:m.sp+6]=b'\x00\x10'+args.to_bytes(2,'little')+b'\x26\x02'
            m.pc=symbols['_user_cmd_dispatch']
            m.ix,m.iy=0x1234,0x5678
            stop=machine.run((symbols['ovl_enter'],0x1000))
            assert stop==symbols['ovl_enter']
            tail=machine.word(symbols['_rb_tail'])
            overflow=m.memory[symbols['_rx_overflow']]
            partial_kept=bytes(m.memory[a:a+len(partial)])==partial
            assert tail==len(queued)
            assert overflow==bool(queued or partial)
            assert partial_kept==(not partial)
            assert bytes(m.memory[a:a+5])==b'peer\0'
            assert not machine.violations
            results.append(dict(queued_bytes=len(queued),partial_bytes=len(partial),
                                queued_discarded=bool(queued),partial_preserved=partial_kept,
                                rx_overflow=overflow,esxdos_calls=machine.esx_calls))
    return results

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    args=parser.parse_args()
    print(json.dumps(probe(args.folder),indent=2))
