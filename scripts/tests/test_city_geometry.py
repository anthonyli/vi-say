# SPDX-License-Identifier: Apache-2.0
import base64
import math
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_geometry import Mesh, _index_format, glb_bytes
from city_roam import read_glb
from city_scale import measure


class CityGeometry(unittest.TestCase):
    def assert_outward(self, mesh, inside):
        self.assertEqual(len(mesh.positions), len(mesh.normals))
        for p, n in zip(mesh.positions, mesh.normals):
            self.assertAlmostEqual(math.hypot(*n), 1)
            self.assertGreater(sum((x - y) * z for x, y, z in zip(p, inside, n)), 0)

    def test_face_order_and_bad_face_is_atomic(self):
        a, b, c, d = (0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)
        m = Mesh().face(a, b, c, d).face(a, c, b)
        self.assertEqual(m.positions, [a, b, c, a, c, d, a, c, b])
        self.assertEqual(m.normals, [(0, 0, 1)] * 6 + [(0, 0, -1)] * 3)
        for invalid in [(a, b), (a, b, c, d, a), (a, b, c, c), (a, b, c, b), (a, a, b),
                        (a, b, (0, math.nan, 1)), (a, b, (True, 2, 3)), (a, b, (1, 2))]:
            with self.assertRaises(ValueError):
                m.face(*invalid)
        self.assertEqual(len(m.positions), 9)

    def test_box_and_capped_tubes_have_outward_normals(self):
        center = (2, 3, 4)
        box = Mesh().box(center, (4, 6, 8))
        self.assertEqual(len(box.positions), 36)
        self.assert_outward(box, center)
        for end in [(5, 0, 0), (0, -2, 0), (0, 0, 8), (-4, 2, 5)]:
            m = Mesh().tube((0, 0, 0), end, .25, sides=7)
            self.assertEqual(len(m.positions), 7 * 4 * 3)
            self.assert_outward(m, tuple(x / 2 for x in end))
            self.assertEqual(m.positions.count(end), 7)
            self.assertEqual(m.positions.count((0, 0, 0)), 7)

    def test_inline_glb_material_bounds_and_selectable_heights(self):
        parts = {"台": (Mesh().box((0, 1, 0), (.4, 2, 3)), "#0080ff"),
                 "柱": (Mesh().tube((0, 2, 0), (0, 6, 0), .1), "#0A0000")}
        raw = glb_bytes("门廊", parts)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "portico.glb"
            path.write_bytes(raw)
            doc = read_glb(path)
            self.assertEqual(doc["nodes"][0]["children"], [1, 2])
            for name, height in [("门廊", 6), ("台", 2), ("柱", 6)]:
                result = measure(path, doc, dict(node=name, height_m=height, tolerance_m=0))
                self.assertEqual(result["measured_m"], height)
        pbr = doc["materials"][0]["pbrMetallicRoughness"]
        self.assertAlmostEqual(pbr["baseColorFactor"][1], .2158605)
        self.assertEqual(pbr["metallicFactor"], 0)
        start = 28 + struct.unpack_from("<I", raw, 12)[0]
        self.assertEqual(start + doc["buffers"][0]["byteLength"], len(raw))
        for mesh in doc["meshes"]:
            attributes = mesh["primitives"][0]["attributes"]
            self.assertEqual(set(attributes), {"POSITION", "NORMAL"})
            acc = doc["accessors"][attributes["POSITION"]]
            view = doc["bufferViews"][acc["bufferView"]]
            offset = start + view["byteOffset"]
            points = struct.iter_unpack("<3f", raw[offset:offset + view["byteLength"]])
            for i, values in enumerate(zip(*points)):
                self.assertEqual((acc["min"][i], acc["max"][i]), (min(values), max(values)))

    def test_indices_preserve_sharp_edges_and_triangle_order(self):
        box = Mesh().box((0, 1, 0), (2, 2, 2))
        panel = Mesh().face((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0))
        raw = glb_bytes("root", {"box": (box, "#333333"), "panel": (panel, "#999999")})
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "mesh.glb"
            path.write_bytes(raw)
            doc = read_glb(path)
        start = 28 + struct.unpack_from("<I", raw, 12)[0]

        def unpack(index, fmt):
            acc = doc["accessors"][index]
            view = doc["bufferViews"][acc["bufferView"]]
            offset = start + view["byteOffset"]
            return list(struct.iter_unpack(fmt, raw[offset:offset + view["byteLength"]]))

        primitive = doc["meshes"][0]["primitives"][0]
        indices = [i for i, in unpack(primitive["indices"], "<B")]
        for attr, values in (("POSITION", box.positions), ("NORMAL", box.normals)):
            data = unpack(primitive["attributes"][attr], "<3f")
            self.assertEqual(len(data), 24)
            self.assertEqual([data[i] for i in indices], values)
        # Sharing two vertices of one quad wouldn't pay for an extra JSON accessor.
        self.assertNotIn("indices", doc["meshes"][1]["primitives"][0])

    def test_index_width_reserved_values_and_alignment(self):
        self.assertEqual(_index_format(65535), (5123, "H"))
        self.assertEqual(_index_format(65536), (5125, "I"))
        for count, component in [(255, 5121), (256, 5123)]:
            m = Mesh()
            for i in range(1, count - 1):
                m.face((0, 0, 0), (i, 0, 0), (0, 1, 0))
            raw = glb_bytes("root", {"a": (m, "#112233"), "b": (m, "#445566")})
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "aligned.glb"
                path.write_bytes(raw)
                doc = read_glb(path)
                measure(path, doc, dict(node="b", height_m=1, tolerance_m=0))
            self.assertEqual(len(raw) % 4, 0)
            self.assertTrue(all(view["byteOffset"] % 4 == 0 for view in doc["bufferViews"]))
            for mesh in doc["meshes"]:
                primitive = mesh["primitives"][0]
                acc = doc["accessors"][primitive["indices"]]
                self.assertEqual(acc["componentType"], component)
                self.assertEqual(acc["count"], len(m.positions))

    def test_textured_indexed_strip_preserves_uv_seams_and_view_offsets(self):
        mesh = Mesh()
        for i in range(8):
            mesh.face((i, 0, 0), (i+1, 0, 0), (i+1, 1, 0), (i, 1, 0))
        image = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0l'
                                 'EQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
        uv = [(0, 1), (1, 1), (1, 0), (0, 1), (1, 0), (0, 0)] * 8
        parts = {'strip': (mesh, '#ffffff')}
        raw = glb_bytes('root', parts, textures={'strip': (uv, image)})
        offset = 28 + struct.unpack_from('<I', raw, 12)[0]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'textured.glb'
            path.write_bytes(raw)
            doc = read_glb(path)

        def unpack(index, fmt):
            acc = doc['accessors'][index]
            view = doc['bufferViews'][acc['bufferView']]
            start = offset + view['byteOffset']
            return list(struct.iter_unpack(fmt, raw[start:start+view['byteLength']]))

        prim = doc['meshes'][0]['primitives'][0]
        data = unpack(prim['attributes']['TEXCOORD_0'], '<2f')
        self.assertEqual(len(data), 32)
        self.assertEqual([data[i] for i, in unpack(prim['indices'], '<B')], uv)
        for bad in ({'other': (uv, image)}, {'strip': (uv[1:], image)}, {'strip': (uv, b'bad')}):
            with self.assertRaises(ValueError):
                glb_bytes('root', parts, textures=bad)

    def test_invalid_parts_and_dimensions(self):
        a, b = (0, 0, 0), (1, 1, 1)
        m = Mesh().box(a, b)
        for sizes in [(1, 0, 1), (-1, 1, 1), (1, 1, math.inf)]:
            with self.assertRaises(ValueError):
                m.box(a, sizes)
        for args in [(a, a, 1), (a, b, 0), (a, b, 1, 2), (a, b, 1, 2.5), (a, b, math.inf)]:
            with self.assertRaises(ValueError):
                m.tube(*args)
        collapsed = Mesh().box((1e9, 0, 0), b)
        for parts in [{}, {"": (m, "#333333")}, {"root": (m, "#333333")}, {"part": m},
                      {"part": (m, "#fff")}, {"part": (Mesh(), "#000000")},
                      {"part": (collapsed, "#333333")}]:
            with self.assertRaises(ValueError):
                glb_bytes("root", parts)
