MCU_SUB_VARIANT = nrf52840
SD_VERSION = 7.3.0
CFLAGS += -DDEVICE_NAME='"XIAO_DFU"'
# XIAO Sense + external SX1262 wired as MeshCore variants/xiao_nrf52.
LORA_OTA ?= 1
LORA_OTA_BLE ?= 1
ifeq ($(LORA_OTA),1)
CFLAGS += -DLORA_OTA -DLOTA_BOARD_ID=52840
ifneq ($(SD_VERSION),7.3.0)
$(error XIAO LoRa OTA requires S140 7.3.0)
endif
endif
