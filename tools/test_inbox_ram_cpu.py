#!/usr/bin/env python3
"""Execute the linked RAM copier with ROM/MMU mapping fixtures."""
import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import abi, execute, jump, load, string
from test_autologin_cpu import target_kind, overlay_entry


def word(m, address, value):
    m[address:address + 2] = value.to_bytes(2, 'little')


def fixture(m, s, kind):
    word(m, 0x581A, 0x5700)
    if kind == 'next':
        jump(m, s['nextreg_read'], 0x4300)
        jump(m, s['next_mmu1_write'], 0x4310)
        return '''
    ld a,17
    ret
    defs $4310-$,0
    push hl
    ld hl,($581A)
    ld (hl),a
    inc hl
    ld ($581A),hl
    pop hl
    ret
'''
    # PUSHPAGEB/POPPAGEB really leave/consume a word on the caller's stack.
    for address, target in ((0x3FF9,0x4300),(0x007C,0x4310),(0x3E87,0x4320),
                            (0x3E8A,0x4360),(0x3E9F,0x4390),(0x3E36,0x43C0)):
        jump(m, address, target)
    return '''
    ld a,($5810)
    inc a
    ld ($5810),a
    ret
    defs $4310-$,0
    ld a,($5811)
    inc a
    ld ($5811),a
    ret
    defs $4320-$,0
    ld ($5812),a
    ld hl,($581A)
    ld (hl),a
    inc hl
    ld ($581A),hl
    pop hl
    ld a,($5813)
    push af
    push hl
    ld a,($5812)
    ld ($5813),a
    ret
    defs $4360-$,0
    pop hl
    pop af
    ld ($5813),a
    push hl
    ret
    defs $4390-$,0
    cp $49
    jr nz,allocation_bad_tag
    ld a,($5814)
    ld b,a
    ld a,($5815)
    cp b
    jr z,allocation_bad_tag
    ld a,b
    inc a
    ld ($5814),a
    add a,$C2
    or a
    ret
allocation_bad_tag:
    scf
    ret
    defs $43C0-$,0
    ld hl,$5813
    cp (hl)
    ret z
    ld (hl),a
    push bc
    push de
    push hl
    ld hl,$2000
    ld de,0
    ld bc,4096
swap_page:
    ld a,(de)
    push af
    ld a,(hl)
    ld (de),a
    pop af
    ld (hl),a
    inc de
    inc hl
    dec bc
    ld a,b
    or c
    jr nz,swap_page
    pop hl
    pop de
    pop bc
    ret
'''


def allocation_error(s, memory, folder, size, directory, cpu):
    """Keep SPCTLK10 init, allocation and notification code linked and real."""
    moved = {'_inbox_offset', '_inbox_seek', '_inbox_error'}
    assert not moved.intersection(s), 'SPCTLK10 inbox helpers remain resident'
    literal = b'Inbox unavailable\0'
    resident = memory[s['__crt_org_code']:s['__data_compiler_tail']]
    assert literal not in resident, 'Inbox error literal remains resident'
    loaded = bytearray(memory)
    entry = overlay_entry(loaded, folder, s, 9, 1)
    assert literal in loaded[0x2000:0x2000 + size], 'SPCTLK10 lacks the complete Inbox error literal'
    for caller in ('direct-out', 'direct-held', 'trampoline'):
        m = bytearray(loaded)
        held = int(caller == 'direct-held')
        m[s['inbox_ram_page']] = 0
        m[s['_spxn_overlay_page']] = m[0x5813] = 0xD2
        m[s['_spxn_page_ready']] = 1
        word(m, s['_spxn_overlay_len'], size)
        m[s['_spxn_rom_held']] = held
        m[s['_inbox_flags']] = 8
        m[s['_status_bar_dirty']] = 0
        m[s['_inbox']:s['_inbox'] + 3] = bytes((3, 5, 1))
        m[s['_notif_enabled']] = 1
        m[s['_notif_timeout']] = 0
        m[s['_notif_buf']:s['_notif_buf'] + 64] = bytes([0xA5]) * 64
        m[s['_theme_attrs'] + 15] = 0x42
        # The public trampoline holds ROM during init; direct init also checks
        # allocation's own PAGEIN/PAGEOUT path when the caller holds no ROM.
        body = f"ld l,1\ncall {s['_overlay_call']}" if caller == 'trampoline' else f'call {entry}'
        result = execute(m, body, fixture(m, s, 'spectranext'), directory, cpu)
        abi(result)
        assert result[s['inbox_ram_page']] == result[0x5814] == 0
        assert result[s['_inbox_flags']] == 2, 'allocation failure lost INBOX_ERROR'
        assert result[s['_inbox']:s['_inbox'] + 3] == bytes(3)
        assert result[s['_status_bar_dirty']] == 1
        assert result[s['_notif_buf']:s['_notif_buf'] + len(literal)] == literal, 'SPCTLK10 error text did not reach notify'
        assert result[s['_notif_attr']] == 0x42 and result[s['_notif_timeout']] != 0
        assert result[0x5813] == result[s['_spxn_overlay_page']] == 0xD2
        assert int.from_bytes(result[s['_spxn_overlay_len']:s['_spxn_overlay_len'] + 2], 'little') == size
        assert result[s['_spxn_rom_held']] == held
        assert result[0x5810] == result[0x5811] == 1 - held
    print('Cartridge allocation error: real SPCTLK10 init, allocator, notify literal/attribute, error flags, ROM mapping and ABI PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    s, memory = load(args.folder)
    kind = target_kind(s)
    if kind == 'classic':
        print('Classic has no paged RAM backend: N/A')
        return
    cpu = 'z80n' if kind == 'next' else 'z80'
    with tempfile.TemporaryDirectory(prefix='inbox-ram-cpu-') as temporary:
        directory = Path(temporary)
        for row in range(13):
            for writing in (False,True):
                for callee in (False,True):
                    m=bytearray(memory)
                    if kind=='spectranext':
                        m[s['inbox_ram_page']]=0xC3
                        m[s['_spxn_rom_held']]=row&1
                        m[0x5813]=0xD2
                    offset,length=row*65,65
                    base=(0x2C00 if kind=='spectranext' else 0x2000)+offset
                    data=bytes((i*7+row)&255 for i in range(length))
                    m[base-1]=m[base+length]=0xAA
                    m[0x5000:0x5000+length]=data if writing else bytes(length)
                    m[base:base+length]=bytes(length) if writing else data
                    word(m,s['_esx_buf'],0x5000);word(m,s['_esx_count'],length)
                    word(m,s['_inbox_position'],offset)
                    if callee:
                        name='_inbox_write' if writing else '_inbox_read'
                        body=f'ld hl,65\npush hl\nld hl,$5000\npush hl\ncall {s[name]}'
                    else:
                        name='_inbox_ram_write' if writing else '_inbox_ram_read'
                        body=f'ld hl,{offset}\ncall {s[name]}'
                    result=execute(m,body,fixture(m,s,kind),directory,cpu)
                    abi(result)
                    target=base if writing else 0x5000
                    assert result[target:target+length]==data,(row,writing,callee)
                    assert result[base-1]==result[base+length]==0xAA
                    assert result[0x5700]==(0xC3 if kind=='spectranext' else 84)
                    assert int.from_bytes(result[s['_inbox_position']:s['_inbox_position']+2],'little')==offset+length
                    if kind=='spectranext':
                        assert result[0x5813]==0xD2
                        assert result[0x5810]==result[0x5811]==(0 if row&1 else 1)
                        assert result[s['_spxn_rom_held']]==row&1
                    else:assert result[0x5701]==17
        print('RAM copier: all 13 lines, callee/fastcall ABI, read/write guards, SP/IX/IY and prior mapping PASS')
        if kind == 'spectranext':
            atlas = (args.folder / 'SPECTALK.OVL').read_bytes()
            size = int.from_bytes(atlas[46:48], 'little')  # length in atlas entry 9 (SPCTLK10)
            allocation_error(s, memory, args.folder, size, directory, cpu)
            for available in (0,1):
                m=bytearray(memory)
                m[s['_spxn_overlay_page']]=0xD2;m[s['_spxn_rom_held']]=1
                m[0x5813],m[0x5815]=0xD2,available
                original=bytes((i*3+7)&255 for i in range(4096))
                m[0x2000:0x3000]=original
                m[:4096]=bytes([0xEE])*4096
                word(m,s['_spxn_overlay_len'],2000)
                result=execute(m,f"call {s['_inbox_ram_init']}\nld ($4200),hl",fixture(m,s,kind),directory,cpu,cycles=20000000)
                abi(result)
                assert result[0x4200]==available
                assert result[s['inbox_ram_page']]==(0xC3 if available else 0)
                assert result[0x5814]==available
                assert result[0x5813]==0xD2
                assert result[0x2000:0x3000]==original
                if available:
                    assert result[:3072]==original[:3072], 'startup code copy incomplete'
                    assert result[3072:4096]==bytes([0xEE])*1024, 'startup copy touched inbox data'
                    assert int.from_bytes(result[s['inbox_ram_code_len']:s['inbox_ram_code_len']+2],'little')==2000
                    m=bytearray(result);del m[65536:]
                    again=execute(m,f"call {s['_inbox_ram_init']}",fixture(m,s,kind),directory,cpu)
                    abi(again)
                    assert again[0x5814]==1,'reinitialization reserved a second page'
            print('Cartridge allocation: one tagged page, allocation failure and idempotent initialization PASS')
            m=bytearray(memory)
            overlay_entry(m,args.folder,s,9,2)
            m[s['inbox_ram_page']]=0xC3
            word(m,s['inbox_ram_code_len'],size)
            word(m,s['_spxn_overlay_len'],1000)
            m[s['_spxn_overlay_page']]=m[0x5813]=0xD2
            m[s['_spxn_page_ready']]=1
            string(m,0x5000,'#retro');string(m,0x5040,'Alice');string(m,0x5200,'me captured')
            word(m,s['_pkt_usr'],0x5040);word(m,s['_pkt_txt'],0x5200)
            m[s['_time_hour']],m[s['_time_minute']]=18,42
            extra=fixture(m,s,kind).split('    defs $43C0-$,0')[0]+"    defs $43C0-$,0\n    ld ($5813),a\n    ret\n"
            result=execute(m,f"ld hl,$5000\ncall {s['_inbox_capture']}",extra,directory,cpu,cycles=4000000)
            abi(result)
            assert result[s['_inbox']:s['_inbox']+3]==bytes((0,1,1))
            expected=b'18:42 #retro <Alice> me captured'
            assert result[0x2C01:0x2C01+len(expected)]==expected
            assert result[s['_spxn_overlay_page']]==0xD2
            assert int.from_bytes(result[s['_spxn_overlay_len']:s['_spxn_overlay_len']+2],'little')==1000
            assert result[s['_spxn_rom_held']]==0
            print('Cartridge capture: real overlay trampoline, private code/data page and cached-page restoration PASS')



if __name__ == '__main__':
    main()
