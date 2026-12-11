#!/usr/bin/env python3
"""Execute every actual linked frame renderer; compare pixels and measure cycles.

Usage: /usr/bin/python3 tools/test_wireframe_cpu.py [build/wireframe]
No interrupts, ULA contention or hardware timing are simulated by ticks.
"""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def main():
    root = Path(__file__).resolve().parents[1]
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else root/'build/wireframe'
    symbols = {k: int(v, 16) for k, v in re.findall(
        r'^(\w+)\s*= \$([\dA-F]+)', (out/'wireframe.map').read_text(), re.M)}
    code = (out/'wireframe.bin').read_bytes()
    expected_frames = (out/'frames.bin').read_bytes()
    cycles = []
    with tempfile.TemporaryDirectory(prefix='wireframe-cpu-') as temp:
        temp = Path(temp)
        for n in range(48):
            memory = bytearray([0xA5])*65536
            memory[0x4000:0x5B00] = (out/"about.scr").read_bytes()
            memory[0x6000:0x6000+len(code)] = code
            draw = symbols['draw']
            memory[0x2000:0x2009] = bytes([0x31,0,0xFF,0xCD,draw & 255,draw >> 8,0xC3,0,0])
            pointer = symbols['frame_table']+n*4 if 'frame_table' in symbols else symbols['frames']+n*800
            memory[symbols['frame_ptr']:symbols['frame_ptr']+2] = pointer.to_bytes(2,'little')
            before = bytes(memory)
            (temp/'in.bin').write_bytes(memory)
            r = subprocess.run(['z88dk-ticks','-pc','2000','-start','2000','-end','0000',
                                '-counter','1000000','-output',str(temp/'out.bin'),str(temp/'in.bin')],
                               capture_output=True,text=True,timeout=10,check=True)
            after = (temp/'out.bin').read_bytes()[:65536]
            assert len(after) == 65536
            allowed = set(range(0xFE00,0xFF00))
            for y in range(80):
                sy = 24+y
                addr = 0x4000 | ((sy & 0xC0) << 5) | ((sy & 7) << 8) | ((sy & 0x38) << 2) | 11
                expected = expected_frames[n*800+y*10:n*800+(y+1)*10]
                assert after[addr:addr+10] == expected, (n,y)
                allowed.update(range(addr,addr+10))
            if 'frame_buffer' in symbols:
                allowed.update(range(symbols['frame_buffer'],symbols['bss_end']))
            for addr,(old,new) in enumerate(zip(before,after)):
                assert old == new or addr in allowed, (n,hex(addr),old,new)
            cycles.append(int(re.findall(r'\d+',r.stdout)[-1])-37)  # LD SP, CALL and JP fixture.
    report = {'frames':48,'pixels_and_write_guards':'PASS','cycles_min':min(cycles),
              'cycles_max':max(cycles),'cycles_mean':round(sum(cycles)/48,1),
              'cycles':cycles,'excludes':'interrupts and ULA contention'}
    (out/'cpu.json').write_text(json.dumps(report,indent=2)+'\n')
    print({k:v for k,v in report.items() if k != 'cycles'})


if __name__ == '__main__':
    main()
