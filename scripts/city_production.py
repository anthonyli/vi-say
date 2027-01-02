# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
"""City-series script additions and audio-led review assembly."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import wave

import city_roam
import city_series
from city_captions import export as export_captions
from city_captions import listening_groups
from city_editorial import check_forbidden_mentions, check_opening_invitation, script_coverage, story_review
from render_captions import display_cues, finite, validate_captions

ROOT = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def cue_ids(rows):
    ids = {}
    for i, row in enumerate(rows):
        if 'id' in row:
            key = row['id']
            if not isinstance(key, str) or not key.strip() or key in ids:
                raise ValueError(f'字幕 ID 无效或重复：{key}')
            ids[key] = i
    return ids


def check_english_sentences(plan, rows):
    """A full narration needs sentence endings, including when a sentence spans cues."""
    if plan.get('scope', 'full') != 'full':
        return
    translations = [row['en'].strip() for row in rows if isinstance(row.get('en'), str) and row['en'].strip()]
    if translations and not any(re.search(r"""[.?!…][’”"')\]]*$""", text) for text in translations):
        raise ValueError('整篇城市片英文字幕缺少句末标点，请按完整英文句意核对译稿后再生成。')


def previous_street_map(output, city_id):
    """Resolve the last edition once so its map and projection come from the same version."""
    if output is None:
        return None
    edition = (output/'latest').resolve()
    timeline = edition/'timeline.js'
    if not timeline.is_file():
        return None
    source = timeline.read_text(encoding='utf-8').strip()
    prefix = 'window.viSayPreview = '
    if not source.startswith(prefix):
        return None
    props = json.loads(source[len(prefix):].rstrip(';'))['props']
    if str(props.get('map', {}).get('currentId')) != str(city_id):
        return None
    saved = props.get('streetMap')
    if saved:
        image = saved['image']
        if Path(image).name != image:
            raise ValueError('上一版街图引用无效')
        return dict(saved, image=str((edition/'media'/image).resolve(strict=True)))
    # Older editions contain the displayed map but may lack its geographic registration.
    if any(s.get('stableMap') or s.get('stableRoute', {}).get('file') for s in props.get('routeStops', [])):
        raise ValueError('上一版使用了单独的街区底图。请从该版制作计划沿用 streetMap 底图及配准参数，避免退回全市地形图。')
    return None


def check_city_script(plan_file, draft_file):
    rows = read_json(draft_file)['captions']
    if not rows or any(not isinstance(c.get('text'), str) or not c['text'].strip() for c in rows):
        raise ValueError('配音前需要有 id/text 的口播句子')
    plan, ids = read_json(plan_file), cue_ids(rows)
    check_english_sentences(plan, rows)
    coverage = script_coverage(plan, rows, ids)
    shots = plan.get('shots', [])
    if city_series.current(plan):
        city_series.storyboard(plan, rows, ids)
    if 'match_cut' in plan:
        city_roam.check_stills(plan)
    city_roam.bind_story(plan,rows,ids,roam='match_cut' in plan or bool(plan.get('memory')))
    intro = next((i for i,s in enumerate(shots) if s.get('map')=='intro'),0)
    match = plan.get('match_cut') or []
    if any('cue' in item for item in match):
        cues = [item.get('cue') for item in match]
        if len(cues) != 3 or any(key not in ids for key in cues) or not ids[cues[0]] < ids[cues[1]] < ids[cues[2]]:
            raise ValueError('轮廓转场需要三处依次出现的口播 cue')
        boundary = cues[0]
    else:
        boundary = shots[intro+1].get('cue') if len(shots)>intro+1 else plan.get('first_scene')
    opening = rows[:ids[boundary]] if boundary in ids else rows
    check_opening_invitation(plan, [row['text'] for row in opening])
    return coverage


def supplement(script, additions, output):
    """Insert after exact body paragraphs, leaving every original byte in order."""
    raw = script.read_bytes()
    text = raw.decode('utf-8')
    newline = '\r\n' if '\r\n' in text else '\n'
    paragraphs = re.split(r'(\r?\n[ \t]*\r?\n(?:[ \t]*\r?\n)*)', text)
    anchors = {}
    for index in range(0, len(paragraphs), 2):
        body = paragraphs[index].strip()
        if body and not body.startswith('#'):
            anchors.setdefault(body, []).append(index)
    records = read_json(additions)
    if not isinstance(records, list):
        raise ValueError('补充清单应为数组')
    insertions = {}
    for row in records:
        if not isinstance(row, dict) or row.get('kind') not in ('school', 'product'):
            raise ValueError('补充类型应为 school 或 product')
        anchor, content, source = [row.get(k) for k in ('after', 'text', 'source')]
        if not all(isinstance(v, str) and v.strip() for v in (anchor, content, source)):
            raise ValueError('每项都需要原段落、补充文字和取材出处')
        positions = anchors.get(anchor.strip(), [])
        if len(positions) != 1:
            raise ValueError(f'原稿中需要唯一匹配的插入段落：{anchor}')
        if content.strip().startswith('#') or len(content.strip().splitlines()) != 1:
            raise ValueError('补充内容应为一段口播')
        insertions.setdefault(positions[0], []).append(content.strip())
    for index, values in insertions.items():
        para = paragraphs[index]
        body = para.rstrip('\r\n')
        paragraphs[index] = body + (2 * newline) + (2 * newline).join(values) + para[len(body):]
    result = ''.join(paragraphs).encode('utf-8')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        draft = Path(tmp)/'script.md'
        draft.write_bytes(result)
        os.link(draft, output)  # Publish the complete file without replacing another run.


def has_area(feature):
    geometry = feature.get('geometry') or {}
    coords = geometry.get('coordinates') or []
    if geometry.get('type') == 'Polygon':
        coords = [coords]
    elif geometry.get('type') != 'MultiPolygon':
        return False
    return any(polygon and len(polygon[0]) >= 4 for polygon in coords)


def map_config(path):
    settings = read_json(path)
    history_path = path.parent / settings['footprints']
    history = read_json(history_path)
    current = settings['current']
    seen = set()
    series = []
    for index, entry in enumerate(history):
        if str(entry['id']) == str(current['id']):
            history = history[:index]
            break
    for entry in [*history, current]:
        cid = str(entry['id'])
        coords = entry['coords']
        if not isinstance(coords, list) or len(coords) != 2 or not (
                -180 <= coords[0] <= 180 and -85 < coords[1] < 85):
            raise ValueError(f'城市坐标无效：{cid}')
        if cid in seen:
            raise ValueError(f'足迹中城市重复：{cid}')
        seen.add(cid)
        # The private ledger also stores personal context, approvals and local paths.
        # Only map labels, coordinates and identifiers belong in the public player.
        series.append(dict(id=cid, name=entry['name'], coords=coords,
                           **{k: entry[k] for k in ('nameEn', 'offset') if k in entry}))
    country = read_json(path.parent / settings['country'])
    districts = read_json(path.parent / settings['districts'])
    province = str(settings['provinceId'])
    if not districts['features'] or not any(str(f['properties'].get('adcode')) == province
                                             for f in country['features']):
        raise ValueError('地图缺少本期省份或区县轮廓')
    places = [dict(p, offset=p.get('offset', [14, -14])) for p in settings.get('places', [])]
    config = dict(series=series, currentId=str(current['id']), provinceId=province,
                  country=country, districts=districts, places=places,
                  attribution=settings.get('attribution', '行政区划示意'))
    region_file = path.parent / settings['regions'] if settings.get('regions') else None
    regions = read_json(region_file) if region_file else {'type': 'FeatureCollection', 'features': []}
    if not isinstance(regions, dict) or not isinstance(regions.get('features'), list):
        raise ValueError('regions 须为含地级市轮廓的 GeoJSON FeatureCollection')
    historical = {s['id']: s['name'] for s in series[:-1]}
    available = {str(f['properties'].get('adcode')) for f in country['features'] + regions['features']
                 if has_area(f)}
    missing = historical.keys() - available
    # Keep series geometry next to the ledger so it survives individual episode archives.
    companion = history_path.with_suffix('.geojson')
    if missing and companion != history_path and companion.is_file():
        collection = read_json(companion)
        if not isinstance(collection, dict) or not isinstance(collection.get('features'), list):
            raise ValueError(f'足迹市界文件缺少 features：{companion}')
        for f in collection['features']:
            cid = str(f['properties'].get('adcode'))
            if cid in missing and has_area(f):
                regions['features'].append(f)
                missing.remove(cid)
    if missing:
        names = '、'.join(f'{name}（{cid}）' for cid, name in historical.items() if cid in missing)
        raise ValueError(f'缺少历史足迹市界：{names}。请补入 {companion.name} 或地图 regions')
    if region_file or regions['features']:
        config['regions'] = regions
    return config


def pacing(shots):
    """Measure authored runs on the playback clock, without prescribing a quota."""
    runs = []
    totals = {'school': 0.0, 'product': 0.0}
    for shot in shots:
        section, topic = shot['section'], shot['supplement']
        if topic:
            totals[topic] += shot['end'] - shot['start']
        if runs and (section, topic) == (runs[-1]['section'], runs[-1]['supplement']):
            runs[-1]['end'] = shot['end']
        else:
            runs.append(dict(section=section, supplement=topic, start=shot['start'], end=shot['end']))
    return dict(duration=shots[-1]['end'], runs=runs,
                supplement_seconds={topic: round(value, 3) for topic, value in totals.items()})


def cycles_environment(base, shots):
    if not any(s.get('cycles') for s in shots):
        return None
    from city_blender import executable

    blender = executable()
    if not blender:
        raise ValueError('本期选择了 Cycles 镜头，请配置 BLENDER_BIN')
    return dict(os.environ, VISAY_BLENDER=str(Path(blender).resolve()), VISAY_CYCLES_CACHE=str(base / '.cycles'))


def cycles_samples(output, fps, shots, assets, env):
    if not env:
        raise ValueError('本期没有配置 cycles 的建筑镜头')
    if output.exists():
        raise ValueError('请为 Cycles 样帧指定新目录')
    output.parent.mkdir(parents=True, exist_ok=True)
    files = {name: str(src) for src, name in assets.items()}
    jobs = [dict(shot=s, file=files[s['model']]) for s in shots if s.get('cycles')]
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.cycles-proof-') as tmp:
        target = Path(tmp) / 'proof'
        subprocess.run(
            ['node', str(ROOT / 'assets/city-story/cycles-proof.mjs'), str(target)],
            input=json.dumps(dict(fps=fps, jobs=jobs)).encode('utf-8'), check=True, env=env,
        )
        target.rename(output)
    return output / 'frames.json'


def build_review(plan_file, output, *, check_only=False, cycles_proof=None, tour_preview=None, bake_video=False):
    if bake_video and (check_only or cycles_proof is not None or tour_preview is not None or output is None):
        raise ValueError('--bake-video 仅用于明确需要预渲染的 --output-dir')
    if tour_preview is not None:
        if output is not None or check_only or cycles_proof is not None:
            raise ValueError('互动试逛和影片前审请分别生成')
        if tour_preview.exists() or tour_preview.is_symlink():
            raise ValueError('请为互动试逛指定新目录')
    base = plan_file.resolve().parent
    plan = read_json(plan_file)
    series = city_series.current(plan)
    spec = city_roam.route_spec(plan,base)
    roam = spec is not None
    if series and not roam:
        raise ValueError('新系列需要本期三维路线 routeCamera: roam，请检查地图模式和路线文件')
    audio = (base / plan['audio']).resolve()
    with wave.open(str(audio)) as stream:
        duration = stream.getnframes() / stream.getframerate()
    aligned = read_json(base / plan['captions'])
    timing_audio=(base/plan['voice_only']).resolve(strict=True) if plan.get('voice_only') else audio
    if aligned.get('audio_sha256') and hashlib.sha256(timing_audio.read_bytes()).hexdigest() != aligned['audio_sha256']:
        raise ValueError('字幕绑定的音轨与本次旁白不同')
    captions = validate_captions(dict(aligned, duration=duration, bilingual=True))
    indices = cue_ids(aligned['captions'])
    cue_starts = {key: captions[i]['start'] for key, i in indices.items()}
    assets = {audio: 'narration.wav'}
    if roam and spec.get('city_glb'):
        # A custom overview may use the same GLB as the walk. Register its
        # final filename before attaching any shots, so both resolve offline.
        city_asset = (base / plan.get('route3d', '路线模型.json')).parent / spec['city_glb']
        assets[city_asset.resolve(strict=True)] = 'street.glb'
    shots = []
    seen_places = []
    section = ''
    if plan.get('route3d') and len(plan['shots']) < 2:
        raise ValueError('三维路线需要全国开场后的实际镜头')
    intro_index = city_roam.intro_at(plan['shots'])
    if not plan.get('map'):
        raise ValueError('全国地图开场缺少本期地图配置（map）')
    config = map_config(base / plan['map'])
    if series:
        city_series.storyboard(plan, captions, indices)
        if tour_preview is None:
            standard = city_series.architecture(spec, plan['shots'], proof=cycles_proof is not None,
                                                live=not bake_video and cycles_proof is None)
    if tour_preview is not None and not roam:
        raise ValueError('互动试逛需要三维漫游路线')
    fps = plan.get('fps',24 if roam else 60)
    if type(fps) is not int or fps<=0:
        raise ValueError('fps 须为正整数')
    if intro_index and not roam:
        raise ValueError('有作者回忆的开场需要三维漫游模式')
    if roam:
        city_roam.prepare(plan,cue_starts,fps)
        listening_groups(captions, plan.get('terms', []))
        if not aligned.get('audio_sha256'):
            raise ValueError('三维片请将对齐字幕 audio_sha256 绑定到本次录音')
        with audio.open('rb') as master:
            mix_sha=hashlib.file_digest(master,'sha256').hexdigest()
        if plan.get('mix_sha256') and mix_sha!=plan['mix_sha256']:
            raise ValueError('终混与已登记的 mix_sha256 不一致')
        voice_check=city_roam.check_voice(audio,captions,timing_audio if plan.get('voice_only') else None)
        voice_check.update(mix_sha256=mix_sha,aligned_sha256=aligned['audio_sha256'])
        if series and tour_preview is None:
            from city_pacing import audit_pace

            voice_check['pacing'] = audit_pace(plan, base, aligned=aligned)
    city_roam.bind_story(plan,captions,indices,roam=roam)
    catalog = read_json(ROOT/'assets/remotion/gl-transitions.json')
    shaders = {preset['name']: preset for preset in catalog['transitions']}
    basic = ('feather', 'cut', 'door', 'dissolve', 'converge', 'slide', 'radial', 'wipe', 'flip')
    for entry in plan['shots']:
        kinds = [k for k in ('image', 'video', 'map', 'model') if k in entry]
        if len(kinds) != 1:
            raise ValueError('每个镜头选择一种画面：image、video、model 或 map')
        if 'cue' in entry and 'start' in entry:
            raise ValueError('镜头只能使用一个时间锚点')
        start = cue_starts[entry['cue']] if 'cue' in entry else finite(entry['start'], 'shot start')
        if (not shots and start != 0) or (shots and start <= shots[-1]['start']) or start >= duration:
            raise ValueError('分镜须从 0 开始并依旁白时间递增')
        kind = kinds[0]
        if 'featured_view' in entry and (not roam or kind != 'model'):
            raise ValueError('featured_view 只能用于三维漫游的独立场景模型')
        shot = dict(start=start, kind=kind, label=entry.get('label',''), credit=entry.get('credit',''))
        if roam:
            shot['role'] = entry.get('role')
            if kind=='model' or entry.get('map')=='local':
                shot['roamPoster']=f'roam-{len(shots)}.mp4.cover.jpg'
            if kind=='model':
                city_roam.attach(entry,shot,base,assets,cue_starts,fps)
            elif entry.get('map')=='local' and 'poses' in entry:
                city_roam.attach_camera(entry,shot,cue_starts,fps)
                if entry.get('labelEn'):
                    shot['labelEn']=entry['labelEn']
            elif entry.get('map')=='region':
                if entry.get('role') == 'overview':
                    shot.update(kind='model', model='street.glb', label=config['series'][-1]['name']+'城区',
                                credit=spec.get('attribution') or config['attribution'])
                    city_roam.attach_camera(entry, shot, cue_starts, fps)
                else:
                    shot.update(kind='model',region=True,model='districts.glb',poses=[],views=[],
                                label=entry.get('label') or config['series'][-1]['name']+'全域',credit=config['attribution'])
                    if 'district' in entry:
                        shot['districtCode']=str(entry['district'])
                kind='model'
                shot['roamPoster']=f'roam-{len(shots)}.mp4.cover.jpg'
            elif intro_index and len(shots)<intro_index and (kind not in ('image','video') or not entry.get('credit')):
                raise ValueError('片头回忆须登记作者依据 credit')
        elif kind=='model':
            raise ValueError('GLB 实物镜头需要三维漫游模式')
        if 'presentation' in entry:
            style = entry['presentation']
            if not ((style == 'full-photo' and kind == 'image') or
                    (style == 'street-model' and entry.get('map') == 'local')):
                raise ValueError('full-photo 需要三维路线中的照片，street-model 需要路线中的 local 地图')
            shot['presentation'] = style
        section = entry.get('section', section)
        shot['section'] = section
        shot['supplement'] = entry.get('supplement')
        if shot['supplement'] not in (None, 'school', 'product'):
            raise ValueError('补充镜头的标记可选 school 或 product')
        shot['transition'] = entry.get('transition')
        if shot['transition'] is not None and shot['transition'] not in (*basic, *shaders):
            raise ValueError(f"未知城市镜头转场：{shot['transition']}，可用名称见转场目录")
        if kind == 'map':
            if entry[kind] not in ('intro','local'):
                raise ValueError('地图镜头应使用 intro 或 local')
            focus = entry.get('focus')
            arrivals = {}
            if focus:
                if focus not in [p['name'] for p in config['places']]:
                    raise ValueError(f'当地地图未配置该地点：{focus}')
                if focus not in seen_places:
                    seen_places.append(focus)
                    arrivals[focus] = 0
            shot['map'] = dict(mode=entry[kind], focus=focus, visible=seen_places.copy(), arrivals=arrivals)
        elif kind!='model':
            src = (base / entry[kind]).resolve(strict=True)
            if src not in assets:
                assets[src] = f'{len(assets):04d}{src.suffix.lower()}'
            shot['file'] = assets[src]
            shot['offset'] = finite(entry.get('offset', 0), 'video offset')
            shot['fit'] = entry.get('fit','cover')
            if shot['fit'] not in ('cover','contain'):
                raise ValueError('镜头 fit 须为 cover 或 contain')
        shots.append(shot)
    for index, shot in enumerate(shots):
        shot['end'] = shots[index+1]['start'] if index+1 < len(shots) else duration

    for interval in [*shots, *captions]:
        if math.ceil(interval['start'] * fps) >= math.ceil(interval['end'] * fps):
            raise ValueError(f"时间段内没有可显示的帧：{interval['start']}–{interval['end']} 秒")
    voice,spoken_seconds=audio,duration
    if roam and plan.get('voice_only'):
        voice=(base/plan['voice_only']).resolve(strict=True)
        with wave.open(str(voice)) as source:
            spoken_seconds=source.getnframes()/source.getframerate()
        if spoken_seconds>duration+.01 or spoken_seconds+.01<captions[-1]['end']:
            raise ValueError('纯旁白与终混未对齐')
    reveals, credits, report = story_review(plan, captions, indices, shots, voice, spoken_seconds, aligned.get('characters'))
    if roam:
        report['audio']=voice_check
        if series and tour_preview is None:
            report['series'] = standard
        report['links']={f"沿途故事 {i+1} · {link['name']}":dict(
            start=captions[indices[link['cue']]]['start'],
            end=captions[indices[link.get('through',link['cue'])]]['end'],
            source=link['source'],detail=link['detail']) for i,link in enumerate(plan.get('story_links',[]))}
        if credits:
            credits['end']=max(credits['end'],duration)
            if credits.get('cards'):
                seconds=credits['end']-credits['start']
                credits['secondsPerCard']=seconds/len(credits['cards'])
                credits['speed']=(720+len(credits['cards'])*160+76)/seconds

    check_english_sentences(plan, captions)
    if report['scope'] == 'full' and (not aligned.get('audio_sha256') or not plan.get('terms')):
        raise ValueError('完整城市片须绑定最终 WAV 的 audio_sha256，并用 terms 登记整句试听的专名')
    # Reserve stronger changes for chapter boundaries. Preserve explicit choices.
    entrances = ('radial', 'wipe', 'slide', 'dissolve', 'door')
    chapters = ('gl:CircleIris', 'gl:CrossWarp', 'gl:WindowSlices', 'gl:Fade')
    junction = chapter = 0
    for i, shot in enumerate(shots):
        previous = shots[i-1] if i else None
        if shot['kind'] == 'image':
            shot['pictureEffect'] = 'pan-in' if i % 2 else 'pan-out'
        if roam and (shot['kind']=='model' or shot['kind']=='map' or
                     (previous and previous['kind'] in ('map','model'))):
            shot['transition']='cut'
        if not roam and previous and 'image' in (previous['kind'], shot['kind']):
            if shot['transition'] == 'cut' and previous.get('file') != shot.get('file'):
                raise ValueError(f"不同图片或素材的接点不能硬切：{shot['start']} 秒")
            if shot['transition'] is None:
                shot['transition'] = ('dissolve','feather')[i % 2]
        if shot['transition'] is not None:
            continue
        if not previous or (shot.get('file') and shot.get('file') == previous.get('file')):
            shot['transition'] = 'cut'
        elif shot['section'] and shot['section'] != previous['section']:
            shot['transition'] = chapters[chapter % len(chapters)]
            chapter += 1
        else:
            shot['transition'] = entrances[junction % len(entrances)]
            junction += 1
    model = None
    full = report['scope'] == 'full'
    mode = plan.get('map_mode', '3d' if full or plan.get('route3d') else '2d')
    if mode not in ('2d', '3d'):
        raise ValueError('map_mode 须为 3d 或 2d')
    if mode != '3d' and any(s.get('presentation') for s in shots):
        raise ValueError('full-photo 和 street-model 需要三维路线')
    opening = shots[intro_index]
    if roam:
        from city_route import load_route
        opening['national3d']=True
        if plan.get('intro_video'):
            src=(base/plan['intro_video']).resolve(strict=True)
            assets.setdefault(src,'national-intro'+src.suffix.lower())
            opening['introFile']=assets[src]
        body = next(i for i,e in enumerate(plan['shots']) if e.get('map')=='local')
        model, texture = load_route(base,plan.get('route3d','路线模型.json'),[opening,*shots[body:]],cue_starts,fps,spec=spec)
        if credits:
            shots[-1]['end']=credits['start']
            model['stops'][-1]['end']=credits['start']
        roam_data = city_roam.compile_roam(plan,spec,model,shots,config,base,assets,report,fps,captions)
        city_roam.credit_tracks(credits, shots, fps)
    elif mode == '3d':
        route_file = plan.get('route3d', '路线模型.json')
        if not (base / route_file).is_file():
            raise ValueError(f'三维城市路线缺少 {route_file}，请先准备本期路线与地形')
        shots[0]['national3d'] = True
        from city_motion import particle_colors
        intro = plan.get('intro_video')
        if plan.get('intro_video_end') is not None and not intro:
            raise ValueError('intro_video_end 需要已确认的 intro_video')
        if intro:
            src = (base / intro).resolve()
            if not src.is_file():
                raise ValueError(f'缺少三维全国地图开场影片：{src}')
            assets.setdefault(src, 'national-intro' + src.suffix.lower())
            shots[0]['introFile'] = assets[src]
            if 'intro_video_end' in plan:
                end = finite(plan['intro_video_end'], 'intro_video_end')
                if not shots[0]['end'] <= end <= shots[1]['end']:
                    raise ValueError('开场结束时间须在首个实景镜头内')
                shots[0]['introEnd'] = end
        elif plan.get('particle_subject') or shots[1]['kind'] == 'image':
            subject = (base / (plan.get('particle_subject') or plan['shots'][1]['image'])).resolve(strict=True)
            shots[0]['particleColors'] = particle_colors(subject)
            if subject not in assets:
                assets[subject] = f'{len(assets):04d}{subject.suffix.lower()}'
            shots[0]['particleFile'] = assets[subject]
        from city_route import load_route
        model, texture = load_route(base, route_file, shots, cue_starts, fps)
        # A revision can keep an individually art-directed station (including a landmark model).
        # Use the same three media names as an automatically baked flight and its bookends.
        approved_views = []
        for i, stop in enumerate(model['stops']):
            view = stop.pop('approved_view', None)
            if view is None:
                continue
            if not isinstance(view, dict) or set(view) != {'from', 'stop', 'hop'}:
                raise ValueError('approved_view 需要 from、stop 两张 JPEG 和 hop MP4')
            for key in ('from', 'stop', 'hop'):
                src = ((base / route_file).parent / view[key]).resolve(strict=True)
                suffix = '.mp4' if key == 'hop' else '.jpg'
                if src.suffix.lower() not in (('.jpg','.jpeg') if suffix == '.jpg' else ('.mp4',)):
                    raise ValueError(f'站点 {key} 需要 {suffix}：{src.name}')
                approved_views.append([str(src), f'{key}-{i}{suffix}'])
            stop['approvedView'] = True
        arrivals = {stop['start'] for stop in model['stops']}
        photo_changes = 0
        for shot, entry in zip(shots[1:], plan['shots'][1:]):
            effect = entry.get('photo_transition', entry.get('transition'))
            choices = ('dissolve', 'feather', 'city-wave', 'city-arch')
            if 'photo_transition' in entry and effect not in choices:
                raise ValueError('未知三维照片转场：' + str(effect))
            if effect is not None and effect not in choices and shot['start'] not in arrivals:
                raise ValueError(f"三维同站换镜请使用照片转场：{shot['start']} 秒")
            default_effect = ('city-wave', 'feather', 'city-arch')[photo_changes % 3]
            if shot['start'] in arrivals:
                default_effect = 'feather' if model['stops'][0]['start'] == shot['start'] else 'dissolve'
            shot['photoTransition'] = shot['transition'] = effect if effect in choices else default_effect
            if shot['start'] not in arrivals:
                photo_changes += 1

    transitions = [s['transition'] for s in shots[1:]]
    if not roam and report['scope'] == 'full' and len(transitions) >= 3 and len(set(transitions)) == 1:
        raise ValueError('完整城市片的接点只用了一种转场；按镜头关系调整')
    report['transitions'] = dict.fromkeys(transitions, 0)
    for name in transitions:
        report['transitions'][name] += 1
    if credits:
        shots[-1]['end'] = max(shots[-1]['end'], credits['start'])
        if model:
            model['stops'][-1]['end'] = credits['start']
        duration = credits['end']
    output = (output or base).resolve()
    labels = [plan['title'], *(shot['label'] for shot in shots)]
    # Pick the opening once. A timed overlay must never hide the series flight.
    opening_style = plan.get('intro_style', 'relief' if roam else 'starlight')
    if opening_style not in ('relief', 'starlight') or (opening_style == 'relief' and mode != '3d'):
        raise ValueError('intro_style 应为三维地图 relief 或历史版 starlight')
    generated = not opening.get('introFile')
    starlight = generated and opening_style == 'starlight' and opening['end']-opening['start'] >= 3
    if generated and opening_style == 'relief':
        opening['relief'] = city_roam.flight_settings(plan, opening, cue_starts)
        labels.extend(opening['relief'][key] for key in ('seal', 'seriesTitle', 'originEn'))
    if starlight or opening.get('relief'):
        labels.extend(p['name'] for p in config['places'])
        labels.extend(s['name'] for s in config['series'])
        labels.append(config['series'][-1].get('nameEn', ''))
    if starlight or model:
        labels.extend(f['properties'].get('name', '') for f in config['districts']['features'])
    for group in reveals:
        labels.extend([group['title'], *(item['text'] for item in group['items'])])
    if model:
        labels.extend(stop['label'] for stop in model['stops'])
        labels.extend(stop['shortLabel'] for stop in model['stops'] if stop.get('shortLabel'))
        labels.extend(stop['labelEn'] for stop in model['stops'] if stop.get('labelEn'))
        if any(stop.get('stableRoute') for stop in model['stops']):
            street_map = model.get('streetMap') or previous_street_map(output, config['currentId'])
            if street_map:
                model['streetMap'] = street_map
                labels.extend(item['label'] for item in street_map.get('labels', []))
        for kind in ('roads', 'landmarks'):
            labels.extend(row.get('name', '') for row in model['annotations'][kind])
    if credits:
        labels.extend(credits['lines'])
    for label in labels:
        if re.match(r'^\s*[【\[]?(口播提示|导演提示|画面提示|待补图|待配图)(?:[：:】\]]|$)', label):
            raise ValueError(f'制作提示请移出口播画面：{label}')
    (city_roam.screen if roam else check_forbidden_mentions)(plan,labels)
    doc = dict(reveals=reveals, credits=credits, title=plan['title'], fps=fps, duration=duration, shots=shots, captions=display_cues(captions), map=config)
    if roam:
        doc.update(roam=roam_data,scope=report['scope'],introIndex=intro_index)
    # Set visual defaults after preparing display text so highlighting cannot change subtitles.
    if 'keywords' not in aligned:
        names = [config['series'][-1]['name'], *plan.get('terms', [])]
        if model:
            names.extend(stop.get('shortLabel') or stop['label'] for stop in model['stops'])
        for raw, cue in zip(aligned['captions'], doc['captions']):
            if 'keywords' not in raw:
                cue['keywords'] = [name for name in dict.fromkeys(names) if name and name in cue['text']]
    if plan.get('district_atlas'):
        from city_motion import district_atlas
        doc['districtAtlas'] = district_atlas(plan['district_atlas'], config['districts'], cue_starts, base, assets)
    if roam and doc.get('districtAtlas'):
        a=doc['districtAtlas']
        if any(s.get('roam') and s['start']<a['end'] and s['end']>a['entries'][0]['start'] for s in shots):
            raise ValueError('区县图遮挡三维漫游，请为区县图预留独立镜头')
    if check_only and roam and 'realtime' in plan:
        from city_live import preflight
        report['realtime'] = preflight(dict(doc, routeStops=model['stops']), plan, base)
    if check_only:
        return dict(report,duration=duration,fps=fps,cues=len(captions),shots=len(shots))
    # Keep the entire route and framing, without waiting for a Blender render.
    if cycles_proof is not None:
        return cycles_samples(cycles_proof, fps, shots, assets, cycles_environment(base, shots))
    destination = tour_preview if tour_preview is not None else output
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix='.city-review-') as tmp:
        tmp = Path(tmp)
        data = tmp/'build.json'
        media = [[str(p), name] for p,name in assets.items()]
        if starlight and tour_preview is None:
            from city_starlight import prepare_starlight
            opening['starlight'], layers = prepare_starlight(config, model['stops'] if model else [], tmp)
            media.extend(layers)
        if model:
            from city_motion import contour_texture, overview_maps, stable_route_map, transfer_panoramas
            if roam:
                model['districts']=config['districts']
                model['roam']=True
                if model['terrain'].get('surface') != 'vector':
                    model['terrain']['surface']='satellite'
                doc['routeStops']=model['stops']
                if not model.get('cityAsset'):
                    media.append([str(texture),'terrain-texture'])
            elif model['terrain'].get('surface') != 'contour':
                texture = contour_texture(model['terrain'], texture, config['districts'], tmp)
            if not roam:
                model['terrain']['surface'] = 'contour'
                model['districts'] = config['districts']
                media.extend(transfer_panoramas(model, (base / route_file).parent))
                media.extend(approved_views)
                street_map = model.get('streetMap')
                street_assets = stable_route_map(model, texture, tmp)
                media.extend(street_assets)
                if street_map and street_assets:
                    doc['streetMap'] = dict(street_map, image=street_assets[0][1])
                media.extend(overview_maps(model, texture, tmp))
                doc['routeStops'] = model['stops']
                media.append([str(texture), 'terrain-texture'])
        if roam and tour_preview is None and not bake_video:
            from city_live import build_live
            return build_live(doc, media, model, plan, base, tmp, output, aligned)
        if tour_preview is not None or series:
            tour_doc = dict(doc, roam=dict(doc['roam'], tourPreview=True))
            data.write_text(json.dumps(dict(doc=tour_doc, assets=media, model=model), ensure_ascii=False), encoding='utf-8')
            from city_tour import build_tour

            viewer = build_tour(data, media, base, tour_preview)
            if tour_preview is not None:
                return viewer
            print(f'静音互动试逛已就绪 {viewer}', file=sys.stderr, flush=True)
        env = cycles_environment(base, shots)
        data.write_text(json.dumps(dict(doc=doc, assets=media, model=model), ensure_ascii=False), encoding='utf-8')
        ready = tmp/'review'
        subprocess.run(['node', str(ROOT/'assets/city-story/build-review.mjs'), str(data), str(ready)], check=True, env=env)
        export_captions(aligned, ready, ready/'media/narration.wav', plan.get('terms', []))
        if not roam:
            (ready/'城市前审核对.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        sources = [f"{s['label']}　{s['credit']}".strip() for s in shots if s['credit']]
        if 'districtAtlas' in doc:
            sources += [doc['districtAtlas']['credit'], *(row['credit'] for row in doc['districtAtlas']['entries'] if row.get('credit'))]
        sources += [f"{topic}　{row['source']}" for topic, row in report['coverage'].items()]
        sources += [f"{name}　{shaders[name]['author']}　{shaders[name]['license']}　{shaders[name]['preview']}"
                    for name in dict.fromkeys(transitions) if name in shaders]
        for f in config.get('regions', {}).get('features', []):
            prop = f['properties']
            if prop.get('source'):
                sources.append(f"市界　{prop.get('name', prop.get('adcode'))}　{prop['source']}")
        if model:
            for stop in model['stops']:
                wide = stop.get('cityPanorama', {})
                if wide.get('credit'):
                    sources.append(f"{wide['label']}　{wide['credit']}")
            sources.append(model['attribution'])
        for item in plan.get('story_links', []):
            sources.append(item['name']+'　'+item['source'])
        if config['attribution']:
            sources.append(config['attribution'])
        (ready/'素材与资料来源.txt').write_text('\n'.join(dict.fromkeys(sources)) + '\n', encoding='utf-8')
        if roam:
            from city_release import finalize,write_json
            write_json(ready/'镜头节奏.json',dict(shots=shots,routeStops=model['stops'],fps=fps,duration=duration))
            finalize(ready,doc,aligned['captions'],report,plan,dry=voice if plan.get('voice_only') else None)
        elif any(s['section'] or s['supplement'] for s in shots):
            (ready/'镜头节奏.json').write_text(json.dumps(pacing(shots), ensure_ascii=False, indent=2), encoding='utf-8')
        from preview_versions import publish
        viewer = publish(ready, output, disposable_city_stage=bool(roam))
        if series and plan.get('series_reference'):
            from city_compare import compare_series

            try:
                pair_view = compare_series(base / plan['series_reference'], viewer.parent, base,
                                           shots, report['coverage'])
            except (OSError, ValueError, KeyError, TypeError) as exc:
                print(f'前审已生成，系列对照未完成，请核对参考版本和镜头配对。{exc}', file=sys.stderr)
            else:
                print(f'请逐镜复看系列对照 {pair_view}', file=sys.stderr)
        return viewer
