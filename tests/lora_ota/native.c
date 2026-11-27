/* SPDX-License-Identifier: MIT
 * Native adapter for the real receiver. The fake backend models write failure
 * and durable ACKs, but cannot validate actual nRF flash or radio hardware.
 */
#include "receiver.h"
#include "sha256.h"
#include <string.h>

static lota_receiver_t receiver;
static uint8_t flash_image[LOTA_APP_END - LOTA_APP_START];
static unsigned begins, writes, finishes, fail;
static bool begin(void *ctx, const lota_manifest_t *m) {
    (void)ctx; (void)m; ++begins;
    memset(flash_image, 0xff, sizeof(flash_image)); return fail != 1;
}
static bool write_data(void *ctx, uint32_t offset, const uint8_t *data, size_t n) {
    (void)ctx; ++writes;
    if (fail == 2) return false;
    if (offset > sizeof(flash_image) || n > sizeof(flash_image) - offset) return false;
    memcpy(flash_image + offset, data, n); return true;
}
static bool matches(void *ctx, uint32_t offset, const uint8_t *data, size_t n) {
    (void)ctx;
    return offset <= sizeof(flash_image) && n <= sizeof(flash_image) - offset &&
           !memcmp(flash_image + offset, data, n);
}
static bool finish(void *ctx, const lota_manifest_t *m) {
    (void)ctx; ++finishes; uint8_t digest[32]; SHA256_CTX sha;
    sha256_init(&sha); sha256_update(&sha, flash_image, m->size); sha256_final(&sha, digest);
    return fail != 3 && !memcmp(digest, m->sha256, 32);
}
void test_init(uint32_t board, const uint8_t *key) {
    lota_storage_t storage = {begin, write_data, matches, finish};
    lota_receiver_init(&receiver, board, key, storage, NULL);
    begins = writes = finishes = fail = 0;
    memset(flash_image, 0x5a, sizeof(flash_image));
}
size_t test_receive(const uint8_t *p, size_t n, uint8_t *out) { return lota_receive(&receiver, p, n, out); }
void test_fail(unsigned stage) { fail = stage; }
unsigned test_value(unsigned field) {
    switch (field) {
    case 0: return begins;
    case 1: return writes;
    case 2: return finishes;
    case 3: return receiver.started;
    case 4: return receiver.next;
    case 5: return receiver.done;
    case 6: return receiver.failed;
    default: return 0;
    }
}
void test_sha(const uint8_t *p, size_t n, uint8_t *out) {
    SHA256_CTX sha; sha256_init(&sha); sha256_update(&sha, p, n); sha256_final(&sha, out);
}
