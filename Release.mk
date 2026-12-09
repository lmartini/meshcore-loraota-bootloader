# Release wrapper, independent of the upstream board-specific Makefile.
.DEFAULT_GOAL := help
PYTHON ?= python3
GH ?= gh
BUILD_MAKE ?= make
JOBS ?= 4
CROSS_COMPILE ?= arm-none-eabi-
NRFUTIL ?= adafruit-nrfutil
BOOTLOADER_VERSION ?= 0.9.2-OTAFIX2.3-BP1.4-LP-1.6
BOARDS ?= wiscore_rak3401 wiscore_rak4631_board xiao_nrf52840_ble_sense seeed_sensecap_solar promicro_e22_900m33s nice_nano_e22_900m33s
INSTALL_DIR ?= ../../firmware
RELEASE_DIR ?= $(INSTALL_DIR)/bootloader-releases
RELEASE_REPO ?= lmartini/meshcore-loraota-bootloader
RELEASE_TAG ?=

.PHONY: help release-build release-publish
help:
	@echo 'make -f Release.mk release-build RELEASE_TAG=bootloader-LP-1.6'
	@echo 'make -f Release.mk release-publish RELEASE_TAG=bootloader-LP-1.6'
	@echo 'Optional: JOBS=20 CROSS_COMPILE=/path/to/arm-none-eabi-'
	@echo 'Board selection: BOARDS="wiscore_rak3401 wiscore_rak4631_board xiao_nrf52840_ble_sense seeed_sensecap_solar promicro_e22_900m33s"'

release-build:
	"$(PYTHON)" tools/bootloader_release.py build --tag "$(RELEASE_TAG)" --repo "$(RELEASE_REPO)" --directory "$(RELEASE_DIR)" --make "$(BUILD_MAKE)" --jobs "$(JOBS)" --cross "$(CROSS_COMPILE)" --nrfutil "$(NRFUTIL)" --version "$(BOOTLOADER_VERSION)" $(foreach b,$(BOARDS),--board "$(b)")

release-publish:
	"$(PYTHON)" tools/bootloader_release.py publish --tag "$(RELEASE_TAG)" --repo "$(RELEASE_REPO)" --directory "$(RELEASE_DIR)" --gh "$(GH)"
