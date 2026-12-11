;; Classic 48K data in divMMC RAM banks through the CONMEM window at $2000:
;; Inbox and server log rows, the overlay cache, DAT ranges, catalog, command
;; pages and wire frames. SPCTLK10 probes the minimum banks; the extension
;; probe claims banks 16..31 and _dmc_wire_init NMI-degradable banks 5..10.
;; esxDOS 0.8.9 NMI contract
;; (SoftROM-ZX docs/divmmc.md): banks hold data only, code and stack stay in
;; main RAM, bank offsets $1DF0..$1DFF are reserved with the bank number at
;; $1DF9, the signature at $1DE0 is read after each copy, the copy retries a
;; bounded number of times and the exit is an OUT from RAM.
INCLUDE "../include/memory_map.inc"
SECTION bss_user
PUBLIC _dmc_bank_ok
_dmc_bank_ok:       defs 1          ; bit 0: banks 11..15, bit 1: catalog, bit 2: banks 5..10 wire/SPCTLK11
PUBLIC _dmc_extended
_dmc_extended:      defs 1          ; banks 16..31 proved distinct and owned
dmc_attempts:       defs 1
dmc_port:           defs 1

SECTION code_user
PUBLIC dmc_copy
defc DMC_SIG0 = MM_DMC_SIG0         ; "IB" at $3DE0 in every claimed bank
defc DMC_SIG1 = MM_DMC_SIG1         ; "XZ" at $3DE2

; HL = source, DE = destination, BC = length (nonzero), A = port $E3 value.
; One side lies in the window below $3DE0. Returns CF clear, or CF set after
; eight copies lost the mapping to an NMI (the destination is then unusable).
dmc_copy:
    ld (dmc_port),a
    ld a,8
    ld (dmc_attempts),a
dmc_retry:
    push hl
    push de
    push bc
    di
    ld a,(dmc_port)
    out ($e3),a
    ldir
dmc_copied:
    ld a,(dmc_port)
    and $3f
    ld hl,MM_DMC_NMI_BANK
    cp (hl)
    jr nz,dmc_unmap
dmc_signature:
    ld hl,(MM_DMC_SIG_ADDR)
    ld de,DMC_SIG0
    or a
    sbc hl,de
    jr nz,dmc_unmap
    ld hl,(MM_DMC_SIG_ADDR + 2)
    ld de,DMC_SIG1
    or a
    sbc hl,de
dmc_unmap:
    ld a,0               ; keeps Z and CF
    out ($e3),a
    pop bc
    pop de
    pop hl
    ret z                ; CF clear after the matching compare
    ld a,(dmc_attempts)
    dec a
    ld (dmc_attempts),a
    jr nz,dmc_retry
    scf
    ret

; Cold 48K startup only. Both claims use rx_line's overlay scratch: one
; marker per bank plus two range bounds; no overlay code is overwritten.
PUBLIC dmc_extended_init, dmc_claim_range, _dmc_wire_init
EXTERN _overlay_slot

dmc_extended_init:
    xor a
    ld (_dmc_extended),a
    ld a,(_dmc_bank_ok)
    or a
    ret z
    ld b,MM_DMC_PORT_DAT
    ld c,MM_DMC_PORT_WIRE+5
    call dmc_claim_range
    ret c
    inc a
    ld (_dmc_extended),a
    ret

; Cold 48K 128 KiB divMMC only, called when _dmc_extended == 0.
; Claims banks 5..10 (NMI-degradable) for wire frames (5..9) and SPCTLK11 (10).
_dmc_wire_init:
    ld a,(_dmc_bank_ok)
    or a
    ret z
    ld a,(_dmc_extended)
    or a
    ret nz
    ld b,MM_DMC_PORT_WIRE_STD
    ld c,MM_DMC_PORT_OVL_A      ; exclusive end ($8B -> banks 5..10)
    call dmc_claim_range
    ret c
    ld hl,_dmc_bank_ok
    set 2,(hl)
    ret

; B = first CONMEM port, C = exclusive end (<= $A0). CF rejects; A = 0.
; Descending reversible markers prove every bank distinct from all lower
; banks before signatures/shadows are seeded, then verified, in owned RAM.
dmc_claim_range:
    di
    ld a,b
    ld (_overlay_slot+32),a
    ld a,c
    ld (_overlay_slot+33),a
    ld hl,_overlay_slot
    ld b,$80
dmc_extended_snapshot:
    ld a,b
    out ($e3),a
    ld a,(MM_DMC_SIG_ADDR)
    ld (hl),a
    inc hl
    inc b
    ld a,b
    cp c
    jr nz,dmc_extended_snapshot
    dec c
dmc_extended_candidate:
    ld a,c
    out ($e3),a
    and $1f
    ld e,a
    ld d,0
    ld hl,_overlay_slot
    add hl,de
    ld d,(hl)                  ; keep the original byte until it is restored
    ld a,d
    cpl
    ld e,a
    ld (MM_DMC_SIG_ADDR),a
    ld a,(MM_DMC_SIG_ADDR)
    cp e
    jr nz,dmc_extended_reject
    ld hl,_overlay_slot
    ld b,$80
dmc_extended_lower:
    ld a,b
    out ($e3),a
    ld a,(MM_DMC_SIG_ADDR)
    cp (hl)
    jr nz,dmc_extended_reject
    inc hl
    inc b
    ld a,b
    cp c
    jr nz,dmc_extended_lower
    ld a,c
    out ($e3),a
    ld a,d
    ld (MM_DMC_SIG_ADDR),a
    dec c
    ld a,(_overlay_slot+32)
    cp c
    jr c,dmc_extended_candidate
    jr z,dmc_extended_candidate
    ld b,a
dmc_extended_seed:
    ld a,b
    out ($e3),a
    and $3f
    ld (MM_DMC_NMI_BANK),a
    ld hl,MM_DMC_SIG0
    ld (MM_DMC_SIG_ADDR),hl
    ld hl,MM_DMC_SIG1
    ld (MM_DMC_SIG_ADDR+2),hl
    inc b
    ld a,(_overlay_slot+33)
    cp b
    jr nz,dmc_extended_seed
    ld a,(_overlay_slot+32)
    ld b,a
dmc_extended_verify:
    ld a,b
    out ($e3),a
    and $3f
    ld hl,MM_DMC_NMI_BANK
    cp (hl)
    jr nz,dmc_claim_failed
    ld hl,(MM_DMC_SIG_ADDR)
    ld de,MM_DMC_SIG0
    or a
    sbc hl,de
    jr nz,dmc_claim_failed
    ld hl,(MM_DMC_SIG_ADDR+2)
    ld de,MM_DMC_SIG1
    or a
    sbc hl,de
    jr nz,dmc_claim_failed
    inc b
    ld a,(_overlay_slot+33)
    cp b
    jr nz,dmc_extended_verify
    xor a
    jr dmc_extended_exit

dmc_extended_reject:
    ld a,c
    out ($e3),a
    ld a,d
    ld (MM_DMC_SIG_ADDR),a
dmc_claim_failed:
    scf
dmc_extended_exit:
    ld a,0                     ; preserve the claim's carry result
    out ($e3),a
    ret
