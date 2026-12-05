#pragma once
#include <cstddef>
#include <zlib.h>
#define TINFL_FLAG_PARSE_ZLIB_HEADER 1
#define TINFL_DECOMPRESS_MEM_TO_MEM_FAILED ((size_t)-1)
static inline size_t tinfl_decompress_mem_to_mem(void* out, size_t outlen,
    const void* in, size_t inlen, int) {
  uLongf dlen = outlen;
  if (uncompress((Bytef*)out, &dlen, (const Bytef*)in, inlen) != Z_OK)
    return TINFL_DECOMPRESS_MEM_TO_MEM_FAILED;
  return dlen;
}
