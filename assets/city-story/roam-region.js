// SPDX-License-Identifier: Apache-2.0
// The whole municipality and the street-scale DEM usually have different extents.
// Extrude the supplied administrative polygons; height here represents no statistic.
import * as T from 'three';
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js';
import { northing, projectDistricts } from './district-projection.js';
import { districtLayer } from './district-map.js';

export function municipalMap(collection, ctx, camera) {
  const { point } = projectDistricts(collection, { width: 730, height: 355, cx: 0, cy: 0 });
  const world = ({ lon, lat }) => {
    const [x, z] = point(lon, northing(lat));
    return new T.Vector3(x, 0, z);
  };
  const screen = (p) => {
    const v = p.clone().project(camera);
    return [(v.x + 1) * 640, (1 - v.y) * 360, v.z];
  };
  const layer = districtLayer(collection.features, world, screen, ctx, 0);
  let labels = [];
  async function exportDistricts() {
    const model = new T.Group();
    const side = new T.MeshStandardMaterial({ color: 0x254467, roughness: 0.7 });
    const surfaces = [0x7598c4, 0x597fa9, 0x557ba3, 0x83a3cd, 0x638fc0].map(
      (color) => new T.MeshStandardMaterial({ color, roughness: 0.72, metalness: 0.12 }),
    );
    for (const [i, { properties, geometry }] of collection.features.entries()) {
      const polygons = geometry.type === 'MultiPolygon' ? geometry.coordinates : [geometry.coordinates];
      const ring = (coords) =>
        coords.map(([lon, lat]) => {
          const v = world({ lon, lat });
          return new T.Vector2(v.x, -v.z);
        });
      const shapes = polygons.map(([outer, ...holes]) => {
        const shape = new T.Shape(ring(outer));
        for (const hole of holes) shape.holes.push(new T.Path(ring(hole)));
        return shape;
      });
      const geo = new T.ExtrudeGeometry(shapes, { depth: 16, bevelEnabled: false });
      geo.rotateX(-Math.PI / 2);
      geo.translate(0, -16, 0);
      const mesh = new T.Mesh(geo, [surfaces[i % surfaces.length], side]);
      mesh.name = properties.name;
      model.add(mesh);
    }
    const bytes = await new GLTFExporter().parseAsync(model, { binary: true });
    const reader = new FileReader();
    return new Promise((ok, no) => {
      reader.onload = () => ok(reader.result.split(',')[1]);
      reader.onerror = () => no(reader.error);
      reader.readAsDataURL(new Blob([bytes]));
    });
  }
  function draw(selected, hide) {
    const area = layer.districts[selected];
    labels = [
      { x: 0, y: 0, w: 1280, h: 105 },
      { x: 0, y: 575, w: 1280, h: 145 },
      { x: 0, y: 485, w: 410, h: 90 },
    ];
    layer.draw(area?.target, true, hide ? null : labels);
    return area?.name;
  }
  function hit(x, y) {
    const label = labels.find(
      (b) => b.target != null && x >= b.x && y >= b.y && x <= b.x + b.w && y <= b.y + b.h,
    );
    const target = label?.target ?? layer.hit(x, y);
    return layer.districts.findIndex((d) => d.target === target);
  }
  function pose(selected, u) {
    const district = layer.districts[selected];
    if (district) {
      const center = district.box.getCenter(new T.Vector3()),
        size = district.box.getSize(new T.Vector3());
      return [center.x, 0, center.z, 0.02, 1.12, Math.max(30, size.x * 1.35, size.z * 2.16)];
    }
    return [0, 0, 0, -0.065 + 0.115 * u, 1.03 + 0.065 * u, 836 - 54 * u];
  }
  return { draw, hit, pose, exportDistricts };
}
