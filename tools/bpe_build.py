#!/usr/bin/env python3
"""
BPE build orchestrator for SpecTalkZX.
Called by Makefile before compilation.

Pipeline:
  1. Copy src/*.c + include/*.h to build/bpe_src/ (working copies)
  2. Apply SB_ renames + structural patches + new SB_ constants
  3. Run BPE compression -> build/bpe_final/*.c
  4. Copy compressed files back to src/ for compilation
  5. Generate SPECTALK.DAT with BPE dict inserted

src/ originals are backed up to build/bpe_originals/ and restored
after compilation by a trap or explicit restore step. The restore replaces
only files that still hold what this pass wrote (bpe_originals/written.sha256).
"""

import hashlib
import os
import re
import sys
import shutil
import subprocess
import tempfile
import argparse

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPT_DIR)
BUILD_DIR = os.path.join(ROOT, "build")
BPE_STAMP = os.path.join(BUILD_DIR, ".bpe.stamp")
BACKUP_DIR = os.path.join(BUILD_DIR, "bpe_originals")
WRITTEN_LOG = "written.sha256"  # in BACKUP_DIR: "<sha256> <path>" per file the pass wrote
HELP_TEXT_PATH = os.path.join(ROOT, "src", "SPECTALK_HELP.txt")
FONT_ALT_PATH = os.path.join(ROOT, "src", "font_alt.bin")
EARTH_DIR = os.path.join(ROOT, "release", "about_earth")

SRC_FILES = ["spectalk.c", "irc_handlers.c", "user_cmds.c"]
HDR_FILES = ["spectalk.h"]

BACKUP_FILES = [
    (os.path.join("src", "spectalk.c"), "spectalk.c"),
    (os.path.join("src", "irc_handlers.c"), "irc_handlers.c"),
    (os.path.join("src", "user_cmds.c"), "user_cmds.c"),
    (os.path.join("include", "spectalk.h"), "spectalk.h"),
    (os.path.join("src", "SPECTALK.DAT"), "SPECTALK.DAT"),
    (os.path.join("overlay", "overlay_api.h"), "overlay_api.h"),
    (os.path.join("overlay", "overlay_entry2.asm"), "overlay_entry2.asm"),
    (os.path.join("overlay", "earth_about_render.asm"), "earth_about_render.asm"),
]

# Internal display-only codepoints: UTF-8 ñ maps to byte 127 and Ñ á é í ó ú ¿
# to 128..134. The 64-col renderer accepts 32..134; BPE tokens start at 135.
SPANISH_N_CODE = 127
SPANISH_N_PACKED = bytes((0x6C, 0xAA, 0xAA))
# Glyphs for codes 128..134, appended after the 96 source glyphs (32..127).
SPANISH_GLYPHS_PACKED = bytes((
    0x6E, 0xAA, 0xAA,  # Ñ
    0x2C, 0x26, 0xA6,  # á
    0x24, 0xAE, 0x86,  # é
    0x24, 0x0C, 0x4E,  # í
    0x24, 0xAA, 0xA4,  # ó
    0x24, 0xAA, 0xAE,  # ú
    0x40, 0x48, 0xA4,  # ¿
))
SOURCE_FONT_OFFSET = 10
SOURCE_FONT_SIZE = 288  # glyphs 32..127 in src/SPECTALK.DAT
FONT_PACKED_SIZE = SOURCE_FONT_SIZE + len(SPANISH_GLYPHS_PACKED)
THEME_RAW_SIZE = 100
NEXT_THEME1_INPUT = bytes((0x0F, 0x08, 0x0F))  # input, spare, prompt: paper 1
DAT_BASE_SIZE = FONT_PACKED_SIZE + THEME_RAW_SIZE
EARTH_FRAME_COUNT = 24
EARTH_FRAME0_SIZE = 587
EARTH_ATTR0_SIZE = 44
EARTH_LOGO_SIZE = 528
EARTH_PACKET_SIZE_LIMIT = 512
EARTH_PACKET_SIZE_TARGET = 512
EARTH_LOGO_W_BYTES = 22
EARTH_LOGO_H = 24
EARTH_LOGO_ATTR_H = 3
# Native Next omits the Earth block, so these DAT offsets are not generated.
EARTH_DAT_OFFSETS = (
    "EARTH_FRAME0_OFFSET",
    "EARTH_ATTR0_OFFSET",
    "EARTH_LOGO_OFFSET",
    "EARTH_DELTA_OFFSET",
    "EARTH_DELTA_SIZE",
)

# Constants audited as safe for BPE (screen-only)
SAFE_CONSTANTS = [
    "S_NOTCONN",
    "S_FAIL",
    "S_NOTSET",
    "S_COPYRIGHT",
    "S_MAXWIN",
    "S_SWITCHTO",
    "S_TIMEOUT",
    "S_NOWIN",
    "S_MUST_CHAN",
    "S_ARROW_IN",
    "S_ARROW_OUT",
    "S_EMPTY_PAT",
    "S_ALREADY_IN",
    "S_TOPIC_PFX",
    "S_CONN_REFUSED",
    "S_INIT_DOTS",
    "S_ON",
    "S_OFF",
    "S_CONNECTED",
    "S_DOTS3",
    "S_NICK_INUSE",
    "S_DOT_SP",
    "S_USAGE_MSG",
    "S_JOINED_SP",
    "S_SP_LBRACKET",
]

# New SB_ constants for indirect screen-only usage. Each row drives the
# declaration, definition, and source replacement so they cannot drift.
# Each row becomes a compressed resident constant: its context must exist in
# src/user_cmds.c (patch_user_cmds_c refuses a row without a use) and reach a
# BPE renderer. Text for the notification builder nb(), which copies bytes
# raw, stays an ordinary literal: "(unknown)" in h_mode() is one.
SB_CONSTANTS = (
    ("SB_ABORTED", "Aborted.", 'abort_msg = "Aborted.";'),
    ("SB_INVALID_NICK", "Invalid nick", 'abort_msg = "Invalid nick";'),
    ("SB_AUTH_FAILED", "Auth failed", 'abort_msg = "Auth failed";'),
    ("SB_BANNED", "Banned", 'abort_msg = "Banned";'),
    ("SB_DNS_FAILED", "DNS failed", 'err = "DNS failed";'),
    ("SB_CONNECT_ERROR", "Connection error", 'err = "Connection error";'),
    ("SB_CIPMODE_FAIL", "CIPMODE FAIL", 'err = "CIPMODE FAIL";'),
    ("SB_NO_PROMPT", "No '>' prompt", """err = "No '>' prompt";"""),
    ("SB_SERVER_ERR", "Server error", 'abort_msg = "Server error";'),
    ("SB_CONN_LOST", "Connection lost", 'abort_msg = "Connection lost";'),
)

NEW_SB_CONSTANTS_DECL = "\n" + "\n".join(
    f"extern const char {symbol}[];" for symbol, _, _ in SB_CONSTANTS
)
NEW_SB_CONSTANTS_DEF = "\n".join(
    f'const char {symbol}[] = "{literal}";'
    for symbol, literal, _ in SB_CONSTANTS
)


def read_file(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def write_file(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def file_digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def install_transformed(src, dst):
    """Copy pass output over a backed-up file. Its digest is logged first, so
    restore_backup() can tell these bytes from edits made after them."""
    with open(os.path.join(BACKUP_DIR, WRITTEN_LOG), "a", encoding="utf-8") as log:
        log.write(f"{file_digest(src)} {os.path.relpath(dst, ROOT)}\n")
    atomic_restore_file(src, dst)   # never half-written: restore_backup() knows every state


def write_transformed(path, content):
    staged = os.path.join(BUILD_DIR, "bpe_staged.tmp")
    write_file(staged, content)
    install_transformed(staged, path)
    os.remove(staged)


def apply_sb_renames(content):
    """Rename S_xxx -> SB_xxx for audited safe constants."""
    for old in SAFE_CONSTANTS:
        new = "SB_" + old[2:]
        content = re.sub(r"\b" + re.escape(old) + r"\b", new, content)
    return content


def patch_spectalk_c(content):
    """Apply structural patches for BPE support."""
    # Add new SB_ constant definitions after S_AUTOAWAY
    content = content.replace(
        'const char S_AUTOAWAY[] = "Auto-away";',
        'const char S_AUTOAWAY[] = "Auto-away";\n' + NEW_SB_CONSTANTS_DEF,
    )
    return content


def patch_spectalk_h(content):
    """Add new SB_ extern declarations."""
    content = content.replace(
        "extern const char S_AUTOAWAY[];",
        "extern const char S_AUTOAWAY[];" + NEW_SB_CONSTANTS_DECL,
    )
    return content


def patch_user_cmds_c(content):
    """Apply abort_msg/status patches."""
    # Replace inline literals with SB_ constants
    for symbol, literal, context in SB_CONSTANTS:
        if context not in content:
            raise SystemExit(f"  [BPE ABORT] {symbol}: '{context}' is not in user_cmds.c; "
                             "drop the row or the constant stays in the resident image unused")
        # Both error paths render through ui_err; "Banned" occurs in both.
        for variable in ("err", "abort_msg"):
            content = content.replace(f'{variable} = "{literal}";', f"{variable} = {symbol};")
    return content


def patch_irc_handlers_c(content):
    """No constant of irc_handlers.c is compressed here: its fixed texts feed nb()."""
    return content


EXPECTED_DAT_SIZE = 1542  # src/SPECTALK.DAT without BPE dict (font+themes+help)
BPE_POISON_MARKER = "SB_ABORTED"  # only exists after BPE patching


def validate_sources():
    """Abort if src/ files are already BPE-modified or SPECTALK.DAT is wrong size.
    Prevents cascading corruption from a previous failed build."""
    dat_path = os.path.join(ROOT, "src", "SPECTALK.DAT")
    dat_size = os.path.getsize(dat_path)
    if dat_size != EXPECTED_DAT_SIZE:
        print(
            f"  [BPE ABORT] src/SPECTALK.DAT is {dat_size} bytes, "
            f"expected {EXPECTED_DAT_SIZE}. Sources are corrupted.",
            file=sys.stderr,
        )
        print(
            f"  Restore from a Development/ backup: "
            f"cp Development/16_v1.3.7_stable/SPECTALK.DAT src/",
            file=sys.stderr,
        )
        sys.exit(1)

    spectalk_c = read_file(os.path.join(ROOT, "src", "spectalk.c"))
    if BPE_POISON_MARKER in spectalk_c:
        print(
            f"  [BPE ABORT] src/spectalk.c contains '{BPE_POISON_MARKER}' — "
            f"already BPE-patched. Sources are corrupted.",
            file=sys.stderr,
        )
        print(
            f"  Restore from a Development/ backup or bpe_originals/", file=sys.stderr
        )
        sys.exit(1)


def validate_backup(backup_dir):
    """Verify bpe_originals/ backup is clean before we trust it for restore."""
    missing = [name for _, name in BACKUP_FILES if not os.path.isfile(os.path.join(backup_dir, name))]
    if missing:
        raise SystemExit(
            "  [BPE ABORT] Backup is incomplete: " + ", ".join(missing)
        )

    dat_bak = os.path.join(backup_dir, "SPECTALK.DAT")
    sz = os.path.getsize(dat_bak)
    if sz != EXPECTED_DAT_SIZE:
        raise SystemExit(
            f"  [BPE ABORT] Backup SPECTALK.DAT is {sz} bytes, "
            f"expected {EXPECTED_DAT_SIZE}. Backup is corrupted."
        )

    sc_bak = os.path.join(backup_dir, "spectalk.c")
    if BPE_POISON_MARKER in read_file(sc_bak):
        raise SystemExit(
            f"  [BPE ABORT] Backup spectalk.c contains '{BPE_POISON_MARKER}' — "
            f"backup is corrupted."
        )


def files_match(path_a, path_b):
    """Exact comparison for the small BPE source set."""
    if os.path.getsize(path_a) != os.path.getsize(path_b):
        return False
    with open(path_a, "rb") as file_a, open(path_b, "rb") as file_b:
        return file_a.read() == file_b.read()


def atomic_restore_file(src, dst):
    """Replace one live file atomically while retaining the backup source."""
    fd, temp_path = tempfile.mkstemp(prefix=".bpe-restore-", dir=os.path.dirname(dst))
    os.close(fd)
    try:
        shutil.copy2(src, temp_path)
        os.replace(temp_path, dst)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def restore_backup():
    """Restore a validated backup, retaining it until every copy is verified.
    A file is replaced only while it holds its original or bytes this pass
    wrote; one edited since stops the restore before any file changes."""
    if os.path.exists(BACKUP_DIR) and not os.path.isdir(BACKUP_DIR):
        raise SystemExit("  [BPE ABORT] bpe_originals exists but is not a directory")
    if not os.path.isdir(BACKUP_DIR):
        if os.path.exists(BPE_STAMP):
            raise SystemExit("  [BPE ABORT] BPE stamp exists without its backup")
        validate_sources()
        return False

    validate_backup(BACKUP_DIR)
    written = set()
    log_path = os.path.join(BACKUP_DIR, WRITTEN_LOG)
    if os.path.isfile(log_path):
        with open(log_path, encoding="utf-8") as log:
            written = {tuple(line.split(" ", 1)) for line in log.read().splitlines() if line}
    edited = []
    for rel_path, name in BACKUP_FILES:
        live_path = os.path.join(ROOT, rel_path)
        backup_path = os.path.join(BACKUP_DIR, name)
        if (os.path.exists(live_path) and not files_match(live_path, backup_path)
                and (file_digest(live_path), rel_path) not in written):
            edited.append(
                f"  [BPE ABORT] {rel_path} changed after the BPE pass wrote it; nothing was restored.\n"
                f"  Its original is {backup_path}: apply your edits there, copy it over\n"
                f"  {rel_path} and run make restore_bpe again."
            )
    if edited:
        raise SystemExit("\n".join(edited))
    for rel_path, name in BACKUP_FILES:
        atomic_restore_file(
            os.path.join(BACKUP_DIR, name), os.path.join(ROOT, rel_path)
        )

    validate_sources()
    for rel_path, name in BACKUP_FILES:
        live_path = os.path.join(ROOT, rel_path)
        backup_path = os.path.join(BACKUP_DIR, name)
        if not files_match(live_path, backup_path):
            raise SystemExit(f"  [BPE ABORT] Restore verification failed: {rel_path}")

    if os.path.exists(BPE_STAMP):
        os.remove(BPE_STAMP)
    shutil.rmtree(BACKUP_DIR)
    return True


def prepare_backup():
    """Recover stale state, then atomically create one clean backup."""
    os.makedirs(BUILD_DIR, exist_ok=True)
    if os.path.isdir(BACKUP_DIR):
        restore_backup()

    validate_sources()
    staging = tempfile.mkdtemp(prefix="bpe_originals.tmp-", dir=BUILD_DIR)
    try:
        for rel_path, name in BACKUP_FILES:
            shutil.copy2(os.path.join(ROOT, rel_path), os.path.join(staging, name))
        validate_backup(staging)
        os.rename(staging, BACKUP_DIR)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def split_delta_stream(data, target_size, label):
    """Split SKIP/COPY delta stream using command semantics, not raw zero bytes."""
    parts = []
    off = 0
    while off < len(data):
        start = off
        pos = 0
        while True:
            if off >= len(data):
                raise ValueError(f"{label}: truncated delta at {start}")
            cmd = data[off]
            off += 1
            if cmd == 0:
                break
            if cmd < 0x80:
                pos += cmd
            else:
                n = (cmd & 0x7F) + 1
                off += n
                pos += n
            if off > len(data) or pos > target_size:
                raise ValueError(f"{label}: malformed delta at {start}")
        parts.append(data[start:off])
    return parts


def load_earth_assets(compact=False):
    """Load about Earth assets and build one tick stream with length prefixes."""
    paths = {
        "frame0": os.path.join(EARTH_DIR, "earth_frame0.compact.bin"),
        "frame_deltas": os.path.join(EARTH_DIR, "earth_frame_deltas.bin"),
        "attr0": os.path.join(EARTH_DIR, "earth_attr0.compact4.bin"),
        "attr_deltas": os.path.join(EARTH_DIR, "earth_attr_deltas.compact4.bin"),
        "logo": os.path.join(EARTH_DIR, "earth_logo.bin"),
    }
    try:
        frame0 = open(paths["frame0"], "rb").read()
        attr0 = open(paths["attr0"], "rb").read()
        logo = open(paths["logo"], "rb").read()
        frame_parts = split_delta_stream(
            open(paths["frame_deltas"], "rb").read(), EARTH_FRAME0_SIZE, "frame"
        )
        attr_parts = split_delta_stream(
            open(paths["attr_deltas"], "rb").read(), EARTH_ATTR0_SIZE, "attr"
        )
    except OSError as exc:
        raise SystemExit(f"  [BPE ABORT] missing Earth asset: {exc}") from exc

    if len(frame0) != EARTH_FRAME0_SIZE:
        raise SystemExit(f"  [BPE ABORT] frame0 is {len(frame0)} bytes")
    if len(attr0) != EARTH_ATTR0_SIZE:
        raise SystemExit(f"  [BPE ABORT] attr0 is {len(attr0)} bytes")
    if len(logo) != EARTH_LOGO_SIZE:
        raise SystemExit(f"  [BPE ABORT] logo is {len(logo)} bytes")
    if len(frame_parts) != EARTH_FRAME_COUNT or len(attr_parts) != EARTH_FRAME_COUNT:
        raise SystemExit("  [BPE ABORT] Earth delta frame count mismatch")

    packets = []
    for frame_delta, attr_delta in zip(frame_parts, attr_parts):
        if len(attr_delta) > 255:
            raise SystemExit(f"  [BPE ABORT] attr delta too large: {len(attr_delta)}")
        packet_size = 2 + len(frame_delta) + 1 + len(attr_delta)
        if packet_size > EARTH_PACKET_SIZE_LIMIT:
            raise SystemExit(f"  [BPE ABORT] Earth packet too large: {packet_size}")
        packet = bytearray()
        packet.extend(len(frame_delta).to_bytes(2, "little"))
        packet.extend(frame_delta)
        packet.append(len(attr_delta))
        packet.extend(attr_delta)
        packets.append(packet)

    deltas = bytearray()
    for packet in packets:
        if not compact:
            packet.extend(b"\0" * (EARTH_PACKET_SIZE_TARGET - len(packet)))
        deltas.extend(packet)

    return frame0, attr0, logo, bytes(deltas), EARTH_PACKET_SIZE_TARGET


def patch_overlay_api_offsets(path, bpe_help_offset, earth_offsets):
    content = read_file(path)
    replacements = {
        "BPE_HELP_OFFSET": bpe_help_offset,
        **earth_offsets,
        "EARTH_FRAME_COUNT": EARTH_FRAME_COUNT,
        "EARTH_FRAME0_SIZE": EARTH_FRAME0_SIZE,
        "EARTH_ATTR0_SIZE": EARTH_ATTR0_SIZE,
        "EARTH_LOGO_SIZE": EARTH_LOGO_SIZE,
        "EARTH_LOGO_W_BYTES": EARTH_LOGO_W_BYTES,
        "EARTH_LOGO_H": EARTH_LOGO_H,
        "EARTH_LOGO_ATTR_H": EARTH_LOGO_ATTR_H,
    }
    for name, value in replacements.items():
        content = re.sub(rf"#define {name} \d+", f"#define {name} {value}", content)
    write_transformed(path, content)


def patch_overlay_entry2_consts(path, earth_offsets):
    """Keep the hand-written about tick ASM in sync with generated DAT layout."""
    content = read_file(path)
    replacements = {
        "EARTH_PACKET_SIZE": earth_offsets["EARTH_PACKET_SIZE"],
        "EARTH_FRAME_COUNT": EARTH_FRAME_COUNT,
        "EARTH_DELTA_OFFSET": earth_offsets.get("EARTH_DELTA_OFFSET"),
    }
    for name, value in replacements.items():
        if value is None:
            continue  # native Next sources exclude Earth DAT offsets
        content, count = re.subn(
            rf"(DEFC\s+{name}\s*=\s*)\d+",
            rf"\g<1>{value}",
            content,
        )
        if count != 1:
            raise SystemExit(f"  [BPE ABORT] could not patch {name} in {path}")
    write_transformed(path, content)


def patch_earth_render_consts(path, earth_offsets):
    """Keep the about renderer's initial DAT seeks in sync with generated layout."""
    content = read_file(path)
    replacements = {
        "EARTH_FRAME0_OFFSET": earth_offsets.get("EARTH_FRAME0_OFFSET"),
        "EARTH_FRAME0_SIZE": EARTH_FRAME0_SIZE,
        "EARTH_ATTR0_SIZE": EARTH_ATTR0_SIZE,
        "EARTH_ATTR0_OFFSET": earth_offsets.get("EARTH_ATTR0_OFFSET"),
        "EARTH_DELTA_OFFSET": earth_offsets.get("EARTH_DELTA_OFFSET"),
        "EARTH_PACKET_SIZE": earth_offsets["EARTH_PACKET_SIZE"],
        "EARTH_FRAME_COUNT": EARTH_FRAME_COUNT,
    }
    for name, value in replacements.items():
        if value is None:
            continue  # native Next sources exclude Earth DAT offsets
        content, count = re.subn(
            rf"(DEFC\s+{name}\s*=\s*)\d+",
            rf"\g<1>{value}",
            content,
        )
        if count != 1:
            raise SystemExit(f"  [BPE ABORT] could not patch {name} in {path}")
    write_transformed(path, content)


def build_help_index(help_text):
    """Keep the DAT line padding and index the final, segment-relative bytes."""
    lines = help_text.split(b"\n")
    padded = bytearray()
    for i, line in enumerate(lines):
        content = line.rstrip(b"\r")
        size = len(content) + (i < len(lines) - 1)
        if size > 511:
            raise ValueError("help line exceeds the 511-byte usable segment")
        boundary = (len(padded) // 512 + 1) * 512
        if content and len(padded) + size >= boundary:
            padded.extend(bytes(boundary - len(padded)))
        padded.extend(content)
        if i < len(lines) - 1:
            padded.append(10)
    if len(padded) > 2048:
        raise ValueError("help exceeds four 512-byte segments")
    # The reader counts terminated lines; an unterminated tail is displayed
    # only when it fits the last page, exactly as before.
    starts = []
    for segment in range(0, len(padded), 512):
        fresh = bytes(padded[segment:segment + 511]).split(b"\0", 1)[0]
        starts.extend(segment + match.start() for match in
                      re.finditer(rb"[^\r\n]*(?:\r\n?|\n)", fresh))
    pages = starts[::12]
    return bytes(padded), pages


def write_help_index(padded, pages):
    content = ("/* Generated from final padded help bytes; relative to BPE_HELP_OFFSET. */\n"
               "#define HELP_PAGE_COUNT %d\n" % len(pages) +
               "#define HELP_TEXT_SIZE %d\n" % len(padded) +
               "#define HELP_LAST_SEGMENT %d\n" % (max(0, len(padded) - 1) // 512) +
               "#define HELP_LAST_EXTENT %d\n" % min(511, (len(padded) - 1) % 512 + 1) +
               "static const uint16_t help_page_offsets[] = {" +
               ", ".join(str(offset) for offset in pages or [0]) + "};\n")
    write_file(os.path.join(BUILD_DIR, "help_index.h"), content)


def build_bpe(platform="classic"):
    if platform not in ("classic", "classic48", "classic128", "next", "spectranext"):
        raise ValueError(f"Unknown platform: {platform}")
    is_classic = platform in ("classic", "classic48", "classic128")
    is_classic48 = platform in ("classic", "classic48")
    is_classic128 = platform == "classic128"
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    from bpe_compress import (
        extract_string_literals,
        build_corpus,
        bpe_compress,
        generate_compressed_sources,
        generate_dict_binary,
        MAX_TOKENS,
    )

    bpe_src = os.path.join(BUILD_DIR, "bpe_src")
    bpe_final = os.path.join(BUILD_DIR, "bpe_final")
    os.makedirs(bpe_src, exist_ok=True)
    os.makedirs(bpe_final, exist_ok=True)

    # Step 1: Copy and patch sources; Step 4 checks DAT_BOOTSTRAP_SIZE
    # against the generated dictionary.
    for f in SRC_FILES:
        content = read_file(os.path.join(ROOT, "src", f))
        content = apply_sb_renames(content)
        if f == "spectalk.c":
            content = patch_spectalk_c(content)
        elif f == "user_cmds.c":
            content = patch_user_cmds_c(content)
        elif f == "irc_handlers.c":
            content = patch_irc_handlers_c(content)
        write_file(os.path.join(bpe_src, f), content)

    for f in HDR_FILES:
        content = read_file(os.path.join(ROOT, "include", f))
        content = apply_sb_renames(content)
        content = patch_spectalk_h(content)
        write_file(os.path.join(bpe_src, f), content)

    # Step 2: Run BPE compression
    src_paths = [os.path.join(bpe_src, f) for f in SRC_FILES]
    strings = extract_string_literals(src_paths)
    corpus = build_corpus(strings)
    compressed, dictionary = bpe_compress(corpus, max_tokens=MAX_TOKENS)

    screen_count = sum(1 for s in strings if s["screen_only"])
    content_bytes = sum(1 for b in corpus if b != 0)
    compressed_bytes = sum(1 for b in compressed if b != 0)

    # Step 3: Generate compressed sources
    generate_compressed_sources(src_paths, strings, dictionary, bpe_final)

    # Step 4: Generate dict binary and compute help offset
    dict_bin = generate_dict_binary(dictionary)
    dict_path = os.path.join(BUILD_DIR, "bpe_dict.bin")
    with open(dict_path, "wb") as f:
        f.write(dict_bin)

    bpe_load_size = DAT_BASE_SIZE + len(
        dict_bin
    )  # font + themes + BPE dict loaded at startup
    contract = read_file(os.path.join(ROOT, "include", "spectalk_contract.h"))
    expected_load = re.search(r"^#define DAT_BOOTSTRAP_SIZE (\d+)$", contract, re.M)
    if not expected_load or int(expected_load[1]) != bpe_load_size:
        raise SystemExit("[BPE ABORT] DAT_BOOTSTRAP_SIZE disagrees with generated resources")

    # Step 4a: Cold screen strings become DAT catalog references.
    import msg_catalog
    import cmd_table
    cmd_block = b""
    cat_block, cat_consts, cat_count = msg_catalog.build(
        strings, dictionary, bpe_src, bpe_final, bpe_load_size, platform)
    hdr_path = os.path.join(bpe_src, "spectalk.h")
    header_text = msg_catalog.patch_header(read_file(hdr_path), cat_consts)
    # Step 4b: command tables follow the catalog (tools/cmd_table.py).
    cmd_block, cmd_defines = cmd_table.build(
        os.path.join(bpe_src, "user_cmds.c"), bpe_load_size + len(cat_block), BUILD_DIR, platform)
    write_file(hdr_path, cmd_table.patch_header(header_text, cmd_defines))
    # Spectranext copies both blocks to one SRAM page (SPCTLK8 entry 5).
    spxn_window = msg_catalog.mm_window("MM_SPXN_CAT_DAT", "MM_SPXN_CAT_SIZE")
    if platform == "spectranext" and not (
            spxn_window[0] <= bpe_load_size and cmd_defines["CMD_DAT_END"] <= sum(spxn_window)):
        raise SystemExit("[BPE ABORT] catalog and command tables outside the Spectranext page copy")

    (
        earth_frame0,
        earth_attr0,
        earth_logo,
        earth_deltas,
        earth_packet_size,
    ) = load_earth_assets(compact=is_classic)
    earth_offset = bpe_load_size + len(cat_block) + len(cmd_block)
    delta_unaligned = (
        earth_offset + len(earth_frame0) + len(earth_attr0) + len(earth_logo)
    )
    earth_delta_pad = (-delta_unaligned) % 512
    earth_delta_offset = delta_unaligned + earth_delta_pad
    if is_classic:
        offsets = [earth_delta_offset]
        cursor = 0
        while cursor < len(earth_deltas):
            frame_len = int.from_bytes(earth_deltas[cursor:cursor + 2], "little")
            cursor += 3 + frame_len + earth_deltas[cursor + 2 + frame_len]
            offsets.append(earth_delta_offset + cursor)
        assert len(offsets) == EARTH_FRAME_COUNT + 1 and cursor == len(earth_deltas)
        write_file(os.path.join(BUILD_DIR, "earth_packets.inc"),
                   "earth_packet_offsets:\n    defw " + ",".join(map(str, offsets)) + "\n")
    earth_offsets = {
        "EARTH_FRAME0_OFFSET": earth_offset,
        "EARTH_ATTR0_OFFSET": earth_offset + len(earth_frame0),
        "EARTH_LOGO_OFFSET": earth_offset + len(earth_frame0) + len(earth_attr0),
        "EARTH_DELTA_OFFSET": earth_delta_offset,
        "EARTH_DELTA_SIZE": len(earth_deltas),
        "EARTH_PACKET_SIZE": earth_packet_size,
    }
    earth_block = (
        earth_frame0
        + earth_attr0
        + earth_logo
        + (b"\0" * earth_delta_pad)
        + earth_deltas
    )
    if platform == "next":
        earth_block = b""  # native globe resources live in their own NEX banks
        for name in EARTH_DAT_OFFSETS:
            del earth_offsets[name]  # Classic values would address logo/help bytes
    subprocess.check_call(
        [sys.executable, os.path.join(ROOT, "tools", "gen_whatsnew.py")],
        cwd=ROOT,
    )
    wn_logo_path = os.path.join(BUILD_DIR, "whatsnew_logo.bin")
    with open(wn_logo_path, "rb") as f:
        wn_logo = f.read()
    if not wn_logo:
        raise SystemExit("  [BPE ABORT] build/whatsnew_logo.bin is empty")
    wn_logo_offset = earth_offset + len(earth_block)
    earth_offsets["WN_LOGO_OFFSET"] = wn_logo_offset
    help_offset = wn_logo_offset + len(wn_logo)
    wire_block = b""
    if platform != "next":
        from wire_earth import write_dat_block
        wire_block, wire_patch_offsets = write_dat_block(BUILD_DIR, help_offset, compact=is_classic)
        help_offset += len(wire_block)  # Help must remain at EOF for its extent probe.
    with open(FONT_ALT_PATH, "rb") as f:
        font_alt = f.read()  # alternate startup font, chosen by font=1
    if len(font_alt) != FONT_PACKED_SIZE or font_alt[:3] != bytes(3):
        raise SystemExit(f"  [BPE ABORT] src/font_alt.bin must hold {FONT_PACKED_SIZE} packed bytes, blank space first")
    earth_offsets["FONT_ALT_OFFSET"] = help_offset
    help_offset += len(font_alt)

    # Step 4c: Patch overlay_api.h with actual help/Earth offsets
    ovl_api = os.path.join(ROOT, "overlay", "overlay_api.h")
    patch_overlay_api_offsets(ovl_api, help_offset, earth_offsets)
    patch_overlay_entry2_consts(
        os.path.join(ROOT, "overlay", "overlay_entry2.asm"), earth_offsets
    )
    patch_earth_render_consts(
        os.path.join(ROOT, "overlay", "earth_about_render.asm"), earth_offsets
    )

    # Step 5: Generate SPECTALK.DAT with dict + help segment padding
    dat_orig = os.path.join(ROOT, "src", "SPECTALK.DAT")
    with open(dat_orig, "rb") as f:
        orig = f.read()

    packed = bytearray(orig[SOURCE_FONT_OFFSET : SOURCE_FONT_OFFSET + SOURCE_FONT_SIZE])
    # Patch glyph slot 127 (DEL, not typeable by input) as display-only ñ.
    # Row patterns 6,C,A,A,A,A -> tilde row + compact 'n' body.
    n_tilde_off = (SPANISH_N_CODE - 32) * 3
    packed[n_tilde_off : n_tilde_off + 3] = SPANISH_N_PACKED
    packed += SPANISH_GLYPHS_PACKED

    header = packed
    themes_offset = SOURCE_FONT_OFFSET + SOURCE_FONT_SIZE
    header.extend(orig[themes_offset : themes_offset + THEME_RAW_SIZE])
    if is_classic:
        # This spare byte identifies a palette after swapping it into slot 0.
        for slot in range(4):
            header[len(header) - THEME_RAW_SIZE + slot * 25 + 20] = 0x40 | slot
    if platform == "next":
        # Next theme input rows: white ink on blue paper (attributes 6..8). The
        # overlay makes ULA paper 1 transparent and the Copper paints a deep
        # blue through the fallback colour (tools/next_banner.py GLASS).
        theme1 = len(header) - THEME_RAW_SIZE
        header[theme1 + 6 : theme1 + 9] = NEXT_THEME1_INPUT
    with open(HELP_TEXT_PATH, "rb") as f:
        help_text = f.read()  # tracked help text source

    padded, pages = build_help_index(help_text)
    write_help_index(padded, pages)

    dat_out = os.path.join(BUILD_DIR, "SPECTALK.DAT")
    data = bytes(header) + dict_bin + cat_block + cmd_block + earth_block + wn_logo + wire_block + font_alt + bytes(padded)
    if is_classic128:
        from wire_earth import write_128_plan
        write_128_plan(BUILD_DIR, wire_patch_offsets, len(data))
    if is_classic48:
        from dmc_dat_layout import write_partial_plan
        write_partial_plan(BUILD_DIR, len(data), wn_logo_offset + len(wn_logo),
                           earth_offsets["FONT_ALT_OFFSET"], cmd_defines["CMD_SYS_DAT"],
                           cmd_defines["CMD_DMC_CHUNKS"])
        write_file(os.path.join(BUILD_DIR, "dmc_dat_size.inc"),
                   f"DEFC DMC_DAT_EXPECTED_SIZE = {len(data)}\n")
    # A 128K prints catalog strings only from SPCTLK9's copy in banks 1/3/7,
    # which takes a DAT under 48 KiB.
    if is_classic128 and cat_block and len(data) >= 3 * 16384:
        raise SystemExit(f"[BPE ABORT] SPECTALK.DAT {len(data)}B: the 128K catalog copy needs < 49152B")
    if cmd_block and len(data) < (cmd_defines["CMD_SYS_DAT"] & 0xFF00) + cmd_defines["CMD_DMC_CHUNKS"] * cmd_defines["CMD_DMC_CHUNK"]:
        raise SystemExit("[BPE ABORT] SPECTALK.DAT ends inside the 48K command-table copy")
    with open(dat_out, "wb") as f:
        f.write(data)

    # Step 6: Install compressed files for compilation
    for f in SRC_FILES:
        install_transformed(os.path.join(bpe_final, f), os.path.join(ROOT, "src", f))
    install_transformed(
        os.path.join(bpe_src, "spectalk.h"), os.path.join(ROOT, "include", "spectalk.h")
    )
    install_transformed(dat_out, os.path.join(ROOT, "src", "SPECTALK.DAT"))
    write_file(os.path.join(BUILD_DIR, ".bpe-platform"), platform + "\n")

    # Report
    saved = content_bytes - compressed_bytes
    print(
        f"  BPE: {screen_count} strings, {len(dictionary)} tokens, "
        f"{content_bytes}B -> {compressed_bytes}B (-{saved}B), "
        f"catalog {cat_count} strings {len(cat_block)}B @{bpe_load_size}, "
        f"commands {len(cmd_block)}B, "
        f"Earth {len(earth_block)}B, "
        f"whatsnew logo {len(wn_logo)}B @{wn_logo_offset}, help @{help_offset}"
    )


def main(platform="classic"):
    prepare_backup()
    try:
        build_bpe(platform)
    except BaseException:
        try:
            restore_backup()
        except BaseException as restore_error:
            print(f"  [BPE ABORT] Automatic restore failed: {restore_error}", file=sys.stderr)
        raise


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restore", action="store_true")
    parser.add_argument("--platform", choices=("classic", "classic48", "classic128", "next", "spectranext"), default="classic")
    args = parser.parse_args()
    if args.restore:
        restore_backup()
        return
    main(args.platform)


if __name__ == "__main__":
    cli()
