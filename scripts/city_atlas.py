# SPDX-License-Identifier: Apache-2.0
"""Resolve an administrative name and prepare offline relief layers for the city player."""

import io
import json
import math
from pathlib import Path
import re
import unicodedata

import numpy as np
from PIL import Image

from city_atlas_dem import CREDIT, cached, elevation, latitude, northing


BASE = 'https://geo.datav.aliyun.com/areas_v3/bound/'
SOURCE = 'https://datav.aliyun.com/portal/school/atlas/area_selector'
BORDERS = '行政区划示意 · 阿里云 DataV.GeoAtlas / 高德开放平台'
METRO = {'110000', '120000', '310000', '500000', '810000', '820000'}


def _point(p):
    return (isinstance(p, list) and len(p) == 2 and all(type(n) in (float, int) for n in p)
            and -180 <= p[0] <= 180 and -85 < p[1] < 85)


def _code(value):
    return bool(re.fullmatch(r'[1-9][0-9]{5}', str(value)))


def _index(raw):
    rows = json.loads(raw)
    if not isinstance(rows, list) or not rows:
        raise ValueError('缺少地名索引')
    by_id = {}
    for row in rows:
        code = str(row['adcode'])
        if (not _code(code) or code in by_id or not row['name']
                or not _point([row['lng'], row['lat']]) or row['level'] not in
                ('country', 'province', 'city', 'district')):
            raise ValueError('行政区划索引名称、编码或坐标有误')
        by_id[code] = row
    return by_id


def _short(name):
    for suffix in ('特别行政区', '维吾尔自治区', '壮族自治区', '回族自治区', '自治区', '省', '市'):
        if name.endswith(suffix):
            return name[:-len(suffix)]
    return name


def resolve(city, index, adcode=None):
    """Match complete names and province-qualified names. Never turn a partial hit into a choice."""
    query = re.sub(r'[\s/·，,]+', '', unicodedata.normalize('NFKC', city))
    if not query or (adcode is not None and not _code(adcode)):
        raise ValueError('请提供城市名称，指定行政区划编码时需用六位数字')
    matches = []
    for code, row in index.items():
        if row['level'] not in ('city', 'district') and code not in METRO:
            continue
        if adcode is not None and code != str(adcode):
            continue
        names = {row['name'], _short(row['name'])}
        # Province + county-level city and province + prefecture + district
        # are both valid disambiguations; a parent must match in full.
        parent = str(row['parent'])
        context = []
        for _ in range(2):
            if parent not in index or index[parent]['level'] == 'country':
                break
            full = index[parent]['name']
            context.insert(0, full)
            names.update({p + n for n in names for p in (full, _short(full))})
            parent = str(index[parent]['parent'])
        if query in names:
            matches.append((row, ''.join(context) + row['name'] + ' ' + code))
    if not matches:
        raise ValueError(f'未找到对应区划 {city}，请核对全称和编码，或提供本期地理数据')
    if len(matches) > 1:
        raise ValueError('同名地点，请补充省市或区划编码：' + '、'.join(label for _, label in matches))
    return matches[0][0]


def _rings(feature):
    shape = feature['geometry']
    polygons = shape['coordinates']
    if shape['type'] == 'Polygon':
        polygons = [polygons]
    elif shape['type'] != 'MultiPolygon':
        raise ValueError('行政边界需要 Polygon 或 MultiPolygon')
    paths = [ring for polygon in polygons for ring in polygon]
    if not paths or any(len(ring) < 3 or not all(map(_point, ring)) for ring in paths):
        raise ValueError('行政边界轮廓或坐标不完整')
    return paths


def _features(raw, code):
    data = json.loads(raw)
    if data['type'] != 'FeatureCollection' or not isinstance(data['features'], list) or not data['features']:
        raise ValueError('行政边界文件为空')
    ids = set()
    for f in data['features']:
        props = f['properties']
        key = str(props['adcode'])
        if key != '100000_JD' or code != '100000':
            if (not _code(key) or key in ids or not props.get('name')
                    or str(props['parent']['adcode']) != code):
                raise ValueError('行政区划编码、名称或上级区划不一致')
        ids.add(key)
        _rings(f)
    return data


def _bounds(paths):
    # Same field of view as live-regions.mjs, padded for camera orbit.
    coords = np.array([p for ring in paths for p in ring])
    w, s = coords.min(axis=0)
    e, n = coords.max(axis=0)
    if w >= e or s >= n:
        raise ValueError('市界范围无效')
    x, y = (w+e)/2, (northing(n)+northing(s))/2
    span = max(math.radians(e-w), 1.45*(northing(n)-northing(s)), .0002)
    dx, dy = math.degrees(.83*span), .53*span
    return [float(x-dx), latitude(y-dy), float(x+dx), latitude(y+dy)]


def _shaded_relief(heights):
    # The renderer mixes these sRGB bytes with the same blue/teal palette as
    # the national map. Light the actual slopes and keep the coastal shelf dark.
    top = max(120, float(np.percentile(heights, 99.5)))
    amount = np.sqrt(np.clip(heights/top, 0, 1))
    south, east = np.gradient(heights)
    slope = east*.8 + south*.6
    side = slope / np.sqrt(28**2 + east**2 + south**2)
    rgb = np.array([43, 91, 111]) + amount[:, :, None] * [95, 92, 83]
    rgb *= (1 + .5*side[:, :, None])
    rgb[heights == 0] = [21, 63, 86]
    out = io.BytesIO()
    Image.fromarray(np.uint8(np.clip(rgb, 0, 255))).save(out, format='PNG')
    return out.getvalue()


def _relief(border, districts, cache, offline):
    outline = _rings(border)
    areas = []
    for f in districts['features']:
        props = f['properties']
        paths = _rings(f)
        point = next((p for p in (props.get('centroid'), props.get('center')) if _point(p)), paths[0][0])
        areas.append(dict(id=str(props['adcode']), name=props['name'], paths=paths, point=point))
    bounds = _bounds(outline)
    grid = elevation(bounds, 961, 613, cache, offline=offline)
    heights = np.array(grid['dem'], dtype=np.float32).reshape(grid['gh'], grid['gw'])
    # Use an unsigned metre grid, independent of the platform byte order.
    elevations = np.rint(np.clip(heights, 0, 65535)).astype('<u2')
    meta = dict(bounds=bounds, gw=grid['gw'], gh=grid['gh'], world_width=48000,
                world_height=48000*.53/.83, world_y_scale=min(.17, 260/max(1, float(heights.max()))),
                world_x=0, world_z=0, grid='市域高程.bin', texture='市域底色.png')
    files = {'市域地形.json': meta, '市域高程.bin': elevations.tobytes(),
             '市域底色.png': _shaded_relief(heights), '市域轮廓.json': outline, '区县轮廓.json': areas}
    return files, dict(zoom=grid['zoom'], attribution=CREDIT, tiles=grid['sources'])


def atlas(city, cache, *, offline=False, adcode=None, name_en=None):
    """Return data only. The caller stages the complete project before publishing it."""
    cache = Path(cache)
    sources = []
    def get(filename, decoder):
        obj, record = cached(cache/'datav'/filename, BASE + filename, decoder, offline, 6*1024*1024)
        sources.append(record)
        return obj
    def collection(code):
        return get(code + '_full.json', lambda raw: _features(raw, code))

    index = get('all.json', _index)
    row = resolve(city, index, adcode)
    code, parent = str(row['adcode']), str(row['parent'])
    province = code[:2] + '0000'
    country = collection('100000')
    if not any(str(f['properties']['adcode']) == province for f in country['features']):
        raise ValueError('全国地图缺少本期省份 ' + province)
    area = country if parent == '100000' else collection(parent)
    match = next((f for f in area['features'] if str(f['properties']['adcode']) == code), None)
    if not match or match['properties']['name'] != row['name']:
        raise ValueError('地名索引与行政边界不匹配，请核对区划资料 ' + code)
    region = dict(type='FeatureCollection', features=[match])
    districts = collection(code) if match['properties'].get('childrenNum') else region
    current = dict(id=code, name=_short(row['name']), nameEn=name_en or '', coords=[row['lng'], row['lat']])
    mapping = dict(current=current, provinceId=province, footprints='足迹.json', country='全国.json',
                   districts='区县.json', regions='市界.geojson', places=[], attribution=BORDERS)
    files, terrain = _relief(match, districts, cache, offline)
    sources_doc = dict(city=row['name'], adcode=code, attribution=BORDERS, source=SOURCE,
                       boundaries=sources, elevation=terrain,
                       note='GeoAtlas 为学习交流用历史区划示意。发布前请核对最新区划、地图授权及适用范围。'
                            '行政中心仅作街区搜索起点，与 WGS84 可能相差数百米。街道和地标请按同一来源定位。')
    files.update({'全国.json': country, '市界.geojson': region, '区县.json': districts,
                  '地图来源.json': sources_doc})
    realtime = dict(terrain='市域地形.json', outline='市域轮廓.json', districts='区县轮廓.json',
                    credit=BORDERS + ' · Mapzen / USGS SRTM')
    return dict(map=mapping, files=files, realtime=realtime, center=current['coords'].copy())
