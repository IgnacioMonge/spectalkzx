;; overlay_entry8.asm -- IRC bookmark selector with Classic ESP setup or Spectranext DAT preload.

SECTION code_user

EXTERN _bookmarks_render_ovl
EXTERN _bookmarks_rows_ovl
EXTERN _bookmarks_list_ovl
EXTERN _bookmarks_delete_ovl
EXTERN _bookmarks_cursor_ovl

IFDEF SPECTALK_NEXT
    defc OVL8_CAT = 0
ELSE
IFDEF SPECTALK_SPECTRANEXT
    defc OVL8_CAT = 2
ELSE
    defc OVL8_CAT = 1
ENDIF
ENDIF

IF OVL8_CAT == 1
EXTERN _classic_esp_init_ovl
    dw 7
ELSE
    dw 6
ENDIF
    dw _bookmarks_render_ovl
    dw _bookmarks_rows_ovl
    dw _bookmarks_list_ovl
    dw _bookmarks_delete_ovl
    dw _bookmarks_cursor_ovl
IF OVL8_CAT == 2
    dw cat_cache_fill
ELSE
    dw ovl8_none                ; reserved entry on Classic and native Next
ENDIF
IF OVL8_CAT == 1
    dw _classic_esp_init_ovl
ENDIF
IF OVL8_CAT != 2
ovl8_none:
    ret
ENDIF
IF OVL8_CAT == 2

INCLUDE "../include/memory_map.inc"
EXTERN _srvlog_page, _cat_page, _dat_open, _esx_fseek_set, _esx_fread, _esx_fclose
EXTERN _esx_buf, _esx_count, _esx_result, _esx_handle, _rx_line
EXTERN _inbox_sel, _inbox_position, _inbox_write
defc CAT_CHUNK = 512

; Entry 5, Spectranext once SPCTLK10 reserved the SRAM pages: copy
; SPECTALK.DAT bytes MM_SPXN_CAT_DAT.. (the message catalog,
; tools/msg_catalog.py, and the command tables, tools/cmd_table.py) to the
; free tail of the server log page, DAT offset o at MM_SPXN_CAT_HI * 256 + o,
; through rx_line, which is idle before the first connection, and the
; resident row copier. Then publish the page in _cat_page so that cat_fetch
; reads it. Without that page, or after a short read, catalog strings stay
; empty and command pages come from the DAT. These XFS entries do not use the
; directory scratch, so the input cache that backs it up stays valid.
cat_cache_fill:
    ld a, (_srvlog_page)
    or a
    ret z
    call _dat_open
    ld a, (_esx_handle)
    or a
    ret z
    ld hl, MM_SPXN_CAT_DAT
    call _esx_fseek_set
    dec l
    jr nz, cat_fill_end
    ld a, MM_SRVLOG_SEL
    ld (_inbox_sel), a
    ld hl, MM_SPXN_CAT_HI * 256 + MM_SPXN_CAT_DAT - MM_SPXN_SRVLOG_BUF
    ld (_inbox_position), hl
    ld b, MM_SPXN_CAT_SIZE / CAT_CHUNK
cat_fill_chunk:
    push bc
    ld hl, _rx_line
    ld (_esx_buf), hl
    ld hl, CAT_CHUNK
    ld (_esx_count), hl
    call _esx_fread
    ld hl, (_esx_result)
    ld de, -CAT_CHUNK
    add hl, de
    ld a, h
    or l
    jr nz, cat_fill_short
    ld hl, CAT_CHUNK
    push hl
    ld hl, _rx_line
    push hl
    call _inbox_write           ; callee: appends at _inbox_position
    pop bc
    djnz cat_fill_chunk
    ld a, (_srvlog_page)
    ld (_cat_page), a
    push bc
cat_fill_short:
    pop bc
    xor a
    ld (_inbox_sel), a
cat_fill_end:
    jp _esx_fclose
ENDIF
