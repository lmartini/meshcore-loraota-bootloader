/* SPDX-License-Identifier: MIT: CRC16 is not under test in the flash model. */
#pragma once
#include <stddef.h>
#include <stdint.h>
static inline uint16_t crc16_compute(const uint8_t *p, size_t n, const uint16_t *seed) {
    (void)p; (void)n; (void)seed; return 0x1234;
}
