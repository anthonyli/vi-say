# SPDX-License-Identifier: Apache-2.0
"""Right-handed, Y-up, metre-scale building parts with flat normals and inline GLB export."""

import io
import json
import math
import re
import struct


def _number(x):
    return type(x) in (int, float) and abs(x) <= 3.4028234663852886e38


def _point(p):
    if not isinstance(p, (tuple, list)) or len(p) != 3 or not all(map(_number, p)):
        raise ValueError("坐标和尺寸需要三个有限数值")
    return tuple(p)


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _cross(a, b):
    x, y, z = a
    u, v, w = b
    return y*w - z*v, z*u - x*w, x*v - y*u


def _unit(v):
    length = math.hypot(*v)
    if not length:
        raise ValueError("构件端点重合或三角面退化")
    return tuple(x / length for x in v)


class Mesh:
    """One flat-shaded part. Each consecutive triple of vertices is a triangle."""

    def __init__(self):
        self.positions = []
        self.normals = []

    def _add(self, faces):
        # Validate the entire part before committing any of its triangles.
        vertices, normals = [], []
        for face in faces:
            a, b, c, *tail = map(_point, face)
            if tail and b == tail[0]:
                raise ValueError("四边形顶点不能重合")
            for end in [c, *tail]:
                n = _unit(_cross(_sub(b, a), _sub(end, a)))
                vertices.extend((a, b, end))
                normals.extend((n, n, n))
                b = end
        self.positions.extend(vertices)
        self.normals.extend(normals)
        return self

    def face(self, *points):
        """List a triangle or convex quad counter-clockwise as seen from outside."""
        if len(points) not in (3, 4):
            raise ValueError("面需要三个或四个依次排列的顶点")
        return self._add([points])

    def box(self, center, size):
        """Axis-aligned box, sized by its full width, height and depth."""
        center, size = _point(center), _point(size)
        if min(size) <= 0:
            raise ValueError("长、宽、高须为正数")
        x, y, z = [(a - d/2, a + d/2) for a, d in zip(center, size)]
        corners = [(i, j, k) for k in z for j in y for i in x]
        sides = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 4, 6, 2),
                 (1, 3, 7, 5), (0, 1, 5, 4), (2, 6, 7, 3)]
        return self._add([[corners[i] for i in side] for side in sides])

    def tube(self, a, b, radius, sides=8):
        """A capped regular prism. The endpoints are the centres of its caps."""
        a, b = _point(a), _point(b)
        if not _number(radius) or radius <= 0 or type(sides) is not int or not 3 <= sides <= 4096:
            raise ValueError("半径须为正数，边数须为 3 到 4096 的整数")
        axis = _unit(_sub(b, a))
        ref = (1, 0, 0) if abs(axis[0]) < .9 else (0, 1, 0)
        u = _unit(_cross(axis, ref))
        v = _cross(axis, u)
        rings = []
        for i in range(sides):
            t = math.tau * i / sides
            offset = [radius * (x * math.cos(t) + y * math.sin(t)) for x, y in zip(u, v)]
            rings.append([tuple(x + y for x, y in zip(p, offset)) for p in (a, b)])
        faces = []
        for i, (s, t) in enumerate(rings):
            p, q = rings[i - 1]
            faces.extend(((p, s, t, q), (a, s, p), (b, q, t)))
        return self._add(faces)


def _linear(byte):
    c = byte / 255
    return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4


def _index_format(count):
    # glTF reserves each type's all-ones value for primitive restart.
    if count <= 255:
        return 5121, "B"
    if count <= 65535:
        return 5123, "H"
    return 5125, "I"


def _vertices(mesh, uv, slots):
    # Compare at GLB precision, preserving hard edges, UV seams and actor boundaries.
    vec = struct.Struct("<3f")
    positions = [vec.unpack(vec.pack(*p)) for p in mesh.positions]
    points = iter(positions)
    for a, b, c in zip(points, points, points):
        if not any(_cross(_sub(b, a), _sub(c, a))):
            raise ValueError("部件转为 GLB 单精度后出现退化面，请靠近原点建模")
    unique, indices = {}, []
    for i, (p, n) in enumerate(zip(positions, mesh.normals)):
        key = (p, vec.unpack(vec.pack(*n)))
        if uv is not None:
            key += (uv[i],)
        if slots is not None:
            key += (slots[i],)
        indices.append(unique.setdefault(key, len(unique)))
    component, fmt = _index_format(len(unique))
    byte_count = len(indices) * struct.calcsize("<" + fmt)
    # Budget 192 bytes for the additional JSON accessor, view, reference and padding.
    stride = 24 + (8 if uv is not None else 0) + (4 if slots is not None else 0)
    if (len(indices) - len(unique)) * stride <= byte_count + 192:
        return positions, mesh.normals, uv, slots, None
    positions, normals, *coords = zip(*unique)
    if uv is not None:
        uv = coords[0]
    if slots is not None:
        slots = coords[-1]
    packed = struct.pack(f"<{len(indices)}{fmt}", *indices)
    return positions, normals, uv, slots, (component, packed)


def _image_mime(blob):
    from PIL import Image
    try:
        with Image.open(io.BytesIO(blob), formats=('PNG', 'JPEG')) as image:
            if image.getexif().get(274, 1) != 1:
                raise ValueError('请先按实际方向保存图案，避免依赖 EXIF 旋转')
            image.load()
            return Image.MIME[image.format]
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError('请使用完整的 PNG 或 JPEG 图案') from error


def glb_bytes(name, parts, *, textures=None, finishes=None, flow_ranges=None):
    """Named (Mesh, '#rrggbb') pairs with optional textures, finishes and motion.

    flow_ranges maps part names to (actor ID, first vertex, exclusive end) triples
    in Mesh.positions before indexing.
    """
    if not isinstance(name, str) or not name.strip() or not isinstance(parts, dict) or not parts:
        raise ValueError("建筑需要名称和至少一个部件")
    if textures is None:
        textures = {}
    if not isinstance(textures, dict) or textures.keys() - parts.keys():
        raise ValueError('贴图只能绑定已有部件')
    if finishes is None:
        finishes = {}
    if not isinstance(finishes, dict) or finishes.keys() - parts.keys():
        raise ValueError('材质只能绑定已有部件')
    if flow_ranges is None:
        flow_ranges = {}
    if not isinstance(flow_ranges, dict) or flow_ranges.keys() - parts.keys():
        raise ValueError('车船顶点范围只能绑定已有部件')
    nodes = [dict(name=name, children=list(range(1, len(parts) + 1)))]
    views, accessors, meshes, materials = [], [], [], []
    images = []
    binary = bytearray()

    def add_view(data, target=None):
        index = len(views)
        views.append(dict(buffer=0, byteOffset=len(binary), byteLength=len(data)))
        if target is not None:
            views[-1]['target'] = target
        binary.extend(data)
        binary.extend(b"\0" * (-len(binary) % 4))
        return index

    def vectors(data, bounds=False, size=3):
        pack = struct.Struct(f'<{size}f').pack
        index = add_view(b"".join(pack(*xyz) for xyz in data), 34962)
        acc = dict(bufferView=index, componentType=5126, count=len(data), type=f"VEC{size}")
        if bounds:
            acc.update(min=[min(p[j] for p in data) for j in range(3)],
                       max=[max(p[j] for p in data) for j in range(3)])
        accessors.append(acc)
        return len(accessors)-1

    for i, (key, item) in enumerate(parts.items()):
        if not isinstance(key, str) or not key.strip() or key == name:
            raise ValueError("部件需要独立的节点名")
        if not isinstance(item, tuple) or len(item) != 2:
            raise ValueError("部件须为几何与颜色组成的二元组")
        mesh, color = item
        if (not isinstance(mesh, Mesh) or not mesh.positions or len(mesh.positions) % 3
                or len(mesh.positions) != len(mesh.normals)):
            raise ValueError("部件需要完整的三角面和法线")
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("颜色使用 #rrggbb 格式")
        rgb = [_linear(x) for x in bytes.fromhex(color[1:])]
        finish = finishes.get(key, (.75, 0))
        if (not isinstance(finish, tuple) or len(finish) != 2 or
                any(not _number(x) or not 0 <= x <= 1 for x in finish)):
            raise ValueError('粗糙度和金属度均为 0 至 1 的数字')
        pbr = dict(baseColorFactor=rgb + [1], metallicFactor=finish[1], roughnessFactor=finish[0])
        materials.append(dict(name=key, pbrMetallicRoughness=pbr))
        uv = None
        if key in textures:
            texture = textures[key]
            if (not isinstance(texture, tuple) or len(texture) != 2
                    or not isinstance(texture[1], bytes)):
                raise ValueError('贴图需要 UV 序列和图像字节')
            coords, blob = texture
            if (not isinstance(coords, (tuple, list)) or len(coords) != len(mesh.positions)
                    or any(not isinstance(c, (tuple, list)) or len(c) != 2 or not all(map(_number, c))
                           for c in coords)):
                raise ValueError('贴图每个三角形顶点须对应一对 UV 坐标')
            uv = [tuple(c) for c in coords]
            mime = _image_mime(blob)
            pbr['baseColorTexture'] = dict(index=len(images))
            images.append(dict(bufferView=add_view(blob), mimeType=mime))
        slots = None
        if key in flow_ranges:
            from city_traffic import flow_attribute
            ranges = flow_ranges[key]
            if (not isinstance(ranges, (list, tuple)) or not ranges
                    or any(not isinstance(r, (list, tuple)) or len(r) != 3 for r in ranges)):
                raise ValueError('运动部件需要车船编号和顶点范围')
            slots = flow_attribute(len(mesh.positions), ranges)
        positions, normals, uv, slots, indices = _vertices(mesh, uv, slots)
        attributes = dict(POSITION=vectors(positions, True), NORMAL=vectors(normals))
        if uv is not None:
            attributes['TEXCOORD_0'] = vectors(uv, size=2)
        if slots is not None:
            view = add_view(struct.pack(f'<{len(slots)}f', *slots), 34962)
            attributes['_FLOW'] = len(accessors)
            accessors.append(dict(bufferView=view, componentType=5126, count=len(slots),
                                  type='SCALAR', min=[min(slots)], max=[max(slots)]))
        primitive = dict(attributes=attributes, material=i)
        if indices:
            component, packed = indices
            index = add_view(packed, 34963)
            accessors.append(dict(bufferView=index, componentType=component,
                                  count=len(mesh.positions), type="SCALAR"))
            primitive["indices"] = len(accessors)-1
        meshes.append(dict(name=key, primitives=[primitive]))
        nodes.append(dict(name=key, mesh=i))
    doc = dict(asset=dict(version="2.0"), scene=0, scenes=[dict(nodes=[0])], nodes=nodes,
               materials=materials, meshes=meshes, accessors=accessors, bufferViews=views,
               buffers=[dict(byteLength=len(binary))])
    if images:
        # Clamp at the printed edge so mip filtering cannot wrap the opposite margin onto it.
        doc.update(images=images, samplers=[dict(wrapS=33071, wrapT=33071)],
                   textures=[dict(source=i, sampler=0) for i in range(len(images))])
    data = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode()
    data += b" " * (-len(data) % 4)
    header = struct.pack("<4sIII4s", b"glTF", 2, 28 + len(data) + len(binary), len(data), b"JSON")
    return header + data + struct.pack("<I4s", len(binary), b"BIN\0") + binary
