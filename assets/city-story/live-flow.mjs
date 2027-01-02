// SPDX-License-Identifier: Apache-2.0
import * as T from 'three';
import {sampleTraffic} from './live-motion.mjs';

// _FLOW lives in the GLB itself. A lane with dozens of vehicles still
// needs a single draw call per material and only two vec4s per actor.
export function cityTraffic(object, tracks) {
  if (!tracks) return null;
  const state = new Float32Array(8 * (tracks.maxId + 1));
  const tex = new T.DataTexture(state, 2, tracks.maxId + 1, T.RGBAFormat, T.FloatType);
  const animated = new Set();
  const staticMats = new Set();
  object.traverse(o=>{
    if(o.isMesh && !o.geometry.getAttribute('_flow'))
      for(const m of [].concat(o.material)) staticMats.add(m);
  });
  object.traverse(o => {
    if (!o.isMesh || !o.geometry.getAttribute('_flow')) return;
    o.frustumCulled = false;
    // A static shadow atlas would leave stationary vehicle silhouettes.
    o.castShadow = false;
    const separate=m=>staticMats.has(m)?m.clone():m;
    o.material=Array.isArray(o.material)?o.material.map(separate):separate(o.material);
    for (const m of [].concat(o.material)) {
      if (animated.has(m)) continue;
      animated.add(m);
      const previous = m.onBeforeCompile, id = m.customProgramCacheKey();
      m.customProgramCacheKey = () => id + '+traffic';
      m.onBeforeCompile = function (shader, renderer) {
        previous.call(this, shader, renderer);
        shader.uniforms.tracksAtTime = {value:tex};
        shader.vertexShader = `
          attribute float _flow;
          uniform highp sampler2D tracksAtTime;
        ` + shader.vertexShader.replace('void main() {', `
          void main() {
            int slot=int(_flow + 0.5);
            vec4 target=texelFetch(tracksAtTime,ivec2(0,slot),0);
            vec4 startPt=texelFetch(tracksAtTime,ivec2(1,slot),0);
            float cs=cos(target.w), sn=sin(target.w);
            mat2 roadTurn=mat2(cs,-sn,sn,cs);
        `).replace('#include <beginnormal_vertex>', `
          #include <beginnormal_vertex>
          objectNormal.xz=roadTurn*objectNormal.xz;
        `).replace('#include <begin_vertex>', `
          #include <begin_vertex>
          if(slot>0) {
            vec3 delta=transformed-startPt.xyz;
            delta.xz=roadTurn*delta.xz;
            if(startPt.w>0.) {
              vec2 slope=(vec2(mod(startPt.w,2048.),floor(startPt.w/2048.))-1024.)/4096.;
              delta.y+=dot(delta.xz,slope);
            }
            transformed=target.xyz+delta;
          }
        `);
      };
    }
  });
  if (!animated.size) throw Error('场景缺少车船轨迹对应的 _FLOW 属性');
  const move = time => {
    sampleTraffic(tracks,time,state);
    tex.needsUpdate=true;
  };
  move.state=state;
  return move;
}

// A thin patch in the water plane, aligned with the ship's forward axis.
// The widening foam track starts at the stern. A second pair of crests
// diverges from the bow and dies out over a few hull lengths.
export function wakePatches(scene, tracks, flow, time, dusk) {
  const ships=tracks?.actors.filter(a=>a.body==='ship' && a.length>0);
  if(!ships?.length || !flow) return;
  const geometry=new T.PlaneGeometry(1,1);
  geometry.rotateX(-Math.PI/2);
  geometry.translate(-.375,0,0);
  const material=new T.ShaderMaterial({
    transparent:true,depthWrite:false,side:T.FrontSide,polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-1,
    uniforms:{time,dusk},
    vertexShader:`
      varying vec2 v;
      varying float depth;
      void main(){
        v=position.xz*vec2(4.,2.);
        vec4 mv=modelViewMatrix*instanceMatrix*vec4(position,1.);
        depth=-mv.z;
        gl_Position=projectionMatrix*mv;
      }`,
    fragmentShader:`
      uniform float time,dusk;
      varying vec2 v;
      varying float depth;
      float pixelNoise(vec2 p){
        vec3 n=fract(p.xyx*vec3(.164,.179,.163));
        n+=dot(n,n.yzx+35.28);
        return fract((n.x+n.z)*n.y);
      }
      float gd(vec2 p) {
        vec2 ij=floor(p),e=fract(p);
        e=e*e*(3.-2.*e);
        return mix(mix(pixelNoise(ij),pixelNoise(ij+vec2(1.,0.)),e.x),
          mix(pixelNoise(ij+vec2(0.,1.)),pixelNoise(ij+vec2(1.,1.)),e.x),e.y);
      }
      void main(){
        float aft=-.455-v.x;
        float bow=.496-v.x;
        float across=abs(v.y);
        float moving=gd(v*vec2(15.,68.)+vec2(time*1.13,.45*time))-.5;
        float froth=gd(v*vec2(66.,170.)+vec2(time*3.,0.));
        float feather=smoothstep(0.,.065,bow);
        float widen=max(.024,.036+aft*.082);
        float thrust=across/widen;
        float tail=smoothstep(0.,.08,aft)*(1.-smoothstep(.03,2.9,aft))*exp(-thrust*thrust*1.34);
        float crest=across-.039-bow*.174+moving*.02;
        float rings=exp(-abs(crest)*20.)*(.8+.2*sin(crest*184.+time*2.));
        float wash=feather*(1.-smoothstep(.06,3.55,bow))*(.48*rings+tail*.65);
        float alpha=wash*(.49+froth*.56+moving*.46)*(1.-smoothstep(90.,650.,depth));
        gl_FragColor=vec4(mix(vec3(.929,.96,.963),vec3(.53,.641,.827),dusk),alpha);
      }`
  });
  const patches=new T.InstancedMesh(geometry,material,ships.length);
  patches.frustumCulled=false;
  patches.instanceMatrix.setUsage(T.DynamicDrawUsage);
  scene.add(patches);
  const temp=new T.Object3D(), data=flow.state;
  return ()=>{
    for(const [i,ship] of ships.entries()) {
      const j=8*ship.id;
      temp.position.set(data[j],data[j+1]+ship.length*.0008,data[j+2]);
      temp.rotation.y=ship.yaw+data[j+3];
      temp.scale.set(ship.length*4,1,ship.length*2);
      temp.updateMatrix();
      patches.setMatrixAt(i,temp.matrix);
    }
    patches.instanceMatrix.needsUpdate=true;
  };
}
