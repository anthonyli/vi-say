# SPDX-License-Identifier: Apache-2.0
"""Illustrative street frontage, planted verges and ground texture for a new vector draft."""

import json
import math
from pathlib import Path
import random

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from city_geodata import project


# Same widths (metres) as route-model.js. Reserve the entire carriageway first.
WIDTH = dict(motorway=22, trunk=20, primary=17, secondary=14, tertiary=11.5,
             minor=9, service=7, path=3.2)
PAPER = (226, 219, 199)
WATER = (74, 147, 153)
PARK = (133, 169, 135)
CREDIT = '沿街补绘建筑、层高、行道树、铺地和地色为三维示意，不能用于测量或导航'


def _overlap(building, x, z, radius):
    """Test a disc against solid walls and roof, excluding inner courtyards."""
    shell = building[1]
    holes = building[2] if len(building) > 2 else []
    filled = False
    for ring in [shell, *holes]:
        if len(ring) < 3:
            continue
        a, b = ring[-1]
        for c, d in ring:
            # Test edges as well as containment: a long wall can cut the
            # reserved disc even if all corners and the centre are outside.
            dx, dz = c-a, d-b
            length2 = dx*dx + dz*dz
            if length2:
                u = min(1, max(0, ((x-a)*dx + (z-b)*dz) / length2))
                if (a+u*dx-x)**2 + (b+u*dz-z)**2 < radius**2:
                    return True
                if (b > z) != (d > z) and x < a + dx*(z-b)/dz:
                    filled = not filled
            a, b = c, d
    return filled


def clear_sites(terrain, sites):
    """On a working copy only, reserve each explicit site radius in metres."""
    discs = []
    for site in sites:
        radius = site.get('clearance_m', 0)
        if type(radius) not in (int, float) or not math.isfinite(radius) or radius < 0:
            raise ValueError('地标 clearance_m 需要非负米数')
        if not radius:
            continue
        unit, xz = terrain.get('metresPerUnit'), site.get('xz')
        if (not isinstance(xz, (list, tuple)) or len(xz) != 2
                or not all(type(v) in (int, float) and math.isfinite(v) for v in [*xz, unit])
                or unit <= 0):
            raise ValueError('清理地标占地需要有效的 xz 和 metresPerUnit')
        discs.append((*xz, radius / unit))
    removed = dict(buildings=0, trees=0)
    if not discs:
        return removed
    info = terrain.get('illustrative', {}).copy()
    for key in removed:
        original = terrain.get(key, [])
        kept = []
        for i, item in enumerate(original):
            if key == 'buildings':
                occupied = any(_overlap(item, *disc) for disc in discs)
            else:
                occupied = any(math.hypot(item[0]-x, item[1]-z) < r for x, z, r in discs)
            if not occupied:
                kept.append(item)
            elif i >= len(original) - terrain.get('illustrative', {}).get(key, 0):
                # enrich() appends these elements after all measured ones.
                info[key] -= 1
        removed[key] = len(original)-len(kept)
        if removed[key]:
            terrain[key] = kept
    if info:
        terrain['illustrative'] = info
    return removed


def _lots(path, spacing, rng):
    """Space lots by arc length across short OSM segments. The tangent orients each facade."""
    offset = rng.random() * spacing
    for a, b in zip(path, path[1:]):
        dx, dz = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dz)
        if length == 0:
            continue
        u, v = dx / length, dz / length
        while offset < length:
            yield a[0] + u * offset, a[1] + v * offset, u, v
            offset += spacing
        offset -= length


def _frontage(x, z, u, v, w, d):
    return [(x + w*a*u - d*b*v, z + w*a*v + d*b*u)
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def _vacant(mask, lot):
    # Check the oriented rectangle, not just its centre, to protect corners and curving roads.
    xs, ys = zip(*lot)
    x, y = math.floor(min(xs)), math.floor(min(ys))
    right, bottom = math.ceil(max(xs))+1, math.ceil(max(ys))+1
    if x < 2 or y < 2 or right >= mask.width-2 or bottom >= mask.height-2:
        return False
    local = mask.crop((x, y, right, bottom))
    if not local.getbbox():
        return True
    stencil = Image.new('L', local.size)
    ImageDraw.Draw(stencil).polygon([(a-x, b-y) for a, b in lot], fill=255)
    return not ImageChops.darker(stencil, local).getbbox()


def _reserve(mask, terrain, folder, scale, unit):
    draw = ImageDraw.Draw(mask)
    for _, outline, *_ in terrain['buildings']:
        draw.polygon([(x*scale, z*scale) for x, z in outline], fill=255)

    def reserve(x, z, radius):
        r = max(radius*unit, 1)
        x, z = x*scale, z*scale
        draw.ellipse((x-r, z-r, x+r, z+r), fill=255)

    for x, z in terrain.get('trees', []) + terrain.get('streetLights', []):
        reserve(x, z, 3)
    for filename, key in [('标注.json', 'landmarks'), ('路线模型.json', 'street_models')]:
        path = folder / filename
        if path.is_file():
            for item in json.loads(path.read_text(encoding='utf-8')).get(key, []):
                if 'xz' in item:
                    reserve(*item['xz'], max(18, item.get('clearance_m', 0)))
    path = folder / '街区资料' / '街区来源.json'
    if path.is_file():
        for item in json.loads(path.read_text(encoding='utf-8')).get('places', []):
            if item['class'] == 'junction':
                continue
            tx, ty = project(item['coords'])
            reserve((tx-terrain['x'])*terrain['size'], (ty-terrain['y'])*terrain['size'],
                    12 if item['class'] == 'building' else 32)

    if terrain.get('dem'):
        w, h = terrain['gw'], terrain['gh']
        dz, dx = np.gradient(np.array(terrain['dem']).reshape(h, w),
                             terrain['h']*terrain['metresPerUnit']/(h-1),
                             terrain['w']*terrain['metresPerUnit']/(w-1))
        cliff = Image.fromarray(np.uint8(np.hypot(dx, dz) > .22) * 255)
        mask.paste(255, mask=cliff.resize(mask.size, Image.Resampling.NEAREST))


def _place(terrain, roads, mask, scale, unit):
    rng = random.Random(16219)
    streets = []
    used = ImageDraw.Draw(mask)
    for row in roads:
        line = [(x*scale, z*scale) for x, z in row['path']]
        width = WIDTH.get(row['cls'], 9)
        used.line(line, 255, max(2, math.ceil((width+1)*unit)), joint='curve')
        if row['cls'] not in ('motorway', 'trunk', 'path') and not row.get('brunnel'):
            streets.append((width, line))
    rng.shuffle(streets)
    area = terrain['w'] * terrain['h'] * terrain['metresPerUnit']**2 / 1e6
    homes, trees = [], []
    limit = max(0, min(5300, round(area*760) - len(terrain['buildings'])))
    for second in (False, True):
        for width, line in streets:
            if len(homes) >= limit:
                break
            spacing = (26 if second else 21)*unit
            for x, z, u, v in _lots(line, spacing, rng):
                for side in (-1, 1):
                    if len(homes) >= limit:
                        break
                    if rng.random() < (.28 if second else .11):
                        continue
                    w = rng.uniform(12, 24) * unit/2
                    d = rng.uniform(13, 24) * unit/2
                    offset = side*(d + (width/2 + rng.uniform(4, 7) + (24 if second else 0))*unit)
                    a, b = x-offset*v, z+offset*u
                    if not (0 <= a < mask.width and 0 <= b < mask.height) or mask.getpixel((int(a), int(b))):
                        continue
                    lot = _frontage(a, b, u, v, w+1.6*unit, d+1.6*unit)
                    if not _vacant(mask, lot):
                        continue
                    used.polygon(lot, fill=255)
                    ring = [[round(xx/scale, 4), round(zz/scale, 4)] for xx, zz in _frontage(a, b, u, v, w, d)]
                    levels = rng.choice([2, 2, 3, 3, 4, 5, 6] if width >= 11 else [1, 2, 2, 3, 3, 4])
                    homes.append([round(levels*3.12 + rng.uniform(.3, 1.6), 2), ring, []])

    tree_limit = min(2400, round(area*360))
    for width, line in streets:
        if len(trees) >= tree_limit:
            break
        for x, z, u, v in _lots(line, 17*unit, rng):
            for side in (-1, 1):
                if len(trees) >= tree_limit:
                    break
                gap = side*(width/2 + 3.8)*unit
                a, b = x-gap*v, z+gap*u
                r = 2.2*unit
                if not _vacant(mask, _frontage(a, b, u, v, r, r)):
                    continue
                used.ellipse((a-r,b-r,a+r,b+r), fill=255)
                trees.append([round(a/scale, 4), round(b/scale, 4)])
    return homes, trees


def _texture(source, protected, terrain, roads, unit, scale):
    """A procedural pavement texture and local occlusion beneath the 3D geometry."""
    size = source.size
    lots = Image.new('L', size)
    draw = ImageDraw.Draw(lots)
    for _, outline, *_ in terrain['buildings']:
        draw.polygon([(x*scale, z*scale) for x, z in outline], fill=255)
    distance = lots.filter(ImageFilter.GaussianBlur(max(1, unit*17)))
    corridor = ImageDraw.Draw(distance)
    for row in roads:
        path = [(x*scale, z*scale) for x, z in row['path']]
        width = WIDTH.get(row['cls'], 9)
        corridor.line(path, 165, max(1, round((width+17)*unit)), joint='curve')
    distance = distance.filter(ImageFilter.GaussianBlur(max(1, unit*8)))
    texture = ImageOps.colorize(distance, (129, 153, 111), (214, 203, 180), whitepoint=130)
    road = ImageDraw.Draw(texture)
    for curb in (True, False):
        for row in roads:
            path = [(x*scale, z*scale) for x, z in row['path']]
            width = WIDTH.get(row['cls'], 9)
            color = (187, 178, 158) if curb else (113, 116, 118) if width > 5 else (162, 151, 134)
            road.line(path, color, max(1, round((width+(4 if curb else 0))*unit)), joint='curve')
    for x, z in terrain['trees']:
        x, z, r = x*scale, z*scale, unit*3
        draw.ellipse((x-r, z-r, x+r, z+r), fill=194)
    cover = lots.filter(ImageFilter.GaussianBlur(max(1, unit*2.8)))
    texture = ImageChops.multiply(texture, cover.point(lambda p: 255 - p*.37).convert('RGB'))
    rng = np.random.default_rng(9421)
    for radius, spread in ((35, 18), (7, 9)):
        shape = tuple(max(2, round(v/(unit*radius))) for v in size[::-1])
        noise = Image.fromarray(rng.integers(128-spread, 128+spread, shape, dtype=np.uint8))
        shade = noise.resize(size, Image.Resampling.BILINEAR).convert('RGB')
        texture = ImageChops.add(texture, shade, offset=-128)
    # Reserve two exact palette slots for the mapped parks and shorelines.
    indexed = texture.quantize(colors=126, dither=Image.Dither.NONE)
    palette = indexed.getpalette()[:378]
    indexed.putpalette(palette + [0] * (378 - len(palette)) + list(WATER + PARK))
    indexed.paste(126, mask=protected)
    indexed.paste(127, mask=source.getchannel('R').point(lambda v: 255 if v == PARK[0] else 0))
    return indexed


def enrich(folder: Path) -> dict:
    """Enhance a freshly generated city-plan vector draft, never a supplied photograph or model."""
    folder = Path(folder)
    path = folder / '地形.json'
    terrain = json.loads(path.read_text(encoding='utf-8'))
    if 'illustrative' in terrain:
        return terrain['illustrative']
    if terrain.get('surface') != 'vector' or not terrain.get('streetscape') or not terrain.get('metresPerUnit'):
        raise ValueError('仅能补绘新建的米制街区底图')
    roads = json.loads((folder/'路网.json').read_text(encoding='utf-8'))['roads']
    image = folder / '地色.png'
    with Image.open(image) as im:
        source = im.convert('RGB')
    colors = source.getcolors(3)
    if not colors or any(c not in {PAPER, WATER, PARK} for _, c in colors):
        raise ValueError('地色已有自定义内容，保留原图')
    protected = source.getchannel('R').point(lambda v: 0 if v == PAPER[0] else 255)
    mask = protected.copy()
    scale = source.width/terrain['w']
    unit = scale/terrain['metresPerUnit']
    _reserve(mask, terrain, folder, scale, unit)
    homes, trees = _place(terrain, roads, mask, scale, unit)
    terrain['buildings'].extend(homes)
    terrain['trees'].extend(trees)
    result = dict(buildings=len(homes), trees=len(trees), attribution=CREDIT)
    terrain['illustrative'] = result
    texture = _texture(source, protected, terrain, roads, unit, scale)
    texture.save(image)
    path.write_text(json.dumps(terrain, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    return result
