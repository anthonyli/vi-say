# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
"""Bake the sky and municipal light field once for offline previews and renders."""
from collections import Counter
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

# Design in the same 1280 x 720 coordinates as the route, rasterize at export size.
WIDTH, HEIGHT = 1920, 1080
SCALE = WIDTH / 1280


def _noise(rng, sizes):
    result = np.zeros((HEIGHT, WIDTH), dtype=np.float32)
    for size in sizes:
        layer = rng.standard_normal((size, round(size*16/9)), dtype=np.float32)
        result += np.asarray(Image.fromarray(layer).resize((WIDTH, HEIGHT), Image.Resampling.BICUBIC))
    return result / math.sqrt(len(sizes))


def _sky(rng):
    """An inclined dust band and a sparse luminous foreground, independent of the city."""
    y, x = np.ogrid[-1:1:complex(HEIGHT), -1:1:complex(WIDTH)]
    dust = _noise(rng, [5, 12, 29, 58, 128, 256, 545])
    band = np.exp(-((x+.54*y+.46+.044*dust)/.32)**2).astype(np.float32)
    light = (4+17*band) * np.maximum(.05, 1+.54*dust)
    field = rng.random(light.shape, dtype=np.float32)
    stars = np.where(field < .004+.035*band, 14+164*rng.random(light.shape, dtype=np.float32)**5, 0)
    light += stars
    glow = Image.fromarray(np.where(field < .00038, 240, 0).astype('uint8'))
    for radius, power in ((1, 3), (4, 9)):
        light += np.asarray(glow.filter(ImageFilter.GaussianBlur(radius)), dtype=np.float32)*power
    rgb = np.stack((1+.72*light, 5+.91*light, 16+1.32*light), axis=-1)
    return Image.fromarray(np.clip(rgb, 0, 255).astype('uint8'))


def _project(coords):
    lon, lat = coords[:2]
    return lon, -math.degrees(math.asinh(math.tan(math.radians(lat))))


def _layout(config, stops):
    # Fit *all* islands, districts and stops, including visits outside the city.
    stations = {}
    route = []
    for stop in stops:
        coords = (stop['lon'], stop['lat'])
        route.append(_project(coords))
        stations.setdefault(coords, stop)
    labels = [stop.get('shortLabel') or stop['label'] for stop in stations.values()]
    counts = Counter(labels)
    names = {}
    for coords, label in zip(stations, labels):
        name = label if counts[label] == 1 else stations[coords]['label']
        if name in names:
            raise ValueError(f'星空地图的不同站点重名，请改用不同的站名或简称：{name}')
        names[name] = coords
    for place in config['places']:
        names.setdefault(place['name'], place['coords'])
    points = [_project(coords) for coords in names.values()]
    districts = []
    for feature in config['districts']['features']:
        g = feature['geometry']
        polygons = g['coordinates'] if g['type'] == 'MultiPolygon' else [g['coordinates']]
        rings = [[list(map(_project, ring)) for ring in poly] for poly in polygons]
        districts.append((feature['properties'], rings))
    coords = points + route + [p for _, polygons in districts for polygon in polygons for ring in polygon for p in ring]
    xs, ys = zip(*coords)
    cx, cy = (min(xs)+max(xs))/2, (min(ys)+max(ys))/2
    scale = min(974/max(1e-7, max(xs)-min(xs)), 496/max(1e-7, max(ys)-min(ys)))

    def screen(p):
        return round(656+(p[0]-cx)*scale, 1), round(319+(p[1]-cy)*scale, 1)

    mask = Image.new('L', (WIDTH, HEIGHT))
    edges = Image.new('L', mask.size)
    areas = []
    for props, polygons in districts:
        # Cut holes before combining districts so enclaves don't erase their neighbours.
        surface = Image.new('L', mask.size)
        draw = ImageDraw.Draw(surface)
        for polygon in polygons:
            for i, ring in enumerate(polygon):
                path = [(round(x*SCALE), round(y*SCALE)) for x, y in map(screen, ring)]
                draw.polygon(path, fill=0 if i else 255)
                ImageDraw.Draw(edges).line(path + [path[0]], fill=190, width=2)
        mask.paste(255, mask=surface)
        name = props.get('name')
        if not name or name in names:
            continue
        anchor = props.get('centroid') or props.get('center')
        box = surface.getbbox()
        if box:
            x, y = screen(_project(anchor)) if anchor else ((box[0]+box[2])/(2*SCALE), (box[1]+box[3])/(2*SCALE))
            if not (0 <= x < 1280 and 0 <= y < 720 and surface.getpixel((int(x*SCALE), int(y*SCALE)))):
                # Use an interior point even for islands, concave shapes and missing centroids.
                yy, xx = np.nonzero(np.asarray(surface.crop(box)))
                j = np.argmin((xx-xx.mean())**2+(yy-yy.mean())**2)
                x, y = round((box[0]+int(xx[j]))/SCALE, 1), round((box[1]+int(yy[j]))/SCALE, 1)
            areas.append(dict(name=name, point=[x, y]))
    places = [dict(name=name, point=screen(p)) for name, p in zip(names, points)]
    _position_labels(places, areas)
    return mask, edges, places, areas, list(map(screen, route))


def _position_labels(places, areas):
    # Protect the title, compass, subtitles and station markers. Prefer nearby labels
    # on the outside of a cluster and give displaced names a leader to the true point.
    occupied = [(0, 0, 278, 190), (1100, 0, 1280, 200)]
    occupied.extend((x-9, y-9, x+9, y+9) for x,y in (p['point'] for p in places))
    for index, item in enumerate(areas + places):
        x, y = item['point']
        station = index >= len(areas)
        size = 23 if station else 19
        half = len(item['name'])*size/2 + 7
        angle = math.atan2(y-319, x-656)
        for distance in range(0 if not station else 72, 600, 16):
            for step in (0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5, 6):
                a = angle+step*math.pi/6
                u, v = round(x+distance*math.cos(a)), round(y+distance*math.sin(a))
                if not (24+half <= u <= 1256-half and 37 <= v <= 579):
                    continue
                if any(u+half > l and u-half < r and v+17 > t and v-17 < b for l,t,r,b in occupied):
                    continue
                item['label'] = [u,v]
                occupied.append((u-half,v-17,u+half,v+17))
                break
            if 'label' in item:
                break


def _lights(mask, edges, places, rng):
    # Decorative light clusters, not observed population or satellite data.
    density = _noise(rng, [8, 22, 43, 81, 173, 355])
    y, x = np.ogrid[:HEIGHT, :WIDTH]
    centers = np.zeros_like(density)
    for place in places:
        u, v = place['point']
        centers = np.maximum(centers, np.exp(-((x-u*SCALE)**2+(y-v*SCALE)**2)/8200))
    density += 1.15*centers
    land = np.asarray(mask) > 0
    lit = land & (rng.random(land.shape) < .012+.048*np.maximum(0, density))
    stars = np.where(lit, rng.uniform(35, 255, land.shape), 0).astype('uint8')
    glow = Image.fromarray(stars)
    light = stars.astype(np.float32)
    for radius, power in ((1.1, 1.65), (6, 2.2)):
        light += np.asarray(glow.filter(ImageFilter.GaussianBlur(radius)))*power
    light += np.asarray(edges)*.79
    shadow = np.asarray(mask, dtype=np.float32)/255
    rgb = np.stack((.82*light+9*shadow, light+24*shadow, 1.45*light+56*shadow), axis=-1)
    yy, xx = np.nonzero(lit)
    if not len(xx):
        yy, xx = np.nonzero(land)
    chosen = rng.choice(len(xx), size=1850, replace=len(xx)<1850)
    targets = np.round(np.stack((xx[chosen],yy[chosen]), axis=1)/SCALE, 1).tolist()
    return Image.fromarray(np.clip(rgb, 0, 255).astype('uint8')), targets


def prepare_starlight(config, stops, directory):
    rng = np.random.default_rng(7316)
    mask, edges, places, areas, route = _layout(config, stops)
    sky, city = directory/'night-sky.jpg', directory/'city-lights.jpg'
    _sky(rng).save(sky, quality=94, subsampling=0)
    image, targets = _lights(mask, edges, places, rng)
    image.save(city, quality=95, subsampling=0)
    opening = dict(sky=sky.name, lights=city.name, targets=targets, places=places, districts=areas, route=route)
    return opening, [[str(f), f.name] for f in (sky, city)]
