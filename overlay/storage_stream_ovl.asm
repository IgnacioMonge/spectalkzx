; Private writer ABI shared by the two storage backends. A producer returns
; L=1 only after every chunk succeeded; it can be called again to verify XFS.
PUBLIC _esx_replace_write
PUBLIC _esx_replace_generated
EXTERN _esx_buf
EXTERN _esx_count
EXTERN _esx_result

; Existing buffer/count ABI, used by bookmarks.
_esx_replace_write:
    ld de, (_esx_buf)
    ld (storage_buffer), de
    ld de, (_esx_count)
    ld (storage_count), de
    ld de, storage_buffer_writer
    jr storage_set_writer

; Callee stack: return, path, writer (sdcc_iy left-to-right arguments).
_esx_replace_generated:
    pop bc
    pop hl
    pop de
    push bc
storage_set_writer:
    ld (storage_writer), de
    jp storage_replace_start

storage_generate:
    ld hl, (storage_writer)
    jp (hl)

storage_buffer_writer:
    ld hl, (storage_buffer)
    ld (_esx_buf), hl
    ld hl, (storage_count)
    ld (_esx_count), hl
    jp _storage_write_chunk

storage_writer: defs 2
storage_buffer: defs 2
storage_count:  defs 2
