/* SPDX-License-Identifier: MIT */
#pragma once
#include <stddef.h>
#include <stdint.h>
void nrfx_nvmc_page_erase(uint32_t address);
void nrfx_nvmc_word_write(uint32_t address, uint32_t value);
void nrfx_nvmc_words_write(uint32_t address, const uint32_t *data, size_t count);
