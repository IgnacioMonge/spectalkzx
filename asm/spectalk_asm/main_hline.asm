PUBLIC _main_hline
_main_hline:
    ld a, (_main_col)
    or a
    call nz, _main_newline

    ld a, (_main_col)
    cp 64
    ret z                       ; pagination cancelled the initial newline

    ld a, (_main_line)
    call _compute_screen_base
    inc h
    inc h
    inc h                       ; scanline 3
    ld a, 0xFF
    call fast_fill_32

    ld a, (_main_line)
    call _compute_attr_base
    ld a, (_current_attr)
    call fast_fill_32

    jp _main_newline
