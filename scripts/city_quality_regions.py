# SPDX-License-Identifier: Apache-2.0
"""Check a full tour's district buttons against its map, spoken cues and player clock."""
import math
import re
import unicodedata
from urllib.parse import urlsplit

from city_roam import frame


def _text(value):
    return value.strip() if isinstance(value, str) else ''


def _object(value):
    return value if isinstance(value, dict) else {}


def _rows(value):
    return value if isinstance(value, list) else []


def _code(value):
    return str(value) if type(value) in (str, int) and str(value).strip() else ''


def _source_link(url):
    try:
        parsed = urlsplit(url)
        return (url.startswith('https://') and parsed.hostname and parsed.username is None
                and not re.search(r'[\s\\]', url) and parsed.port != 0)
    except ValueError:
        return False


def _point(p):
    return (isinstance(p, list) and len(p) == 2 and all(type(v) in (int, float) for v in p)
            and -180 <= p[0] <= 180 and -90 <= p[1] <= 90)


def _bounds(paths):
    """Accept closed and open rings, including islands. Ignore changes in tessellation."""
    if not isinstance(paths, list) or not paths:
        return None
    for ring in paths:
        if not isinstance(ring, list) or len(ring) < 3 or not all(map(_point, ring)):
            return None
        x, y = ring[0]
        area = sum((a-x)*(d-y) - (b-y)*(c-x) for (a, b), (c, d) in zip(ring, ring[1:]))
        if not area:
            return None
    xs, ys = zip(*(point for ring in paths for point in ring))
    return min(xs), min(ys), max(xs), max(ys)


def _boundaries(props, errors):
    """Count actual map features, so omitting a district from both menus cannot pass."""
    data = _object(_object(props.get('map')).get('districts'))
    areas = {}
    for feature in map(_object, _rows(data.get('features'))):
        properties = _object(feature.get('properties'))
        code = _code(properties.get('adcode'))
        if not code or code in areas:
            errors.append('地图区划编号缺失或重复 ' + code)
            continue
        geo = _object(feature.get('geometry'))
        paths = geo.get('coordinates')
        if geo.get('type') == 'MultiPolygon':
            paths = [ring for poly in _rows(paths) for ring in _rows(poly)]
        elif geo.get('type') != 'Polygon':
            paths = None
        areas[code] = _bounds(paths)
        if not areas[code]:
            errors.append('请核对地图区县边界 ' + code)
    if not areas:
        errors.append('缺少可核对的地图区县边界')
    return areas


def _body_key(text, name):
    def compact(s):
        return ''.join(ch for ch in unicodedata.normalize('NFKC', s).casefold() if ch.isalnum())
    # A shared source is fine. Replacing the district label on a reused paragraph is not.
    return compact(text).replace(compact(name), '')


def inspect_regions(props):
    """Return findings and a button-order listening sheet. Never infer editorial approval."""
    errors, checks = [], []
    props = _object(props)
    live = _object(props.get('live'))
    groups = _rows(live.get('districts'))
    stories = {str(k): v for k, v in _object(live.get('districtStories')).items()}
    areas = _boundaries(props, errors)
    fps, duration = props.get('fps'), props.get('duration')
    if not (all(type(t) in (int, float) and t > 0 for t in (fps, duration))
            and math.isfinite(duration * fps)):
        return dict(errors=errors + ['无法按片长和帧率核对区县跳听'],
                    metrics=dict(districts=len(groups), district_stories=len(stories), district_jumps=0), checks=[])
    last = frame(duration, fps)
    cues = {}
    for cue in map(_object, _rows(props.get('captions'))):
        start, end = cue.get('start'), cue.get('end')
        if (all(type(t) in (int, float) for t in (start, end)) and 0 <= start < end <= duration
                and _text(cue.get('text'))):
            cues[frame(start, fps)] = (frame(end, fps), cue['text'])
    regions = [s for s in map(_object, _rows(props.get('shots'))) if s.get('region')
               and type(s.get('first')) is int and type(s.get('last')) is int]
    seen, bodies, spans = set(), {}, []
    for i, group in enumerate(map(_object, groups)):
        code, name = _code(group.get('id')), _text(group.get('name'))
        if not code or not name or code in seen:
            errors.append('区域按钮名称或编号缺失，或编号重复 ' + code)
            continue
        seen.add(code)
        bounds = _bounds(group.get('paths'))
        area = areas.get(code)
        if not area or not bounds or not _point(group.get('point')):
            errors.append(f'{name} 的区域按钮缺少对应市域轮廓或标注点，请核对编号 {code}')
        elif any(bounds[i+2] <= area[i] or area[i+2] <= bounds[i] for i in (0, 1)):
            errors.append(f'{name} 的区域按钮轮廓与地图边界不相交')
        story = stories.get(code)
        if not isinstance(story, dict):
            errors.append(f'{name} 缺少独立讲解，请在对应口播句登记 area 和 through')
            continue
        title, body, source, url = (_text(story.get(k)) for k in ('title', 'body', 'source', 'url'))
        key = _body_key(body, name)
        if not title or not key or not source or not _source_link(url):
            errors.append(f'{name} 需要讲解标题、正文、来源及有效的 HTTPS 链接')
        elif key in bodies:
            errors.append(f'{name} 与{bodies[key]}重复使用同一段区县讲解')
        else:
            bodies[key] = name
        start, end = story.get('frame'), story.get('endFrame')
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= last:
            errors.append(f'{name} 跳听起止帧无效，请核对 area 和 through')
            continue
        # Historic tours end on the next sentence's first frame. New tours may
        # instead end on the last spoken sentence's exclusive end frame.
        if start not in cues or any(s < end < e for s, (e, _) in cues.items()):
            errors.append(f'{name} 的跳听应从一句口播开头开始，高亮结束时不能截断口播')
            continue
        # An active district map shot takes precedence over story highlighting.
        if any(s['first'] <= start < s['last'] and s.get('district') not in (None, i) for s in regions):
            errors.append(f'{name} 的跳听首帧高亮了另一个区县，请核对镜头编号和起句')
        spans.append((start, end, name))
        checks.append(dict(id=code, name=name, title=title, frame=start, endFrame=end,
                           firstLine=cues[start][1], source=source, url=url))
    if not seen:
        errors.append('缺少可切换的区县按钮')
    for code in sorted(areas.keys() - seen):
        errors.append('地图区县缺少切换按钮 ' + code)
    for code in sorted(stories.keys() - seen):
        errors.append('区县讲解没有对应按钮 ' + code)
    # live-player selects the first matching active district. Adjacent spans
    # are allowed, overlapping ones can hide the other district's highlight.
    spans.sort()
    for (_, end, a), (start, _, b) in zip(spans, spans[1:]):
        if start < end:
            errors.append(f'{a} 与{b}的讲解高亮区间重叠，请分开跳听起点和结束帧')
    metrics = dict(districts=len(seen), district_stories=len(stories),
                   district_jumps=len({start for start, _, _ in spans}))
    return dict(errors=errors, metrics=metrics, checks=checks)
