"""Parse SDCC .mem/.map, report actual linked ROM/RAM size, and enforce 8 KB / 0 B XDATA limits."""
import argparse
from pathlib import Path
import re


def main():
    parser = argparse.ArgumentParser(description="Report SDCC linked memory and code size.")
    parser.add_argument("mem_path", type=Path)
    parser.add_argument("map_path", type=Path)
    parser.add_argument("--max-code", type=int, default=8192)
    args = parser.parse_args()

    text = args.mem_path.read_text(encoding="utf-8", errors="replace")
    print(text)
    if "ERROR:" in text:
        raise SystemExit("ERROR: SDCC reported memory error in .mem")

    map_text = args.map_path.read_text(encoding="utf-8", errors="replace")
    areas = []
    seen = set()
    for line in map_text.splitlines():
        m = re.match(r"^([A-Z0-9_$]+)\s+([0-9A-Fa-f]+)\s+([0-9A-Fa-f]+)\s*=", line)
        if m:
            entry = (m.group(1), int(m.group(2), 16), int(m.group(3), 16))
            if entry not in seen:
                seen.add(entry)
                areas.append(entry)

    code_names = {"HOME", "CSEG", "GSINIT", "GSFINAL", "CONST", "XINIT", "CABS"}
    code_areas = [
        (name, addr, size) for name, addr, size in areas
        if name in code_names
        or name.startswith("CSEG")
        or name.startswith("GSINIT")
        or name.startswith("CABS")
    ]
    code_bytes = sum(size for _, _, size in code_areas)
    xdata_bytes = sum(size for name, _, size in areas if name in {"XDATA", "XSEG", "XISEG"})

    # Parse exact 256-byte Internal RAM layout grid from .mem (avoids overlapping DSEG/ISEG map double-count)
    ram_cells = []
    for line in text.splitlines():
        gm = re.match(r"^0x([0-9A-Fa-f]{2}):\|(.+)\|\s*$", line)
        if gm:
            row = gm.group(2).split("|")
            if len(row) == 16:
                ram_cells.extend(row)

    if len(ram_cells) == 256:
        static_iram = sum(1 for c in ram_cells if c not in (" ", "S"))
        stack_reserved = sum(1 for c in ram_cells if c == "S")
        occupied_iram = static_iram + stack_reserved
        m_stk = re.search(r"Stack starts at:\s*0x([0-9A-Fa-f]+)", text)
        if m_stk:
            stk_start = int(m_stk.group(1), 16)
            stack_avail = 0
            for c in ram_cells[stk_start:]:
                if c in ("S", " "):
                    stack_avail += 1
                else:
                    break
        else:
            stack_avail = stack_reserved
    else:
        static_iram = sum(
            size for name, _, size in areas
            if name in {"REG_BANK_0", "REG_BANK_1", "REG_BANK_2", "REG_BANK_3", "BSEG_BYTES", "DATA", "OSEG", "ISEG", "IDATA", "BIT_BANK"}
        )
        stack_reserved = sum(size for name, _, size in areas if name in {"SSEG", "STACK"})
        occupied_iram = static_iram + stack_reserved
        stack_avail = stack_reserved

    print(f"LINKED_CODE_BYTES={code_bytes}")
    print(f"STATIC_IRAM_BYTES={static_iram}")
    print(f"STACK_RESERVED_BYTES={stack_reserved}")
    print(f"STACK_AVAILABLE_BYTES={stack_avail}")
    print(f"INTERNAL_RAM_OCCUPIED_BYTES={occupied_iram}")
    print(f"XDATA_BYTES={xdata_bytes}")
    print("NOTE: Keil C51 capacity is measured separately by build_keil.ps1.")

    if xdata_bytes != 0:
        raise SystemExit(f"ERROR: XDATA_BYTES must be 0, got {xdata_bytes}")
    if occupied_iram > 256:
        raise SystemExit(f"ERROR: INTERNAL_RAM_OCCUPIED_BYTES ({occupied_iram} B) exceeds 256 B")
    for name, addr, size in code_areas:
        if size > 0 and addr + size > args.max_code:
            raise SystemExit(
                f"ERROR: code segment {name} (0x{addr:04X}+0x{size:04X}={addr + size}) exceeds {args.max_code} B"
            )
    if code_bytes > 8192:
        print("WARNING: exceeds STC89C52RC 8192 B")
    if code_bytes > args.max_code:
        raise SystemExit(f"ERROR: linked code ({code_bytes} B) exceeds {args.max_code} B")


if __name__ == "__main__":
    main()
