// Copyright 2026 Anthony Li
// SPDX-License-Identifier: Apache-2.0

const fields = ['type', 'start', 'duration', 'speed', 'screen', 'alternate', 'shell', 'accent'];
const {PI, sin, cos} = Math;
const bodyWidth = 14.55, lcdWidth = 8.92, lcdY = .036, lcdZ = .166, lcdAspect = 16 / 9;

export function validateHandheld(spec) {
  if (spec?.type !== 'handheld') throw new Error('Expected handheld effect');
  for (const key of Object.keys(spec)) {
    if (!fields.includes(key)) throw new Error(`Unknown field handheld.${key}`);
  }
  for (const key of ['screen', 'alternate']) {
    if (typeof spec[key] !== 'string' || !spec[key].trim()) throw new Error(`handheld.${key} needs an image id`);
  }
  for (const key of ['shell', 'accent']) {
    if (Object.hasOwn(spec, key) && (typeof spec[key] !== 'string' || !/^#[\da-f]{6}$/i.test(spec[key]))) {
      throw new Error(`handheld.${key} needs #RRGGBB`);
    }
  }
}

// A full-frame sky behind the model. Keep the stars round in both orientations.
const skyShader = `
varying vec2 st;
uniform vec2 view;
uniform float time, zoom;
float hash(vec2 v) {
  vec3 p = fract(vec3(v.xyx) * vec3(.1031, .103, .0973));
  p += dot(p, p.yxz + 33.33);
  return fract((p.x + p.y) * p.z);
}
void main() {
  vec2 p = (st - vec2(.5, .435)) * view;
  float r = length(p), a = atan(p.y, p.x)/6.2831853 + .5;
  vec3 c = mix(vec3(.018, .036, .124), vec3(.029, .212, .502), exp(-r*r*2.45));
  c += vec3(.33, .054, .41)*exp(-8.*length(p+vec2(.47,.25)))
     + vec3(.015, .16, .29)*exp(-7.*length(p-vec2(.54,.19)));
  vec2 q = p * (view.x > view.y ? vec2(.62, 1.) : vec2(1., .62));
  float ring = length(q), ang = atan(q.y, q.x)/6.2831853 + .5;
  c += vec3(.10,.32,.48)*exp(-75.*abs(ring-.391))*.61;
  c += vec3(.02,.21,.37)*exp(-360.*abs(ring-.391))*(.35+step(.31,fract(ang*11.+time*.34)));
  c += vec3(.03,.17,.28)*exp(-251.*abs(ring-.455))*step(.33,fract(ang*75.-time*.18));
  c += vec3(.20,.13,.38)*exp(-382.*abs(ring-.479))*step(.64,fract(ang*7.+time*.24));

  for (int i=0; i<2; i++) {
    float layer = float(i), rays = i == 0 ? 166. : 80.;
    float lane = floor(a*rays), v = hash(vec2(lane, layer*64.31));
    float reach = fract(v*16.34 + time*(.21+.30*v) + zoom*.086);
    float width = (.002+.005*reach)*(.64+layer*.48);
    float across = abs(fract(a*rays)-.5)*6.28/rays*r;
    float along = abs(r - (.26+.82*reach*reach));
    float streak = 1.-smoothstep(0., width*.53, across);
    float core = streak*(1.-smoothstep(0., .003+.094*reach*reach*(.37+zoom), along));
    c += mix(vec3(.08,.34,.66),vec3(.38,.28,.95),v)*core*(.55+v*1.5)*reach;
  }
  vec2 cell = floor((p+1.)*35.);
  vec2 off = fract((p+1.)*35.)-vec2(.18+.65*hash(cell+7.), .18+.65*hash(cell+13.));
  float k = hash(cell);
  c += vec3(.54,.71,1.)*(1.-smoothstep(.014,.052,length(off)))*step(.7,k)*(.52+.43*cos(6.*time+k*75.));
  c += vec3(.6,.48,.81)*(1.-smoothstep(.04,.28,length(off)))*step(.924,k)*.17;
  c *= 1.-.55*smoothstep(.29,.59,p.y);
  vec2 shadow = vec2(p.x/.61, (p.y+.335)/.055);
  c *= 1.-.43*exp(-dot(shadow,shadow));
  gl_FragColor = vec4(c,1.);
}`;

// All surfaces share the same moving studio light. Model transforms are rigid.
const surfaceVertex = `
varying vec2 coord;
varying vec3 p, n;
void main() {
  coord = uv;
  p = (modelMatrix * vec4(position, 1.)).xyz;
  n = mat3(modelMatrix) * normal;
  gl_Position = projectionMatrix * viewMatrix * vec4(p, 1.);
}`;

const finishShader = `
varying vec3 p, n;
uniform vec3 base;
uniform float gloss, metal, shine;
void main() {
  vec3 N = normalize(n), V = normalize(cameraPosition-p), R = reflect(-V,N);
  float facing = clamp(dot(N,V),0.,1.);
  float key = max(0.,dot(N,normalize(vec3(-.48,.79,.64))));
  float fill = max(0.,dot(N,normalize(vec3(.81,.14,.63))));
  float edge = pow(1.-facing,3.);
  vec3 c = base*(vec3(.41,.365,.37)+vec3(1.,1.,.88)*.67*key+vec3(.48,.47,.72)*.47*fill);
  c += base*vec3(.12,.144,.066)*(p.y*.23+.2-p.x*.051);
  vec3 ld = normalize(vec3(-.47+.16*shine,.77,.41));
  float lamp = pow(max(0.,dot(ld,R)),21.)*.54 + pow(max(0.,dot(ld,R)),167.)*.34;
  float lamp2 = pow(max(0.,dot(R,normalize(vec3(.61,.26,.76)))),32.);
  float ribbon = (1.-smoothstep(0.,.078,abs(R.y+.17*R.x-.54)))*smoothstep(-1.,-.1,-R.x)*max(0.,R.z);
  float sky = pow(max(0.,dot(R,normalize(vec3(.54,.68,-.51)))),13.);
  float floorLight = pow(max(0.,dot(R,normalize(vec3(.23,-.86,-.5)))),9.);
  c += mix(vec3(1.),base,metal)*gloss*(lamp+.41*ribbon+vec3(.74,.85,1.)*lamp2*.54);
  c += vec3(.56,.91,1.)*(sky*.62+edge*.56)*gloss + vec3(.38,.22,1.)*floorLight*.53;
  gl_FragColor = vec4(c + vec3(.18,.33,.53)*edge,1.);
}`;

const lcdShader = `
varying vec2 coord;
varying vec3 p, n;
uniform sampler2D firstImage, secondImage;
uniform vec2 firstCrop, secondCrop;
uniform float progress, sweep, shine;
void main() {
  vec3 before = texture2D(firstImage, (coord-.5)*firstCrop+.5).rgb;
  vec3 after = texture2D(secondImage, (coord-.5)*secondCrop+.5).rgb;
  float cut = coord.x + .16*coord.y;
  float s = progress*1.53 - .185;
  vec3 c = mix(after, before, smoothstep(s-.026,s+.026,cut));
  vec3 R = reflect(normalize(p-cameraPosition),normalize(n));
  float diagonal = coord.x + coord.y*.31 + R.x*.23 + .19*shine;
  c += vec3(.86,.95,1.)*(exp(-abs(cut-s)*32.)*.69 + exp(-abs(cut-s)*135.)*.72);
  c += vec3(1.)*sweep*(.017 + .048*(1.-smoothstep(.1,.48,abs(diagonal-.084)))
      + .066*(1.-smoothstep(.0,.16,abs(diagonal-1.05))));
  gl_FragColor = vec4(c,1.);
}`;

function buildBody(T, gear, spec, shine, lcd) {
  function finish(color, gloss, metal = 0) {
    return new T.ShaderMaterial({
      uniforms: {base: {value: new T.Color(color).convertLinearToSRGB()}, gloss: {value: gloss}, metal: {value: metal}, shine},
      vertexShader: surfaceVertex, fragmentShader: finishShader,
    });
  }
  const paint = spec.shell?.toLowerCase() ?? '#ffbf25';
  const button = spec.accent?.toLowerCase() ?? '#fa3d37';
  const shell = finish(paint, .87), gold = paint === '#ffbf25';
  const back = finish(gold ? '#ec7e06' : new T.Color(paint).multiplyScalar(.57), .73);
  const ridge = finish(gold ? '#cf7711' : new T.Color(paint).multiplyScalar(.42), .5);
  const trim = finish(gold ? '#ffe272' : new T.Color(paint).lerp(new T.Color('#ffffff'), .4), .57);
  const accent = finish(button, .95);
  const rim = finish(button === '#fa3d37' ? '#a42529' : new T.Color(button).multiplyScalar(.38), .57);
  const seam = finish('#68472d', .3), black = finish('#091328', .48), navy = finish('#192842', .64);
  const light = finish('#334866', .57), dark = finish('#111827', .38), steel = finish('#6b7e95', .8, .65);

  function mesh(geometry, material, x, y, z) {
    const part = new T.Mesh(geometry, material);
    part.position.set(x, y, z);
    gear.add(part);
    return part;
  }

  // z always refers to the front face, including the bevel. Reuse the grilles,
  // screws and buttons across the device without repeated triangulation.
  const solids = new Map();
  function solid(key, makeShape, x, y, z, depth, bevel, material) {
    if (!solids.has(key)) {
      solids.set(key, new T.ExtrudeGeometry(makeShape(), {
        depth: Math.max(.001, depth - 2*bevel), bevelSize: bevel, bevelThickness: bevel,
        bevelSegments: 5, curveSegments: 10,
      }));
    }
    return mesh(solids.get(key), material, x, y, z - depth + bevel);
  }
  function box(x, y, z, w, h, radius, depth, bevel, material) {
    return solid(['box', w, h, radius, depth, bevel].join(), () => {
      const a = w/2 - bevel, b = h/2 - bevel, r = Math.max(.001, radius - bevel);
      const s = new T.Shape();
      s.moveTo(-a+r, -b);
      s.lineTo(a-r, -b); s.absarc(a-r, -b+r, r, -PI/2, 0);
      s.lineTo(a, b-r); s.absarc(a-r, b-r, r, 0, PI/2);
      s.lineTo(-a+r, b); s.absarc(-a+r, b-r, r, PI/2, PI);
      s.lineTo(-a, -b+r); s.absarc(-a+r, -b+r, r, PI, 1.5*PI);
      s.closePath();
      return s;
    }, x, y, z, depth, bevel, material);
  }
  function disk(x, y, z, radius, depth, bevel, material) {
    return solid(['disk', radius, depth, bevel].join(), () => {
      const s = new T.Shape();
      s.absarc(0, 0, radius-bevel, 0, 2*PI);
      s.closePath();
      return s;
    }, x, y, z, depth, bevel, material);
  }
  function ring(x, y, z, radius, width, material) {
    mesh(new T.RingGeometry(radius-width, radius, 64), material, x, y, z);
  }
  function decal(x, y, z, w, h, paint, opacity = 1) {
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(144*w/h);
    canvas.height = 144;
    paint(canvas.getContext('2d'), canvas.width, canvas.height);
    const map = new T.CanvasTexture(canvas);
    map.colorSpace = T.SRGBColorSpace;
    const material = new T.MeshBasicMaterial({map, transparent: true, opacity, depthWrite: false});
    mesh(new T.PlaneGeometry(w,h), material, x, y, z);
  }
  function label(text, x, y, z, w, h, color = '#fff4d8') {
    decal(x, y, z, w, h, (ctx, width, height) => {
      ctx.fillStyle = color;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.font = 'bold 110px Arial, sans-serif';
      ctx.fillText(text, width*.5, height*.53, width*.98);
    });
  }
  function shade(x, y, z, w, h, opacity) {
    decal(x, y, z, w, h, (ctx, width, height) => {
      ctx.scale(width, height);
      const gradient = ctx.createRadialGradient(.5,.5,0,.5,.5,.5);
      gradient.addColorStop(0, '#180f00');
      gradient.addColorStop(.65, '#180f00da');
      gradient.addColorStop(.84, '#180f003d');
      gradient.addColorStop(1, '#180f0000');
      ctx.fillStyle = gradient;
      ctx.fillRect(0,0,1,1);
    }, opacity);
  }

  // Shell halves, shoulder switches and stepped LCD bezel.
  box(0, 0, -.65, 14.52, 6.22, .98, .62, .24, back);
  box(0, 0, -.576, 14.50, 6.24, .95, .25, .1, seam);
  box(0, 0, 0, bodyWidth, 6.26, .96, .596, .225, shell);
  for (const x of [-5.84, 5.84]) {
    box(x, 2.94, -.43, 1.59, .61, .214, .47, .17, dark);
    box(x, 3.103, -.39, 1.32, .32, .13, .33, .12, light);
  }
  box(-2.6, 3.085, -.247, .81, .234, .105, .221, .08, ridge);
  box(-2.6, 3.14, -.22, .71, .17, .07, .177, .055, accent);
  box(0, -.016, .025, 9.85, 5.853, .38, .09, .044, ridge);
  box(0, 0, .054, 9.78, 5.803, .348, .123, .061, trim);
  box(0, 0, .12, 9.72, 5.743, .318, .169, .077, navy);
  box(0, 0, .128, 9.566, 5.589, .262, .054, .024, black);
  box(0, lcdY, .136, 9.044, 5.103, .106, .044, .021, dark);
  box(0, lcdY, .151, 8.971, 5.052, .068, .033, .013, light);
  mesh(new T.PlaneGeometry(lcdWidth, lcdWidth/lcdAspect), lcd, 0, lcdY, lcdZ);

  for (const [x, name] of [[-6.55, 'SELECT'], [-5.69, 'START']]) {
    shade(x+.02, -1.545, .004, .93, .44, .44);
    box(x, -1.515, .031, .603, .213, .104, .08, .027, ridge);
    box(x, -1.515, .068, .55, .177, .087, .089, .038, black);
    box(x, -1.515, .108, .506, .146, .071, .102, .041, light);
    label(name, x, -1.849, .005, .674, .181, '#18233f');
  }

  // Recessed directional pad with a single extruded cross.
  const dx = -6.083, dy = .318;
  shade(dx+.02, dy-.03, .004, 2.55, 2.55, .44);
  disk(dx, dy, .025, .981, .083, .03, ridge);
  ring(dx, dy, .031, .974, .015, trim);
  disk(dx, dy, .045, .895, .059, .026, seam);
  disk(dx, dy, .06, .846, .052, .024, dark);
  const arm = .754, half = .245;
  const outline = [
    [half,arm], [-half,arm], [-half,half], [-arm,half], [-arm,-half], [-half,-half],
    [-half,-arm], [half,-arm], [half,-half], [arm,-half], [arm,half], [half,half],
  ];
  solid('pad', () => new T.Shape(outline.map(([x,y]) => new T.Vector2(x,y))), dx,dy,.248,.219,.062,navy);
  disk(dx, dy, .258, .171, .021, .008, black);
  ring(dx, dy, .263, .138, .011, light);
  for (let i=0; i<4; i++) {
    const angle = PI*i/2;
    const arrow = solid('arrow', () => {
      const s = new T.Shape();
      s.moveTo(-.095,-.055); s.lineTo(.095,-.055); s.lineTo(0,.07); s.closePath();
      return s;
    }, dx-.588*sin(angle), dy+.588*cos(angle), .27, .02, .009, steel);
    arrow.rotation.z = angle;
  }

  for (const [x, y, name, top, lower] of [[5.626,.035,'B',navy,black], [6.55,.675,'A',accent,rim]]) {
    shade(x+.033, y-.075, .007, 1.47, 1.47, .66);
    disk(x, y, .029, .538, .078, .037, ridge);
    ring(x, y, .032, .527, .015, trim);
    disk(x, y, .065, .473, .081, .038, black);
    disk(x, y, .165, .402, .162, .048, lower);
    disk(x, y, .249, .389, .176, .071, top);
    label(name, x, y, .252, .28, .296);
  }
  for (let row=0; row<3; row++) {
    for (let i=0; i<6; i++) {
      const x = 5.403+(i+row%2*.5)*.235, y = -1.77+row*.218;
      disk(x, y-.015, .007, .081, .021, .007, trim);
      disk(x, y, .012, .073, .019, .007, ridge);
      disk(x, y+.009, .024, .055, .014,.005, black);
    }
  }
  for (let i=0; i<8; i++) box(-6.68+i*.166, 1.966, .019, .084, .233, .042, .04, .016, i<3 ? ridge : trim);
  disk(-6.483, 2.436, .053, .079, .071, .028, seam);
  disk(-6.483, 2.436, .071, .049, .05, .021, new T.MeshBasicMaterial({color: '#5bffb6'}));
  label('POWER', -5.884, 2.43, .007, .793, .192, '#18233f');
  for (const x of [-6.826, 6.826]) {
    for (const y of [-2.51, 2.51]) {
      disk(x, y, .012, .085, .039, .016, ridge);
      disk(x, y, .024, .061, .028, .01, seam);
      box(x, y, .031, .079, .019, .008, .013, .005, black).rotation.z = -.45;
    }
  }
}

function buildSky(T, scene, width, height) {
  const small = Math.min(width, height);
  const uniforms = {time: {value: 0}, zoom: {value: 0}, view: {value: new T.Vector2(width/small, height/small)}};
  const sky = new T.Mesh(new T.PlaneGeometry(2, 2), new T.ShaderMaterial({
    depthTest: false, depthWrite: false, uniforms, fragmentShader: skyShader,
    vertexShader: 'varying vec2 st; void main() {st=uv; gl_Position=vec4(position.xy,.9999,1.);}',
  }));
  sky.frustumCulled = false;
  sky.renderOrder = -100;
  scene.add(sky);

  const colors = [0x62e3ff, 0x997bff, 0x96caff, 0xffcf63, 0xffffff].map(color => new T.MeshBasicMaterial({color}));
  const bar = new T.BoxGeometry(1, 1, 1);
  const stars = Array.from({length: 32}, (_, i) => {
    const star = new T.Group();
    const size = .022 + (i%4)*.012;
    for (const turn of [0, PI/2]) {
      const arm = new T.Mesh(bar, colors[i%colors.length]);
      arm.scale.set(size*3, size*.77, .019);
      arm.rotation.z = turn;
      star.add(arm);
    }
    scene.add(star);
    return star;
  });
  return (time, zoom) => {
    uniforms.time.value = time;
    uniforms.zoom.value = zoom;
    stars.forEach((star, i) => {
      const angle = 2*PI*(i*17.13%1) + .025*time;
      const radius = (.395 + .32*((i*11.26531 + time*.107)%1))*1.83;
      star.position.set(cos(angle)*radius*16, -.75 + sin(angle)*radius*16*height/width, -5);
      star.scale.setScalar(.71 + .295*cos(5*time+i) + .18*zoom);
    });
  };
}

const clamp = n => Math.min(1, Math.max(0, n));
const smooth = n => clamp(n)**2 * (3 - 2*clamp(n));
const pulse = (frame, center, falloff) => Math.exp(-((frame-center)**2)/falloff);

export function createHandheld(T, spec, width, height, images) {
  validateHandheld(spec);
  const sources = [spec.screen, spec.alternate].map(key => {
    const image = images?.[key];
    const w = image?.naturalWidth ?? image?.width, h = image?.naturalHeight ?? image?.height;
    if (!(w > 0 && h > 0)) throw new Error('Missing or unloaded handheld image: ' + key);
    const ratio = w / h;
    return {image, crop: new T.Vector2(Math.min(1, lcdAspect/ratio), Math.min(1, ratio/lcdAspect))};
  });

  const renderer = new T.WebGLRenderer({antialias: true, alpha: false});
  renderer.setSize(width, height, false);
  const scene = new T.Scene(), gear = new T.Group();
  scene.add(gear);
  const camera = new T.PerspectiveCamera(30, width/height, 1, 200);
  const sky = buildSky(T, scene, width, height);
  const shine = {value: 0};
  // Both input images and the custom shader use display RGB.
  const textures = sources.map(({image}) => {
    const texture = new T.Texture(image);
    texture.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
    texture.needsUpdate = true;
    return texture;
  });
  const lcd = new T.ShaderMaterial({
    vertexShader: surfaceVertex, fragmentShader: lcdShader,
    uniforms: {
      firstImage: {value: textures[0]}, firstCrop: {value: sources[0].crop},
      secondImage: {value: textures[1]}, secondCrop: {value: sources[1].crop},
      progress: {value: 0}, sweep: {value: 0}, shine,
    },
  });
  buildBody(T, gear, spec, shine, lcd);

  // Crop to fill at the two ends. Pull back enough to show both shoulders
  // in the middle, allowing the device to use more of a narrow frame.
  const closeScale = Math.max(width, height*lcdAspect) / lcdWidth;
  const fitWidth = Math.min(width, height*lcdAspect);
  const narrow = clamp(1 - width/height/lcdAspect);
  const focal = height*.5 / Math.tan(PI/12);
  let disposed = false;
  return {
    draw(ctx, seconds) {
      if (disposed) throw new Error('Handheld renderer disposed');
      // Keep the original 30 fps key poses, evaluating subframes on every seek.
      const frame = Math.max(0, Math.min(104, seconds*30)), t = frame/30;
      const angle = (t-.68)*2.23;
      const zoom = (1-clamp(frame/22))**3 + (1-clamp((104-frame)/20))**3;
      const k = 1 - zoom;
      const roll = k*(-.049*cos(angle) - .169*pulse(frame,8,31) + .115*pulse(frame,94,30));
      const pitch = k*(-.067 + .088*sin(angle-.68) + .186*pulse(frame,9,41));
      const yaw = k*(.282*cos(angle) - .095*pulse(frame,12,62) + .15*pulse(frame,92,41));
      gear.rotation.set(pitch, yaw, roll, 'YXZ');
      gear.position.set(k*.16*sin(angle*.84), k*(-.862+.059*sin(3*t))-lcdY*zoom, 0);
      const midScale = fitWidth*((1447 - 35*cos(angle*1.7))/1920 + narrow*.15) / bodyWidth;
      camera.position.z = focal / (k*midScale + zoom*closeScale) + lcdZ*zoom;

      sky(t, zoom);
      shine.value = sin(t*2.8);
      lcd.uniforms.progress.value = smooth((frame-16)/11);
      lcd.uniforms.sweep.value = smooth(frame/20)*(1-smooth((frame-84)/20));
      renderer.render(scene, camera);
      ctx.drawImage(renderer.domElement, 0, 0, width, height);
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      const resources = new Set(textures);
      scene.traverse(part => {
        if (!part.isMesh) return;
        resources.add(part.geometry);
        resources.add(part.material);
        if (part.material.map) resources.add(part.material.map);
      });
      for (const resource of resources) resource.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
    },
  };
}
