// Copyright 2026 Anthony Li
// SPDX-License-Identifier: Apache-2.0

import React, {memo} from 'react';
import {firstCaptionFrame} from '../effects/captions.mjs';

function clock(frames, fps) {
  const seconds = Math.max(0, Math.round(frames / fps));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

function secondsLabel(seconds) {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

// Both review backends use these controls. A transport position is a frame,
// never a time rounded to the nearest displayed second.
export function ReviewTimeline({inputProps, meta, captions, frame, current, cue, playing, playLabel, districts,
  volume, muted, soundOff, silent, tour, toggle, toggleSound, seekTo, onVolumeChange, onFullscreen}) {
  const {roam, routeStops:stops} = inputProps;
  return <>
    <div className="transport" inert={tour?true:undefined}>
      <button type="button" onClick={toggle}>{playing ? '暂停' : playLabel}</button>
      <span className="time">{clock(frame, meta.fps)} / {clock(meta.durationInFrames, meta.fps)}</span>
      <input aria-label="进度" type="range" min={0} max={Math.max(0, meta.durationInFrames - 1)} value={Math.min(frame, Math.max(0, meta.durationInFrames - 1))}
        onChange={event => seekTo(Number(event.target.value))}/>
      {!silent && <>
        <button type="button" onClick={toggleSound}>{soundOff ? '打开声音' : '静音'}</button>
        <input aria-label="音量" type="range" min={0} max={1} step={0.05} value={muted ? 0 : volume}
          onChange={event => onVolumeChange(Number(event.target.value))}/>
      </>}
      <button type="button" onClick={onFullscreen}>全屏</button>
    </div>
    {!!inputProps.routeStops?.length && <nav className="city-stops" inert={tour?true:undefined} aria-label="城内地点">
      {inputProps.districtAtlas && <button type="button" onClick={()=>seekTo(Math.ceil(inputProps.districtAtlas.entries[0].start*meta.fps))}>区县市地图</button>}
      {inputProps.credits?.roll && <button type="button" onClick={()=>seekTo(Math.ceil(inputProps.credits.start*meta.fps))}>片尾出处</button>}
      {inputProps.routeStops.map(stop=>{
        const arrival=Math.max(inputProps.shots[0].introEnd ?? 0,stop.start+stop.flightSeconds+.4);
        const target=roam?stop.first:Math.min(Math.ceil(stop.end*meta.fps)-1,Math.ceil(arrival*meta.fps));
        return <button aria-current={roam&&current?.station===stops.indexOf(stop)?"step":undefined} key={stop.start} type="button" onClick={()=>seekTo(target)}>{stop.label}</button>;
      })}
    </nav>}
    {districts?.items.length > 0 && <nav className="district-switch" aria-label="区域切换" inert={tour?true:undefined}>
      <span>区域</span>
      {districts.items.map(([key,name]) => <button type="button" key={key}
        aria-pressed={districts.active===key} onClick={()=>districts.select(key)}>{name}</button>)}
    </nav>}
    <CaptionNavigation captions={captions} meta={meta} cue={cue} seekTo={seekTo} tour={tour}/>
  </>;
}

// Rebuild the list when the active cue changes, not on every animation frame.
const CaptionNavigation = memo(function CaptionNavigation({captions, meta, cue, seekTo, tour}) {
  return captions.length ? <details inert={tour?true:undefined} open><summary>字幕导航</summary><ol className="cues">
      {captions.map((item, index) => {
        const target = firstCaptionFrame(item, meta.fps, meta.durationInFrames);
        return <li key={index} className={item === cue ? 'active' : undefined}>
          <button type="button" disabled={target === null} aria-current={item === cue ? 'time' : undefined} onClick={() => seekTo(target)}>
            <span>{secondsLabel(item.start)}</span>
            {item.text}
            {target === null && <small>无可显示帧</small>}
          </button>
        </li>;
      })}
    </ol></details> : null;
});
