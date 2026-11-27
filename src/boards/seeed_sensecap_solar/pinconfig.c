/* SPDX-License-Identifier: MIT */
// Reuse the XIAO bootloader-update identity and CF2 layout.
#include "../xiao_nrf52840_ble/pinconfig.c"
#include "nrf_gpio.h"

void board_init2(void) {
    // Match MeshCore SenseCap Solar initVariant(). Leave the optional GPS off
    // throughout DFU, and keep the unused external QSPI flash deselected.
    nrf_gpio_pin_clear(37); // P1.05, GPS_EN
    nrf_gpio_cfg_output(37);
    nrf_gpio_pin_set(25);   // P0.25, QSPI CS
    nrf_gpio_cfg_output(25);
    nrf_gpio_pin_clear(15); // P0.15, white user LED
    nrf_gpio_cfg_output(15);
}
