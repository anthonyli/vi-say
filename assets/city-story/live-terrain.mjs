// SPDX-License-Identifier: Apache-2.0
import * as T from 'three';
import {callouts,project} from './live-labels.mjs';
import {defaultRegions,regionalSamples} from './live-regions.mjs';

export async function picture(bytes) {
  const image = new Image();
  const url=URL.createObjectURL(new Blob([bytes],{type:bytes[0]===137?'image/png':'image/jpeg'}));
  try {
    image.src=url;
    await image.decode();
    return image;
  } finally { URL.revokeObjectURL(url); }
}

const mercator = lat => Math.asinh(Math.tan(lat*Math.PI/180));
export function districtSpace({bounds:[w,s,e,n]}) {
  const top=mercator(n), dy=top-mercator(s);
  return ([lon,lat])=>[(lon-w)/(e-w),(top-mercator(lat))/dy];
}
async function surface(asset,meta,key) {
  const [image,bytes]=await Promise.all([asset(key+'-texture').then(picture),asset(key+'-grid')]);
  const texture=new T.CanvasTexture(image);
  texture.anisotropy=4;
  const heights=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
  const {gw,gh}=meta;
  const sample=(x,y)=>heights.getUint16(2*(T.MathUtils.clamp(Math.round(y*(gh-1)),0,gh-1)*gw+
                     T.MathUtils.clamp(Math.round(x*(gw-1)),0,gw-1)),true);
  return {texture,sample};
}

function meshGrid(meta, sample, width, height, multiplier, datum, stride=2) {
  const geo=new T.PlaneGeometry(width,height,Math.ceil((meta.gw-1)/stride),Math.ceil((meta.gh-1)/stride));
  geo.rotateX(-Math.PI/2);
  const {position, uv}=geo.attributes;
  for(let i=0;i<position.count;i++)position.setY(i,(sample(uv.getX(i),1-uv.getY(i))-datum)*multiplier);
  geo.computeVertexNormals();
  return geo;
}

// The in-town model and the horizon share a projected grid. Cut an opening
// slightly smaller than the city so the meshes cannot fight over depth.
export async function hinterland(asset, doc) {
  const meta=doc.live.suburb, {world_x:x,world_z:z,world_width:w,world_height:h}=meta;
  const {texture,sample}=await surface(asset,meta,'suburb');
  const geo=meshGrid(meta,sample,w,h,meta.world_y_scale,doc.live.datum||0,1);
  const [ox,oz]=doc.roam.origin||[0,0];
  const material=new T.ShaderMaterial({
    side:T.DoubleSide, uniforms:{
      cover:{value:texture}, night:{value:0}, fogTint:{value:new T.Color()}, mistRate:{value:.002},
      bounds:{value:new T.Vector4(ox,oz,ox+doc.roam.width,oz+doc.roam.height)}
    },
    vertexShader:`
      varying vec3 point;
      varying vec2 st;
      void main(){
        st=uv;
        point=(modelMatrix*vec4(position,1.)).xyz;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
    fragmentShader:`
      uniform sampler2D cover;
      uniform float night, mistRate;
      uniform vec3 fogTint;
      uniform vec4 bounds;
      varying vec3 point;
      varying vec2 st;
      void main(){
        vec2 edge=min(point.xz-bounds.xy,bounds.zw-point.xz);
        if(min(edge.x,edge.y)>0.) discard;
        float range=max(0.,-(viewMatrix*vec4(point,1.)).z);
        vec3 c=texture2D(cover,st).rgb;
        c=mix(c,c*vec3(.12,.2,.34),night);
        float ridge=smoothstep(1.,68.,point.y);
        c=mix(c,mix(vec3(.31,.43,.48),vec3(.08,.14,.22),night),ridge*.5);
        // The central mesh uses Three's FogExp2. Match its view-space
        // depth, not radial distance, over the edge joining both surfaces.
        float dist=max(-min(edge.x,edge.y),0.);
        float mist=1.-exp(-pow(range*mistRate,2.));
        float horizon=1.-exp(-max(range-60.,0.)*.00115);
        mist=mix(mist,horizon,smoothstep(0.,810.,dist)*.82);
        float edgeFog=smoothstep(.39,.49,max(abs(st.x-.5),abs(st.y-.5)));
        gl_FragColor=vec4(mix(c,fogTint,max(mist,edgeFog)),1.);
      }`,
  });
  const mesh=new T.Mesh(geo, material);
  mesh.position.set(x+w/2,0,z+h/2);
  return mesh;
}
function outlines(data, projectPoint) {
  const canvas=document.createElement('canvas');
  const width=canvas.width=4096, height=canvas.height=2560;
  const c=canvas.getContext('2d');
  const path=rings=>{
    const line=new Path2D();
    for (const ring of rings) {
      ring.forEach((p,i)=>{
        const [x,y]=projectPoint(p);
        line[i?'lineTo':'moveTo'](width*x,height*y);
      });
      line.closePath();
    }
    return line;
  };
  c.fillStyle='black';c.fillRect(0,0,width,height);
  c.lineJoin='round';
  const paths=data.districts.map(d=>path(d.paths));
  for (const [i,p] of paths.entries()) {
    c.fillStyle='rgb('+String(i+1)+',0,0)';
    c.fill(p,'evenodd');
  }
  c.globalCompositeOperation='lighter';
  c.lineWidth=2.8;
  c.strokeStyle='#008900';
  for(const a of paths)c.stroke(a);
  c.lineWidth=5.1;
  c.strokeStyle='#0000ff';
  c.stroke(path(data.outline));
  const texture=new T.CanvasTexture(canvas);
  texture.anisotropy=4;
  return {texture,at(u,v){
    return paths.findIndex(p=>c.isPointInPath(p,u*width,(1-v)*height,'evenodd'));
  }};
}
function municipalShader(texture,mask) {
  return new T.ShaderMaterial({
    defines:texture?{}:{SHARED_DEM:1},
    uniforms:{cover:{value:texture},bounds:{value:mask},night:{value:0},choice:{value:-1}},
    vertexShader:`
      varying vec2 st;
      varying vec3 n;
      varying float height;
      void main(){
        st=uv;n=normal;height=position.y;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
    fragmentShader:`
      varying vec2 st;
      varying vec3 n;
      varying float height;
      uniform sampler2D cover, bounds;
      uniform float night, choice;
      void main(){
        vec4 zones=texture2D(bounds,st);
        #ifdef SHARED_DEM
          vec3 c=mix(vec3(.173,.341,.47),vec3(.72,.849,.924),clamp(height*.032,0.,1.));
        #else
          vec3 c=texture2D(cover,st).rgb;
        #endif
        float district=floor(zones.r*255.+.5);
        float inside=step(.5,district);
        float side=dot(normalize(n), normalize(vec3(-.85,.68,-.61))) - .53;
        float lit=choice<0. ? inside : 1.-step(.5,abs(district-choice));
        vec3 top=c*(.93+clamp(side,-.38,.52)*.31);
        vec3 distant=vec3(.031,.084,.144)+top*vec3(.22,.31,.39);
        vec3 day=mix(distant,top,.67*inside+.33*lit);
        day=mix(day,day*vec3(.27,.46,.70),night);
        day=mix(day,vec3(1.,.70,.29),lit*step(.0,choice)*mix(.72,.5,night));
        day=mix(day,vec3(.86,.93,.98),zones.g*.71);
        day=mix(day,vec3(1.,.844,.475),zones.b*.99);
        float edge=smoothstep(.40,.5,max(abs(st.x-.5),abs(st.y-.5)));
        gl_FragColor=vec4(mix(day,vec3(.037,.088,.14),edge),1.);
      }`,
  });
}

export function districtView(asset,doc,hits,heights) {
  const live=doc.live.terrain?doc.live:defaultRegions(doc.map), meta=live.terrain;
  const uv=districtSpace(meta);
  const width=meta.world_width/100, height=meta.world_height/100;
  const scene=new T.Scene();
  const camera=new T.OrthographicCamera(-160,160,90,-90,.1,2500);
  let pending;
  async function build(){
    const {sample,texture}=doc.live.terrain ? await surface(asset,meta,'terrain') :
      {sample:regionalSamples(meta,heights),texture:null};
    const scale=meta.world_y_scale*.061;
    const terrain=meshGrid(meta,sample,width,height,scale,0,texture?2:1);
    const regions=outlines(live,uv);
    const material=municipalShader(texture,regions.texture);
    const ground=new T.Mesh(terrain,material);
    scene.add(ground);
    scene.background=new T.Color(.037,.088,.14).convertSRGBToLinear();
    function xyz(coords) {
      const [u,v]=uv(coords);
      return [(u-.5)*width,sample(u,v)*scale,(v-.5)*height];
    }
    function frame(paths) {
      const bounds=new T.Box3();
      for(const p of paths) bounds.expandByPoint(new T.Vector3(...xyz(p)));
      return {center:bounds.getCenter(new T.Vector3()),size:bounds.getSize(new T.Vector3())};
    }
    const full=frame(live.outline.flat());
    const districts=live.districts.map((d,i)=>({...d,i,xyz:xyz(d.point),frame:frame(d.paths.flat())}));
    const ray=new T.Raycaster();
    const hit=(u,v)=>{
      ray.setFromCamera(new T.Vector2(u,v),camera);
      const cross=ray.intersectObject(ground,false)[0]?.uv;
      return cross?regions.at(cross.x,cross.y):-1;
    };
    return {districts,material,full,hit};
  }
  async function draw(renderer,ctx,settings,active){
    const {districts,material,full}=await (pending??=build());
    if (!active()) return;
    const item=districts[settings.district];
    const pitch=T.MathUtils.clamp(.938+(settings.pitch||0),.6,1.48);
    const yaw=-.079+(settings.yaw||0);
    const center=(item?.frame??full).center.clone();
    const zoom=settings.zoom||1;
    const aspect=ctx.canvas.width/ctx.canvas.height;
    camera.aspect=aspect;
    camera.top=160/aspect;
    camera.bottom=-camera.top;
    const range=item?Math.max(39,item.frame.size.x*1.59,item.frame.size.z*2.1):Math.max(232,full.size.x*1.34,full.size.z*1.98);
    const size=range*zoom*(aspect<1.28?.783:1);
    camera.zoom = 320/size;
    camera.position.set(Math.cos(pitch)*Math.sin(yaw),Math.sin(pitch),Math.cos(pitch)*Math.cos(yaw));
    camera.position.multiplyScalar(960).add(center);
    camera.lookAt(center);
    camera.updateProjectionMatrix();
    material.uniforms.night.value=+!!settings.night;
    material.uniforms.choice.value=item?item.i+1:-1;
    renderer.render(scene,camera);
    ctx.resetTransform();
    ctx.clearRect(0,0,ctx.canvas.width,ctx.canvas.height);
    ctx.setTransform(1.5,0,0,1.5,0,ctx.canvas.height/2-540);
    hits.length=0;
    if(!settings.hide) {
      const points=districts.map(d=>{
        const [x,y,depth]=project(camera,d.xyz);
        return {x,y,depth,w:13,h:20,name:d.name,primary:d===item,opacity:item&&d!==item?.73:1,
          key:'district-'+d.i,callout:d.frame.size.x/size<.09};
      }).sort((a,b)=>Number(b.primary)-Number(a.primary));
      hits.push(...callouts(ctx,points,{area:true,mobile:innerWidth<660}));
    }
    ctx.canvas.dataset.district=item?.id??'all';
    ctx.canvas.dataset.overview='0';
    ctx.canvas.dataset.pose=[center.x,center.y,center.z,yaw,pitch,size].join(',');
    return {pose:[center.x,center.y,center.z,yaw,pitch,size],mode:0};
  }
  draw.hit=async (u,v)=>(await pending)?.hit(u,v)??-1;
  return draw;
}
