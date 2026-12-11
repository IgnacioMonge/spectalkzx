#!/usr/bin/env python3
"""Run the actual Spectranext time conversion at NTP era boundaries."""

from pathlib import Path
import subprocess
import tempfile


source = (Path(__file__).resolve().parents[1] / "overlay/spectranext_clock_ovl.c").read_text()
conversion = source[source.index("static uint8_t ge24"):source.index("static uint8_t fetch_utc")]
harness = r"""
#include <stdint.h>
#include <stdio.h>
""" + conversion + r"""
int main(void) {
    unsigned long value;
    while (scanf("%lu", &value) == 1) {
        uint8_t stamp[4] = {value >> 24, value >> 16, value >> 8, value};
        uint8_t hour, minute, second;
        decode_time(stamp, &hour, &minute, &second);
        printf("%u %u %u\n", hour, minute, second);
    }
    return 0;
}
"""

samples = [0, 1, 59, 60, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFE, 0xFFFFFFFF]
samples += [(n * 2654435761) & 0xFFFFFFFF for n in range(1024)]
with tempfile.TemporaryDirectory(prefix="spectalk-ntp-") as directory:
    binary = str(Path(directory) / "ntp")
    subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", "-x", "c", "-", "-o", binary],
                   input=harness, text=True, check=True)
    result = subprocess.run([binary], input="".join(f"{s}\n" for s in samples),
                            text=True, capture_output=True, check=True)

for stamp, line in zip(samples, result.stdout.splitlines()):
    seconds = (stamp + (0 if stamp & 0x80000000 else 1 << 32)) % 86400
    assert tuple(map(int, line.split())) == (seconds // 3600, seconds // 60 % 60, seconds % 60), stamp
assert len(result.stdout.splitlines()) == len(samples)
print("Spectranext NTP era conversion: 1032 boundary and sampled cases OK")
