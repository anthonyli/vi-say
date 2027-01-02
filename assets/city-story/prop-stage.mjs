// SPDX-License-Identifier: Apache-2.0
// A fixed, metre-scaled surface for objects whose foot rests on the XZ plane.
// Keep CPU samples across cuts. Each scene owns its own disposable GPU maps.
import * as T from 'three';

let walnut, linen;
const tau = 2 * Math.PI;

function pixels(width, height, sample) {
  const data = new Uint8ClampedArray(width * height * 4);
  let seed = 2147;
  for (let y = 0, i = 0; y < height; y++) {
    for (let x = 0; x < width; x++, i += 4) {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      const [r, g, b] = sample((x + .5)/width, (y + .5)/height, seed/4294967296 - .5);
      data[i] = r;
      data[i+1] = g;
      data[i+2] = b;
      data[i+3] = 255;
    }
  }
  return {data: new Uint8Array(data.buffer), width, height};
}

function cloth(u, v, grain) {
  const selvedge = Math.min(u, 1-u);
  const thread = Math.sin(tau*48*u) * Math.cos(tau*44*v);
  const dye = selvedge < .016 || (.04 < selvedge && selvedge < .054)
    ? [175, 149, 111] : [63, 86, 89];
  const light = .97 + .13*thread + .22*grain + .035*Math.cos(tau*7*u);
  return dye.map(c => c*light);
}

function timber(u, v, grain) {
  // Integer-frequency warps give the ring and fibre layers a continuous seam.
  const warp = .022*Math.sin(tau*(u+2*v)) + .007*Math.sin(tau*(2*u-5*v));
  const band = v + warp + .003*Math.sin(tau*(5*u+7*v));
  const line = Math.pow(.5+.5*Math.sin(tau*31*band), 4);
  const fibre = Math.sin(tau*113*band + .7*Math.cos(tau*7*u));
  const light = 1 + .079*Math.sin(tau*8*band) - .16*line + .044*fibre + .095*grain;
  return [139*light, 83*light, 49*light];
}

function map({data, width, height}, repeatX, repeatY) {
  const texture = new T.DataTexture(data, width, height);
  if (repeatX) {
    texture.colorSpace = T.SRGBColorSpace;
    texture.wrapS = texture.wrapT = T.RepeatWrapping;
    texture.repeat.set(repeatX, repeatY);
  }
  texture.magFilter = T.LinearFilter;
  texture.minFilter = T.LinearMipmapLinearFilter;
  texture.generateMipmaps = true;
  texture.anisotropy = 4;
  texture.needsUpdate = true;
  return texture;
}

export function propStage(entry, bounds) {
  const {object, scene, sun, rim, sky} = entry;
  const size = bounds.getSize(new T.Vector3());
  const unit = Math.max(size.x, size.y, size.z);
  if (Math.min(size.x, size.z) <= 0 || Math.abs(bounds.min.y) > .002*unit) return null;
  const middle = bounds.getCenter(new T.Vector3());
  const group = new T.Group();
  group.position.set(middle.x, 0, middle.z);
  group.visible = false;
  const casters = [];
  object.traverse(o => {
    if (o.isMesh && !o.material?.transparent) casters.push([o, o.castShadow]);
  });
  const previous = sun.castShadow;
  if (!previous) {
    scene.add(sun.target);
    sun.shadow.mapSize.set(1024, 1024);
  }

  function plane(name, width, depth, material) {
    const mesh = new T.Mesh(new T.PlaneGeometry(width, depth), material);
    mesh.name = name;
    mesh.rotation.x = -Math.PI / 2;
    mesh.receiveShadow = true;
    mesh.raycast = () => {};
    group.add(mesh);
    return mesh;
  }
  walnut ??= pixels(1024, 512, timber);
  linen ??= pixels(128, 128, cloth);
  // Approximate ambient occlusion at the base. The directional shadow below
  // uses the actual model, so an open handle or a concave lip casts correctly.
  const occlusion = map(pixels(128, 128, (u,v) => {
    const d = Math.hypot((u-.5)*4, (v-.5)*4);
    const value = 255*(1-.88*Math.exp(-3.2*d*d));
    return [value, value, value];
  }));
  occlusion.channel = 1;
  const wood = map(walnut, 8, 16);
  wood.center.set(.5, .5);
  wood.rotation = .14;
  const bench = plane('Walnut', 16*unit, 16*unit, new T.MeshStandardMaterial({
    map: wood, roughness: .67, aoMap: occlusion,
  }));
  const uv = bench.geometry.attributes.position;
  const coords = new T.BufferAttribute(new Float32Array(uv.count*2), 2);
  for (let i = 0; i < uv.count; i++) {
    coords.setXY(i, .5 + uv.getX(i)/(2*size.x), .5 + uv.getY(i)/(2*size.z));
  }
  bench.geometry.setAttribute('uv1', coords);
  const runner = plane('Linen', .75*unit, 14*unit, new T.MeshStandardMaterial({
    map: map(linen, 1, 21), roughness: .96,
  }));
  runner.rotation.order = 'YXZ';
  runner.rotation.y = -.16;
  runner.position.set(-1.14*unit, .002*unit, 0);
  object.add(group);

  const direction = new T.Vector3(-1.15, 1.55, .46).normalize();
  return function setTable(enabled, renderer, night, distance) {
    if (enabled !== group.visible) {
      group.visible = enabled;
      for (const [o, cast] of casters) o.castShadow = enabled || cast;
      sun.castShadow = enabled || previous;
      if (enabled) {
        // Lock the projection to the prop, not the moving camera. Resolve
        // small contact shadows without the metre-scale bias of a street.
        sun.target.position.copy(middle);
        sun.position.copy(direction).multiplyScalar(4*unit).add(middle);
        const radius = 1.6*unit;
        const sc = sun.shadow.camera;
        Object.assign(sc, {
          left: -radius, right: radius, top: radius, bottom: -radius,
          near: unit, far: 7*unit,
        });
        sc.updateProjectionMatrix();
        sun.shadow.bias = -.000075;
        sun.shadow.normalBias = unit*.00035;
        sun.shadow.radius = 3.6;
        renderer.shadowMap.needsUpdate = true;
      } else {
        sun.position.set(-1.1, 1.45, .71);
        sun.target.position.set(0, 0, 0);
        rim.intensity = .9;
      }
    }
    if (enabled) {
      sky.intensity = night ? .46 : 1.06;
      rim.intensity = night ? .54 : .82;
      sun.intensity = night ? 1.58 : 2.69;
      sun.color.set(night ? 0xffaf73 : 0xffe1bb);
      scene.environmentIntensity = night ? .17 : .30;
      scene.fog = new T.Fog(night ? 0x171d27 : 0x392822, distance+unit, distance+4*unit);
    }
  };
}
