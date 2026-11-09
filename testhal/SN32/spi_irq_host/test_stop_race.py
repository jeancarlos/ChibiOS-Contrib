#!/usr/bin/env python3
"""Reproduce a receive stop that preempts the SN32 SPI interrupt."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[3]
source = (root / 'os/hal/ports/SN32/LLD/SN32F2xx/SPI/hal_spi_v2_lld.c').read_text()
start = source.index('static inline void spi_lld_irq_handler(')
irq = source[start:source.index('\n/*===', start)]
start = source.index('msg_t spi_lld_stop_transfer(')
stop = source[start:source.index('\n/*', start)]
prefix = r'''
#include <cassert>
#include <cstddef>
#include <cstdint>
using msg_t = int;
#define HAL_RET_SUCCESS 0
#define SPI_READY 1
#define SPI_ACTIVE 2
struct Registers;
struct Empty { Registers *regs; operator bool() const; };
struct Data {
    Registers *regs;
    operator uint16_t();
    Data &operator=(uint16_t);
};
struct Registers {
    bool pending = true;
    struct { bool RXFIFOTHIF = true; } RIS_b;
    struct { bool RXFIFOTHIC = false; } IC_b;
    struct { Empty RX_EMPTY; } STAT_b;
    Data DATA;
    Registers() : STAT_b{{this}}, DATA{this} {}
};
Empty::operator bool() const { return !regs->pending; }
Data::operator uint16_t() { assert(regs->pending); regs->pending = false; return 0x76; }
Data &Data::operator=(uint16_t) { return *this; }
struct SPIDriver { Registers *spi; uint8_t *rxbuf; const uint8_t *txbuf; size_t count, idx; int state; };
static SPIDriver *active;
static bool preempt;
static void reset_fifo(SPIDriver *spip) { spip->spi->pending = false; }
#define SPI_FIFO_FRESET(spip) reset_fifo(spip)
static void chSysLockFromISR() {}
static void chSysUnlockFromISR();
#define __spi_isr_complete_code(spip) ((spip)->state = SPI_READY)
'''
suffix = r'''
static void chSysUnlockFromISR() {
    // Model a higher-priority GPIO ISR stopping the active receive.
    if (preempt) {
        spi_lld_stop_transfer(active, nullptr);
        active->state = SPI_READY;
    }
}
int main(int argc, char **) {
    Registers regs;
    uint8_t rx[] = {0xb6, 0x51, 0, 0};
    SPIDriver driver{&regs, rx, nullptr, 4, 2, SPI_ACTIVE};
    active = &driver;
    preempt = argc > 1;
    spi_lld_irq_handler(&driver);
    assert(rx[2] == 0x76);
    return 0;
}
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory)
    (path / 'test.cpp').write_text(prefix + stop + irq + suffix)
    subprocess.run(['c++', '-std=c++17', '-Wall', '-Wextra', '-Werror', str(path / 'test.cpp'), '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
    subprocess.run([str(path / 'test'), 'preempt'], check=True)
