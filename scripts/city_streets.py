# SPDX-License-Identifier: Apache-2.0
"""Collect a local OSM + elevation extract for city-plan, independent of any previous episode."""

from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
from urllib.parse import urlencode

from city_atlas_dem import cached, elevation, latitude, northing


OVERPASS = 'https://overpass-api.de/api/interpreter'
CREDIT = '© OpenStreetMap contributors · ODbL · https://www.openstreetmap.org/copyright'
MANUAL = '也可用 city-plan --streets 街区.geojson --dem 街区高程.json 导入同坐标系的本地材料'


def _bounds(center, radius):
    def real(v):
        return type(v) in (int, float) and math.isfinite(v)
    if (not isinstance(center, (list, tuple)) or len(center) != 2 or not all(map(real, center))
            or not -180 <= center[0] <= 180 or not -85 < center[1] < 85):
        raise ValueError('街区中心应为 WGS84 [经度, 纬度]')
    if not real(radius) or not 200 <= radius <= 3500:
        raise ValueError('请用 200 至 3500 米的街区半径，分片处理更大的地域')
    lon, lat = center
    y = northing(lat)
    d = radius / (6378137 * math.cos(math.radians(lat)))
    bounds = [lon - math.degrees(d), latitude(y - d), lon + math.degrees(d), latitude(y + d)]
    if not (-180 < bounds[0] < bounds[2] < 180 and -85 < bounds[1] < bounds[3] < 85):
        raise ValueError('街区超出可采集范围，请调整中心和半径')
    return [round(x, 7) for x in bounds]


def _query(bounds):
    west, south, east, north = bounds
    bbox = f'{south},{west},{north},{east}'
    # Do not request entire rivers or very large relations. Use a separate set of
    # centres for labelled POIs so a historic precinct does not turn into a building.
    return f"""[out:json][timeout:23][bbox:{bbox}];(
way[highway];way[building];way[natural~"^(water|wood|grassland)$"];way[waterway=riverbank];
way[leisure~"^(park|garden)$"];rel[type=multipolygon][natural=water];
rel[type=multipolygon][building];rel[type=multipolygon][leisure=park];
node[natural=tree];node[highway=street_lamp];
);out geom({bbox});(
nwr[name][tourism~"^(attraction|museum|gallery|viewpoint)$"];nwr[name][historic];
nwr[name][amenity~"^(place_of_worship|university|theatre|marketplace)$"];nwr[name][leisure=park];
);out center;"""


def _decode(raw):
    payload = json.loads(raw)
    if not isinstance(payload, dict) or not isinstance(payload.get('elements'), list):
        raise ValueError('街区响应格式有误')
    if payload.get('remark'):
        raise ValueError('街区查询不完整，请缩小范围或稍后重试')
    for row in payload['elements']:
        if (not isinstance(row, dict) or row.get('type') not in ('node', 'way', 'relation')
                or type(row.get('id')) is not int or not isinstance(row.get('tags', {}), dict)):
            raise ValueError('街区数据条目有误')
    return payload


def _streets(bounds, cache, offline):
    url = OVERPASS + '?' + urlencode({'data': _query(bounds)})
    key = hashlib.sha256(url.encode()).hexdigest()
    name = Path(cache) / 'overpass' / (key + '.json')

    def valid(raw):
        payload = _decode(raw)
        # Reject a partial result before the cache is sealed. A later successful
        # fetch must be able to replace a response with no usable street.
        try:
            layers = _extract(payload['elements'], bounds)
            return (*layers, payload.get('osm3s', {}).get('timestamp_osm_base'))
        except (AttributeError, KeyError, TypeError) as exc:
            raise ValueError('街区几何或标注格式错误') from exc

    try:
        return cached(name, url, valid, offline, 48 * 1024 * 1024, timeout=32)
    except ValueError as exc:
        # Do not print a full encoded Overpass query in a command-line error.
        reason = str(exc).replace(url, 'Overpass')
        raise ValueError(f'街区采集失败，{reason}。{MANUAL}') from exc


def _point(obj):
    if not isinstance(obj, dict):
        return None
    x, y = obj.get('lon'), obj.get('lat')
    if type(x) in (int, float) and type(y) in (int, float) and -180 <= x <= 180 and -85 < y < 85:
        return [x, y]
    return None


def _inside(p, box):
    return p is not None and box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]


def _roads(points, box):
    """Clip each segment; a null node in cropped Overpass geometry breaks the street."""
    path = []
    for a, b in zip(points, points[1:]):
        if a and b and a != b:
            first, last = 0, 1
            for i in range(2):
                d = b[i] - a[i]
                if d:
                    lo, hi = sorted([(box[i] - a[i]) / d, (box[i+2] - a[i]) / d])
                    first, last = max(first, lo), min(last, hi)
                elif not box[i] <= a[i] <= box[i+2]:
                    last = 0
            if first < last:
                def at(t):
                    return [round(x + t*(y-x), 7) for x, y in zip(a, b)]
                p, q = at(first), at(last)
                if p != q:
                    if not path or path[-1] != p:
                        if path:
                            yield path
                        path = [p]
                    path.append(q)
                    continue
        if path:
            yield path
            path = []
    if path:
        yield path


def _rings(parts):
    """Join ways in either direction. Do not invent an edge across a missing member."""
    if any(len(row) < 2 or None in row for row in parts):
        return []
    rings = []
    while parts:
        ring = parts.pop()
        while ring[0] != ring[-1]:
            for i, chain in enumerate(parts):
                if chain[0] == ring[-1] or chain[-1] == ring[-1]:
                    parts.pop(i)
                    ring.extend((chain if chain[0] == ring[-1] else chain[::-1])[1:])
                    break
            else:
                return []
        if len(ring) < 4:
            return []
        rings.append(ring)
    return rings


def _polygon(row):
    """Single perimeter multipolygons preserve their courtyards. Skip ambiguous holes."""
    if row['type'] == 'way':
        return _rings([[_point(p) for p in row.get('geometry', [])]])
    members = [m for m in row.get('members', []) if m.get('type') == 'way']
    groups = defaultdict(list)
    for part in members:
        groups[part.get('role') or 'outer'].append([_point(p) for p in part.get('geometry', [])])
    holes = bool(groups['inner'])
    outer, inner = _rings(groups['outer']), _rings(groups['inner'])
    if len(outer) == 1 and (inner or not holes):
        return outer + inner
    return []


def _label(tags):
    return (tags.get('name:zh-Hans') or tags.get('name:zh') or tags.get('name') or '').strip()


def _extract(elements, box):
    """Extract complete buildings, roads, water, parks and candidate stops from WGS84."""
    features, candidates, crossings = [], [], defaultdict(dict)
    counts = dict(buildings=0, roads=0, water=0, green=0, trees=0, lamps=0, omitted_polygons=0)

    def emit(row, key, kind, coords, tags):
        counts[key] += 1
        features.append(dict(type='Feature', properties=dict(tags, osm_id=f"{row['type']}/{row['id']}"),
                             geometry=dict(type=kind, coordinates=coords)))

    # Relations are processed first. Avoid a second overlapping roof when an
    # exterior building way has also been tagged as a building in its own right.
    outlines = set()
    for row in sorted(elements, key=lambda x: x['type'] != 'relation'):
        t = row.get('tags', {})
        name = _label(t)
        if row['type'] == 'node' or 'center' in row:
            p = _point(row.get('center', row))
            if not _inside(p, box):
                continue
            if t.get('natural') == 'tree':
                emit(row, 'trees', 'Point', p, {'natural': 'tree'})
            elif t.get('highway') == 'street_lamp':
                emit(row, 'lamps', 'Point', p, {'highway': 'street_lamp'})
            elif name:
                label = next((t[k] for k in ('tourism', 'historic', 'amenity', 'leisure') if k in t), None)
                if label:
                    candidates.append((name, label, p, row['type'], row['id']))
            continue
        props = {'name': name} if name else {}
        highway = t.get('highway')
        if highway:
            if (highway in ('construction', 'proposed', 'abandoned', 'rail', 'platform')
                    or t.get('area') == 'yes' or t.get('tunnel') not in (None, 'no')):
                continue
            props['highway'] = highway
            if t.get('bridge') not in (None, 'no'):
                props['bridge'] = 'yes'
            points = [_point(pt) for pt in row.get('geometry', [])]
            for road in _roads(points, box):
                emit(row, 'roads', 'LineString', road, props)
            if name and highway not in ('service', 'track', 'steps', 'path', 'footway', 'cycleway'):
                for node, pt in zip(row.get('nodes', []), points):
                    if _inside(pt, box):
                        crossings[node][name] = pt
            continue
        if t.get('building') not in (None, 'no'):
            if row['type'] == 'way' and row['id'] in outlines:
                continue
            key = 'buildings'
            props.update({k: t[k] for k in ('building', 'height', 'building:levels') if k in t})
        elif t.get('natural') == 'water' or t.get('waterway') == 'riverbank':
            key = 'water'
            props['natural'] = 'water'
        elif t.get('leisure') in ('park', 'garden') or t.get('natural') in ('wood', 'grassland'):
            key = 'green'
            props.update({k: t[k] for k in ('natural', 'leisure') if k in t})
        else:
            continue
        rings = _polygon(row)
        if not rings or not all(_inside(p, box) for ring in rings for p in ring):
            counts['omitted_polygons'] += 1
            continue
        emit(row, key, 'Polygon', rings, props)
        if key == 'buildings':
            outlines.update(m['ref'] for m in row.get('members', []) if m.get('role') == 'outer')
            if name:
                # The bounding centre is only a search hint, not a surveyed entrance.
                p = [round((min(axis) + max(axis)) / 2, 7) for axis in zip(*rings[0])]
                candidates.append((name, 'building', p, row['type'], row['id']))

    for node, roads in crossings.items():
        if len(roads) > 1:
            candidates.append((' × '.join(sorted(roads)), 'junction', next(iter(roads.values())), 'node', node))
    if not counts['buildings'] or not counts['roads']:
        raise ValueError('范围内缺少完整的建筑轮廓或可用道路。请将中心移到老城街区或调整半径')
    x, y = (box[0]+box[2])/2, (box[1]+box[3])/2

    def rank(row):
        u, v = row[2]
        priority = {'junction': 2, 'building': 1}.get(row[1], 0)
        return (priority, ((u-x)/(box[2]-box[0]))**2 + ((v-y)/(box[3]-box[1]))**2, row[0])

    places = {}
    for name, cls, coords, kind, identifier in sorted(candidates, key=rank):
        places.setdefault(name, {'name': name, 'coords': coords, 'class': cls,
                                 'source': f'https://www.openstreetmap.org/{kind}/{identifier}'})
    return features, counts, list(places.values())


def prepare_streets(center, output_dir, *, cache, offline=False, radius_m=1600):
    """Produce a city-plan extract plus *candidate* locations. No automatic route or invented features."""
    box = _bounds(center, radius_m)
    (features, counts, places, timestamp), source = _streets(box, cache, offline)
    steps = max(33, math.ceil(radius_m / 12.5) + 1)
    try:
        grid = elevation(box, steps, steps, cache, offline=offline)
    except ValueError as exc:
        raise ValueError(f'街区高程采集失败，{exc}。{MANUAL}') from exc
    attribution = CREDIT + ' · ' + grid['attribution']
    data = dict(type='FeatureCollection', attribution=attribution, features=features)
    report = dict(
        center=list(center), bounds=box, radius_m=radius_m, crs='WGS84',
        attribution=attribution, osm=source, elevation=grid['sources'],
        counts=counts, places=places, timestamp=timestamp,
        notes=['建筑和地标中心仅作取景线索，请核实地标和入口。道路交叉点来自同一 OSM 节点。',
               '街区和站点使用 WGS84，行政地图的参考中心仅用于选区，不能直接套用为建筑坐标。',
               '跨越画框或轮廓不完整的多边形已跳过。道路在边界裁切。建筑高度缺失时由建模器估算。'],
    )
    output = Path(output_dir)
    paths = dict(streets=output/'街区.geojson', dem=output/'街区高程.json', report=output/'街区来源.json')
    content = {}
    for path, doc in zip(paths.values(), (data, grid, report)):
        raw = (json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(',', ':')) + '\n').encode()
        if path.exists() or path.is_symlink():
            if path.is_symlink() or not path.is_file() or path.read_bytes() != raw:
                raise FileExistsError(f'已有不同的街区数据，请指定新目录 {path}')
        else:
            content[path] = raw
    output.mkdir(parents=True, exist_ok=True)
    written = []
    try:
        for path, raw in content.items():
            with path.open('xb') as target:
                written.append(path)
                target.write(raw)
    except OSError:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return dict(paths, attribution=attribution, bounds=box, counts=counts, places=places)
