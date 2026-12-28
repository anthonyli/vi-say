// SPDX-License-Identifier: Apache-2.0
import * as T from 'three';

// street-mesh.mjs batches each lantern as two pentagonal rings. Average
// the ten unique vertices, not the triangle corners shared by the faces.
function lampCentres(geometry) {
  const pos = geometry.getAttribute('position');
  if (!pos?.count || pos.count % 10 || geometry.index?.count !== pos.count * 3) return null;
  const centres = new T.BufferAttribute(new Float32Array((pos.count / 10) * 3), 3);
  for (let i = 0; i < pos.count; i += 10) {
    let x = 0, y = 0, z = 0;
    for (let j = i; j < i + 10; j++) {
      x += pos.getX(j);
      y += pos.getY(j);
      z += pos.getZ(j);
    }
    centres.setXYZ(i / 10, x / 10, y / 10, z / 10);
  }
  return centres;
}

// A single translucent draw per lamp batch. Keep the source mesh and its
// lighting intact. Attaching locally preserves the imported glTF transforms.
export function addStreetBloom(object, metresPerUnit) {
  const lamps = [], sprites = [];
  object.traverse((node) => {
    if (node.isMesh && node.material?.name === 'Street lamps') lamps.push(node);
  });
  const height = { value: 1080 }, viewport = new T.Vector4();
  const units = Number.isFinite(metresPerUnit) && metresPerUnit > 0 ? metresPerUnit : 1;
  let material;
  for (const mesh of lamps) {
    const centres = lampCentres(mesh.geometry);
    if (!centres) continue;
    material ??= new T.ShaderMaterial({
      name: 'Street lamp bloom',
      transparent: true,
      depthTest: true,
      depthWrite: false,
      blending: T.AdditiveBlending,
      toneMapped: false,
      uniforms: { viewportHeight: height, metresPerUnit: { value: units } },
      vertexShader: `
        uniform float viewportHeight, metresPerUnit;
        varying float strength;
        void main() {
          vec4 eye = modelViewMatrix * vec4(position, 1.);
          float unit = length(modelViewMatrix[0].xyz) / metresPerUnit;
          float distanceM = length(eye.xyz) / max(unit, 1e-6);
          float px = .5 * viewportHeight * projectionMatrix[1][1] * unit / max(.0001, -eye.z);
          // Retain a small optical footprint when the lantern is subpixel.
          float screen = viewportHeight / 1080.;
          gl_PointSize = min(136. * screen, length(vec2(8. * screen, 2.6 * px)));
          strength = (1. - smoothstep(7000., 15000., distanceM)) / (1. + distanceM / 6900.);
          // Advance only past the lantern's own cap along the sightline.
          // Nearer roofs, facades and foliage still occlude the halo.
          eye.xyz *= 1. - min(.45, .51 / max(.001, distanceM));
          gl_Position = projectionMatrix * eye;
        }`,
      fragmentShader: `
        varying float strength;
        void main() {
          vec2 p = gl_PointCoord * 2. - 1.;
          float d = dot(p,p);
          float core = exp2(-24. * d);
          float glow = .23 * exp2(-4.6 * d) * (1. - smoothstep(.62, 1., d));
          vec3 amber = mix(vec3(1., .49, .13), vec3(1., .78, .43), core);
          gl_FragColor = vec4(amber, strength * (glow + .63 * core));
        }`,
    });
    const points = new T.Points(new T.BufferGeometry().setAttribute('position', centres), material);
    points.name = material.name;
    points.visible = false;
    points.raycast = () => {};
    points.onBeforeRender = (renderer) => {
      height.value = renderer.getCurrentViewport(viewport).w;
    };
    mesh.add(points);
    sprites.push(points);
  }
  return {
    setNight(on) {
      for (const points of sprites) points.visible = !!on;
    },
  };
}
