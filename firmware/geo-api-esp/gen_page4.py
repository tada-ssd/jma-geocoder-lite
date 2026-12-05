from pathlib import Path
HERE = Path(__file__).parent
html = (HERE / 'template4.html').read_text(encoding='utf-8')
html = html.replace('%%LEAFLET_CSS%%', Path('/tmp/leaflet.css').read_text(encoding='utf-8'))
html = html.replace('%%LEAFLET_JS%%', Path('/tmp/leaflet.js').read_text(encoding='utf-8'))
esc = html.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')
(HERE / 'page4.h').write_text(
    '#pragma once\nstatic const char PAGE_HTML[] =\n"' + esc + '";\n', encoding='utf-8')
print('page4.h', (HERE / 'page4.h').stat().st_size, 'bytes')
