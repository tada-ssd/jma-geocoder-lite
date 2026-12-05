# /// script
# requires-python = ">=3.11"
# dependencies = ["pyshp"]
# ///
"""Generate names.h (code -> short name, formal region name) from the
city_quake shapefile DBF."""
import shapefile
from pathlib import Path
HERE = Path(__file__).parent
r = shapefile.Reader(str(HERE.parent / 'geocoder-dataset' / 'shp' / 'city_quake' / 'city_quake.shp'))
names = {}
for rec in r.iterRecords():
    code, region, name = rec[0], rec[1], rec[2]
    if code not in names:
        names[code] = (name, region)
def esc(s):
    return s.replace('\\', '\\\\').replace('"', '\\"')
lines = ['#pragma once',
         'struct GeoName { const char* code; const char* name; const char* region; };',
         'static const GeoName GEO_NAMES[] = {']
for code in sorted(names):
    n, rg = names[code]
    lines.append(f'  {{"{code}", "{esc(n)}", "{esc(rg)}"}},')
lines.append('};')
lines.append(f'static const int GEO_NAMES_N = {len(names)};')
(HERE / 'names.h').write_text('\n'.join(lines) + '\n', encoding='utf-8')
print('names:', len(names))
