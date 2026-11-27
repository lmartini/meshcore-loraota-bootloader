# Source merge and validation

Inputs: Luca's uploaded bootloader-sources.tar.gz, containing:

- Adafruit_nRF52_Bootloader_OTAFIX: reported Git description
  0.9.2-OTAFIX2.3-BP1.4-2-g3a75482-dirty.
- Adafruit_nRF52_Bootloader_XIAO: reported Git description
  0.9.2-OTAFIX2.3-BP1.4-dirty.
- Both reported origin: https://github.com/oltaco/Adafruit_nRF52_Bootloader_OTAFIX.git.

The archive has source snapshots, not Git metadata. The publication instructions
use upstream commit 3a75482 as the ancestry and overlay this source snapshot.
No source history from the upload is invented.

## Merge decisions

The XIAO tree supplies the combined board-aware implementation:

- src/boards/boards.c: WisBlock pin 34 handling restricted to RAK board IDs.
- src/boards/xiao_nrf52840_ble_sense: S140 7.3.0, board ID 52840 and button guard.
- src/boards/seeed_sensecap_solar: retained optional board from the XIAO tree.
- src/lora_ota/radio.c: XIAO/Solar pins and RX enable, guarded by board ID.
- src/lora_ota/abi.h: application start 0x27000 for XIAO/Solar, 0x26000 for RAK.
- tools/lora_ota.py and native flash/receiver tests: corresponding board support.

The receiver/flash/boot transfer implementation is otherwise unchanged from the
supplied trees. In particular, receiver.c and boot.c were identical in the inputs;
the supplied LP-1.6 timing helpers and 10-second baseline recovery paths are retained.
This is a source consolidation, not a new radio protocol revision.

The OTAFIX Makefile was used as the base, with a deterministic shared LP-1.6
version in place of the Git-description expression. RAK board comments were
updated to reflect optional BLE retention. Publication adds Release.mk,
tools/bootloader_release.py and its offline workflow tests.

A receiver test hardcoded 3401 as a wrong-board image; that is incorrect when the
test itself targets 3401. The test now chooses a different board ID. Firmware
validation behavior is unchanged. The ELF/SVC check now accepts --ble and checks
for BLE capability and linker inputs in combined builds instead of always requiring
BLE to be absent. Linker-map checks tolerate LTO inlining of entry-point symbols;
the capability footer also verifies the expected board and application layout.

## Dependencies

Files common to the two uploaded lib directories were identical. The OTAFIX
snapshot additionally contained roughly 1.9 GB of nested optional TinyUSB MCU
SDKs. The smaller XIAO dependency snapshot is retained, including the supplied
nRF52 dependencies. Optional foreign-MCU SDKs and local virtual environments,
build outputs, caches and Git metadata are excluded.

The archive lacks the modified submodules' commit identities. Therefore lib/nrfx,
lib/tinyusb and lib/uf2 must be committed as ordinary vendored directories in the
new repository. Reusing the original upstream gitlinks would lose supplied
changes. Root .gitmodules is removed, and the setup instructions explicitly
replace the gitlinks. Existing component license files are retained.

## Verification performed on the prepared snapshot

- 12 receiver tests and 8 flash tests for each of board IDs 3401, 4631 and 52840:
  60 native tests total, with undefined-behavior sanitizer enabled.
- 10 offline build/publish workflow tests, including stale/dirty source rejection,
  failed builds, checksum failures, wrong remote tags and failed uploads.
- GNU make dry-run for all four supported boards and the release wrapper.
- Python source compilation checks for the release helper and changed tests.

No ARM toolchain was available in the preparation environment. Consequently no
new bootloader binary, measured ARM flash size, linked ELF validation or hardware
validation is claimed here. The local release build performs linking, size
reporting and the ELF/SVC/BLE check using your ARM toolchain. Optional Solar
uses the 52840 native-test board identity; it was not tested on physical hardware.
