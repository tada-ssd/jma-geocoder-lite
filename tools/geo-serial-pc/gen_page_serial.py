from pathlib import Path
HERE = Path(__file__).parent
html = (HERE / 'template_serial.html').read_text(encoding='utf-8')
html = html.replace('%%LEAFLET_CSS%%', Path('/tmp/leaflet.css').read_text(encoding='utf-8'))
html = html.replace('%%LEAFLET_JS%%', Path('/tmp/leaflet.js').read_text(encoding='utf-8'))
esc = html.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')
(HERE / 'page_serial.h').write_text(
    '#pragma once\nstatic const char PAGE_HTML[] =\n"' + esc + '";\n', encoding='utf-8')
print('page_serial.h', (HERE / 'page_serial.h').stat().st_size, 'bytes')
