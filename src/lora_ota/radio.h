/* SPDX-License-Identifier: MIT */
#ifndef LOTA_RADIO_H
#define LOTA_RADIO_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
uint32_t lota_millis(void);
void lota_feed_watchdog(void);
bool lota_radio_init(uint32_t frequency);
bool lota_radio_fsk(uint32_t br,uint32_t dev,uint8_t bw,uint8_t shape);
bool lota_radio_config(uint8_t sf,uint8_t bw,uint8_t cr);
bool lota_radio_listen(void);
int lota_radio_receive(uint8_t *data, size_t capacity);
bool lota_radio_send(const uint8_t *data, uint8_t length);
void lota_radio_close(void);
#endif
