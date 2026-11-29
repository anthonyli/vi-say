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
  const {reveals=[],credits,fps} = window.viSayPreview.props;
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
        if (box.top < frame.top-1 || box.bottom > frame.bottom+1 || element.scrollWidth > element.clientWidth+1) {
          issues.push(time+'s 画面文字超出边界：'+expected);
        }
        return;
      }
    } while (performance.now()<deadline);
    issues.push(time+'s 画面未按旁白切换：'+selector);
  }
  if (credits) {
    await at(credits.start,'[data-city-credits]',['素材出处',...credits.lines].join(''));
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
  const {shots, fps, routeStops=[]} = window.viSayPreview.props;
  const slider=document.querySelector('input[aria-label="进度"]');
  const set=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
  const issues=[];
  const seek=async(frame,inspect,description)=>{
    set.call(slider,frame);slider.dispatchEvent(new Event('input',{bubbles:true}));
    const end=performance.now()+2000;
    do {
      await new Promise(r=>requestAnimationFrame(r));
      if(inspect())return;
    } while(performance.now()<end);
    issues.push(description+'（第 '+frame+' 帧）');
  };
  const loaded=img=>img?.complete && img.naturalWidth>0;
  for(const [i,s] of shots.entries()){
    if(!i)continue;
    const start=Math.ceil(s.start*fps),end=Math.ceil(s.end*fps);
    const stop=routeStops.find(r=>r.start<=s.start && s.start<r.end);
    const arrive=stop?.start===s.start;
    const flat=()=>document.querySelector('[data-city-layer="'+i+'"]');
    const bubble=()=>document.querySelector('[data-photo-transition]');
    if(stop?.mapOnly){
      await seek(end-1,()=>{
        const view=document.querySelector('[data-stop]');
        return view?.dataset.stop===stop.label && Number(view.dataset.bubble)===0 && !bubble();
      },'纯地图站仍有照片气泡 '+stop.label);
      continue;
    }
    if(s.kind==='image'){
      const t=arrive ? Math.min(end-1,Math.ceil((s.start+stop.flightSeconds+.4)*fps)) : end-1;
      await seek(t,()=>{
        const img=(stop?bubble()?.querySelector('[data-incoming]'):flat())?.querySelector('img[data-photo-motion]');
        return loaded(img) && img.style.transform && img.src.endsWith('/'+s.file);
      },'没有显示本镜的运动照片 '+s.file);
    }
    if(arrive || (s.kind!=='image' && shots[i-1].kind!=='image'))continue;
    const effect=stop?s.photoTransition:s.transition;
    if(effect==='cut')continue; // Only a continuation of the identical asset may cut.
    if(!['dissolve','feather'].includes(effect)){
      const duration=s.transitionFrames ?? Math.min(end-start,Math.round((effect==='door'?.46:.65)*fps));
      await seek(start+Math.floor(duration/2),()=>{
        if(s.transitionClip){
          const clip=flat()?.querySelector('video');
          return clip?.readyState>=2 && !clip.error && clip.currentSrc.endsWith('/'+s.transitionClip);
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
      return effect==='feather'?Boolean(current.style.maskImage):Number(current.style.opacity)>0 && Number(current.style.opacity)<1;
    },'换图中段缺少前后两层 '+s.start);
  }
  return issues;
}
