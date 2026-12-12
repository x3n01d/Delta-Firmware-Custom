#!/usr/bin/env python3
from pathlib import Path

root = Path(__file__).resolve().parents[1]
main = (root / "src/core/main.c").read_text()
flash = (root / "src/drivers/bsp/py25q16.c").read_text()
header = (root / "src/drivers/bsp/py25q16.h").read_text()

board = main.index("BOARD_Init();")
resolve = main.index("MB_BootResolveState()")
settings = main.index("SETTINGS_InitEEPROM();")
assert board < resolve < settings, "Multiboot bank must be selected after flash init and before settings reads"
assert "PY25Q16_SetBankBase(MB_BankBase(MB_BootResolveState()))" in main
assert "Address = BankMap(Address);" in flash
assert "const uint32_t PhysicalSecAddr = BankMap(SecAddr);" in flash
assert "SectorProgram(BankMap(Address), pBuffer, SecSize);" in flash
assert "Address = BankMap(Address);" in flash[flash.index("void PY25Q16_SectorErase"): ]
assert "PY25Q16_MapBankAddress" in header
print("Multiboot startup order and external-flash bank mapping: OK")
