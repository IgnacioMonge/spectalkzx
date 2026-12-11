"""Round-trip every native Earth pixel and reject invalid source assets."""
from io import BytesIO
from pathlib import Path
import tempfile
from zipfile import ZipFile
from unittest.mock import patch

from PIL import Image

from next_earth import FIRST_BANK, FRAME_COUNT, FRAME_SIZE, LEVELS, PAGE_SIZE, SOURCE, STARFIELD_BANK, FRAME_BUFFER_PAGE, WIRE_PAGE, WIRE_SIZE, WIRE_TABLE_OFFSET, PACKED_ENTRY_SIZE, RUNTIME_PAGE_COUNT, logo_pixels, pack_earth, pack_earth_nex, pack_starfield, pack_wireframe, wire_frames
from mockup_wireframe import globe
from test_earth_packet_bounds import valid_delta
from about_earth_polish import apply_delta


def main():
    packed = pack_earth()
    assert len(packed) % (2 * PAGE_SIZE) == 0
    assert FIRST_BANK * 2 + len(packed) // PAGE_SIZE <= FRAME_BUFFER_PAGE
    decoded = packed[:FRAME_SIZE]
    initial = decoded
    palette = packed[FRAME_SIZE:FRAME_SIZE + 512]
    assert 0xe2 not in palette[2::2], 'ABOUT transparency key must remain reserved'
    colors = [(LEVELS[a >> 5], LEVELS[(a >> 2) & 7], LEVELS[((a & 3) << 1) | b])
              for a, b in zip(palette[::2], palette[1::2])]
    with ZipFile(SOURCE) as archive:
        for frame in range(FRAME_COUNT):
            entry = 2 * PAGE_SIZE + frame * 3
            page = packed[entry] - FIRST_BANK * 2
            offset = int.from_bytes(packed[entry + 1:entry + 3], "little")
            assert 0 < page < len(packed) // PAGE_SIZE and offset < FRAME_SIZE
            data = packed[page * PAGE_SIZE + offset:page * PAGE_SIZE + FRAME_SIZE]
            end = 0
            while data[end]:
                command = data[end]
                end += 1 + ((command & 127) + 1 if command & 128 else 0)
            delta = data[:end + 1]
            assert valid_delta(delta, FRAME_SIZE)
            decoded = apply_delta(decoded, delta)
            image = Image.open(BytesIO(archive.read(f"earth_{frame:03}.png")))
            pixels = image.load()
            for y in range(80):
                for x in range(80):
                    offset = ((y // 16) * 5 + x // 16) * 256 + (y % 16) * 16 + x % 16
                    index = decoded[offset]
                    r, g, b, alpha = pixels[x, y]
                    assert (index != 0) == bool(alpha)
                    if alpha:
                        assert colors[index] == (r, g, b), (frame, x, y)
        assert decoded == initial, "delta cycle must return to frame 47"

        with tempfile.TemporaryDirectory(prefix="next-earth-invalid-") as directory:
            bad = Path(directory) / "bad.zip"
            for fault in ("missing", "size", "alpha", "rgb"):
                with ZipFile(bad, "w") as output:
                    for name in archive.namelist():
                        if name == "earth_000.png":
                            if fault == "missing":
                                continue
                            image = Image.new("RGBA", (79, 80) if fault == "size" else (80, 80))
                            if fault == "alpha":
                                image.putpixel((0, 0), (0, 0, 0, 128))
                            if fault == "rgb":
                                image.putpixel((0, 0), (1, 0, 0, 255))
                            stream = BytesIO()
                            image.save(stream, format="PNG")
                            output.writestr(name, stream.getvalue())
                        else:
                            output.writestr(name, archive.read(name))
                try:
                    pack_earth(bad)
                except ValueError:
                    pass
                else:
                    raise AssertionError(f"accepted {fault}")

    logo, logo_colors = logo_pixels()
    patterns = packed[6912:8192] + packed[PAGE_SIZE + FRAME_SIZE:PAGE_SIZE + 7936]
    assert len(patterns) == 2816
    for y in range(32):
        for x in range(176):
            offset = ((y // 16) * 11 + x // 16) * 128 + (y % 16) * 8 + x % 16 // 2
            index = (patterns[offset] >> (0 if x % 2 else 4)) & 15
            assert index == logo[y * 176 + x]
            if index:
                assert colors[80 + index] == logo_colors[index - 1]
    assert not any(logo[176 * 24:])
    stars, star_palette = pack_starfield()
    assert 0xe2 not in star_palette[2::2], 'ABOUT transparency key must remain reserved'
    assert len(stars) == 49152 and len(star_palette) == 512
    assert packed[2 * PAGE_SIZE + FRAME_SIZE:2 * PAGE_SIZE + FRAME_SIZE + 512] == star_palette
    for row in range(192):
        start = (3 + row // 7) * PAGE_SIZE + FRAME_SIZE + row % 7 * 256
        assert packed[start:start + 256] == stars[row * 256:(row + 1) * 256]
    assert sum(bool(p) for p in stars) > 1000
    for y in range(192):
        for x in range(256):
            index = stars[y * 256 + x]
            if not (8 <= x < 248 and 24 <= y < 104):
                assert index == 0
            if index:
                assert star_palette[index * 2] != 0
    # Mono frames share existing banks but never touch their static-resource tails.
    base = (WIRE_PAGE - FIRST_BANK * 2) * PAGE_SIZE
    decoded = packed[base:base + WIRE_SIZE]
    initial = decoded
    expected = wire_frames()
    assert len(set(expected)) == FRAME_COUNT
    occupied_end = 0
    for frame in range(FRAME_COUNT):
        entry = base + WIRE_TABLE_OFFSET + frame * 3
        page = packed[entry] - FIRST_BANK * 2
        offset = int.from_bytes(packed[entry + 1:entry + 3], "little")
        assert WIRE_PAGE <= FIRST_BANK * 2 + page < 60 and offset < FRAME_SIZE
        data = packed[page * PAGE_SIZE + offset:page * PAGE_SIZE + FRAME_SIZE]
        end = 0
        while data[end]:
            command = data[end]
            end += 1 + ((command & 127) + 1 if command & 128 else 0)
        delta = data[:end + 1]
        assert valid_delta(delta, WIRE_SIZE)
        decoded = apply_delta(decoded, delta)
        assert decoded == expected[frame]
        untiled = bytearray(WIRE_SIZE)
        for sy in range(5):
            for sx in range(5):
                for y in range(16):
                    source = (sy * 5 + sx) * 32 + y * 2
                    target = (sy * 16 + y) * 10 + sx * 2
                    untiled[target:target + 2] = decoded[source:source + 2]
        assert untiled == globe(frame).tobytes(), frame
        occupied_end = max(occupied_end, page * PAGE_SIZE + offset + len(delta))
    assert decoded == initial, "wireframe wrap must return to frame 47"
    stored = pack_earth_nex()
    assert len(stored) % (2 * PAGE_SIZE) == 0 and len(stored) < len(packed)
    end = RUNTIME_PAGE_COUNT * PACKED_ENTRY_SIZE
    crosses_page = False
    for page in range(RUNTIME_PAGE_COUNT):
        entry = page * PACKED_ENTRY_SIZE
        source = ((stored[entry] - FIRST_BANK * 2) * PAGE_SIZE
                  + int.from_bytes(stored[entry + 1:entry + 3], 'little'))
        size = int.from_bytes(stored[entry + 3:entry + 5], 'little')
        assert source == end and 0 < size <= PAGE_SIZE
        assert not page or source <= page * PAGE_SIZE
        end = source + size
        assert end <= len(stored)
        crosses_page |= source // PAGE_SIZE != (end - 1) // PAGE_SIZE
    assert crosses_page, 'CPU startup must exercise a compressed stream spanning MMU pages'
    assert not any(stored[end:]), 'NEX bank padding must remain zero'
    for invalid in (b'', bytes(PAGE_SIZE + 1), bytes(PAGE_SIZE)):
        with patch('next_earth.pack_earth', return_value=packed), \
                patch('next_earth.zx0_pack', return_value=invalid):
            try:
                pack_earth_nex()
            except ValueError:
                pass
            else:
                raise AssertionError('startup staging/overlap violation accepted')
    for colour_last, existing in ((WIRE_PAGE - FIRST_BANK * 2, bytearray(32 * PAGE_SIZE)),
                                  (0, bytearray(b'\1') * (32 * PAGE_SIZE)),
                                  (0, bytearray((WIRE_PAGE - FIRST_BANK * 2 + 1) * PAGE_SIZE))):
        try:
            pack_wireframe(existing, colour_last)
        except ValueError:
            pass
        else:
            raise AssertionError("wireframe overlap/overflow accepted")
    asm = (SOURCE.parents[2] / "overlay/earth_next.asm").read_text()
    assert "ld a,MM_NEXT_EARTH_PAGE" in asm
    assert f"NEXT_EARTH_FRAMES = {FRAME_COUNT}" in asm
    assert "db $12,MM_NEXT_STARFIELD_BANK" in asm
    print("Next Earth: colour and mono 307200 pixels each round-trip, transparent lines, wrap, "
          f"RGB333/assets/layout/overlap guards OK; mono ends page {FIRST_BANK * 2 + occupied_end // PAGE_SIZE} "
          f"offset {occupied_end % PAGE_SIZE}; lossless startup payload {len(stored)} B "
          f"({len(stored) // (2 * PAGE_SIZE)} NEX banks)")


if __name__ == "__main__":
    main()
