# SPDX-License-Identifier: Apache-2.0
"""Set up the current city-series format, without inventing facts or a narrator's memory."""

import os
from pathlib import Path

from city_editorial import INVITATION, TOPICS
from city_release import write_json


def create(
    city,
    directory,
    *,
    memory=False,
    series=None,
    city_glb=None,
    origin=None,
    dry=False,
    streets=None,
    attribution=None,
    elevation=None,
):
    if not city.strip():
        raise ValueError('请输入本期城市名')
    if streets and city_glb:
        raise ValueError('已配准 GLB 与街区 GeoJSON 请选择一项')
    if elevation and not streets:
        raise ValueError('--dem 配合 --streets 接入实测高程')
    directory.mkdir(parents=True, exist_ok=True)
    coverage = {topic: dict(cue='', detail='', source='') for topic in (*TOPICS, '绘画与工艺', '本地名片')}
    for topic in ('学校', '展馆与展品', '本地企业与产品', '人物与文艺', '本地名片'):
        coverage[topic]['name'] = ''
    coverage['城名沿革']['steps'] = [dict(cue='', text='', mention='')]

    # Real world positions, story, credits and content licences must come from the new project.
    def model(name):
        return dict(
            label='',
            model='models/' + name + '.glb',
            credit='',
            rights='unverified',
            evidence='',
            poses=[],
            moves=[],
            views=[],
        )

    plan = dict(
        title=city,
        scope='full',
        map_mode='3d',
        fps=24,
        map='地图.json',
        route3d='路线模型.json',
        audio='终混.wav',
        captions='对齐字幕.json',
        terms=[],
        coverage=coverage,
        required_mentions=[],
        forbidden_mentions=[],
        opening_mentions=[],
        story_links=[],
        match_cut=[model('shape-' + str(i)) for i in (1, 2, 3)],
        shots=[
            dict(start=0, map='intro'),
            dict(cue='region', map='region'),
            dict(cue='arrival', map='local'),
            dict(cue='detail', **model('landmark')),
            dict(cue='travel', map='local', night=True),
        ],
        ending=dict(cue='closing', credits=[''], credit_cues=['detail']),
        blender='auto',
    )
    if dry:
        plan['voice_only'] = '纯旁白.wav'
    if memory:
        plan['shots'][:1] = [dict(start=0, role='memory', **model('memory')), dict(cue='intro', map='intro')]
        plan['memory'] = dict(source='', mention='', return_cue='')
    route = dict(
        routeCamera='roam',
        corridor='沿途街区',
        attribution=attribution or '',
        terrain='地形.json',
        texture='地色.png',
        network='路网.json',
        annotations='标注.json',
        stops=[dict(cue=cue, label='', lon=None, lat=None) for cue in ('arrival', 'travel')],
    )
    if city_glb:
        route.pop('texture')
        route.update(
            city_glb=os.path.relpath(city_glb.resolve(strict=True), directory), model_origin=origin or [0, 0]
        )
    elif origin:
        raise ValueError('指定坐标原点时需要提供 --city-glb')
    mapping = dict(
        current=dict(id='', name=city, nameEn='', coords=[]),
        country='全国.json',
        districts='区县.json',
        footprints='足迹.json',
        provinceId='',
        places=[],
    )
    files = {'本期.json': plan, '路线模型.json': route, '地图.json': mapping}
    if streets:
        from city_geodata import build

        layers, source, stops = build(streets, attribution, elevation)
        files.update(layers)
        route.update(source)
        if stops:
            for i, stop in enumerate(stops):
                if i < 2:
                    route['stops'][i].update(stop)
                    continue
                anchor = f'travel_{i}'
                route['stops'].append(dict(stop, cue=anchor))
                plan['shots'].append(dict(cue=anchor, map='local'))
            plan['terms'] = [s['label'] for s in stops]
    series = series or Path(__file__).resolve().parents[1] / 'private/city-series'
    for key, source in [('footprints', series / '足迹.json'), ('country', series / '共用地形/全国.json')]:
        if source.is_file() and not (directory / mapping[key]).exists():
            mapping[key] = os.path.relpath(source, directory)
    if mapping['footprints'] == '足迹.json' and not (directory / '足迹.json').exists():
        files['足迹.json'] = []
    cues = [
        'intro',
        'invitation',
        'region',
        'arrival',
        'detail',
        'travel',
        *(s['cue'] for s in route['stops'][2:]),
        'closing',
    ]
    if memory:
        cues.insert(0, 'memory')
    files['分句口播.json'] = dict(
        captions=[dict(id=cue, text=INVITATION if cue == 'invitation' else '', en='') for cue in cues]
    )
    for name in files:
        if os.path.lexists(directory / name):
            raise FileExistsError(directory / name)
    (directory / 'models').mkdir(exist_ok=True)
    for name, data in files.items():
        if isinstance(data, bytes):
            (directory / name).write_bytes(data)
        else:
            write_json(directory / name, data)
    return directory / '本期.json'
