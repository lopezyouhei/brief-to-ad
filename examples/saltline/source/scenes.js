import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const W = 720, H = 1280, TAU = Math.PI * 2;
const NAVY = '#12324a', LEMON = '#f7c93e', FOAM = '#f4efe4', CORAL = '#f2694b', SKY = '#8ecbe0';

const canvas = document.querySelector('canvas');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
renderer.setSize(W, H, false);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.NeutralToneMapping;

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(32, W / H, 0.1, 200);
scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;
scene.environmentIntensity = 0.55;

const sun = new THREE.DirectionalLight('#fff3dc', 2.6);
sun.position.set(-4, 8, 6);
sun.castShadow = true;
sun.shadow.mapSize.set(1024, 1024);
Object.assign(sun.shadow.camera, { left: -6, right: 6, top: 7, bottom: -5 });
sun.shadow.radius = 6;
scene.add(sun);

let seed = 7;
const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
const smooth = (a, b, x) => { const k = Math.min(1, Math.max(0, (x - a) / (b - a))); return k * k * (3 - 2 * k); };

function canvasTexture(w, h, draw) {
  const c = Object.assign(document.createElement('canvas'), { width: w, height: h });
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

const label = canvasTexture(700, 1600, (g, w, h) => {
  g.fillStyle = LEMON; g.fillRect(0, 0, w, h);
  g.fillStyle = NAVY; g.fillRect(0, h * 0.60, w, h * 0.40);
  g.fillStyle = FOAM;
  g.beginPath(); g.moveTo(0, h * 0.60);
  for (let x = 0; x <= w; x += 5) g.lineTo(x, h * 0.60 + Math.sin(x / w * TAU * 1.5) * 26);
  for (let x = w; x >= 0; x -= 5) g.lineTo(x, h * 0.625 + Math.sin(x / w * TAU * 1.5) * 26);
  g.fill();
  g.save(); g.translate(w * 0.5, h * 0.34); g.rotate(-Math.PI / 2);
  g.fillStyle = NAVY; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.font = '900 168px "Inter Display", Inter'; g.fillText('Saltline', 0, 0);
  g.restore();
  g.fillStyle = FOAM; g.textAlign = 'center';
  g.font = '800 62px Inter'; g.fillText('Citrus', w / 2, h * 0.74);
  g.font = '500 44px Inter'; g.fillText('Electrolyte mix', w / 2, h * 0.785);
  g.fillStyle = LEMON; g.font = '700 40px Inter'; g.fillText('Zero sugar', w / 2, h * 0.86);
});

function sachet() {
  const w = 1.12, h = 2.56, geo = new THREE.PlaneGeometry(w, h, 48, 140), p = geo.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i) / (w / 2), y = p.getY(i) / (h / 2);
    const end = smooth(1, 0.72, Math.abs(y));
    const crimp = Math.abs(y) > 0.915 ? Math.sin(p.getY(i) * 210) * 0.006 : 0;
    const crease = Math.sin(x * 7 + y * 3) * 0.008 * smooth(0.55, 0.9, Math.abs(y)) * end;
    p.setZ(i, 0.19 * Math.sqrt(Math.max(0, 1 - x * x)) * end + crimp + crease + 0.004);
  }
  geo.computeVertexNormals();
  const mat = new THREE.MeshPhysicalMaterial({ map: label, roughness: 0.36, metalness: 0.12, clearcoat: 0.35, clearcoatRoughness: 0.3 });
  const front = new THREE.Mesh(geo, mat), back = new THREE.Mesh(geo, mat);
  back.rotation.y = Math.PI;
  const g = new THREE.Group();
  g.add(front, back);
  g.traverse(o => { o.castShadow = o.receiveShadow = true; });
  return g;
}

function floor(color, y = 0) {
  scene.background = new THREE.Color(color);
  // curved sweep, so there is no horizon line behind the product
  const pts = [];
  for (let i = 0; i <= 40; i++) {
    const a = Math.min(1, i / 20) * Math.PI / 2;
    pts.push(i <= 20 ? [-4 - Math.sin(a) * 4, 4 - Math.cos(a) * 4] : [-8, 4 + (i - 20) * 1.2]);
  }
  pts.unshift([14, 0]);
  const g = new THREE.PlaneGeometry(60, 1, 1, pts.length - 1), p = g.attributes.position;
  for (let i = 0; i < p.count; i++) { const [z, yy] = pts[Math.floor(i / 2)]; p.setXYZ(i, p.getX(i), yy + y, z); }
  g.computeVertexNormals();
  const m = new THREE.Mesh(g, new THREE.MeshStandardMaterial({ color, roughness: 0.95, side: THREE.DoubleSide, envMapIntensity: 0.6 }));
  m.receiveShadow = true;
  scene.add(m);
}

const lemonTex = canvasTexture(512, 512, (g, w) => {
  const c = w / 2;
  const disc = (r, f) => { g.fillStyle = f; g.beginPath(); g.arc(c, c, r, 0, TAU); g.fill(); };
  disc(256, '#f2bd22'); disc(236, '#fdf6d8');
  for (let i = 0; i < 10; i++) {
    const a = i / 10 * TAU, b = a + TAU / 10;
    g.fillStyle = i % 2 ? '#fbdc62' : '#f9d54e';
    g.beginPath(); g.moveTo(c + Math.cos((a + b) / 2) * 22, c + Math.sin((a + b) / 2) * 22);
    g.arc(c, c, 216, a + 0.05, b - 0.05); g.fill();
  }
});
function lemon(r = 0.8) {
  const face = new THREE.MeshPhysicalMaterial({ map: lemonTex, roughness: 0.25, clearcoat: 0.6 });
  const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, 0.13, 64), [new THREE.MeshStandardMaterial({ color: '#f2bd22', roughness: 0.5 }), face, face]);
  m.castShadow = m.receiveShadow = true;
  return m;
}

function glass(level = 0.7, tint = '#cfeaf0') {
  const g = new THREE.Group(), h = 2.3, r = 0.82;
  const wall = new THREE.Mesh(new THREE.CylinderGeometry(r, r * 0.86, h, 72, 1, true),
    new THREE.MeshPhysicalMaterial({ color: '#ffffff', transparent: true, opacity: 0.2, roughness: 0.03, side: THREE.DoubleSide, envMapIntensity: 2.4, depthWrite: false }));
  wall.position.y = h / 2; wall.renderOrder = 5;
  const rim = new THREE.Mesh(new THREE.TorusGeometry(r, 0.022, 12, 90), new THREE.MeshPhysicalMaterial({ color: '#ffffff', roughness: 0.05, transparent: true, opacity: 0.7, envMapIntensity: 2 }));
  rim.rotation.x = Math.PI / 2; rim.position.y = h; rim.renderOrder = 6;
  const base = new THREE.Mesh(new THREE.CylinderGeometry(r * 0.86, r * 0.84, 0.12, 72), new THREE.MeshPhysicalMaterial({ color: '#e9f6f8', transparent: true, opacity: 0.6, roughness: 0.05 }));
  base.position.y = 0.06; base.castShadow = true;
  const liquid = new THREE.Mesh(new THREE.CylinderGeometry(r * 0.96, r * 0.84, 1, 72), new THREE.MeshPhysicalMaterial({ color: tint, transparent: true, opacity: 0.72, roughness: 0.08, envMapIntensity: 1.3, depthWrite: false }));
  liquid.renderOrder = 3; liquid.castShadow = true;
  g.add(base, liquid, wall, rim);
  g.liquid = liquid;
  g.fill = v => { liquid.scale.y = v * h; liquid.position.y = 0.12 + v * h / 2; };
  g.fill(level);
  return g;
}

function instanced(n, geo, mat) {
  const m = new THREE.InstancedMesh(geo, mat, n);
  m.castShadow = true; m.frustumCulled = false;
  scene.add(m);
  const o = new THREE.Object3D();
  m.put = (i, x, y, z, s, rx = 0, ry = 0) => { o.position.set(x, y, z); o.rotation.set(rx, ry, 0); o.scale.setScalar(s); o.updateMatrix(); m.setMatrixAt(i, o.matrix); m.instanceMatrix.needsUpdate = true; };
  return m;
}

const look = (x, y, z, tx, ty, tz) => { camera.position.set(x, y, z); camera.lookAt(tx, ty, tz); };

const SCENES = {
  packshot() {
    const s = sachet();
    s.scale.setScalar(1.5);
    scene.add(s);
    return () => { s.rotation.y = -0.12; look(0, 0, 8.6, 0, 0, 0); };
  },
  hero() {
    floor('#2a7f92', -1.75);
    const s = sachet(), ring = new THREE.Mesh(new THREE.CylinderGeometry(1.25, 1.25, 0.34, 96), new THREE.MeshStandardMaterial({ color: FOAM, roughness: 0.7 }));
    ring.position.y = -1.58; ring.castShadow = ring.receiveShadow = true;
    s.scale.setScalar(1.12);
    scene.add(s, ring);
    return t => { s.rotation.set(0.03, -0.55 + t * 0.26, 0.05 * Math.sin(t)); s.position.y = 0.16 + Math.sin(t * 1.4) * 0.05; look(0, 0.45, 8.6 - t * 0.22, 0, -0.05, 0); };
  },
  pour() {
    floor('#e9dcc3');
    const g = glass(0.68, '#d8eef2'), s = sachet();
    scene.add(g, s);
    s.scale.setScalar(0.92);
    const n = 420, m = instanced(n, new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial({ color: '#ffd95a', roughness: 0.6 }));
    const q = Array.from({ length: n }, () => [rnd(), (rnd() - 0.5), (rnd() - 0.5), 0.014 + rnd() * 0.022, rnd() * 6]);
    const from = new THREE.Color('#d8eef2'), to = new THREE.Color('#f8dc6c');
    return t => {
      s.position.set(0.95, 4.02 + Math.sin(t * 5) * 0.025, 0); s.rotation.set(0.1, -0.25, 2.25 + Math.sin(t * 5) * 0.02);
      q.forEach(([p, x, z, r, a], i) => { const k = (t * 0.95 + p) % 1; m.put(i, 0.12 + x * (0.14 + k * 0.5), 3.15 - k * k * 1.55 - k * 0.1, z * (0.14 + k * 0.5), r, a + t * 4, a); });
      g.liquid.material.color.lerpColors(from, to, smooth(0.2, 4, t));
      look(0.2, 3.1, 10.4 - t * 0.2, 0.15, 2.25, 0);
    };
  },
  fizz() {
    floor('#f3a53c', -0.4);
    const g = glass(0.8, '#f9d95f'), l = lemon(0.6);
    l.rotation.set(1.25, 0.3, 0.2); l.position.set(0.18, 1.72, 0.1); l.renderOrder = 4;
    g.add(l); scene.add(g);
    const n = 260, m = instanced(n, new THREE.SphereGeometry(1, 12, 10), new THREE.MeshPhysicalMaterial({ color: '#ffffff', roughness: 0.05, transparent: true, opacity: 0.75, envMapIntensity: 2 }));
    m.renderOrder = 4; m.castShadow = false;
    const q = Array.from({ length: n }, () => [rnd(), rnd() * TAU, Math.sqrt(rnd()) * 0.7, 0.012 + rnd() * 0.03, 0.25 + rnd() * 0.4]);
    return t => {
      q.forEach(([p, a, r, s, v], i) => { const k = (p + t * v) % 1; m.put(i, Math.cos(a + t * 0.3) * r, 0.15 + k * 1.78, Math.sin(a + t * 0.3) * r, s * (0.5 + k)); });
      l.position.y = 1.72 + Math.sin(t * 2) * 0.03;
      look(1.2 - t * 0.35, 1.9, 5.7, 0, 1.12, 0);
    };
  },
  row() {
    floor('#f0cdb8', -1.45);
    for (let i = -3; i < 7; i++) { const s = sachet(); s.position.set(i * 1.45, -0.15, (i % 2) * 0.35); s.rotation.set(-0.06, 0.18, 0); scene.add(s); }
    return t => look(-1.4 + t * 0.75, 0.9, 7.6, -0.6 + t * 0.75, -0.1, 0);
  },
  citrus() {
    scene.background = new THREE.Color('#2f8f86');
    const f = new THREE.Mesh(new THREE.PlaneGeometry(40, 40), new THREE.MeshStandardMaterial({ color: '#2f8f86', roughness: 0.9 }));
    f.rotation.x = -Math.PI / 2; f.receiveShadow = true; scene.add(f);
    const s = sachet(); s.rotation.set(-Math.PI / 2, 0, 0.32); s.position.y = 0.24; s.scale.setScalar(1.15); scene.add(s);
    const ls = [[-1.5, -1.9, .85], [1.55, -2.1, .7], [-1.75, 1.5, .7], [1.5, 1.75, .95], [0.1, -3.4, .8], [-0.4, 3.4, .75]].map(([x, z, r]) => { const l = lemon(r); l.position.set(x, 0.08, z); scene.add(l); return l; });
    return t => { ls.forEach((l, i) => { l.rotation.y = t * (i % 2 ? 0.35 : -0.35) + i; }); s.rotation.z = 0.32 - t * 0.05; camera.up.set(Math.sin(t * 0.05), 0, -1); look(0, 11 - t * 0.35, 0.01, 0, 0, 0); };
  },
  road() {
    scene.background = canvasTexture(8, 512, (g, w, h) => { const l = g.createLinearGradient(0, 0, 0, h); l.addColorStop(0, '#2b5876'); l.addColorStop(0.45, '#f39a5b'); l.addColorStop(0.62, '#ffd98a'); g.fillStyle = l; g.fillRect(0, 0, w, h); });
    scene.fog = new THREE.Fog('#f7b878', 18, 75);
    const flat = (w, l, c, x, y) => { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, l), new THREE.MeshStandardMaterial({ color: c, roughness: 1 })); m.rotation.x = -Math.PI / 2; m.position.set(x, y, -40); scene.add(m); return m; };
    flat(200, 160, '#c98a4e', 0, -0.02); flat(5, 160, '#38434f', 0, 0);
    const d = instanced(30, new THREE.BoxGeometry(0.16, 0.01, 1.8), new THREE.MeshStandardMaterial({ color: '#f6e6c4' }));
    const posts = instanced(60, new THREE.BoxGeometry(0.1, 1.1, 0.1), new THREE.MeshStandardMaterial({ color: '#f4efe4' }));
    const shrubs = instanced(90, new THREE.IcosahedronGeometry(1, 1), new THREE.MeshStandardMaterial({ color: '#7d6b3a', roughness: 1, flatShading: true }));
    const sh = Array.from({ length: 90 }, () => [(rnd() < 0.5 ? -1 : 1) * (4 + rnd() * 16), rnd() * 75, 0.25 + rnd() * 0.5]);
    const disc = new THREE.Mesh(new THREE.CircleGeometry(6.5, 80), new THREE.MeshBasicMaterial({ color: '#fff0c4', fog: false })); disc.position.set(3, 6, -90); scene.add(disc);
    for (let i = 0; i < 9; i++) { const m = new THREE.Mesh(new THREE.ConeGeometry(12, 5 + rnd() * 6, 5), new THREE.MeshStandardMaterial({ color: '#a0573f', flatShading: true, roughness: 1 })); m.position.set(-52 + i * 13, 1, -72); m.rotation.y = rnd() * 3; scene.add(m); }
    sun.position.set(6, 5, -10);
    return t => {
      const z = t * 5.2, step = Math.abs(Math.sin(t * 8.2));
      for (let i = 0; i < 30; i++) d.put(i, 0, 0.01, 4 - ((i * 4 - z) % 120 + 120) % 120, 1);
      for (let i = 0; i < 60; i++) posts.put(i, i % 2 ? 3 : -3, 0.5, 4 - ((Math.floor(i / 2) * 5 - z) % 150 + 150) % 150, 1);
      sh.forEach(([x, p, s], i) => shrubs.put(i, x, s * 0.5, 4 - ((p - z) % 75 + 75) % 75, s));
      look(Math.sin(t * 4.1) * 0.06, 1.55 + step * 0.07, 6, 0.2, 2.3, -20);
    };
  },
  drain() {
    floor('#d9684a');
    const g = glass(0.8, '#5cc4e6'); scene.add(g);
    return t => { g.fill(0.86 - 0.76 * smooth(0, 4.4, t)); look(-0.8 + t * 0.3, 2.3, 8.2 - t * 0.15, 0, 1.15, 0); };
  },
  salt() {
    scene.background = new THREE.Color(NAVY);
    const n = 170, m = instanced(n, new THREE.BoxGeometry(1, 1, 1), new THREE.MeshPhysicalMaterial({ color: '#f6fbff', roughness: 0.2, envMapIntensity: 1.1 }));
    const q = Array.from({ length: n }, () => [(rnd() - 0.5) * 7, rnd() * 13, (rnd() - 0.5) * 6, 0.1 + rnd() * rnd() * 0.6, rnd() * 6, rnd() - 0.5]);
    return t => { q.forEach(([x, y, z, s, a, w], i) => m.put(i, x, ((y - t * (0.7 + s)) % 13 + 13) % 13 - 6.5, z, s, a + t * w * 1.6, a * 2 + t * w)); look(0, 0, 10 - t * 0.3, 0, 0, 0); };
  },
  ridge() {
    scene.background = canvasTexture(8, 512, (g, w, h) => { const l = g.createLinearGradient(0, 0, 0, h); l.addColorStop(0, '#5fb0cf'); l.addColorStop(0.7, '#f5e7cf'); g.fillStyle = l; g.fillRect(0, 0, w, h); });
    scene.fog = new THREE.Fog('#dfe7e2', 14, 62);
    const layers = ['#2f5d50', '#47796a', '#6d9b8e', '#93b8b0'].map((c, k) => {
      const g = new THREE.PlaneGeometry(90, 26, 70, 18), p = g.attributes.position;
      for (let i = 0; i < p.count; i++) { const x = p.getX(i), y = p.getY(i); p.setZ(i, (Math.sin(x * 0.33 + k * 4) * 2 + Math.sin(x * 0.9 + k * 7) * 0.9 + rnd() * 0.8) * smooth(-13, 13, y) * 1.5); if (y > 12) p.setZ(i, p.getZ(i) + 1); }
      g.computeVertexNormals();
      const m = new THREE.Mesh(g, new THREE.MeshStandardMaterial({ color: c, flatShading: true, roughness: 1, side: THREE.DoubleSide }));
      m.rotation.x = -0.55; m.position.set(k * 5, -7 + k * 2.6, -8 - k * 12); scene.add(m); return m;
    });
    const disc = new THREE.Mesh(new THREE.CircleGeometry(3, 60), new THREE.MeshBasicMaterial({ color: '#fff6da', fog: false })); disc.position.set(-6, 15, -70); scene.add(disc);
    return t => { look(-2 + t * 1.1, 2.4 + t * 0.25, 13, -2 + t * 0.8, 1.6, -20); };
  },
};

await document.fonts.load('900 100px "Inter Display"');
const update = SCENES[new URLSearchParams(location.search).get('scene')]();
window.frame = (t, type = 'image/jpeg') => { update(t); renderer.render(scene, camera); return canvas.toDataURL(type, 0.95); };
window.ready = true;
