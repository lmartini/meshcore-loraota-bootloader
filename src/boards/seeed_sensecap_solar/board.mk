MCU_SUB_VARIANT = nrf52840
SD_VERSION = 7.3.0
CFLAGS += -DDEVICE_NAME='"Solar_DFU"'

# SenseCAP Solar P1/P1-Pro: XIAO Plus + Wio-SX1262 (same OTA radio family).
LORA_OTA ?= 1
LORA_OTA_BLE ?= 1
ifeq ($(LORA_OTA),1)
CFLAGS += -DLORA_OTA -DLOTA_BOARD_ID=52840
ifneq ($(SD_VERSION),7.3.0)
$(error SenseCAP Solar LoRa OTA requires S140 7.3.0)
endif
endif
