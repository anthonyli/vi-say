// SPDX-License-Identifier: Apache-2.0
import * as T from 'three';
import {lightPoints,contactShadows} from './live-city-light.mjs';
import {hinterland,picture} from './live-terrain.mjs';
import {reflectedCamera} from './water-pass.mjs';
import {cityTraffic,wakePatches} from './live-flow.mjs';

const sunshine = new T.Vector3(-1.1,.86,.51).normalize();
const noiseFunctions = `
float hash(vec2 p){
  vec3 p3=fract(vec3(p.xyx)*vec3(.1031,.11369,.13787));
  p3+=dot(p3,p3.yzx+19.19);
  return fract((p3.x+p3.y)*p3.z);
}
float cloud(vec2 p) {
  vec2 i=floor(p), f=fract(p); f=f*f*(3.-2.*f);
  return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1)),f.x),f.y);
}
`;

function atmosphere(uniforms) {
  const mat = new T.ShaderMaterial({
    uniforms,side:T.BackSide,depthWrite:false,
    defines:uniforms.skyDay?{SKY_LIGHT:1}:{},
    vertexShader:`
      varying vec3 ray;
      void main(){
        ray=position;
        vec4 p=projectionMatrix*vec4(mat3(viewMatrix)*position,1.);
        gl_Position=p.xyww;
      }`,
    fragmentShader:noiseFunctions+`
      varying vec3 ray;
      uniform vec3 lightAxis,fogTint;
      uniform float dusk;
      #ifdef SKY_LIGHT
        uniform sampler2D skyDay,skyNight;
      #endif
      void main(){
        vec3 eye=normalize(ray);
        float above=max(0.,eye.y);
        float solar=max(0.,dot(eye,lightAxis));
        vec3 sky=mix(fogTint,mix(vec3(.225,.49,.681),vec3(.024,.05,.126),dusk),1.-exp(-6.2*above));
        sky+=vec3(.33,.121,.054)*exp(-150.*above*above)*dusk*(.64+.36*eye.x)*smoothstep(0.,.013,above);
        vec2 coord=6.*eye.xz/(above+.105);
        float vapour=cloud(coord)*.51+cloud(2.3*coord)*.26+cloud(4.8*coord)*.15+cloud(10.2*coord)*.08;
        float layer=smoothstep(.46,.75,vapour)*smoothstep(.015,.22,above);
        sky=mix(sky,mix(vec3(1.,.98,.92),vec3(.126,.16,.25),dusk),layer*.34);
        sky+=mix(vec3(1.,.73,.39),vec3(.38,.22,.12),dusk)*
           (.32*pow(solar,18.)+.27*pow(solar,125.)+.7*pow(solar,1600.))*smoothstep(.0,.15,above);
        #ifdef SKY_LIGHT
          float yaw=atan(eye.z,eye.x)/6.283185307;
          float elev=.5+asin(clamp(eye.y,-1.,1.))/3.141592654;
          // Sample the shortest angular difference across the panorama
          // seam. A full-turn derivative selects a dark 1x1 mip stripe.
          vec2 stepYaw=vec2(dFdx(yaw),dFdy(yaw));
          stepYaw-=floor(stepYaw+.5);
          vec2 dx=vec2(stepYaw.x,dFdx(elev)), dy=vec2(stepYaw.y,dFdy(elev));
          vec3 am=textureGrad(skyDay,vec2(yaw+.149,elev),dx,dy).rgb;
          vec3 pm=textureGrad(skyNight,vec2(yaw+.574,elev),dx,dy).rgb;
          vec3 blueHour=pm*vec3(.25,.321,.498);
          blueHour+=vec3(.65,.242,.075)*pow(pm.r,5.4)*exp(-10.*above);
          vec3 vapourColor=mix(am*vec3(.92,.996,1.063),blueHour,dusk);
          sky=mix(sky,vapourColor,.78*smoothstep(.002,.155,above));
        #endif
        gl_FragColor=vec4(sky,1.);
      }`
  });
  const sky = new T.Mesh(new T.SphereGeometry(5,40,20),mat);
  sky.frustumCulled=false;
  sky.renderOrder=99;
  return sky;
}

function waterways(group, uniforms, hdr) {
  const water=[];
  const target=new T.WebGLRenderTarget(800,450,{type:hdr?T.HalfFloatType:T.UnsignedByteType});
  uniforms.mirrorMap={value:target.texture};
  uniforms.mirrorMatrix={value:new T.Matrix4()};
  uniforms.mirrorOn={value:0};
  uniforms.mirrorLevel={value:0};
  group.traverse(node=>{
    const m=node.material;
    if(!node.isMesh || !m?.isMeshStandardMaterial || !/water|水面|江水|河水/i.test(m.name))return;
    water.push(node);
    const lake=/lake|湖/u.test(m.name.toLowerCase());
    m.color.set(lake?'#236264':'#316469');
    m.roughness=.54; m.metalness=.18;
    m.customProgramCacheKey=()=> 'city-river-'+lake;
    m.onBeforeCompile=shader=>{
      Object.assign(shader.uniforms,uniforms);
      shader.vertexShader='varying vec3 aqXYZ;\n'+shader.vertexShader.replace(
        '#include <begin_vertex>','#include <begin_vertex>\naqXYZ=(modelMatrix*vec4(position,1.)).xyz;');
      shader.fragmentShader=noiseFunctions+`
        varying vec3 aqXYZ;
        uniform vec3 lightAxis;
        uniform float clockSecs, dusk, mirrorOn, mirrorLevel;
        uniform mat4 mirrorMatrix;
        uniform sampler2D mirrorMap;
      `+shader.fragmentShader.replace('#include <opaque_fragment>',`
        vec3 viewVec=normalize(cameraPosition-aqXYZ);
        vec2 p=aqXYZ.xz*vec2(1.65,5.6);
        float scale=max(.00001,length(fwidth(p)));
        float t=clockSecs*.74;
        float n1=cloud(p+vec2(t,-t))-.5;
        float n2=cloud(p*3.11-vec2(t*.52,t*1.26))-.5;
        float n3=cloud(p*.28+vec2(-t*.28,t*.2))-.5;
        float choppy=n1*(1.-smoothstep(.1,1.6,scale))+.66*n2*(1.-smoothstep(.056,.6,scale))+.8*n3;
        vec2 rip=vec2(n3+n1,choppy);
        vec3 norm=normalize(vec3(.062*rip.x,1.,.135*rip.y));
        float shallow=pow(1.-clamp(dot(viewVec,norm),0.,1.),2.55);
        vec3 glint=reflect(-viewVec,norm);
        float spec=pow(max(0.,dot(lightAxis,glint)),220.);
        vec3 blue=mix(vec3(.265,.432,.503),vec3(.024,.046,.091),dusk);
        vec3 waterBase=outgoingLight*(.56+.25*choppy);
        waterBase+=vec3(.009,.026,.025)*(.7+cloud(p*.051))*(1.-dusk);
        vec4 mirrorPoint=mirrorMatrix*vec4(aqXYZ,1.);
        vec2 mirrorUV=mirrorPoint.xy/max(.001,mirrorPoint.w)*.5+.5+vec2(.009,.025)*rip;
        vec2 edge=min(mirrorUV,1.-mirrorUV);
        vec4 sampleColor=texture2D(mirrorMap,mirrorUV);
        float valid=smoothstep(.0,.044,min(edge.x,edge.y))*mirrorOn*sampleColor.a;
        float planar=1.-smoothstep(.012,.063,abs(aqXYZ.y-mirrorLevel));
        vec3 mirrored=mix(blue,sampleColor.rgb*mix(vec3(.54,.65,.648),vec3(.67,.71,.85),dusk),valid*planar);
        outgoingLight=mix(waterBase,mirrored,.12+.48*shallow);
        outgoingLight+=spec*mix(vec3(3.2,2.36,1.23),vec3(.22,.15,.1),dusk);
        #include <opaque_fragment>
      `);
    };
    node.castShadow=false;
  });
  const plane=new T.Plane(new T.Vector3(0,1,0),0);
  return function reflect(renderer, scene, camera, level, weight) {
    uniforms.mirrorOn.value=0;
    if (!water.length || weight<=0 || !Number.isFinite(level) || camera.position.y<=level) return;
    const mirror=reflectedCamera(camera,level);
    uniforms.mirrorLevel.value=level;
    uniforms.mirrorMatrix.value.multiplyMatrices(mirror.projectionMatrix,mirror.matrixWorldInverse);
    const prev=renderer.getRenderTarget(), planes=renderer.clippingPlanes;
    plane.constant=-level;
    const shown=water.filter(mesh=>mesh.visible);
    try {
      for(const mesh of shown) mesh.visible=false;
      renderer.clippingPlanes=[plane];
      renderer.setRenderTarget(target);
      renderer.render(scene,mirror);
      uniforms.mirrorOn.value=weight;
    } finally {
      renderer.setRenderTarget(prev);
      renderer.clippingPlanes=planes;
      for(const mesh of shown) mesh.visible=true;
    }
  };
}

export function liveLights(asset, doc) {
  async function prepare(a, name, renderer) {
    if (name!=='street.glb') return;
    const u={fogTint:{value:new T.Vector3()},lightAxis:{value:sunshine},dusk:{value:0},clockSecs:{value:0}};
    if (doc.live.sky) {
      const skyTex=async k=>{
        const texture=new T.CanvasTexture(await picture(await asset(k)));
        texture.wrapS=T.RepeatWrapping;
        return texture;
      };
      [u.skyDay,u.skyNight]=await Promise.all(['day','night'].map(async k=>({value:await skyTex('sky-'+k)})));
    }
    const sky=atmosphere(u);
    a.scene.add(sky);
    const reflect=waterways(a.object,u,renderer.extensions.has('EXT_color_buffer_float'));
    const lamps=[], glass=[], architectural=[], lod=[], processed=new Set();
    const flow=cityTraffic(a.object,doc.live.traffic);
    const wakes=wakePatches(a.scene,doc.live.traffic,flow,u.clockSecs,u.dusk);
    const emitters=doc.live.lights?await lightPoints(await asset('city-lamps')):null;
    if(emitters)a.scene.add(emitters);
    if(doc.live.shadow) a.preloadMaps=await contactShadows(a.object,await asset('city-shadow'),doc.roam,u.dusk,doc.live.glow?await asset('city-glow'):null);
    const border=doc.live.suburb ? await hinterland(asset,doc) : null;
    if(border)a.scene.add(border);
    a.object.updateMatrixWorld(true);
    a.object.traverse(o=>{
      if (o.userData.minCameraDistance!=null || o.userData.maxCameraDistance!=null)
        lod.push([o,o.getWorldPosition(new T.Vector3())]);
      if (!o.isMesh) return;
      for (const m of [].concat(o.material)) {
        if (processed.has(m)) continue;
        processed.add(m);
        const data=doc.live.nightMaterials?.[m.name];
        if (data && m.emissive) architectural.push([m,m.emissive.clone(),data]);
        else if (m.emissiveMap) glass.push(m);
        else if (m.emissive && m.emissive.getHex()!==0 && m.emissiveIntensity>0) lamps.push([m,m.emissiveIntensity]);
        if (/^Roads [al]/.test(m.name)) m.color.multiplyScalar(.46);
        if (m.name==='Roads line') m.color.multiplyScalar(.47);
      }
    });
    a.sun.shadow.mapSize.set(3072,3072);
    a.sun.shadow.bias=-.000092;
    a.sun.shadow.radius=2;
    a.panorama={u,reflect,glass,lamps,architectural,emitters,border,lod,flow,wakes};
  }
  const sunPos=new T.Vector3();
  function light(a,renderer,camera,s,v,night,frame,settings) {
    if (!a.panorama) {
      if (s.region) return;
      if (night && (s.cycles || s.outdoor)) {
        a.rim.intensity=.44;
        renderer.toneMappingExposure=1.15;
      }
      return;
    }
    const {u,reflect,glass,lamps,architectural,emitters,border,lod,flow,wakes}=a.panorama;
    u.clockSecs.value=(settings.time??frame/doc.fps);
    flow?.(u.clockSecs.value);
    wakes?.();
    for(const [node,center] of lod){
      const range=camera.position.distanceTo(center);
      const visible=range>=(node.userData.minCameraDistance??0) && range<(node.userData.maxCameraDistance??Infinity);
      if (node.visible!==visible) renderer.shadowMap.needsUpdate=true;
      node.visible=visible;
    }
    u.dusk.value=night?1:0;
    const distance=v.pose[5];
    const high=T.MathUtils.smoothstep(distance,80,760);
    const mistRate=(night?.00218:.00242)/(1+1.55*high);
    const haze=night ? '#405373':'#cddadf';
    const tint=new T.Color(haze).convertLinearToSRGB();
    u.fogTint.value.set(tint.r,tint.g,tint.b);
    if (border) {
      const uniforms=border.material.uniforms;
      uniforms.fogTint.value.copy(tint);
      uniforms.night.value=u.dusk.value;
      uniforms.mistRate.value=mistRate;
    }
    if (emitters) emitters.visible=!!night;
    for (const [m,base,[r,g,b,intensity]] of architectural){
      if (night) m.emissive.setRGB(r,g,b);
      else m.emissive.copy(base);
      m.emissiveIntensity=night?intensity:0;
    }
    for (const m of glass) m.emissiveIntensity=night?2.06:.007;
    for (const [m,full] of lamps) m.emissiveIntensity=night?Math.max(1.94,full):.058;
    camera.far=Math.max(9800,distance*6);
    camera.near=Math.max(.012,Math.min(distance*.007,3.2));
    camera.updateProjectionMatrix();
    const radius=a.sun.shadow.camera.right;
    a.sun.position.copy(sunPos.copy(sunshine).multiplyScalar(radius*3)).add(a.sun.target.position);
    a.sun.shadow.normalBias=Math.min(.06,radius*.00046);
    a.sun.color.set(night?0x9ac4ff:0xffd39e);
    a.sun.intensity=night?.72:3.48;
    a.sky.color.set(night?0x7eaeeb:0xb9defc);
    a.sky.groundColor.set(night?0x334c87:0xd9b989);
    const close=1-T.MathUtils.smoothstep(distance,22,81);
    a.sky.intensity=night?.52:1.+.21*close;
    a.rim.intensity=night?.25:.22+.42*close;
    a.scene.environmentIntensity=night?.057:.144+.093*close;
    a.scene.fog=new T.FogExp2(haze,mistRate);
    renderer.toneMappingExposure=night?1.13:1.09;
    const zone=doc.live.waters?.find(p=>Math.hypot(v.pose[0]-p.x,v.pose[2]-p.z)<p.radius);
    reflect(renderer,a.scene,camera,zone?.level??doc.live.waterLevel,1-T.MathUtils.smoothstep(distance,144,426));
  }
  return {prepare,light};
}
