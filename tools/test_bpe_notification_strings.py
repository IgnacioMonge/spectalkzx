#!/usr/bin/env python3
"""Keep raw notification-builder fragments out of the BPE allowlist."""

from pathlib import Path

import bpe_build


ROOT = Path(__file__).resolve().parents[1]
RAW_NOTIFICATION_CONSTANTS = {
    "S_ASTERISK",
    "S_CHANNEL_WORD",
    "S_COLON_SP",
    "S_DISCONN",
    "S_IN_SP",
    "S_MODE_SP_SCR",
    "S_QUIT_SUFFIX",
    "S_SP_PAREN",
}


def main():
    handlers = (ROOT / "src" / "irc_handlers.c").read_text(encoding="utf-8")
    assert RAW_NOTIFICATION_CONSTANTS.isdisjoint(bpe_build.SAFE_CONSTANTS)
    assert all(name in handlers for name in RAW_NOTIFICATION_CONSTANTS)

    sample = " ".join(sorted(RAW_NOTIFICATION_CONSTANTS | {"S_APPNAME", "S_COPYRIGHT"}))
    patched = bpe_build.apply_sb_renames(sample)
    assert all(name in patched for name in RAW_NOTIFICATION_CONSTANTS)
    assert "SB_COPYRIGHT" in patched
    assert "SB_APPNAME" not in patched  # SPCTLK2 draws it with the raw ikkle font
    consumers = [*ROOT.glob("asm/**/*.asm"), ROOT / "src" / "spectalk_copt.rul"]
    consumer_text = "\n".join(path.read_text(encoding="utf-8") for path in consumers)
    assert all("_SB_" + name[2:] not in consumer_text for name in RAW_NOTIFICATION_CONSTANTS)
    assert "_S_COLON_SP" in consumer_text
    # Every compressed status constant has a use, and none feeds nb(), which
    # copies bytes raw: h_mode() passes "(unknown)" to it as a plain literal.
    commands = (ROOT / "src" / "user_cmds.c").read_text(encoding="utf-8")
    for symbol, literal, context in bpe_build.SB_CONSTANTS:
        assert context in commands, (symbol, "compressed constant without a use")
        assert literal != "(unknown)", (symbol, "nb() text must not be compressed")
    patched_commands = bpe_build.patch_user_cmds_c(commands)
    for variable in ("err", "abort_msg"):
        assert f'{variable} = "Banned";' in commands
        assert f"{variable} = SB_BANNED;" in patched_commands
    assert 'mode_text = "(unknown)";' in handlers and "nb(mode_text);" in handlers
    assert bpe_build.patch_irc_handlers_c(handlers) == handlers
    print("BPE notification boundary: raw fragments stay ASCII; render-only constants compress")


if __name__ == "__main__":
    main()
