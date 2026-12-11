;; memory_map.inc - fixed addresses, banks and pages of every target.
;; Keep in step with include/memory_map.h (tools/test_memory_map.py checks
;; both) and docs/memory_map.md. Values only: including it emits no bytes.

; Common main RAM
defc MM_RING_BASE        = $F500    ; 2 KiB RX ring, also the Classic overlay slot
defc MM_RING_SIZE        = $0800
defc MM_IGNORE_BASE      = $FD00    ; 80-byte ignore list, after the ring
defc MM_USER_MODE        = $FD50    ; 6-byte user mode on every target, before the stack
defc MM_LINE_BUFFER      = $5CB6    ; CHANS workspace: input line (128 B)
defc MM_CLASSIC_ROW_CACHE = $5DB6   ; 5 B after CHANS, below the resident image
defc MM_TEMP_INPUT       = $5D36    ; CHANS workspace: input copy (128 B)
defc MM_OVL_BOUNCE       = $5B80    ; printer buffer: 64-byte 128K bank bounce
defc MM_SPCTLK9_BASE     = $4000    ; startup overlay runs from the screen
defc MM_INBOX_SIZE       = 845      ; Inbox rows, header included
defc MM_SRVLOG_SEL       = 4        ; inbox_sel value of the server log (same 845-byte geometry)

; Classic 128K: port $7FFD values and $C000 window high bytes
defc MM_128_PORT_NORMAL  = $10      ; ROM 1 (ROM 3 on +2A/+3), bank 0
defc MM_128_PORT_OVL     = $14      ; bank 4: overlay ids 0-7
defc MM_128_PORT_DATA    = $16      ; bank 6: Inbox, server log, id 9 and SPCTLK11
defc MM_128_PORT_DAT0    = $11      ; bank 1: SPECTALK.DAT 0..16383
defc MM_128_PORT_DAT1    = $13      ; bank 3: SPECTALK.DAT 16384..32767
defc MM_128_PORT_DAT2    = $17      ; bank 7: SPECTALK.DAT 32768..49151
defc MM_128_SLOT_HI      = $C0      ; overlay id n at $C000 + (n & 7) * 2048
defc MM_128_INBOX_HI     = $C0      ; bank 6 $C000..$C34C
defc MM_128_SRVLOG_HI    = $C4      ; bank 6 $C400..$C74C: INBOX_HI | MM_SRVLOG_SEL
defc MM_128_EARTH_HI     = $D0      ; bank 6 $D000..$FFFF: 24 x 512-byte packets

; Classic 48K divMMC: port $E3 values (CONMEM | bank) and $2000 window.
; Core/mutable caches stay in NMI-safe banks 11-15 (work/bank137-20261115/verification.md).
; On 128 KiB boards, banks 5-10 hold NMI-degradable read-only wire frames and SPCTLK11.
defc MM_DMC_PORT_ESX      = $83     ; bank 3 belongs to esxDOS (alias probe)
defc MM_DMC_PORT_WIRE_STD = $85     ; 128 KiB divMMC banks 5..9: ten wire frames per bank (NMI-degradable)
defc MM_DMC_PORT_ALIAS7   = $87     ; bank 7: 64 KiB boards alias bank 15 onto it (probe only)
defc MM_DMC_PORT_OVL11    = $8A     ; 128 KiB divMMC bank 10: SPCTLK11 at $3000..$37FF (NMI-degradable)
defc MM_DMC_PORT_OVL_A   = $8B      ; bank 11: overlay ids 0-2
defc MM_DMC_PORT_OVL_B   = $8E      ; bank 14: overlay ids 3-5
defc MM_DMC_PORT_DATA    = $8F      ; bank 15: overlay ids 6, 7, 9 and the Inbox
defc MM_DMC_PORT_EARTH   = $8C      ; banks 12/13: partial DAT ranges (tools/dmc_dat_layout.py)
defc MM_DMC_PORT_DAT     = $90      ; extended divMMC banks 16..26, 4 KiB DAT per bank
defc MM_DMC_PORT_WIRE    = $9B      ; extended divMMC banks 27..31, ten wire frames per bank
defc MM_DMC_WINDOW_HI    = $20      ; three 2 KiB overlay slots at $2000/$2800/$3000
defc MM_DMC_INBOX_HI     = $38      ; bank 15 $3800..$3B4C
defc MM_DMC_PORT_SRVLOG  = $8B      ; bank 11 $3800..$3B4C: PORT_DATA xor MM_SRVLOG_SEL
defc MM_DMC_EARTH_HI     = $20      ; legacy Earth packet window; tools/test_memory_map.py keeps its bound
defc MM_DMC_SIG_ADDR     = $3DE0    ; "IBXZ" in every claimed bank
defc MM_DMC_SIG0         = $4249    ; "IB"
defc MM_DMC_SIG1         = $5A58    ; "XZ"
defc MM_DMC_RESERVED     = $3DF0    ; esxDOS 0.8.9 NMI area $3DF0..$3DFF
defc MM_DMC_NMI_BANK     = $3DF9    ; esxDOS NMI bank shadow
; Classic: ROM system variables used only by BASIC, ROM printing/streams and
; the calculator, none of which runs once SpecTalkZX starts. The IM1 ISR
; touches KSTATE..REPPER, FLAGS, MODE, FLAGS2 and FRAMES; the ROM error path
; of esx_detect ERR_NR, X_PTR, STKEND and MEM; none is inside these blocks.
; Not proven to survive esxDOS RST 8: only transient data, or data whose loss
; is cosmetic, may live here. Next and Spectranext firmware use them.
defc MM_SYSVAR_A         = $5C0B    ; DEFADD..PIP: names_friend_buf
defc MM_SYSVAR_A_SIZE    = 47
defc MM_SYSVAR_B         = $5C7B    ; UDG..MEMBOT: cat_buf (40 B)
defc MM_SYSVAR_B_SIZE    = 53
defc MM_DMC_PORT_CAT     = $8E      ; bank 14 tail: message catalog (tools/msg_catalog.py)
defc MM_DMC_CAT_HI       = $38      ; $3800..$3DB7 holds SPECTALK.DAT bytes from MM_DMC_CAT_DAT
defc MM_DMC_CAT_DAT      = $0200    ; DAT offset o sits at $3600 + o
defc MM_DMC_CAT_SIZE     = $05B8    ; 1464 B (3 x 488), filled by SPCTLK11 entry 4 at startup
defc MM_DMC_PORT_CMD     = $8D      ; bank 13 tail: command tables (tools/cmd_table.py)
defc MM_DMC_CMD_HI       = $38      ; DAT offset o at $3800 + o - (cmd_dat_base & $FF00), below MM_DMC_SIG_ADDR

; Native Next: 8 KiB physical pages. tools/gen_next_nex.py and
; tools/next_earth.py place the NEX banks; tools/test_memory_map.py checks them.
defc MM_NEXT_MMU0_REG    = $50      ; NextREG MMU0 ($0000..$1FFF): DAT and Earth sources
defc MM_NEXT_MMU1_REG    = $51      ; NextREG MMU1 ($2000..$3FFF): overlays and Inbox
defc MM_NEXT_MMU2_REG    = $52      ; NextREG MMU2 ($4000..$5FFF): Earth and starfield targets
defc MM_NEXT_OVL_PAGE    = 16       ; SPCTLK1-8 in pages 16..23
defc MM_NEXT_OVL_PAGE_HI = 82       ; SPCTLK9/10 in pages 82/83 (bank 41)
defc MM_NEXT_DAT_PAGE    = 24       ; embedded DAT in pages 24..27
defc MM_NEXT_EARTH_PAGE  = 28       ; Earth initial frame, logo and frame pages
defc MM_NEXT_EARTH_TABLE_PAGE = 30  ; 48 (page, offset) frame entries
defc MM_NEXT_WIRE_PAGE   = 53       ; mono frame/table/deltas in spare Earth page heads
defc MM_NEXT_WIRE_TABLE  = 800      ; table offset after the initial packed mono frame
defc MM_NEXT_WIRE_BUFFER = $5900    ; 800 packed bytes after the 6400-byte sprite frame
defc MM_NEXT_BANNER_BANK = 30       ; Layer 2 640x256x4 banner in banks 30..34
defc MM_NEXT_EARTH_BUFFER_PAGE = 75 ; Earth frame reconstruction
defc MM_NEXT_STARFIELD_BANK = 38    ; Layer 2 starfield in banks 38..40
defc MM_NEXT_INBOX_PAGE  = 84       ; Inbox data page, mapped through MMU1
defc MM_NEXT_SRVLOG_HI   = $28      ; server log in the same page at $2800..$2B4C

; Spectranext cartridge
defc MM_SPXN_PAGE_B      = $2000    ; SRAM Page B window: overlay code
defc MM_SPXN_PAGE_SIZE   = $1000    ; one 4 KiB SRAM page
defc MM_SPXN_INBOX_BUF   = $2C00    ; Inbox rows in their own SRAM page
defc MM_SPXN_SRVLOG_BUF  = $2000    ; server log rows in a second reserved SRAM page
defc MM_SPXN_CAT_DAT     = $0200    ; SPECTALK.DAT bytes copied to that page: catalog, command tables
defc MM_SPXN_CAT_SIZE    = $0800    ; 4 x 512 B, filled by SPCTLK8 entry 5 at startup
defc MM_SPXN_CAT_HI      = $22      ; DAT offset o sits at $2200 + o: $2400..$2BFF

; Spectranext ROM entry points
defc SPXN_PAGEIN         = $3FF9
defc SPXN_PAGEOUT        = $007C
defc SPXN_SET_PAGE_B     = $3E36
defc SPXN_PUSH_PAGE_B    = $3E87
defc SPXN_POP_PAGE_B     = $3E8A
defc SPXN_RESERVE_PAGE   = $3E9F
