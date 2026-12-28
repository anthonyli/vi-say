# SPDX-License-Identifier: Apache-2.0
"""Measure a static landmark's apex above its ground datum in the active glTF scene."""

import math
import struct


def vertical(row, node):
    """Compose just the world Y row with a glTF column-major matrix or TRS."""
    if 'matrix' in node:
        matrix = node['matrix']
        return tuple(sum(v * matrix[i + j] for j, v in enumerate(row)) for i in range(0, 16, 4))
    u, v, w, offset = row
    x, y, z, r = node.get('rotation', (0, 0, 0, 1))
    a, b, c = node.get('scale', (1, 1, 1))
    dx, dy, dz = node.get('translation', (0, 0, 0))
    return (
        a * (u * (1 - 2*y*y - 2*z*z) + 2*v*(x*y + z*r) + 2*w*(x*z - y*r)),
        b * (2*u*(x*y - z*r) + v * (1 - 2*x*x - 2*z*z) + 2*w*(y*z + x*r)),
        c * (2*u*(x*z + y*r) + 2*v*(y*z - x*r) + w * (1 - 2*x*x - 2*y*y)),
        offset + u*dx + v*dy + w*dz,
    )


def packed(stream, start, doc, accessor, size):
    """Read only an inline, bounded span, preserving interleaved vertex stride."""
    view = doc['bufferViews'][accessor['bufferView']]
    stride = view.get('byteStride', size)
    offset = accessor.get('byteOffset', 0)
    count = accessor['count']
    base = view.get('byteOffset', 0)
    length = (count - 1) * stride + size
    if (view['buffer'] != 0 or count < 1 or stride < size or offset < 0 or base < 0
            or offset + length > view['byteLength'] or base + view['byteLength'] > doc['buffers'][0]['byteLength']
            or 'sparse' in accessor or 'EXT_meshopt_compression' in view.get('extensions', {})):
        raise ValueError('请检查建筑的顶点数据')
    stream.seek(start + base + offset)
    return stream.read(length), stride


def apex(stream, start, doc, primitive, row):
    # Reading the vertices also works when a pitched roof is rotated. The
    # transformed corners of its bounding box may lie well above its ridge.
    accessor = doc['accessors'][primitive['attributes']['POSITION']]
    if (accessor['componentType'] != 5126 or accessor['type'] != 'VEC3'
            or 'KHR_draco_mesh_compression' in primitive.get('extensions', {})):
        raise ValueError('建筑校高需要普通浮点顶点')
    data, stride = packed(stream, start, doc, accessor, 12)
    used = None
    if 'indices' in primitive:
        # Several primitives can share a POSITION accessor. An unreferenced
        # vertex (e.g. a crane next to the roof) is not part of this building.
        indices = doc['accessors'][primitive['indices']]
        if indices['type'] != 'SCALAR' or indices['componentType'] not in (5121, 5123, 5125):
            raise ValueError('请检查建筑的顶点索引')
        index = struct.Struct({5121: '<B', 5123: '<H', 5125: '<I'}[indices['componentType']])
        buf, step = packed(stream, start, doc, indices, index.size)
        used = bytearray(accessor['count'])
        for pos in range(0, len(buf), step):
            used[index.unpack_from(buf, pos)[0]] = 1
    u, v, w, dy = row
    top = -math.inf
    for i in range(0, len(data), stride):
        if used is not None and not used[i // stride]:
            continue
        x, y, z = struct.unpack_from('<3f', data, i)
        height = u*x + v*y + w*z + dy
        if not math.isfinite(height):
            raise ValueError('建筑顶点高度无效')
        top = max(top, height)
    return top


def measure(path, doc, spec, metres=1):
    """Y=0 is the ground. Exclude foundations, trees and sky by choosing the building node."""
    if not isinstance(spec, dict) or spec.keys() - {'height_m', 'node', 'tolerance_m'}:
        raise ValueError('height_check 接受 height_m、node、tolerance_m')
    expected = spec.get('height_m')
    tolerance = spec.get('tolerance_m', .15)
    name = spec.get('node')
    if (not all(type(n) in (int, float) and math.isfinite(n) for n in (expected, tolerance, metres))
            or expected <= 0 or tolerance < 0 or metres <= 0
            or name is not None and (not isinstance(name, str) or not name.strip())):
        raise ValueError('请检查建筑高度、节点名和允许偏差')
    nodes = doc.get('nodes', [])
    selected = 0
    top = -math.inf
    visited = set()
    try:
        with path.open('rb') as stream:
            stream.seek(12)
            start = struct.unpack('<I', stream.read(4))[0] + 28
            stream.seek(start - 8)
            size, kind = struct.unpack('<I4s', stream.read(8))
            buffer = doc['buffers'][0]
            if (kind != b'BIN\0' or start + size > path.stat().st_size
                    or 'uri' in buffer or buffer['byteLength'] > size):
                raise ValueError('建筑校高需要完整的 GLB 内嵌顶点数据')
            roots = doc['scenes'][doc.get('scene', 0)]['nodes']
            stack = [(i, (0, 1, 0, 0), name is None) for i in roots]
            while stack:
                i, row, active = stack.pop()
                if i in visited or not 0 <= i < len(nodes):
                    raise ValueError('请检查建筑层级中重复或缺失的节点')
                visited.add(i)
                node = nodes[i]
                row = vertical(row, node)
                if name and node.get('name') == name:
                    selected += 1
                    active = True
                stack.extend((child, row, active) for child in node.get('children', []))
                if not active or 'mesh' not in node:
                    continue
                if 'skin' in node or 'EXT_mesh_gpu_instancing' in node.get('extensions', {}):
                    raise ValueError('请指定建筑主体的静态节点')
                for primitive in doc['meshes'][node['mesh']]['primitives']:
                    top = max(top, apex(stream, start, doc, primitive, row))
    except (KeyError, IndexError, TypeError, OverflowError, struct.error) as exc:
        raise ValueError('无法读取校高节点 ' + path.name) from exc
    if (name and selected != 1) or not math.isfinite(top):
        raise ValueError(f'校高节点应唯一且含有可测几何 {name or path.name}')
    measured = top * metres
    if abs(measured - expected) > tolerance + 1e-5:
        raise ValueError(f'{path.name} 地上高度 {measured:.3f} 米，与参照 {expected:g} 米相差超过 {tolerance:g} 米')
    return dict(node=name, height_m=expected, measured_m=round(measured, 4), tolerance_m=tolerance)
