# /// script
# requires-python = ">=3.11"
# dependencies = ["pyshp"]
# ///
"""Generate names4.h: per-category code->name tables (quake, weather,
river, volcano) from the four JMA shapefile DBFs. Missing names are
filled from other categories (priority quake > river > weather >
volcano)."""
import shapefile
from pathlib import Path
HERE = Path(__file__).parent
DS = HERE.parent / 'geocoder-dataset' / 'shp'
CATS = [('quake', 'city_quake'), ('weather', 'city_weather'),
        ('river', 'city_river'), ('volcano', 'city_volcano')]
raw = {}
for cat, slug in CATS:
    r = shapefile.Reader(str(DS / slug / f'{slug}.shp'))
    d = {}
    for rec in r.iterRecords():
        if rec[0] and rec[0] not in d:
            d[rec[0]] = (rec[2], rec[1])
    raw[cat] = d
PRIO = ['quake', 'river', 'weather', 'volcano']
def esc(s):
    return s.replace('\\', '\\\\').replace('"', '\\"')
out = ['#pragma once',
       'struct GeoName { const char* code; const char* name; const char* region; };']
for cat, _ in CATS:
    codes = set(raw[cat])
    # include codes the pack references even if absent from this DBF:
    # caller passes pack code lists via pack_codes.json if present
    lines = [f'static const GeoName NAMES_{cat.upper()}[] = {{']
    for code in sorted(codes):
        name, region = raw[cat][code]
        lines.append(f'  {{"{code}", "{esc(name)}", "{esc(region)}"}},')
    lines.append('};')
    lines.append(f'static const int NAMES_{cat.upper()}_N = {len(codes)};')
    out += lines
# merged fill table for codes missing in their own category
out.append('// cross-category fallback names for pack codes missing above')
out.append('static const GeoName NAMES_FILL[] = {')
fill = {}
for cat, _ in CATS:
    import json
    pack_codes = set()
    faces = json.loads((HERE.parent / 'geocoder-pack' / 'v2src' / 'faces.json').read_text())
    pack_codes = {f['codes'][cat] for f in faces if f['codes'][cat]}
    for code in pack_codes - set(raw[cat]):
        for p in PRIO:
            if code in raw[p]:
                fill[code] = raw[p][code]
                break
for code in sorted(fill):
    n, rg = fill[code]
    out.append(f'  {{"{code}", "{esc(n)}", "{esc(rg)}"}},')
out.append('};')
out.append(f'static const int NAMES_FILL_N = {len(fill)};')
(HERE / 'names4.h').write_text('\n'.join(out) + '\n', encoding='utf-8')
print('names4.h written, fill entries:', len(fill))
