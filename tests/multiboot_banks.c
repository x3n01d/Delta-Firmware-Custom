#include <assert.h>
#include <stdint.h>
#include "src/drivers/bsp/py25q16.h"
#include "src/features/multiboot/mb_flash.h"

int main(void)
{
    assert(MB_BANK_COUNT == 5u);
    assert(PY25Q16_MapBankAddress(0x0000u, 0u) == 0x0000u);
    assert(PY25Q16_MapBankAddress(0xFFFFu, 0u) == 0xFFFFu);
    assert(PY25Q16_MapBankAddress(PY25Q16_BANK_SHARED_FROM, 0xC0000u) ==
           PY25Q16_BANK_SHARED_FROM);
    assert(PY25Q16_MapBankAddress(0x1F90u, 0xC0000u) == 0xC1F90u);

    for (uint32_t bank = 1u; bank < MB_BANK_COUNT; bank++) {
        const uint32_t base = MB_BANK1_EXT_BASE + (bank - 1u) * MB_BANK_SIZE;
        assert(PY25Q16_MapBankAddress(0u, base) == base);
        assert(PY25Q16_MapBankAddress(0xFFFFu, base) == base + 0xFFFFu);
        assert(PY25Q16_MapBankAddress(0x10000u, base) == 0x10000u);
    }
    return 0;
}
