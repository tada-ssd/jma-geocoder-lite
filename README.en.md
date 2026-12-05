English | [日本語](README.md)

# jma-geocoder-lite

A reverse geocoder that converts the Japan Meteorological Agency (JMA) disaster-prevention GIS shapefiles (municipality-level warning areas) into a lightweight binary pack (GEO1 format) and resolves latitude/longitude to area codes. The four shapefile sets (905 MB in total) become a 3.67 MB pack, and the decoder is a single-header C++ implementation that runs unchanged from microcontrollers such as ESP32 to PCs.

## Getting Started

These instructions will get you a copy of the project up and running on your local machine for development and testing purposes.

The pack (`data/geocoder_v2.bin`) is included in this repository, so no data download is needed just to try it.

### Prerequisites

- To build the host decoder: a C++ compiler (e.g. g++) and the zlib development files
- For the Python reference implementation and the pipeline: Python 3.11 or later. The pipeline uses uv (for PEP 723 dependency resolution)
- To rebuild from the shapefiles: several GB of free memory and disk space

### Installing

The steps below build the decoder on a host (PC) and run the verification vectors.

1. Generate a C header from the pack.

```
python3 tools/bin2header.py data/geocoder_v2.bin decoder/host/geo_data.h
```

2. Build the verification program.

```
g++ -O2 -I decoder -I decoder/host decoder/host/example_check.cpp -o /tmp/check -lz
```

3. Run it. It reports how many of the 218 verification vectors stored in the pack agree with the reference decoder.

```
/tmp/check
# lookup: 202/218 correct, avg ... us, max ... us
```

4. Look up an arbitrary coordinate.

```
g++ -O2 -I decoder -I decoder/host decoder/host/example_lookup.cpp -o /tmp/lookup -lz
/tmp/lookup 35.681 139.767
# quake   1310100 千代田区
# weather 1310100 千代田区
# river   1310100 千代田区
# volcano 1310100 千代田区
```

Place names are printed in Japanese, as stored in the data. A pure-Python lookup (standard library only) is also available.

```
python3 pipeline/lookup_py.py 35.681 139.767
```

## Running the tests

### Break down into end to end tests

- `decoder/host/example_check.cpp` verifies the decoder against the 218 verification vectors sampled when the pack was built. 202/218 is the number of points that agree with the reference (Python) decoder; the rest fall into a neighbouring face near a boundary.
- Accuracy verification: on a nationwide 0.005-degree grid (1,524,875 land points), 98.91% of the points match the original shapefiles exactly, and every mismatch lies within 250 m of an original boundary. See `ACCURACY.md` for the method and results; `pipeline/verify_grid.py` and `pipeline/lookup_ref.py` reproduce it.
- GitHub Actions (`.github/workflows/ci.yml`) runs the build and the checks above on every push.

### And coding style tests

Tools written against the standard library only are syntax-checked in CI with `python3 -m py_compile`. No linter is enforced.

## Deployment

### Embedding into your own project

Copy `decoder/geo_impl.h` (and `decoder/names4.h` if you need place names) into your project, generate `geo_data.h` from the pack you use with `tools/bin2header.py`, and place it in the same folder. The decoder's only dependency is an inflate implementation (zlib, miniz, etc.). A complete ESP32-S3 implementation is in the sister repository [esp32-jma-geocoder](https://github.com/tada-ssd/esp32-jma-geocoder).

### Rebuilding the data (following JMA edition updates)

The driver script `pipeline/rebuild.py` runs the whole chain: fetch, build, merge, pack, name tables, verify, and stage.

```
python3 pipeline/rebuild.py               # rebuild from the editions in the manifest
python3 pipeline/rebuild.py --refresh     # check for newer JMA editions first
```

Each build updates `data/PROVENANCE.json` (source editions, SHA256 values, pack statistics).

Access to JMA servers happens only when the data-fetch tools are run manually. There is no polling, crawling, or scheduled downloading. A downloaded zip is not fetched again as long as its SHA256 matches, and an edition check (`--refresh`) reads a single index page. Requests identify the tool in the User-Agent header.

Scope of the guarantee: the accuracy figures in `ACCURACY.md` cover only the verified shapefile editions recorded in `pipeline/manifest.json` and `data/PROVENANCE.json`. If a shapefile differs from the record (file size, record count, or SHA256), the fetch and build stages print a warning and stop. Pass `--allow-unverified` only for an intentionally newer edition (the result remains unverified until the verification stage passes and PROVENANCE is regenerated).

## Built With

- Python 3.11+ (pipeline; dependencies declared with PEP 723 and resolved by uv)
- shapely / pyshp / pyproj (shapefile processing and coordinate conversion)
- C++ (decoder; zlib on hosts, the ROM tinfl on ESP32)
- Leaflet 1.9.4 (map pages in `tools/`)

## Contributing

Please see `CONTRIBUTING.md` for the pull request process (in Japanese).

## Versioning

We use SemVer for versioning. For the versions available, see the tags on this repository. Data pack versions are recorded, together with the source JMA editions, in `data/PROVENANCE.json`.

## Authors

- **tada-ssd** - *Initial work*

## License

The code is licensed under the MIT License - see the `LICENSE` file for details.

The data (the packs in `data/` and the source data of the name tables) is provided under the Japan Meteorological Agency's terms of use (Public Data License v1.0, PDL1.0) - see `NOTICE.md` for details.

## Acknowledgments

- Japan Meteorological Agency - for publishing the disaster-prevention GIS data
- Geospatial Information Authority of Japan - GSI Tiles
- The Leaflet and miniz projects
