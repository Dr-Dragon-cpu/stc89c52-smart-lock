# SDCC 4.5 MCS-51 build for Smart Lock (8192 B Flash, 0 B XRAM).
# Keil C51 Small remains compatible via config.h.
export PATH := C:\Program Files\SDCC\bin;$(PATH)
SDCC ?= C:/Program Files/SDCC/bin/sdcc.exe
PYTHON ?= python
BUILD := build
TARGET := $(BUILD)/smartlock
SOURCES := main.c timer.c keypad.c lcd1602.c seg7.c adc0832.c i2c_eeprom.c uart.c as608.c protocol.c lock_core.c
OBJECTS := $(patsubst %.c,$(BUILD)/%.rel,$(SOURCES))
CFLAGS := -mmcs51 --model-small --std-c90 --opt-code-size --max-allocs-per-node 50000 --Werror --iram-size 256 --xram-size 0 --code-size 8192 --idata-loc 0x5d --stack-size 64 --out-fmt-ihx

.PHONY: all clean size
all: $(TARGET).ihx size

$(BUILD):
	$(PYTHON) -c "import os; os.makedirs('$(BUILD)', exist_ok=True)"

$(BUILD)/%.rel: %.c $(wildcard *.h) | $(BUILD)
	"$(SDCC)" $(CFLAGS) -c $< -o $@

$(TARGET).ihx: $(OBJECTS)
	"$(SDCC)" $(CFLAGS) $(OBJECTS) -o $@
	$(PYTHON) -c "import shutil; shutil.copyfile('$(TARGET).ihx', '$(TARGET).hex')"

size: $(TARGET).ihx
	$(PYTHON) ../tests/size_report.py $(TARGET).mem $(TARGET).map --max-code 8192

clean:
	$(PYTHON) -c "import shutil; shutil.rmtree('$(BUILD)', ignore_errors=True)"
