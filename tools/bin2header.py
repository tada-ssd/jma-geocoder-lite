#!/usr/bin/env python3
"""Convert a GEO1 pack (.bin) into a C header (geo_data.h) for embedding.

Usage: python3 bin2header.py <pack.bin> <out geo_data.h>
Standard library only.
"""
import sys
from pathlib import Path


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    data = Path(sys.argv[1]).read_bytes()
    if data[:4] != b"GEO1":
        print("warning: input does not start with the GEO1 magic", file=sys.stderr)
    lines = [f"// generated from {Path(sys.argv[1]).name} ({len(data)} bytes) by bin2header.py",
             "#pragma once",
             "#include <stdint.h>",
             f"static const uint32_t GEO_LEN = {len(data)};",
             "static const uint8_t GEO_DATA[] = {"]
    for i in range(0, len(data), 20):
        lines.append("  " + ",".join(str(b) for b in data[i:i + 20]) + ",")
    lines.append("};")
    Path(sys.argv[2]).write_text("\n".join(lines) + "\n")
    print(f"wrote {sys.argv[2]} ({len(data)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
