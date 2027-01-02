# SPDX-License-Identifier: Apache-2.0
"""Compile the spoken itinerary once for the film, standalone tour and Blender."""

import hashlib
import json
import math
import struct
import wave

from city_editorial import SERIES_SUBJECTS, check_forbidden_mentions, check_series_subjects, compact, cue_index
from city_scale import measure


def intro_at(shots):
    i = next((i for i, s in enumerate(shots) if s.get('map') == 'intro'), -1)
    if i < 0 or any(s.get('role') != 'memory' for s in shots[:i]):
        raise ValueError('首镜需要全国地图；有作者开场时显式标记 role: memory')
    return i


def frame(t, fps):
    return math.ceil(t * fps - 1e-8)


def credit_tracks(credits, shots, fps):
    """Replay the source camera behind the roll, including the outgoing dissolve."""
    cards = (credits or {}).get('cards', [])
    if not cards:
        return
    tracks = {s['roamPoster']: i for i, s in enumerate(shots) if s.get('roam') and s.get('roamPoster')}
    for i, card in enumerate(cards):
        if card['file'] not in tracks:
            continue
        credits['dissolve'] = .65
        start = credits['start'] + i * credits['secondsPerCard']
        stop = min(credits['end'], start + credits['secondsPerCard'] + credits['dissolve'])
        first = frame(start, fps)
        card.update(video=f'credits-{i}.mp4', shot=tracks[card['file']], first=first,
                    frames=frame(stop, fps) - first)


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


def check_stills(plan):
    if type(plan.get('allow_stills', False)) is not bool:
        raise ValueError('allow_stills 请用 true 或 false')
    if plan.get('scope', 'full') == 'full' and not plan.get('allow_stills') and any(
        'image' in s for s in plan['shots']
    ):
        raise ValueError('完整三维漫游默认使用三维场景，请将图片镜头换成模型；明确要求实拍图版时设 allow_stills')


def prepare(plan, starts, fps):
    """Expand an authored 3-object match cut, ending exactly on the next cue."""
    raw = plan['shots']
    i = intro_at(raw)
    full = plan.get('scope', 'full') == 'full'
    check_stills(plan)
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
        guides = plan.get('match_arcs')
        if guides is None and full and plan.get('intro_style', 'relief') == 'relief' and any('cue' in s for s in cut):
            raise ValueError('分句式三维开场需要用 match_arcs 指定两处交接弧')
        if guides is not None:
            if not isinstance(guides, list) or len(guides) != 2:
                raise ValueError('match_arcs 应给出两个相邻实物的交接弧')
            for arc in guides:
                if (not isinstance(arc, list) or len(arc) != 3 or
                        not all(type(n) in (int, float) and math.isfinite(n) for n in arc) or
                        not (0 < arc[0] < 640 and 0 < arc[1] < arc[2] < 720 and arc[2]-arc[1] <= arc[0])):
                    raise ValueError('交接弧须为画面内的 [半宽, 弧顶高度坐标, 两端高度坐标]')

        def time(s):
            return starts[s['cue']] if 'cue' in s else s['start']

        end = frame(time(raw[i + 1]), fps)
        # Spoken contour changes must meet the corresponding cut, not a guessed reading rate.
        if any('cue' in view for view in cut):
            if not all(view.get('cue') in starts for view in cut):
                raise ValueError('轮廓转场的三镜需要各自有效的口播 cue')
            boundaries = [frame(time(view), fps) for view in cut] + [end]
        else:
            # Older projects used fixed frame counts, scaled cumulatively to avoid drift.
            boundaries = [round(n * fps / 24) for n in (0, 37, 71, 109)]
        lengths = [b - a for a, b in zip(boundaries, boundaries[1:])]
        pos = end - sum(lengths)
        if min(lengths) < 2:
            raise ValueError('轮廓转场的三镜须按旁白顺序排列，并早于后续镜头')
        if pos - frame(time(raw[i]), fps) < 3 * fps:
            raise ValueError('形状转场前请给全国地图留足 3 秒，并核对征集句落点')
        expanded = []
        for j, (view, length) in enumerate(zip(cut, lengths)):
            if any(k in view for k in ('start', 'video', 'map', 'image')):
                raise ValueError('match_cut 请用三处口播 cue 或按原版帧长倒推')
            item = dict(view, start=pos / fps, role='match', transition='cut', section='轮廓衔接')
            item.pop('cue', None)
            if guides is not None:
                item['arcIn'] = 'flight' if j == 0 else guides[j-1]
                if j < 2:
                    item['arcOut'] = guides[j]
            expanded.append(item)
            pos += length
        raw[i + 1 : i + 1] = expanded


def flight_settings(plan, opening, starts):
    """Only pass display data and shot-relative timing to the offline player."""
    settings = plan.get('flight', {})
    if not isinstance(settings, dict):
        raise ValueError('flight 应为包含栏目和飞行口播配置的对象')
    values = dict(seriesTitle='城市介绍系列片', seal='', originEn='')
    for key, default in values.items():
        text = settings.get(key, default)
        if not isinstance(text, str) or len(text) > (4 if key == 'seal' else 32):
            raise ValueError('请检查飞行地图文字 ' + key)
        values[key] = text
    if 'cue' in settings:
        t = starts.get(settings['cue'])
        if t is None or not opening['start'] <= t < opening['end']:
            raise ValueError('flight.cue 需要落在全国地图内')
        values['depart'] = (t - opening['start']) / (opening['end'] - opening['start'])
    return values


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


def glb_id(src):
    with src.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()[:16]


def source_glbs(assets):
    """Count supplied geometry once, before the street and district maps are baked."""
    unique = {}
    street = None
    for src, target in assets.items():
        if target == 'street.glb':
            street = src
        elif target.startswith(('detail-', 'site-')) and target.endswith('.glb'):
            # Both offline filenames already carry the same content ID.
            key = (src.stat().st_size, target.partition('-')[2].removesuffix('.glb'))
            unique.setdefault(key, src.name)
    if street is not None:
        size = street.stat().st_size
        # The fixed street filename has no hash. Read it only for a possible copy.
        digest = glb_id(street) if any(n == size for n, _ in unique) else None
        unique[size, digest] = street.name
    items = [dict(name=name, bytes=size) for (size, _), name in unique.items()]
    items.sort(key=lambda item: (-item['bytes'], item['name']))
    return dict(unique_files=len(items), unique_bytes=sum(item['bytes'] for item in items),
                largest=items[:5], generated_street_excluded=street is None)


def attach(entry, shot, base, assets, starts, fps):
    src = (base / entry['model']).resolve(strict=True)
    glb = read_glb(src)
    if 'height_check' in entry:
        shot['height_check'] = measure(src, glb, entry['height_check'])
    if src not in assets:
        assets[src] = 'detail-' + glb_id(src) + '.glb'
    shot['model'] = assets[src]
    attach_camera(entry, shot, starts, fps)
    if 'featured_view' in entry:
        view = entry['featured_view']
        if not isinstance(view, dict) or not isinstance(view.get('label'), str) or not 1 <= len(view['label'].strip()) <= 10:
            raise ValueError('featured_view 需要 1–10 字的入口名')
        if entry.get('role') in ('overview', 'match') or not isinstance(view.get('poses'), list) or len(view['poses']) != 2:
            raise ValueError('featured_view 需要地标或场景的两个机位')
        attach_camera(dict(poses=view['poses']), {}, starts, fps)
        shot['featuredView'] = dict(label=view['label'].strip(), poses=view['poses'])
    if 'tabletop' in entry:
        if type(entry['tabletop']) is not bool:
            raise ValueError('tabletop 需要布尔值')
        shot['tabletop'] = entry['tabletop']
    if 'outdoor' in entry and type(entry['outdoor']) is not bool:
        raise ValueError('outdoor 需要布尔值')
    if entry.get('outdoor') or 'water_y' in entry:
        if not shot['poses']:
            raise ValueError('室外光影需要明确的起止机位')
        shot['outdoor'] = True
    if 'water_y' in entry:
        level = entry['water_y']
        if type(level) not in (int, float) or not math.isfinite(level):
            raise ValueError('water_y 需要模型中水面的实际 Y 坐标')
        shot['water_y'] = level
    for field in ('arcIn', 'arcOut'):
        if entry.get('role') == 'match' and field in entry:
            shot[field] = entry[field]
    if entry.get('role') == 'match' and not shot['poses']:
        shot['autoMatch'] = True
    if entry.get('labelEn'):
        shot['labelEn'] = entry['labelEn']
    if glb.get('animations'):
        shot['animated'] = True


def attach_camera(entry, shot, starts, fps):
    shot['views'] = entry.get('views', [])
    shot['poses'] = entry.get('poses', [])
    if not isinstance(shot['poses'], list) or len(shot['poses']) not in (0, 2):
        raise ValueError('poses 须为起止两个相机位姿')
    if not isinstance(shot['views'], list):
        raise ValueError('views 须为相机位姿列表')
    moves = entry.get('moves', [])
    if not isinstance(moves, list):
        raise ValueError('moves 须为机位列表')
    if moves:
        if (
            not shot['poses']
            or not all(isinstance(m, dict) and isinstance(m.get('cue'), str)
                       and m['cue'] in starts and 'pose' in m for m in moves)
        ):
            raise ValueError('镜头中途的机位 moves 必须有首尾 poses，每项用 cue 和 pose 对准旁白')
        shot['moves'] = [dict(frame=frame(starts[m['cue']], fps), pose=m['pose']) for m in moves]
    for pose in [*shot['poses'], *shot['views'], *[m['pose'] for m in moves]]:
        if (
            not isinstance(pose, list)
            or len(pose) != 6
            or not all(type(x) in (int, float) and math.isfinite(x) for x in pose)
            or pose[-1] <= 0
        ):
            raise ValueError('相机 [目标x,y,z,方位角,俯仰角,距离] 无效')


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
        if full:
            check_series_subjects(plan, cues, ids)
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


def street_models(spec, directory, terrain, assets):
    sites = spec.get('street_models', [])
    if not isinstance(sites, list) or (sites and spec.get('city_glb')):
        raise ValueError('street_models 用于地形生成的街区，外部 city_glb 应自行放入地标')
    result = []
    for site in sites:
        if not isinstance(site, dict) or not site.get('label') or not site.get('model') or not site.get('credit'):
            raise ValueError('街区地标需要 label、model 和 credit')
        xz, scale, yaw = site.get('xz'), site.get('scale'), site.get('yaw', 0)
        if (not isinstance(xz, list) or len(xz) != 2
                or not all(type(v) in (int, float) and math.isfinite(v) for v in [*xz, scale, yaw])
                or not (0 <= xz[0] <= terrain['w'] and 0 <= xz[1] <= terrain['h'] and scale > 0)):
            raise ValueError('请核对街区地标 xz、scale 和 yaw 及其在实际地形内的位置')
        src = (directory / site['model']).resolve(strict=True)
        doc = read_glb(src)
        item = dict(label=site['label'], xz=xz, scale=scale, yaw=yaw)
        if 'clearance_m' in site:
            radius = site['clearance_m']
            if type(radius) not in (int, float) or not math.isfinite(radius) or radius < 0:
                raise ValueError('街区地标 clearance_m 需要非负半径')
            item['clearance_m'] = radius
        if 'height_check' in site:
            unit = terrain.get('metresPerUnit', 1 if spec.get('metric') else 5)
            item['height_check'] = measure(src, doc, site['height_check'], scale * unit)
        if src not in assets:
            assets[src] = 'site-' + glb_id(src) + '.glb'
        result.append(dict(item, file=assets[src]))
    return result


def join_next(shot, following, sites, match, height):
    """Land on the same facade, with the same lens, across two coordinate systems."""
    if not isinstance(match, dict) or match.keys() - {'label', 'origin'}:
        raise ValueError('join_next 需要街区地标 label 和近景中的基点 origin')
    found = [s for s in sites if s['label'] == match.get('label')]
    if len(found) != 1:
        raise ValueError('join_next 需要唯一的街区地标')
    if (shot.get('model') or not shot.get('poses') or not following.get('model')
            or following.get('region') or not following.get('poses')):
        raise ValueError('join_next 需要街区和相邻地标近景各自的起止机位')
    origin = match.get('origin', [0, 0, 0])
    if (not isinstance(origin, list) or len(origin) != 3
            or not all(type(n) in (int, float) and math.isfinite(n) for n in origin)):
        raise ValueError('join_next.origin 须为近景中地标底部的 [x,y,z]')
    site = found[0]
    a, k = site['yaw'], site['scale']
    x, z = site['xz']
    target = following['poses'][0]
    u, v, w = (k * (n - ref) for n, ref in zip(target[:3], origin))
    previous = shot['moves'][-1]['pose'] if shot.get('moves') else shot['poses'][0]
    yaw = previous[3] + math.remainder(a + target[3] - previous[3], math.tau)
    end = [x + u*math.cos(a) + w*math.sin(a), height(x, z) + v,
           z - u*math.sin(a) + w*math.cos(a), yaw, target[4], target[5]*k]
    shot['poses'] = [shot['poses'][0], end]
    return dict(label=site['label'], origin=origin, pose=end)


def compile_roam(plan, spec, model, shots, config, base, assets, report, fps, cues):
    if sum('featuredView' in s for s in shots) > 1:
        raise ValueError('城区全景只需一个 featured_view 入口')
    overviews = [s for s in shots if s.get('role') == 'overview']
    if len(overviews) > 1:
        raise ValueError('进城全景只需一个镜头')
    if overviews:
        overview = overviews[0]
        if (not overview.get('model') or overview.get('region')
                or (overview['model'] != 'street.glb' and not overview.get('poses'))):
            raise ValueError('进城全景需要街区或有明确起止机位的城区模型')
        if overview['start'] >= model['stops'][0]['start']:
            raise ValueError('进城全景应在首站之前')
        if overview['model'] == 'street.glb':
            overview['credit'] = model['attribution']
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
    if type(spec.get('film_view_switch', True)) is not bool:
        raise ValueError('film_view_switch 需要布尔值')
    city = config['series'][-1]
    t = model['terrain']
    if 'streetscape' in t and type(t['streetscape']) is not bool:
        raise ValueError('地形 streetscape 需要布尔值')
    model['streetModels'] = street_models(spec, (base / plan.get('route3d', '路线模型.json')).parent, t, assets)
    for site in spec.get('street_models', []):
        model['attribution'] += ' · ' + site['label'] + ' ' + site['credit']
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
    joins = []
    for i, (shot, entry) in enumerate(zip(shots, plan['shots'])):
        shot['first'], shot['last'] = frame(shot['start'], fps), frame(shot['end'], fps)
        if 'join_next' in entry:
            if entry.get('map') != 'local' or i + 1 == len(shots):
                raise ValueError('join_next 只能用于地标近景之前的 map: local')
            landing = join_next(shot, shots[i+1], model['streetModels'], entry['join_next'], height)
            shot['joinedSite'] = landing['label']
            joins.append(dict(frame=shot['last'] - 1, **landing))
        if 'cycles' in entry:
            from city_cycles import settings

            if not entry.get('model') or entry.get('role') == 'match' or not shot.get('poses'):
                raise ValueError('cycles 需要独立 GLB 场景及明确的起止机位')
            shot['cycles'] = settings(entry['cycles'])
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
            *SERIES_SUBJECTS,
            '本地企业与产品',
            '本地名片',
            *(k for k in report['coverage'] if k in ('绘画', '绘画与工艺', '地方工艺')),
            *report.get('links', {}),
        )
        report['spoken_on_route'] = {
            topic: narrated_footage(topic, report['coverage'][topic], cues, shots) for topic in topics
        }
        for topic, (_, fields) in SERIES_SUBJECTS.items():
            span = report['coverage'][topic]
            report['spoken_on_route'][topic]['mentions'] = {
                key: narrated_footage(topic, dict(span, detail=plan['coverage'][topic][key]), cues, shots)
                for key in fields
            }
    names = [*labels, city['name'], city.get('nameEn', '')]
    if model['network']:
        names.extend(r['name'] for r in model['network']['roads'] if r.get('name'))
    names.extend(s['labelEn'] for s in shots if s.get('labelEn'))
    names.extend(s['featuredView']['label'] for s in shots if s.get('featuredView'))
    screen(plan, names)
    report['rights'] = rights_review(plan['shots'] + spec.get('street_models', []))
    landmarks = []
    for mark in model['annotations']['landmarks']:
        x, z = mark['xz']
        landmarks.append(dict(name=mark['name'], xz=[x + ox, z + oz], y=height(x, z)))
    report['roam'] = dict(
        legs=len(stops) - 1,
        street_models=len(model['streetModels']),
        source_glbs=source_glbs(assets),
        site_joins=joins,
        height_checks=[
            dict(label=item['label'], **item['height_check'])
            for item in [*model['streetModels'], *shots] if 'height_check' in item
        ],
        cycles_shots=sum(bool(s.get('cycles')) for s in shots),
        cycles_frames=sum(s['last'] - s['first'] for s in shots if s.get('cycles')),
        frames=total,
        models=len(set(s['model'] for s in shots if 'model' in s and not s.get('region') and s.get('role') != 'overview')),
        overview=bool(overviews),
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
        **({'filmViewSwitch': False} if spec.get('film_view_switch') is False else {}),
        width=t['w'],
        height=t['h'],
        landmarks=landmarks,
        attribution=model['attribution'],
        origin=origin,
        metric=bool(spec.get('metric')),
        metresPerUnit=t.get('metresPerUnit', 1 if spec.get('metric') else 5),
        region=bool(overviews) or any(s.get('region') for s in shots),
    )
