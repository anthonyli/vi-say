# SPDX-License-Identifier: Apache-2.0
"""Tileable, metre-scaled masonry and timber maps for glTF models and Blender.

Texture rows run down the image. Pass the physical *repeat* size to the UV
mapper. Colours are sRGB bytes, the normal and packed channels are linear.
"""
import math
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class SurfaceMaps:
    repeat_m: tuple[float, float]
    color: np.ndarray
    normal: np.ndarray
    metallic_roughness: np.ndarray

    def repeats(self, width_m, height_m):
        if not all(math.isfinite(v) and v > 0 for v in (width_m, height_m)):
            raise ValueError('铺贴的实际宽高必须是正数')
        return width_m / self.repeat_m[0], height_m / self.repeat_m[1]


def _bytes(values):
    return np.clip(np.rint(values), 0, 255).astype(np.uint8)


def normals_from_height(height_m, repeat_m):
    """Tangent-space normals from periodic physical heights, positive green up."""
    surface = np.asarray(height_m, dtype=np.float32)
    width, height = repeat_m
    if (surface.ndim != 2 or min(surface.shape) < 3 or not np.isfinite(surface).all()
            or not all(math.isfinite(v) and v > 0 for v in (width, height))):
        raise ValueError('高度场和实际覆盖尺寸无效')
    rows, columns = surface.shape
    dx = (np.roll(surface, 1, 1) - np.roll(surface, -1, 1)) * (columns / (2 * width))
    dy = (np.roll(surface, -1, 0) - np.roll(surface, 1, 0)) * (rows / (2 * height))
    normal = np.stack((dx, dy, np.ones_like(surface)), axis=2)
    normal /= np.linalg.norm(normal, axis=2, keepdims=True)
    return _bytes((normal + 1) * 127.5)


def _noise(generator, x, y, nx, ny):
    """Smooth wrapping field without a duplicated edge row or column."""
    grid = generator.standard_normal((ny, nx), dtype=np.float32)

    def weights(t, count):
        k = np.floor(t * count).astype(np.int32)
        f = (t * count - k).astype(np.float32)
        return k % count, (k + 1) % count, f * f * (3 - 2*f)

    a, b, u = weights(x, nx)
    c, d, v = weights(y, ny)
    return (grid[c, a]*(1-u) + grid[c, b]*u)*(1-v) + (grid[d, a]*(1-u) + grid[d, b]*u)*v


def _rgb(value):
    color = np.asarray(value, dtype=np.float32)
    if color.shape != (3,) or not ((color >= 0) & (color <= 255)).all():
        raise ValueError('颜色应为三个 0 至 255 的数值')
    return color


def _surface(span, color, relief, roughness):
    # glTF packs roughness in green and metalness in blue. These surfaces are dielectric.
    packed = np.stack((np.ones_like(roughness), roughness, np.zeros_like(roughness)), axis=2)
    return SurfaceMaps(span, _bytes(color), normals_from_height(relief, span), _bytes(packed * 255))


def timber_maps(*, repeat_m, color, roughness=.56, relief_m=.00036, rings=36, knots=2,
                seed=1, pixels=(768, 384)):
    """Seamless longitudinal wood grain. Orient U along the beam, V across it.

    rings counts the latewood bands across V. Use fewer at a distance, so they
    still occupy several texels. Knots bend the same grain seen in the normals.
    """
    length, width = repeat_m
    nx, ny = pixels
    if (not all(type(v) is int and 8 <= v <= 2048 for v in pixels)
            or type(rings) is not int or not 1 <= rings <= ny // 5
            or type(knots) is not int or not 0 <= knots <= 24):
        raise ValueError('检查木纹的贴图尺寸、条数和木节数')
    if (not all(math.isfinite(v) for v in (length, width, roughness, relief_m))
            or min(length, width) <= 0 or not 0 <= roughness <= 1
            or not 0 <= relief_m < width / (2 * rings)):
        raise ValueError('检查木纹覆盖尺寸、凹深和粗糙度')
    color = _rgb(color)
    rng = np.random.default_rng(seed)
    u = (np.arange(nx, dtype=np.float32)[None, :] + .5) / nx
    v = (np.arange(ny, dtype=np.float32)[:, None] + .5) / ny

    def noise(x, y):
        return _noise(rng, u, v, x, y)

    wave = .013 * noise(3, 4) + .004 * noise(9, 6)
    knot = np.zeros_like(wave)
    for _ in range(knots):
        # Wrap the wood knot at the tile boundary, fade it before the antipode.
        du = (u - rng.random() + .5) % 1 - .5
        dv = (v - rng.random() + .5) % 1 - .5
        radius = rng.uniform(.027, .061)
        q = (du / min(.071, 2.3 * radius * width / length))**2 + (dv / radius)**2
        wave -= .92 * dv * np.exp(-.23 * q)
        knot += np.exp(-q) + .32 * np.exp(-12 * (q - 1.58)**2)
    grain = rings * (v + wave) + .15 * noise(3, rings)
    band = (.5 + .5 * np.cos(2 * np.pi * grain))**4
    fibre = noise(11, min(ny, rings * 6))
    scratch = rng.standard_normal((ny, nx), dtype=np.float32)
    tone = 1.05 - .209 * band - .38 * knot + .071 * fibre + .059 * noise(2, 9) + .031 * scratch
    height = relief_m * (.24 * fibre - .45 * band - .64 * knot + .061 * scratch)
    gloss = roughness + .058 * band + .079 * knot + .027 * scratch + .025 * fibre
    return _surface((length, width), tone[..., None] * color, height, gloss)


def masonry_maps(*, module_m, grid, color, mortar, joint_m, relief_m, roughness=.77,
                 stagger=True, seed=1, pixels=(512, 512)):
    """Build one repeat of ashlar, brickwork or paving. A module includes its joint."""
    w, h = module_m
    columns, rows = grid
    width, height = pixels
    if any(type(v) is not int or not 1 <= v <= 2048 for v in (columns, rows, width, height)):
        raise ValueError('行列和贴图尺寸须为 1 至 2048 的整数')
    if width < columns*8 or height < rows*8 or (stagger and rows % 2):
        raise ValueError('每块至少需要 8 × 8 像素，错缝铺砌要求偶数行')
    if (not all(math.isfinite(v) for v in (w, h, joint_m, relief_m, roughness))
            or not 0 < joint_m < min(w, h)/3 or not 0 <= relief_m <= min(w, h)/3
            or not 0 <= roughness <= 1):
        raise ValueError('请检查单块尺寸、缝宽、凹深和粗糙度')
    rgb, grout = _rgb(color), _rgb(mortar)

    gen = np.random.default_rng(seed)
    x = (np.arange(width, dtype=np.float32)[None, :] + .5) / width
    y = (np.arange(height, dtype=np.float32)[:, None] + .5) / height
    repeat = (w*columns, h*rows)
    cloud = _noise(gen, x, y, 5, 4)
    deposits = _noise(gen, x, y, 14, 15) + .4*_noise(gen, x, y, 51, 48)
    grain = gen.standard_normal((height, width), dtype=np.float32)
    # The same chipped edges and stones drive colour, relief and highlights.
    v = y*rows + (.067*deposits + .021*grain)*(joint_m/h)
    row = np.floor(v).astype(np.int32) % rows
    u = x*columns + (.05*cloud + .035*grain)*(joint_m/w) + (row % 2)*(.5 if stagger else 0)
    col = np.floor(u).astype(np.int32) % columns
    block = gen.standard_normal((rows, columns), dtype=np.float32)[row, col]
    edge_x = (.5 - np.abs((u % 1) - .5))*w
    edge_y = (.5 - np.abs((v % 1) - .5))*h
    dist = np.minimum(edge_x, edge_y).astype(np.float32)
    # Preserve the fractional coverage of narrow joints on a low resolution map.
    footprint = np.where(edge_x < edge_y, repeat[0]/width, repeat[1]/height)
    grout_mix = np.clip(.5 + (joint_m*.5 - dist)/footprint, 0, 1).astype(np.float32)
    shoulder = np.clip((dist - joint_m*.23) / max(joint_m*.96, relief_m), 0, 1)
    face = shoulder*shoulder*(3 - 2*shoulder)
    tone = 1 + .064*block + .034*cloud + .026*deposits + .046*grain - .09*(1-face)
    stone = rgb*tone[..., None]
    fill = grout*(1 + .064*deposits + .06*grain)[..., None]
    albedo = stone + (fill - stone)*grout_mix[..., None]
    relief = relief_m*(face*(1 + .085*block) + .055*deposits + .032*grain)
    gloss = roughness + .045*block - .048*deposits + .06*grain + .12*grout_mix
    return _surface(repeat, albedo, relief, gloss)
