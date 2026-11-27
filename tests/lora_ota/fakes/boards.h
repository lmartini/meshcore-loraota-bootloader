/* SPDX-License-Identifier: MIT: native hardware model, not a device header. */
#pragma once
#include <stdint.h>
typedef struct { uint32_t RUNSTATUS, RREN, RR[8], CRV, CONFIG, TASKS_START; } fake_wdt_t;
extern fake_wdt_t fake_wdt;
#define NRF_WDT (&fake_wdt)
#define WDT_RR_RR_Reload 0x6e524635u
#define WDT_CONFIG_SLEEP_Run 1u
#define WDT_CONFIG_SLEEP_Pos 0u
#define STATE_WRITING_STARTED 1
#define STATE_BLE_DISCONNECTED 2
static inline void led_state(int state) { (void)state; }
