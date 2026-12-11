;; overlay_entry4.asm — Entry table for SPCTLK4.OVL
SECTION code_user
PUBLIC _status_render_ovl
EXTERN _save_config_ovl
IFDEF SPECTALK_SPECTRANEXT
EXTERN _bookmarks_apply_ovl
EXTERN _bookmarks_save_ovl
ENDIF
EXTERN _overlay_slot
EXTERN _overlay_mode
EXTERN _K_CHANNELS
PUBLIC _cfg_put
PUBLIC _cfg_kv
PUBLIC _cfg_put_autojoin
PUBLIC _cfg_put_friends
PUBLIC _cfg_put_ignores
IFDEF SPECTALK_SPECTRANEXT
    dw 4                      ; entry_count = 4
    dw _status_render_ovl     ; entry 0 → status
    dw _save_config_ovl       ; entry 1 → config save
    dw _bookmarks_apply_ovl   ; entry 2
    dw _bookmarks_save_ovl    ; entry 3
ELSE
    dw 2                      ; entry_count = 2
    dw _status_render_ovl     ; entry 0 → status
    dw _save_config_ovl       ; entry 1 → config save
ENDIF

; Status private ABI: C=row, DE=next NUL-terminated label, HL=value.
; All scratch is overlay-local; reinitialize it on every entry (Next persists).
EXTERN _overlay_header
EXTERN _print_str64
EXTERN _theme_attrs
EXTERN _irc_nick
EXTERN _irc_server
EXTERN _network_name
EXTERN _connection_state
EXTERN _ping_latency
EXTERN _uptime_minutes
EXTERN _u16_to_dec
EXTERN _notif_center
EXTERN _S_ANYKEY
EXTERN _overlay_rx_release
_status_render_ovl:
    push ix
    ld hl, ovl4_status_title
    call _overlay_header
    ld c, l
    ld de, ovl4_status_labels
    ld hl, _irc_nick
    call ovl4_status_nonempty
    call ovl4_status_row
    ld hl, ovl4_status_dash
    ld a, (_connection_state)
    cp 2
    jr c, ovl4_status_server
    ld hl, _irc_server
ovl4_status_server:
    call ovl4_status_row
    ld hl, _network_name
    call ovl4_status_nonempty
    call ovl4_status_row
    ld a, (_connection_state)
    ld hl, ovl4_status_ready
    cp 3
    jr z, ovl4_status_state
    ld hl, ovl4_status_tcp
    cp 2
    jr z, ovl4_status_state
    ld hl, ovl4_status_wifi
    dec a
    jr z, ovl4_status_state
    ld hl, ovl4_status_offline
ovl4_status_state:
    call ovl4_status_row
    ld hl, ovl4_status_dash
    ld a, (_connection_state)
    cp 2
    jr c, ovl4_status_latency
    ld a, (_ping_latency)
    ld hl, ovl4_status_good
    or a
    jr z, ovl4_status_latency
    ld hl, ovl4_status_medium
    dec a
    jr z, ovl4_status_latency
    ld hl, ovl4_status_high
ovl4_status_latency:
    call ovl4_status_row

    push bc
    push de
    ld hl, (_uptime_minutes)
    ld de, 0
    ld bc, -60
ovl4_status_hours:
    add hl, bc
    jr nc, ovl4_status_minutes
    inc de
    jr ovl4_status_hours
ovl4_status_minutes:
    or a
    sbc hl, bc
    push hl                   ; minute remainder
    push de                   ; hours
    ld hl, ovl4_status_uptime
    push hl
    call _u16_to_dec
    ld (hl), 'h'
    inc hl
    ld (hl), ' '
    inc hl
    pop de
    ld a, e
    push af
    inc sp
    push hl
    call _fast_u8_to_str
    inc hl
    ld (hl), 'm'
    inc hl
    ld (hl), 0
    pop de
    pop bc
    ld hl, ovl4_status_uptime
    call ovl4_status_row

    inc c                     ; blank line before Channels:
    push bc
    ld b, 2
    ld a, (_theme_attrs + 11)
    call ovl4_status_print
    pop bc
    inc c
    push bc                   ; first row for both columns
    ld ix, _channels
    ld b, '0'
    ld d, 2
ovl4_status_channels:
    bit 0, (ix+30)
    jr z, ovl4_status_next_channel
    ld a, b
    ld (ovl4_status_index + 1), a
    push bc
    push de
    ld b, d
    ld de, ovl4_status_index
    ld a, (_theme_attrs + 11)
    call ovl4_status_print
    pop de
    pop bc
    push bc
    push de
    ld a, (_theme_attrs + 2)
    bit 1, (ix+30)
    jr z, ovl4_status_channel_attr
    ld a, (_theme_attrs + 12)
ovl4_status_channel_attr:
    ld b, d
    inc b
    inc b
    inc b
    inc b
    push ix
    pop de
    call ovl4_status_print
    pop de
    pop bc
    inc c
ovl4_status_next_channel:
    push bc
    ld bc, 32
    add ix, bc
    pop bc
    inc b
    ld a, b
    cp '5'
    jr nz, ovl4_status_channel_end
    ld d, 33
    pop hl
    push hl
    ld c, l
ovl4_status_channel_end:
    cp ':'
    jr nz, ovl4_status_channels
    pop hl
    ld a, (_theme_attrs + 9)
    push af
    inc sp
    ld hl, _S_ANYKEY
    push hl
    call _notif_center
    pop hl
    inc sp
    pop ix
    jp _overlay_rx_release

ovl4_status_nonempty:
    ld a, (hl)
    or a
    ret nz
    ld hl, ovl4_status_dash
    ret

ovl4_status_row:
    push bc
    push hl
    push de
    ld b, 2
    ld a, (_theme_attrs + 11)
    call ovl4_status_print
    pop hl
ovl4_status_label_end:
    ld a, (hl)
    inc hl
    or a
    jr nz, ovl4_status_label_end
    ex de, hl
    pop hl
    pop bc
    push bc
    push de
    ex de, hl
    ld b, 11
    ld a, (_theme_attrs + 2)
    call ovl4_status_print
    pop de
    pop bc
    inc c
    ret

; A=attribute, DE=string, B=column, C=row. Callee consumes five arg bytes.
ovl4_status_print:
    push af
    inc sp
    push de
    push bc
    call _print_str64
    ret

ovl4_status_title:   defb "Status", 0
ovl4_status_labels:
    defb "Nick:", 0, "Server:", 0, "Network:", 0, "State:", 0
    defb "Latency:", 0, "Uptime:", 0, "Channels:", 0
ovl4_status_dash:    defb "-", 0
ovl4_status_ready:   defb "IRC ready", 0
ovl4_status_tcp:     defb "TCP", 0
ovl4_status_wifi:    defb "WiFi OK", 0
ovl4_status_offline: defb "Offline", 0
ovl4_status_good:    defb "Good", 0
ovl4_status_medium:  defb "Medium", 0
ovl4_status_high:    defb "High", 0
ovl4_status_index:   defb " 0.", 0
ovl4_status_uptime:  defs 12

; Local SPCTLK4 config-save helpers. They keep the former resident ABI.
; char *cfg_put(char *p, const char *s) __z88dk_callee
_cfg_put:
    pop bc
    pop de
    pop hl
    push bc
    ex de, hl
ovl4_cfg_put_loop:
    ld a, (de)
    inc de
    or a
    ret z
    call ovl4_put_a_hl
    jr ovl4_cfg_put_loop

; A=byte, HL=destination. Flush a full chunk before storing the next byte.
; DE stays live across file I/O for string/CSV callers.
ovl4_put_a_hl:
    ld bc, _overlay_slot + 512
    or a
    sbc hl, bc
    add hl, bc
    jr c, ovl4_put_store
    push af
    push de
    call _cfg_flush
    pop de
    pop af
ovl4_put_store:
    ld (hl), a
    inc hl
    ret

PUBLIC _cfg_flush
PUBLIC _cfg_failed
EXTERN _esx_buf
EXTERN _esx_count
EXTERN _storage_write_chunk
_cfg_flush:
    ld de, _overlay_slot
    or a
    sbc hl, de
    ld (_esx_count), hl
    ld a, h
    or l
    jr z, ovl4_cfg_flushed
    ld a, (_cfg_failed)
    or a
    jr nz, ovl4_cfg_flushed
    ld (_esx_buf), de
    call _storage_write_chunk
    ld a, l
    xor 1
    ld (_cfg_failed), a
ovl4_cfg_flushed:
    ld hl, _overlay_slot
    ret
_cfg_failed: defb 0

; char *cfg_kv(char *p, const char *key, const char *val) __z88dk_callee
; Writes key, then val (or digit if val<=9), then CRLF.
_cfg_kv:
    pop hl
    pop de
    pop bc
    ex (sp), hl
    push hl
    push bc
    push de
    call _cfg_put
    pop de
    ld a, d
    or a
    jr nz, ovl4_ckv_string
    ld a, e
    cp 10
    jr nc, ovl4_ckv_string
    add a, '0'
    call ovl4_put_a_hl
    jr ovl4_ckv_crlf
ovl4_ckv_string:
    push de
    push hl
    call _cfg_put
ovl4_ckv_crlf:
    ld a, 13
    call ovl4_put_a_hl
    ld a, 10
    jp ovl4_put_a_hl            ; tail-call

; char *cfg_put_autojoin(char *p) __z88dk_fastcall
; Prefer active non-query channel slots; fall back to the stored
; autojoin_channels when disconnected, before the login-save JOIN echo, or
; from the bookmark selector. cmd_save snapshots an empty live list too.
EXTERN _channels
EXTERN _search_pattern
EXTERN _autojoin_channels
EXTERN _friend_nicks
EXTERN _ignore_list
EXTERN _ignore_count
PUBLIC _cfg_commit_autojoin
_cfg_live_channels: defb 0
_cfg_commit_autojoin:
    ld a, (_cfg_live_channels)
    or a
    ret z
    ld a, 2
    ld (_cfg_live_channels), a
    ld hl, _autojoin_channels
    ld (ovl4_cpa_dest), hl
    xor a
    ld (ovl4_cpa_any), a
    jr ovl4_cpa_live

_cfg_put_autojoin:
    ld (ovl4_cpa_dest), hl
    xor a
    ld (ovl4_cpa_any), a
    inc a
    ld (_cfg_live_channels), a
    ld a, (_overlay_mode)
    cp 6
    jr z, ovl4_cpa_saved
ovl4_cpa_live:
    ld hl, _channels + 32
    ld b, 9
ovl4_cpa_loop:
    push hl
    ld de, 30                 ; CH_FLAGS_OFF
    add hl, de
    ld a, (hl)
    pop hl
    cp $40                    ; CH_FLAG_JOIN_PENDING
    jr z, ovl4_cpa_name
    and 0x03
    cp 0x01
    jr nz, ovl4_cpa_next
ovl4_cpa_name:
    ld a, (hl)
    cp '#'
    jr z, ovl4_cpa_chan
    cp '&'
    jr nz, ovl4_cpa_next
ovl4_cpa_chan:
    push bc
    push hl
    ld a, (_cfg_live_channels)
    cp 2
    jr nz, ovl4_cpa_stream
    ld de, (ovl4_cpa_dest)
    ld a, (ovl4_cpa_any)
    or a
    jr z, ovl4_cpa_copy
    ld a, ','
    ld (de), a
    inc de
ovl4_cpa_copy:
    ld a, (hl)
    ldi
    or a
    jr nz, ovl4_cpa_copy
    dec de                    ; retain the NUL until the next comma/name
    ld (ovl4_cpa_dest), de
    ld a, 1
    ld (ovl4_cpa_any), a
    jr ovl4_cpa_restore
ovl4_cpa_stream:
    ld de, _K_CHANNELS
    call ovl4_csv_prefix
    pop de
    push de
    call ovl4_cpa_put_de
ovl4_cpa_restore:
    pop hl
    pop bc
ovl4_cpa_next:
    ld de, 32                 ; CH_SIZE
    add hl, de
    djnz ovl4_cpa_loop

    ld a, (_cfg_live_channels)
    cp 2
    jr nz, ovl4_cpa_written
    ld hl, (ovl4_cpa_dest)
    ld (hl), 0                ; nine names, commas and NUL fit the 198-byte cache
    ret
ovl4_cpa_written:
    ld a, (ovl4_cpa_any)
    or a
    jr nz, ovl4_cpa_crlf
    ld a, (_connection_state)
    cp 3                       ; STATE_IRC_READY
    jr c, ovl4_cpa_saved
    ld a, (_search_pattern)
    or a
    jr nz, ovl4_cpa_saved
    jr ovl4_cpa_ret_dest

ovl4_cpa_saved:
    xor a
    ld (_cfg_live_channels), a
    ld hl, _autojoin_channels
    ld a, (hl)
    cp '#'
    jr z, ovl4_cpa_fallback
    cp '&'
    jr nz, ovl4_cpa_ret_dest
ovl4_cpa_fallback:
    ld de, _K_CHANNELS
    call ovl4_cpa_put_de
    ld de, _autojoin_channels
    call ovl4_cpa_put_de
ovl4_cpa_crlf:
    ld a, 13
    call ovl4_cpa_put_a
    ld a, 10
    call ovl4_cpa_put_a
    ld hl, (ovl4_cpa_dest)
    ret
ovl4_cpa_ret_dest:
    ld hl, (ovl4_cpa_dest)
    ret

ovl4_cpa_put_a:
    ld hl, (ovl4_cpa_dest)
    call ovl4_put_a_hl
    ld (ovl4_cpa_dest), hl
    ret

ovl4_cpa_put_de:
    ld hl, (ovl4_cpa_dest)
    call ovl4_cfg_put_loop
    ld (ovl4_cpa_dest), hl
    ret

; char *cfg_put_friends(char *p) __z88dk_fastcall
_cfg_put_friends:
    ld (ovl4_cpa_dest), hl
    xor a
    ld (ovl4_cpa_any), a
    ld hl, _friend_nicks
    ld b, 5
ovl4_cpf_loop:
    ld a, (hl)
    or a
    jr z, ovl4_cpf_next
    push bc
    push hl
    ld de, ovl4_ck_friends
    call ovl4_csv_prefix
    pop de
    push de
    call ovl4_cpa_put_de
    pop hl
    pop bc
ovl4_cpf_next:
    ld de, 18
    add hl, de
    djnz ovl4_cpf_loop
    jr ovl4_csv_finish

; char *cfg_put_ignores(char *p) __z88dk_fastcall
_cfg_put_ignores:
    ld (ovl4_cpa_dest), hl
    xor a
    ld (ovl4_cpa_any), a
    ld a, (_ignore_count)
    or a
    jr z, ovl4_cpa_ret_dest
    ld b, a
    ld hl, _ignore_list
ovl4_cpi_loop:
    ld a, (hl)
    or a
    jr z, ovl4_cpi_next
    push bc
    push hl
    ld de, ovl4_ck_ignores
    call ovl4_csv_prefix
    pop de
    push de
    call ovl4_cpa_put_de
    pop hl
    pop bc
ovl4_cpi_next:
    ld de, 16
    add hl, de
    djnz ovl4_cpi_loop
    ; fall through

ovl4_csv_finish:
    ld a, (ovl4_cpa_any)
    or a
    jp nz, ovl4_cpa_crlf
    jr ovl4_cpa_ret_dest

ovl4_csv_prefix:
    ld a, (ovl4_cpa_any)
    or a
    jr nz, ovl4_csv_comma
    inc a
    ld (ovl4_cpa_any), a
    jr ovl4_cpa_put_de
ovl4_csv_comma:
    ld a, ','
    jp ovl4_cpa_put_a

ovl4_cpa_dest: defw 0
ovl4_cpa_any:  defb 0
ovl4_ck_friends: defb "friends=", 0
ovl4_ck_ignores: defb "ignores=", 0

; cdecl: retain the pointer and signed-byte arguments for caller cleanup.
PUBLIC _format_tz_tmp
EXTERN _fast_u8_to_str
_format_tz_tmp:
    pop bc
    pop hl
    pop de
    push de
    push hl
    push bc
    ld a, e
    bit 7, a
    jr z, ovl4_tz_digits
    ld (hl), '-'
    inc hl
    neg
ovl4_tz_digits:
    push af
    inc sp
    push hl
    call _fast_u8_to_str       ; returns HL on the units digit
    inc hl
    ld (hl), 0
    ret
