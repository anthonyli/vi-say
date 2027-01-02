// SPDX-License-Identifier: Apache-2.0
import * as T from 'three';
import {picture} from './live-terrain.mjs';

// Values are in the street model's coordinate system. Do not infer a national
// or regional boundary or a street from this optional illumination layer.
export async function lightPoints(bytes) {
  const buffer=new T.InterleavedBuffer(new Float32Array(bytes.buffer,bytes.byteOffset,bytes.byteLength/4),5);
  const geometry=new T.BufferGeometry();
  geometry.setAttribute('position',new T.InterleavedBufferAttribute(buffer,3,0));
  geometry.setAttribute('lamp',new T.InterleavedBufferAttribute(buffer,2,3));
  const material=new T.ShaderMaterial({
    transparent:true,depthWrite:false,blending:T.AdditiveBlending,
    vertexShader:`
      attribute vec2 lamp;
      varying vec3 tint;
      varying float strength;
      void main() {
        vec4 pos=modelViewMatrix*vec4(position,1.);
        float d=max(-pos.z,1.);
        gl_Position=projectionMatrix*pos;
        float size=lamp.x*155./pow(max(d,5.),.68);
        gl_PointSize=clamp(4.2+size,4.,46.);
        tint=lamp.y<0.?vec3(1.,.135,.023):mix(vec3(1.,.43,.092),vec3(1.,.869,.594),lamp.y);
        strength=clamp(lamp.x*1.73,.23,1.68)*(1.-smoothstep(85.,785.,d))*(.45+.55*smoothstep(.7,3.,size));
      }`,
    fragmentShader:`
      varying vec3 tint;
      varying float strength;
      void main() {
        float d=length(gl_PointCoord-.5)*2.;
        if(d>=1.)discard;
        float halo=pow(max(0.,1.-d),3.)*.43+exp(-185.*d*d)*1.21;
        gl_FragColor=vec4(tint,halo*strength);
      }`,
  });
  const points=new T.Points(geometry,material);
  points.renderOrder=12;
  return points;
}

// R is ambient visibility, G is solar visibility and B encodes the height
// of the shadow boundary. A wall or roof can project above the shadow.
export async function contactShadows(object, bytes, roam, dusk, lightMap) {
  const occlusion=new T.CanvasTexture(await picture(bytes));
  occlusion.flipY=false;
  occlusion.colorSpace=T.NoColorSpace;
  occlusion.anisotropy=4;
  const [x,z]=roam.origin||[0,0];
  const limits=new T.Vector4(x,z,roam.width,roam.height);
  const pools=lightMap ? new T.CanvasTexture(await picture(lightMap)) : null;
  if (pools) {pools.flipY=false;pools.anisotropy=4;}
  const updated=new Set();
  object.traverse(o=>{
    if(!o.isMesh)return;
    for(const m of [].concat(o.material)) {
      if(!m?.isMeshStandardMaterial||updated.has(m)||/water|湖水|水面|河水|江水/i.test(m.name))continue;
      updated.add(m);
      const flat=/^(City terrain|Roads|Old paving|Paved|Promenade|Temple paving|Lake edge|Cycle path|Yard texture|River grass)/.test(m.name);
      const details=/^(City terrain|Paved|Yard texture|River grass|Garden verge|Limestone|Old paving|Temple paving)/.test(m.name);
      const previous=m.onBeforeCompile, id=m.customProgramCacheKey();
      m.customProgramCacheKey=()=>id+'+city-contact-'+String(flat)+'-'+String(details);
      m.onBeforeCompile=function(shader,renderer){
        previous.call(this,shader,renderer);
        shader.uniforms.cityContact={value:occlusion};
        shader.uniforms.cityRect={value:limits};
        shader.uniforms.streetDusk=dusk;
        shader.uniforms.cityMetres={value:roam.metresPerUnit||1};
        if(details)shader.defines={...shader.defines,CITY_SURFACE:1};
        if (pools) {
          shader.uniforms.pools={value:pools};
          shader.defines={...shader.defines,NIGHT_POOLS:1};
        }
        shader.vertexShader='varying vec3 groundSpace;\n'+shader.vertexShader.replace(
          '#include <project_vertex>',`
          vec4 positionInCity=vec4(transformed,1.);
          #ifdef USE_INSTANCING
            positionInCity=instanceMatrix*positionInCity;
          #endif
          groundSpace=(modelMatrix*positionInCity).xyz;
          #include <project_vertex>
        `);
        shader.fragmentShader=`
          varying vec3 groundSpace;
          uniform sampler2D cityContact;
          uniform vec4 cityRect;
          uniform float streetDusk;
          #ifdef CITY_SURFACE
            uniform float cityMetres;
            float stoneGrain(vec2 p) {
              vec3 q=fract(p.xyx*vec3(.181,.359,.197));
              q+=dot(q,q.zxy+13.4);
              return fract((q.y+q.x)*q.z);
            }
          #endif
          #ifdef NIGHT_POOLS
            uniform sampler2D pools;
          #endif
        `+shader.fragmentShader.replace('#include <opaque_fragment>',`
          vec2 posOnMap=(groundSpace.xz-cityRect.xy)/cityRect.zw;
          vec3 visibility=texture2D(cityContact,posOnMap).rgb;
          float roof=visibility.b*20.-1.;
          float mask=${flat?'1.':'smoothstep(.025,.18,roof-groundSpace.y)'};
          float ao=mix(1.,visibility.r,${flat?'.80':'.21'});
          float solar=(1.-visibility.g)*mask*(1.-streetDusk*.85);
          outgoingLight*=ao*(1.-solar*vec3(.41,.329,.23));
          #ifdef CITY_SURFACE
            vec2 xy=groundSpace.xz*cityMetres;
            float pixel=length(fwidth(xy));
            vec2 paving=xy*vec2(.4545,.833);
            vec2 mortar=min(fract(paving),1.-fract(paving));
            vec2 blur=max(vec2(.001),fwidth(paving));
            vec2 edges=1.-smoothstep(vec2(.003),vec2(.014)+blur,mortar);
            float joints=max(edges.x*.015/(blur.x+.015),edges.y*.015/(blur.y+.015));
            float lawn=smoothstep(.978,1.114,diffuseColor.g/(diffuseColor.r+.002));
            float squash=.1*(stoneGrain(floor(paving))-.5)-joints*.6;
            float roughness=stoneGrain(floor(xy*2.))-.5;
            float grain=stoneGrain(floor(xy*7.))-.5;
            float detail=mix(squash,.235*roughness,lawn);
            outgoingLight*=1.+detail*(1.-smoothstep(.17,1.22,pixel))+
              grain*.29*(1.-smoothstep(.044,.32,pixel));
          #endif
          #ifdef NIGHT_POOLS
            float spill=texture2D(pools,posOnMap).r;
            spill*=1.-smoothstep(3.1,5.6,groundSpace.y);
            vec3 amber=vec3(1.,.394,.076);
            outgoingLight+=streetDusk*spill*amber*(.042+.52*diffuseColor.rgb);
          #endif
          #include <opaque_fragment>
        `);
      };
    }
  });
  // These two samplers are injected by onBeforeCompile, so a material
  // traversal by itself cannot find them until after the first draw.
  return [occlusion, pools].filter(Boolean);
}
