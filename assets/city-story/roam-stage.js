// SPDX-License-Identifier: Apache-2.0
import * as T from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { cameraAt, eyeOf, subjectFraming } from './roam-camera.mjs';
import { municipalMap } from './roam-region.js';

const { props: doc } = window.viSayPreview;
const { roam, shots, routeStops: stops } = doc;
const canvas = document.querySelector('canvas'),
  ctx = canvas.getContext('2d');
const renderer = new T.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
renderer.debug.onShaderError = (_gl, _program, vs, fs) => {
  throw Error('三维材质编译失败 ' + [_gl.getShaderInfoLog(vs), _gl.getShaderInfoLog(fs)].join(' '));
};
// Sample the transparent geometry pass before any background, labels or route ink.
const sample = document.createElement('canvas');
sample.width = 96;
sample.height = 54;
const probe = sample.getContext('2d', { willReadFrequently: true });
function coverage() {
  probe.clearRect(0, 0, 96, 54);
  probe.drawImage(renderer.domElement, 0, 0, 96, 54);
  const pixels = probe.getImageData(0, 0, 96, 54).data;
  let n = 0;
  for (let i = 3; i < pixels.length; i += 4) if (pixels[i] > 24) n++;
  return n / (96 * 54);
}
renderer.setSize(1920, 1080, false);
renderer.toneMapping = T.ACESFilmicToneMapping;
const camera = new T.PerspectiveCamera(37, 16 / 9, 0.01, 50000);
const districts = municipalMap(doc.map.districts, ctx, camera);
window.exportDistricts = districts.exportDistricts;
window.hitDistrict = districts.hit;
const room = new RoomEnvironment(),
  pm = new T.PMREMGenerator(renderer);
const environment = pm.fromScene(room, 0.07).texture;
pm.dispose();
room.dispose();
const loader = new GLTFLoader(),
  cache = new Map();
// Chrome can refuse an ImageBitmapLoader fetch for a blob:null URL on file://.
// Decode the embedded image bytes directly. Leave samplers and color space to glTF.
loader.register((parser) => {
  const base = parser.loadImageSource.bind(parser);
  const bitmaps = new Map();
  parser.loadImageSource = async (i, sourceLoader) => {
    const image = parser.json.images[i];
    if (image.bufferView == null || !window.createImageBitmap) return base(i, sourceLoader);
    if (!bitmaps.has(i))
      bitmaps.set(
        i,
        parser.getDependency('bufferView', image.bufferView).then((bytes) =>
          createImageBitmap(new Blob([bytes], { type: image.mimeType }), {
            colorSpaceConversion: 'none',
            premultiplyAlpha: 'none',
          }),
        ),
      );
    return new T.CanvasTexture(await bitmaps.get(i));
  };
  return { name: 'EmbeddedCityTextures' };
});
async function load(name) {
  if (!cache.has(name))
    cache.set(
      name,
      (async () => {
        const data = await new Promise((ok, no) => {
          const node = document.createElement('script');
          node.src = './media/' + name + '.js';
          node.onload = () => {
            ok(window.roamData[name]);
            delete window.roamData[name];
            node.remove();
          };
          node.onerror = () => no(Error('模型读取失败 ' + name));
          document.head.append(node);
        });
        const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
        const { scene: object, animations, parser } = await loader.parseAsync(bytes.buffer, '');
        const textures = await parser.getDependencies('texture');
        if (textures.some((t) => !t?.image?.width || !t.image.height))
          throw Error('三维模型存在无法解码的纹理 ' + name);
        const bounds = new T.Box3().setFromObject(object);
        const span = bounds.getSize(new T.Vector3()).length();
        if (!Number.isFinite(span) || span <= 0) throw Error('无可见模型 ' + name);
        const asArray = (box) => ({ min: box.min.toArray(), max: box.max.toArray() });
        const parts = [];
        if (name !== 'street.glb' && name !== 'districts.glb')
          object.traverse((o) => {
            if (!o.isMesh || o.isInstancedMesh || o.isSkinnedMesh) return;
            if (!o.geometry.boundingBox) o.geometry.computeBoundingBox();
            parts.push(asArray(o.geometry.boundingBox.clone().applyMatrix4(o.matrixWorld)));
          });
        const fit = subjectFraming(asArray(bounds), parts);
        const center = new T.Vector3(...fit.center);
        const scene = new T.Scene();
        scene.environment = environment;
        const sky = new T.HemisphereLight(0xfff1df, 0x8398ad, 1.45);
        const sun = new T.DirectionalLight(0xffd4a1, 3.1);
        sun.position.set(-1.1, 1.45, 0.71);
        const rim = new T.DirectionalLight(0xb4ddff, 0.9);
        rim.position.set(1, 0.54, -0.96);
        const root = new T.Group();
        root.add(object);
        scene.add(root, sky, sun, rim);
        const mixer = new T.AnimationMixer(object);
        for (const clip of animations) mixer.clipAction(clip).play();
        object.traverse((o) => {
          if (!o.isMesh) return;
          for (const m of [].concat(o.material)) {
            if (m.isMeshBasicMaterial || !m.color) continue;
            const water = /water|水面|江水|河水/u.test(m.name);
            const blocks =
              /building|楼宇|^坊/i.test(m.name) ||
              o.name.startsWith('Buildings_and_vegetation') ||
              o.name === 'Buildings and vegetation';
            if (!blocks && !water) continue;
            const clock = { value: 0 },
              night = { value: 0 };
            m.userData.roam = { clock, night };
            m.customProgramCacheKey = () => (water ? 'water' : 'windows');
            m.onBeforeCompile = (shader) => {
              shader.uniforms.cityTime = clock;
              shader.uniforms.cityNight = night;
              shader.vertexShader =
                'varying vec3 worldPt;\n' +
                shader.vertexShader.replace(
                  '#include <begin_vertex>',
                  '#include <begin_vertex>\nworldPt=(modelMatrix*vec4(position,1.)).xyz;',
                );
              shader.fragmentShader =
                'varying vec3 worldPt;uniform float cityTime;uniform float cityNight;\n' +
                shader.fragmentShader.replace(
                  '#include <color_fragment>',
                  '#include <color_fragment>\n' +
                    (water
                      ? 'diffuseColor.rgb *= 1.+.032*sin(worldPt.z*.51+sin(worldPt.x*.31)+cityTime*.74);'
                      : 'vec3 fn=abs(normalize(cross(dFdx(worldPt),dFdy(worldPt))));' +
                        'vec2 uv=vec2(fn.z>fn.x?worldPt.x:worldPt.z,worldPt.y)/' +
                        (roam.metric ? '3.8' : '.76') +
                        ';' +
                        'float pane=step(.32,fract(uv.x))*step(.33,fract(uv.y))*(1.-smoothstep(.15,.6,fn.y))*(1.-smoothstep(.6,1.8,fwidth(uv.y)));' +
                        'diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.038,.11,.17),.58*pane);' +
                        'totalEmissiveRadiance+=cityNight*vec3(1.,.54,.21)*pane*step(.64,fract(sin(dot(floor(uv),vec2(12.7,36.3)))*47213.4));'),
                );
            };
          }
        });
        return {
          scene,
          object,
          root,
          sky,
          sun,
          rim,
          mixer,
          span,
          fitSpan: fit.span,
          center,
          textures: textures.length,
        };
      })(),
    );
  return cache.get(name);
}
const gold = '#ffdfa5',
  cream = '#fff8e9',
  navy = '#07172b';
function type(text, x, y, size, color = cream, align = 'left', width = 420, serif = false) {
  ctx.fillStyle = color;
  ctx.textAlign = align;
  ctx.font =
    '600 ' + size + 'px ' + (serif ? '"Songti SC","Noto Serif CJK SC",serif' : 'system-ui,sans-serif');
  ctx.fillText(text, x, y, width);
}
function panel(x, y, w, h, r, color) {
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, r);
  ctx.fill();
}
function pin([x, z], height) {
  const v = new T.Vector3(x, height, z).project(camera);
  return [(v.x + 1) * 640, (1 - v.y) * 360, v.z];
}
function pathLine(points, style, width, dash = []) {
  ctx.strokeStyle = style;
  ctx.lineWidth = width;
  ctx.setLineDash(dash);
  ctx.beginPath();
  let drawing = false;
  for (const [x, y, depth] of points) {
    if (depth != null && (depth <= -1 || depth >= 1)) {
      drawing = false;
      continue;
    }
    if (drawing) ctx.lineTo(x, y);
    else ctx.moveTo(x, y);
    drawing = true;
  }
  ctx.stroke();
  ctx.setLineDash([]);
}
function dot(x, y, r, c) {
  ctx.fillStyle = c;
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fill();
}
function ink(s, v, settings) {
  const stop = stops[s.station];
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';
  const selected = s.region ? districts.draw(settings.district, settings.hide) : null;
  if (!s.model && s.station) {
    const trail = stop.path.map((p) => pin(p, p[2] + 0.25));
    const tip = pin(v.point, v.point[2] + 0.25),
      past = [...trail.slice(0, v.edge + 1), tip];
    const future = [tip, ...trail.slice(v.edge + 1)];
    for (const seq of [past, future]) pathLine(seq, '#091932bc', 8);
    pathLine(future, '#fff9df', 2, [5, 6]);
    pathLine(past, '#ff9e22', 6);
    pathLine(past, '#fff2bb', 2);
    const [x, y] = tip;
    ctx.shadowColor = '#ffab36';
    ctx.shadowBlur = 16;
    dot(x, y, 12, '#fff5dc');
    dot(x, y, 10, '#ffac29');
    dot(x, y, 5, cream);
    ctx.shadowBlur = 0;
  }
  const fade = ctx.createLinearGradient(0, 0, 0, 720);
  for (const [a, b] of [
    [0, '#041123ed'],
    [0.24, '#06192c00'],
    [0.56, '#06192c00'],
    [1, '#041123ee'],
  ])
    fade.addColorStop(a, b);
  ctx.fillStyle = fade;
  ctx.fillRect(0, 0, 1280, 720);
  if (!s.model && !settings.hide) {
    const boxes = [];
    for (const mark of [
      ...stops.map((q) => ({ xz: q.mapPoint, name: q.label, y: q.y })),
      ...roam.landmarks,
    ]) {
      if (!mark.xz || !mark.name) continue;
      const [x, y, d] = pin(mark.xz, mark.y || 0);
      const w = Math.min(226, mark.name.length * 18 + 26);
      if (
        d >= 1 ||
        d <= -1 ||
        x < w / 2 + 38 ||
        x > 1240 - w / 2 ||
        y < 178 ||
        y > 495 ||
        Math.hypot(x - 640, y - 360) < 54 ||
        boxes.some(([X, Y, W]) => Math.abs(y - Y) < 85 && Math.abs(x - X) < (w + W) / 2 + 10)
      )
        continue;
      panel(x - w / 2, y - 63, w, 32, 5, '#071a30d9');
      type(mark.name, x, y - 40, 17, cream, 'center', w - 14);
      pathLine(
        [
          [x, y - 31],
          [x, y],
        ],
        '#fffa',
        1,
      );
      dot(x, y, 3.5, cream);
      boxes.push([x, y, w]);
      if (boxes.length >= 6) break;
    }
  }
  type(roam.city, 42, 58, 33, cream, 'left', 235, true);
  type(roam.english, 44, 80, 13, gold);
  panel(411, 28, 458, 56, 30, '#0a1b2cef');
  roam.labels.forEach((text, i) => {
    const x = 490 + i * 150;
    if (i === v.mode) panel(x - 72, 33, 144, 46, 24, gold);
    type(text, x, 63, 20, i === v.mode ? navy : cream, 'center', 130);
  });
  if (!s.model) {
    const angle = -v.pose[3];
    ctx.save();
    ctx.translate(1202, 98);
    ctx.rotate(angle);
    type('N', 0, -23, 15, gold, 'center');
    ctx.fillStyle = gold;
    ctx.beginPath();
    ctx.moveTo(0, -17);
    ctx.lineTo(-11, 19);
    ctx.lineTo(0, 12);
    ctx.lineTo(11, 19);
    ctx.fill();
    ctx.restore();
    const w = 142,
      h = 88,
      ox = 1080,
      oy = 451;
    panel(ox, oy, w, h, 10, '#081c32da');
    const [x0, z0, xf, zf] = roam.inset;
    const map = ([x, z]) => [
      ox + 10 + ((w - 20) * (x - x0)) / (xf - x0),
      oy + 8 + ((h - 16) * (z - z0)) / (zf - z0),
    ];
    for (const q of stops) pathLine(q.path.map(map), '#ffdda4a3', 1.6);
    for (const q of stops) dot(...map(q.mapPoint), 2, cream);
    dot(...map(v.point), 4, gold);
  }
  const title = selected || (s.model ? s.label : stop.label);
  const line = s.model
    ? s.labelEn
    : s.station
      ? stops[s.station - 1].label + '    →    ' + title
      : roam.city + '   /   ' + roam.labels[v.mode];
  type(s.region ? roam.city + '   /   市域区划' : line || '', 48, 521, 16, gold, 'left', 760);
  type(title, 44, 574, 44, cream, 'left', 845, true);
}
let serial = 0;
async function draw(k, frame, settings = {}) {
  const id = ++serial,
    original = shots[k];
  const s =
    settings.view === 0 && !original.region
      ? { ...original, region: true, model: 'districts.glb', label: roam.city, poses: [], moves: [] }
      : original;
  const a = await load(s.model || 'street.glb');
  if (id !== serial) return;
  const { scene, sky, sun, mixer, center, span, root } = a;
  const night = settings.night ?? s.night,
    detail = !!s.model;
  const v = cameraAt(doc, s, frame, settings.view);
  if (s.region) {
    v.mode = 0;
    v.pose = districts.pose(settings.district, v.progress);
  }
  if (settings.pose) v.pose = settings.pose.slice();
  const pose = v.pose;
  pose[3] += settings.yaw || 0;
  pose[4] = T.MathUtils.clamp(pose[4] + (settings.pitch || 0), -1.48, 1.53);
  pose[5] *= settings.zoom || 1;
  const fit = detail && !s.region && !s.poses.length && !settings.pose;
  const scale = fit ? 2 / a.fitSpan : 1;
  root.scale.setScalar(scale);
  root.position.copy(center).multiplyScalar(fit ? -scale : 0);
  const eye = eyeOf(pose);
  camera.position.set(...eye);
  camera.near = Math.max(0.0001, pose[5] / 2000);
  camera.far = pose[5] + span * scale * 3 + 10;
  camera.lookAt(...pose.slice(0, 3));
  camera.updateProjectionMatrix();
  scene.fog = detail ? null : new T.FogExp2(night ? 0x162c4d : 0x9db6c4, 0.18 / pose[5]);
  sky.intensity = night ? 0.58 : 1.5;
  sky.color.set(night ? 0x9cc6ff : 0xfff1df);
  sun.intensity = night ? 0.82 : 3.05;
  sun.color.set(night ? 0x8da5ff : 0xffdeb8);
  scene.environmentIntensity = night ? 0.12 : 0.36;
  renderer.toneMappingExposure = night ? 1.16 : 1.02;
  mixer.setTime((frame - s.first) / doc.fps);
  a.object.traverse((o) => {
    if (o.isMesh)
      for (const m of [].concat(o.material)) {
        const u = m.userData.roam;
        if (u) {
          u.clock.value = frame / doc.fps;
          u.night.value = +night;
        }
      }
  });
  renderer.render(scene, camera);
  const visible = settings.bake ? coverage() : null;
  if (settings.bake && (visible < 0.002 || (!detail && visible < 0.04)))
    throw Error(
      '三维镜头未拍到主体 ' +
        (s.label || stops[s.station].label) +
        ' 第 ' +
        frame +
        ' 帧，请核对模型坐标与相机',
    );
  ctx.setTransform(1.5, 0, 0, 1.5, 0, 0);
  const bg = ctx.createRadialGradient(625, 335, 12, 640, 340, 760);
  bg.addColorStop(0, detail ? '#365668' : night ? '#22344b' : '#a4bdcb');
  bg.addColorStop(1, navy);
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, 1280, 720);
  ctx.drawImage(renderer.domElement, 0, 0, 1280, 720);
  if (frame === s.first && doc.credits?.cards?.some((c) => c.file === s.roamPoster))
    window.cityCover = canvas.toDataURL('image/jpeg', 0.94).split(',')[1];
  ink(s, v, settings);
  canvas.dataset.district = s.region ? (settings.district ?? '') : '';
  canvas.dataset.frame = frame;
  canvas.dataset.station = s.station ?? '';
  canvas.dataset.view = v.mode;
  canvas.dataset.progress = v.progress;
  canvas.dataset.pose = pose.join(',');
  return { pose, eye, progress: v.progress, mode: v.mode, visible, textures: a.textures };
}
window.cityDraw = draw;
