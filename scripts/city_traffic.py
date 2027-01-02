# SPDX-License-Identifier: Apache-2.0
"""Generate closed, two-way road and water tracks for live-motion.mjs."""
import argparse
import cmath
import json
import math
from numbers import Integral
from pathlib import Path


def _number(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError('车船参数必须是有限数值')
    return value


def _xyz(point):
    if not isinstance(point, (list, tuple)) or len(point) != 3:
        raise ValueError('坐标需要场景中的 [X, Y, Z]')
    return list(map(_number, point))


def flow_attribute(count, ranges, indices=None):
    """Build a scalar _FLOW column for one triangle primitive before GLB export."""
    if not isinstance(count, Integral) or count <= 0:
        raise ValueError('_FLOW 顶点数量无效')
    slots = [0] * count
    for actor, start, end in ranges:
        if (any(type(i) is not int for i in (actor, start, end)) or not 1 <= actor < 4096
                or not 0 <= start < end <= count or any(slots[start:end])):
            raise ValueError('_FLOW 车辆编号或顶点范围无效，范围不能重叠')
        slots[start:end] = [actor] * (end - start)
    faces = range(count) if indices is None else indices
    if len(faces) % 3 or any(not isinstance(i, Integral) or not 0 <= i < count for i in faces):
        raise ValueError('_FLOW 需要有效的三角形索引')
    for i in range(0, len(faces), 3):
        a, b, c = faces[i:i+3]
        if not slots[a] == slots[b] == slots[c]:
            raise ValueError('同一三角形的三个顶点必须属于同一个物体')
    return slots


def _centreline(points, lane):
    """Horizontal coordinates use X + iZ. Round corners with tangent circular arcs."""
    if len(points) < 2:
        raise ValueError('中心线至少需要两个点')
    xz = [complex(x, z) for x, _, z in points]
    edges = [b-a for a, b in zip(xz, xz[1:])]
    if xz[0] == xz[-1] or any(not abs(edge) for edge in edges):
        raise ValueError('中心线必须开放，相邻点在水平面上不能重合')
    directions = [e/abs(e) for e in edges]
    line = [(xz[0], points[0][1], directions[0])]
    for i in range(1, len(points)-1):
        p, y = xz[i], points[i][1]
        before, after = directions[i-1:i+1]
        angle = cmath.phase(after / before)
        if abs(angle) < 1e-7:
            line.append((p, y, after))
            continue
        a, b = abs(edges[i-1]), abs(edges[i])
        scale = math.tan(abs(angle)/2)
        radius = min(3*lane, .45*min(a, b)/scale)
        if radius <= lane:
            raise ValueError('中心线转弯过急，内侧车道会折返。请调整拐点或车道距离')
        cut = radius * scale
        centre = p - before*cut + 1j*before*math.copysign(radius, angle)
        dy0 = (points[i-1][1]-y)*cut/a
        dy1 = (points[i+1][1]-y)*cut/b
        n = max(2, math.ceil(abs(angle)/math.radians(5)))
        for j in range(n+1):
            u = j/n
            direction = before * cmath.exp(1j*angle*u)
            pos = centre - 1j*direction*math.copysign(radius, angle)
            line.append((pos, y + dy0*(1-u)**2 + dy1*u**2, direction))
    line.append((xz[-1], points[-1][1], directions[-1]))
    return line


def _lane(line, lane):
    """Offset to the right, slow near both ends and turn clockwise onto the return lane."""
    side = [(p+1j*lane*d, y, d) for p, y, d in line]
    total = sum(abs(q[0]-p[0]) for p, q in zip(side, side[1:]))
    ramp = min(total/2, lane*3)
    marks = sorted({s for j in range(1, 9) for s in (ramp*j/8, total-ramp*j/8)})
    distance = 0.
    for (p, y, d), (q, h, e) in zip(side, side[1:]):
        length = abs(q-p)
        if not length or not math.isfinite(length):
            raise ValueError('车道出现重合点或超出有效范围')
        interior = [m for m in marks if distance+1e-9 < m < distance+length-1e-9]
        for s in [distance, *interior]:
            u = (s-distance)/length
            speed = max(0., min(1., s/ramp, (total-s)/ramp))
            yield p + u*(q-p), y + u*(h-y), d + u*(e-d), .35 + .65*speed**2*(3-2*speed)
        distance += length
    p, y, d = line[-1]
    for j in range(36):
        tangent = d * cmath.exp(-1j*math.pi*j/36)
        yield p + 1j*lane*tangent, y, tangent, .35


def _path(spec, ship):
    lane, speed = _number(spec['lane']), _number(spec['speed'])
    if min(lane, speed) <= 0:
        raise ValueError('车道半间距与速度必须大于零')
    points = [_xyz(p) for p in spec['points']]
    if ship and any(p[1] != points[0][1] for p in points):
        raise ValueError('同一航道应使用一致的水面高度')
    line = _centreline(points, lane)
    reverse = [(p, y, -d) for p, y, d in reversed(line)]
    route = [*_lane(line, lane), *_lane(reverse, lane)]
    knots = []
    time = 0.
    for i, (p, y, d, rate) in enumerate(route):
        q, h, _, _ = route[i-1]
        r, k, _, next_rate = route[(i+1) % len(route)]
        # Ships point to local +X for wakePatches. Cars point to +Z.
        yaw = math.atan2(d.real, d.imag) - (math.pi/2 if ship else 0)
        if knots:
            yaw = knots[-1][4] + math.remainder(yaw-knots[-1][4], math.tau)
        grade = (k-h)/(abs(p-q)+abs(r-p)) * d/abs(d)
        # sampleTraffic packs both components in signed 11-bit fields.
        if max(abs(grade.real), abs(grade.imag))*4096 > 1023:
            raise ValueError('道路坡度超出播放器范围，请检查坐标比例与高程')
        knots.append([time, p.real, y, p.imag, yaw, grade.real, grade.imag])
        time += 2 * math.hypot(abs(r-p), k-y) / (speed*(rate+next_rate))
        if not math.isfinite(time) or time <= knots[-1][0]:
            raise ValueError('轨迹时间异常，请检查中心线点距和速度')
    end = knots[0].copy()
    end[0] = time
    end[4] += math.tau * round((yaw-end[4])/math.tau)
    return dict(duration=time, knots=[*knots, end])


def build_traffic(recipe):
    """Compile model-space centrelines and GLB actor anchors into a live traffic document."""
    specs, raw = recipe['paths'], recipe['actors']
    if not 1 <= len(raw) < 4096:
        raise ValueError('运动物体数量应为 1 到 4095')
    groups = [[] for _ in specs]
    actors = []
    for row in raw:
        i, path = row['id'], row['path']
        if type(i) is not int or type(path) is not int or not 0 <= path < len(specs):
            raise ValueError('车船编号或路径序号无效')
        actor = dict(id=i, path=path, origin=_xyz(row['origin']), yaw=_number(row['yaw']),
                     body=row.get('body', 'car'))
        if actor['body'] not in ('ship', 'bus', 'car'):
            raise ValueError('body 需要是 ship、bus 或 car')
        if actor['body'] == 'ship':
            actor['length'] = _number(row['length'])
            if actor['length'] <= 0:
                raise ValueError('船长必须大于零')
        if 'offset' in row:
            actor['offset'] = _number(row['offset'])
        actors.append(actor)
        groups[path].append(actor)
    if sorted(a['id'] for a in actors) != list(range(1, len(raw)+1)):
        raise ValueError('车船编号须从 1 连续排列')
    paths = []
    for spec, group in zip(specs, groups):
        kinds = {a['body'] == 'ship' for a in group}
        if len(kinds) != 1:
            raise ValueError('每条路径需要绑定车辆或船只，不能混用')
        path = _path(spec, kinds.pop())
        paths.append(path)
        period = path['duration']
        for j, actor in enumerate(group):
            actor['offset'] = actor.get('offset', period*j/len(group)) % period
        if len({a['offset'] for a in group}) < len(group):
            raise ValueError('同一条路径上的车船不能重合出发')
    return dict(maxId=len(actors), actors=actors, paths=paths)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('recipe', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.recipe.resolve() == args.output.resolve():
        parser.error('输出文件不能覆盖中心线配置')
    try:
        data = build_traffic(json.loads(args.recipe.read_text(encoding='utf-8')))
        text = json.dumps(data, allow_nan=False, separators=(',', ':'))
    except (KeyError, ValueError, TypeError) as exc:
        parser.error(f'车船配置有误 {exc}')
    args.output.write_text(text, encoding='utf-8')


if __name__ == '__main__':
    main()
