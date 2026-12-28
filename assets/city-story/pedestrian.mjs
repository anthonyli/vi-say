// SPDX-License-Identifier: Apache-2.0
// Y up, local +Z forward. Metres before the caller applies a uniform scale.
// Model the support foot in ground coordinates and solve the knee, so that a
// walker can be sampled at arbitrary camera frames without integrating time.
const tau = 2 * Math.PI;
const { sin, cos, sqrt, hypot } = Math;
const upper = 0.432,
  lower = 0.43;
const sides = [-1, 1];

export function strideAt(seconds, { period = 1.08, step = 0.54, phase = 0 } = {}) {
  if (
    ![seconds, period, step, phase].every(Number.isFinite) ||
    period < 0.7 ||
    period > 2 ||
    step < 0.2 ||
    step > 0.59
  )
    throw Error('步态需要有限的时间、步长和周期');
  const time = seconds / period + phase;
  const u = time - Math.floor(time);
  const advance = (seconds * 2 * step) / period;
  const sway = -0.015 * sin(tau * u);
  const feet = sides.map((side) => {
    const t = (u + (side > 0 ? 0.5 : 0)) % 1;
    const grounded = t <= 0.5;
    const swing = 2 * t - 1;
    const z = step * (grounded ? 0.5 - 2 * t : swing - sin(tau * swing) / Math.PI - 0.5);
    const lift = grounded ? 0 : 0.135 * sin(Math.PI * swing) ** 2;
    const y = 0.086 + lift;
    return {
      x: side * 0.092 + sway,
      y,
      z,
      grounded,
      toe: grounded ? 0 : 0.26 * sin(tau * swing) * sin(Math.PI * swing) ** 2,
    };
  });
  // At takeoff the trailing foot still moves back slightly. Lower the pelvis
  // for that part of a long step rather than stretching a fully extended knee.
  const reach = upper + lower - 0.002;
  const height = Math.min(
    0.909 - 0.022 * cos(tau * 2 * u),
    ...feet.map(({ y, z }) => y + sqrt(reach ** 2 - sway ** 2 - z ** 2)),
  );
  const legs = feet.map(({ x, y, z, grounded, toe }) => {
    const sagittal = hypot(z, height - y);
    const d = hypot(sagittal, sway);
    const along = (upper ** 2 - lower ** 2 + d ** 2) / (2 * d);
    const offset = sqrt(Math.max(0, upper ** 2 - along ** 2));
    const knee = [
      x - (sway * along) / d,
      height + (along * (y - height)) / d + (offset * z) / sagittal,
      (along * z) / d + (offset * (height - y)) / sagittal,
    ];
    return { hip: [x, height, 0], knee, ankle: [x - sway, y, z], grounded, toe };
  });
  return { height, sway, advance, legs, turn: cos(tau * u) };
}

// Static people use the same landmarks, including contact with a 46 cm seat.
function pose(role, seconds, seed, gait) {
  if (role === 'walk') return strideAt(seconds, gait);
  const seat = role === 'dine';
  const height = seat ? 0.564 : 0.925;
  const bias = sin(seed * 31.7);
  const legs = sides.map((side) => {
    const x = side * 0.094;
    const z = side * bias * 0.098;
    return {
      hip: [x, height, 0],
      knee: [x * 1.14, 0.503, seat ? 0.407 : 0.049 + z * 0.41],
      ankle: [x * 1.29, 0.086, (seat ? 0.375 : 0) + z],
      toe: 0,
    };
  });
  return { height, legs, sway: 0, advance: 0, turn: bias * 0.13 };
}

// One draw per independently moving rigid part. Each part's rings share normals
// around the full circumference. Caps are rounded off with extra end rings.
function sculpt(T) {
  const positions = [],
    colors = [],
    indices = [];
  const ring = (rgb, sections, n = 10) => {
    const first = positions.length / 3;
    const c = new T.Color(rgb);
    for (const [y, w, d, x = 0, z = 0] of sections) {
      for (let i = 0; i < n; i++) {
        const a = (tau * i) / n;
        positions.push(x + w * cos(a), y, z + d * sin(a));
        colors.push(c.r, c.g, c.b);
      }
    }
    for (let j = 1; j < sections.length; j++) {
      const base = first + (j - 1) * n;
      for (let i = 0; i < n; i++) {
        const a = base + i,
          b = base + ((i + 1) % n);
        indices.push(a, a + n, b, b, a + n, b + n);
      }
    }
  };
  const oval = (color, x, y, z, w, h, d, n = 8) => {
    ring(
      color,
      [-1, -0.68, 0, 0.68, 1].map((t) => [y + t * h, w * sqrt(1 - t * t), d * sqrt(1 - t * t), x, z]),
      n,
    );
  };
  function mesh(material) {
    const g = new T.BufferGeometry();
    g.setAttribute('position', new T.Float32BufferAttribute(positions, 3));
    g.setAttribute('color', new T.Float32BufferAttribute(colors, 3));
    g.setIndex(indices);
    g.computeVertexNormals();
    return new T.Mesh(g, material);
  }
  return { ring, oval, mesh };
}

const palette = {
  coats: [0x4f6663, 0x893c34, 0x373f4b, 0x414651, 0x987e60, 0x284963, 0x726958, 0x96856a, 0x74484b],
  trousers: [0x22262c, 0x45474b, 0x343c4b, 0x24313b, 0x383639],
  hair: [0x281c19, 0x261c1b, 0x352623, 0x16171d, 0x1b1918],
  skin: [0xc98b67, 0xe4ad82, 0xe4af94, 0xbb835f, 0xd99c77],
};

function outfit(seed, role) {
  const colors = {};
  for (const [key, list] of Object.entries(palette))
    colors[key] = list[Math.floor(list.length * (0.5 + 0.499 * sin(14.35 * seed + key.length * 2.3)))];
  colors.shoe = seed % 3 ? 0x252323 : 0x5c473a;
  colors.apron = seed % 2 ? 0x282d36 : 0x7b4338;
  colors.scarf = seed % 2 ? 0xc49962 : 0x9b6156;
  colors.sole = seed % 4 ? 0x191818 : 0xc9c7b9;
  colors.shirt = role === 'serve' ? 0xe0d9c7 : 0xd3c3ab;
  return colors;
}

function face(b, c, seed, vendor) {
  const { ring, oval } = b;
  const tone = c.skin;
  ring(
    tone,
    [
      [-0.111, 0.028, 0.037, 0, 0.035],
      [-0.092, 0.053, 0.073, 0, 0.021],
      [-0.067, 0.07, 0.088, 0, 0.01],
      [-0.02, 0.077, 0.093, 0, 0.008],
      [0.014, 0.079, 0.095, 0, 0.006],
      [0.079, 0.074, 0.079],
      [0.11, 0.048, 0.05],
      [0.122, 0.002, 0.002],
    ],
    14,
  );
  for (const k of sides) {
    oval(tone, k * 0.077, -0.025, -0.009, 0.012, 0.025, 0.015);
    oval(0x392520, k * 0.032, -0.013, 0.095, 0.012, 0.0034, 0.003, 6);
    oval(c.hair, k * 0.032, 0.002, 0.094, 0.017, 0.0036, 0.0035, 6);
  }
  ring(
    tone,
    [
      [-0.051, 0.013, 0.012, 0, 0.098],
      [-0.042, 0.011, 0.016, 0, 0.107],
      [0.007, 0.007, 0.007, 0, 0.095],
    ],
    6,
  );
  oval(0x8f5340, 0, -0.07, 0.096, 0.019, 0.0031, 0.003, 6);
  const long = seed % 3 === 0 && !vendor;
  ring(
    c.hair,
    [
      [-0.079, 0.068, 0.048, 0, -0.063],
      [-0.035, 0.084, 0.065, 0, -0.05],
      [0.02, 0.088, 0.087, 0, -0.019],
      [0.05, 0.089, 0.101, 0, -0.001],
      [0.111, 0.068, 0.083, 0, -0.007],
      [0.135, 0.031, 0.045, 0, -0.019],
      [0.138, 0.005, 0.008, 0, -0.01],
    ],
    12,
  );
  if (long) {
    ring(
      c.hair,
      [
        [-0.239, 0.079, 0.049, 0, -0.086],
        [-0.16, 0.099, 0.052, 0, -0.065],
        [-0.035, 0.087, 0.057, 0, -0.054],
      ],
      10,
    );
    oval(c.hair, 0, 0.077, -0.093, 0.06, 0.069, 0.061);
  } else if (!vendor && seed % 4 === 1) {
    oval(c.hair, -0.026, 0.068, 0.065, 0.069, 0.038, 0.046);
  }
  if (vendor) {
    ring(
      0xe9e5d5,
      [
        [0.036, 0.088, 0.109],
        [0.06, 0.094, 0.117],
        [0.117, 0.089, 0.104],
        [0.142, 0.063, 0.089],
        [0.149, 0, 0],
      ],
      12,
    );
    ring(
      0x9c7661,
      [
        [0.044, 0.09, 0.112],
        [0.052, 0.093, 0.116],
      ],
      12,
    );
  }
}

function torso(b, c, seed, role) {
  const seat = role === 'dine';
  const vendor = role === 'serve';
  const shell = vendor ? c.shirt : c.coats;
  const hem = seat || vendor ? -0.02 : seed % 4 ? -0.064 : -0.153;
  const w = seed % 3 === 0 ? 0.905 : 1;
  b.ring(
    shell,
    [
      [hem, 0.182 * w, 0.137],
      [hem + 0.027, 0.186 * w, 0.14],
      [0.05, 0.178 * w, 0.135],
      [0.11, 0.17 * w, 0.121],
      [0.205, 0.163 * w, 0.128],
      [0.33, 0.183 * w, 0.134],
      [0.425, 0.19 * w, 0.112],
      [0.472, 0.174 * w, 0.091],
      [0.505, 0.105, 0.073],
      [0.512, 0.014, 0.011],
    ],
    14,
  );
  b.ring(
    c.skin,
    [
      [0.452, 0.069, 0.062],
      [0.524, 0.05, 0.056],
      [0.602, 0.045, 0.052],
    ],
    10,
  );
  b.ring(
    shell,
    [
      [0.454, 0.132, 0.105],
      [0.499, 0.104, 0.088],
      [0.527, 0.078, 0.079],
    ],
    12,
  );
  b.ring(
    0x353438,
    [
      [hem, 0.005, 0.004, 0, 0.137],
      [0.06, 0.005, 0.004, 0, 0.134],
      [0.19, 0.005, 0.004, 0, 0.131],
      [0.33, 0.005, 0.004, 0, 0.134],
      [0.465, 0.005, 0.004, 0, 0.094],
    ],
    6,
  );
  if (vendor) {
    b.ring(
      c.apron,
      [
        [-0.222, 0.187, 0.046, 0, 0.099],
        [0.189, 0.172, 0.042, 0, 0.11],
        [0.409, 0.133, 0.031, 0, 0.104],
      ],
      12,
    );
    for (const s of sides)
      b.ring(
        c.apron,
        [
          [0.369, 0.018, 0.016, s * 0.084, 0.118],
          [0.481, 0.018, 0.012, s * 0.091, 0.072],
          [0.499, 0.018, 0.012, s * 0.091, -0.045],
        ],
        6,
      );
  } else if (seed % 3 === 1) {
    b.ring(
      c.scarf,
      [
        [0.433, 0.111, 0.117],
        [0.455, 0.123, 0.126],
        [0.512, 0.102, 0.102],
        [0.537, 0.081, 0.09],
      ],
      12,
    );
    b.ring(c.scarf, [
      [0.197, 0.043, 0.021, 0.068, 0.139],
      [0.327, 0.047, 0.022, 0.054, 0.137],
      [0.47, 0.045, 0.021, 0.043, 0.103],
    ]);
  } else if (seed % 3 === 2) {
    b.ring(
      0x362a24,
      [
        [-0.051, 0.016, 0.017, -0.167, 0.099],
        [0.124, 0.016, 0.015, -0.102, 0.122],
        [0.343, 0.016, 0.015, 0.05, 0.14],
        [0.471, 0.014, 0.017, 0.13, 0.087],
        [0.492, 0.014, 0.016, 0.132, -0.028],
      ],
      7,
    );
    b.oval(0x604733, -0.178, 0.023, 0.058, 0.075, 0.109, 0.107);
  }
}

// Solve in the actor's local coordinates. The palm centre sits 301 mm from
// the elbow on the -Y axis. Never stretch an arm to hit an unreachable prop.
export function armAt(T, shoulder, grip, side = -1) {
  if (
    ![shoulder, grip].every((p) => p?.isVector3 && p.toArray().every(Number.isFinite)) ||
    !sides.includes(side)
  )
    throw Error('请检查肩、掌心和手臂方向');
  const upper = 0.295,
    lower = 0.301;
  const length = grip.distanceTo(shoulder);
  if (length <= Math.abs(lower - upper) || length >= upper + lower) throw Error('手柄超出手臂可达范围');
  const aim = grip.clone().sub(shoulder).normalize();
  const bend = new T.Vector3(0.765 * side, -1.55, 0);
  bend.addScaledVector(aim, -bend.dot(aim));
  if (bend.lengthSq() < 1e-9) bend.set(0, 0, -1).addScaledVector(aim, aim.z);
  const projection = (upper * upper - lower * lower + length * length) / (2 * length);
  const elbow = shoulder
    .clone()
    .addScaledVector(aim, projection)
    .addScaledVector(bend.normalize(), Math.sqrt(Math.max(0, upper * upper - projection * projection)));
  const rotate = (from, to) =>
    new T.Quaternion().setFromUnitVectors(new T.Vector3(0, -1, 0), to.clone().sub(from).normalize());
  return { elbow, upper: rotate(shoulder, elbow), lower: rotate(elbow, grip) };
}

export function pedestrian(
  T,
  { name, seed = 1, role = 'walk', duration = 8, fps = 24, gait = {}, material } = {},
) {
  if (
    typeof name !== 'string' ||
    !/^[a-zA-Z][a-zA-Z0-9_]*$/.test(name) ||
    !Number.isSafeInteger(seed) ||
    seed < 0 ||
    !['walk', 'wait', 'serve', 'dine', 'look'].includes(role)
  )
    throw Error('请使用唯一的模型名、非负种子和受支持的姿态');
  const walking = role === 'walk';
  if (
    walking &&
    (!Number.isFinite(duration) ||
      duration <= 0 ||
      !Number.isInteger(fps) ||
      fps < 1 ||
      fps > 120 ||
      duration * fps > 12000)
  )
    throw Error('步行动画的时长或帧率无效');
  const root = new T.Group();
  root.name = name;
  const fabric = material ?? new T.MeshStandardMaterial({ vertexColors: true, roughness: 0.83 });
  const c = outfit(seed, role);
  const parts = new Map();
  const tracks = [];
  function part(id, draw) {
    const builder = sculpt(T);
    draw(builder);
    const mesh = builder.mesh(fabric);
    mesh.name = name + '_' + id;
    root.add(mesh);
    parts.set(id, { mesh, positions: [], rotations: [] });
  }
  part('coat', (b) => torso(b, c, seed, role));
  part('head', (b) => face(b, c, seed, role === 'serve'));
  const sleeve = role === 'serve' ? c.shirt : c.coats;
  for (const k of [0, 1]) {
    part('thigh' + k, (b) =>
      b.ring(c.trousers, [
        [-0.457, 0.045, 0.042],
        [-0.42, 0.069, 0.074],
        [-0.271, 0.079, 0.091],
        [-0.089, 0.089, 0.106],
        [0.051, 0.079, 0.103],
        [0.083, 0, 0],
      ]),
    );
    part('calf' + k, (b) =>
      b.ring(c.trousers, [
        [-0.407, 0.06, 0.071],
        [-0.38, 0.063, 0.065],
        [-0.316, 0.055, 0.064],
        [-0.148, 0.068, 0.077, 0, -0.009],
        [-0.038, 0.065, 0.069],
        [0.001, 0.07, 0.075],
        [0.048, 0, 0],
      ]),
    );
    part('shoe' + k, (b) => {
      b.ring(
        c.sole,
        [
          [-0.086, 0, 0, 0, 0.07],
          [-0.086, 0.058, 0.133, 0, 0.07],
          [-0.062, 0.06, 0.132, 0, 0.07],
        ],
        12,
      );
      b.ring(c.shoe, [
        [-0.062, 0.059, 0.132, 0, 0.07],
        [-0.023, 0.057, 0.129, 0, 0.063],
        [0.008, 0.054, 0.089, 0, 0.034],
        [0.044, 0.053, 0.069],
        [0.055, 0, 0],
      ]);
    });
    part('upper' + k, (b) =>
      b.ring(sleeve, [
        [-0.333, 0, 0],
        [-0.287, 0.059, 0.064],
        [-0.13, 0.074, 0.075],
        [-0.028, 0.076, 0.078],
        [0.011, 0.068, 0.069],
        [0.05, 0.044, 0.043],
        [0.073, 0, 0],
      ]),
    );
    part('lower' + k, (b) => {
      b.ring(sleeve, [
        [-0.251, 0.044, 0.046],
        [-0.212, 0.05, 0.051],
        [-0.158, 0.052, 0.062],
        [-0.044, 0.063, 0.062],
        [0.017, 0.056, 0.061],
        [0.046, 0.031, 0.034],
      ]);
      b.ring(c.trousers, [
        [-0.255, 0.046, 0.047],
        [-0.231, 0.047, 0.048],
      ]);
      b.oval(c.skin, 0, -0.301, 0, 0.036, 0.074, 0.033);
      b.oval(c.skin, k === 0 ? 0.026 : -0.026, -0.284, 0.014, 0.015, 0.029, 0.016, 6);
      if (role === 'look' && k === 0) {
        b.ring(
          0x141922,
          [
            [-0.414, 0.047, 0.007, 0, 0.03],
            [-0.268, 0.047, 0.007, 0, 0.03],
          ],
          8,
        );
      }
      if (role === 'dine' && k === 1) {
        for (const dx of [-0.007, 0.007]) {
          b.ring(
            0x654223,
            [
              [-0.493, 0.003, 0.003, dx * 1.65, -0.063],
              [-0.231, 0.005, 0.005, dx, 0.026],
            ],
            5,
          );
        }
      }
    });
  }
  const zero = new T.Vector3(0, -1, 0);
  const rotate = (x, y, z) => new T.Quaternion().setFromEuler(new T.Euler(x, y, z, 'YXZ'));
  const direction = (a, b) =>
    new T.Quaternion().setFromUnitVectors(zero, new T.Vector3().subVectors(b, a).normalize());
  const vec = (tuple) => new T.Vector3(...tuple);
  function set(id, p, q) {
    const part = parts.get(id);
    if (part.last && part.last.dot(q) < 0) q.set(-q.x, -q.y, -q.z, -q.w);
    if (!part.last) {
      part.mesh.position.copy(p);
      part.mesh.quaternion.copy(q);
    }
    part.positions.push(...p);
    part.rotations.push(...q);
    part.last = q;
  }
  const moving = walking ? Math.ceil(duration * fps) : 0;
  const times = [],
    path = [];
  for (let i = 0; i <= moving; i++) {
    const t = walking ? Math.min(duration, i / fps) : 0;
    times.push(t);
    const { legs, height, sway, advance, turn } = pose(role, t, seed, gait);
    const lean = role === 'dine' ? 0.135 : role === 'serve' ? 0.097 : walking ? 0.052 : 0.016;
    const body = rotate(lean, turn * 0.123, walking ? sway * 1.19 : 0);
    const center = new T.Vector3(sway, height, 0);
    const torsoPoint = (...xyz) => vec(xyz).applyQuaternion(body).add(center);
    set('coat', center, body);
    set(
      'head',
      torsoPoint(0, 0.631, 0.021),
      rotate(
        lean + (role === 'look' ? 0.386 : role === 'dine' ? 0.26 : 0.067),
        0.17 * sin(7.713 * seed) + turn * 0.037,
        walking ? sway * 0.4 : 0,
      ),
    );
    for (let k = 0; k < 2; k++) {
      const side = sides[k],
        { hip, knee, ankle, toe } = legs[k];
      set('thigh' + k, vec(hip), direction(vec(hip), vec(knee)));
      set('calf' + k, vec(knee), direction(vec(knee), vec(ankle)));
      set('shoe' + k, vec(ankle), rotate(toe, side * 0.065, 0));
      const shoulder = torsoPoint(0.194 * side, 0.409, 0.007);
      let angle = -0.114;
      let elbowBend = 0.24;
      if (walking) angle = 0.34 * side * turn - 0.058;
      if (role === 'look' && (k === 0 || seed % 2)) {
        angle = 0.457;
        elbowBend = 1.597;
      }
      if (role === 'wait' && k === 1 && seed % 3 === 0) {
        angle = 0.137;
        elbowBend = 1.481;
      }
      if (role === 'dine' || role === 'serve') {
        angle = 0.371 + 0.165 * k;
        elbowBend = 1.18 + 0.267 * k;
      }
      const q = rotate(-angle, 0, side * 0.163);
      const elbow = new T.Vector3(0, -0.295, 0).applyQuaternion(q).add(shoulder);
      const fore = rotate(
        -angle - elbowBend,
        -side * (elbowBend > 1 ? 0.578 : 0.095),
        elbowBend > 1 ? -0.064 * side : 0.007 * side,
      );
      set('upper' + k, shoulder, q);
      set('lower' + k, elbow, fore);
    }
    path.push(0, 0, advance);
  }
  if (walking) {
    tracks.push(new T.VectorKeyframeTrack(root.name + '.position', times, path));
    for (const { mesh, positions, rotations } of parts.values()) {
      tracks.push(new T.VectorKeyframeTrack(mesh.name + '.position', times, positions));
      tracks.push(new T.QuaternionKeyframeTrack(mesh.name + '.quaternion', times, rotations));
    }
  }
  return { root, tracks };
}
