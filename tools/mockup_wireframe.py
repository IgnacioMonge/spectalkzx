#!/usr/bin/env python3
"""Build the isolated theme-2 globe TAP: /usr/bin/python3 tools/mockup_wireframe.py.

Host-rendered 48-frame line animation; no changes to application assets/runtime.
Needs the project's z88dk tools and existing Pillow installation.
"""
from pathlib import Path
import math
import re
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "screenshots"))
from scr2png import pixels
from about_earth_polish import encode_delta, apply_delta

OUT = ROOT / "build" / "wireframe"
COUNT, SIZE, X, Y = 48, 80, 88, 24
# Deliberately simplified coastlines, in longitude/latitude degrees.
COASTS = [
    [(-168,65),(-155,71),(-137,69),(-129,59),(-124,49),(-124,41),(-117,32),(-111,28),(-106,23),(-97,16),(-90,16),(-83,9),(-78,8),(-83,15),(-87,21),(-97,26),(-97,29),(-90,30),(-82,25),(-81,32),(-75,36),(-66,45),(-60,48),(-63,54),(-78,60),(-85,67),(-100,73),(-125,72),(-145,70),(-168,65)],
    [(-81,10),(-72,12),(-61,9),(-51,4),(-35,-6),(-39,-19),(-48,-28),(-54,-35),(-64,-55),(-70,-51),(-75,-38),(-71,-18),(-81,-5),(-81,10)],
    [(-52,59),(-43,61),(-22,70),(-19,80),(-40,83),(-61,76),(-52,59)],
    [(-10,36),(-9,43),(-2,44),(-5,49),(4,52),(9,55),(5,59),(18,71),(30,70),(28,60),(40,68),(70,73),(100,76),(130,71),(160,68),(179,65),(170,59),(157,58),(160,51),(145,47),(140,40),(128,38),(121,30),(122,23),(110,20),(107,10),(104,1),(99,7),(98,17),(91,22),(88,21),(80,8),(73,18),(68,24),(57,25),(51,13),(43,13),(35,30),(29,36),(27,41),(20,40),(23,36),(16,40),(12,46),(8,44),(3,42),(-1,36),(-10,36)],
    [(-17,15),(-17,22),(-10,31),(-5,36),(10,37),(25,32),(32,31),(35,23),(43,12),(51,12),(44,2),(40,-11),(35,-21),(28,-33),(19,-35),(12,-18),(9,-2),(1,5),(-10,5),(-17,15)],
    [(113,-22),(114,-33),(130,-32),(138,-38),(150,-37),(153,-28),(146,-17),(142,-11),(136,-14),(130,-12),(122,-17),(113,-22)],
    [(47,-13),(50,-16),(46,-25),(43,-22),(47,-13)],
    [(-8,50),(-5,59),(0,58),(2,52),(-8,50)],
    [(130,31),(137,35),(141,42),(145,45)],
    [(166,-35),(174,-41),(168,-46)],
]


def address(x, y):
    return ((y & 0xC0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2) | (x >> 3)


def project(lon, lat, angle):
    lon, lat = math.radians(lon) + angle, math.radians(lat)
    x, y, z = math.cos(lat) * math.sin(lon), math.sin(lat), math.cos(lat) * math.cos(lon)
    tilt = math.radians(12)
    return (39.5 + 36 * (x * math.cos(tilt) - y * math.sin(tilt)),
            39.5 - 36 * (x * math.sin(tilt) + y * math.cos(tilt)), z)


def globe(index, layer="both"):
    im = Image.new("1", (SIZE, SIZE))
    draw = ImageDraw.Draw(im)
    angle = 2 * math.pi * (index % COUNT) / COUNT

    def path(points, dotted=False):
        prev = None
        for n, (lon, lat) in enumerate(points):
            x, y, z = project(lon, lat, angle)
            p = round(x), round(y)
            if z >= 0 and prev is not None and prev[1] >= 0:
                if not dotted or n % 3 == 0:
                    draw.line((prev[0], p), fill=1)
            prev = p, z

    # Sparse dotted graticule lets continuous land contours remain legible.
    for lat in (() if layer == "coast" else (-60, -30, 0, 30, 60)):
        path([(lon, lat) for lon in range(-180, 181, 2)], dotted=True)
    for lon in (() if layer == "coast" else range(-180, 180, 30)):
        path([(lon, lat) for lat in range(-90, 91, 2)], dotted=True)
    for coast in ([] if layer == "grid" else COASTS):
        points = []
        for (a, b), (c, d) in zip(coast, coast[1:]):
            steps = max(1, math.ceil(max(abs(c-a), abs(d-b))))
            points.extend((a+(c-a)*j/steps, b+(d-b)*j/steps) for j in range(steps))
        points.append(coast[-1])
        path(points)
    if layer != "coast":
        draw.ellipse((3, 3, 76, 76), outline=1)
    return im


def screen():
    scr = bytearray(6144) + bytearray([4] * 768)
    data = (ROOT / "asm/spectalk_asm/30_rendering.asm").read_text()
    data = data.split("\nikkle_packed:\n", 1)[1].split("; ====", 1)[0]
    font = bytes(int(v, 16) for v in re.findall(r"0x([0-9A-Fa-f]{2})", data))
    assert len(font) == 128

    def text(s, y, attr=4, x=None):
        if x is None:
            x = (256-len(s)*4)//2
        for ch in s.upper():
            code = ord(ch)-32
            assert 0 <= code < 64
            for row in range(4):
                bits = (font[code*2+row//2] >> (0 if row & 1 else 4)) & 15
                for bit in range(4):
                    if bits & (8 >> bit):
                        scr[address(x+bit, y+row)] |= 128 >> ((x+bit) & 7)
            scr[6144+(y//8)*32+x//8] = attr
            x += 4

    text("SPECTALKZX - TERMINAL / ABOUT STUDY", 3, 0x44, 4)
    for x in range(256):
        scr[address(x, 13)] |= 128 >> (x & 7)
    # Reuse the exact production 176x24 logo at x=40, y=104.
    logo = (ROOT / "release/about_earth/earth_logo.bin").read_bytes()
    assert len(logo) == 528
    for row in range(24):
        p = address(40, 104+row)
        scr[p:p+22] = logo[row*22:(row+1)*22]
    for row in range(3, 16):
        scr[6144+row*32:6144+(row+1)*32] = bytes([0x44])*32
    text("IRC CLIENT FOR ZX SPECTRUM", 130, 0x44)
    text("GITHUB.COM/IGNACIOMONGE/SPECTALKZX GPL-2.0", 138)
    text("48 FRAMES / 25 FPS / 3.5 MHZ", 154)
    text("SPACE: PAUSE   M: STEP   Q: EXIT", 162)
    text("MOCKUP - THEME 2 / WIREFRAME EARTH", 178, 0x20)
    scr[6144+22*32:6144+23*32] = bytes([0x20])*32
    return scr


def preview(scr):
    im = Image.new("RGB", (256, 192))
    im.putdata([p for row in pixels(scr) for p in row])
    return im


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    base = screen()
    (OUT / "about.scr").write_bytes(base)
    frames = [globe(n).tobytes() for n in range(COUNT)]
    assert all(len(f) == 800 for f in frames)
    assert len(set(frames)) == COUNT
    assert globe(COUNT).tobytes() == frames[0]
    # Wrap must be an ordinary adjacent step, not a jump in the turn.
    changes = [sum(bin(a ^ b).count("1") for a, b in zip(frames[n], frames[(n+1) % COUNT]))
               for n in range(COUNT)]
    assert max(changes) < 2 * min(changes), changes
    (OUT / "frames.bin").write_bytes(b"".join(frames))
    spans = []
    for y in range(SIZE):
        columns = [x for x in range(10) if any(f[y*10+x] for f in frames)]
        if columns:
            spans.append((y, min(columns), max(columns)+1))

    def compact(frame):
        return b"".join(frame[y*10+a:y*10+b] for y,a,b in spans)

    compact_size = sum(b-a for y,a,b in spans)
    grids, table, packed = [], [], bytearray()
    for n, full in enumerate(frames):
        coast = globe(n, "coast").tobytes()
        grid = globe(n, "grid").tobytes()
        assert bytes(a | b for a,b in zip(coast,grid)) == full
        grid, full = compact(grid), compact(full)
        if grid not in grids:
            grids.append(grid)
        delta = encode_delta(grid, full)
        assert apply_delta(grid,delta) == full
        table.append(f"    defw patches+{len(packed)}, grids+{grids.index(grid)*compact_size}")
        packed.extend(delta)
    (OUT / "patches.bin").write_bytes(packed)
    (OUT / "grids.bin").write_bytes(b"".join(grids))
    (OUT / "table.inc").write_text("\n".join(table)+"\n")
    (OUT / "constants.inc").write_text(f"FRAME_SIZE equ {compact_size}\n")
    (OUT / "draw.inc").write_text("\n".join(
        f"    ld de,${0x4000+address(X+8*a,Y+y):04X}\n    ld bc,{b-a}\n    ldir"
        for y,a,b in spans)+"\n")
    images = []
    for frame in frames:
        scr = bytearray(base)
        for row in range(SIZE):
            p = address(X, Y+row)
            scr[p:p+10] = frame[row*10:(row+1)*10]
        images.append(preview(scr))
    images[0].save(OUT / "concept.png")
    images[0].resize((1024,768), Image.Resampling.NEAREST).save(OUT / "concept-4x.png")
    images[0].resize((1024,768), Image.Resampling.NEAREST).save(
        OUT / "concept.gif", save_all=True,
        append_images=[im.resize((1024,768), Image.Resampling.NEAREST) for im in images[1:]],
        duration=40, loop=0, optimize=False)
    shutil.copyfile(ROOT / "tools/mockups/wireframe.asm", OUT / "wireframe.asm")
    subprocess.run(["z80asm", "-b", "-m", "-l", "-I.", "-o=wireframe.bin",
                    "wireframe.asm"], cwd=OUT, check=True)
    symbols = {k: int(v, 16) for k, v in re.findall(
        r"^(\w+)\s*= \$([\dA-F]+)", (OUT/"wireframe.map").read_text(), re.M)}
    binary = OUT / "wireframe.bin"
    binary.write_bytes(binary.read_bytes()[:symbols["frame_buffer"]-0x6000])
    size = binary.stat().st_size
    assert symbols["bss_end"] < 0xFD00, size  # 512 bytes below the private stack.
    subprocess.run(["z88dk-appmake", "+zx", "-b", "wireframe.bin", "--org", "24576",
                    "--screen", "about.scr", "-o", "WireGlobe.tap"], cwd=OUT, check=True)
    print(f"TAP {(OUT/'WireGlobe.tap').stat().st_size} B; payload {size} B; "
          f"BSS end ${symbols['bss_end']:04X}; free to stack {0xFF00-symbols['bss_end']} B; no overlays")
    print(f"Layer assets: patches {len(packed)} B; {len(grids)} grids {len(grids)*compact_size} B; scratch {compact_size} B")
    print(f"48 unique frames; wrap PASS; adjacent pixel changes {min(changes)}..{max(changes)}")


if __name__ == "__main__":
    main()
