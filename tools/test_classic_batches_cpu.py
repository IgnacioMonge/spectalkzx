"""Compare fresh Classic schedulers, independently of the old frame-wait test.

HOSTPYTHON tools/test_classic_batches_cpu.py CANDIDATE BASELINE --output FILE
The real parser, renderer, scroll and rb_push execute. UART is a resident stub;
an IM1 stand-in advances FRAMES during EI windows. Timing excludes contention,
physical CTS and main-loop work outside the linked receive-service boundary.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

from test_audit_fixes_cpu import jump, load, string
from test_theme_cpu import ALTO, LEGACY, fixture


def chat(i, text=None):
    if text is None:
        text = "abcde " * 16 + "abcd"
    return f":p!u@h PRIVMSG #test :seq={i:06d} {text}\r\n".encode("ascii")


class Probe:
    def __init__(self, folder):
        self.s, self.base = load(folder)
        s, m = self.s, self.base
        assert s["_ring_buffer"] == 0xF500
        assert "_next_uart_status" not in s and "_spxn_rom_hlcall" not in s
        lo, hi = s["font_lut"], s["_bpe_dict_end"]
        m[lo:hi] = (folder / "SPECTALK.DAT").read_bytes()[:hi - lo]
        call = lambda name: b"\xcd" + s[name].to_bytes(2, "little")
        end = m.find(call("_count_sync_tick"), s["_main"])
        parse_service = m.rfind(call("_process_irc_data"), end - 200, end)
        assert parse_service >= 0, "service boundary changed"
        old_branch = m.rfind(b"\x3a" + s["_deferred_wrap_active"].to_bytes(2, "little"),
                            parse_service - 32, parse_service)
        self.entry = old_branch if old_branch >= 0 else parse_service
        m[end] = 0xC9
        gate = (bytes.fromhex("3a785c21") + s["_last_frames_lo"].to_bytes(2, "little") +
                b"\xbe\xcc" + s["_frame_wait"].to_bytes(2, "little"))
        assert m.find(gate, s["_main"], end) >= 0, "existing frame-wait fix missing"
        self.gate = gate
        self.parse_call = m.find(call("_parse_irc_message"), s["_process_irc_data"])
        assert 0 <= self.parse_call - s["_process_irc_data"] < 1400

    def memory(self, lines=(), theme=1, timestamps=1, offset=0, ignores=()):
        s = self.s
        m = fixture(self.base, s, ALTO if theme == 4 else LEGACY[theme - 1], theme)
        for name, value in (("_irc_nick", "self"), ("_irc_server", "lab.test"),
                            ("_channels", "Server")):
            string(m, s[name], value)
        string(m, s["_channels"] + 32, "#test")
        m[s["_channels"] + 62] = 1
        m[s["_cur_chan_ptr"]:s["_cur_chan_ptr"] + 2] = (s["_channels"] + 32).to_bytes(2, "little")
        for name, value in (("_channel_count", 2), ("_current_channel_idx", 1),
                            ("_connection_state", 3), ("_main_line", 19),
                            ("_show_timestamps", timestamps), ("_time_hour", 12),
                            ("_time_minute", 30)):
            m[s[name]] = value
        m[s["_ignore_count"]] = len(ignores)
        for index, nick in enumerate(ignores):
            string(m, s["_ignore_list"] + index * 16, nick)
        data = b"".join(lines)
        assert len(data) < 2048
        for i, value in enumerate(data):
            m[s["_ring_buffer"] + ((offset + i) & 2047)] = value
        for name, value in (("_rb_head", (offset + len(data)) & 2047), ("_rb_tail", offset)):
            m[s[name]:s[name] + 2] = value.to_bytes(2, "little")
        return m

    def run(self, memory, *, once=False, key_after=255, arrivals=b"", gate=True):
        s, m = self.s, bytearray(memory)
        reader, row = s["_try_read_line_nodrain"], s["_deferred_wrap_step"]
        if self.base[reader:reader + 2] == b"\xed\x5b":
            reader_first, reader_rest = f"ld de,({s['_rb_tail']})", reader + 4
        else:
            assert self.base[reader] == 0x2A
            reader_first, reader_rest = f"ld hl,({s['_rx_pos']})", reader + 3
        assert self.base[row] == 0x3A
        jump(m, reader, 0x1440)
        jump(m, row, 0x1480)
        jump(m, s["_in_inkey"], 0x14C0)
        jump(m, s["_net_pump_rx"], 0x1500)
        jump(m, s["_net_send_byte"], 0x1540)
        jump(m, s["_force_disconnect"], 0x15E0)
        m[self.parse_call + 1:self.parse_call + 3] = (0x1580).to_bytes(2, "little")
        m[0x1400:0x1400 + len(self.gate) + 1] = self.gate + b"\xc9"
        m[0x38:0x44] = bytes.fromhex("e52a785c2322785ce1fbed4d")
        assert len(arrivals) <= 0x800
        m[0x2000:0x2000 + len(arrivals)] = arrivals
        body = f"""    ld hl,$3000
    ld ($1810),hl
    ld hl,$1a00
    ld ($1812),hl
    ld hl,$2800
    ld ($1814),hl
    ld hl,$2000
    ld ($1816),hl
pass:
    xor a
    ld ($1808),a
    ld ($1809),a
    ld ($180a),a
"""
        if arrivals:
            body += f"""    ld b,61
arrive:
    push bc
    ld hl,($1816)
    ld de,{0x2000 + len(arrivals)}
    or a
    sbc hl,de
    jr z,arrived
    add hl,de
    ld a,(hl)
    inc hl
    ld ($1816),hl
    ld l,a
    call {s['_rb_push']}
arrived:
    pop bc
    djnz arrive
"""
        if gate:
            body += "    call $1400\n"
        body += f"""    ld a,($5c78)
    ld ({s['_last_frames_lo']}),a
    call {self.entry}
    ld hl,$180b
    inc (hl)
    ld a,(hl)
    cp 240
    jp nc,0
    ld hl,($1812)
    ld de,({s['_rb_tail']})
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld a,($1808)
    ld (hl),a
    inc hl
    ld a,($1809)
    ld (hl),a
    inc hl
    ld a,({s['_last_frames_lo']})
    ld e,a
    ld a,($5c78)
    sub e
    ld (hl),a
    inc hl
    ld ($1812),hl
"""
        if not once:
            if arrivals:
                body += f"""    ld hl,($1816)
    ld de,{0x2000 + len(arrivals)}
    or a
    sbc hl,de
    jr nz,pass
"""
            body += f"""    ld a,({s['_deferred_wrap_active']})
    or a
    jr nz,pass
    ld hl,({s['_rb_head']})
    ld de,({s['_rb_tail']})
    or a
    sbc hl,de
    jr nz,pass
"""
        extra = f"""    defs $1440-$,0
    ld a,({s['_deferred_wrap_active']})
    or a
    jp nz,0
    push hl
    ld hl,$1809
    inc (hl)
    pop hl
    {reader_first}
    jp {reader_rest}
    defs $1480-$,0
    push af
    push hl
    ld hl,$1808
    inc (hl)
    pop hl
    pop af
    ld a,({s['_deferred_wrap_active']})
    jp {row + 3}
    defs $14c0-$,0
    ld a,($1808)
    cp {key_after}
    ld hl,0
    ret c
    ld hl,12
    ret
    defs $1500-$,0
    push hl
    ld hl,$180a
    inc (hl)
    pop hl
    ret
    defs $1540-$,0
    push af
    push de
    ld a,l
    ld de,($1814)
    ld (de),a
    inc de
    ld ($1814),de
    pop de
    pop af
    or a
    ret
    defs $1580-$,0
    push hl
    push de
    push af
    ld de,($1810)
copy_line:
    ld a,(hl)
    ld (de),a
    inc hl
    inc de
    or a
    jr nz,copy_line
    ld ($1810),de
    pop af
    pop de
    pop hl
    jp {s['_parse_irc_message']}
    defs $15e0-$,0
    xor a
    ld ({s['_connection_state']}),a
    ret
"""
        with tempfile.TemporaryDirectory(prefix="classic-batches-") as tmp:
            directory = Path(tmp)
            asm, binary = directory / "probe.asm", directory / "probe.bin"
            asm.write_text("    org $1000\n    di\n    ld sp,$ff58\n"
                           "    ld ix,$1234\n    ld iy,$5678\n" + body +
                           "    ld ($1800),sp\n    ld ($1802),ix\n    ld ($1804),iy\n"
                           "    ld a,i\n    jp po,disabled\n    jp 0\ndisabled:\n"
                           "    ld a,$a5\n    ld ($1806),a\n    jp 0\n" +
                           "    defs $1440-$,0\n" + extra)
            assembled = subprocess.run(["sjasmplus", "--nologo", "--dirbol", "--raw=" + str(binary), str(asm)],
                                       capture_output=True, text=True, timeout=30)
            assert assembled.returncode == 0, assembled.stdout + assembled.stderr
            code = binary.read_bytes()
            assert len(code) < 0x800
            m[0x1000:0x1000 + len(code)] = code
            m[0x1400:0x1400 + len(self.gate) + 1] = self.gate + b"\xc9"
            m[0x1800:0x2000] = bytes(0x800)
            (directory / "in.bin").write_bytes(m)
            result = subprocess.run(["z88dk-ticks", "-mz80", "-pc", "1000", "-start", "1000", "-end", "0",
                                     "-int", "70000", "-counter", "150000000", "-output", str(directory / "out.bin"),
                                     str(directory / "in.bin")], capture_output=True, text=True, timeout=60, check=True)
            out = bytearray((directory / "out.bin").read_bytes()[:65536])
        assert out[0x1800:0x1807] == bytes.fromhex("58ff34127856a5"), (
            "SP/IX/IY/DI or completion", out[0x1800:0x1820].hex(),
            [(key, out[s[key]]) for key in ("_connection_state", "_deferred_wrap_active", "_rx_overflow")],
            result.stdout[-400:])
        count = out[0x180b]
        trace = [dict(tail=int.from_bytes(out[0x1a00 + i * 5:0x1a02 + i * 5], "little"),
                      rows=out[0x1a02 + i * 5], reads=out[0x1a03 + i * 5],
                      serviced_frames=out[0x1a04 + i * 5]) for i in range(count)]
        log_end = int.from_bytes(out[0x1810:0x1812], "little")
        sent_end = int.from_bytes(out[0x1814:0x1816], "little")
        assert 0x3000 <= log_end <= 0x4000 and 0x2800 <= sent_end <= 0x3000, (hex(log_end), hex(sent_end))
        parsed = bytes(out[0x3000:log_end]).split(b"\0")[:-1]
        return out, dict(ticks=int(re.findall(r"\d+", result.stdout)[-1]), passes=count, trace=trace,
                         parsed=parsed, sent=bytes(out[0x2800:sent_end]))

    def profile(self, memory, *, busy=False, once=False, key_after=255, stack_fill=0xA5):
        """Uninstrumented linked phases with idle/always-ready UART callbacks.

        Phase costs are exclusive CPU T-states; no IRQ, contention or frame
        gate runs here. Breakpoints observe complete output after every step.
        """
        import z80

        cpu = z80.Z80Machine()
        cpu.memory[:] = memory
        m, s = cpu.memory, self.s
        stack_base, stack_end = 0xFD58, 0xFF58
        m[stack_base:stack_end] = bytes([stack_fill]) * (stack_end - stack_base)
        if busy:
            m[s["_uart_drain_limit"]] = 0
        phases = {s[name]: name[1:] for name in
                  ("_try_read_line_nodrain", "_parse_irc_message", "_deferred_wrap_step",
                   "_scroll_main_zone", "_net_pump_rx")}
        totals = {name: 0 for name in phases.values()}
        stack, parsed, screens = [], [], []
        selector = status_reads = received = 0
        budget, spent = 100_000_000, 0
        key_at = 0 if key_after == 0 else None
        key_yield = None
        max_pass = 0

        def word(address):
            return int.from_bytes(m[address:address + 2], "little")

        def now():
            return spent + budget - cpu.ticks_to_stop

        def input_port(port):
            nonlocal status_reads, received
            if port & 255 == 254:
                return 255
            assert port == 0xFD3B, hex(port)
            if selector == 0xC7:
                status_reads += 1
                return 128 if busy else 0
            assert selector == 0xC6
            received += 1
            return 10

        def output_port(port, value):
            nonlocal selector
            if port == 0xFC3B:
                selector = value
            else:
                assert port & 255 in (254, 251), (hex(port), value)

        cpu.set_input_callback(input_port)
        cpu.set_output_callback(output_port)
        stubs = {s["_in_inkey"], s["_net_send_byte"]}
        for address in phases.keys() | stubs | {0x1000}:
            cpu.set_breakpoint(address)
        for passes in range(1, 241):
            rows_this_pass = 0
            cpu.pc, cpu.sp, cpu.ix, cpu.iy = self.entry, 0xFF56, 0x1234, 0x5678
            cpu.iff1 = cpu.iff2 = 0
            cpu.ticks_to_stop = budget
            m[0xFF56:0xFF58] = b"\x00\x10"
            while True:
                pc = cpu.pc
                while stack and stack[-1][0] == pc:
                    _, phase, start, child = stack.pop()
                    elapsed = now() - start
                    totals[phase] += elapsed - child
                    if stack:
                        stack[-1][3] += elapsed
                    if phase == "deferred_wrap_step":
                        screens.append(bytes(m[0x4000:0x5b00]))
                        if key_at is None and rows_this_pass >= key_after:
                            key_at = now()
                    if pc not in phases.keys() | stubs | {0x1000} and not any(x[0] == pc for x in stack):
                        cpu.clear_breakpoint(pc)
                if pc == 0x1000:
                    break
                if pc in stubs:
                    if pc == s["_in_inkey"]:
                        cpu.hl = 12 if key_at is not None else 0
                    else:
                        cpu.f &= 254
                    cpu.pc, cpu.sp = word(cpu.sp), cpu.sp + 2
                    continue
                if pc in phases:
                    name = phases[pc]
                    if name == "try_read_line_nodrain":
                        assert not m[s["_deferred_wrap_active"]], "reader reused pending rx_line"
                    elif name == "parse_irc_message":
                        parsed.append(bytes(m[cpu.hl:]).split(b"\0", 1)[0])
                    elif name == "deferred_wrap_step":
                        rows_this_pass += 1
                    stack.append([word(cpu.sp), name, now(), 0])
                    cpu.set_breakpoint(stack[-1][0])
                    cpu.step_over_breakpoint()
                else:
                    events = cpu.run()
                    assert not events & cpu._TICKS_LIMIT_HIT, ("profile budget", hex(cpu.pc))
            assert not stack
            assert (cpu.sp, cpu.ix, cpu.iy, cpu.iff1, cpu.iff2) == (0xFF58, 0x1234, 0x5678, 0, 0)
            call_end = now()
            max_pass = max(max_pass, call_end - spent)
            if key_at is not None and key_yield is None:
                key_yield = call_end - key_at
            spent = call_end
            if once or (not m[s["_deferred_wrap_active"]] and word(s["_rb_head"]) == word(s["_rb_tail"])):
                break
        else:
            raise AssertionError("profile did not finish")
        first_write = next(i for i in range(stack_base, stack_end) if m[i] != stack_fill)
        return dict(cpu_tstates=spent, exclusive_tstates=totals, passes=passes,
                    stack_high_water_bytes=stack_end - first_write,
                    max_service_cpu_tstates=max_pass, key_to_service_yield_tstates=key_yield,
                    status_reads=status_reads, received=received), parsed, screens

    def frame_accounting(self):
        """Execute the actual main elapsed-frame update for every byte delta."""
        import z80

        s = self.s
        pattern = bytes.fromhex("3a785c4721") + s["_last_frames_lo"].to_bytes(2, "little") + bytes.fromhex("964f70")
        entry = self.base.find(pattern, s["_main"])
        stop = self.base.find(b"\x22" + s["_tick_accum"].to_bytes(2, "little"), entry) + 3
        assert s["_main"] < entry < stop < entry + 64
        for elapsed in range(256):
            cpu = z80.Z80Machine()
            cpu.memory[:] = self.base
            m = cpu.memory
            m[stop] = 0xC9
            previous, ticks = 250, 0xFFFA
            m[0x5C78], m[s["_last_frames_lo"]] = (previous + elapsed) & 255, previous
            m[s["_tick_accum"]:s["_tick_accum"] + 2] = ticks.to_bytes(2, "little")
            cpu.pc, cpu.sp, cpu.ix, cpu.iy = entry, 0xFF56, 0x1910, 0x5678
            cpu.iff1 = cpu.iff2 = 0
            m[0xFF56:0xFF58] = b"\x00\x10"
            cpu.set_breakpoint(0x1000)
            cpu.ticks_to_stop = 10000
            cpu.run()
            assert cpu.pc == 0x1000 and (cpu.sp, cpu.ix, cpu.iy, cpu.iff1, cpu.iff2) == (0xFF58, 0x1910, 0x5678, 0, 0)
            assert m[s["_last_frames_lo"]] == (previous + elapsed) & 255
            assert int.from_bytes(m[s["_tick_accum"]:s["_tick_accum"] + 2], "little") == (ticks + elapsed) & 65535


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("candidate", type=Path)
    ap.add_argument("baseline", type=Path)
    ap.add_argument("--output", type=Path)
    ap.add_argument("--baseline-only", action="store_true")
    ap.add_argument("--max-stack-growth", type=int, default=0,
                    help="Allowed measured stack growth in bytes (default: O1 alone adds none)")
    args = ap.parse_args()
    assert 0 <= args.max_stack_growth < 512
    assert (args.candidate / "SPECTALK.DAT").read_bytes() == (args.baseline / "SPECTALK.DAT").read_bytes()
    new, old = Probe(args.candidate), Probe(args.baseline)
    new.frame_accounting()
    old.frame_accounting()
    cases = {
        "wrapped": [chat(i) for i in range(12)],
        "short": [chat(i, "hello") for i in range(40)],
        "long_words": [chat(i, "x" * 450) for i in range(3)],
        "mixed": [line for i in range(8) for line in
                  (f":lab.test 372 self :- motd {i}\r\n".encode(), f"PING :check{i}\r\n".encode(), chat(i))],
    }
    report = {"max_stack_growth_bytes": args.max_stack_growth}
    for name, lines in cases.items():
        before, bt = old.run(old.memory(lines))
        after, at = new.run(new.memory(lines))
        expected = [line.rstrip(b"\r\n") for line in lines]
        assert at["parsed"] == bt["parsed"] == expected, (name, "lost/reordered message")
        assert at["sent"] == bt["sent"], (name, "PONG bytes")
        assert after[0x4000:0x5b00] == before[0x4000:0x5b00], (name, "pixels/attributes")
        assert max(t["rows"] for t in at["trace"]) <= 2
        if not args.baseline_only:
            # Inline short rows and control traffic may pay only the guard;
            # deferred-only workloads must still improve on current main.
            inline_only = not any(t["rows"] for t in bt["trace"])
            limit = bt["ticks"] * (1.001 if name == "mixed" or inline_only else 1)
            assert at["ticks"] < limit, (name, "cycle budget", bt["ticks"], at["ticks"])
        _, no_gate = old.run(old.memory(lines), gate=False)
        profile, parsed, screens = old.profile(old.memory(lines))
        complementary, _, _ = old.profile(old.memory(lines), stack_fill=0x5A)
        profile["stack_high_water_bytes"] = max(profile["stack_high_water_bytes"], complementary["stack_high_water_bytes"])
        assert parsed == expected
        report[name] = {"baseline_ticks": bt["ticks"], "candidate_ticks": at["ticks"],
                        "baseline_passes": bt["passes"], "candidate_passes": at["passes"],
                        "baseline_without_frame_gate_ticks": no_gate["ticks"], "baseline_profile": profile}
        if not args.baseline_only:
            candidate_profile, candidate_parsed, candidate_screens = new.profile(new.memory(lines))
            complementary, _, _ = new.profile(new.memory(lines), stack_fill=0x5A)
            candidate_profile["stack_high_water_bytes"] = max(candidate_profile["stack_high_water_bytes"], complementary["stack_high_water_bytes"])
            assert candidate_parsed == expected and candidate_screens == screens, (name, "per-step output order")
            growth = candidate_profile["stack_high_water_bytes"] - profile["stack_high_water_bytes"]
            assert growth <= args.max_stack_growth, (name, "stack grew", growth, args.max_stack_growth)
            assert candidate_profile["stack_high_water_bytes"] < 512, (name, "stack reserve exhausted")
            report[name]["stack_growth_bytes"] = growth
            report[name]["candidate_profile"] = candidate_profile
    combined = [line for i in range(6) for line in (
        chat(i, "hello").replace(b"hello", b"caf\xc3\xa9"),
        chat(i, "ignored").replace(b":p!", b":blocked!").replace(b"ignored", b"ignored caf\xc3\xa9"),
        chat(i, "\x0304short\x02 text"),
        chat(i), b"PING :combined\r\n")]
    for offset, key in ((0, 255), (2030, 255), (2030, 1)):
        results = []
        for probe in (old, new):
            memory = probe.memory(combined, offset=offset, ignores=("blocked",))
            out, trace = probe.run(memory, key_after=key)
            assert trace["parsed"] == [line.rstrip(b"\r\n") for line in combined]
            assert trace["sent"] == b"PONG lab.test :combined\r\n" * 6
            assert out[probe.s["_rx_overflow"]] == out[probe.s["_search_data_lost"]] == 0
            assert max(t["rows"] for t in trace["trace"]) <= (1 if key == 1 else 2)
            state = bytes(out[probe.s[name]] for name in
                          ("_main_line", "_main_col", "_last_ts_hour", "_last_ts_minute",
                           "_deferred_wrap_active", "_current_attr"))
            results.append((bytes(out[0x4000:0x5b00]), state))
        assert results[0] == results[1], ("combined fast/ignored/wrapped", offset, key)
    for probe in (old, new):
        _, inline = probe.run(probe.memory([chat(0, "hello")]))
        assert not any(t["rows"] for t in inline["trace"]), "short fixture missed inline fast row"
        ignored_memory = probe.memory([line.replace(b":p!", b":blocked!") for line in
                                       (chat(0, "hello"), chat(1, "\x0304short"))], ignores=("blocked",))
        ignored, trace = probe.run(ignored_memory)
        assert ignored[0x4000:0x5b00] == ignored_memory[0x4000:0x5b00], "ignored text rendered"
        assert not any(t["rows"] for t in trace["trace"])
    report["combined_ring_cases"] = 3
    for theme in range(1, 5):
        for timestamps in range(3):
            lines = cases["wrapped"]
            before, bt = old.run(old.memory(lines, theme, timestamps, offset=2030))
            after, at = new.run(new.memory(lines, theme, timestamps, offset=2030))
            assert at["parsed"] == bt["parsed"] == [line.rstrip(b"\r\n") for line in lines]
            assert after[0x4000:0x5b00] == before[0x4000:0x5b00], (theme, timestamps)
    for lines, key in (([chat(0)], 255), (cases["wrapped"], 0)):
        before, bt = old.run(old.memory(lines), key_after=key)
        after, at = new.run(new.memory(lines), key_after=key)
        assert at["trace"] == bt["trace"], ("low/key cadence", key)
        assert after[0x4000:0x5b00] == before[0x4000:0x5b00]
    if not args.baseline_only:
        _, trace = new.run(new.memory(cases["wrapped"]), key_after=1, once=True)
        assert trace["trace"][0]["rows"] == 1, "key arriving after first row must yield"
    for key in (0, 1):
        bp, _, _ = old.profile(old.memory(cases["wrapped"]), key_after=key)
        cp, _, _ = new.profile(new.memory(cases["wrapped"]), key_after=key)
        assert cp["key_to_service_yield_tstates"] <= bp["key_to_service_yield_tstates"] + 1000
        report["key_after_" + str(key)] = dict(baseline=bp, candidate=cp)
    _, before = old.run(old.memory([b"PING :x\r\n"] * 200), once=True)
    _, after = new.run(new.memory([b"PING :x\r\n"] * 200), once=True)
    assert after["parsed"] == before["parsed"], "one parser budget per service"
    assert after["trace"][0]["rows"] == 0
    for probe in (old, new):
        pending, _ = probe.run(probe.memory(cases["long_words"]), once=True)
        assert pending[probe.s["_deferred_wrap_active"]]
        pending[probe.s["_rb_tail"]:probe.s["_rb_tail"] + 2] = pending[probe.s["_rb_head"]:probe.s["_rb_head"] + 2]
        for modal, connected in ((0, 3), (0, 0), (1, 3)):
            m = bytearray(pending)
            m[probe.s["_overlay_mode"]], m[probe.s["_connection_state"]] = modal, connected
            out, trace = probe.run(m, once=True)
            assert not trace["parsed"], "pending rx_line overwritten"
            assert trace["trace"][0]["rows"] <= 1
            if modal:
                assert out[0x4000:0x5b00] == m[0x4000:0x5b00]
        for guard in ("_pagination_active", "_show_names_list", "_sw_active"):
            m = probe.memory(cases["long_words"])
            m, _ = probe.run(m, once=True)
            m[probe.s[guard]] = 1
            _, trace = probe.run(m, once=True)
            assert trace["trace"][0]["rows"] <= 1, (guard, "extra row in modal/paged flow")
    for probe in (old, new):
        lines = [chat(i, "fragmented") for i in range(35)]
        out, trace = probe.run(probe.memory(), arrivals=b"".join(lines))
        assert trace["parsed"] == [line.rstrip(b"\r\n") for line in lines]
        assert out[probe.s["_rx_overflow"]] == out[probe.s["_search_data_lost"]] == 0
        out, trace = probe.run(probe.memory([b"x" * 600 + b"\r\n", b"PING :after-overflow\r\n"]))
        assert trace["parsed"] == [b"PING :after-overflow"]
        assert trace["sent"] == b"PONG lab.test :after-overflow\r\n"
        busy, _, _ = probe.profile(probe.memory(cases["wrapped"]), busy=True, once=True)
        assert busy["status_reads"] >= 255 and busy["received"] >= 255, "real drain budget not exercised"
        report["busy_uart_" + ("baseline" if probe is old else "candidate")] = busy
        full, parsed, _ = probe.profile(probe.memory([b"\n" * 2047]), busy=True, once=True)
        assert full["status_reads"] == 1 and full["received"] == 0 and parsed == [], "full ring consumed UART byte"
        out, trace = probe.run(probe.memory([chat(0), b"CLOSED\r\n"]))
        assert trace["parsed"] == [chat(0).rstrip(b"\r\n")]
        assert out[probe.s["_closed_reported"]] == 1 and out[probe.s["_connection_state"]] == 0
        m = probe.memory(cases["wrapped"])
        m[0x5c78] = m[probe.s["_last_frames_lo"]] = 250
        out, trace = probe.run(m)
        assert sum(t["serviced_frames"] for t in trace["trace"]) > 6 and out[0x5c78] < 250, "FRAMES wrap not exercised"
    print(json.dumps(report, indent=2))
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(("BASELINE SELF-CHECK" if args.baseline_only else "CANDIDATE A/B") +
          " PASS: bounded rows, exact message order, pixels, keys, parser budget, rx_line, stack/ABI/DI")


if __name__ == "__main__":
    main()
