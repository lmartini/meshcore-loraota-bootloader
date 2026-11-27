/* SPDX-License-Identifier: MIT: model of the on-flash Nordic settings ABI. */
#pragma once
#include <stdint.h>
#define BANK_VALID_APP 1
#define BANK_INVALID_APP 255
typedef struct {
    uint16_t bank_0, bank_0_crc, bank_1;
    uint32_t bank_0_size, sd_image_size, bl_image_size, app_image_size, sd_image_start;
} bootloader_settings_t;
