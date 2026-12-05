English | [日本語](README.md)

# jma-geocoder-lite

A reverse geocoder that packs the Japan Meteorological Agency (JMA) forecast-area GIS data (municipality level) into a 3.7 MB binary that resolves latitude/longitude to area codes. The decoder is a single-header C++ implementation that runs unchanged from microcontrollers to PCs.

| Item | Details |
|---|---|
| Coverage | Four categories - earthquake, weather, river flood, volcano - at municipality level (1,894 / 1,805 / 1,741 / 1,745 codes) |
| Pack | GEO1 format, 3,665,495 bytes (0.40% of the 905 MB of source shapefiles). Spec: [FORMAT.md](FORMAT.md) |
| Accuracy | 98.91% of land points match the source data exactly; every mismatch lies within 250 m of an original boundary ([ACCURACY.md](ACCURACY.md)) |
| Lookup time | 244 ms average on an ESP32-S3, under 1 ms on a PC |
| Source data | JMA forecast-area GIS data (Public Data License v1.0), processed |

A browser demo (verification site) is also available: https://tada-ssd.github.io/jma-geocoder-lite/

## Quick start

The pack is included in `data/`; no download is needed.

```sh
python3 tools/bin2header.py data/geocoder_v2.bin decoder/host/geo_data.h
g++ -O2 -I decoder -I decoder/host decoder/host/example_lookup.cpp -o /tmp/lookup -lz
/tmp/lookup 35.681 139.767
# quake   1310100 千代田区
# weather 1310100 千代田区
# river   1310100 千代田区
# volcano 1310100 千代田区
```

Place names are printed in Japanese, as stored in the data. A pure-Python lookup (standard library only) is also available:

```sh
python3 pipeline/lookup_py.py 35.681 139.767
# {"lat": 35.681, "lon": 139.767, "quake": "1310100", "weather": "1310100", ...}
```

To run the 218 verification vectors, build and run `decoder/host/example_check.cpp` the same way (202/218 agree with the reference decoder).

## Usage (decoder API)

Include `decoder/geo_impl.h` and place a `geo_data.h` generated from the pack next to it. Coordinates are longitude/latitude multiplied by 1e5, as integers.

```cpp
#include "geo_impl.h"

// Once at startup: initialise the section offsets from the pack header
N_ARCS = rd32(B + 4);  N_FACES = rd32(B + 8);  N_AB = rd32(B + 12);
AB_IDX_OFF = rd32(B + 16);  FACES_OFF = rd32(B + 20);  GRID_OFF = rd32(B + 24);
// (see initGeo() in decoder/host/example_lookup.cpp for the full init,
//  including the dictionary scan)

char out[4][16];
int32_t px = (int32_t)(lon * 100000.0f), py = (int32_t)(lat * 100000.0f);
if (lookupAll(px, py, out) >= 0) {
  // out = {quake, weather, river, volcano} code strings; -1 means no match
}
```

For place names, use the tables in `decoder/names4.h` (code to name / formal region name). The decoder's only dependency is an inflate implementation (zlib, miniz, etc.).

## Rebuilding the data

When JMA publishes a newer edition of the GIS data, rebuild with the pipeline:

```sh
python3 pipeline/rebuild.py            # fetch, build, merge, pack, names, verify, stage
python3 pipeline/rebuild.py --refresh  # check for newer editions and update the manifest first
```

The build runs per-prefecture in parallel and needs several GB of memory and a while to finish. Each build records its provenance in `data/PROVENANCE.json`.

The guarantee covers only the verified editions recorded in the manifest and PROVENANCE. A shapefile that differs from the record triggers a warning and a stop (continue only for an intentional new edition, with `--allow-unverified`). JMA servers are contacted only by manual data fetches - no polling or crawling.

## Documentation

- [FORMAT.md](FORMAT.md) - the GEO1 pack format
- [ACCURACY.md](ACCURACY.md) - accuracy verification method, results, and the confidence map
- [data/README.md](data/README.md) - pack provenance and editions (in Japanese)
- [NOTICE.md](NOTICE.md) - attribution and licensing details (in Japanese)
- [CONTRIBUTING.md](CONTRIBUTING.md) - how to contribute (in Japanese)

An ESP32-S3 implementation is in the sister repository [esp32-jma-geocoder](https://github.com/tada-ssd/esp32-jma-geocoder).

## License

The code is MIT licensed (`LICENSE`). The data is provided under the Public Data License v1.0 (PDL1.0). Source: Japan Meteorological Agency website (https://www.data.jma.go.jp/developer/gis.html); this pack was created by processing that data. See `NOTICE.md` for details.
