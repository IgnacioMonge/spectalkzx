"""Linked parser/query/SPCTLK7 regression: never reply to a shortened nick.

Firmware, UART and drawing are stubbed; real destination bytes and ABI checked.
"""
import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import abi, load, string
from test_audit_report_cpu import capture, execute, fixture, sender, sent
from test_autologin_cpu import overlay_entry, stub, target_kind


def text(memory, address):
    return bytes(memory[address:memory.index(0, address)])


def query(memory, symbols, slot, nick):
    address = symbols["_channels"] + 32 * slot
    string(memory, address, nick)
    memory[address + 30] = 3


def private_fixture(symbols, base):
    memory = fixture(symbols, base)
    stub(memory, symbols, ("_channel_context_banner", "_channel_context_drain_wrap",
                           "_set_border", "_deferred_wrap_start", "_notif_clear"), 0x43F0)
    memory[symbols["_notif_enabled"]] = 1
    return memory


def parse(memory, symbols, line, directory, cpu):
    string(memory, 0x5000, line)
    result = execute(memory, f"ld hl,$5000\ncall {symbols['_parse_irc_message']}",
                     "", directory, cpu)
    abi(result)
    return bytearray(result[:65536])


def reply(memory, symbols, folder, nick, directory, cpu):
    entry = overlay_entry(memory, folder, symbols, 6, 6)
    sender(memory, symbols)
    string(memory, symbols["_overlay_slot"], "secret")
    result = execute(memory, f"ld hl,$5500\nld ($4200),hl\ncall {entry}",
                     capture(symbols), directory, cpu)
    abi(result)
    expected = f"PRIVMSG {nick} :secret\r\n".encode() if nick else b""
    assert sent(result) == expected, (nick, sent(result))


def notification(memory, symbols, directory, cpu):
    nick = symbols["_notif_pm_nick"]
    result = execute(memory, f"ld hl,{nick}\ncall {symbols['_open_query']}",
                     "", directory, cpu)
    abi(result)
    return result


def interleaved(symbols, base, folder, directory, cpu):
    for full in (False, True):
        memory = private_fixture(symbols, base)
        query(memory, symbols, 1, "Bob")
        memory[symbols["_channel_count"]] = 2
        memory[symbols["_current_channel_idx"]] = 1
        memory[symbols["_cur_chan_ptr"]:symbols["_cur_chan_ptr"] + 2] = (symbols["_channels"] + 32).to_bytes(2, "little")
        if full:
            for slot in range(2, 6):
                query(memory, symbols, slot, f"query{slot}")
            memory[symbols["_channel_count"]] = 6
        memory = parse(memory, symbols, ":Bob!u@h PRIVMSG me :before", directory, cpu)
        # Count wrapped message bodies; the hidden action belongs in the notification.
        wrap = symbols["_deferred_wrap_start"]
        memory[wrap:wrap + 5] = bytes.fromhex("21 10 42 34 c9")
        memory[0x4210] = 0
        memory = parse(memory, symbols, ":Alice!u@h PRIVMSG me :\x01ACTION waves\x01", directory, cpu)
        assert memory[0x4210] == 0, "hidden action printed in the focused window"
        assert text(memory, symbols["_notif_pm_nick"]) == b"Alice", "hidden action lost its notification"
        reply(bytearray(memory), symbols, folder, "Alice", directory, cpu)
        memory = parse(memory, symbols, ":Bob!u@h PRIVMSG me :\x01ACTION smiles\x01", directory, cpu)
        assert memory[0x4210] == 1, "visible private action was not rendered"
        assert text(memory, symbols["_last_pm_nick"]) == b"Bob", "active PM lost latest sender"
        assert text(memory, symbols["_notif_pm_nick"]) == b"Alice", "active PM retargeted pending ENTER"
        reply(bytearray(memory), symbols, folder, "Bob", directory, cpu)
        if full:
            blocked = notification(bytearray(memory), symbols, directory, cpu)
            assert blocked[symbols["_current_channel_idx"]] == 1, "full ENTER changed destination"
        memory = parse(memory, symbols, ":aLiCe!u@h NICK :AliceRenamed", directory, cpu)
        assert text(memory, symbols["_last_pm_nick"]) == b"Bob", "unrelated last sender renamed"
        assert text(memory, symbols["_notif_pm_nick"]) == b"AliceRenamed"
        if full:
            # Synthetic free slot: the pending sender had no query when received.
            memory[symbols["_channels"] + 32 * 5 + 30] = 0
            memory[symbols["_channel_count"]] = 5
        opened = notification(memory, symbols, directory, cpu)
        address = int.from_bytes(opened[symbols["_cur_chan_ptr"]:symbols["_cur_chan_ptr"] + 2], "little")
        assert text(opened, address) == b"AliceRenamed", "ENTER lost pending sender identity"


def renames(symbols, base, folder, directory, cpu):
    for active in (False, True):
        for supported in (False, True):
            memory = private_fixture(symbols, base)
            query(memory, symbols, 1, "Alice")
            query(memory, symbols, 2, "Bob")
            memory[symbols["_channel_count"]] = 3
            current = 1 if active else 2
            memory[symbols["_current_channel_idx"]] = current
            memory[symbols["_cur_chan_ptr"]:symbols["_cur_chan_ptr"] + 2] = (symbols["_channels"] + 32 * current).to_bytes(2, "little")
            # A previous query must not become the send target when Alice closes.
            memory[symbols["_nav_history"]] = 2
            memory[symbols["_nav_hist_ptr"]] = 1
            for name in ("_last_pm_nick", "_notif_pm_nick"):
                string(memory, symbols[name], "Alice")
            new_nick = "Renamed" + "n" * (14 if supported else 15)
            result = parse(memory, symbols, f":aLiCe!u@h NICK :{new_nick}", directory, cpu)
            expected = new_nick.encode() if supported else b""
            for name in ("_last_pm_nick", "_notif_pm_nick"):
                assert text(result, symbols[name]) == expected, (name, active, supported)
            if supported:
                assert text(result, symbols["_channels"] + 32) == expected
                opened = notification(bytearray(result), symbols, directory, cpu)
                assert opened[symbols["_current_channel_idx"]] == 1
            else:
                assert result[symbols["_channel_count"]] == 2
                assert result[symbols["_current_channel_idx"]] == (0 if active else 1)
                assert text(result, symbols["_channels"] + 32) == b"Bob"
            reply(result, symbols, folder, new_nick if supported else "", directory, cpu)


def reserved_renames(symbols, base, directory, cpu):
    memory = parse(private_fixture(symbols, base), symbols, ":!u@h NICK :someone", directory, cpu)
    assert not text(memory, symbols["_last_pm_nick"]) and not text(memory, symbols["_notif_pm_nick"])
    for nick in ("NickServ", "ChanServ", "Global", "irc.test"):
        memory = private_fixture(symbols, base)
        result = parse(memory, symbols, f":{nick}!u@h NICK :renamed", directory, cpu)
        assert text(result, symbols["_channels"]) == b"Server", "NICK changed status slot"
        assert result[symbols["_channel_count"]] == 1

    # A real query can pass through a reserved name, even matching status text.
    memory = private_fixture(symbols, base)
    query(memory, symbols, 1, "Alice")
    memory[symbols["_channel_count"]] = 2
    string(memory, symbols["_channels"], "NickServ")
    previous = "Alice"
    for nick in ("NickServ", "irc.test", "AliceAgain"):
        memory = parse(memory, symbols, f":{previous}!u@h NICK :{nick}", directory, cpu)
        assert text(memory, symbols["_channels"] + 32) == nick.encode(), "query rename chain lost"
        assert text(memory, symbols["_channels"]) == b"NickServ", "query rename changed status slot"
        previous = nick


def inline_pm(symbols, base, directory, cpu):
    memory = private_fixture(symbols, base)
    memory = parse(memory, symbols, ":Bob!u@h PRIVMSG me :before", directory, cpu)
    memory[symbols["_notif_enabled"]] = 0
    result = parse(memory, symbols, ":Alice!u@h PRIVMSG me :hello", directory, cpu)
    assert text(result, symbols["_last_pm_nick"]) == b"Alice"
    assert text(result, symbols["_notif_pm_nick"]) == b"Bob", "inline PM retargeted pending ENTER"
    result = execute(result, f"call {symbols['_notif_cancel_current']}", "", directory, cpu)
    abi(result)
    assert text(result, symbols["_notif_pm_nick"]) == b"", "cancel retained ENTER identity"
    assert text(result, symbols["_last_pm_nick"]) == b"Alice", "cancel lost /reply identity"


def away_actions(symbols, base, directory, cpu):
    for body, expected in (("\x01ACTION waves\x01", b""), ("hello", b"NOTICE Alice :away\r\n")):
        memory = private_fixture(symbols, base)
        sender(memory, symbols)
        memory[symbols["_irc_is_away"]] = 1
        string(memory, symbols["_away_message"], "away")
        string(memory, 0x5000, ":Alice!u@h PRIVMSG me :" + body)
        result = execute(memory, f"ld hl,$5500\nld ($4200),hl\nld hl,$5000\ncall {symbols['_parse_irc_message']}",
                         capture(symbols), directory, cpu)
        abi(result)
        assert sent(result) == expected, ("away", body, sent(result))


def manual_query(symbols, base, directory, cpu):
    memory = private_fixture(symbols, base)
    for nick, slot in (("Alice", 1), ("Bob", 2), ("Alice", 1)):
        string(memory, 0x5000, "/query " + nick)
        result = execute(memory, f"ld hl,$5000\ncall {symbols['_parse_user_input']}",
                         "", directory, cpu)
        abi(result)
        assert result[symbols["_current_channel_idx"]] == slot, nick
        assert text(result, symbols["_channels"] + slot * 32) == nick.encode()
        memory = bytearray(result[:65536])


def check(folder):
    symbols, base = load(folder)
    cpu = "z80n" if target_kind(symbols) == "next" else "z80"
    with tempfile.TemporaryDirectory(prefix="private-reply-") as temporary:
        directory = Path(temporary)
        for length in (16, 17, 18, 21, 22, 30, 255, 256, 257):
            for full in (False, True):
                nick = "n" * length
                valid = length <= 21
                memory = private_fixture(symbols, base)
                sender(memory, symbols)
                memory[symbols["_notif_enabled"]] = 1
                string(memory, symbols["_last_pm_nick"], "previous-sender")
                canary = symbols["_last_pm_nick"] + 22
                if target_kind(symbols) == "spectranext":
                    memory[canary:canary + 2] = b"!\xa5"
                if full:
                    for slot in range(1, 6):
                        address = symbols["_channels"] + 32 * slot
                        string(memory, address, f"query{slot}")
                        memory[address + 30] = 3
                    memory[symbols["_channel_count"]] = 6
                string(memory, 0x5000, f":{nick}!u@h PRIVMSG me :hello")
                result = execute(memory, f"""ld hl,$5500
    ld ($4200),hl
    ld hl,$5000
    call {symbols['_parse_irc_message']}""", capture(symbols), directory, cpu)
                abi(result)
                start = symbols["_last_pm_nick"]
                saved = bytes(result[start:result.index(0, start)])
                assert saved == (nick.encode() if valid else b""), (length, full, saved)
                if target_kind(symbols) == "spectranext":
                    assert result[canary:canary + 2] == b"!\xa5", "Printer tail overwritten"
                count = 6 if full else 1 + valid
                assert result[symbols["_channel_count"]] == count, "truncated query created"
                if valid and not full:
                    query = symbols["_channels"] + 32
                    assert result[query:query + length + 1] == nick.encode() + b"\0"

                assert text(result, symbols["_notif_pm_nick"]) == (nick.encode() if valid else b"")
                if valid:
                    enter = notification(bytearray(result[:65536]), symbols, directory, cpu)
                    assert enter[symbols["_current_channel_idx"]] == (0 if full else 1)

                memory = bytearray(result[:65536])
                entry = overlay_entry(memory, folder, symbols, 6, 6)
                string(memory, symbols["_overlay_slot"], "secret")
                reply = execute(memory, f"ld hl,$5500\nld ($4200),hl\ncall {entry}",
                                capture(symbols), directory, cpu)
                abi(reply)
                expected = f"PRIVMSG {nick} :secret\r\n".encode() if valid else b""
                assert sent(reply) == expected, (length, full, sent(reply))
        interleaved(symbols, base, folder, directory, cpu)
        renames(symbols, base, folder, directory, cpu)
        reserved_renames(symbols, base, directory, cpu)
        inline_pm(symbols, base, directory, cpu)
        away_actions(symbols, base, directory, cpu)
        manual_query(symbols, base, directory, cpu)
    print(f"{target_kind(symbols)}: PM reply/ENTER identities, active/inactive PMs, full slots, peer renames and overlong invalidation; ABI OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    check(parser.parse_args().folder)
