"""Keep cold-overlay pixels hidden until startup clears them before repainting."""
import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import load
from test_startup_config_cpu import run
from test_theme_cpu import ALTO, LEGACY, execute
from test_autologin_cpu import target_kind


def startup_order(symbols, memory, folder, directory, cpu):
    dat = (folder / 'SPECTALK.DAT').read_bytes()
    for theme, config_ok in ((theme, ok) for theme in range(1, 5) for ok in (0, 1)):
        sample = bytearray(memory)
        # Model the cold loader's bitmap scratch and the CRT's hidden attributes.
        sample[0x4000:0x4800] = bytes([0xA5]) * 2048
        sample[0x5800:0x5900] = bytes(256)
        start, end = symbols['font_lut'], symbols['bpe_dict']
        sample[start:end] = dat[:end - start]
        sample[symbols['_current_theme']] = theme
        sample[symbols['_esx_handle']] = 1
        # The build adds the BPE dictionary to the requested DAT header size.
        for name in ('_esx_detect',):
            at = symbols[name]
            sample[at:at + 3] = bytes.fromhex('2e01c9')
        # A missing/invalid cold config overlay must not prevent independent
        # DAT initialization. Observe the real main's read/validate ordering.
        end = symbols.get('_bpe_dict_end', symbols['bpe_dict'] + 222)
        sample[symbols['_esx_result']:symbols['_esx_result'] + 2] = b'\0\0'
        sample[symbols['_config_load']:symbols['_config_load'] + 3] = bytes.fromhex('c30011')
        sample[symbols['_bpe_validate']:symbols['_bpe_validate'] + 3] = bytes.fromhex('c32011')
        probe = b'\x2a' + symbols['_esx_result'].to_bytes(2, 'little')
        probe += b'\x11' + (end - start).to_bytes(2, 'little')
        probe += bytes.fromhex('b7ed523e012801af3208182e') + bytes((config_ok, 0xC9))
        sample[0x1100:0x1100 + len(probe)] = probe
        sample[0x1120:0x1128] = bytes.fromhex('3e013209182e01c9')
        for name in ('_esx_fopen', '_esx_fclose', '_dat_open'):
            if name in symbols:
                sample[symbols[name]] = 0xC9
        for name in ('_esx_fread', '_dat_fread'):
            if name in symbols:
                at = symbols[name]
                sample[at:at + 7] = b'\x2a' + symbols['_esx_count'].to_bytes(2, 'little') + b'\x22' + symbols['_esx_result'].to_bytes(2, 'little') + b'\xc9'
        entry = bytes.fromhex('f33158ffdd213412fd217856cd') + symbols['_main'].to_bytes(2, 'little')
        sample[0x1000:0x1000 + len(entry)] = entry
        at = symbols['_reapply_screen_attributes']
        sample[at:at + 8] = bytes.fromhex('3e5a320718c30000')
        result = run(sample, 0x1000, 0, directory, cpu)
        assert result[0x1807] == 0x5A, 'main did not reach the first attribute repaint'
        assert result[0x1808:0x180A] == b'\1\1', 'config access preceded independent DAT read/validation'
        assert result[0x4000:0x5800] == bytes(6144), ('startup exposes cold overlay before clearing pixels', theme)
    print('Real main startup: DAT read/validation before config success/failure; bitmap cleared before repaint, eight cases PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    cpu = 'z80n' if target_kind(symbols) == 'next' else 'z80'
    origin, end = symbols['__crt_org_code'], symbols['__data_compiler_tail']
    dirty = bytearray([0xA5]) * 65536
    dirty[origin:end] = memory[origin:end]
    with tempfile.TemporaryDirectory(prefix='startup-screen-cpu-') as temp:
        directory = Path(temp)
        startup_order(symbols, memory, args.folder, directory, cpu)
        if target_kind(symbols) != 'classic':
            return
        boot = run(dirty, origin, symbols['_main'], directory)
        assert boot[0x5800:0x5900] == bytes(256), 'cold overlay would be visible in top third'
        assert boot[0x4000:0x5800] == bytes([0xA5]) * 6144, 'startup must not clear executable scratch'
        assert boot[0x5900:0x5B00] == bytes([0xA5]) * 512, 'unrelated attributes changed'
        assert boot[0xF500:0xFD00] == bytes([0xA5]) * 2048, 'RX ring changed'
        for theme, attrs in enumerate((*LEGACY, ALTO), 1):
            sample = bytearray(boot)
            start = symbols['_theme_attrs']
            sample[start:start + 20] = attrs[:20]
            sample[symbols['_current_theme']] = theme
            result = execute(sample, f"    call {symbols['_cls_fast']}", directory, 'z80')
            assert result[0x4000:0x5800] == bytes(6144), theme
            top = attrs[0] if theme == 4 else attrs[0] | 0x40
            expected = bytes([top]) * 32 + bytes([top & 0xBF]) * 32
            expected += bytes([attrs[5]]) * 608 + bytes([attrs[1]]) * 32 + bytes([attrs[7]]) * 64
            assert result[0x5800:0x5B00] == expected, theme
    print('Classic startup: hidden cold scratch; bitmap/RX/lower attrs intact; four-theme clear/restoration and ABI PASS')


if __name__ == '__main__':
    main()
