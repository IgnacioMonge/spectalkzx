"""Paired linked probes for A02: timezone bytes, config rows, and streamed logo.

HOSTPYTHON tools/test_c_to_asm_overlays_cpu.py FOLDER --record golden.json
HOSTPYTHON tools/test_c_to_asm_overlays_cpu.py FOLDER --compare golden.json
Uses z80; storage hooks model short reads/EOF and clobber caller registers.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
from gen_overlay_defs import parse_map
from test_audit_fixes_cpu import load, string
from test_autologin_cpu import overlay_entry, target_kind
from test_c_to_asm_leaves_cpu import run_memory, word
from test_theme_cpu import dat_layout


def run(memory, entry, hooks=None, args=b''):
    # Overlay entries are caller-cleans: SP returns below the pushed arguments.
    return run_memory(memory, entry, hooks=hooks, stack=args,
                      sp_end=0xFF58 - len(args), ticks=10000000)


def hostile(m): m.af,m.bc,m.de,m.hl=0xA5FF,0xABCD,0x5678,0xDEAD


def tz_text(raw):
    value=raw if raw<128 else raw-256
    return (b'-' if value<0 else b'')+bytes([48+abs(value)//10,48+abs(value)%10])


def digest(data):
    return hashlib.sha256(data).hexdigest()


def timezone(folder, s, base):
    memory=bytearray(base); overlay_entry(memory,folder,s,3,1)
    entry=parse_map(folder/'SPCTLK4.map')['_format_tz_tmp']
    output=[]
    for raw in range(256):
        sample=bytearray(memory);sample[0x3000:0x3008]=b'Z'*8
        result=run(sample,entry,args=b'\x02\x30'+bytes([raw]))
        expected=tz_text(raw)+b'\0'
        assert result[0x3000:0x3008]==b'ZZ'+expected+b'Z'*(6-len(expected)),raw
        assert result[:0x3000]==sample[:0x3000] and result[0x3008:0xFD58]==sample[0x3008:0xFD58], 'timezone stray write'
        output.append(result[0x3000:0x3008].hex())
    return output


def save_config(folder,s,base):
    memory=bytearray(base);entry=overlay_entry(memory,folder,s,3,1)
    writer=parse_map(folder/'SPCTLK4.map')
    write_entry=writer['_storage_write_chunk']
    # Run the producer directly inside the real save entry; filesystem
    # transactions have their own fault-injection gate.
    address=writer['_esx_replace_generated']
    memory[address:address+5]=bytes.fromhex('c1d1e1c5e9')
    output=[]
    for tz,last in [(v,37) for v in range(256)]+[(127,v) for v in range(256)]:
        sample=bytearray(memory);sample[s['_overlay_mode']]=6
        sample[s['_sntp_tz']]=tz;sample[s['_sntp_tz_last']]=last
        sample[s['_config_dirty']]=1;sample[s['_current_theme']]=1
        calls=[]
        def write(m):
            address=word(m.memory,s['_esx_buf']);count=word(m.memory,s['_esx_count'])
            assert address==s['_overlay_slot'] and count<=512
            calls.append(bytes(m.memory[address:address+count]))
            hostile(m);m.hl=1
        hooks={write_entry:write,s['_input_cache_invalidate']:lambda m:0,
               s['_overlay_rx_release']:lambda m:0}
        result=run(sample,entry,hooks)
        assert len(calls)==1 and result[s['_config_dirty']]==0
        lines=calls[0].split(b'\r\n')
        assert b'tz='+(b'rtc' if tz==127 else tz_text(tz)) in lines
        assert b'tzlast='+tz_text(last if tz==127 else tz) in lines
        output.append(calls[0].hex())
    return output


FLAGS=('_autoconnect','_autojoin','_nick_color_mode','_show_traffic',
       '_show_channel_separators','_notif_enabled','_beep_enabled',
       '_keyclick_enabled','_count_sync_enabled')


def config(folder,s,base,records):
    memory=bytearray(base);entry=overlay_entry(memory,folder,s,4,0)
    output=[]
    for theme,record in enumerate(records,1):
        for mask in range(512):
            sample=bytearray(memory)
            sample[s['_theme_attrs']:s['_theme_attrs']+25]=record
            sample[s['_current_theme']]=theme
            for i,name in enumerate(FLAGS): sample[s[name]]=(1,2,128,255)[i%4] if mask>>i&1 else 0
            for name in ('_irc_server','_irc_nick','_irc_pass','_nickserv_nick','_nickserv_pass'):
                string(sample,s[name],'x' if mask&1 else '')
            string(sample,s['_irc_port'],'6667')
            sample[s['_auth_mode']]=mask%4
            sample[s['_bookmark_active_slot']]=(0,0x80,0x42,0x83)[mask%4]
            sample[s['_autoaway_minutes']]=15 if mask&2 else 0
            sample[s['_show_timestamps']]=mask%3
            sample[s['_sntp_tz']]=(0,255,12,127)[mask%4]
            sample[s['_config_dirty']]=mask&1
            calls=[]
            def text(m):
                p=m.sp+2;y,col=m.memory[p:p+2];address=word(m.memory,p+2);attr=m.memory[p+4]
                value=bytes(m.memory[address:]).split(b'\0',1)[0]
                calls.append([y,col,value.hex(),attr])
                m.memory[s['_g_ps64_y']]=y;m.memory[s['_g_ps64_col']]=min(64,col+len(value))
                return 5
            def header(m): m.hl=6
            hooks={s['_print_str64']:text,s['_overlay_header']:header,
                   s['_notif_center']:lambda m:0,s['_overlay_rx_release']:lambda m:0}
            result=run(sample,entry,hooks)
            output.append(calls)
            # Real renderer in representative combinations, compared by full ULA screen.
            if mask in (0,170,341,511):
                sample[0x4000:0x5B00]=b'\xA5'*6912
                result=run(sample,entry,{s['_overlay_rx_release']:lambda m:0})
                output.append(digest(result[0x4000:0x5B00]))
    return output


def logo(folder,s,base,records):
    header=(Path(__file__).resolve().parents[1]/'overlay/whatsnew_data.h').read_text()
    values={m[1]:int(m[2]) for m in re.finditer(r'#define (WN_LOGO_(?:WB|H|PACKED_SIZE))\s+(\d+)',header)}
    width,height,size=(values[k] for k in ('WN_LOGO_WB','WN_LOGO_H','WN_LOGO_PACKED_SIZE'))
    dat=(folder/'SPECTALK.DAT').read_bytes()
    offset=dat_layout(s,dat)[2]
    payload=dat[offset:offset+size]
    memory=bytearray(base);overlay_entry(memory,folder,s,2,0)
    logo_symbols=parse_map(folder/'SPCTLK3.map');entry=logo_symbols['_blit_logo']
    output=[]
    cases=[(1,n,512,1,1) for n in range(size+1)]
    cases += [(theme,size,chunk,1,1) for theme in range(1,5) for chunk in (1,2,7,31,255,511,512)]
    cases += [(theme,size,512,opened,seek) for theme in range(1,5) for opened,seek in ((0,0),(1,0))]
    for theme,available,chunk,opened,seek_ok in cases:
        sample=bytearray(memory);sample[0x4000:0x5B00]=b'\xA5'*6912
        sample[s['_theme_attrs']:s['_theme_attrs']+25]=records[theme-1]
        calls=[];position=0
        def open_file(m):
            calls.append(['open']);hostile(m);m.memory[s['_esx_handle']]=opened
        def seek_file(m):
            calls.append(['seek',m.hl]);hostile(m);m.hl=seek_ok
        def read_file(m):
            nonlocal position
            dest=word(m.memory,s['_esx_buf']);count=word(m.memory,s['_esx_count'])
            assert dest==s['_overlay_slot'] and 0<count<=512
            n=min(count,chunk,max(0,available-position))
            m.memory[dest:dest+n]=payload[position:position+n];position+=n
            m.memory[s['_esx_result']:s['_esx_result']+2]=n.to_bytes(2,'little')
            calls.append(['read',count,n]);hostile(m)
        def close_file(m): calls.append(['close']);hostile(m);m.hl=1
        def invalidate(m): calls.append(['invalidate']);hostile(m)
        hooks={s['_dat_open']:open_file,s['_esx_fseek_set']:seek_file,
               s['_esx_fread']:read_file,s['_esx_fclose']:close_file,
               s['_input_cache_invalidate']:invalidate}
        result=run(sample,entry,hooks)
        assert calls[0]==['open'] and calls[-1]==['invalidate']
        assert calls.count(['close'])==opened
        if not opened or not seek_ok:
            assert result[0x4000:0x5B00]==sample[0x4000:0x5B00]
        else:
            assert calls[1]==['seek',offset]
            expected=bytearray(sample[0x4000:0x5B00]);pos=0
            def get():
                nonlocal pos
                value=payload[pos] if pos<available else 0
                pos+=1
                return value
            for y in range(min(height,104)):
                mask=get() | get()<<8;py=y+56
                address=((py&0xC0)<<5)|((py&7)<<8)|((py&0x38)<<2)|1
                for col in range(width):expected[address+col]=get() if mask>>col&1 else 0
            for row in range(min((height+7)//8,13)):
                address=0x1800+(7+row)*32+1
                expected[address:address+width]=bytes([records[theme-1][2]])*width
            assert result[0x4000:0x5B00]==expected,(theme,available,chunk,'pixels/attributes/bounds')
        # the stream pointer is private state, defined only once a read filled the slot
        filled=any(c[0]=='read' and c[2] for c in calls)
        output.append([digest(result[0x4000:0x5B00]),calls,
                       word(result,logo_symbols['_logo_have']),word(result,logo_symbols['_logo_left']),
                       word(result,logo_symbols['_logo_src'])-s['_overlay_slot'] if filled else None])
    return output


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('folder',type=Path)
    p.add_argument('--record',type=Path);p.add_argument('--compare',type=Path);args=p.parse_args()
    s,memory=load(args.folder);assert target_kind(s)=='classic','Classic paired fixture'
    start,end=s['font_lut'],s['_bpe_dict_end'];dat=(args.folder/'SPECTALK.DAT').read_bytes()
    memory[start:end]=dat[:end-start]
    t=s['_theme_raw']-start;records=[dat[t+25*i:t+25*(i+1)] for i in range(4)]
    result={}
    for name,fn in (('timezone',lambda:timezone(args.folder,s,memory)),
                    ('save',lambda:save_config(args.folder,s,memory)),
                    ('config',lambda:config(args.folder,s,memory,records)),
                    ('logo',lambda:logo(args.folder,s,memory,records))):
        result[name]=fn();print(f'{name}: {len(result[name])} paired cases PASS',flush=True)
    if args.record:args.record.write_text(json.dumps(result,separators=(',',':')))
    if args.compare:assert result==json.loads(args.compare.read_text()),'C baseline differs'
    print('Overlay batch PASS: timezone, config, logo short reads/EOF/errors and SP/IX/IY')


if __name__=='__main__':main()
