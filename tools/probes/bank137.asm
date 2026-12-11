; BANK137: do the 128K banks 1/3/4/6/7 and the divMMC banks 5..15 keep their
; contents across esxDOS file I/O and the NMI browser? Standalone diagnostic,
; not linked into SpecTalkZX; built by tools/build_bank137.py.
;
; DI throughout. Code, data and stack stay below $C000 (the build checks the
; end address). The ROM font at $3D00 is read only with $E3 = 0, and every
; routine returns with $7FFD = $10 and $E3 = 0, like SpecTalkZX.
; Keys: F fill, V verify, E esxDOS I/O. Every key adds a numbered line to the
; on-screen log, so one photo shows the order. A verify line has one status
; per bank (O ok, X data changed, S signature or NMI bank lost, # both) and
; the first eight bytes of up to six changed banks are dumped below the log.

        ORG $8000

; Same values as include/memory_map.inc (checked by tools/build_bank137.py).
MM_128_PORT_NORMAL  EQU $10
MM_DMC_PORT_ESX     EQU $83
MM_DMC_PORT_ALIAS7  EQU $87
MM_DMC_PORT_DATA    EQU $8F
MM_DMC_SIG_ADDR     EQU $3DE0
MM_DMC_SIG0         EQU $4249
MM_DMC_SIG1         EQU $5A58
MM_DMC_NMI_BANK     EQU $3DF9

PORT128     EQU $7FFD
SRC         EQU $A800           ; 2 KiB written to the SD
BUF         EQU $A000           ; 2 KiB read back
LOG_TOP     EQU 4               ; log rows 4..15
LOG_END     EQU 16
DET_TOP     EQU 16              ; dump rows 16..21
DET_MAX     EQU 6

start:
        di
        ld sp,$BFF0
        ; SpecTalkZX keeps its input cache in the printer buffer, BANKM
        ; ($5B5C) included: spaces in $5B00..$5B7F, zeros after.
        ld hl,$5B00
        ld b,128
.cache: ld (hl),' '
        inc hl
        djnz .cache
.zero:  ld (hl),b
        inc l
        jr nz,.zero
        ld a,MM_128_PORT_NORMAL
        ld bc,PORT128
        out (c),a
        xor a
        out ($E3),a
        ld a,7
        out ($FE),a
        ld hl,$4000
        ld de,$4001
        ld bc,$1800
        ld (hl),l
        ldir
        ld (hl),$38
        ld bc,$02FF
        ldir
        call detect128
        call detectdmc
        call header
main:
        call getkey
        ld hl,main
        push hl
        cp 'F'
        jp z,do_fill
        cp 'V'
        jp z,do_verify
        jp do_esx

; --- detection -------------------------------------------------------------

; has128 = 1 when banks 0, 1, 3, 4, 6 and 7 each keep their own marker at
; $C000 (48K, locked paging or aliased banks fail).
detect128:
        ld bc,PORT128
        ld hl,banks_probe
.write: ld a,(hl)
        cp $FF
        jr z,.read0
        or MM_128_PORT_NORMAL
        out (c),a
        add a,$90
        ld ($C000),a
        inc hl
        jr .write
.read0: ld hl,banks_probe
.read:  ld a,(hl)
        cp $FF
        jr z,.yes
        or MM_128_PORT_NORMAL
        out (c),a
        add a,$90
        ld e,a
        ld a,($C000)
        cp e
        jr nz,.no
        inc hl
        jr .read
.yes:   ld a,1
        jr .set
.no:    xor a
.set:   ld (has128),a
        ld a,MM_128_PORT_NORMAL
        out (c),a
        ret

; dmckib = 128, 64, 32 or 0, with the alias test of SpecTalkZX's
; _dmc_bank_init: a byte written through bank 15 must stay invisible through
; bank 3 (32 KiB) and bank 7 (64 KiB) and must read back (no RAM: ROM).
detectdmc:
        ld a,MM_DMC_PORT_ESX
        call dpeek
        ld b,a
        ld a,MM_DMC_PORT_ALIAS7
        call dpeek
        ld c,a
        ld a,b
        cpl
        cp c
        jr nz,.mark
        ld a,b
        xor $0F
.mark:  ld e,a
        ld a,MM_DMC_PORT_DATA
        out ($E3),a
        ld a,e
        ld (MM_DMC_SIG_ADDR),a
        ld a,MM_DMC_PORT_ESX
        call dpeek
        ld d,b
        cp b
        ld l,32
        jr nz,.alias
        ld a,MM_DMC_PORT_ALIAS7
        call dpeek
        ld d,c
        cp c
        ld l,64
        jr nz,.alias
        ld a,MM_DMC_PORT_DATA
        call dpeek
        cp e
        ld l,128
        jr z,.done
        ld l,0
        jr .done
.alias: ld a,MM_DMC_PORT_DATA
        out ($E3),a
        ld a,d
        ld (MM_DMC_SIG_ADDR),a  ; same physical byte: restore it
.done:  ld a,l
        ld (dmckib),a
        xor a
        out ($E3),a
        ret

dpeek:  out ($E3),a
        ld a,(MM_DMC_SIG_ADDR)
        ret

; --- patterns --------------------------------------------------------------

; A = bank -> A = bank * $11 (destroys E). 128K banks use it XOR $A5.
seed:   ld e,a
        rlca
        rlca
        rlca
        rlca
        or e
        ret

page128:                        ; D = bank
        ld a,d
        or MM_128_PORT_NORMAL
        push bc
        ld bc,PORT128
        out (c),a
        pop bc
        ret

unpage128:
        push bc
        ld bc,PORT128
        ld a,MM_128_PORT_NORMAL
        out (c),a
        pop bc
        ret

copy8:                          ; HL -> dump, 8 bytes; keeps BC and DE
        push de
        push bc
        ld de,dump
        ld bc,8
        ldir
        pop bc
        pop de
        ret

fill128:                        ; D = bank: $C000..$FFFF = H ^ L ^ seed
        ld a,d
        call seed
        xor $A5
        ld c,a
        call page128
        ld hl,$C000
.loop:  ld a,h
        xor l
        xor c
        ld (hl),a
        inc hl
        ld a,h
        or l
        jr nz,.loop
        jr unpage128

check128:                       ; D = bank -> HL = 0 or first bad address; dump
        call page128
        ld hl,$C000
        call copy8
        ld a,d
        call seed
        xor $A5
        ld c,a
        ld hl,$C000
.loop:  ld a,h
        xor l
        xor c
        cp (hl)
        jr nz,unpage128
        inc hl
        ld a,h
        or l
        jr nz,.loop
        jr unpage128

filldmc:                        ; D = bank: $2000..$3DDF, then signature and NMI bank
        ld a,d
        call seed
        ld c,a
        ld a,d
        or $80
        out ($E3),a
        ld hl,$2000
.loop:  ld a,h
        xor l
        xor c
        ld (hl),a
        inc hl
        ld a,h
        cp $3D
        jr nz,.loop
        ld a,l
        cp $E0
        jr nz,.loop
        ld hl,MM_DMC_SIG0
        ld (MM_DMC_SIG_ADDR),hl
        ld hl,MM_DMC_SIG1
        ld (MM_DMC_SIG_ADDR + 2),hl
        ld a,d
        ld (MM_DMC_NMI_BANK),a
        xor a
        out ($E3),a
        ret

; D = bank -> HL = 0 or first bad data address, C = 1 when the signature or
; the NMI bank byte is lost (checked even when the data is not), dump.
checkdmc:
        ld a,d
        or $80
        out ($E3),a
        ld hl,$2000
        call copy8
        ld a,d
        call seed
        ld c,a
        ld hl,$2000
.loop:  ld a,h
        xor l
        xor c
        cp (hl)
        jr nz,.data
        inc hl
        ld a,h
        cp $3D
        jr nz,.loop
        ld a,l
        cp $E0
        jr nz,.loop
        ld hl,0
.data:  ld (bad),hl
        ld c,0
        ld hl,MM_DMC_SIG_ADDR
        ld a,(hl)
        cp MM_DMC_SIG0 & $FF
        jr nz,.sig
        inc hl
        ld a,(hl)
        cp MM_DMC_SIG0 >> 8
        jr nz,.sig
        inc hl
        ld a,(hl)
        cp MM_DMC_SIG1 & $FF
        jr nz,.sig
        inc hl
        ld a,(hl)
        cp MM_DMC_SIG1 >> 8
        jr nz,.sig
        ld a,(MM_DMC_NMI_BANK)
        cp d
        jr z,.out
.sig:   inc c
.out:   xor a
        out ($E3),a
        ld hl,(bad)
        ret

; --- actions ---------------------------------------------------------------

do_fill:
        call new_line
        ld hl,s_fill
        call logs
        ld a,(has128)
        or a
        jr z,.dmc
        ld hl,banks_cache
.b128:  ld a,(hl)
        or a
        jr z,.dmc
        ld d,a
        push hl
        call fill128
        pop hl
        inc hl
        jr .b128
.dmc:   ld a,(dmckib)
        cp 128
        ret nz
        ld d,5
.bdmc:  call filldmc
        inc d
        ld a,d
        cp 16
        jr nz,.bdmc
        ret

do_verify:
        call new_line
        ld hl,s_vb
        call logs
        xor a
        ld (det_n),a
        ld a,'B'
        ld (pfx),a
        ld a,(has128)
        or a
        jr nz,.b
        ld a,'-'
        call logc
        jr .d
.b:     ld hl,banks_cache
.bl:    ld a,(hl)
        or a
        jr z,.d
        ld d,a
        push hl
        call check128
        ld a,h
        or l
        ld a,'O'
        jr z,.bs
        ld a,'X'
.bs:    call status
        pop hl
        inc hl
        jr .bl
.d:     ld hl,s_d
        call logs
        ld a,'D'
        ld (pfx),a
        ld a,(dmckib)
        cp 128
        jr z,.dd
        ld a,'-'
        call logc
        jr show_detail
.dd:    ld d,5
.dl:    call checkdmc
        ld a,h
        or l
        jr z,.dok
        ld a,c
        or a
        ld a,'X'
        jr z,.ds
        ld a,'#'
        jr .ds
.dok:   ld a,c
        or a
        ld a,'O'
        jr z,.ds
        ld a,'S'
.ds:    call status
        inc d
        ld a,d
        cp 16
        jr nz,.dl
        ; fall through

show_detail:                    ; rows DET_TOP..: prefix, bank, first 8 bytes
        ld b,DET_TOP
.clear: push bc
        ld c,0
        ld hl,s_blank32
        call print_at
        pop bc
        inc b
        ld a,b
        cp DET_TOP + DET_MAX
        jr nz,.clear
        ld a,(det_n)
        or a
        ret z
        ld hl,det
        ld b,DET_TOP
.entry: push af
        push bc
        ld c,0
        call at
        ld a,(hl)
        call putc
        inc hl
        ld a,(hl)
        inc hl
        call putdec
        ld c,8
.byte:  ld a,' '
        call putc
        ld a,(hl)
        inc hl
        call puthex8
        dec c
        jr nz,.byte
        pop bc
        inc b
        pop af
        dec a
        jr nz,.entry
        ret

; A = status character, D = bank: log it and, unless 'O', keep (pfx), the
; bank and the dump for show_detail. Keeps BC, DE and HL.
status:
        call logc
        cp 'O'
        ret z
        push de
        push hl
        push bc
        ld e,d
        ld a,(det_n)
        cp DET_MAX
        jr nc,.done
        ld c,a
        inc a
        ld (det_n),a
        ld a,c
        add a,a
        ld c,a
        add a,a
        add a,a
        add a,c                 ; 10 bytes per entry
        ld c,a
        ld b,0
        ld hl,det
        add hl,bc
        ld a,(pfx)
        ld (hl),a
        inc hl
        ld (hl),e
        inc hl
        ex de,hl
        ld hl,dump
        ld bc,8
        ldir
.done:  pop bc
        pop hl
        pop de
        ret

; Create BANK137.BIN in the current directory, write 2 KiB, close, reopen,
; read it back, compare, close and delete it.
do_esx:
        ld hl,SRC
.src:   ld a,h
        xor l
        ld (hl),a
        inc hl
        ld a,h
        cp (SRC + 2048) >> 8
        jr nz,.src
        ld a,1
        ld (step),a
        ld b,$0E                ; FA_WRITE | FA_CREATE_AL
        call esx_open
        jr c,.err
        call next_step          ; 2
        ld a,(fh)
        ld ix,SRC
        ld bc,2048
        rst 8
        db $9E                  ; F_WRITE
        jr c,.err
        call next_step          ; 3
        call esx_close
        jr c,.err
        call next_step          ; 4
        ld b,$01                ; FA_READ
        call esx_open
        jr c,.err
        call next_step          ; 5
        ld a,(fh)
        ld ix,BUF
        ld bc,2048
        rst 8
        db $9D                  ; F_READ
        jr c,.err
        call next_step          ; 6
        ld hl,SRC
        ld de,BUF
        ld bc,2048
.cmp:   ld a,(de)
        cpi
        jr nz,.diff
        inc de
        jp pe,.cmp
        call next_step          ; 7
        call esx_close
        jr c,.err
        call next_step          ; 8
        ld a,'*'
        ld ix,path
        ld hl,path
        rst 8
        db $AD                  ; F_UNLINK
        jr c,.err
        call new_line
        ld hl,s_esx_ok
        jp logs
.diff:  ld a,$EE
.err:   push af
        call new_line
        ld hl,s_esx_err
        call logs
        ld de,(cur_de)
        ld a,(step)
        call putnib
        ld a,' '
        call putc
        pop af
        jp puthex8

esx_open:                       ; B = mode -> CF on error, (fh)
        ld a,'*'
        ld ix,path
        ld hl,path
        rst 8
        db $9A                  ; F_OPEN
        ld (fh),a
        ret

esx_close:
        ld a,(fh)
        rst 8
        db $9B                  ; F_CLOSE
        ret

next_step:
        ld hl,step
        inc (hl)
        ret

; --- screen ----------------------------------------------------------------

header:
        ld bc,0
        ld hl,s_title
        call print_at
        ld bc,1 << 8
        ld hl,s_128
        call print_at
        ld a,(has128)
        or a
        ld hl,s_yes
        jr nz,.p128
        ld hl,s_no
.p128:  call print
        ld hl,s_div
        call print
        ld a,(dmckib)
        ld hl,s_none
        or a
        jr z,.pdiv
        ld hl,s_32k
        cp 32
        jr z,.pdiv
        ld hl,s_64k
        cp 64
        jr z,.pdiv
        ld hl,s_128k
.pdiv:  call print
        ld bc,2 << 8
        ld hl,s_keys
        call print_at
        ld bc,3 << 8
        ld hl,s_legend
        call print_at
        ld bc,22 << 8
        ld hl,s_seq1
        call print_at
        ld bc,23 << 8
        ld hl,s_seq2
        jp print_at

new_line:                       ; next log row, "n "; cursor in cur_de
        ld a,(log_row)
        ld b,a
        inc a
        cp LOG_END
        jr c,.keep
        ld a,LOG_TOP
.keep:  ld (log_row),a
        push bc
        ld c,0
        ld hl,s_blank32
        call print_at
        pop bc
        ld c,0
        call at
        ld a,(nact)
        inc a
        ld (nact),a
        call putnib
        ld a,' '
        call putc
        ld (cur_de),de
        ret

logs:                           ; HL = text at the log cursor
        ld a,(hl)
        or a
        ret z
        call logc
        inc hl
        jr logs

logc:                           ; A = character at the log cursor; keeps all but F
        push de
        push af
        ld de,(cur_de)
        call putc
        ld (cur_de),de
        pop af
        pop de
        ret

at:                             ; B = row, C = column -> DE = screen cell
        ld a,b
        and $18
        or $40
        ld d,a
        ld a,b
        and 7
        rrca
        rrca
        rrca
        or c
        ld e,a
        ret

print_at:
        call at
print:                          ; HL = text, DE = cell; HL ends on the NUL
        ld a,(hl)
        or a
        ret z
        call putc
        inc hl
        jr print

putc:                           ; A = character, DE = cell; E advances
        push hl
        push bc
        push de
        ld l,a
        ld h,0
        add hl,hl
        add hl,hl
        add hl,hl
        ld bc,$3C00
        add hl,bc
        ld b,8
.row:   ld a,(hl)
        ld (de),a
        inc hl
        inc d
        djnz .row
        pop de
        inc e
        pop bc
        pop hl
        ret

putdec:                         ; A = 0..15
        cp 10
        jr c,.one
        sub 10
        push af
        ld a,'1'
        call putc
        pop af
.one:   add a,'0'
        jr putc

puthex8:
        push af
        rrca
        rrca
        rrca
        rrca
        call putnib
        pop af
putnib: and $0F
        add a,'0'
        cp '9' + 1
        jr c,putc
        add a,7
        jr putc

getkey:                         ; wait for no key, then F, E or V
.rel:   xor a
        in a,($FE)
        cpl
        and $1F
        jr nz,.rel
.poll:  ld a,$FD
        in a,($FE)
        bit 3,a
        ld a,'F'
        ret z
        ld a,$FB
        in a,($FE)
        bit 2,a
        ld a,'E'
        ret z
        ld a,$FE
        in a,($FE)
        bit 4,a
        ld a,'V'
        ret z
        jr .poll

; --- data ------------------------------------------------------------------

banks_probe:    db 0, 1, 3, 4, 6, 7, $FF
banks_cache:    db 1, 3, 4, 6, 7, 0
path:           db "BANK137.BIN", 0
s_title:        db "BANK137 128K+DIVMMC DIAG v2", 0
s_128:          db "128K:", 0
s_yes:          db "YES", 0
s_no:           db "NO", 0
s_div:          db "  DIVMMC:", 0
s_none:         db "NONE", 0
s_32k:          db "32K", 0
s_64k:          db "64K", 0
s_128k:         db "128K", 0
s_keys:         db "F FILL  V VERIFY  E ESX I/O", 0
s_legend:       db "O OK X DATA S SIG # BOTH", 0
s_seq1:         db "F V E V  NMI V  NMI+DIR V  E V", 0
s_seq2:         db "1ST NMI: EXIT AT ONCE. PHOTO", 0
s_fill:         db "FILL", 0
s_vb:           db "V B:", 0
s_d:            db " D:", 0
s_esx_ok:       db "ESX OK", 0
s_esx_err:      db "ESX ERR ", 0
s_blank32:      db "                                ", 0

has128:         db 0
dmckib:         db 0
log_row:        db LOG_TOP
nact:           db 0
cur_de:         dw 0
pfx:            db 0
det_n:          db 0
bad:            dw 0
fh:             db 0
step:           db 0
dump:           ds 8
det:            ds 10 * DET_MAX
end:
