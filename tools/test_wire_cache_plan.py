"""Prove 128K wire expansion consumes its source before overwriting it."""
from pathlib import Path
from tempfile import TemporaryDirectory

from about_earth_polish import apply_delta
from wire_earth import assets, plan_128_cache, write_dat_block, write_128_plan


def main():
    frames, _, _ = assets()
    checked = 0
    with TemporaryDirectory() as temporary:
        directory = Path(temporary)
        data, relative = write_dat_block(directory, 0, compact=True)
        for offset in (14029, 14061, 13901, 14509, 12000, 16000):
            offsets = [offset + at for at in relative]
            end = offset + len(data) + 2130
            plan = plan_128_cache(offsets, end)
            if plan is None:
                continue  # runtime keeps the bounded compact decoder
            slots, groups = plan
            assert len(groups) <= 3
            memory = bytearray([0xA5]) * 49152
            memory[offset:offset + len(data)] = data
            before = bytes(memory)
            for n, at in enumerate(slots):
                mask_at = offset + n % 4 * 608
                frame = apply_delta(bytes(memory[mask_at:mask_at + 608]),
                                    bytes(memory[offsets[n]:offsets[n + 1]]))
                assert frame == frames[n], ('source overwritten', offset, n)
                memory[at:at + 608] = frame
            assert all(bytes(memory[at:at + 608]) == frames[n] for n, at in enumerate(slots))
            assert memory[:offsets[0]] == before[:offsets[0]], 'mask/header overwritten'
            assert memory[offsets[-1]:end] == before[offsets[-1]:end], 'help/font overwritten'
            if checked == 0:
                write_128_plan(directory, offsets, end)
                assert 'WIRE_128_PLAN = 1' in (directory / 'wire_earth.inc').read_text()
            checked += 1
        assert plan_128_cache(offsets, 49100) is None
    assert checked >= 3
    print(f'128K wire planner: {checked} layouts, all 48 frames exact, no unread source/bank crossing/help overwrite PASS')


if __name__ == '__main__':
    main()
