;; split_ovl.asm -- split view controls of SPCTLK10 (Spectranext only).
;; Assembles the controls of asm/spectalk_asm/45_split_view.asm for the copy
;; of SPCTLK10 in the private Inbox page: entries 5-8 of overlay_entry10.asm,
;; entered through the stubs in asm/inbox_ram.asm. The helpers stay resident.
DEFINE SPLIT_PAGE
EXTERN _pane_split, _pane_focus, _pane_win, _pane_w, _pane_x0, _pane_cur, _pane_req
EXTERN _channel_count, _current_channel_idx, _status_bar_dirty
EXTERN _split_layout, _split_row3, _pane_restore, _pane_show, _pane_reset
EXTERN _clear_main, _redraw_input_full, _refresh_other_channel_activity
EXTERN _l_channel_flags_ptr, _channel_name_ptr, _st_strlen, _ui_err
EXTERN _ikkle_packed, ikkle_blit_de_hl
EXTERN split_next, split_slot_ptr, _pane_select_current
INCLUDE "../asm/spectalk_asm/45_split_view.asm"
