// SPDX-License-Identifier: Apache-2.0
import React from 'react';
import {createRoot} from 'react-dom/client';
import {ReviewTimeline} from '../remotion/src/review-timeline.jsx';
import {captionAtTime} from '../remotion/effects/captions.mjs';
import {liveStage, focusDepth, warmModel} from './roam-stage.js';
import {openStore} from './live-store.mjs';
import {createLiveFlight,nationalElevations} from './relief-flight.jsx';
import {districtView,picture} from './live-terrain.mjs';
import {streetInk} from './live-labels.mjs';
import {liveLights} from './live-light.mjs';
import {liveReader} from './live-guide.mjs';
import {openingModel} from './live-preload.mjs';
import {focusOffset} from './roam-camera.mjs';
import {filmEncoder} from './live-export.mjs';

const {props:doc,store,read:readBlock}=window.viSayPreview;
const {live,map,shots,routeStops:stops,roam,fps,duration,credits,captions}=doc;
const $=sel=>document.querySelector(sel), all=sel=>[...document.querySelectorAll(sel)];
const player=$('#player'), stage=$('#stage'), a=$('audio'), screenBox=$('#screen'), flight=$('#flight');
const reader=$('#reader');
const label=$('#title h1'), suffix=$('#title p'), status=$('#status'), cc=$('#captions');
const paths=$('#locations select');
const timeline=createRoot($('#timeline'));
const meta={fps,durationInFrames:Math.ceil(duration*fps)};
const playButton=$('#screen-play'), tabs=$('.tour-tabs'), inspect=$('.inspect');
let lastVolume=1;
const clamp=(v,l,h)=>Math.max(l,Math.min(v,h));
const asset=openStore(store,readBlock), hits=[];
const getFrame=()=>clamp(Math.floor(a.currentTime*fps),0,meta.durationInFrames-1);
const shotIndex=f=>Math.max(0,shots.findLastIndex(s=>s.first<=f));
const skyIndex=shots.findIndex(s=>s.role==='overview');
const onSite=new Set(Object.keys(live.onsite||{}).map(k=>shots[k]));
const modelFor=s=>s?.region?null:onSite.has(s)?'street.glb':s?.model||'street.glb';
const routes=stops.map((x,i)=>shots.findIndex(s=>!s.model&&s.station===i&&s.roam));
const variants=shots.map((s,i)=>s.model && s.role!=='overview'&&!s.region?i:null).filter(Number.isInteger);
const firstMap=shots[doc.introIndex??0];
const city=roam.city;
const vistaList=live.vistas?.length?live.vistas:[{label:city,pose:shots[skyIndex]?.poses?.[0]}];
const groups=live.districts || map.districts.features.map((d,i)=>({
  name:d.properties.name,id:String(d.properties.adcode??d.id??i)
}));
const names=live.shortNames||stops.map(v=>v.shortLabel||v.label);
const choices={
  overview:vistaList.map(({label},i)=>['vista-'+i,label]),
  city:[['city','全市区县'],...groups.map(({name},i)=>['district-'+i,name])],
  route:names.map((name,i)=>['route-'+i,name]),
  model:variants.map(i=>['model-'+i,live.viewpoints?.[i]||shots[i].label||names[shots[i].station]]),
};
const districtItems=[['city','全市'],...choices.city.slice(1)];
const districtSpans=groups.flatMap(({id},i)=>{
  const link=live.districtStories?.[id];
  return link?.endFrame>link?.frame?[{key:'district-'+i,...link}]:[];
});
const overlay=liveStage;
Object.assign(overlay, liveLights(asset,doc), {
  capacity: 4,asset,annotate:streetInk(doc,hits),municipal:districtView(asset,doc,hits,nationalElevations)
});
let view='film', choice='', prefs={}, index=0, currentFrame=-1, generation=0, clockFrame=-1;
let orbit=false, auto=0, loading, needsPaint=false, busy=false, ready=false;
let origin, prefetch='', sceneKey='', stack, startState, nextAudio=false, resizeRequest;
let cityWarmup, primed=false, waitingForCity=false;
const lostContexts = new Set();

const write=(node,text)=>{if(node.textContent!==text)node.textContent=text;};
function icon(b,id,description) {
  if(b.dataset.drawn!==id) {
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
    svg.setAttribute('aria-hidden', 'true');
    const use=document.createElementNS(svg.namespaceURI,'use');
    use.setAttribute('href','#'+id);
    svg.append(use);
    b.querySelector('svg')?.remove();
    b.prepend(svg);
    b.dataset.drawn=id;
  }
  if(description){b.ariaLabel=description;b.title=description;}
}
for(const b of all('[data-icon]'))icon(b,b.dataset.icon,b.getAttribute('aria-label'));
function selectValue(el) {
  const value=el.options[el.selectedIndex]?.text||'';
  el.parentNode.querySelector('.picked').textContent=value;
}

$('#series').textContent='城市介绍系列片　/　'+(roam.english||city);
$('#explore').title='俯瞰'+city+'三维全景';
for(const [i,name] of (roam.labels||[]).entries()) {
  const button=document.createElement('button');
  button.type='button';button.setAttribute('aria-label',name);
  button.onclick=()=>examine(i);
  tabs.append(button);
}

// The sound track is the sole clock for the WebGL scene and the standard review UI.
function syncReview(frame=getFrame(),cue=captionAtTime(captions,frame/fps)) {
  const s=shots[shotIndex(frame)];
  const current=frame>=s.first && frame<s.last?s:undefined;
  const tour=view!=='film', playing=waitingForCity||!a.paused;
  const playLabel=frame===meta.durationInFrames-1?'重播':'播放';
  const canInspect=!!current?.roam && !tour;
  if(screenBox.hasAttribute('data-orbit')!==canInspect)screenBox.toggleAttribute('data-orbit',canInspect);
  const hideInspect=!canInspect;
  if(inspect.hidden!==hideInspect)inspect.hidden=tabs.hidden=hideInspect;
  const hidePlay=!!(tour||playing||(credits?.cards && frame>=Math.ceil(credits.start*fps)));
  if(playButton.hidden!==hidePlay)playButton.hidden=hidePlay;
  write(playButton,playLabel);
  const {muted,volume}=a;
  const inline=player.hasAttribute('data-area');
  const story=districtSpans.find(link=>frame>=link.frame&&frame<link.endFrame);
  const selected=current?.region?(current.district==null?'city':'district-'+current.district):story?.key;
  const districts=groups.length?{items:districtItems,select:selectArea,active:view==='city'?choice:selected}:null;
  timeline.render(React.createElement(ReviewTimeline,{
    inputProps:doc,meta,captions,frame,current:selected?null:current,cue,playing,playLabel,districts,
    volume,muted,soundOff:muted||volume===0,silent:false,tour:tour&&!inline,
    toggle:toggleFilm,toggleSound:mute,seekTo:seekFromReview,onVolumeChange:setVolume,onFullscreen:full,
  }));
}

function resize() {
  const bounds=stage.getBoundingClientRect(), w=bounds.width;
  const limit=innerWidth<620?1104:1920;
  overlay.resize(Math.min(limit,Math.max(864,Math.ceil(w*devicePixelRatio/16)*16)),view==="film"||view==="model"?16/9:w/bounds.height);
  invalidate();
}
if (!__CITY_EXPORT__) {
  addEventListener('resize',()=>{cancelAnimationFrame(resizeRequest);resizeRequest=requestAnimationFrame(resize);});
  document.addEventListener('fullscreenchange',resize);
}
function message(s,error=false) {
  status.className=error?'error':'';
  status.hidden=!s;
  write(status,s);
}
function fail(e) {
  a.pause();stopMotion();
  clearTimeout(loading);
  message((e?.message||String(e)),true);
  console.error(e);
}
for (const canvas of [$('#landscape'), $('#land')]) {
  canvas.addEventListener('webglcontextlost', e=>{
    e.preventDefault();
    lostContexts.add(canvas);
    next();a.pause();stopMotion();
    clearTimeout(loading);
    message('三维画面暂时中断，已暂停播放。正在等待浏览器恢复显卡连接…',true);
  });
  canvas.addEventListener('webglcontextrestored', ()=>{
    lostContexts.delete(canvas);
    if(!lostContexts.size) {resize();next();}
  });
}
function invalidate() {
  currentFrame=-1;
  needsPaint=true;
}
function next() {
  ++generation;
  prefetch='';
  if(waitingForCity)cancelStart();
  clearTimeout(loading);
  message('');
  loading=setTimeout(()=>message(view==='film'?'正在载入画面…':'正在载入三维场景…'),550);
  hits.length=0;
  invalidate();
}
let opening;
async function intro() {
  let images;
  if(live.atlas){
    const [base,focus]=await Promise.all(['atlas-base','atlas-focus'].map(k=>asset(k).then(picture)));
    images={base,focus,bounds:live.atlas.bounds};
  }
  $('#arc').dataset.footprints=map.series.length;
  return createLiveFlight($('#land'),$('#arc'),map,firstMap.relief,images);
}
function heading(title='',sub='') {
  write(label,title||'');write(suffix,sub||'');
}
function words(t,f) {
  if(clockFrame===f)return;
  clockFrame=f;
  const cue=captionAtTime(captions,f/fps);
  write($('#zh'),cue?.text||'');write($('#en'),cue?.en||'');
  const reveal=doc.reveals?.find(r=>r.start<=t&&t<r.end);
  write($('#word'),reveal?.items.findLast(item=>item.at<=t)?.text||'');
  if (!__CITY_EXPORT__) syncReview(f,cue);
  const card=credits?.cards?.findLast(c=>f>=c.first);
  const roll=$('#roll');
  roll.hidden=!card;
  if(card){
    write(roll.querySelector('small'),card.role);
    write(roll.querySelector('strong'),card.source);
    roll.style.opacity=String(Math.min(1,(f-card.first+1)/8,(card.first+card.frames-f)/10));
  }
  stage.dataset.words=f;
}
// The flight paints an opaque map on its own canvas. Draw the first urban
// view underneath it once, so terrain, shadows and shader variants actually
// reach the GPU before the audio clock runs. A seek always wins.
function primeCity() {
  if(primed || skyIndex<0 || modelFor(shots[skyIndex])!=='street.glb' ||
     flight.hidden || view!=='film' || reader.open || !a.paused || document.hidden || lostContexts.size) return;
  primed=true;
  const current=()=>view==='film' && !flight.hidden && !lostContexts.size && !!shots[shotIndex(getFrame())].relief;
  cityWarmup=(async()=>{
    await warmModel('street.glb');
    if(current())await window.cityDraw(skyIndex,shots[skyIndex].first,{
      film:true,backgroundOnly:true,isCurrent:current,
    });
  })().catch(()=>{
    // A speculative failure must not lock the controls. The foreground
    // draw will retry the load and report an error if the file is damaged.
    primed=false;
  }).finally(()=>{
    cityWarmup=null;
    if(waitingForCity) {
      cancelStart();
      if(current()&&!reader.open)play();
    }
  });
}
function prepareAhead(i,t) {
  if(busy||a.paused||document.hidden) return;
  const s=shots[i];
  let upcoming;
  const card=credits?.cards?.findLastIndex(c=>t*fps>=c.first);
  if(card>=0){
    upcoming=shots[credits.cards[card+1]?.shot];
  } else {
    const key=modelFor(s);
    const offset=shots.slice(i+1).find(j=>j.roam&&modelFor(j)!==key);
    if (s.relief) {
      upcoming=openingModel(shots,i,skyIndex,s.last/fps-t,overlay.capacity,modelFor);
    } else if(offset && (offset.first/fps-t<5.5||s.role==='match')) upcoming=offset;
    else if(!offset&&credits?.cards?.length)upcoming=shots[credits.cards[0].shot];
  }
  if(!upcoming?.roam)return;
  const key=modelFor(upcoming);
  if(!key||key===prefetch)return;
  prefetch=key;
  const go=()=>{
    if(key!==prefetch || view!=='film')return;
    if(busy||lostContexts.size) {prefetch='';return;}
    warmModel(key).catch(()=>{if(prefetch===key)prefetch='';});
  };
  if(window.requestIdleCallback)requestIdleCallback(go,{timeout:210});
  else setTimeout(go,0);
}
async function paintFilm(f,id) {
  const i=shotIndex(f), s=shots[i];
  const card=credits?.cards?.findLast(c=>f>=c.first);
  const target=card?.shot??i, shot=shots[target];
  if(s.relief) {
    const draw=await (opening??=intro());
    if(generation!==id)return;
    draw((f-s.first)/(s.last-s.first-1));
  } else {
    const at=card?shot.first+Math.floor((shot.last-shot.first)*(f-card.first)/card.frames):f;
    await window.cityDraw(target,clamp(at,shot.first,shot.last-1),{
      film:true,backgroundOnly:!!card,isCurrent:()=>id===generation
    });
  }
  if(generation!==id)return;
  flight.hidden=!s.relief;
  index=i;
  const stop=stops[s.station];
  if (s.relief||card||s.role==='match')heading();
  else if(s.region)heading(s.label||city,s.labelEn||'');
  else if(s.role==='overview')heading(s.label||city,roam.english?.toUpperCase());
  else if(!s.model)heading(s.label||stop?.label,(s.label?s.labelEn:stop?.labelEn)?.toUpperCase());
  else heading(s.label,s.labelEn?.toUpperCase()||'');
  stage.dataset.shot=String(target);
  stage.dataset.at=f;
}
function keyFor(mode) {
  if(mode==='city')return prefs.district==null?'city':'district-'+prefs.district;
  if(mode==='route')return 'route-'+shots[index].station;
  if(mode==='overview')return choice.startsWith('vista-')?choice:'vista-0';
  return 'model-'+index;
}
function refreshTour() {
  const menu=choices[view];
  for(const b of all('[data-tab]')){
    b.setAttribute('aria-pressed',String(b.dataset.tab===view));
    b.hidden=choices[b.dataset.tab].length===0;
  }
  paths.replaceChildren();
  for(const [key,name] of menu)paths.add(new Option(name,key));
  paths.value=keyFor(view);
  selectValue(paths);
  $('#choices').hidden=menu.length<2;
  $('#labels').hidden=view==='model';
  $('#labels').setAttribute('aria-pressed',String(!prefs.hide));
  $('#labels').title=$('#labels').ariaLabel=prefs.hide?'显示地名':'隐藏地名';
  icon($('#shift'),prefs.night?'sun':'moon',prefs.night?'日景':'夜景');
  icon($('#run'),orbit?'pause':view==='route'?'play':'rotate',orbit?'停止':view==='route'?'沿途漫游':'环绕');
  const s=shots[index], node=stops[s.station];
  const current=paths.selectedOptions[0]?.text;
  if (view==='overview') heading(city,roam.english?.toUpperCase());
  else if(view==='city')heading(prefs.district==null?city:current,prefs.district==null?'市域 · 区县':city);
  else if(view==='route')heading(node?.label,node?.labelEn?.toUpperCase());
  else heading(s.label,s.labelEn?.toUpperCase());
  if(prefs.hide)heading();
  const info=currentStory(), subject=currentSubject();
  $('#listen-area').hidden=!player.hasAttribute('data-area')||!Number.isInteger(info?.frame);
  $('#story').hidden=(!info && subject==null)||prefs.hide;
  write($('#story'),info?info.title+'　›':subject!=null?'近看'+(live.viewpoints?.[subject]||shots[subject].label)+'　›':'');
}
async function paintTour(id) {
  const s=shots[index];
  const k=clamp(Math.round(auto),s.first,s.last-1);
  const result=await window.cityDraw(index,k,{...prefs,time:performance.now()/1000,isCurrent:()=>id===generation});
  if(id!==generation)return;
  if(result?.pose) origin=result.pose;
  flight.hidden=true;
  stage.dataset.place=choice;
  stage.dataset.hits=JSON.stringify(hits.map(x=>[x.key,Math.round(x.x),Math.round(x.y),x.label]));
  stage.dataset.shot=index;
  stage.dataset.at=k;
}
async function render() {
  if(!ready||lostContexts.size)return;
  const f=getFrame();
  if(view==='film') {
    words(a.currentTime,f);
    if (currentFrame!==f || needsPaint) prepareAhead(shotIndex(f),a.currentTime);
  }
  if (busy || (!needsPaint && (view!=='film'||currentFrame===f)))return;
  const id=generation;
  busy=true;needsPaint=false;currentFrame=f;
  try {
    if(view==='film')await paintFilm(f,id);else await paintTour(id);
    if(id===generation) {
      clearTimeout(loading);
      if(!waitingForCity)message('');
      player.dataset.ready=view;
      if(!flight.hidden)primeCity();
    }
  } catch(e) {if(id===generation)fail(e);}
  finally{busy=false;}
}
const reduceMotion=matchMedia('(prefers-reduced-motion: reduce)');
let then,lastAmbient=0;
function tick(now) {
  const dt=Math.min(85,now-(then||now))/1000;then=now;
  if (!reader.open && !orbit && !document.hidden && !reduceMotion.matches && view!=='film' && view!=='city' &&
      (view==='overview'||modelFor(shots[index])==='street.glb') && now-lastAmbient>=1000/18) {
    lastAmbient=now;
    invalidate();
  }
  if(orbit&&!document.hidden){
    const s=shots[index];
    if(view==='route') {
      auto+=dt*fps*(live.arrivals?.47:.77);
      if(auto>=Math.min(s.last,live.arrivals?s.first+stops[s.station].frames:s.last)){
        const item=stops[s.station+1];
        if(item)show('route-'+(s.station+1),true);else stopMotion();
      }
    } else {
      prefs.yaw=(prefs.yaw||0)+dt*(view==='model'?.135:.079);
      if(view==='model' && s.animated)auto=s.first+(auto+dt*fps-s.first)%(s.last-s.first);
    }
    invalidate();
  }
  render();
  requestAnimationFrame(tick);
}
function stopMotion() {
  orbit=false;
  if(view!=='film')icon($('#run'),view==='route'?'play':'rotate',view==='route'?'沿途漫游':'环绕');
}
function setMode(mode) {
  const prior=view;
  view=mode;player.dataset.mode=mode==='film'?'film':'tour';stage.dataset.view=mode;
  if(mode==='film')player.removeAttribute('data-embedded');
  if(mode!=='city')player.removeAttribute('data-area');
  $('#extras').inert=$('.tour-bar').inert=mode!=='film';
  if(prior!==view)resize();
  player.removeAttribute('data-ready');
  syncReview();
}
function show(key,continueRun=false) {
  if(!ready){startState=key;return;}
  const [token,raw]=key.split('-'), n=Number(raw);
  if(token==='shot' && shots.some(s=>s.first===n))return show('frame-'+n);
  if(!continueRun) stopMotion();
  if(token==='frame'||token==='film'||!key) {
    const pos=token==='frame' && Number.isInteger(n)?n:null;
    setMode('film');
    if(pos!=null)seekFrame(pos);else next();
    return;
  }
  if(view==='film'){nextAudio=!a.paused; a.pause();}
  const old=view, oldPrefs=prefs;
  choice=key;
  prefs={hide:old!=='film'&&oldPrefs.hide,night:old!=='film'&&oldPrefs.night,manual:old!=='film'&&oldPrefs.manual};
  if(token==='city'||token==='district') {
    setMode('city');index=Math.max(skyIndex,routes[0]??0);
    if(!prefs.manual)prefs.night=false;
    prefs.view=0;
    if(groups[n])prefs.district=n;
  } else if(token==='route'&&routes[n]>=0) {
    setMode('route');index=routes[n];
    prefs.view=1;
    if (!prefs.manual) prefs.night=!!shots[index].night && !live.arrivals;
  } else if((token==='model'||token==='inspect'||token==='feature') && variants.includes(n)) {
    setMode('model');index=n;
    prefs.night=!!shots[n].night;
    if(token==='feature')prefs.feature=true;
  } else {
    setMode('overview');
    index=skyIndex<0?routes[0]:skyIndex;
    const which=token==='vista'&&vistaList[n]?n:0;
    choice='vista-'+which;
    prefs.overview=true;
    prefs.pose=vistaList[which].pose;
    prefs.focus=vistaList[which].focus;
    if(!prefs.manual)prefs.night=!!vistaList[which].dusk;
  }
  const s=shots[index];
  auto=view==='route'&&!continueRun?s.first+Math.max(0,stops[s.station].frames-1):s.first;
  origin=null;
  next();refreshTour();
  if(history.replaceState) {
    try {history.replaceState(null,'','#'+(choice==='vista-0'?'overview':choice));}catch{}
  }
}
// Keep the district map in the actual review frame. The audio position
// survives district-to-district jumps, including clicks on the map itself.
function selectArea(key) {
  if(!ready)return;
  player.toggleAttribute('data-area',true);
  player.toggleAttribute('data-embedded',true);
  show(key);
}
function seekFromReview(frame) {
  if(player.hasAttribute('data-area')){
    nextAudio=false;
    show('frame-'+frame);
    bookmark('frame-'+frame);
  } else seekFrame(frame);
}
function toggleFilm() {
  if(player.hasAttribute('data-area')){
    nextAudio=false;
    goBack();
  }
  toggle();
}
function changeStep(dir) {
  const i=paths.selectedIndex, length=paths.options.length;
  show(paths.options[(i+dir+length)%length].value);
}
function seekFrame(f){
  const target=(clamp(f,0,meta.durationInFrames-1)+.01)/fps;
  a.currentTime=Math.min(duration,target);clockFrame=-1;
  next();words(a.currentTime,getFrame());
}
function goBack() {
  const frame=getFrame();
  show('film');
  try{history.replaceState(null,'','#frame-'+frame);}catch{}
  if(nextAudio)play();
  nextAudio=false;
}
function cancelStart(){
  waitingForCity=false;
  message('');
  syncReview();
}
function play() {
  if(!ready||lostContexts.size)return;
  if(a.ended||getFrame()===meta.durationInFrames-1)seekFrame(0);
  if(cityWarmup && view==='film' && shots[shotIndex(getFrame())].relief) {
    waitingForCity=true;
    message('正在准备主城光影…');
    syncReview();
    return;
  }
  a.play().catch(e=>{
    if(e.name==='NotAllowedError') {syncReview();message('画面已就绪，点播放即可开始。');}
    else if(e.name!=='AbortError')fail(e);
  });
}
function toggle() {
  if(waitingForCity)return cancelStart();
  if(view==='film'){if(a.paused)play();else a.pause();syncReview();}
  else if(orbit)stopMotion();
  else {
    if(view==='route' && auto>=shots[index].first+stops[shots[index].station].frames-2) {
      if (live.arrivals) {
        const n=(shots[index].station+1)%stops.length;
        show('route-'+(n || (stops.length>1 ? 1 : 0)),true);
      } else auto=shots[index].first;
    }
    orbit=true;refreshTour();
  }
}
function setVolume(volume) {
  a.volume=volume;
  if(volume>0){lastVolume=volume;a.muted=false;}
  syncReview();
}
function mute() {
  if(a.muted||a.volume===0)setVolume(a.volume||lastVolume);
  else {a.muted=true;syncReview();}
}
function expandInPage(expanded) {
  screenBox.toggleAttribute('data-expanded',expanded);
  resize();
}
async function full() {
  if(screenBox.hasAttribute('data-expanded'))return expandInPage(false);
  const on=document.fullscreenElement||document.webkitFullscreenElement;
  if(on)return (document.exitFullscreen||document.webkitExitFullscreen)?.call(document);
  const enter=screenBox.requestFullscreen||screenBox.webkitRequestFullscreen;
  // Embedded browsers can expose the fullscreen API but deny its use.
  if(enter) {
    try {await enter.call(screenBox);return;} catch {}
  }
  expandInPage(true);
}
function reset() {
  stopMotion();
  const v=prefs; prefs={night:v.night,manual:v.manual,overview:v.overview,pose:v.pose,view:v.view,district:v.district,feature:v.feature,focus:v.focus};
  refreshTour();invalidate();
}
function bookmark(key) {
  try {history.replaceState(null,'','#'+key);}catch{}
}
function visit(key) {
  nextAudio=false;
  if(key==='film')key='frame-0';
  show(key);
  if(key.startsWith('frame-')){
    bookmark(key);
    play();
  }
}
const openReader=live.reader?liveReader(reader,asset,visit):null;
function read(name) {
  if(!ready || !openReader)return;
  if(waitingForCity)cancelStart();
  a.pause(); stopMotion();
  bookmark(!name||name==='top'?'guide':name);
  openReader(name).catch(e=>{reader.close();fail(e);});
}
if(openReader) {
  $('#guide').hidden=$('#book').hidden=false;
  $('#guide').onclick=$('#book').onclick=()=>read();
  reader.onclose=()=>{
    bookmark(view==='film'?'frame-'+getFrame():keyFor(view));
  };
}
function jump(){
  const key=location.hash.slice(1)||'film';
  if(openReader && /^(guide|people|chapters|sources|scenes)$/.test(key)){
    read(key==='guide'?'top':key);
    return;
  }
  if(reader.open)reader.close();
  show(key);
}
a.onplay=()=>{if(!status.classList.contains('error'))message('');syncReview();};
a.onpause=a.onended=a.onvolumechange=()=>syncReview();
paths.onchange=()=>{show(paths.value);paths.blur();};
function embedTour() {
  player.toggleAttribute('data-embedded',screenBox.clientWidth>=860 && innerWidth>innerHeight);
}
function examine(which,drag) {
  const f=getFrame(), i=shotIndex(f), s=shots[i];
  if(!s.roam||view!=='film'||f>=s.last)return;
  const detail=variants.includes(i)?i:live.details?.[s.station]??variants[0];
  const route='route-'+(s.station??0);
  const views=['city',route,detail==null?route:'model-'+detail];
  const here=s.region?(s.district==null?'city':'district-'+s.district):variants.includes(i)?'model-'+i:s.role==='overview'?'overview':route;
  const key=views[which]??here;
  embedTour();show(key);
  if(which==null && view!=='city'){
    index=i;auto=f;
    delete prefs.pose;delete prefs.focus;delete prefs.view;
    prefs.night=!!s.night;
    refreshTour();
  }
  if(drag)Object.assign(prefs,drag);
}
inspect.onclick=()=>examine();
$('[data-start-tour]').onclick=()=>{
  if(!ready)return;
  embedTour();show('route-0',true);orbit=true;refreshTour();
};
$('#explore').onclick=e=>{e.preventDefault();show('overview');};
function welcome(){
  if(ready && !busy && !lostContexts.size && view==='film' && a.paused && !document.hidden)
    warmModel('street.glb').catch(()=>{});
}
$('#explore').onpointerenter=welcome;
$('#back-film').onclick=goBack;
$('#listen-area').onclick=()=>{
  const story=currentStory();
  if(Number.isInteger(story?.frame))visit('frame-'+story.frame);
};
$('#next').onclick=()=>changeStep(1);$('#prev').onclick=()=>changeStep(-1);
playButton.onclick=$('#run').onclick=toggle;
$('#exit-expanded').onclick=$('#tour-full').onclick=full;
$('#labels').onclick=()=>{prefs.hide=!prefs.hide;refreshTour();invalidate();};
$('#shift').onclick=()=>{prefs.night=!prefs.night;prefs.manual=true;refreshTour();invalidate();};
$('#reset-view').onclick=reset;
$('#subtitles').onclick=()=>{
  const modes=['both','zh','en','none'];
  const i=(modes.indexOf(cc.dataset.lang||'both')+1)%4;
  cc.dataset.lang=modes[i];
  write($('#subtitles'),['中英','中文','EN','字幕关'][i]);
  $('#subtitles').title=['中英字幕','中文字幕','英文字幕','字幕关闭'][i];
};
function currentStory(){
  return view==='city' && live.districtStories?.[groups[prefs.district]?.id];
}
function currentSubject(){
  return view==='route'?live.details?.[shots[index].station]:null;
}
function detailNote(){
  const dialog=$('#credits');
  const model=view==='model';
  const shot=shots[index];
  const info=currentStory();
  dialog.querySelector('h2').textContent=info?.title||label.textContent||city;
  dialog.querySelector('p').textContent=info?.body||(model?shot.credit:live.credit)||roam.attribution||map.attribution;
  dialog.querySelector('div').textContent=info?live.credit||map.attribution:'拖动画面旋转，使用滚轮或双指缩放。按 R 复位，按空格开始或暂停，按 Esc 返回影片。';
  dialog.querySelector('footer').hidden=!info;
  if(info){
    const source=dialog.querySelector('a'), listen=dialog.querySelector('footer button');
    source.href=info.url;
    source.textContent=info.source+' ↗';
    listen.hidden=!Number.isInteger(info.frame);
    listen.onclick=()=>{dialog.close();visit('frame-'+info.frame);};
  }
  dialog.showModal();
}
$('#story').onpointerdown=$('#story').onpointerup=e=>e.stopPropagation();
$('#details').onclick=detailNote;
$('#story').onclick=()=>currentSubject()==null?detailNote():show('model-'+currentSubject());
$('#close-credits').onclick=()=>$('#credits').close();
for(const b of all('[data-tab]'))b.onclick=()=>show(({overview:'overview',city:'city',route:'route-0',model:choices.model[0]?.[0]})[b.dataset.tab]);
addEventListener('hashchange',jump);
addEventListener('keydown',e=>{
  if(e.altKey||e.metaKey||e.ctrlKey||e.target.matches('select,input,textarea,summary')||$('#credits').open||reader.open)return;
  if(e.key==='Escape' && screenBox.hasAttribute('data-expanded'))return expandInPage(false);
  if(e.target.matches('button,a') && (view==='film'||e.code==='Space'))return;
  if(e.code==='Space'){e.preventDefault();if(player.hasAttribute('data-area'))toggleFilm();else toggle();}
  else if(e.key==='Escape'&&view!=='film')goBack();
  else if(e.key==='r'&&view!=='film')reset();
  else if(e.key==='m')mute();
  else if(e.key==='f')full();
  else if(['ArrowLeft','ArrowRight'].includes(e.key)){
    e.preventDefault();const sign=e.key==='ArrowRight'?1:-1;
    if(view==='film'||player.hasAttribute('data-area'))seekFromReview(getFrame()+sign*fps);
    else changeStep(sign);
  }
});
const points=new Map();
function coords(e) {
  const box=stage.getBoundingClientRect();
  return [2*(e.clientX-box.x)/box.width-1,1-2*(e.clientY-box.y)/box.height];
}
function snapshot() {
  if(points.size===0)return;
  const [a,b]=[...points.values()];
  const mid=b?[(a[0]+b[0])/2,(a[1]+b[1])/2]:a;
  const distance=b?Math.hypot((a[0]-b[0])*stage.clientWidth/stage.clientHeight,a[1]-b[1]):0;
  return {mid,distance};
}
let moved=false, drag;
function zoom(ratio,at,to=at) {
  if(view==='film')return;
  stopMotion();
  const q=prefs.zoom||1;
  prefs.zoom=clamp(q*ratio,view==='city'?.41:view==='overview'?.16:.28,view==='city'?1.25:view==='overview'?3.4:3.7);
  if(view==='model'&&origin) {
    const delta=focusOffset(origin,focusDepth(at,origin[5]),prefs.zoom/q,at,to);
    prefs.pan=delta.map((n,i)=>n+(prefs.pan?.[i]||0));
  }
  invalidate();
}
stage.onwheel=e=>{if(view!=='film'){e.preventDefault();zoom(Math.exp(clamp(e.deltaY,-120,120)*.00196),coords(e));}};
stage.onpointerdown=e=>{
  if(e.button!==0 && (view==='film'||e.button!==2))return;
  stage.setPointerCapture(e.pointerId);
  points.set(e.pointerId,coords(e));stack=snapshot();
  moved=points.size>1||e.button!==0;
  drag=view==='film'&&e.isPrimary&&screenBox.hasAttribute('data-orbit')?[e.clientX,e.clientY]:null;
  if(view!=='film')stopMotion();
};
stage.onpointermove=e=>{
  if(!points.has(e.pointerId))return;
  points.set(e.pointerId,coords(e));
  const current=snapshot(), dx=current.mid[0]-stack.mid[0],dy=current.mid[1]-stack.mid[1];
  if(!moved&&Math.abs(dx)+Math.abs(dy)<.009)return;
  moved=true;
  if(view!=='film'){
    if(points.size>1&&current.distance>.003&&stack.distance>.003)zoom(stack.distance/current.distance,stack.mid,current.mid);
    else if((e.buttons===2||e.shiftKey)&&origin) {
      if(view!=='city') {
        const delta=focusOffset(origin,origin[5],1,stack.mid,current.mid);
        prefs.pan=delta.map((n,i)=>n+(prefs.pan?.[i]||0));
      }
    } else {
      prefs.yaw=(prefs.yaw||0)-dx*1.69;
      const pitch=origin?.[4]||.37;
      prefs.pitch=(prefs.pitch||0)+clamp(-dy*.94,(view==='overview'?.09:view==='model'?-.76:.17)-pitch,1.43-pitch);
    }
    invalidate();
  }
  stack=current;
};
stage.onpointerup=stage.onpointercancel=e=>{
  if(!points.delete(e.pointerId))return;
  stack=snapshot();
  if(e.button!==0||e.type==='pointercancel'||points.size)return;
  if(view==='film'&&drag) {
    const dx=drag[0]-e.clientX, dy=e.clientY-drag[1], w=stage.clientWidth;
    drag=null;
    if(Math.hypot(dx,dy)>=6)return examine(null,{yaw:dx*5/w,pitch:dy*4/w});
  }
  if(moved)return;
  if(view==='film')return toggle();
  const [u,v]=coords(e), x=(u+1)*640, y=360-v*640*stage.clientHeight/stage.clientWidth;
  const hit=hits.find(q=>Math.abs(q.x-x)<q.w/2+7&&Math.abs(q.y-y)<q.h/2+7);
  if(hit)show(hit.key);
  else if(view==='city' && overlay.municipal && !prefs.hide) {
    const id=generation;
    overlay.municipal.hit(u,v).then(i=>{
      if(id===generation)show(i<0||prefs.district===i?'city':'district-'+i);
    });
  }
};
stage.onlostpointercapture=e=>{
  if(points.delete(e.pointerId)) {moved=true;stack=snapshot();}
};
stage.oncontextmenu=e=>{if(view!=='film')e.preventDefault();};

async function startup() {
  resize();
  const audioBytes=await asset('audio');
  const loaded=new Promise((resolve,reject)=>{
    a.onloadedmetadata=resolve;
    a.onerror=()=>reject(Error('离线声音解码失败'));
  });
  a.src=URL.createObjectURL(new Blob([audioBytes],{type:'audio/wav'}));
  await loaded;
  ready=true;
  if(startState)show(startState);else jump();
  if(matchMedia('(pointer:fine)').matches && navigator.deviceMemory!==2)setTimeout(welcome,1300);
  requestAnimationFrame(tick);
}
if (__CITY_EXPORT__) {
  // A dedicated export page has no audio timer, resizing or UI playback loop.
  overlay.resize(1920,16/9);
  window.cityFilm = filmEncoder(doc, async f=>{
    if (lostContexts.size) throw Error('三维绘制中断');
    words(f/fps,f);
    await paintFilm(f,generation);
    if (stage.dataset.at!==String(f) || lostContexts.size) throw Error('三维帧未就绪 '+f);
  });
} else startup().catch(fail);
