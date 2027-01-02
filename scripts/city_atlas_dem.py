# SPDX-License-Identifier: Apache-2.0
"""Small shared download cache and Web Mercator elevation grids for public city maps."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from http.client import HTTPException
import io
import json
import math
import os
from pathlib import Path
import tempfile
from urllib.request import Request, urlopen

import numpy as np
from PIL import Image


TILES = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/'
CREDIT = ('Mapzen Terrain Tiles · SRTM / USGS · https://registry.opendata.aws/terrain-tiles/ · '
          'https://github.com/tilezen/joerd/blob/master/docs/attribution.md')


def _write(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(raw)
            out.close()
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def cached(path, url, decode, offline, limit, *, timeout=12):
    """Validate before committing. A partial response or changed cache cannot count as an offline hit."""
    path = Path(path)
    info = path.with_suffix(path.suffix + '.metadata')
    def digest(data):
        return hashlib.sha256(data).hexdigest()
    if path.is_file() and info.is_file() and path.stat().st_size <= limit:
        try:
            meta = json.loads(info.read_text(encoding='utf-8'))
            raw = path.read_bytes()
            if meta['url'] == url and meta['sha256'] == digest(raw):
                return decode(raw), meta
        except (OSError, TypeError, KeyError, ValueError):
            pass
    if offline:
        raise ValueError(f'离线缓存缺失或损坏，请联网补齐 {url}')
    request = Request(url, headers={'User-Agent': 'vi-say-city/1.0 (+https://github.com/anthonyli/vi-say)'})
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read(limit + 1)
            if response.status != 200 or not 0 < len(raw) <= limit:
                raise ValueError('响应状态或大小异常')
        item = decode(raw)
    except (OSError, HTTPException, TypeError, ValueError, KeyError) as exc:
        raise ValueError(f'地图数据不可用 {url}，{exc}') from exc
    meta = dict(url=url, sha256=digest(raw), accessed=datetime.now(timezone.utc).date().isoformat())
    _write(path, raw)
    _write(info, json.dumps(meta).encode())
    return item, meta


def _tile(raw):
    with Image.open(io.BytesIO(raw)) as image:
        if image.format != 'PNG' or image.size != (256, 256) or image.mode not in ('RGB', 'RGBA'):
            raise ValueError('需要 256 × 256 的 Terrarium PNG')
        rgb = np.asarray(image, dtype=np.float32)
    return rgb[:, :, 0] * 256 + rgb[:, :, 1] - 32768 + rgb[:, :, 2] / 256


def northing(lat):
    return math.asinh(math.tan(math.radians(lat)))


def latitude(y):
    return math.degrees(math.atan(math.sinh(y)))


def elevation(bounds, gw, gh, cache, *, offline=False, max_zoom=13):
    """Bilinear Terrarium sampling. One contiguous mosaic avoids seams at tile boundaries."""
    w, s, e, n = bounds
    if (not -180 <= w < e <= 180 or not -85 < s < n < 85 or type(max_zoom) is not int
            or not 0 <= max_zoom <= 14 or any(type(i) is not int or not 2 <= i <= 2049 for i in [gw, gh])):
        raise ValueError('高程范围、缩放级别或网格尺寸无效')
    # Sample at pixel centres. Include the extra pixels required by interpolation
    # when an edge crosses a tile boundary, but never fetch an unbounded region.
    for z in range(max_zoom, -1, -1):
        size = 256 << z
        x = np.clip((np.linspace(w, e, gw) + 180) * size / 360 - .5, 0, size-1)
        y = np.clip((1 - np.linspace(northing(n), northing(s), gh) / math.pi) * size / 2 - .5, 0, size-1)
        left, top = int(x[0]) // 256, int(y[0]) // 256
        right, bottom = math.ceil(x[-1]) // 256, math.ceil(y[-1]) // 256
        if (right-left+1) * (bottom-top+1) <= 25:
            break

    def read(pair):
        i, j = pair
        suffix = f'{z}/{i}/{j}.png'
        return cached(Path(cache) / 'terrarium' / suffix, TILES + suffix, _tile, offline, 512*1024)

    cols, rows = right-left+1, bottom-top+1
    pixels = np.empty((rows*256, cols*256), dtype=np.float32)
    sources = []
    tiles = [(i, j) for j in range(top, bottom+1) for i in range(left, right+1)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for (i, j), (data, meta) in zip(tiles, pool.map(read, tiles)):
            a, b = (i-left)*256, (j-top)*256
            pixels[b:b+256, a:a+256] = data
            sources.append(meta)
    x, y = x - left*256, y[:, None] - top*256
    ix, iy = x.astype(int), y.astype(int)
    dx, dy = x-ix, y-iy
    def row(v):
        return (1-dx)*pixels[v, ix] + dx*pixels[v, np.minimum(ix+1, pixels.shape[1]-1)]
    dem = (1-dy)*row(iy) + dy*row(np.minimum(iy+1, pixels.shape[0]-1))
    # The city mesh represents visible ground and water surface, not bathymetry.
    return dict(bounds=list(bounds), gw=gw, gh=gh, dem=np.maximum(dem, 0).round(2).ravel().tolist(),
                zoom=z, attribution=CREDIT, tiles=[m['url'] for m in sources], sources=sources)
