"""Shared line-only Earth frames and compact ULA spans for production ABOUT."""
from pathlib import Path

from mockup_wireframe import COUNT, X, Y, address, globe


def assets():
    frames = [globe(n).tobytes() for n in range(COUNT)]
    spans = []
    for y in range(80):
        columns = [x for x in range(10) if any(frame[y * 10 + x] for frame in frames)]
        if columns:
            spans.append((y, min(columns), max(columns) + 1))
    packed = [b''.join(frame[y * 10 + a:y * 10 + b] for y, a, b in spans) for frame in frames]
    assert len(packed) == 48 and all(len(frame) == 608 for frame in packed)
    # Same compact scanline metadata format as the existing photo renderer.
    y, x, end = spans[0]
    metadata = bytearray((0x4000 + address(X + 8 * x, Y + y)).to_bytes(2, 'little'))
    metadata.append(end - x)
    for ny, nx, end in spans[1:]:
        assert ny == y + 1 and nx - x in (-1, 0, 1)
        metadata.append({-1: 0xF0, 0: 0, 1: 0x10}[nx - x] | (end - nx))
        y, x = ny, nx
    metadata.append(0)
    return packed, spans, bytes(metadata)


def wire_masks(frames):
    masks = []
    for phase in range(4):
        mask = bytearray(frames[phase])
        for frame in frames[phase + 4::4]:
            for n, value in enumerate(frame):
                mask[n] &= value
        masks.append(bytes(mask))
    return masks


def plan_128_cache(patch_offsets, dat_end):
    """Cold expansion order: free DAT tail first, then already consumed patches."""
    size, limit = 608, 3 * 16384
    if not patch_offsets or not 0 <= patch_offsets[0] < patch_offsets[-1] <= dat_end < limit:
        return None

    def slots(start, end):
        result = []
        for bank in range(3):
            at = (max(start, bank * 16384) + 31) & ~31
            stop = min(end, (bank + 1) * 16384)
            while at + size <= stop:
                result.append(at)
                at += size
        return result

    selected = (slots(dat_end, limit) + slots(patch_offsets[0], patch_offsets[-1]))[:48]
    if len(selected) != 48:
        return None
    groups = []
    for n, at in enumerate(selected):
        if at < dat_end and not patch_offsets[0] <= at < at + size <= patch_offsets[n + 1]:
            return None
        assert at // 16384 == (at + size - 1) // 16384
        if groups and at == groups[-1][1] + groups[-1][0] * size and at // 16384 == groups[-1][1] // 16384:
            groups[-1] = (groups[-1][0] + 1, groups[-1][1])
        else:
            groups.append((1, at))
    return (selected, groups) if len(groups) <= 3 else None


def write_128_plan(directory, patch_offsets, dat_end):
    plan = plan_128_cache(patch_offsets, dat_end)
    constants = Path(directory, 'wire_earth.inc')
    constants.write_text(constants.read_text() + f'DEFC WIRE_128_PLAN = {int(plan is not None)}\n'
                         f'DEFC WIRE_128_DAT_SIZE = {dat_end}\n')
    lines = []
    if plan:
        _, groups = plan
        lines.append('wire_bank_slot128:')
        for n, (count, _) in enumerate(groups[:-1]):
            lines += [f'    cp {count}', f'    jr c,wire_128_group{n}', f'    sub {count}']
        for n in reversed(range(len(groups))):
            _, offset = groups[n]
            lines += [f'wire_128_group{n}:', f'    ld hl,${0xC000 + offset % 16384:04X}',
                      f'    ld c,MM_128_PORT_DAT{offset // 16384}', '    jr wire_bank_scale']
    Path(directory, 'wire_cache128.inc').write_text('\n'.join(lines) + '\n')


def write_dat_block(directory, offset, compact=False):
    frames, _, metadata = assets()
    constants = ''
    if compact:
        from about_earth_polish import encode_delta, apply_delta
        masks = wire_masks(frames)
        patches = [encode_delta(masks[n % 4], frame) for n, frame in enumerate(frames)]
        assert all(apply_delta(masks[n % 4], patch) == frame
                   for n, (patch, frame) in enumerate(zip(patches, frames)))
        assert max(map(len, patches)) <= 512
        offsets = [offset + 4 * len(frames[0])]
        for patch in patches:
            offsets.append(offsets[-1] + len(patch))
        constants = (f'DEFC WIRE_PATCH_MAX = {max(map(len, patches))}\n'
                     'wire_patch_offsets:\n    defw ' + ','.join(map(str, offsets)) + '\n')
        data = b''.join(masks + patches)
    else:
        offsets = None
        data = b''.join(frames)
    assert offset + len(data) <= 65535
    directory = Path(directory)
    (directory / 'wire_earth.inc').write_text(
        f'DEFC WIRE_DAT_OFFSET = {offset}\nDEFC WIRE_FRAME_SIZE = {len(frames[0])}\n'
        f'DEFC WIRE_FRAME_COUNT = {len(frames)}\n' + constants)
    (directory / 'wire_spans.inc').write_text('earth_screen_spans:\n    defb ' +
        ','.join(str(b) for b in metadata) + '\n')
    return data, offsets
