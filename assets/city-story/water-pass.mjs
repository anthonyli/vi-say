// SPDX-License-Identifier: Apache-2.0
// Reflection in a horizontal plane for a canal, a quay or a lake. All poses
// are in the authored scene's units, before the film's text is drawn.
import * as T from 'three';

export function reflectedCamera(camera, level) {
  const mirror = camera.clone();
  const aim = camera.getWorldDirection(new T.Vector3());
  aim.y *= -1;
  mirror.position.y = 2 * level - camera.position.y;
  mirror.up.y *= -1;
  mirror.lookAt(aim.add(mirror.position));
  mirror.updateMatrixWorld();
  return mirror;
}

export function waterPass(hdr) {
  const target = new T.WebGLRenderTarget(960, 540, { type: hdr ? T.HalfFloatType : T.UnsignedByteType });
  const uniforms = {
    cityReflection: { value: target.texture },
    cityProjection: { value: new T.Matrix4() },
    cityLevel: { value: 0 },
    cityReflect: { value: 0 },
  };
  const panes = new Set();
  function install(mesh, material) {
    panes.add(mesh);
    const base = material.onBeforeCompile;
    material.customProgramCacheKey = () => 'reflecting-water';
    material.onBeforeCompile = function (shader, renderer) {
      base.call(this, shader, renderer);
      Object.assign(shader.uniforms, uniforms);
      shader.fragmentShader =
        `
        uniform sampler2D cityReflection;
        uniform mat4 cityProjection;
        uniform float cityLevel, cityReflect;
      ` +
        shader.fragmentShader.replace(
          '#include <opaque_fragment>',
          `
        vec4 mirrorPoint = cityProjection * vec4(worldPt.x, cityLevel, worldPt.z, 1.);
        vec2 mirrorUV = mirrorPoint.xy / max(mirrorPoint.w, .001) * .5 + .5;
        vec2 ripple = vec2(
          sin(10.3*worldPt.z + 3.8*worldPt.x - 2.3*cityTime),
          sin(17.6*worldPt.z - 1.4*worldPt.x + 2.8*cityTime)
        );
        mirrorUV += ripple * vec2(.0024,.005)
          + .003*sin(worldPt.zx*vec2(2.67,4.15) + cityTime);
        vec4 reflection = texture2D(cityReflection, mirrorUV);
        float grazing = 1. - abs(normalize(cameraPosition - worldPt).y);
        float edge = min(min(mirrorUV.x, mirrorUV.y), min(1.-mirrorUV.x,1.-mirrorUV.y));
        float mask = smoothstep(.0, .035, edge) * reflection.a * cityReflect;
        outgoingLight = mix(outgoingLight, reflection.rgb, (.13 + .56*grazing*grazing) * mask);
        #include <opaque_fragment>
      `,
        );
    };
  }
  function render(renderer, scene, camera, level) {
    uniforms.cityReflect.value = 0;
    if (!Number.isFinite(level) || camera.position.y <= level || !panes.size) return;
    const mirror = reflectedCamera(camera, level);
    uniforms.cityProjection.value.multiplyMatrices(mirror.projectionMatrix, mirror.matrixWorldInverse);
    uniforms.cityLevel.value = level;
    const previous = renderer.getRenderTarget();
    const planes = renderer.clippingPlanes;
    const visible = [...panes].filter((mesh) => mesh.visible);
    try {
      for (const mesh of visible) mesh.visible = false;
      renderer.clippingPlanes = [new T.Plane(new T.Vector3(0, 1, 0), -level)];
      renderer.setRenderTarget(target);
      renderer.render(scene, mirror);
      uniforms.cityReflect.value = 1;
    } finally {
      renderer.setRenderTarget(previous);
      renderer.clippingPlanes = planes;
      for (const mesh of visible) mesh.visible = true;
    }
  }
  return { install, render, dispose: () => target.dispose() };
}
