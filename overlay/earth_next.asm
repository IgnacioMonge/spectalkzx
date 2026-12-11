;; ABOUT: globe sprites 0..24 / 8-bit patterns 0..49; logo sprites 25..46,
;; 4-bit patterns 100..121, palette offset 5. Logo lives in frame-page padding.
;; Page 28 holds the initial frame; page 30 holds 48 (page,u16 offset) deltas.
;; Classic SKIP/COPY decoder reconstructs frames in page 75 at MMU2.
;; Themes 2/4 expand mono lines from spare page heads; sprite index 0 stays clear.
;; Two pattern sets avoid modifying the visible frame during the 6400-byte upload.
;; Entry/exit DI; MMU0 and CPU speed restored, IX/IY and shadow registers untouched.
INCLUDE "../include/memory_map.inc"
INCLUDE "next_copper.inc"
DEFC NEXT_EARTH_FRAMES = 48
EXTERN _next_ind_hide
EXTERN _next_ind_on
EXTERN _status_bar_dirty

next_earth_open:
    ; ABOUT owns the sprites: the status cell shows the classic indicator.
    call _next_ind_hide
    ld a,1
    ld (_status_bar_dirty),a
    ld a,$15
    call next_earth_read_reg
    ld (next_earth_layers),a
    and $FE
    defb $ED,$92,$15
    ld a,$43
    call next_earth_read_reg
    ld (next_earth_palette),a
    and 7
    or $68                     ; write/display second sprite palette; preserve ULA
    defb $ED,$92,$43
    ld a,$4B
    call next_earth_read_reg
    ld (next_earth_transparent),a
    defb $ED,$91,$4B,0

    call next_earth_hide_sprites
    call next_starfield_open

    call next_earth_window_begin
    ld a,MM_NEXT_EARTH_PAGE
    defb $ED,$92,MM_NEXT_MMU0_REG
    defb $ED,$91,$40,0
    ld hl,$1900
    call next_earth_load_palette
    ld bc,$303B
    ld a,50                    ; 4-bit patterns 100..121
    out (c),a
    ld c,$5B
    ld d,5                     ; page 28+$1B00: first 1280 bytes
    call next_earth_upload
    ld a,MM_NEXT_EARTH_PAGE+1
    defb $ED,$92,MM_NEXT_MMU0_REG
    ld hl,$1900
    ld d,6                     ; page 29+$1900: remaining 1536 bytes
    call next_earth_upload
    ld a,MM_NEXT_MMU2_REG
    call next_earth_read_reg
    push af
    ld a,MM_NEXT_EARTH_BUFFER_PAGE
    defb $ED,$92,MM_NEXT_MMU2_REG
    call next_earth_wireframe
    ld a,MM_NEXT_EARTH_PAGE
    ld de,$4000
    ld bc,6400
    jr nz,next_earth_initial_ready
    ld a,MM_NEXT_WIRE_PAGE
    ld de,MM_NEXT_WIRE_BUFFER
    ld bc,800
next_earth_initial_ready:
    defb $ED,$92,MM_NEXT_MMU0_REG
    ld hl,0
    ldir                       ; start from frame 47; first tick wraps to frame 0
    pop af
    defb $ED,$92,MM_NEXT_MMU2_REG
    call next_earth_window_end
    xor a
    ld (_frame_idx),a
    ld (next_earth_patterns),a
    call next_earth_tick
    call next_earth_logo
    ; Reveal sprites and the selected background in the bottom border, so the
    ; first frame shows the finished state.
    call next_earth_bottom_border
    ld a,(next_earth_layers)
    and $C0
    or 3                       ; sprites above ULA, over-border ignores clip window
    defb $ED,$92,$15
    call next_starfield_show
    ; Next theme (1): the banner Copper list (SPCTLK1) keeps its rainbow
    ; separator on line 16; its tail becomes a split that gives the starfield
    ; Layer 2 from line 17 and restores the banner at 192. Both modes share the
    ; starfield clip (0,255,0,191); in 640 mode it adds only the black top
    ; border. Scroll registers are 0 in both states. The banner state is set
    ; here, before line 0, whatever the Copper does this frame.
    ld a,(_current_theme)
    dec a
    ret nz
    ld a,(next_earth_palette)
    and $0B
    defb $ED,$92,$43            ; write first ULA palette
    defb $ED,$91,$40,17
    defb $ED,$91,$41,$E2        ; input paper stays transparent under $14 = $E2
    ld a,(next_earth_palette)
    and 3
    or $68                     ; keep the sprite write/display selection
    ld (next_copper_banner_43),a
    defb $ED,$92,$43
    or 4                       ; second Layer 2 palette for the starfield
    ld (next_copper_star_43),a
    defb $ED,$91,$70,$20
    defb $ED,$91,$12,MM_NEXT_BANNER_BANK
    ld hl,next_copper_about
    ld d,next_copper_about_end-next_copper_about
    jr next_copper_tail

; Rewrite the Copper list from its tail (byte index NEXT_COPPER_TAIL) with D
; bytes at HL, then restart it from index 0 every frame.
next_copper_tail:
    defb $ED,$91,$62,NEXT_COPPER_TAIL >> 8 ; stop; index bits 10..8
    defb $ED,$91,$61,NEXT_COPPER_TAIL & $FF
next_copper_load:
    ld a,(hl)
    defb $ED,$92,$60
    inc hl
    dec d
    jr nz,next_copper_load
    defb $ED,$91,$62,$C0        ; run, restarting every frame
    ret

next_copper_about:
    db $80,NEXT_COPPER_SPLIT_LINE ; WAIT split line, h 0
    db $70,$00                  ; starfield 256x192x8
    db $12,MM_NEXT_STARFIELD_BANK
    db $43
next_copper_star_43: db 0
    INCLUDE "next_copper_glass.inc" ; input rows glass, as the banner list
    db $80,192                  ; WAIT line 192
    db $70,$20                  ; banner 640x256x4, palette offset 0
    db $12,MM_NEXT_BANNER_BANK
    db $43
next_copper_banner_43: db 0
    db $FF,$FF                  ; HALT until the frame restart
next_copper_about_end:

next_copper_main:                ; tools/next_banner.py copper() tail
    db $80,NEXT_COPPER_SPLIT_LINE
    db $70,$20                  ; banner palette offset 0 for the next frame
    INCLUDE "next_copper_glass.inc"
    db $FF,$FF
next_copper_main_end:

next_earth_bottom_border:
    ; Return at the first raster line >= 192 after one inside the display.
    call next_earth_line_in_display
    jr nc,next_earth_bottom_border
next_earth_wait_border:
    call next_earth_line_in_display
    jr c,next_earth_wait_border
    ret

next_earth_line_in_display:
    ; CF = active video line < 192 (NextREG $1E bit 0 = line bit 8, $1F = low).
    ld a,$1E
    call next_earth_read_reg
    rra
    ccf
    ret nc
    ld a,$1F
    call next_earth_read_reg
    cp 192
    ret

next_earth_close:
    ld a,(_earth_ready)
    or a
    ret z
    ; Next theme: switch back in the bottom border, so the banner Copper list
    ; is complete again before line 0.
    ld a,(_current_theme)
    dec a
    call z,next_earth_bottom_border
    call next_earth_hide_sprites ; loader may have left global sprite visibility ON
    call next_earth_wireframe
    jr z,next_earth_restore_layer2_access
    ; Stop the split and leave the starfield state: the register swap below
    ; stores the current values as the next ABOUT's starfield state.
    defb $ED,$91,$62,0
    defb $ED,$91,$70,0
    defb $ED,$91,$12,MM_NEXT_STARFIELD_BANK
    call next_starfield_close
next_earth_restore_layer2_access:
    ld a,(next_starfield_access)
    call next_starfield_write_access
    ld a,(next_earth_layers)
    defb $ED,$92,$15
    ld a,(next_earth_palette)
    defb $ED,$92,$43
    ld a,(next_earth_transparent)
    defb $ED,$92,$4B
    ld a,(_current_theme)
    dec a
    ret nz
    ld a,(next_earth_palette)
    and $0B
    defb $ED,$92,$43            ; write first ULA palette
    defb $ED,$91,$40,17
    defb $ED,$91,$41,$E3        ; input paper transparent under $14 = $E3
    ld a,(next_earth_palette)
    defb $ED,$92,$43
    ld hl,next_copper_main
    ld d,next_copper_main_end-next_copper_main
    call next_copper_tail
    ld a,1
    ld (_next_ind_on),a
    ld (_status_bar_dirty),a
    ret

next_earth_hide_sprites:
    ; Clear attributes including sprites left by the loader before enabling them.
    ld bc,$303B
    xor a
    out (c),a
    ld bc,$8057
next_earth_hide:
    out (c),a
    out (c),a
    out (c),a
    out (c),a
    djnz next_earth_hide
    ret

next_earth_tick:
    call next_earth_window_begin
    ld a,MM_NEXT_MMU2_REG
    call next_earth_read_reg
    push af
    ld a,MM_NEXT_EARTH_BUFFER_PAGE
    defb $ED,$92,MM_NEXT_MMU2_REG
    call next_earth_wireframe
    ld a,MM_NEXT_EARTH_TABLE_PAGE
    ld de,0
    jr nz,next_earth_table_ready
    ld a,MM_NEXT_WIRE_PAGE
    ld de,MM_NEXT_WIRE_TABLE
next_earth_table_ready:
    defb $ED,$92,MM_NEXT_MMU0_REG
    push de
    ld a,(_frame_idx)
    ld l,a
    ld h,0
    ld e,a
    ld d,0
    add hl,hl
    add hl,de
    pop de
    add hl,de
    ld a,(hl)
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    ex de,hl
    defb $ED,$92,MM_NEXT_MMU0_REG
    call next_earth_wireframe
    ld de,$4000
    jr nz,next_earth_delta_ready
    ld de,MM_NEXT_WIRE_BUFFER
next_earth_delta_ready:
    call earth_apply_delta
    call next_earth_wireframe
    ld a,(next_earth_patterns)
    ld bc,$303B
    out (c),a
    ld hl,$4000
    ld c,$5B
    ld d,25
    jr nz,next_earth_upload_colour
    call next_earth_upload_wireframe
    jr next_earth_uploaded
next_earth_upload_colour:
    call next_earth_upload
next_earth_uploaded:
    pop af
    defb $ED,$92,MM_NEXT_MMU2_REG
    call next_earth_window_end

    ; Commit the new pattern set after all 25 patterns have been uploaded.
    ld bc,$303B
    xor a
    out (c),a
    ld c,$57
    ld a,(next_earth_patterns)
    or $80
    ld l,a                     ; visible flag and first pattern
    ld e,56                    ; ULA y=24 plus 32-pixel sprite border
    ld h,5
next_earth_row:
    ld d,120                   ; ULA x=88 plus 32-pixel sprite border
    ld b,5
next_earth_sprite:
    out (c),d
    out (c),e
    xor a
    out (c),a
    out (c),l
    inc l
    ld a,d
    add a,16
    ld d,a
    djnz next_earth_sprite
    ld a,e
    add a,16
    ld e,a
    dec h
    jr nz,next_earth_row

    ld a,(next_earth_patterns)
    xor 25
    ld (next_earth_patterns),a
    ld a,(_frame_idx)
    inc a
    cp NEXT_EARTH_FRAMES
    jr c,next_earth_frame_ready
    xor a
next_earth_frame_ready:
    ld (_frame_idx),a
    ret

; Z only for the two monochrome themes; no resident mode state is needed.
next_earth_wireframe:
    ld a,(_current_theme)
    cp 2
    ret z
    cp 4
    ret

; Stream pixels straight to patterns, avoiding a 6400-byte RAM roundtrip.
next_earth_upload_wireframe:
    ld de,MM_NEXT_WIRE_BUFFER
next_earth_wire_byte:
    ld a,(de)
    inc de
    push af
    and $F0
    rrca
    rrca
    add a,next_earth_wire_lut & 255
    ld l,a
    ld h,next_earth_wire_lut >> 8
    outi
    outi
    outi
    outi
    pop af
    and 15
    add a,a
    add a,a
    add a,next_earth_wire_lut & 255
    ld l,a
    ld h,next_earth_wire_lut >> 8
    outi
    outi
    outi
    outi
    ld a,d
    cp (MM_NEXT_WIRE_BUFFER+800) >> 8
    jr nz,next_earth_wire_byte
    ld a,e
    cp (MM_NEXT_WIRE_BUFFER+800) & 255
    jr nz,next_earth_wire_byte
    ret

    ALIGN 64
next_earth_wire_lut:
    db 0,0,0,0
    db 0,0,0,1
    db 0,0,1,0
    db 0,0,1,1
    db 0,1,0,0
    db 0,1,0,1
    db 0,1,1,0
    db 0,1,1,1
    db 1,0,0,0
    db 1,0,0,1
    db 1,0,1,0
    db 1,0,1,1
    db 1,1,0,0
    db 1,1,0,1
    db 1,1,1,0
    db 1,1,1,1

next_earth_upload:
    ld b,0
    otir
    dec d
    jr nz,next_earth_upload
    ret

next_earth_load_palette:
    ld a,(_current_theme)
    jr next_earth_palette_begin
next_earth_load_star_palette:
    ld a,(_current_theme)
    or $80
next_earth_palette_begin:
    ld c,a
    ld b,0
next_earth_palette_colour:
    ld d,(hl)
    inc hl
    ld e,(hl)
    inc hl
    push hl
    ld a,b
    or a
    jr nz,next_earth_palette_opaque
    ; Reserve a non-ULA colour: global transparency also applies to ULA text.
    ld d,$E2
    ld e,0
    jr next_earth_palette_write
next_earth_palette_opaque:
    call next_earth_theme_colour
next_earth_palette_write:
    pop hl
    ld a,d
    defb $ED,$92,$44
    ld a,e
    defb $ED,$92,$44
    djnz next_earth_palette_colour
    ret

; RGB333 D:E -> D:E; C=theme (bit 7: stars). Conversion only on ABOUT open.
next_earth_theme_colour:
    bit 7,c
    jr nz,next_earth_art_colour
    ld a,b
    cp 255                    ; palette entry 1 is the only wireframe line colour
    jr nz,next_earth_art_colour
    ld a,c
    cp 2
    jr z,next_earth_wire_green
    cp 4
    jr nz,next_earth_art_colour
    ld de,0
    ret
next_earth_wire_green:
    ld de,$1C00
    ret
next_earth_art_colour:
    ld a,c
    and $7F
    cp 2
    ret c
    cp 3
    ret z
    cp 5
    ret nc
    ld a,d
    rlca
    rlca
    rlca
    and 7
    ld h,a
    ld a,d
    rrca
    rrca
    and 7
    ld l,a
    ld a,d
    and 3
    add a,a
    or e
    ld e,a
    ld a,c
    and $7F
    cp 4
    jr z,next_earth_alto_colour
    ld a,h
    cp l
    jr nc,next_earth_colour_max
    ld a,l
next_earth_colour_max:
    cp e
    jr nc,next_earth_colour_level
    ld a,e
next_earth_colour_level:
    ld l,a
    ld h,0
    ld e,0
    jr next_earth_encode_colour
next_earth_alto_colour:
    ; Green-weighted luminance separates land from equally bright blue oceans.
    ld a,l
    add a,a
    add a,h
    add a,e
    srl a
    bit 7,c
    jr nz,next_earth_alto_inverse
    ld d,a
    ld a,b
    cp 177                    ; sprite entries 1..79 belong to the globe
    ld a,d
    jr c,next_earth_alto_inverse
    cp 8
    jr c,next_earth_alto_level
    ld a,7
    jr next_earth_alto_level
next_earth_alto_inverse:
    srl a
    ld e,a
    ld d,0
    ld hl,next_earth_alto_shades
    add hl,de
    ld a,(hl)
next_earth_alto_level:
    ld h,a
    ld l,a
    ld e,a
next_earth_encode_colour:
    ld a,h
    rrca
    rrca
    rrca
    ld d,a
    ld a,l
    add a,a
    add a,a
    or d
    ld d,a
    ld a,e
    srl a
    or d
    ld d,a
next_earth_colour_original:
    ld a,e
    and 1
    ld e,a
    ret
next_earth_alto_shades:
    db 5,4,3,2,1,0,0,0        ; dark stars and wordmark on Alto's grey paper

next_starfield_open:
    ; Keep only Layer 2 visibility: the Next-theme banner stays on screen while
    ; the starfield unpacks, and next_starfield_show swaps the registers.
    ld bc,$123B
    in a,(c)
    ld (next_starfield_access),a
    and 2
    out (c),a
    call next_earth_wireframe
    ret z                      ; Terminal/Alto show the ULA paper
    call next_earth_window_begin
    call next_starfield_unpack
    ld a,MM_NEXT_EARTH_PAGE+2
    defb $ED,$92,MM_NEXT_MMU0_REG
    ld a,(next_earth_palette)
    and 3
    or $58                     ; write second Layer 2 palette; first stays displayed
    defb $ED,$92,$43
    defb $ED,$91,$40,0
    ld hl,$1900
    call next_earth_load_star_palette
    ld a,(next_earth_palette)
    and 3
    or $68                     ; subsequent upload writes second sprite palette
    defb $ED,$92,$43
    jp next_earth_window_end

next_starfield_show:
    call next_earth_wireframe
    ld a,0
    jr z,next_starfield_write_access  ; hide Layer 2 at the sprite reveal
    call next_starfield_swap_regs
    ld a,$1C
    call next_earth_read_reg
    and 3
    ld (next_starfield_clip_index),a
    call next_starfield_swap_clip
    ld a,(next_earth_palette)
    and 3
    or $6C                     ; display both second palettes
    defb $ED,$92,$43
    ld a,2                     ; visible Layer 2, no read/write mapping
next_starfield_write_access:
    ld bc,$123B
    out (c),a
    ret

next_starfield_unpack:
    ; Reconstruct all 48K from seven scanlines per globe-page tail.
    ; DI, code in MMU1; restore MMU2 before returning to the resident.
    ld a,MM_NEXT_MMU2_REG
    call next_earth_read_reg
    push af
    ld a,MM_NEXT_STARFIELD_BANK*2
    ld (next_starfield_dest_page),a
    defb $ED,$92,MM_NEXT_MMU2_REG
    ld a,MM_NEXT_EARTH_PAGE+3
    ld (next_starfield_source_page),a
    defb $ED,$92,MM_NEXT_MMU0_REG
    ld hl,$1900
    ld de,$4000
next_starfield_copy_row:
    ld bc,256
    ldir
    ld a,h
    cp $20
    jr nz,next_starfield_source_ready
    ld h,$19
    ld a,(next_starfield_source_page)
    inc a
    ld (next_starfield_source_page),a
    defb $ED,$92,MM_NEXT_MMU0_REG
next_starfield_source_ready:
    ld a,d
    cp $60
    jr nz,next_starfield_copy_row
    ld d,$40
    ld a,(next_starfield_dest_page)
    inc a
    cp MM_NEXT_STARFIELD_BANK*2+6
    jr z,next_starfield_copied
    ld (next_starfield_dest_page),a
    defb $ED,$92,MM_NEXT_MMU2_REG
    jr next_starfield_copy_row
next_starfield_copied:
    pop af
    defb $ED,$92,MM_NEXT_MMU2_REG
    ret

next_starfield_source_page: db 0
next_starfield_dest_page: db 0

next_starfield_close:
    xor a
    call next_starfield_write_access
    call next_starfield_swap_regs
    call next_starfield_swap_clip
    ld a,(next_starfield_clip_index)
    or a
    ret z
    ld d,a
next_starfield_clip_advance:
    ld a,$18
    call next_earth_read_reg
    out (c),a                  ; rewrite unchanged coordinate to advance index
    dec d
    jr nz,next_starfield_clip_advance
    ret

next_starfield_swap_regs:
    ; Exchange desired/saved state. Closing restores both registers and table.
    ld hl,next_starfield_regs
    ld d,6
next_starfield_swap_reg:
    ld a,(hl)
    inc hl
    call next_earth_read_reg
    ld e,(hl)
    ld (hl),a
    out (c),e
    inc hl
    dec d
    jr nz,next_starfield_swap_reg
    ret

next_starfield_swap_clip:
    defb $ED,$91,$1C,1          ; reset only Layer 2 clip index
    ld hl,next_starfield_clip
    ld d,4
next_starfield_clip_coord:
    ld a,$18
    call next_earth_read_reg
    ld e,(hl)
    ld (hl),a
    out (c),e
    inc hl
    dec d
    jr nz,next_starfield_clip_coord
    ret

next_starfield_regs:
    db $12,MM_NEXT_STARFIELD_BANK, $14,$E2, $16,0, $17,0, $70,0, $71,0
next_starfield_clip: db 0,255,0,191
next_starfield_access: db 0
next_starfield_clip_index: db 0

next_earth_logo:
    ld bc,$303B
    ld a,25
    out (c),a
    ld c,$57
    ld l,100
    ld e,136                   ; ULA y=104
    ld h,2
next_earth_logo_row:
    ld d,72                    ; ULA x=40
    ld b,11
next_earth_logo_sprite:
    out (c),d
    out (c),e
    ld a,$50                   ; palette entries 80..95
    out (c),a
    ld a,l
    srl a
    or $C0                     ; visible, extended, pattern N5..0
    out (c),a
    ld a,l
    rrca
    rrca
    and $40
    or $80                     ; 4-bit, pattern N6 selects half-pattern
    out (c),a
    inc l
    ld a,d
    add a,16
    ld d,a
    djnz next_earth_logo_sprite
    ld a,e
    add a,16
    ld e,a
    dec h
    jr nz,next_earth_logo_row
    ret

next_earth_window_begin:
    di
    ld a,$07
    call next_earth_read_reg
    and 3
    ld (next_earth_cpu),a
    defb $ED,$91,$07,3          ; bounded upload at 28MHz, then restore caller speed
    ld a,MM_NEXT_MMU0_REG
    call next_earth_read_reg
    ld (next_earth_mmu),a
    ret
next_earth_window_end:
    ld a,(next_earth_mmu)
    defb $ED,$92,MM_NEXT_MMU0_REG
    ld a,(next_earth_cpu)
    defb $ED,$92,$07
    ret
next_earth_read_reg:
    ld bc,$243B
    out (c),a
    inc b
    in a,(c)
    ret

next_earth_layers: db 0
next_earth_palette: db 0
next_earth_transparent: db 0
next_earth_patterns: db 0
next_earth_mmu: db 0
next_earth_cpu: db 0

; Startup only, before UART initialization. NEX stores 32 independent ZX0
; streams in the first Earth banks. Stage each compressed page in page 75,
; then expand from page 59 down to 28 so unread input cannot be overwritten.
next_earth_expand:
    call next_earth_window_begin
    ex af,af'
    push af
    ex af,af'
    ld a,MM_NEXT_MMU2_REG
    call next_earth_read_reg
    push af
    ld a,MM_NEXT_EARTH_BUFFER_PAGE
    defb $ED,$92,MM_NEXT_MMU2_REG
    ld a,MM_NEXT_EARTH_PAGE+31
    ld (next_earth_expand_dest),a
next_earth_expand_page:
    sub MM_NEXT_EARTH_PAGE
    ld l,a
    ld h,0
    ld e,l
    ld d,h
    add hl,hl
    add hl,hl
    add hl,de                 ; five-byte table entry
    ld a,MM_NEXT_EARTH_PAGE
    defb $ED,$92,MM_NEXT_MMU0_REG
    ld a,(hl)
    ld (next_earth_expand_source),a
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld c,(hl)
    inc hl
    ld b,(hl)
    ex de,hl
    defb $ED,$92,MM_NEXT_MMU0_REG
    ld de,$4000
    push hl
    push bc
    ld b,h
    ld c,l
    ld hl,$2000
    or a
    sbc hl,bc                 ; room in the current source MMU page
    pop bc
    push hl
    or a
    sbc hl,bc
    pop hl
    jr nc,next_earth_expand_one_copy
    push bc
    ld b,h
    ld c,l
    ex (sp),hl
    or a
    sbc hl,bc
    ld (next_earth_expand_remaining),hl
    pop bc
    pop hl
    ldir
    ld a,(next_earth_expand_source)
    inc a
    defb $ED,$92,MM_NEXT_MMU0_REG
    ld hl,0
    ld bc,(next_earth_expand_remaining)
    ldir
    jr next_earth_expand_staged
next_earth_expand_one_copy:
    pop hl
    ldir
next_earth_expand_staged:
    ld a,(next_earth_expand_dest)
    defb $ED,$92,MM_NEXT_MMU0_REG
    ld hl,$4000
    ld de,0
    call next_earth_zx0
    ld a,(next_earth_expand_dest)
    dec a
    ld (next_earth_expand_dest),a
    cp MM_NEXT_EARTH_PAGE-1
    jr nz,next_earth_expand_page
    pop af
    defb $ED,$92,MM_NEXT_MMU2_REG
    call next_earth_window_end
    ex af,af'
    pop af
    ex af,af'
    ret
next_earth_expand_dest: db 0
next_earth_expand_source: db 0
next_earth_expand_remaining: dw 0

; Einar Saukas' ZX0 v1 standard decoder (69 bytes), as shipped by z88dk.
; HL=compressed source, DE=output; startup wrapper preserves alternate AF.
; BSD 3-Clause License
; Copyright (c) 2021, Einar Saukas. All rights reserved.
;
; Redistribution and use in source and binary forms, with or without
; modification, are permitted provided that the following conditions are met:
; 1. Redistributions of source code must retain the above copyright notice,
;    this list of conditions and the following disclaimer.
; 2. Redistributions in binary form must reproduce the above copyright notice,
;    this list of conditions and the following disclaimer in the documentation
;    and/or other materials provided with the distribution.
; 3. Neither the name of the copyright holder nor the names of its contributors
;    may be used to endorse or promote products derived from this software
;    without specific prior written permission.
;
; THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
; AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
; IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
; ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
; LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
; CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
; SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
; INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
; CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
; ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
; POSSIBILITY OF SUCH DAMAGE.
next_earth_zx0:
    ld bc,$FFFF
    push bc
    inc bc
    ld a,$80
next_earth_zx0_literals:
    call next_earth_zx0_elias
    ldir
    add a,a
    jr c,next_earth_zx0_offset
    call next_earth_zx0_elias
next_earth_zx0_copy:
    ex (sp),hl
    push hl
    add hl,de
    ldir
    pop hl
    ex (sp),hl
    add a,a
    jr nc,next_earth_zx0_literals
next_earth_zx0_offset:
    call next_earth_zx0_elias
    ex af,af'
    pop af
    xor a
    sub c
    ret z
    ld b,a
    ex af,af'
    ld c,(hl)
    inc hl
    rr b
    rr c
    push bc
    ld bc,1
    call nc,next_earth_zx0_backtrack
    inc bc
    jr next_earth_zx0_copy
next_earth_zx0_elias:
    inc c
next_earth_zx0_elias_loop:
    add a,a
    jr nz,next_earth_zx0_elias_skip
    ld a,(hl)
    inc hl
    rla
next_earth_zx0_elias_skip:
    ret c
next_earth_zx0_backtrack:
    add a,a
    rl c
    rl b
    jr next_earth_zx0_elias_loop
