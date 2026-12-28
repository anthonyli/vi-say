// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import React, {useLayoutEffect, useRef} from 'react';
import {AbsoluteFill, Freeze, Html5Audio, Html5Video, Img, OffthreadVideo, Sequence,
  staticFile, useCurrentFrame, useRemotionEnvironment} from 'remotion';
import {captionAtTime, captionSegments} from '../remotion/effects/captions.mjs';
import {transitionStyle} from '../remotion/cartoon-motion.mjs';
import {glTransitionPreset} from '../remotion/gl-transitions.mjs';
import GLScenePair from '../remotion/src/gl-transition.jsx';
import './city-map.js';
import {ParticleArrival, TransferPanorama} from './city-motion.jsx';
import {DistrictAtlas} from './district-atlas.jsx';
import {NationalMap} from './national-map.jsx';
import {ReliefFlight} from './relief-flight.jsx';
import {Starlight} from './starlight.jsx';
import {CityRoute} from './route-bubble.jsx';
import {routeInk} from './route-palette.js';
globalThis.viSayRouteInk = routeInk;

const full = {width:'100%',height:'100%',display:'block'};
const shadow = '0 1px 4px #111';
function media(name, rendering) {
  return rendering ? staticFile('media/'+name) : new URL('media/'+name, window.location.href).href;
}
function CityMap({config, shot, elapsed, duration}) {
  const canvas = useRef(null), draw = useRef(null);
  useLayoutEffect(() => { draw.current = globalThis.createCityMap(canvas.current, {...config, attribution:''}); }, [config]);
  useLayoutEffect(() => { draw.current({...shot.map, time:elapsed, duration}); }, [elapsed, shot, duration]);
  return <canvas ref={canvas} width={1280} height={720} style={full}/>;
}
function Shot({shot, map, fps, hideLabel=false}) {
  const elapsed = useCurrentFrame()/fps;
  const {isRendering} = useRemotionEnvironment();
  const Video = isRendering ? OffthreadVideo : Html5Video;
  const duration = (shot.end-shot.start)*(shot.particleColors ? .74 : 1);
  // Let the title clear before the traveller leaves the previous city.
  const flightTime = shot.starlight ? Math.max(0, elapsed-duration*.16) : elapsed;
  const flight = shot.starlight ? duration*.36 : shot.particleColors ? (shot.end-shot.start)*.68 : duration;
  const style = {...full, objectFit:shot.fit};
  // A preview may reuse a silent take while the new narration is being timed.
  const takeRate = shot.roam && shot.sourceFrames ? shot.sourceFrames/(shot.last-shot.first) : 1;
  const fraction=Math.min(1,Math.max(0,elapsed/(shot.end-shot.start)));
  const travel=shot.pictureEffect==='pan-in'?fraction:1-fraction;
  const motion=shot.fit==='cover'
    ? 'scale('+(1.035+.055*travel)+') translateX('+((travel-.5)*1.8)+'%)'
    : 'translateX('+((travel-.5)*1.6)+'%) scale('+(.935+.045*travel)+')';
  return <AbsoluteFill style={{background:routeInk.local.ground,overflow:'hidden'}}>
    {shot.roam && !isRendering && <Img src={media(shot.file+'.jpg',false)} style={{...full,position:'absolute'}}/>}
    {shot.introFile ? <Video muted src={media(shot.introFile,isRendering)} style={full}/> :
      shot.relief ? <ReliefFlight map={map} style={shot.relief}
        progress={elapsed*fps / Math.max(1,(shot.last??Math.ceil(shot.end*fps))-(shot.first??Math.ceil(shot.start*fps))-1)}/> :
      shot.national3d ? <NationalMap map={map} elapsed={flightTime} duration={flight}/> :
      shot.kind === 'map' ? <CityMap config={map} shot={shot} elapsed={flightTime} duration={flight}/> :
      shot.kind === 'video' ? <Video muted playbackRate={takeRate} {...(isRendering?{}:{pauseWhenBuffering:true})} src={media(shot.file,isRendering)} trimBefore={Math.round(shot.offset*fps)} style={shot.roam?{...style,position:'absolute'}:style}/> :
      <Img data-photo-motion={shot.pictureEffect} src={media(shot.file,isRendering)} style={{...style,transform:motion}}/>}
    {shot.starlight && <Starlight layout={shot.starlight} elapsed={elapsed} duration={duration}
      city={map.series.at(-1)} asset={name=>media(name,isRendering)}/>}
    {!hideLabel && !shot.relief && !shot.roam && (!shot.starlight || elapsed<duration*.42) &&
      <div style={{position:'absolute',top:34,left:46,fontSize:25,textShadow:shadow}}>{shot.label}</div>}
  </AbsoluteFill>;
}

function Junction({shot, prior, map, fps}) {
  const frame = useCurrentFrame();
  const {isRendering} = useRemotionEnvironment();
  const after = <Shot shot={shot} map={map} fps={fps}/>;
  const frames = shot.transitionFrames ?? Math.min(Math.ceil(shot.end*fps)-Math.ceil(shot.start*fps),
    Math.max(1,Math.round((shot.transition==='door' ? .46 : .65)*fps)));
  if (!prior || shot.transition==='cut' || frame>=frames) return after;
  if (shot.transitionClip) {
    const Video = isRendering ? OffthreadVideo : Html5Video;
    return <Video data-city-transition-clip={shot.transitionClip} muted src={media(shot.transitionClip,isRendering)} style={full}/>;
  }
  const last = Math.ceil(prior.end*fps)-Math.ceil(prior.start*fps)-1;
  const before = <Freeze frame={last}><Shot shot={prior} map={map} fps={fps}/></Freeze>;
  if (glTransitionPreset(shot.transition)) {
    return <GLScenePair before={before} after={after} frames={frames} name={shot.transition}/>;
  }
  const progress = frame / Math.max(1,frames-1);
  let effect;
  if (shot.transition==='door') effect = {clipPath:'inset(0 '+(50*(1-progress))+'%)'};
  else if (shot.transition==='dissolve') effect = {opacity:progress};
  else effect = transitionStyle(shot.transition,progress);
  return <><AbsoluteFill data-city-before="">{before}</AbsoluteFill><AbsoluteFill data-city-effect={shot.transition} style={effect}>{after}</AbsoluteFill></>;
}

// Key layers by shot for their entire lifetime, including the preload and outgoing frames.
function SceneTrack({shots,index,map,fps,frame}) {
  return shots.map((shot,k)=>{
    const from=shot.first??Math.ceil(shot.start*fps), end=shot.last??Math.ceil(shot.end*fps);
    const next=shots[k+1];
    const soft=s=>s && ['dissolve','feather'].includes(s.transition);
    const span=s=>Math.min(Math.max(2,Math.round(.9*fps)),Math.ceil(s.end*fps)-Math.ceil(s.start*fps));
    const incoming=k===index, outgoing=k===index-1 && soft(next) && frame<end+span(next);
    const preload=k===index+1 && from-frame<=fps;
    if(!incoming && !outgoing && !preload)return null;
    const t=Math.min(1,Math.max(0,(frame-from)/Math.max(1,span(shot)-1)));
    const progress=t*t*(3-2*t), edge=-30+160*progress;
    const mask='linear-gradient(to right,black '+(edge-30)+'%,transparent '+(edge+30)+'%)';
    const style=preload?{opacity:0}:incoming && k && soft(shot) && progress<1
      ? shot.transition==='feather'?{maskImage:mask}:{opacity:progress}:{};
    return <Sequence key={k} from={from} premountFor={fps}>
      <AbsoluteFill style={style} data-city-layer={k} data-blend={incoming && soft(shot)?progress:undefined}>
        {soft(shot)||outgoing||preload||!k||shot.transition==='cut'
          ? <Freeze active={outgoing && shot.kind==='video'} frame={end-from-1}><Shot shot={shot} map={map} fps={fps}/></Freeze>
          : <Junction shot={shot} prior={shots[k-1]} map={map} fps={fps}/>}
      </AbsoluteFill>
    </Sequence>;
  });
}

function FilmCredits({credits, time, rendering}) {
  const elapsed = time - credits.start;
  const length = credits.secondsPerCard;
  const dissolve = credits.dissolve ?? .65;
  const Video = rendering ? OffthreadVideo : Html5Video;
  return <AbsoluteFill data-city-credits="" style={{background:'#101617',overflow:'hidden'}}>
    {credits.cards.map((card, i) => {
      const local = elapsed - i * length;
      if (local < 0 || local >= length + dissolve) return null;
      const progress = Math.min(1, local / (length + dissolve));
      const opacity = i === 0 ? 1 : Math.min(1, local / dissolve);
      return <AbsoluteFill key={i} data-city-credit-card={i} style={{opacity}}>
        {card.video ? <Sequence from={card.first} durationInFrames={card.frames}>
          <Video muted src={media(card.video,rendering)} style={{...full,objectFit:'cover'}}
            {...(rendering ? {} : {pauseWhenBuffering:true,poster:media(card.file,false)})}/>
        </Sequence> : <Img src={media(card.file,rendering)} style={{...full,objectFit:'cover',
          transform:'scale('+(1.025+.045*progress)+')',filter:'saturate(.86)'}}/>}
        <AbsoluteFill style={{background:credits.roll?'rgba(4,13,19,.72)':'linear-gradient(0deg,rgba(9,14,16,.91),rgba(9,14,16,.53) 27%,transparent 65%)'}}/>
        {!credits.roll && <div data-city-credit-text="" style={{position:'absolute',left:80,right:72,bottom:77,color:'#fff8e9'}}>
          <div style={{fontSize:23,letterSpacing:5,fontWeight:600,color:'#f6cf93',marginBottom:12}}>{card.role}</div>
          <div style={{fontFamily:'"Songti SC","Noto Serif CJK SC",serif',fontWeight:600,fontSize:37,lineHeight:1.35}}>{card.source}</div>
        </div>}
      </AbsoluteFill>;
    })}
    {credits.roll && <div data-credit-roll="" style={{position:'absolute',top:0,left:75,right:75,textAlign:'center',
      transform:'translateY('+(720-elapsed*(credits.speed??68))+'px)',color:'#f3f5f4',textShadow:'0 2px 8px #071118'}}>
      <div style={{height:76,fontSize:24,letterSpacing:7,color:'#c8ddd9'}}>素材出处</div>
      {credits.cards.map((card,i)=><div key={i} data-credit-row={i} style={{height:160}}>
        <div style={{fontSize:23,letterSpacing:4,color:'#add5ce',marginBottom:13}}>{card.role}</div>
        <div style={{fontFamily:'"Songti SC","Noto Serif CJK SC",serif',fontSize:38,lineHeight:1.4,fontWeight:600}}>{card.source}</div>
      </div>)}
    </div>}
  </AbsoluteFill>;
}

function FullPhoto({shot, prior, time, rendering}) {
  const entering = shot?.presentation === 'full-photo';
  const previous = prior?.presentation === 'full-photo';
  if (!entering && !previous) return null;
  const progress = Math.max(0,Math.min(1,(time-shot.start)/.85));
  const fade = progress*progress*(3-2*progress);
  if (!entering && fade===1) return null;
  const pictures = [previous && fade<1 && prior, entering && shot].filter(Boolean);
  return <AbsoluteFill data-full-photo="" style={{opacity:entering?1:1-fade}}>
    {pictures.map(photo=><Img key={photo.file} src={media(photo.file,rendering)} data-full-photo-file={photo.file}
      style={{...full,position:'absolute',objectFit:'cover',opacity:previous && entering && photo===shot ? fade : 1,
        transform:'scale('+(1+.018*Math.max(0,Math.min(1,(time-photo.start)/(photo.end-photo.start))))+')'}}/>)}
  </AbsoluteFill>;
}

function captionLine(text, keywords) {
  return captionSegments(text, {keywords, stripPunctuation:false}).map((part, i) =>
    part.highlight ? <span key={i} data-city-keyword="" style={{color:'#ffe18c'}}>{part.text}</span> : part.text
  );
}

function CityFilm({shots, captions, map, fps, routeStops, roam, districtAtlas, reveals=[], credits, imagesOnly=false}) {
  const frame = useCurrentFrame(), time = frame/fps;
  const {isRendering} = useRemotionEnvironment();
  const index = shots.findIndex(s => frame < (s.last??Math.ceil(s.end*fps)));
  const shot = shots[index];
  const opening=shots[0];
  const introEnd=roam ? 0 : opening.introEnd ?? 0;
  const blendSeconds=Math.min(.44,Math.max(0,introEnd-opening.end));
  const showTrack=time>=introEnd-blendSeconds;
  const Video=isRendering ? OffthreadVideo : Html5Video;
  const particleStart=opening.end*.74;
  const particleProgress=(time-particleStart)/(opening.end-particleStart);
  const onRoute = !!(!roam && shot && routeStops?.length && time >= routeStops[0].start);
  const cue = captionAtTime(captions,time);
  const group = reveals.find(g => time>=g.start && time<g.end);
  const showCredits = !imagesOnly && credits && time>=credits.start;
  const district = districtAtlas && time < districtAtlas.end && districtAtlas.entries.findLast(row=>row.start<=time);
  const landing = onRoute && index===1 && opening.starlight && routeStops[0].stableRoute && !district
    ? Math.min(1,(time-opening.end)/Math.min(.62,routeStops[0].flightSeconds)) : 1;
  return <AbsoluteFill style={{background:routeInk.local.ground,color:'white',overflow:'hidden',fontFamily:'system-ui,sans-serif'}}>
    {!imagesOnly && <Html5Audio pauseWhenBuffering src={media('narration.wav',isRendering)}/>}
    {showTrack && onRoute && !district && !showCredits && shot.presentation!=='full-photo' && <CityRoute time={time} stops={routeStops} fps={fps} shot={shot} prior={shots[index-1]} shots={shots} index={index} rendering={isRendering} media={media} Shot={Shot} map={map} districtAtlas={districtAtlas} credits={credits}/>}
    {showTrack && shot && !onRoute && !showCredits && <SceneTrack shots={shots} index={index} frame={frame} map={map} fps={fps}/>}
    {time<introEnd && <Video data-city-approved-intro="" muted src={media(opening.introFile,isRendering)}
      style={{...full,position:'absolute',opacity:blendSeconds ? Math.min(1,(introEnd-time)/blendSeconds) : 1}}/>}
    {opening.particleColors && particleProgress>0 && particleProgress<1 &&
      <AbsoluteFill style={{background:'rgba(4,17,28,'+Math.min(.93,particleProgress*2)+')'}}>
        <ParticleArrival colors={opening.particleColors} progress={particleProgress}/>
        <Img src={media(opening.particleFile,isRendering)} style={{...full,objectFit:'cover',
          position:'absolute',opacity:Math.min(1,Math.max(0,(particleProgress-.78)/.21))}}/>
      </AbsoluteFill>}
    {showTrack && onRoute && !district && time>=introEnd && !showCredits && <TransferPanorama stops={routeStops} time={time} map={map} media={media} rendering={isRendering}/>}
    {showTrack && onRoute && !district && !showCredits && <FullPhoto shot={shot} prior={shots[index-1]} time={time} rendering={isRendering}/>}
    {landing<1 && <AbsoluteFill style={{opacity:1-landing*landing*(3-2*landing),transform:'scale('+(1+.085*landing)+')'}}>
      {opening.particleFile
        ? <Img src={media(opening.particleFile,isRendering)} style={{...full,objectFit:'cover'}}/>
        : <Starlight layout={opening.starlight} elapsed={opening.end} duration={opening.end}
            city={map.series.at(-1)} asset={name=>media(name,isRendering)}/>}
    </AbsoluteFill>}
    {district && <DistrictAtlas atlas={districtAtlas} row={district} map={map} media={media} rendering={isRendering}/>}
    {!imagesOnly && group?.style === 'place-name' && !showCredits && <>
      {shot.kind !== 'map' && <AbsoluteFill style={{background:shot.roam?'linear-gradient(90deg,rgba(7,23,43,.78),transparent 35%)':'linear-gradient(90deg,rgba(25,17,11,.68),transparent 62%)'}}/>}
      <div data-city-reveal="" style={{position:'absolute',...(shot.kind === 'map' ? {right:72,bottom:150,textAlign:'right'} : {left:76,top:222}),
        color:'#fff9ef',textShadow:'0 2px 6px #261b16, 0 1px 2px #221b16'}}>
        {group.title && <div style={{fontSize:25,fontWeight:600,letterSpacing:2}}>{group.title}</div>}
        <div style={{fontFamily:'"Songti SC","Noto Serif CJK SC",serif',fontSize:62,lineHeight:1.45,fontWeight:700}}>
          {group.items.filter(item => time >= item.at).at(-1)?.text}
        </div>
      </div>
    </>}
    {!imagesOnly && group && group.style !== 'place-name' && !showCredits && <div data-city-reveal="" style={{position:'absolute',left:46,top:90,maxWidth:'90%',
      padding:'18px 30px',background:'rgba(15,40,40,.91)',fontSize:32}}>
      <div style={{color:'#ecd5a7',fontSize:23}}>{group.title}</div>
      {group.items.filter(item => time>=item.at).slice(-4).map(item => <div key={item.at}>{item.text}</div>)}
    </div>}
    {!imagesOnly && cue && <div data-caption="" style={{position:'absolute',left:48,right:48,bottom:28,textAlign:'center',
      paintOrder:'stroke fill',WebkitTextStroke:'2.6px #142020',textShadow:shadow,fontWeight:650}}>
      <div lang="zh-CN" style={{fontSize:33,lineHeight:1.35}}>{captionLine(cue.text, cue.keywords)}</div>
      <div lang="en" style={{fontSize:24,lineHeight:1.25}}>{captionLine(cue.en, cue.keywordsEn)}</div>
    </div>}
    {showCredits && (credits.cards ? <FilmCredits credits={credits} time={time} rendering={isRendering}/> :
      <AbsoluteFill data-city-credits="" style={{justifyContent:'center',padding:'0 90px',boxSizing:'border-box'}}>
      <h2 style={{fontSize:44,color:'#ecd5a7'}}>素材出处</h2>
      {credits.lines.map((line,i) => <div key={i} style={{fontSize:29,lineHeight:1.55}}>{line}</div>)}
    </AbsoluteFill>)}
  </AbsoluteFill>;
}
export default function content({props}) {
  return {component:CityFilm,inputProps:props,captions:props.captions,title:props.title,
    meta:{width:1280,height:720,fps:props.fps,durationInFrames:Math.ceil(props.duration*props.fps)}};
}
