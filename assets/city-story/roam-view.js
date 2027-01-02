// SPDX-License-Identifier: Apache-2.0
import { focusDepth } from './roam-stage.js';
import { flyBetween, focusOffset } from './roam-camera.mjs';
const { props: doc } = window.viSayPreview;
const { roam, shots, routeStops: stops, fps } = doc;
const params = new URLSearchParams(location.search);
const $ = (q) => document.querySelector(q);
const canvas = $('canvas');
const skyline = shots.findIndex((s) => s.role === 'overview');
const featured = shots.findIndex((s) => s.featuredView);
const backAt = params.has('returnFrame') && /^\d+$/.test(params.get('returnFrame'))
  && +params.get('returnFrame') < Math.ceil(doc.duration * fps) ? +params.get('returnFrame') : null;
const routes = shots
  .map((s, i) => (s.roam && !s.model && s.first === stops[s.station].first ? i : null))
  .filter(Number.isInteger);
const modelIndex = new Map();
for (const [i, s] of shots.entries())
  if (s.model && !s.region && i !== skyline) {
    if (!modelIndex.has(s.model) || shots[modelIndex.get(s.model)].role === 'match')
      modelIndex.set(s.model, i);
  }
const models = [...modelIndex.values()];
const stop = $('#stop'),
  detail = $('#detail'),
  run = $('#run'),
  district = $('#district');
let k = routes[0],
  frame = shots[k].first,
  opts = {},
  dragging,
  running = false,
  last = 0,
  angle = 0;
let generation = 0;
function aerial() {
  return !!opts.overview || (k === skyline && opts.view !== 0);
}
function overview() {
  const i = skyline >= 0 ? skyline : routes[0];
  return pick(i, shots[i].first, { overview: true });
}
function destination(pose) {
  if (!pose || pose[5] * roam.metresPerUnit > 750) return;
  const distances = stops.map(s => s.mapPoint ? Math.hypot(pose[0]-s.mapPoint[0], pose[2]-s.mapPoint[1]) : Infinity);
  const shortest = Math.min(...distances);
  if (shortest * roam.metresPerUnit < 200) return distances.indexOf(shortest);
}
function visit() {
  if (featured < 0) return;
  const s = shots[featured];
  pick(featured, s.first, { feature: true, night: s.night });
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches) play();
}
let orbiting = false;
function orbit() {
  if (orbiting) return pause();
  pause();
  orbiting = true;
  $('#orbit').textContent = '停转';
  const id = generation;
  let before = performance.now();
  function step(now) {
    if (id !== generation || !orbiting || !aerial()) return;
    if (now - before < 40 || document.hidden) return requestAnimationFrame(step);
    opts.yaw = (opts.yaw || 0) + Math.min(120, now - before) * .00009;
    before = now;
    paint().then(() => requestAnimationFrame(step));
  }
  requestAnimationFrame(step);
}
function custom() {
  return { night: opts.night, hide: opts.hide };
}
function paint() {
  const s = shots[k];
  // A model's station is the point where the route resumes. It may be
  // miles away from the scene currently being inspected.
  const representative = modelIndex.get(s.model);
  stop.value = aerial() || opts.feature || representative != null ? '' : routes[s.station] ?? '';
  const whole = s.region || opts.view === 0;
  // A single GLB may contain several named places. Keep one menu entry
  // per file, but identify the actual view when linked to a different shot.
  const alternate = !opts.feature && representative != null && s.label && s.label !== shots[representative].label;
  const prompt = detail.options[0];
  const label = alternate ? s.label : '细看模型';
  if (prompt.text !== label) prompt.text = label;
  prompt.hidden = !!alternate;
  detail.value = alternate || opts.feature ? '' : representative ?? '';
  stop.hidden = whole;
  detail.hidden = whole || !models.length;
  district.hidden = !whole;
  district.value = opts.district ?? '';
  $('#view').hidden = whole || (!s.model && !aerial());
  const next = aerial() && s.views?.length ? s.views[angle % s.views.length] : null;
  const name = stops[destination(next)]?.shortLabel;
  $('#view').textContent = name && name.length <= 4 ? '飞往' + name : next ? '飞往下一景' : '切换机位';
  $('#overview').hidden = aerial();
  $('#area').hidden = !aerial();
  $('#orbit').hidden = !aerial();
  $('#feature').hidden = !aerial() || featured < 0;
  if (opts.feature) {
    run.textContent = running ? '暂停' : frame >= s.last - 1 ? '重看' : '播放';
  }
  else if (!running) run.textContent = aerial() ? '沿街漫游' : '开始漫游';
  if (!roam.tourPreview) $('#back').href = './index.html#frame-' + (backAt ?? Math.floor(frame));
  const hash = opts.feature ? '#feature' : aerial() ? '#overview' : whole
    ? opts.district == null
      ? '#city'
      : '#city-' + opts.district
    : s.model
      ? '#model-' + k
      : '#route-' + s.station;
  if (location.hash !== hash) {
    try {
      history.replaceState(null, '', hash);
    } catch {}
  }
  return window
    .cityDraw(k, Math.floor(frame), opts)
    .then((view) => {
      if (view) {
        $('#loading').hidden = true;
        document
          .querySelectorAll('nav button')
          .forEach((el, i) => el.setAttribute('aria-pressed', i === view.mode));
      }
    })
    .catch((error) => {
      $('#error').textContent = error.message;
      pause();
    });
}
function pause() {
  running = false;
  orbiting = false;
  $('#orbit').textContent = '环绕';
  generation++;
  run.textContent = opts.feature ? '播放' : aerial() ? '沿街漫游' : '继续漫游';
}
function pick(index, f, settings = {}) {
  if (!shots[index]?.roam) return;
  pause();
  k = index;
  frame = f ?? shots[k].first;
  opts = { ...custom(), ...settings };
  angle = 0;
  return paint();
}
function tick(now, id) {
  if (!running || id !== generation) return;
  frame += Math.min(0.12, (now - last) / 1000) * fps;
  last = now;
  const s = shots[k];
  if (opts.feature) {
    if (frame >= s.last - 1) {
      frame = s.last - 1;
      pause();
      paint();
      return;
    }
  } else if (frame >= s.first + stops[s.station].frames) {
    const next = routes[routes.indexOf(k) + 1];
    if (next === undefined) {
      frame = s.first + stops[s.station].frames - 1;
      pause();
      paint();
      return;
    }
    k = next;
    frame = shots[k].first;
  }
  paint().then(() => requestAnimationFrame((t) => tick(t, id)));
}
function play() {
  if (running) {
    pause();
    return;
  }
  pause();
  if (opts.feature) {
    if (frame >= shots[k].last - 1) frame = shots[k].first;
    opts = { ...custom(), feature: true };
  } else if (aerial()) {
    k = routes[0];
    frame = shots[k].first;
  } else if (!routes.includes(k) || frame >= shots[k].first + stops[shots[k].station].frames - 1) {
    k = routes[(shots[k].station ?? -1) + 1] ?? routes[0];
    frame = shots[k].first;
  }
  if (!opts.feature) opts = custom();
  running = true;
  run.textContent = '暂停漫游';
  const id = ++generation;
  paint().then(() => {
    last = performance.now();
    requestAnimationFrame((t) => tick(t, id));
  });
}
function changeView(view) {
  if (view === 0) return overview();
  const station = shots[k].station ?? 0,
    j = routes[station];
  const model =
    models.find((m) => shots[m].label === stops[station].label) ??
    models.find((m) => shots[m].station === station);
  const actual = shots[k].model && !shots[k].region && !aerial() && k !== skyline;
  if (view === 2 && (model != null || actual)) return pick(actual ? k : model);
  const active = k === j && view === 1;
  return pick(j, active ? frame : shots[j].first + stops[station].frames - 1, { view });
}
function setup() {
  document.title = roam.city + ' · 三维漫游';
  if (roam.tourPreview) {
    $('#back').hidden = true;
    $('#back').removeAttribute('href');
  }
  routes.forEach((i, j) => stop.add(new Option(stops[j].label, i)));
  const prompt = new Option('选择站点', '');
  prompt.disabled = true;
  prompt.hidden = true;
  stop.add(prompt);
  detail.add(new Option('细看模型', ''));
  models.forEach((i) => detail.add(new Option(shots[i].label, i)));
  district.add(new Option('全市区县', ''));
  doc.map.districts.features.forEach((f, i) => district.add(new Option(f.properties.name, i)));
  function selectDistrict(i) {
    pause();
    if (aerial()) {
      k = routes[0];
      frame = shots[k].first;
    }
    opts = { ...custom(), view: 0, district: i >= 0 ? i : undefined };
    paint();
  }
  district.onchange = () => selectDistrict(district.value === '' ? -1 : +district.value);
  $('#area').onclick = () => selectDistrict(-1);
  $('#overview').onclick = overview;
  $('#orbit').onclick = orbit;
  if (featured >= 0) {
    $('#feature').textContent = '走进' + shots[featured].featuredView.label + '  ›';
    $('#feature').onclick = visit;
  }
  detail.hidden = !models.length;
  stop.onchange = () =>
    pick(+stop.value, shots[+stop.value].first + stops[shots[+stop.value].station].frames - 1);
  detail.onchange = () => {
    if (detail.value) pick(+detail.value);
  };
  roam.labels.forEach((name, i) => {
    const b = document.createElement('button');
    b.textContent = i === 0 ? '城市全景' : name;
    b.onclick = () => changeView(i);
    $('nav').append(b);
  });
  run.onclick = play;
  $('#night').onclick = () => {
    opts.night = !(opts.night ?? shots[k].night);
    paint();
  };
  $('#home').onclick = () => {
    pause();
    opts = { view: opts.view, overview: aerial(), feature: opts.feature };
    angle = 0;
    paint();
  };
  $('#names').onclick = () => {
    opts.hide = !opts.hide;
    paint();
  };
  $('#view').onclick = () => {
    pause();
    const a = shots[k].views || [];
    if (aerial() && a.length && canvas.dataset.pose && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      const id = generation;
      const from = canvas.dataset.pose.split(',').map(Number), to = a[angle++ % a.length];
      const start = performance.now();
      const night = opts.night ?? shots[k].night;
      const target = shots[routes[destination(to)]]?.night ?? shots[k].night;
      const flight = (now) => {
        if (generation !== id) return;
        const t = (now - start) / 3550;
        const u = Math.min(1,Math.max(0,(t-.34)/.27));
        opts = { ...custom(), overview: true, pose: flyBetween(from,to,t), night: t<.47 ? night : target };
        if (u>0 && u<1) opts.twilight = Number(!!night)+(Number(!!target)-Number(!!night))*u*u*(3-2*u);
        paint().then(() => { if (t < 1) requestAnimationFrame(flight); });
      };
      requestAnimationFrame(flight);
      return;
    }
    const angles = [{ yaw: -0.72, zoom: 0.82 }, { yaw: 0.8, pitch: 0.25 }, { pitch: 0.53, zoom: 1.12 }, {}];
    opts = { ...custom(), overview: aerial(), feature: opts.feature, ...(a.length ? { pose: a[angle++ % a.length] } : angles[angle++ % angles.length]) };
    paint();
  };
  const fingers = new Map();
  let wheel;
  const center = ([a, b]) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  const span = ([a, b]) => Math.max(2, Math.hypot(b[0] - a[0], b[1] - a[1]));
  function ndc([x, y]) {
    const r = canvas.getBoundingClientRect();
    return [(2 * (x - r.left)) / r.width - 1, 1 - (2 * (y - r.top)) / r.height];
  }
  function anchor(point) {
    const pose = canvas.dataset.pose?.split(',').map(Number);
    const detail = (canvas.dataset.view === '2' || aerial()) && pose?.length === 6;
    const start = ndc(point);
    return {
      start,
      pose,
      zoom: opts.zoom || 1,
      pan: opts.pan || [0, 0, 0],
      depth: detail ? (aerial() ? pose[5] : focusDepth(start, pose[5])) : null,
    };
  }
  function zoom(anchor, value, point) {
    opts.zoom = aerial() ? Math.max(.21, Math.min(1.26, value)) : Math.max(0.32, Math.min(3, value));
    if (anchor.depth > 0) {
      const pan = focusOffset(anchor.pose, anchor.depth, opts.zoom / anchor.zoom, anchor.start, ndc(point));
      opts.pan = anchor.pan.map((n, i) => n + pan[i]);
    }
    paint();
  }
  function begin(tap = false) {
    const points = [...fingers.values()];
    const [a, b] = points;
    if (!a) dragging = null;
    else if (b) dragging = { pinch: anchor(center(points)), distance: span(points) };
    else dragging = { x: a[0], y: a[1], a: opts.yaw || 0, b: opts.pitch || 0, tap };
  }
  canvas.onpointerdown = (e) => {
    if (fingers.size >= 2) return;
    pause();
    wheel = null;
    fingers.set(e.pointerId, [e.clientX, e.clientY]);
    if (e.isTrusted) canvas.setPointerCapture(e.pointerId);
    begin(true);
  };
  canvas.onpointermove = (e) => {
    if (!dragging || !fingers.has(e.pointerId)) return;
    fingers.set(e.pointerId, [e.clientX, e.clientY]);
    if (dragging.pinch) {
      const points = [...fingers.values()];
      return zoom(dragging.pinch, (dragging.pinch.zoom * dragging.distance) / span(points), center(points));
    }
    opts.yaw = dragging.a - ((e.clientX - dragging.x) * 5) / canvas.clientWidth;
    opts.pitch = dragging.b + ((e.clientY - dragging.y) * 4) / canvas.clientWidth;
    paint();
  };
  function release(e) {
    if (!fingers.delete(e.pointerId)) return;
    if (
      e.type === 'pointerup' &&
      (!district.hidden || aerial()) &&
      dragging?.tap &&
      Math.hypot(e.clientX - dragging.x, e.clientY - dragging.y) < 5
    ) {
      const r = canvas.getBoundingClientRect();
      const x = ((e.clientX-r.left)*1280)/r.width, y = ((e.clientY-r.top)*720)/r.height;
      if (aerial()) {
        const i = window.hitLandmark(x, y);
        if (Number.isInteger(i)) {
          const j = routes[i];
          const close = shots.findIndex((s) => s.station === i && s.model && !s.region && s.cycles);
          if (close >= 0) pick(close, Math.floor((shots[close].first + shots[close].last) / 2), { night: shots[close].night });
          else pick(j, shots[j].first + stops[i].frames - 1);
        }
      } else selectDistrict(window.hitDistrict(x,y));
    }
    begin();
  }
  canvas.onpointerup = canvas.onpointercancel = canvas.onlostpointercapture = release;
  canvas.onwheel = (e) => {
    e.preventDefault();
    if (fingers.size) return;
    pause();
    const point = [e.clientX, e.clientY];
    // A touchpad can send dozens of events per gesture. Pick the mesh once.
    if (
      !wheel ||
      wheel.options !== opts ||
      e.timeStamp - wheel.time > 185 ||
      Math.hypot(point[0] - wheel.point[0], point[1] - wheel.point[1]) > 12
    ) {
      wheel = { options: opts, point, anchor: anchor(point) };
    }
    wheel.time = e.timeStamp;
    const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? canvas.clientHeight : 1;
    zoom(wheel.anchor, (opts.zoom || 1) * Math.exp(0.0015 * e.deltaY * unit), wheel.point);
  };
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !roam.tourPreview) $('#back').click();
  });
  const index = shots.findIndex(
    (s) => s.roam && s.first <= +params.get('frame') && s.last > +params.get('frame'),
  );
  function jump() {
    if (location.hash === '#feature' && featured >= 0) {
      visit();
      return true;
    }
    if (location.hash === '#overview') {
      overview();
      return true;
    }
    const hash = location.hash.match(/^#route-(\d+)$/);
    const area = location.hash.match(/^#city(?:-(\d+))?$/);
    const asset = location.hash.match(/^#model-(\d+)$/);
    if (area) selectDistrict(area[1] && doc.map.districts.features[+area[1]] ? +area[1] : -1);
    else if (asset && shots[+asset[1]]?.model) pick(+asset[1]);
    else if (hash && routes[+hash[1]] != null) pick(routes[+hash[1]]);
    else return false;
    return true;
  }
  window.addEventListener('hashchange', jump);
  if (jump()) return;
  if (skyline >= 0 && !location.search) return overview();
  if (roam.tourPreview && !location.search) {
    const first = shots.findIndex((s) => s.cycles && s.station === 0);
    if (first >= 0) return pick(first, Math.floor((shots[first].first + shots[first].last) / 2));
  }
  if (index >= 0 && params.has('frame')) {
    k = index;
    frame = +params.get('frame');
  } else frame = shots[k].first;
  if (params.has('view') && /^[012]$/.test(params.get('view'))) return changeView(+params.get('view'));
  for (const key of ['yaw', 'pitch']) if (Number.isFinite(+params.get(key))) opts[key] = +params.get(key);
  if (params.has('tour')) {
    k = routes[0];
    frame = shots[k].first;
    play();
  } else paint();
}
if (!params.has('bake')) setup();
