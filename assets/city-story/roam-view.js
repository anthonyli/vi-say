// SPDX-License-Identifier: Apache-2.0
import './roam-stage.js';
const { props: doc } = window.viSayPreview;
const { roam, shots, routeStops: stops, fps } = doc;
const params = new URLSearchParams(location.search);
const $ = (q) => document.querySelector(q);
const canvas = $('canvas');
const routes = shots
  .map((s, i) => (s.roam && !s.model && s.first === stops[s.station].first ? i : null))
  .filter(Number.isInteger);
const modelIndex = new Map();
for (const [i, s] of shots.entries())
  if (s.model && !s.region) {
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
function custom() {
  return { night: opts.night, hide: opts.hide };
}
function paint() {
  const s = shots[k];
  stop.value = routes[s.station] ?? '';
  const whole = s.region || opts.view === 0;
  detail.value = modelIndex.get(s.model) ?? '';
  stop.hidden = whole;
  detail.hidden = whole || !models.length;
  district.hidden = !whole;
  district.value = opts.district ?? '';
  $('#view').hidden = whole || !s.model;
  $('#back').href = './index.html#frame-' + Math.floor(frame);
  const hash = whole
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
  generation++;
  run.textContent = '继续漫游';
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
  if (frame >= s.first + stops[s.station].frames) {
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
  if (!routes.includes(k) || frame >= shots[k].first + stops[shots[k].station].frames - 1) {
    k = routes[(shots[k].station ?? -1) + 1] ?? routes[0];
    frame = shots[k].first;
  }
  opts = custom();
  running = true;
  run.textContent = '暂停漫游';
  const id = ++generation;
  paint().then(() => {
    last = performance.now();
    requestAnimationFrame((t) => tick(t, id));
  });
}
function changeView(view) {
  const station = shots[k].station ?? 0,
    j = routes[station];
  const model =
    models.find((m) => shots[m].label === stops[station].label) ??
    models.find((m) => shots[m].station === station);
  const actual = shots[k].model && !shots[k].region;
  if (view === 2 && (model != null || actual)) return pick(actual ? k : model);
  const active = k === j && view === 1;
  return pick(j, active ? frame : shots[j].first + stops[station].frames - 1, { view });
}
function setup() {
  document.title = roam.city + ' · 三维漫游';
  routes.forEach((i, j) => stop.add(new Option(stops[j].label, i)));
  detail.add(new Option('细看模型', ''));
  models.forEach((i) => detail.add(new Option(shots[i].label, i)));
  district.add(new Option('全市区县', ''));
  doc.map.districts.features.forEach((f, i) => district.add(new Option(f.properties.name, i)));
  function selectDistrict(i) {
    pause();
    opts = { ...custom(), view: 0, district: i >= 0 ? i : undefined };
    paint();
  }
  district.onchange = () => selectDistrict(district.value === '' ? -1 : +district.value);
  detail.hidden = !models.length;
  stop.onchange = () =>
    pick(+stop.value, shots[+stop.value].first + stops[shots[+stop.value].station].frames - 1);
  detail.onchange = () => {
    if (detail.value) pick(+detail.value);
  };
  roam.labels.forEach((name, i) => {
    const b = document.createElement('button');
    b.textContent = name;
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
    opts = { view: opts.view };
    angle = 0;
    paint();
  };
  $('#names').onclick = () => {
    opts.hide = !opts.hide;
    paint();
  };
  $('#view').onclick = () => {
    pause();
    const a = shots[k].views;
    const orbit = [{ yaw: -0.72, zoom: 0.82 }, { yaw: 0.8, pitch: 0.25 }, { pitch: 0.53, zoom: 1.12 }, {}];
    opts = { ...custom(), ...(a.length ? { pose: a[angle++ % a.length] } : orbit[angle++ % orbit.length]) };
    paint();
  };
  canvas.onpointerdown = (e) => {
    pause();
    dragging = { x: e.clientX, y: e.clientY, a: opts.yaw || 0, b: opts.pitch || 0 };
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = (e) => {
    if (!dragging) return;
    opts.yaw = dragging.a - ((e.clientX - dragging.x) * 5) / canvas.clientWidth;
    opts.pitch = dragging.b + ((e.clientY - dragging.y) * 4) / canvas.clientWidth;
    paint();
  };
  canvas.onpointerup = (e) => {
    if (!district.hidden && dragging && Math.hypot(e.clientX - dragging.x, e.clientY - dragging.y) < 5) {
      const r = canvas.getBoundingClientRect();
      selectDistrict(
        window.hitDistrict(((e.clientX - r.left) * 1280) / r.width, ((e.clientY - r.top) * 720) / r.height),
      );
    }
    dragging = null;
  };
  canvas.onpointercancel = canvas.onlostpointercapture = () => {
    dragging = null;
  };
  canvas.onwheel = (e) => {
    e.preventDefault();
    pause();
    opts.zoom = Math.max(0.32, Math.min(3, (opts.zoom || 1) * Math.exp(0.0015 * e.deltaY)));
    paint();
  };
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') $('#back').click();
  });
  const index = shots.findIndex(
    (s) => s.roam && s.first <= +params.get('frame') && s.last > +params.get('frame'),
  );
  function jump() {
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
