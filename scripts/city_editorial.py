# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
"""Bind a city's editorial decisions to the captions actually played."""
import re
import wave

from audit_speech_pauses import audit

TOPICS = ('代表风景', '吃', '喝', '游玩', '特色区县与周边', '城名沿革', '人物与文艺', '地方诗文',
          '历史文化遗产', '展馆与展品', '学校', '本地企业与产品', '城市发展', '公共生活')
INVITATION = '下一站想看哪座城？把地名留在评论里。'

# Keep the general coverage keys stable. Each of these subjects also needs
# identifying words in the narrated body of a full city tour.
SERIES_SUBJECTS = {
    '历史事件': ('历史事件', ('name', 'era')),
    '吃': ('地方小吃', ('name',)),
    '学校': ('大学', ('name',)),
    '展馆与展品': ('博物馆与馆藏', ('name', 'exhibit')),
    '地方诗文': ('诗人与作品', ('name', 'work', 'quote')),
    '人物与文艺': ('代表人物', ('name', 'relation')),
}


def compact(text):
    return re.sub(r'[\W_]+', '', text).casefold()


def cue_index(ids, key):
    if not isinstance(key, str) or key not in ids:
        raise ValueError(f'本版口播中找不到 cue：{key}')
    return ids[key]


def check_series_subjects(plan, captions, ids):
    coverage = plan.get('coverage', {})
    arrival = next((s for s in plan['shots'] if s.get('map') == 'local'), None)
    if not arrival:
        raise ValueError('完整城市漫游需要用 map: local 开始正文')
    if 'cue' in arrival:
        first = cue_index(ids, arrival['cue'])
    else:
        first = next((i for i, c in enumerate(captions)
                      if c.get('start', -1) >= arrival['start']), len(captions))
    end = cue_index(ids, plan['ending']['cue']) if plan.get('ending') else len(captions)
    for topic, (label, fields) in SERIES_SUBJECTS.items():
        item = coverage.get(topic)
        if not item:
            raise ValueError(f'完整城市漫游缺少{label}（coverage.{topic}）')
        a = cue_index(ids, item.get('cue'))
        b = cue_index(ids, item.get('through', item['cue']))
        if not first <= a <= b < end:
            raise ValueError(f'{label}须在沿途正文中讲到')
        line = compact(''.join(c['text'] for c in captions[a:b + 1]))
        seen = set()
        for field in (*fields, 'detail'):
            value = item.get(field)
            word = compact(value) if isinstance(value, str) else ''
            if (not word or word in seen or word not in line
                    or field == 'detail' and any(word in identifier for identifier in seen)):
                raise ValueError(f'{label}的 {field} 须单独填写并在指定正文中讲到')
            seen.add(word)
        if topic in ('学校', '展馆与展品', '地方诗文') and 'alternative' in item:
            reason = item['alternative']
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError(f'{label}替代取材要登记查证依据 alternative')
            continue
        if topic == '学校' and not re.search('大学|学院|高等专科学校|高职', item['name']):
            raise ValueError('请核对当地大学或高校全名')
        if topic == '展馆与展品' and not re.search('博物馆|博物院', item['name']):
            raise ValueError('请核对博物馆或博物院全名及具体馆藏')


def check_forbidden_mentions(plan, visible_text):
    terms = plan.get('forbidden_mentions', [])
    if not isinstance(terms, list) or any(not isinstance(w, str) or not w.strip() for w in terms):
        raise ValueError('forbidden_mentions 需要本期禁用表述的数组')
    text = '\n'.join(visible_text).casefold()
    for term in terms:
        if term.strip().casefold() in text:
            raise ValueError(f'本期口播、字幕或画面含禁用表述：{term}')


def script_coverage(plan, captions, ids):
    scope = plan.get('scope', 'full')
    if scope not in ('full', 'topic', 'excerpt'):
        raise ValueError('scope 可选 full、topic、excerpt')
    full = scope == 'full'
    coverage = plan.get('coverage', {})
    if not isinstance(coverage, dict):
        raise ValueError('coverage 应按题材登记口播和出处')
    required = plan.get('required_mentions', [])
    if not isinstance(required, list) or any(not isinstance(name, str) or not name.strip() for name in required):
        raise ValueError('required_mentions 应为必讲名称的字符串数组')
    spoken = ''.join(c['text'].strip() for c in captions)
    english = ' '.join((c.get('en') or '').strip() for c in captions)
    check_forbidden_mentions(plan, [spoken, english])
    absent = [name for name in required if name.strip() not in spoken]
    if absent:
        raise ValueError('缺少必讲名称：' + '、'.join(absent))
    missing = [key for key in TOPICS if key not in coverage and
               not (key=='公共生活' and '政务与公共生活' in coverage)]
    if full and missing:
        raise ValueError('完整城市片缺少题材：' + '、'.join(missing))

    spans = {}
    for topic, item in coverage.items():
        if not isinstance(item, dict) or not isinstance(item.get('source'), str) or not item['source'].strip():
            raise ValueError(f'{topic} 缺事实出处 source')
        start = cue_index(ids, item.get('cue'))
        end = cue_index(ids, item.get('through', item['cue']))
        detail = item.get('detail')
        spoken = ''.join(c['text'] for c in captions[start:end + 1])
        if not isinstance(detail, str) or not compact(detail) or compact(detail) not in compact(spoken):
            raise ValueError(f'{topic} 的 detail 未出现在指定旁白区间')
        spans[topic] = dict(first=start, last=end,
                            detail=detail, source=item['source'])

    return spans


def check_opening_invitation(plan, lines):
    opening = ''.join(lines)
    mentions = plan.get('opening_mentions', [])
    if not isinstance(mentions, list) or any(not isinstance(v, str) or not v.strip() for v in mentions):
        raise ValueError('opening_mentions 应为开场原句的数组')
    for phrase in mentions:
        if not phrase or phrase not in opening:
            raise ValueError(f'本期开场缺少已指定的内容：{phrase}')
    if plan.get('scope', 'full') != 'full':
        return
    prompts = [INVITATION, INVITATION.replace('哪座城？','哪座城市？')]
    if 'opening_invitation' in plan:
        prompt = plan['opening_invitation']
        if not isinstance(prompt, str) or not compact(prompt):
            raise ValueError('opening_invitation 需要完整的征集台词')
        prompts = [prompt]
    spoken = compact(''.join(lines))
    if not any(compact(prompt) in spoken for prompt in prompts):
        raise ValueError('片头地图段缺少下一站城市征集口播：' + prompts[0])


def repeated_invitation(opening, closing):
    def prompts(lines):
        return [compact(line) for line in lines if re.search('留言|评论|想看|哪座|下一站|告诉我', line)
                and len(compact(line)) >= 5]
    first, last = compact(''.join(opening)), compact(''.join(closing))
    return any(text in last for text in prompts(opening)) or any(text in first for text in prompts(closing))


def timed_reveals(plan, coverage, captions, ids, spans, characters=None):
    has_names = '城名沿革' in coverage
    explicit_names = plan.get('reveal_style') == 'place-name'
    align_mentions = explicit_names or (has_names and bool(characters))
    offsets = []
    if align_mentions:
        script = ''.join(compact(cue['text']) for cue in captions)
        if not characters or ''.join(row['char'] for row in characters) != script:
            raise ValueError('地名提示需要与本版字幕一致的逐字对齐')
        position = 0
        for cue in captions:
            offsets.append(position)
            position += len(compact(cue['text']))
    groups = plan.get('reveals', [])
    if not isinstance(groups, list):
        raise ValueError('reveals 应为逐步展示的分组数组')
    groups = list(groups)
    if '城名沿革' in coverage:
        names = coverage['城名沿革']
        groups.append(dict(title='城名沿革', items=names.get('steps'),
                           through=names.get('through', names['cue'])))
    reveals = []
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get('title'), str) or not group['title'].strip():
            raise ValueError('逐步展示需要标题')
        title = group['title']
        if not isinstance(group.get('items'), list) or not group['items']:
            raise ValueError(f'{title} 缺少随口播出现的步骤')
        place_names = title == '城名沿革' or explicit_names
        end = captions[cue_index(ids, group.get('through'))]['end']
        items = []
        for step in group['items']:
            if not isinstance(step, dict):
                raise ValueError(f'{title} 步骤须指定 cue、text、mention')
            cue = captions[cue_index(ids, step.get('cue'))]
            mention, label = step.get('mention'), step.get('text')
            if (not isinstance(label, str) or not label.strip() or not isinstance(mention, str)
                    or not compact(mention) or compact(mention) not in compact(cue['text'])):
                raise ValueError(f'{title} 显示项须有 text，并以 mention 绑定说到它的原句')
            if title == '城名沿革' and compact(mention) not in compact(label):
                raise ValueError('城名步骤的画面文字应包含这一句讲到的名称')
            at = cue['start']
            if place_names and align_mentions:
                index = offsets[ids[step['cue']]] + compact(cue['text']).index(compact(mention))
                at = max(at, characters[index]['start'])
            if at >= end or (items and at <= items[-1]['at']):
                raise ValueError(f'{title} 步骤须随旁白依次出现并在分组结束前显示')
            items.append(dict(at=at, text=mention if title == '城名沿革' else label))
        reveal = dict(title=title, start=items[0]['at'], end=end, items=items)
        if title == '城名沿革':
            reveal['title'] = ''
        if place_names:
            reveal['style'] = 'place-name'
        reveals.append(reveal)
    if '城名沿革' in spans and reveals[-1]['start'] < spans['城名沿革']['start']:
        raise ValueError('城名步骤应在其正文区间内')
    reveals.sort(key=lambda group: group['start'])
    if any(a['end'] > b['start'] for a, b in zip(reveals, reveals[1:])):
        raise ValueError('同一画面中的逐步展示分组不可重叠')
    return reveals


def closing_audio(audio, seconds, captions, first, ending, ids):
    # Reuse trailing quiet for the visual card; preserve the source audio file.
    with wave.open(str(audio)) as wav:
        pcm16 = wav.getsampwidth() == 2
    gaps = []
    if pcm16:
        pauses = audit(audio, threshold_db=-45, minimum=min(1.2, seconds))
        gaps = [(row['start'], row['end']) for row in pauses['pauses']]
        if gaps and gaps[0][0] == 0 and gaps[0][1] >= seconds-.001:
            raise ValueError('片尾听查所用 WAV 没有可检测的旁白')
    last_sound = seconds
    if gaps and gaps[-1][1] >= seconds - .02:
        last_sound = gaps[-1][0]
    # Include the handoff from the final body sentence to the spoken invitation.
    closing_passage = captions[max(0, first-1)]['start']
    pauses = [g for g in gaps if min(g[1], captions[-1]['end']) - max(g[0], closing_passage) > 1.2]
    permitted = ending.get('pauses', [])
    if not isinstance(permitted, list):
        raise ValueError('ending.pauses 应为已试听的停顿清单')
    acknowledged = set()
    for pause in permitted:
        if not isinstance(pause, dict) or not isinstance(pause.get('reason'), str) or not pause['reason'].strip():
            raise ValueError('保留片尾停顿须注明 after 对应的 cue 和实际用途')
        acknowledged.add(cue_index(ids, pause.get('after')))
    for a, b in pauses:
        if not any(i+1 < len(captions) and captions[i]['end'] <= a+.2 and captions[i+1]['start'] >= b-.2
                   and a-captions[i]['end'] <= .2 for i in acknowledged):
            raise ValueError(f'片尾从 {a:.2f} 到 {b:.2f} 秒有长停顿，请听查衔接')
    return last_sound, pauses, pcm16


def story_review(plan, captions, ids, shots, audio, seconds, characters=None):
    scope = plan.get('scope', 'full')
    full = scope == 'full'
    coverage = plan.get('coverage', {})
    spans = script_coverage(plan, captions, ids)
    for span in spans.values():
        span['start'] = captions[span.pop('first')]['start']
        span['end'] = captions[span.pop('last')]['end']
    intro=next((i for i,s in enumerate(shots) if (s.get('map') or {}).get('mode')=='intro'),0)
    after=intro+1
    if full and (len(shots) <= after or shots[after]['kind'] == 'map'):
        raise ValueError('全国地图后接本城具体场景')
    if full and any(not str(s.get('credit') or '').strip() for s in shots if s['kind'] != 'map'):
        raise ValueError('完整城市片的实景或示意图须用 credit 登记作者与来源，供片尾详表使用')
    reveals = timed_reveals(plan, coverage, captions, ids, spans, characters)
    ending = plan.get('ending')
    if ending is None and full:
        raise ValueError('完整城市片须指定 ending 的收尾旁白 cue 与简短出处 credits')
    report = dict(scope=scope, coverage=spans)
    if ending is None:
        first_scene = shots[after]['start'] if len(shots)>after else seconds
        check_opening_invitation(plan, [c['text'] for c in captions if c['end'] <= first_scene])
        return reveals, None, report
    if not isinstance(ending, dict):
        raise ValueError('ending 应为片尾配置')
    first = cue_index(ids, ending.get('cue'))
    outro_start = captions[first]['start']
    if full and (not first or any(span['end'] > outro_start for span in spans.values())):
        raise ValueError('片尾邀约应在正文题材讲完后')
    opening_end = shots[after]['start'] if len(shots)>after else captions[0]['end']
    opening = [c['text'] for c in captions[:first] if c['start'] < opening_end]
    closing = [c['text'] for c in captions[first:]]
    check_opening_invitation(plan, [c['text'] for c in captions[:first] if c['end'] <= opening_end])
    if repeated_invitation(opening, closing):
        raise ValueError('片尾重复片头邀约，请从最后场景换一个观众能回答的问题')
    if intro:
        check_opening_invitation({**plan,'opening_mentions':[]}, [c['text'] for c in captions
                                   if c['start']>=shots[intro]['start'] and c['end']<=opening_end])
    lines = ending.get('credits')
    if not isinstance(lines, list) or not 1 <= len(lines) <= 3 or any(
            not isinstance(s, str) or not s.strip() or len(s) > 40 for s in lines):
        raise ValueError('片尾 credits 使用 1–3 行短署名，每行最多 40 字；完整来源另附')
    last_sound, pauses, pcm16 = closing_audio(audio, seconds, captions, first, ending, ids)
    card_start = max(last_sound, captions[-1]['end']) + .45
    report['ending'] = dict(start=outro_start, credits_start=card_start,
                            long_pauses=pauses,
                            pcm16_checked=pcm16)
    credits = dict(start=card_start, end=card_start + 4, lines=lines)
    if 'credit_cues' in ending:
        cues = ending['credit_cues']
        if not isinstance(cues, list) or len(cues) != len(lines):
            raise ValueError('片尾每组署名须配一个照片或三维镜头 cue')
        pictures = {entry.get('cue'): shot['file'] for entry, shot in zip(plan['shots'], shots)
                    if shot['kind'] == 'image' and 'cue' in entry}
        pictures.update({entry['cue']: shot['roamPoster'] for entry,shot in zip(plan['shots'],shots)
                         if 'cue' in entry and shot.get('roamPoster')})
        cards = []
        for cue, line in zip(cues, lines):
            role, _, source = line.partition('　')
            if not isinstance(cue, str) or cue not in pictures or not role.strip() or not source.strip():
                raise ValueError('电影片尾须指定照片或三维镜头 cue，署名使用“类别　出处”格式')
            cards.append(dict(file=pictures[cue], role=role.strip(), source=source.strip()))
        # One continuous roll across the photo dissolves. Leave time for the final baseline to exit.
        seconds = (720 + len(cards) * 160 + 76) / 68
        credits.update(cards=cards, roll=True, secondsPerCard=seconds / len(cards), end=card_start + seconds)
    return reveals, credits, report
