// ---------------------------------------------------------------------------
// Sample scenes, painted at the real sizes phones and cameras save. Light always
// comes from the upper left, as it does on the table they are laid on.
// ---------------------------------------------------------------------------

function vgrad(ctx, y0, y1, stops) {
  const g = ctx.createLinearGradient(0, y0, 0, y1);
  stops.forEach(s => g.addColorStop(s[0], s[1]));
  return g;
}

function blob(ctx, x, y, r, inner, outer) {
  const g = ctx.createRadialGradient(x, y, 0, x, y, r);
  g.addColorStop(0, inner);
  g.addColorStop(1, outer);
  ctx.fillStyle = g;
  ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
}

function trees(ctx, W, y, h, rnd, tones) {
  for (let i = 0; i < 26; i++) {
    const x = rnd() * W, r = h * (0.35 + rnd() * 0.5);
    blob(ctx, x, y + rnd() * h * 0.3, r, tones[i % tones.length], 'rgba(30,60,35,0)');
  }
  ctx.fillStyle = tones[0];
  ctx.fillRect(0, y + h * 0.45, W, h * 0.55);
}

function grassField(ctx, W, y0, H, rnd, base) {
  ctx.fillStyle = vgrad(ctx, y0, H, [[0, base[0]], [1, base[1]]]);
  ctx.fillRect(0, y0, W, H - y0);
  const n = Math.round(W * (H - y0) / 900);
  ctx.lineCap = 'round';
  for (let i = 0; i < n; i++) {
    const y = y0 + Math.pow(rnd(), 0.7) * (H - y0);
    const t = (y - y0) / (H - y0);
    const x = rnd() * W;
    const len = (4 + rnd() * 16) * (0.3 + t * 2.2) * W / 4000;
    const l = 26 + rnd() * 22 + t * 6;
    ctx.strokeStyle = 'hsl(' + (88 + rnd() * 26) + ',' + (34 + rnd() * 20) + '%,' + l + '%)';
    ctx.lineWidth = (1 + t * 3) * W / 4000;
    ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + (rnd() - 0.5) * len * 0.6, y - len); ctx.stroke();
  }
}

function grain(ctx, W, H, rnd, amount) {
  if (!amount) return;
  const t = makeCanvas(256, 256);
  const tc = t.getContext('2d');
  const img = tc.createImageData(256, 256);
  for (let i = 0; i < img.data.length; i += 4) {
    const v = 128 + (rnd() - 0.5) * 255;
    img.data[i] = v + (rnd() - 0.5) * 30; img.data[i + 1] = v; img.data[i + 2] = v + (rnd() - 0.5) * 30; img.data[i + 3] = 255;
  }
  tc.putImageData(img, 0, 0);
  ctx.save();
  ctx.globalCompositeOperation = 'overlay';
  ctx.globalAlpha = amount;
  const off = Math.floor(rnd() * 256);
  ctx.translate(off, off);
  ctx.fillStyle = ctx.createPattern(t, 'repeat');
  ctx.fillRect(-off, -off, W, H);
  ctx.restore();
  freeCanvas(t);
}

function sky(ctx, W, H, top, bottom) {
  // The gradient runs over the given height; the colour carries on to the bottom so
  // nothing is left unpainted behind the ground.
  ctx.fillStyle = vgrad(ctx, 0, H, [[0, top], [1, bottom]]);
  ctx.fillRect(0, 0, W, ctx.canvas.height);
}

function shadowEllipse(ctx, x, y, rx, ry, a) {
  ctx.save();
  ctx.translate(x, y); ctx.scale(1, ry / rx);
  const g = ctx.createRadialGradient(0, 0, 0, 0, 0, rx);
  g.addColorStop(0, 'rgba(10,20,10,' + a + ')');
  g.addColorStop(1, 'rgba(10,20,10,0)');
  ctx.fillStyle = g;
  ctx.beginPath(); ctx.arc(0, 0, rx, 0, Math.PI * 2); ctx.fill();
  ctx.restore();
}

function label(ctx, text, x, y, size, colour, weight, align) {
  ctx.fillStyle = colour;
  ctx.font = (weight || 600) + ' ' + Math.round(size) + 'px "Barlow Condensed", "Barlow", sans-serif';
  ctx.textAlign = align || 'left';
  ctx.textBaseline = 'alphabetic';
  ctx.fillText(text, x, y);
}

const SCENES = {
  ball(ctx, W, H, rnd) {
    sky(ctx, W, H * 0.4, '#8fb5cf', '#d5e3ea');
    ctx.fillStyle = '#58606a'; ctx.fillRect(0, H * 0.22, W, H * 0.14);
    const crowd = ['rgba(200,60,70,0.55)', 'rgba(240,240,235,0.5)', 'rgba(40,70,140,0.55)', 'rgba(250,200,60,0.45)', 'rgba(30,30,40,0.5)'];
    for (let i = 0; i < 160; i++) blob(ctx, rnd() * W, H * (0.23 + rnd() * 0.12), W * (0.012 + rnd() * 0.03), crowd[i % crowd.length], 'rgba(90,96,106,0)');
    for (let i = 0; i < 26; i++) blob(ctx, rnd() * W, H * (0.08 + rnd() * 0.2), W * (0.02 + rnd() * 0.03), 'rgba(255,255,240,0.35)', 'rgba(255,255,240,0)');
    grassField(ctx, W, H * 0.36, H, rnd, ['#4f8a3c', '#24521d']);
    for (let i = 0; i < 6; i++) {
      ctx.fillStyle = i % 2 ? 'rgba(255,255,255,0.035)' : 'rgba(0,0,0,0.04)';
      ctx.beginPath(); ctx.moveTo(W * (i / 6) - W * 0.1, H * 0.36); ctx.lineTo(W * ((i + 1) / 6) - W * 0.1, H * 0.36);
      ctx.lineTo(W * ((i + 1) / 6) * 1.6 - W * 0.4, H); ctx.lineTo(W * (i / 6) * 1.6 - W * 0.4, H); ctx.fill();
    }
    const cx = W * 0.53, cy = H * 0.63, rx = W * 0.18, ry = H * 0.13;
    shadowEllipse(ctx, cx + rx * 0.22, cy + ry * 0.95, rx * 1.05, ry * 0.32, 0.55);
    ctx.save();
    ctx.translate(cx, cy); ctx.rotate(-0.2);
    ctx.beginPath(); ctx.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2); ctx.clip();
    const g = ctx.createRadialGradient(-rx * 0.4, -ry * 0.55, rx * 0.05, 0, 0, rx * 1.1);
    g.addColorStop(0, '#fbf8f1'); g.addColorStop(0.45, '#e5dfd2'); g.addColorStop(1, '#8e877b');
    ctx.fillStyle = g; ctx.fillRect(-rx, -ry, rx * 2, ry * 2);
    ctx.fillStyle = 'rgba(28,52,110,0.88)';
    ctx.beginPath(); ctx.ellipse(-rx * 0.38, 0, rx * 0.1, ry * 1.05, 0, 0, Math.PI * 2); ctx.fill();
    ctx.beginPath(); ctx.ellipse(rx * 0.38, 0, rx * 0.1, ry * 1.05, 0, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = 'rgba(196,40,52,0.85)';
    ctx.beginPath(); ctx.ellipse(-rx * 0.24, 0, rx * 0.035, ry * 1.02, 0, 0, Math.PI * 2); ctx.fill();
    ctx.beginPath(); ctx.ellipse(rx * 0.24, 0, rx * 0.035, ry * 1.02, 0, 0, Math.PI * 2); ctx.fill();
    const sh = ctx.createLinearGradient(-rx, -ry, rx, ry);
    sh.addColorStop(0, 'rgba(255,255,255,0.18)'); sh.addColorStop(0.6, 'rgba(0,0,0,0)'); sh.addColorStop(1, 'rgba(0,0,0,0.35)');
    ctx.fillStyle = sh; ctx.fillRect(-rx, -ry, rx * 2, ry * 2);
    ctx.strokeStyle = 'rgba(60,50,40,0.75)'; ctx.lineWidth = W * 0.0018;
    ctx.beginPath(); ctx.ellipse(0, -ry * 0.05, rx * 0.98, ry * 0.12, 0, Math.PI, Math.PI * 2); ctx.stroke();
    ctx.lineWidth = W * 0.0012;
    for (let t = -0.6; t <= 0.6; t += 0.08) {
      const x = rx * t, y = -ry * 0.05 - ry * 0.12 * Math.sqrt(Math.max(0, 1 - t * t));
      ctx.beginPath(); ctx.moveTo(x, y - ry * 0.05); ctx.lineTo(x, y + ry * 0.05); ctx.stroke();
    }
    ctx.restore();
    grain(ctx, W, H, rnd, 0.5);
  },

  stall(ctx, W, H, rnd, variant) {
    if (variant === 3) {
      // A second later with the phone moving: the same scene, nudged and smeared.
      const c = makeCanvas(W, H);
      SCENES.stall(c.getContext('2d'), W, H, TL.mulberry32(seedFor('IMG_4127.JPG')), 0);
      const k = 0.12, s = makeCanvas(Math.round(W * k), Math.round(H * k));
      s.getContext('2d').drawImage(c, 0, 0, s.width, s.height);
      ctx.imageSmoothingEnabled = true;
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(s, 0, 0, s.width, s.height, W * 0.006, H * 0.003, W, H);
      ctx.globalAlpha = 0.35;
      ctx.drawImage(s, 0, 0, s.width, s.height, W * 0.012, H * 0.005, W, H);
      ctx.globalAlpha = 1;
      freeCanvas(c); freeCanvas(s);
      grain(ctx, W, H, rnd, 0.32);
      return;
    }
    const shift = variant === 2 ? -W * 0.12 : 0;
    sky(ctx, W, H * 0.45, '#9cc2dc', '#e3eef4');
    trees(ctx, W, H * 0.18, H * 0.3, rnd, ['#3d6b3a', '#4d7c45', '#2f5a30']);
    grassField(ctx, W, H * 0.55, H, rnd, ['#6c9a4f', '#3f6e30']);
    // canopy
    const L = W * 0.14 + shift, R = W * 0.9 + shift, top = H * 0.12, eave = H * 0.27;
    ctx.fillStyle = '#d7dde2'; ctx.fillRect(L + W * 0.01, eave, W * 0.012, H * 0.42); ctx.fillRect(R - W * 0.022, eave, W * 0.012, H * 0.42);
    for (let i = 0; i < 10; i++) {
      ctx.fillStyle = i % 2 ? '#f4f1ea' : '#c8323e';
      const a = L + (R - L) * i / 10, b = L + (R - L) * (i + 1) / 10;
      ctx.beginPath(); ctx.moveTo((a + (L + R) / 2) / 2, top); ctx.lineTo((b + (L + R) / 2) / 2, top); ctx.lineTo(b, eave); ctx.lineTo(a, eave); ctx.fill();
    }
    for (let i = 0; i < 20; i++) {
      ctx.fillStyle = ['#2f6fb0', '#f2c23a', '#c8323e', '#3a9a6a'][i % 4];
      const a = L + (R - L) * i / 20;
      ctx.beginPath(); ctx.moveTo(a, eave); ctx.lineTo(a + (R - L) / 20, eave); ctx.lineTo(a + (R - L) / 40, eave + H * 0.05); ctx.fill();
    }
    // table and cloth
    const ty = H * 0.56;
    ctx.fillStyle = '#2c5ea0'; ctx.fillRect(L + W * 0.03, ty, R - L - W * 0.06, H * 0.2);
    ctx.fillStyle = 'rgba(255,255,255,0.18)';
    for (let x = L + W * 0.03; x < R - W * 0.03; x += W * 0.03) ctx.fillRect(x, ty, W * 0.012, H * 0.2);
    ctx.fillStyle = 'rgba(0,0,0,0.25)'; ctx.fillRect(L + W * 0.03, ty + H * 0.17, R - L - W * 0.06, H * 0.03);
    // cakes
    const cols = ['#7a4a2b', '#f3d7e0', '#e9c46a', '#5b3a29', '#f6f0e4', '#c76b8f'];
    for (let i = 0; i < 9; i++) {
      const x = L + W * 0.08 + i * (R - L - W * 0.14) / 8, y = ty - H * 0.01;
      shadowEllipse(ctx, x + W * 0.012, y + H * 0.006, W * 0.04, H * 0.012, 0.45);
      ctx.fillStyle = '#e8ecef'; ctx.fillRect(x - W * 0.035, y - H * 0.006, W * 0.07, H * 0.008);
      const c = cols[i % cols.length], h = H * (0.05 + rnd() * 0.05), w = W * (0.025 + rnd() * 0.012);
      ctx.fillStyle = c; ctx.fillRect(x - w, y - h, w * 2, h);
      ctx.fillStyle = 'rgba(255,255,255,0.55)'; ctx.fillRect(x - w, y - h, w * 2, h * 0.18);
      ctx.fillStyle = 'rgba(0,0,0,0.18)'; ctx.fillRect(x + w * 0.4, y - h, w * 0.6, h);
    }
    // chalkboard sign, standing on the grass
    const sx = W * 0.05 + (variant === 2 ? W * 0.7 : 0), sy = H * 0.58;
    shadowEllipse(ctx, sx + W * 0.08, sy + H * 0.3, W * 0.08, H * 0.015, 0.5);
    ctx.fillStyle = '#6b4a2e'; ctx.fillRect(sx, sy, W * 0.13, H * 0.3);
    ctx.fillStyle = '#23292b'; ctx.fillRect(sx + W * 0.008, sy + H * 0.01, W * 0.114, H * 0.2);
    label(ctx, 'BAKE SALE', sx + W * 0.065, sy + H * 0.075, H * 0.05, '#f1f3ee', 700, 'center');
    label(ctx, 'all cakes £1.50', sx + W * 0.065, sy + H * 0.14, H * 0.03, '#e8e2a0', 500, 'center');
    label(ctx, 'for the club tour', sx + W * 0.065, sy + H * 0.18, H * 0.024, '#d6e7ee', 500, 'center');
    grain(ctx, W, H, rnd, 0.34);
  },

  cakes(ctx, W, H, rnd) {
    ctx.fillStyle = '#2c5ea0'; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = 'rgba(255,255,255,0.16)';
    for (let x = 0; x < W; x += W * 0.08) ctx.fillRect(x, 0, W * 0.03, H);
    ctx.fillStyle = 'rgba(0,0,0,0.08)';
    for (let y = 0; y < H; y += W * 0.08) ctx.fillRect(0, y, W, W * 0.03);
    const tray = { x: W * 0.08, y: H * 0.14, w: W * 0.84, h: H * 0.74 };
    ctx.fillStyle = 'rgba(0,0,0,0.3)'; ctx.fillRect(tray.x + W * 0.02, tray.y + W * 0.025, tray.w, tray.h);
    ctx.fillStyle = '#c9cfd4'; ctx.fillRect(tray.x, tray.y, tray.w, tray.h);
    ctx.fillStyle = vgrad(ctx, tray.y, tray.y + tray.h, [[0, 'rgba(255,255,255,0.45)'], [1, 'rgba(0,0,0,0.12)']]);
    ctx.fillRect(tray.x, tray.y, tray.w, tray.h);
    const frost = ['#f7d6e2', '#fbf4e8', '#d7ecf5', '#f2e3a8', '#e7c2d8', '#c9e8c8'];
    const r = tray.w / 7.2;
    for (let row = 0; row < 4; row++) {
      for (let col = 0; col < 3; col++) {
        const x = tray.x + tray.w * (col + 0.5) / 3, y = tray.y + tray.h * (row + 0.5) / 4;
        shadowEllipse(ctx, x + r * 0.18, y + r * 0.22, r * 1.05, r * 0.9, 0.5);
        blob(ctx, x, y, r * 1.02, '#a0612d', '#6e3f1d');
        const f = frost[(row * 3 + col) % frost.length];
        for (let k = 0; k < 5; k++) {
          const rr = r * (0.9 - k * 0.16);
          const gg = ctx.createRadialGradient(x - rr * 0.35, y - rr * 0.4, rr * 0.1, x, y, rr);
          gg.addColorStop(0, '#ffffff'); gg.addColorStop(0.5, f); gg.addColorStop(1, 'rgba(0,0,0,0.12)');
          ctx.fillStyle = gg; ctx.beginPath(); ctx.arc(x + k * r * 0.03, y - k * r * 0.05, rr, 0, Math.PI * 2); ctx.fill();
        }
        for (let k = 0; k < 40; k++) {
          const a = rnd() * Math.PI * 2, d = rnd() * r * 0.75;
          ctx.fillStyle = ['#e23d5d', '#f6c844', '#3d8fd6', '#43b06a', '#ffffff'][k % 5];
          ctx.save(); ctx.translate(x + Math.cos(a) * d, y + Math.sin(a) * d); ctx.rotate(rnd() * 3);
          ctx.fillRect(-r * 0.05, -r * 0.012, r * 0.1, r * 0.024); ctx.restore();
        }
      }
    }
    grain(ctx, W, H, rnd, 0.32);
  },

  queue(ctx, W, H, rnd) {
    SCENES.stall(ctx, W, H, rnd, 0);
    const kit = ['#355c7d', '#6c5b7b', '#c06c84', '#2a9d8f', '#e9c46a', '#264653', '#8d99ae', '#d9774a'];
    for (let i = 0; i < 9; i++) {
      const x = W * (0.12 + i * 0.09 + (rnd() - 0.5) * 0.02), base = H * (0.9 + (rnd() - 0.5) * 0.04);
      const h = H * (0.3 + rnd() * 0.06), w = W * 0.05;
      shadowEllipse(ctx, x + w * 0.6, base, w * 0.9, H * 0.012, 0.5);
      ctx.fillStyle = kit[i % kit.length];
      ctx.beginPath(); ctx.moveTo(x - w / 2, base); ctx.lineTo(x - w * 0.45, base - h * 0.75); ctx.quadraticCurveTo(x, base - h * 0.85, x + w * 0.45, base - h * 0.75); ctx.lineTo(x + w / 2, base); ctx.fill();
      ctx.fillStyle = 'rgba(0,0,0,0.22)'; ctx.fillRect(x + w * 0.1, base - h * 0.75, w * 0.4, h * 0.75);
      blob(ctx, x - w * 0.05, base - h * 0.88, w * 0.32, ['#e0b48f', '#8a5a3c', '#f1d0b5', '#5c3b28'][i % 4], ['#b88a66', '#6b4129', '#d2ab8c', '#432a1b'][i % 4]);
      ctx.fillStyle = ['#2b2420', '#4a3426', '#c9a35b', '#1d1a18'][i % 4];
      ctx.beginPath(); ctx.arc(x - w * 0.05, base - h * 0.92, w * 0.3, Math.PI, Math.PI * 2); ctx.fill();
    }
    grain(ctx, W, H, rnd, 0.3);
  },

  pitch(ctx, W, H, rnd) {
    sky(ctx, W, H * 0.4, '#a7c7de', '#eef3f5');
    trees(ctx, W, H * 0.2, H * 0.2, rnd, ['#355c34', '#43703f', '#2a4b2a']);
    const hz = H * 0.38;
    grassField(ctx, W, hz, H, rnd, ['#5f9a46', '#2d6427']);
    for (let i = 0; i < 9; i++) {
      ctx.fillStyle = i % 2 ? 'rgba(255,255,255,0.05)' : 'rgba(0,0,0,0.05)';
      const y0 = hz + (H - hz) * Math.pow(i / 9, 1.6), y1 = hz + (H - hz) * Math.pow((i + 1) / 9, 1.6);
      ctx.fillRect(0, y0, W, y1 - y0);
    }
    ctx.strokeStyle = 'rgba(255,255,255,0.85)'; ctx.lineWidth = W * 0.003;
    ctx.beginPath(); ctx.moveTo(0, hz + H * 0.05); ctx.lineTo(W, hz + H * 0.04); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(W * 0.1, H); ctx.lineTo(W * 0.42, hz + H * 0.04); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(W * 0.96, H); ctx.lineTo(W * 0.7, hz + H * 0.04); ctx.stroke();
    const px = W * 0.56, py = hz + H * 0.04, ph = H * 0.26;
    ctx.strokeStyle = '#f7f7f2'; ctx.lineWidth = W * 0.004;
    ctx.beginPath(); ctx.moveTo(px - W * 0.03, py); ctx.lineTo(px - W * 0.03, py - ph); ctx.moveTo(px + W * 0.03, py); ctx.lineTo(px + W * 0.03, py - ph);
    ctx.moveTo(px - W * 0.03, py - ph * 0.3); ctx.lineTo(px + W * 0.03, py - ph * 0.3); ctx.stroke();
    const kits = [['#7a1f2b', '#f2f2f2'], ['#1f3f7a', '#e3c25a']];
    for (let i = 0; i < 16; i++) {
      const t = rnd(), y = hz + H * 0.06 + t * (H - hz) * 0.55, s = (0.4 + t * 1.6) * H * 0.05;
      const x = W * (0.08 + rnd() * 0.84);
      const k = kits[i % 2];
      shadowEllipse(ctx, x + s * 0.3, y, s * 0.5, s * 0.12, 0.5);
      ctx.fillStyle = k[0]; ctx.fillRect(x - s * 0.22, y - s * 1.5, s * 0.44, s * 0.7);
      ctx.fillStyle = k[1]; ctx.fillRect(x - s * 0.2, y - s * 0.8, s * 0.4, s * 0.25);
      ctx.fillStyle = '#e7e3dc'; ctx.fillRect(x - s * 0.18, y - s * 0.55, s * 0.12, s * 0.55); ctx.fillRect(x + s * 0.06, y - s * 0.55, s * 0.12, s * 0.55);
      blob(ctx, x, y - s * 1.7, s * 0.2, '#d9aa86', '#8f6142');
    }
    grain(ctx, W, H, rnd, 0.3);
  },

  doorstep(ctx, W, H, rnd) {
    ctx.fillStyle = '#8b4a37'; ctx.fillRect(0, 0, W, H);
    const bw = W * 0.06, bh = H * 0.03;
    for (let y = 0, r = 0; y < H; y += bh, r++) {
      for (let x = (r % 2) * -bw / 2; x < W; x += bw) {
        const l = 30 + rnd() * 10;
        ctx.fillStyle = 'hsl(' + (10 + rnd() * 10) + ',45%,' + l + '%)';
        ctx.fillRect(x + 3, y + 3, bw - 6, bh - 6);
      }
    }
    ctx.fillStyle = vgrad(ctx, 0, H, [[0, 'rgba(255,240,220,0.18)'], [1, 'rgba(0,0,0,0.25)']]);
    ctx.fillRect(0, 0, W, H);
    // the door, on the left of the frame, with its number
    const dx = W * 0.08, dw = W * 0.26, dy = H * 0.06, dh = H * 0.74;
    ctx.fillStyle = '#e9e6dd'; ctx.fillRect(dx - W * 0.015, dy - H * 0.02, dw + W * 0.03, dh + H * 0.02);
    ctx.fillStyle = '#1f4a3c'; ctx.fillRect(dx, dy, dw, dh);
    ctx.fillStyle = 'rgba(255,255,255,0.08)'; ctx.fillRect(dx + dw * 0.1, dy + dh * 0.08, dw * 0.35, dh * 0.38); ctx.fillRect(dx + dw * 0.55, dy + dh * 0.08, dw * 0.35, dh * 0.38);
    ctx.fillStyle = 'rgba(0,0,0,0.2)'; ctx.fillRect(dx + dw * 0.1, dy + dh * 0.52, dw * 0.35, dh * 0.38); ctx.fillRect(dx + dw * 0.55, dy + dh * 0.52, dw * 0.35, dh * 0.38);
    blob(ctx, dx + dw * 0.86, dy + dh * 0.52, dw * 0.035, '#f6dc8a', '#a57b26');
    label(ctx, '14', dx + dw * 0.5, dy + dh * 0.3, dh * 0.16, '#e7c766', 700, 'center');
    // step and the cake box on it, on the right
    ctx.fillStyle = '#b9b6ad'; ctx.fillRect(0, H * 0.8, W, H * 0.2);
    ctx.fillStyle = 'rgba(0,0,0,0.15)'; ctx.fillRect(0, H * 0.8, W, H * 0.015);
    const bx = W * 0.62, by = H * 0.52, bwid = W * 0.2, bht = H * 0.3;
    ctx.fillStyle = 'rgba(0,0,0,0.35)'; ctx.fillRect(bx + W * 0.02, by + H * 0.04, bwid, bht);
    ctx.fillStyle = '#f5f4ef'; ctx.fillRect(bx, by, bwid, bht);
    ctx.fillStyle = 'rgba(0,0,0,0.12)'; ctx.fillRect(bx + bwid * 0.7, by, bwid * 0.3, bht);
    ctx.fillStyle = '#c8323e'; ctx.fillRect(bx + bwid * 0.45, by, bwid * 0.1, bht); ctx.fillRect(bx, by + bht * 0.42, bwid, bht * 0.08);
    label(ctx, 'for the tour fund', bx + bwid * 0.5, by + bht * 0.82, bht * 0.09, '#2c3e50', 600, 'center');
    blob(ctx, W * 0.9, H * 0.66, W * 0.06, '#4e8a3e', '#2b5a22');
    ctx.fillStyle = '#9a5a35'; ctx.fillRect(W * 0.86, H * 0.68, W * 0.08, H * 0.12);
    grain(ctx, W, H, rnd, 0.3);
  },

  screenshot(ctx, W, H) {
    ctx.fillStyle = '#f2f4f7'; ctx.fillRect(0, 0, W, H);
    label(ctx, '09:14', W * 0.09, H * 0.03, H * 0.018, '#111', 600);
    ctx.fillStyle = '#111'; ctx.fillRect(W * 0.78, H * 0.017, W * 0.11, H * 0.012);
    ctx.fillStyle = '#2c5ea0'; ctx.fillRect(0, H * 0.05, W, H * 0.09);
    label(ctx, 'Bake Club', W * 0.06, H * 0.11, H * 0.03, '#fff', 700);
    const card = (y, h) => { ctx.fillStyle = '#ffffff'; ctx.fillRect(W * 0.05, y, W * 0.9, h); ctx.fillStyle = '#d9dee4'; ctx.fillRect(W * 0.05, y + h, W * 0.9, 3); };
    card(H * 0.17, H * 0.2);
    label(ctx, 'Saturday stall: takings', W * 0.09, H * 0.21, H * 0.02, '#1b2430', 700);
    const rows = [['Lemon drizzle', '14 × £1.50'], ['Brownies', '22 × £1.50'], ['Cupcakes', '31 × £1.00'], ['Total', '£85.00']];
    rows.forEach((r, i) => {
      label(ctx, r[0], W * 0.09, H * (0.25 + i * 0.03), H * 0.016, i === 3 ? '#1b2430' : '#4a5562', i === 3 ? 700 : 500);
      label(ctx, r[1], W * 0.91, H * (0.25 + i * 0.03), H * 0.016, '#1b2430', 600, 'right');
    });
    card(H * 0.4, H * 0.3);
    label(ctx, 'Next stall', W * 0.09, H * 0.44, H * 0.02, '#1b2430', 700);
    ctx.fillStyle = '#e3edf6'; ctx.fillRect(W * 0.09, H * 0.46, W * 0.82, H * 0.17);
    ctx.strokeStyle = '#2c5ea0'; ctx.lineWidth = 6;
    ctx.beginPath(); ctx.moveTo(W * 0.15, H * 0.6); ctx.lineTo(W * 0.4, H * 0.52); ctx.lineTo(W * 0.62, H * 0.56); ctx.lineTo(W * 0.84, H * 0.49); ctx.stroke();
    ctx.fillStyle = '#c8323e'; ctx.beginPath(); ctx.arc(W * 0.62, H * 0.56, 18, 0, Math.PI * 2); ctx.fill();
    label(ctx, 'Sat 5 Dec, 10:00 to 14:00', W * 0.09, H * 0.67, H * 0.017, '#4a5562', 500);
    card(H * 0.73, H * 0.12);
    label(ctx, 'Rota: 3 of 6 slots filled', W * 0.09, H * 0.78, H * 0.018, '#1b2430', 600);
    ctx.fillStyle = '#2a9d8f'; ctx.fillRect(W * 0.09, H * 0.8, W * 0.41, H * 0.012);
    ctx.fillStyle = '#d9dee4'; ctx.fillRect(W * 0.5, H * 0.8, W * 0.41, H * 0.012);
    ctx.fillStyle = '#ffffff'; ctx.fillRect(0, H * 0.92, W, H * 0.08);
    for (let i = 0; i < 4; i++) { ctx.fillStyle = i === 0 ? '#2c5ea0' : '#9aa5b1'; ctx.fillRect(W * (0.1 + i * 0.22), H * 0.945, W * 0.08, W * 0.08); }
  },

  logo(ctx, W, H) {
    ctx.clearRect(0, 0, W, H);
    const cx = W / 2, cy = H / 2, r = W * 0.46;
    ctx.fillStyle = '#21436b'; ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = '#f4f1e8'; ctx.lineWidth = W * 0.018; ctx.beginPath(); ctx.arc(cx, cy, r * 0.88, 0, Math.PI * 2); ctx.stroke();
    ctx.fillStyle = '#f4f1e8';
    ctx.beginPath(); ctx.moveTo(cx - r * 0.34, cy + r * 0.05); ctx.lineTo(cx + r * 0.34, cy + r * 0.05); ctx.lineTo(cx + r * 0.24, cy + r * 0.42); ctx.lineTo(cx - r * 0.24, cy + r * 0.42); ctx.fill();
    ctx.fillStyle = '#e07a93';
    ctx.beginPath(); ctx.arc(cx - r * 0.16, cy - r * 0.02, r * 0.2, Math.PI, Math.PI * 2); ctx.arc(cx + r * 0.16, cy - r * 0.02, r * 0.2, Math.PI, Math.PI * 2); ctx.fill();
    ctx.beginPath(); ctx.arc(cx, cy - r * 0.14, r * 0.22, Math.PI, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#c8323e'; ctx.beginPath(); ctx.arc(cx, cy - r * 0.42, r * 0.07, 0, Math.PI * 2); ctx.fill();
    label(ctx, 'BAKE CLUB', cx, cy + r * 0.68, r * 0.19, '#f4f1e8', 700, 'center');
  },

  park(ctx, W, H, rnd) {
    sky(ctx, W, H * 0.45, '#b9cfe0', '#eef2f3');
    trees(ctx, W, H * 0.16, H * 0.3, rnd, ['#4a6f3a', '#5a8046', '#37582d']);
    grassField(ctx, W, H * 0.5, H, rnd, ['#7aa356', '#4d7a35']);
    ctx.fillStyle = '#d8cdb5';
    ctx.beginPath(); ctx.moveTo(W * 0.45, H * 0.5); ctx.lineTo(W * 0.52, H * 0.5); ctx.lineTo(W * 0.85, H); ctx.lineTo(W * 0.35, H); ctx.fill();
    blob(ctx, W * 0.78, H * 0.12, W * 0.08, 'rgba(255,250,225,0.9)', 'rgba(255,250,225,0)');
    grain(ctx, W, H, rnd, 0.25);
  }
};

// Paints a recipe's scene, turned and cropped as the recipe says. Returns a canvas
// holding the stored pixels (sideways for a sideways phone photo).
function seedFor(name) { return name.split('').reduce((a, c) => a * 31 + c.charCodeAt(0) >>> 0, 7); }

function paintRecipe(r) {
  const rnd = TL.mulberry32(seedFor(r.name));
  const sideways = r.orientation === 6;
  if (r.scene === 'doorstep') {
    // The camera's whole frame (3:2, door on the left) cropped to the 4:5 part with
    // the cake box. The preview inside the file keeps the whole frame.
    const k = r.h / 3000;
    const fw = Math.round(4500 * k), fh = r.h;
    const full = makeCanvas(fw, fh);
    SCENES.doorstep(full.getContext('2d'), fw, fh, rnd);
    const c = makeCanvas(r.w, r.h);
    c.getContext('2d').drawImage(full, Math.round(2000 * k), 0, r.w, r.h, 0, 0, r.w, r.h);
    return { canvas: c, full };
  }
  const dw = sideways ? r.h : r.w, dh = sideways ? r.w : r.h;
  const upright = makeCanvas(dw, dh);
  const ctx = upright.getContext('2d', { alpha: r.scene === 'logo' });
  SCENES[r.scene](ctx, dw, dh, rnd, r.variant || 0);
  if (!sideways) return { canvas: upright, full: upright };
  const c = makeCanvas(r.w, r.h);
  const cc = c.getContext('2d');
  cc.translate(0, r.h);
  cc.rotate(-Math.PI / 2);
  cc.drawImage(upright, 0, 0);
  return { canvas: c, full: upright };
}

// The repository keeps the same scenes painted smaller (samples/), so it stays light;
// the page itself paints them at full size.
function scaleRecipe(r, k) {
  if (!k || k === 1 || !r.w) return r;
  return Object.assign({}, r, { w: Math.max(16, Math.round(r.w * k)), h: Math.max(16, Math.round(r.h * k)), motionVideo: r.motionVideo ? Math.round(r.motionVideo * k * k) : 0 });
}

async function buildSampleFile(r, embedded, turn) {
  if (r.kind === 'embedded') {
    if (r.embed === 'pdf') return TL.minimalPdf();
    const b64 = embedded[r.embed] || '';
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  const painted = paintRecipe(r);
  if (turn) { await nextFrame(); await turn(); }
  const mime = r.kind === 'png' ? 'image/png' : r.kind === 'webp' ? 'image/webp' : 'image/jpeg';
  const encoded = await blobToBytes(await canvasToBlob(painted.canvas, mime, r.quality || 0.92));
  let thumb = null;
  if (r.thumb) {
    // Cameras keep the preview the way the pixels are stored; the edited sample keeps
    // the preview of the whole frame from before it was cropped.
    const src = r.thumb === 'uncropped' ? painted.full : painted.canvas;
    const tw = 160, th = Math.round(160 * src.height / src.width);
    const t = makeCanvas(tw, th);
    t.getContext('2d').drawImage(src, 0, 0, tw, th);
    thumb = await blobToBytes(await canvasToBlob(t, 'image/jpeg', 0.7));
    freeCanvas(t);
  }
  if (painted.full !== painted.canvas) freeCanvas(painted.full);
  freeCanvas(painted.canvas);
  return TL.finishSample(r, encoded, thumb);
}
