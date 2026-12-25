# SPDX-License-Identifier: Apache-2.0
"""Compile the spoken itinerary once for the film, standalone tour and Blender."""

import hashlib
import json
import math
import struct
import wave

from city_editorial import check_forbidden_mentions, compact, cue_index


def intro_at(shots):
    i = next((i for i, s in enumerate(shots) if s.get('map') == 'intro'), -1)
    if i < 0 or any(s.get('role') != 'memory' for s in shots[:i]):
        raise ValueError('首镜需要全国地图；有作者开场时显式标记 role: memory')
    return i


def frame(t, fps):
    return math.ceil(t * fps - 1e-8)


def route_spec(plan, base):
    full = plan.get('scope', 'full') == 'full'
    if plan.get('map_mode', '3d' if full or plan.get('route3d') else '2d') != '3d':
        return None
    file = base / plan.get('route3d', '路线模型.json')
    if not file.is_file():
        return None
    spec = json.loads(file.read_text(encoding='utf-8-sig'))
    if spec.get('routeCamera', 'roam' if full else 'stable') != 'roam':
        return None
    return spec


def prepare(plan, starts, fps):
    """Expand an authored 3-object match cut, ending exactly on the next cue."""
    raw = plan['shots']
    i = intro_at(raw)
    full = plan.get('scope', 'full') == 'full'
    if not any(s.get('map') == 'local' for s in raw[i + 1 :]):
        raise ValueError('三维漫游在全国地图和形状转场后从 map: local 接入第一站')
    if any(s.get('map') == 'intro' for s in raw[i + 1 :]):
        raise ValueError('三维漫游需要唯一的全国地图')
    if plan.get('intro_video_end') or plan.get('particle_subject'):
        raise ValueError('三维漫游开场按实际镜头接点计算，请移除重叠的粒子或片头延伸配置')
    cut = plan.get('match_cut')
    if full and not cut:
        raise ValueError('完整三维片缺少 match_cut，请使用本城三个有共同轮廓的模型')
    if cut:
        if not isinstance(cut, list):
            raise ValueError('match_cut 应是按构图顺序排列的数组')
        if len(cut) != 3 or not all(isinstance(x, dict) and x.get('model') and x.get('label') for x in cut):
            raise ValueError('match_cut 需要三个带 label 的本地 GLB 视角')
        if len({x['model'] for x in cut}) != 3:
            raise ValueError('match_cut 需要三个不同的本地模型')

        def time(s):
            return starts[s['cue']] if 'cue' in s else s['start']

        end = frame(time(raw[i + 1]), fps)
        # Scale cumulative boundaries to avoid drift at non-native frame rates.
        boundaries = [round(n * fps / 24) for n in (0, 37, 71, 109)]
        lengths = [b - a for a, b in zip(boundaries, boundaries[1:])]
        pos = end - sum(lengths)
        if min(lengths) < 2 or pos - frame(time(raw[i]), fps) < 3 * fps:
            raise ValueError('形状转场前请给全国地图留足 3 秒，并核对征集句落点')
        expanded = []
        for j, (view, length) in enumerate(zip(cut, lengths)):
            if any(k in view for k in ('start', 'cue', 'video', 'map', 'image')):
                raise ValueError('match_cut 由第一站倒推，无须再写时间或其他画面')
            expanded.append(dict(view, start=pos / fps, role='match', transition='cut', section='轮廓衔接'))
            pos += length
        raw[i + 1 : i + 1] = expanded


def read_glb(src):
    with src.open('rb') as stream:
        header = stream.read(20)
        if len(header) != 20:
            raise ValueError('模型文件不完整 ' + src.name)
        magic, version, size, block, kind = struct.unpack('<4sIII4s', header)
        if (magic, version, size, kind) != (b'glTF', 2, src.stat().st_size, b'JSON') or block > size - 20:
            raise ValueError(f'不是完整 GLB 2.0 文件 {src.name}')
        doc = json.loads(stream.read(block))
    if not doc.get('meshes') or any(
        x.get('uri') and not x['uri'].startswith('data:')
        for k in ('images', 'buffers')
        for x in doc.get(k, [])
    ):
        raise ValueError(f'GLB 需要真实几何和内嵌资源 {src.name}')
    return doc


def attach(entry, shot, base, assets, starts, fps):
    src = (base / entry['model']).resolve(strict=True)
    glb = read_glb(src)
    if src not in assets:
        with src.open('rb') as stream:
            assets[src] = 'detail-' + hashlib.file_digest(stream, 'sha256').hexdigest()[:16] + '.glb'
    shot['model'] = assets[src]
    shot['views'] = entry.get('views', [])
    shot['poses'] = entry.get('poses', [])
    if len(shot['poses']) not in (0, 2):
        raise ValueError('poses 须为起止两个相机位姿')
    moves = entry.get('moves', [])
    if moves:
        if (
            not shot['poses']
            or not isinstance(moves, list)
            or not all(isinstance(m, dict) and m.get('cue') in starts and 'pose' in m for m in moves)
        ):
            raise ValueError('镜头中途的机位 moves 必须有首尾 poses，每项用 cue 和 pose 对准旁白')
        shot['moves'] = [dict(frame=frame(starts[m['cue']], fps), pose=m['pose']) for m in moves]
    for pose in [*shot['poses'], *shot['views'], *[m['pose'] for m in moves]]:
        if (
            not isinstance(pose, list)
            or len(pose) != 6
            or not all(math.isfinite(x) for x in pose)
            or pose[-1] <= 0
        ):
            raise ValueError('相机 [目标x,y,z,方位角,俯仰角,距离] 无效')
    if entry.get('role') == 'match' and not shot['poses']:
        # Fit the object's bounding sphere first, then keep the central arc steady.
        shot['autoMatch'] = True
    if entry.get('labelEn'):
        shot['labelEn'] = entry['labelEn']
    if glb.get('animations'):
        shot['animated'] = True


def samples(f, start, seconds):
    """Downsample a short aligned window for speech/mix comparison without a new dependency."""
    rate, channels, width = f.getframerate(), f.getnchannels(), f.getsampwidth()
    if width not in (2, 3, 4):
        raise ValueError('三维漫游请使用 16/24/32 位 PCM 终混')
    pos = round(start * rate)
    if pos >= f.getnframes():
        raise ValueError('口播超出音轨 ' + str(start))
    f.setpos(pos)
    data = f.readframes(max(1, round(seconds * rate)))
    unit = channels * width
    result = []
    for i in range(round(seconds * 4000)):
        j = round(i * rate / 4000) * unit
        if j + unit > len(data):
            break
        result.append(
            sum(int.from_bytes(data[k : k + width], 'little', signed=True) for k in range(j, j + unit, width))
            / (channels * 2 ** (width * 8 - 1))
        )
    return result


def check_voice(path, cues, dry=None):
    """Detect missing starts and holes in the actual WAV, including in short previews."""
    from contextlib import ExitStack

    correlations = []
    with ExitStack() as ctx:
        f = ctx.enter_context(wave.open(str(path)))
        voice = ctx.enter_context(wave.open(str(dry))) if dry else None
        for i, c in enumerate(cues):
            seconds = min(c['end'] - c['start'], 0.45 if i == 0 else 1.5)
            data = samples(f, c['start'], seconds)
            if not any(abs(x) > 1 / 512 for x in data):
                raise ValueError(f'第 {i + 1} 句无声，请核对口播和终混 {c["start"]} 秒')
            if voice:
                clean = samples(voice, c['start'], seconds)
                energy = sum(x * x for x in clean) * sum(y * y for y in data)
                corr = sum(x * y for x, y in zip(clean, data)) / math.sqrt(energy or 1)
                if corr < 0.2:
                    raise ValueError(f'第 {i + 1} 句终混与纯旁白不符，请核对是否漏音或错位 {c["start"]} 秒')
                correlations.append(corr)
    return dict(cues=len(cues), minimum_correlation=min(correlations, default=None))


# Applied only to the current series format. Local exclusions in the plan are additive.
PUBLIC_LIFE = (
    '政治宣传',
    '政治口号',
    '总书记',
    '党史教育',
    '党政领导',
    '红色教育',
    '国家主席',
    '领导人画像',
    'political propaganda',
    'party general secretary',
)


def screen(plan, words):
    check_forbidden_mentions(plan, words)
    if plan.get('scope', 'full') == 'full':
        normalized = compact(' '.join(words))
        for term in PUBLIC_LIFE:
            if compact(term) in normalized:
                raise ValueError('城市生活主题请核对敏感表述 ' + term)


def bind_story(plan, cues, ids, *, roam=False):
    """Named requirements must be spoken in context, not only printed on a pin."""
    full = plan.get('scope', 'full') == 'full'
    coverage = plan.get('coverage', {})
    if not isinstance(coverage, dict) or not all(isinstance(row, dict) for row in coverage.values()):
        raise ValueError('coverage 请按题材登记文字、口播和出处')
    if roam:
        screen(plan, [c['text'] for c in cues] + [c.get('en') or '' for c in cues])
        if full and not coverage.get('本地名片', {}).get('name'):
            raise ValueError('缺少本地名片，请绑定本城有辨识度的人、事或行业与正文原句')
        if full and not any(k in coverage for k in ('绘画', '绘画与工艺', '地方工艺')):
            raise ValueError('请结合本地作品、图像或器物讲一处绘画与工艺细节')
    entries = plan.get('story_links', [])
    if not isinstance(entries, list) or not all(isinstance(row, dict) for row in entries):
        raise ValueError('story_links 需要沿途故事的数组')
    links = list(entries)
    if roam:
        links.extend(row for row in coverage.values() if 'name' in row or 'current_name' in row)
    for item in links:
        first = cue_index(ids, item.get('cue'))
        last = cue_index(ids, item.get('through', item['cue']))
        line = compact(''.join(c['text'] for c in cues[first : last + 1]))
        name, detail = compact(item.get('name') or ''), compact(item.get('detail') or '')
        if (
            not name
            or name not in line
            or not detail
            or detail not in line
            or not (item.get('source') or '').strip()
            or detail in name
        ):
            raise ValueError('点名内容须在指定正文中讲到并给出处 ' + str(item.get('name')))
        if 'current_name' in item and (
            not compact(item['current_name']) or compact(item['current_name']) not in line
        ):
            raise ValueError('请核对场馆现名 ' + item['current_name'])
    if not roam:
        return
    memory = plan.get('memory')
    has_memory = any(s.get('role') == 'memory' for s in plan['shots'])
    if has_memory or memory:
        if not has_memory or not memory or not memory.get('source', '').strip():
            raise ValueError('回忆开场需要本期 memory.source 作者依据')
        mention = compact(memory.get('mention', ''))
        intro = plan['shots'][intro_at(plan['shots'])]
        at = cue_index(ids, intro.get('cue'))
        echo = cue_index(ids, memory.get('return_cue'))
        body = next((s for s in plan['shots'] if s.get('map') == 'local'), None)
        if not body:
            raise ValueError('回忆开场需要在 map: local 开始的正文中接回')
        first = cue_index(ids, body['cue']) if 'cue' in body else at + 1
        end = cue_index(ids, plan['ending']['cue']) if plan.get('ending') else len(cues)
        if (
            not mention
            or mention not in compact(''.join(c['text'] for c in cues[:at]))
            or echo < first
            or echo >= end
            or mention not in compact(cues[echo]['text'])
        ):
            raise ValueError('memory.mention 须在开头及正文 return_cue 各出现一次')


def rights_review(entries):
    records = []
    for row in entries:
        kind = row.get('rights')
        if not kind and not any(k in row for k in ('image', 'video', 'model')):
            continue
        if kind not in (None, 'original', 'licensed', 'public-domain', 'unverified'):
            raise ValueError('rights 可选 original、licensed、public-domain、unverified')
        if kind in ('licensed', 'public-domain') and not row.get('evidence'):
            raise ValueError('公开使用的图版或影片需要 evidence 依据')
        records.append(
            dict(
                label=row.get('label') or row.get('cue') or str(row.get('start')),
                status=kind or 'unverified',
                evidence=row.get('evidence', ''),
            )
        )
    return records


def narrated_footage(topic, span, cues, shots):
    """Use the sentences containing the detail, not an arbitrarily wide cue range."""
    detail = compact(span['detail'])
    words = ''
    lines = []
    for cue in cues:
        if span['start'] <= cue['start'] < span['end']:
            text = compact(cue['text'])
            words += text
            lines.extend([cue] * len(text))
    pos = words.find(detail) if detail else -1
    while pos >= 0:
        start = lines[pos]['start']
        end = lines[pos + len(detail) - 1]['end']
        matches = [
            index
            for index, s in enumerate(shots)
            if s.get('roam')
            and s.get('station') is not None
            and not s.get('region')
            and s['start'] < end
            and s['end'] > start
        ]
        if matches:
            return dict(start=start, end=end, shots=matches)
        pos = words.find(detail, pos + 1)
    raise ValueError(topic + ' 需要在正片路线中讲到')


def compile_roam(plan, spec, model, shots, config, base, assets, report, fps, cues):
    matches = [s.get('model') for s in shots if s.get('role') == 'match']
    if matches and (None in matches or len(set(matches)) != 3 or len(matches) != 3):
        raise ValueError('形状转场需要三个内容不同的本地模型，请核对是否重复使用了同一文件')
    stops, legs = model['stops'], model.pop('legs')
    if len(stops) < 2:
        raise ValueError('路线漫游至少需要两站和一段实际路径')
    corridor = spec.get('corridor', '沿途街区')
    labels = ['全市', corridor, '地标细看']
    if not isinstance(corridor, str) or not corridor.strip() or len(corridor) > 8:
        raise ValueError('corridor 须为 1–8 字的本地路线名称')
    city = config['series'][-1]
    t = model['terrain']
    if spec.get('infill') and model['network'] and model['network']['roads']:
        model['infill'] = True
        model['attribution'] += ' · 沿街补绘建筑为示意'
    if not t['buildings'] and not spec.get('city_glb') and not model.get('infill'):
        raise ValueError('三维街区缺少建筑轮廓或已配准的 city_glb')
    if spec.get('city_glb'):
        src = (base / plan.get('route3d', '路线模型.json')).parent / spec['city_glb']
        read_glb(src)
        assets[src.resolve()] = 'street.glb'
        model['cityAsset'] = 'street.glb'
    if any(
        s.get(k) for s in stops for k in ('approved_view', 'streetScene', 'panorama', 'panoramaDuringFlight')
    ):
        raise ValueError('旧站点素材请显式沿用原 routeCamera，漫游版用本期地形和 model')
    origin = spec.get('model_origin', [0, 0])
    if len(origin) != 2 or not all(isinstance(v, (float, int)) and math.isfinite(v) for v in origin):
        raise ValueError('model_origin 须为 GLB 西北角的 [x,z]')
    if origin != [0, 0] and not spec.get('city_glb'):
        raise ValueError('model_origin 仅适用于外部 city_glb')
    ox, oz = origin
    base_height = t.get('baseElevation', min(t['dem']))

    def height(x, z):
        a = max(0, min(t['gw'] - 1.00001, x / t['w'] * (t['gw'] - 1)))
        b = max(0, min(t['gh'] - 1.00001, z / t['h'] * (t['gh'] - 1)))
        i = int(b) * t['gw'] + int(a)
        z0, z1 = t['dem'][i : i + 2]
        z2, z3 = t['dem'][i + t['gw'] : i + t['gw'] + 2]
        top = z0 + (z1 - z0) * (a % 1)
        ground = top + (z2 + (z3 - z2) * (a % 1) - top) * (b % 1)
        return (ground - base_height) * t.get('verticalScale', 0.115)

    for i, stop in enumerate(stops):
        stop['y'] = height(*stop['mapPoint'])
        if i:
            pts = legs[i]
            if not pts or math.dist(pts[0], pts[-1]) < 0.001:
                raise ValueError(f'缺少连接到 {stop["label"]} 的实际路网或 road_legs，不能用直线冒充路线')
            if not all(0 <= x <= t['w'] and 0 <= z <= t['h'] for x, z in pts):
                raise ValueError('路线出了三维地形边界 ' + stop['label'])
        else:
            pts = [stop['mapPoint']]
        stop['path'] = [[x + ox, z + oz, height(x, z)] for x, z in pts]
        stop['mapPoint'] = [stop['mapPoint'][0] + ox, stop['mapPoint'][1] + oz]
        stop['first'] = frame(stop['start'], fps)
        stop['last'] = frame(stop['end'], fps)
        stop.setdefault('azimuth', 0.28 if i % 2 else -0.16)
        stop.setdefault('pitch', 0.70)
        if not math.isfinite(stop['azimuth']) or not 0.1 <= stop['pitch'] <= 1.5:
            raise ValueError('请核对站点方位角和俯角 ' + stop['label'])
        stop['frames'] = min(
            frame(stop['end'], fps) - stop['first'], max(2, round(stop['flightSeconds'] * fps))
        )
    total = 0
    for i, (shot, entry) in enumerate(zip(shots, plan['shots'])):
        shot['first'], shot['last'] = frame(shot['start'], fps), frame(shot['end'], fps)
        if shot.get('moves'):
            marks = [shot['first'], *(m['frame'] for m in shot['moves']), shot['last'] - 1]
            if any(a >= b for a, b in zip(marks, marks[1:])):
                raise ValueError('机位 moves 需要按口播顺序落在本镜头内部 ' + shot.get('label', ''))
        station = next((j for j, s in enumerate(stops) if s['start'] <= shot['start'] < s['end']), None)
        if station is not None and stops[station]['first'] == shot['first'] and entry.get('map') != 'local':
            raise ValueError('每站必须由正片内的 map: local 跟拍入场 ' + stops[station]['label'])
        if entry.get('map') == 'local' and station is None:
            raise ValueError('本地三维镜头未绑定站点')
        if entry.get('map') != 'local' and not shot.get('model'):
            continue
        if shot['last'] <= shot['first']:
            raise ValueError('请核对片尾和镜头时间 ' + shot.get('label', ''))
        shot.update(
            roam=True,
            kind='video',
            file=f'roam-{i}.mp4',
            station=station,
            offset=0,
            fit='cover',
            night=bool(entry.get('night')),
            transition='cut',
        )
        if not shot.get('model'):
            if (
                station is not None
                and stops[station]['first'] == shot['first']
                and stops[station]['frames'] > shot['last'] - shot['first']
            ):
                raise ValueError('实测路线超出对应镜头时间 ' + stops[station]['label'])
            shot['credit'] = model['attribution']
        if shot.get('model') and not shot.get('label'):
            raise ValueError('地标模型需要 label')
        total += shot['last'] - shot['first']
    report['coverage'].update(report.get('links', {}))
    if report['scope'] == 'full':
        if not any(
            s.get('model') and not s.get('region') and s['station'] is not None
            for s in shots
            if s.get('roam')
        ):
            raise ValueError('完整三维片缺少行程中的地标模型')
        topics = (
            '学校',
            '展馆与展品',
            '地方诗文',
            '人物与文艺',
            '本地企业与产品',
            '本地名片',
            *(k for k in report['coverage'] if k in ('绘画', '绘画与工艺', '地方工艺')),
            *report.get('links', {}),
        )
        report['spoken_on_route'] = {
            topic: narrated_footage(topic, report['coverage'][topic], cues, shots) for topic in topics
        }
    names = [*labels, city['name'], city.get('nameEn', '')]
    if model['network']:
        names.extend(r['name'] for r in model['network']['roads'] if r.get('name'))
    names.extend(s['labelEn'] for s in shots if s.get('labelEn'))
    screen(plan, names)
    report['rights'] = rights_review(plan['shots'])
    landmarks = []
    for mark in model['annotations']['landmarks']:
        x, z = mark['xz']
        landmarks.append(dict(name=mark['name'], xz=[x + ox, z + oz], y=height(x, z)))
    report['roam'] = dict(
        legs=len(stops) - 1,
        frames=total,
        models=len(set(s['model'] for s in shots if 'model' in s and not s.get('region'))),
        districts=len(config['districts']['features']),
        match_frames=sum(s['last'] - s['first'] for s in shots if s.get('role') == 'match'),
    )

    def extent(index):
        values = [p[index] for s in stops for p in s['path']]
        mid = (min(values) + max(values)) / 2
        half = max((max(values) - min(values)) * 0.57, 1)
        return mid, half

    x, dx = extent(0)
    z, dz = extent(1)
    scale = max(dx / 61, dz / 36)
    inset = [x - 61 * scale, z - 36 * scale, x + 61 * scale, z + 36 * scale]
    return dict(
        inset=inset,
        city=city['name'],
        english=city.get('nameEn', ''),
        labels=labels,
        width=t['w'],
        height=t['h'],
        landmarks=landmarks,
        attribution=model['attribution'],
        origin=origin,
        metric=bool(spec.get('metric')),
        region=any(s.get('region') for s in shots),
    )
