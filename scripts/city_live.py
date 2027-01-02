# SPDX-License-Identifier: Apache-2.0
"""One portable HTML file, driven by a local audio clock and actual GLBs."""
from __future__ import annotations

from copy import deepcopy
import html
import json
import math
from pathlib import Path
import re
import subprocess
import sys

from city_live_assets import Store, audio_track, guide_fragment, json_script
from city_roam import read_glb
from preview_versions import publish

PLAYER = Path(__file__).resolve().parents[1] / 'assets/city-story'


def read_options(plan, base):
    options = plan.get('realtime', {})
    if isinstance(options, str):
        options = json.loads((base / options).read_text(encoding='utf-8'))
    if not isinstance(options, dict):
        raise ValueError('realtime 需要本期设置对象或 JSON 文件')
    for name in ('script', 'references', 'scene'):
        if options.get(name) and not (base / options[name]).is_file():
            raise ValueError('找不到实时 HTML 配套文件 ' + name)
    if options.get('scene'):
        read_glb(base / options['scene'])
    return options


def preflight(source, plan, base):
    """Validate exactly the same assets as the packer without writing blocks."""
    options = read_options(plan, base)
    doc = timeline(source, options)
    add_terrain(None, doc['live'], options, base)
    bind_districts(doc)
    return summary(doc)


def summary(doc):
    live = doc['live']
    return dict(mode='realtime-html', fps=doc['fps'], duration=doc['duration'],
                shots=len(doc['shots']), credits=len((doc.get('credits') or {}).get('cards', [])),
                captions=len(doc.get('captions', [])), chapters=len(live.get('chapters', [])),
                viewpoints=len(live.get('vistas', [])), districts=len(live.get('districts', [])),
                moving_objects=len(live.get('traffic', {}).get('actors', [])))


def timeline(source, options):
    """Discard references used only by the encoder, including the end credits."""
    doc = deepcopy(source)
    shots = doc['shots']
    for s in shots:
        if s.get('roam'):
            for k in ('file', 'roamPoster', 'offset', 'fit'):
                s.pop(k, None)
            s['kind'] = 'model' if s.get('model') else 'route'
        elif not s.get('relief') or s.get('introFile'):
            raise ValueError('实时 HTML 需要三维地形开场和模型镜头。保留旧版外部影片素材请显式指定 --bake-video')
    if doc.get('districtAtlas'):
        raise ValueError('实时 HTML 的区县图使用实时地形，请移除旧版静帧 district_atlas')
    for c in (doc.get('credits') or {}).get('cards', []):
        c.pop('file', None)
        c.pop('video', None)
        if type(c.get('shot')) is not int or not 0 <= c['shot'] < len(shots) or not shots[c['shot']].get('roam'):
            raise ValueError('片尾署名没有对应三维机位')
    doc['roam'].pop('tourPreview', None)
    live = doc['live'] = {}
    for key in ('chapters', 'vistas', 'places', 'details', 'viewpoints', 'credit', 'waterLevel', 'waters',
                'datum', 'shortNames', 'arrivals', 'landings', 'onsite', 'districtStories'):
        if key in options:
            live[key] = deepcopy(options[key])
    for story in live.get('districtStories', {}).values():
        if (not story.get('title') or not story.get('body') or not story.get('source')
                or not story.get('url', '').startswith('https://') or type(story.get('frame', 0)) is not int
                or not 0 <= story.get('frame', 0) < doc['duration'] * doc['fps']):
            raise ValueError('区县故事需要标题、出处和有效时间')
        if 'endFrame' in story and (type(story.get('frame')) is not int or type(story['endFrame']) is not int
                                     or not story['frame'] < story['endFrame'] <= math.ceil(doc['duration'] * doc['fps'])):
            raise ValueError('区县讲解结束帧须晚于起点且不超过片长')
    for k, anchor in live.get('onsite', {}).items():
        if (not str(k).isdecimal() or not 0 <= int(k) < len(shots) or type(anchor) is not int
                or not 0 <= anchor < len(shots) - 1 or len(shots[anchor].get('poses', [])) < 2
                or not shots[anchor + 1].get('poses') or not shots[int(k)].get('model')
                or shots[anchor + 1].get('model') != shots[int(k)]['model']):
            raise ValueError('街区与近景的配准机位不匹配')
    for row in live.get('vistas', []):
        pose = row['pose']
        if (not row.get('label') or len(pose) != 6 or not all(math.isfinite(v) for v in pose) or pose[5] <= 0):
            raise ValueError('全景机位须有名称和六个有效参数')
    for field in ('arrivals', 'landings'):
        arrivals = live.get(field)
        if not arrivals:
            continue
        if (len(arrivals) != len(doc.get('routeStops', [])) or
                any(len(p) != 6 or not all(map(math.isfinite, p)) or p[5] <= 0
                    for p in arrivals if field != 'landings' or p is not None)):
            raise ValueError('落地机位必须与沿途站点一一对应')
    for i in live.get('details', []):
        if i is not None and (type(i) is not int or not 0 <= i < len(shots) or not shots[i].get('model')):
            raise ValueError('沿途站点必须指向已建模的实物')
    previous = -1
    for t, name in live.get('chapters', []):
        if not previous < t < doc['duration'] or t < 0 or not isinstance(name, str) or not name.strip():
            raise ValueError('章节时间或名称异常')
        previous = t
    if 'shortNames' in live and len(live['shortNames']) != len(doc.get('routeStops', [])):
        raise ValueError('沿途简称与站点数不符')
    return doc


def read_traffic(path):
    data = json.loads(path.read_text(encoding='utf-8'))
    count = data['maxId']
    if (type(count) is not int or not 1 <= count < 4096
            or sorted(row['id'] for row in data['actors']) != list(range(1, count + 1))):
        raise ValueError('车船轨迹编号不连续')
    for row in data['actors']:
        if (type(row['path']) is not int or not 0 <= row['path'] < len(data['paths'])
                or len(row['origin']) != 3 or not all(map(math.isfinite, [*row['origin'], row['offset'], row['yaw']]))):
            raise ValueError('车船起点或路径无效')
    for track in data['paths']:
        knots = track['knots']
        if (len(knots) < 2 or any(len(k) != 7 or not all(map(math.isfinite, k)) for k in knots)
                or knots[0][0] != 0 or knots[-1][0] != track['duration']
                or any(b[0] <= a[0] for a, b in zip(knots, knots[1:]))):
            raise ValueError('车船轨迹时间必须连续递增')
    return data


def add_terrain(store, live, config, base):
    def add(key, data, **kwargs):
        if store is not None:
            store.add(key, data, **kwargs)

    def check_bounds(bounds):
        if (len(bounds) != 4 or not all(map(math.isfinite, bounds)) or
                not -180 <= bounds[0] < bounds[2] <= 180 or not -90 < bounds[1] < bounds[3] < 90):
            raise ValueError('底图范围须为西、南、东、北经纬度')

    def picture(path, key):
        data = path.read_bytes()
        if not data.startswith((b'\xff\xd8\xff', b'\x89PNG\r\n\x1a\n')):
            raise ValueError('地形底色必须是 JPEG 或 PNG')
        add(key, data, raw=True)
    if path := config.get('guide'):
        add('reader', guide_fragment(base / path))
        live['reader'] = True
    if path := config.get('shadow'):
        picture(base / path, 'city-shadow')
        live['shadow'] = True
    if path := config.get('glow'):
        picture(base / path, 'city-glow')
        live['glow'] = True
    if sky := config.get('sky'):
        for k in ('day', 'night'):
            picture(base / sky[k], 'sky-' + k)
        live['sky'] = True
    if path := config.get('lights'):
        lamps = (base / path).read_bytes()
        if not lamps or len(lamps) % 20 or not all(map(math.isfinite, memoryview(lamps).cast('f'))):
            raise ValueError('夜景点位每条需要 5 个浮点数')
        add('city-lamps', lamps)
        live['lights'] = True
    if options := config.get('nightMaterials'):
        live['nightMaterials'] = options
    if path := config.get('traffic'):
        live['traffic'] = read_traffic(base / path)
    if at := config.get('atlas'):
        check_bounds(at['bounds'])
        for key in ('base', 'focus'):
            picture(base / at[key], 'atlas-' + key)
        live['atlas'] = dict(bounds=at['bounds'])
    for key in ('terrain', 'suburb'):
        if key not in config:
            continue
        path = base / config[key]
        meta = json.loads(path.read_text(encoding='utf-8'))
        blob = (path.parent / meta['grid']).read_bytes()
        if (len(blob) != 2 * meta['gw'] * meta['gh']
                or min(meta['gw'], meta['gh']) < 2 or max(meta['gw'], meta['gh']) > 4097):
            raise ValueError('高程网格尺寸异常 ' + key)
        check_bounds(meta['bounds'])
        if not all(math.isfinite(meta[k]) and meta[k] > 0 for k in ('world_width','world_height','world_y_scale')):
            raise ValueError('地形宽高和比例必须为正数')
        add(key + '-grid', blob)
        picture(path.parent / meta['texture'], key + '-texture')
        live[key] = {k: meta[k] for k in ('bounds', 'gw', 'gh', 'world_width', 'world_height', 'world_x',
                                           'world_z', 'world_y_scale')}
    if 'terrain' in live:
        for k in ('districts', 'outline'):
            if not config.get(k):
                raise ValueError('市域底图缺少 ' + k)
            live[k] = json.loads((base / config[k]).read_text(encoding='utf-8'))
        def point(p):
            return len(p) == 2 and all(map(math.isfinite, p))
        def rings(paths):
            return paths and all(len(r) >= 3 and all(map(point, r)) for r in paths)
        if not rings(live['outline']) or not 0 < len(live['districts']) <= 255 or any(
                not d.get('name') or not point(d.get('point', [])) or not rings(d.get('paths'))
                for d in live['districts']):
            raise ValueError('请检查市界、区县轮廓和地名位置')
        ids = {str(d['id']) for d in live['districts'] if d.get('id') is not None}
        if not set(live.get('districtStories', {})) <= ids:
            raise ValueError('区县故事没有对应地图区域')


def bind_districts(doc):
    """Resolve stable area codes against the actual offline map order."""
    districts = doc['live'].get('districts', [])
    indices = {str(row['id']): i for i, row in enumerate(districts) if row.get('id') is not None}
    for shot in doc['shots']:
        code = shot.get('districtCode')
        if code is None:
            continue
        if not shot.get('region') or code not in indices:
            raise ValueError('区县镜头没有对应的实时地图区域 ' + code)
        shot['district'] = indices[code]


def build_program(out):
    subprocess.run(['node', str(PLAYER / 'build-live.mjs'), str(out)], check=True)


def review_styles():
    """Use the same preview stylesheet as the repository's ReviewPlayer."""
    shell = (PLAYER.parent / 'remotion' / 'review-player.html').read_text(encoding='utf-8')
    style = re.search(r'<style>(.*?)</style>', shell, re.S)
    if not style:
        raise ValueError('找不到标准 HTML 前审样式')
    return style[1] + '\n' + (PLAYER / 'live.css').read_text(encoding='utf-8')


def assemble(store, doc, program, dest):
    """Stream into the file, without creating an extra copy of the whole edition."""
    template = (PLAYER / 'live.html').read_text(encoding='utf-8')
    values = {
        'TITLE': html.escape(doc['title']),
        'CSS': review_styles(),
        'DATA': json_script(dict(props=doc, store=store.directory())),
        'PROGRAM': program.read_text(encoding='utf-8').replace('</script', r'<\/script'),
    }
    head, foot = template.split('{{PARTS}}')
    with dest.open('wb') as stream:
        stream.write(re.sub(r'\{\{([A-Z]+)\}\}', lambda m: values[m[1]], head).encode())
        store.write(stream)
        stream.write(re.sub(r'\{\{([A-Z]+)\}\}', lambda m: values[m[1]], foot).encode())


def generated_street(doc, model, media, tmp):
    """Only the procedural street needs the existing GLB exporter.

    The interactive mode returns after model export and before frame encoding.
    A registered city GLB skips this step, as do all subsequent offline views.
    """
    stage = tmp / 'geometry'
    props = dict(doc, roam=dict(doc['roam'], tourPreview=True))
    data = tmp / 'geometry.json'
    data.write_text(json.dumps(dict(doc=props, assets=media, model=model, geometryOnly=True),
                               ensure_ascii=False), encoding='utf-8')
    subprocess.run(['node', str(PLAYER / 'build-tour.mjs'), str(data), str(stage)], check=True)
    return stage / 'street.glb'


def make_store(doc, media, model, options, base, tmp):
    paths = {k: Path(p) for p, k in media}
    assets = Store(tmp / 'segments')
    assets.add('audio', audio_track(paths['narration.wav'], doc['duration']))
    add_terrain(assets, doc['live'], options, base)
    street = base / options['scene'] if options.get('scene') else paths.get('street.glb')
    if not street:
        street = generated_street(doc, model, media, tmp)
    models = {'street.glb': street}
    for shot in doc['shots']:
        k = shot.get('model')
        if not k or k in models or shot.get('region'):
            continue
        models[k] = paths[k]
    if options.get('compact'):
        from city_live_glb import optimize
        folder = tmp / 'compact'
        folder.mkdir()
        for k, path in models.items():
            if k == 'street.glb':
                continue
            data, _ = optimize(path.read_bytes())
            target = folder / k
            target.write_bytes(data)
            models[k] = target
    assets.models(models)
    return assets


def build_live(source, media, model, plan, base, tmp, output, aligned):
    from city_captions import export as captions
    options = read_options(plan, base)
    doc = timeline(source, options)
    program = tmp / 'runtime.js'
    build_program(program)
    store = make_store(doc, media, model, options, base, tmp)
    bind_districts(doc)
    dest = tmp / 'review'
    dest.mkdir()
    assemble(store, doc, program, dest / 'index.html')
    stats = dict(summary(doc), bytes=(dest / 'index.html').stat().st_size,
                 models=sum(name.endswith('.glb') for name in store.index),
                 resources=len(store.index), shared_bytes=store.saved)
    if doc.get('scope') == 'full':
        from city_quality import inspect_html
        stats['quality'] = inspect_html(dest / 'index.html')
        if stats['quality']['errors']:
            print('本版可供前审，交付前请修正城市前审核对.json 中的问题。', file=sys.stderr)
    (dest / '城市前审核对.json').write_text(json.dumps(stats, ensure_ascii=False, indent=2) + '\n',
                                             encoding='utf-8')
    # Readable copies are supplementary. The player needs only index.html.
    captions(aligned, dest)
    if options.get('script'):
        script = (base / options['script']).read_text(encoding='utf-8')
    else:
        script = '\n'.join(x['text'] for x in doc['captions'])
    (dest / '口播稿.txt').write_text(script, encoding='utf-8')
    refs = [source['map'].get('attribution'), model.get('attribution'), options.get('credit')]
    refs += [s.get('credit') for s in doc['shots']]
    refs += [x['name'] + '　' + x['source'] for x in plan.get('story_links', [])]
    refs += [f['properties'].get('source') for f in source['map'].get('regions', {}).get('features', [])]
    (dest / '素材与资料来源.txt').write_text('\n'.join(dict.fromkeys(filter(None, refs))) + '\n', encoding='utf-8')
    if options.get('references'):
        notes = (base / options['references']).read_text(encoding='utf-8')
        (dest / '口播资料来源.md').write_text(notes, encoding='utf-8')
    return publish(dest, output, city=True)
