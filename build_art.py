"""Gathers the map pictures and pins into art-site/, which is hosted apart from the page so that publishing a fix never needs them.

They sit in a numbered folder that browsers keep for a year. When the pictures change, raise the number in ART in index.html, run this, and publish art-site/ before the page.
"""
import json, re, shutil
from pathlib import Path

HERE = Path(__file__).parent
HEADERS = {'headers': [{'source': '/(.*).png', 'headers': [{'key': 'Cache-Control', 'value': 'public, max-age=31536000, immutable'}]}]}


def build(site):
    number = re.search(r"const ART=.*'https://[^/']+/(\d+)/'", (HERE / 'index.html').read_text(encoding='utf-8'))[1]
    data = json.loads((HERE / 'data.json').read_text(encoding='utf-8'))
    names = [f'art/{name}.png' for name in data['art']] + [f'pins/{kind}.png' for kind in sorted({p['kind'] for p in data['pins']})]
    lost = [name for name in names if not (HERE / name).exists()]
    if lost:
        raise SystemExit(f'{len(lost)} pictures are missing, such as {lost[0]}. Run extract_art.py first.')
    for name in names:
        target = site / number / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and target.read_bytes() != (HERE / name).read_bytes():
            raise SystemExit(f'{name} has changed since folder {number} was made. Raise the number in ART in index.html.')
        shutil.copyfile(HERE / name, target)
    (site / 'vercel.json').write_text(json.dumps(HEADERS, indent=2), encoding='utf-8')
    return number, len(names)


if __name__ == '__main__':
    print('art-site/{}/ holds {} pictures'.format(*build(HERE / 'art-site')))
