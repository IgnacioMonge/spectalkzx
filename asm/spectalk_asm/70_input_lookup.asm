; =============================================================================
; UTF-8 to ASCII + IRC control cleanup.
; Cubre Latin-1 Supplement (C2 80-BF, C3 80-BF) = codepoints 0080-00FF
; and falls back for single-byte Latin-1/CP1252 accents from old IRC clients.
; n~ -> 127; N~ a' e' i' o' u' and inverted ? -> display glyphs 128..134.
; =============================================================================
PUBLIC _utf8_to_ascii

_utf8_to_ascii:
    push hl                 ; Guardar inicio para retornar
    ld d, h
    ld e, l                 ; DE = escritura, HL = lectura

u8a_loop:
    ld a, (hl)
    or a
    jr z, u8a_done
    
    cp 0x87
    jp c, u8a_copy          ; 00-7F ASCII; 80-86 glyph codes from an earlier pass

    cp 0xC0
    jp c, u8a_skip1         ; 80-BF: orphan continuation/C1 controls

    cp 0xC2
    jr c, u8a_latin1_single ; C0-C1: single-byte Latin-1 fallback

    cp 0xC4
    jp c, u8a_latin1

    cp 0xE0
    jr c, u8a_2byte_ext     ; C4-DF: UTF-8 2-byte or Latin-1 fallback

    cp 0xF0
    jr c, u8a_3byte         ; E0-EF: 3-byte handler (smart quotes)
    
    ; F0+: 4 bytes
u8a_4byte:
    call u8a_first_cont_or_latin1
    call u8a_next_is_cont
    jr nz, u8a_store_q
    jr u8a_3byte_have_second

u8a_latin1_single:
    ld c, a
    inc hl
    jp u8a_c3

u8a_2byte_ext:
    call u8a_first_cont_or_latin1
    inc hl
    jr u8a_store_q

u8a_first_cont_or_latin1:
    ld c, a                 ; save lead for Latin-1 fallback
    call u8a_next_is_cont
    ret z
u8a_first_cont_fallback:
    pop af                  ; discard helper return before non-local fallback
    jp u8a_c3

; Advance HL to the next byte and check whether it is a UTF-8 continuation
; (0x80..0xBF). Returns Z if continuation; HL stays at that byte, AF clobbered.
u8a_next_is_cont:
    inc hl
    ld a, (hl)
    and 0xC0
    cp 0x80
    ret

u8a_done:
    xor a
    ld (de), a
    pop hl
    ret

u8a_store_q:
    ld a, '?'
    jp u8a_store

; Smart quotes: E2 80 98/99 ? apostrophe (39), E2 80 9C/9D ? double quote (34)
u8a_3byte:
    cp 0xE2
    jr nz, u8a_3byte_generic
    call u8a_first_cont_or_latin1
    ld a, (hl)
    cp 0x80
    jr nz, u8a_3byte_have_second
    call u8a_next_is_cont
    jr nz, u8a_store_q
    ld a, (hl)
    inc hl
    or 0x01                  ; pair 98/99?99, 9C/9D?9D
    ld c, a                  ; save OR'd byte3 (fix: A clobbered by ld)
    cp 0x99
    ld a, 39                 ; apostrophe for smart single quotes
    jp z, u8a_store
    ld a, c                  ; restore OR'd byte3
    cp 0x9D
    ld a, 34                 ; double quote for smart double quotes
    jp z, u8a_store
    ld a, '?'                ; audit L11: unknown E2 80 XX ? '?' not '"'
    jp u8a_store

u8a_3byte_generic:
    call u8a_first_cont_or_latin1
u8a_3byte_have_second:
    call u8a_next_is_cont
    jr nz, u8a_store_q
    inc hl
    jr u8a_store_q

u8a_skip1:
    inc hl
    jr u8a_store_q

u8a_copy:
    cp 0x02                 ; IRC bold
    jr z, u8a_ascii_skip
    cp 0x0F                 ; IRC reset
    jr z, u8a_ascii_skip
    cp 0x16                 ; IRC reverse
    jr z, u8a_ascii_skip
    cp 0x1F                 ; IRC underline
    jr z, u8a_ascii_skip
    cp 0x03                 ; IRC color
    jr z, u8a_color
    ld (de), a
    inc de
u8a_ascii_skip:
    inc hl
    jp u8a_loop

u8a_color:
    inc hl
    ld a, (hl)
    sub '0'
    cp 10
    jr nc, u8a_color_end
    inc hl
    ld a, (hl)
    sub '0'
    cp 10
    jr nc, u8a_check_bg
    inc hl
u8a_check_bg:
    ld a, (hl)
    cp ','
    jr nz, u8a_color_end
    inc hl
    ld a, (hl)
    sub '0'
    cp 10
    jr nc, u8a_color_end
    inc hl
    ld a, (hl)
    sub '0'
    cp 10
    jr nc, u8a_color_end
    inc hl
u8a_color_end:
    jp u8a_loop

u8a_latin1:
    ; A = C2 o C3
    ld b, a                 ; B = primer byte
    call u8a_next_is_cont
    jr nz, u8a_invalid_utf8_latin1
    ld c, (hl)              ; C = segundo byte (80-BF)
    inc hl

    ; B=C2: codepoint = 80 + (C & 3F) = 80-BF
    ; B=C3: codepoint = C0 + (C & 3F) = C0-FF
    ld a, b
    cp 0xC3
    jr z, u8a_c3            ; OPT: jp?jr

    ; C2: codepoints 80-BF (s?mbolos, ?? etc)
    ld a, c
    cp 0xA1                 ; ?
    ld a, '!'
    jr z, u8a_store         ; OPT: jp?jr
    ld a, c
    cp 0xBF                 ; inverted question mark
    ld a, 134
    jr z, u8a_store         ; OPT: jp?jr
    ld a, c
    cp 0xAB                 ; ?
    ld a, '<'
    jr z, u8a_store         ; OPT: jp?jr
    ld a, c
    cp 0xBB                 ; ?
    ld a, '>'
    jr z, u8a_store         ; OPT: jp?jr
    ld a, ' '               ; resto -> espacio
    jr u8a_store            ; OPT: jp?jr

u8a_c3:
    ; C3: codepoints C0-FF (vocales acentuadas, ?, ?, etc)
    ; ?ndice en tabla = C & 3F (0-3F corresponde a C0-FF)
    ld a, c
    and 0x3F
    ld c, a
    ld b, 0
    push hl             ; FIX-C2: guardar puntero de lectura del string
    ld hl, u8a_tbl_c0
    add hl, bc          ; table may cross a page after nearby shrink/layout shifts
    ld a, (hl)
    pop hl              ; FIX-C2: restaurar puntero de lectura
    jr u8a_store            ; OPT: jp?jr (5 bytes)

u8a_invalid_utf8_latin1:
    ld a, b
    cp 0xC3
    ld c, a
    jr z, u8a_c3
    jp u8a_store_q
    
u8a_store:
    ld (de), a
    inc de
    jp u8a_loop

; Tabla para C3 80-BF -> codepoints C0-FF (64 bytes)
; ???????? ???????? ???????? ???????? ???????? ???????? ???????? ????????
u8a_tbl_c0:
    defb 'A','A','A','A','A','A','A','C'  ; C0-C7: ????????
    defb 'E','E','E','E','I','I','I','I'  ; C8-CF: ????????
    defb 'D',128,'O','O','O','O','O','x'  ; D0-D7: D,Ñ,O...
    defb 'O','U','U','U','U','Y','T','s'  ; D8-DF: ????????
    defb 'a',129,'a','a','a','a','a','c'  ; E0-E7: ????????
    defb 'e',130,'e','e','i',131,'i','i'  ; E8-EF: ????????
    defb 'o',127,'o',132,'o','o','o','/'  ; F0-F7: o,ñ,o...
    defb 'o','u',133,'u','u','y','t','y'  ; F8-FF: ????????

; =============================================================================
; void sntp_process_response(const char *line) __z88dk_fastcall
; Parses AT+CIPSNTPTIME? response to extract HH:MM:SS
; HL = line pointer
; Response format: +CIPSNTPTIME:Thu Jan 01 00:00:00 1970
; =============================================================================
EXTERN _time_hour
EXTERN _time_minute
EXTERN _time_second
EXTERN _last_frames_lo
EXTERN _tick_accum
EXTERN _draw_status_bar

IFNDEF SPECTALK_SPECTRANEXT
PUBLIC _sntp_process_response
_sntp_process_response:
    ; Validate the complete response prefix before scanning its payload.
    ld a, h
    or l
    ret z
    ld de, spr_prefix
    ld b, 13
spr_prefix_loop:
    ld a, (de)
    cp (hl)
    ret nz
    inc de
    inc hl
    djnz spr_prefix_loop

spr_scan:
    ld a, (hl)
    or a
    jp z, spr_notfound
    cp 33
    jr nc, spr_candidate
    inc hl
    jr spr_scan

spr_candidate:
    push hl             ; candidate start for bounded retry

    call spr_parse2_checked
    jr c, spr_bad
    cp 24
    jr nc, spr_bad
    ld b, a             ; validated hour
    ld a, (hl)
    cp ':'
    jr nz, spr_bad
    inc hl

    call spr_parse2_checked
    jr c, spr_bad
    cp 60
    jr nc, spr_bad
    ld c, a             ; validated minute
    ld a, (hl)
    cp ':'
    jr nz, spr_bad
    inc hl

    call spr_parse2_checked
    jr c, spr_bad
    cp 60
    jr nc, spr_bad
    ld d, a             ; validated second

    ; The complete HH:MM:SS token must end here, not inside a longer token.
    ld a, (hl)
    or a
    jr z, spr_found
    cp 33
    jr nc, spr_bad

    ; Check for ESP placeholder year: "HH:MM:SS 1970"
spr_year_skip:
    inc hl
    ld a, (hl)
    or a
    jr z, spr_found
    cp 33
    jr c, spr_year_skip
    cp '1'
    jr nz, spr_found
    inc hl
    ld a, (hl)
    cp '9'
    jr nz, spr_found
    inc hl
    ld a, (hl)
    cp '7'
    jr nz, spr_found
    inc hl
    ld a, (hl)
    cp '0'
    jr nz, spr_found
    inc hl
    ld a, (hl)
    or a
    jr z, spr_bad
    cp 33
    jr c, spr_bad

    ; === FOUND HH:MM:SS at HL ===
spr_found:
    pop hl                  ; discard candidate pointer
    ld a, b
    ld (_time_hour), a
    ld a, c
    ld (_time_minute), a
    ld a, d
    ld (_time_second), a

    ; Sync frame ticker to current FRAMES, sntp_waiting = 0, sntp_queried = 1
    ld a, (23672)           ; FRAMES low byte
    ld (_last_frames_lo), a
    xor a
    ld (_tick_accum), a     ; Reset frame accumulator
IFDEF SPECTALK_NEXT
    ld (_tick_accum+1), a   ; Native fractional frame units use both bytes
ENDIF
    ld (_sntp_waiting), a
    inc a
    ld (_sntp_queried), a

    jp _draw_status_bar ; tail call

spr_bad:
    pop hl                  ; reject the complete token, not a matching suffix
spr_skip_token:
    ld a, (hl)
    or a
    jr z, spr_notfound
    cp 33
    jp c, spr_scan
    inc hl
    jr spr_skip_token

spr_notfound:
    xor a
    ld (_sntp_waiting), a
    ret

spr_prefix:
    defm "+CIPSNTPTIME:"

; --- subroutine: validate and parse 2-digit decimal at (HL) ---
; Input:  HL = pointer to first digit
; Output: A = parsed value (0..99), HL = pointer past second digit
;         CF = 0 on success, 1 if either byte is not an ASCII digit
; Clobbers: DE
spr_parse2_checked:
    ld a, (hl)
    sub '0'
    cp 10
    jr nc, spr_parse2_bad
    ld e, a
    inc hl
    ld a, (hl)
    sub '0'
    cp 10
    jr nc, spr_parse2_bad
    ld d, a
    ld a, e
    add a, a            ; *2
    add a, a            ; *4
    add a, e            ; *5
    add a, a            ; *10
    add a, d
    inc hl
    or a                ; clear carry
    ret
spr_parse2_bad:
    scf
    ret
ENDIF

; void sntp_udp_fallback(void)
; Calls SPCTLK6 entry 0 only when numeric SNTP was initialized and no valid
; CIPSNTPTIME/UDP response has been accepted. State 3 suppresses automatic
; idle retries, but direct /server calls may try again before opening TCP.
EXTERN _overlay_exec
EXTERN _sntp_init_sent

IFNDEF SPECTALK_SPECTRANEXT
PUBLIC _sntp_udp_fallback
_sntp_udp_fallback:
    ld a, (_sntp_init_sent)
    or a
    ret z
    ld a, (_sntp_queried)
    or a
    ret nz
    ld a, 3
    ld (_sntp_init_sent), a
    ld hl, 5              ; ovl_id=5, entry_id=0
    push hl
    call _overlay_exec
    ret
ENDIF

; =============================================================================
; uint8_t read_key(void)
; Keyboard handler with debounce and auto-repeat.
; Returns key code in L (0 = no key)
; Uses globals: last_k, repeat_timer, debounce_zero
; Calls: in_inkey()
; =============================================================================
PUBLIC _read_key
EXTERN _in_inkey
EXTERN _last_k
EXTERN _repeat_timer
EXTERN _debounce_zero

DEFC RK_KEY_LEFT = 8
DEFC RK_KEY_RIGHT = 9
DEFC RK_KEY_DOWN = 10
DEFC RK_KEY_UP = 11
DEFC RK_KEY_BS = 12

_read_key:
    call _in_inkey      ; L = key (0 if none)
    ld a, l
    or a
    jr nz, rk_got_key

    ; k == 0: clear state
    xor a
    ld (_last_k), a
    ld (_repeat_timer), a
    ; if (debounce_zero) debounce_zero--
    ld hl, _debounce_zero
    ld a, (hl)
    or a
    jr z, rk_ret_zero
    dec (hl)
rk_ret_zero:
    ld l, 0
    ret

rk_got_key:
    ld b, a             ; B = k

    ; if (k == '0' && debounce_zero > 0) ? suppress
    cp '0'
    jr nz, rk_check_new
    ld hl, _debounce_zero
    ld a, (hl)
    or a
    jr z, rk_check_new
    dec (hl)
    jr rk_ret_zero

rk_check_new:
    ; if (k != last_k) ? new key
    ld a, (_last_k)
    cp b
    jr z, rk_repeat

    ; --- Case fold check: ignore Shift release (e.g. 'S' ? 's') ---
    ; If last_k and k differ only by bit 5, then validate folded letter.
    xor b
    cp 32
    jr nz, rk_new_emit
    ld a, b
    or 32
    cp 'a'
    jr c, rk_new_emit
    cp 'z'+1
    jr nc, rk_new_emit
    ; Same letter, just shift change ? update but don't emit
    ld a, b
    ld (_last_k), a
    jr rk_ret_zero

rk_new_emit:
    ; last_k = k
    ld a, b
    ld (_last_k), a

    ; Set repeat_timer based on key type
    cp RK_KEY_BS
    jr z, rk_new_bs
    sub 8
    cp 2
    jr c, rk_new_arrow
    ; Default: repeat_timer = 20
    ld a, 20
    jr rk_new_set_timer

rk_new_bs:
    ld a, 12
    ld (_repeat_timer), a
    ld a, 8
    ld (_debounce_zero), a
    ld l, b
    ret

rk_new_arrow:
    ld a, 15
rk_new_set_timer:
    ld (_repeat_timer), a
    ; debounce_zero = 0 (non-backspace)
    xor a
    ld (_debounce_zero), a
    ld l, b
    ret

rk_repeat:
    ; k == last_k ? auto-repeat handling

    ; if (k == KEY_BACKSPACE) debounce_zero = 8
    ld a, b
    cp RK_KEY_BS
    jr nz, rk_rep_timer
    ld a, 8
    ld (_debounce_zero), a

rk_rep_timer:
    ; if (repeat_timer > 0) { repeat_timer--; return 0; }
    ld hl, _repeat_timer
    ld a, (hl)
    or a
    jr z, rk_rep_fire
    dec (hl)
    jr rk_ret_zero

rk_rep_fire:
    ; Timer expired ? emit based on key type
    ld a, b
    cp RK_KEY_BS
    jr nz, rk_rep_lr
    ld a, 1
    jr rk_rep_emit

rk_rep_lr:
    sub 8
    cp 2
    jr c, rk_rep_lr_emit
    cp 4
    jr c, rk_rep_ud
    ; Other keys: standard repeat
    ld a, 3
    jr rk_rep_emit

rk_rep_lr_emit:
    ld a, 2
    jr rk_rep_emit

rk_rep_ud:
    ld a, 5
rk_rep_emit:
    ld (_repeat_timer), a
    ld l, b
    ret

; =============================================================================
; void print_char64(uint8_t y, uint8_t col, uint8_t c, uint8_t attr) __z88dk_callee
; Stack (byte-packed): [ret_lo][ret_hi][y][col][c][attr]
; OPT: hand-written ASM replaces SDCC version (33 -> 19 bytes)
; =============================================================================
; void nav_push(uint8_t idx) __z88dk_fastcall
; Push idx onto nav_history ring, dedup top, shift if full.
; OPT: hand-written ASM (79 -> 55 bytes, LDIR replaces byte-by-byte loop)
; =============================================================================
EXTERN _nav_history
EXTERN _nav_hist_ptr
DEFC NAV_HIST_SZ = 6

_nav_push:
    ld c, l                     ; C = idx (fastcall param)
    ld a, (_nav_hist_ptr)
    ld b, a                     ; B = ptr
    or a
    jr z, np_no_dup             ; ptr == 0, skip dup check

    ; Dup check: history[ptr-1] == idx? The linker may place the history
    ; across a page boundary, so index it with a 16-bit add.
    ld hl, _nav_history - 1
    ld e, a
    ld d, 0
    add hl, de                  ; HL = &history[ptr-1]
    ld a, (hl)
    cp c
    ret z                       ; duplicate, return

np_no_dup:
    ld a, b                     ; A = ptr
    cp NAV_HIST_SZ
    jr c, np_append             ; ptr < 6, just append

    ; Shift left: history[0..4] = history[1..5]
    ld a, c                     ; save idx across LDIR (A is preserved)
    ld hl, _nav_history + 1
    ld de, _nav_history
    ld bc, NAV_HIST_SZ - 1
    ldir
    ld (_nav_history + NAV_HIST_SZ - 1), a
    ret

np_append:
    ; history[ptr] = idx; ptr++ (B is 0..5)
    ld hl, _nav_history
    ld e, b
    ld d, 0
    add hl, de
    ld (hl), c                  ; history[ptr] = idx
    ld hl, _nav_hist_ptr
    inc (hl)                    ; ptr++
    ret

; =============================================================================
_print_char64:
    pop de                      ; DE = return address
    pop hl                      ; L = y, H = col
    ld a, l
    ld (_g_ps64_y), a
    ld a, h
    ld (_g_ps64_col), a
    pop hl                      ; L = c, H = attr
    ld a, h
    ld (_g_ps64_attr), a
    push de                     ; restore return address for tail call
    jp _print_str64_char        ; fastcall: L = char

; =============================================================================
; int8_t find_channel(const char *name) __z88dk_fastcall
; Search active channels[] by IRC case-insensitive name. Returns slot or -1.
; HL = name pointer
; Returns: L = slot index (0..N) or 0xFF (-1)
; =============================================================================
PUBLIC _find_channel
EXTERN _channels
EXTERN _channel_count
EXTERN _st_stricmp

DEFC FC_CH_SIZE = 32
DEFC FC_FLAGS_OFS = 30
DEFC FC_FLAG_ACTIVE = 0x01

_find_channel:
    ld bc, FC_FLAG_ACTIVE        ; B = slot index, C = required flags
    ld a, (_channel_count)
    jr fc_init
; JOIN tracking also sees reservations beyond the visible window prefix.
find_join_slot:
    ld bc, $41                   ; ACTIVE or JOIN_PENDING
    ld a, 10
fc_init:
    push iy
    push hl
    pop iy                       ; IY = target name

    ld de, _channels
fc_loop:
    cp b                         ; exclusive upper bound
    jr z, fc_ret_neg1
    jr c, fc_ret_neg1
    ex af, af'                   ; stricmp and irc_tolower preserve AF'

    ld hl, FC_FLAGS_OFS
    add hl, de
    ld a, (hl)
    and c
    jr z, fc_next
    cp c
    jr z, fc_compare
    bit 6, c                     ; JOIN lookup accepts either kind of slot
    jr z, fc_next
fc_compare:

    push de
    push bc
    ex de, hl                    ; HL = ch->name
    call fc_check_name
    pop bc
    pop de
    jr z, fc_found

fc_next:
    ld hl, FC_CH_SIZE
    add hl, de
    ex de, hl
    inc b
    ex af, af'
    jr fc_loop

fc_found:
    ld a, b
    jr fc_ret_a

fc_ret_neg1:
    ld a, 0xFF
fc_ret_a:
    pop iy
    ld l, a
    ret

fc_check_name:
fq_check_service:
    push iy
    push hl
    call _st_stricmp
    ld a, l
    or h
    ret

; =============================================================================
; uint8_t is_tracked_friend(const char *nick) __z88dk_fastcall
; HL = nick pointer. Returns L = 1 when nick is in friend_nicks[], else 0.
; =============================================================================
PUBLIC _is_tracked_friend
EXTERN _friend_count
EXTERN _friend_nicks

DEFC ITF_MAX_FRIENDS = 5
DEFC ITF_NICK_SIZE = 18

; uint8_t friend_initial_match(char c) __z88dk_fastcall
; HL fastcall low byte holds c. Returns L=1 if any configured friend has same
; folded first byte, else L=0. Used to avoid token mutation/casefold compare
; for almost all NAMES nicks.
PUBLIC _friend_initial_match
_friend_initial_match:
    ld a, (_friend_count)
    or a
    jr z, fim_no
    ld b, ITF_MAX_FRIENDS
    ld a, l
    or 0x20
    ld c, a
    ld de, _friend_nicks
fim_loop:
    ld a, (de)
    or a
    jr z, fim_next
    or 0x20
    cp c
    jr z, fim_yes
fim_next:
    ld hl, ITF_NICK_SIZE
    add hl, de
    ex de, hl
    djnz fim_loop
fim_no:
    ld l, 0
    ret
fim_yes:
    ld l, 1
    ret

_is_tracked_friend:
    ld a, (_friend_count)
    or a
    jr z, itf_no
    ld a, h
    or l
    jr z, itf_no
    ld a, (hl)
    or a
    jr z, itf_no

    push iy
    push hl
    pop iy                       ; IY = nick
    or 0x20
    ld c, a                      ; C = nick[0] folded like the C helper

    ld b, ITF_MAX_FRIENDS
    ld de, _friend_nicks
itf_loop:
    ld a, (de)
    or a
    jr z, itf_next
    or 0x20
    cp c
    jr nz, itf_next

    push de
    push bc
    push iy
    push de
    call _st_stricmp
    ld a, l
    or h
    pop bc
    pop de
    jr z, itf_yes

itf_next:
    ld hl, ITF_NICK_SIZE
    add hl, de
    ex de, hl
    djnz itf_loop
    pop iy
itf_no:
    ld l, 0
    ret
itf_yes:
    pop iy
    ld l, 1
    ret

; =============================================================================
; int8_t find_empty_channel_slot(void)
; Return the first unclaimed slot (1..9), or -1. DE also points to its flags.
; =============================================================================
_find_empty_channel_slot:
    ld hl, _channels + 32 + 30  ; &channels[1].flags
    ld de, 32                    ; struct size
    ld b, 9                      ; slots 1..9
    ld c, 1                      ; current index
fecs_loop:
    ld a, (hl)
    and $41                      ; ACTIVE | JOIN_PENDING
    jr z, fecs_found
    add hl, de
    inc c
    djnz fecs_loop
    ld c, 0xFF                   ; return -1
fecs_found:
    ex de, hl
    ld l, c                      ; return index
    ret

; =============================================================================
; Return the visible index or -1. A matching reservation is released so a
; confirmed JOIN can promote it, and a refused/departed channel stays gone.
PUBLIC _settle_join
_settle_join:
    call find_join_slot
    bit 7, l
    ret nz
    push hl
    ld hl, 30
    add hl, de                   ; DE = matched slot from fc_found
    bit 6, (hl)
    jr z, sj_active
    ld (hl), 0
    pop hl
    ld l, 255
    ret
sj_active:
    pop hl
    ret

; Record whole tokens before transmitting a writable JOIN list. The original
; separators are restored before sending; disk and reconnect cache stay intact.
PUBLIC _reserve_join_channels
_reserve_join_channels:
    ld de, _autojoin_defer_flags
    ld a, (de)
    or $10                       ; JOIN_SESSION_KNOWN
    ld (de), a
rjc_token:
    push hl                      ; token start
    ld c, 0
rjc_end:
    ld a, (hl)
    or a
    jr z, rjc_delim
    cp ','
    jr z, rjc_delim
    inc hl
    inc c
    jr rjc_end
rjc_delim:
    pop de
    push af                      ; original delimiter
    push hl
    ld (hl), 0
    ex de, hl
    ld a, c
    cp 22                        ; never reserve a truncated destination
    jr nc, rjc_next
    ld a, (hl)
    cp '#'
    jr z, rjc_name
    cp '&'
    jr nz, rjc_next
rjc_name:
    push hl
    call find_join_slot
    bit 7, l
    jr z, rjc_pop_name
    call _find_empty_channel_slot
    bit 7, l
    jr nz, rjc_pop_name
    ld a, $40                    ; JOIN_PENDING, hidden from window lookups
    ld (de), a
    ld hl, -30
    add hl, de
    ex de, hl
    pop hl
    ld a, 22
    call _st_copy_n_reg
    jr rjc_next
rjc_pop_name:
    pop hl
rjc_next:
    pop hl
    pop af
    ld (hl), a
    or a
    ret z
    inc hl
    jr rjc_token

; void snapshot_autojoin_channels(void)
; Build search_pattern from active non-query channel slots for !config display.
; If no active channels exist while connected, clear stale search_pattern.
; =============================================================================
EXTERN _search_pattern
EXTERN _connection_state
DEFC SAC_MAX = 63
; st_copy_n_reg leaves HL/DE at the first unconsumed source byte and
; destination NUL. If the bookmark ended inside a name, drop the whole name.
PUBLIC _snapshot_saved_channels
EXTERN _autojoin_channels
_snapshot_saved_channels:
    ld hl, _autojoin_channels
    ld de, _search_pattern
    ld a, SAC_MAX + 1
    call _st_copy_n_reg
    ld a, (hl)
    or a
    ret z
    cp ','
    ret z
    ld b, SAC_MAX
ssc_boundary:
    dec de
    ld a, (de)
    cp ','
    jr z, ssc_end
    djnz ssc_boundary
ssc_end:
    xor a
    ld (de), a
    ret

_snapshot_autojoin_channels:
    ld hl, _channels + 32        ; &channels[1].name
    ld de, _search_pattern       ; destination CSV buffer
    ld b, 9                      ; slots 1..9
    ld c, SAC_MAX                ; bytes before final NUL
sac_loop:
    push hl
    ld a, l
    add a, 30                    ; flags offset inside ChannelInfo
    ld l, a
    jr nc, sac_flag_addr
    inc h
sac_flag_addr:
    ld a, (hl)
    pop hl
    cp $40                       ; JOIN_PENDING
    jr z, sac_name
    and 0x03                     ; ACTIVE | QUERY
    cp 0x01                      ; active channel, not query
    jr nz, sac_next
sac_name:
    ld a, (hl)
    cp '#'
    jr z, sac_chan
    cp '&'
    jr nz, sac_next
sac_chan:
    push de                      ; item start: a name that does not fit is dropped whole
    ld a, c
    cp SAC_MAX
    jr z, sac_copy_start
    cp 2                         ; need room for comma + at least 1 char
    jr c, sac_drop
    ld a, ','
    ld (de), a
    inc de
    dec c
sac_copy_start:
    push hl
sac_copy:
    ld a, (hl)
    or a
    jr z, sac_copied
    inc c
    dec c
    jr z, sac_full
    ld (de), a
    inc de
    inc hl
    dec c
    jr sac_copy
sac_full:
    pop hl
sac_drop:
    pop de                       ; back to the item start: its comma goes too
    jr sac_finish_any
sac_copied:
    pop hl
    pop af                       ; keep the item
sac_next:
    ld a, l
    add a, 32
    ld l, a
    jr nc, sac_next_ok
    inc h
sac_next_ok:
    djnz sac_loop
    ld a, c
    cp SAC_MAX
    jr nz, sac_finish_any
    ld a, (_connection_state)
    cp 3                         ; STATE_IRC_READY
    ret c
sac_finish_any:
    xor a
    ld (de), a
    ret

; =============================================================================
; int8_t find_query(const char *nick) __z88dk_fastcall
; Search for a nick in channels[]. Returns slot index or -1.
; HL = nick pointer
; Returns: L = slot index (0..N) or 0xFF (-1)
; =============================================================================
PUBLIC _find_query
EXTERN _st_stricmp
EXTERN _st_stricmp
EXTERN _channels        ; ChannelInfo[10], 32 bytes each
EXTERN _channel_count
EXTERN _irc_server
EXTERN _S_CHANSERV
EXTERN _S_NICKSERV
EXTERN _S_GLOBAL

DEFC FQ_CH_SIZE = 32
DEFC FQ_FLAGS_OFS = 30
DEFC FQ_FLAG_ACTIVE = 0x01
DEFC FQ_FLAG_QUERY = 0x02

_find_query:
    ; Validate: if (!nick || !*nick) return -1
    ld a, h
    or l
    jr z, fq_bail_neg1
    ld a, (hl)
    or a
    jr nz, fq_valid

fq_bail_neg1:
    ld l, 0xFF
    ret

fq_valid:

    push iy             ; preserve sdcc frame pointer

    ; Save nick in IY for repeated use
    push hl
    pop iy              ; IY = nick

    ; Service filter: check first char (lowercase)
    or 0x20             ; A = nick[0] | 0x20
    ld hl, _S_CHANSERV
    cp 'c'
    jr z, fq_try_svc
    ld hl, _S_NICKSERV
    cp 'n'
    jr z, fq_try_svc
    ld hl, _S_GLOBAL
    cp 'g'
    jr nz, fq_check_server
fq_try_svc:
    call fq_check_service
    jr z, fq_ret_a_iy

fq_check_server:
    ; if (st_stricmp(nick, irc_server) == 0) return 0
    ; Empty irc_server cannot match because nick was checked non-empty above.
    ld hl, _irc_server
    call fq_check_service
    jr z, fq_ret_a_iy

    ; Loop: for i=1; i < channel_count; i++ (shared with _find_channel)
fq_loop_init:
    ld de, _channels + FQ_CH_SIZE
    ld bc, 0x0100 | FQ_FLAG_ACTIVE | FQ_FLAG_QUERY
    ld a, (_channel_count)
    jp fc_loop

fq_ret_a_iy:
    jp fc_ret_a

; Raw query lookup for NICK: do not map service/server identities to status.
PUBLIC _find_query_slot
_find_query_slot:
    push iy
    push hl
    pop iy
    jr fq_loop_init

; =============================================================================
; Attribute setter helpers - saves 3 bytes per call vs inline assignment
; current_attr = ATTR_X requires 6 bytes inline (ld a,(nn); ld (nn),a)
; call _set_attr_X requires 3 bytes


; Fastcall leaves: HL argument, L byte result; preserve IX/IY and caller SP.
PUBLIC _auth_verb
_auth_verb:
    ld de, av_verbs
av_try:
    push hl
    push de
    push de
    push hl
    call _st_stristr
    pop de
    pop bc
    or a
    sbc hl, bc
    ld h, b
    ld l, c
    jr z, av_yes
av_skip:
    ld a, (de)
    inc de
    or a
    jr nz, av_skip
    ld a, (de)
    or a
    jr nz, av_try
    ld l, 0
    ret
av_yes:
    ld l, 1
    ret
av_verbs:
    defm "IDENTIFY ", 0, "AUTH ", 0, "LOGIN ", 0, 0

PUBLIC _nb, _nb_init
EXTERN _notif_enabled
_nb_init:
    ld de, _temp_input
    ld (_nb_p), de
_nb:
    call _cat_get             ; raw catalog reference (tools/msg_catalog.py)
    ex de, hl
    ld bc, _temp_input + 127
    ld a, (_notif_enabled)
    or a
    jr z, nb_append
    ld bc, _temp_input + 56
nb_append:
    ld hl, (_nb_p)
    call sba_loop             ; shared bounded copy does not append NUL
    ld (_nb_p), hl
    ret

PUBLIC _irc_check_friends_online
_irc_check_friends_online:
    ld a, (_friends_ison_sent)
    or a
    ret nz
    ld a, (_connection_state)
    cp 2
    ret c
    ld de, _rx_line
    xor a
    ld (de), a
    ld hl, _friend_nicks
    ld b, 5                 ; ison_copy saves B around stcn_loop
ison_slot:
    ld a, (hl)
    or a
    jr z, ison_next
    ld a, (_rx_line)
    or a
    jr z, ison_copy
    ld a, ' '
    ld (de), a
    inc de
ison_copy:
    push bc
    push hl
    ld b, 17
    call stcn_loop          ; DE remains on the copied NUL
    pop hl
    pop bc
ison_next:
    ld a, l                 ; friend slots never cross a page (checked with _friend_nicks)
    add a, 18
    ld l, a
    djnz ison_slot
    ld a, (_rx_line)
    or a
    ret z
    ld a, 1
    ld (_friends_ison_sent), a
    ld bc, _rx_line
    ld de, ison_command
    jp irc_send_cmd1_de_bc
ison_command:
    defm "ISON", 0
