// Reusable deterministic Three.js production scene template for COSMOS YouTube / GENESIS.
// Contract:
//   - Reads ?w=&h=&fps= query params (supports 1920x1080 landscape and 1080x1920 vertical).
//   - Optionally loads ./scene_config.json (title, subtitle, palette, duration_s, camera_keys, timing_words).
//   - Exposes window.ready, window.err, and window.renderFrame(frameIndex) for headless capture.
//   - Stylized look: toon-shaded hero geometry + inverted-hull ink outlines + soft bloom glow sprites + shadows.

import * as THREE from './vendor/three.module.js';
import { drawStyleLayer } from './style_director.js';

const params = new URLSearchParams(window.location.search);
const WIDTH = Math.max(240, parseInt(params.get('w') || '1920', 10));
const HEIGHT = Math.max(240, parseInt(params.get('h') || '1080', 10));
const FPS = Math.max(1, parseInt(params.get('fps') || '30', 10));

const DEFAULT_CONFIG = {
  title: 'COSMOS YOUTUBE',
  subtitle: 'GENESIS Three.js Production Pipeline',
  palette: { bgTop: '#0b1428', bgBottom: '#04060d', primary: '#38bdf8', accent: '#f59e0b', ink: '#060912' },
  duration_s: 4.0,
  camera_keys: [
    { t: 0.0, pos: [0.0, 2.1, 8.2], look: [0.0, 0.9, 0.0], fov: 42, roll: 0.0, move: 'push_in' },
    { t: 0.5, pos: [2.4, 2.6, 6.2], look: [0.0, 1.0, 0.0], fov: 38, roll: -2.0, move: 'dolly_arc' },
    { t: 1.0, pos: [-1.4, 1.8, 5.4], look: [0.0, 1.1, 0.0], fov: 35, roll: 1.2, move: 'macro_drift' },
  ],
  words: [],
};

const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const smootherstep = (t) => { t = clamp(t); return t * t * t * (t * (t * 6 - 15) + 10); };
const lerp = (a, b, t) => a + (b - a) * t;
const lerp3 = (a, b, t) => [lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t)];

function sampleCamera(keys, u) {
  if (!keys || keys.length === 0) return DEFAULT_CONFIG.camera_keys[0];
  if (u <= keys[0].t) return keys[0];
  if (u >= keys[keys.length - 1].t) return keys[keys.length - 1];
  for (let i = 0; i < keys.length - 1; i++) {
    const a = keys[i], b = keys[i + 1];
    if (u >= a.t && u <= b.t) {
      const span = Math.max(1e-6, b.t - a.t);
      const t = smootherstep((u - a.t) / span);
      return {
        pos: lerp3(a.pos, b.pos, t),
        look: lerp3(a.look, b.look, t),
        fov: lerp(a.fov, b.fov, t),
        roll: lerp(a.roll || 0, b.roll || 0, t),
      };
    }
  }
  return keys[0];
}

function makeInkOutline(geom, thickness = 0.035, inkHex = '#060912') {
  const mat = new THREE.MeshBasicMaterial({ color: inkHex, side: THREE.BackSide });
  const mesh = new THREE.Mesh(geom, mat);
  mesh.scale.setScalar(1 + thickness);
  return mesh;
}

function makeGlowTexture(hex) {
  const cv = document.createElement('canvas');
  cv.width = cv.height = 256;
  const ctx = cv.getContext('2d');
  const g = ctx.createRadialGradient(128, 128, 6, 128, 128, 126);
  g.addColorStop(0, hex);
  g.addColorStop(0.35, hex + '88');
  g.addColorStop(1, hex + '00');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 256);
  return new THREE.CanvasTexture(cv);
}

function makeSkyTexture(topHex, bottomHex) {
  const cv = document.createElement('canvas');
  cv.width = 16; cv.height = 512;
  const ctx = cv.getContext('2d');
  const g = ctx.createLinearGradient(0, 0, 0, 512);
  g.addColorStop(0, topHex);
  g.addColorStop(1, bottomHex);
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 16, 512);
  return new THREE.CanvasTexture(cv);
}

function makeHudCanvas(width, height) {
  const cv = document.createElement('canvas');
  cv.width = width;
  cv.height = height;
  return cv;
}

async function loadConfig() {
  try {
    const res = await fetch('./scene_config.json', { cache: 'no-store' });
    if (!res.ok) return DEFAULT_CONFIG;
    const loaded = await res.json();
    return {
      ...DEFAULT_CONFIG,
      ...loaded,
      palette: { ...DEFAULT_CONFIG.palette, ...(loaded.palette || {}) },
    };
  } catch {
    return DEFAULT_CONFIG;
  }
}

async function init() {
  const cfg = await loadConfig();
  const canvas = document.getElementById('c');
  canvas.width = WIDTH;
  canvas.height = HEIGHT;

  const renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: true,
    preserveDrawingBuffer: true,
    powerPreference: 'high-performance',
  });
  renderer.setSize(WIDTH, HEIGHT, false);
  renderer.setPixelRatio(1);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.1;

  const scene = new THREE.Scene();
  scene.background = makeSkyTexture(cfg.palette.bgTop, cfg.palette.bgBottom);
  scene.fog = new THREE.FogExp2(cfg.palette.bgBottom, 0.032);

  const isVertical = HEIGHT > WIDTH;
  const camera = new THREE.PerspectiveCamera(isVertical ? 52 : 42, WIDTH / HEIGHT, 0.1, 120);

  // Three-point stylized lighting
  const hemi = new THREE.HemisphereLight('#c4e4ff', '#111827', 0.9);
  scene.add(hemi);
  const key = new THREE.DirectionalLight('#ffffff', 1.8);
  key.position.set(6, 10, 8);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  key.shadow.camera.near = 1;
  key.shadow.camera.far = 35;
  scene.add(key);
  const rim = new THREE.DirectionalLight(cfg.palette.accent, 1.4);
  rim.position.set(-7, 4, -6);
  scene.add(rim);

  // Stage floor + subtle grid
  const floor = new THREE.Mesh(
    new THREE.CircleGeometry(14, 48),
    new THREE.MeshStandardMaterial({ color: '#0f172a', roughness: 0.75, metalness: 0.25 })
  );
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  scene.add(floor);
  const grid = new THREE.GridHelper(24, 24, cfg.palette.primary, '#1e293b');
  grid.position.y = 0.01;
  scene.add(grid);

  // Hero assembly: stylized faceted core with ink outline + orbital rings + bloom glow sprite
  const hero = new THREE.Group();
  hero.position.y = 1.45;
  scene.add(hero);

  const coreGeo = new THREE.IcosahedronGeometry(0.95, 0);
  const coreMat = new THREE.MeshToonMaterial({
    color: cfg.palette.primary,
    emissive: cfg.palette.primary,
    emissiveIntensity: 0.25,
  });
  const core = new THREE.Mesh(coreGeo, coreMat);
  core.castShadow = true;
  hero.add(core);
  hero.add(makeInkOutline(coreGeo, 0.055, cfg.palette.ink));

  const ringMat1 = new THREE.MeshStandardMaterial({ color: cfg.palette.accent, roughness: 0.3, metalness: 0.7 });
  const ringGeo1 = new THREE.TorusGeometry(1.55, 0.055, 12, 64);
  const ring1 = new THREE.Mesh(ringGeo1, ringMat1);
  ring1.rotation.x = Math.PI * 0.38;
  ring1.castShadow = true;
  hero.add(ring1);

  const ringGeo2 = new THREE.TorusGeometry(1.92, 0.032, 10, 64);
  const ring2 = new THREE.Mesh(ringGeo2, new THREE.MeshBasicMaterial({ color: '#e2e8f0' }));
  ring2.rotation.y = Math.PI * 0.25;
  hero.add(ring2);

  // Glow sprite (lightweight bloom substitute for Intel SwiftShader)
  const glow = new THREE.Sprite(
    new THREE.SpriteMaterial({
      map: makeGlowTexture(cfg.palette.primary),
      transparent: true,
      opacity: 0.65,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    })
  );
  glow.scale.set(4.8, 4.8, 1);
  hero.add(glow);

  // Orbiting geometric pillars
  const satellites = [];
  const satGeo = new THREE.OctahedronGeometry(0.24, 0);
  for (let i = 0; i < 6; i++) {
    const g = new THREE.Group();
    const m = new THREE.Mesh(
      satGeo,
      new THREE.MeshToonMaterial({ color: i % 2 === 0 ? cfg.palette.accent : '#e2e8f0' })
    );
    m.castShadow = true;
    g.add(m);
    g.add(makeInkOutline(satGeo, 0.08, cfg.palette.ink));
    scene.add(g);
    satellites.push({ group: g, angle: (i / 6) * Math.PI * 2, radius: 3.1 + (i % 2) * 0.65 });
  }

  // Optional crisp 2D title overlay rendered onto a screen-aligned canvas composite
  // (Kept inside Three.js WebGL via an orthographic HUD plane so canvas.toDataURL captures everything.)
  const hudCanvas = makeHudCanvas(WIDTH, HEIGHT);
  const hudCtx = hudCanvas.getContext('2d');
  const hudTex = new THREE.CanvasTexture(hudCanvas);
  const hudScene = new THREE.Scene();
  const hudCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  const hudQuad = new THREE.Mesh(
    new THREE.PlaneGeometry(2, 2),
    new THREE.MeshBasicMaterial({ map: hudTex, transparent: true, depthTest: false })
  );
  hudScene.add(hudQuad);

  function drawHud(tSec) {
    hudCtx.clearRect(0, 0, WIDTH, HEIGHT);

    // The Style Director owns the beat-driven visual language for the selected
    // video-style skill. It is deterministic and draws into the same HUD
    // texture that is captured by headless Chrome.
    drawStyleLayer(hudCtx, cfg, tSec, WIDTH, HEIGHT);

    const pad = Math.round(Math.min(WIDTH, HEIGHT) * 0.05);
    const brandSize = Math.max(18, Math.round(Math.min(WIDTH, HEIGHT) * 0.022));
    hudCtx.save();
    hudCtx.font = `800 ${brandSize}px "JetBrains Mono", "SFMono-Regular", Menlo, monospace`;
    hudCtx.textAlign = 'left';
    hudCtx.textBaseline = 'top';
    hudCtx.fillStyle = 'rgba(248, 250, 252, 0.72)';
    hudCtx.shadowColor = 'rgba(0,0,0,.45)';
    hudCtx.shadowBlur = 8;
    let brand = String(cfg.title || 'COSMOS').toUpperCase();
    const maxBrandWidth = WIDTH * (isVertical ? 0.62 : 0.42);
    if (hudCtx.measureText(brand).width > maxBrandWidth) {
      while (brand.length > 4 && hudCtx.measureText(brand + '…').width > maxBrandWidth) {
        brand = brand.slice(0, -1);
      }
      brand += '…';
    }
    hudCtx.fillText(brand, pad, Math.round(pad * 0.55));
    hudCtx.restore();

    // Thin progress bar at the very bottom.
    const total = Math.max(0.5, cfg.duration_s || 4.0);
    const prog = clamp(tSec / total);
    hudCtx.fillStyle = 'rgba(148, 163, 184, 0.28)';
    hudCtx.fillRect(pad, HEIGHT - pad, WIDTH - pad * 2, 6);
    hudCtx.fillStyle = cfg.palette.accent;
    hudCtx.fillRect(pad, HEIGHT - pad, (WIDTH - pad * 2) * prog, 6);
    hudTex.needsUpdate = true;
  }

  window.renderFrame = function (frameIndex) {
    const tSec = frameIndex / FPS;
    const total = Math.max(0.5, cfg.duration_s || 4.0);
    const u = clamp(tSec / total);

    // Animated hero + satellites (deterministic pure function of frameIndex)
    hero.position.y = 1.45 + Math.sin(tSec * 2.2) * 0.14;
    core.rotation.y = tSec * 0.85;
    core.rotation.x = Math.sin(tSec * 0.9) * 0.25;
    ring1.rotation.z = tSec * 1.1;
    ring2.rotation.x = -tSec * 0.7;
    const pulse = 1.0 + Math.sin(tSec * 4.0) * 0.08;
    glow.scale.set(4.8 * pulse, 4.8 * pulse, 1);

    for (const s of satellites) {
      const a = s.angle + tSec * 0.7;
      s.group.position.set(Math.cos(a) * s.radius, 0.85 + Math.sin(a * 2.0) * 0.35, Math.sin(a) * s.radius);
      s.group.rotation.y = a * 2;
      s.group.rotation.x = tSec * 1.2;
    }

    // Cinematic camera rig
    const camState = sampleCamera(cfg.camera_keys, u);
    const fovScale = isVertical ? 1.25 : 1.0;
    camera.fov = camState.fov * fovScale;
    camera.position.set(camState.pos[0], camState.pos[1], camState.pos[2] * (isVertical ? 1.15 : 1.0));
    camera.lookAt(camState.look[0], camState.look[1], camState.look[2]);
    if (camState.roll) camera.rotateZ((camState.roll * Math.PI) / 180);
    camera.updateProjectionMatrix();

    drawHud(tSec);
    renderer.autoClear = true;
    renderer.render(scene, camera);
    renderer.autoClear = false;
    renderer.render(hudScene, hudCam);
  };

  window.renderFrame(0);
  window.ready = true;
}

init().catch((err) => {
  console.error(err);
  window.err = String(err && err.stack ? err.stack : err);
});
