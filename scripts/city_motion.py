# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
"""Prepare city-specific visual inputs on the same coordinate grid as the route."""
import base64
import json
import math
from pathlib import Path
import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageOps


INK = json.loads((Path(__file__).resolve().parents[1] / 'assets/city-story/local-map-style.json').read_text())


def district_atlas(spec, districts, cue_starts, base, assets):
    def asset(relative):
        src = (base / relative).resolve(strict=True)
        return assets.setdefault(src, f'{len(assets):04d}{src.suffix.lower()}')

    names = {f['properties']['name'] for f in districts['features']}
    entries = []
    for row in spec['entries']:
        name = row.get('name', '')
        if name and name not in names:
            raise ValueError(f'区县地图缺少区域边界：{name}')
        entry = dict(start=cue_starts[row['cue']], name=name, detail=row['detail'])
        if row.get('image'):
            entry.update(file=asset(row['image']), photoLabel=row['photoLabel'],
                         credit=row['credit'], fit=row.get('fit', 'cover'))
        entries.append(entry)
    end = cue_starts[spec['until']]
    if not entries or any(a >= b for a,b in zip([e['start'] for e in entries], [e['start'] for e in entries[1:]]+[end])):
        raise ValueError('区县地图的旁白时间须连续递增')
    return dict(entries=entries, end=end, file=asset(spec['image']), bounds=spec['bounds'], credit=spec['credit'])


def contour_texture(terrain, texture, districts, directory):
    """Bake the same georeferenced relief for the 3D mesh, route cards and offline GLB."""
    with Image.open(texture) as original:
        width = min(3072, max(512, original.width, terrain['gw'] * 8))
        height = max(2, round(width * terrain['h'] / terrain['w']))
        if height > 3072:
            width, height = max(2, round(width * 3072 / height)), 3072
        luminance = original.convert('L').resize((width, height), Image.Resampling.BILINEAR)
    dem = np.asarray(terrain['dem'], dtype=np.float32).reshape(terrain['gh'], terrain['gw'])
    elevation = np.asarray(Image.fromarray(dem).resize((width, height), Image.Resampling.BICUBIC))
    dy, dx = np.gradient(elevation)
    slope = np.hypot(dx, dy)
    # Use height intervals in metres. A full municipality shows ridgelines and a smaller
    # project uses a finer interval. Flat plains retain their actual lack of contours.
    relief = float(np.ptp(dem))
    interval = max(5., min(60., relief / 52.))
    distance = np.abs((elevation + interval / 2) % interval - interval / 2)
    contour = np.clip(1.25 - distance / np.maximum(slope, .08), 0, 1) * np.clip(slope / .5, 0, 1)
    shade = np.clip(.19 + .30 * (dy-dx) / (1.4+slope) + .23 * np.asarray(luminance, dtype=np.float32) / 255, 0, 1)
    def rgb(key):
        return np.array(ImageColor.getrgb(INK[key]), dtype=np.float32)
    pixels = rgb('ground') + shade[..., None] * (rgb('relief') - rgb('ground'))
    pixels += (.84 * contour[..., None]) * (rgb('contour') - pixels)
    image = Image.fromarray(pixels.astype(np.uint8))
    draw = ImageDraw.Draw(image, 'RGBA')
    tiles = 2 ** terrain['zoom']
    def project(lon, lat):
        x = (lon+180)/360*tiles - terrain['x']
        z = (1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*tiles - terrain['y']
        return (x*terrain['size']*width/terrain['w'], z*terrain['size']*height/terrain['h'])
    for feature in districts['features']:
        geometry = feature['geometry']
        polygons = geometry['coordinates'] if geometry['type']=='MultiPolygon' else [geometry['coordinates']]
        for polygon in polygons:
            for ring in polygon:
                draw.line([project(*p[:2]) for p in ring], fill=(*ImageColor.getrgb(INK['boundary']), 115), width=1)
    path = directory / 'contour-texture.png'
    image.save(path)
    return path


def particle_colors(photo):
    # Embed a small RGBA sampling grid: deterministic on seeks and readable on file://.
    with Image.open(photo) as image:
        grid = ImageOps.fit(image.convert('RGBA'), (96, 54), method=Image.Resampling.LANCZOS)
    return base64.b64encode(grid.tobytes()).decode('ascii')


def stable_route_map(model, texture, directory):
    """Bake one north-up basemap for the whole episode in the terrain coordinate system."""
    street = model.pop('streetMap', None)
    if not any(s.get('stableRoute') for s in model['stops']):
        return []
    terrain = model['terrain']
    if street:
        # Project the 3D model grid into the supplied north-up Web Mercator raster.
        zoom, tile, scale = street['zoom'], street['tile'], street['scale']
        if not isinstance(zoom, int) or not 0 <= zoom <= 24 or not all(
                math.isfinite(v) and v > 0 for v in (tile, scale)):
            raise ValueError('streetMap 的缩放层级、瓦片尺寸或显示比例无效')
        factor = 2 ** (zoom - terrain['zoom'])
        def project(point):
            return [((origin + v/terrain['size'])*factor - street[axis])*tile
                    for axis,origin,v in zip(('x','y'), (terrain['x'],terrain['y']), point)]
        src = Path(street['image'])
        with Image.open(src) as im:
            width, height = im.size
            ext = {'JPEG': '.jpg', 'PNG': '.png'}[im.format]
        name = 'route-basemap' + ext
        labels = []
        for item in street.get('labels', []):
            lon, lat = item['lon'], item['lat']
            x = ((lon+180)/360 * 2**zoom - street['x'])*tile
            y = ((1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2 * 2**zoom - street['y'])*tile
            labels.append(dict(label=item['label'], point=[x,y]))
        for i, stop in enumerate(model['stops']):
            stop['mapPoint'] = project(stop['mapPoint'])
            x,y = stop['mapPoint']
            if not 0 <= x <= width or not 0 <= y <= height:
                raise ValueError(f"街区底图未覆盖站点：{stop['label']}")
            route = stop.get('stableRoute')
            if not route:
                continue
            if street.get('locationsOnly'):
                points = [model['stops'][max(0,i-1)]['mapPoint'], stop['mapPoint']]
                route['alongRoad'] = False
            else:
                points = [project(p) for p in route['path']]
                if any(not (0 <= x <= width and 0 <= y <= height) for x,y in points):
                    raise ValueError(f"街区底图未覆盖路线：{stop['label']}")
            distances = [0.]
            for a,b in zip(points,points[1:]):
                distances.append(distances[-1] + math.dist(a,b))
            route.update(path=points, distances=distances, width=width, height=height,
                         scale=scale, file=name, labels=labels, registered=True)
        return [[str(src), name]]
    w, h = terrain['w'], terrain['h']
    ratio = 3072 / max(w, h)
    size = (max(1, round(w*ratio)), max(1, round(h*ratio)))
    with Image.open(texture) as source:
        image = source.convert('RGB').resize(size, Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(image)
    def pixels(path):
        return [(x*size[0]/w, y*size[1]/h) for x,y in path]
    network = model.get('network') or {}
    for ring in network.get('water', []):
        if len(ring) >= 3:
            draw.polygon(pixels(ring), fill=INK['water'])
    for road in network.get('roads', []):
        major = road.get('cls') in ('primary','secondary','trunk','motorway')
        draw.line(pixels(road['path']), fill=INK['artery' if major else 'street'], width=3 if major else 1)
    name = 'route-basemap.jpg'
    image.save(directory/name, quality=90)
    return [[str(directory/name), name]]


def overview_maps(model, texture, directory):
    assets = []
    terrain = model['terrain']
    with Image.open(texture) as image:
        surface = image.convert('RGB')
    for i, path in enumerate(model['legs']):
        if model['stops'][i].get('stableRoute') or model['stops'][i].get('approvedView') or model['stops'][i].get('streetFlight') or not path or len(path) < 2 or all(p == path[0] for p in path):
            continue
        x, z = zip(*path)
        scale = min(750 / max(1, max(x)-min(x)), 455 / max(1, max(z)-min(z)))
        cx, cz = (max(x)+min(x))/2, (max(z)+min(z))/2

        def project(point):
            return (round(790+(point[0]-cx)*scale, 1), round(345+(point[1]-cz)*scale, 1))

        sx, sz = surface.width/terrain['w']/scale, surface.height/terrain['h']/scale
        matrix = (sx, 0, cx*scale*sx-790*sx, 0, sz, cz*scale*sz-345*sz)
        basemap = surface.transform((1280,720), Image.Transform.AFFINE, matrix,
                                    Image.Resampling.BILINEAR, fillcolor=INK['ground'])
        draw = ImageDraw.Draw(basemap)
        for _, ring, *_ in terrain.get('buildings', []):
            if len(ring) >= 3:
                draw.polygon([project(point) for point in ring], fill=INK['roof'], outline=INK['street'])
        for river in model['network']['water']:
            if len(river) >= 3:
                draw.polygon([project(point) for point in river], fill=INK['water'])
        for road in model['network']['roads']:
            major = road.get('cls') in ('motorway', 'primary', 'secondary', 'trunk')
            draw.line([project(point) for point in road['path']],
                      fill=INK['artery'] if major else INK['street'], width=2 if major else 1)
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


def transfer_panoramas(model, route_dir):
    stops = model["stops"]
    assets = []
    for i in range(1, len(stops)):
        previous, stop = stops[i-1:i+1]
        if stop.get('stableRoute'):
            continue
        available = stop['start'] - previous['start'] - previous['flightSeconds']
        seconds = min(4.8, available * .6)
        during_flight = bool(stop.get('streetFlight') or stop.get('panoramaDuringFlight'))
        if during_flight:
            seconds = min(3.5, stop['flightSeconds'] * .85)
        if seconds * model['fps'] < 2:
            continue
        wide = dict(seconds=seconds, file='city-wide-model.jpg', label='三维地形全景')
        if during_flight:
            wide['duringFlight'] = True
        photo = stop.pop('panorama', None)
        if photo is not None:
            if not isinstance(photo, dict) or not all(isinstance(photo.get(k), str) and photo[k].strip()
                                                      for k in ('image', 'label', 'credit')):
                raise ValueError('站间全景需要 image、label 和 credit')
            src = (route_dir / photo['image']).resolve(strict=True)
            name = f'city-wide-{i}{src.suffix.lower()}'
            assets.append([str(src), name])
            wide.update(file=name, label=photo['label'], credit=photo['credit'])
        if model.get('municipalOverview'):
            wide['districtFile'] = f'districts-{i}.jpg'
        stop['cityPanorama'] = wide
    return assets
