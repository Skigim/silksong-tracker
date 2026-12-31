"""Gathers the public page into site/, ready for a static host. Only what is named here goes in, so your saves, settings and removed items stay out."""
import json, shutil
from pathlib import Path

import helper

HERE = Path(__file__).parent
PAGE = ['index.html', 'logic.js', 'save.js', 'data.json', 'gates.json', 'climbs.json']


# Browsers may keep pictures for a week. The page asks for the map's by a new address after each publish
HEADERS = {'headers': [{'source': f'/{folder}/(.*)', 'headers': [{'key': 'Cache-Control', 'value': 'public, max-age=604800'}]} for folder in ('art', 'pins')]}


def build(site):
    data = json.loads((HERE / 'data.json').read_text(encoding='utf-8'))
    names = PAGE + [f'art/{name}.png' for name in data['art']] + [f'pins/{kind}.png' for kind in sorted({p['kind'] for p in data['pins']})]
    lost = [name for name in names if not (HERE / name).exists()]
    if lost:
        raise SystemExit(f'{len(lost)} files are missing, such as {lost[0]}. Run extract_art.py first.')
    for old in ('art', 'pins'):  # pictures the map no longer uses
        shutil.rmtree(site / old, ignore_errors=True)
    for name in names:
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HERE / name, site / name)
    (site / 'vercel.json').write_text(json.dumps(HEADERS, indent=2), encoding='utf-8')
    return len(names) + 1


if __name__ == '__main__':
    print(f"site/ holds {build(HERE / 'site')} files. Its live tracking accepts: {', '.join(sorted(helper.SITES))}")
