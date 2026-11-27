/* SPDX-License-Identifier: MIT */
#pragma once

// Keep the XIAO non-Sense USB/UF2 identity used by the Solar's stock loader.
#include "../xiao_nrf52840_ble/board.h"

// D1/P0.03 belongs to SX1262 DIO1, never to a bootloader button.
// Retain the existing XIAO reset/double-reset entry instead.
#undef BUTTON_2
#define BUTTON_2 BUTTON_1

// External Solar heartbeat LED: raw Nordic GPIO, not Arduino D12 index.
#undef LED_PRIMARY_PIN
#define LED_PRIMARY_PIN _PINNUM(0, 19)
#undef LED_STATE_ON
#define LED_STATE_ON 1

#undef BLEDIS_MODEL
#define BLEDIS_MODEL "SenseCAP Solar"
#undef UF2_PRODUCT_NAME
#define UF2_PRODUCT_NAME "Seeed SenseCAP Solar"
