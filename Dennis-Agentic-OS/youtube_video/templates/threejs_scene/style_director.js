// Style Director — deterministic, beat-aware 2D visual language for GENESIS.
//
// The generic Three.js stage supplies a WebGL context and camera contract.
// This module owns the readable editorial layer: backgrounds, diagrams,
// characters, callouts and style-specific motifs. Every frame is a pure
// function of (config, frameIndex), so headless capture remains resumable and
// seekable. It intentionally uses only Canvas2D primitives — no network,
// external images, fonts or random state.

const TAU = Math.PI * 2;

const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const lerp = (a, b, t) => a + (b - a) * t;
const easeOut = (t) => 1 - Math.pow(1 - clamp(t), 3);
const easeOutBack = (t) => {
  t = clamp(t);
  const c1 = 1.70158;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
};

const STOP_WORDS = new Set([
  'this', 'that', 'with', 'from', 'your', 'youre', 'your', 'have', 'has', 'had',
  'they', 'them', 'their', 'there', 'here', 'what', 'when', 'where', 'which',
  'while', 'about', 'into', 'onto', 'than', 'then', 'them', 'some', 'more',
  'most', 'many', 'much', 'only', 'just', 'like', 'make', 'makes', 'made',
  'because', 'should', 'could', 'would', 'can', 'will', 'shall', 'must',
  'every', 'each', 'other', 'another', 'being', 'been', 'were', 'was', 'are',
  'and', 'but', 'not', 'for', 'the', 'are', 'its', 'it’s', 'it', 'one', 'two',
]);

function hexToRgb(hex) {
  let h = String(hex || '#000000').replace('#', '');
  if (h.length === 3) h = h.split('').map((c) => c + c).join('');
  const n = parseInt(h.slice(0, 6), 16);
  if (!Number.isFinite(n)) return { r: 0, g: 0, b: 0 };
  return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255 };
}

function rgba(hex, alpha) {
  const { r, g, b } = hexToRgb(hex);
  return `rgba(${r},${g},${b},${clamp(alpha, 0, 1)})`;
}

function luminance(hex) {
  const { r, g, b } = hexToRgb(hex);
  return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
}

function metrics(W, H) {
  const vertical = H > W;
  const s = Math.min(W, H) / 1080;
  return {
    s,
    vertical,
    W,
    H,
    cx: W / 2,
    top: (vertical ? 178 : 126) * s,
    // Reserve the lower third for FFmpeg-burned narration captions. The
    // style layer's keyword chips sit above this safe area.
    bottom: (vertical ? 318 : 218) * s,
    side: (vertical ? 72 : 92) * s,
    get contentW() { return W - this.side * 2; },
    get contentH() { return H - this.top - this.bottom; },
  };
}

function roundRect(ctx, x, y, w, h, r) {
  const rr = Math.min(r, Math.abs(w) / 2, Math.abs(h) / 2);
  ctx.beginPath();
  ctx.moveTo(x + rr, y);
  ctx.arcTo(x + w, y, x + w, y + h, rr);
  ctx.arcTo(x + w, y + h, x, y + h, rr);
  ctx.arcTo(x, y + h, x, y, rr);
  ctx.arcTo(x, y, x + w, y, rr);
  ctx.closePath();
}

function fillRound(ctx, x, y, w, h, r, fill, stroke, lineWidth = 2) {
  roundRect(ctx, x, y, w, h, r);
  if (fill) {
    ctx.fillStyle = fill;
    ctx.fill();
  }
  if (stroke) {
    ctx.strokeStyle = stroke;
    ctx.lineWidth = lineWidth;
    ctx.stroke();
  }
}

function wrapLines(ctx, text, maxWidth, maxLines = 3) {
  const words = String(text || '').replace(/\s+/g, ' ').trim().split(' ').filter(Boolean);
  const lines = [];
  let line = '';
  for (const word of words) {
    const test = line ? line + ' ' + word : word;
    if (ctx.measureText(test).width > maxWidth && line) {
      lines.push(line);
      line = word;
      if (lines.length >= maxLines) break;
    } else {
      line = test;
    }
  }
  if (line && lines.length < maxLines) lines.push(line);
  if (lines.length === maxLines && words.length) {
    let last = lines[maxLines - 1];
    const consumed = lines.join(' ').split(' ').length;
    if (consumed < words.length) {
      while (last.length > 3 && ctx.measureText(last + '…').width > maxWidth) {
        last = last.slice(0, -1);
      }
      lines[maxLines - 1] = last + '…';
    }
  }
  return lines;
}

function drawTextBlock(ctx, text, x, y, maxWidth, size, color, weight = 700, maxLines = 3, lineHeight = 1.18, align = 'left') {
  ctx.save();
  ctx.font = `${weight} ${size}px "Inter", "Helvetica Neue", Arial, sans-serif`;
  ctx.textAlign = align;
  ctx.textBaseline = 'top';
  ctx.fillStyle = color;
  const lines = wrapLines(ctx, text, maxWidth, maxLines);
  const lh = size * lineHeight;
  lines.forEach((line, i) => ctx.fillText(line, x, y + i * lh));
  ctx.restore();
  return lines.length * lh;
}

function drawPill(ctx, text, x, y, opts = {}) {
  const size = opts.size || Math.round(24 * (opts.s || 1));
  const padX = opts.padX || 18 * (opts.s || 1);
  const h = opts.h || size * 1.75;
  ctx.save();
  ctx.font = `${opts.weight || 800} ${size}px "JetBrains Mono", "SFMono-Regular", Menlo, monospace`;
  const w = Math.min(opts.maxWidth || 900, ctx.measureText(text).width + padX * 2);
  const bx = opts.align === 'center' ? x - w / 2 : x;
  const by = opts.centerY ? y - h / 2 : y;
  fillRound(ctx, bx, by, w, h, h / 2, opts.fill || 'rgba(15,23,42,.82)', opts.stroke || null, opts.lineWidth || 2);
  ctx.fillStyle = opts.color || '#fff';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, bx + w / 2, by + h / 2 + 1);
  ctx.restore();
  return { x: bx, y: by, w, h };
}

function drawGrid(ctx, W, H, color, step = 64, alpha = 0.16) {
  ctx.save();
  ctx.strokeStyle = color;
  ctx.globalAlpha = alpha;
  ctx.lineWidth = 1;
  for (let x = 0; x <= W; x += step) {
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke();
  }
  for (let y = 0; y <= H; y += step) {
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke();
  }
  ctx.restore();
}

function drawHatch(ctx, x, y, w, h, color, spacing = 14, alpha = 0.22) {
  ctx.save();
  ctx.beginPath();
  ctx.rect(x, y, w, h);
  ctx.clip();
  ctx.strokeStyle = color;
  ctx.globalAlpha = alpha;
  ctx.lineWidth = 2;
  for (let d = -h; d < w + h; d += spacing) {
    ctx.beginPath();
    ctx.moveTo(x + d, y + h);
    ctx.lineTo(x + d + h, y);
    ctx.stroke();
  }
  ctx.restore();
}

function drawArrow(ctx, x1, y1, x2, y2, color, width = 5, head = 16) {
  const a = Math.atan2(y2 - y1, x2 - x1);
  ctx.save();
  ctx.strokeStyle = color;
  ctx.fillStyle = color;
  ctx.lineWidth = width;
  ctx.lineCap = 'round';
  ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(x2, y2);
  ctx.lineTo(x2 - Math.cos(a - 0.45) * head, y2 - Math.sin(a - 0.45) * head);
  ctx.lineTo(x2 - Math.cos(a + 0.45) * head, y2 - Math.sin(a + 0.45) * head);
  ctx.closePath(); ctx.fill();
  ctx.restore();
}

function drawGear(ctx, x, y, r, teeth, angle, fill, stroke) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  ctx.beginPath();
  for (let i = 0; i < teeth * 2; i++) {
    const rr = i % 2 === 0 ? r : r * 0.84;
    const a = (i / (teeth * 2)) * TAU;
    const px = Math.cos(a) * rr;
    const py = Math.sin(a) * rr;
    if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
  }
  ctx.closePath();
  ctx.fillStyle = fill; ctx.fill();
  ctx.strokeStyle = stroke; ctx.lineWidth = Math.max(3, r * 0.06); ctx.stroke();
  ctx.beginPath(); ctx.arc(0, 0, r * 0.34, 0, TAU);
  ctx.fillStyle = stroke; ctx.fill();
  ctx.beginPath(); ctx.arc(0, 0, r * 0.16, 0, TAU);
  ctx.fillStyle = fill; ctx.fill();
  ctx.restore();
}

function drawStickFigure(ctx, x, y, s, opts = {}) {
  const color = opts.color || '#111827';
  const pose = opts.pose || 'stand';
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(s, s);
  ctx.strokeStyle = color;
  ctx.fillStyle = color;
  ctx.lineWidth = 7;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.beginPath(); ctx.arc(0, -72, 18, 0, TAU); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(0, -52); ctx.lineTo(0, 8); ctx.stroke();
  const arm = pose === 'point' ? -0.9 : pose === 'cheer' ? -2.4 : -0.35;
  ctx.beginPath(); ctx.moveTo(0, -34); ctx.lineTo(-34, -18 + Math.sin(performance.now() * 0) * 0); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(0, -34); ctx.lineTo(38, -48 + arm * 18); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(0, 8); ctx.lineTo(-24, 52); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(0, 8); ctx.lineTo(26, 52); ctx.stroke();
  if (opts.mouth !== false) {
    ctx.beginPath(); ctx.arc(0, -70, 7, 0.15, Math.PI - 0.15); ctx.stroke();
  }
  ctx.restore();
}

function drawClayBlob(ctx, x, y, rx, ry, color, t = 0) {
  ctx.save();
  ctx.translate(x, y);
  ctx.beginPath();
  const points = 18;
  for (let i = 0; i <= points; i++) {
    const a = (i / points) * TAU;
    const wobble = 1 + Math.sin(a * 3 + t * 2.1) * 0.045 + Math.cos(a * 5 - t) * 0.025;
    const px = Math.cos(a) * rx * wobble;
    const py = Math.sin(a) * ry * wobble;
    if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
  }
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.fill();
  ctx.strokeStyle = rgba('#3f2f25', 0.22);
  ctx.lineWidth = 5;
  ctx.stroke();
  ctx.strokeStyle = rgba('#ffffff', 0.22);
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.arc(-rx * 0.28, -ry * 0.32, Math.min(rx, ry) * 0.22, -0.2, 1.7);
  ctx.stroke();
  ctx.restore();
}

function drawBlockPerson(ctx, x, y, s, shirt, skin = '#d8a06f') {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(s, s);
  fillRound(ctx, -18, -112, 36, 34, 7, skin, 'rgba(0,0,0,.25)', 3);
  fillRound(ctx, -24, -78, 48, 58, 8, shirt, 'rgba(0,0,0,.28)', 4);
  fillRound(ctx, -22, -20, 18, 58, 5, '#263449', 'rgba(0,0,0,.25)', 3);
  fillRound(ctx, 4, -20, 18, 58, 5, '#263449', 'rgba(0,0,0,.25)', 3);
  fillRound(ctx, -38, -72, 15, 48, 6, shirt, 'rgba(0,0,0,.22)', 3);
  fillRound(ctx, 23, -72, 15, 48, 6, shirt, 'rgba(0,0,0,.22)', 3);
  ctx.restore();
}

function beatSchedule(beats, total) {
  const list = (beats || []).filter(Boolean);
  if (!list.length) {
    return [{ index: 0, title: '', text: '', start: 0, end: total, duration: total }];
  }
  const weights = list.map((b) => Math.max(0.25, Number(b.duration_hint) || 1));
  const sum = weights.reduce((a, b) => a + b, 0);
  let start = 0;
  return list.map((b, i) => {
    const duration = Math.max(0.4, (total * weights[i]) / sum);
    const item = { ...b, start, end: start + duration, duration };
    start += duration;
    return item;
  });
}

function activeBeat(cfg, t) {
  const total = Math.max(1, Number(cfg.duration_s) || 4);
  const schedule = beatSchedule(cfg.beats, total);
  let beat = schedule[0];
  for (const item of schedule) {
    if (t >= item.start && t < item.end) { beat = item; break; }
    if (t >= item.end) beat = item;
  }
  return { beat, beatIndex: beat.index || 0, local: clamp((t - beat.start) / Math.max(0.1, beat.duration)), schedule };
}

function cleanTitle(title) {
  return String(title || '').replace(/^\s*\[[^\]]*\]\s*/, '').replace(/^Scene\s+\d+\s*/i, '').trim();
}

function keywords(text, count = 4) {
  const raw = String(text || '');
  const acronyms = (raw.match(/\b[A-Z][A-Z0-9&-]{1,}\b/g) || []).map((w) => w.toLowerCase());
  const words = raw.toLowerCase()
    .replace(/[^a-z0-9\s'-]/g, ' ')
    .split(/\s+/)
    .map((w) => w.replace(/^'+|'+$/g, ''))
    .filter((w) => w.length > 3 && !STOP_WORDS.has(w));
  const out = [];
  for (const w of acronyms.concat(words)) {
    if (w && !out.includes(w)) out.push(w);
    if (out.length >= count) break;
  }
  return out.map((w) => w.length <= 4 ? w.toUpperCase() : w[0].toUpperCase() + w.slice(1));
}

function commonFrame(ctx, cfg, t) {
  const W = cfg.W, H = cfg.H;
  const p = cfg.palette || {};
  const light = luminance(p.bgTop || '#0b1428') > 0.52;
  const text = light ? '#172033' : '#f8fafc';
  const muted = light ? 'rgba(23,32,51,.68)' : 'rgba(226,232,240,.72)';
  const line = light ? 'rgba(23,32,51,.16)' : 'rgba(226,232,240,.16)';
  const grad = ctx.createLinearGradient(0, 0, W, H);
  grad.addColorStop(0, p.bgTop || '#0b1428');
  grad.addColorStop(1, p.bgBottom || '#04060d');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, W, H);
  return { light, text, muted, line, primary: p.primary || '#38bdf8', accent: p.accent || '#f59e0b', ink: p.ink || '#060912' };
}

function drawBeatChips(ctx, env, data, words) {
  const { W, H, m, text } = env;
  const size = Math.round(25 * m.s);
  const gap = 12 * m.s;
  const chips = (words || []).slice(0, 4);
  ctx.save();
  ctx.font = `800 ${size}px "JetBrains Mono", Menlo, monospace`;
  const widths = chips.map((w) => ctx.measureText(w).width + 38 * m.s);
  const totalW = widths.reduce((a, b) => a + b, 0) + gap * Math.max(0, chips.length - 1);
  let x = m.cx - totalW / 2;
  // Sit at the bottom of the style's own composition, above the caption safe
  // area reserved by metrics.bottom.
  const y = m.top + m.contentH - 70 * m.s;
  chips.forEach((word, i) => {
    const pop = easeOutBack(data.local * 1.4 - i * 0.08);
    ctx.save();
    ctx.translate(x + widths[i] / 2, y + 24 * m.s);
    ctx.scale(pop, pop);
    drawPill(ctx, word, -widths[i] / 2, -22 * m.s, {
      s: m.s, size, h: 44 * m.s, fill: i === 0 ? env.accent : rgba(env.primary, 0.18),
      stroke: i === 0 ? null : rgba(env.primary, 0.55), color: i === 0 ? '#111827' : text,
    });
    ctx.restore();
    x += widths[i] + gap;
  });
  ctx.restore();
}

function drawBeatCounter(ctx, env, data, label = 'BEAT') {
  const { m, text, muted, primary } = env;
  const total = data.schedule.length;
  const current = data.beatIndex + 1;
  const x = m.vertical ? m.side : m.W - m.side - 190 * m.s;
  const y = m.top - 54 * m.s;
  drawPill(ctx, `${label} ${String(current).padStart(2, '0')} / ${String(total).padStart(2, '0')}`, x, y, {
    s: m.s, size: 19 * m.s, h: 38 * m.s, fill: rgba('#000000', env.light ? 0.08 : 0.28),
    stroke: rgba(primary, 0.45), color: env.light ? text : '#dbeafe',
  });
}

function drawBlueprint(ctx, cfg, t, data, env) {
  const { W, H, m, primary, accent, text } = env;
  drawGrid(ctx, W, H, primary, 58 * m.s, env.light ? 0.10 : 0.20);
  const panelW = Math.min(760 * m.s, m.contentW * 0.43);
  const panelH = Math.min(430 * m.s, m.contentH * 0.58);
  const y = m.top + 70 * m.s;
  const leftX = m.cx - panelW - 28 * m.s;
  const rightX = m.cx + 28 * m.s;
  const pop = easeOutBack(data.local * 1.2);
  [['NAIVE TRAP', leftX, '#e5555b'], ['WINNING PROOF', rightX, '#5eead4']].forEach(([label, x, color], i) => {
    ctx.save();
    ctx.translate(x + panelW / 2, y + panelH / 2);
    ctx.scale(pop, pop);
    ctx.translate(-(x + panelW / 2), -(y + panelH / 2));
    fillRound(ctx, x, y, panelW, panelH, 22 * m.s, rgba('#06172b', 0.72), rgba(color, 0.75), 3 * m.s);
    drawHatch(ctx, x + 12, y + 58 * m.s, panelW - 24, panelH - 70 * m.s, color, 16 * m.s, 0.10);
    drawTextBlock(ctx, label, x + 28 * m.s, y + 22 * m.s, panelW - 56 * m.s, 25 * m.s, color, 900, 1);
    const cy = y + panelH * 0.52;
    ctx.strokeStyle = rgba(color, 0.85); ctx.lineWidth = 5 * m.s;
    ctx.beginPath(); ctx.arc(x + panelW / 2, cy, 72 * m.s, 0, TAU); ctx.stroke();
    for (let k = 0; k < 3; k++) {
      const a = t * 0.8 + k * TAU / 3;
      ctx.beginPath(); ctx.arc(x + panelW / 2 + Math.cos(a) * 118 * m.s, cy + Math.sin(a) * 70 * m.s, 10 * m.s, 0, TAU);
      ctx.fillStyle = color; ctx.fill();
    }
    const counter = i === 0 ? Math.round(17 + Math.sin(t * 2) * 2) : Math.round(19 + (t * 3) % 8);
    drawTextBlock(ctx, String(counter), x + panelW / 2, y + panelH - 92 * m.s, panelW - 40, 58 * m.s, text, 900, 1, 1, 'center');
    ctx.restore();
  });
  drawArrow(ctx, m.cx - 18 * m.s, y + panelH * 0.52, m.cx + 18 * m.s, y + panelH * 0.52, accent, 7 * m.s, 22 * m.s);
  drawPill(ctx, cleanTitle(data.beat.title).toUpperCase() || 'LIVE PROOF', m.cx, y - 24 * m.s, {
    align: 'center', s: m.s, size: 24 * m.s, fill: rgba(accent, 0.92), color: '#101827',
  });
  drawBeatChips(ctx, env, data, keywords(data.beat.text, 4));
}

function drawZack(ctx, cfg, t, data, env) {
  const { W, H, m, primary, accent, text } = env;
  drawGrid(ctx, W, H, primary, 72 * m.s, 0.08);
  const cx = m.cx, cy = m.top + m.contentH * 0.48;
  const scale = m.s * (0.9 + easeOut(data.local) * 0.08);
  ctx.save();
  ctx.translate(cx, cy); ctx.scale(scale, scale);
  // Isometric cutaway cube.
  const s = 190;
  const top = [0, -s * 0.72], left = [-s * 1.15, -s * 0.12], right = [s * 1.15, -s * 0.12], bottom = [0, s * 0.72];
  ctx.lineWidth = 5; ctx.strokeStyle = rgba('#172033', 0.55);
  ctx.fillStyle = rgba(primary, 0.22);
  ctx.beginPath(); ctx.moveTo(...top); ctx.lineTo(...right); ctx.lineTo(0, s * 0.58); ctx.lineTo(...left); ctx.closePath(); ctx.fill(); ctx.stroke();
  ctx.fillStyle = rgba(accent, 0.30);
  ctx.beginPath(); ctx.moveTo(...left); ctx.lineTo(0, s * 0.58); ctx.lineTo(0, s * 1.28); ctx.lineTo(-s * 1.15, s * 0.55); ctx.closePath(); ctx.fill(); ctx.stroke();
  ctx.fillStyle = rgba(primary, 0.34);
  ctx.beginPath(); ctx.moveTo(...right); ctx.lineTo(0, s * 0.58); ctx.lineTo(0, s * 1.28); ctx.lineTo(s * 1.15, s * 0.55); ctx.closePath(); ctx.fill(); ctx.stroke();
  for (let i = -2; i <= 2; i++) {
    drawArrow(ctx, i * 55, -230 + Math.sin(t * 2 + i) * 12, i * 28, -110, i % 2 ? accent : primary, 5, 16);
  }
  drawGear(ctx, 0, 20, 58, 12, t * 0.8, rgba('#ffffff', 0.72), primary);
  ctx.restore();
  const label = cleanTitle(data.beat.title) || 'CAUSE → EFFECT';
  drawPill(ctx, label.toUpperCase(), m.cx, m.top + 18 * m.s, { align: 'center', s: m.s, fill: primary, color: '#fff', size: 25 * m.s });
  drawBeatChips(ctx, env, data, keywords(data.beat.text, 4));
}

function drawCutaway(ctx, cfg, t, data, env) {
  const { m, primary, accent, text } = env;
  const cx = m.cx, cy = m.top + m.contentH * 0.47;
  drawGear(ctx, cx - 190 * m.s, cy, 120 * m.s, 14, t * 0.45, rgba(primary, 0.22), primary);
  drawGear(ctx, cx + 120 * m.s, cy + 30 * m.s, 165 * m.s, 18, -t * 0.32, rgba(accent, 0.20), accent);
  drawGear(ctx, cx + 330 * m.s, cy - 105 * m.s, 78 * m.s, 12, t * 0.7, rgba('#ffffff', 0.10), text);
  ctx.save();
  ctx.strokeStyle = rgba(primary, 0.75); ctx.lineWidth = 5 * m.s;
  ctx.beginPath(); ctx.moveTo(cx - 360 * m.s, cy + 170 * m.s); ctx.bezierCurveTo(cx - 120, cy + 40, cx + 120, cy + 260, cx + 380 * m.s, cy + 80 * m.s); ctx.stroke();
  for (let i = 0; i < 5; i++) {
    const x = cx - 300 * m.s + ((t * 120 + i * 150) % (620 * m.s));
    ctx.beginPath(); ctx.arc(x, cy + 150 * m.s + Math.sin(i) * 35, 10 * m.s, 0, TAU); ctx.fillStyle = accent; ctx.fill();
  }
  ctx.restore();
  drawPill(ctx, 'X-RAY / ' + (cleanTitle(data.beat.title) || 'MECHANISM').toUpperCase(), m.cx, m.top + 10 * m.s, { align: 'center', s: m.s, fill: rgba('#000', .35), stroke: primary, color: text });
  drawBeatChips(ctx, env, data, keywords(data.beat.text, 3));
}

function drawCivil(ctx, cfg, t, data, env) {
  const { W, H, m, primary, accent, text } = env;
  const horizon = m.top + m.contentH * 0.62;
  ctx.fillStyle = rgba(primary, 0.12); ctx.fillRect(0, horizon, W, H - horizon);
  // Crane + building silhouette.
  ctx.save();
  ctx.strokeStyle = env.light ? '#334155' : '#94a3b8'; ctx.lineWidth = 10 * m.s; ctx.lineCap = 'round';
  const bx = m.cx - 260 * m.s, by = horizon;
  ctx.strokeRect(bx, by - 260 * m.s, 250 * m.s, 260 * m.s);
  for (let i = 1; i < 5; i++) { ctx.beginPath(); ctx.moveTo(bx, by - i * 52 * m.s); ctx.lineTo(bx + 250 * m.s, by - i * 52 * m.s); ctx.stroke(); }
  ctx.beginPath(); ctx.moveTo(bx + 125 * m.s, by - 260 * m.s); ctx.lineTo(bx + 125 * m.s, by - 430 * m.s); ctx.lineTo(bx + 430 * m.s, by - 390 * m.s); ctx.stroke();
  ctx.lineWidth = 4 * m.s;
  ctx.beginPath(); ctx.moveTo(bx + 360 * m.s, by - 382 * m.s); ctx.lineTo(bx + 360 * m.s, by - 250 * m.s + Math.sin(t) * 12); ctx.stroke();
  ctx.restore();
  for (let i = 0; i < 4; i++) {
    const y = horizon - 190 * m.s + i * 70 * m.s;
    drawArrow(ctx, m.cx + 120 * m.s, y + 40, m.cx + 330 * m.s, y - 20, i % 2 ? accent : primary, 6 * m.s, 18 * m.s);
  }
  drawPill(ctx, 'FIELD NOTE · ' + (cleanTitle(data.beat.title) || 'SYSTEM').toUpperCase(), m.cx, m.top + 12 * m.s, { align: 'center', s: m.s, fill: rgba('#000', .28), stroke: primary, color: text });
  drawBeatChips(ctx, env, data, keywords(data.beat.text, 3));
}

function drawNoir(ctx, cfg, t, data, env) {
  const { W, H, m, accent, text } = env;
  // Skyline.
  ctx.fillStyle = 'rgba(0,0,0,.42)';
  for (let i = 0; i < 18; i++) {
    const bw = 70 * m.s + (i % 4) * 22 * m.s;
    const bh = 150 * m.s + ((i * 73) % 260) * m.s;
    const x = i * 115 * m.s - 40;
    ctx.fillRect(x, H - m.bottom - bh, bw, bh);
  }
  const cardW = Math.min(720 * m.s, m.contentW * .72), cardH = 360 * m.s;
  const x = m.cx - cardW / 2, y = m.top + 70 * m.s;
  fillRound(ctx, x, y, cardW, cardH, 8 * m.s, 'rgba(226,232,240,.94)', 'rgba(194,39,61,.8)', 4 * m.s);
  drawTextBlock(ctx, 'CASE FILE', x + 38 * m.s, y + 30 * m.s, cardW - 76, 30 * m.s, '#7f1d1d', 900, 1);
  drawTextBlock(ctx, cleanTitle(data.beat.title) || 'EVIDENCE', x + 38 * m.s, y + 82 * m.s, cardW - 76, 48 * m.s, '#111827', 900, 2);
  drawTextBlock(ctx, data.beat.text, x + 38 * m.s, y + 190 * m.s, cardW - 76, 27 * m.s, '#374151', 500, 4, 1.35);
  ctx.strokeStyle = accent; ctx.lineWidth = 4 * m.s;
  ctx.beginPath(); ctx.moveTo(x + 80, y + cardH + 20); ctx.lineTo(m.cx, y + cardH + 110 * m.s); ctx.lineTo(W * .78, H - m.bottom + 20); ctx.stroke();
  drawPill(ctx, 'CONFIDENTIAL', m.cx, m.top + 12 * m.s, { align: 'center', s: m.s, fill: accent, color: '#fff' });
}

function drawBlocky(ctx, cfg, t, data, env) {
  const { m, primary, accent, text } = env;
  const ground = m.top + m.contentH * .72;
  ctx.fillStyle = rgba(primary, .22); ctx.fillRect(0, ground, m.W, m.H - ground);
  for (let i = 0; i < 5; i++) {
    const x = m.side + i * 250 * m.s;
    const h = (150 + (i * 67) % 220) * m.s;
    fillRound(ctx, x, ground - h, 170 * m.s, h, 8 * m.s, i % 2 ? rgba(accent, .55) : rgba(primary, .55), rgba('#0b0e14', .35), 4);
  }
  const bounce = Math.abs(Math.sin(t * 3.2)) * 28 * m.s;
  drawBlockPerson(ctx, m.cx - 80 * m.s, ground - 10 * m.s - bounce, 1.5 * m.s, primary);
  drawBlockPerson(ctx, m.cx + 105 * m.s, ground - 10 * m.s, 1.25 * m.s, accent, '#c98d62');
  drawPill(ctx, cleanTitle(data.beat.title).toUpperCase() || 'TWIST', m.cx, m.top + 20 * m.s, { align: 'center', s: m.s, fill: accent, color: '#111827' });
  drawBeatChips(ctx, env, data, keywords(data.beat.text, 3));
}

function drawRick(ctx, cfg, t, data, env) {
  const { m, primary, accent, text } = env;
  // Painted world bands.
  ctx.fillStyle = rgba(primary, .18);
  ctx.beginPath(); ctx.ellipse(m.cx, m.top + m.contentH * .58, 520 * m.s, 250 * m.s, -0.08, 0, TAU); ctx.fill();
  const x = m.cx - 120 * m.s, y = m.top + m.contentH * .62;
  drawStickFigure(ctx, x, y, 1.65 * m.s, { color: '#111827', pose: 'point' });
  // Comic speech bubble.
  const bw = Math.min(560 * m.s, m.contentW * .58), bh = 170 * m.s;
  const bx = m.cx + 40 * m.s, by = m.top + 120 * m.s;
  fillRound(ctx, bx, by, bw, bh, 28 * m.s, '#fff7ed', '#111827', 6 * m.s);
  ctx.beginPath(); ctx.moveTo(bx + 70, by + bh - 4); ctx.lineTo(bx + 25, by + bh + 55); ctx.lineTo(bx + 135, by + bh - 4); ctx.closePath();
  ctx.fillStyle = '#fff7ed'; ctx.fill(); ctx.strokeStyle = '#111827'; ctx.lineWidth = 6; ctx.stroke();
  drawTextBlock(ctx, keywords(data.beat.text, 5).join('  ') || cleanTitle(data.beat.title), bx + 28, by + 28, bw - 56, 34 * m.s, '#111827', 900, 3, 1.15);
  drawPill(ctx, 'DEADPAN EXPLAINER', m.cx, m.top + 18 * m.s, { align: 'center', s: m.s, fill: accent, color: '#111827' });
}

function drawCgp(ctx, cfg, t, data, env) {
  const { m, primary, accent, text } = env;
  const boardW = Math.min(820 * m.s, m.contentW * .78), boardH = 390 * m.s;
  const bx = m.cx - boardW / 2, by = m.top + 70 * m.s;
  fillRound(ctx, bx, by, boardW, boardH, 10 * m.s, '#ffffff', '#1f2937', 5 * m.s);
  // Pull-down chart.
  ctx.strokeStyle = '#9ca3af'; ctx.lineWidth = 3;
  ctx.beginPath(); ctx.moveTo(bx + 70, by + boardH - 70); ctx.lineTo(bx + boardW - 70, by + boardH - 70); ctx.stroke();
  for (let i = 0; i < 5; i++) {
    const h = (70 + ((i * 47 + Math.round(t * 20)) % 170)) * m.s;
    ctx.fillStyle = i === 3 ? accent : primary;
    ctx.fillRect(bx + 130 * m.s + i * 120 * m.s, by + boardH - 72 * m.s - h, 58 * m.s, h);
  }
  drawStickFigure(ctx, m.cx - boardW * .38, by + boardH + 115 * m.s, 1.05 * m.s, { color: '#1f2937' });
  drawTextBlock(ctx, cleanTitle(data.beat.title) || 'THE SYSTEM', bx + 34, by + 24, boardW - 68, 34 * m.s, '#111827', 900, 1);
  drawPill(ctx, 'FLAT FACT', m.cx, m.top + 12 * m.s, { align: 'center', s: m.s, fill: accent, color: '#111827' });
}

function drawWhiteboard(ctx, cfg, t, data, env) {
  const { W, H, m, primary, accent, text } = env;
  // Paper grain dots.
  ctx.fillStyle = rgba('#8b7355', .10);
  for (let i = 0; i < 120; i++) {
    const x = (i * 197) % W, y = (i * 313) % H;
    ctx.fillRect(x, y, 2, 2);
  }
  const cx = m.cx, cy = m.top + m.contentH * .48;
  ctx.save();
  ctx.strokeStyle = primary; ctx.lineWidth = 7 * m.s; ctx.lineCap = 'round';
  // Wobbly circle.
  ctx.beginPath();
  for (let i = 0; i <= 64; i++) {
    const a = i / 64 * TAU;
    const rr = 150 * m.s + Math.sin(a * 5 + t * 2) * 7 * m.s;
    const x = cx + Math.cos(a) * rr, y = cy + Math.sin(a) * rr;
    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  }
  ctx.stroke();
  ctx.strokeStyle = accent;
  ctx.beginPath(); ctx.moveTo(cx - 230 * m.s, cy + 170 * m.s); ctx.quadraticCurveTo(cx, cy + 230 * m.s, cx + 240 * m.s, cy + 150 * m.s); ctx.stroke();
  drawArrow(ctx, cx + 150 * m.s, cy - 120 * m.s, cx + 280 * m.s, cy - 210 * m.s, '#dd6b20', 6 * m.s, 18 * m.s);
  ctx.restore();
  drawTextBlock(ctx, keywords(data.beat.text, 3).join(' + '), cx - 360 * m.s, cy - 38 * m.s, 720 * m.s, 42 * m.s, '#1a1a1a', 800, 2, 1.15, 'center');
  drawPill(ctx, cleanTitle(data.beat.title) || 'SKETCH NOTE', m.cx, m.top + 16 * m.s, { align: 'center', s: m.s, fill: '#2b6cb0', color: '#fff' });
}

function drawPaintComic(ctx, cfg, t, data, env) {
  const { m, primary, accent, text } = env;
  // Crude MS-Paint backdrop.
  ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, m.W, m.H);
  ctx.strokeStyle = '#111827'; ctx.lineWidth = 8 * m.s;
  ctx.strokeRect(m.side, m.top + 40 * m.s, m.contentW, m.contentH - 80 * m.s);
  const headX = m.cx - 190 * m.s, headY = m.top + m.contentH * .43;
  ctx.fillStyle = '#fde68a'; ctx.beginPath(); ctx.arc(headX, headY, 115 * m.s, 0, TAU); ctx.fill(); ctx.stroke();
  ctx.beginPath(); ctx.arc(headX - 38 * m.s, headY - 20, 10 * m.s, 0, TAU); ctx.fillStyle = '#111'; ctx.fill();
  ctx.beginPath(); ctx.arc(headX + 38 * m.s, headY - 20, 10 * m.s, 0, TAU); ctx.fill();
  ctx.beginPath(); ctx.arc(headX, headY + 28, 42 * m.s, 0.1, Math.PI - 0.1); ctx.stroke();
  drawStickFigure(ctx, headX, headY + 150 * m.s, 1.2 * m.s, { color: '#111' });
  const num = String(data.beatIndex + 1);
  drawPill(ctx, num, m.cx + 210 * m.s, m.top + 120 * m.s, { s: 1.5 * m.s, size: 64 * m.s, h: 110 * m.s, fill: '#ef4444', color: '#fff' });
  drawTextBlock(ctx, cleanTitle(data.beat.title).toUpperCase() || 'LISTICLE', m.cx + 40 * m.s, m.top + 150 * m.s, 430 * m.s, 48 * m.s, '#111827', 900, 3);
  drawBeatChips(ctx, env, data, keywords(data.beat.text, 3));
}

function drawVox(ctx, cfg, t, data, env) {
  const { W, H, m, primary, accent, text } = env;
  // Newsprint columns.
  ctx.fillStyle = rgba('#29506d', .08);
  for (let col = 0; col < 3; col++) ctx.fillRect(m.side + col * 560 * m.s, m.top + 110 * m.s, 430 * m.s, 2 * m.s);
  const cardW = 430 * m.s, cardH = 280 * m.s;
  const x = m.cx - cardW - 24 * m.s, y = m.top + 150 * m.s;
  fillRound(ctx, x, y, cardW, cardH, 8, '#fffdf5', rgba('#29506d', .35), 3);
  // Map-like abstract shapes.
  ctx.fillStyle = rgba(primary, .35);
  ctx.beginPath(); ctx.moveTo(x + 50, y + 210); ctx.bezierCurveTo(x + 120, y + 60, x + 260, y + 250, x + 370, y + 90); ctx.lineTo(x + 380, y + 230); ctx.closePath(); ctx.fill();
  const x2 = m.cx + 24 * m.s;
  fillRound(ctx, x2, y, cardW, cardH, 8, '#fffdf5', rgba('#29506d', .35), 3);
  for (let i = 0; i < 5; i++) {
    ctx.fillStyle = i === 1 ? accent : rgba('#29506d', .28);
    ctx.fillRect(x2 + 45, y + 55 + i * 38, (120 + ((i * 61 + t * 20) % 190)) * m.s, 18 * m.s);
  }
  // Highlighter swipe behind title.
  const title = cleanTitle(data.beat.title) || 'THE CONTEXT';
  ctx.save();
  ctx.font = `900 ${44 * m.s}px Inter, Arial`;
  const tw = Math.min(m.contentW * .8, ctx.measureText(title.toUpperCase()).width + 40);
  ctx.fillStyle = rgba('#facc15', .72);
  ctx.fillRect(m.cx - tw / 2 - 12, m.top + 28 * m.s, tw, 48 * m.s);
  ctx.restore();
  drawTextBlock(ctx, title.toUpperCase(), m.cx, m.top + 24 * m.s, m.contentW * .86, 42 * m.s, '#1a1a1a', 900, 1, 1, 'center');
  drawBeatChips(ctx, env, data, keywords(data.beat.text, 3));
}

function drawZelva(ctx, cfg, t, data, env) {
  const { W, H, m, primary, accent } = env;
  const horizon = m.top + m.contentH * .62;
  // Parallax cutout layers.
  [['#1b2440', .0, 120], ['#263257', .08, 170], ['#3a4773', .16, 220]].forEach(([color, par, amp], li) => {
    ctx.fillStyle = color;
    ctx.beginPath(); ctx.moveTo(0, H);
    for (let x = 0; x <= W; x += 40) {
      const y = horizon + li * 55 * m.s + Math.sin(x * .006 + t * (.12 + li * .05) + par * 10) * amp * .22;
      ctx.lineTo(x, y);
    }
    ctx.lineTo(W, H); ctx.closePath(); ctx.fill();
  });
  ctx.fillStyle = rgba('#f4e4bc', .9);
  ctx.beginPath(); ctx.arc(W * .76, m.top + 150 * m.s, 58 * m.s, 0, TAU); ctx.fill();
  // Ink silhouette figure.
  const fx = m.cx, fy = horizon + 72 * m.s;
  drawStickFigure(ctx, fx, fy, 1.25 * m.s, { color: '#07060b' });
  drawPill(ctx, cleanTitle(data.beat.title) || 'A TRUE STORY', m.cx, m.top + 24 * m.s, { align: 'center', s: m.s, fill: rgba('#07060b', .55), stroke: accent, color: '#f4e4bc' });
  drawBeatChips(ctx, env, data, keywords(data.beat.text, 3));
}

function drawShadowPuppet(ctx, cfg, t, data, env) {
  const { W, H, m, primary, accent } = env;
  // Backlit screen.
  const sx = m.side + 40 * m.s, sy = m.top + 50 * m.s, sw = m.contentW - 80 * m.s, sh = m.contentH - 100 * m.s;
  fillRound(ctx, sx, sy, sw, sh, 18 * m.s, 'rgba(240,199,94,.16)', rgba('#f0c75e', .55), 5 * m.s);
  const cx = m.cx, cy = sy + sh * .58;
  // Puppet rods.
  ctx.strokeStyle = 'rgba(240,199,94,.45)'; ctx.lineWidth = 4 * m.s;
  ctx.beginPath(); ctx.moveTo(cx - 70, cy - 40); ctx.lineTo(cx - 150, sy + sh + 40); ctx.moveTo(cx + 70, cy - 30); ctx.lineTo(cx + 160, sy + sh + 40); ctx.stroke();
  // Articulated puppet silhouette.
  ctx.strokeStyle = '#120804'; ctx.fillStyle = '#120804'; ctx.lineWidth = 18 * m.s; ctx.lineCap = 'round';
  ctx.beginPath(); ctx.arc(cx, cy - 120 * m.s, 42 * m.s, 0, TAU); ctx.fill();
  ctx.beginPath(); ctx.moveTo(cx, cy - 78); ctx.lineTo(cx, cy + 70); ctx.stroke();
  const swing = Math.sin(t * 1.8) * 35 * m.s;
  ctx.beginPath(); ctx.moveTo(cx, cy - 40); ctx.lineTo(cx - 105 * m.s, cy + swing); ctx.moveTo(cx, cy - 40); ctx.lineTo(cx + 110 * m.s, cy - swing * .7); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(cx, cy + 70); ctx.lineTo(cx - 70 * m.s, cy + 170 * m.s); ctx.moveTo(cx, cy + 70); ctx.lineTo(cx + 80 * m.s, cy + 160 * m.s); ctx.stroke();
  drawPill(ctx, cleanTitle(data.beat.title).toUpperCase() || 'FOLK TALE', m.cx, m.top + 12 * m.s, { align: 'center', s: m.s, fill: '#f0c75e', color: '#2a1608' });
}

function drawClay(ctx, cfg, t, data, env) {
  const { m, primary, accent, text } = env;
  const tableY = m.top + m.contentH * .68;
  ctx.fillStyle = rgba('#8b6f5c', .28); ctx.fillRect(0, tableY, m.W, m.H - tableY);
  const bounce = Math.sin(t * 4) * 18 * m.s;
  drawClayBlob(ctx, m.cx - 150 * m.s, tableY - 90 * m.s + bounce, 120 * m.s, 105 * m.s, primary, t);
  drawClayBlob(ctx, m.cx + 120 * m.s, tableY - 70 * m.s - bounce, 95 * m.s, 85 * m.s, accent, t + 1);
  drawClayBlob(ctx, m.cx + 10 * m.s, tableY - 180 * m.s + bounce * .5, 55 * m.s, 48 * m.s, '#7fb069', t + 2);
  drawPill(ctx, cleanTitle(data.beat.title) || 'HANDMADE', m.cx, m.top + 18 * m.s, { align: 'center', s: m.s, fill: '#e2725b', color: '#fff' });
  drawBeatChips(ctx, env, data, keywords(data.beat.text, 3));
}

function drawRubberHose(ctx, cfg, t, data, env) {
  const { W, H, m, primary, accent } = env;
  // Fisheye curved background.
  ctx.strokeStyle = rgba('#7c4dff', .18); ctx.lineWidth = 5 * m.s;
  for (let r = 180; r < 900; r += 110) { ctx.beginPath(); ctx.ellipse(m.cx, m.top + m.contentH * .55, r * m.s, r * .55 * m.s, 0, 0, TAU); ctx.stroke(); }
  const cx = m.cx, cy = m.top + m.contentH * .58;
  const bounce = Math.abs(Math.sin(t * 5.2)) * 45 * m.s;
  // Noodle limbs.
  ctx.strokeStyle = '#241430'; ctx.lineWidth = 18 * m.s; ctx.lineCap = 'round';
  ctx.beginPath(); ctx.moveTo(cx - 55, cy - 20 - bounce); ctx.bezierCurveTo(cx - 190, cy - 120 + Math.sin(t * 8) * 40, cx - 210, cy + 80, cx - 130, cy + 120 - bounce); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(cx + 55, cy - 20 - bounce); ctx.bezierCurveTo(cx + 190, cy - 140 - Math.sin(t * 7) * 45, cx + 230, cy + 70, cx + 145, cy + 125 - bounce); ctx.stroke();
  drawClayBlob(ctx, cx, cy - bounce, 92 * m.s, 105 * m.s, primary, t);
  ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(cx - 30, cy - 35 - bounce, 20 * m.s, 0, TAU); ctx.arc(cx + 30, cy - 35 - bounce, 20 * m.s, 0, TAU); ctx.fill();
  ctx.fillStyle = '#111'; ctx.beginPath(); ctx.arc(cx - 25, cy - 32 - bounce, 8, 0, TAU); ctx.arc(cx + 35, cy - 32 - bounce, 8, 0, TAU); ctx.fill();
  for (let i = 0; i < 5; i++) {
    const a = t * 2 + i * TAU / 5;
    ctx.fillStyle = i % 2 ? accent : '#ffd166';
    ctx.beginPath();
    const sx = cx + Math.cos(a) * 330 * m.s, sy = cy - 180 * m.s + Math.sin(a) * 150 * m.s;
    ctx.arc(sx, sy, 18 * m.s, 0, TAU); ctx.fill();
  }
  drawPill(ctx, cleanTitle(data.beat.title).toUpperCase() || 'BOUNCY BEAT', m.cx, m.top + 18 * m.s, { align: 'center', s: m.s, fill: accent, color: '#241430' });
}

function drawGhibliKitchen(ctx, cfg, t, data, env) {
  const { W, H, m, primary, accent } = env;
  // Window + rain.
  const wx = m.cx - 260 * m.s, wy = m.top + 70 * m.s, ww = 520 * m.s, wh = 260 * m.s;
  fillRound(ctx, wx, wy, ww, wh, 18 * m.s, 'rgba(120,150,170,.28)', rgba('#6b8f71', .7), 8 * m.s);
  ctx.strokeStyle = rgba('#eaf6ff', .45); ctx.lineWidth = 3;
  for (let i = 0; i < 45; i++) {
    const x = wx + ((i * 83 + t * 180) % ww);
    const y = wy + ((i * 47 + t * 260) % wh);
    ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x - 12, y + 34); ctx.stroke();
  }
  // Pot and steam.
  const potX = m.cx, potY = m.top + m.contentH * .66;
  fillRound(ctx, potX - 170 * m.s, potY - 70 * m.s, 340 * m.s, 150 * m.s, 34 * m.s, '#5b6470', '#2b2118', 7 * m.s);
  ctx.fillStyle = '#3f4854'; ctx.fillRect(potX - 195 * m.s, potY - 88 * m.s, 390 * m.s, 34 * m.s);
  ctx.strokeStyle = 'rgba(255,255,255,.55)'; ctx.lineWidth = 12 * m.s; ctx.lineCap = 'round';
  for (let i = 0; i < 4; i++) {
    const sx = potX - 90 * m.s + i * 60 * m.s;
    ctx.beginPath();
    ctx.moveTo(sx, potY - 110 * m.s);
    ctx.bezierCurveTo(sx - 50, potY - 180 - Math.sin(t + i) * 20, sx + 50, potY - 230, sx + Math.sin(t * 1.4 + i) * 30, potY - 300 * m.s);
    ctx.stroke();
  }
  drawPill(ctx, cleanTitle(data.beat.title) || 'COZY KITCHEN', m.cx, m.top + 18 * m.s, { align: 'center', s: m.s, fill: '#6b8f71', color: '#fff' });
  drawBeatChips(ctx, env, data, keywords(data.beat.text, 3));
}

function drawDefault(ctx, cfg, t, data, env) {
  const { m, primary, accent, text } = env;
  const cx = m.cx, cy = m.top + m.contentH * .48;
  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(t * .25);
  ctx.strokeStyle = primary; ctx.lineWidth = 8 * m.s;
  ctx.beginPath(); ctx.arc(0, 0, 170 * m.s, 0, TAU); ctx.stroke();
  ctx.strokeStyle = accent;
  ctx.beginPath(); ctx.ellipse(0, 0, 260 * m.s, 90 * m.s, .5, 0, TAU); ctx.stroke();
  ctx.restore();
  drawPill(ctx, cleanTitle(data.beat.title) || cfg.subtitle || 'VIDEO BEAT', m.cx, m.top + 20 * m.s, { align: 'center', s: m.s, fill: primary, color: '#fff' });
  drawBeatChips(ctx, env, data, keywords(data.beat.text, 4));
}

const RENDERERS = {
  'video-all-answers-science-paradox': drawBlueprint,
  'video-zack-d-3d-explainer': drawZack,
  'video-engineered-within-3d-cutaway': drawCutaway,
  'video-three-d-series-civil-physics': drawCivil,
  'video-fern-3d-noir-documentary': drawNoir,
  'video-pixelatepast-blocky-storytime': drawBlocky,
  'video-rick-clips-3d-stickman': drawRick,
  'video-cgp-grey-stickman-essay': drawCgp,
  'video-minutephysics-whiteboard-doodle': drawWhiteboard,
  'video-paint-explainer-comic-listicle': drawPaintComic,
  'video-vox-editorial-explainer': drawVox,
  'video-zelva-25d-parallax-story': drawZelva,
  'video-mythic-shadow-puppet-theater': drawShadowPuppet,
  'video-guldies-claymation-stopmotion': drawClay,
  'video-aimkid-rubber-hose-cartoon': drawRubberHose,
  'video-ghibli-anime-cooking-asmr': drawGhibliKitchen,
};

export function drawStyleLayer(ctx, cfg, tSec, W, H) {
  const m = metrics(W, H);
  const data = activeBeat(cfg, tSec);
  const env = { ...commonFrame(ctx, { ...cfg, W, H }, tSec), m, W, H };
  const renderer = RENDERERS[cfg.style_id] || drawDefault;
  ctx.save();
  try {
    renderer(ctx, cfg, tSec, data, env);
  } finally {
    ctx.restore();
  }
  // Beat counter is common to every style and stays outside the renderer's
  // save/restore boundary.
  drawBeatCounter(ctx, env, data);
}
