# SPDX-License-Identifier: Apache-2.0
"""Compile a portable field project and an editor's verified narrative into the city review format."""

import html
import math
from pathlib import Path
import shutil
import tempfile
import wave

import numpy as np

from city_captions import listening_groups
from city_direction import anchors, block, make_models
from city_lighting import lighting
from city_production import build_review, check_city_script, cue_ids, read_json
from city_release import write_json
from city_start import new_directory
from prompt_store import save_prompt
from preview_versions import file_hash


def read_pcm(path):
    with wave.open(str(path), 'rb') as voice:
        if voice.getsampwidth() != 2 or voice.getnchannels() != 1 or voice.getframerate() < 8000:
            raise ValueError('逐句旁白需要同采样率、单声道的 16 位 PCM WAV')
        data = np.frombuffer(voice.readframes(voice.getnframes()), '<i2')
        rate = voice.getframerate()
        if not len(data) or len(data) != voice.getnframes():
            raise ValueError('无法读取完整的分句 WAV')
        # Leave a little air on both sides. Preserve all internal pauses.
        voiced = np.flatnonzero(np.abs(data.astype(np.int32)) > 24)
        if not len(voiced):
            raise ValueError('配音为空，请检查所选朗读器能否朗读中文')
        return rate, data[max(0,voiced[0]-int(rate*.045)):voiced[-1]+int(rate*.095)+1]


def narrate(rows, dest, segments=None):
    """Record the exact input and measure actual PCM boundaries. Never estimate cue times."""
    from system_voice import write_speech
    rate = None
    with tempfile.TemporaryDirectory(dir=dest) as tmp, wave.open(str(dest/'终混.wav'), 'wb') as output:
        # Leave the writer closable if the first input is unreadable.
        output.setparams((1, 2, 24000, 0, 'NONE', ''))
        for i, row in enumerate(rows, 1):
            if segments is not None:
                path = Path(segments) / f'{i:03}.wav'
            else:
                path = Path(tmp) / f'{i:03}.wav'
                save_prompt(dest, row['text'], tool='system-default', purpose='城市口播 '+row['id'])
                write_speech(row['text'], path)
            try:
                hz, samples = read_pcm(path)
            except (wave.Error, EOFError) as exc:
                raise ValueError(f'请检查分句 WAV 格式 {path.name}') from exc
            if not rate:
                rate = hz
                output.setparams((1, 2, rate, 0, 'NONE', ''))
                output.writeframes(bytes(2*round(.1*rate)))
            if hz != rate:
                raise ValueError('逐句旁白采样率不同，请先统一 WAV 采样率')
            row['start'] = output.getnframes() / rate
            output.writeframes(samples.tobytes())
            row['end'] = output.getnframes() / rate
            output.writeframes(bytes(2*round(rate*(.38 if i < len(rows) else .28))))
    write_json(dest/'对齐字幕.json', dict(captions=rows, audio_sha256=file_hash(dest/'终混.wav')))


def ingest(audio, timing, rows, dest):
    data = read_json(timing)
    if data.get('audio_sha256') != file_hash(audio):
        raise ValueError('所选音轨与对齐字幕哈希不同')
    if [{k:r[k] for k in ('id','text','en')} for r in data['captions']] != rows:
        raise ValueError('请让对齐字幕与当前分镜的句号、中文和英文逐一对应')
    shutil.copyfile(audio, dest/'终混.wav')
    shutil.copyfile(timing, dest/'对齐字幕.json')
    return data['captions']


def reader(dest, plan, story, rows):
    """Use the same measured seek positions in the guide, map and chapter links."""
    sections = []
    sources = []
    for row, line in zip(rows, story['lines']):
        cue = math.ceil(row['start'] * plan['fps'] - 1e-8)
        if line.get('chapter'):
            sections.append(f'<h3><a href="#frame-{cue}">{html.escape(line["chapter"])}</a></h3>')
        sections.append(f'<p>{html.escape(row["text"])}</p>')
        source = line.get('source')
        if source:
            sources.append(f'{row["id"]}　{source}')
            url = html.escape(source)
            if source.startswith('https://'):
                sections.append(f'<small><a href="{url}">查看资料</a></small>')
    for name, info in plan['coverage'].items():
        sources.append(name + '　' + info['source'])
    for item in story.get('models', {}).values():
        sources.append('　'.join(filter(None, [item['label'], item['source'], item.get('scale_note')])))
    brief = dest/'取材单.json'
    if brief.exists():
        details = read_json(brief)
        sources.extend([details.get('geography',''), details.get('attribution','')])
    (dest/'导览.html').write_text('<article><h2>'+html.escape(plan['title'])+'</h2>'+
                                 ''.join(sections)+'</article>', encoding='utf-8')
    (dest/'资料.md').write_text('\n\n'.join(dict.fromkeys([plan['realtime'].get('credit', ''), *sources]))+
                              '\n', encoding='utf-8')
    plan['realtime'].update(guide='导览.html', references='资料.md')


def walk_script(story, stops):
    """Read transitions aloud in pairs before spending time on voice and rendering."""
    from city_editorial import cue_index
    lines = story['lines']
    ids = {line['id']: i for i, line in enumerate(lines)}
    starts = [cue_index(ids, s['cue']) for s in stops]
    if any(a >= b for a, b in zip(starts, starts[1:])):
        raise ValueError('沿途站点顺序和讲解先后不符')
    out = ['# 沿途核稿', '', '先读每站相邻的两句。听得出往哪走、为什么停吗？再看画面，指得出眼前说的东西吗？',
           '', '开头　' + lines[0]['text']]
    for i, (stop, start) in enumerate(zip(stops, starts)):
        end = starts[i+1] if i+1 < len(starts) else len(lines)
        origin = stops[i-1]['label'] if i else '城区全景'
        out += ['', f"## {origin} → {stop['label']}", '']
        if start:
            out.append('上句　' + lines[start-1]['text'])
        out += ['', '落地　' + lines[start]['text']]
        for line in lines[start:end]:
            model = story.get('models', {}).get(line.get('scene'))
            if model:
                out += ['', f"看{model['label']}（{line['id']}）　{line['text']}"]
            for topic, item in story.get('coverage', {}).items():
                if topic in ('历史事件', '人物与文艺', '吃', '公共生活') and item.get('cue') == line['id']:
                    through = cue_index(ids, item.get('through', line['id']))
                    body = ''.join(r['text'] for r in lines[ids[line['id']]:through+1])
                    out += ['', f"{topic}　{body}（{item.get('source', '')}）"]
    ending = story.get('ending', {}).get('cue')
    last = ids.get(ending, len(lines))
    out += ['', '## 回望', '', '收尾前　' + lines[max(0, last-1)]['text'],
            '', '合上稿子，用沿途看到的一件事回答开头。换个城市仍然说得通，就回到那一站重写。']
    return '\n'.join(out) + '\n'


def direct(story_path, target, *, system_voice=False, segments=None, audio=None, timing=None,
           draft_only=False):
    if (bool(audio) != bool(timing) or
            sum(map(bool, (system_voice, segments, audio, draft_only))) != 1):
        raise ValueError('选择 --draft-only、--system-voice、--segments 或 --audio 配合 --timing')
    base = story_path.resolve().parent
    story = read_json(story_path)
    plan, route = read_json(base/'本期.json'), read_json(base/'路线模型.json')
    terrain = read_json(base/'地形.json')
    rows = [{k:r.get(k) for k in ('id','text','en')} for r in story['lines']]
    if not rows or len(cue_ids(rows)) != len(rows) or not all(
            isinstance(v,str) and v.strip() for r in rows for v in r.values()):
        raise ValueError('逐句填写 id、中文 text 和英文 en')
    with new_directory(target) as dest:
        # Only the known, public input layers are copied. No recursive collection
        # of sibling directories, caches, original recordings or personal notes.
        for name in ('地图.json','全国.json','市界.geojson','区县.json','地图来源.json','足迹.json',
                     '足迹.geojson','地色.png','路网.json','标注.json','市域地形.json',
                     '市域底色.png','市域高程.bin','市域轮廓.json','区县轮廓.json','取材单.json'):
            if (base/name).is_file():
                shutil.copyfile(base/name, dest/name)
        if 'series_reference' in plan:
            import os
            plan['series_reference'] = os.path.relpath(base/plan['series_reference'], target)
        if story.get('nameEn'):
            mapping = read_json(dest/'地图.json')
            mapping['current']['nameEn'] = story['nameEn']
            write_json(dest/'地图.json', mapping)
        (dest/'models').mkdir()
        plan.update(title=story['title'], scope=story.get('scope', 'full'), blender=False)
        for k in ('terms','match_arcs','required_mentions','forbidden_mentions','opening_mentions',
                  'story_links','pacing','opening_invitation','flight','reveals'):
            if k in story:
                plan[k] = story[k]
        plan['coverage'] = story.get('coverage', {})
        if story.get('ending'):
            plan['ending'] = story['ending']
        else:
            plan.pop('ending', None)
        if plan['scope'] == 'full' and not plan.get('ending'):
            raise ValueError('完整片请提供收尾与署名 ending')
        for k in ('stops','corridor','infill'):
            if k in story:
                route[k] = story[k]
        for stop in route['stops']:
            if 'coords' in stop:
                stop['lon'],stop['lat'] = stop.pop('coords')
        models = make_models(story.get('models',{}), base, dest, terrain, route)
        chapters, areas = block(story, models, plan, route, terrain)
        sites = route['street_models']
        if sites:
            from city_blocks import clear_sites
            route['replaced'] = clear_sites(terrain, sites)
        plan['realtime'].update(lighting(dest, terrain, read_json(dest/'路网.json'), sites))
        if 'glow' in plan['realtime']:
            route['attribution'] += ' · 灯位与灯光为示意'
        write_json(dest/'地形.json', terrain)
        if 'vistas' in story:
            plan['realtime']['vistas'] = story['vistas']
        write_json(dest/'本期.json', plan)
        write_json(dest/'路线模型.json', route)
        write_json(dest/'分句口播.json', dict(captions=rows))
        check_city_script(dest/'本期.json', dest/'分句口播.json')
        if plan['scope'] == 'full' and not plan.get('terms'):
            raise ValueError('完整城市片请用 terms 登记需整句试听的专名')
        listening_groups([dict(r, start=i, end=i+1) for i, r in enumerate(rows)], plan.get('terms', []))
        if draft_only:
            (dest/'沿途核稿.md').write_text(walk_script(story, route['stops']), encoding='utf-8')
        else:
            if audio:
                rows = ingest(audio, timing, rows, dest)
            else:
                narrate(rows, dest, segments)
            anchors(plan['realtime'], chapters, areas, rows, plan['fps'])
            reader(dest, plan, story, rows)
            write_json(dest/'本期.json', plan)
            build_review(dest/'本期.json', None, check_only=True)
    return Path(target) / '本期.json'
