# SPDX-License-Identifier: Apache-2.0
"""Turn a verified shot list into cameras, model variants, and actual route stops."""

import math
import re
import shutil

import city_model
from city_geodata import project
from city_release import write_json
from city_roam import read_glb


def place(terrain, point):
    if not isinstance(point, list) or len(point) != 2:
        raise ValueError('地标 coords 需要 WGS84 [经度, 纬度]')
    x, y = project(point)
    scale = 2 ** (terrain['zoom'] - 16)
    xz = [(scale * n - terrain[k]) * terrain['size'] for n, k in zip((x, y), ('x', 'y'))]
    if not (0 <= xz[0] <= terrain['w'] and 0 <= xz[1] <= terrain['h']):
        raise ValueError('地标在本期街区之外。请换采集中心或改用独立近景')
    return xz


def ground(t, xz):
    a, b = [max(0, min(t['g'+k]-1.000001, n/t[k]*(t['g'+k]-1)))
            for k, n in zip(('w','h'), xz)]
    i = int(b)*t['gw'] + int(a)
    def sample(j):
        return t['dem'][j] + (a % 1)*(t['dem'][j+1]-t['dem'][j])
    value = (1-b%1)*sample(i) + (b%1)*sample(i+t['gw'])
    return (value-t.get('baseElevation', min(t['dem'])))*t['verticalScale']


def aerial(t, points):
    """Keep the full 37° × 16:9 camera footprint over the surveyed rectangle."""
    w, h = t['w'], t['h']
    x, z = (sum(axis)/len(points) for axis in zip(*points))
    # Start on the nearest side looking into town, so distant roofs fill the horizon.
    dx, dz = x-w/2, z-h/2
    yaw = math.atan2(dx, dz) if math.hypot(dx,dz) > min(w,h)*.13 else -.18
    x, z = min(.74*w,max(.26*w,x)), min(.74*h,max(.26*h,z))
    reach = max(min(w,h)*.42, 1.45*max(math.dist((x,z), p) for p in points))
    limit = min(reach, 2200/t['metresPerUnit'])
    half = math.tan(math.radians(37/2))
    for i in range(11):
        a, b = yaw + .24*i/10, .83 - .12*i/10
        for v in (half, -half):
            # Ray from the eye through each corner of the frame to the ground plane.
            denom = math.sin(b) - v*math.cos(b)
            for u in (half*16/9, -half*16/9):
                sx = (u*math.sin(b)*math.cos(a) - v*math.sin(a))/denom
                sz = (-u*math.sin(b)*math.sin(a) - v*math.cos(a))/denom
                for pos, extent, delta in ((x, w, sx), (z, h, sz)):
                    if abs(delta) > 1e-8:
                        limit = min(limit, .90*((extent-pos) if delta>0 else -pos)/delta)
    y = ground(t, [x,z])
    return [[x,y,z,yaw,.83,limit], [x,y,z,yaw+.24,.71,limit*.68]]


def framing(path, kind):
    """Built-in meshes are Y-up, in metres without node transforms."""
    data = read_glb(path)
    positions = [data['accessors'][p['attributes']['POSITION']]
                 for mesh in data['meshes'] for p in mesh['primitives']]
    low = [min(a['min'][i] for a in positions) for i in range(3)]
    high = [max(a['max'][i] for a in positions) for i in range(3)]
    w, h, z = [b-a for a, b in zip(low, high)]
    middle = [(a+b)/2 for a, b in zip(low, high)]
    # Account for vertical FOV, projected depth and the lower caption band.
    def point(yaw, pitch, factor):
        width = w*abs(math.cos(yaw)) + z*abs(math.sin(yaw))
        depth = w*abs(math.sin(yaw)) + z*abs(math.cos(yaw))
        height = h*math.cos(pitch) + depth*math.sin(pitch)
        distance = max(width/1.65, height)*1.55 + .5*depth
        return [middle[0], middle[1]-.045*height, middle[2], yaw, pitch, distance*factor]
    poses = [point(-.32, .33, 1.06), point(.19, .19, .95)]
    if kind == 'stone_pagoda':
        poses = [point(-.36, .27, 1.08), point(.18, .035, 1.02)]
    elif kind == 'porcelain_bowl':
        poses = [point(-.48, .86, .95), point(.22, .38, .93)]
    elif kind == 'pleated_bun':
        poses = [point(-.34, 1.13, .85), point(.21, .46, .81)]
    elif kind == 'printed_panel':
        pitch = 1.41 if z > h else .16
        poses = [point(-.08, pitch, 1.02), point(.04, pitch-.08, .92)]
    return poses, math.hypot(w, z) / 2


def make_models(entries, base, dest, terrain, route):
    shots = {}
    for key, item in entries.items():
        if not re.fullmatch(r'[\w-]{1,64}', key) or key in {'local', 'overview', 'intro', 'region', 'vista'}:
            raise ValueError('请为模型使用独立的字母、汉字、数字或下划线编号')
        label, source = item['label'], item['source']
        if not label.strip() or not source.strip():
            raise ValueError('请填写本期名称与取材依据 ' + key)
        path = dest / 'models' / (key + '.glb')
        sitefile = path
        outdoor = 'coords' in item
        if 'glb' in item:
            file = (base / item['glb']).resolve(strict=True)
            read_glb(file)
            shutil.copyfile(file, path)
            poses, radius = item['poses'], 0
            rights = item.get('rights', 'unverified')
        else:
            kind = item['kind']
            if kind not in city_model.MODELS:
                raise ValueError(f'未知构件 {kind}，也可用自建 GLB')
            recipe = city_model.example(kind)
            recipe['dimensions'].update(item.get('dimensions', {}))
            recipe['colors'].update(item.get('colors', {}))
            if 'artwork' in item:
                recipe['artwork'] = item['artwork']
            write_json(path.with_suffix('.json'), recipe)
            city_model.build(recipe, path, detail='close', base=base)
            poses, radius = framing(path, kind)
            rights = item.get('rights', 'unverified' if 'artwork' in item else 'original')
            if outdoor:
                sitefile = path.with_name(key + '.street.glb')
                if sitefile.exists():
                    raise FileExistsError(sitefile)
                city_model.build(recipe, sitefile, base=base)
        scale_note = item.get('scale_note', '')
        shot = dict(label=label, model=str(path.relative_to(dest)), poses=item.get('poses', poses),
                    credit=label + ' · ' + source, evidence=source, rights=rights, scale_note=scale_note)
        if 'tabletop' in item or item.get('kind') in ('porcelain_bowl', 'printed_panel', 'pleated_bun'):
            if type(item.get('tabletop', True)) is not bool:
                raise ValueError('tabletop 需要布尔值')
            shot['tabletop'] = item.get('tabletop', True)
        if outdoor:
            if not scale_note.strip():
                raise ValueError('地标须写明比例依据和示意部分 scale_note')
            xz = place(terrain, item['coords'])
            route['street_models'].append(dict(label=label, xz=xz, scale=1/terrain['metresPerUnit'],
                yaw=item.get('yaw', 0), model=str(sitefile.relative_to(dest)), credit=shot['credit'],
                clearance_m=item.get('clearance_m', radius), rights=rights, evidence=source))
            shot.update(landmark=label, outdoor=True)
        shots[key] = shot
    return shots


def block(story, models, plan, route, terrain):
    """Explicit scene changes only. Adjacent lines can stay on a single take."""
    shots, match, chapters, districts = [], [], [], {}
    plan['shots'] = shots
    plan.pop('match_cut', None)
    sites = {s['label']: s for s in route['street_models']}
    live = plan['realtime']
    for row in story['lines']:
        cue = row['id']
        if row.get('chapter'):
            chapters.append([cue, row['chapter']])
        if 'area' in row:
            area = dict(row['area'])
            code = str(area.pop('id'))
            if code in districts:
                raise ValueError('同一区县只指定一个跳听起点 ' + code)
            districts[code] = dict(area, cue=cue)
        scene = row.get('scene')
        if not scene:
            continue
        if scene == 'intro':
            if shots or match:
                raise ValueError('全国地图须放在开场')
            shots.append(dict(start=0, map='intro'))
            continue
        if scene == 'vista':
            if not row.get('label') or len(row.get('poses', [])) != 2:
                raise ValueError('街区定制镜头 vista 需要场景名 label 和两组机位 poses')
            shot = dict(map='local', role='vista')
        elif scene in ('local', 'region', 'overview'):
            shot = dict(map='local' if scene == 'local' else 'region')
            if scene == 'overview':
                shot['role'] = 'overview'
                if 'poses' not in row and route.get('stops'):
                    points = [place(terrain, [p['lon'],p['lat']]) for p in route['stops']]
                    shot['poses'] = aerial(terrain, points)
            if 'district' in row:
                shot['district'] = row['district']
        else:
            if scene not in models:
                raise ValueError('找不到模型 ' + scene)
            shot = dict(models[scene])
        for k in ('label','labelEn','poses','moves','night','water_y','outdoor','tabletop'):
            if k in row:
                shot[k] = row[k]
        shot['cue'] = cue
        if row.get('match'):
            if len(shots) != 1 or scene not in models:
                raise ValueError('三件实物须紧接全国地图')
            match.append(shot)
            continue
        if row.get('feature'):
            shot['featured_view'] = dict(label=row['feature'], poses=shot['poses'],
                                         mention=row.get('mention', row['feature']))
        index = len(shots) + len(match)
        if row.get('approach'):
            if row['approach'] is not True and row['approach'] != 'onsite':
                raise ValueError('approach 请选择 true 或 onsite')
            site = sites.get(shot.get('landmark'))
            if not site or not shots or shots[-1].get('map') != 'local':
                raise ValueError('approach 需要上一镜为街区和一个已配准的地标')
            arrival = shots[-1]
            x, z = site['xz']
            start = [x, ground(terrain, [x,z]), z, -.85, .65, max(28, shot['poses'][0][5]*site['scale']*3)]
            arrival.setdefault('poses', [start, start])
            arrival['join_next'] = dict(label=site['label'])
            if row['approach'] == 'onsite':
                live.setdefault('onsite', {})[str(index)] = index-1
        shots.append(shot)
    if match:
        plan['match_cut'] = match
    if not shots or shots[0].get('map') != 'intro':
        raise ValueError('首个 scene 须为 intro')
    wide = next((s for s in shots if s.get('role') == 'overview' and s.get('poses')), None)
    if wide:
        views = [dict(label='城区俯瞰', pose=wide['poses'][0])]
        angles = {}
        for s in shots:
            if s.get('landmark'):
                angles.setdefault(s['landmark'], s['poses'][0])
        for label, site in sites.items():
            if label not in angles:
                continue
            x, z = site['xz']
            pose = angles[label]
            distance = max(80 / terrain['metresPerUnit'], pose[5]*site['scale']*1.4)
            views.append(dict(label=label, pose=[x, ground(terrain,[x,z])+pose[1]*site['scale'],
                                                z, site.get('yaw',0)+pose[3], .38, distance]))
        views.append(dict(label='夜景', pose=wide['poses'][1], dusk=True))
        live['vistas'] = views
    return chapters, districts


def anchors(live, chapters, districts, rows, fps):
    from city_roam import frame
    times = {r['id']:r for r in rows}
    live['chapters'] = [[0 if cue==rows[0]['id'] else times[cue]['start'], title]
                        for cue,title in chapters]
    for code, entry in districts.items():
        item = dict(entry)
        row = times[item.pop('cue')]
        item['frame'] = frame(row['start'], fps)
        if 'through' in item:
            item['endFrame'] = frame(times[item.pop('through')]['end'], fps)
        live.setdefault('districtStories', {})[code] = item
