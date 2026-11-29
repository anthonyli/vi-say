# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
"""Prepare a ratio-specific, locally grounded city cover and record the actual tool input."""
import hashlib
import json
from pathlib import Path

from PIL import Image
from prompt_store import save_prompt

LAYOUTS = {
    '16x9': '16:9 宽幅，左侧主标题，右侧沿景深展开本城主体。',
    '4x3': '4:3 横幅，上方标题，下方两件当地素材形成近景和后景。',
    '3x4': '3:4 竖幅，上部城市名，中下部以纵深串起地标与当地物件。',
}


def prepare(project, brief, ratio):
    doc = json.loads(brief.read_text(encoding='utf-8-sig'))
    city = doc['city'].strip()
    if not city:
        raise ValueError('填写本期城市名')
    def image(source):
        path = (brief.parent / source).resolve(strict=True)
        with Image.open(path) as im:
            im.verify()
        return str(path)
    style = image(doc['style'][ratio])
    refs = [style]
    roles = ['系列排版与字形']
    descriptions = []
    for key, role in [('place', '可辨认的本城地点'), ('detail', '和本期故事有关的当地细节')]:
        subject = doc[key]
        name, visual = subject['name'].strip(), subject['visual'].strip()
        if not name or not visual or not subject.get('source','').strip():
            raise ValueError(f'{key} 需要具体名称、可辨认的形态和出处')
        ref = image(subject['image']) if subject.get('image') else None
        if key == 'place' and not ref:
            raise ValueError('地标或当地实景需要实物参考图')
        if ref and ref not in refs:
            refs.append(ref)
            roles.append(f'{role}：{name}')
        if key == 'place' and ref == style:
            raise ValueError('地标实物参考不能只给往期风格图')
        descriptions.append(f'{role}选用{name}。保留{visual}。')
    prompt = (f'为{city}独立生成一张城市介绍系列片封面。{LAYOUTS[ratio]}'
              f'图一只参考栏目字形、亮黄色底、紫色栏目条和白色贴纸描边。'
              f'后续参考图用于还原本城主体的轮廓、材质与辨识细节。'
              + ''.join(descriptions)
              + f'全图只出现栏目名「城市介绍系列片」和主标题「{city}」。主体缩小后仍可辨认，四周留安全边距。')
    def evidence(path, role):
        return {'role': role, 'path': path, 'sha256': hashlib.sha256(Path(path).read_bytes()).hexdigest()}
    inputs = [evidence(f, role) for role, f in zip(roles, refs)]
    if inputs[0]['sha256'] == inputs[1]['sha256']:
        raise ValueError('系列风格和本期实物需要不同的图像内容')
    record = save_prompt(project, prompt, tool='imagegen', purpose=f'{city} 城市发布封面 {ratio}',
                         references=[f'{r} — {f}' for r,f in zip(roles,refs)])
    generation = {'method':'imagegen', 'city':city, 'ratio':ratio,
                  'subjects':[doc['place']['name'],doc['detail']['name']],
                  'prompt':{'path':record['path'],'sha256':record['sha256']}, 'references':inputs}
    return {**record, 'referenced_image_paths':refs, 'generation':generation}
