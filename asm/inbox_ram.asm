;; Volatile inbox slots: 13 x 65 bytes in one page, outside resident Spectrum RAM.
;; Foreground DI contract. Copies stay inside the 845-byte buffer; buffers are resident.
INCLUDE "../include/memory_map.inc"
SECTION bss_user
inbox_ram_writing:  defs 1
IFDEF SPECTALK_SPECTRANEXT
inbox_ram_page:     defs 1
inbox_ram_code_len: defs 2
_srvlog_page:       defs 1   ; server log page, 0 when the cartridge refused one
ENDIF

SECTION code_user
PUBLIC _inbox_ram_init
PUBLIC _inbox_ram_read
PUBLIC _inbox_read
PUBLIC _inbox_write
PUBLIC _inbox_ram_write
EXTERN _esx_buf
EXTERN _esx_count
EXTERN _inbox_position
EXTERN _inbox_sel
EXTERN _inbox_flags
IFDEF SPECTALK_NEXT
EXTERN nextreg_read      ; MMU1 helpers in next_overlay_loader.asm
EXTERN next_mmu1_write
ENDIF

IFDEF SPECTALK_SPECTRANEXT
PUBLIC _spxn_inbox_page
PUBLIC _srvlog_page
DEFC _spxn_inbox_page = inbox_ram_page
EXTERN _spxn_rom_held
EXTERN _spxn_overlay_page
EXTERN _spxn_overlay_len
EXTERN _overlay_slot
EXTERN _overlay_call
EXTERN _inbox_target
PUBLIC _inbox_capture

_inbox_ram_init:
    ld a,(inbox_ram_page)
    or a
    ld l,1
    ret nz
    push ix
    push iy
    ld a,(_spxn_rom_held)
    push af
    or a
    jr nz,inbox_reserve_mapped
    call SPXN_PAGEIN
inbox_reserve_mapped:
    ld a,(_spxn_overlay_page)
    call SPXN_PUSH_PAGE_B
    ld a,$49             ; nonzero owner tag; never take an occupied page
    call SPXN_RESERVE_PAGE
    jr c,inbox_reserve_done
    ld (inbox_ram_page),a
    ld hl,(_spxn_overlay_len)
    ld (inbox_ram_code_len),hl
    ; Startup-only copy: code below $2C00, screen buffer at $2C00..$2F4C.
    ld hl,MM_SPXN_PAGE_B
    ld (_esx_buf),hl
inbox_code_copy:
    ld hl,(_esx_buf)
    ld de,_overlay_slot
    ld bc,512
    ldir
    ld a,(inbox_ram_page)
    call SPXN_SET_PAGE_B
    ld hl,_overlay_slot
    ld de,(_esx_buf)
    ld bc,512
    ldir
    ld (_esx_buf),de
    ld a,(_spxn_overlay_page)
    call SPXN_SET_PAGE_B
    ld hl,(_esx_buf)
    ld a,h
    cp MM_SPXN_INBOX_BUF >> 8
    jr nz,inbox_code_copy
    ; Server log page; a refusal leaves 0 and server lines print as before.
    ld a,$49
    call SPXN_RESERVE_PAGE
    jr c,inbox_reserve_done
    ld (_srvlog_page),a
inbox_reserve_done:
    call SPXN_POP_PAGE_B
    pop af
    or a
    jr nz,inbox_reserve_return
    call SPXN_PAGEOUT
inbox_reserve_return:
    pop iy
    pop ix
    ld a,(inbox_ram_page)
    or a
    ld l,0
    ret z
    inc l
    ret
ELSE
_inbox_ram_init:
    ld l,1
    ret
ENDIF

IFDEF SPECTALK_SPECTRANEXT
; Split view controls (asm/spectalk_asm/45_split_view.asm) run from the same
; private SPCTLK10 copy, entries 5-8: toggling or refocusing the split while
; IRC owns the ring and rx_line loads nothing. Callers are never inside an
; overlay, as for the capture below. Without the page split view stays off
; (pane_split and pane_req remain 0), so only a toggle needs an answer.
PUBLIC _split_action, _split_toggle, _split_refresh, _split_end
EXTERN _channel_context_drain_wrap, _pane_split, _overlay_mode, _ui_err
; void split_end(void): the session is over. Nothing is drawn under a
; full-screen UI mode: reset_all_channels() leaves the panes to idle_poll.
_split_end:
    ld a,(_pane_split)
    or a
    ret z
    ld a,(_overlay_mode)
    or a
    ret nz
    ld l,8
    defb $01                ; ld bc,nn: skip the ld l,7
_split_toggle:
    ld l,7
; L = SPCTLK10 entry: 6 focus, 7 toggle, 8 off. A deferred wrap owns the
; live renderer: let it finish before the page is entered.
_split_action:
    push hl
    call _channel_context_drain_wrap
    pop de
    ld a,(inbox_ram_page)
    or a
    jr nz,inbox_private_call
    bit 0,e
    ret z
    ld hl,split_no_page
    jp _ui_err
split_no_page:
    defm "Split unavailable",0

_split_refresh:
    ld e,5
    defb $01                ; ld bc,nn: skip the ld e,4
PUBLIC _srvlog_replay
; Server log replay runs entry 4 of the same private SPCTLK10 copy.
_srvlog_replay:
    ld e,4
    jr inbox_private_call

; Parser capture must never reload the shared overlay or overwrite queued RX.
_inbox_capture:
    ld (_inbox_target),hl
    ld a,(_inbox_flags)
    and 2
    ret nz
    ld e,2
inbox_private_call:          ; E = SPCTLK10 entry in the Inbox page copy
    ld a,(inbox_ram_page)
    or a
    ret z
    ld a,(_spxn_overlay_page)
    push af
    ld hl,(_spxn_overlay_len)
    push hl
    ld a,(inbox_ram_page)
    ld (_spxn_overlay_page),a
    ld hl,(inbox_ram_code_len)
    ld (_spxn_overlay_len),hl
    ld l,e
    call _overlay_call
    pop hl
    ld (_spxn_overlay_len),hl
    pop af
    ld (_spxn_overlay_page),a
    ret
ENDIF

; C callee ABI: pop buffer/count once; both directions share one copier.
_inbox_read:
    xor a
    jr inbox_ram_args
_inbox_write:
    ld a,1
inbox_ram_args:
    ld (inbox_ram_writing),a
    pop af
    pop de
    pop bc
    push af
    ld (_esx_buf),de
    ld (_esx_count),bc
    jr inbox_ram_copy_saved

_inbox_ram_read:
    xor a
    jr inbox_ram_copy
_inbox_ram_write:
    ld a,1
inbox_ram_copy:
    ld (inbox_ram_writing),a
    ld (_inbox_position),hl
inbox_ram_copy_saved:
IFDEF SPECTALK_SPECTRANEXT
    push ix
    push iy
ENDIF
    di
IFDEF SPECTALK_SPECTRANEXT
    ld a,(_spxn_rom_held)
    push af
    or a
    jr nz,inbox_copy_mapped
    call SPXN_PAGEIN
inbox_copy_mapped:
    ld a,(_inbox_sel)
    or a
    ld a,(inbox_ram_page)
    jr z,inbox_copy_page
    ld a,(_srvlog_page)
inbox_copy_page:
    call SPXN_PUSH_PAGE_B
ELSE
    ld a,MM_NEXT_MMU1_REG
    call nextreg_read
    push af
    ld a,MM_NEXT_INBOX_PAGE ; one data page, outside all existing resources
    call next_mmu1_write
ENDIF
    ld hl,(_inbox_position)
IFDEF SPECTALK_SPECTRANEXT
    ld a,(_inbox_sel)
    or a
    ld de,MM_SPXN_INBOX_BUF
    jr z,inbox_copy_base
    ld d,MM_SPXN_SRVLOG_BUF >> 8 ; server log at the start of its own page
inbox_copy_base:
    add hl,de
ELSE
    ld a,(_inbox_sel)
    add a,a              ; 0 or 8: Inbox $2000..$234C, server log $2800..$2B4C
    or $20
    or h
    ld h,a
ENDIF
    ld de,(_esx_buf)
    ld bc,(_esx_count)
    ld a,(inbox_ram_writing)
    or a
    jr z,inbox_copy_ready
    ex de,hl
inbox_copy_ready:
    ld a,b
    or c
    jr z,inbox_copy_done
    ldir
inbox_copy_done:
IFDEF SPECTALK_SPECTRANEXT
    call SPXN_POP_PAGE_B
    pop af
    or a
    jr nz,inbox_copy_return
    call SPXN_PAGEOUT
ELSE
    pop af
    call next_mmu1_write
ENDIF
inbox_copy_return:
IFDEF SPECTALK_SPECTRANEXT
    pop iy
    pop ix
ENDIF
    ld hl,(_inbox_position)
    ld de,(_esx_count)
    add hl,de
    ld (_inbox_position),hl
    ld l,1
    ret
