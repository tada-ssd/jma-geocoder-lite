# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
from pathlib import Path
HERE = Path(__file__).parent
html = (HERE / 'template.html').read_text(encoding='utf-8')
html = html.replace('%%LEAFLET_CSS%%', (HERE / 'leaflet.css').read_text(encoding='utf-8'))
html = html.replace('%%LEAFLET_JS%%', (HERE / 'leaflet.js').read_text(encoding='utf-8'))
assert ')PAGEHTML"' not in html
out = '#pragma once\nstatic const char PAGE_HTML[] = R"PAGEHTML(' + html + ')PAGEHTML";\n'
(HERE / 'page.h').write_text(out, encoding='utf-8')
print('page.h bytes', len(out))
