import * as T from 'three';
const { terrain: data, stops, attribution } = window.cityModel;
const textureUrl = window.cityTexture;
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js';
import { annotate, places } from './route-labels.js';

const W = 1280,
  H = 720;
const renderer = new T.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setSize(W, H);
renderer.setClearColor(0xcbd9d1);
const scene = new T.Scene();
scene.fog = new T.FogExp2(0xc1d1ca, 0.00055);
const camera = new T.PerspectiveCamera(43, W / H, 0.7, 15000);
const { w, h, size, gw, gh } = data;
const tiles = 2 ** data.zoom;
const datum = data.baseElevation ?? data.dem.reduce((lowest, h) => Math.min(lowest, h), Infinity);
const verticalScale = data.verticalScale ?? 0.115;
function alt(x, z) {
  const a = Math.max(0, Math.min(gw - 1.01, (x / w) * (gw - 1))),
    b = Math.max(0, Math.min(gh - 1.01, (z / h) * (gh - 1))),
    i = Math.floor(a) + Math.floor(b) * gw;
  const lo = T.MathUtils.lerp(data.dem[i], data.dem[i + 1], a % 1),
    hi = T.MathUtils.lerp(data.dem[i + gw], data.dem[i + gw + 1], a % 1);
  return (T.MathUtils.lerp(lo, hi, b % 1) - datum) * verticalScale;
}
function point(s) {
  const x = (((s.lon + 180) / 360) * tiles - data.x) * size,
    z = (((1 - Math.asinh(Math.tan((s.lat * Math.PI) / 180)) / Math.PI) * tiles) / 2 - data.y) * size;
  return new T.Vector3(x, alt(x, z) + 0.22, z);
}
const pts = stops.map(point);
const tex = new T.TextureLoader().load(textureUrl);
tex.colorSpace = T.SRGBColorSpace;
tex.anisotropy = 8;
const geom = new T.PlaneGeometry(w, h, gw - 1, gh - 1);
geom.rotateX(-Math.PI / 2);
geom.translate(w / 2, 0, h / 2);
const pos = geom.attributes.position;
for (let i = 0; i < pos.count; i++) pos.setY(i, (data.dem[i] - datum) * verticalScale);
geom.computeVertexNormals();
scene.add(new T.Mesh(geom, new T.MeshStandardMaterial({ map: tex, roughness: 1 })));
scene.add(new T.HemisphereLight(0xf8ffff, 0x718885, 1.25));
const light = new T.DirectionalLight(0xf4f6e9, 2.1);
light.position.set(-300, 470, -230);
scene.add(light);
const vertices = [],
  colors = [],
  shade = new T.Color();
function tri(a, b, c, col) {
  vertices.push(...a, ...b, ...c);
  shade.set(col);
  for (let j = 0; j < 3; j++) colors.push(shade.r, shade.g, shade.b);
}
function inside([x, z], ring) {
  let contained = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [a, b] = ring[i],
      [c, f] = ring[j];
    if (b > z !== f > z && x < ((c - a) * (z - b)) / (f - b) + a) contained = !contained;
  }
  return contained;
}
for (const [height, poly] of data.buildings) {
  const landmark = places.find((l) => inside(l.xz, poly));
  const p = poly;
  if (p.length < 3) continue;
  const y = alt(...p[0]) + 0.1,
    top = y + Math.max(1.05, Math.min(12, height * 0.23));
  const floor = p.map(([x, z]) => [x, y - 0.5, z]),
    roof = p.map(([x, z]) => [x, top, z]);
  for (const [a, b, c] of T.ShapeUtils.triangulateShape(
    p.map(([x, z]) => new T.Vector2(x, z)),
    [],
  ))
    tri(roof[a], roof[b], roof[c], landmark ? 0x51afad : 0xf1f0e1);
  for (let a = 0; a < p.length; a++) {
    let b = (a + 1) % p.length,
      c = landmark ? 0x408c89 : p[b][0] - p[a][0] > 0 ? 0xa2b5ac : 0x748f89;
    tri(floor[a], roof[a], roof[b], c);
    tri(floor[a], roof[b], floor[b], c);
  }
}
// Cast short directional contact shadows on the model terrain.
for (const [, poly] of data.buildings) {
  const ring = poly;
  if (ring.length < 3) continue;
  const roof = ring.map(([x, z]) => [x + 1.25, alt(x, z) + 0.12, z + 1.1]);
  for (const [a, b, c] of T.ShapeUtils.triangulateShape(
    ring.map(([x, z]) => new T.Vector2(x, z)),
    [],
  ))
    tri(roof[a], roof[b], roof[c], 0x839b8e);
}
for (const [x, z] of data.trees) {
  const y = alt(x, z),
    radius = 0.52,
    height = 1.1;
  const base = Array.from({ length: 5 }, (_, j) => [
    x + radius * Math.cos(j * 1.2566),
    y + 0.25,
    z + radius * Math.sin(j * 1.2566),
  ]);
  for (let j = 0; j < 5; j++)
    tri(base[j], base[(j + 1) % 5], [x, y + height, z], j < 2 ? 0x678f77 : 0x547e6b);
}
const blocks = new T.BufferGeometry();
blocks.setAttribute('position', new T.Float32BufferAttribute(vertices, 3));
blocks.setAttribute('color', new T.Float32BufferAttribute(colors, 3));
scene.add(new T.Mesh(blocks, new T.MeshBasicMaterial({ vertexColors: true, side: T.DoubleSide })));
const canvas = document.createElement('canvas');
canvas.width = W;
canvas.height = H;
const ctx = canvas.getContext('2d');
function project(pt) {
  let p = pt.clone().project(camera);
  return [((1 + p.x) * W) / 2, ((1 - p.y) * H) / 2, p.z];
}
const smooth = (t) => t * t * (3 - 2 * t);
window.ready = () => tex.image?.naturalWidth > 0;

const ground = (x, z, delta = 0) => new T.Vector3(x, alt(x, z) + delta, z);
const bounds = new T.Box3().setFromPoints(pts),
  center = bounds.getCenter(new T.Vector3());
const overviewRange =
  Math.max(
    ...stops.map((s) => s.range),
    bounds.max.x - bounds.min.x,
    (bounds.max.z - bounds.min.z) * 1.72,
  ) * 1.12;
function aim(focus, radius, bearing, tilt, shift) {
  scene.fog.density = Math.min(0.00048, 0.2 / radius);
  camera.setViewOffset(W, H, W * shift, 0, W, H);
  camera.position
    .copy(focus)
    .add(
      new T.Vector3(
        radius * Math.sin(bearing) * Math.cos(tilt),
        radius * Math.sin(tilt),
        radius * Math.cos(bearing) * Math.cos(tilt),
      ),
    );
  camera.lookAt(focus);
  camera.updateMatrixWorld();
  renderer.render(scene, camera);
  ctx.drawImage(renderer.domElement, 0, 0);
}
window.cityshot = (index, progress) => {
  const first = index === 0,
    wide = first && progress <= 0.53;
  const u = smooth(first ? Math.max(0, (progress - 0.53) / 0.47) : progress);
  const s = stops[index],
    b = pts[index],
    a = first ? center : pts[index - 1],
    focus = a.clone().lerp(b, u);
  const initial = first ? overviewRange : stops[index - 1].range;
  const radius = first
    ? Math.exp(T.MathUtils.lerp(Math.log(initial), Math.log(s.range), u))
    : T.MathUtils.lerp(initial, s.range, u) +
      Math.sin(Math.PI * u) * Math.min(900, a.distanceTo(b) * 0.46);
  aim(
    focus,
    radius,
    first ? 0.46 * u : 0.46 + Math.sin(Math.PI * u) * 0.12,
    first ? 1.03 - 0.34 * u : 0.69 + Math.sin(Math.PI * u) * 0.15,
    first ? 0.25 * u : 0.25,
  );
  annotate(
    ctx,
    project,
    ground,
    stops,
    pts,
    index,
    wide ? 'wide' : u > 0.96 ? 'near' : 'flight',
    radius,
    u,
  );
  return canvas.toDataURL('image/jpeg', 0.94).split(',')[1];
};
window.panorama = (index, bearing, tilt, range, panX = 0, panZ = 0) => {
  const landmark = index < -1 ? places[-index - 2] : null;
  const origin = landmark ? ground(...landmark.xz, 0.22) : index < 0 ? center : pts[index],
    target = ground(
      Math.max(0, Math.min(w, origin.x + panX)),
      Math.max(0, Math.min(h, origin.z + panZ)),
      0.22,
    );
  aim(target, range || overviewRange, bearing, tilt, 0);
  window.mapHits = [];
  annotate(
    ctx,
    project,
    ground,
    stops,
    pts,
    index < 0 ? stops.length - 1 : index,
    index === -1 && range > 500 ? 'wide' : 'free',
    range || overviewRange,
    1,
    window.mapHits,
  );
  return canvas;
};
window.viewInfo = { overviewRange, stops, landmarks: places.map((l) => l.name) };
window.exportCity = async () => {
  const content = new T.Group();
  for (const item of scene.children)
    if (item.isMesh) {
      let mesh = item.clone();
      mesh.name = content.children.length ? 'Buildings and vegetation' : 'City terrain and streets';
      content.add(mesh);
    }
  const ptsGroup = new T.Group();
  ptsGroup.name = 'Narrated itinerary';
  stops.forEach((s, i) => {
    const pin = new T.Object3D();
    pin.name = s.label;
    pin.position.copy(pts[i]);
    pin.userData = { longitude: s.lon, latitude: s.lat };
    ptsGroup.add(pin);
  });
  content.add(ptsGroup);
  content.userData = {
    attribution,
    note: 'Building heights and local terrain relief are illustrative.',
  };
  const file = await new GLTFExporter().parseAsync(content, { binary: true });
  return await new Promise((resolve) => {
    const fr = new FileReader();
    fr.onload = () => resolve(fr.result.split(',')[1]);
    fr.readAsDataURL(new Blob([file]));
  });
};
