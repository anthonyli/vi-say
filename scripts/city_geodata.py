# SPDX-License-Identifier: Apache-2.0
"""Turn a local GeoJSON extract into one registered set of streets, heights, buildings and labels."""

import hashlib
import io
import json
import math
import re

from PIL import Image, ImageDraw

ZOOM = 16
UNITS = 10.0  # metres per scene unit at the centre of the extract
ROAD_TYPES = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'minor', 'service', 'path'}


def project(pair):
    if not isinstance(pair, list) or len(pair) < 2 or not all(type(n) in (int, float) for n in pair[:2]):
        raise ValueError('街区 GeoJSON 坐标应为 [经度, 纬度]')
    x, y = pair[:2]
    if not (-180 <= x <= 180 and -85 < y < 85):
        raise ValueError('街区数据需要经纬度坐标，不能直接使用投影米数')
    return [
        (x + 180) / 360 * 2**ZOOM,
        (1 - math.asinh(math.tan(math.radians(y))) / math.pi) * 2 ** (ZOOM - 1),
    ]


def parts(features):
    for feature in features:
        geo = feature.get('geometry') or {}
        kind = geo.get('type', '')
        if kind.removeprefix('Multi') not in ('Polygon', 'LineString', 'Point'):
            continue
        coords = geo['coordinates']
        for part in coords if kind.startswith('Multi') else [coords]:
            yield kind.removeprefix('Multi'), part, feature.get('properties') or {}


def vertices(rows):
    for kind, geo, _ in rows:
        if kind == 'Point':
            yield geo
        elif kind == 'LineString':
            yield from geo
        else:
            for ring in geo:
                yield from ring


def measure(value):
    match = re.fullmatch(r'\s*(\d+(\.\d+)?)\s*(?:m|米)?\s*', str(value))
    return float(match[1]) if match and 0 < float(match[1]) < 1500 else None


def build(streets, attribution, elevation=None):
    raw = streets.read_bytes()
    data = json.loads(raw.decode('utf-8-sig'))
    if data.get('type') != 'FeatureCollection':
        raise ValueError('--streets 需要 GeoJSON FeatureCollection')
    credit = (attribution or data.get('attribution') or '').strip()
    if not credit:
        raise ValueError('请用 --attribution 注明本期街区数据与高程来源')
    rows = list(parts(data['features']))
    left = top = math.inf
    right = bottom = -math.inf
    for pair in vertices(rows):
        x, y = project(pair)
        left, top, right, bottom = min(left, x), min(top, y), max(right, x), max(bottom, y)
    if left >= right or top >= bottom or max(right - left, bottom - top) > 1024:
        raise ValueError('请提供覆盖路线、范围适合本城街区的有效地理数据')
    latitude = math.atan(math.sinh(math.pi * (1 - (top + bottom) / 2**ZOOM)))
    unit = 40075016.686 * math.cos(latitude) / (2**ZOOM * UNITS)
    notes = []
    if elevation:
        grid = json.loads(elevation.read_text(encoding='utf-8-sig'))
        west, south, east, north = grid['bounds']
        x, y = project([west, north])
        end_x, end_y = project([east, south])
        if not (x <= left and y <= top and right <= end_x and bottom <= end_y):
            raise ValueError('高程范围没有覆盖街区')
        cols, lines, dem = grid['gw'], grid['gh'], grid['dem']
        if (
            not all(type(n) is int and n >= 2 for n in [cols, lines])
            or len(dem) != cols * lines
            or not all(math.isfinite(v) for v in dem)
        ):
            raise ValueError('高程网格尺寸或数值无效')
    else:
        pad = max(70 / unit, (right - left) * 0.09, (bottom - top) * 0.09)
        x, y, end_x, end_y = left - pad, top - pad, right + pad, bottom + pad
        cols = lines = 2
        dem = [0] * 4
        notes.append('未提供高程，地面为平面示意')
    w, h = (end_x - x) * unit, (end_y - y) * unit

    def local(p):
        a, b = project(p)
        return [round((a - x) * unit, 4), round((b - y) * unit, 4)]

    roads, water, landmarks, buildings, trees, stops, paint = [], [], [], [], [], [], []
    street_lights = []
    estimates = 0
    for kind, coords, tags in rows:
        name = (tags.get('name') or '').strip()
        if kind == 'Point':
            if tags.get('highway') == 'street_lamp':
                street_lights.append(local(coords))
            if tags.get('natural') == 'tree':
                trees.append(local(coords))
            if name:
                landmarks.append(dict(name=name, xz=local(coords)))
            if 'stop' in tags:
                if type(tags['stop']) is not int or not name:
                    raise ValueError('路线点需要 name 和数字 stop 作为顺序')
                stops.append((tags['stop'], dict(label=name, lon=coords[0], lat=coords[1])))
        elif kind == 'LineString' and (tags.get('highway') or tags.get('cls')):
            cls = (tags.get('highway') or tags['cls']).removesuffix('_link')
            if cls in ('construction', 'proposed', 'abandoned', 'rail'):
                continue
            if cls in ('footway', 'cycleway', 'steps', 'pedestrian', 'track'):
                cls = 'path'
            path = [local(p) for p in coords]
            if len(path) < 2:
                raise ValueError('道路至少需要两个点')
            road = dict(cls=cls if cls in ROAD_TYPES else 'minor', path=path, name=name)
            if tags.get('bridge') in ('yes', True):
                road['brunnel'] = 'bridge'
            roads.append(road)
        elif kind == 'Polygon':
            rings = [
                [local(p) for p in ring[:-1]] for ring in coords if len(ring) >= 4 and ring[0] == ring[-1]
            ]
            if not rings or len(rings) != len(coords):
                raise ValueError('建筑与绿地必须使用闭合的 GeoJSON 多边形')
            if tags.get('building') not in (None, False, 'no'):
                height = measure(tags.get('height'))
                if not height:
                    estimates += 1
                    height = 3 * (measure(tags.get('building:levels')) or 3)
                buildings.append([height, rings[0], rings[1:]])
            elif tags.get('natural') == 'water' or tags.get('water') or tags.get('waterway') == 'riverbank':
                water.append(rings[0])
                paint.append((rings, '#4a9399'))
            elif tags.get('leisure') in ('park', 'garden') or tags.get('natural') in ('wood', 'grassland'):
                paint.append((rings, '#85a987'))
    if not roads or not buildings:
        raise ValueError('街区提取文件需同时含 highway 道路和 building 建筑轮廓')
    if stops and (len(stops) < 2 or len({i for i, _ in stops}) != len(stops)):
        raise ValueError('请提供至少两个序号不同的路线点，或在建项后配置站点')
    if estimates:
        notes.append(f'{estimates} 栋建筑按楼层或街区常见尺度示意')
    notes.append('沿街铺装和停放车辆为示意')
    scale = 3072 / max(w, h)
    base = '#e2dbc7'
    texture = Image.new('RGB', (max(2, round(w * scale)), max(2, round(h * scale))), base)
    draw = ImageDraw.Draw(texture)
    for rings, color in paint:
        for i, ring in enumerate(rings):
            draw.polygon([(a * scale, b * scale) for a, b in ring], fill=base if i else color)
    png = io.BytesIO()
    texture.save(png, format='PNG')
    terrain = dict(
        x=x,
        y=y,
        zoom=ZOOM,
        w=w,
        h=h,
        size=unit,
        gw=cols,
        gh=lines,
        dem=dem,
        trees=trees,
        streetLights=street_lights,
        streetscape=True,
        buildings=buildings,
        surface='vector',
        verticalScale=1 / UNITS,
        metresPerUnit=UNITS,
    )
    files = {
        '地形.json': terrain,
        '路网.json': dict(roads=roads, water=water),
        '标注.json': dict(landmarks=landmarks, roads=[row for row in roads if row['name']]),
        '地色.png': png.getvalue(),
    }
    provenance = dict(
        attribution=' · '.join([credit, *notes]),
        streets_sha256=hashlib.sha256(raw).hexdigest(),
        estimated_heights=estimates,
    )
    if elevation:
        provenance['dem_sha256'] = hashlib.sha256(elevation.read_bytes()).hexdigest()
    return files, provenance, [s for _, s in sorted(stops)]
