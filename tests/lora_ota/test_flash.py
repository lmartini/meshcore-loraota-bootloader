#!/usr/bin/env python3
"""Linux-only flash-state tests; no radio/peripheral emulation is claimed."""
import ctypes
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

BOARD = int(os.environ.get("LOTA_TEST_BOARD", "4631"))
START = 0x27000 if BOARD == 52840 else 0x26000

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
SOURCE = ROOT / "src/lora_ota"
TEMP = tempfile.TemporaryDirectory()
so = Path(TEMP.name) / "flash.so"
subprocess.run([os.environ.get("CC", "cc"), "-shared", "-fPIC", "-std=c11", "-O1", "-g",
                "-Wall", "-Wextra", "-Werror", "-Wno-int-to-pointer-cast", f"-DLOTA_BOARD_ID={BOARD}",
                "-fsanitize=undefined", "-fno-sanitize-recover=all",
                "-I" + str(HERE / "fakes"), "-I" + str(SOURCE),
                "-I" + str(SOURCE / "vendor/sha256"), str(HERE / "flash_native.c"),
                str(SOURCE / "receiver.c"), str(SOURCE / "vendor/sha256/sha256.c"),
                "-o", str(so)], check=True)
lib = ctypes.CDLL(str(so))
lib.flash_reset.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
lib.flash_begin_cut.argtypes = [ctypes.c_uint]
lib.flash_finish_cut.argtypes = [ctypes.c_uint]
lib.flash_write_cut.argtypes = [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_uint]
if lib.flash_map() != 0:
    raise RuntimeError("Could not reserve native test flash mapping")


class FlashTest(unittest.TestCase):
    def setUp(self):
        image = bytearray((i * 13) & 255 for i in range(9001))
        struct.pack_into("<II", image, 0, 0x2003ff80, START + 0x101)
        struct.pack_into("<16sIIII", image, 256, b"MeshCoreLoRaOTA1", 1, BOARD, START, 0)
        self.image = bytes(image)
        self.reset()

    def reset(self):
        lib.flash_reset(self.image, len(self.image))

    def write_all(self):
        self.assertEqual(lib.flash_begin_cut(0), 0)
        for offset in range(0, len(self.image), 224):
            block = self.image[offset:offset+224]
            self.assertEqual(lib.flash_write_cut(offset, block, len(block), 0), 0)

    def test_invalidation_before_first_app_write(self):
        lib.flash_begin_cut(0)
        count = lib.flash_operations()
        for cut in range(1, count + 1):
            self.reset()
            self.assertEqual(lib.flash_begin_cut(cut), 2)
            self.assertFalse(lib.flash_bootable())
            self.assertEqual(ctypes.string_at(START, 224), bytes([0x5a]) * 224)
            self.assertTrue(lib.flash_protected())

    def test_power_loss_during_first_block(self):
        for cut in range(1, 58): # page erase plus 56 word writes
            self.reset(); lib.flash_begin_cut(0)
            self.assertEqual(lib.flash_write_cut(0, self.image[:224], 224, cut), 2)
            self.assertFalse(lib.flash_bootable())
            self.assertTrue(lib.flash_protected())

    def test_partial_transfer_session_survives_ram_loss(self):
        self.assertEqual(lib.flash_begin_cut(0), 0)
        self.assertEqual(lib.flash_write_cut(0, self.image[:224], 224, 0), 0)
        self.assertFalse(lib.flash_bootable())
        self.assertEqual(lib.flash_recover_session(), 1)

    def test_pages_and_final_partial_word(self):
        self.write_all()
        self.assertEqual(ctypes.string_at(START, len(self.image)), self.image)
        self.assertEqual(ctypes.string_at(START + len(self.image), 3), b"\xff" * 3)
        self.assertFalse(lib.flash_bootable())
        self.assertEqual(lib.flash_finish_cut(0), 0)
        self.assertTrue(lib.flash_bootable())
        self.assertTrue(lib.flash_protected())

    def test_commit_cuts_activate_only_after_last_write(self):
        self.write_all(); lib.flash_finish_cut(0)
        count = lib.flash_operations()
        for cut in range(1, count + 1):
            self.reset(); self.write_all()
            self.assertEqual(lib.flash_finish_cut(cut), 2)
            self.assertEqual(bool(lib.flash_bootable()), cut == count)
            self.assertTrue(lib.flash_protected())

    def test_trial_reset_and_persistent_confirmation(self):
        self.write_all(); self.assertEqual(lib.flash_finish_cut(0), 0)
        self.assertTrue(lib.flash_trial())
        self.assertFalse(lib.flash_bootable()) # a reset before app confirmation must recover
        lib.flash_confirm()
        self.assertTrue(lib.flash_bootable()) # no retained RAM / GPREGRET dependency
        self.assertTrue(lib.flash_trial())
        self.assertTrue(lib.flash_bootable())

    def test_missing_app_marker_is_rejected(self):
        self.image = self.image[:256] + bytes(32) + self.image[288:]
        self.reset(); self.write_all()
        self.assertEqual(lib.flash_finish_cut(0), 1)
        self.assertFalse(lib.flash_bootable())

    def test_protected_bounds(self):
        lib.flash_begin_cut(0)
        self.assertEqual(lib.flash_write_cut(0xae000, b"x", 1, 0), 1)
        self.assertEqual(lib.flash_write_cut(0xffffffff, b"xxxx", 4, 0), 1)
        self.assertTrue(lib.flash_protected())


if __name__ == "__main__":
    unittest.main(verbosity=2)
