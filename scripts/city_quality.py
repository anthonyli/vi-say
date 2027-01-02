# SPDX-License-Identifier: Apache-2.0
"""Read back a full city HTML and prepare a version-bound screening log."""
from hashlib import sha256
import io
import json
import math
from mmap import ACCESS_READ, mmap
from pathlib import Path
import re
import tempfile
import wave

from city_extract import DATA, MAX_GLB, block, directory, restore
from city_quality_regions import inspect_regions
from city_roam import frame


PROMPTS = {
    '认城': '开头让人想追什么问题？关掉地名后，从高处到街口靠什么辨认方向？',
    '实物': '对照哪份本城资料？转身和推近后，哪处比例、材质或用法看得清？',
    '往事': '沿途什么痕迹引出哪件事？它改变了什么？据什么查证？',
    '人物': '谁和这里有什么关系，做了什么，在哪能看到影响？依据是什么？',
    '吃食': '跟谁在何处怎样做、怎样吃？哪份当地记录支持这个细节？',
    '回望': '今天的人怎样生活？走完再看起点，能怎样回答开头的问题？',
    '画面': '在哪些转弯、跨区、近景或翻页处连播和逐帧看了什么？修后怎样？',
    '试听': '断网在什么环境试听了哪些专名？中英字幕、换气和进度是否相合？',
    '操控': '拖时间线、选章节、进全景再回影片时，位置和播放状态怎样变化？',
}


def words(value):
    return isinstance(value, str) and bool(value.strip())


def check_timing(doc, errors):
    fps, duration = doc['fps'], doc['duration']
    if not all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in (fps, duration)):
        raise ValueError('帧率或片长无效')
    captions, chapters = doc['captions'], doc['live']['chapters']
    if not captions or any(not (0 <= c['start'] < c['end'] <= duration and words(c.get('text'))
                               and words(c.get('en'))) for c in captions) or any(
            a['start'] >= b['start'] for a, b in zip(captions, captions[1:])):
        errors.append('按时间核对中英文字幕，补齐缺句、乱序或越界的时间')
    if not chapters or chapters[0][0] != 0 or any(
            not (0 <= at < duration and words(title)) for at, title in chapters) or any(
            a[0] >= b[0] for a, b in zip(chapters, chapters[1:])):
        errors.append('章节应从零开始，逐段可定位')
    last = 0
    for shot in doc['shots']:
        if (shot['first'] != last or type(shot['last']) is not int
                or not last < shot['last'] <= math.ceil(fps * duration)):
            errors.append(f'第 {last} 帧附近镜头有空隙、重叠或越界')
            break
        last = shot['last']
    if captions and last + 1 < captions[-1]['end'] * fps:
        errors.append('旁白还没结束，沿途镜头已放完')


def journey(doc, models, errors):
    """Produce actual locations, directions and spoken entrances, in playback order."""
    shots, stops, captions = doc['shots'], doc['routeStops'], doc['captions']
    intro = doc['introIndex']
    opening = shots[intro:intro + 5]
    if (intro < 0 or len(opening) != 5 or opening[0]['kind'] != 'map' or not opening[0].get('relief')
            or [s.get('role') for s in opening[1:]] != ['match'] * 3 + ['overview']
            or len({models.get(s.get('model')) for s in opening[1:4]} - {None}) != 3):
        errors.append('核对进城顺序和内容，地形定位、三件不同实物、城区全景')
    if len({(s['lat'], s['lon']) for s in stops}) < 2:
        errors.append('至少要从一个真实落点走到另一个地点')
    if not doc['live'].get('vistas') or not all(
            words(v.get('label')) and len(v.get('pose', [])) == 6 and v['pose'][-1] > 0
            and all(math.isfinite(x) for x in v['pose']) for v in doc['live']['vistas']):
        errors.append('缺少可转身观察的全景机位')
    route = []
    for i, stop in enumerate(stops):
        start, end, label = stop['first'], stop['last'], stop['label']
        arrivals = [s for s in shots if s.get('station') == i and s['kind'] == 'route']
        if (not words(label) or not arrivals or arrivals[0]['first'] != start or not start < end
                or (i and stops[i-1]['last'] != start) or end > shots[-1]['last'] or not stop.get('path')
                or not -90 <= stop['lat'] <= 90 or not -180 <= stop['lon'] <= 180):
            errors.append(f'第 {i+1} 站的地名、来路或落点与镜头不符')
        lines = [c['text'] for c in captions if start <= frame(c['start'], doc['fps']) < end]
        if not lines:
            errors.append(f'{label} 没有可听的到站讲解')
        close = [dict(label=s['featuredView']['label'], frame=s['first'])
                 for s in shots if s.get('featuredView') and s.get('station') == i
                 and start <= s['first'] < end and s.get('model') in models]
        route.append(dict(origin=stops[i-1]['label'] if i else '城区全景', label=label,
                          frame=start, endFrame=end, firstLine=lines[0] if lines else '',
                          lastLine=lines[-1] if lines else '', details=close))
    if not any(s['details'] for s in route):
        errors.append('沿途缺少可以切入观察的本地实物或地标近景')
    return route


def bookends(doc):
    """Give the reviewer the words and objects to revisit after the walk."""
    captions = doc['captions']
    if not captions:
        return {}
    def cue(row):
        return dict(frame=frame(row['start'], doc['fps']), text=row['text'])
    return dict(opening=cue(captions[0]), closing=cue(captions[-1]),
                objects=[dict(frame=s['first'], label=s.get('label', ''))
                         for s in doc['shots'] if s.get('role') == 'match'])


def check_audio(data, duration, fps):
    with wave.open(io.BytesIO(data), 'rb') as stream:
        width, rate, count = stream.getsampwidth(), stream.getframerate(), stream.getnframes()
        pcm = stream.readframes(count)
        if (len(pcm) != count * width * stream.getnchannels()
                or abs(count / rate - duration) > 1 / fps):
            raise ValueError('声音不完整或与时间线长度不符')
        if not pcm.strip(b'\x80' if width == 1 else b'\0'):
            raise ValueError('音轨全程静音')


def check_assets(page, doc, store, spans):
    files, blocks = store['files'], store['blocks']
    needed = {'audio', 'street.glb', 'terrain-grid', 'terrain-texture'}
    for field, keys in {'reader': ['reader'], 'sky': ['sky-day', 'sky-night'],
                        'shadow': ['city-shadow'], 'glow': ['city-glow'], 'lights': ['city-lamps'],
                        'atlas': ['atlas-base', 'atlas-focus'], 'suburb': ['suburb-grid', 'suburb-texture']}.items():
        if doc['live'].get(field):
            needed.update(keys)
    needed.update(s['model'] for s in doc['shots'] if s.get('model') and not s.get('region'))
    if missing := needed - files.keys():
        raise ValueError('缺少离线资源 ' + '、'.join(sorted(missing)))
    if set(spans) != set(range(len(blocks))):
        raise ValueError('内嵌资源编号与目录不符')
    models, budget = {}, 4 * MAX_GLB
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'view.glb'
        for name, row in files.items():
            size = row['size']
            if type(size) is not int or not 0 < size <= min(MAX_GLB, budget):
                raise ValueError('资源大小异常 ' + name)
            budget -= size
            if name.endswith('.glb'):
                models[name] = restore(page, blocks, spans, row, path)
                path.unlink()
            else:
                data = block(page, blocks, spans, row['block'], size)
                if len(data) != size:
                    raise ValueError('资源长度不符 ' + name)
                if name == 'audio':
                    check_audio(data, doc['duration'], doc['fps'])
                if name in ('terrain-grid', 'suburb-grid'):
                    grid = doc['live'][name.split('-')[0]]
                    if size != grid['gw'] * grid['gh'] * 2:
                        raise ValueError('地形高程与网格尺寸不符 ' + name)
    return models


def review_log(report, supplied):
    """Require concrete notes, without claiming that free text proves artistic merit."""
    def entry(frame=None):
        return dict(frame=frame, note='')

    expected = dict(html_sha256=report['html_sha256'],
                    observations={key: entry() for key in PROMPTS},
                    route={str(i): entry(s['frame']) for i, s in enumerate(report['route'], 1)},
                    districts={d['id']: entry(d['frame']) for d in report['districts']})
    report['review'] = expected
    if supplied is None:
        return
    supplied = supplied.get('quality', supplied)
    supplied = supplied.get('review', supplied)
    if supplied.get('html_sha256') != expected['html_sha256']:
        report['errors'].append('看样记录与当前 HTML 版本不符，请按本版重新检查')
        return
    seen = set()
    for group in ('observations', 'route', 'districts'):
        for key, ref in expected[group].items():
            value = supplied.get(group, {}).get(key, {})
            at, note = value.get('frame'), value.get('note')
            short = re.sub(r'[\W_]', '', note).lower() if words(note) else ''
            if (type(at) is not int or not 0 <= at < report['metrics']['frames']
                    or ref['frame'] is not None and ref['frame'] != at):
                report['errors'].append(f'{group} {key} 核对本版实际帧号')
            if not short or short in seen or short in ('ok', 'pass', '通过', '正常', '无问题', '已检查', '合格'):
                report['errors'].append(f'{group} {key} 需单独记录该处实看或实听的细节')
            seen.add(short)
            ref.update(frame=at, note=note)


def inspect_html(html, review=None):
    """Do not run supplied HTML, fetch URLs or consult the producer's project."""
    errors = []
    report = dict(status='blocked', errors=errors, metrics={}, route=[], districts=[], review={})
    try:
        with html.open('rb') as stream, mmap(stream.fileno(), 0, access=ACCESS_READ) as page:
            doc, store, spans = directory(page)
            report['html_sha256'] = sha256(page).hexdigest()
            head = page[:page.find(DATA)]
            if not page[-128:].rstrip().endswith(b'</html>'):
                errors.append('文件尾部不完整，请重新导出播放器')
            for name in ('timeline', 'screen-play', 'captions', 'subtitles', 'tour', 'back-film', 'listen-area'):
                if f'id="{name}"'.encode() not in head:
                    errors.append('缺少播放器控件 ' + name)
            if b"default-src 'none'" not in head or re.search(rb'<(?:script|video|audio|img)\b[^>]*\bsrc=', head, re.I):
                errors.append('检查单文件播放器的离线策略与外链')
            if doc.get('scope') != 'full':
                errors.append('街区试镜和节选不能按完整城市片交付')
            check_timing(doc, errors)
            models = check_assets(page, doc, store, spans)
            regions = inspect_regions(doc)
            errors.extend(regions['errors'])
            report.update(title=doc['title'], bookends=bookends(doc), route=journey(doc, models, errors),
                          districts=regions['checks'], prompts=PROMPTS,
                          metrics=dict(fps=doc['fps'], frames=frame(doc['duration'], doc['fps']),
                                       shots=len(doc['shots']), models=len(models), stops=len(doc['routeStops']),
                                       chapters=len(doc['live']['chapters']), captions=len(doc['captions']),
                                       **regions['metrics']))
            review_log(report, review)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, EOFError,
            wave.Error, OverflowError, ZeroDivisionError) as exc:
        errors.append(f'城市 HTML 或看样记录无法核对，{exc}')
    if not errors:
        report['status'] = 'needs_review' if review is None else 'reviewed'
    return report


def run(args):
    notes = json.loads(args.review.read_text(encoding='utf-8')) if args.review else None
    report = inspect_html(args.html, notes)
    data = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if args.report:
        with args.report.open('x', encoding='utf-8') as stream:
            stream.write(data + '\n')
    print(data)
    if report['errors'] or args.handoff and report['status'] != 'reviewed':
        raise SystemExit(1)
