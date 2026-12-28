# SPDX-License-Identifier: Apache-2.0
"""Render explicit GLB camera tracks in Blender. Inputs come from the city compiler."""

import hashlib
import json
import math
from pathlib import Path
import sys


def settings(value):
    """Plain numeric tuning only. No project-supplied executable or output path."""
    defaults = dict(samples=8, width=1920, light_scale=1, exposure=0, soft_radius=.25)
    if not isinstance(value, dict) or value.keys() - defaults.keys():
        raise ValueError('cycles 只接受 samples、width、light_scale、exposure、soft_radius')
    data = {**defaults, **value}
    if not all(type(x) in (float, int) and math.isfinite(x) for x in data.values()):
        raise ValueError('cycles 参数必须为有限数值')
    if type(data['width']) is not int or not 320 <= data['width'] <= 3840 or data['width'] % 16:
        raise ValueError('cycles.width 需为 320 至 3840 之间的 16 的倍数')
    if type(data['samples']) is not int or not 1 <= data['samples'] <= 4096:
        raise ValueError('cycles.samples 需为 1 至 4096 的整数')
    if not 0 <= data['light_scale'] <= 1000 or not -12 <= data['exposure'] <= 12 or not 0 <= data['soft_radius'] <= 100:
        raise ValueError('请检查 cycles 灯光、曝光和柔光半径')
    return data


def create_scene(model, job):
    import bpy
    from mathutils import Vector

    options = settings(job['settings'])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = job['fps']
    scene.frame_start, scene.frame_end = 1, len(job['track'])
    bpy.ops.import_scene.gltf(filepath=str(model))
    if not any(obj.type == 'MESH' for obj in scene.objects):
        raise ValueError('没有可渲染的三维建筑')
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = options['samples']
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.render.use_persistent_data = True
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = options['width']
    scene.render.resolution_y = options['width'] * 9 // 16
    scene.render.image_settings.file_format = 'JPEG'
    scene.render.image_settings.quality = 98
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.view_settings.exposure = options['exposure']
    night = job['night']
    world = bpy.data.worlds.new('环境光')
    scene.world = world
    world.color = (.021, .032, .061) if night else (.40, .49, .63)
    # The KHR_lights_punctual importer converts candela to Blender's watts.
    # Keep a scene-level trim explicit so inherited lighting can be calibrated.
    for obj in scene.objects:
        if obj.type == 'LIGHT' and obj.data.type in ('POINT', 'SPOT'):
            obj.data.energy *= options['light_scale']
            obj.data.shadow_soft_size = options['soft_radius']
        if obj.name == 'SkyDome':
            obj.visible_shadow = obj.visible_diffuse = obj.visible_glossy = False
    for name, pos, color, power in (
        ('主光', (-1.1, -.71, 1.45), (.38, .56, 1) if night else (1, .81, .59), .46 if night else 3.08),
        ('轮廓光', (1, .96, .54), (.61, .83, 1), .28 if night else .37),
    ):
        light = bpy.data.lights.new(name, 'SUN')
        light.energy = power
        light.color = color
        light.angle = math.radians(3)
        obj = bpy.data.objects.new(name, light)
        obj.location = pos
        obj.rotation_euler = (-Vector(pos)).to_track_quat('-Z', 'Y').to_euler()
        scene.collection.objects.link(obj)

    def z_up(v):
        return Vector((v[0], -v[2], v[1]))

    lens = bpy.data.cameras.new('建筑相机')
    lens.sensor_fit = 'VERTICAL'
    lens.angle_y = math.radians(37)
    lens.clip_start, lens.clip_end = .005, 100000
    camera = bpy.data.objects.new(lens.name, lens)
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.rotation_mode = 'QUATERNION'
    last = None
    for i, (eye, aim) in enumerate(job['track'], 1):
        camera.location = z_up(eye)
        rot = (z_up(aim) - camera.location).to_track_quat('-Z', 'Y')
        if last is not None and rot.dot(last) < 0:
            rot.negate()
        camera.rotation_quaternion = last = rot
        for prop in ('location', 'rotation_quaternion'):
            camera.keyframe_insert(data_path=prop, frame=i)
    scene.frame_set(1)
    return scene


def render(root, model, selection):
    import bpy

    job = json.loads((root / 'track.json').read_text(encoding='utf-8'))
    if hashlib.sha256(model.read_bytes()).hexdigest() != job['source']:
        raise ValueError('建筑模型在渲染前发生变化')
    scene = create_scene(model, job)
    blend = root / 'scene.blend'
    if not blend.exists():
        bpy.ops.file.pack_all()
        bpy.ops.wm.save_as_mainfile(filepath=str(blend), compress=True)
    for index in selection:
        if not 0 <= index < len(job['track']):
            raise ValueError('帧号超出建筑镜头范围')
        out = root / f'{index:06d}.jpg'
        scene.frame_set(index + 1)
        frame = root / f'{index:06d}.render.jpg'
        scene.render.filepath = str(frame)
        bpy.ops.render.render(write_still=True)
        data = frame.read_bytes()
        if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
            raise RuntimeError(f'第 {index} 帧没有完整写入')
        frame.replace(out)
        out.with_suffix('.sha256').write_text(hashlib.sha256(data).hexdigest(), encoding='ascii')


if __name__ == '__main__':
    folder, source, *numbers = sys.argv[sys.argv.index('--') + 1:]
    render(Path(folder), Path(source), list(map(int, numbers)))
