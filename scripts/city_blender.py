# SPDX-License-Identifier: Apache-2.0
"""Create an editable, packed Blender street scene from the actual preview camera track."""

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path


def executable():
    for app in (
        os.environ.get('BLENDER_BIN'),
        shutil.which('blender'),
        '/Applications/Blender.app/Contents/MacOS/Blender',
    ):
        if app and Path(app).is_file() and os.access(app, os.X_OK):
            return app
    return None


def export(directory, target, *, required=True, building=False):
    from preview_versions import file_hash

    seal = json.loads((directory / 'city-edition.json').read_text(encoding='utf-8'))['hashes']
    inputs = ['城市模型.glb', '镜头节奏.json', '运镜.json']
    if (directory / 'timeline.js').is_file() or 'timeline.js' in seal:
        inputs.append('timeline.js')
    for name in inputs:
        if not building and name not in seal:
            raise ValueError('三维工程输入未纳入本版清单 ' + name)
        if name in seal and file_hash(directory / name) != seal[name]:
            raise ValueError('三维工程输入已改变 ' + name)
    program = executable()
    if not program:
        if required:
            raise ValueError('未找到 Blender，请设置 BLENDER_BIN 或用运镜.json 和城市模型.glb 编辑')
        return False
    if os.path.lexists(target):
        raise FileExistsError(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            str(program),
            '--background',
            '--factory-startup',
            '--disable-autoexec',
            '--python-exit-code',
            '1',
            '--python',
            str(Path(__file__).resolve()),
            '--',
            str(directory.resolve()),
            str(target.resolve()),
        ],
        check=True,
    )
    if not target.is_file() or target.stat().st_size < 512:
        raise ValueError('Blender 未写入可编辑的城市工程')
    return True


def scene_scale(root, stops):
    """Metres per Blender unit, including local projections in older packed edits."""
    path = root / 'timeline.js'
    if path.is_file():
        # Read the JSON literal only. Never execute a preview script in Blender.
        text = path.read_text(encoding='utf-8-sig').partition('=')[2].strip().rstrip(';')
        roam = json.loads(text)['props'].get('roam', {})
        if 'metresPerUnit' in roam:
            scale = roam['metresPerUnit']
            if type(scale) not in (int, float) or not math.isfinite(scale) or scale <= 0:
                raise ValueError('城市模型的 metresPerUnit 必须为正数')
            return scale
        if roam.get('metric'):
            return 1
    # Legacy tracks have no scale. Measure the longest baseline to avoid tiny deltas.
    points = [s for s in stops if all(k in s for k in ('lon', 'lat', 'mapPoint'))]
    if len(points) >= 2:
        a = points[0]
        b = max(points, key=lambda p: math.dist(p['mapPoint'], a['mapPoint']))
        span = math.dist(a['mapPoint'], b['mapPoint'])
        if span:
            lat = math.radians((a['lat'] + b['lat']) / 2)
            dx = math.remainder(b['lon'] - a['lon'], 360) * math.cos(lat)
            return 111320 * math.hypot(dx, b['lat'] - a['lat']) / span or 5
    return 5


def light_keys(shots, track):
    """Use only sampled street frames. Hold each state right up to the next cut."""
    keys = {}
    current = None
    index = 0
    for frame, _, _ in track:
        while index < len(shots) and shots[index]['last'] <= frame:
            index += 1
        night = index < len(shots) and shots[index]['first'] <= frame and bool(shots[index].get('night'))
        if night != current:
            if current is not None:
                keys[frame] = current
            keys[frame + 1] = current = night
    return keys


def animate(target, prop, keys, day, night):
    for frame, dark in keys.items():
        setattr(target, prop, night if dark else day)
        target.keyframe_insert(data_path=prop, frame=frame)


def windows(tree, shader, keys, scale):
    """Project a storey grid onto vertical faces without changing GLB vertex colours."""
    def node(kind, x, y, **attrs):
        n = tree.nodes.new('ShaderNode' + kind)
        n.location = (x, y)
        for k, v in attrs.items():
            setattr(n, k, v)
        return n

    def math_node(op, a, b, x, y):
        n = node('Math', x, y, operation=op)
        tree.links.new(a, n.inputs[0])
        if isinstance(b, float):
            n.inputs[1].default_value = b
        else:
            tree.links.new(b, n.inputs[1])
        return n.outputs[0]

    link = tree.links.new
    geo = node('NewGeometry', -2060, -360)
    tangent = node('VectorMath', -1840, -410, operation='CROSS_PRODUCT')
    link(geo.outputs['True Normal'], tangent.inputs[0])
    tangent.inputs[1].default_value = (0, 0, 1)
    along = node('VectorMath', -1630, -410, operation='DOT_PRODUCT')
    link(geo.outputs['Position'], along.inputs[0])
    link(tangent.outputs[0], along.inputs[1])
    height = node('SeparateXYZ', -1640, -690)
    link(geo.outputs['Position'], height.inputs[0])
    uv = node('CombineXYZ', -1430, -490)
    link(along.outputs['Value'], uv.inputs[0])
    link(height.outputs['Z'], uv.inputs[1])
    # Exclude roofs and vegetation in older meshes that combine multiple surfaces.
    slope = node('SeparateXYZ', -1840, -900)
    link(geo.outputs['True Normal'], slope.inputs[0])
    nz = slope.outputs['Z']
    wall = math_node('LESS_THAN', math_node('MULTIPLY', nz, nz, -1610, -900), .025, -1400, -900)
    grid = node('TexBrick', -1230, -460, offset=0)
    grid.label = '按实际楼层高度分窗'
    link(uv.outputs[0], grid.inputs['Vector'])
    for key, value in (
        ('Color1', (0, 0, 0, 1)), ('Color2', (1, 1, 1, 1)), ('Mortar', (0, 0, 0, 1)),
        ('Scale', scale), ('Brick Width', 3.1), ('Row Height', 3.55),
        ('Mortar Size', .55), ('Mortar Smooth', .16),
    ):
        grid.inputs[key].default_value = value
    panes = math_node('MULTIPLY', grid.outputs['Color'], wall, -970, -440)
    glass = node('MixRGB', -460, -220)
    glass.label = '玻璃与原墙面'
    color = shader.inputs['Base Color']
    if color.is_linked:
        link(color.links[0].from_socket, glass.inputs[1])
    else:
        glass.inputs[1].default_value = color.default_value
    glass.inputs[2].default_value = (.046, .092, .13, 1)
    mask = math_node('GREATER_THAN', panes, .08, -720, -270)
    link(mask, glass.inputs[0])
    link(glass.outputs[0], color)
    # Glass catches a directional glint, while plaster stays matte.
    roughness = node('MapRange', -430, -920)
    roughness.inputs['To Min'].default_value = .81
    roughness.inputs['To Max'].default_value = .23
    link(mask, roughness.inputs['Value'])
    link(roughness.outputs[0], shader.inputs['Roughness'])
    lit = math_node('GREATER_THAN', panes, .65, -720, -640)
    power = node('Math', -450, -670, operation='MULTIPLY')
    link(lit, power.inputs[0])
    animate(power.inputs[1], 'default_value', keys, 0, 1.15)
    shader.inputs['Emission Color'].default_value = (1, .53, .19, 1)
    link(power.outputs[0], shader.inputs['Emission Strength'])


def surface_relief(tree, shader, scale, foliage):
    """World-scale detail survives a change of map projection or export scale."""
    link = tree.links.new
    geo = tree.nodes.new('ShaderNodeNewGeometry')
    geo.location = (-1460, -560)
    noise = tree.nodes.new('ShaderNodeTexNoise')
    noise.location = (-1220, -560)
    noise.label = '叶簇' if foliage else '瓦面风化'
    noise.inputs['Scale'].default_value = scale / (.55 if foliage else 1.85)
    noise.inputs['Detail'].default_value = 3
    noise.inputs['Roughness'].default_value = .64
    link(geo.outputs['Position'], noise.inputs['Vector'])
    bump = tree.nodes.new('ShaderNodeBump')
    bump.location = (-700, -660)
    bump.inputs['Strength'].default_value = .67 if foliage else .32
    bump.inputs['Distance'].default_value = (.26 if foliage else .035) / scale
    link(noise.outputs['Fac'], bump.inputs['Height'])
    link(bump.outputs['Normal'], shader.inputs['Normal'])
    color = shader.inputs['Base Color']
    shade = tree.nodes.new('ShaderNodeMixRGB')
    shade.location = (-470, -290)
    shade.blend_type = 'MULTIPLY'
    shade.inputs[0].default_value = .51 if foliage else .26
    if color.is_linked:
        link(color.links[0].from_socket, shade.inputs[1])
    else:
        shade.inputs[1].default_value = color.default_value
    link(noise.outputs['Fac'], shade.inputs[2])
    link(shade.outputs[0], color)


def street_materials(scene, keys, scale):
    # Only adjust the street builder's materials or explicit nightOnly emitters.
    processed = set()
    for obj in scene.objects:
        if obj.type != 'MESH':
            continue
        if obj.name == 'Tree canopy' and len(obj.data.materials) == 1:
            faces = obj.data.polygons
            faces.foreach_set('use_smooth', bytes([1]) * len(faces))
        for mat in obj.data.materials:
            if not mat or mat in processed or not mat.node_tree:
                continue
            tree = mat.node_tree
            shader = next((n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
            if obj.name == 'City terrain and streets' and not shader:
                # The glTF unlit importer bypasses shadows and emits at midday brightness
                # even at night. Keep its packed texture but let it receive real light.
                texture = next((n for n in tree.nodes if n.type == 'TEX_IMAGE'), None)
                out = next((n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL'), None)
                if texture and out:
                    shader = tree.nodes.new('ShaderNodeBsdfPrincipled')
                    shader.location = (out.location.x - 320, out.location.y + 440)
                    shader.inputs['Roughness'].default_value = .96
                    shader.inputs['Specular IOR Level'].default_value = .12
                    tree.links.new(texture.outputs['Color'], shader.inputs['Base Color'])
                    tree.links.new(shader.outputs[0], out.inputs['Surface'])
            if not shader:
                continue
            if mat.get('nightOnly'):
                strength = shader.inputs['Emission Strength']
                animate(strength, 'default_value', keys, 0, strength.default_value)
            elif mat.name in ('Building walls', 'Shop windows', 'Timber windows') and shader.inputs['Emission Color'].is_linked:
                animate(shader.inputs['Emission Strength'], 'default_value', keys, .008, 1.72)
            elif mat.name == 'Building walls' or obj.name == 'Buildings and vegetation':
                windows(tree, shader, keys, scale)
            elif mat.name == 'Street lamps':
                shader.inputs['Emission Color'].default_value = (1, .396, .058, 1)
                animate(shader.inputs['Emission Strength'], 'default_value', keys, .18, 5.0)
            elif mat.name in ('Tree canopy', 'Street trim', 'Roof tiles') and not shader.inputs['Normal'].is_linked:
                shader.inputs['Roughness'].default_value = {
                    'Tree canopy': .88, 'Street trim': .51, 'Roof tiles': .71,
                }[mat.name]
                if mat.name != 'Street trim':
                    surface_relief(tree, shader, scale, mat.name == 'Tree canopy')
            processed.add(mat)


def setup_light(scene, keys, scale):
    import bpy
    from mathutils import Vector

    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 32
    scene.cycles.max_bounces = 4
    scene.cycles.use_denoising = True
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = scale
    world = bpy.data.worlds.new('城市天空')
    scene.world = world
    if not world.node_tree:
        world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == 'BACKGROUND')
    animate(bg.inputs['Color'], 'default_value', keys, (.69, .83, 1, 1), (.25, .42, .86, 1))
    animate(bg.inputs['Strength'], 'default_value', keys, .56, .16)
    for obj in scene.objects:
        if (obj.type == 'LIGHT' and obj.data.type in ('POINT', 'SPOT')
                and (obj.get('nightOnly') or obj.data.get('nightOnly'))):
            # The glTF importer converts photometric values to watts. The
            # street preview uses an inverse-square falloff in map units.
            obj.data.shadow_soft_size = .42 / scale
            animate(obj.data, 'energy', keys, 0, obj.data.energy * 683)
    sun = bpy.data.lights.new('日光', 'SUN')
    sun.angle = math.radians(3.2)
    sun.use_shadow = True
    animate(sun, 'energy', keys, 3.05, .73)
    animate(sun, 'color', keys, (1, .795, .61), (.27, .426, 1))
    light = bpy.data.objects.new('日光', sun)
    # Three's (-1.1, 1.45, .71), transformed from Y up to Blender Z up.
    light.rotation_euler = Vector((1.1, .71, -1.45)).to_track_quat('-Z', 'Y').to_euler()
    scene.collection.objects.link(light)
    street_materials(scene, keys, scale)


def assemble(root, destination):
    import bpy
    from mathutils import Vector

    def convert(q):
        return Vector((q[0], -q[2], q[1]))

    data = json.loads((root / '运镜.json').read_text(encoding='utf-8'))
    shots = json.loads((root / '镜头节奏.json').read_text(encoding='utf-8'))
    track = data['cameras']
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = '市区运镜'
    scene.render.fps = data['fps']
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.frame_start = track[0][0] + 1
    scene.frame_end = track[-1][0] + 1
    # Use the same asset as the interactive camera, with the standard glTF Y-up transform.
    bpy.ops.import_scene.gltf(filepath=str(root / '城市模型.glb'))
    if not any(o.type == 'MESH' for o in scene.objects):
        raise ValueError('城市模型缺少网格')
    lens = bpy.data.cameras.new('街区相机')
    lens.sensor_fit = 'VERTICAL'
    lens.angle_y = math.radians(37)
    lens.clip_start = 0.01
    lens.clip_end = 1000000
    camera = bpy.data.objects.new(lens.name, lens)
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.rotation_mode = 'QUATERNION'
    last = None
    for frame, eye, target in track:
        camera.location = convert(eye)
        rot = (convert(target) - camera.location).to_track_quat('-Z', 'Y')
        if last is not None and rot.dot(last) < 0:
            rot.negate()
        camera.rotation_quaternion = last = rot
        for name in ('location', 'rotation_quaternion'):
            camera.keyframe_insert(data_path=name, frame=frame + 1)
    # Expose one polyline per route in the editor. The screen-space ink is a film layer.
    lines = bpy.data.collections.new('分段路线')
    scene.collection.children.link(lines)
    for i, stop in enumerate(shots['routeStops']):
        scene.timeline_markers.new(stop['label'], frame=stop['first'] + 1)
        if not i:
            continue
        curve = bpy.data.curves.new(stop['label'], 'CURVE')
        curve.dimensions = '3D'
        spline = curve.splines.new('POLY')
        spline.points.add(len(stop['path']) - 1)
        for point, (x, z, y) in zip(spline.points, stop['path']):
            point.co = (x, -z, y + 0.25, 1)
        line = bpy.data.objects.new(stop['label'], curve)
        line.show_in_front = True
        line.hide_render = True
        lines.objects.link(line)
    keys = light_keys(shots['shots'], track)
    setup_light(scene, keys, scene_scale(root, shots['routeStops']))
    scene['street_frames'] = [row[0] for row in track]
    scene.frame_set(scene.frame_start)
    for area in bpy.context.screen.areas if bpy.context.screen else []:
        if area.type == 'VIEW_3D':
            area.spaces.active.clip_end = lens.clip_end
            area.spaces.active.region_3d.view_perspective = 'CAMERA'
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(destination), compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(destination), load_ui=False)
    scene = bpy.context.scene
    if not scene.camera or len(scene.timeline_markers) < len(shots['routeStops']):
        raise RuntimeError('Blender 工程缺少站点或相机')
    for frame, dark in keys.items():
        scene.frame_set(frame)
        if (bpy.data.lights['日光'].energy < 1) != dark:
            raise RuntimeError('重开工程后日夜光照与镜头不一致')
    for frame, eye, target in (track[0], track[len(track) // 2], track[-1]):
        scene.frame_set(frame + 1)
        if (scene.camera.location - convert(eye)).length > max(0.01, convert(eye).length * 1e-6):
            raise RuntimeError('重开工程后机位不一致')
        look = scene.camera.rotation_quaternion @ Vector((0, 0, -1))
        if look.dot((convert(target) - convert(eye)).normalized()) < 0.9999:
            raise RuntimeError('重开工程后视线不一致')
    print('Verified Blender route camera', len(track), 'frames', len(shots['routeStops']), 'stops')


def audit_frames(shots, track):
    """Pick comparable visual checks from recorded street frames, never across cuts."""
    picks = {}
    def consider(name, value, frame):
        if name not in picks or value > picks[name][0]:
            picks[name] = value, frame

    i = 0
    last = None
    for frame, eye, target in track:
        while i < len(shots) and frame >= shots[i]['last']:
            i += 1
            last = None
        if i == len(shots) or frame < shots[i]['first']:
            raise ValueError(f'市区运镜第 {frame} 帧不在本版镜头内')
        distance = math.dist(eye, target)
        if not math.isfinite(distance) or distance <= 0:
            raise ValueError(f'市区运镜第 {frame} 帧视线无效')
        consider('夜景近处' if shots[i].get('night') else '日景近处', -distance, frame)
        consider('最高俯瞰', eye[1] - target[1], frame)
        direction = tuple((a-b)/distance for a, b in zip(target, eye))
        if last and last[0] == frame-1:
            turn = math.dist(direction, last[1])
            if turn > 1e-6:
                consider('视线转动最快', turn, frame)
        last = (frame, direction)
    if not picks:
        raise ValueError('本版没有可检查的市区运镜')
    return {key: item[1] for key, item in picks.items()}


def check_options(args):
    parser = argparse.ArgumentParser(description='从打包的城市 Blender 工程按运镜帧号抽查静帧')
    parser.add_argument('command', choices=['check'])
    parser.add_argument('blend', type=Path)
    parser.add_argument('--frames', nargs='+', type=int, help='从 0 起算的帧号。省略时从同目录运镜与镜头节奏自动选帧')
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--width', type=int, default=640)
    parser.add_argument('--samples', type=int, default=6)
    parser.add_argument('--threads', type=int, default=4)
    opts = parser.parse_args(args)
    if opts.blend.suffix.lower() != '.blend' or not opts.blend.is_file():
        parser.error('请提供已有的 .blend 工程')
    if opts.frames is None:
        base = opts.blend.parent
        track = json.loads((base / '运镜.json').read_text(encoding='utf-8'))['cameras']
        shots = json.loads((base / '镜头节奏.json').read_text(encoding='utf-8'))['shots']
        picked = audit_frames(shots, track)
        opts.frames = sorted(set(picked.values()))
        print('  '.join(f'{label} {frame}' for label, frame in picked.items()))
    if any(n < 0 for n in opts.frames) or len(set(opts.frames)) != len(opts.frames):
        parser.error('帧号应为不重复的非负整数')
    if min(opts.width, opts.samples, opts.threads) < 1:
        parser.error('画幅宽度、采样次数和线程数均需为正数')
    opts.files = [opts.output_dir / f'frame-{frame:06d}.png' for frame in opts.frames]
    for path in opts.files:
        if os.path.lexists(path):
            raise FileExistsError(path)
    return opts


def render_samples(opts):
    import bpy

    bpy.ops.wm.open_mainfile(filepath=str(opts.blend.resolve()), load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    frames = set(scene.get('street_frames', ()))
    for frame in opts.frames:
        if not scene.frame_start <= frame + 1 <= scene.frame_end or frames and frame not in frames:
            raise ValueError(f'第 {frame} 帧没有市区运镜，请使用运镜.json 内的帧号')
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = opts.samples
    scene.cycles.use_denoising = True
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = opts.width
    scene.render.resolution_y = max(1, round(opts.width * 9 / 16))
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.use_persistent_data = len(opts.frames) > 1
    opts.output_dir.mkdir(parents=True, exist_ok=True)
    for frame, path in zip(opts.frames, opts.files):
        scene.frame_set(frame + 1)
        scene.render.filepath = str(path.resolve())
        bpy.ops.render.render(write_still=True)


def check(args):
    opts = check_options(args)
    if '--frames' not in args and not any(arg.startswith('--frames=') for arg in args):
        args = [*args, '--frames', *map(str, opts.frames)]
    program = executable()
    if not program:
        raise ValueError('未找到 Blender，请设置 BLENDER_BIN')
    subprocess.run(
        [
            str(program), '--background', '--factory-startup', '--disable-autoexec',
            '--threads', str(opts.threads), '--python-exit-code', '1',
            '--python', str(Path(__file__).resolve()), '--', '--render', *args,
        ],
        check=True,
    )
    for path in opts.files:
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError('未生成抽查静帧 ' + str(path))
        print(path)


if __name__ == '__main__':
    if '--' not in sys.argv:
        check(sys.argv[1:])
    else:
        arguments = sys.argv[sys.argv.index('--') + 1 :]
        if arguments[0] == '--render':
            render_samples(check_options(arguments[1:]))
        else:
            folder, output = arguments
            assemble(Path(folder), Path(output))
