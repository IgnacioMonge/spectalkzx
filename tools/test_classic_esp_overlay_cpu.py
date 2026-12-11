"""Paired linked Classic ESP init and private AT parser checks; simulated UART/clock/UI."""
import sys,re
from pathlib import Path
from collections import deque
import z80
from test_audit_fixes_cpu import load
from test_release_audit_cpu import ret,cstring

class Probe:
    def __init__(self,folder,case="wifi",overlaid=False):
        self.s,image=load(folder)
        self.cpu=z80.Z80Machine();self.cpu.memory[:]=image;self.m=self.cpu.memory
        self.case=case;self.overlaid=overlaid;self.rx=deque();self.tx=bytearray();self.commands=[];self.line=bytearray()
        self.reg=0;self.reads=0;self.polls=0;self.frames=0;self.cts=case!="cts-off";self.hooks={}
        self.cpu.set_input_callback(self.read);self.cpu.set_output_callback(self.write)
        self.cpu.mark_addr(0x5c78,self.cpu.READ_MARK);self.cpu.set_read_callback(self.memory_read)
        self.cpu.set_breakpoint(0x1000)
        self.hook("_frame_wait",self.frame);self.hook("_in_inkey",lambda m:ret(m,hl=3 if self.case.startswith("break") else 0))
        if overlaid:
            if (folder/'SPCTLK8.OVL').exists():
                self.payload=(folder/'SPCTLK8.OVL').read_bytes()
            else:
                atlas=(folder/'SPECTALK.OVL').read_bytes();off=int.from_bytes(atlas[8+7*4:10+7*4],'little');size=int.from_bytes(atlas[10+7*4:12+7*4],'little')
                self.payload=atlas[off:off+size];assert len(self.payload)==size
            ovls={m[1]:int(m[2],16) for m in re.finditer(r'^(\w+)\s*= \$([0-9A-Fa-f]+)',(folder/'SPCTLK8.map').read_text(),re.M)}
            assert ovls['__bss_compiler_size']==1
            self.writable={ovls['_esp_line_ready']}
            if 'esp_before' in ovls:self.writable.update((ovls['esp_before'],ovls['esp_before']+1))
            self.hook("_overlay_exec",self.overlay)
        self.immutable=None;self.next_byte=0
    def hook(self,name,fn):
        if name in self.s:self.hooks[self.s[name]]=fn;self.cpu.set_breakpoint(self.s[name])
    def memory_read(self,at):
        if at==0x5c78:
            if self.cpu.iff1:assert self.cpu.iy==0x5c3a, "ROM IY must precede EI"
            self.polls+=1
            if self.polls%96==0:self.m[at]=(self.m[at]+1)&255;self.frames+=1
        return self.m[at]
    def frame(self,m):
        self.m[0x5c78]=(self.m[0x5c78]+1)&255;self.frames+=1;ret(m)
    def overlay(self,m):
        arg=bytes(m.memory[m.sp+2:m.sp+4]);assert arg==bytes((7,6)),arg
        m.set_memory_block(0xf500,self.payload);self.immutable=bytes(self.payload)
        entry=int.from_bytes(self.payload[14:16],'little')
        retpc=bytes(m.memory[m.sp:m.sp+2]);m.sp+=2;m.set_memory_block(m.sp,retpc)
        m.hl=entry;m.pc=self.s['ovl_enter']
    def read(self,port):
        if port!=0xfd3b:return 0xff
        if self.reg==0xc7:
            busy=self.case=='tx-busy' or self.case=='tx-partial' and len(self.tx)>=7
            return (0x40 if busy else 0)|(0x80 if (self.rx and self.polls>=self.next_byte) or self.case=='continuous' else 0)
        assert self.reg==0xc6
        self.reads+=1
        if "fragment" in self.case:self.next_byte=self.polls+150
        return self.rx.popleft() if self.rx else 0xff
    def write(self,port,value):
        if port==0xfc3b:self.reg=value;return
        if port!=0xfd3b:return  # unrelated display/bank I/O is outside this UART model
        assert self.reg==0xc6,(port,self.reg)
        self.tx.append(value);self.line.append(value)
        if self.line.endswith(b'+++'):self.line.clear()
        if self.line.endswith(b'\r\n'):
            command=bytes(self.line[:-2]);self.line.clear();self.commands.append(command);self.reply(command)
    def reply(self,c):
        if c==b'AT+UART_CUR=115200,8,1,0,2':self.cts=True
        if self.case in ('timeout','continuous') or not self.cts:return
        if c==b'AT+CIFSR':
            ip=b'0.0.0.0' if self.case=='no-ip' else b'192.168.1.7'
            response=b'+CIFSR:STAIP,"'+ip+b'"\r\nOK\r\n'
        elif c==b'AT+CWJAP?':response=b'No AP\r\nOK\r\n' if self.case=='no-ap' else b'+CWJAP:"lab",1,2\r\nOK\r\n'
        else:response=b'OK\r\n'
        if self.case=='short':response=b'O\nE\nF\n+\n+C\n+CW\nN\n'+response
        if self.case=='overflow' and c==b'AT':response=b'\r\n'+b'x'*600+b'\r\n'+response
        if self.case=='nul' and c==b'AT':response=b'bad\0OK\r\n'+response
        self.rx.extend(response)
    def call(self,name='_esp_init'):
        m=self.cpu;m.pc=self.s[name];m.sp=0xff50;m.set_memory_block(m.sp,(0x1000).to_bytes(2,'little'))
        m.ix=0x1234;m.iy=0x5678;m.iff1=m.iff2=0
        slices=0
        while m.pc!=0x1000:
            if m.pc in self.hooks:self.hooks[m.pc](m);continue
            m.ticks_to_stop=10000;m.run();slices+=1
            assert slices<20000,('timeout',hex(m.pc),self.case)
            if self.overlaid and self.m[self.s['_overlay_exec_active']]:
                assert all(self.m[0xf500+i]==v for i,v in enumerate(self.immutable) if 0xf500+i not in self.writable),'UART overwrote executable overlay'
        assert (m.sp,m.ix,m.iy,m.iff1)==(0xff52,0x1234,0x5678,0),'ABI/DI'
        return m.l,self.m[self.s['_connection_state']]

def main():
    new,old=map(Path,sys.argv[1:3])
    # Exercise the real linked flush that invalidates the proposed return alias.
    bug=Probe(old);bug.m[bug.s['_overlay_slot']]=1;bug.call('_flush_all_rx_buffers')
    assert bug.m[bug.s['_overlay_slot']]==0
    print('negative control: original proposed wrapper would clear a successful result')
    for case in ('wifi','no-ip','no-ap','timeout','cts-off','tx-busy','tx-partial','overflow','nul','continuous','break','short','fragment','break-fragment'):
        a=Probe(old,case);b=Probe(new,case,True);before=a.call();after=b.call()
        assert before==after,(case,before,after)
        assert a.commands==b.commands,(case,a.commands,b.commands)
        assert a.tx==b.tx,(case,bytes(a.tx),bytes(b.tx))
        assert b.m[b.s['_rx_line']]==0 and int.from_bytes(b.m[b.s['_rx_pos']:b.s['_rx_pos']+2],'little')==0,'wrapper parser cleanup'
        if case=='cts-off':
            assert before==(0,0) and a.cts and b.cts
            assert a.call()==b.call()==(1,1),'second attempt after CTS recovery'
        print(case,'PASS',before,'frames',a.frames,b.frames,'UART reads',a.reads,b.reads)
    for start,width in ((131,1),(135,1)):
        pair=[]
        for folder,overlaid in ((old,False),(new,True)):
            p=Probe(folder,'fragment',overlaid)
            p.hook('_in_inkey',lambda m,p=p,start=start,width=width:ret(m,hl=3 if start<=p.frames<start+width else 0))
            value=p.call();pair.append((value,bytes(p.tx)))
        assert pair[0]==pair[1],('partial BREAK',start,width,pair)
        print('partial BREAK',start,width,'PASS')
    # Both real caller sites retain their resident init call.
    for folder in (old,new):
        sy,mem=load(folder);call=bytes.fromhex("cd")+sy['_esp_init'].to_bytes(2,'little')
        assert bytes(mem).find(call,sy['_main'],sy['__code_compiler_tail'])>=0
        assert bytes(mem).find(call,sy['_sys_init'],sy['_sys_init']+160)>=0
    for case in ('wifi','no-ip','timeout'):
        pair=[]
        for folder,overlaid in ((old,False),(new,True)):
            p=Probe(folder,case,overlaid)
            for name in ('_main_puts','_main_putc','_main_print','_main_newline','_ui_err',
                         '_set_attr_priv','_set_attr_err','_draw_status_bar','_notif_cancel_current','_esx_funlink'):
                p.hook(name,ret)
            p.call('_sys_init');pair.append((p.m[p.s['_connection_state']],bytes(p.tx)))
        assert pair[0]==pair[1],('!init',case,pair)
        print('!init',case,'PASS')
    p=Probe(new)
    errors=[]
    def unavailable(m):
        m.memory[p.s['_esx_handle']]=0;ret(m)
    def report(m):
        errors.append(cstring(m,m.hl));ret(m)
    p.hook('_ovl_open',unavailable);p.hook('_overlay_exit_full',ret);p.hook('_ui_err',report)
    assert p.call()==(0,0) and errors and not p.tx,'overlay-load failure must be visible and fail closed'
    print('missing overlay: visible loader error and result0 PASS')
    print('PASS: S1 linked initialization parity; UART/IM1 timing simulated, HW PENDING')
if __name__=='__main__':main()
