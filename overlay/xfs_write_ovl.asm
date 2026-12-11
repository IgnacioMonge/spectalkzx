; XFS staged replacement. Never truncate the target: commit and verify .NEW,
; then RENAME and verify the visible target (the driver's atomic helper order).
defc SPXN_AGGREGATE = 1
INCLUDE "lib/xfs_compat/common.inc"

EXTERN _esx_fclose
EXTERN _esx_fopen
EXTERN _esx_fread
EXTERN _esx_fseek_set
EXTERN _esx_funlink
EXTERN xfs_mkdir_selected
EXTERN xfs_open_selected
EXTERN xfs_opendir_selected
EXTERN xfs_select_slot0
EXTERN xfs_prime_mount
EXTERN xfs_unlink_close_fail

INCLUDE "lib/xfs_compat/freplace.asm"
INCLUDE "lib/xfs_compat/readdir_fail.asm"
INCLUDE "lib/xfs_compat/scratch_preserve.asm"
INCLUDE "lib/xfs_compat/scratch_restore.asm"
INCLUDE "lib/xfs_compat/fwrite.asm"
INCLUDE "lib/xfs_compat/io_fail.asm"
INCLUDE "lib/xfs_compat/commit.asm"
INCLUDE "lib/xfs_compat/path_result.asm"
; RENAME's close-error tail belongs to the unlink object: use its far jump.
defc SPXN_LIB_MEMBER = 1
INCLUDE "lib/xfs_compat/frename.asm"
INCLUDE "lib/xfs_compat/fseek_end.asm"
INCLUDE "overlay/storage_stream_ovl.asm"

storage_replace_start:
    push ix
    ld (xfs_write_target), hl
    ld hl, -32
    add hl, sp
    ld sp, hl
    ld (xfs_write_path), hl
    ex de, hl
    ld hl, (xfs_write_target)
    ld b, 31
xfs_write_path_copy:
    ld a, (hl)
    inc hl
    ld (de), a
    inc de
    or a
    jr z, xfs_write_path_copied
    djnz xfs_write_path_copy
    jp xfs_write_false
xfs_write_path_copied:
    ; Product paths have a three-letter extension and fit this stack frame.
    ld hl, -4
    add hl, de
    ld (hl), 'N'
    inc hl
    ld (hl), 'E'
    inc hl
    ld (hl), 'W'
    ld hl, (xfs_write_path)
    call _esx_funlink
    ld hl, (xfs_write_path)
    call _esx_freplace
    ld a, (_esx_handle)
    or a
    jp z, xfs_write_false
    xor a
    ld (xfs_write_mode), a
    ld hl, 0
    ld (xfs_write_size), hl
    call storage_generate
    dec l
    push af
    call _esx_fclose
    ld e, l
    pop af
    jp nz, xfs_write_cleanup
    ld a, e
    or a
    jp nz, xfs_write_cleanup
    ld hl, (xfs_write_path)
    call _esx_commit
    ld a, (_esx_result)
    or a
    jp z, xfs_write_cleanup
    ld hl, (xfs_write_path)
    call xfs_write_verify
    ld a, l
    or a
    jp nz, xfs_write_false       ; keep committed .NEW for recovery

    ld hl, (xfs_write_target)
    ld (_esx_buf), hl
    ld hl, (xfs_write_path)
    call _esx_frename
    ld a, l
    or a
    jp z, xfs_write_false
    ld hl, (xfs_write_target)
    call xfs_write_verify
    ld a, l
    or a
    jr z, xfs_write_true
    cp 1                        ; only a confirmed mismatch permits unshadow
    jp nz, xfs_write_false
    ld hl, (xfs_write_path)
    call _esx_fopen
    ld a, (_esx_handle)
    or a
    jr z, xfs_write_temp_absent
    call _esx_fclose
    jp xfs_write_false
xfs_write_temp_absent:
    call _spxn_rom_error
    ld a, l
    cp 2                        ; translated XFS ENOENT
    jp nz, xfs_write_false
    ld hl, (xfs_write_target)
    call _esx_funlink
    ld a, (_esx_result)
    or a
    jp z, xfs_write_false
    ld hl, (xfs_write_target)
    call xfs_write_verify        ; peel once only, never after uncertain I/O
    ld a, l
    or a
    jr nz, xfs_write_false
xfs_write_true:
    ld l, 1
    jr xfs_write_return
xfs_write_cleanup:
    ld hl, (xfs_write_path)
    call _esx_funlink
xfs_write_false:
    ld l, 0
xfs_write_return:
    ld de, 32
    ex de, hl
    add hl, sp
    ld sp, hl
    ex de, hl
    pop ix
    ret

; HL=path. L=0 exact, 1 confirmed mismatch, 2 uncertain I/O failure.
xfs_write_verify:
    call _esx_fopen
    ld a, (_esx_handle)
    or a
    jr z, xfs_verify_io_return
    call _esx_fseek_end
    ld a, l
    or a
    jr nz, xfs_verify_io_close
    ld hl, (_spxn_regs + 3)
    ld a, h
    or l
    jr nz, xfs_verify_size
    ld hl, (_spxn_regs + 5)
    ld de, (xfs_write_size)
    or a
    sbc hl, de
    jr nz, xfs_verify_size
    ld hl, 0
    call _esx_fseek_set
    dec l
    jr nz, xfs_verify_io_close
    xor a
    ld (xfs_verify_status), a
    inc a
    ld (xfs_write_mode), a
    call storage_generate
    ld a, l
    or a
    jr nz, xfs_verify_close
    ld a, (xfs_verify_status)
    or a
    jr nz, xfs_verify_close
xfs_verify_io_close:
    ld a, 2
    jr xfs_verify_status_close
xfs_verify_size:
    ld a, 1
xfs_verify_status_close:
    ld (xfs_verify_status), a
xfs_verify_close:
    call _esx_fclose
    ld a, l
    or a
    jr nz, xfs_verify_io_return
    ld a, (xfs_verify_status)
    ld l, a
    ret
xfs_verify_io_return:
    ld l, 2
    ret

PUBLIC _storage_write_chunk
_storage_write_chunk:
    ld a, (xfs_write_mode)
    or a
    jr nz, xfs_verify_chunk
    ld hl, (_esx_count)
    ld de, (xfs_write_size)
    add hl, de
    ld (xfs_write_size), hl
    call _esx_fwrite
    ld hl, (_esx_result)
    ld de, (_esx_count)
    or a
    sbc hl, de
    ld l, 0
    ret nz
    inc l
    ret

; A stack slice keeps the expected chunk, RX, input and catalog RAM intact.
xfs_verify_chunk:
    push ix
    ld hl, (_esx_buf)
    push hl
    ld (xfs_verify_ptr), hl
    ld hl, (_esx_count)
    push hl
    ld (xfs_verify_left), hl
    ld hl, -32
    add hl, sp
    ld sp, hl
    push hl
    pop ix
xfs_verify_chunk_next:
    ld hl, (xfs_verify_left)
    ld a, h
    or l
    jr z, xfs_verify_chunk_ok
    ld a, h
    or a
    jr nz, xfs_verify_chunk_full
    ld a, l
    cp 33
    jr c, xfs_verify_chunk_read
xfs_verify_chunk_full:
    ld hl, 32
xfs_verify_chunk_read:
    ld (_esx_count), hl
    push ix
    pop hl
    ld (_esx_buf), hl
    call _esx_fread
    call _spxn_rom_error
    ld a, h
    or l
    jr nz, xfs_verify_chunk_io
    ld hl, (_esx_result)
    ld a, h
    or l
    jr z, xfs_verify_chunk_io
    ld de, (_esx_count)
    or a
    sbc hl, de
    jr c, xfs_verify_chunk_count
    jr nz, xfs_verify_chunk_io
xfs_verify_chunk_count:
    ld de, (_esx_result)
    ld hl, (xfs_verify_left)
    or a
    sbc hl, de
    ld (xfs_verify_left), hl
    ld b, e                     ; actual bytes, 1..32
    push ix
    pop de
    ld hl, (xfs_verify_ptr)
xfs_verify_byte:
    ld a, (de)
    cp (hl)
    jr nz, xfs_verify_chunk_different
    inc de
    inc hl
    djnz xfs_verify_byte
    ld (xfs_verify_ptr), hl
    jr xfs_verify_chunk_next
xfs_verify_chunk_different:
    ld a, 1
    jr xfs_verify_chunk_failed
xfs_verify_chunk_io:
    ld a, 2
xfs_verify_chunk_failed:
    ld (xfs_verify_status), a
    ld l, 0
    jr xfs_verify_chunk_return
xfs_verify_chunk_ok:
    ld l, 1
xfs_verify_chunk_return:
    ld a, l
    ld hl, 32
    add hl, sp
    ld sp, hl
    pop de
    ld (_esx_count), de
    pop de
    ld (_esx_buf), de
    ld l, a
    pop ix
    ret

xfs_write_target: defs 2
xfs_write_path:   defs 2
xfs_write_size:   defs 2
xfs_write_mode:   defb 0
xfs_verify_status: defb 0
xfs_verify_ptr:    defs 2
xfs_verify_left:   defs 2
