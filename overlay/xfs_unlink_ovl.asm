; Spectranext file delete, linked into the two overlays that call it:
; SPCTLK4 (cleanup of a failed new file in xfs_write_ovl.asm)
; and SPCTLK8 (bookmark delete). The driver members are included unmodified,
; in the driver's aggregate form; they reach the resident adapter through its
; close, slot and mount entries. The path comes from the caller.

defc SPXN_AGGREGATE = 1
INCLUDE "lib/xfs_compat/common.inc"

EXTERN _esx_fclose
EXTERN xfs_prime_mount
EXTERN xfs_select_slot0
PUBLIC xfs_unlink_close_fail

INCLUDE "lib/xfs_compat/funlink.asm"
INCLUDE "lib/xfs_compat/unlink_close_fail.asm"
INCLUDE "lib/xfs_compat/unlink_fail.asm"
