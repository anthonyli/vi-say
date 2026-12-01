# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
"""Prepare city-specific visual inputs on the same coordinate grid as the route."""
import base64
import math
from PIL import Image, ImageDraw, ImageEnhance, ImageOps


def particle_colors(photo):
    # Embed a small RGBA sampling grid: deterministic on seeks and readable on file://.
    with Image.open(photo) as image:
        grid = ImageOps.fit(image.convert('RGBA'), (96, 54), method=Image.Resampling.LANCZOS)
    return base64.b64encode(grid.tobytes()).decode('ascii')


def overview_maps(model, texture, directory):
    assets = []
    terrain = model['terrain']
    with Image.open(texture) as image:
        surface = image.convert('RGB')
    for i, path in enumerate(model['legs']):
        if model['stops'][i].get('approvedView') or not path or len(path) < 2 or all(p == path[0] for p in path):
            continue
        x, z = zip(*path)
        scale = min(750 / max(1, max(x)-min(x)), 455 / max(1, max(z)-min(z)))
        cx, cz = (max(x)+min(x))/2, (max(z)+min(z))/2

        def project(point):
            return (round(790+(point[0]-cx)*scale, 1), round(345+(point[1]-cz)*scale, 1))

        sx, sz = surface.width/terrain['w']/scale, surface.height/terrain['h']/scale
        matrix = (sx, 0, cx*scale*sx-790*sx, 0, sz, cz*scale*sz-345*sz)
        basemap = surface.transform((1280,720), Image.Transform.AFFINE, matrix,
                                    Image.Resampling.BILINEAR, fillcolor='#102330')
        basemap = Image.blend(Image.new('RGB', basemap.size, '#102330'),
                              ImageEnhance.Color(basemap).enhance(.55), .48)
        draw = ImageDraw.Draw(basemap)
        for _, ring in terrain.get('buildings', []):
            if len(ring) >= 3:
                draw.polygon([project(point) for point in ring], fill='#294451', outline='#395360')
        for river in model['network']['water']:
            if len(river) >= 3:
                draw.polygon([project(point) for point in river], fill='#194d65')
        for road in model['network']['roads']:
            major = road.get('cls') in ('motorway', 'primary', 'secondary', 'trunk')
            draw.line([project(point) for point in road['path']],
                      fill='#60909a' if major else '#355563', width=2 if major else 1)
        points = [project(point) for point in path]
        distances = [0.]
        for start, end in zip(points, points[1:]):
            distances.append(distances[-1]+math.dist(start,end))
        if distances[-1] <= 0:
            continue
        filename = f'route-overview-{i}.jpg'
        basemap.save(directory/filename, quality=90)
        model['stops'][i]['overview'] = dict(file=filename, points=points, distances=distances)
        assets.append([str(directory/filename), filename])
    return assets
