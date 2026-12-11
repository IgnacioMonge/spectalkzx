#!/usr/bin/env python3
"""Boot the actual TAP in ZEsarUX; check pixels, rotation, pause, step and exit.

ZXESPEMU=/path/to/ZXESPEmu /usr/bin/python3 tools/test_mockup_wireframe.py
Uses the installed emulator/protocol helpers, never an app launcher.
"""
import json
import os
import hashlib
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

from PIL import Image
import mockup_wireframe as m

sys.path.insert(0, os.environ["ZXESPEMU"])
import run as zr


def main():
    out = m.OUT
    symbols = {k: int(v, 16) for k, v in re.findall(
        r"^(\w+)\s*= \$([\dA-F]+)", (out/"wireframe.map").read_text(), re.M)}
    frames = (out/"frames.bin").read_bytes()
    base = (out/"about.scr").read_bytes()
    port = zr.free_tcp_port()
    cmd = [str(zr.EMULATOR), "--noconfigfile", "--machine", "48k", "--vo", "null",
           "--ao", "null", "--disablefooter", "--nowelcomemessage", "--no-saveconf-on-exit",
           "--enable-remoteprotocol", "--remoteprotocol-port", str(port),
           "--remoteprotocol-prompt", "ZXESP", str(out/"WireGlobe.tap")]
    with (out/"emulator.log").open("wb") as log:
        emu = subprocess.Popen(cmd, cwd=zr.RESOURCES, stdout=log, stderr=subprocess.STDOUT)
        connection = None
        try:
            deadline = time.monotonic()+15
            while time.monotonic() < deadline:
                try:
                    connection = socket.create_connection(("127.0.0.1", port), timeout=3)
                    zr.read_zrcp_prompt(connection)
                    break
                except OSError:
                    time.sleep(.2)
            assert connection is not None, "ZRCP unavailable"

            def command(s):
                return zr.zrcp_send(connection, s).decode("latin1")

            def memory(address, size):
                return bytes.fromhex(command(f"read-memory {address} {size}").splitlines()[0])

            def state():
                pointer = int.from_bytes(memory(symbols["frame_ptr"], 2), "little")
                delta = pointer-symbols["frame_table"]
                assert 0 <= delta < 48*4 and delta % 4 == 0, pointer
                return delta//4

            def key(code):
                command(f"send-keys-ascii 150 {code}")
                time.sleep(.4)

            def capture(n):
                path = out/f"frame-{n:02d}.scr"
                command(f"save-screen {path}")
                scr = path.read_bytes()
                expected = bytearray(base)
                for y in range(80):
                    a = m.address(m.X, m.Y+y)
                    expected[a:a+10] = frames[n*800+y*10:n*800+(y+1)*10]
                assert scr == expected, f"frame {n}: screen mismatch"
                return m.preview(scr)

            # TAP loading must reach the real machine-code loop without PC injection.
            deadline = time.monotonic()+20
            while time.monotonic() < deadline:
                if memory(symbols["frame_buffer"]-8, 8) == (out/"wireframe.bin").read_bytes()[-8:]:
                    try:
                        state()
                        break
                    except AssertionError:
                        pass
                time.sleep(.2)
            else:
                raise AssertionError("TAP did not boot")
            # Observe live progression for more than a complete rotation.
            observed = []
            started = time.monotonic()
            deadline = started+3.0
            while time.monotonic() < deadline:
                n = state()
                if not observed or n != observed[-1]:
                    observed.append(n)
                time.sleep(.008)
            assert len(observed) >= 70, observed
            assert all(b == (a+1) % 48 for a, b in zip(observed, observed[1:])), observed
            print(f"Boot and live rotation PASS ({len(observed)-1} transitions)", flush=True)
            key(32)
            assert memory(symbols["paused"], 1) == b"\1"
            n = state()
            time.sleep(.5)
            assert state() == n, "pause moved"
            images = {}
            for _ in range(48):
                images[n] = capture(n)
                key(ord("m"))
                expected = (n+1) % 48
                n = state()
                assert n == expected, (n, expected)
            assert len(images) == 48
            print("48 exact screen comparisons, pause, single step and wrap PASS", flush=True)
            key(32)
            assert memory(symbols["paused"], 1) == b"\0"
            before = state()
            time.sleep(.3)
            assert state() != before, "resume stalled"
            key(ord("q"))
            before = state()
            time.sleep(.3)
            assert state() == before, "exit did not stop"
            registers = command("get-registers")
            pc = int(re.search(r"PC=([0-9a-f]+)", registers, re.I)[1], 16)
            assert pc < 0x4000, registers
            command(f"save-screen {out/'exit.scr'}")
            ordered = [images[n].resize((1024,768), Image.Resampling.NEAREST) for n in range(48)]
            images[0].save(out/"emulator.png")
            ordered[0].save(out/"emulator-4x.png")
            ordered[0].save(out/"emulator.gif", save_all=True, append_images=ordered[1:],
                            duration=40, loop=0, optimize=False)
            report = {"machine": "48K", "emulator": "ZEsarUX 13.0", "boot": "PASS",
                      "live_transitions": len(observed)-1, "exact_screens": 48, "observed_seconds": 3.0,
                      "tap_sha256": hashlib.sha256((out/"WireGlobe.tap").read_bytes()).hexdigest(),
                      "bss_end": hex(symbols["bss_end"]),
                      "pause_step_wrap_resume_exit": "PASS", "hardware": "PENDING",
                      "tap_bytes": (out/"WireGlobe.tap").stat().st_size,
                      "payload_end": hex(symbols["frame_buffer"]),
                      "free_to_stack": 0xFF00-symbols["bss_end"]}
            (out/"verification.json").write_text(json.dumps(report, indent=2)+"\n")
            print(json.dumps(report), flush=True)
        finally:
            if connection is not None:
                connection.close()
            zr.stop(emu)


if __name__ == "__main__":
    main()
