# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
"""Resolve and validate an episode's geographic model and narrated stops."""
import json
import math
from pathlib import Path


def load_route(base, filename, shots, cue_starts, fps):
    path = (base / filename).resolve()
    read = lambda p: json.loads(p.read_text(encoding='utf-8-sig'))
    spec = read(path)
    terrain = read(path.parent / spec['terrain'])
    annotations = read(path.parent / spec['annotations'])
    texture = (path.parent / spec['texture']).resolve(strict=True)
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
        stop = dict(row, start=start, range=row.get('range',100), flightSeconds=row.get('flightSeconds',4.2 if not stops else 1.3))
        if not all(math.isfinite(stop[k]) and stop[k]>0 for k in ('range','flightSeconds')):
            raise ValueError('站点观察距离和飞行时长必须为正数')
        if type(stop.get('mapOnly', False)) is not bool:
            raise ValueError('mapOnly 须为布尔值')
        stop['overviewSeconds'] = stop['flightSeconds']*.53 if not stops else 0
        stops.append(stop)
    if not stops:
        raise ValueError('三维模型需要至少一个叙事站点')
    for i,stop in enumerate(stops):
        stop['end'] = stops[i+1]['start'] if i+1<len(stops) else shots[-1]['end']
        first = next(s for s in shots if s['start']==stop['start'])
        if stop.get('mapOnly') and any(shot['kind'] != 'map' for shot in shots
                                       if stop['start'] <= shot['start'] < stop['end']):
            raise ValueError(f"纯地图站请使用 local 地图镜头，并移除该站的图片与视频：{stop['label']}")
        hold = 0 if stop.get('mapOnly') else .35
        if first['end']-first['start'] < stop['flightSeconds']+hold or stop['flightSeconds']*fps<2:
            raise ValueError(f"请缩短到站飞行或延长首镜以显示图片：{stop['label']}")
    return dict(terrain=terrain, annotations=annotations, stops=stops,
                attribution=spec['attribution']), texture
