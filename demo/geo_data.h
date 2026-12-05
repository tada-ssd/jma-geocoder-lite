// geo_data.h variant for the WebAssembly demo: instead of embedding the
// pack as a compile-time array (bin2header.py), the pack is fetched at
// runtime and copied into a static buffer whose address GEO_DATA names
// from the start, so the decoder's B pointer is valid before the fetch
// completes. GEO_LEN is only used by the bench printer.
#pragma once
#include <stdint.h>

extern uint8_t g_pack_storage[];
extern uint32_t g_pack_len;
#define GEO_DATA g_pack_storage
#define GEO_LEN g_pack_len
