// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import fs from 'node:fs/promises';
import os from 'node:os';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { gzipSync } from 'node:zlib';
import { runtimeLocation } from '../runtime.mjs';
import { defaultRegions, regionalSamples, sampleNationalHeight } from '../../city-story/live-regions.mjs';
import { sampleTraffic, landingPose } from '../../city-story/live-motion.mjs';
import { openingModel, sceneTextures } from '../../city-story/live-preload.mjs';
import { buildRoute } from '../../city-story/build-route.mjs';
import { nearPlane } from '../../city-story/roam-camera.mjs';

test('indoor details keep depth precision without clipping the street camera', () => {
  const distance = 4.5;
  const near = nearPlane(distance, { model: 'prop' }, 1);
  // Two surfaces one millimetre apart must span several 24-bit depth values.
  const steps = (2 ** 24 - 1) * near * (1 / distance - 1 / (distance + 0.001));
  assert.ok(steps > 10 && near < 0.05);
  assert.equal(nearPlane(distance, { model: 'prop', region: true }, 1), distance / 2000);
  assert.equal(nearPlane(distance, { model: 'tower', outdoor: true }, 1), distance / 50);
  assert.equal(nearPlane(distance, {}, 5), 0.15 / 5);
});

test('the shared review timeline keeps frame controls, stops and individually seekable captions', async t => {
  const dir = await runtimeLocation();
  if (!existsSync(path.join(dir, '.ready.json'))) return t.skip('No local Remotion installation');
  const require = createRequire(path.join(dir, 'package.json'));
  const {createElement} = require('react');
  const {renderToStaticMarkup} = require('react-dom/server');
  const {outputFiles} = await require('esbuild').build({
    entryPoints:[fileURLToPath(new URL('../src/review-timeline.jsx', import.meta.url))],
    nodePaths:require.resolve.paths('react'), bundle:true, write:false, format:'esm', minify:true,
    // Capture the real JSX handlers before the server renderer drops them.
    jsxFactory:'jsx.createElement', banner:{js:'export const jsx = {};'},
  });
  const src = Buffer.from(outputFiles[0].contents).toString('base64');
  const {ReviewTimeline, jsx} = await import('data:text/javascript;base64,' + src);
  const buttons = new Map(), seeks = [];
  jsx.createElement = (type, props, ...children) => {
    if (type === 'button') buttons.set(children.find(c => typeof c === 'string'), props);
    return createElement(type, props, ...children);
  };
  const captions = [{start:.085,end:.11,text:'帧间'}, {start:.11,end:1,text:'河岸'}];
  const props = {
    meta:{fps:24,durationInFrames:48}, frame:3, playing:true, volume:.6, captions, cue:captions[1],
    seekTo:frame => seeks.push(frame),
    current:{station:0}, inputProps:{roam:{},shots:[{}],credits:{roll:true,start:1.505},
      routeStops:[{label:'码头',first:2,start:0,flightSeconds:.5}]},
  };
  const render = tour => renderToStaticMarkup(createElement(ReviewTimeline,{...props,tour}));
  const html = render(false);
  assert.match(html, /aria-label="进度"[^>]*max="47"[^>]*value="3"/);
  assert.match(html, /aria-label="音量"[^>]*value="0.6"/);
  assert.match(html, /aria-current="step"[^>]*>码头<\/button>/);
  assert.match(html, /<details open[^>]*><summary>字幕导航<\/summary>/);
  // The first caption ends before frame 3, the first displayable frame.
  assert.match(html, /<button[^>]*disabled[^>]*><span>0:00<\/span>帧间/);
  assert.match(html, /aria-current="time"[^>]*><span>0:00<\/span>河岸/);
  for (const label of ['码头','河岸','片尾出处']) buttons.get(label).onClick();
  assert.deepEqual(seeks, [2,3,37]);
  assert.equal((render(true).match(/ inert=/g) || []).length, 3);
  assert.doesNotMatch(html,/区域切换/);
  const selected=[];
  props.districts={items:[['city','全市'],['district-0','甲区'],['district-1','乙县']],
    active:'district-1',select:key=>selected.push(key)};
  const withAreas=render(false);
  assert.match(withAreas,/aria-label="区域切换"/);
  assert.match(withAreas,/aria-pressed="true">乙县/);
  for (const name of ['甲区','乙县','全市']) buttons.get(name).onClick();
  assert.deepEqual(selected,['district-0','district-1','city']);
  assert.deepEqual(seeks,[2,3,37]);
  assert.equal((render(true).match(/ inert=/g) || []).length, 4);
});

test('flight preloads the actual next models without evicting the opening prop', () => {
  const shot = model => ({roam:true,model});
  const a=shot('a'), b=shot('b'), c=shot('c'), city=shot('street.glb');
  const sequence = [{relief:{}},a,shot('a'),b,c,city];
  const at = (remaining,capacity=4) => openingModel(sequence,0,5,remaining,capacity,s=>s.model);
  assert.deepEqual([8,5,3,1].map(t=>at(t)),[city,a,b,c]);
  assert.deepEqual([8,5,3,1].map(t=>at(t,3)),[city,city,a,b]);
  assert.equal(openingModel([{},city,a],0,1,1,4,s=>s.model),city);
  assert.equal(openingModel([{},a],0,-1,1,4,s=>s.model),a);
});

test('GPU warm-up finds the extra terrain samplers exactly once and leaves render targets alone', () => {
  const tex = name => ({name,isTexture:true});
  const shadow=tex('shadow'), pool=tex('glow'), albedo=tex('wall'), sky=tex('sky');
  const mirror={...tex('mirror'),isRenderTargetTexture:true};
  const meshes=[
    {}, {material:[{map:albedo,envMap:tex('environment')},{map:albedo}]},
    {material:{uniforms:{dusk:{value:1},upper:{value:sky},mirror:{value:mirror},occlusion:{value:shadow}}}}
  ];
  const scene={traverse:fn=>meshes.forEach(fn)};
  assert.deepEqual([...sceneTextures({scene,preloadMaps:[shadow,pool]})],[shadow,pool,albedo,sky]);
  assert.deepEqual([...sceneTextures({scene})],[albedo,sky,shadow]);
});

test('day and dusk panoramas wrap across north without wrapping the poles', async t => {
  const dir = await runtimeLocation();
  if (!existsSync(path.join(dir, '.ready.json'))) return t.skip('No local Remotion installation');
  const require = createRequire(path.join(dir, 'package.json'));
  const {outputFiles} = await require('esbuild').build({
    stdin:{
      contents:`export {DirectionalLight,Scene,Group,RepeatWrapping,ClampToEdgeWrapping} from 'three';
        export {liveLights} from './live-light.mjs';`,
      resolveDir:fileURLToPath(new URL('../../city-story/',import.meta.url)),
    },
    // Image decoding is the browser's job. Keep the actual Three textures
    // and lighting setup in this fixture.
    banner:{js:'class Image { async decode() {} }'},
    nodePaths:require.resolve.paths('three'),
    bundle:true,write:false,format:'esm',minify:true,
  });
  const T=await import('data:text/javascript;base64,'+Buffer.from(outputFiles[0].contents).toString('base64'));
  const a={scene:new T.Scene(),object:new T.Group(),sun:new T.DirectionalLight()};
  const loaded=[];
  const setup=T.liveLights(async k=>{loaded.push(k);return new Uint8Array([137]);},{live:{sky:true}});
  await setup.prepare(a,'street.glb',{extensions:{has:()=>false}});
  assert.deepEqual(loaded,['sky-day','sky-night']);
  const sky=a.scene.children.find(o=>o.material?.uniforms?.skyDay);
  assert.ok(sky);
  for(const k of ['skyDay','skyNight']){
    const texture=sky.material.uniforms[k].value;
    assert.equal(texture.wrapS,T.RepeatWrapping);
    assert.equal(texture.wrapT,T.ClampToEdgeWrapping);
    assert.match(sky.material.fragmentShader,new RegExp('textureGrad\\s*\\(\\s*'+k+','));
  }
});

test('a generated street stops at the GLB before building any viewer or shot', async t => {
  const temp=await fs.mkdtemp(path.join(os.tmpdir(),'city-geometry-'));
  t.after(()=>fs.rm(temp,{recursive:true,force:true}));
  const root=path.join(temp,'stage'), media=path.join(root,'media');
  await fs.mkdir(media,{recursive:true});
  const header=Buffer.from([137,80,78,71,13,10,26,10]);
  await fs.writeFile(path.join(media,'terrain-texture'),header);
  const landmark=Buffer.from('test building');
  await fs.writeFile(path.join(media,'test.glb'),landmark);
  const out=Buffer.from('geometry');
  let reads=0,closed=false;
  const page={
    goto(){},
    evaluate(fn,rows) {
      reads++;
      if(reads===1)return;
      assert.equal(reads,2);
      assert.equal(rows[0].bytes,landmark.toString('base64'));
      return out.toString('base64');
    },
    close(){closed=true;},
  };
  const require=key=>{assert.equal(key,'esbuild');return {build(){}};};
  require.resolve={paths:()=>[]};
  const model={roam:true,attribution:'test',streetModels:[{file:'test.glb'}]};
  await buildRoute(model,root,require,{newPage:async()=>page},'city',{},null,{geometryOnly:true});
  assert.equal(closed,true);
  assert.deepEqual(await fs.readFile(path.join(root,'城市模型.glb')),out);
  assert.equal((await fs.readdir(media)).some(name=>/\.mp4$|\.glb\.js$/.test(name)),false);
  assert.deepEqual(await fs.readdir(temp),['stage']);
});

test('road and river motion is deterministic on loop, seek and reverse', () => {
  const data = {
    maxId: 1,
    actors: [{id: 1, origin: [1,2,3], yaw: -.3, path: 0, offset: .5}],
    paths: [{duration: 6, knots: [
      [0, 0,0,0, -.1, 0,0], [2, 2,4,6,.5, .125,-.125], [6, 0,0,0, -.1, 0,0],
    ]}],
  };
  const original = structuredClone(data);
  const out = new Float32Array(16).fill(-1);
  const at = t => [...sampleTraffic(data,t,out)];
  const mid = at(.5);
  assert.deepEqual(mid.slice(0,8), Array(8).fill(0));
  assert.deepEqual(mid.slice(8,15), [1,2,3,.5,1,2,3]);
  assert.equal(mid[15], 1280+2048*768);
  assert.deepEqual(at(3.5),mid);
  assert.deepEqual(at(-5.5),mid);
  assert.deepEqual(at(6*90+.5),mid);
  assert.equal(at(-.5)[15],0);
  assert.deepEqual(at(.5),mid);
  assert.throws(() => at(NaN), RangeError);
  assert.throws(() => sampleTraffic(data,0,new Float32Array(8)), RangeError);
  assert.deepEqual(data,original);
});

test('a stop has an exact landing, a smooth altitude and the short yaw through north', () => {
  const start = [1,2,3, Math.PI-.1,.4,25];
  const end = [-3,2,1, -Math.PI+.1,.9,4];
  const flight = [3,4,5,-Math.PI+.1,.6,100];
  const at = u => landingPose(flight,start,end,u);
  assert.deepEqual(at(0),start);
  assert.deepEqual(at(1),end);
  assert.deepEqual(at(.5),flight);
  assert.notEqual(at(0),start);
  assert.ok(Math.abs(at(.185)[3]-Math.PI) < 1e-8);
  assert.ok(Math.abs(at(.185)[5]-50)<1e-8);
  assert.ok(Math.abs(at(.815)[5]-20)<1e-8);
  assert.deepEqual(landingPose(flight,null,end,.8),flight);
});

test('a single HTML restores zipped blocks, arbitrary padding and concurrent reads, with no fetch', async t => {
  const dir = await runtimeLocation();
  if (!existsSync(path.join(dir, '.ready.json'))) return t.skip('No local Remotion installation');
  const require = createRequire(path.join(dir, 'package.json'));
  const { outputFiles } = await require('esbuild').build({
    entryPoints: [fileURLToPath(new URL('../../city-story/live-store.mjs', import.meta.url))],
    nodePaths: require.resolve.paths('three'),
    bundle: true, write: false, format: 'esm', minify: true,
  });
  const src = Buffer.from(outputFiles[0].contents).toString('base64');
  const { openStore } = await import('data:text/javascript;base64,' + src);
  const file = { block:0, join:[[2,1],[7,2]], size:12 };
  const files = { first:file, copy:file, single:{block:2}, shorter:{...file,size:11} };
  const blocks = [[false,6],[true,3],[false,3]];
  const data = [Buffer.from('0156AB'),gzipSync('234'),Buffer.from('789')].map(b=>b.toString('base64'));
  const seen = [0,0,0];
  const asset = openStore({files,blocks}, id => {
    seen[id]++;
    return data[id];
  });
  const fetched = await Promise.all([asset('first'),asset('copy')]);
  for(const raw of fetched) assert.equal(Buffer.from(raw).toString(),'0123456789AB');
  assert.deepEqual(seen,[1,1,1]);
  assert.equal(Buffer.from(await asset('single')).toString(),'789');
  await assert.rejects(asset('shorter'),/错位/);
  await assert.rejects(asset('absent'),/找不到资源/);
  const saved = data[2];
  data[2] = '';
  await assert.rejects(asset('single'),/找不到离线数据/);
  data[2] = 'QQ==';
  await assert.rejects(asset('single'),/不完整/);
  data[2] = saved;
  assert.equal(Buffer.from(await asset('single')).toString(),'789');
});



test('districts without a fine survey reuse the opening DEM, arranged north to south', () => {
  const dem = new Uint16Array(641*521);
  for (let i=0;i<dem.length;i++) dem[i]=Math.floor(i/641)*10+i%641;
  assert.equal(sampleNationalHeight(dem,72,55),0);
  assert.equal(sampleNationalHeight(dem,136,3),5840);
  assert.ok(Math.abs(sampleNationalHeight(dem,73.05,54.95)-15.5)<1e-6);
  const shell = [[106,30],[107,30],[106,31],[106,30]];
  const island = [[106,29],[107,29],[106,29.9],[106,29]];
  const feature={properties:{name:'西区',adcode:123,centroid:[106.25,30.1]},
    geometry:{type:'MultiPolygon',coordinates:[[shell],[island]]}};
  const {terrain,districts,outline}=defaultRegions({districts:{features:[feature]}});
  assert.deepEqual(districts[0].paths,[shell,island]);
  assert.equal(districts[0].id,'123');
  assert.deepEqual(districts[0].point,[106.25,30.1]);
  assert.deepEqual(outline,[shell,island]);
  const read=regionalSamples(terrain,dem);
  assert.ok(read(.5,0)<read(.5,1));
  assert.ok(read(0,.5)<read(1,.5));
  // Mercator's vertical midpoint is just north of the arithmetic mean.
  const centerLat=180/Math.PI*Math.atan(Math.sinh([29,31].reduce((s,deg)=>
    s+.5*Math.asinh(Math.tan(deg*Math.PI/180)),0)));
  assert.equal(read(.5,.5),Math.round(sampleNationalHeight(dem,106.5,centerLat)));
});
