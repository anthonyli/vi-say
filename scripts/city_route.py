# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
"""Resolve and validate an episode's geographic model and narrated stops."""
import heapq
import json
import math
from pathlib import Path

# 路网里不可通行的类别，以及各类道路的行驶偏好（越小越容易被选中）。
_BLOCKED = {'rail', 'path', 'track', 'minor_construction'}
_PREFERENCE = {'motorway': 1.0, 'trunk': 1.0, 'primary': .8, 'secondary': .8, 'tertiary': .9}
_SNAP_LIMIT = 60.0


def _road_graph(roads, points):
    """Connect each reachable stop to its nearest point on a drivable road."""
    step = 3.0
    node = lambda p: (round(p[0] / step), round(p[1] / step))
    segments, where = [], {}
    for road in roads:
        if road.get('cls') in _BLOCKED:
            continue
        weight = _PREFERENCE.get(road.get('cls'), 1.1)
        for a, b in zip(road['path'], road['path'][1:]):
            ka, kb = node(a), node(b)
            if ka == kb:
                continue
            where[ka], where[kb] = a, b
            segments.append((a, b, ka, kb, math.dist(a, b) * weight))

    # Split only the chosen edge at each projected stop. Rounding these new
    # points into the junction grid would connect unrelated roads at crossings.
    splits, snapped = {}, []
    for point in points:
        nearest, distance = None, math.inf
        for index, (a, b, ka, kb, _) in enumerate(segments):
            t, projection = _project_to_segment(point, a, b)
            gap = math.dist(point, projection)
            if gap <= _SNAP_LIMIT and gap < distance:
                nearest, distance = (index, t, projection, ka, kb), gap
        if nearest is None:
            snapped.append(None)
            continue
        index, t, projection, ka, kb = nearest
        if 0 < t < 1:
            key = (index, t, 'stop')
            where[key] = projection
            splits.setdefault(index, {})[t] = key
        else:
            key = ka if t == 0 else kb
        snapped.append(key)

    edges = {}
    for index, (_, _, ka, kb, length) in enumerate(segments):
        chain = [(0, ka), *sorted(splits.get(index, {}).items()), (1, kb)]
        for (lo, left), (hi, right) in zip(chain, chain[1:]):
            cost = (hi - lo) * length
            edges.setdefault(left, []).append((right, cost))
            edges.setdefault(right, []).append((left, cost))
    return edges, where, snapped


def route_legs(roads, points):
    """沿真实道路连接相邻站点，返回每站到达路径 [[x,z],…]；与上一站不连通时为 None。"""
    edges, where, snapped = _road_graph(roads, points)
    legs = [None]
    for start, goal, s, t in zip(points, points[1:], snapped, snapped[1:]):
        if s is None or t is None:
            legs.append(None)
            continue
        best, back, queue = {s: 0.0}, {}, [(0.0, s)]
        while queue:
            cost, here = heapq.heappop(queue)
            if here == t:
                break
            if cost > best.get(here, math.inf):
                continue
            for there, length in edges.get(here, ()):
                if cost + length < best.get(there, math.inf):
                    best[there], back[there] = cost + length, here
                    heapq.heappush(queue, (cost + length, there))
        if t not in best:
            legs.append(None)
            continue
        chain = [t]
        while chain[-1] != s:
            chain.append(back[chain[-1]])
        path = [list(start)] + [list(where[k]) for k in reversed(chain)] + [list(goal)]
        rounded = [[round(x, 1), round(z, 1)] for x, z in path]
        distinct = [p for i, p in enumerate(rounded) if i == 0 or p != rounded[i-1]]
        legs.append(distinct if len(distinct) > 1 else [rounded[0], rounded[-1]])
    return legs


def _project_to_segment(p, a, b):
    dx, dz = b[0] - a[0], b[1] - a[1]
    span = dx * dx + dz * dz
    t = 0.0 if span == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dz) / span))
    return t, (a[0] + dx * t, a[1] + dz * t)


def _segment_distance(p, a, b):
    return math.dist(p, _project_to_segment(p, a, b)[1])


def leg_steps(path, roads, meters, near=6.0, keep=5, gap=25.0, unnamed='沿途公路'):
    """一段路线沿途经过的道路名与里程：{meters, steps:[{name, meters, at}]}，at 为该段中点占全程的比例。"""
    if len(path) < 2:
        return None
    named = [(r['name'], a, b) for r in roads if r.get('name') for a, b in zip(r['path'], r['path'][1:])]
    samples, run = [], 0.0
    for a, b in zip(path, path[1:]):
        seg = math.dist(a, b)
        count = max(1, int(seg // 4))
        for k in range(count):
            t = (k + .5) / count
            p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            best = min(((_segment_distance(p, s, e), n) for n, s, e in named), default=(math.inf, None))
            samples.append((seg / count, best[1] if best[0] <= near else None))
        run += seg
    total = run or 1.0
    def merge(items):
        out = []
        for name, length in items:
            if out and out[-1][0] == name:
                out[-1][1] += length
            else:
                out.append([name, length])
        return out

    runs = merge([(name, length) for length, name in samples])
    # 短的无名间隙（路口、桥头）并入相邻道路；长的无名路段如实标为公路，不借用别的路名。
    shortened = []
    for name, length in runs:
        if name is None and length < gap and shortened:
            shortened[-1][1] += length
        else:
            shortened.append([name, length])
    if len(shortened) > 1 and shortened[0][0] is None and shortened[0][1] < gap:
        shortened[1][1] += shortened.pop(0)[1]
    runs = merge([(name or unnamed, length) for name, length in shortened])
    while len(runs) > keep:
        k = min(range(len(runs)), key=lambda i: runs[i][1])
        side = [i for i in (k - 1, k + 1) if 0 <= i < len(runs)]
        into = max(side, key=lambda i: runs[i][1])
        runs[into][1] += runs[k][1]
        del runs[k]
        runs = merge(runs)
    steps, start = [], 0.0
    for name, length in runs:
        steps.append(dict(name=name, meters=int(round(length * meters / 10.0)) * 10, at=round((start + length / 2) / total, 3)))
        start += length
    return dict(meters=int(round(total * meters / 10.0)) * 10, steps=steps)


def load_route(base, filename, shots, cue_starts, fps, *, spec=None):
    path = (base / filename).resolve()
    read = lambda p: json.loads(p.read_text(encoding='utf-8-sig'))
    roam = spec is not None
    if spec is None:
        spec=read(path)
    route_dir = path.parent
    terrain = read(path.parent / spec['terrain'])
    annotations = {} if roam and not spec.get('annotations') else read(path.parent / spec['annotations'])
    texture = None if roam and spec.get('city_glb') else (path.parent / spec['texture']).resolve(strict=True)
    camera = spec.get('routeCamera', 'roam' if roam else 'stable')
    if camera not in ('stable', 'cinematic', 'roam'):
        raise ValueError('routeCamera 须为 roam、stable 或 cinematic')
    stops = []
    if not str(spec.get('attribution', '')).strip():
        raise ValueError('三维模型需要底图、建筑和高程来源 attribution')
    if not all(math.isfinite(terrain[k]) for k in ('w','h','x','y','size','zoom')) or min(terrain[k] for k in ('w','h','size')) <= 0:
        raise ValueError('三维模型范围或比例无效')
    if not isinstance(terrain['zoom'], int) or not 0 <= terrain['zoom'] <= 24:
        raise ValueError('三维模型 zoom 无效')
    if any(type(terrain[k]) is not int or terrain[k]<2 for k in ('gw','gh')) or len(terrain['dem']) != terrain['gw'] * terrain['gh'] or not all(map(math.isfinite,terrain['dem'])):
        raise ValueError('高程网格的尺寸和采样数量不匹配')
    for key in ('buildings','trees'):
        terrain.setdefault(key, [])
    for key in ('landmarks','roads'):
        annotations.setdefault(key, [])
    network = None
    if spec.get('network'):
        raw = read(path.parent / spec['network'])
        network = dict(roads=raw.get('roads', []), residential=raw.get('residential', []),
                       water=raw.get('water', []))
        for road in network['roads']:
            if len(road.get('path', [])) < 2:
                raise ValueError('路网道路需要至少两个点 path')
    speed = spec.get('routeSpeed', 1)
    if type(speed) not in (float, int) or not math.isfinite(speed) or speed <= 0:
        raise ValueError('routeSpeed 须为正数')
    for row in spec['stops']:
        start = cue_starts[row['cue']] if 'cue' in row else row['start']
        if not stops and start != shots[1]['start'] or start not in {s['start'] for s in shots[1:]} or stops and start <= stops[-1]['start']:
            raise ValueError('三维路线从首个实景开始，各站须依序锚定镜头起点')
        if not row['label'].strip() or not (-180<=row['lon']<=180 and -85<row['lat']<85):
            raise ValueError('站点名称或经纬度无效')
        tiles = 2**terrain['zoom']
        x = ((row['lon']+180)/360*tiles-terrain['x'])*terrain['size']
        z = ((1-math.asinh(math.tan(math.radians(row['lat'])))/math.pi)*tiles/2-terrain['y'])*terrain['size']
        if not (0<=x<=terrain['w'] and 0<=z<=terrain['h']):
            raise ValueError(f"站点超出本市地形范围：{row['label']}")
        distance = 1200 if roam and spec.get('metric') else 100
        stop = dict(row, start=start, range=row.get('range',distance), flightSeconds=row.get('flightSeconds',4.2 if not stops else 1.3))
        if not all(math.isfinite(stop[k]) and stop[k]>0 for k in ('range','flightSeconds')):
            raise ValueError('站点观察距离和飞行时长必须为正数')
        if type(stop.get('mapOnly', False)) is not bool:
            raise ValueError('mapOnly 须为布尔值')
        if any(type(stop.get(k, False)) is not bool for k in ('streetScene','streetFlight')):
            raise ValueError('streetScene、streetFlight 须为布尔值')
        stops.append(stop)
    if not stops:
        raise ValueError('三维模型需要至少一个叙事站点')
    for i,stop in enumerate(stops):
        stop['end'] = stops[i+1]['start'] if i+1<len(stops) else shots[-1]['end']
        if stop.get('mapOnly') and any(shot['kind'] != 'map' for shot in shots
                                       if stop['start'] <= shot['start'] < stop['end']):
            raise ValueError(f"纯地图站请使用 local 地图镜头，并移除该站的图片与视频：{stop['label']}")
    tiles = 2**terrain['zoom']
    points = [[((row['lon']+180)/360*tiles-terrain['x'])*terrain['size'],
               ((1-math.asinh(math.tan(math.radians(row['lat'])))/math.pi)*tiles/2-terrain['y'])*terrain['size']]
              for row in stops]
    legs = route_legs(network['roads'], points) if network else [None] * len(stops)
    if spec.get('road_legs'):
        for key, path_points in read(path.parent / spec['road_legs']).items():
            i = int(key)
            if not 0 < i < len(stops) or len(path_points) < 2 or any(
                len(pt) != 2 or not all(map(math.isfinite, pt)) for pt in path_points
            ) or math.dist(path_points[0], points[i-1]) > 1 or math.dist(path_points[-1], points[i]) > 1:
                raise ValueError(f'公路走向与站点不符：{key}')
            legs[i] = path_points
    mean_lat = sum(row['lat'] for row in stops) / len(stops)
    meters = 40075016.686 * math.cos(math.radians(mean_lat)) / (tiles * terrain['size'])
    for i, stop in enumerate(stops):
        if stop.get('streetFlight') and (not i or not legs[i] or len(legs[i]) < 2):
            raise ValueError(f"市区三维步行需要连接两站的路网或 road_legs：{stop['label']}")
        stop['walk'] = None if i == 0 else leg_steps(legs[i] or [points[i - 1], points[i]], annotations['roads'], meters)
        first = next(s for s in shots if s['start'] == stop['start'])
        hold = 0 if roam or stop.get('mapOnly') else .35
        available = first['end'] - first['start'] - hold
        if i:
            seconds = stop['flightSeconds']
            if 'flightSeconds' not in spec['stops'][i] and legs[i]:
                km = stop['walk']['meters'] / 1000
                seconds = min(11, 3 + math.sqrt(km))
            stop['flightSeconds'] = seconds / speed
        if 'flightSeconds' not in spec['stops'][i]:
            stop['flightSeconds'] = min(stop['flightSeconds'], available)
        if stop['flightSeconds'] > available + 1e-8 or stop['flightSeconds'] * fps < 2:
            raise ValueError(f"请缩短到站飞行或延长首镜以显示图片：{stop['label']}")
        if roam and i and stop['flightSeconds'] < 1.2:
            raise ValueError('跟拍时间太短，无法看清路线 '+stop['label'])
        stop['mapPoint'] = points[i]
        street_model = any(s.get('presentation') == 'street-model' and stop['start'] <= s['start'] < stop['end']
                           for s in shots)
        if camera == 'stable' and not street_model and not any(stop.get(key) for key in
                ('approved_view', 'streetFlight', 'streetScene', 'panorama', 'panoramaDuringFlight')):
            route_path = legs[i] or [points[max(0,i-1)], points[i]]
            distances = [0.]
            for a,b in zip(route_path,route_path[1:]):
                distances.append(distances[-1] + math.dist(a,b))
            stop['stableRoute'] = dict(path=route_path, distances=distances, alongRoad=bool(legs[i]),
                                       width=terrain['w'], height=terrain['h'])
        stop['overviewSeconds'] = 0 if i or 'stableRoute' in stop else stop['flightSeconds'] * .53
    model = dict(terrain=terrain, annotations=annotations, stops=stops, network=network, legs=legs, fps=fps,
                attribution=spec['attribution'], municipalOverview=bool(spec.get('municipal_overview')))
    if spec.get('streetMap'):
        street = spec['streetMap']
        model['streetMap'] = dict(street, image=str((route_dir / street['image']).resolve(strict=True)))
    return model, texture
