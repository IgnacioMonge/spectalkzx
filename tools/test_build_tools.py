#!/usr/bin/env python3
"""Exercise dependency errors and the real trim recipe without compiling Z80 code."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def check_python_guard():
    spec = importlib.util.spec_from_file_location("check_build_python", ROOT / "tools/check_build_python.py")
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    image = SimpleNamespace(Resampling=SimpleNamespace(LANCZOS=1), Image=SimpleNamespace(getdata=lambda: None))
    cases = (
        ((3, 9), None, "Python >=3.10"),
        ((3, 10), None, "pip install -r requirements-build.txt"),
        ((3, 10), SimpleNamespace(Image=image, __version__="9.0.0"), "too old"),
        ((3, 10), SimpleNamespace(Image=object(), __version__="11.3.0"), "Image.Resampling"),
        ((3, 10), SimpleNamespace(Image=image, __version__="9.1.0"), ""),
        ((3, 10), SimpleNamespace(Image=image, __version__="11.3.0"), ""),
    )
    for version, pillow, message in cases:
        errors = io.StringIO()
        with patch.object(sys, "version_info", version), patch.dict(sys.modules, {"PIL": pillow}), contextlib.redirect_stderr(errors):
            status = guard.main()
        assert status == (2 if message else 0), (version, message, errors.getvalue())
        assert message in errors.getvalue()


def check_trim():
    with tempfile.TemporaryDirectory(prefix="spectalk-trim-") as directory:
        root = Path(directory)
        (root / "build").mkdir()
        (root / "tools").mkdir()
        (root / "bin").mkdir()
        (root / "SpecTalkZX.map").write_text("__data_compiler_tail = $5DC4\n")
        (root / "SpecTalkZX_CODE.bin").write_bytes(b"ABCDEFGH")
        # This regression owns packaging; linked layout is checked by normal builds.
        (root / "tools/check_memory_layout.py").write_text("print('layout check stub')\n")
        packer = root / "bin/z88dk-appmake"
        packer.write_text('''#!/bin/sh
while [ "$#" -gt 0 ]; do
    case "$1" in
        -b) binary="$2"; shift;;
        -o) output="$2"; shift;;
    esac
    shift
done
case "$PACK_MODE" in
    fail) printf partial > "$output"; echo "injected appmake error" >&2; exit 7;;
    empty) exit 0;;
    ok) cat "$binary" > "$output";;
esac
''')
        packer.chmod(0o755)
        tap = root / "build/SpecTalkZX.tap"
        temporary = root / "build/SpecTalkZX.tap.trimmed.tap"
        python_command = '"' + Path(sys.executable).as_posix() + '"'
        for mode in ("fail", "empty", "ok"):
            tap.write_bytes(b"previous TAP")
            temporary.write_bytes(b"stale temporary TAP")
            env = dict(os.environ, PATH=str(root / "bin") + os.pathsep + os.environ["PATH"], PACK_MODE=mode)
            # Exercise this temporary fixture, independent of an enclosing make.
            for name in ("MAKEFLAGS", "MAKEOVERRIDES"):
                env.pop(name, None)
            result = subprocess.run(
                ["make", "--no-print-directory", "-f", str(ROOT / "Makefile"), "trim", "NO_COLOR=1",
                 "SHELL=sh", "PLATFORM=classic", "PYTHON=" + python_command,
                 "-o", "build/SpecTalkZX.tap", "-o", "SpecTalkZX.map"],
                cwd=root, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            assert (result.returncode == 0) == (mode == "ok"), result.stdout
            assert tap.read_bytes() == (b"ABCD" if mode == "ok" else b"previous TAP"), result.stdout
            assert not temporary.exists(), (mode, result.stdout)
            assert not (root / "build/trimmed.bin").exists(), (mode, result.stdout)
            if mode != "ok":
                assert "[OK] BSS trimmed" not in result.stdout
                assert "preserved" in result.stdout
            if mode == "fail":
                assert "injected appmake error" in result.stdout


def check_bpe_platform():
    with tempfile.TemporaryDirectory(prefix="spectalk-bpe-platform-") as directory:
        build = Path(directory)
        stamp = build / ".bpe.stamp"
        stamp.touch()
        # Isolate the platform dependency from source modification times.
        os.utime(stamp, (4102444800, 4102444800))
        env = {key: value for key, value in os.environ.items()
               if key not in ("MAKEFLAGS", "MAKEOVERRIDES")}
        for previous in ("classic", "classic48", "classic128", "next", "spectranext"):
            (build / ".bpe-platform").write_text(previous + "\n")
            for target in ("classic", "classic48", "classic128", "next", "spectranext"):
                result = subprocess.run(
                    ["make", "-q", "--no-print-directory", "SHELL=sh",
                     "BUILD_DIR=" + build.as_posix(), "PLATFORM=" + target,
                     "SPXN_DIR=" + build.as_posix(),
                     stamp.as_posix()], cwd=ROOT, env=env, capture_output=True, text=True)
                assert result.returncode == (target != previous), (previous, target, result.stderr)


def check_next_default_goal():
    """PLATFORM=next through the default goal or `evidence` must run the NEX pipeline."""
    env = {key: value for key, value in os.environ.items()
           if key not in ("MAKEFLAGS", "MAKEOVERRIDES")}
    with tempfile.TemporaryDirectory(prefix="spectalk-next-goal-") as directory:
        for goal in ("all", "evidence"):
            result = subprocess.run(
                ["make", "-n", "--no-print-directory", "SHELL=sh", "NO_COLOR=1", "SKIP_CHECK=1",
                 "BUILD_DIR=" + Path(directory).as_posix(), "PLATFORM=next", goal],
                cwd=ROOT, env=env, capture_output=True, text=True)
            assert result.returncode == 0, result.stderr
            assert "next-info" in result.stdout, (goal, "PLATFORM=next did not reach the NEX pipeline")
            assert "trim overlay info" not in result.stdout, (goal, "PLATFORM=next ran the TAP pipeline")


if __name__ == "__main__":
    check_python_guard()
    check_trim()
    check_bpe_platform()
    check_next_default_goal()
    print("Build dependency and trim transaction checks OK")
