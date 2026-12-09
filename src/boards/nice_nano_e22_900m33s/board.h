// SPDX-License-Identifier: MIT
#pragma once
#include "../promicro_nrf52840/board.h"
#undef BUTTON_1
#undef BUTTON_2
#define BUTTON_1 _PINNUM(0, 18)
#define BUTTON_2 _PINNUM(0, 19)
#undef BLEDIS_MANUFACTURER
#undef BLEDIS_MODEL
#define BLEDIS_MANUFACTURER "Nice Keyboards"
#define BLEDIS_MODEL "nice!nano"
#undef UF2_PRODUCT_NAME
#undef UF2_VOLUME_LABEL
#undef UF2_BOARD_ID
#undef UF2_INDEX_URL
#define UF2_PRODUCT_NAME "nice!nano"
#define UF2_VOLUME_LABEL "NICENANO"
#define UF2_BOARD_ID "nRF52840-nicenano"
#define UF2_INDEX_URL "https://nicekeyboards.com/docs/nice-nano"
