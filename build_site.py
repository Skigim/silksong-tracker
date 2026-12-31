"""Gathers the public page into site/, ready for a static host. Only what is named here goes in, so your saves, settings and removed items stay out. The pictures have a site of their own: see build_art.py."""
import shutil
from pathlib import Path

import helper

HERE = Path(__file__).parent
PAGE = ['index.html', 'logic.js', 'save.js', 'data.json', 'gates.json', 'climbs.json']


def build(site):
    site.mkdir(exist_ok=True)
    for name in PAGE:
        shutil.copyfile(HERE / name, site / name)
    return len(PAGE)


if __name__ == '__main__':
    print(f"site/ holds {build(HERE / 'site')} files. Its live tracking accepts: {', '.join(sorted(helper.SITES))}")
