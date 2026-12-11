"""Cold-message catalog for SPECTALK.DAT.

Cold screen-only strings leave the resident image.  Each call site keeps its
3-byte ``ld hl,nn``, but nn is the string's SPECTALK.DAT offset, always below
CAT_LIMIT.  main_puts/main_print treat a string pointer below CAT_LIMIT as a
catalog reference and fetch the BPE-compressed bytes into cat_buf
(asm/spectalk_asm/50_main_output.asm), on every target: an overlay copies the
block to RAM at startup (Classic, Spectranext) or the DAT is already in RAM.

Two kinds of entry, chosen per call site:
- BPE: strings that reach the screen only through main_puts/main_print (the
  BPE screen-only literals) plus the audited SB_ constants those printers use
  directly. Stored compressed.
- Raw: literals passed straight to the notification builders nb/nb_init (also
  through notify2's first and notify3's arguments), to notify and to prompt_yn
  (main_puts). nb, notify and main_puts resolve the reference with cat_get;
  notif_draw has no BPE decoder, so these stay uncompressed.
Per-event IRC handlers (hot paths) and pagination_pause, which runs while
main_puts may still be printing cat_buf, keep their strings resident.
"""

import os
import re

CAT_LIMIT = 0x0800          # main_puts: H < 0x08 is a catalog reference
CAT_MAX = 40                # bytes fetched per reference, NUL included

BPE_FILES = ("spectalk.c", "irc_handlers.c", "user_cmds.c")

# Handlers run once per incoming IRC event: their strings stay resident.
HOT_FUNCS = {
    ("irc_handlers.c", "h_nick"),
    ("irc_handlers.c", "h_privmsg_notice"),
    ("irc_handlers.c", "h_part"),
    ("irc_handlers.c", "h_kill"),
    ("irc_handlers.c", "h_default_cmd"),
}

# Call -> argument positions whose literal may be a raw catalog reference
# (None: any position).
RAW_CALLS = {"nb": None, "nb_init": None, "notify": (0,), "notify2": (0,),
             "notify3": None, "prompt_yn": None}
RESIDENT_FUNCS = HOT_FUNCS | {("spectalk.c", "pagination_pause")}

# Classic and Spectranext may start without a RAM copy of the catalog.
# Keep prompts, their timeout and the startup retry loop readable in that case.
RESIDENT_CONSTANTS = {"SB_INIT_DOTS", "SB_FAIL"}
RESIDENT_TEXT = {" Timeout!", "Press any key to retry..."}

# SB_ constants whose every use is a direct main_puts/main_print family
# argument (or abort_msg -> ui_err) outside the per-event handlers.
# Classic copyright lives in its startup overlay; other targets retain it.
CAT_CONSTANTS = (
    "SB_NOTCONN", "SB_FAIL", "SB_NOTSET", "SB_MAXWIN",
    "SB_TIMEOUT", "SB_NOWIN", "SB_MUST_CHAN", "SB_EMPTY_PAT",
    "SB_CONN_REFUSED", "SB_INIT_DOTS", "SB_NICK_INUSE", "SB_USAGE_MSG",
    "SB_ABORTED", "SB_INVALID_NICK", "SB_AUTH_FAILED", "SB_BANNED",
    "SB_SERVER_ERR", "SB_CONN_LOST", "SB_DNS_FAILED", "SB_CONNECT_ERROR",
    "SB_CIPMODE_FAIL", "SB_NO_PROMPT",
)

_COND_RE = re.compile(r"([\w\[\]]+(?:\s*[=!]=\s*\w+)?)\s*\?\s*CAT_REF\((0x[0-9A-F]+)\)\s*:\s*CAT_REF\((0x[0-9A-F]+)\)")
_FUNC_RE = re.compile(r"^(?:static\s+)?(?:inline\s+)?[A-Za-z_][\w\s\*]*?\b(\w+)\s*\(")


def mm_window(*names):
    """(DAT offset, size) that SPCTLK8 copies to divMMC bank 14 (memory_map.h),
    or the pair of constants named instead (the Spectranext page copy)."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "include", "memory_map.h")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    return tuple(int(re.search(r"^#define %s\s+(0x[0-9A-Fa-f]+)" % name, text, re.M)[1], 16)
                 for name in (names or ("MM_DMC_CAT_DAT", "MM_DMC_CAT_SIZE")))


def enclosing_functions(path):
    """Line index -> name of the function whose body starts above it."""
    names, current = [], "?"
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line[:1] not in (" ", "\t", "#", "/", "{", "}", "\n") and \
                    not line.rstrip().endswith(";"):
                m = _FUNC_RE.match(line)
                if m:
                    current = m.group(1)
            names.append(current)
    return names


def call_argument(line, literal):
    """(callee, argument index) of the call whose argument list holds literal."""
    col = line.find(literal)
    depth, commas = 0, 0
    for i in range(col - 1, -1, -1):
        c = line[i]
        if c == ")":
            depth += 1
        elif c == "(":
            if depth == 0:
                m = re.search(r"(\w+)\s*$", line[:i])
                return (m.group(1) if m else None), commas
            depth -= 1
        elif c == "," and depth == 0:
            commas += 1
    return None, 0


def select(strings, src_dir, platform="classic"):
    """Return (kind, string) catalog candidates: 'bpe' or 'raw'."""
    funcs = {f: enclosing_functions(os.path.join(src_dir, f)) for f in BPE_FILES}
    optional_catalog = platform in ("classic", "classic48", "classic128", "spectranext")
    chosen = []
    for s in strings:
        ctx = s["context"]
        if ctx.startswith("CONST:"):
            if s["screen_only"] and ctx[6:] in CAT_CONSTANTS and \
                    not (optional_catalog and ctx[6:] in RESIDENT_CONSTANTS):
                chosen.append(("bpe", s))
            continue
        if (s["file"], funcs[s["file"]][s["line"] - 1]) in RESIDENT_FUNCS:
            continue
        if optional_catalog and s["decoded"] in RESIDENT_TEXT:
            continue
        if s["screen_only"]:
            chosen.append(("bpe", s))
            continue
        callee, arg = call_argument(s["full_line"], '"' + s["raw"] + '"')
        if callee in RAW_CALLS and (RAW_CALLS[callee] is None or arg in RAW_CALLS[callee]) \
                and not (optional_catalog and callee == "prompt_yn") \
                and all(ord(c) < 0x80 for c in s["decoded"]):
            chosen.append(("raw", s))
    return chosen


def encode_c(raw_bytes):
    from bpe_compress import encode_bytes_as_c_string
    return encode_bytes_as_c_string(raw_bytes)


def build(strings, dictionary, src_dir, final_dir, base_offset, platform="classic"):
    """Rewrite final sources/header for the catalog; return the DAT block."""
    from bpe_compress import compress_string_bytes

    chosen = select(strings, src_dir, platform)
    block = bytearray()
    offsets = {}                # (kind, decoded text) -> DAT offset (deduplicated)
    for kind, s in chosen:
        key = (kind, s["decoded"])
        if key in offsets:
            continue
        if kind == "bpe":
            data = bytes(compress_string_bytes(s["decoded"], dictionary)) + b"\0"
        else:
            data = s["decoded"].encode("ascii") + b"\0"
        if len(data) > CAT_MAX:
            continue            # too long for cat_buf: stays resident
        offsets[key] = base_offset + len(block)
        block += data
    # The 48K copy in divMMC bank 14 covers MM_DMC_CAT_DAT..+MM_DMC_CAT_SIZE.
    window = mm_window()
    if not (window[0] <= base_offset and base_offset + len(block) <= min(sum(window), CAT_LIMIT)):
        raise SystemExit("[BPE ABORT] message catalog outside the bank-14 window")
    # Manifest for tools/test_msg_catalog_cpu.py: DAT offset and plain text.
    with open(os.path.join(os.path.dirname(final_dir), "msg_catalog.tsv"), "w",
              encoding="utf-8") as f:
        for (kind, text), offset in offsets.items():
            f.write("%d\t%s\t%s\n" % (offset, kind, text.encode("unicode_escape").decode("ascii")))

    by_file = {}
    consts = {}
    for kind, s in chosen:
        key = (kind, s["decoded"])
        if key not in offsets:
            continue
        ref = "CAT_REF(0x%04X)" % offsets[key]
        if s["context"].startswith("CONST:"):
            consts[s["context"][6:]] = ref
        else:
            if kind == "bpe":
                lit = '"' + encode_c(bytes(compress_string_bytes(s["decoded"], dictionary))) + '"'
            else:
                lit = '"' + s["raw"] + '"'
            by_file.setdefault(s["file"], []).append((s["line"], lit, ref))

    for fname in BPE_FILES:
        path = os.path.join(final_dir, fname)
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        for line_no, lit, ref in by_file.get(fname, ()):
            text = lines[line_no - 1]
            if lit not in text:
                raise SystemExit(f"[BPE ABORT] catalog literal not found: {fname}:{line_no}")
            lines[line_no - 1] = text.replace(lit, ref, 1)
        out = []
        for text in lines:
            # SDCC warns on `c ? (const char *)a : (const char *)b`.
            text = _COND_RE.sub(r"CAT_REF(\1 ? \2 : \3)", text)
            m = re.match(r"\s*(?:extern\s+)?const char (SB_\w+)\[\]", text)
            if m and m.group(1) in consts:
                continue        # definition / local extern: the header macro replaces it
            out.append(text)
        with open(path, "w", encoding="utf-8") as f:
            f.writelines(out)

    return bytes(block), consts, len(offsets)


def patch_header(content, consts):
    content = content.replace(
        "extern const char S_AUTOAWAY[];",
        "#define CAT_REF(o) ((const char *)(o))\nextern const char S_AUTOAWAY[];",
        1,
    )
    for name, ref in consts.items():
        pattern = re.compile(r"^extern const char " + name + r"\[\];.*$", re.M)
        content, n = pattern.subn("#define %s %s" % (name, ref), content)
        if n != 1:
            raise SystemExit(f"[BPE ABORT] catalog constant without declaration: {name}")
    return content
