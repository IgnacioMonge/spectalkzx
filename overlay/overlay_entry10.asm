IFDEF SPECTALK_NEXT
    defc SPECTALK_PAGED_INBOX = 1
ELSE
IFDEF SPECTALK_SPECTRANEXT
    defc SPECTALK_PAGED_INBOX = 1
ELSE
    defc SPECTALK_PAGED_INBOX = 0
ENDIF
ENDIF
INCLUDE "../include/memory_map.inc"
SECTION code_user
EXTERN _inbox_render_ovl
IFDEF SPECTALK_CLASSIC128
EXTERN _inbox_reset
ELSE
EXTERN _inbox_init
ENDIF
EXTERN _srvlog_replay_ovl
IFDEF SPECTALK_SPECTRANEXT
    dw 9
ELSE
    dw 5
ENDIF
    dw _inbox_render_ovl
IFDEF SPECTALK_CLASSIC128
    dw inbox_init_128
ELSE
    dw _inbox_init
ENDIF

IF SPECTALK_PAGED_INBOX
EXTERN _inbox_capture_entry
    dw _inbox_capture_entry
ELSE
    dw capture_reserved_stub
ENDIF
IFDEF SPECTALK_SPECTRANEXT
    dw settings_reserved_stub
ELSE
EXTERN _local_setting_cmd_ovl
    dw _local_setting_cmd_ovl
ENDIF
    dw _srvlog_replay_ovl
IFDEF SPECTALK_SPECTRANEXT
; Split view controls (overlay/split_ovl.asm), run only from the Inbox page
; copy: asm/inbox_ram.asm passes 6 (focus) and 7 (toggle) straight through.
EXTERN split_page_refresh, split_page_focus, split_page_toggle, split_page_off
    dw split_page_refresh
    dw split_page_focus
    dw split_page_toggle
    dw split_page_off
settings_reserved_stub:
    ret
ENDIF

IF !SPECTALK_PAGED_INBOX
capture_reserved_stub:
    ret
IFDEF SPECTALK_CLASSIC128
inbox_init_128:
    jp _inbox_reset
ENDIF

IFDEF SPECTALK_CLASSIC48
; Cold 48K only. Prove banks 11..15 distinct before claiming their RAM.
PUBLIC _dmc_bank_init
EXTERN _dmc_bank_ok, dmc_claim_range
_dmc_bank_init:
    xor a
    ld (_dmc_bank_ok),a
    ld b,MM_DMC_PORT_OVL_A
    ld c,MM_DMC_PORT_DATA+1
    call dmc_claim_range
    ret c
    inc a
    ld (_dmc_bank_ok),a
    ret
ENDIF
ENDIF

; Move retained Inbox rows upward, preserving their bitmap and attributes.
; L = discarded rows (1..12); only screen rows 6..18 are touched. DI stays set.
PUBLIC _inbox_scroll_rows
EXTERN _compute_screen_base
EXTERN _compute_attr_base
_inbox_scroll_rows:
    ld b,l
    ld c,6
inbox_scroll_row:
    ld a,b
    add a,c
    cp 19
    ret nc
    push bc
    call _compute_attr_base
    push hl
    ld a,c
    call _compute_attr_base
    ex de,hl
    pop hl
    ld bc,32
    ldir
    pop bc
    push bc
    ld a,b
    add a,c
    call _compute_screen_base
    ex de,hl
    ld a,c
    call _compute_screen_base
    ex de,hl
    ld a,8
inbox_scroll_scan:
    push af
    push hl
    push de
    ld bc,32
    ldir
    pop de
    pop hl
    inc d
    inc h
    pop af
    dec a
    jr nz,inbox_scroll_scan
    pop bc
    inc c
    jr inbox_scroll_row
