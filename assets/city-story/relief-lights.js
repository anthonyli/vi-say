// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import * as T from 'three';

// Grade only the geographic model. Captions, labels and real photographs retain their colours.
export function cityLights(renderer, width, height) {
  const surface = new T.WebGLRenderTarget(width, height, { samples: 2 });
  const screen = new T.Scene();
  const camera = new T.Camera();
  const material = new T.ShaderMaterial({
    uniforms: { surface: { value: surface.texture } },
    vertexShader: `
      varying vec2 coord;
      void main() {
        coord = uv;
        gl_Position = vec4(position.xy, 0., 1.);
      }`,
    fragmentShader: `
      varying vec2 coord;
      uniform sampler2D surface;
      void main() {
        vec3 c = clamp(sqrt(texture2D(surface, coord).rgb), 0., 1.);
        float lum = dot(c, vec3(.25,.60,.15));
        float roof = smoothstep(.12,.45,lum) * (1. - smoothstep(.60,.84,lum));
        vec3 ink = mix(vec3(.027,.071,.169), vec3(.23,.38,.65), roof);
        ink += roof * smoothstep(.05,.24,c.r-c.g) * vec3(.13,.11,.16);
        ink = mix(ink, vec3(.38,.58,.99), smoothstep(.70,.91,lum)*.85);
        float water = smoothstep(.02,.14,c.g-c.r)*smoothstep(.015,.085,c.g-c.b);
        ink = mix(ink, vec3(.05,.15,.34), water);
        float neutral = min(min(c.r,c.g),c.b);
        ink = mix(ink, vec3(.89,.94,1.), smoothstep(.74,.95,neutral));
        float accent = smoothstep(.22,.59,c.r-c.b)*smoothstep(.07,.36,c.r-c.g);
        ink = mix(ink, vec3(.76,.87,1.), accent);
        gl_FragColor = vec4(ink + min(fwidth(lum),.5)*vec3(.18,.25,.35), 1.);
      }`,
  });
  screen.add(new T.Mesh(new T.PlaneGeometry(2, 2), material));
  return (scene, view) => {
    renderer.setRenderTarget(surface);
    renderer.render(scene, view);
    renderer.setRenderTarget(null);
    renderer.render(screen, camera);
  };
}
