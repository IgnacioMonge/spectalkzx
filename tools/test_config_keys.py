#!/usr/bin/env python3
"""Keep config-key order, ASCII spellings, and overlay placement aligned."""

import re
from pathlib import Path
from gen_overlay_defs import REQUIRED_VARIABLES


ROOT = Path(__file__).resolve().parent.parent
EXPECTED = [
    ("CFGK_NICK", "K_NICK"),
    ("CFGK_NKPASS", "K_NKPASS"),
    ("CFGK_NCOLOR", "K_NCOLOR"),
    ("CFGK_NICKSERV", "K_NICKSERV"),
    ("CFGK_SERVER", "K_SERVER"),
    ("CFGK_PORT", "K_PORT"),
    ("CFGK_PASS", "K_PASS"),
    ("CFGK_THEME", "K_THEME"),
    ("CFGK_AUTOJOIN", "K_AUTOJOIN"),
    ("CFGK_AUTOCONN", "K_AUTOCONN"),
    ("CFGK_AUTOAWAY", "K_AUTOAWAY"),
    ("CFGK_FRIENDS", "K_FRIENDS"),
    ("CFGK_IGNORES", "K_IGNORES"),
    ("CFGK_CHANNELS", "K_CHANNELS"),
    ("CFGK_COUNTSYNC", "K_COUNTSYNC"),
    ("CFGK_BEEP", "K_BEEP"),
    ("CFGK_CLICK", "K_CLICK"),
    ("CFGK_TRAFFIC", "K_TRAFFIC"),
    ("CFGK_TS", "K_TS"),
    ("CFGK_TZ", "K_TZ"),
    ("CFGK_TZLAST", "K_TZLAST"),
    ("CFGK_DIVIDER", "K_DIVIDER"),
    ("CFGK_NOTIF", "K_NOTIF"),
    ("CFGK_AUTHCMD", "K_AUTHCMD"),
    ("CFGK_BOOKMARK", "K_BOOKMARK"),
    ("CFGK_FONT", "K_FONT"),
]

SPELLINGS = [
    "nick=", "nickpass=", "nickcolor=", "nickserv=", "server=", "port=",
    "pass=", "theme=", "autojoin=", "autoconnect=", "autoaway=", "friends=",
    "ignores=", "channels=", "countsync=", "beep=", "click=", "traffic=",
    "timestamps=", "tz=", "tzlast=", "divider=", "notif=", "authcmd=",
    "bookmark=", "font=",
]
RELOCATED = {
    "K_PORT", "K_THEME", "K_CHANNELS", "K_FONT", "K_TZLAST", "K_FRIENDS",
    "K_IGNORES", "K_AUTOCONN", "K_AUTOJOIN", "K_NCOLOR", "K_TRAFFIC",
    "K_DIVIDER", "K_NOTIF", "K_BEEP", "K_CLICK", "K_COUNTSYNC", "K_TS",
}


def key_constants(source):
    return dict(re.findall(r'(?:static )?const char (K_[A-Z]+)\[\]\s*=\s*"([^"]+)";', source))


def main():
    source = (ROOT / "src" / "config_apply.c").read_text(encoding="utf-8")
    constants_source = (ROOT / "src" / "user_cmds.c").read_text(encoding="utf-8")
    overlay_source = (ROOT / "overlay" / "config_keys.h").read_text(encoding="utf-8")

    enum_block = re.search(r"enum\s*\{([^}]*(?:CFGK_NICK)[^}]*)\};", source, re.S).group(1)
    enum_names = re.findall(r"\bCFGK_[A-Z]+\b", enum_block)
    table_block = re.search(r"cfg_key_table:(.*?)__endasm", source, re.S).group(1)
    table_names = re.findall(r"\b_K_[A-Z]+\b", table_block)

    assert enum_names == [enum for enum, _ in EXPECTED]
    assert table_names == ["_" + symbol for _, symbol in EXPECTED]

    constants = key_constants(constants_source)
    overlay_constants = dict(re.findall(r'CFG_(?:ASM_)?KEY\((K_[A-Z]+), "([^"]+)"\);',
                                        overlay_source))
    assert set(overlay_constants) == RELOCATED
    assert not (set(constants) & RELOCATED)
    assert "config_keys.h" not in constants_source
    assert RELOCATED.isdisjoint(name.removeprefix("_") for name in REQUIRED_VARIABLES)
    constants.update(overlay_constants)
    keys = [constants[symbol] for _, symbol in EXPECTED]
    assert keys == SPELLINGS
    assert len(keys) == len(EXPECTED) and len(set(keys)) == len(EXPECTED)
    assert all(key.endswith("=") for key in keys)

    def key_id(candidate):
        try:
            return [key[:-1] for key in keys].index(candidate)
        except ValueError:
            return 255

    assert [key_id(key[:-1]) for key in keys] == list(range(len(EXPECTED)))
    for collision in ("nifty", "nickpassx", "server_backup", "portal",
                      "autoconnected", "friends2", "ignores2", "tzx", "notify", "bookmarks", "fonts"):
        assert key_id(collision) == 255

    print("Config key table check OK")


if __name__ == "__main__":
    main()
