/* SPDX-License-Identifier: MIT
 * Execute the actual boot.c flash/commit code against mapped flash and fake
 * NVMC operations. Simulated power failures occur between NVMC operations.
 */
#define _GNU_SOURCE
#include <assert.h>
#include <setjmp.h>
#include <sys/mman.h>
#include "boards.h"
fake_wdt_t fake_wdt;
#include "../../src/lora_ota/boot.c"

static jmp_buf cut_jump;
static unsigned cut_at, operations;
static lota_manifest_t test_manifest;

static void operated(void) { if (++operations == cut_at) longjmp(cut_jump, 1); }
void nrfx_nvmc_page_erase(uint32_t address) {
    assert(address % 4096 == 0);
    assert((address >= LOTA_APP_START && address < LOTA_APP_END) || address == BOOTLOADER_SETTINGS_ADDRESS);
    memset((void *)(uintptr_t)address, 0xff, 4096); operated();
}
void nrfx_nvmc_word_write(uint32_t address, uint32_t value) {
    assert(address % 4 == 0);
    assert((address >= LOTA_APP_START && address < LOTA_APP_END) ||
           (address >= BOOTLOADER_SETTINGS_ADDRESS && address < BOOTLOADER_SETTINGS_ADDRESS + 4096));
    uint32_t *word = (uint32_t *)(uintptr_t)address;
    assert((*word & value) == value); // flash can only transition 1 -> 0
    *word = value; operated();
}
void nrfx_nvmc_words_write(uint32_t address, const uint32_t *data, size_t count) {
    for (size_t i = 0; i < count; ++i) nrfx_nvmc_word_write(address + (uint32_t)i * 4, data[i]);
}
/* Link-only stubs; radio and nRF timing are not exercised by this native test. */
uint32_t lota_millis(void) { return 0; }
bool lota_radio_init(uint32_t f) { (void)f; return false; }
bool lota_radio_fsk(uint32_t br,uint32_t dev,uint8_t bw,uint8_t shape){(void)br;(void)dev;(void)bw;(void)shape;return false;}
bool lota_radio_config(uint8_t sf,uint8_t bw,uint8_t cr) { (void)sf;(void)bw;(void)cr;return false; }
bool lota_radio_listen(void) { return false; }
int lota_radio_receive(uint8_t *p, size_t n) { (void)p; (void)n; return -1; }
bool lota_radio_send(const uint8_t *p, uint8_t n) { (void)p; (void)n; return false; }
void lota_radio_close(void) {}

int flash_map(void) {
    return mmap((void *)0x10000, 0x100000 - 0x10000, PROT_READ | PROT_WRITE,
                MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0) == MAP_FAILED ? -1 : 0;
}
void flash_reset(const uint8_t *image, size_t n) {
    memset((void *)0x10000, 0x5a, 0x100000 - 0x10000);
    memset((void *)BOOTLOADER_SETTINGS_ADDRESS, 0xff, 4096);
    ((bootloader_settings_t *)BOOTLOADER_SETTINGS_ADDRESS)->bank_0 = BANK_VALID_APP;
    memset(&fake_wdt, 0, sizeof(fake_wdt));
    memset(&current_request, 0, sizeof(current_request));
    current_request.magic = LOTA_MAGIC; current_request.abi = LOTA_ABI;
    current_request.board = LOTA_BOARD_ID; current_request.frequency_hz = 912000000;
    current_request.idle_seconds = 600; current_request.key[0] = 1;
    current_request.crc = lota_crc32(&current_request, offsetof(lota_request_t, crc));
    test_manifest.board = LOTA_BOARD_ID; test_manifest.app_start = LOTA_APP_START;
    test_manifest.size = (uint32_t)n;
    SHA256_CTX sha; sha256_init(&sha); sha256_update(&sha, image, n); sha256_final(&sha, test_manifest.sha256);
    operations = cut_at = 0;
}
int flash_begin_cut(unsigned cut) {
    cut_at = cut; operations = 0;
    if (setjmp(cut_jump)) { cut_at = 0; return 2; }
    return begin_image(NULL, &test_manifest) ? 0 : 1;
}
int flash_write_cut(uint32_t offset, const uint8_t *p, size_t n, unsigned cut) {
    cut_at = cut; operations = 0;
    if (setjmp(cut_jump)) { cut_at = 0; return 2; }
    return write_image(NULL, offset, p, n) ? 0 : 1;
}
int flash_finish_cut(unsigned cut) {
    cut_at = cut; operations = 0;
    if (setjmp(cut_jump)) { cut_at = 0; return 2; }
    return finish_image(NULL, &test_manifest) ? 0 : 1;
}
unsigned flash_operations(void) { return operations; }
int flash_bootable(void) {
    return ((bootloader_settings_t *)BOOTLOADER_SETTINGS_ADDRESS)->bank_0 == BANK_VALID_APP &&
           lota_app_committed() && lota_may_boot();
}
int flash_trial(void) { cut_at = 0; return lota_prepare_app(); }
void flash_confirm(void) {
    cut_at = 0; nrfx_nvmc_word_write(LOTA_METADATA_ADDRESS + offsetof(lota_metadata_t, confirmed), 0);
}
int flash_protected(void) {
    for (uint32_t a = 0x10000; a < LOTA_APP_START; ++a)
        if (*(const uint8_t *)(uintptr_t)a != 0x5a) return 0;
    for (uint32_t a = LOTA_APP_END; a < BOOTLOADER_SETTINGS_ADDRESS; ++a)
        if (*(const uint8_t *)(uintptr_t)a != 0x5a) return 0;
    return 1;
}
int flash_recover_session(void) {
    lota_request_t expected = current_request, restored;
    memset(&current_request, 0, sizeof(current_request));
    return lota_load_request(false, &restored) &&
           memcmp(&restored, &expected, sizeof(restored)) == 0;
}
