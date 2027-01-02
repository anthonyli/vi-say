# SPDX-License-Identifier: Apache-2.0
"""Build project-local landmarks from small, repeatable JSON descriptions."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import re

from city_arch import Arch, arch_meshes, COLORS as ARCH_COLORS
from city_bridge import ArchBridge, bridge_meshes, COLORS as BRIDGE_COLORS
from city_gate import Gate, gate_meshes, COLORS as GATE_COLORS
from city_ferry import Ferry, ferry_meshes, COLORS as FERRY_COLORS
import city_kit_bowl as bowl
import city_kit_bun as bun
import city_kit_pagoda as pagoda
import city_tower as tower
import city_wheel as wheel
from city_geometry import glb_bytes
from city_hall import Hall, hall_meshes, COLORS as HALL_COLORS
from city_panel import Panel, panel_meshes, PRINT_UV, COLORS as PANEL_COLORS


# A new family supplies one runnable example, its own geometry and named finishes.
MODELS = {
    'hip_hall': (Hall(width=12, depth=8, eave=5, rise=2.1), hall_meshes, HALL_COLORS),
    'stone_arch': (Arch(), arch_meshes, ARCH_COLORS),
    'arch_bridge': (ArchBridge(), bridge_meshes, BRIDGE_COLORS),
    'stone_gate': (Gate(), gate_meshes, GATE_COLORS),
    'glass_tower': (tower.Tower(), tower.tower_meshes, tower.COLORS),
    'ferry': (Ferry(), ferry_meshes, FERRY_COLORS),
    'ferris_wheel': (wheel.Wheel(), wheel.wheel_meshes, wheel.COLORS),
    'printed_panel': (Panel(), panel_meshes, PANEL_COLORS),
    'stone_pagoda': (pagoda.Pagoda(), pagoda.pagoda_meshes, pagoda.COLORS),
    'porcelain_bowl': (bowl.Bowl(), bowl.bowl_meshes, bowl.COLORS),
    'pleated_bun': (bun.Bun(), bun.bun_meshes, bun.COLORS),
}

SURFACES = {
    'glass_tower': (tower.tower_textures, tower.FINISHES),
    'stone_pagoda': (pagoda.pagoda_textures, pagoda.FINISHES),
    'porcelain_bowl': (bowl.bowl_textures, bowl.FINISHES),
    'pleated_bun': (bun.bun_textures, bun.FINISHES),
}


def example(kind):
    dimensions, _, colors = MODELS[kind]
    return dict(kind=kind, dimensions=asdict(dimensions), colors=colors.copy())


def build(recipe, output, *, detail='street', base=Path('.')):
    if not isinstance(recipe, dict) or recipe.keys() - {'kind', 'dimensions', 'colors', 'artwork'}:
        raise ValueError('模型配置接受 kind、dimensions、colors，印刷板和石牌坊可加 artwork')
    kind = recipe.get('kind')
    if not isinstance(kind, str) or kind not in MODELS:
        raise ValueError('可用的模型类型为 ' + ', '.join(MODELS))
    if detail not in ('street', 'close'):
        raise ValueError('景别使用 street 或 close')
    if output.suffix.lower() != '.glb':
        raise ValueError('输出路径须以 .glb 结尾')
    sample, make, colors = MODELS[kind]
    dimensions = recipe.get('dimensions')
    changes = recipe.get('colors', {})
    if not isinstance(dimensions, dict):
        raise ValueError('dimensions 需要本期尺寸')
    if (not isinstance(changes, dict) or changes.keys() - colors.keys()
            or any(not isinstance(c, str) or not re.fullmatch('#[0-9a-fA-F]{6}', c) for c in changes.values())):
        raise ValueError('颜色请用示例中的部件名及 #rrggbb 色值')
    try:
        spec = type(sample)(**dimensions)
    except TypeError as error:
        raise ValueError(f'请按 {kind} 示例检查尺寸字段，{error}') from error
    parts = make(spec, detail=detail == 'close')
    palette = {**colors, **changes}
    textures, finishes = {}, {}
    if kind in SURFACES:
        paint, defaults = SURFACES[kind]
        textures = paint(parts, spec, detail == 'close')
        finishes = {k: v for k, v in defaults.items() if k in parts}
    if 'artwork' in recipe:
        image = recipe['artwork']
        if not isinstance(spec, (Panel, Gate)) or not isinstance(image, str) or not image.strip():
            raise ValueError('artwork 只适用于 printed_panel、stone_gate，填写相对于配置文件的本地图案路径')
        textures['Print'] = (PRINT_UV, (base / image).read_bytes())
    data = glb_bytes('Landmark', {key: (mesh, palette[key]) for key, mesh in parts.items()},
                     textures=textures, finishes=finishes)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('xb') as stream:
        stream.write(data)
    return dict(model=str(output), kind=kind, detail=detail, bytes=len(data),
                triangles=sum(len(m.positions)//3 for m in parts.values()),
                height_m=round(max(p[1] for m in parts.values() for p in m.positions), 4))


def main(argv):
    parser = argparse.ArgumentParser(prog='production.py city-model', description='按本期尺寸生成独立的米制 GLB')
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--example', choices=sorted(MODELS), help='输出可修改的示意参数 JSON')
    source.add_argument('recipe', nargs='?', type=Path, help='本期参数 JSON')
    parser.add_argument('--output', type=Path, help='新 GLB 文件，保留已有版本')
    parser.add_argument('--detail', choices=('street', 'close'), default='street', help='街区轻量版或近景细节版')
    args = parser.parse_args(argv)
    if args.example:
        if args.output:
            parser.error('--example 输出到标准输出，不指定 --output')
        result = example(args.example)
    else:
        if not args.output:
            parser.error('生成模型需要 --output')
        try:
            result = build(json.loads(args.recipe.read_text(encoding='utf-8')), args.output,
                           detail=args.detail, base=args.recipe.parent)
        except (ValueError, OSError, OverflowError) as error:
            parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))
