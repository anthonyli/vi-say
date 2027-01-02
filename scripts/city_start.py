# SPDX-License-Identifier: Apache-2.0
"""Prepare an editable city from public geography in the caller's workspace."""
from contextlib import contextmanager
import math
import os
from pathlib import Path
import tempfile

from city_plan import create
from city_production import has_area, map_config, read_json
from city_release import write_json
from city_route import route_legs

SERIES = Path('城市系列')


def label(row):
    city = {k: row[k] for k in ('id','name','nameEn','coords','offset') if k in row}
    xy = city.get('coords')
    if (type(city.get('id')) not in (str,int) or not str(city['id']).strip()
            or not isinstance(city.get('name'), str) or not city['name'].strip()
            or not isinstance(xy, list) or len(xy)!=2
            or not all(type(n) in (float,int) and math.isfinite(n) for n in xy)
            or not (-180 <= xy[0] <= 180 and -85 < xy[1] < 85)):
        raise ValueError('登记需要有效的城市名称、编码和经纬度')
    return city


def boundary(area):
    props = area['properties']
    if not has_area(area) or 'adcode' not in props:
        raise ValueError('市界需要区划编号和非空的多边形')
    return dict(type='Feature', geometry=area['geometry'],
                properties={k:props[k] for k in ('adcode','name','source','center') if k in props})


@contextmanager
def new_directory(target):
    """Discard incomplete output, but keep the verified download cache for retries."""
    target = Path(target).absolute()
    if os.path.lexists(target):
        raise FileExistsError(f'请另选新建目录，已有项目保持原样 {target}')
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix='.city-') as name:
        folder = Path(name)
        yield folder
        if os.path.lexists(target):
            raise FileExistsError(target)
        folder.rename(target)


def history(series):
    """Use either the portable ledger or an explicitly selected legacy series."""
    ledger = series / '已讲城市.json'
    if ledger.is_file():
        entries = read_json(ledger)
        return [e['city'] for e in entries], [e['boundary'] for e in entries]
    old = series / '足迹.json'
    if not old.is_file():
        return [], []
    sidecar = old.with_suffix('.geojson')
    return read_json(old), read_json(sidecar)['features'] if sidecar.is_file() else []


def snapshot(series, folder):
    cities, features = history(series)
    # A working copy only needs geography. Keep unrelated notes, local links and
    # evidence in the author's original ledger.
    write_json(folder / '足迹.json', [label(row) for row in cities])
    if features:
        write_json(folder / '足迹.geojson', dict(type='FeatureCollection', features=list(map(boundary,features))))


def register(folder, series):
    """Append once, after acceptance. Keep a city's name and polygon in one write."""
    city = label(read_json(folder / '地图.json')['current'])
    code = str(city['id'])
    area = read_json(folder / '市界.geojson')
    if area['type'] == 'FeatureCollection':
        area, = [f for f in area['features'] if str(f['properties']['adcode']) == code]
    area = boundary(area)
    if str(area['properties']['adcode']) != code:
        raise ValueError('市界与本期城市编号不一致')
    series.mkdir(parents=True, exist_ok=True)
    target = series / '已讲城市.json'
    if (series / '足迹.json').exists():
        raise ValueError('所选目录使用旧版双文件足迹，请按原目录约定登记或另选自己的新系列')
    with tempfile.TemporaryDirectory(dir=series) as tmp:
        lock = series / '.register.lock'
        with lock.open('x'):
            try:
                records = read_json(target) if target.is_file() else []
                if not any(str(r['city']['id']) == code for r in records):
                    records.append(dict(city=city, boundary=area))
                    out = Path(tmp) / target.name
                    write_json(out, records)
                    os.replace(out, target)
            finally:
                lock.unlink()
    return target


def geographic(terrain, xz):
    tiles = 2 ** terrain['zoom']
    x, y = (terrain[k] + n / terrain['size'] for k, n in zip(('x', 'y'), xz))
    return [x * 360 / tiles - 180, math.degrees(math.atan(math.sinh(math.pi * (1 - 2*y/tiles))))]


def scout_stops(terrain, network):
    """Select a continuous, named central road. Never draw a straight line between POIs."""
    midpoint = [terrain['w']/2, terrain['h']/2]
    roads = network['roads']
    options = []
    for road in roads:
        path = road['path']
        if len(path) < 2 or road['cls'] in ('path', 'motorway', 'trunk', 'track', 'rail'):
            continue
        a, b = path[0], path[-1]
        span = math.dist(a, b)
        if span < 4:
            continue
        distance = max(math.dist(midpoint, p) for p in (a, b))
        score = min(span, 65) - distance * .48 + (24 if road.get('name') else 0)
        options.append((score, road))
    for _, road in sorted(options, key=lambda o: -o[0])[:16]:
        a, b = road['path'][0], road['path'][-1]
        leg = route_legs(roads, [a, b])[1]
        if not leg or math.dist(leg[0], leg[-1]) < .1:
            continue
        name = road.get('name') or '街区'
        result = []
        for cue, point, suffix in [('arrival', a, '起点'), ('travel', b, '沿线')]:
            lon, lat = geographic(terrain, point)
            result.append(dict(label=name + ' · ' + suffix, cue=cue, lon=lon, lat=lat,
                               range=30 if cue == 'arrival' else 18, pitch=.58))
        return result
    raise ValueError('这一范围内没有适合跟拍的连通路段。请用 --center 对准城区或扩大 --radius')


def scouting(city, stops):
    """An explicitly labelled camera study, separate from the full editorial plan."""
    name = city['name']
    return dict(title=name + ' · 街区试镜', scope='excerpt', stops=stops,
                lines=[
                    dict(id='intro', text=f'从全国地图出发，这一站，我们去{name}。', en='Our next stop is marked on the map.',
                         scene='intro', chapter='全国地图'),
                    dict(id='area', text='先看一眼整座城市的轮廓。', en='First, look at the city limits.',
                         scene='region', chapter='全市'),
                    dict(id='overview', text='把视线拉近，看看街道怎样连起一片片街坊。',
                         en='Look closer at the streets connecting these blocks.', scene='overview', chapter='俯瞰街区'),
                    dict(id='arrival', text='现在，沿着画面里的这条路往前走。', en='Now follow the road ahead.',
                         scene='local', chapter=stops[0]['label']),
                    dict(id='travel', text='换个角度再看一遍，注意两边屋顶的高低起伏。',
                         en='From this angle, notice how the rooflines rise and fall.', scene='local',
                         chapter=stops[1]['label'])])


def outline(folder, plan, stops):
    """Leave the factual choices to the editor. Link the real cue keys across all inputs."""
    lines = read_json(folder/'分句口播.json')['captions']
    scenes = dict(intro='intro', shape_1='object1', shape_2='object2', shape_3='object3',
                  region='overview', arrival='local', detail='landmark', travel='local')
    for row in lines:
        cue = row['id']
        if cue in scenes:
            row['scene'] = scenes[cue]
        if cue.startswith('shape_'):
            row['match'] = True
        if cue == 'detail':
            row.update(approach='onsite', feature='')
        if cue in ('intro','arrival','travel'):
            row['chapter'] = ''
    models = {k: dict(kind='', label='', source='', dimensions={})
              for k in ('object1','object2','object3','landmark')}
    models['landmark'].update(coords=[], scale_note='')
    return dict(title=plan['title'], scope='full', terms=[], stops=stops, models=models,
                lines=lines, coverage=plan['coverage'], ending=plan['ending'])


def start(city, target, *, cache, series=SERIES, center=None, radius=1600, adcode=None,
          name_en=None, offline=False, infill=True):
    from city_atlas import atlas
    from city_blocks import enrich
    from city_streets import prepare_streets

    target, cache = Path(target).absolute(), Path(cache).absolute()
    if not city.strip() or cache.resolve().is_relative_to(target.resolve()):
        raise ValueError('请填写城市名，并把缓存留在新项目之外')
    with new_directory(target) as folder:
        data = atlas(city.strip(), cache / 'atlas', offline=offline, adcode=adcode, name_en=name_en)
        mapping = data['map']
        origin = center if center is not None else data['center']
        street = prepare_streets(origin, folder / '街区资料', cache=cache / 'streets',
                                 offline=offline, radius_m=radius)
        planfile = create(city, folder, streets=street['streets'], elevation=street.get('dem'),
                          attribution=street['attribution'])
        extras = enrich(folder) if infill else {}
        for name, value in data['files'].items():
            path = folder / name
            if path.exists() or not path.resolve().is_relative_to(folder.resolve()):
                raise ValueError('重复或越界的地图资源 ' + name)
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(value, bytes):
                path.write_bytes(value)
            else:
                write_json(path, value)
        snapshot(series, folder)
        write_json(folder / '地图.json', mapping)
        map_config(folder / '地图.json')
        route = read_json(folder / '路线模型.json')
        if extras:
            route['attribution'] += ' · ' + extras['attribution']
        terrain = read_json(folder / '地形.json')
        stops = scout_stops(terrain, read_json(folder / '路网.json'))
        route.update(stops=stops, corridor='沿街漫游')
        write_json(folder / '路线模型.json', route)
        plan = read_json(planfile)
        plan['realtime'] = dict(data.get('realtime', {}), compact=True)
        ref = series / '镜头参照.json'
        if ref.is_file():
            plan['series_reference'] = os.path.relpath(ref.absolute(), target)
        write_json(planfile, plan)
        write_json(folder / '街区试镜.json', scouting(mapping['current'], stops))
        write_json(folder / '分镜底稿.json', outline(folder, plan, stops))
        brief = dict(city=mapping['current'], center=origin, bounds=street['bounds'],
                     walk=dict(scout=[s['label'] for s in stops],
                               prompts=[f"第一次来{mapping['current']['name']}，从高处认准什么，落地还能看见它吗？",
                                        '沿路能跟谁进哪扇门，看清怎样做事、怎样吃饭？',
                                        '哪件实物能引出一个人、一段往事？它们怎样影响今天的生活？',
                                        '为什么要走到下一站？回望起点，观众能自己说出什么？']),
                     counts=street['counts'], illustrative=extras, attribution=route['attribution'],
                     estimated_heights=route.get('estimated_heights', 0),
                     districts=[{k: f['properties'].get(k) for k in ('name','adcode')}
                                for f in read_json(folder / mapping['districts'])['features']],
                     places=street.get('places', []), coverage=list(plan['coverage']),
                     geography=data['files']['地图来源.json'].get('note',''),
                     map_source=data['files']['地图来源.json'].get('source',''))
        write_json(folder / '取材单.json', brief)
    return target / planfile.name


def add_commands(sub):
    a = sub.add_parser('city-start', help='用城市名准备独立三维工程、公共地图、街区与取材单')
    a.add_argument('city')
    a.add_argument('--output-dir', type=Path)
    a.add_argument('--center', nargs=2, type=float, metavar=('LON','LAT'), help='街区中心，WGS84')
    a.add_argument('--radius', type=int, default=1600, help='街区采集半径（米）')
    a.add_argument('--adcode', help='六位行政代码，用于重名消歧')
    a.add_argument('--name-en', help='核实过的英文地名')
    a.add_argument('--cache', type=Path, default=Path('.cache/city-public'))
    a.add_argument('--series', type=Path, default=SERIES)
    a.add_argument('--offline', action='store_true', help='只读已缓存的公开数据')
    a.add_argument('--no-infill', action='store_true', help='不补绘沿街建筑、树木与铺地')
    a.add_argument('--scout', action='store_true', help='用系统朗读实测街区，生成独立试镜 HTML')
    a = sub.add_parser('city-direct', help='把分镜、实物、区域和逐句旁白编排为可审看的三维工程')
    a.add_argument('story', type=Path)
    a.add_argument('--output-dir', type=Path, required=True)
    group = a.add_mutually_exclusive_group(required=True)
    group.add_argument('--draft-only', action='store_true', help='只准备模型、镜头和分句稿并检查')
    group.add_argument('--system-voice', action='store_true', help='用本机系统默认语音逐句朗读')
    group.add_argument('--segments', type=Path, help='按顺序编号的配音文件夹 001.wav、002.wav…')
    group.add_argument('--audio', type=Path, help='配合 --timing 使用整轨 WAV')
    a.add_argument('--timing', type=Path, help='含逐句时间和整轨 audio_sha256 的 JSON')
    a.add_argument('--review', type=Path, help='检查后在此目录生成编号版有声 HTML')
    a = sub.add_parser('city-register', help='将选定城市及市界登记到自己的系列，重访不重复登记')
    a.add_argument('folder', type=Path)
    a.add_argument('--series', type=Path, default=SERIES)


def run(args):
    if args.command == 'city-register':
        return register(args.folder, args.series)
    from city_direct import direct
    from city_production import build_review
    if args.command == 'city-start':
        if not args.output_dir and (not args.city.strip() or any(c in args.city for c in '\\/')):
            raise ValueError('请使用城市名，不要填写路径')
        folder = args.output_dir or Path('work')/('城市-'+args.city.strip())
        result = start(args.city, folder, cache=args.cache, center=args.center, radius=args.radius,
                       series=args.series, offline=args.offline, adcode=args.adcode, name_en=args.name_en,
                       infill=not args.no_infill)
        if not args.scout:
            return result
        print('已建项', result, flush=True)
        clip = direct(folder/'街区试镜.json', folder/'试镜工程', system_voice=True)
        return build_review(clip, folder/'试镜')
    if args.review and args.draft_only:
        raise ValueError('--draft-only 不生成预览，请选用已确认的配音方式')
    path = direct(args.story, args.output_dir, system_voice=args.system_voice,
                  segments=args.segments, audio=args.audio, timing=args.timing, draft_only=args.draft_only)
    return build_review(path, args.review) if args.review else path
