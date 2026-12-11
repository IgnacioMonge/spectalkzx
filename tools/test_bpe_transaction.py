#!/usr/bin/env python3
"""Small regression check for BPE backup/restore transactions.

A restore replaces only files that still hold what the BPE pass wrote: an
edit made after an interrupted build stops it before any file changes.
"""

import hashlib
import os
import shutil
import tempfile

import bpe_build as bpe


def tree_hashes(root):
    result = {}
    for rel_path, _ in bpe.BACKUP_FILES:
        with open(os.path.join(root, rel_path), "rb") as source:
            result[rel_path] = hashlib.sha256(source.read()).digest()
    return result


API_SOURCE = b"#define BPE_HELP_OFFSET 0\n"
EDIT = b"/* edited after the interrupted build */\n"


def make_sources(root):
    for rel_path, name in bpe.BACKUP_FILES:
        path = os.path.join(root, rel_path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = bytes(bpe.EXPECTED_DAT_SIZE) if name == "SPECTALK.DAT" else name.encode()
        if name == "overlay_api.h":
            data = API_SOURCE
        with open(path, "wb") as output:
            output.write(data)


def read(path):
    with open(path, "rb") as source:
        return source.read()


def transform(root):
    """Rewrite every backed-up file through the pass's own writer."""
    for rel_path, _ in bpe.BACKUP_FILES:
        path = os.path.join(root, rel_path)
        bpe.write_transformed(path, read(path).decode() + "patched")


def edited_after_pass(root, baseline):
    bpe.prepare_backup()
    api = os.path.join(root, "overlay", "overlay_api.h")
    bpe.patch_overlay_api_offsets(api, 4321, {})
    assert read(api) == b"#define BPE_HELP_OFFSET 4321" + os.linesep.encode()
    with open(api, "ab") as output:
        output.write(EDIT)
    before = tree_hashes(root)
    for step in (bpe.restore_backup, bpe.prepare_backup):     # make restore_bpe, then the next make
        try:
            step()
        except SystemExit as error:
            assert "overlay/overlay_api.h changed after the BPE pass wrote it" in str(error).replace(os.sep, "/"), error
        else:
            raise AssertionError(f"{step.__name__}() overwrote overlay/overlay_api.h, "
                                 "edited after the BPE pass wrote it")
        assert tree_hashes(root) == before, "a refused restore changed files"
        assert os.path.isdir(bpe.BACKUP_DIR), "a refused restore dropped the backup"

    # The recovery the message gives: the edit goes onto the original, copied back.
    original = os.path.join(bpe.BACKUP_DIR, "overlay_api.h")
    with open(original, "ab") as output:
        output.write(EDIT)
    shutil.copy2(original, api)
    assert bpe.restore_backup()
    assert read(api) == API_SOURCE + EDIT
    with open(api, "wb") as output:
        output.write(API_SOURCE)
    assert tree_hashes(root) == baseline
    assert not os.path.exists(bpe.BACKUP_DIR)


def main():
    saved = bpe.ROOT, bpe.BUILD_DIR, bpe.BPE_STAMP, bpe.BACKUP_DIR
    try:
        with tempfile.TemporaryDirectory() as root:
            bpe.ROOT = root
            bpe.BUILD_DIR = os.path.join(root, "build")
            bpe.BPE_STAMP = os.path.join(bpe.BUILD_DIR, ".bpe.stamp")
            bpe.BACKUP_DIR = os.path.join(bpe.BUILD_DIR, "bpe_originals")

            make_sources(root)
            baseline = tree_hashes(root)
            edited_after_pass(root, baseline)

            bpe.prepare_backup()
            transform(root)
            assert bpe.restore_backup()
            assert tree_hashes(root) == baseline
            assert not os.path.exists(bpe.BACKUP_DIR)

            real_build = bpe.build_bpe
            try:
                def fail_after_mutation(platform):
                    assert platform == "next"
                    path = os.path.join(root, "src", "spectalk.c")
                    bpe.write_transformed(path, read(path).decode() + bpe.BPE_POISON_MARKER)
                    raise RuntimeError("injected failure")

                bpe.build_bpe = fail_after_mutation
                try:
                    bpe.main("next")
                except RuntimeError as error:
                    assert str(error) == "injected failure"
                else:
                    raise AssertionError("injected build failure was swallowed")
            finally:
                bpe.build_bpe = real_build
            assert tree_hashes(root) == baseline
            assert not os.path.exists(bpe.BACKUP_DIR)

            bpe.prepare_backup()
            os.remove(os.path.join(bpe.BACKUP_DIR, bpe.BACKUP_FILES[-1][1]))
            live_before = tree_hashes(root)
            try:
                bpe.restore_backup()
            except SystemExit:
                pass
            else:
                raise AssertionError("incomplete backup was accepted")
            assert tree_hashes(root) == live_before
            assert os.path.isdir(bpe.BACKUP_DIR)
    finally:
        bpe.ROOT, bpe.BUILD_DIR, bpe.BPE_STAMP, bpe.BACKUP_DIR = saved

    print("BPE transaction check OK")


if __name__ == "__main__":
    main()
