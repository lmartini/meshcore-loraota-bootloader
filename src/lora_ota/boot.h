/* SPDX-License-Identifier: MIT */
#ifndef LOTA_BOOT_H
#define LOTA_BOOT_H
#include "abi.h"
bool lota_load_request(bool from_mailbox, lota_request_t *request);
bool lota_may_boot(void);
bool lota_app_committed(void);
bool lota_prepare_app(void);
/* true asks the caller to stay in USB recovery after a radio or handoff fault. */
bool lota_run(const lota_request_t *request, bool allow_idle_return);
#endif
