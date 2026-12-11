; Spectranext XFS adapter, resident part.
;
; The driver's own aggregate (adapters/xfs_compat.asm) links every esx_* entry.
; This one lists only the driver members that resident code or more than one
; overlay calls, unmodified and in the driver's aggregate form and order.
; Left out because nothing references them on this target: fcreate,
; fopen_update, fopen_write_trunc, frename, readdir and fseek_end. The
; replace-write transaction (freplace, fwrite, commit and their helpers) is
; linked into SPCTLK4 with overlay/xfs_write_ovl.asm, its only caller, and
; funlink into SPCTLK4 and SPCTLK8 with overlay/xfs_unlink_ovl.asm.
;
; Order matters: open falls through into open_selected, mkdir into
; mkdir_selected and opendir into opendir_selected.
; The size gates of common.inc stay off, so fclose and release_keep keep the
; replace-aware state handling that freplace relies on.

defc SPXN_AGGREGATE = 1
INCLUDE "lib/xfs_compat/common.inc"

INCLUDE "lib/xfs_compat/close_active.asm"
INCLUDE "lib/xfs_compat/open_keep.asm"
INCLUDE "lib/xfs_compat/use_keep.asm"
INCLUDE "lib/xfs_compat/release_keep.asm"
INCLUDE "lib/xfs_compat/fopen.asm"
INCLUDE "lib/xfs_compat/open.asm"
INCLUDE "lib/xfs_compat/open_selected.asm"
INCLUDE "lib/xfs_compat/open_fail.asm"
INCLUDE "lib/xfs_compat/fread.asm"
INCLUDE "lib/xfs_compat/io_fail.asm"
INCLUDE "lib/xfs_compat/fclose.asm"
INCLUDE "lib/xfs_compat/open_restore_fail.asm"
INCLUDE "lib/xfs_compat/close_fail.asm"
INCLUDE "lib/xfs_compat/prime_mount.asm"
INCLUDE "lib/xfs_compat/mkdir.asm"
INCLUDE "lib/xfs_compat/mkdir_selected.asm"
INCLUDE "lib/xfs_compat/path_result.asm"
INCLUDE "lib/xfs_compat/fseek.asm"
INCLUDE "lib/xfs_compat/opendir.asm"
INCLUDE "lib/xfs_compat/opendir_selected.asm"
INCLUDE "lib/xfs_compat/select_slot0.asm"
INCLUDE "lib/xfs_compat/bindings.asm"
INCLUDE "lib/xfs_compat/init.asm"
INCLUDE "lib/xfs_compat/publish_handle.asm"
