#!/bin/sh
# Build the WebAssembly demo and stage the Pages site into demo/out/.
# Requires emscripten (em++); zlib comes from the emscripten zlib port.
set -e
cd "$(dirname "$0")/.."
mkdir -p demo/out
em++ -O2 -I demo -I decoder -I decoder/host demo/wasm_main.cpp -s USE_ZLIB=1 \
  -s EXPORTED_FUNCTIONS="['_geo_pack_buffer','_geo_pack_capacity','_geo_init','_geo_lookup_json','_geo_selftest_json']" \
  -s EXPORTED_RUNTIME_METHODS="['UTF8ToString','HEAPU8']" \
  -s INITIAL_MEMORY=25165824 -s ALLOW_MEMORY_GROWTH=1 \
  -o demo/out/geocoder.js
cp demo/index.html demo/out/index.html
cp data/geocoder_v2.bin demo/out/geocoder_v2.bin
echo "staged: demo/out/ (index.html, geocoder.js, geocoder.wasm, geocoder_v2.bin)"
