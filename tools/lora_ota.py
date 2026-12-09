#!/usr/bin/env python3
"""LoRa OTA v1 framing and stop-and-wait sender core (Python 3, stdlib only).

The exchange callback must use a radio configured as documented in LORA_OTA.md.
This module does not turn an unmodified MeshCore companion into a raw LoRa modem.
"""
import argparse
import hashlib
import hmac
import json
import secrets
import struct
from pathlib import Path

APP_START, APP_END, MAILBOX = 0x26000, 0xD4000, 0x2003FF80
CHUNK, TAG, ABI = 224, 16, 1
BEGIN, DATA, END, STATUS, ACK = 1, 2, 3, 4, 0x80
READY, WRITTEN, DONE, BAD_STATE, BAD_IMAGE, IO_ERROR = range(6)


def app_start(board: int) -> int:
    return 0x27000 if board == 52840 else APP_START


def validate_image(image: bytes, board: int) -> dict:
    start = app_start(board)
    if board not in (3401, 4631, 52840, 9033) or not CHUNK <= len(image) <= APP_END - start:
        raise ValueError("Unsupported board or image size; use the application firmware.bin")
    sp, pc = struct.unpack_from("<II", image)
    if not (0x20006000 < sp <= MAILBOX and sp % 8 == 0 and pc & 1 and
            start + 8 <= (pc & ~1) < start + len(image)):
        raise ValueError("Invalid application vectors / mailbox reservation")
    marker = struct.pack("<16sIIII", b"MeshCoreLoRaOTA1", ABI, board, start, 0)
    offset = image.find(marker)
    if offset < 0 or offset % 4 or image.find(marker, offset + 1) != -1:
        raise ValueError("Image lacks the matching LoRa OTA boot-confirmation marker")
    return {"abi": ABI, "board": board, "app_start": start,
            "size": len(image), "sha256": hashlib.sha256(image).hexdigest()}


def frame(kind: int, transfer: int, offset: int, payload: bytes, key: bytes) -> bytes:
    if len(key) != 16 or not any(key) or not 0 < transfer <= 0xffffffff or len(payload) > CHUNK:
        raise ValueError("Invalid key, transfer ID, or payload length")
    body = struct.pack("<2sBBII", b"LO", ABI, kind, transfer, offset) + payload
    return body + hmac.digest(key, body, "sha256")[:TAG]


def begin_frame(image: bytes, board: int, transfer: int, key: bytes) -> bytes:
    manifest = validate_image(image, board)
    payload = struct.pack("<III32s", board, manifest["app_start"], len(image), bytes.fromhex(manifest["sha256"]))
    return frame(BEGIN, transfer, 0, payload, key)


def parse_ack(packet: bytes, transfer: int, key: bytes) -> tuple[int, int]:
    if len(packet) != 29 or not hmac.compare_digest(hmac.digest(key, packet[:-TAG], "sha256")[:TAG], packet[-TAG:]):
        raise ValueError("Invalid ACK authentication or length")
    magic, abi, kind, tid, offset = struct.unpack_from("<2sBBII", packet)
    if (magic, abi, kind, tid) != (b"LO", ABI, ACK, transfer):
        raise ValueError("ACK is for another protocol or transfer")
    return packet[12], offset


def send_image(image: bytes, board: int, key: bytes, exchange, *, transfer=None,
               retries=10, timeout=1.0, progress=None) -> dict:
    """Send using exchange(packet, timeout_seconds) -> ACK bytes or None.

    exchange must return promptly on timeout and ignore unrelated radio traffic.
    Retrying a frame is safe: the receiver ACKs the next durable byte offset.
    On failure retain the key, create a new transfer ID, and restart from byte 0.
    No cross-reset resume is promised.
    """
    manifest = validate_image(image, board)
    transfer = transfer or secrets.randbelow(0xffffffff) + 1

    def transact(packet, expected, allowed_offsets):
        for _ in range(retries):
            response = exchange(packet, timeout)
            if response is None:
                continue
            try:
                status, offset = parse_ack(response, transfer, key)
            except ValueError:
                continue
            if status in (BAD_STATE, BAD_IMAGE, IO_ERROR):
                raise RuntimeError(f"Receiver rejected transfer: status={status}, offset={offset}")
            if status in expected and allowed_offsets(offset):
                return offset
        raise TimeoutError("LoRa OTA ACK timeout; retain the key for recovery")

    offset = transact(begin_frame(image, board, transfer, key), (READY, WRITTEN, DONE),
                      lambda n: n <= len(image) and (n == len(image) or n % CHUNK == 0))
    while offset < len(image):
        data = image[offset:offset + CHUNK]
        next_offset = offset + len(data)
        transact(frame(DATA, transfer, offset, data, key), (WRITTEN,), lambda n: n == next_offset)
        offset = next_offset
        if progress:
            progress(offset, len(image))
    transact(frame(END, transfer, len(image), b"", key), (DONE,), lambda n: n == len(image))
    return dict(manifest, transfer=transfer)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Validate an application binary for direct LoRa OTA")
    parser.add_argument("firmware", type=Path)
    parser.add_argument("--board", type=int, choices=(3401, 4631, 52840, 9033), required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(validate_image(args.firmware.read_bytes(), args.board), indent=2))
    except (ValueError, OSError) as error:
        parser.exit(1, f"Error: {error}\n")
