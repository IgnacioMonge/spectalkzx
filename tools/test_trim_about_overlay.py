"""Reject truncation that hides overflow, initialized data or invalid entries."""
from trim_about_overlay import payload


def main():
    for base, capacity in ((0xF500, 2048), (0x2000, 4096)):
        head = base + 1000
        symbols = {'__bss_user_head': head, '__bss_user_tail': head + 647,
                   '__code_user_tail': head, '_earth_frame_buffer': head,
                   '_earth_attr_buffer': head + 587}
        data = bytearray(b'\x03\x00' + b'\0' * 1645)
        for offset, entry in zip((2, 4, 6), (base + 8, base + 100, head - 1)):
            data[offset:offset + 2] = entry.to_bytes(2, 'little')
        assert payload(bytes(data), symbols, base, capacity) == data[:1000]
        failures = [(bytes(data), symbols, 1646)]
        for key, value in (('__bss_user_tail', head + 646),
                           ('__code_user_tail', head + 1),
                           ('_earth_frame_buffer', head + 1),
                           ('_earth_attr_buffer', head + 586)):
            failures.append((bytes(data), dict(symbols, **{key: value}), capacity))
        for entry in (base, base + 7, head, head + 1):
            broken = bytearray(data)
            broken[2:4] = entry.to_bytes(2, 'little')
            failures.append((bytes(broken), symbols, capacity))
        broken = bytearray(data)
        broken[-1] = 1
        failures.append((bytes(broken), symbols, capacity))
        failures.append((bytes(data) + b'\0', symbols, capacity))
        for raw, mapping, cap in failures:
            try:
                payload(raw, mapping, base, cap)
            except ValueError:
                pass
            else:
                raise AssertionError('unsafe ABOUT truncation accepted')
    wire = dict(symbols, _wire_tick=base+100, __bss_user_tail=head+608)
    wire.pop('_earth_attr_buffer')
    raw = bytes(data[:1608])
    assert payload(raw, wire, base, capacity) == raw[:1000]
    try:
        payload(raw, dict(wire, __bss_user_tail=head+607), base, capacity)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid wire workspace accepted')
    # Classic wire reloads its startup routines from the atlas for each call.
    base, cap = 0xF500, 2048
    cold = base + 1300
    end = base + 1700
    symbols = dict(wire_frame_over_startup=1, _wire_tick=base+90, _earth_frame_buffer=base+cap-608,
                   _startup_header_ovl=cold+20, _startup_status_ovl=cold, cat_cache_fill=cold+60,
                   __code_user_tail=cold, __code_compiler_head=cold,
                   __code_compiler_tail=cold+150, __rodata_compiler_head=cold+150,
                   __rodata_compiler_tail=end, __tail=end)
    data = bytes((6, 0)) + b''.join(x.to_bytes(2, 'little') for x in
              (base+20, base+50, base+90, cold, cold+60, cold+20)) + bytes(1686)
    assert payload(data, symbols, base, cap) == data
    for changes in (dict(wire_frame_over_startup=0), dict(__code_user_tail=base+cap-607),
                    dict(_earth_frame_buffer=base+cap-607),
                    dict(_startup_status_ovl=cold-1), dict(cat_cache_fill=cold+59), dict(__tail=end+1)):
        try:
            payload(data, {**symbols, **changes}, base, cap)
        except ValueError:
            pass
        else:
            raise AssertionError('unsafe startup code / frame overlap accepted')
    # Classic 128K omits cat_cache_fill (5 entries instead of 6).
    symbols_128 = dict(symbols)
    symbols_128.pop('cat_cache_fill')
    data_128 = bytes((5, 0)) + b''.join(x.to_bytes(2, 'little') for x in
               (base+20, base+50, base+90, cold, cold+20)) + bytes(1688)
    assert payload(data_128, symbols_128, base, cap) == data_128
    print('ABOUT payload/RAM extent and entry-table guards OK')


if __name__ == '__main__':
    main()
