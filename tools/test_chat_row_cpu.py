
"""Compare linked Classic chat pixels/state and timing with a baseline.

Run the real parser/handler/deferred renderer; only physical UART availability
and keyboard input are modelled. --extended adds four-theme boundary cases.
"""
import argparse, hashlib, itertools, json
from pathlib import Path
from profile_chat_cpu import Profile, BUDGET, calibrate
from test_theme_cpu import LEGACY, ALTO
from test_autologin_cpu import target_kind

class NextDMA:
    """Model only the incrementing memory blocks emitted by scroll_main_zone."""
    def __init__(self, profile):
        self.profile, self.pending = profile, []
        self.configured = False

    def output(self, port, value):
        if port != 0x006B:
            return self.profile.output(port, value)
        self.pending.append(value)
        if self.pending[0] in (0x83, 0xC3):
            config = [self.pending[0], 0x54, 2, 0x50, 2, 0x82]
            assert self.pending == config[:len(self.pending)], self.pending
            if len(self.pending) == len(config):
                self.pending.clear()
                self.configured = True
        else:
            assert self.configured and self.pending[0] == 0x7D
            if len(self.pending) == 10:
                packet = self.pending
                assert packet[5] == 0xAD and packet[8:] == [0xCF, 0x87], packet
                src, length, dst = (packet[i] | packet[i+1] << 8 for i in (1, 3, 6))
                assert length and src + length <= 0x10000 and dst + length <= 0x10000
                memory = self.profile.m
                memory[dst:dst+length] = bytes(memory[src:src+length])
                self.pending.clear()

def finish(p):
    if p.render_only:
        # Parse the queued fixture directly; no target UART/ROM is executed.
        length = p.word(p.s['_rb_head'])
        wire = bytes(p.m[p.s['_ring_buffer']:p.s['_ring_buffer'] + length]).rstrip(b'\r\n')
        address = p.s['_rx_line']
        p.m[address:address + len(wire) + 1] = wire + b'\0'
        p.word(p.s['_rx_last_len'], len(wire))
        p.word(p.s['_rb_tail'], length)
        p.cpu.hl = address
        p.call('_parse_irc_message')
    else:
        p.call('_process_irc_data')
    steps=0
    while p.m[p.s['_deferred_wrap_active']]:
        p.call('_deferred_wrap_step')
        p.call('_net_pump_rx')
        steps+=1
        assert steps<16
    assert p.word(p.s['_rb_head'])==p.word(p.s['_rb_tail'])
    assert not p.word(p.s['_rx_pos']) and not p.m[p.s['_rx_overflow']]
    assert bytes(p.m[p.s['_line_buffer']:p.s['_line_buffer']+128])==p.typed
    return dict(tstates=BUDGET-p.cpu.ticks_to_stop,deferred_steps=steps,
                phases=dict(p.stats),screen_sha256=hashlib.sha256(p.m[0x4000:0x5B00]).hexdigest())

def compare(base, candidate):
    cases=[]
    for nick, length, scroll, ts in itertools.product(('peer','marta'),(24,180),(False,True),('off','always','same','changed')):
        pair=[]
        for folder in (base,candidate):
            instrumented=Profile(folder,nick,length,scroll,ts,True)
            plain=Profile(folder,nick,length,scroll,ts,False)
            result,control=finish(instrumented),finish(plain)
            assert result['tstates']==control['tstates']
            assert bytes(instrumented.m)==bytes(plain.m)
            pair.append((instrumented,result))
        before,after=pair
        assert before[1]['screen_sha256']==after[1]['screen_sha256'],('screen',nick,length,scroll,ts)
        for name in ('_main_line','_main_col','_current_attr','_wrap_indent','_deferred_wrap_active','_last_ts_hour','_last_ts_minute'):
            assert before[0].m[before[0].s[name]]==after[0].m[after[0].s[name]],(name,nick,length,scroll,ts)
        cases.append(dict(nick=nick,body_bytes=length,scroll=scroll,timestamp=ts,
                          baseline=before[1],candidate=after[1],
                          saved_tstates=before[1]['tstates']-after[1]['tstates']))
    return cases

def extended(base, candidate, render_only=False):
    cases=0
    bodies=[b'x', b'x'*24, b'x'*45, b'x'*46, b'x'*47, b'x'*48,
            b'x'*49, b'x'*50, b'x'*55, b'x'*56, b'x'*57, b'x'*58,
            b'x'*59, b'x'*60, b'x'*61, b'x'*62, b'x'*63, b'x'*64,
            b'caf\xc3\xa9', b'\x02\x0f\x16\x1f', b'\x0304,12short', b'short\x02text',
            b'x'*180, b'abc\tx yz', b'abc\x80 xyz', b'\x02bold\x02 text',
            b'words with ordinary spacing '*6]
    for theme, nick, ts, colour, scroll in itertools.product(range(1,5),('p','peer','marta'),('off','always','same','changed'),(0,1),(False,True)):
        # All lengths at start; six representative lengths at bottom.
        for body in (bodies[:3]+bodies[-3:] if scroll else bodies):
            pair=[]
            for folder in (base,candidate):
                p=Profile(folder,nick,24,scroll,ts,False,render_only=render_only)
                dma = NextDMA(p) if render_only and target_kind(p.s) == 'next' else None
                if dma:
                    p.cpu.set_output_callback(dma.output)
                attrs=(*LEGACY,ALTO)[theme-1][:20]
                p.m[p.s['_theme_attrs']:p.s['_theme_attrs']+20]=attrs
                p.m[p.s['_current_theme']]=theme
                p.m[p.s['_nick_color_mode']]=colour
                wire=b':'+nick.encode()+b'!u@host PRIVMSG #room :'+body+b'\r\n'
                a=p.s['_ring_buffer'];p.m[a:a+len(wire)]=wire
                p.word(p.s['_rb_head'],len(wire))
                finish(p)
                assert dma is None or not dma.pending, 'incomplete DMA command'
                state=bytes(p.m[p.s[name]] for name in
                            ('_main_line','_main_col','_current_attr','_wrap_indent','_deferred_wrap_active','_last_ts_hour','_last_ts_minute'))
                pair.append((bytes(p.m[0x4000:0x5B00]),state))
            assert pair[0]==pair[1],('extended',theme,nick,ts,colour,scroll,body)
            cases+=1
    return cases

def bursts(base, candidate):
    """Real Classic parser, renderer and UART send; arrivals are prequeued."""
    count=0
    for bottom, tail, theme in itertools.product((False,True),(0,1900),(1,4)):
        wires=[b':'+(b'peer' if n%2 else b'marta')+b'!u@host PRIVMSG #room :'+
               (f'message {n:02d} '.encode()+b'x'*(180 if n==6 else 24))+b'\r\n'
               for n in range(16)]
        wires.insert(8,b'PING :burst-token\r\n')
        wire=b''.join(wires)
        assert len(wire)<2048
        pair=[]
        for folder in (base,candidate):
            p=Profile(folder,'peer',24,bottom,'always',True)
            p.m[p.s['_current_theme']]=theme
            p.m[p.s['_theme_attrs']:p.s['_theme_attrs']+20]=(*LEGACY,ALTO)[theme-1][:20]
            tx=[]
            def output(port,value):
                if port==0xFD3B and p.selector==0xC6:
                    tx.append(value)
                else:
                    p.output(port,value)
            p.cpu.set_output_callback(output)
            for offset,byte in enumerate(wire):
                p.m[p.s['_ring_buffer']+((tail+offset)&2047)]=byte
            p.word(p.s['_rb_tail'],tail)
            p.word(p.s['_rb_head'],(tail+len(wire))&2047)
            for iteration in range(100):
                if p.m[p.s['_deferred_wrap_active']]:
                    p.call('_deferred_wrap_step')
                    p.call('_net_pump_rx')
                else:
                    p.call('_process_irc_data')
                if p.word(p.s['_rb_tail'])==p.word(p.s['_rb_head']) and not p.m[p.s['_deferred_wrap_active']]:
                    break
            else:
                raise AssertionError('burst did not drain')
            assert not p.word(p.s['_rx_pos']) and not p.m[p.s['_rx_overflow']]
            assert p.stats['_h_privmsg_notice']['calls']==16
            assert bytes(tx)==b'PONG irc.test :burst-token\r\n',bytes(tx)
            assert bytes(p.m[p.s['_line_buffer']:p.s['_line_buffer']+128])==p.typed
            pair.append((bytes(p.m[0x4000:0x5B00]),p.stats['_main_newline']['calls']))
        assert pair[0]==pair[1],('burst',bottom,tail,theme)
        count+=1
    return count

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline',type=Path)
    parser.add_argument('candidate',type=Path)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--extended',action='store_true')
    parser.add_argument('--render-only',action='store_true',help='Compare parser/renderer on any target; transport polling stubbed and Next DMA modelled')
    args=parser.parse_args()
    calibrate()
    if args.render_only:
        count=extended(args.baseline,args.candidate,render_only=True)
        args.output.write_text(json.dumps(dict(render_only=True,passed=count),indent=2)+'\n')
        print('Parser/render comparisons; transport polling stubbed, Next DMA modelled:',count)
    else:
        result=compare(args.baseline,args.candidate)
        args.output.write_text(json.dumps(result,indent=2)+'\n')
        for item in result:
            print(item['nick'],item['body_bytes'],item['scroll'],item['timestamp'],item['saved_tstates'])
        if args.extended:
            print('Extended pixel/state/input/RX/ABI comparisons:',extended(args.baseline,args.candidate))
            print('Classic bursts with PING/PONG, ring wrap, editor preservation:',bursts(args.baseline,args.candidate))
