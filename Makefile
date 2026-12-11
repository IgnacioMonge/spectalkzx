\
# ============================================================
# SpecTalkZX Makefile (w64devkit-friendly, ASCII-safe)
# Default pipeline: CHECK -> CLEAN -> BUILD -> INFO
# - Spinner (works with /bin/sh)
# - Preflight dependency checks
# - `make` runs clean automatically
# ============================================================

.DEFAULT_GOAL := all

# ------------------------------------------------------------
# Toolchain / target
# ------------------------------------------------------------
CC      = zcc
TARGET  = +zx
PYTHON  ?= python3

# ------------------------------------------------------------
# Project
# ------------------------------------------------------------
OUTPUT  = SpecTalkZX
TAP     = $(BUILD_DIR)/$(OUTPUT).tap
MAP     = $(OUTPUT).map
BUILD_DIR = build
LOG     = $(BUILD_DIR)/build.log
BPE_STAMP = $(BUILD_DIR)/.bpe.stamp
BPE_PLATFORM = $(BUILD_DIR)/.bpe-platform
TOOLCHAIN_VERSION = $(BUILD_DIR)/toolchain.version
EVIDENCE_DIR = $(BUILD_DIR)/evidence
SPXN_BOOTSTRAP_SIZE = 256
NEX     = $(BUILD_DIR)/SPECTALK.NEX
NEXT_RAW_CODE = $(OUTPUT)__.bin
NEXT_RESIDENT = $(BUILD_DIR)/next-resident.img

# ------------------------------------------------------------
# Sources
# ------------------------------------------------------------
C_SOURCES    = src/main_build.c

PLATFORM ?= classic
ifneq ($(shell cat "$(BPE_PLATFORM)" 2>/dev/null),$(PLATFORM))
.PHONY: bpe-platform-change
$(BPE_STAMP): bpe-platform-change
endif
SPXN_DIR ?=
SKIP_CHECK ?= 0

ifeq ($(PLATFORM),next)
TARGET = +zxn
ASM_SOURCES = asm/inbox_ram.asm asm/next_uart.asm asm/next_clock.asm asm/next_data.asm asm/spectalk_asm.asm asm/next_overlay_loader.asm
TARGET_FLAGS = -DSPECTALK_NEXT -Ca-DSPECTALK_NEXT
TARGET_ASM_FLAGS = -DSPECTALK_NEXT
OVERLAY_LOAD_ADDR = 2000
OVERLAY_CAP = 8190
UART_DESC = ZX Spectrum Next internal ESP UART (115200 baud)
RESIDENT_TARGET = $(NEXT_RESIDENT)
else ifeq ($(PLATFORM),spectranext)
ifeq ($(strip $(SPXN_DIR)),)
$(error SPXN_DIR must point to the Spectranext driver directory)
endif
override SPXN_DIR := $(subst \,/,$(SPXN_DIR))
override SPXN_DIR := $(abspath $(SPXN_DIR))
C_SOURCES += $(SPXN_DIR)/spxresolve.c
ASM_SOURCES  = asm/inbox_ram.asm asm/spectalk_asm.asm asm/overlay_loader.asm \
               $(SPXN_DIR)/spxn_rom.asm \
               asm/spxn_xfs_resident.asm
# Driver XFS bindings, shared by the resident adapter and SPCTLK4's writer.
SPXN_XFS_DEFS = SPXN_XFS_KEEP_HANDLES \
                SPXN_XFS_STATE_BASE=0x5B80 \
                SPXN_XFS_DIR_SCRATCH=0x5CB6 \
                SPXN_XFS_SCRATCH_PRESERVE_BASE=0x5CB6 \
                SPXN_XFS_SCRATCH_PRESERVE_SIZE=128 \
                SPXN_XFS_SCRATCH_PRESERVE_BACKUP=0x5B00
TARGET_FLAGS = -DSPECTALK_SPECTRANEXT -Ca-DSPECTALK_SPECTRANEXT \
               -DSPXN_ROM_HELD -Ca-DSPXN_ROM_HELD \
               $(addprefix -Ca-D,$(SPXN_XFS_DEFS)) \
               -I$(SPXN_DIR) -Ca-I$(SPXN_DIR)
TARGET_ASM_FLAGS = -DSPECTALK_SPECTRANEXT -DSPXN_ROM_HELD
OVERLAY_LOAD_ADDR = 2000
OVERLAY_CAP = 4096
UART_DESC = Spectranext ROM sockets (no UART/ESP-AT)
RESIDENT_TARGET = $(TAP)
else ifeq ($(PLATFORM),classic128)
ASM_SOURCES  = asm/divmmc_uart.asm asm/classic_rtc.asm asm/spectalk_asm.asm asm/overlay_loader.asm
TARGET_FLAGS = -DSPECTALK_CLASSIC128 -Ca-DSPECTALK_CLASSIC128 -Ca-I$(BUILD_DIR)
TARGET_ASM_FLAGS = -DSPECTALK_CLASSIC128
OVERLAY_LOAD_ADDR =
OVERLAY_CAP = 2048
UART_DESC = divMMC/divTiesus (115200 baud, 128K)
RESIDENT_TARGET = $(TAP)
else
ASM_SOURCES  = asm/divmmc_uart.asm asm/classic_rtc.asm asm/divmmc_ram.asm asm/spectalk_asm.asm asm/overlay_loader.asm
TARGET_FLAGS = -DSPECTALK_CLASSIC48 -Ca-DSPECTALK_CLASSIC48 -Ca-I$(BUILD_DIR)
TARGET_ASM_FLAGS = -DSPECTALK_CLASSIC48
OVERLAY_LOAD_ADDR =
OVERLAY_CAP = 2048
UART_DESC = divMMC/divTiesus (115200 baud, 48K)
RESIDENT_TARGET = $(TAP)
endif

# ------------------------------------------------------------
# Build options
# ------------------------------------------------------------
ASM_MODULE_SOURCES = asm/spectalk_asm/00_preamble.asm \
                     asm/spectalk_asm/10_core_helpers.asm \
                     asm/spectalk_asm/20_rx_ring_uart.asm \
                     asm/spectalk_asm/30_rendering.asm \
                     asm/spectalk_asm/40_text_numeric_screen.asm \
                     asm/spectalk_asm/45_split_view.asm \
                     asm/spectalk_asm/50_main_output.asm \
                     asm/spectalk_asm/60_protocol_storage.asm \
                     asm/spectalk_asm/70_input_lookup.asm \
                     asm/spectalk_asm/80_ui_runtime.asm
ASM_DEP_SOURCES = $(ASM_SOURCES) $(ASM_MODULE_SOURCES) asm/spectalk_asm/main_hline.asm
ifneq ($(filter classic classic48 classic128,$(PLATFORM)),)
ASM_DEP_SOURCES += vendor/uartzx/divmmc_fast.inc vendor/uartzx/divmmc_try_write_fast.inc
ifneq ($(filter classic classic48,$(PLATFORM)),)
ASM_DEP_SOURCES += asm/spectalk_asm/dmc_partial_read.inc
endif
else ifeq ($(PLATFORM),next)
ASM_DEP_SOURCES += vendor/uartzx/next_core_try.inc vendor/uartzx/next_try_write.inc vendor/uartzx/next_flow.inc
else ifeq ($(PLATFORM),spectranext)
ASM_DEP_SOURCES += $(SPXN_DIR)/spxn.h $(SPXN_DIR)/spxn_rom.h \
                   $(wildcard $(SPXN_DIR)/lib/spxn_rom/*.asm $(SPXN_DIR)/lib/spxn_rom/*.inc \
                              $(SPXN_DIR)/lib/xfs_compat/*.asm $(SPXN_DIR)/lib/xfs_compat/*.inc)
endif
BPE_INPUTS = src/inbox_capture.c src/inbox_storage.c src/inbox.c include/inbox.h src/spectalk.c src/config_load.c src/font_load.c src/config_apply.c src/irc_handlers.c src/user_cmds.c src/net_classic.c src/clock_classic.c \
             src/net_spectranext.c src/clock_spectranext.c \
             include/spectalk.h include/spectalk_contract.h include/spectalk_net.h include/spectalk_clock.h \
             src/SPECTALK.DAT src/SPECTALK_HELP.txt src/font_alt.bin overlay/overlay_api.h overlay/config_keys.h overlay/xfs_write_ovl.asm overlay/xfs_unlink_ovl.asm overlay/esx_write_ovl.asm overlay/storage_stream_ovl.asm \
             overlay/overlay_entry2.asm overlay/earth_about_render.asm overlay/earth_delta_codec.inc \
             tools/bpe_build.py tools/bpe_compress.py tools/cmd_table.py tools/msg_catalog.py tools/wire_earth.py tools/mockup_wireframe.py tools/about_earth_polish.py \
             overlay/overlay_entry11.asm overlay/wire_about_render.asm overlay/wire_about_core.asm \
             release/about_earth/earth_frame0.compact.bin \
             release/about_earth/earth_frame_deltas.bin \
             release/about_earth/earth_attr0.compact4.bin \
             release/about_earth/earth_attr_deltas.compact4.bin \
             release/about_earth/earth_logo.bin \
             tools/gen_whatsnew.py release/logo.png release/changes.txt release/version.txt
ifneq ($(filter classic classic48 classic128,$(PLATFORM)),)
BPE_INPUTS += include/memory_map.inc
ifneq ($(filter classic classic48,$(PLATFORM)),)
BPE_INPUTS += tools/dmc_dat_layout.py
endif
endif
ZORG        = 24000
STACK_SIZE  = 512
# Value of one include/memory_map.inc constant, read when a recipe expands it.
mm = $(shell sed -n 's/^defc $(1) *= *\$$\([0-9A-Fa-f]*\).*/0x\1/p' include/memory_map.inc)
BSS_RING_GUARD ?= 96
BSS_RING_WARN  ?= 128

MAX_ALLOCS_PER_NODE ?= 200000
RTC_DIAG ?= 0
RTC_DIAG_HOST ?= 127.0.0.1
ifeq ($(RTC_DIAG),1)
ifneq ($(PLATFORM),next)
$(error RTC_DIAG=1 requires PLATFORM=next)
endif
TARGET_FLAGS += -DSPECTALK_RTC_DIAG -Ca-DSPECTALK_RTC_DIAG
TARGET_ASM_FLAGS += -DSPECTALK_RTC_DIAG
endif
MAX_ALLOC_CFLAGS = --max-allocs-per-node$(MAX_ALLOCS_PER_NODE)
EXTRA_CFLAGS ?=
BUILD_PROFILE ?= NORMAL
EVIDENCE ?= 0
ifeq ($(EVIDENCE),1)
ZCC_EVIDENCE_FLAGS = -s --list --lstcwd
Z80ASM_EVIDENCE_FLAGS = -s -l -m
else
ZCC_EVIDENCE_FLAGS =
Z80ASM_EVIDENCE_FLAGS =
endif
ZCC_EVIDENCE_FLAGS += $(TARGET_FLAGS)
Z80ASM_EVIDENCE_FLAGS += $(TARGET_ASM_FLAGS)
CFLAGS = -vn -SO3 -startup=31 -compiler=sdcc -clib=sdcc_iy \
         -zorg=$(ZORG) --opt-code-size --fomit-frame-pointer \
         -Cc--Werror \
         -custom-copt-rules=src/spectalk_copt.rul \
         -pragma-define:CLIB_MALLOC_HEAP_SIZE=0 \
         -pragma-define:CLIB_STDIO_HEAP_SIZE=0 \
         -pragma-define:CRT_STACK_SIZE=$(STACK_SIZE) \
         -pragma-define:CRT_ENABLE_STDIO=0 \
         -Wl,--gc-sections -Wall $(ZCC_EVIDENCE_FLAGS)
# ------------------------------------------------------------
# Helpers
# ------------------------------------------------------------
SIZE_TAP  = wc -c < "$(TAP)"
BUILD_CMD = $(CC) $(TARGET) $(CFLAGS) $(EXTRA_CFLAGS) $(MAX_ALLOC_CFLAGS) $(C_SOURCES) $(ASM_SOURCES) -m -o $(OUTPUT) -create-app
NEXT_BUILD_CMD = $(CC) $(TARGET) -subtype=bin $(CFLAGS) $(EXTRA_CFLAGS) $(MAX_ALLOC_CFLAGS) $(C_SOURCES) $(ASM_SOURCES) -m -o $(OUTPUT) -create-app

# ------------------------------------------------------------
# ANSI colors (disable with NO_COLOR=1)
# IMPORTANT: keep escapes as *literal* backslashes to avoid embedding ESC/CR chars in Makefile.
# ------------------------------------------------------------
ifeq ($(NO_COLOR),1)
C_RESET :=
C_BOLD  :=
C_DIM   :=
C_RED   :=
C_GRN   :=
C_YEL   :=
C_BLU   :=
C_CYNB  :=
else
C_RESET := \\033[0m
C_BOLD  := \\033[1m
C_DIM   := \\033[2m
C_RED   := \\033[31m
C_GRN   := \\033[32m
C_YEL   := \\033[33m
C_BLU   := \\033[34m
C_CYNB  := \\033[96m
endif

# ------------------------------------------------------------
# Pretty printing
# ------------------------------------------------------------
define HR
	@printf "$(C_DIM)============================================================$(C_RESET)\n"
endef

define STEP
	@printf "$(C_BOLD)$(C_BLU)[%s]$(C_RESET) %s\n" "$(1)" "$(2)"
endef

define OK
	@printf "$(C_GRN)[OK]$(C_RESET) %s\n" "$(1)"
endef

define WARN
	@printf "$(C_YEL)[WARN]$(C_RESET) %s\n" "$(1)"
endef

define ERR
	@printf "$(C_RED)[ERR]$(C_RESET) %s\n" "$(1)"
endef


# ------------------------------------------------------------
# Phony targets
# ------------------------------------------------------------
.PHONY: all check clean bpe build restore_bpe trim overlay overlay_build _overlay_build info help evidence gather_evidence release RELEASE toolchain_guard next next-all next-check nex-build next-info spectranext test-spectranext-network test-spectranext-storage test-spectranext-configuration test-spectranext-clock

# ------------------------------------------------------------
# Default pipeline
# ------------------------------------------------------------
ifeq ($(PLATFORM),next)
# The TAP pipeline below has no NEX step: PLATFORM=next (also through `make evidence`)
# must take the native pipeline, or it would report success without a NEX.
all: next-all
else
all:
	@status=0; \
	if [ "$(SKIP_CHECK)" != "1" ]; then $(MAKE) --no-print-directory check || status=$$?; fi; \
	if [ "$$status" -eq 0 ]; then $(MAKE) --no-print-directory clean || status=$$?; fi; \
	if [ "$$status" -eq 0 ]; then $(MAKE) --no-print-directory $(BPE_STAMP) || status=$$?; fi; \
	if [ "$$status" -eq 0 ]; then $(MAKE) --no-print-directory $(TAP) || status=$$?; fi; \
	if [ "$$status" -eq 0 ]; then $(MAKE) --no-print-directory trim overlay info || status=$$?; fi; \
	$(MAKE) --no-print-directory restore_bpe || exit $$?; \
	exit $$status
endif

help:
	$(call HR)
	@printf "Targets:\n"
	@printf "  make            - CHECK -> CLEAN -> BUILD -> INFO\n"
	@printf "  make release    - Release build (max optimization)\n"
	@printf "  make check      - Preflight dependency checks\n"
	@printf "  make clean      - Remove build artifacts\n"
	@printf "  make build      - Run BPE prep + build $(TAP) + restore sources\n"
	@printf "  make classic48  - Classic 48K divMMC build (same as plain make)\n"
	@printf "  make classic128 - Classic 128K build (128K paging, no divMMC RAM)\n"
	@printf "  make next       - Build only the native Spectrum Next NEX\n"
	@printf "  make info       - Report an existing build (read-only)\n"
	@printf "  make evidence   - Full build plus compiler/assembler evidence\n"
	@printf "\nOptions:\n"
	@printf "  NO_COLOR=1      - Disable ANSI colors\n"
	$(call HR)

# ------------------------------------------------------------
# CHECK phase
# ------------------------------------------------------------
check: toolchain_guard
	$(call HR)
	@printf "$(C_BOLD)$(C_CYNB)SpecTalkZX - Build Pipeline$(C_RESET)\n"
	$(call HR)
	$(call STEP,0/4,Checking toolchain and sources)
	@mkdir -p $(BUILD_DIR)
	@sh -c '\
		fail=0; \
		for t in zcc z80asm z88dk-appmake z88dk-copt $(if $(filter next,$(PLATFORM)),z88dk-zx0) wc sh grep sed head tail cat dd; do \
			command -v "$$t" >/dev/null 2>&1 || { echo "[ERR] Missing tool: $$t"; fail=1; }; \
		done; \
		$(PYTHON) tools/check_build_python.py || { echo "[ERR] Unusable Python build environment: $(PYTHON)"; fail=1; }; \
		for f in $(C_SOURCES) $(ASM_DEP_SOURCES) $(BPE_INPUTS) overlay/spxn_page_loader.asm tools/gen_whatsnew.py release/logo.png release/next_banner/banner_512x16.png release/changes.txt release/version.txt; do \
			[ -f "$$f" ] || { echo "[ERR] Missing file: $$f"; fail=1; }; \
		done; \
		[ "$$fail" = "0" ] || exit 2; \
	'
	@$(PYTHON) tools/test_build_tools.py
	@$(PYTHON) tools/test_bpe_transaction.py
	@$(PYTHON) tools/test_help_index.py
	@$(PYTHON) tools/test_bpe_notification_strings.py
	@$(PYTHON) tools/test_command_gate_layout.py
	@$(PYTHON) tools/test_config_keys.py
	@$(PYTHON) tools/test_network_seam.py
	@$(PYTHON) tools/test_spectranext_release_blockers.py
	@$(PYTHON) tools/test_spectranext_audit_followups.py
	@$(PYTHON) tools/test_clock_seam.py
	@$(PYTHON) tools/test_earth_packet_bounds.py
	@$(PYTHON) tools/test_wire_cache_plan.py
	@$(PYTHON) tools/test_memory_map.py
	@$(PYTHON) tools/test_next_banner.py
	@$(PYTHON) tools/test_next_indicator.py
	@$(PYTHON) tools/test_udp_tx_timeout.py
	@$(PYTHON) tools/test_transport_integrity.py
	@$(PYTHON) tools/test_overlay_validation.py
	@$(PYTHON) tools/test_trim_about_overlay.py
	@$(PYTHON) tools/test_ui_protocol_validation.py
	@$(PYTHON) tools/test_rtc_validation.py
	@$(PYTHON) tools/test_copt_label_safety.py
	@$(PYTHON) tools/test_scroll_contract.py
	@$(PYTHON) tools/check_memory_layout.py --self-test
	@$(PYTHON) tools/test_esxdos_cache_contract.py
	@$(PYTHON) tools/test_registration_error.py
	@$(PYTHON) tools/test_copt_contract.py
	$(call OK,Dependencies OK)
	$(call HR)

toolchain_guard:
	@mkdir -p "$(BUILD_DIR)"
	@version="$$($(CC) --version 2>&1 | sed -n 's/^zcc - Frontend for the z88dk Cross-C Compiler - //p' | head -1)"; \
	if [ -z "$$version" ]; then \
		echo "[ERR] Unable to identify compiler selected by CC=$(CC)"; \
		exit 2; \
	fi; \
	{ echo "CC=$(CC)"; echo "TARGET=$(TARGET)"; echo "zcc=$$version"; } >"$(TOOLCHAIN_VERSION)"; \
	echo "[OK] Compiler recorded in $(TOOLCHAIN_VERSION)"

# ------------------------------------------------------------
# CLEAN phase
# ------------------------------------------------------------
clean:
	@$(MAKE) --no-print-directory restore_bpe
	$(call STEP,1/4,Cleaning)
	@echo "Cleaning build artifacts..."
	@rm -f "$(OUTPUT)" "$(OUTPUT).tap" "$(TAP)" "$(MAP)" "$(LOG)" "$(NEX)" "$(NEXT_RESIDENT)" "$(BUILD_DIR)/SPECTALK.DAT" "$(BUILD_DIR)"/*.OVL *.o *.bin *.sym overlay/*.o 2>/dev/null || true
	@rm -f src/*.lis src/*.sym asm/*.lis asm/*.sym overlay/*.lis overlay/*.sym *.lis *.sym "$(BUILD_DIR)"/*.lis "$(BUILD_DIR)"/*.sym 2>/dev/null || true
	@rm -rf "$(EVIDENCE_DIR)" "$(BUILD_DIR)/bpe_src" "$(BUILD_DIR)/bpe_final" "$(BUILD_DIR)/bpe_dict.bin" "$(BUILD_DIR)"/bpe_originals.tmp-* "$(BPE_STAMP)" "$(BPE_STAMP).tmp" 2>/dev/null || true
	$(call OK,Clean complete.)
	$(call HR)

# ------------------------------------------------------------
# BPE phase - compress screen-only strings
# Reads src/*.c (originals), generates build/bpe_final/*.c (compressed)
# Also generates SPECTALK.DAT with BPE dict inserted
# ------------------------------------------------------------
bpe:
	@status=0; \
	$(MAKE) --no-print-directory $(BPE_STAMP) || status=$$?; \
	$(MAKE) --no-print-directory restore_bpe || exit $$?; \
	exit $$status

classic48:
	@$(MAKE) --no-print-directory PLATFORM=classic48 all

classic128:
	@$(MAKE) --no-print-directory PLATFORM=classic128 all

spectranext:
	@$(PYTHON) tools/test_spectranext_driver_contract.py "$(SPXN_DIR)"
	@$(MAKE) --no-print-directory PLATFORM=spectranext SPXN_DIR="$(SPXN_DIR)" all

.PHONY: spectranext-direct
spectranext-direct: spectranext
	@$(PYTHON) tools/build_spectranext_direct.py "$(SPXN_DIR)"
	@$(PYTHON) tools/test_spectranext_direct.py

next:
	@$(MAKE) --no-print-directory PLATFORM=next next-all

next-all:
	@status=0; \
	$(MAKE) --no-print-directory clean || status=$$?; \
	if [ "$$status" -eq 0 ] && [ "$(SKIP_CHECK)" != "1" ]; then $(MAKE) --no-print-directory next-check || status=$$?; fi; \
	if [ "$$status" -eq 0 ]; then $(MAKE) --no-print-directory next-info || status=$$?; fi; \
	$(MAKE) --no-print-directory restore_bpe || exit $$?; \
	exit $$status

next-check: check
	@$(PYTHON) -m py_compile tools/gen_next_nex.py tools/test_next_nex_image.py tools/test_next_runtime_contract.py
	@$(PYTHON) tools/test_next_runtime_contract.py
	@$(PYTHON) tools/test_next_earth.py
	$(call OK,Native Next prerequisites OK)

test-spectranext-network:
	@$(PYTHON) tools/test_spectranext_port.py network

test-spectranext-storage:
	@$(PYTHON) tools/test_spectranext_port.py storage

test-spectranext-configuration:
	@$(PYTHON) tools/test_spectranext_port.py configuration

test-spectranext-clock:
	@$(PYTHON) tools/test_spectranext_port.py clock

$(BPE_STAMP): $(BPE_INPUTS)
	$(call STEP,2/4,BPE compression)
	@rm -f "$(BPE_STAMP)" "$(BPE_STAMP).tmp"
	@$(PYTHON) tools/bpe_build.py --platform $(PLATFORM)
	@printf "ok\n" > "$(BPE_STAMP).tmp"
	@mv -f "$(BPE_STAMP).tmp" "$(BPE_STAMP)"
	$(call OK,BPE complete.)
	$(call HR)

# ------------------------------------------------------------
# BUILD phase (only place where zcc is invoked)
# ------------------------------------------------------------
build:
	@status=0; \
	$(MAKE) --no-print-directory toolchain_guard || status=$$?; \
	if [ "$$status" -eq 0 ]; then $(MAKE) --no-print-directory $(BPE_STAMP) || status=$$?; fi; \
	if [ "$$status" -eq 0 ]; then $(MAKE) --no-print-directory $(TAP) || status=$$?; fi; \
	$(MAKE) --no-print-directory restore_bpe || exit $$?; \
	exit $$status

restore_bpe:
	@$(PYTHON) tools/bpe_build.py --restore
	@rm -f "$(BPE_STAMP)" "$(BPE_STAMP).tmp"

$(TAP): $(C_SOURCES) $(ASM_DEP_SOURCES) $(BPE_STAMP) src/spectalk_copt.rul
	$(call STEP,3/4,Build)
	@echo "Compiling SpecTalkZX..."
	@echo "UART mode: $(UART_DESC)"
	@if [ "$(BUILD_PROFILE)" != "NORMAL" ]; then printf "$(C_BOLD)$(C_YEL)Build profile: $(BUILD_PROFILE)$(C_RESET)\n"; fi
	@echo "Log: $(LOG)"
	@rm -f "$(OUTPUT).tap" "$(TAP)"
	@build_rc=0; $(BUILD_CMD) >"$(LOG)" 2>&1 || build_rc=$$?; \
	cat "$(LOG)"; \
	if [ "$$build_rc" -ne 0 ]; then \
		printf "$(C_RED)[FAILED]$(C_RESET) Compilation errors (see $(LOG)):\n"; \
		tail -20 "$(LOG)"; \
		rm -f "$(OUTPUT).tap" "$(TAP)"; \
		exit "$$build_rc"; \
	fi
	@mv "$(OUTPUT).tap" "$(TAP)"
	$(call OK,Build complete.)
	$(call HR)

$(NEXT_RAW_CODE): $(C_SOURCES) $(ASM_DEP_SOURCES) $(BPE_STAMP) src/spectalk_copt.rul
	$(call STEP,3/4,Native Next resident)
	@rm -f "$(OUTPUT)" "$(NEXT_RAW_CODE)" "$(OUTPUT)_CODE.bin" "$(MAP)"
	@build_rc=0; $(NEXT_BUILD_CMD) >"$(LOG)" 2>&1 || build_rc=$$?; \
	cat "$(LOG)"; \
	if [ "$$build_rc" -ne 0 ]; then tail -20 "$(LOG)"; exit "$$build_rc"; fi
	@test -f "$(NEXT_RAW_CODE)" || { echo "[ERR] Missing $(NEXT_RAW_CODE)"; exit 1; }

$(NEXT_RESIDENT): $(NEXT_RAW_CODE)
	@bss=$$(grep "__data_compiler_tail" $(MAP) | grep -o "\$$[0-9A-Fa-f]*" | head -1 | tr -d "\$$"); \
	test -n "$$bss" || { echo "[ERR] __data_compiler_tail missing"; exit 1; }; \
	trim=$$($(PYTHON) -c "print(0x$$bss - $(ZORG))"); \
	head -c $$trim "$(NEXT_RAW_CODE)" >"$(NEXT_RESIDENT)"; \
	printf "$(C_GRN)[OK]$(C_RESET) Next resident: %d bytes\n" "$$trim"
	@$(PYTHON) tools/check_memory_layout.py "$(MAP)" --platform next --bss-guard "$(BSS_RING_GUARD)" --bss-warn "$(BSS_RING_WARN)"

# ------------------------------------------------------------
# TRIM phase - strip BSS zeros from TAP (saves ~4KB)
# BSS is zeroed at startup by code_crt_init in spectalk_asm.asm
# ------------------------------------------------------------
trim: $(TAP) $(MAP)
	@sh -ec ' \
	  bss=$$(grep "__data_compiler_tail" $(MAP) | grep -o "\$$[0-9A-Fa-f]*" | head -1 | tr -d "\$$"); \
	  if [ -z "$$bss" ]; then \
	    printf "$(C_YEL)[WARN]$(C_RESET) BSS trim skipped (symbol not found in map)\n"; \
	    exit 0; \
	  fi; \
	  trim=$$($(PYTHON) -c "print(0x$$bss - $(ZORG))"); \
	  bin="$(OUTPUT)_CODE.bin"; \
	  if [ ! -s "$$bin" ]; then bin="$(OUTPUT)"; fi; \
	  if [ ! -s "$$bin" ]; then \
	    printf "$(C_YEL)[WARN]$(C_RESET) BSS trim skipped (binary not found)\n"; \
	    exit 0; \
	  fi; \
	  full=$$(wc -c < "$$bin"); \
	  saved=$$((full - trim)); \
	  trap "rm -f \"$(BUILD_DIR)/trimmed.bin\" \"$(TAP).trimmed.tap\"" 0; \
	  trap "exit 1" 1 2 15; \
	  rm -f "$(TAP).trimmed.tap"; \
	  head -c $$trim "$$bin" > "$(BUILD_DIR)/trimmed.bin"; \
	  z88dk-appmake +zx -b "$(BUILD_DIR)/trimmed.bin" --org $(ZORG) --blockname SpecTalkZX --usraddr $(ZORG) -o "$(TAP).trimmed.tap" || { status=$$?; echo "[ERR] TAP packaging failed; $(TAP) preserved" >&2; exit $$status; }; \
	  test -s "$(TAP).trimmed.tap" || { echo "[ERR] TAP packaging produced no data; $(TAP) preserved" >&2; exit 1; }; \
	  mv -f "$(TAP).trimmed.tap" "$(TAP)"; \
	  printf "$(C_GRN)[OK]$(C_RESET) BSS trimmed: %d -> %d bytes (-%d bytes of zeros)\n" "$$full" "$$trim" "$$saved"; \
	'
	@$(PYTHON) tools/check_memory_layout.py "$(MAP)" --platform "$(PLATFORM)" --bss-guard "$(BSS_RING_GUARD)" --bss-warn "$(BSS_RING_WARN)"

# ------------------------------------------------------------
# OVERLAY phase - compile help_overlay.c against resident symbols
# Pipeline: .map -> overlay_defs.asm -> compile C -> link OVL
# ------------------------------------------------------------
OVL_SRC   = overlay/spectalk_ovl.c
OVL_ENTRY = overlay/overlay_entry.asm
OVL_API   = overlay/overlay_api.h
OVL_OUT   = $(BUILD_DIR)/SPCTLK1.OVL
OVL_DEFS  = $(BUILD_DIR)/overlay_defs.asm

overlay:
	@status=0; \
	$(MAKE) --no-print-directory $(BPE_STAMP) || status=$$?; \
	if [ "$$status" -eq 0 ]; then $(MAKE) --no-print-directory _overlay_build || status=$$?; fi; \
	$(MAKE) --no-print-directory restore_bpe || exit $$?; \
	exit $$status

overlay_build: overlay

$(BUILD_DIR)/help_index.h: $(BPE_STAMP)
	@test -s "$@" || $(PYTHON) tools/bpe_build.py --platform $(PLATFORM)

_overlay_build: $(RESIDENT_TARGET) $(BUILD_DIR)/help_index.h
	$(call STEP,OVL,Building overlay)
ifeq ($(RTC_DIAG),1)
	@$(PYTHON) -c 'import ipaddress, pathlib, sys; host=str(ipaddress.IPv4Address(sys.argv[1])); pathlib.Path("build/rtc_diag_host.h").write_text(chr(35)+"define RTC_DIAG_HOST "+chr(34)+host+chr(34)+chr(10))' '$(RTC_DIAG_HOST)'
endif
	@rm -f $(BUILD_DIR)/SPECTALK.OVL $(BUILD_DIR)/SPECTALK.FIXED.OVL $(BUILD_DIR)/SPCTLK[1-8].OVL
	@OVL_ZCC='zcc +z80 -clib=sdcc_iy --no-crt -SO3 --opt-code-size --fomit-frame-pointer -custom-copt-rules=src/spectalk_copt.rul $(MAX_ALLOC_CFLAGS) $(ZCC_EVIDENCE_FLAGS) -Ioverlay'; \
	OVL_ASM='z80asm $(Z80ASM_EVIDENCE_FLAGS)'; \
	SLOT="$(OVERLAY_LOAD_ADDR)"; \
	if [ -z "$$SLOT" ]; then SLOT=$$(grep '_ring_buffer ' $(MAP) | sed -n 's/.*= \$$\([0-9A-Fa-f]*\).*/\1/p' | head -1); fi; \
	if [ -z "$$SLOT" ]; then \
		printf "$(C_RED)[ERR]$(C_RESET) _overlay_slot not found in $(MAP)\n"; \
		exit 1; \
	fi; \
	echo "  overlay_slot = 0x$$SLOT"; \
	$(PYTHON) tools/gen_overlay_defs.py $(MAP) > $(OVL_DEFS) || exit 1; \
	echo "  overlay_defs.asm generated"; \
	$(PYTHON) tools/cmd_table.py --patch $(MAP) $(BUILD_DIR)/SPECTALK.DAT $(BUILD_DIR)/cmd_table.tsv || exit 1; \
	$$OVL_ASM $(OVL_DEFS) 2>&1 || exit 1; \
	if [ "$(PLATFORM)" = "spectranext" ]; then \
		$$OVL_ASM -I$(BUILD_DIR) overlay/spxn_page_loader.asm 2>&1 || exit 1; \
		$$OVL_ASM -b -r0xF540 -o=$(BUILD_DIR)/SPXLOAD.OVL \
			overlay/spxn_page_loader.o $(BUILD_DIR)/overlay_defs.o 2>&1 || exit 1; \
		spxload_size=$$(wc -c < $(BUILD_DIR)/SPXLOAD.OVL); \
		if [ "$$spxload_size" -gt $(SPXN_BOOTSTRAP_SIZE) ]; then \
			printf "$(C_RED)[ERR]$(C_RESET) SPXLOAD.OVL too large: $$spxload_size bytes (max $(SPXN_BOOTSTRAP_SIZE))\n"; \
			exit 1; \
		fi; \
		printf "$(C_GRN)[OK]$(C_RESET) SPXLOAD.OVL: $$spxload_size bytes (max $(SPXN_BOOTSTRAP_SIZE))\n"; \
	fi; \
	if [ "$(PLATFORM)" = "next" ]; then \
		$(PYTHON) tools/next_banner.py --palette-h $(BUILD_DIR)/next_banner_palette.h \
			--copper-inc $(BUILD_DIR)/next_copper.inc \
			--glass-inc $(BUILD_DIR)/next_copper_glass.inc || exit 1; \
		$(PYTHON) tools/next_indicator.py --header $(BUILD_DIR)/next_indicator.h || exit 1; \
		echo "  next_banner_palette.h, next_copper.inc, next_indicator.h generated"; \
	else \
		$(PYTHON) tools/next_banner.py --ula-header $(BUILD_DIR)/ula_banner.h || exit 1; \
	fi; \
	$$OVL_ZCC -c $(OVL_SRC) -o $(BUILD_DIR)/spectalk_ovl.o 2>&1 || exit 1; \
	echo "  spectalk_ovl.c compiled"; \
	$$OVL_ZCC -c overlay/theme_msg.c -o $(BUILD_DIR)/theme_msg.o 2>&1 || exit 1; \
	$$OVL_ASM -I$(BUILD_DIR) overlay/theme_recolour.asm 2>&1 || exit 1; \
	$$OVL_ASM -I$(BUILD_DIR) $(OVL_ENTRY) 2>&1 || exit 1; \
	$$OVL_ASM -b -r0x$$SLOT -o=$(OVL_OUT) \
		overlay/overlay_entry.o \
		$(BUILD_DIR)/spectalk_ovl.o $(BUILD_DIR)/theme_msg.o overlay/theme_recolour.o \
		$(BUILD_DIR)/overlay_defs.o 2>&1 || exit 1; \
	ovl_size=$$(wc -c < $(OVL_OUT)); \
	if [ "$$ovl_size" -gt $(OVERLAY_CAP) ]; then \
		printf "$(C_RED)[ERR]$(C_RESET) Overlay too large: $$ovl_size bytes (max $(OVERLAY_CAP))\n"; \
		exit 1; \
	fi; \
	printf "$(C_GRN)[OK]$(C_RESET) SPCTLK1.OVL: $$ovl_size bytes (max $(OVERLAY_CAP))\n"; \
	echo "  Building SPCTLK2.OVL..."; \
	$$OVL_ASM -I$(BUILD_DIR) overlay/overlay_entry2.asm 2>&1 || exit 1; \
	$$OVL_ASM -I$(BUILD_DIR) -Irelease/about_earth overlay/earth_about_render.asm 2>&1 || exit 1; \
	$$OVL_ASM -b -m -r0x$$SLOT -o=$(BUILD_DIR)/SPCTLK2.OVL \
		overlay/overlay_entry2.o \
		overlay/earth_about_render.o \
		$(BUILD_DIR)/overlay_defs.o 2>&1 || exit 1; \
	ovl2_size=$$(wc -c < $(BUILD_DIR)/SPCTLK2.OVL); \
	if [ "$$ovl2_size" -gt $(OVERLAY_CAP) ]; then \
		printf "$(C_RED)[ERR]$(C_RESET) SPCTLK2.OVL too large: $$ovl2_size bytes (max $(OVERLAY_CAP))\n"; \
		exit 1; \
	fi; \
	ovl2_ram_size=$$ovl2_size; \
	if [ "$(PLATFORM)" != "next" ]; then \
		$(PYTHON) tools/trim_about_overlay.py $(BUILD_DIR)/SPCTLK2.OVL $(BUILD_DIR)/SPCTLK2.map \
			--base 0x$$SLOT --capacity $(OVERLAY_CAP) || exit 1; \
		ovl2_size=$$(wc -c < $(BUILD_DIR)/SPCTLK2.OVL); \
	fi; \
	printf "$(C_GRN)[OK]$(C_RESET) SPCTLK2.OVL: $$ovl2_size bytes (RAM $$ovl2_ram_size, max $(OVERLAY_CAP))\n"; \
	echo "  Building SPCTLK3.OVL..."; \
	$(PYTHON) tools/gen_whatsnew.py 2>&1 || exit 1; \
	$$OVL_ZCC -c overlay/spectalk_ovl3.c -o $(BUILD_DIR)/spectalk_ovl3.o 2>&1 || exit 1; \
	$$OVL_ZCC -c overlay/bookmark_store_ovl.c -o $(BUILD_DIR)/bookmark_store_ovl.o 2>&1 || exit 1; \
	if [ "$(PLATFORM)" != "spectranext" ]; then $$OVL_ASM -I$(BUILD_DIR) overlay/esx_write_ovl.asm 2>&1 || exit 1; fi; \
	$$OVL_ZCC -c overlay/settings_ovl.c -o $(BUILD_DIR)/settings_ovl.o 2>&1 || exit 1; \
	$$OVL_ASM -I$(BUILD_DIR) overlay/overlay_entry3.asm 2>&1 || exit 1; \
	$$OVL_ASM -b -r0x$$SLOT -o=$(BUILD_DIR)/SPCTLK3.OVL \
		overlay/overlay_entry3.o \
		$(BUILD_DIR)/spectalk_ovl3.o $(if $(filter spectranext,$(PLATFORM)),$(BUILD_DIR)/settings_ovl.o) \
		$(if $(filter-out spectranext,$(PLATFORM)),$(BUILD_DIR)/bookmark_store_ovl.o) \
		$(if $(filter-out spectranext,$(PLATFORM)),overlay/esx_write_ovl.o) \
		$(BUILD_DIR)/overlay_defs.o 2>&1 || exit 1; \
	ovl3_size=$$(wc -c < $(BUILD_DIR)/SPCTLK3.OVL); \
	if [ "$$ovl3_size" -gt $(OVERLAY_CAP) ]; then \
		printf "$(C_RED)[ERR]$(C_RESET) SPCTLK3.OVL too large: $$ovl3_size bytes (max $(OVERLAY_CAP))\n"; \
		exit 1; \
	fi; \
	printf "$(C_GRN)[OK]$(C_RESET) SPCTLK3.OVL: $$ovl3_size bytes (max $(OVERLAY_CAP))\n"; \
	echo "  Building SPCTLK4.OVL..."; \
	$$OVL_ZCC -c overlay/spectalk_ovl4.c -o $(BUILD_DIR)/spectalk_ovl4.o 2>&1 || exit 1; \
	$$OVL_ASM -I$(BUILD_DIR) overlay/overlay_entry4.asm 2>&1 || exit 1; \
	if [ "$(PLATFORM)" = "spectranext" ]; then \
		$$OVL_ASM -I$(BUILD_DIR) -I$(SPXN_DIR) $(addprefix -D,$(SPXN_XFS_DEFS)) overlay/xfs_write_ovl.asm 2>&1 || exit 1; \
		$$OVL_ASM -I$(BUILD_DIR) -I$(SPXN_DIR) $(addprefix -D,$(SPXN_XFS_DEFS)) overlay/xfs_unlink_ovl.asm 2>&1 || exit 1; \
	fi; \
	$$OVL_ASM -b -r0x$$SLOT -o=$(BUILD_DIR)/SPCTLK4.OVL \
		overlay/overlay_entry4.o \
		$(BUILD_DIR)/spectalk_ovl4.o \
		$(if $(filter spectranext,$(PLATFORM)),$(BUILD_DIR)/bookmark_store_ovl.o) \
		$(if $(filter spectranext,$(PLATFORM)),overlay/xfs_write_ovl.o) \
		$(if $(filter spectranext,$(PLATFORM)),overlay/xfs_unlink_ovl.o) \
		$(if $(filter-out spectranext,$(PLATFORM)),overlay/esx_write_ovl.o) \
		$(BUILD_DIR)/overlay_defs.o 2>&1 || exit 1; \
	ovl4_size=$$(wc -c < $(BUILD_DIR)/SPCTLK4.OVL); \
	if [ "$$ovl4_size" -gt $(OVERLAY_CAP) ]; then \
		printf "$(C_RED)[ERR]$(C_RESET) SPCTLK4.OVL too large: $$ovl4_size bytes (max $(OVERLAY_CAP))\n"; \
		exit 1; \
	fi; \
	printf "$(C_GRN)[OK]$(C_RESET) SPCTLK4.OVL: $$ovl4_size bytes (max $(OVERLAY_CAP))\n"; \
	echo "  Building SPCTLK5.OVL..."; \
	$$OVL_ZCC -c overlay/spectalk_ovl5.c -o $(BUILD_DIR)/spectalk_ovl5.o 2>&1 || exit 1; \
	$$OVL_ASM -I$(BUILD_DIR) overlay/overlay_entry5.asm 2>&1 || exit 1; \
	$$OVL_ASM -I$(BUILD_DIR) overlay/rtc_seed_ovl.asm 2>&1 || exit 1; \
	$$OVL_ASM -b -r0x$$SLOT -o=$(BUILD_DIR)/SPCTLK5.OVL \
		overlay/overlay_entry5.o \
		overlay/rtc_seed_ovl.o \
		$(BUILD_DIR)/spectalk_ovl5.o \
		$(BUILD_DIR)/overlay_defs.o 2>&1 || exit 1; \
	ovl5_size=$$(wc -c < $(BUILD_DIR)/SPCTLK5.OVL); \
	if [ "$$ovl5_size" -gt $(OVERLAY_CAP) ]; then \
		printf "$(C_RED)[ERR]$(C_RESET) SPCTLK5.OVL too large: $$ovl5_size bytes (max $(OVERLAY_CAP))\n"; \
		exit 1; \
	fi; \
	printf "$(C_GRN)[OK]$(C_RESET) SPCTLK5.OVL: $$ovl5_size bytes (max $(OVERLAY_CAP))\n"; \
	echo "  Building SPCTLK6.OVL..."; \
	$$OVL_ZCC -c overlay/switcher_ovl.c -o $(BUILD_DIR)/switcher_ovl.o 2>&1 || exit 1; \
	if [ "$(PLATFORM)" = "spectranext" ]; then \
		$$OVL_ZCC -c overlay/spectranext_clock_ovl.c -o $(BUILD_DIR)/spectranext_clock_ovl.o 2>&1 || exit 1; \
	fi; \
	$$OVL_ASM -I$(BUILD_DIR) overlay/overlay_entry6.asm 2>&1 || exit 1; \
	$$OVL_ASM -b -r0x$$SLOT -o=$(BUILD_DIR)/SPCTLK6.OVL \
		overlay/overlay_entry6.o \
		$(BUILD_DIR)/switcher_ovl.o \
		$(if $(filter spectranext,$(PLATFORM)),$(BUILD_DIR)/spectranext_clock_ovl.o) \
		$(BUILD_DIR)/overlay_defs.o 2>&1 || exit 1; \
	ovl6_size=$$(wc -c < $(BUILD_DIR)/SPCTLK6.OVL); \
	if [ "$$ovl6_size" -gt $(OVERLAY_CAP) ]; then \
		printf "$(C_RED)[ERR]$(C_RESET) SPCTLK6.OVL too large: $$ovl6_size bytes (max $(OVERLAY_CAP))\n"; \
		exit 1; \
	fi; \
	printf "$(C_GRN)[OK]$(C_RESET) SPCTLK6.OVL: $$ovl6_size bytes (max $(OVERLAY_CAP))\n"; \
	echo "  Building SPCTLK7.OVL..."; \
	$$OVL_ZCC -c overlay/local_cmds_ovl.c -o $(BUILD_DIR)/local_cmds_ovl.o 2>&1 || exit 1; \
	$$OVL_ASM -I$(BUILD_DIR) overlay/overlay_entry7.asm 2>&1 || exit 1; \
	$$OVL_ASM -b -m -r0x$$SLOT -o=$(BUILD_DIR)/SPCTLK7.OVL \
		overlay/overlay_entry7.o \
		$(BUILD_DIR)/local_cmds_ovl.o \
		$(BUILD_DIR)/overlay_defs.o 2>&1 || exit 1; \
	ovl7_size=$$(wc -c < $(BUILD_DIR)/SPCTLK7.OVL); \
	if [ "$$ovl7_size" -gt $(OVERLAY_CAP) ]; then \
		printf "$(C_RED)[ERR]$(C_RESET) SPCTLK7.OVL too large: $$ovl7_size bytes (max $(OVERLAY_CAP))\n"; \
		exit 1; \
	fi; \
	printf "$(C_GRN)[OK]$(C_RESET) SPCTLK7.OVL: $$ovl7_size bytes (max $(OVERLAY_CAP))\n"; \
	echo "  Building SPCTLK8.OVL..."; \
	$$OVL_ZCC -c overlay/bookmarks_ovl.c -o $(BUILD_DIR)/bookmarks_ovl.o 2>&1 || exit 1; \
	$$OVL_ASM -I$(BUILD_DIR) overlay/overlay_entry8.asm 2>&1 || exit 1; \
	if [ -n "$(filter classic classic48 classic128,$(PLATFORM))" ]; then $$OVL_ZCC -c overlay/classic_esp_ovl.c -o $(BUILD_DIR)/classic_esp_ovl.o 2>&1 || exit 1; $$OVL_ASM -I$(BUILD_DIR) overlay/classic_esp_rx.asm 2>&1 || exit 1; fi; \
	$$OVL_ASM -b -r0x$$SLOT -o=$(BUILD_DIR)/SPCTLK8.OVL \
		overlay/overlay_entry8.o \
		$(BUILD_DIR)/bookmarks_ovl.o \
		$(if $(filter classic classic48 classic128,$(PLATFORM)),$(BUILD_DIR)/classic_esp_ovl.o overlay/classic_esp_rx.o) \
		$(if $(filter spectranext,$(PLATFORM)),overlay/xfs_unlink_ovl.o) \
		$(BUILD_DIR)/overlay_defs.o 2>&1 || exit 1; \
	ovl8_size=$$(wc -c < $(BUILD_DIR)/SPCTLK8.OVL); \
	if [ "$$ovl8_size" -gt $(OVERLAY_CAP) ]; then \
		printf "$(C_RED)[ERR]$(C_RESET) SPCTLK8.OVL too large: $$ovl8_size bytes (max $(OVERLAY_CAP))\n"; \
		exit 1; \
	fi; \
	printf "$(C_GRN)[OK]$(C_RESET) SPCTLK8.OVL: $$ovl8_size bytes (max $(OVERLAY_CAP))\n"; \
	COLD_SLOT="$$SLOT"; if [ -n "$(filter classic classic48 classic128,$(PLATFORM))" ]; then COLD_SLOT=4000; fi; \
	for n in 9 10; do \
		src=config_load_ovl; addr="$$COLD_SLOT"; \
		if [ "$$n" = 10 ]; then src=inbox_ovl; addr="$$SLOT"; fi; \
		$$OVL_ZCC -c overlay/$$src.c -o $(BUILD_DIR)/$$src.o 2>&1 || exit 1; \
		$$OVL_ASM -I$(BUILD_DIR) overlay/overlay_entry$$n.asm 2>&1 || exit 1; \
		split=; if [ "$(PLATFORM)" = "spectranext" ] && [ "$$n" = 10 ]; then split=overlay/split_ovl.o; $$OVL_ASM overlay/split_ovl.asm 2>&1 || exit 1; fi; \
		$$OVL_ASM -b -r0x$$addr -o=$(BUILD_DIR)/SPCTLK$$n.OVL overlay/overlay_entry$$n.o $(BUILD_DIR)/$$src.o $$(if [ "$$n" = 10 ] && [ "$(PLATFORM)" != "spectranext" ]; then echo $(BUILD_DIR)/settings_ovl.o; fi) $$split $(BUILD_DIR)/overlay_defs.o 2>&1 || exit 1; \
		size=$$(wc -c < $(BUILD_DIR)/SPCTLK$$n.OVL); \
		if [ "$$size" -gt $(OVERLAY_CAP) ]; then echo "Overlay $$n too large: $$size"; exit 1; fi; \
		if [ "$(PLATFORM)" = "spectranext" ] && [ "$$n" = 10 ] && [ "$$size" -gt $$(($(call mm,MM_SPXN_INBOX_BUF) - $(call mm,MM_SPXN_PAGE_B))) ]; then echo "Inbox code overlaps its RAM data"; exit 1; fi; \
		echo "  SPCTLK$$n.OVL: $$size bytes"; \
	done; \
	ovl9_size=$$(wc -c < $(BUILD_DIR)/SPCTLK9.OVL); ovl10_size=$$(wc -c < $(BUILD_DIR)/SPCTLK10.OVL); \
	if [ "$(PLATFORM)" != "next" ]; then \
		echo "  Building SPCTLK11.OVL (wire About)..."; \
		$$OVL_ZCC -c overlay/startup_status.c -o $(BUILD_DIR)/startup_status.o 2>&1 || exit 1; \
		if [ -n "$(filter classic classic48 classic128,$(PLATFORM))" ]; then $$OVL_ZCC -c overlay/startup_header.c -o $(BUILD_DIR)/startup_header.o 2>&1 || exit 1; fi; \
		$$OVL_ASM -I$(BUILD_DIR) overlay/overlay_entry11.asm 2>&1 || exit 1; \
		$$OVL_ASM -I$(BUILD_DIR) -Irelease/about_earth overlay/wire_about_render.asm 2>&1 || exit 1; \
		$$OVL_ASM -b -m -r0x$$SLOT -o=$(BUILD_DIR)/SPCTLK11.OVL \
			overlay/overlay_entry11.o $(BUILD_DIR)/startup_status.o $(if $(filter classic classic48 classic128,$(PLATFORM)),$(BUILD_DIR)/startup_header.o) overlay/wire_about_render.o $(BUILD_DIR)/overlay_defs.o 2>&1 || exit 1; \
		$(PYTHON) tools/trim_about_overlay.py $(BUILD_DIR)/SPCTLK11.OVL $(BUILD_DIR)/SPCTLK11.map \
			--base 0x$$SLOT --capacity $(OVERLAY_CAP) || exit 1; \
		ovl11_size=$$(wc -c < $(BUILD_DIR)/SPCTLK11.OVL); \
		echo "  SPCTLK11.OVL: $$ovl11_size bytes"; \
	fi; \
	echo "  Packing SPECTALK.OVL atlas..."; \
	dd if=$(BUILD_DIR)/SPCTLK1.OVL of=$(BUILD_DIR)/SPECTALK.FIXED.OVL bs=$(OVERLAY_CAP) conv=sync 2>/dev/null; \
	dd if=$(BUILD_DIR)/SPCTLK2.OVL of=$(BUILD_DIR)/SPECTALK.FIXED.OVL bs=$(OVERLAY_CAP) conv=sync seek=1 2>/dev/null; \
	dd if=$(BUILD_DIR)/SPCTLK3.OVL of=$(BUILD_DIR)/SPECTALK.FIXED.OVL bs=$(OVERLAY_CAP) conv=sync seek=2 2>/dev/null; \
	dd if=$(BUILD_DIR)/SPCTLK4.OVL of=$(BUILD_DIR)/SPECTALK.FIXED.OVL bs=$(OVERLAY_CAP) conv=sync seek=3 2>/dev/null; \
	dd if=$(BUILD_DIR)/SPCTLK5.OVL of=$(BUILD_DIR)/SPECTALK.FIXED.OVL bs=$(OVERLAY_CAP) conv=sync seek=4 2>/dev/null; \
	dd if=$(BUILD_DIR)/SPCTLK6.OVL of=$(BUILD_DIR)/SPECTALK.FIXED.OVL bs=$(OVERLAY_CAP) conv=sync seek=5 2>/dev/null; \
	dd if=$(BUILD_DIR)/SPCTLK7.OVL of=$(BUILD_DIR)/SPECTALK.FIXED.OVL bs=$(OVERLAY_CAP) conv=sync seek=6 2>/dev/null; \
	dd if=$(BUILD_DIR)/SPCTLK8.OVL of=$(BUILD_DIR)/SPECTALK.FIXED.OVL bs=$(OVERLAY_CAP) conv=sync seek=7 2>/dev/null; \
	dd if=$(BUILD_DIR)/SPCTLK9.OVL of=$(BUILD_DIR)/SPECTALK.FIXED.OVL bs=$(OVERLAY_CAP) conv=sync seek=8 2>/dev/null; \
	dd if=$(BUILD_DIR)/SPCTLK10.OVL of=$(BUILD_DIR)/SPECTALK.FIXED.OVL bs=$(OVERLAY_CAP) conv=sync seek=9 2>/dev/null; \
	extra_size=; \
	if [ "$(PLATFORM)" != "next" ]; then \
		dd if=$(BUILD_DIR)/SPCTLK11.OVL of=$(BUILD_DIR)/SPECTALK.FIXED.OVL bs=$(OVERLAY_CAP) conv=sync seek=10 2>/dev/null; \
		extra_size=,$$ovl11_size; \
	fi; \
	$(PYTHON) tools/overlay_atlas_probe.py \
		--packed $(BUILD_DIR)/SPECTALK.FIXED.OVL \
		--out $(BUILD_DIR)/SPECTALK.OVL \
		--block-size $(OVERLAY_CAP) \
		--slot-base 0x$$SLOT \
		$(if $(filter classic classic48 classic128,$(PLATFORM)),--ovl9-base 0x4000) \
		$(if $(filter spectranext,$(PLATFORM)),--prefix $(BUILD_DIR)/SPXLOAD.OVL --prefix-size $(SPXN_BOOTSTRAP_SIZE)) \
		--sizes "$$ovl_size,$$ovl2_size,$$ovl3_size,$$ovl4_size,$$ovl5_size,$$ovl6_size,$$ovl7_size,$$ovl8_size,$$ovl9_size,$$ovl10_size$$extra_size" || exit 1; \
	printf "$(C_GRN)[OK]$(C_RESET) SPECTALK.OVL: $$(wc -c < $(BUILD_DIR)/SPECTALK.OVL) bytes (STOA atlas)\n"; \
	rm -f $(BUILD_DIR)/SPCTLK[1-9].OVL $(BUILD_DIR)/SPCTLK10.OVL $(BUILD_DIR)/SPCTLK11.OVL $(BUILD_DIR)/SPXLOAD.OVL $(BUILD_DIR)/SPECTALK.FIXED.OVL; \
	echo "  Cleaning build intermediates..."; \
	rm -f $(BUILD_DIR)/*.o \
		$(BUILD_DIR)/SPECTALK $(BUILD_DIR)/SP2.OVL \
		$(BUILD_DIR)/SPECTALK.FIXED.OVL \
		overlay/*.o $(NEXT_RAW_CODE) $(OUTPUT)_CODE.bin 2>/dev/null; \
	if [ "$(EVIDENCE)" != "1" ]; then \
		rm -f $(BUILD_DIR)/*.asm $(BUILD_DIR)/*.bin 2>/dev/null; \
		rm -rf $(BUILD_DIR)/bpe_src $(BUILD_DIR)/bpe_final 2>/dev/null; \
	fi; \
	printf "$(C_GRN)[OK]$(C_RESET) Build artifacts cleaned\n"
	@test -s "$(BUILD_DIR)/SPECTALK.OVL" || { printf "$(C_RED)[ERR]$(C_RESET) Missing or empty $(BUILD_DIR)/SPECTALK.OVL\n"; exit 1; }
	$(call HR)

nex-build: overlay_build
	$(call STEP,NEX,Embedding native Next banks)
	@mkdir -p "$(BUILD_DIR)/SYS/CONFIG"
	@$(PYTHON) tools/gen_next_nex.py --map "$(MAP)" --resident "$(NEXT_RESIDENT)" \
		--ovl "$(BUILD_DIR)/SPECTALK.OVL" --dat "$(BUILD_DIR)/SPECTALK.DAT" \
		--out "$(NEX)" --org $(ZORG)
	@$(PYTHON) tools/test_next_nex_image.py --nex "$(NEX)" --map "$(MAP)" \
		--resident "$(NEXT_RESIDENT)" --ovl "$(BUILD_DIR)/SPECTALK.OVL" \
		--dat "$(BUILD_DIR)/SPECTALK.DAT" --org $(ZORG)
	@cp release/about_earth/ZX0-LICENSE.txt "$(BUILD_DIR)/ZX0-LICENSE.txt"

next-info: nex-build
	@bss=$$(grep "__BSS_END_tail" $(MAP) | grep -o "\$$[0-9A-Fa-f]*" | head -1 | tr -d "\$$"); \
	printf "NEX: %s bytes\n" "$$(wc -c < "$(NEX)")"; \
	printf "BSS end: 0x%s; free to ring: %d bytes\n" "$$bss" "$$(($(call mm,MM_RING_BASE) - 0x$$bss))"; \
	printf "Packed overlay atlas: %s bytes\n" "$$(wc -c < "$(BUILD_DIR)/SPECTALK.OVL")"; \
	printf "DAT: %s bytes\n" "$$(wc -c < "$(BUILD_DIR)/SPECTALK.DAT")"

# ------------------------------------------------------------
# INFO phase (colored, no redundant "(SpecTalkZX.tap)")
# ------------------------------------------------------------
info:
	@for f in "$(TAP)" "$(MAP)" "$(LOG)"; do \
		if [ ! -f "$$f" ]; then \
			printf "$(C_RED)[ERR]$(C_RESET) Missing build artifact: %s (run make first)\n" "$$f"; \
			exit 1; \
		fi; \
	done
	$(call STEP,3/3,Info)
	@printf "$(C_BOLD)Output:$(C_RESET) $(C_YEL)%s$(C_RESET)\n" "$(TAP)"
	@printf "$(C_BOLD)Memory map:$(C_RESET) $(C_YEL)%s$(C_RESET)\n" "$(MAP)"
	@printf "$(C_BOLD)Build log:$(C_RESET) $(C_YEL)%s$(C_RESET)\n" "$(LOG)"
	@printf "$(C_BOLD)UART mode:$(C_RESET) $(C_YEL)%s$(C_RESET)\n" "$(UART_DESC)"
	@if [ "$(BUILD_PROFILE)" != "NORMAL" ]; then printf "$(C_BOLD)Build profile:$(C_RESET) $(C_YEL)$(BUILD_PROFILE)$(C_RESET)\n"; fi
	@printf "$(C_BOLD)Code origin:$(C_RESET) $(C_YEL)%s$(C_RESET)\n" "$(ZORG)"
	@printf "$(C_BOLD)Stack size:$(C_RESET) $(C_YEL)%s bytes$(C_RESET)\n" "$(STACK_SIZE)"
	@printf "$(C_BOLD)Binary TAP size:$(C_RESET) $(C_YEL)%s bytes$(C_RESET)\n" "$$($(SIZE_TAP))"
	$(call HR)

evidence:
	@status=0; \
	$(MAKE) --no-print-directory EVIDENCE=1 all || status=$$?; \
	$(MAKE) --no-print-directory gather_evidence || exit $$?; \
	exit $$status

gather_evidence:
	@rm -rf "$(EVIDENCE_DIR)"
	@mkdir -p "$(EVIDENCE_DIR)"
	@for f in src/*.lis src/*.sym asm/*.lis asm/*.sym overlay/*.lis overlay/*.sym *.lis *.sym "$(BUILD_DIR)"/*.lis "$(BUILD_DIR)"/*.sym; do \
		[ -f "$$f" ] || continue; \
		mv "$$f" "$(EVIDENCE_DIR)/"; \
	done
	@if [ -f "$(BUILD_DIR)/overlay_defs.asm" ]; then mv "$(BUILD_DIR)/overlay_defs.asm" "$(EVIDENCE_DIR)/"; fi
	@if [ -f "$(BUILD_DIR)/bpe_dict.bin" ]; then mv "$(BUILD_DIR)/bpe_dict.bin" "$(EVIDENCE_DIR)/"; fi
	@rm -f "$(BUILD_DIR)"/*.bin 2>/dev/null || true
	@if [ -d "$(BUILD_DIR)/bpe_src" ]; then mv "$(BUILD_DIR)/bpe_src" "$(EVIDENCE_DIR)/"; fi
	@if [ -d "$(BUILD_DIR)/bpe_final" ]; then mv "$(BUILD_DIR)/bpe_final" "$(EVIDENCE_DIR)/"; fi
	@$(PYTHON) tools/test_copt_contract.py --listing-dir "$(EVIDENCE_DIR)"
	$(call OK,Evidence collected in $(EVIDENCE_DIR).)

release:
ifeq ($(PLATFORM),next)
	@$(MAKE) BUILD_PROFILE=RELEASE MAX_ALLOCS_PER_NODE=200000 next-all
else ifeq ($(PLATFORM),spectranext)
	@$(PYTHON) tools/test_spectranext_driver_contract.py "$(SPXN_DIR)"
	@$(MAKE) BUILD_PROFILE=RELEASE MAX_ALLOCS_PER_NODE=200000 all
else
	@$(MAKE) BUILD_PROFILE=RELEASE MAX_ALLOCS_PER_NODE=200000 all
endif
RELEASE:
	@$(MAKE) release
