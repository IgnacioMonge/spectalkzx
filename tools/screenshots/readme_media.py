"""Generate the README divider and animations.

usage: readme_media.py SPECTRANEXT_BUILD_DIR [OUT_DIR [NAME...]]

BUILD_DIR holds the linked SpecTalkZX.tap/.map, SPCTLK*.map, SPECTALK.OVL and
SPECTALK.DAT of a Spectranext RELEASE build. Every frame of the split, inbox,
fonts and about GIFs is a screen that build drew: the Z80 harness of
tools/test_about_entry_rx_cpu.py runs its IRC parser, renderer, input line,
split view, inbox and About code, with ROM, storage and sockets modelled. This
script only seeds a fictional ExampleNet session and chooses the GIF timing.
platforms and next_themes are assembled from the emulator gallery captures
images/iris-*.png. Writes into images/readme/ unless OUT_DIR is given; NAME
limits the run to divider, platforms, next_themes, split, inbox, fonts or
about.
"""

import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools")]
from test_about_entry_rx_cpu import AboutRun  # noqa: E402
from test_about_animation_rx_cpu import AnimatedAbout  # noqa: E402
from test_classic_bank_cache_cpu import parse_atlas  # noqa: E402
from test_msg_catalog_cpu import spxn_page  # noqa: E402
from test_theme_cpu import ALTO, LEGACY  # noqa: E402

FOLDER = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
OUT = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else ROOT / "images" / "readme"

# ZX palette, index = ink/paper colour + 8 when BRIGHT; same levels as scr2png.
ZX = [
    (
        (0xC0 if i & 2 else 0, 0xC0 if i & 4 else 0, 0xC0 if i & 1 else 0)
        if i < 8
        else (0xFF if i & 2 else 0, 0xFF if i & 4 else 0, 0xFF if i & 1 else 0)
    )
    for i in range(16)
]
ZX[8] = (0, 0, 0)

CHAT = [
    ("retrogal", "spectalk: welcome to Iris!"),
    ("zxfan", "My 48K is ready for tonight."),
    ("pixeljoe", "The new split view is brilliant."),
    ("manic_miner", "Willy says hi from the cavern."),
    ("retrogal", "Two channels, one little Spectrum."),
    ("zxfan", "Anyone up for a game of Chaos?"),
    ("pixeljoe", "I have my joystick and a cuppa."),
    ("retrogal", "See you in #next!"),
    ("zxfan", "The cassette is loaded. Just press PLAY."),
    ("manic_miner", "One more go at the Central Cavern."),
    ("pixeljoe", "A cup of tea is the best peripheral."),
    ("retrogal", "Who remembers Jet Set Willy?"),
    ("zxfan", "The music is still stuck in my head."),
    ("pixeljoe", "My Kempston is plugged in and ready."),
    ("retrogal", "Next demo night starts at eight."),
    ("zxfan", "See you there, Spectrum friends!"),
]
NEXT = [
    ("dizzy_egg", "Layer 2 banner looks lovely."),
    ("kempston_kid", "Copper bars at 28 MHz!"),
    ("dizzy_egg", "Who brings the joystick tonight?"),
    ("kempston_kid", "I will. Two of them."),
    ("dizzy_egg", "Demo night at 20:00, #next."),
    ("kempston_kid", "Bring your favourite ZX game."),
]


class Scene(AboutRun):
    """A connected ExampleNet session with #spectrum and #next open."""

    map_page = AnimatedAbout.map_page
    push_page = AnimatedAbout.push_page
    pop_page = AnimatedAbout.pop_page

    def __init__(self, theme=1, notifications=0):
        super().__init__(FOLDER, "entry")
        self.arrival = b""
        self.page = 0xB1
        payload = parse_atlas(self.files[1])[9]
        self.pages = {
            0xB2: bytearray(payload.ljust(4096, b"\0")),
            0xB3: spxn_page(self.files[2]),
        }
        for addr, hook in (
            (0x3E36, lambda: self.map_page(self.machine.a)),
            (0x3E87, self.push_page),
            (0x3E8A, self.pop_page),
        ):
            self.hooks[addr] = hook
            self.machine.set_breakpoint(addr)
        # The harness stubs the command-page fetch; restore the TAP's own bytes.
        raw, pos = (FOLDER / "SpecTalkZX.tap").read_bytes(), 0
        while pos < len(raw):
            n = int.from_bytes(raw[pos : pos + 2], "little")
            block, pos = raw[pos + 2 : pos + 2 + n], pos + 2 + n
        resident, org, a = (
            block[1:-1],
            self.s["__crt_org_code"],
            self.s["cmd_page_fetch"],
        )
        self.m[a : a + 12] = resident[a - org : a - org + 12]
        # Draw the real interface instead of the harness no-ops.
        for name in (
            "_clear_main",
            "_notif_clear",
            "_redraw_input_full",
            "_draw_status_bar_real",
        ):
            self.hooks.pop(self.s[name])
            self.machine.clear_breakpoint(self.s[name])
        record = (*LEGACY, ALTO)[theme - 1]
        for name, val in (
            ("_current_theme", theme),
            ("_channel_count", 3),
            ("_nick_color_mode", int((record[11] & 7) != (record[2] & 7))),
            ("_time_hour", 20),
            ("_time_minute", 41),
            ("_show_timestamps", 1),
            ("_show_channel_separators", 1),
            ("_notif_enabled", notifications),
            ("_cursor_visible", 1),
            ("_cat_page", 0xB3),
            ("_srvlog_page", 0xB3),
            ("_spxn_overlay_page", 0xB1),
            ("_spxn_page_ready", 1),
            ("inbox_ram_page", 0xB2),
        ):
            self.m[self.s[name]] = val
        self.word(self.s["inbox_ram_code_len"], len(payload))
        self.m[self.s["_theme_attrs"] : self.s["_theme_attrs"] + 20] = record[:20]
        for name, value in (
            ("_irc_server", b"irc.example.net"),
            ("_network_name", b"ExampleNet"),
            ("_irc_nick", b"spectalk"),
        ):
            if name in self.s:
                self.put_string(self.s[name], value)
        channels = self.s["_channels"]
        self.m[channels : channels + 320] = bytes(320)
        for slot, name in enumerate((b"Server", b"#spectrum", b"#next")):
            a = channels + slot * 32
            self.put_string(a, name)
            self.m[a + 30], self.m[a + 31] = 1, 13
        self.m[self.s["_nav_history"]], self.m[self.s["_nav_hist_ptr"]] = 2, 1
        for name in ("_cls_fast", "_init_screen", "_redraw_input_full"):
            self.call(name)

    def reserve(self):
        # A cartridge never grants the same reserved page to two live owners.
        self.next_page = getattr(self, "next_page", 0xB4) + 1
        self.machine.a = self.next_page - 1
        self.machine.f &= ~1

    def line(self, channel, nick, text):
        wire = f":{nick}!u@demo PRIVMSG {channel} :{text}".encode()
        self.put_string(self.s["_rx_line"], wire)
        self.word(self.s["_rx_last_len"], len(wire))
        self.call("_parse_irc_message", self.s["_rx_line"])
        for _ in range(25):
            if not self.m[self.s["_deferred_wrap_active"]]:
                return
            self.call("_deferred_wrap_step")
        raise AssertionError("wrap did not finish")

    def typed(self, text):
        data = text.encode("ascii")
        self.put_string(self.s["_line_buffer"], data)
        self.m[self.s["_line_len"]] = self.m[self.s["_cursor_pos"]] = len(data)
        self.call("_redraw_input_full")

    def submit(self, text):
        self.put_string(0x1900, text.encode("ascii"))
        self.call("_parse_user_input", 0x1900)
        self.typed("")

    def status(self, second=None):
        if second is not None:
            self.m[self.s["_time_second"]] = second
        self.call("_draw_status_bar_real")

    def screen(self):
        return bytes(self.m[0x4000:0x5B00])


def indexed(scr):
    """256x192 palette image of a ZX screen; FLASH is never set by SpecTalkZX."""
    assert not any(a & 0x80 for a in scr[6144:]), "FLASH attribute in capture"
    im = Image.new("P", (256, 192))
    im.putpalette([c for rgb in ZX for c in rgb])
    px = im.load()
    for y in range(192):
        for x in range(256):
            addr = ((y & 0xC0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2) | (x >> 3)
            attr = scr[6144 + (y >> 3) * 32 + (x >> 3)]
            colour = attr & 7 if (scr[addr] >> (7 - (x & 7))) & 1 else (attr >> 3) & 7
            px[x, y] = colour + (8 if attr & 0x40 and colour else 0)
    return im


def framed(scr, scale):
    """Gallery geometry: nearest-neighbour scale with a black 4-pixel ZX border."""
    im = indexed(scr).resize((256 * scale, 192 * scale), Image.NEAREST)
    out = Image.new("P", (im.width + 8 * scale, im.height + 8 * scale), 0)
    out.putpalette(im.getpalette())
    out.paste(im, (4 * scale, 4 * scale))
    return out


class Reel:
    def __init__(self, name, scale=2):
        self.name, self.scale, self.frames = name, scale, []

    def add(self, scene, ms):
        scr = scene.screen()
        if self.frames and self.frames[-1][0] == scr:
            self.frames[-1][1] += ms
        else:
            self.frames.append([scr, ms])

    def save(self):
        images = [framed(scr, self.scale) for scr, _ in self.frames]
        path = OUT / (self.name + ".gif")
        images[0].save(
            path,
            save_all=True,
            append_images=images[1:],
            loop=0,
            duration=[ms for _, ms in self.frames],
            optimize=False,
            disposal=1,
        )
        print(
            f"{path.name}: {len(images)} frames, "
            f"{sum(ms for _, ms in self.frames) / 1000:.1f} s, {path.stat().st_size} B",
            flush=True,
        )


def split():
    reel, s = Reel("iris-split"), Scene()
    s.status()
    s.call("_split_action", 7)
    for (nick, text), (nick2, text2) in zip(CHAT[:3], NEXT[:3]):
        s.line("#spectrum", nick, text)
        s.line("#next", nick2, text2)
    reel.add(s, 1200)
    for (nick, text), (nick2, text2) in zip(CHAT[3:9], NEXT[3:] + NEXT[:3]):
        s.line("#spectrum", nick, text)
        reel.add(s, 400)
        s.line("#next", nick2, text2)
        reel.add(s, 400)
    for _ in range(2):
        s.call("_split_action", 6)
        reel.add(s, 1100)
    reel.add(s, 1200)
    reel.save()


def inbox():
    reel, s = Reel("iris-inbox"), Scene(notifications=1)
    for nick, text in CHAT[1:8]:  # no mention yet: the envelope stays off
        s.line("#spectrum", nick, text)
    s.status(0)
    reel.add(s, 1000)
    s.line(
        "#next", "dizzy_egg", "spectalk: demo night starts at eight. Bring a joystick!"
    )
    for second in range(1, 5):
        s.status(second)
        reel.add(s, 1000)
    s.line("#spectrum", "zxfan", "spectalk: are you bringing the Kempston?")
    for second in range(5, 9):
        s.status(second)
        reel.add(s, 1000)
    s.call("_cmd_inbox")
    reel.add(s, 4000)
    reel.save()


def fonts():
    reel = Reel("iris-fonts")
    for font in ("spectalk", "bow"):
        s = Scene(4)
        if font == "bow":
            s.submit("!font bow")
            assert s.m[s.s["_font_alt"]] == 1, "!font bow did not select Bow"
            for name in ("_cls_fast", "_init_screen", "_redraw_input_full"):
                s.call(name)
        for nick, text in CHAT:
            s.line("#spectrum", nick, text)
        s.status()
        reel.add(s, 2000)
    reel.save()


def about():
    """Theme 2 wireframe and theme 1 colour globe, one call per frame step.

    The main loop steps ABOUT at most every second 50 Hz frame (40 ms); the
    colour globe costs more than one frame, so it is given 60 ms.
    """
    reel = Reel("iris-about")
    for theme, ms, steps in ((2, 40, 48), (1, 60, 24)):
        s = Scene(theme)
        s.status()
        s.call("_sys_about")
        for _ in range(steps * 2):
            s.call("_overlay_call_timed", 2)
            reel.add(s, ms)
    reel.save()
    return s


def divider():
    """Four-band rule in the stripe colours; legible on light and dark pages."""
    bands = "".join(
        f'<rect x="{i * 100}" width="100" height="4" fill="{c}"/>'
        for i, c in enumerate(("#ff5c5c", "#ffd33d", "#3fd65a", "#39d0e0"))
    )
    (OUT / "iris-divider.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="4" viewBox="0 0 400 4" '
        f'preserveAspectRatio="none" role="presentation">{bands}</svg>\n',
        encoding="utf-8",
        newline="\n",
    )


SHOWS = (
    "theme",
    "split",
    "inbox",
    "about",
    "changelog",
    "theme2",
    "about-theme2",
    "theme3",
    "theme4",
    "about-theme4",
)


def gallery(platform, show):
    """One 528x400 emulator capture of the release galleries in images/."""
    return Image.open(ROOT / "images" / f"iris-{platform}-{show}.png").convert("RGB")


def write_gif(name, frames, durations, clear=None, sample=None):
    """Frames with one median-cut palette of sample, or of their distinct images.

    clear, a mask or one mask per frame, marks the transparent index 255.
    """
    if sample is None:
        distinct = list({f.tobytes(): f for f in frames}.values())
        sample = Image.new("RGB", (frames[0].width, frames[0].height * len(distinct)))
        for i, f in enumerate(distinct):
            sample.paste(f, (0, f.height * i))
    colours = 255 if clear else 256
    palette = sample.quantize(
        colours, Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE
    )
    images = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    masks = clear if isinstance(clear, list) else [clear] * len(images)
    extra = {"disposal": 1}
    if clear:
        palette = palette.getpalette()[: colours * 3] + [0, 0, 0]
        for im, mask in zip(images, masks):
            im.putpalette(palette)
            im.paste(255, mask=mask)
        extra["transparency"] = extra["background"] = 255
    # Merge repeats here: Pillow would merge them too, misaligning disposal.
    kept = []
    for im, mask, ms in zip(images, masks, durations):
        if kept and kept[-1][0].tobytes() == im.tobytes():
            kept[-1][2] += ms
        else:
            kept.append([im, mask, ms])
    images, masks, durations = (list(x) for x in zip(*kept))
    if clear:
        # A transparent pixel keeps the previous frame, so a frame clears its
        # rectangle (disposal 2) when the next one uncovers background. Pillow
        # crops a frame to what changed, unless the frame before it cleared:
        # that frame clears too, so the clearing one covers all it drew.
        uncover = [
            bool(ImageChops.subtract(b.convert("L"), a.convert("L")).getbbox())
            for a, b in zip(masks, masks[1:] + masks[:1])
        ]
        extra["disposal"] = [
            2 if now or after else 1
            for now, after in zip(uncover, uncover[1:] + uncover[:1])
        ]
    path = OUT / f"{name}.gif"
    images[0].save(
        path,
        save_all=True,
        append_images=images[1:],
        loop=0,
        duration=durations,
        optimize=False,
        **extra,
    )
    print(f"{path.name}: {len(images)} frames, {path.stat().st_size} B", flush=True)
    if clear:  # the background must show exactly where each mask says
        with Image.open(path) as gif:
            for i, mask in enumerate(masks):
                gif.seek(i)
                alpha = gif.convert("RGBA").getchannel("A")
                assert alpha.tobytes() == ImageChops.invert(mask.convert("L")).tobytes(), i


def plate(text, scale=3):
    """The platform name in the program's 64-column font, typed on its input
    line: white on a black plate with the four Spectrum stripes, legible on
    light and dark pages."""
    s = Scene()
    s.typed(text)
    scr = s.screen()
    w, pad = 4 * len(text), 3 * scale
    im = Image.new("RGB", ((w + 4 * 7) * scale + 3 * pad, 8 * scale + 2 * pad))
    draw = ImageDraw.Draw(im)
    for y in range(8):
        for x in range(w):
            row = 176 + y  # the input line; x + 8 skips the "> " prompt
            addr = (
                ((row & 0xC0) << 5)
                | ((row & 7) << 8)
                | ((row & 0x38) << 2)
                | ((x + 8) >> 3)
            )
            if (scr[addr] >> (7 - ((x + 8) & 7))) & 1:
                at = (pad + x * scale, pad + y * scale)
                draw.rectangle((*at, at[0] + scale - 1, at[1] + scale - 1), fill=ZX[15])
    left, h = pad + w * scale + 2 * pad, im.height
    for i, colour in enumerate(
        (ZX[10], ZX[14], ZX[12], ZX[13])
    ):  # red, yellow, green, cyan
        x = left + i * 6 * scale
        draw.polygon(
            (
                (x + h // 2, 0),
                (x + h // 2 + 5 * scale, 0),
                (x + 5 * scale, h - 1),
                (x, h - 1),
            ),
            fill=colour,
        )
    return im


def platforms():
    """A carousel of the three builds' emulator gallery captures.

    The screen in front turns through its other screens, revealed from the
    top, and back to chat; then the carousel turns the next platform to the
    front. Its name is on a plate below.
    """
    W, H, steps, turn = 1080, 452, 6, 8
    slots = ((0, 50, 396, 300, 0.6), (276, 0, 528, 400, 1.0), (684, 50, 396, 300, 0.6))
    names = {
        "classic": "Classic ZX",
        "next": "Spectrum Next",
        "spectranext": "Spectranext",
    }
    order = ["classic", "next", "spectranext"]  # left, front, right
    shots = {p: [gallery(p, s) for s in SHOWS] for p in order}
    plates = {p: plate(names[p]) for p in order}
    frames, masks, durations = [], [], []

    def panel(p, slot, show=0, wipe=None):
        x, y, w, h, light = slot
        im = shots[p][show]
        if wipe:
            im = im.copy()
            im.paste(shots[p][wipe[0]].crop((0, 0, 528, round(400 * wipe[1]))))
        return ImageEnhance.Brightness(im.resize((w, h), Image.BOX)).enhance(light), (
            x,
            y,
        )

    def draw(placed, name, ms):
        im, clear = Image.new("RGB", (W, H)), Image.new("1", (W, H), 1)
        for p_im, (x, y) in placed:  # back to front
            im.paste(p_im, (x, y))
            clear.paste(0, (x, y, x + p_im.width, y + p_im.height))
        x, y = (W - plates[name].width) // 2, H - plates[name].height
        im.paste(plates[name], (x, y))
        clear.paste(0, (x, y, x + plates[name].width, H))
        frames.append(im)
        masks.append(clear)
        durations.append(ms)

    def between(a, b, t):
        return tuple(
            round(u + (v - u) * t) if i < 4 else u + (v - u) * t
            for i, (u, v) in enumerate(zip(a, b))
        )

    for _ in order:
        left, front, right = order
        sides = [panel(left, slots[0]), panel(right, slots[2])]
        for k in range(len(SHOWS)):  # chat, each other screen, back to chat
            draw(sides + [panel(front, slots[1], k)], front, 1100)
            for j in range(1, steps):
                wipe = ((k + 1) % len(SHOWS), j / steps)
                draw(sides + [panel(front, slots[1], k, wipe)], front, 40)
        draw(sides + [panel(front, slots[1])], front, 600)
        for j in range(1, turn):  # the next hold is the turned state
            t = j / turn
            t = t * t * (3 - 2 * t)  # ease in and out
            back = panel(left, between(slots[0], slots[2], t))
            out = panel(front, between(slots[1], slots[0], t))
            into = panel(right, between(slots[2], slots[1], t))
            placed = [back, into, out] if t < 0.5 else [back, out, into]
            draw(placed, front if t < 0.5 else right, 50)
        order = [front, right, left]
    # Palette from every screen at the front and at the side, and the plates;
    # turning frames between the two sizes map to the nearest colours.
    sample = Image.new("RGB", (528 * len(SHOWS), 2100 + plates[order[0]].height))
    for row, p in enumerate(order):
        for col in range(len(SHOWS)):
            sample.paste(panel(p, slots[1], col)[0], (528 * col, 700 * row))
            sample.paste(panel(p, slots[0], col)[0], (528 * col, 700 * row + 400))
        sample.paste(plates[p], (plates[p].width * row, 2100))
    write_gif("iris-platforms", frames, durations, masks, sample)


def next_themes():
    """The four themes in the Spectrum Next gallery captures."""
    shows = ("theme", "theme2", "theme3", "theme4")
    write_gif("iris-next-themes", [gallery("next", s) for s in shows], [1800] * 4)


def main():
    if FOLDER is None:
        raise SystemExit(__doc__)
    OUT.mkdir(parents=True, exist_ok=True)
    for name in sys.argv[3:] or (
        "divider",
        "platforms",
        "next_themes",
        "split",
        "inbox",
        "fonts",
        "about",
    ):
        globals()[name]()


if __name__ == "__main__":
    main()
