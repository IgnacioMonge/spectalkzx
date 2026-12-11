#!/usr/bin/env python3
"""Execute the linked volatile inbox with banked RAM and temporary-file fixtures."""
import argparse
from pathlib import Path
import struct
import tempfile

from test_audit_fixes_cpu import abi, execute, jump, load, string
from test_autologin_cpu import overlay_entry, target_kind
from test_theme_cpu import ALTO, LEGACY, pixel_address

FAULT, EXISTS, LENGTH, POSITION, CREATES = 0x5800, 0x5801, 0x5802, 0x5804, 0x5806


def word(m, a, v):
    m[a:a + 2] = struct.pack('<H', v & 65535)


def install(m, s, folder, hostile=False):
    invalidate = bytes(m[s['_input_cache_invalidate']:s['_input_cache_invalidate'] + 3])
    # ticks appends 38 register bytes; reloading them would overwrite mock file offset 0.
    del m[65536:]
    word(m, 0x581A, 0x3800)
    m[0x3000:0x3340] = bytes(832)
    m[0x3400:0x340D] = bytes(13)
    names = ('_esx_fopen', '_esx_fopen_update', '_esx_fcreate', '_esx_fseek_set',
             '_esx_fread', '_esx_fwrite', '_esx_fclose', '_input_cache_invalidate',
             '_notify', '_overlay_rx_release', '_print_str64', '_overlay_header')
    for i, name in enumerate(names):
        # Spectranext links only the XFS entries it calls (asm/spxn_xfs_resident.asm);
        # native Next omits the esxDOS update/seek entries it never calls.
        if name in s or target_kind(s) == 'classic':
            jump(m, s[name], 0x4300 + i * 3)
    if '_spxn_rom_error' in s:
        m[s['_spxn_rom_error']:s['_spxn_rom_error'] + 3] = b'\x2e\x02\xc9'
    if '_esx_funlink' in s or target_kind(s) != 'spectranext':
        jump(m, s['_esx_funlink'], 0x4333)
    paged = target_kind(s) != 'classic'
    ram_sym = '_ovl_bank_ok' if '_ovl_bank_ok' in s else '_dmc_bank_ok'
    classic_ram = not paged and bool(m[s[ram_sym]])
    if classic_ram:
        jump(m, s['ovl_bank_fetch'], 0x4336)
        jump(m, s['ovl_bank_store'], 0x4339)
    if paged:
        for name, address in (('_inbox_ram_init', 0x432A), ('inbox_ram_copy_saved', 0x432D)):
            jump(m, s[name], address)
    dispatch = 'ret'
    if paged:
        entry = overlay_entry(m, folder, s, 9, 2)
        if target_kind(s) == 'next':
            jump(m, s['_overlay_exec'], 0x4327)
            dispatch = f'pop hl\n    pop bc\n    push hl\n    ld a,83\n    ld ({s["next_overlay_page"]}),a\n    jp {entry}'
        else:
            jump(m, s['_overlay_call'], 0x4327)
            dispatch = f'jp {entry}'
    assembly = f'''
    jp fs_open
    jp fs_open
    jp fs_create
    jp fs_seek
    jp fs_read
    jp fs_write
    jp fs_close
    jp fs_ret
    jp fs_pop3
    jp fs_ret
    jp fs_pop5
    jp fs_ret
    jp fs_pop3
    jp capture_dispatch
    jp ram_init
    jp ram_read
    jp ram_write
    jp fs_unlink
    jp classic_ram_fetch
    jp classic_ram_store
classic_ram_fetch:
    ld a,h
    and $3F
    ld h,a
    ldir
    ret
classic_ram_store:
    ld a,d
    and $3F
    ld d,a
    ldir
    ret
ram_init:
    ld a,({FAULT})
    cp 7
    ld l,0
    ret z
    inc l
    ret
ram_read:
ram_write:
    ld hl,({s.get('_inbox_position', 0x581C)})
    push hl
    ld bc,({s['_esx_count']})
    add hl,bc
    ld ({s.get('_inbox_position', 0x581C)}),hl
    pop hl
    ld a,h
    and $1F
    ld h,a
    ld de,({s['_esx_buf']})
    ld a,({s.get('inbox_ram_writing', 0x581E)})
    or a
    jr z,ram_copy_ready
    ex de,hl
ram_copy_ready:
    ld a,b
    or c
    jr z,ram_copy_done
    ldir
ram_copy_done:
    ld l,1
    ret
fs_unlink:
    xor a
    ld ({EXISTS}),a
    ret
fs_open:
    ld a,($5818)
    inc a
    ld ($5818),a
    ld a,({FAULT})
    cp 1
    jr z,fs_missing
    ld a,({EXISTS})
    or a
    jr z,fs_missing
    ld a,1
    ld ({s['_esx_handle']}),a
    ld hl,0
    ld ({POSITION}),hl
    ret
fs_missing:
    xor a
    ld ({s['_esx_handle']}),a
    ld hl,5
    ld ({s['_esx_result']}),hl
    ret
fs_create:
    ld a,($5818)
    inc a
    ld ($5818),a
    ld a,({CREATES})
    inc a
    ld ({CREATES}),a
    ld a,1
    ld ({EXISTS}),a
    ld ({s['_esx_handle']}),a
    ld hl,0
    ld ({LENGTH}),hl
    ld ({POSITION}),hl
    ret
fs_seek:
    ld ({POSITION}),hl
    ld a,({FAULT})
    cp 6
    ld l,0
    ret z
    inc l
    ret
fs_read:
    ld a,($5818)
    inc a
    ld ($5818),a
    ld hl,({POSITION})
    ld de,({LENGTH})
    ex de,hl
    or a
    sbc hl,de
    ld bc,({s['_esx_count']})
    or a
    sbc hl,bc
    jr nc,fs_read_count
    add hl,bc
    ld b,h
    ld c,l
fs_read_count:
    ld a,({FAULT})
    cp 4
    jr nz,fs_read_ready
    ld a,b
    or c
    jr z,fs_read_ready
    dec bc
fs_read_ready:
    ld hl,({POSITION})
    ld de,({s['_esx_buf']})
    jr fs_copy
fs_write:
    ld a,($5818)
    inc a
    ld ($5818),a
    ld bc,({s['_esx_count']})
    ld a,({FAULT})
    cp 2
    jr z,fs_short_write
    cp 5
    jr nz,fs_write_ready
    ld hl,({POSITION})
    ld a,h
    or l
    jr nz,fs_write_ready
fs_short_write:
    ld a,b
    or c
    jr z,fs_write_ready
    dec bc
fs_write_ready:
    ld hl,({POSITION})
    add hl,bc
    ld de,({LENGTH})
    or a
    sbc hl,de
    jr c,fs_write_source
    add hl,de
    ld ({LENGTH}),hl
fs_write_source:
    ld hl,({s['_esx_buf']})
    ld de,({POSITION})
fs_copy:
    ld ({s['_esx_result']}),bc
    push bc
    ld a,b
    or c
    jr z,fs_copy_done
    ldir
fs_copy_done:
    pop bc
    ld hl,({POSITION})
    add hl,bc
    ld ({POSITION}),hl
    ret
fs_close:
    ld a,($5818)
    inc a
    ld ($5818),a
    ld a,({FAULT})
    cp 3
    ld l,0
    ret nz
    inc l
fs_ret:
    ret
fs_pop5:
    pop hl
    pop bc
    pop de
    ex (sp),hl
    ld a,l
    ex (sp),hl
    inc sp
    push hl
    ld ($581F),a
    ld hl,($581A)
    ld (hl),c
    inc hl
    ld (hl),b
    inc hl
    ld ($581A),hl
    ld a,c
    sub 6
    ret c
    cp 13
    ret nc
    ld l,a
    ld h,$34
    ld a,($581F)
    ld (hl),a
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    push de
    ld de,$3000
    add hl,de
    pop de
    ld b,64
print_copy:
    ld a,(de)
    or a
    jr z,print_padding
    ld (hl),a
    inc hl
    inc de
    djnz print_copy
    ret
print_padding:
    ld (hl),' '
    inc hl
    djnz print_padding
    ret
fs_pop3:
    pop hl
    inc sp
    inc sp
    inc sp
    jp (hl)
capture_dispatch:
    {dispatch}
'''
    if hostile:
        for label in ('fs_open:', 'fs_create:', 'fs_seek:', 'fs_read:', 'fs_write:', 'fs_close:'):
            assembly = assembly.replace(label, label + '\n    call fs_poison')
        for label, address in (('fs_read:', 0x5821), ('fs_close:', 0x5820)):
            assembly = assembly.replace(label, label + f"\n    ld a,({s['_esx_handle']})\n    ld ({address}),a")
        m[s['_input_cache_invalidate']:s['_input_cache_invalidate'] + 3] = invalidate
        assembly += f'''
fs_poison:
    push af
    push bc
    push de
    push hl
    ld hl,{s['_input_cache_char']}
    ld de,{s['_input_cache_char'] + 1}
    ld bc,127
    ld (hl),$A5
    ldir
    ld hl,$5BF0
    ld b,16
fs_poison_byte:
    ld (hl),$A5
    inc hl
    djnz fs_poison_byte
    pop hl
    pop de
    pop bc
    pop af
    ret
'''
    return assembly


def sample(s, memory):
    m = bytearray(memory)
    m[EXISTS] = 1
    word(m, LENGTH, 0)
    m[s['_inbox']:s['_inbox'] + 3] = bytes(3)
    m[s['_inbox_flags']] = 8  # initial/open view requires a full header
    if 'next_overlay_page' in s: m[s['next_overlay_page']] = 17
    if 'inbox_ram_page' in s:
        m[s['inbox_ram_page']]=0xC3
        m[s['_spxn_overlay_page']]=0xD2
        word(m,s['_spxn_overlay_len'],1000)
        word(m,s['inbox_ram_code_len'],2000)
    string(m, s['_irc_server'], 'irc.test')
    string(m, s['_irc_port'], '6667')
    string(m, 0x5000, '#retro')
    string(m, 0x5040, 'Alice')
    string(m, 0x5200, 'me: the full saved message')
    word(m, s['_pkt_usr'], 0x5040)
    word(m, s['_pkt_txt'], 0x5200)
    m[s['_time_hour']] = 18
    m[s['_time_minute']] = 42
    return m


def state(m, s):
    return tuple(m[s['_inbox']:s['_inbox'] + 3])


def entries(m, s):
    head, rows, unread = state(m, s)
    assert head < 13 and rows <= 13 and unread <= 1
    result = []
    while rows:
        height = m[head * 65]
        assert 1 <= height <= rows, (head, rows, height)
        entry = []
        for i in range(height):
            slot = (head + i) % 13
            assert m[slot * 65] == (height if i == 0 else 0)
            entry.append(bytes(m[slot * 65 + 1:slot * 65 + 65]))
        result.append(entry)
        rows -= height
        head = (head + height) % 13
    return result


def formatted(text):
    # Independent word-packing model; long tokens alone may span several rows.
    lines, line = [], b'18:42 #retro <Alice>'
    for token in text.split():
        if line and len(line) + 1 + len(token) > 64:
            lines.append(line)
            line = b''
        while len(token) > 64:
            lines.append(token[:64])
            token = token[64:]
        line += (b' ' if line else b'') + token
    if line: lines.append(line)
    if len(lines) > 13:
        last = lines[12]
        while len(last) > 61:
            last = last.rsplit(b' ', 1)[0] if b' ' in last else b''
        lines = lines[:12] + [last + b'...']
    return [line.ljust(64, b' ') for line in lines]


def cold_loader(s, memory, folder, d, cpu):
    if target_kind(s) != 'classic':
        return
    atlas = (folder / 'SPECTALK.OVL').read_bytes()
    offset, size = struct.unpack_from('<HH', atlas, 8 + 8 * 4)
    for case in ('valid', 'short_read', 'count', 'entry_pointer', 'short_shim', 'entry_id'):
        m = bytearray(memory)
        m[0x3000:0x3040] = atlas[:64]
        m[0x2000:0x2000 + size] = atlas[offset:offset + size]
        if case == 'count': m[0x2000] = 0
        if case == 'entry_pointer': word(m, 0x2002, 0x4000)
        if case == 'short_shim': word(m, 0x3000 + 8 + 8 * 4 + 2, 11)
        m[s['_has_esxdos']] = 1
        m[s['_overlay_exec_active']] = 0
        m[s['_ovl_keep']] = 1      # startup kept SPECTALK.OVL open as handle 1
        for name, address in (('_esx_fopen', 0x4B00), ('_esx_fread', 0x4B40),
                              ('_esx_fseek_set', 0x4B80), ('_esx_fclose', 0x4B90),
                              ('_input_cache_invalidate', 0x4BA0), ('_net_pump_rx', 0x4BA0),
                              ('_overlay_exit_full', 0x4BA0), ('_ui_err', 0x4BA0)):
            jump(m, s[name], address)
        extra = f'''
    ld a,(hl)
    cp 'S'
    jr z,cold_open_atlas
    ld a,($5808)
    inc a
    ld ($5808),a
    xor a
    ld ({s['_esx_handle']}),a
    ret
cold_open_atlas:
    ld a,1
    ld ({s['_esx_handle']}),a
    ret
    defs $4B40-$,0
    ld a,($5809)
    or a
    ld hl,$3000
    jr nz,cold_payload
    inc a
    ld ($5809),a
    jr cold_read
cold_payload:
    ld hl,$2000
cold_read:
    ld de,({s['_esx_buf']})
    ld bc,({s['_esx_count']})
    push bc
    ldir
    pop hl
    {'dec hl' if case == 'short_read' else 'nop'}
    ld ({s['_esx_result']}),hl
    ret
    defs $4B80-$,0
    xor a
    ld l,1
    ret
    defs $4B90-$,0
    ld l,0
    ret
    defs $4BA0-$,0
    ret
'''
        body = f"call {s['_config_load']}" if case != 'entry_id' else f"ld hl,$0108\npush hl\ncall {s['_overlay_exec']}"
        result = execute(m, body, extra, d, cpu, origin=0x4800, cycles=5000000)
        abi(result)
        assert result[0x5808] == (2 if case == 'valid' else 0), (case, result[0x5808])
        assert result[s['_overlay_exec_active']] == 0
    print('Classic cold loader: real startup dispatch, short reads, table/body/entry bounds and ABI PASS')


def status_inbox(s,memory,folder,d,cpu):
    from test_theme_cpu import bottom_fixture, fixture, text as draw_text, execute as execute_ui
    dat=(folder/'SPECTALK.DAT').read_bytes()
    font_offset=s.get('_font64_packed',s['font64_packed'])-s['font_lut']
    memory=bytearray(memory)
    start,end=s['font_lut'],s.get('_bpe_dict_end',s['bpe_dict']+222)
    memory[start:end]=dat[:end-start]
    base=dict(nick='ignacio',mode='',channel='#retro',channel_mode='',network='Libera',server='irc.libera.chat',index=1,total=3,count=18,flags=1,mention=0,activity=0,state=2,away=0,pressure=0,latency=0,hour=20,minute=47)
    cases=(
      ({},'[ignacio] [1/2:#retro@Libera] [18]'),
      (dict(nick='abcdefghijklmnopq',mode='airws',channel='#abcdefghijklmnopqrst',channel_mode='+ntsi',network='Net12345678',index=9,total=10,count=65535,mention=1,activity=1,away=1,hour=23,minute=59),'[abcdefghij(air)] [!9/9:#abcdefghijklmnopqr] [65535]'),
      (dict(nick='abcdefghijklmnopq',mode='airws',channel='abcdefghijklmnopqrstu',network='Net12345678',index=9,total=10,count=65535,flags=3,mention=1,pressure=1),'[abcdefghij(air)] [!9/9:@abcdefghijklmnopqrstu]'),
      (dict(nick='abcdefghijklmnopq',mode='airws',index=0,total=10,count=0,channel='Server',server='1234567890123456789012345678901',activity=1,latency=1,hour=0,minute=0),'[abcdefghij(air)] [*0/9:123456789012345678901234567]'),
      (dict(nick='',index=0,total=10,count=0,channel='Server',state=0,activity=1,latency=2),'[no-nick] [*0/9:offline]'),
      (dict(nick='',index=0,total=1,count=0,channel='Server',state=1),'[no-nick] [wifi-ready]'),
      (dict(channel_mode='+nt',state=1),'[ignacio] [1/2:#retro(+nt)@Libera] [18]'),
    )
    patterns=(bytes.fromhex('003c7e7e7e7e3c00'),bytes.fromhex('003c424242423c00'),bytes.fromhex('003c4e4e4e4e3c00'),bytes.fromhex('0000183c3c180000'),bytes.fromhex('0000001818000000'))
    for theme,record in enumerate((*LEGACY,ALTO),1):
      for changes,expected_text in cases:
       case=base|changes
       for second in (0,1):
        for unread in (0,1):
         m=bottom_fixture(s,fixture(memory,s,record,theme),'')
         for i in range(10):
          slot=s['_channels']+i*32
          string(m,slot,'Server' if i==0 else '#other')
          m[slot+30]=1
         slot=s['_channels']+case['index']*32
         string(m,slot,case['channel']);string(m,slot+22,case['channel_mode'])
         m[slot+28:slot+30]=case['count'].to_bytes(2,'little');m[slot+30]=case['flags']
         if case['mention']:m[s['_channels']+(1 if case['index']==0 else 0)*32+30]|=8
         m[s['_cur_chan_ptr']:s['_cur_chan_ptr']+2]=slot.to_bytes(2,'little')
         for name,key in (('_irc_nick','nick'),('_user_mode','mode'),('_network_name','network'),('_irc_server','server')):string(m,s[name],case[key])
         for name,key in (('_current_channel_idx','index'),('_channel_count','total'),('_other_channel_activity','activity'),('_connection_state','state'),('_irc_is_away','away'),('_buffer_pressure','pressure'),('_ping_latency','latency'),('_time_hour','hour'),('_time_minute','minute')):m[s[name]]=case[key]
         m[s['_time_second']]=second;m[s['_inbox']:s['_inbox']+3]=bytes((0,1,unread))
         before=bytes(m[0x5800:0x5B00]);m[0x5AA0:0x5AC0]=bytes([record[1]])*32
         result=execute_ui(m,f"    call {s['_draw_status_bar_real']}",d,cpu)
         bitmap=bytearray(6144)
         line=expected_text.replace('!',' ' if second else '!')
         assert len(line)<=52
         draw_text(bitmap,dat,line.ljust(55)+f"[{case['hour']:02d}:{case['minute']:02d}]",0,169,font_offset=font_offset)
         pattern=patterns[2 if case['away'] else 1 if case['pressure'] else 3 if case['latency']==1 else 4 if case['latency'] else 0]
         if theme == 2 and case['state'] < 3:
          pattern = bytes.fromhex('003c425a5a423c00') if case['state'] else patterns[4]
         if theme == 4:
          if case['state'] < 2:
           pattern = patterns[1 if case['state'] == 0 else 0]
          elif case['pressure'] and not case['away']:
           pattern = bytes.fromhex('003c425a5a423c00')
         for y,byte in enumerate(pattern,168):bitmap[((y&0xC0)<<5)|((y&7)<<8)|((y&0x38)<<2)|31]=byte
         if unread and not second:
          for y,byte in enumerate((0,126,66,102,90,66,126,0),168):bitmap[((y&0xC0)<<5)|((y&7)<<8)|((y&0x38)<<2)|26]=byte
         assert result[0x4000:0x5800]==bitmap,('full status pixels',theme,changes,second,unread)
         attrs=bytearray(before);attrs[21*32:22*32]=bytes([record[1]])*31+bytes([record[16+min(case['state'],2)]])
         assert result[0x5800:0x5B00]==attrs,('full status attrs',theme,changes,second,unread)
    print('Full status: 4 themes; longest nick/modes/channel/server, 10 tabs, query, counts through 65535, activity/mention, clock, all 5 LED shapes and 3 colours; envelope visible/blank/read exact pixels/attributes PASS')


def transfer_check(s,memory,folder,d,cpu):
    pattern=bytes((i*37+11)&255 for i in range(845))
    for name,writing in (('_inbox_read',False),('_inbox_write',True)):
      for n in (0,1,65,255,256,512,845):
       for short in (False,True):
        m=sample(s,memory)
        m[:845]=bytes(845) if writing else pattern
        m[0x5400:0x5750]=bytes([0xA5])*0x350
        if writing:m[0x5401:0x574E]=pattern
        word(m,LENGTH,845)
        m[FAULT]=(2 if writing else 4) if short else 0
        body=f"ld hl,{n}\npush hl\nld hl,$5401\npush hl\ncall {s[name]}\nld ($4200),hl"
        result=execute(m,body,install(m,s,folder),d,cpu,cycles=4000000)
        abi(result)
        copied=n-1 if short and n else n
        assert result[0x4200]==(copied==n),(name,n,short)
        assert int.from_bytes(result[s['_esx_count']:s['_esx_count']+2],'little')==n
        assert int.from_bytes(result[s['_esx_result']:s['_esx_result']+2],'little')==copied
        if writing:
         assert result[:copied]==pattern[:copied]
         assert result[copied:845]==bytes(845-copied)
        else:
         assert result[0x5401:0x5401+copied]==pattern[:copied]
         assert result[0x5401+copied:0x574E]==bytes([0xA5])*(845-copied)
        assert result[0x5400]==0xA5 and result[0x574E]==0xA5
    print('Classic transfer: read/write, zero/1/65/255/256/512/845-byte lengths, short I/O, exact full-width result and SP/IX/IY/guards PASS')


def firmware_transactions(s, memory, folder, directory, cpu):
    capture = f"ld hl,$5000\ncall {s['_inbox_capture']}"
    for fault in (0, 1, 2, 3, 6):
        m = sample(s, memory)
        m[0x5BF0:0x5C00] = bytes(range(16))
        word(m, s['_pkt_usr'], 0x5040)
        word(m, s['_pkt_txt'], 0x5200)
        context = bytes(m[0x5BF0:0x5C00])
        m[s['_esx_handle']] = 0x42  # ABOUT keeps its open DAT descriptor here.
        m[FAULT] = fault
        result = execute(m, capture, install(m, s, folder, hostile=True), directory, cpu, cycles=4000000)
        abi(result)
        assert result[0x5BF0:0x5C00] == context, ('firmware corrupted live parser context', fault)
        assert result[s['_esx_handle']] == 0x42, ('capture replaced the active DAT handle', fault)
        assert result[0x5B00:0x5B80] == bytes([255]) * 128, ('capture failed to invalidate input cache', fault)
        assert state(result, s) == ((0, 1, 1) if not fault else (0, 0, 0))
        assert result[0x5820] == (0 if fault == 1 else 1), 'capture closed a descriptor other than its temporary file'
        probe = bytearray(result)
        body = f"ld hl,$5400\nld ({s['_esx_buf']}),hl\nld hl,1\nld ({s['_esx_count']}),hl\ncall {s['_esx_fread']}\ncall {s['_esx_fclose']}"
        resumed = execute(probe, body, install(probe, s, folder, hostile=True), directory, cpu)
        abi(resumed)
        assert resumed[0x5820:0x5822] == bytes([0x42, 0x42]), 'subsequent DAT read/close used the inbox descriptor'
    m = sample(s, memory)
    m[s['_inbox']:s['_inbox'] + 3] = bytes((0, 1, 1))
    m[FAULT] = 1
    entry = overlay_entry(m, folder, s, 9, 0)
    result = execute(m, f'call {entry}', install(m, s, folder, hostile=True), directory, cpu)
    abi(result)
    assert state(result, s)[2] == 1, 'failed viewer OPEN acknowledged unread notices'
    assert result[0x5B00:0x5B80] == bytes([255]) * 128, 'failed viewer OPEN left a stale input cache'
    print('Classic hostile firmware: parser context, active DAT handle, failed OPEN cache, unread/error state and SP/IX/IY PASS')


def live_view(s, memory, folder, directory, cpu):
    """Run the real capture, key poll and viewer; mock only dispatch and firmware."""
    def call(m, body, dispatch=False):
        extra = install(m, s, folder)
        if dispatch:
            entry = overlay_entry(m, folder, s, 9, 0)
            jump(m, s['_overlay_exec'], 0x4E00)
            jump(m, s['_overlay_exit_full'], 0x4E20)
            extra += f'''
    defs $4E00-$,0
    pop de
    pop hl
    push de
    ld hl,$5900
    inc (hl)
    jp {entry}
    defs $4E20-$,0
    xor a
    ld ({s['_overlay_mode']}),a
    ret
'''
        result = bytearray(execute(m, body, extra, directory, cpu, cycles=4000000))
        abi(result)
        return result

    capture = f"ld hl,$5000\ncall {s['_inbox_capture']}"
    poll = f"ld l,0\ncall {s['_inbox_key']}"
    m = sample(s, memory)
    m[s['_overlay_mode']] = 7
    saved = call(m, capture)
    assert saved[s['_inbox_flags']] & 4, 'arrival did not schedule automatic refresh'
    # Polling must retain queued bytes and partial lines, including ENTER requests.
    for pending, partial, key in ((5, 0, 0), (0, 9, 0), (5, 9, 13)):
        m = bytearray(saved)
        word(m, s['_rb_head'], pending)
        word(m, s['_rb_tail'], 0)
        word(m, s['_rx_pos'], partial)
        string(m, s['_rx_line'], ':partial!')
        m[0x5900] = 0
        result = call(m, f"ld l,{key}\ncall {s['_inbox_key']}", True)
        assert result[0x5900] == 0, 'refresh discarded pending IRC input'
        for name in ('_rb_head', '_rb_tail', '_rx_pos'):
            assert result[s[name]:s[name] + 2] == m[s[name]:s[name] + 2]
        assert result[s['_rx_line']:s['_rx_line'] + 10] == m[s['_rx_line']:s['_rx_line'] + 10]
        assert state(result, s)[2] == 1 and result[s['_inbox_flags']] & 4
    for fault in (0, 4):
        m = bytearray(saved)
        m[FAULT], m[0x5900] = fault, 0
        result = call(m, poll, True)
        assert result[0x5900] == 1, 'idle key poll did not refresh the Inbox'
        assert state(result, s)[2] == bool(fault), 'read acknowledgement ignored rendering failure'
        assert not result[s['_inbox_flags']] & 4
        if not fault:
            assert result[0x3000:0x3040] == formatted(b'me: the full saved message')[0]
        result = call(result, poll, True)
        assert result[0x5900] == 1, 'unchanged Inbox repeatedly redrew'
        if fault:
            result[FAULT] = 0
            result = call(result, f"ld l,13\ncall {s['_inbox_key']}", True)
            assert result[0x5900] == 2 and state(result, s)[2] == 0, 'ENTER did not retry failed read'
    for pending in (0, 5):
        m = bytearray(saved)
        m[s['_overlay_mode']], m[s['_cursor_visible']], m[0x5900] = 0, 1, 0
        word(m, s['_rb_head'], pending)
        result = call(m, f"ld hl,0\ncall {s['_cmd_inbox']}", True)
        assert result[s['_overlay_mode']] == 7 and result[s['_cursor_visible']] == 0
        assert result[0x5900] == (not pending), 'opening bypassed the safe refresh gate'
    # A burst is displayed once; a subsequent arrival schedules another refresh.
    m = bytearray(saved)
    for _ in range(3):
        m = call(m, capture)
    m[0x5900] = 0
    m = call(m, poll, True)
    assert m[0x5900] == 1 and state(m, s) == (0, 4, 0)
    m = call(m, capture)
    assert state(m, s)[2] == 1
    m = call(m, poll, True)
    assert m[0x5900] == 2 and state(m, s) == (0, 5, 0)
    # No envelope even in the frame before refresh; BREAK keeps unread pending.
    for mode in (0, 7):
        m = bytearray(saved)
        m[s['_overlay_mode']], m[s['_time_second']] = mode, 0
        result = call(m, f"call {s['_inbox_draw']}")
        expected = bytes(8) if mode == 7 else bytes((0, 126, 66, 102, 90, 66, 126, 0))
        assert bytes(result[0x50BA + i * 256] for i in range(8)) == expected
        assert state(result, s)[2] == 1
    m = bytearray(saved)
    m[0x5900] = 0
    result = call(m, f"ld l,3\ncall {s['_inbox_key']}", True)
    assert result[s['_overlay_mode']] == 0 and result[0x5900] == 0 and state(result, s)[2] == 1
    print('Live Inbox: no-key refresh, burst coalescing, pending RX/partial-line deferral, failed-read retry boundary, BREAK and no envelope flash PASS')


def exit_rx(s, memory, directory, cpu):
    """Keep the real open/key/exit/release path; stub only screen drawing."""
    cases = ((5, 0, 0), (0, 0, 9), (3, 2046, 9))
    for opening in (False, True):
        for head, tail, partial in cases:
            for overflow in (0, 1):
                m = bytearray(memory)
                for name in ('_clear_main', '_notif_clear', '_redraw_input_full'):
                    m[s[name]] = 0xC9
                m[s['_overlay_mode']] = 0 if opening else 7
                m[s['_cursor_visible']] = 0
                m[s['_rx_overflow']] = overflow
                m[s['_inbox'] + 2] = 1
                word(m, s['_notif_timeout'], 99)
                for name, value in (('_rb_head', head), ('_rb_tail', tail), ('_rx_pos', partial)):
                    word(m, s[name], value)
                string(m, s['_rx_line'], ':partial!')
                ring = s['_ring_buffer']
                m[ring:ring + 2048] = bytes(range(256)) * 8
                body = f"ld hl,0\ncall {s['_cmd_inbox']}\n" if opening else ''
                body += f"ld l,3\ncall {s['_inbox_key']}"
                result = execute(m, body, '', directory, cpu)
                abi(result)
                for name, size in (('_rb_head', 2), ('_rb_tail', 2), ('_rx_pos', 2),
                                   ('_rx_overflow', 1), ('_rx_line', 512), ('_ring_buffer', 2048)):
                    assert result[s[name]:s[name] + size] == m[s[name]:s[name] + size], (
                        'Inbox BREAK discarded RX', opening, head, tail, partial, overflow, name)
                assert result[s['_overlay_mode']] == 0 and result[s['_cursor_visible']] == 1
                assert result[s['_notif_timeout']:s['_notif_timeout'] + 2] == bytes(2)
                assert result[s['_inbox'] + 2] == 1, 'BREAK acknowledged unread notices'
    # Other overlays still release reused scratch and invalidate partial lines.
    m = bytearray(memory)
    for name in ('_clear_main', '_notif_clear', '_redraw_input_full'):
        m[s[name]] = 0xC9
    m[s['_overlay_mode']] = 1
    word(m, s['_rb_head'], 5)
    word(m, s['_rb_tail'], 0)
    word(m, s['_rx_pos'], 9)
    result = execute(m, f"call {s['_overlay_exit_full']}", '', directory, cpu)
    abi(result)
    assert result[s['_rx_pos']:s['_rx_pos'] + 2] == bytes(2)
    assert result[s['_rx_overflow']] == 1
    expected_tail = 0 if 'next_overlay_page' in s else 5
    assert int.from_bytes(result[s['_rb_tail']:s['_rb_tail'] + 2], 'little') == expected_tail
    print('Inbox BREAK: deferred open/live view, queued/wrapped RX, partial lines, overflow, unread and ABI preserved; other overlays still release RX PASS')


def digit_jump(s, memory, directory, cpu):
    """Keep the real key/exit path; record switch_or_notify() and overlay_exec() calls."""
    stubs = '''
    defs $4E40-$,0
    ld a,l
    ld ($5901),a
    ld hl,$5902
    inc (hl)
    ret
    defs $4E60-$,0
    pop de
    pop hl
    push de
    ld hl,$5903
    inc (hl)
    ret
'''
    flags = s['_channels'] + 30
    open_slots = {0, 3, 9}

    def prepare(head=0, tail=0, partial=0, overflow=0, dirty=0, slots=open_slots):
        m = bytearray(memory)
        for name in ('_clear_main', '_notif_clear', '_redraw_input_full'):
            m[s[name]] = 0xC9
        jump(m, s['_switch_or_notify'], 0x4E40)
        jump(m, s['_overlay_exec'], 0x4E60)
        m[0x5901:0x5904] = bytes(3)
        m[s['_overlay_mode']] = 7
        m[s['_cursor_visible']] = 0
        m[s['_rx_overflow']] = overflow
        m[s['_inbox'] + 2] = 1
        m[s['_inbox_flags']] = dirty
        word(m, s['_notif_timeout'], 99)
        for name, value in (('_rb_head', head), ('_rb_tail', tail), ('_rx_pos', partial)):
            word(m, s[name], value)
        string(m, s['_rx_line'], ':partial!')
        ring = s['_ring_buffer']
        m[ring:ring + 2048] = bytes(range(256)) * 8
        for slot in range(10):
            # Closed odd slots keep every other flag bit: only CH_FLAG_ACTIVE may count.
            m[flags + slot * 32] = 1 if slot in slots else (0xFE if slot & 1 else 0)
        return m

    def press(m, key, opening=False):
        body = ''
        if opening:
            m[s['_overlay_mode']] = 0
            body = f"ld hl,0\ncall {s['_cmd_inbox']}\n"
        result = execute(m, body + f"ld l,{key}\ncall {s['_inbox_key']}", stubs, directory, cpu)
        abi(result)
        return result

    def rx_kept(result, m, label):
        for name, size in (('_rb_head', 2), ('_rb_tail', 2), ('_rx_pos', 2),
                           ('_rx_overflow', 1), ('_rx_line', 512), ('_ring_buffer', 2048)):
            assert result[s[name]:s[name] + size] == m[s[name]:s[name] + size], (label, name)
        assert result[s['_inbox'] + 2] == 1, (label, 'digit acknowledged unread notices')

    timeout = slice(s['_notif_timeout'], s['_notif_timeout'] + 2)
    for slot in range(10):
        # A drained pending refresh shows whether the key fell through to the poll.
        m = prepare(dirty=4)
        result = press(m, ord('0') + slot)
        rx_kept(result, m, ('digit', slot))
        if slot in open_slots:
            assert result[0x5902] == 1 and result[0x5901] == slot, ('open slot not selected', slot)
            assert result[s['_overlay_mode']] == 0 and result[s['_cursor_visible']] == 1
            assert result[timeout] == bytes(2), 'digit exit differs from BREAK'
            assert result[0x5903] == 0, 'digit jump refreshed the Inbox before closing'
        else:
            assert result[0x5902] == 0, ('closed slot reached switch_or_notify', slot)
            assert result[s['_overlay_mode']] == 7 and result[s['_cursor_visible']] == 0
            assert result[timeout] == m[timeout], 'closed-slot digit closed the viewer'
            assert result[0x5903] == 1, 'closed-slot digit skipped the refresh poll'
    for key in (0, ord('/'), ord(':')):
        result = press(prepare(slots=set(range(10))), key)
        assert result[0x5902] == 0 and result[s['_overlay_mode']] == 7, ('non-digit switched', key)
    for opening in (False, True):
        for head, tail, partial in ((5, 0, 0), (0, 0, 9), (3, 2046, 9)):
            for overflow in (0, 1):
                m = prepare(head, tail, partial, overflow)
                result = press(m, ord('9'), opening)
                label = ('slot 9', opening, head, tail, partial, overflow)
                rx_kept(result, m, label)
                assert result[0x5902] == 1 and result[0x5901] == 9, label
                assert result[s['_overlay_mode']] == 0 and result[0x5903] == 0, label
    print('Inbox 0-9: open slots close like BREAK and switch once, closed slots and neighbours stay; deferred open, queued/wrapped RX, partial lines, overflow, unread and ABI preserved PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--classic-ram', action='store_true',
                        help='run the same capture/viewer checks with Classic 128K RAM selected')
    args = parser.parse_args()
    s, memory = load(args.folder)
    if args.classic_ram:
        assert target_kind(s) == 'classic'
        ram_sym = '_ovl_bank_ok' if '_ovl_bank_ok' in s else '_dmc_bank_ok'
        memory[s[ram_sym]] = 255
    ram = target_kind(s) != 'classic' or args.classic_ram
    cpu = 'z80n' if target_kind(s) == 'next' else 'z80'
    capture = f"ld hl,$5000\ncall {s['_inbox_capture']}"
    with tempfile.TemporaryDirectory(prefix='inbox-cpu-') as temporary:
        d = Path(temporary)
        exit_rx(s, memory, d, cpu)
        digit_jump(s, memory, d, cpu)
        if not ram: live_view(s, memory, args.folder, d, cpu)
        cold_loader(s,memory,args.folder,d,cpu)
        status_inbox(s,memory,args.folder,d,cpu)
        if not ram: transfer_check(s,memory,args.folder,d,cpu)
        if not ram: firmware_transactions(s,memory,args.folder,d,cpu)
        def call(m,body):
            result = execute(m,body,install(m,s,args.folder),d,cpu,cycles=4000000)
            abi(result)
            if ram: assert result[0x5818] == 0, 'RAM inbox performed file I/O'
            return bytearray(result)
        expected=[]
        m=sample(s,memory)
        for index,n in enumerate((5,10,70,5,30,511,4,4,4,4,4,4,4,4,4,4,4,190,4,511,511)):
            text=(f'me {index} '+ 'x'*n).encode()[:511]
            string(m,0x5200,text.decode())
            m=call(m,capture)
            lines=formatted(text)
            while sum(map(len,expected))+len(lines)>13: expected.pop(0)
            expected.append(lines)
            assert entries(m,s)==expected, (index,state(m,s))
            assert state(m,s)[1]==sum(map(len,expected))
            if not ram: assert int.from_bytes(m[LENGTH:LENGTH+2],'little')<=845
            if 'next_overlay_page' in s: assert m[s['next_overlay_page']]==17
            if 'inbox_ram_page' in s:
                assert m[s['_spxn_overlay_page']]==0xD2
                assert int.from_bytes(m[s['_spxn_overlay_len']:s['_spxn_overlay_len']+2],'little')==1000
        print('Screen capacity: mixed message lengths, complete 511-byte text, whole-oldest eviction and ring wrap PASS')
        cases = (
            b'a' * 44,
            b'corto ' + b'palabra ' * 21,
            b'a' * 43 + b' siguiente',
            b'a' * 42 + b' siguiente',
            b'a' * 64 + b' siguiente',
            (b'a' * 33 + b' ') * 15,
            (b'a' * 62 + b' ') * 8,
            (b'a' * 33 + b' ') * 12 + b'b' * 64,
            (b'a' * 33 + b' ') * 12 + b'b' * 62 + b' final',
            b'palabra-con-guiones ' * 20,
        )
        m = sample(s, memory)
        expected = []
        for text in cases:
            string(m, 0x5200, text.decode())
            m = call(m, capture)
            lines = formatted(text)
            while sum(map(len, expected)) + len(lines) > 13: expected.pop(0)
            expected.append(lines)
            assert entries(m, s) == expected, (text, entries(m,s), expected)
        # A one-column overflow moves a whole word past the prefix.
        assert formatted(b'a' * 44) == [b'18:42 #retro <Alice>'.ljust(64,b' '), (b'a'*44).ljust(64,b' ')]
        # These 510 bytes require 16 wrapped rows rather than 9 hard-cut rows.
        clipped = formatted((b'a' * 33 + b' ') * 15)
        assert len(clipped) == 13 and clipped[-1].rstrip().endswith(b'...')
        m = sample(s, memory)
        string(m, 0x5200, '  alfa  beta   ' + 'a' * 40)
        m = call(m, capture)
        assert entries(m,s) == [[b'18:42 #retro <Alice> alfa  beta'.ljust(64,b' '), (b'a'*40).ljust(64,b' ')]]
        m = sample(s, memory)
        string(m, 0x5000, '#' + 'c' * 50)
        string(m, 0x5040, 'n' * 50)
        string(m, 0x5200, 'palabra_de_veinte_letras')
        m = call(m, capture)
        prefix = b'18:42 #' + b'c' * 20 + b' <' + b'n' * 17 + b'> '
        assert entries(m,s) == [[prefix.ljust(64,b' '), b'palabra_de_veinte_letras'.ljust(64,b' ')]]
        print('Word wrapping: whole words, exact width, long tokens, wrapped-row eviction and oversized-message ellipsis PASS')
        for text,expected_text in (("\x01ACTION waves to me\x01",b'waves to me'),
                                   ("\x01VERSION me\x01",None)):
            m=sample(s,memory);string(m,0x5200,text);result=call(m,capture)
            assert entries(result,s)==([] if expected_text is None else [formatted(expected_text)])
        print('Capture: ACTION accepted and non-text CTCP excluded PASS')
        m=sample(s,memory);saved=call(m,capture)
        for entry_name in ('init','reset'):
            m=bytearray(saved);m[s['_status_bar_dirty']]=0
            entry=overlay_entry(m,args.folder,s,9,1) if entry_name=='init' else s['_inbox_reset']
            result=call(m,f'call {entry}')
            assert state(result,s)==(0,0,0) and result[s['_status_bar_dirty']]==1
            if not ram: assert result[EXISTS]==0, 'temporary file survived reset'
        if ram and target_kind(s) != 'classic':
            m=sample(s,memory);m[FAULT]=7
            init=overlay_entry(m,args.folder,s,9,1)
            result=call(m,f'call {init}')
            assert result[s['_inbox_flags']]==2 and state(result,s)==(0,0,0)
        elif not ram:
            m=sample(s,memory)
            init=overlay_entry(m,args.folder,s,9,1)
            m=call(m,f'call {init}');fresh=call(m,capture)
            assert fresh[CREATES]==1 and state(fresh,s)[1:]==(1,1)
            for fault in (1,2,3,6):
                m=sample(s,memory);m[FAULT]=fault;result=call(m,capture)
                assert state(result,s)==(0,0,0) and result[s['_inbox_flags']]&2
        print('Lifetime: startup/session reset clears inbox; allocation/file failures fail safely PASS')
        for damaged in (False,True):
            m=bytearray(saved)
            if damaged:m[0]=0
            entry=overlay_entry(m,args.folder,s,9,0)
            result=call(m,f'call {entry}')
            assert state(result,s)[2]==damaged
            if not damaged:
                rows=[line for message in entries(saved,s) for line in message]
                assert result[0x3000:0x3000+len(rows)*64]==b''.join(rows)
                end=int.from_bytes(result[0x581A:0x581C],'little')
                calls=list(zip(result[0x3800:end:2],result[0x3801:end:2]))
                assert calls==[(6+i,0) for i in range(len(rows))],calls
            before=bytes(result[0x50BB:0x50BD]);drawn=call(bytearray(result),f"call {s['_inbox_draw']}")
            pixels=bytes(drawn[0x50BA+i*256] for i in range(8))
            assert pixels==(bytes((0,126,66,102,90,66,126,0)) if damaged else bytes(8))
            assert bytes(drawn[0x50BB:0x50BD])==before
            assert drawn[0x5AA0:0x5AC0]==result[0x5AA0:0x5AC0], 'envelope altered status colours'
        for record in (*LEGACY,ALTO):
            for rows,unread in ((0,0),(0,1),(1,0),(1,1)):
                for second in (0,1,2,59,60):
                    m=sample(s,memory)
                    m[s['_inbox']:s['_inbox']+3]=bytes((0,rows,unread))
                    m[s['_time_second']]=second
                    m[0x5AA0:0x5AC0]=bytes([record[1]])*32
                    before=[bytearray(m[0x50A0+i*256:0x50C0+i*256]) for i in range(8)]
                    colours=bytes(m[0x5AA0:0x5AC0])
                    result=call(m,f"call {s['_inbox_draw']}")
                    visible=rows and unread and not second&1
                    for i,pixel in enumerate((0,126,66,102,90,66,126,0)):
                        before[i][26]=pixel if visible else 0
                        assert result[0x50A0+i*256:0x50C0+i*256]==before[i],('envelope phase/pixel preservation',rows,unread,second)
                    assert result[0x5AA0:0x5AC0]==colours, 'envelope altered status colours'
                    assert state(result,s)==(0,rows,unread), 'hidden phase acknowledged unread notices'
        print('Envelope blink: visible/blank clock phases and minute wrap; complete read clears, failed read keeps pending; every other status pixel and all theme colours preserved PASS')
        # Execute the actual clock increment/redraw, including Next's saved DE.
        increment=b'\x21'+s['_time_second'].to_bytes(2,'little')+b'\x34'
        redraw=b'\xcd'+s['_inbox_draw'].to_bytes(2,'little')
        ticks=[(memory.find(code,s['_main']),len(code)) for code in
               (increment+redraw,increment+b'\xd5'+redraw+b'\xd1')]
        ticks=[(address,length) for address,length in ticks if address>=0]
        assert len(ticks)==1, 'main clock no longer redraws the envelope'
        address,length=ticks[0]
        for second in (0,1,59):
            m=sample(s,memory)
            m[s['_inbox']:s['_inbox']+3]=bytes((0,1,1))
            m[s['_time_second']]=second
            m[address+length]=0xC9
            result=call(m,f'call {address}')
            assert result[s['_time_second']]==second+1
            expected=bytes((0,126,66,102,90,66,126,0)) if second&1 else bytes(8)
            assert bytes(result[0x50BA+i*256] for i in range(8))==expected
            assert state(result,s)==(0,1,1)
        print('Main clock: linked one-second increment redraws envelope without status invalidation or extra timer PASS')
        m=sample(s,memory)
        for _ in range(13):m=call(m,capture)
        entry=overlay_entry(m,args.folder,s,9,0);result=call(m,f'call {entry}')
        end=int.from_bytes(result[0x581A:0x581C],'little')
        calls=list(zip(result[0x3800:end:2],result[0x3801:end:2]))
        assert calls==[(6+i,0) for i in range(13)],calls
        assert result[0x3000:0x3340]==b''.join(line for message in entries(m,s) for line in message)
        result=call(bytearray(result),capture)
        assert state(result,s)[2]==1, 'new arrival was acknowledged before display'
        if not ram:
            m=bytearray(saved);m[FAULT]=4;entry=overlay_entry(m,args.folder,s,9,0)
            assert state(call(m,f'call {entry}'),s)[2]==1
        print('Viewer: every retained line fits rows 6..18; whole-screen acknowledgement, new arrivals and envelope/clock isolation PASS')
        colour_indices = (2, 12, 4, 11, 3)
        footer = b'0-9:WINDOW  BREAK:CLOSE'
        start = (64 - len(footer)) // 2
        m = sample(s,memory)
        for text in (b'corto', b'palabras ' * 16, b'otro', b'mensaje ' * 12, b'final', b'sexto'):
            string(m,0x5200,text.decode())
            m = call(m,capture)
        heights = list(map(len,entries(m,s)))
        assert len(heights)==6 and max(heights)>1
        for theme,record in enumerate((*LEGACY,ALTO),1):
            view = bytearray(m)
            view[s['_theme_attrs']:s['_theme_attrs']+20] = record[:20]
            view[s['_current_theme']] = theme
            entry = overlay_entry(view,args.folder,s,9,0)
            result = call(view,f'call {entry}')
            attrs = bytes(record[colour_indices[i%5]] for i,height in enumerate(heights) for _ in range(height))
            assert result[0x3400:0x3400+len(attrs)]==attrs,(theme,heights)
            if theme==1: assert len(set(record[index] for index in colour_indices))==5
            expected_attrs = bytearray([record[5]])*32
            for col in range(start,start+len(footer)): expected_attrs[col//2]=record[13]
            assert result[0x5A80:0x5AA0]==expected_attrs,('footer colour/centering',theme)
            if theme==1: assert record[13]==0x46, 'theme 1 footer must be bright yellow'
            expected_pixels = bytearray(6144)
            for col,c in enumerate(footer,start):
                if c==32: continue
                packed = memory[s['_ikkle_packed']+(c-32)*2:s['_ikkle_packed']+(c-32)*2+2]
                for scan,nibble in enumerate((packed[0]>>4,packed[0]&15,packed[1]>>4,packed[1]&15),162):
                    addr = pixel_address(col*4,scan)
                    expected_pixels[addr] |= nibble if col&1 else nibble<<4
            for y in range(160,168):
                addr = pixel_address(0,y)
                assert result[0x4000+addr:0x4000+addr+32]==expected_pixels[addr:addr+32],('Ikkle-4 footer pixels',theme,y)
        print('Viewer style: one colour per complete notice, theme palettes, centered row-20 Ikkle-4 footer and yellow theme 1 PASS')
        for command,text,modal,ignored,expected in (
            ('PRIVMSG','hello me',0,False,1),('prIvMsG','hello me',3,False,1),
            ('PRIVMSG','hello me',3,True,0),('NOTICE','hello me',3,False,0),
            ('PRIVMSG','hello Alice',3,False,0)):
            m=sample(s,memory);extra=install(m,s,args.folder)
            m[s['_inbox_capture']:s['_inbox_capture']+8]=bytes.fromhex('3a07583c320758c9')
            for name in ('_badge_flash_on','_mention_beep'):m[s[name]]=0xC9
            string(m,s['_irc_nick'],'me');string(m,s['_channels'],'Server')
            string(m,s['_channels']+32,'#retro');m[s['_channels']+62]=1;m[s['_channel_count']]=2
            word(m,s['_cur_chan_ptr'],s['_channels']);m[s['_overlay_mode']]=modal
            if ignored:string(m,s['_ignore_list'],'Alice');m[s['_ignore_count']]=1
            string(m,0x5000,f':Alice!u@host {command} #retro :{text}')
            result=execute(m,f"ld hl,$5000\ncall {s['_parse_irc_message']}",extra,d,cpu,cycles=4000000)
            abi(result);assert result[0x5807]==expected
        m=sample(s,memory)
        for name in ('_badge_flash_on','_mention_beep'):m[s[name]]=0xC9
        string(m,s['_irc_nick'],'me');string(m,s['_channels'],'Server')
        string(m,s['_channels']+32,'#retro');m[s['_channels']+62]=1;m[s['_channel_count']]=2
        word(m,s['_cur_chan_ptr'],s['_channels']);m[s['_overlay_mode']]=3
        string(m,0x5000,':Alice!u@host prIvMsG #retro :Hola me, ñ! \x0304color')
        result=call(m,f"ld hl,$5000\ncall {s['_parse_irc_message']}")
        assert entries(result,s)==[formatted(b'Hola me, \x7f! color')]
        print('Parser: mention/ignore/NOTICE routing, modal capture and UTF-8/IRC-colour normalization PASS')


if __name__=='__main__':
    main()
