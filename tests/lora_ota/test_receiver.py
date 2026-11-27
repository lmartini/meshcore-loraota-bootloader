#!/usr/bin/env python3
"""Run from any directory; requires Python 3 and a native C compiler."""
import ctypes
import hashlib
import hmac
import importlib.util
import os
from pathlib import Path
import random
import struct
import subprocess
import tempfile
import unittest

BOARD = int(os.environ.get("LOTA_TEST_BOARD", "4631"))

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("lota", ROOT / "tools/lora_ota.py")
lota = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lota)
if BOARD == 52840: lota.APP_START = 0x27000
TEMP = tempfile.TemporaryDirectory()
source = ROOT / "src/lora_ota"
so = Path(TEMP.name) / "receiver.so"
subprocess.run([os.environ.get("CC", "cc"), "-shared", "-fPIC", "-std=c11", "-O1", "-g",
                "-Wall", "-Wextra", "-Werror", f"-DLOTA_BOARD_ID={BOARD}", "-fsanitize=undefined", "-fno-sanitize-recover=all",
                "-I" + str(source), "-I" + str(source / "vendor/sha256"),
                str(Path(__file__).with_name("native.c")), str(source / "receiver.c"),
                str(source / "vendor/sha256/sha256.c"), "-o", str(so)], check=True)
lib = ctypes.CDLL(str(so))
lib.test_init.argtypes = [ctypes.c_uint32, ctypes.c_char_p]
lib.test_receive.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p]
lib.test_receive.restype = ctypes.c_size_t
lib.test_value.argtypes = [ctypes.c_uint]
lib.test_fail.argtypes = [ctypes.c_uint]
lib.test_sha.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p]
lib.lota_hmac.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p]
KEY = bytes(range(1, 17))
TID = 0x12345678


def image(size=9001, board=BOARD):
    data = bytearray((i * 17 + 3) & 255 for i in range(size))
    struct.pack_into("<II", data, 0, lota.MAILBOX, lota.APP_START + 0x101)
    struct.pack_into("<16sIIII", data, 256, b"MeshCoreLoRaOTA1", 1, board, lota.APP_START, 0)
    return bytes(data)


class ReceiverTest(unittest.TestCase):
    def setUp(self):
        lib.test_init(BOARD, KEY)
        self.image = image()

    def receive(self, packet):
        out = ctypes.create_string_buffer(252)
        n = lib.test_receive(packet, len(packet), out)
        return bytes(out.raw[:n]) if n else None

    def ack(self, packet):
        return lota.parse_ack(self.receive(packet), TID, KEY)

    def begin(self):
        return self.ack(lota.begin_frame(self.image, BOARD, TID, KEY))

    def block(self, offset=0, data=None):
        return lota.frame(lota.DATA, TID, offset,
                          self.image[offset:offset + lota.CHUNK] if data is None else data, KEY)

    def test_sha_and_hmac_against_python(self):
        for n in (0, 1, 55, 56, 63, 64, 65, 1000, 9001):
            data = self.image[:n]
            out = ctypes.create_string_buffer(32)
            lib.test_sha(data, len(data), out)
            self.assertEqual(out.raw, hashlib.sha256(data).digest())
            lib.lota_hmac(KEY, data, len(data), out)
            self.assertEqual(out.raw, hmac.digest(KEY, data, "sha256"))

    def test_idle_handshake_does_not_write_flash(self):
        self.assertEqual(self.begin(), (lota.READY, 0))
        self.assertEqual(self.begin(), (lota.READY, 0))
        self.assertEqual(lib.test_value(0), 0)
        self.assertEqual(lib.test_value(3), 0)

    def test_authentication_and_corruption(self):
        packet = lota.begin_frame(self.image, BOARD, TID, KEY)
        for i in range(len(packet)):
            corrupt = bytearray(packet); corrupt[i] ^= 1
            self.assertIsNone(self.receive(bytes(corrupt)))
        self.assertEqual(lib.test_value(0), 0)

    def test_wrong_board_and_oversize(self):
        for board, start, size in ((4631 if BOARD == 3401 else 3401, lota.APP_START, 9001), (BOARD, 0x26000 if BOARD == 52840 else 0x27000, 9001),
                                   (BOARD, lota.APP_START, 0xffffffff), (BOARD, lota.APP_START, 0)):
            p = struct.pack("<III32s", board, start, size, bytes(32))
            self.assertEqual(self.ack(lota.frame(lota.BEGIN, TID, 0, p, KEY))[0], lota.BAD_IMAGE)
        self.assertEqual(lib.test_value(3), 0)

    def test_first_block_vectors_before_erase(self):
        self.begin()
        invalid = bytes(224)
        self.assertEqual(self.ack(self.block(data=invalid))[0], lota.BAD_IMAGE)
        self.assertEqual(lib.test_value(0), 0)
        self.assertEqual(lib.test_value(3), 0)

    def test_order_and_duplicates(self):
        self.begin()
        self.assertEqual(self.ack(self.block(224))[0], lota.BAD_STATE)
        self.assertEqual(lib.test_value(0), 0)
        self.assertEqual(self.ack(self.block()), (lota.WRITTEN, 224))
        self.assertEqual(self.ack(self.block()), (lota.WRITTEN, 224))
        self.assertEqual(lib.test_value(0), 1)
        self.assertEqual(lib.test_value(1), 1)
        changed = bytearray(self.image[:224]); changed[100] ^= 1
        self.assertEqual(self.ack(self.block(data=bytes(changed)))[0], lota.BAD_IMAGE)
        self.assertEqual(lib.test_value(1), 1)

    def test_failed_erase_and_write_never_allow_idle_boot(self):
        for fail in (1, 2):
            lib.test_init(BOARD, KEY); self.begin(); lib.test_fail(fail)
            self.assertEqual(self.ack(self.block())[0], lota.IO_ERROR)
            self.assertEqual(lib.test_value(3), 1)
            self.assertEqual(lib.test_value(4), 0)
            self.assertEqual(lib.test_value(6), 1)
            # A new authenticated transfer may restart, but the destructive
            # latch stays set: an idle timeout cannot boot the old image.
            lib.test_fail(0)
            self.receive(lota.begin_frame(self.image, BOARD, TID + 1, KEY))
            self.assertEqual(lib.test_value(3), 1)

    def test_truncated_and_overflow_packets(self):
        self.begin()
        for offset, data in ((0xffffffff, b"x"), (9001, b"x"), (1, bytes(224)), (0, b"x"), (0, b"")):
            self.assertEqual(self.ack(self.block(offset, data))[0], lota.BAD_STATE)
        self.assertEqual(lib.test_value(0), 0)
        packet = lota.begin_frame(self.image, BOARD, TID, KEY)
        for n in range(len(packet)):
            self.assertIsNone(self.receive(packet[:n]))

    def test_hash_failure_does_not_activate(self):
        self.begin()
        for offset in range(0, len(self.image), lota.CHUNK):
            data = self.image[offset:offset + lota.CHUNK]
            if offset == 224: data = bytes([data[0] ^ 1]) + data[1:]
            self.ack(self.block(offset, data))
        self.assertEqual(self.ack(lota.frame(lota.END, TID, len(self.image), b"", KEY))[0], lota.BAD_IMAGE)
        self.assertEqual(lib.test_value(5), 0)

    def test_full_sender_with_lost_acks_and_partial_final_word(self):
        dropped = set()
        def exchange(packet, timeout):
            result = self.receive(packet)
            kind, offset = packet[3], struct.unpack_from("<I", packet, 8)[0]
            tag = (kind, offset)
            if tag not in dropped and (kind != lota.DATA or offset % (224 * 7) == 0):
                dropped.add(tag); return None
            return result
        result = lota.send_image(self.image, BOARD, KEY, exchange, transfer=TID)
        self.assertEqual(result["size"], len(self.image))
        self.assertEqual(lib.test_value(0), 1)
        self.assertEqual(lib.test_value(1), (len(self.image) + 223) // 224)
        self.assertEqual(lib.test_value(2), 1) # repeated END did not re-commit
        self.assertEqual(lib.test_value(5), 1)

    def test_maximum_image(self):
        data = image(lota.APP_END - lota.APP_START)
        lota.send_image(data, BOARD, KEY, lambda p, t: self.receive(p), transfer=TID)
        self.assertEqual(lib.test_value(4), len(data))

    def test_random_authenticated_inputs_under_ubsan(self):
        rng = random.Random(31)
        self.begin()
        for _ in range(10000):
            payload = rng.randbytes(rng.randrange(225))
            self.receive(lota.frame(rng.randrange(256), TID, rng.randrange(2**32), payload, KEY))
        self.assertEqual(lib.test_value(0), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
