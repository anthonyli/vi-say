# SPDX-License-Identifier: Apache-2.0
"""A local, frame-aligned A/B viewer over two immutable city edits, without re-encoding."""

import json
import os
from pathlib import Path
from urllib.parse import quote

from preview_versions import file_hash, selected_city_version

TEMPLATE = Path(__file__).resolve().parents[1] / 'assets/city-story/compare.html'


class Edition:
    def __init__(self, directory, paired=False):
        directory = Path(directory)
        nested = paired and directory.name == '三维漫游'
        self.version = selected_city_version(directory.parent if nested else directory)
        self.path = self.version
        if nested or (paired and not (self.version / 'city-edition.json').is_file()):
            self.path = self.version / '三维漫游'
        manifest = self.path / 'city-edition.json'
        if self.path.is_symlink() or manifest.is_symlink() or not manifest.is_file():
            raise ValueError(f'请选择已封存的 vN 或 vN/三维漫游 目录 {self.path}')
        self.hashes = json.loads(manifest.read_text(encoding='utf-8')).get('hashes')
        if not isinstance(self.hashes, dict):
            raise ValueError('城市版本清单缺少文件哈希')
        self.verified = set()
        timeline = self.checked('timeline.js').read_text(encoding='utf-8-sig')
        # Parse only data, without evaluating either project's JavaScript.
        self.doc = json.loads(timeline.partition('=')[2].strip().rstrip(';'))
        self.props = self.doc['props']
        mapping = self.props.get('map') or {}
        self.city = mapping.get('currentId') or (self.props.get('city') if paired else None)
        if not self.city:
            raise ValueError('未识别城市，旧版三维漫游请用 --pairs 指定同类镜头')
        self.name = next((s['name'] for s in mapping.get('series', []) if s.get('name')
                          and str(s.get('id')) == str(self.city)), self.props.get('city') or str(self.city))
        self.fps = self.props['fps']
        self.shots = self.props['shots']
        if type(self.fps) is not int or self.fps <= 0:
            raise ValueError('前审的帧率无效')

    def checked(self, name):
        target = self.path / name
        if name not in self.verified:
            # Only ordinary numbered previews may resolve media links into
            # the project's immutable shared pool. Archives are self-contained.
            shared = self.version.parent / '共享资源'
            real = target.resolve()
            shared_media = (self.path == self.version and name.startswith('media/') and
                            not shared.is_symlink() and real.is_relative_to(shared))
            if real != target and not shared_media:
                raise ValueError(f'前审文件路径无效 {name}')
            if name not in self.hashes or not target.is_file() or file_hash(target) != self.hashes[name]:
                raise ValueError(f'{self.path.name} 文件与版本清单不符 {name}')
            self.verified.add(name)
        return target

    def shot(self, frame):
        for shot in self.shots:
            if shot.get('first', -1) <= frame < shot.get('last', -1):
                return shot if shot.get('roam') and shot.get('kind') == 'video' else None
        return None

    def paired_shot(self, index):
        if type(index) is not int or not 0 <= index < len(self.shots):
            raise ValueError(f'{self.name} 镜头序号应为 0 到 {len(self.shots)-1} 的整数')
        shot = self.shots[index]
        # A legacy atlas can itself be an MP4. Require a 3D subject, not
        # just a video extension, to distinguish those opening shots.
        legacy = self.props.get('city') and (shot.get('orbit') or shot.get('model'))
        if (shot.get('kind') != 'video' or not (shot.get('roam') or legacy) or
                shot.get('role') in ('intro', 'flight', 'credits') or shot.get('id') in ('intro', 'atlas') or
                shot.get('national3d') or index == self.props.get('introIndex')):
            raise ValueError(f'{self.name} 第 {index} 镜缺少可比三维视频，请避开图版、片头地图与片尾')
        return shot

    def title(self, shot):
        if shot.get('label'):
            return shot['label']
        stops = self.props.get('routeStops', [])
        i = shot.get('station')
        if isinstance(i, int) and 0 <= i < len(stops):
            return stops[i]['label']
        return shot.get('section') or '街区'

    def track(self, shot, parent):
        filename = shot.get('file')
        if (not isinstance(filename, str) or Path(filename).name != filename or
                not filename.endswith('.mp4') or '\\' in filename or '\x00' in filename):
            raise ValueError('前审三维视频路径无效')
        first, last = shot.get('first'), shot.get('last')
        if type(first) is not int or type(last) is not int or not 0 <= first < last:
            raise ValueError(f'{self.name} 镜头帧范围无效')
        frames = shot.get('sourceFrames', last - first)
        if type(frames) is not int or frames <= 0 or shot.get('offset', 0) != 0:
            raise ValueError(f'{self.name} 三维镜头须从头播放，sourceFrames 应为正整数')
        source = self.checked('media/' + filename)
        link = Path(os.path.relpath(source, parent)).as_posix()
        track = dict(url=quote(link), first=first, last=last, fps=self.fps,
                     sourceFrames=frames, title=self.title(shot))
        if '城市全景.html' in self.hashes:
            tour = self.checked('城市全景.html')
            track['tour'] = quote(Path(os.path.relpath(tour, parent)).as_posix())
        return track

    def suggested(self):
        for shot in self.shots:
            if not shot.get('roam') or shot.get('kind') != 'video':
                continue
            if shot.get('joinedSite'):
                yield shot['last'] - 1
            elif shot.get('cycles') or shot.get('outdoor') or shot.get('role') == 'street-detail':
                yield (shot['first'] + shot['last']) // 2


def shared_cuts(a, b, parent, frames):
    cuts = []
    covered = set()
    for frame in frames if frames is not None else b.suggested():
        if type(frame) is not int or frame < 0:
            raise ValueError('帧号应为从 0 开始的整数')
        left, right = a.shot(frame), b.shot(frame)
        if left is None or right is None:
            if frames is None:
                continue
            raise ValueError(f'第 {frame} 帧缺少可比的三维视频')
        start = max(left['first'], right['first'])
        end = min(left['last'], right['last'])
        if (start, end) in covered:
            continue
        covered.add((start, end))
        cuts.append(dict(frame=frame, start=start, end=end, label=b.title(right),
                         before=a.track(left, parent), after=b.track(right, parent)))
    if not cuts:
        raise ValueError('没有共同的三维镜头，请用 --frames 指定要看的全片帧号')
    return cuts


def paired_cuts(a, b, parent, pairs):
    entries = json.loads(Path(pairs).read_text(encoding='utf-8-sig'))
    if not isinstance(entries, list) or not entries:
        raise ValueError('--pairs 需要非空的镜头配对列表')
    cuts = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get('label'), str) or not entry['label'].strip():
            raise ValueError('请为每组对照填写 label、reference 和 current')
        left, right = a.paired_shot(entry.get('reference')), b.paired_shot(entry.get('current'))
        before, after = a.track(left, parent), b.track(right, parent)
        cuts.append(dict(frame=after['first'], start=after['first'], end=after['last'],
                         label=entry['label'].strip(), before=before, after=after))
    return cuts


def compare(older, newer, output, frames=None, *, pairs=None):
    paired = pairs is not None
    if paired and frames is not None:
        raise ValueError('--pairs 与 --frames 请选择一项')
    a, b = Edition(older, paired), Edition(newer, paired)
    if a.path == b.path:
        raise ValueError('请选择两个不同版本')
    if not paired and (a.path.name == b.path.name or str(a.city) != str(b.city) or a.fps != b.fps):
        raise ValueError('请选择同一城市、帧率相同的两个不同编号前审，跨城市对照请指定 --pairs')
    if os.path.lexists(output):
        raise FileExistsError(output)
    target = Path(output).resolve()
    if target.suffix.lower() != '.html' or any(target.is_relative_to(e.version) for e in (a, b)):
        raise ValueError('请在两版前审外指定 HTML 路径')
    if os.path.lexists(target):
        raise FileExistsError(target)
    cuts = (paired_cuts(a, b, target.parent, pairs) if paired else
            shared_cuts(a, b, target.parent, frames))
    voice = 'media/narration.wav'
    aligned = not paired and bool(a.hashes.get(voice)) and a.hashes[voice] == b.hashes.get(voice)
    if aligned:
        a.checked(voice)
        b.checked(voice)
    versions = [f'{e.name} {e.version.name}' if paired else e.version.name for e in (a, b)]
    payload = dict(title='同类镜头对照' if paired else b.props['title'], fps=b.fps,
                   versions=versions, sameNarration=aligned, paired=paired, cuts=cuts)
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    html = TEMPLATE.read_text(encoding='utf-8').replace('/*CITY_COMPARISON*/', raw)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('x', encoding='utf-8') as handle:
        handle.write(html)
    return target



def series_pairs(selectors, shots, coverage):
    """Propose like-for-like takes, never reuse a previous city's timeline offsets."""
    if not isinstance(selectors, dict):
        raise ValueError('系列镜头参照的 shots 应按景别填写镜头序号')
    candidates = [(i, s) for i, s in enumerate(shots)
                  if s.get('roam') and not s.get('region') and s.get('kind') == 'video']
    matches = [i for i, s in candidates if s.get('role') == 'match']
    chosen = {f'实物{n}': i for n, i in enumerate(matches, 1)}
    for i, shot in candidates:
        if shot.get('role') == 'overview':
            chosen.setdefault('进城全景', i)
        if shot.get('station') is not None:
            if not shot.get('model'):
                chosen.setdefault('沿街落地', i)
            if shot.get('cycles') and shot.get('height_check'):
                chosen.setdefault('地标近景', i)
            if shot.get('featuredView'):
                chosen.setdefault('特色场景', i)
    for label in selectors:
        if label in chosen or label not in coverage:
            continue
        span = coverage[label]
        # Prefer a calibrated close-up, then a dedicated scene over a travelling shot.
        options = [(i, s) for i, s in candidates if s.get('station') is not None
                   and s['start'] < span['end'] and s['end'] > span['start']]
        if options:
            chosen[label] = max(options, key=lambda pair: (bool(pair[1].get('height_check')),
                                                            bool(pair[1].get('model'))))[0]
    return [dict(label=label, reference=n, current=chosen[label]) for label, n in selectors.items()
            if label in chosen]


def compare_series(config, current, parent, shots, coverage):
    """Write working comparison files outside the sealed preview and portable release."""
    reference = json.loads(config.read_text(encoding='utf-8-sig'))
    if not isinstance(reference, dict) or not isinstance(reference.get('edition'), str):
        raise ValueError('请核对系列镜头参照的 edition 路径')
    pairs = series_pairs(reference.get('shots'), shots, coverage)
    if not pairs:
        raise ValueError('未找到同类三维镜头，请在工作目录重新指定配对')
    folder = parent / '系列对照'
    folder.mkdir(exist_ok=True)
    name = current.name
    n = 1
    while any(os.path.lexists(folder / (name + ext)) for ext in ('.json', '.html')):
        n += 1
        name = f'{current.name}-{n}'
    selection = folder / (name + '.json')
    with selection.open('x', encoding='utf-8') as f:
        json.dump(pairs, f, ensure_ascii=False, indent=2)
    return compare(config.parent / reference['edition'], current, folder / (name + '.html'), pairs=selection)
