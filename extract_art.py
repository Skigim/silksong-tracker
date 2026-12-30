"""Copies the map pictures and pins from your own installed game into art/ and pins/. Run it once; it only reads the game.

    python extract_art.py ["path to 'Hollow Knight Silksong_Data'"]
"""
import json, shutil, subprocess, sys, tempfile, warnings
from pathlib import Path
import UnityPy
from PIL import Image, ImageChops

warnings.filterwarnings('ignore')
UnityPy.config.FALLBACK_UNITY_VERSION = '6000.0.61f1'
HERE = Path(__file__).parent
BUNDLES = 'maps_assets_all.bundle', 'atlases_assets_assets/sprites/_atlases/hornet_map.spriteatlas.bundle', 'atlases_assets_assets/sprites/_atlases/hornet_map_patch.spriteatlas.bundle'
PINS = {'pin_bench': 'bench', 'pin_stag_station': 'bellway', 'pin_tube_station': 'ventrica', 'pin_shop': 'shop', 'pin_flea': 'caravan', 'pin_boat': 'boat'}
SKIP = 'Main Quest Pins', 'Shade Pos', 'Map Markers', 'Flea Tracker Markers', 'Compass Icon'


def game_data():
    if len(sys.argv) > 1:
        return Path(sys.argv[1])
    found = subprocess.run(['powershell', '-NoProfile', '-Command', '(Get-AppxPackage TeamCherry.HollowKnightSilksong).InstallLocation'], capture_output=True, text=True).stdout.strip()
    if not found:
        sys.exit("Could not find the Xbox-app version of Silksong. Pass the path to its 'Hollow Knight Silksong_Data' folder.")
    return Path(found) / 'Hollow Knight Silksong_Data'


def main(out):
    """Saves the pictures in out, so a failure part-way leaves those already in art/ and pins/ alone."""
    base = game_data() / 'StreamingAssets/aa/StandaloneWindows64'
    env = UnityPy.load(*[str(base / b) for b in BUNDLES])
    everything = {(o.assets_file.name.lower(), o.path_id): o for o in env.objects}
    home = next(o for o in env.objects if o.type.name == 'Transform').assets_file
    objects, spots, renderers, full = {}, {}, {}, {}
    for o in env.objects:
        if o.assets_file is not home:
            continue
        kind = o.type.name
        if kind == 'GameObject':
            objects[o.path_id] = o.read_typetree()
        elif kind in ('Transform', 'RectTransform'):
            spots[o.path_id] = o.read_typetree()
        elif kind == 'SpriteRenderer':
            t = o.read_typetree()
            renderers[t['m_GameObject']['m_PathID']] = t

    def sprite(p):
        if not p['m_PathID']:
            return None
        file = home.externals[p['m_FileID'] - 1].path.split('/')[-1].lower() if p['m_FileID'] else home.name.lower()
        return everything.get((file, p['m_PathID']))

    # A room drawn in stages keeps its finished picture in a script's fullSprite. In a room that starts hidden (state 0) that field is a leftover, often a neighbour's picture
    for o in env.objects:
        if o.assets_file is home and o.type.name == 'MonoBehaviour':
            try:
                t = o.read_typetree()
            except Exception:
                continue
            if t.get('fullSprite') and t['initialState']:
                full[t['m_GameObject']['m_PathID']] = sprite(t['fullSprite'])

    def owner(t):
        return t['m_GameObject']['m_PathID']

    wanted = json.loads((HERE / 'data.json').read_text(encoding='utf-8'))['art']
    for folder in ('art', 'pins'):
        (out / folder).mkdir()

    pieces = {}  # name -> [(picture, x, y)] with the centre in pixels; some names are used twice, and one room is drawn in two pieces
    root = next(t for t in spots.values() if objects[owner(t)]['m_Name'] == 'Game_Map_Hornet')
    for zone in (spots[c['m_PathID']] for c in root['m_Children']):
        if objects[owner(zone)]['m_Name'] in SKIP:
            continue
        for room in (spots[c['m_PathID']] for c in zone['m_Children']):
            name, look = objects[owner(room)]['m_Name'], renderers.get(owner(room))
            if name not in wanted or not look or not objects[owner(room)]['m_IsActive'] or not sprite(look['m_Sprite']):
                continue
            image = (full.get(owner(room)) or sprite(look['m_Sprite'])).read().image.convert('RGBA')
            if look['m_FlipX'] != (room['m_LocalScale']['x'] < 0):
                image = image.transpose(Image.FLIP_LEFT_RIGHT)
            if look['m_FlipY'] != (room['m_LocalScale']['y'] < 0):
                image = image.transpose(Image.FLIP_TOP_BOTTOM)
            tint = tuple(round(look['m_Color'][k] * 255) for k in 'rgb') + (255,)
            at = room['m_LocalPosition']
            pieces.setdefault(name, []).append((ImageChops.multiply(image, Image.new('RGBA', image.size, tint)), at['x'] * 100, -at['y'] * 100))

    for name, parts in pieces.items():
        width, height = (round(v * 100) for v in wanted[name][2:])
        parts.sort(key=lambda part: abs(part[0].width / part[0].height - width / height))
        image = parts[0][0]
        if len(parts) > 1 and abs(image.width / image.height - width / height) > .05:  # no single picture has the right shape
            corners = [(x - p.width / 2, y - p.height / 2) for p, x, y in parts]
            left, top = min(x for x, _ in corners), min(y for _, y in corners)
            image = Image.new('RGBA', (width, height))
            for (part, _, _), (x, y) in zip(parts, corners):
                image.alpha_composite(part, (min(round(x - left), width - part.width), min(round(y - top), height - part.height)))
        image.save(out / 'art' / f'{name}.png')

    pins = set()
    for look in renderers.values():
        source = sprite(look['m_Sprite'])
        name = source and source.read_typetree()['m_Name']
        if name in PINS and name not in pins:
            source.read().image.convert('RGBA').save(out / 'pins' / f'{PINS[name]}.png')
            pins.add(name)
    if not pieces or not pins:
        sys.exit('Found no map pictures or no pins, so art/ and pins/ are unchanged. The game may have changed its files.')
    shutil.copytree(out, HERE, dirs_exist_ok=True)
    print(f'{len(pieces)} of {len(wanted)} map pictures and {len(pins)} of {len(PINS)} pins saved')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        main(Path(folder))
