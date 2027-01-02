# SPDX-License-Identifier: Apache-2.0
"""Bake the offline street player's contact, sun and lamp channels in local XZ space."""

from io import BytesIO
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

# Direction from the ground to the key light in live-light.mjs. Map north is -Z.
SUN = (-1.1, .86, .51)
# Full widths in metres, matching ROAD_STYLE in route-model.js.
WIDTHS = dict(motorway=22, trunk=20, primary=17, secondary=14, tertiary=11.5,
              minor=9, service=7, path=3.2)


class Grid:
    def __init__(self, terrain):
        self.w, self.h = terrain['w'], terrain['h']
        self.units = terrain['metresPerUnit']
        if not all(math.isfinite(n) and n > 0 for n in (self.w, self.h, self.units)):
            raise ValueError('街区灯光需要有效的米制尺寸')
        if min(terrain['gh'], terrain['gw']) < 2:
            raise ValueError('灯光地形需要至少两行两列高程')
        zoom = min(1.5 * self.units, 2048 / max(self.w, self.h))
        self.size = max(2, round(self.w * zoom)), max(2, round(self.h * zoom))
        self.sx, self.sz = self.size[0] / self.w, self.size[1] / self.h
        self.px = zoom / self.units
        self.dem = np.asarray(terrain['dem'], dtype=np.float32).reshape(terrain['gh'], terrain['gw'])
        self.dem = (self.dem - terrain.get('baseElevation', self.dem.min())) * terrain.get('verticalScale', .115)
        if not np.isfinite(self.dem).all():
            raise ValueError('灯光地形需要有效高程')

    def pixel(self, x, z):
        return math.floor(x*self.sx), math.floor(z*self.sz)

    def altitude(self, x, z):
        # Same four cells and interpolation as the generated street mesh.
        rows, cols = self.dem.shape
        a = max(0, min(cols-1.01, x/self.w*(cols-1)))
        b = max(0, min(rows-1.01, z/self.h*(rows-1)))
        i, j = int(a), int(b)
        p, q = self.dem[j:j+2, i:i+2]
        return (1-b+j)*((1-a+i)*p[0]+(a-i)*p[1]) + (b-j)*((1-a+i)*q[0]+(a-i)*q[1])

    def patch(self, image, point, metres, value):
        x, y = self.pixel(*point)
        r = max(1, round(metres*self.px))
        ImageDraw.Draw(image).ellipse((x-r, y-r, x+r, y+r), fill=value)


def _footprints(g, terrain):
    # Local cut-outs preserve open courtyards and never punch through a
    # separate building underneath a hole in an overlapping footprint.
    tops = np.full(g.size[::-1], -1., dtype=np.float32)
    for height, ring, *rest in terrain['buildings']:
        if height <= 0 or len(ring) < 3:
            continue
        xs, ys = zip(*(g.pixel(*p) for p in ring))
        x0, y0 = max(0, min(xs)), max(0, min(ys))
        x1, y1 = min(g.size[0], max(xs)+1), min(g.size[1], max(ys)+1)
        if x0 >= x1 or y0 >= y1:
            continue
        mask = Image.new('L', (x1-x0, y1-y0))
        draw = ImageDraw.Draw(mask)
        for i, loop in enumerate([ring, *(rest[0] if rest else [])]):
            if len(loop) >= 3:
                pixels = [g.pixel(*p) for p in loop]
                draw.polygon([(x-x0, y-y0) for x, y in pixels], fill=0 if i else 1)
        level = g.altitude(*ring[0]) + height/g.units
        region = tops[y0:y1, x0:x1]
        np.maximum(region, level, out=region, where=np.asarray(mask, dtype=bool))
    return tops


def _blur(image, radius):
    return np.asarray(image.filter(ImageFilter.GaussianBlur(max(.55, radius))), dtype=np.float32)


def _shadow(g, tops, blocked):
    # Integrate two radii: a tight contact at the foot of a wall and the
    # broader sky occlusion from a whole row of facades.
    ao = 255 - .29*_blur(blocked, 1.5*g.px) - .16*_blur(blocked, 8*g.px)
    # Sweep the skyline east and north. A discrete shear avoids accumulated
    # bilinear diffusion of tall, narrow features on long cast shadows.
    sx, sy, sz = SUN
    rise = sy / -sx / g.sx
    slope = sz / -sx * g.sz / g.sx
    for x in range(1, g.size[0]):
        skip = min(g.size[1], round(x*slope) - round((x-1)*slope))
        target = tops[:g.size[1]-skip, x]
        np.maximum(target, tops[skip:, x-1] - rise, out=target)
    ground = Image.fromarray(g.dem).resize(g.size, Image.Resampling.BILINEAR,
                    box=(.5, .5, g.dem.shape[1]-.5, g.dem.shape[0]-.5))
    mask = Image.fromarray(np.uint8(255*np.clip((tops-np.asarray(ground))*g.units, 0, 1)))
    solar = 255 - .77*_blur(mask, .94*g.px)
    # contactShadows decodes B * 20 - 1 and tests each fragment's world Y.
    roof = np.clip((tops+1)*12.75, 0, 255)
    return Image.fromarray(np.stack([ao, solar, roof], axis=2).round().astype('uint8'))


def _lamps(g, blocked, network, known):
    """Fill unlit kerbs with illustrative poles. Never place lights in windows."""
    exclusion = blocked.copy()
    draw = ImageDraw.Draw(exclusion)
    for ring in network.get('water', []):
        if len(ring) > 2:
            draw.polygon([g.pixel(*p) for p in ring], fill=255)
    for road in network['roads']:
        if len(road['path']) > 1:
            draw.line([g.pixel(*p) for p in road['path']], fill=255,
                      width=max(1, round(WIDTHS.get(road['cls'], 9)*g.px)), joint='curve')
    for p in known:
        g.patch(exclusion, p, 16, 255)
    added = []
    # Distribute by arc length, not by the source's irregular vertex count.
    for road in sorted(network['roads'], key=lambda r: -WIDTHS.get(r['cls'], 0)):
        kind = road['cls']
        if kind not in ('primary', 'secondary', 'tertiary', 'minor') or road.get('brunnel'):
            continue
        offset = (WIDTHS[kind]/2 + 1.45) / g.units
        step = (32 if kind in ('primary', 'secondary') else 43) / g.units
        t, side = .48*step, 1
        for (x, z), (u, v) in zip(road['path'], road['path'][1:]):
            d = math.hypot(u-x, v-z)
            if not d:
                continue
            dx, dz = (u-x)/d, (v-z)/d
            while t < d:
                p = [x+t*dx-side*offset*dz, z+t*dz+side*offset*dx]
                side = -side
                t += step
                if not (.04*g.w < p[0] < .96*g.w and .04*g.h < p[1] < .96*g.h):
                    continue
                if not exclusion.getpixel(g.pixel(*p)):
                    added.append(p)
                    g.patch(exclusion, p, 16, 255)
                    if len(added) == 2400:
                        return added
            t -= d
    return added


def _night(g, points):
    spots = Image.new('L', g.size)
    lamps = []
    for x, z in points:
        # Match street-mesh.mjs's 4.75 m post and 52 cm lantern. The original
        # mesh already has bloom, so only add a restrained, stable point core.
        key = (round(x*g.units) * 73 ^ round(z*g.units) * 179) % 127 / 127
        lamps.append([x, g.altitude(x, z) + 5.01/g.units, z, .18 + .08*key, .26 + .31*key])
        g.patch(spots, (x, z), 3.4, round(184 + 36*key))
    # Use one bounded field for all light pools, even at dense intersections.
    pools = .69*_blur(spots, 3.3*g.px) + .31*_blur(spots, 7.4*g.px)
    return Image.fromarray(np.uint8(pools)), np.asarray(lamps, dtype='<f4').tobytes()


def _png(image):
    data = BytesIO()
    image.save(data, 'PNG', compress_level=3)
    return data.getvalue()


def lighting(folder, terrain, network, sites):
    """Write player inputs. Persist terrain afterwards to include the illustrative lamp posts."""
    g = Grid(terrain)
    tops = _footprints(g, terrain)
    blocked = Image.fromarray(np.uint8(tops > -1)*255)
    for tree in terrain.get('trees', []):
        g.patch(blocked, tree, 2.4, 147)
    for site in sites:
        # The landmark mesh casts its own exact live shadow. Estimate only
        # the base contact; a clearance radius is not a surveyed roof height.
        g.patch(blocked, site['xz'], max(1, site.get('clearance_m', 0)*.4), 180)
    shadow = _shadow(g, tops, blocked)
    for site in sites:
        g.patch(blocked, site['xz'], max(1, site.get('clearance_m', 0)), 255)
    known = terrain.get('streetLights', [])
    points = known + _lamps(g, blocked, network, known)
    files = {'shadow': ('街区接触阴影.png', _png(shadow))}
    if points:
        glow, lights = _night(g, points)
        files.update(glow=('街区灯光.png', _png(glow)), lights=('街区灯点.bin', lights))
    for name, _ in files.values():
        if (folder/name).exists() or (folder/name).is_symlink():
            raise FileExistsError(folder/name)
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in files.values():
        with (folder/name).open('xb') as out:
            out.write(data)
    terrain['streetLights'] = points
    return {key: name for key, (name, _) in files.items()}
