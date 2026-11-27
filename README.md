# MeshCore LoRa OTA bootloaders

Custom nRF52840 bootloaders for the MeshCore LoRa OTA project:
https://github.com/lmartini/meshcore-loraota

This repository combines Luca's RAK and XIAO bootloader trees derived from
https://github.com/oltaco/Adafruit_nRF52_Bootloader_OTAFIX.
The default release builds retain USB, BLE DFU and direct LoRa OTA application reception.
ESP32 MeshCore devices use a different update implementation; these bootloaders are not for ESP32.

## Supported release targets

| Device | BOARD | SoftDevice | Application start |
| --- | --- | --- | --- |
| RAK3401 | wiscore_rak3401 | S140 6.1.1 | 0x26000 |
| RAK4631 | wiscore_rak4631_board | S140 6.1.1 | 0x26000 |
| XIAO nRF52840 with supported SX1262 wiring | xiao_nrf52840_ble_sense | S140 7.3.0 | 0x27000 |
| SenseCAP Solar (optional) | seeed_sensecap_solar | S140 7.3.0 | 0x27000 |

The first three boards form the default release. Solar support is retained from
Luca's XIAO tree; explicitly add it to BOARDS to build it. All use the LP-1.6
receiver code, including its recovery timer changes. Board-specific radio pins
and power control remain selected at compile time. The LoRa image board ID is
3401, 4631 or 52840; XIAO and Solar share 52840, so their application binaries
still need to be selected for the physical device.

## Build requirements

Use your existing working ARM GNU toolchain, GNU make, Python 3, `intelhex`, and
`adafruit-nrfutil`. The published dependency snapshot is included; do not run
`git submodule update` on this repository. See docs/SOURCE_MERGE.md.

For example, install the Python tools in a virtual environment outside this tree:

```
python3 -m venv ~/.venvs/meshcore-bootloader
~/.venvs/meshcore-bootloader/bin/python -m pip install intelhex adafruit-nrfutil
```

With tcsh, expose those tools and your existing compiler:

```
setenv PATH "$HOME/.venvs/meshcore-bootloader/bin:/opt/meshcore-bootloader-tools/toolchain-gccarmnoneeabi/bin:$PATH"
```

The normal board builds remain available:

```
make -j20 BOARD=wiscore_rak3401 LORA_OTA=1 LORA_OTA_BLE=1 DEBUG=0 all
make -j20 BOARD=wiscore_rak4631_board LORA_OTA=1 LORA_OTA_BLE=1 DEBUG=0 all
make -j4 BOARD=xiao_nrf52840_ble_sense LORA_OTA=1 LORA_OTA_BLE=1 DEBUG=0 all
```

Clean the corresponding board before changing build flags or versions. The
release wrapper does this automatically. `GIT_VERSION` sets the bootloader
version; it defaults to `0.9.2-OTAFIX2.3-BP1.4-LP-1.6`. It no longer depends on
`git describe` or carries a hardcoded XIAO-only version.

## Build and publish a release

Commit all source changes first. Release builds reject dirty or untracked source
and reject ignored `Makefile.user` overrides. Pass compiler/tool paths through
Release.mk variables instead. Install GitHub CLI (`gh`) and authenticate before
publishing; local builds do not require GitHub credentials.

```
make -f Release.mk release-build RELEASE_TAG=bootloader-LP-1.6 JOBS=20
```

Default output:
`../../firmware/bootloader-releases/bootloader-LP-1.6/`

Override `INSTALL_DIR` or `RELEASE_DIR` if needed. The output directory must be
outside the repository. A successful build contains nine firmware files, a
source/build manifest, checksums, and release notes. Each board is built with
LORA_OTA=1, LORA_OTA_BLE=1 and DEBUG=0. ELF checks verify USB/BLE linker inputs, the capability footer and
the SVC vector; the linker enforces the memory region sizes. ELF size reports
are included in the manifest and release notes. Review the build output and
hardware-test the images before making a public release.

Tag the exact source commit used for the build, push it, then publish:

```
git tag -a bootloader-LP-1.6 -m "USB BLE LoRa OTA bootloaders LP-1.6"
git push personal main
git push personal bootloader-LP-1.6
make -f Release.mk release-publish RELEASE_TAG=bootloader-LP-1.6
```

The publisher verifies the remote tag against the build manifest, creates a
draft, uploads assets, downloads and checks them, then makes the release public.
An existing release is not overwritten. If upload or verification fails, inspect
the draft before retrying. Do not move a published tag to a different commit.

For a later firmware version, update the Makefile version default and the
Release.mk BOOTLOADER_VERSION default together, commit, and choose a new tag.
A release tag alone does not change the compiled version string.

Optional four-board build:

```
make -f Release.mk release-build RELEASE_TAG=bootloader-LP-1.6-solar BOARDS="wiscore_rak3401 wiscore_rak4631_board xiao_nrf52840_ble_sense seeed_sensecap_solar"
```

## Choosing an asset

| Filename suffix | Contents / intended use |
| --- | --- |
| _s140_6.1.1.zip or _s140_7.3.0.zip | Bootloader + SoftDevice DFU package for a compatible existing USB/BLE DFU bootloader |
| _s140_6.1.1.hex or _s140_7.3.0.hex | Bootloader + SoftDevice for wired programming/recovery |
| update-..._nosd.uf2 | Bootloader self-update through a compatible existing UF2 bootloader; does not install the SoftDevice |

These files do not include a MeshCore application. Keep an application whose
SoftDevice/application-start layout matches the board table. Updating a
SoftDevice can invalidate an application built for another layout. Retaining
BLE support in the new build does not establish that every previous bootloader
can safely install it over BLE; confirm the installed bootloader's DFU support.

Do not upload bootloader assets with the LoRa OTA sender: this receiver updates
the application region, not itself. Application LoRa OTA uses the matching
MeshCore application BIN. DFU ZIP and HEX files are not LoRa application images.

## Tests and provenance

```
env LOTA_TEST_BOARD=3401 python3 tests/lora_ota/test_receiver.py
env LOTA_TEST_BOARD=3401 python3 tests/lora_ota/test_flash.py
env LOTA_TEST_BOARD=4631 python3 tests/lora_ota/test_receiver.py
env LOTA_TEST_BOARD=4631 python3 tests/lora_ota/test_flash.py
env LOTA_TEST_BOARD=52840 python3 tests/lora_ota/test_receiver.py
env LOTA_TEST_BOARD=52840 python3 tests/lora_ota/test_flash.py
python3 tests/bootloader_release/test_release.py
```

Native tests require a host C compiler; release builds require the ARM tools.
See docs/SOURCE_MERGE.md for the source comparison and validation limits.
Original upstream documentation is preserved in README.upstream.md. The old
all-board/tag-triggered GitHub workflow is archived in docs/upstream-githubci.yml.txt;
releases are built and published explicitly through Release.mk.

## License and upstream

The supplied root LICENSE is retained (MIT). Existing Adafruit, Nordic, TinyUSB,
UF2 and other dependency notices remain in place; this package does not relabel
those dependencies as GPL. See each component's included license and notices.
This is a separate bootloader repository from the MeshCore application fork.
Upstream updates should be reviewed and tested against these board layouts,
BLE/USB recovery paths and LoRa OTA behavior before being incorporated.
