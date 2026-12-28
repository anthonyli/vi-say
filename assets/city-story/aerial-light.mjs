// SPDX-License-Identifier: Apache-2.0
import * as T from 'three';

// Aerial GLBs can tag batched surfaces via glTF extras. Keep ordinary models
// on their original materials. Point sprites have a luminous core and falloff.
export function aerialLight(root) {
  const night = { value: 0 }, clock = { value: 0 }, range = { value: 1 };
  const roles = ['stone', 'water', 'road', 'edge', 'windows', 'lamps', 'windowsLit'];
  root.traverse((o) => {
    const index = roles.indexOf(o.userData.aerial);
    if (index < 0 || !(o.isMesh || o.isPoints) || !o.geometry.attributes.color) return;
    const points = !!o.isPoints;
    const shade = o.geometry.attributes.uv && o.material.aoMap;
    o.material.dispose();
    o.material = new T.ShaderMaterial({
      vertexColors: true,
      side: T.DoubleSide,
      transparent: points,
      depthWrite: !points,
      blending: points ? T.AdditiveBlending : T.NormalBlending,
      defines: { ROLE: index, SPRITE: +points, HAS_SHADE: +!!shade },
      uniforms: { night, clock, range, shadeMap: {value: shade || null}, radiance: { value: o.userData.radiance || 0 } },
      vertexShader: `
        varying vec3 tint, world;
        varying vec2 surface;
        varying float depth;
        void main() {
          surface = uv;
          tint = color.rgb;
          vec4 pos = modelMatrix * vec4(position,1.);
          world = pos.xyz;
          vec4 view = viewMatrix * pos;
          depth = -view.z;
          gl_Position = projectionMatrix * view;
          #if SPRITE
            gl_PointSize = clamp((ROLE==5 ? 3900. : 1530.) / max(1.,depth),1.5,19.);
          #endif
        }`,
      fragmentShader: `
        uniform float night, clock, range, radiance;
        uniform sampler2D shadeMap;
        varying vec2 surface;
        varying vec3 tint, world;
        varying float depth;
        float hash(vec2 p) {
          vec3 q = fract(p.xyx*vec3(.1031,.1030,.0973));
          q += dot(q, q.yzx+33.33);
          return fract((q.x+q.y)*q.z);
        }
        void main() {
          float path = length(world-cameraPosition);
          float air = smoothstep(.75,2.24,path / range);
          float fade = max(smoothstep(1.35,1.85,path / range),air);
          vec3 fog = mix(vec3(.71,.815,.858),vec3(.195,.305,.464),night);
          vec3 sky = mix(vec3(1.,.82,.64),vec3(1.,.553,.364),night);
          float sun = pow(max(0.,1.-gl_FragCoord.x/1920.),2.2);
          fog = mix(fog,sky,.74*sun);
          #if SPRITE
            float r=length(gl_PointCoord-.5)*2.;
            float strength = (exp(-r*r*38.)*3.2 + exp(-r*r*4.)*.29)*(1.-smoothstep(.65,1.,r));
            gl_FragColor=vec4(tint*vec3(1.,1.08,1.06),night*strength*(1.-fade));
          #else
            vec3 n=normalize(cross(dFdx(world),dFdy(world)));
            vec3 L=normalize(vec3(-.74,.48,-.52));
            float light = max(dot(n,L),0.);
            float height = smoothstep(.3,4.,world.y);
            vec3 albedo = pow(tint,vec3(.4545));
            vec3 day=albedo*(vec3(.51,.64,.77)+vec3(.95,.78,.58)*light);
            vec3 dusk=albedo*(vec3(.24,.40,.62)+vec3(.66,.32,.16)*light);
            dusk+=height*vec3(.115,.069,.047);
            vec3 col=mix(day,dusk,night);
            float ao=1.;
            #if HAS_SHADE
              ao=texture2D(shadeMap,surface).r;
              col*=mix(.49+.22*night,1.,ao);
            #endif
            #if ROLE==1
              vec3 V=normalize(cameraPosition-world);
              vec2 xz=world.xz;
              float streak=hash(floor(xz*vec2(.33,1.5)));
              float rip=sin(xz.y*1.9+xz.x*.35+clock)*.008+sin(xz.y*3.2-xz.x*.27+clock*1.72)*.005;
              float glint=pow(max(0.,dot(reflect(-V,normalize(vec3(rip,1.,rip))),normalize(vec3(-.41,.56,-.87)))),32.);
              float bank=.48+.14*sin(dot(xz,vec2(.036,.017)))+.38*streak;
              col=mix(vec3(.105,.48,.52),vec3(.027,.245,.374),night);
              col+=vec3(.32,.4,.53)*pow(1.-max(V.y,0.),2.)+vec3(1.,.61,.31)*glint*bank+rip;
              col*=mix(.58,1.,ao)*(.91+streak*.09);
            #elif ROLE==2 || ROLE==3
              float lit=.76+.24*hash(floor(world.xz*.53));
              if(ROLE==2) col*=vec3(.66,.8,.91);
              col+=night*albedo*vec3(.98,.66,.36)*min(radiance,1.55)*lit;
            #elif ROLE==4
              vec2 f=vec2(abs(n.x)>.6?world.z:world.x,world.y);
              vec2 cell=f*vec2(2.42,2.96);
              float win=step(.66,hash(floor(cell))) * (1.-step(.5,abs(n.y)));
              win*=.25+.75*step(.34,fract(cell.x))*step(.45,fract(cell.y));
              col+=night*vec3(.83,.52,.22)*win;
            #endif
            gl_FragColor=vec4(mix(col,fog,fade)+vec3(.18,.093,.03)*sun*air,1.);
          #endif
        }`,
    });
    if (shade) o.material.aoMap = shade;
  });
  return (time, dark, distance) => {
    night.value = +dark;
    clock.value = time;
    range.value = distance;
  };
}
