# Inherit E22 radio ID, SoftDevice and OTA settings.
include src/boards/promicro_e22_900m33s/board.mk
CFLAGS := $(filter-out -DDEVICE_NAME=%,$(CFLAGS))
CFLAGS += -DDEVICE_NAME='"PE22_DFU"'
