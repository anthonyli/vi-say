// SPDX-License-Identifier: Apache-2.0
import * as T from 'three';
import { embeddedTextures, retainModel, unpackGLB } from './packed-glb.mjs';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import {
  aerialWeight,
  cameraAt,
  clampPitch,
  eyeOf,
  nearPlane,
  registeredPose,
  seekAnimation,
  streetWeight,
  subjectFraming,
  verticalFov,
} from './roam-camera.mjs';
import { municipalMap } from './roam-region.js';
import { arcCoverage } from './flight-geometry.mjs';
import { waterPass } from './water-pass.mjs';
import { aerialLight } from './aerial-light.mjs';
import { addStreetBloom } from './street-bloom.mjs';
import { landingPose } from './live-motion.mjs';
import { sceneTextures } from './live-preload.mjs';
import { propStage } from './prop-stage.mjs';

const { props: doc } = window.viSayPreview;
const { roam, shots, routeStops: stops } = doc;
// In the single-file player the GPU canvas is already on screen. The
// transparent 2D layer above it only draws map lettering and route marks.
export const liveStage = doc.live ? {} : null;
const canvas = document.querySelector(liveStage ? '#ink' : 'canvas'),
  ctx = canvas.getContext('2d');
const renderer = new T.WebGLRenderer({
  ...(liveStage ? { canvas: document.querySelector('#landscape') } : {}),
  antialias: true, alpha: true, preserveDrawingBuffer: !liveStage,
});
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
if (liveStage) liveStage.resize = (w, aspect = 16/9) => {
  const h = Math.round(w / aspect);
  if (renderer.domElement.width !== w || renderer.domElement.height !== h)
    renderer.setSize(w, h, false);
  const height = Math.round(canvas.width / aspect);
  if (canvas.height !== height) canvas.height = height;
  camera.aspect = aspect;
  // Keep the horizontal field of view when the viewer turns their phone.
  camera.fov = T.MathUtils.radToDeg(2 * Math.atan(Math.tan(verticalFov*Math.PI/360) * (16/9) / aspect));
  camera.updateProjectionMatrix();
};
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = T.PCFShadowMap;
renderer.shadowMap.autoUpdate = false;
renderer.toneMapping = T.ACESFilmicToneMapping;
const camera = new T.PerspectiveCamera(verticalFov, 16 / 9, 0.01, 50000);
let inspectable;
export function focusDepth([x, y], fallback) {
  if (!inspectable) return fallback;
  const ray = new T.Raycaster();
  ray.setFromCamera({ x, y }, camera);
  // Ignore the backdrop and distant scenery when a gesture misses the facade.
  ray.far = 2.5 * fallback;
  const hit = ray
    .intersectObject(inspectable, true)
    .find(
      ({ object }) =>
        object.isMesh &&
        object.visible &&
        object.name !== 'SkyDome' &&
        object.parent?.name !== 'SkyDome' &&
        object.material?.name !== 'sky',
    );
  return hit ? -hit.point.applyMatrix4(camera.matrixWorldInverse).z : fallback;
}
const districts = typeof __CITY_SINGLE_FILE__ !== 'undefined' && __CITY_SINGLE_FILE__
  ? null : municipalMap(doc.map.districts, ctx, camera);
if (districts) {
  window.exportDistricts = districts.exportDistricts;
  window.hitDistrict = districts.hit;
}
const room = new RoomEnvironment(),
  pm = new T.PMREMGenerator(renderer);
const environment = pm.fromScene(room, 0.07).texture;
pm.dispose();
room.dispose();
const loader = new GLTFLoader(),
  cache = new Map();
loader.register(embeddedTextures);
async function sourceBytes(name) {
  if (typeof __CITY_SINGLE_FILE__ !== 'undefined' && __CITY_SINGLE_FILE__) return liveStage.asset(name);
  if (liveStage && name !== 'districts.glb') return liveStage.asset(name);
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
  return unpackGLB(data);
}
export async function warmModel(name) {
  const entry = await load(name);
  if (!liveStage || entry.visible) return;
  return entry.warming ??= (async () => {
    // A bitmap in CPU memory is not yet resident on the GPU. Give input
    // and the running film a turn between texture uploads.
    const maps = sceneTextures(entry);
    await new Promise(requestAnimationFrame);
    let start=performance.now();
    for (const t of maps) {
      if (!entry.retained() || entry.visible) return;
      renderer.initTexture(t);
      if (performance.now() - start > 4) {
        await new Promise(requestAnimationFrame);
        start=performance.now();
      }
    }
    if (!entry.retained() || entry.visible) return;
    if (entry.panorama) entry.scene.fog = new T.FogExp2(0xcddadf,.002);
    else if (entry.haze) entry.scene.fog = new T.Fog(0xc1d3db,entry.haze.haze_start,entry.haze.haze_end);
    if (renderer.compileAsync) await renderer.compileAsync(entry.scene, camera);
  })();
}
async function load(name) {
  if (!cache.has(name))
    cache.set(
      name,
      (async () => {
        const bytes = await sourceBytes(name);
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
        const street = name === 'street.glb';
        const configs = shots.filter((shot) => shot.model === name);
        const haze = configs.find((shot) => Number.isFinite(shot.cycles?.haze_end))?.cycles;
        if (haze) object.traverse((node) => {
          for (const material of [].concat(node.material || []))
            if (material.name === 'sky' || node.name === 'SkyDome') material.fog = false;
        });
        const aerial = configs.some((shot) => shot.role === 'overview') && !street ? aerialLight(object) : null;
        const reflections = configs.some((shot) => Number.isFinite(shot.water_y))
          ? waterPass(renderer.extensions.has('EXT_color_buffer_float'))
          : null;
        const architecture = !street && configs.some((shot) => shot.cycles || shot.outdoor);
        if (street || architecture) {
          scene.add(sun.target);
          sun.castShadow = true;
          sun.shadow.mapSize.set(2048, 2048);
          sun.shadow.bias = -0.00016;
          sun.shadow.normalBias = street ? 0.14 / (roam.metresPerUnit || 5) : 0.036;
          sun.shadow.radius = 1.55;
          object.traverse((o) => {
            if (!o.isMesh || o.name === 'SkyDome' || o.parent.name === 'SkyDome' || o.material.name === 'sky')
              return;
            const ground =
              street &&
              /^City[ _]terrain[ _]and[ _]streets$/.test(o.name) &&
              !!o.material.map &&
              o.material.isMeshBasicMaterial;
            if (ground) {
              const cover = o.material.map;
              o.material = new T.MeshStandardMaterial({ name:'City terrain and streets', map: cover, roughness: 1, color: 0xaaa69c });
            }
            o.castShadow =
              !ground &&
              !/^Roads(?:_|$)/.test(o.name) &&
              !o.material.isMeshBasicMaterial &&
              !/water|水面|江水|河水/u.test(o.material.name);
            o.receiveShadow = true;
          });
        }
        const mixer = new T.AnimationMixer(object);
        const actions = animations.map((clip) => mixer.clipAction(clip).play());
        const nightLights = [];
        const nightMaterials = new Map();
        object.traverse((o) => {
          if (aerial && o.material?.isShaderMaterial) return;
          if (street && (o.isPointLight || o.isSpotLight) && o.userData.nightOnly === true)
            nightLights.push([o, o.intensity]);
          if (!o.isMesh) return;
          for (const m of [].concat(o.material)) {
            if (name === 'street.glb') {
              // Custom signs and lanterns retain their daytime surface colour.
              // Only the luminous part of an opt-in material switches off.
              if (m.userData.nightOnly === true && Number.isFinite(m.emissiveIntensity)) {
                nightMaterials.set(m, m.emissiveIntensity);
              }
              if (
                /^(Building walls|Brick gables|Roof tiles|Pitched tiles|Shop windows|Timber windows|Street trim|Street lamps)$/.test(
                  m.name,
                )
              )
                m.flatShading = true;
              for (const map of [m.map, m.normalMap, m.roughnessMap, m.emissiveMap])
                if (map) map.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());

              if (m.name === 'Street lamps') m.userData.lamps = true;
              if (['Building walls', 'Shop windows', 'Timber windows'].includes(m.name) && m.emissiveMap) {
                m.userData.interiors = true;
                continue;
              }
            }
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
                        Number(3.55 / (roam.metresPerUnit || (roam.metric ? 1 : 5))).toFixed(5) +
                        ';' +
                        'float pane=step(.25,fract(uv.x))*step(.22,fract(uv.y))*(1.-smoothstep(.15,.6,fn.y))*(1.-smoothstep(.6,1.8,fwidth(uv.y)));' +
                        'diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.019,.048,.076),.81*pane);' +
                        'totalEmissiveRadiance+=cityNight*vec3(1.,.54,.21)*pane*step(.64,fract(sin(dot(floor(uv),vec2(12.7,36.3)))*47213.4));'),
                );
            };
            if (water && reflections) reflections.install(o, m);
          }
        });
        const entry = {
          scene,
          object,
          root,
          sky,
          sun,
          rim,
          mixer,
          actions,
          haze,
          aerial,
          bloom: street ? addStreetBloom(object,roam.metresPerUnit) : null,
          nightLights,
          nightMaterials,
          animated: animations.length > 0,
          reflections,
          span,
          fitSpan: fit.span,
          center,
          textures: textures.length,
        };
        if (liveStage && !street && !architecture && configs.some(s => s.tabletop))
          entry.setTable = propStage(entry, bounds);
        if (liveStage) await liveStage.prepare?.(entry, name, renderer);
        return entry;
      })(),
    );
  const pending = retainModel(cache, name, liveStage?.capacity ?? 4);
  try {
    const result = await pending;
    result.retained ??= () => cache.get(name) === pending;
    return result;
  } catch (error) {
    if (cache.get(name) === pending) cache.delete(name);
    throw error;
  }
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
let inset;
function makeInset(polys, w, h, ox, oy) {
  let left = Infinity,
    right = -Infinity,
    top = -Infinity,
    bottom = Infinity;
  for (const ring of polys)
    for (const [x, y] of ring) {
      left = Math.min(x, left);
      right = Math.max(x, right);
      top = Math.max(y, top);
      bottom = Math.min(y, bottom);
    }
  const k = Math.cos(((top + bottom) * Math.PI) / 360);
  const scale = Math.min((w - 26) / ((right - left) * k), (h - 37) / (top - bottom));
  const project = ([x, y]) => [
    ox + w / 2 + (x - (left + right) / 2) * k * scale,
    oy + h / 2 - 7 + ((top + bottom) / 2 - y) * scale,
  ];
  const path = new Path2D();
  for (const ring of polys) {
    ring.forEach((point, i) => path[i ? 'lineTo' : 'moveTo'](...project(point)));
    path.closePath();
  }
  return { path, project };
}
let landmarks = [];
window.hitLandmark = (x, y) => landmarks.find((q) => Math.abs(q.x - x) <= q.w / 2 && Math.abs(q.y - y) <= 24)?.i;
function ink(s, v, settings) {
  landmarks = [];
  const overview = s.role === 'overview' && !s.region;
  const stop = stops[s.station];
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';
  const selected = s.region ? districts.draw(settings.district, settings.hide) : null;
  const detail = s.role === 'street-detail';
  if (!s.model && s.station && !detail) {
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
  // Reserve contrast for the actual caption rows. A full lower-third fade
  // obscures the pedestrians, shop entrances and steps in evening shots.
  const fade = ctx.createLinearGradient(0, 0, 0, 720);
  for (const [a, b] of [
    [0, detail || s.cycles ? '#041123af' : '#041123ed'],
    [0.24, '#06192c00'],
    [0.72, '#06192c00'],
    [0.91, settings.bake ? (s.night ? '#04112352' : '#04112394') : '#04112300'],
    [1, settings.bake ? (s.night ? '#04112366' : '#041123a6') : '#04112300'],
  ])
    fade.addColorStop(a, b);
  ctx.fillStyle = fade;
  ctx.fillRect(0, 0, 1280, 720);
  // The viewer controls belong to the interactive view. Keep the matched edges
  // uninterrupted in the film, with only a small centred identification.
  if (settings.bake && s.role === 'match') {
    ctx.save();
    ctx.globalAlpha = 0.88 * Math.sin(Math.PI * v.progress);
    ctx.shadowColor = navy;
    ctx.shadowBlur = 9;
    type(s.label, 640, 84, 33, cream, 'center', 600, true);
    if (s.labelEn) type(s.labelEn.toUpperCase(), 640, 112, 14, gold, 'center', 570);
    ctx.restore();
    return;
  }
  // Let the facade take over from the street labels before a registered cut.
  // A street name placed behind the building must not cover its upper floors.
  const labelOpacity =
    s.joinedSite && settings.view == null
      ? T.MathUtils.smoothstep(v.pose[5] * roam.metresPerUnit, 155, 285)
      : 1;
  if (overview && !settings.hide && v.pose[5] * roam.metresPerUnit > 740) {
    for (const [i, q] of stops.entries()) {
      const [x, y, d] = pin(q.mapPoint, q.y || 0);
      const name = q.shortLabel || q.label;
      const w = name.length * 19 + 34;
      if (d < -1 || d > 1 || x < 40+w/2 || x > 1240-w/2 || y < 146 || y > 564) continue;
      const side = i % 2 ? 1 : -1;
      const cx = x + side * (w/2 + 18);
      const cy = y - 36;
      if (cx < w/2+18 || cx > 1262-w/2 ||
          landmarks.some((p) => Math.abs(p.x-cx) < (p.w+w)/2+10 && Math.abs(p.y-cy)<44)) continue;
      landmarks.push({x:cx,y:cy,w,i});
      pathLine([[x,y],[x+side*18,cy]], '#ffe6ab', 1.3);
      dot(x,y,7,'#ffc86766'); dot(x,y,3.5,'#ffe8a3');
      panel(cx-w/2,cy-17,w,34,8,'#07172bdb');
      type(name,cx,cy+7,18,cream,'center',w-20);
    }
  }
  if (!s.model && !settings.hide && !detail && labelOpacity > 0) {
    ctx.save();
    ctx.globalAlpha *= labelOpacity;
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
    ctx.restore();
  }
  // Keep the location and route in both modes. A film can omit the view
  // switch to leave the centre free for a roof, a hanging sign, or a skyline.
  const title = selected || s.label || stop?.label || roam.city;
  const line = s.region
    ? roam.city + '   /   市域区划'
    : overview ? s.labelEn || (roam.english || roam.city) + '   /   城区俯瞰'
    : s.model || detail
      ? s.labelEn || roam.city + '   /   ' + roam.labels[detail ? 1 : 2]
      : s.station
        ? (stops[s.station - 1].shortLabel || stops[s.station - 1].label) +
          '    →    ' +
          (stop.shortLabel || title)
        : roam.city + '   /   ' + roam.labels[v.mode];
  ctx.save();
  ctx.shadowColor = '#04111f';
  ctx.shadowBlur = 10;
  type(title, 46, 68, 35, cream, 'left', 345, true);
  type(line, 48, 101, 16, gold, 'left', 342);
  ctx.restore();
  if (!settings.bake || roam.filmViewSwitch !== false) {
    panel(411, 28, 458, 56, 30, '#0a1b2cef');
    roam.labels.forEach((text, i) => {
      const x = 490 + i * 150;
      if (i === v.mode) panel(x - 72, 33, 144, 46, 24, gold);
      type((overview || !settings.bake) && i === 0 ? '城市全景' : text, x, 63, 20, i === v.mode ? navy : cream, 'center', 130);
    });
  }
  if (!s.model && !detail && !settings.hide) {
    const w = 175,
      h = 100,
      ox = 1030,
      oy = 48;
    panel(ox, oy, w, h, 12, '#071a30c9');
    const polys =
      !inset &&
      doc.map.districts.features.flatMap(({ geometry: g }) =>
        g.type === 'Polygon' ? [g.coordinates[0]] : g.coordinates.map((p) => p[0]),
      );
    if (!inset) inset = makeInset(polys, w, h, ox, oy);
    const { path, project } = inset;
    ctx.strokeStyle = '#c5def4a8';
    ctx.lineWidth = 0.75;
    ctx.fillStyle = '#60849e';
    ctx.fill(path);
    ctx.stroke(path);
    const [x, z] = v.point;
    const loc = stops[s.station],
      lat = loc.lat + ((loc.mapPoint[1] - z) * roam.metresPerUnit) / 111320;
    const lon =
      loc.lon + ((x - loc.mapPoint[0]) * roam.metresPerUnit) / (111320 * Math.cos((lat * Math.PI) / 180));
    const [a, b] = project([lon, lat]);
    dot(a, b, 8, '#ffc45866');
    dot(a, b, 4, gold);
    dot(a, b, 2, cream);
    type(roam.city, ox + w / 2, oy + h - 8, 14, cream, 'center', 135);
  }
}
let serial = 0;
let streetLayer;
async function draw(k, frame, settings = {}) {
  const id = ++serial;
  if (liveStage?.municipal && (settings.view === 0 || (settings.film && shots[k].region))) {
    inspectable = null;
    const s = shots[k];
    const u = (frame - s.first) / Math.max(1,s.last - s.first - 1);
    const options = settings.film
      ? { district:s.district, yaw:.115*u, pitch:.065*u, zoom:s.district==null?1-.09*u:1.22-.11*u, night:s.night, hide:settings.backgroundOnly }
      : settings;
    return liveStage.municipal(renderer, ctx, options, () => id === serial && settings.isCurrent?.() !== false);
  }
  const previous = shots[k - 1],
    incoming = shots[k];
  const aerial = !liveStage && settings.bake && aerialWeight(doc.fps, previous, incoming, frame);
  if (aerial > 0) {
    const pose = cameraAt(doc, incoming, frame).pose;
    await renderView(k - 1, frame, { pose, backgroundOnly: true }, id);
    if (id !== serial) return;
    if (!streetLayer) {
      streetLayer = document.createElement('canvas');
      streetLayer.width = canvas.width;
      streetLayer.height = canvas.height;
    }
    streetLayer.getContext('2d').drawImage(canvas, 0, 0);
    settings = { ...settings, aerial };
  }
  if (
    settings.bake &&
    !settings.backgroundOnly &&
    settings.cyclesJpeg &&
    incoming.cycles &&
    previous?.joinedSite
  ) {
    const weight = streetWeight(doc.fps, incoming, frame);
    if (weight > 0) {
      const pose = registeredPose(previous.poses[1], incoming.poses[0], cameraAt(doc, incoming, frame).pose);
      await renderView(k - 1, frame, { pose, backgroundOnly: true }, id);
      if (id !== serial) return;
      if (!streetLayer) {
        streetLayer = document.createElement('canvas');
        streetLayer.width = canvas.width;
        streetLayer.height = canvas.height;
      }
      streetLayer.getContext('2d').drawImage(canvas, 0, 0);
      settings = { ...settings, streetWeight: weight };
    }
  }
  return renderView(k, frame, settings, id);
}

async function renderView(k, frame, settings, id) {
  const original = shots[k];
  const s = settings.feature && original.featuredView
    ? { ...original, poses: original.featuredView.poses, moves: [], label: original.featuredView.label, labelEn: original.label }
    : settings.overview && original.role !== 'overview'
    ? { ...original, role:'overview', region:false, model:'street.glb', label: roam.city, poses:[], moves:[] }
    : settings.view === 0 && !original.region
      ? { ...original, role: null, region: true, model: 'districts.glb', label: roam.city, poses: [], moves: [] }
      : original;
  const next = shots[k+1];
  // Use the registered street geometry when closing in from an aerial view.
  const close = settings.overview && settings.pose && next &&
    settings.pose[5]*(settings.zoom || 1)*roam.metresPerUnit < 1320 &&
    aerialWeight(doc.fps, original, next, next.first)>0;
  const anchor = doc.live?.onsite?.[k];
  const onsite = Number.isInteger(anchor) && !s.region && !settings.overview;
  const a = await load(close || onsite ? 'street.glb' : s.model || 'street.glb');
  if (id !== serial || (liveStage && (!a.retained() || settings.isCurrent?.() === false))) return;
  const { scene, sky, sun, mixer, center, span, root } = a;
  if (liveStage) a.visible = true;
  const night = settings.night ?? s.night,
    detail = !!s.model;
  const v = cameraAt(doc, s, frame, settings.view);
  if (onsite) v.pose = registeredPose(shots[anchor].poses[1], shots[anchor + 1].poses[0], v.pose);
  if (doc.live?.arrivals && !s.model && settings.view === 1){
    const stop=stops[s.station], points=doc.live.arrivals;
    const u=(frame-stop.first)/Math.max(1,stop.frames-1);
    v.pose=s.station===0?[...points[0]]:landingPose(v.pose,points[s.station-1],points[s.station],u);
    v.landed=u>=.995||u<=.005;
  }
  const destination=doc.live?.landings?.[s.station];
  if (settings.film && !s.model && !s.poses?.length && destination) {
    const u=(frame-s.first)/Math.max(1,s.last-s.first-1);
    // Reach the visible subject early enough to read it. A slight push-in
    // carries the camera through the cut once the route line has faded.
    if (u>.405) {
      const finish = destination.slice();
      finish[5] *= 1 + .19*(1-u);
      v.pose=landingPose(v.pose,v.pose,finish,.63+.37*(u-.405)/.525);
    }
    v.landed=u>.77;
  }
  if (s.region) {
    v.mode = 0;
    v.pose = districts.pose(settings.district, v.progress);
  }
  if (settings.pose) v.pose = settings.pose.slice();
  const pose = v.pose;
  pose[3] += settings.yaw || 0;
  pose[4] = clampPitch(pose[4] + (settings.pitch || 0));
  pose[5] *= settings.zoom || 1;
  if (settings.pan && detail && !s.region) for (let j = 0; j < 3; j++) pose[j] += settings.pan[j];
  const overview = s.role === 'overview';
  if (overview) {
    pose[4] = T.MathUtils.clamp(pose[4], liveStage ? .085 : .385, 1.48);
    const limit = (settings.pose || s.poses?.[0] || pose)[5] * .44;
    if (settings.pan) {
      const amount = Math.hypot(...settings.pan);
      const f = amount > limit ? limit / amount : 1;
      for (let j = 0; j < 3; j++) pose[j] -= settings.pan[j] * (1 - f);
      pose[1] -= settings.pan[1] * f;
    }
  }
  const fit = detail && !s.region && !overview && !s.poses.length && !settings.pose;
  const scale = fit ? 2 / a.fitSpan : 1;
  root.scale.setScalar(scale);
  root.position.copy(center).multiplyScalar(fit ? -scale : 0);
  const eye = eyeOf(pose);
  camera.position.set(...eye);
  // A sub-centimetre near plane loses several centimetres of depth precision
  // on a distant facade. Keep macro subjects free to approach the lens.
  camera.near = nearPlane(pose[5], s, roam.metresPerUnit);
  camera.far = pose[5] + span * scale * 3 + 10;
  camera.lookAt(...pose.slice(0, 3));
  camera.updateProjectionMatrix();
  const horizon = night ? '#203956' : '#c1d3db';
  scene.fog = detail ? null : new T.FogExp2(horizon, 0.14 / Math.max(pose[5], 10));
  if (sun.castShadow && !a.setTable) {
    // Keep a stable local shadow projection while the camera moves. Distant
    // flights use a wider frustum. Rebuild only when the subject leaves it.
    const radius = Math.max(8, 2 ** Math.ceil(Math.log2(pose[5] * 1.38)));
    const sc = sun.shadow.camera;
    const snap = (value) => Math.round((2 * value) / radius) * radius * 0.5;
    const anchor = new T.Vector3(...pose.slice(0, 3).map(snap));
    if (sc.right !== radius || !sun.target.position.equals(anchor)) {
      sun.target.position.copy(anchor);
      sun.position
        .set(-1.1, 1.45, 0.71)
        .normalize()
        .multiplyScalar(radius * 3)
        .add(sun.target.position);
      Object.assign(sc, {
        left: -radius,
        right: radius,
        top: radius,
        bottom: -radius,
        near: 0.01,
        far: radius * 6,
      });
      sc.updateProjectionMatrix();
      renderer.shadowMap.needsUpdate = true;
    }
  }
  sky.intensity = night ? 0.58 : 1.5;
  sky.color.set(night ? 0x9cc6ff : 0xfff1df);
  sun.intensity = night ? 0.82 : 3.05;
  sun.color.set(night ? 0x8da5ff : 0xffdeb8);
  scene.environmentIntensity = night ? 0.12 : 0.36;
  renderer.toneMappingExposure = night ? 1.16 : 1.02;
  if (!detail || close) {
    const high = T.MathUtils.smoothstep(pose[5]*roam.metresPerUnit, 75, 800);
    sky.intensity = night ? 0.56+.31*high : 1.12;
    sun.intensity = night ? 0.89+.71*high : 3.33;
    if (night) sun.color.lerp(new T.Color(0xffc99f),high*.48);
    a.rim.intensity = night ? .31+.36*high : .56;
    scene.environmentIntensity = night ? .072+.053*high : .25;
    renderer.toneMappingExposure = night ? 1.01+.14*high : .96;
    scene.fog = new T.FogExp2(night ? '#4d6594' : '#adcbdf', (.14+high*.26)/Math.max(pose[5],10));
  }
  if (overview) {
    if (!close) scene.fog = new T.FogExp2(horizon, .28 / pose[5]);
    const dusk = (settings.twilight ?? +!!night)*(.50+.35*v.progress);
    a.aerial?.(frame / doc.fps, dusk, pose[5]);
  } else if (settings.feature) {
    scene.fog = new T.FogExp2(night ? '#162637' : '#e9d9c0', .0062);
    renderer.toneMappingExposure *= .91;
  } else if (s.model === 'street.glb') scene.fog = null;
  if (detail && a.haze && !overview && !fit) {
    const range = Number.isFinite(s.cycles?.haze_end) ? s.cycles : a.haze;
    scene.fog = new T.Fog(horizon, range.haze_start, range.haze_end);
  }
  seekAnimation(T, mixer, a.actions, s, frame, doc.fps);
  a.bloom?.setNight(night);
  for (const [light, full] of a.nightLights) light.intensity = night ? full : 0;
  for (const [material, full] of a.nightMaterials) material.emissiveIntensity = night ? full : 0;
  if (sun.castShadow && a.animated) renderer.shadowMap.needsUpdate = true;
  a.object.traverse((o) => {
    if (o.isMesh)
      for (const m of [].concat(o.material)) {
        const u = m.userData.roam;
        if (m.userData.lamps) m.emissive.setRGB(...(night ? [5, 1.98, 0.29] : [0.18, 0.085, 0.018]));
        if (m.userData.interiors) m.emissiveIntensity = night ? 1.72 : 0.008;
        if (u) {
          u.clock.value = frame / doc.fps;
          u.night.value = +night;
        }
      }
  });
  liveStage?.light?.(a, renderer, camera, s, v, night, frame, settings);
  a.setTable?.(!!(settings.film && s.tabletop && !fit && eye[1] > camera.near),
               renderer, night, pose[5]);
  a.reflections?.render(renderer, scene, camera, s.water_y);
  renderer.render(scene, camera);
  if (liveStage) {
    inspectable = detail && !s.region && !overview ? root : null;
    ctx.resetTransform();
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.setTransform(1.5, 0, 0, 1.5, 0, canvas.height / 2 - 540);
    if (!settings.backgroundOnly) {
      if (s.region) districts.draw(settings.district, settings.hide);
      else liveStage.annotate?.(ctx, camera, s, v, settings);
    }
    canvas.dataset.frame = frame;
    canvas.dataset.pose = pose.join(',');
    canvas.dataset.station = s.station ?? '';
    canvas.dataset.overview = overview ? '1' : '0';
    return {pose, eye, progress: v.progress, mode: v.mode, textures: a.textures};
  }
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
  // Project the horizon with the same vertical FOV as the camera. Matching
  // the far fog colour prevents a hard seam during low, upward-looking shots.
  const line = 360 * (1 - Math.tan(pose[4]) / Math.tan(T.MathUtils.degToRad(camera.fov / 2)));
  const bg = detail
    ? ctx.createRadialGradient(625, 335, 12, 640, 340, 760)
    : ctx.createLinearGradient(0, line - 440, 0, line);
  bg.addColorStop(0, detail ? '#365668' : night ? '#071023' : '#548bb6');
  bg.addColorStop(1, detail ? navy : horizon);
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, 1280, 720);
  if (settings.bake && s.cycles && settings.cyclesJpeg) {
    const pass = new Image();
    pass.src = 'data:image/jpeg;base64,' + settings.cyclesJpeg;
    await pass.decode();
    if (pass.width !== s.cycles.width || pass.height * 16 !== pass.width * 9)
      throw Error('Cycles 画面尺寸与镜头不一致 ' + s.label);
    ctx.drawImage(pass, 0, 0, 1280, 720);
    if (settings.streetWeight) {
      ctx.save();
      ctx.globalAlpha = settings.streetWeight;
      ctx.drawImage(streetLayer, 0, 0, 1280, 720);
      ctx.restore();
    }
  } else {
    ctx.drawImage(renderer.domElement, 0, 0, 1280, 720);
    if (settings.aerial) {
      ctx.save();
      ctx.globalAlpha = settings.aerial;
      ctx.drawImage(streetLayer, 0, 0, 1280, 720);
      ctx.restore();
    }
  }
  if (settings.backgroundOnly) return;
  if (!settings.bake) inspectable = detail && !s.region ? root : null;
  let contour;
  if (settings.bake && s.role === 'match') {
    const guide = frame === s.first ? s.arcIn : frame === s.last - 1 ? s.arcOut : null;
    if (guide) {
      contour = arcCoverage(ctx.getImageData(0, 0, canvas.width, canvas.height), guide);
      if (contour < 0.7) throw Error(s.label + ' 第 ' + frame + ' 帧未对准交接弧，请核对模型轮廓与机位');
    }
  }
  if ((typeof __CITY_SINGLE_FILE__ === 'undefined' || !__CITY_SINGLE_FILE__) &&
      s.roamPoster && frame === s.first && doc.credits?.cards?.some((c) => c.file === s.roamPoster))
    window.cityCover = canvas.toDataURL('image/jpeg', 0.94).split(',')[1];
  ink(s, v, settings);
  canvas.dataset.district = s.region ? (settings.district ?? '') : '';
  canvas.dataset.frame = frame;
  canvas.dataset.station = s.station ?? (overview ? '0' : '');
  canvas.dataset.overview = overview ? '1' : '0';
  canvas.dataset.landmarks = JSON.stringify(landmarks);
  canvas.dataset.view = v.mode;
  canvas.dataset.progress = v.progress;
  canvas.dataset.pose = pose.join(',');
  return {
    pose,
    eye,
    progress: v.progress,
    mode: v.mode,
    visible,
    textures: a.textures,
    contour,
    streetWeight: settings.streetWeight,
  };
}
window.cityDraw = draw;
