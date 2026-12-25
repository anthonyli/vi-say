# SPDX-License-Identifier: Apache-2.0
"""Create an editable, packed Blender street scene from the actual preview camera track."""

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
    for name in ('城市模型.glb', '镜头节奏.json', '运镜.json'):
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
    sun = bpy.data.lights.new('日光', 'SUN')
    sun.energy = 3.0
    light = bpy.data.objects.new('日光', sun)
    light.rotation_euler = (0.47, -0.6, -0.2)
    scene.collection.objects.link(light)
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
    for frame, eye, target in (track[0], track[len(track) // 2], track[-1]):
        scene.frame_set(frame + 1)
        if (scene.camera.location - convert(eye)).length > max(0.01, convert(eye).length * 1e-6):
            raise RuntimeError('重开工程后机位不一致')
        look = scene.camera.rotation_quaternion @ Vector((0, 0, -1))
        if look.dot((convert(target) - convert(eye)).normalized()) < 0.9999:
            raise RuntimeError('重开工程后视线不一致')
    print('Verified Blender route camera', len(track), 'frames', len(shots['routeStops']), 'stops')


if __name__ == '__main__':
    folder, output = sys.argv[sys.argv.index('--') + 1 :]
    assemble(Path(folder), Path(output))
