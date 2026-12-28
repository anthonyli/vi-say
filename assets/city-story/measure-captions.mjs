// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
// Executed inside the built preview with its actual fonts, CSS and player scale.
export async function measureCityCaptions() {
  const deadline = performance.now() + 15000;
  async function visible(selector) {
    while (performance.now() < deadline) {
      const element = document.querySelector(selector);
      if (element && element.getBoundingClientRect().width > 0) return element;
      await new Promise(resolve => setTimeout(resolve, 30));
    }
    throw new Error('无法测量城市预览字幕：' + selector);
  }
  (await visible('.cues button')).click();
  const caption = await visible('[data-caption]');
  await document.fonts.ready;
  const probe = caption.cloneNode(true);
  probe.style.visibility = 'hidden';
  caption.after(probe);
  const frame = caption.parentElement.getBoundingClientRect();
  const issues = [];
  try {
    for (const [index, cue] of window.viSayPreview.props.captions.entries()) {
      for (const [lang, text] of [['zh-CN', cue.text], ['en', cue.en]]) {
        const line = probe.querySelector('[lang="' + lang + '"]');
        line.textContent = text;
        const height = parseFloat(getComputedStyle(line).lineHeight);
        if (line.scrollWidth > line.clientWidth || line.offsetHeight > Math.ceil(height)) {
          issues.push('#' + (index + 1) + ' ' + cue.start + 's ' + lang + ' ' + text.slice(0, 30));
        }
      }
      const box = probe.getBoundingClientRect();
      if (box.top < frame.top - 1 || box.bottom > frame.bottom + 1 ||
          box.left < frame.left - 1 || box.right > frame.right + 1) {
        issues.push('#' + (index + 1) + ' ' + cue.start + 's 字幕超出画框');
      }
    }
  } finally {
    probe.remove();
  }
  return issues;
}

// Exercise the displayed timeline, including backwards seeks, on the actual local player.
export async function checkCityEndingAndReveals() {
  const {captions,reveals=[],credits,fps} = window.viSayPreview.props;
  const slider = document.querySelector('input[aria-label="进度"]');
  const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
  const issues = [];
  async function at(time, selector, expected) {
    setValue.call(slider,Math.ceil(time*fps));
    slider.dispatchEvent(new Event('input',{bubbles:true}));
    const deadline = performance.now()+1500;
    do {
      await new Promise(resolve => requestAnimationFrame(resolve));
      const element = document.querySelector(selector);
      if (!expected && !element) return;
      if (element && expected && element.innerText.replace(/\s/g,'') === expected.replace(/\s/g,'')) {
        const frame = element.parentElement.getBoundingClientRect(), box = element.getBoundingClientRect();
        if ((!element.hasAttribute('data-credit-roll') && (box.top < frame.top-1 || box.bottom > frame.bottom+1)) || element.scrollWidth > element.clientWidth+1) {
          issues.push(time+'s 画面文字超出边界：'+expected);
        }
        return;
      }
    } while (performance.now()<deadline);
    issues.push(time+'s 画面未按旁白切换：'+selector);
  }
  for (const cue of captions) {
    await at(cue.start, '[data-caption]', cue.text + cue.en);
  }
  if (credits) {
    if (credits.cards) {
      for (const [i, card] of credits.cards.entries()) {
        const selector = '[data-city-credit-card="'+i+'"]';
        if (credits.roll) {
          const row='[data-credit-row="'+i+'"]';
          const t=credits.start+(720+76+i*160-360)/(credits.speed??68);
          await at(t,row,card.role+card.source);
          const firstY=document.querySelector(row)?.getBoundingClientRect().top;
          await at(t+.5,row,card.role+card.source);
          if (!(document.querySelector(row)?.getBoundingClientRect().top<firstY)) issues.push('片尾署名未向上滚动：'+card.role);
          await at(credits.start+(i+.5)*credits.secondsPerCard,'[data-credit-roll]', '素材出处'+credits.cards.map(c=>c.role+c.source).join(''));
        } else {
          await at(credits.start + (i + .5) * credits.secondsPerCard, selector+' [data-city-credit-text]', card.role + card.source);
        }
        if (card.video) {
          const end=performance.now()+6000;
          const loaded=()=>{
            const v=document.querySelector(selector+' video');
            return v?.readyState>=2 && !v.seeking && !v.error && v.currentSrc.split('#')[0].endsWith('/'+card.video) &&
              v.duration+.002>=card.frames/fps && Math.abs(v.currentTime-(+slider.value-card.first)/fps)<.15;
          };
          while (!loaded() && performance.now()<end) await new Promise(requestAnimationFrame);
          if (!loaded()) {
            const v=document.querySelector(selector+' video');
            const detail=v ? [v.readyState,v.currentTime,v.duration,slider.value,card.first,card.frames].join(' / ') : '缺少视频元素';
            issues.push('片尾三维运镜未就绪 '+card.video+' ('+detail+')');
          }
        } else {
          const img = document.querySelector(selector+' img');
          try { await img.decode(); } catch { issues.push('片尾实景未载入：'+card.file); }
        }
      }
    } else {
      await at(credits.start,'[data-city-credits]',['素材出处',...credits.lines].join(''));
    }
    await at(0,'[data-city-credits]',null);
  }
  for (const group of reveals) {
    for (const [i,item] of group.items.entries()) {
      const lines = group.style === 'place-name' ? [item.text] : group.items.slice(Math.max(0,i-3),i+1).map(row => row.text);
      await at(item.at,'[data-city-reveal]',[group.title,...lines].join(''));
    }
  }
  return issues;
}

// Exercise every photo boundary on the published player. A declared transition
// alone cannot prove that the outgoing image actually survives the handoff.
export async function checkCityPictures() {
  const {shots, fps, districtAtlas, routeStops=[]} = window.viSayPreview.props;
  const slider=document.querySelector('input[aria-label="进度"]');
  const set=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
  const issues=[];
  const checkLeader=()=>{
    const card=document.querySelector('[data-photo-transition]');
    if(!card || Number(getComputedStyle(card).opacity)<.2)return;
    const svg=document.querySelector('[data-photo-leader]');
    const path=svg?.querySelector('path');
    if(!path){issues.push('实景照片缺少地点连线');return;}
    const reveal=1-Number(path.parentElement.getAttribute('stroke-dashoffset'));
    const tip=path.getPointAtLength(path.getTotalLength()*reveal).matrixTransform(path.getScreenCTM());
    const rect=card.getBoundingClientRect(), scale=rect.width/card.offsetWidth;
    const dock=parseFloat(getComputedStyle(card).transformOrigin.split(' ')[1])*scale;
    if(Math.abs(rect.left-tip.x)>2 || Math.abs(rect.top+dock-tip.y)>2)issues.push('实景照片动效与地点连线脱开');
    if(card.dataset.photoTransition==='steady' && rect.width<svg.getBoundingClientRect().width*.64)
      issues.push('展开后的实景图幅过小');
  };
  const seek=async(frame,inspect,description)=>{
    set.call(slider,frame);slider.dispatchEvent(new Event('input',{bubbles:true}));
    // The first seek can also start decoding a large local basemap or a GLB-backed clip.
    // Keep testing the actual frame and its resources even on a busy rendering machine.
    const end=performance.now()+6000;
    do {
      await new Promise(r=>requestAnimationFrame(r));
      if(inspect()){checkLeader();return;}
    } while(performance.now()<end);
    const active=document.querySelector('[data-stable-route]');
    const base=active?.querySelector('[data-route-base]');
    const state=active ? ' 地图站序 '+active.dataset.stableRoute+' 底图 '+(base?.naturalWidth??0)+' px' : '';
    issues.push(description+'（第 '+frame+' 帧，播放头 '+slider.value+state+'）');
  };
  const loaded=img=>img?.complete && img.naturalWidth>0;
  const {roam,introIndex=0}=window.viSayPreview.props;
  const opening=shots[introIndex], offset=Math.ceil(opening.start*fps);
  if (roam) {
    await seek(0,()=>{
      const audio=[...document.querySelectorAll('audio')].find(a=>a.currentSrc.endsWith('/narration.wav'));
      return audio&&!audio.error&&audio.readyState>=2&&!audio.seeking&&audio.currentTime<.09&&
        audio.duration+.01>=window.viSayPreview.props.captions.at(-1).end;
    },'首帧旁白未加载或未覆盖全部口播');
  }
  if (opening.relief) {
    const count=window.viSayPreview.props.map.series.length;
    const last=(opening.last??Math.ceil(opening.end*fps))-1;
    const overlay=()=>document.querySelector('[data-relief-flight] [data-footprints]');
    await seek(offset,()=>Number(overlay()?.dataset.footprints)===count &&
      overlay().dataset.progress==='0.0000' && !document.querySelector('[data-star-intro]'),
      '全国浮雕足迹首帧被遮挡或缺失');
    await seek(last,()=>{
      const layer=overlay();
      if(!layer || layer.dataset.progress!=='1.0000')return false;
      if(layer.dataset.flight!=='1.0000')return false;
      const expected=[100,460,1180,460,640,232];
      const chord=(layer.dataset.chord||'').split(',').map(Number);
      return chord.length===expected.length && chord.every((n,i)=>Math.abs(n-expected[i])<1);
    },'地图落点与第一道弧的端点或弧顶未对齐');
  }
  if (opening.starlight) {
    const frames = (opening.end-opening.start) * fps * (opening.particleColors ? .74 : 1);
    const stars = mode => document.querySelector('[data-star-motion="'+mode+'"]');
    await seek(offset,()=>loaded(document.querySelector('[data-star-intro] img')) && stars('flight'),
      '星空片头或星轨未就绪');
    await seek(offset+Math.floor(frames*.63),()=>loaded(document.querySelector('[data-city-outline]')) && stars('fall'),
      '市域灯光或落星未就绪');
    const names = [...opening.starlight.places,...opening.starlight.districts].filter(p=>p.label);
    await seek(offset+Math.floor(frames*.91),()=>{
      const nodes = [...document.querySelectorAll('[data-city-place]')];
      const bounds = document.querySelector('[data-city-lights]')?.getBoundingClientRect();
      return bounds && nodes.length===names.length && nodes.every(el=>{
        const box = el.getBoundingClientRect();
        return box.left>=bounds.left && box.right<=bounds.right && box.top>=bounds.top &&
          box.bottom<=bounds.top+bounds.height*.85;
      });
    },'全城地名缺失或超出地图安全区');
  }
  if(opening.particleColors && opening.end*fps>=4){
    const f=Math.floor(opening.end*fps*.82);
    await seek(f,()=>{
      const canvas=document.querySelector('[data-city-particles]');
      return canvas?.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data.some(n=>n>0);
    },'开场未显示本期粒子图像');
  }
  if(opening.introFile){
    const length=(opening.introEnd ?? opening.end)-opening.start;
    await seek(offset+Math.ceil(length*fps)-1,()=>{
      const video=[...document.querySelectorAll('video')].find(v=>v.currentSrc.split('#')[0].endsWith('/'+opening.introFile));
      return video?.readyState>=2 && !video.error && video.duration+0.001>=length &&
        Math.abs(video.currentTime-(Math.ceil(length*fps)-1)/fps)<.15;
    },'已确认的开场影片未覆盖指定时段');
  }
  for(const [i,row] of (districtAtlas?.entries||[]).entries()){
    const end=districtAtlas.entries[i+1]?.start ?? districtAtlas.end;
    await seek(Math.floor((row.start+end)*fps/2),()=>{
      const layer=document.querySelector('[data-district-atlas]');
      return layer?.dataset.districtAtlas===row.name && layer.innerText.includes(row.detail) &&
        (!row.name || layer.querySelector('[data-active-district]')?.getAttribute('data-active-district')===row.name) &&
        (!row.file || loaded(layer.querySelector('img')));
    },'区县图与旁白不符 '+row.name);
  }
  if(roam){
    if(!document.querySelector('[data-start-tour]'))issues.push('正片缺少三维漫游入口');
    for(const [i,s] of shots.entries()){
      if(!s.roam)continue;
      const stop=routeStops[s.station];
      const span=(!s.model&&s.first===stop?.first)?stop.frames:s.last-s.first;
      const source = s.sourceFrames ?? s.last-s.first;
      const rate = source/(s.last-s.first);
      for(const at of [Math.floor(span*.2),Math.floor(span*.8)]){
        await seek(s.first+at,()=>{
          const video=document.querySelector('[data-city-layer="'+i+'"] video');
          return video?.readyState>=2 && !video.error && video.currentSrc.split('#')[0].endsWith('/'+s.file)
            && video.getBoundingClientRect().width>0 && video.checkVisibility({opacityProperty:true,visibilityProperty:true})
            && (s.station==null || location.hash==='#route-'+s.station)
            && Math.abs(video.playbackRate-rate)<.001
            && Math.abs(video.currentTime-at*rate/fps)<.15 && video.duration+.002>=source/fps;
        },'正片三维机位未就绪 '+s.file);
      }
    }
    return issues;
  }
  for(const [i,stop] of routeStops.entries()){
    if(stop.stableRoute){
      const previous = routeStops[Math.max(0,i-1)];
      const names = [previous, stop].map(s => s.shortLabel || s.label);
      const samples = [stop.start + stop.flightSeconds/2, stop.start + stop.flightSeconds + .1];
      for(const t of samples){
        const shot = shots.find(s => s.start <= t && t < s.end);
        if(!shot || t >= stop.end || t < (opening.introEnd ?? 0) || shot.presentation==='full-photo' ||
           (districtAtlas && t >= districtAtlas.entries[0].start && t < districtAtlas.end))continue;
        await seek(Math.ceil(t*fps),()=>{
          const layer = document.querySelector('[data-stable-route="'+i+'"]');
          const image = layer?.querySelector('[data-route-base]');
          const labels = layer?.querySelector('[data-route-endpoints]')?.textContent;
          return loaded(image) && names.every(name => labels?.includes(name)) &&
            getComputedStyle(image).transform === 'none' &&
            Math.abs(parseFloat(getComputedStyle(image).width) -
              stop.stableRoute.width * (stop.stableRoute.scale ?? 3600/Math.max(stop.stableRoute.width,stop.stableRoute.height))) < 1;
        },'固定比例尺地图或起讫站未显示 '+stop.label);
      }
    }
    const w=stop.cityPanorama;
    const wideStart=stop.start-((w?.duringFlight ?? stop.streetFlight) ? 0 : (w?.seconds ?? 0));
    if(w && wideStart+w.seconds*.3 >= (opening.introEnd ?? 0)){
      await seek(Math.round((wideStart+w.seconds*.3)*fps),()=>{
        const layer=document.querySelector('[data-city-panorama="'+i+'"]');
        return layer && (w.districtFile ? loaded(layer.querySelector('[data-municipal-panorama]')) : layer.querySelector('canvas[data-national-map]')) &&
          [routeStops[i-1],stop].every(s=>layer.innerText.includes(s.shortLabel||s.label));
      },'换站未显示开场地形图与两站位置 '+stop.label);
      await seek(Math.ceil((wideStart+w.seconds*.86)*fps),()=>{
        const img=[...document.querySelectorAll('[data-city-panorama="'+i+'"] img')].find(img=>img.src.endsWith('/'+w.file));
        return loaded(img) && img.src.endsWith('/'+w.file) && Number(getComputedStyle(img.parentElement).opacity)>.8;
      },'换站未显示实景全景 '+stop.label);
    }
    if(stop.streetFlight){
      await seek(Math.ceil((stop.start+stop.flightSeconds*.5)*fps),()=>{
        const el = document.querySelector('[data-travel="flight"] video');
        return el?.readyState>=2 && !el.error && el.currentSrc.split('#')[0].endsWith('/hop-'+i+'.mp4');
      },'市区跟拍未显示三维路线 '+stop.label);
    }
    if(stop.approvedView){
      const start=Math.ceil(stop.start*fps), last=start+Math.ceil(stop.flightSeconds*fps)-1;
      if(last>=Math.ceil((opening.introEnd ?? 0)*fps)){
        await seek(last,()=>{
          const movie=[...document.querySelectorAll('video')].find(v=>v.currentSrc.split('#')[0].endsWith('/hop-'+i+'.mp4'));
          return movie?.readyState>=2 && !movie.error && movie.duration+.001>=stop.flightSeconds;
        },'已确认的站点影片未覆盖指定时段 '+stop.label);
      }
    }
    if(!stop.overview)continue;
    await seek(Math.ceil(stop.start*fps)+Math.floor(stop.flightSeconds*fps/2),()=>{
      const view=document.querySelector('[data-distance-route="'+i+'"]');
      return [...view?.querySelectorAll('img') ?? []].some(img=>loaded(img) && img.src.endsWith('/'+stop.overview.file));
    },'未显示沿路总览 '+stop.label);
  }
  for(const [i,s] of shots.entries()){
    if(!i)continue;
    const start=Math.ceil(s.start*fps),end=Math.ceil(s.end*fps);
    const stop=routeStops.find(r=>r.start<=s.start && s.start<r.end);
    const arrive=stop?.start===s.start;
    const flat=()=>document.querySelector('[data-city-layer="'+i+'"]');
    const bubble=()=>document.querySelector('[data-photo-transition]');
    if(s.presentation==='full-photo'){
      await seek(Math.floor((start+end)/2),()=>loaded(document.querySelector('[data-full-photo-file="'+s.file+'"]')),
        '未显示全屏照片 '+s.file);
      if(shots[i-1].presentation==='full-photo')await seek(start+Math.round(.42*fps),()=>{
        const next=document.querySelector('[data-full-photo-file="'+s.file+'"]');
        return loaded(next) && loaded(document.querySelector('[data-full-photo-file="'+shots[i-1].file+'"]')) && Number(next.style.opacity)>.1 && Number(next.style.opacity)<.9;
      },'全屏照片未叠化 '+s.file);
      continue;
    }
    if(s.presentation==='street-model'){
      await seek(Math.floor((start+end)/2),()=>document.querySelector('[data-travel]') && !bubble(),'三维街区被照片遮挡');
      continue;
    }
    if(stop?.mapOnly){
      await seek(end-1,()=>{
        const view=document.querySelector('[data-stop]');
        return view?.dataset.stop===stop.label && Number(view.dataset.bubble)===0 && !bubble();
      },'纯地图站仍有照片气泡 '+stop.label);
      continue;
    }
    if(s.kind==='image'){
      const t=arrive ? Math.min(end-1,Math.ceil((s.start+stop.flightSeconds+.4)*fps)) : end-1;
      const visible=Math.max(t,Math.ceil((opening.introEnd ?? 0)*fps));
      if(visible>=end)continue;
      await seek(visible,()=>{
        const img=(stop?bubble()?.querySelector('[data-incoming]'):flat())?.querySelector('img[data-photo-motion]');
        return loaded(img) && img.style.transform && img.src.endsWith('/'+s.file);
      },'没有显示本镜的运动照片 '+s.file);
    }
    if(arrive || shots[i-1].presentation==='street-model' || (s.kind!=='image' && shots[i-1].kind!=='image'))continue;
    const effect=stop?s.photoTransition:s.transition;
    if(effect==='cut')continue; // Only a continuation of the identical asset may cut.
    if(!['dissolve','feather','city-wave','city-arch'].includes(effect)){
      const duration=s.transitionFrames ?? Math.min(end-start,Math.round((effect==='door'?.46:.65)*fps));
      await seek(start+Math.floor(duration/2),()=>{
        if(s.transitionClip){
          const clip=flat()?.querySelector('video');
          return clip?.readyState>=2 && !clip.error && clip.currentSrc.split('#')[0].endsWith('/'+s.transitionClip);
        }
        return flat()?.querySelector('[data-city-before]') && flat()?.querySelector('[data-city-effect]');
      },'未播放指定图片转场 '+effect+' '+s.start);
      continue;
    }
    const frames=stop?Math.round(Math.min(.9,(s.end-s.start)*.36)*fps):Math.min(end-start,Math.round(.9*fps));
    if(frames<2){issues.push('图片接点过短：'+s.start);continue;}
    await seek(start+Math.floor(frames/2),()=>{
      const current=stop?bubble()?.querySelector('[data-incoming]'):flat();
      const old=stop?bubble()?.querySelector('[data-outgoing]'):document.querySelector('[data-city-layer="'+(i-1)+'"]');
      if(!old || !current || [...current.querySelectorAll('img[data-photo-motion]'),...old.querySelectorAll('img[data-photo-motion]')].some(img=>!loaded(img)))return false;
      if(effect.startsWith('city-')) return !!current.style.clipPath && !!bubble()?.querySelector('[data-photo-ink]');
      return effect==='feather'?Boolean(current.style.maskImage):Number(current.style.opacity)>0 && Number(current.style.opacity)<1;
    },'换图中段缺少前后两层 '+s.start);
  }
  return issues;
}
