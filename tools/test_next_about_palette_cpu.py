"""Execute the linked Next ABOUT palette loader; capture only NextReg $44 writes."""
from pathlib import Path
import sys
import tempfile

from PIL import Image, ImageDraw

from gen_next_nex import parse_map
from next_earth import LEVELS, earth_assets, logo_pixels, pack_starfield, wire_frames
from test_theme_cpu import execute
from test_classic_bank_cache_cpu import parse_atlas


def expected_palette(source, theme, stars=False):
    result = bytearray(b'\xe2\0')
    for index, (first, last) in enumerate(zip(source[2::2], source[3::2]), 1):
        r, g, b = first >> 5, (first >> 2) & 7, ((first & 3) << 1) | last
        level = max(r, g, b)
        if theme == 2:
            r, g, b = 0, level, 0
        elif theme == 4:
            luminance = r+2*g+b
            r = g = b = (max(0, 5-luminance//4) if stars or index >= 80
                         else min(7, luminance//2))
        if not stars and index == 1 and theme in (2, 4):
            r, g, b = (0, 7, 0) if theme == 2 else (0, 0, 0)
        result.extend((r << 5 | g << 2 | b >> 1, b & 1))
    return bytes(result)


def preview(palettes, frames, stars, logo, path):
    image = Image.new('RGB', (512, 288))
    draw = ImageDraw.Draw(image)
    mono = bytes((value >> bit) & 1 for value in wire_frames()[0] for bit in range(7, -1, -1))
    for theme in range(1, 5):
        ox, oy = ((theme-1) % 2)*256, ((theme-1) // 2)*144
        paper = ((0, 0, 0), (0, 0, 0), (0, 0, LEVELS[5]), (LEVELS[5],)*3)[theme-1]
        draw.rectangle((ox, oy, ox+255, oy+143), fill=paper)
        draw.text((ox+8, oy+4), ('1 Next', '2 Terminal', '3 Commander', '4 Alto')[theme-1],
                  fill=(0, 0, 0) if theme == 4 else (255, 255, 255))
        def rgb(palette, index):
            a, b = palette[index*2:index*2+2]
            return LEVELS[a >> 5], LEVELS[(a >> 2) & 7], LEVELS[((a & 3) << 1) | b]
        sprite, background = palettes[theme]
        if theme in (1, 3):
            for y in range(24, 104):
                for x in range(256):
                    index = stars[y*256+x]
                    if index:
                        image.putpixel((ox+x, oy+y), rgb(background, index))
        for y in range(80):
            for x in range(80):
                frame = mono if theme in (2, 4) else frames[0]
                index = frame[((y//16)*5+x//16)*256+(y%16)*16+x%16]
                if index:
                    image.putpixel((ox+88+x, oy+24+y), rgb(sprite, index))
        for y in range(24):
            for x in range(176):
                index = logo[y*176+x]
                if index:
                    image.putpixel((ox+40+x, oy+104+y), rgb(sprite, 80+index))
    image.resize((1024, 576), Image.Resampling.NEAREST).save(path)


def main():
    folder = Path(sys.argv[1])
    symbols = parse_map(folder/'SPCTLK2.map')
    ovl = folder/'SPCTLK2.OVL'  # make packs it into SPECTALK.OVL, then deletes it
    code = bytearray(ovl.read_bytes() if ovl.is_file() else parse_atlas((folder/'SPECTALK.OVL').read_bytes())[1])
    start = symbols['next_earth_load_palette']-0x2000
    end = symbols['next_starfield_open']-0x2000
    writes = []
    for offset in range(start, end-2):
        if code[offset:offset+3] == b'\xed\x92\x44':
            writes.append(offset)
    assert len(writes) in (1, 2)
    for offset in writes:
        code[offset:offset+3] = b'\xcd\0\x14'
    frames, sprite, _ = earth_assets()
    stars, background = pack_starfield()
    rgb333 = bytes(v for rgb in range(512) for v in (rgb >> 1, rgb & 1))
    exhaustive = [(b'\0\0'+rgb333[start:start+156]).ljust(512, b'\0')
                  for start in range(0, len(rgb333), 156)]
    palettes = {}
    with tempfile.TemporaryDirectory(prefix='next-about-palette-') as tmp:
        for theme in (4, 1, 2, 3):
            actual = []
            cases = [(sprite, False), (background, True)]
            cases += [(source, stars) for source in exhaustive for stars in (False, True)]
            for source, star_palette in cases:
                memory = bytearray(65536)
                memory[0x2000:0x2000+len(code)] = code
                memory[symbols['_current_theme']] = theme
                memory[0x5000:0x5200] = source
                memory[0x6000:0x6201] = b'\xa5'*513
                entry = 'next_earth_load_star_palette' if star_palette else 'next_earth_load_palette'
                result = execute(memory, f'''    ld hl,$6000
    ld ($1900),hl
    ld hl,$5000
    call {symbols[entry]}
    ld ($1902),hl''', Path(tmp), 'z80n', '''    push hl
    ld hl,($1900)
    ld (hl),a
    inc hl
    ld ($1900),hl
    pop hl
    ret''')
                out = result[0x6000:0x6200]
                assert out == expected_palette(source, theme, star_palette), theme
                assert result[0x1900:0x1904] == b'\0\x62\0\x52'
                assert result[0x6200] == 0xa5
                assert result[0x5000:0x5200] == source
                actual.append(out)
            # Actual used palette colours must never equal the global transparency key.
            for source, output in zip((sprite, background), actual):
                for i in range(1, 256):
                    if any(source[i*2:i*2+2]):
                        assert output[i*2] != 0xe2, (theme, i)
            palettes[theme] = actual[:2]
    assert palettes[1] == palettes[3], 'Commander artwork must retain Original colours'
    regs = symbols['next_starfield_regs']-0x2000
    assert code[regs+2:regs+4] == b'\x14\xe2'
    # Standard ULA colours use only zero and normal/bright channel levels.
    assert all((((level if mask & 2 else 0) << 5) |
                ((level if mask & 4 else 0) << 2) |
                ((level if mask & 1 else 0) >> 1)) != 0xe2
               for level in (5, 7) for mask in range(8))
    assert 0x1cf >> 1 != 0xe2  # NextZXOS bright magenta avoids the default key.
    preview(palettes, frames, stars, logo_pixels()[0], folder/'palette-preview.png')
    print('Next ABOUT palette: 4 themes, both real palettes, RGB333 coverage, transparency, source preservation and SP/IX/IY PASS')


if __name__ == '__main__':
    main()
