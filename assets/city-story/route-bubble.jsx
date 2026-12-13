import {StableRoute} from './stable-route.jsx';
import {RouteOverview, CityPhotoInk, cityPhotoReveal} from './city-motion.jsx';
import { routeInk } from './route-palette.js';
import React from 'react';
import { AbsoluteFill, Img, Html5Video, OffthreadVideo, Sequence } from 'remotion';

const all = { width: '100%', height: '100%', display: 'block' };
const ease = (v) => {
  const t = Math.max(0, Math.min(1, v));
  return t * t * (3 - 2 * t);
};
const tagStyle = {
  position: 'absolute',
  top: 17,
  left: 18,
  padding: '6px 12px',
  borderRadius: 3,
  background: routeInk.local.ground + 'c9',
  color: routeInk.local.label,
  fontSize: 20,
  lineHeight: 1.27,
  letterSpacing: 0.4,
};
// Fit the mini-map to this itinerary; every visited stop remains visible.
function Trail({ idx, stops }) {
  const lon = stops.map((s) => s.lon),
    lat = stops.map((s) => s.lat);
  const leftLon = Math.min(...lon),
    topLat = Math.max(...lat);
  const dx = Math.max(...lon) - leftLon,
    dy = topLat - Math.min(...lat);
  const scaleGeo = Math.min(245 / Math.max(0.00001, dx), 104 / Math.max(0.00001, dy));
  const miniPoints = stops.map((s) => [
    18 + (s.lon - leftLon) * scaleGeo,
    16 + (topLat - s.lat) * scaleGeo,
  ]);
  const pts = miniPoints.slice(0, idx + 1);
  const xs = pts.map((p) => p[0]),
    ys = pts.map((p) => p[1]);
  const spanX = Math.max(...xs) - Math.min(...xs),
    spanY = Math.max(...ys) - Math.min(...ys);
  const width = Math.min(281, Math.max(37, spanX * 1.22, spanY * 2.6)),
    height = (width * 136) / 281;
  const left = Math.max(0, Math.min(281 - width, (Math.min(...xs) + Math.max(...xs) - width) / 2));
  const top = Math.max(0, Math.min(136 - height, (Math.min(...ys) + Math.max(...ys) - height) / 2));
  const scale = width / 281;
  const previous = stops[idx - 1].shortLabel || stops[idx - 1].label;
  const [px, py] = [(pts[idx - 1][0] - left) / scale, (pts[idx - 1][1] - top) / scale];
  const tagWidth = Math.min(150, 14 + previous.length * 15),
    tagX = Math.max(3, Math.min(276 - tagWidth, px + (px > 150 ? -tagWidth - 8 : 8))),
    tagY = Math.max(1, Math.min(82, py - 24));
  return (
    <div
      data-trail={idx + 1}
      style={{
        position: 'absolute',
        top: 450,
        left: 38,
        width: 281,
        height: 136,
        border: '1px solid ' + routeInk.local.boundary,
        borderRadius: 8,
        overflow: 'hidden',
        background: routeInk.local.ground,
        boxShadow: '0 3px 14px #02091c88',
      }}
    >
      <svg
        viewBox={[left, top, width, height].join(' ')}
        style={{ position: 'absolute', inset: 0, width: '100%', height: '100%' }}
      >
        <rect width="281" height="136" fill={routeInk.local.water} />
        <polyline
          points={pts.map((p) => p.join(',')).join(' ')}
          fill="none"
          stroke={routeInk.history}
          strokeWidth={2.3 * scale}
        />
        {pts.map(([x, y], i) => (
          <circle
            key={i}
            cx={x}
            cy={y}
            r={(i === idx ? 5.2 : 3.3) * scale}
            stroke={routeInk.local.label}
            strokeWidth={1.5 * scale}
            fill={i === idx ? routeInk.pin : routeInk.pastPin}
          />
        ))}
      </svg>
      <div
        style={{
          position: 'absolute',
          left: tagX,
          top: tagY,
          background: routeInk.local.street + 'e8',
          borderRadius: 3,
          padding: '1px 5px',
          fontSize: 15,
          color: routeInk.local.label,
        }}
      >
        {previous}
      </div>
      <div
        style={{
          position: 'absolute',
          bottom: 0,
          left: 0,
          right: 0,
          padding: '3px 10px',
          background: routeInk.local.ground + 'e6',
          fontSize: 16,
          color: routeInk.local.label,
        }}
      >
        沿途足迹
      </div>
    </div>
  );
}
// Which roads this leg uses and how far, highlighting the one the camera is on right now.
function RouteCard({ walk, progress, target, street }) {
  const total = walk.steps.reduce((sum, step) => sum + step.meters, 0) || 1;
  let from = 0;
  const rows = walk.steps.map((step) => {
    const row = { ...step, to: from + step.meters / total };
    from = row.to;
    return row;
  });
  const along = street ? progress**3*(progress*(progress*6-15)+10) : ease((progress - 0.22) / 0.68);
  const found = rows.findIndex((row) => along <= row.to + 1e-6);
  const current = found < 0 ? rows.length - 1 : found;
  const length = walk.meters >= 1000 ? (walk.meters / 1000).toFixed(1) + ' 公里' : walk.meters + ' 米';
  const show = ease(progress / 0.12) * ease((1 - progress) / 0.1);
  return (
    <div
      data-route-card={current}
      style={{
        position: 'absolute',
        left: 39,
        top: 112,
        width: 292,
        padding: '10px 14px 8px',
        borderRadius: 4,
        background: routeInk.local.ground + 'e6',
        color: routeInk.local.label,
        opacity: show,
        transform: 'translateY(' + 10 * (1 - show) + 'px)',
      }}
    >
      <div style={{ fontSize: 16, letterSpacing: 2, color: routeInk.history }}>前往 {target}</div>
      <div style={{ fontSize: 24, fontWeight: 650, margin: '2px 0 6px' }}>全程约 {length}</div>
      {rows.map((row, k) => (!street || k===current) && (
        <div
          key={k}
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            gap: 10,
            padding: '3px 0 3px 8px',
            fontSize: 19,
            borderLeft: '3px solid ' + (k === current ? routeInk.flight : '#ffffff22'),
            color: k === current ? routeInk.highlight : k < current ? '#91a8d6' : routeInk.history,
            fontWeight: k === current ? 650 : 500,
          }}
        >
          <span>{row.name}</span>
          <span>{row.meters >= 1000 ? (row.meters / 1000).toFixed(1) + ' 公里' : row.meters + ' 米'}</span>
        </div>
      ))}
    </div>
  );
}
function Photo({ s, Shot, map, fps }) {
  return (
    <AbsoluteFill>
      <Shot shot={s} map={map} fps={fps} hideLabel />
      {s.label && <span style={tagStyle}>{s.label}</span>}
    </AbsoluteFill>
  );
}

// The landed camera projects its focus to (320, 360) on the 1280 × 720 stage.
// Move the frame's left edge along the same leader as it opens and retracts.
const photoFrame = {left:390, top:59, width:842, height:510};
const pin = {x:320,y:360}, elbow = {x:352,y:329};
const diagonal = Math.hypot(elbow.x-pin.x,elbow.y-pin.y);
const leaderLength = diagonal + photoFrame.left-elbow.x;
const leaderPath = `M${pin.x} ${pin.y} L${elbow.x} ${elbow.y} H${photoFrame.left}`;

function photoMotion(time, stop, next, shots, districtAtlas, credits) {
  let first = stop.start + (stop.flightSeconds ?? 1.3);
  let last = Math.min(stop.end, credits?.start ?? Infinity);
  if (next?.cityPanorama && !(next.cityPanorama.duringFlight ?? next.streetFlight)) last = Math.min(last, next.start-next.cityPanorama.seconds);
  if (districtAtlas?.entries.length) {
    if (time < districtAtlas.entries[0].start) last = Math.min(last,districtAtlas.entries[0].start);
    if (time >= districtAtlas.end) first = Math.max(first,districtAtlas.end);
  }
  for (const s of shots) {
    if (s.presentation !== 'full-photo' && s.presentation !== 'street-model') continue;
    if (s.end <= time) first = Math.max(first,s.end);
    if (s.start > time) last = Math.min(last,s.start);
  }
  const span = Math.max(0,last-first);
  if (!span) return {opening:0,closing:0,progress:0};
  const opening = Math.min(1,Math.max(0,(time-first)/Math.min(.86,span*.40)));
  const closing = Math.min(1,Math.max(0,(last-time)/Math.min(.76,span*.32)));
  return {opening,closing,progress:Math.min(opening,closing)};
}

export function CityRoute({ time, stops, fps, shot, prior, shots, index, rendering, media, Shot, map, districtAtlas, credits }) {
  const i = stops.findLastIndex((s) => s.start <= time),
    stop = stops[i];
  if (!stop || !shot) return null;
  const frame = Math.round(time * fps),
    from = Math.ceil(stop.start * fps),
    local = (frame - from) / fps,
    flightTime = stop.flightSeconds ?? 1.3;
  const inFlight = local < flightTime,
    wide = local < (stop.overviewSeconds ?? 0);
  if (i > 0 && inFlight && stop.overview) {
    return <RouteOverview previous={stops[i-1]} stop={stop} elapsed={local} media={media} rendering={rendering} index={i}/>;
  }
  const showPhoto = !stop.mapOnly && shot.presentation !== 'street-model';
  const fromModel = prior?.presentation === 'street-model' && !inFlight;
  const {opening,closing,progress} = photoMotion(time,stop,stops[i+1],shots,districtAtlas,credits);
  const visible = showPhoto ? ease(progress) : 0;
  const leader = stop.stableRoute ? 1 : ease(progress/.74), distance = leader*leaderLength;
  const bend = Math.min(1,distance/diagonal);
  const tipX = pin.x+(elbow.x-pin.x)*bend+Math.max(0,distance-diagonal);
  const tipY = pin.y+(elbow.y-pin.y)*bend;
  const scale = stop.stableRoute ? 1 : .035+.965*ease((progress-.10)/.90);
  const Video = rendering ? OffthreadVideo : Html5Video;
  const parts = stop.label.split(' · '),
    primary = parts.at(-1),
    secondary = parts.length > 1 ? parts[0] : map.series.at(-1).name;
  const fromShot = Math.ceil(shot.start * fps);
  const duration = Math.min(0.9, (shot.end - shot.start) * 0.36);
  const p = ease((frame - fromShot) / Math.max(1, Math.round(duration * fps)));
  const mix = prior && !fromModel && prior.start >= stop.start - 0.002 && frame >= fromShot && p < 1;
  const effect = shot.photoTransition;
  // A soft mask reveals the new picture over the still-opaque outgoing picture.
  const edge = -30 + 160 * p;
  const feather = 'linear-gradient(to right,#000 ' + (edge - 30) + '%,transparent ' + (edge + 30) + '%)';
  const inStyle = !mix
    ? {}
    : effect?.startsWith('city-') ? cityPhotoReveal(p,effect) : effect === 'feather'
      ? { maskImage: feather, WebkitMaskImage: feather }
      : { opacity: p };
  const layers = shots
    .map((s, k) => ({ s, k }))
    .filter(
      ({ s, k }) =>
        s.start >= stop.start - 0.002 &&
        s.start < stop.end - 0.002 &&
        ((k === index - 1 && mix) || k === index || (k === index + 1 && s.start - time <= 1.15)),
    );
  return (
    <AbsoluteFill
      data-stop={stop.label}
      data-panorama={wide ? 'yes' : 'no'}
      data-travel={inFlight ? 'flight' : 'landed'}
      data-bubble={visible.toFixed(2)}
    >
      {stop.stableRoute ? <StableRoute stops={stops} index={i} progress={ease(local/flightTime)} map={map}
        src={media(stop.stableRoute.file ?? 'route-basemap.jpg',rendering)} city={map.series.at(-1).name}/> : <>
      <Img
        key={'destination-' + i}
        src={media('stop-' + i + '.jpg', rendering)}
        style={{
          ...all,
          // Slow breathing push-in that returns to 1.0, so it matches both the arrival and the next departure frame.
          transform:
            'scale(' +
            (1 +
              0.028 *
                Math.sin(
                  Math.PI *
                    Math.max(
                      0,
                      Math.min(1, (time - stop.start - flightTime) / Math.max(0.5, stop.end - stop.start - flightTime)),
                    ),
                )) +
            ')',
          transformOrigin: '25% 50%',
        }}
      />
      {inFlight && (
        <Img
          src={media('from-' + i + '.jpg', rendering)}
          style={{ ...all, opacity: ease((flightTime - local) / 0.2) }}
        />
      )}
      {stops.map((leg, k) => {
        const length = leg.flightSeconds ?? 1.3;
        if (leg.stableRoute || time < leg.start - 1.2 || time >= leg.start + length) return null;
        return (
          <Sequence
            from={Math.ceil(leg.start * fps)}
            premountFor={Math.ceil(1.2 * fps)}
            durationInFrames={Math.ceil(length * fps)}
            key={'flight' + k}
          >
            <Video
              muted
              {...(rendering ? {} : { pauseWhenBuffering: false })}
              src={media('hop-' + k + '.mp4', rendering)}
              style={{ ...all, opacity: ease((leg.start + length - time) / 0.16) }}
            />
          </Sequence>
        );
      })}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background: `linear-gradient(0deg,${routeInk.local.ground}f2,${routeInk.local.ground}94 12%,transparent 27%)`,
        }}
      />
      <div
        style={{
          position: 'absolute',
          left: 39,
          top: 26,
          padding: '6px 14px 8px',
          borderRadius: 3,
          background: routeInk.local.ground + 'd9',
          color: routeInk.local.label,
          lineHeight: 1.15,
        }}
      >
        <div style={{ fontSize: 16, letterSpacing: 2, color: routeInk.history }}>
          {wide ? map.series.at(-1).name : secondary}
        </div>
        <div
          style={{
            fontFamily: '"Songti SC","Noto Serif CJK SC",serif',
            fontSize: wide ? 38 : 32,
            fontWeight: 650,
            marginTop: 3,
          }}
        >
          {wide ? '城市全景' : stop.streetFlight && inFlight ? stops[i-1].label+' → '+primary : primary}
        </div>
      </div>
      {!inFlight && i > 0 && !stop.streetScene && <Trail idx={i} stops={stops} />}
      {inFlight && stop.walk?.steps?.length > 0 && (
        <RouteCard walk={stop.walk} progress={Math.max(0, Math.min(1, local / flightTime))} target={primary} street={stop.streetFlight} />
      )}
      </>}
      {showPhoto && (
        <>
          <svg data-photo-leader="" width="1280" height="720" aria-hidden="true"
            style={{position:'absolute',inset:0,opacity:ease(progress/.19),pointerEvents:'none'}}>
            <g fill="none" strokeLinecap="round" strokeLinejoin="round" strokeDasharray="1" strokeDashoffset={1-leader}>
              <path d={leaderPath} pathLength="1" stroke={routeInk.edge} strokeWidth="6"/>
              <path d={leaderPath} pathLength="1" stroke={routeInk.history} strokeWidth="2.8"/>
            </g>
            <circle cx={pin.x} cy={pin.y} r="5" fill={routeInk.pin} stroke={routeInk.highlight} strokeWidth="1.6"/>
          </svg>
          <div
            style={{
              position: 'absolute',
              ...photoFrame,
              boxSizing: 'border-box',
              transformOrigin: `0px ${elbow.y-photoFrame.top}px`,
              transform: `translate(${tipX-photoFrame.left}px,${tipY-elbow.y}px) scale(${scale})`,
              opacity: ease((progress-.08)/.25),
              background: routeInk.local.water,
              boxShadow: '0 12px 40px #031128a8',
              border: '2px solid ' + routeInk.history,
              borderRadius: 9,
              overflow: 'hidden',
            }}
            data-photo-transition={
              closing < 1 ? 'departure' : opening < 1 ? 'arrival' : mix ? effect : 'steady'
            }
          >
            {mix && effect?.startsWith('city-') && <CityPhotoInk p={p} mode={effect}/>}
            {layers.map(({ s, k }) => {
              const incoming = k === index,
                outgoing = k < index;
              return (
                <Sequence key={k} from={Math.ceil(s.start * fps)} premountFor={Math.ceil(1.2 * fps)}>
                  <AbsoluteFill
                    data-outgoing={outgoing ? (s.file ?? s.kind) : undefined}
                    data-incoming={incoming ? (s.file ?? s.kind) : undefined}
                    style={incoming ? inStyle : outgoing ? {} : { opacity: 0 }}
                  >
                    <Photo s={s} Shot={Shot} map={map} fps={fps} />
                  </AbsoluteFill>
                </Sequence>
              );
            })}
          </div>
        </>
      )}
    </AbsoluteFill>
  );
}
