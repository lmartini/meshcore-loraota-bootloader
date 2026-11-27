/* SPDX-License-Identifier: MIT */
#include "boot.h"
#include "receiver.h"
#include "radio.h"
#include "sha256.h"
#include "boards.h"
#include "bootloader.h"
#include "bootloader_types.h"
#include "dfu_types.h"
#include "crc16.h"
#include "nrfx_nvmc.h"
#include <string.h>

_Static_assert(sizeof(lota_request_t) <= 128, "mailbox size");
_Static_assert(sizeof(bootloader_settings_t) <= 128, "metadata overlaps Nordic settings");
_Static_assert(sizeof(lota_caps_t) <= 64, "capability footer size");
#ifdef LORA_OTA_BLE
#define LOTA_CAP_FEATURES 1u /* bit 0: BLE DFU retained */
#else
#define LOTA_CAP_FEATURES 0u
#endif
__attribute__((section(".lora_ota_caps"), used))
const lota_caps_t lota_caps = {LOTA_CAPS_MAGIC, LOTA_ABI, LOTA_BOARD_ID, LOTA_APP_START,
                              LOTA_APP_END, LOTA_MAILBOX_ADDRESS, LOTA_METADATA_ADDRESS, LOTA_CAP_FEATURES};

static const lota_metadata_t *const metadata = (const lota_metadata_t *)LOTA_METADATA_ADDRESS;
static lota_request_t current_request;

void lota_feed_watchdog(void) {
    if (NRF_WDT->RUNSTATUS) {
        for (unsigned i = 0; i < 8; ++i)
            if (NRF_WDT->RREN & (1u << i)) NRF_WDT->RR[i] = WDT_RR_RR_Reload;
    }
}
static bool write_word(uint32_t address, uint32_t value) {
    nrfx_nvmc_word_write(address, value);
    return *(const volatile uint32_t *)address == value;
}
bool lota_load_request(bool from_mailbox, lota_request_t *request) {
    if (from_mailbox) {
        memcpy(request, (const void *)LOTA_MAILBOX_ADDRESS, sizeof(*request));
        memset((void *)LOTA_MAILBOX_ADDRESS, 0, sizeof(*request));
        return lota_request_valid(request, LOTA_BOARD_ID);
    }
    if (!lota_metadata_valid(metadata, LOTA_BOARD_ID)) return false;
    *request = metadata->request;
    return true;
}
bool lota_app_committed(void) {
    /* The Nordic validity word alone is insufficient during final commit. */
    return !lota_metadata_valid(metadata, LOTA_BOARD_ID) || metadata->complete == 0;
}
bool lota_may_boot(void) {
    if (!lota_metadata_valid(metadata, LOTA_BOARD_ID)) return true; /* ordinary USB-installed image */
    return metadata->complete == 0 &&
           (metadata->trial_started == 0xffffffffu || metadata->confirmed == 0);
}
bool lota_prepare_app(void) {
    if (!lota_may_boot()) return false;
    if (lota_metadata_valid(metadata, LOTA_BOARD_ID) && metadata->confirmed != 0) {
        if (!write_word(LOTA_METADATA_ADDRESS + offsetof(lota_metadata_t, trial_started), 0)) return false;
        /* A hung startup must reset. Run in sleep, pause when a debugger halts. */
        if (!NRF_WDT->RUNSTATUS) {
            NRF_WDT->CRV = LOTA_WATCHDOG_SECONDS * 32768u;
            NRF_WDT->CONFIG = WDT_CONFIG_SLEEP_Run << WDT_CONFIG_SLEEP_Pos;
            NRF_WDT->RREN = 1;
            NRF_WDT->TASKS_START = 1;
        }
    }
    lota_feed_watchdog();
    return true;
}
static bool begin_image(void *context, const lota_manifest_t *manifest) {
    (void)context;
    lota_metadata_t m;
    memset(&m, 0xff, sizeof(m));
    m.request = current_request; m.image_size = manifest->size;
    memcpy(m.image_sha256, manifest->sha256, 32);
    m.crc = lota_crc32(&m, offsetof(lota_metadata_t, crc));
    /* Invalidate the application BEFORE erasing its first page. A reset at any
     * later point must stay in recovery. No application backup is kept. */
    nrfx_nvmc_page_erase(BOOTLOADER_SETTINGS_ADDRESS);
    for (unsigned i = 0; i < CODE_PAGE_SIZE / 4; ++i)
        if (((const volatile uint32_t *)BOOTLOADER_SETTINGS_ADDRESS)[i] != 0xffffffffu) return false;
    nrfx_nvmc_words_write(LOTA_METADATA_ADDRESS, (const uint32_t *)&m, sizeof(m) / 4);
    led_state(STATE_WRITING_STARTED);
    return memcmp(metadata, &m, sizeof(m)) == 0;
}
static bool write_image(void *context, uint32_t offset, const uint8_t *data, size_t n) {
    (void)context;
    if (!n || offset & 3u || offset > LOTA_APP_END - LOTA_APP_START ||
        n > LOTA_APP_END - LOTA_APP_START - offset) return false;
    uint32_t address = LOTA_APP_START + offset;
    for (size_t i = 0; i < n; i += 4) {
        if (!(address % CODE_PAGE_SIZE)) nrfx_nvmc_page_erase(address);
        uint32_t word = 0xffffffffu;
        size_t count = n - i < 4 ? n - i : 4;
        memcpy(&word, data + i, count);
        if (!write_word(address, word)) return false;
        address += 4;
        lota_feed_watchdog();
    }
    return true;
}
static bool matches_image(void *context, uint32_t offset, const uint8_t *data, size_t n) {
    (void)context;
    return offset <= LOTA_APP_END - LOTA_APP_START && n <= LOTA_APP_END - LOTA_APP_START - offset &&
           memcmp((const void *)(LOTA_APP_START + offset), data, n) == 0;
}
static bool finish_image(void *context, const lota_manifest_t *manifest) {
    (void)context;
    const uint8_t *image = (const uint8_t *)LOTA_APP_START;
    uint8_t digest[32]; SHA256_CTX sha;
    sha256_init(&sha); sha256_update(&sha, image, manifest->size); sha256_final(&sha, digest);
    if (memcmp(digest, manifest->sha256, 32) || !lota_vectors_valid(image, manifest->size)) return false;
    /* Reject stock firmware: it does not reserve the mailbox or acknowledge /
     * feed the trial watchdog. The marker is inside the authenticated image. */
    const lota_app_marker_t marker = {LOTA_APP_MARKER, LOTA_ABI, LOTA_BOARD_ID, LOTA_APP_START, 0};
    bool compatible = false;
    for (uint32_t i = 0; i + sizeof(marker) <= manifest->size; i += 4) {
        if (!memcmp(image + i, &marker, sizeof(marker))) { compatible = true; break; }
    }
    if (!compatible) return false;
    bootloader_settings_t settings;
    memset(&settings, 0, sizeof(settings));
    settings.bank_0 = BANK_VALID_APP; settings.bank_1 = BANK_INVALID_APP;
    settings.bank_0_size = manifest->size;
    settings.bank_0_crc = crc16_compute(image, manifest->size, NULL);
    nrfx_nvmc_words_write(BOOTLOADER_SETTINGS_ADDRESS, (const uint32_t *)&settings, sizeof(settings) / 4);
    if (memcmp((const void *)BOOTLOADER_SETTINGS_ADDRESS, &settings, sizeof(settings))) return false;
    /* Last write activates the verified image. Interrupted commits never boot. */
    return write_word(LOTA_METADATA_ADDRESS + offsetof(lota_metadata_t, complete), 0);
}
bool lota_run(const lota_request_t *request, bool allow_idle_return) {
    if (DFU_BANK_0_REGION_START != LOTA_APP_START || !lota_request_valid(request, LOTA_BOARD_ID)) return true;
    current_request = *request;
    lota_receiver_t receiver;
    const lota_storage_t storage = {begin_image, write_image, matches_image, finish_image};
    lota_receiver_init(&receiver, LOTA_BOARD_ID, request->key, storage, NULL);
    if (!lota_radio_init(request->frequency_hz)) {
        lota_radio_close(); return !allow_idle_return;
    }
    led_state(STATE_BLE_DISCONNECTED); /* reuse the existing two-LED waiting pattern */
    uint32_t entered = lota_millis(), completed_at = 0;
    bool completion_seen = false, custom_link=false;
    uint32_t link_timeout=10000;
    uint8_t beacon[40];
    lota_discovery(request->key, LOTA_BOARD_ID, request->frequency_hz, !allow_idle_return, beacon);
    uint32_t last_beacon = entered, last_activity = entered;
    const uint32_t beacon_interval = 2000u + (lota_get32(beacon + 12) % 1000u);
    uint8_t packet[LOTA_FRAME_MAX], response[LOTA_FRAME_MAX];
    for (;;) {
        lota_feed_watchdog();
        uint32_t now = lota_millis();
        if (!receiver.started && allow_idle_return && (uint32_t)(now - entered) >= request->idle_seconds * 1000u) break;
        /* Remain available for duplicate END packets after a lost final ACK. */
        if (completion_seen && (uint32_t)(now - completed_at) >= lota_completion_wait_ms(link_timeout)) break;
        if(custom_link && !receiver.done && (uint32_t)(now-last_activity)>=link_timeout) {
            if(!lota_radio_config(7,5,1)||!lota_radio_listen()){lota_radio_close();return true;}
            custom_link=false; receiver.fsk=false;receiver.sf=7;receiver.bw=5;receiver.cr=1;
        }
        /* Silence during an active exchange, but advertise again when a sender
         * disappears. Preserve transfer state: duplicate DATA/END and a fresh
         * BEGIN remain valid. Never clear started or boot a partial image. */
        bool advertise = !custom_link && (!receiver.have_manifest ||
                         (!receiver.done && (uint32_t)(now-last_activity) >= 10000u));
        if (advertise && (uint32_t)(now-last_beacon) >= beacon_interval) {
            lota_discovery(request->key, LOTA_BOARD_ID, request->frequency_hz,
                           receiver.started || !allow_idle_return, beacon);
            (void)lota_radio_send(beacon, sizeof(beacon));
            last_beacon = lota_millis();
            if (!lota_radio_listen()) { lota_radio_close(); return !allow_idle_return; }
        }
        int n = lota_radio_receive(packet, sizeof(packet));
        if (n < 0) { lota_radio_close(); return receiver.started || !allow_idle_return; }
        if (n > 0) {
            size_t response_size = lota_receive(&receiver, packet, (size_t)n, response);
            // Only authenticated, successful protocol activity pauses discovery.
            if (response_size && response[12] <= LOTA_DONE) last_activity = lota_millis();
            if (response_size) (void)lota_radio_send(response, (uint8_t)response_size);
            if(receiver.config_pending) {
                receiver.config_pending=false;
                uint32_t switched=lota_millis();
                while((uint32_t)(lota_millis()-switched)<250)lota_feed_watchdog();
                if(!(receiver.fsk?lota_radio_fsk(receiver.fsk_br,receiver.fsk_dev,receiver.fsk_bw,receiver.fsk_shape):lota_radio_config(receiver.sf,receiver.bw,receiver.cr))){lota_radio_close();return true;}
                custom_link=receiver.fsk||receiver.sf!=7||receiver.bw!=5||receiver.cr!=1;
                link_timeout=lota_link_idle_ms(receiver.sf,receiver.bw,receiver.cr,
                                               receiver.fsk,receiver.fsk_br);
                last_activity=lota_millis();
            }
            if (receiver.done && !completion_seen) { completion_seen = true; completed_at = lota_millis(); }
            if (!lota_radio_listen()) { lota_radio_close(); return !receiver.done && (receiver.started || !allow_idle_return); }
        }
    }
    lota_radio_close();
    return false;
}
