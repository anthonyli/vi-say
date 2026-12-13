// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
// Draw from media time so the viewport and pins match in playback, exports and seeks.
globalThis.createCityMap = function createCityMap(canvas, {country, districts, series, currentId, provinceId, places = [], regions, attribution = '行政区划示意  ·  DataV.GeoAtlas'}) {
  const configInk = globalThis.viSayRouteInk || {};
  const ctx = canvas.getContext('2d');
  const width = 1280, height = 720;
  const localInk = configInk.local || {};
  const accent = configInk.pin || '#c4dcff', pale = localInk.label || '#f3f7ff', sea = localInk.ground || '#07122b';
  const project = ([lon, lat]) => [lon, -Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360)) * 180 / Math.PI];
  const clamp = n => Math.max(0, Math.min(1, n));
  const smooth = n => { n = clamp(n); return n * n * (3 - 2 * n); };
  function polygons(feature) {
    const path = new Path2D(), bounds = [Infinity,Infinity,-Infinity,-Infinity];
    const geometry = feature.geometry;
    const groups = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates;
    for(const rings of groups) for(const ring of rings) {
      ring.forEach((point,i) => {
        const [x,y] = project(point);
        if(i) path.lineTo(x,y); else path.moveTo(x,y);
        bounds[0]=Math.min(bounds[0],x); bounds[1]=Math.min(bounds[1],y);
        bounds[2]=Math.max(bounds[2],x); bounds[3]=Math.max(bounds[3],y);
      });
      path.closePath();
    }
    return {path,bounds,properties:feature.properties};
  }
  const provinces=country.features.map(polygons), local=districts.features.map(polygons);
  const province=provinces.find(f=>String(f.properties.adcode)===String(provinceId));
  const episode=series.findIndex(c=>c.id===currentId);
  if(episode<0 || !province || !local.length) throw Error('Missing city, province or district geometry');
  const city=series[episode], history=series.slice(0,episode);
  function frame(features, spanX=810, spanY=536) {
    const b=features.map(x=>x.bounds);
    const x1=Math.min(...b.map(a=>a[0])), y1=Math.min(...b.map(a=>a[1]));
    const x2=Math.max(...b.map(a=>a[2])), y2=Math.max(...b.map(a=>a[3]));
    return {x:(x1+x2)/2,y:(y1+y2)/2,k:Math.min(spanX/Math.max(.001,x2-x1),spanY/Math.max(.001,y2-y1))};
  }
  const close = frame(local);
  function label(str,x,y,size,color,weight=500) {
    ctx.fillStyle=color; ctx.font=weight+' '+size+'px "PingFang SC", sans-serif';ctx.fillText(str,x,y);
  }
  function pin(view,loc,active,phase,dx=14,dy=-14,alpha=1) {
    const pt=project(loc.coords),x=831+(pt[0]-view.x)*view.k,y=333+(pt[1]-view.y)*view.k;
    if(x<420||x>1260||y<20||y>630)return;
    ctx.save();ctx.globalAlpha=alpha;
    const color=active?accent:'#e5edff';
    if(active && phase<1) {
      ctx.save();ctx.globalAlpha=alpha*(1-phase)*.85;ctx.strokeStyle=color;ctx.lineWidth=2;
      ctx.beginPath();ctx.arc(x,y,8+28*phase,0,2*Math.PI);ctx.stroke();ctx.restore();
    }
    ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,active?5:4,0,2*Math.PI);ctx.fill();
    const tx=x+dx,ty=y+dy;
    ctx.strokeStyle=color;ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(tx+(dx<0?35:-3),ty+2);ctx.stroke();
    ctx.font='600 20px "PingFang SC", sans-serif';ctx.lineWidth=4;ctx.strokeStyle=sea;
    ctx.strokeText(loc.name,tx,ty);label(loc.name,tx,ty,20,color,600);ctx.restore();
  }
  function prepareIntro() {
    const regionShapes = (regions?.features ?? []).map(polygons);
    const byId = new Map([...provinces, ...regionShapes].map(f => [String(f.properties.adcode), f]));
    const route = [...history, city].map(entry => ({
      name: entry.name, point: project(entry.coords), shape: byId.get(String(entry.id)),
    }));
    const pastStops = route.slice(0,-1);
    const missing = pastStops.filter(stop => !stop.shape);
    if (missing.length) throw Error('缺少历史足迹市界：'+missing.map(stop => stop.name).join('、'));
    const target = route.at(-1);
    const previous = route.at(-2);
    const routeIds = new Set(series.slice(0,episode+1).map(stop => String(stop.id)));
    const contextLabels = regionShapes
      .filter(({properties}) => properties.name && Array.isArray(properties.center) &&
        !routeIds.has(String(properties.adcode)))
      .map(({properties}) => ({name:properties.name.replace(/市$/, ''), point:project(properties.center)}));
    const ink = pale, past = configInk.history || '#b8d7ff', flight = configInk.flight || '#bcd3ff';
    const mask = new Path2D();
    for (const district of local) mask.addPath(district.path);

    // Sample distance along the quadratic once so the light travels at a steady speed.
    function leg(from, to, bend) {
      const [x,y] = from.point, [u,v] = to.point;
      const arch = Math.hypot(u-x, v-y)*bend;
      const control = [(x+u)/2, (y+v)/2-arch];
      const points = [], distances = [0];
      for (let i=0; i<=48; i++) {
        const t=i/48;
        const point=[x+(u-x)*t, y+(v-y)*t-2*arch*t*(1-t)];
        if (i) distances.push(distances[i-1]+Math.hypot(point[0]-points[i-1][0],point[1]-points[i-1][1]));
        points.push(point);
      }
      return {points, distances, control};
    }
    const legs = route.slice(1).map((to,i) => leg(route[i],to,i===route.length-2 ? .36 : .21));
    const latest = legs.at(-1);
    function trace(path, progress, screen) {
      const {points, distances}=path;
      const length=distances.at(-1)*progress;
      ctx.beginPath();
      let head=screen(points[0]);
      ctx.moveTo(...head);
      for (let i=1;i<points.length;i++) {
        const segment=distances[i]-distances[i-1];
        const t=segment ? clamp((length-distances[i-1])/segment) : 1;
        head=screen(points[i].map((v,j)=>points[i-1][j]+(v-points[i-1][j])*t));
        ctx.lineTo(...head);
        if (distances[i]>=length) break;
      }
      return head;
    }
    function travel(time, duration, rise, fall) {
      const t=Math.min(duration,Math.max(0,time));
      const distance=duration-(rise+fall)/2;
      if (t<rise) return t*t/(2*rise*distance);
      if (t>duration-fall) return 1-(duration-t)**2/(2*fall*distance);
      return (t-rise/2)/distance;
    }
    const pointBounds = ([x,y]) => ({bounds:[x,y,x,y]});
    const overview = frame(provinces,1060,550);
    const focusShapes = [...local, pointBounds(target.point)];
    if (previous) focusShapes.push(previous.shape ?? pointBounds(previous.point), pointBounds(latest.control));
    let focus = frame(focusShapes,940,440);
    // Include the preceding stop when it fits without making the active leg too small.
    if (route.length>=3) {
      const older=route.at(-3);
      const wider=frame([...focusShapes, older.shape ?? pointBounds(older.point)],940,440);
      if (route.length===3 || wider.k>=focus.k*.5) focus=wider;
    }
    const landing=previous ? 3.5 : 2.4;
    function disk(x,y,r,color) {
      ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fillStyle=color;ctx.fill();
    }
    return function drawIntro(time,duration) {
      const t=Math.max(0,time)/Math.min(1,Math.max(.001,duration)/4.8);
      const z=travel(t,2.4,.16,.66);
      const k=overview.k*(focus.k/overview.k)**z;
      const remainder=(1-z)*overview.k/k;
      const cx=focus.x+(overview.x-focus.x)*remainder, cy=focus.y+(overview.y-focus.y)*remainder;
      const screen=([x,y])=>[width/2+(x-cx)*k,315+(y-cy)*k];
      const arrival=travel(t-2.45,1.05,.1,.21), light=smooth((t-landing)/.38);
      ctx.save();ctx.setTransform(1,0,0,1,0,0);
      ctx.fillStyle=localInk.water || '#0a1a3d';ctx.fillRect(0,0,width,height);
      ctx.save();ctx.translate(width/2,315);ctx.scale(k,k);ctx.translate(-cx,-cy);
      function paint(shape,fill,edge,lineWidth) {
        const [left,top,right,bottom]=shape.bounds;
        const [x1,y1]=screen([left,top]), [x2,y2]=screen([right,bottom]);
        if (x2<0 || y2<0 || x1>width || y1>height) return;
        ctx.fillStyle=fill;ctx.fill(shape.path,'evenodd');
        ctx.strokeStyle=edge;ctx.lineWidth=lineWidth/k;ctx.stroke(shape.path);
      }
      for (const f of provinces) paint(f,'#142957','#485e8d',1);
      ctx.globalAlpha=smooth((k-18)/46);
      for (const f of regionShapes) paint(f,'#142957','#304a7e',1);
      ctx.globalAlpha=1;
      for (const stop of pastStops) paint(stop.shape,'#345fa7',past,1.65);
      const fill='rgb('+[20+78*light,41+108*light,87+167*light].map(Math.round).join(',')+')';
      for (const f of local) paint(f,fill,'rgba(183,216,255,'+(.09+.55*light)+')',.9);
      if (target.shape && light>0) {
        ctx.lineWidth=1.9/k;ctx.strokeStyle='rgba(183,216,255,'+light+')';ctx.stroke(target.shape.path);
      }
      if (light>0 && light<1) {
        const [x,y]=target.point, radius=(8+260*light)/k;
        const wave=ctx.createRadialGradient(x,y,0,x,y,radius);
        wave.addColorStop(0,'transparent');wave.addColorStop(.75,'rgba(207,231,255,'+(.5*(1-light))+')');wave.addColorStop(1,'transparent');
        ctx.clip(mask,'evenodd');ctx.fillStyle=wave;ctx.fillRect(x-radius,y-radius,radius*2,radius*2);
      }
      ctx.restore();
      ctx.lineCap='round';ctx.lineJoin='round';
      for (const path of legs.slice(0,-1)) {
        trace(path,1,screen);ctx.strokeStyle='#081739';ctx.lineWidth=5.6;ctx.stroke();
        ctx.strokeStyle=past;ctx.lineWidth=2.8;ctx.stroke();
      }
      if (latest && t>2.32) {
        ctx.setLineDash([7,7]);ctx.lineDashOffset=-arrival*21;
        trace(latest,1,screen);ctx.strokeStyle='rgba(153,192,255,'+(.3*smooth((t-2.32)/.18))+')';ctx.lineWidth=2;ctx.stroke();
        if (arrival>0) {
          const head=trace(latest,arrival,screen);ctx.strokeStyle=flight;ctx.lineWidth=3.1;ctx.stroke();
          if (arrival<1) {
            ctx.shadowColor=flight;ctx.shadowBlur=14;disk(...head,5,flight);ctx.shadowBlur=0;disk(...head,2.6,'#f6faff');
          }
        }
        ctx.setLineDash([]);ctx.lineDashOffset=0;
      }
      const occupied=[[44,36,335,156]];
      function fits(box) {
        return box[0]>=12 && box[2]<=width-12 && box[1]>=10 && box[3]<=535 &&
          !occupied.some(b=>b[0]<box[2] && b[2]>box[0] && b[1]<box[3] && b[3]>box[1]);
      }
      function tag(stop, x, y, below) {
        ctx.font='650 23px "PingFang SC", sans-serif';
        const size=ctx.measureText(stop.name).width;
        for (const dy of (below ? [34,-14] : [-14,34])) {
          for (const dx of [12,-size-12]) {
            const left=x+dx, baseline=y+dy, box=[left-3,baseline-24,left+size+3,baseline+6];
            if (!fits(box)) continue;
            occupied.push(box);ctx.strokeStyle=sea;ctx.lineWidth=5;
            ctx.strokeText(stop.name,left,baseline);ctx.fillStyle=ink;ctx.fillText(stop.name,left,baseline);return;
          }
        }
      }
      // Give the two newest labels first choice of space on a crowded national view.
      for (let i=route.length-1;i>=0;i--) {
        const stop=route[i], active=stop===target;
        const opacity=active && latest ? smooth((t-2.32)/.3) : 1;
        if (!opacity) continue;
        const [x,y]=screen(stop.point);
        ctx.globalAlpha=opacity;
        if (active && t>landing && t<landing+.55) {
          const ring=smooth((t-landing)/.55);
          ctx.beginPath();ctx.arc(x,y,6+32*ring,0,2*Math.PI);
          ctx.strokeStyle='rgba(192,216,255,'+(.8*(1-ring))+')';ctx.lineWidth=2.5;ctx.stroke();
        }
        // At national scale the pin can cover a small city's entire polygon.
        // Keep a distinct stationary ring until the zoom reveals its boundary.
        if (!active && z<1) {
          ctx.save();ctx.globalAlpha=opacity*(1-z);
          ctx.beginPath();ctx.arc(x,y,8,0,2*Math.PI);
          ctx.strokeStyle=accent;ctx.lineWidth=2;ctx.stroke();ctx.restore();
        }
        disk(x,y,active ? 7 : 6,active ? pale : '#081739');
        disk(x,y,active ? 4.5 : 3.8,active ? flight : past);
        tag(stop,x,y,active);
      }
      ctx.globalAlpha=.8*smooth((z-.65)/.35);
      ctx.font='500 15px "PingFang SC", sans-serif';
      for (const stop of contextLabels) {
        const [x,y]=screen(stop.point), size=ctx.measureText(stop.name).width;
        const box=[x-14,y-24,x+size+14,y+10];
        if (!fits(box)) continue;
        occupied.push(box);
        label(stop.name,x,y,15,'#c4d6fc');
      }
      ctx.globalAlpha=1;
      const veil=ctx.createLinearGradient(0,535,0,720);
      veil.addColorStop(0,'rgba(7,18,43,0)');veil.addColorStop(1,'rgba(7,18,43,.6)');
      ctx.fillStyle=veil;ctx.fillRect(0,535,width,185);
      ctx.fillStyle='rgba(7,18,43,.89)';ctx.beginPath();ctx.roundRect(46,39,previous ? 288 : 165,116,19);ctx.fill();
      label('城市足迹',69,87,32,ink,650);
      if (previous) {
        ctx.strokeStyle=past;ctx.lineWidth=3;ctx.beginPath();ctx.moveTo(70,125);ctx.lineTo(99,125);ctx.stroke();
        label('已走过',110,131,18,'#d8e6ff');
        ctx.setLineDash([4,5]);ctx.strokeStyle=flight;ctx.beginPath();ctx.moveTo(204,125);ctx.lineTo(233,125);ctx.stroke();
        ctx.setLineDash([]);label('这一站',244,131,18,'#d8e6ff');
      } else {
        disk(78,124,4.5,flight);label('这一站',95,131,18,'#d8e6ff');
      }
      label(attribution,49,543,15,'#c4d6fc');ctx.restore();
    };
  }
  let drawIntro;
  canvas.width=width;canvas.height=height;
  return function draw({mode='intro',time=0,duration=6,visible=[],focus=null,arrivals={}}) {
    if (mode === 'intro') {
      drawIntro ??= prepareIntro();
      drawIntro(time, duration);
      return;
    }
    const currentFocus=time >= (arrivals[focus] ?? 0) ? focus : null;
    const view=close;
    ctx.setTransform(1,0,0,1,0,0);ctx.fillStyle=sea;ctx.fillRect(0,0,width,height);
    ctx.strokeStyle=localInk.grid || '#213454';ctx.lineWidth=1;
    for(let x=0;x<width;x+=48){ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,height);ctx.stroke();}
    for(let y=0;y<height;y+=48){ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(width,y);ctx.stroke();}
    ctx.save();ctx.beginPath();ctx.rect(405,0,875,650);ctx.clip();
    ctx.translate(831,333);ctx.scale(view.k,view.k);ctx.translate(-view.x,-view.y);
    for(const f of provinces){
      ctx.fillStyle=f===province?'#172d58':'#102041';ctx.strokeStyle=localInk.boundary || '#89a6e5';ctx.lineWidth=.7/view.k;
      ctx.fill(f.path,'evenodd');ctx.stroke(f.path);
    }
    for(const f of local){
      ctx.fillStyle=f.properties.name===currentFocus ? (localInk.area || '#91bbff') : '#244577';
      ctx.fill(f.path,'evenodd');ctx.strokeStyle=localInk.boundary || '#89a6e5';ctx.lineWidth=1/view.k;ctx.stroke(f.path);
    }
    ctx.restore();
    for(const place of places) {
      const arrival=arrivals[place.name];
      if(visible.includes(place.name) && time >= (arrival ?? 0)) {
        pin(view,place,arrival!=null || place.name===currentFocus,clamp((time-(arrival??0))/1.4),...place.offset);
      }
    }
    const name=currentFocus||city.name;
    label('城市足迹',68,122,21,'#c4d6fc');ctx.fillStyle=accent;ctx.fillRect(68,145,44,3);
    label(name,64,276,name.length>4?52:68,pale,650);
    label(city.name+'  /  县域地图',70,328,21,'#d0e2ff');
    label(attribution,70,600,14,'#b1c4e9');
  };
};
