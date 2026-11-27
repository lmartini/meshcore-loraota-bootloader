#!/usr/bin/env python3
"""Check the linked production bootloader's required pre-SoftDevice SVC handler."""
import argparse
import struct
import subprocess
from pathlib import Path
from intelhex import IntelHex

parser = argparse.ArgumentParser()
parser.add_argument('elf', type=Path)
parser.add_argument('--nm', default='arm-none-eabi-nm')
parser.add_argument('--ble', action='store_true', help='Require BLE DFU in USB/BLE/LoRa builds')
parser.add_argument('--board', type=int, choices=(3401, 4631, 52840))
args = parser.parse_args()
image = IntelHex(str(args.elf.with_suffix('.hex')))
symbols = {}
for line in subprocess.check_output([args.nm, str(args.elf)], text=True).splitlines():
    fields = line.split()
    if len(fields) == 3:
        address, kind, name = fields
        symbols[name] = (int(address, 16), kind)
for name in ('SVC_Handler', 'C_SVC_Handler'):
    assert name in symbols, 'Missing required symbol: ' + name
assert symbols['SVC_Handler'][1] == 'T', 'SVC_Handler is not a strong definition'
vector = struct.unpack('<I', image.tobinstr(start=0xF4000 + 11*4, size=4))[0]
assert vector & 1, 'SVC handler is not a Thumb entry'
assert (vector & ~1) == (symbols['SVC_Handler'][0] & ~1), 'SVC vector mismatch'
assert image.tobinstr(start=vector & ~1, size=2) != b'\xfe\xe7', 'SVC infinite loop'
assert 0xF4000 <= (vector & ~1) < 0xFD7C0, 'Handler outside bootloader region'
# LTO may inline/remove usb_init, tusb_init and the BLE entry point.
# Check linker inputs instead of requiring those optional standalone symbols.
caps = struct.unpack('<8I', image.tobinstr(start=0xFD7C0, size=32))
assert caps[0:2] == (0x3143504C, 1), 'Missing/invalid LoRa OTA capability footer'
assert bool(caps[7] & 1) == args.ble, 'BLE capability flag mismatch'
if args.board is not None:
    expected_start = 0x27000 if args.board == 52840 else 0x26000
    assert caps[2:7] == (args.board, expected_start, 0xD4000, 0x2003FF80, 0xFF080), 'Board/layout mismatch'
link_map = Path(str(args.elf) + '.map').read_text()
for obj in ('/src/usb/usb.o', '/tusb.o'):
    assert obj in link_map, 'Missing USB linker input: ' + obj
assert ('/dfu_transport_ble.o' in link_map) == args.ble, 'Unexpected BLE DFU linker inputs'
print('PASS:', args.elf.name, 'strong SVC fallback, correct vector, USB input present, BLE DFU input ' + ('present' if args.ble else 'absent'))
