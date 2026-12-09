/* SPDX-License-Identifier: MIT
 * Polled SX1262 transport. The SoftDevice is disabled while this code runs.
 * Semtech's driver supplies the command encoding and silicon workarounds.
 */
#include "radio.h"
#include "link.h"
static uint32_t tx_timeout_ms=2000;
static bool use_fsk=false;
#include "boards.h"
#include "nrf_gpio.h"
#include "sx126x.h"
#include "sx126x_hal.h"

#if LOTA_BOARD_ID == 4631
#define PIN_SCK 43
#define PIN_MISO 45
#define PIN_MOSI 44
#define PIN_CS 42
#define PIN_RESET 38
#define PIN_BUSY 46
#define PIN_DIO1 47
#define PIN_ENABLE 37
#elif LOTA_BOARD_ID == 3401
#define PIN_SCK 3
#define PIN_MISO 29
#define PIN_MOSI 30
#define PIN_CS 26
#define PIN_RESET 4
#define PIN_BUSY 9
#define PIN_DIO1 10
#define PIN_ENABLE 21
#elif LOTA_BOARD_ID == 9033
// Raw Nordic GPIOs from MeshCore variants/promicro/variant.cpp.
#define PIN_SCK 43
#define PIN_MISO 2
#define PIN_MOSI 47
#define PIN_CS 45
#define PIN_RESET 9
#define PIN_BUSY 29
#define PIN_DIO1 10
#define PIN_ENABLE 13
#define PIN_RXEN 17  // module TXEN wired to SX1262 DIO2
#define LOTA_CHIP_DRIVE_DBM 8  // external E22 PA; never use bare SX1262 +22
#elif LOTA_BOARD_ID == 52840
// Raw Nordic GPIO numbers, not Arduino D-pin indices.
#define PIN_SCK 45     // D8, P1.13
#define PIN_MISO 46    // D9, P1.14
#define PIN_MOSI 47    // D10, P1.15
#define PIN_CS 4       // D4, P0.04
#define PIN_RESET 28   // D2, P0.28
#define PIN_BUSY 29    // D3, P0.29
#define PIN_DIO1 3     // D1, P0.03
#define PIN_RXEN 5     // D5, P0.05; low for TX, high for RX
#else
#error Unsupported LoRa OTA board
#endif

#ifndef LOTA_CHIP_DRIVE_DBM
#define LOTA_CHIP_DRIVE_DBM 22
#endif

/* WB_IO2: keep the WisBlock peripheral rail up, including RAK13302's PA
 * supply and RAK19018's PoE hold circuit. Do not pulse it low on entry/exit. */
#if LOTA_BOARD_ID == 4631 || LOTA_BOARD_ID == 3401
#define PIN_PERIPHERAL_POWER 34
#endif
static sx126x_pkt_params_lora_t packet = {12, SX126X_LORA_PKT_EXPLICIT, 255, true, false};

static bool wait_ready(void) {
    uint32_t start = lota_millis();
    while (nrf_gpio_pin_read(PIN_BUSY)) {
        if ((uint32_t)(lota_millis() - start) >= 1000) return false;
        lota_feed_watchdog();
    }
    return true;
}
static bool spi_byte(uint8_t tx, uint8_t *rx) {
    NRF_SPI0->EVENTS_READY = 0;
    NRF_SPI0->TXD = tx;
    uint32_t start = lota_millis();
    while (!NRF_SPI0->EVENTS_READY)
        if ((uint32_t)(lota_millis() - start) >= 10) return false;
    uint8_t value = (uint8_t)NRF_SPI0->RXD;
    if (rx) *rx = value;
    return true;
}
static sx126x_hal_status_t exchange(const uint8_t *cmd, uint16_t cmd_len,
                                   const uint8_t *tx, uint8_t *rx, uint16_t length) {
    if (!wait_ready()) return SX126X_HAL_STATUS_ERROR;
    nrf_gpio_pin_clear(PIN_CS);
    bool ok = true;
    for (uint16_t i = 0; ok && i < cmd_len; ++i) ok = spi_byte(cmd[i], NULL);
    for (uint16_t i = 0; ok && i < length; ++i) ok = spi_byte(tx ? tx[i] : 0, rx ? rx + i : NULL);
    nrf_gpio_pin_set(PIN_CS);
    return ok ? SX126X_HAL_STATUS_OK : SX126X_HAL_STATUS_ERROR;
}
sx126x_hal_status_t sx126x_hal_write(const void *ctx, const uint8_t *cmd, uint16_t cmd_len,
                                    const uint8_t *data, uint16_t length) {
    (void)ctx; return exchange(cmd, cmd_len, data, NULL, length);
}
sx126x_hal_status_t sx126x_hal_read(const void *ctx, const uint8_t *cmd, uint16_t cmd_len,
                                   uint8_t *data, uint16_t length) {
    (void)ctx; return exchange(cmd, cmd_len, NULL, data, length);
}
sx126x_hal_status_t sx126x_hal_reset(const void *ctx) {
    (void)ctx;
    nrf_gpio_pin_clear(PIN_RESET); NRFX_DELAY_MS(1);
    nrf_gpio_pin_set(PIN_RESET); NRFX_DELAY_MS(10);
    return wait_ready() ? SX126X_HAL_STATUS_OK : SX126X_HAL_STATUS_ERROR;
}
sx126x_hal_status_t sx126x_hal_wakeup(const void *ctx) {
    (void)ctx;
    nrf_gpio_pin_clear(PIN_CS); NRFX_DELAY_US(200);
    nrf_gpio_pin_set(PIN_CS);
    return wait_ready() ? SX126X_HAL_STATUS_OK : SX126X_HAL_STATUS_ERROR;
}
#define CHECK(call) do { if ((call) != SX126X_STATUS_OK) return false; } while (0)
bool lota_radio_init(uint32_t frequency) {
#ifdef PIN_PERIPHERAL_POWER
    nrf_gpio_pin_set(PIN_PERIPHERAL_POWER); nrf_gpio_cfg_output(PIN_PERIPHERAL_POWER);
#endif
#ifdef PIN_ENABLE
    nrf_gpio_pin_set(PIN_ENABLE); nrf_gpio_cfg_output(PIN_ENABLE);
#endif
#ifdef PIN_RXEN
    nrf_gpio_pin_clear(PIN_RXEN); nrf_gpio_cfg_output(PIN_RXEN);
#endif
    nrf_gpio_pin_set(PIN_CS); nrf_gpio_cfg_output(PIN_CS);
    nrf_gpio_pin_set(PIN_RESET); nrf_gpio_cfg_output(PIN_RESET);
    nrf_gpio_pin_clear(PIN_SCK); nrf_gpio_cfg_output(PIN_SCK);
    nrf_gpio_pin_clear(PIN_MOSI); nrf_gpio_cfg_output(PIN_MOSI);
    nrf_gpio_cfg_input(PIN_MISO, NRF_GPIO_PIN_NOPULL);
    nrf_gpio_cfg_input(PIN_BUSY, NRF_GPIO_PIN_NOPULL);
    nrf_gpio_cfg_input(PIN_DIO1, NRF_GPIO_PIN_NOPULL);
    NRF_SPI0->ENABLE = 0;
    NRF_SPI0->PSELSCK = PIN_SCK; NRF_SPI0->PSELMOSI = PIN_MOSI; NRF_SPI0->PSELMISO = PIN_MISO;
    NRF_SPI0->FREQUENCY = SPI_FREQUENCY_FREQUENCY_M4;
    NRF_SPI0->CONFIG = 0; NRF_SPI0->ENABLE = SPI_ENABLE_ENABLE_Enabled;
    NRFX_DELAY_MS(10);
    if (sx126x_hal_reset(NULL) != SX126X_HAL_STATUS_OK) return false;
    CHECK(sx126x_set_standby(NULL, SX126X_STANDBY_CFG_RC));
    CHECK(sx126x_set_reg_mode(NULL, SX126X_REG_MODE_DCDC));
    CHECK(sx126x_set_dio3_as_tcxo_ctrl(NULL, SX126X_TCXO_CTRL_1_8V, 320)); /* 5 ms */
    CHECK(sx126x_cal(NULL, SX126X_CAL_ALL));
    CHECK(sx126x_cal_img_in_mhz(NULL, (uint16_t)(frequency / 1000000u - 4),
                                    (uint16_t)((frequency + 999999u) / 1000000u + 4)));
    CHECK(sx126x_set_dio2_as_rf_sw_ctrl(NULL, true));
    CHECK(sx126x_set_pkt_type(NULL, SX126X_PKT_TYPE_LORA));
    CHECK(sx126x_set_rf_freq(NULL, frequency));
    const sx126x_pa_cfg_params_t pa = {0x04, 0x07, 0x00, 0x01};
    CHECK(sx126x_set_pa_cfg(NULL, &pa));
    CHECK(sx126x_cfg_tx_clamp(NULL));
    CHECK(sx126x_set_ocp_value(NULL, 56)); /* 140 mA, same as MeshCore targets */
    CHECK(sx126x_set_tx_params(NULL, LOTA_CHIP_DRIVE_DBM, SX126X_RAMP_200_US));
    if(!lota_radio_config(7,5,1))return false;
    CHECK(sx126x_set_lora_sync_word(NULL, 0x12)); /* SX126x register value 0x1424 */
    CHECK(sx126x_set_buffer_base_address(NULL, 0, 0));
    CHECK(sx126x_cfg_rx_boosted(NULL, true));
#if LOTA_BOARD_ID == 3401
    uint8_t value;
    CHECK(sx126x_read_register(NULL, 0x08b5, &value, 1));
    value |= 1;
    CHECK(sx126x_write_register(NULL, 0x08b5, &value, 1));
#endif
    const uint16_t irq = SX126X_IRQ_TX_DONE | SX126X_IRQ_RX_DONE | SX126X_IRQ_CRC_ERROR |
                         SX126X_IRQ_HEADER_ERROR | SX126X_IRQ_TIMEOUT;
    CHECK(sx126x_set_dio_irq_params(NULL, irq, irq, 0, 0));
    return lota_radio_listen();
}
bool lota_radio_config(uint8_t sf,uint8_t bw,uint8_t cr) {
    if(!lota_link_valid(sf,bw,cr))return false;
    CHECK(sx126x_set_standby(NULL,SX126X_STANDBY_CFG_RC));
    CHECK(sx126x_set_pkt_type(NULL,SX126X_PKT_TYPE_LORA));
    CHECK(sx126x_set_lora_sync_word(NULL,0x12));
    use_fsk=false;
    const sx126x_mod_params_lora_t m={sf,bw,cr,lota_symbol_us(sf,bw)>=16000};
    CHECK(sx126x_set_lora_mod_params(NULL,&m));
    tx_timeout_ms=lota_packet_ms(sf,bw,cr)+1000;
    return true;
}
bool lota_radio_fsk(uint32_t br,uint32_t dev,uint8_t bw,uint8_t shape) {
    if(!lota_fsk_valid(br,dev,bw,shape))return false;
    CHECK(sx126x_set_standby(NULL,SX126X_STANDBY_CFG_RC));
    CHECK(sx126x_set_pkt_type(NULL,SX126X_PKT_TYPE_GFSK));
    const sx126x_mod_params_gfsk_t m={br,dev,shape,bw};
    CHECK(sx126x_set_gfsk_mod_params(NULL,&m));
    const uint8_t sync[4]={0x4d,0x43,0x4f,0x54};
    CHECK(sx126x_set_gfsk_sync_word(NULL,sync,sizeof(sync)));
    CHECK(sx126x_set_gfsk_crc_seed(NULL,0xffff));
    CHECK(sx126x_set_gfsk_crc_polynomial(NULL,0x1021));
    CHECK(sx126x_set_gfsk_whitening_seed(NULL,0x01ff));
    use_fsk=true;tx_timeout_ms=3000u*8u*300u/br+1000u;
    return true;
}
static bool packet_length(uint8_t length) {
    if(use_fsk) {
        const sx126x_pkt_params_gfsk_t p={256,SX126X_GFSK_PREAMBLE_DETECTOR_MIN_16BITS,
            32,SX126X_GFSK_ADDRESS_FILTERING_DISABLE,SX126X_GFSK_PKT_VAR_LEN,length,
            SX126X_GFSK_CRC_2_BYTES,SX126X_GFSK_DC_FREE_WHITENING};
        CHECK(sx126x_set_gfsk_pkt_params(NULL,&p));
    } else {packet.pld_len_in_bytes=length;CHECK(sx126x_set_lora_pkt_params(NULL,&packet));}
    return true;
}
bool lota_radio_listen(void) {
    CHECK(sx126x_set_standby(NULL, SX126X_STANDBY_CFG_RC));
    if(!packet_length(255))return false;
    CHECK(sx126x_clear_irq_status(NULL, SX126X_IRQ_ALL));
#ifdef PIN_RXEN
    nrf_gpio_pin_set(PIN_RXEN);
#endif
    CHECK(sx126x_set_rx_with_timeout_in_rtc_step(NULL, SX126X_RX_CONTINUOUS));
    return true;
}
int lota_radio_receive(uint8_t *data, size_t capacity) {
    if (!nrf_gpio_pin_read(PIN_DIO1)) return 0;
    sx126x_irq_mask_t irq;
    if (sx126x_get_and_clear_irq_status(NULL, &irq) != SX126X_STATUS_OK) return -1;
    if ((irq & (SX126X_IRQ_CRC_ERROR | SX126X_IRQ_HEADER_ERROR | SX126X_IRQ_TIMEOUT)) ||
        !(irq & SX126X_IRQ_RX_DONE)) return lota_radio_listen() ? 0 : -1;
    /* Freeze RX before reading the FIFO: retransmissions cannot overwrite it. */
    if (sx126x_set_standby(NULL, SX126X_STANDBY_CFG_RC) != SX126X_STATUS_OK) return -1;
    sx126x_rx_buffer_status_t status;
    if (sx126x_get_rx_buffer_status(NULL, &status) != SX126X_STATUS_OK) return -1;
    if (!status.pld_len_in_bytes || status.pld_len_in_bytes > capacity)
        return lota_radio_listen() ? 0 : -1;
    if (sx126x_read_buffer(NULL, status.buffer_start_pointer, data, status.pld_len_in_bytes) != SX126X_STATUS_OK) return -1;
    return status.pld_len_in_bytes;
}
bool lota_radio_send(const uint8_t *data, uint8_t length) {
    CHECK(sx126x_set_standby(NULL, SX126X_STANDBY_CFG_RC));
    if(!packet_length(length))return false;
    CHECK(sx126x_write_buffer(NULL, 0, data, length));
    CHECK(sx126x_clear_irq_status(NULL, SX126X_IRQ_ALL));
#ifdef PIN_RXEN
    nrf_gpio_pin_clear(PIN_RXEN);
#endif
    CHECK(sx126x_set_tx(NULL, 0));
    uint32_t start = lota_millis();
    while ((uint32_t)(lota_millis() - start) < tx_timeout_ms) {
        lota_feed_watchdog();
        if (nrf_gpio_pin_read(PIN_DIO1)) {
            sx126x_irq_mask_t irq;
            CHECK(sx126x_get_and_clear_irq_status(NULL, &irq));
            return (irq & SX126X_IRQ_TX_DONE) != 0;
        }
    }
    return false;
}
void lota_radio_close(void) {
    sx126x_set_standby(NULL, SX126X_STANDBY_CFG_RC);
    nrf_gpio_pin_clear(PIN_RESET);
#ifdef PIN_ENABLE
    nrf_gpio_pin_clear(PIN_ENABLE);
#endif
#ifdef PIN_RXEN
    nrf_gpio_pin_clear(PIN_RXEN);
#endif
    NRF_SPI0->ENABLE = 0;
}
