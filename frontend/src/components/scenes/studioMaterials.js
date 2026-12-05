import * as THREE from 'three';

/**
 * Creates a rounded rectangle THREE.Shape centered at (0, 0).
 */
export function createRoundedRectShape(width, height, radius) {
  const shape = new THREE.Shape();
  const x = -width / 2;
  const y = -height / 2;
  const r = Math.min(radius, width / 2, height / 2);

  shape.moveTo(x + r, y);
  shape.lineTo(x + width - r, y);
  shape.quadraticCurveTo(x + width, y, x + width, y + r);
  shape.lineTo(x + width, y + height - r);
  shape.quadraticCurveTo(x + width, y + height, x + width - r, y + height);
  shape.lineTo(x + r, y + height);
  shape.quadraticCurveTo(x, y + height, x, y + height - r);
  shape.lineTo(x, y + r);
  shape.quadraticCurveTo(x, y, x + r, y);
  shape.closePath();
  return shape;
}

/**
 * Generates a lightweight procedural studio softbox environment texture.
 * Supports both light-studio ('studio'/'checkpoint') and dark-navy cinematic ('cinematic') modes.
 */
export function createStudioEnvTexture(mode = 'studio') {
  if (typeof document === 'undefined') return null;
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 256;
  const ctx = canvas.getContext?.('2d');
  if (!ctx) return null;

  const isCinematic = mode === 'cinematic';
  const bg = ctx.createLinearGradient(0, 0, 0, 256);
  if (isCinematic) {
    bg.addColorStop(0, '#1E293B');
    bg.addColorStop(0.45, '#283747');
    bg.addColorStop(0.6, '#0B1228');
    bg.addColorStop(1, '#070B19');
  } else {
    bg.addColorStop(0, '#FFFFFF');
    bg.addColorStop(0.45, '#E0E7FF');
    bg.addColorStop(0.55, '#F1F5F9');
    bg.addColorStop(1, '#CBD5E1');
  }
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, 512, 256);

  const drawSoftbox = (cx, cy, rx, ry, color) => {
    ctx.save();
    ctx.translate(cx, cy);
    ctx.scale(1, ry / rx);
    const grad = ctx.createRadialGradient(0, 0, rx * 0.08, 0, 0, rx);
    grad.addColorStop(0, color);
    grad.addColorStop(1, 'rgba(255,255,255,0)');
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(0, 0, rx, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  };

  if (isCinematic) {
    drawSoftbox(140, 58, 105, 38, 'rgba(255, 255, 255, 0.96)');
    drawSoftbox(390, 72, 70, 18, 'rgba(56, 189, 248, 0.82)');
    drawSoftbox(40, 110, 74, 10, 'rgba(195, 214, 230, 0.92)');
    drawSoftbox(256, 180, 120, 26, 'rgba(99, 102, 241, 0.55)');
  } else {
    drawSoftbox(140, 62, 95, 42, 'rgba(255, 255, 255, 0.95)');
    drawSoftbox(385, 78, 85, 36, 'rgba(199, 210, 254, 0.85)');
    drawSoftbox(256, 200, 120, 30, 'rgba(224, 242, 254, 0.65)');
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.mapping = THREE.EquirectangularReflectionMapping;
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Semiconductor PCB trace texture for the Enterprise Intelligence Core.
 * Supports crisp light-ceramic ('light') or dark-indigo ('dark') theme.
 */
export function createCircuitBoardTexture(theme = 'light') {
  if (typeof document === 'undefined') return null;
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 512;
  const ctx = canvas.getContext?.('2d');
  if (!ctx) return null;

  const isDark = theme === 'dark';
  ctx.fillStyle = isDark ? '#0F172A' : '#F8FAFC';
  ctx.fillRect(0, 0, 512, 512);

  // Fine technical micro-grid
  ctx.strokeStyle = isDark ? 'rgba(99, 102, 241, 0.18)' : 'rgba(99, 102, 241, 0.22)';
  ctx.lineWidth = 1;
  for (let i = 32; i < 512; i += 32) {
    ctx.beginPath();
    ctx.moveTo(i, 0);
    ctx.lineTo(i, 512);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(0, i);
    ctx.lineTo(512, i);
    ctx.stroke();
  }

  const drawTrace = (points, color, width = 2.5) => {
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.beginPath();
    points.forEach(([x, y], idx) => {
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
    const last = points[points.length - 1];
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(last[0], last[1], 4.5, 0, Math.PI * 2);
    ctx.fill();
  };

  for (let k = -3; k <= 3; k++) {
    const offset = k * 24;
    const c = isDark
      ? (k % 2 === 0 ? '#38BDF8' : '#6366F1')
      : (k % 2 === 0 ? '#2563EB' : '#4F46E5');
    drawTrace([[256 + offset, 180], [256 + offset, 118], [256 + offset * 1.55, 52]], c);
    drawTrace([[256 + offset, 332], [256 + offset, 394], [256 + offset * 1.55, 460]], c);
    drawTrace([[180, 256 + offset], [118, 256 + offset], [52, 256 + offset * 1.55]], c);
    drawTrace([[332, 256 + offset], [394, 256 + offset], [460, 256 + offset * 1.55]], c);
  }

  ctx.strokeStyle = isDark ? '#38BDF8' : '#4F46E5';
  ctx.lineWidth = 3;
  ctx.strokeRect(172, 172, 168, 168);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Generates a soft contact shadow radial texture.
 */
export function createContactShadowTexture(dark = false) {
  if (typeof document === 'undefined') return null;
  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 256;
  const ctx = canvas.getContext?.('2d');
  if (!ctx) return null;

  const grad = ctx.createRadialGradient(128, 128, 16, 128, 128, 124);
  if (dark) {
    grad.addColorStop(0, 'rgba(2, 6, 23, 0.65)');
    grad.addColorStop(0.55, 'rgba(15, 23, 42, 0.25)');
    grad.addColorStop(1, 'rgba(11, 18, 40, 0)');
  } else {
    grad.addColorStop(0, 'rgba(30, 27, 75, 0.22)');
    grad.addColorStop(0.5, 'rgba(67, 56, 202, 0.08)');
    grad.addColorStop(1, 'rgba(248, 250, 252, 0)');
  }
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 256, 256);

  const tex = new THREE.CanvasTexture(canvas);
  tex.needsUpdate = true;
  return tex;
}

/**
 * Lightweight custom GLSL shader for animated flowing energy pulses along TubeGeometry UVs.
 */
export function createEnergyPathShader(baseHex = '#1E3A8A', pulseHex = '#38BDF8', speed = 0.65, reverse = false) {
  return new THREE.ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uBaseColor: { value: new THREE.Color(baseHex) },
      uPulseColor: { value: new THREE.Color(pulseHex) },
      uSpeed: { value: speed },
      uDirection: { value: reverse ? -1.0 : 1.0 },
    },
    vertexShader: `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      uniform float uTime;
      uniform vec3 uBaseColor;
      uniform vec3 uPulseColor;
      uniform float uSpeed;
      uniform float uDirection;
      varying vec2 vUv;
      void main() {
        float flow = fract(vUv.x * 2.0 - uTime * uSpeed * uDirection);
        float pulse = smoothstep(0.65, 0.92, flow) * (1.0 - smoothstep(0.92, 1.0, flow));
        vec3 col = mix(uBaseColor, uPulseColor, clamp(pulse * 1.35, 0.0, 1.0));
        gl_FragColor = vec4(col, 0.92);
      }
    `,
    transparent: true,
  });
}

/**
 * Lightweight custom GLSL shader for an atmospheric technical floor grid with radial fade.
 */
export function createTechGridShader(lineHex = '#6366F1', ringHex = '#06B6D4', opacityScale = 0.16) {
  return new THREE.ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uLineColor: { value: new THREE.Color(lineHex) },
      uRingColor: { value: new THREE.Color(ringHex) },
      uOpacity: { value: opacityScale },
    },
    vertexShader: `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      uniform float uTime;
      uniform vec3 uLineColor;
      uniform vec3 uRingColor;
      uniform float uOpacity;
      varying vec2 vUv;
      void main() {
        vec2 centered = (vUv - 0.5) * 2.0;
        float dist = length(centered);
        float fade = smoothstep(0.95, 0.16, dist);
        vec2 gridUv = abs(fract(vUv * 24.0 - 0.5) - 0.5) / fwidth(vUv * 24.0);
        float line = 1.0 - min(min(gridUv.x, gridUv.y), 1.0);
        float wave = 0.5 + 0.5 * sin(dist * 10.0 - uTime * 1.35);
        vec3 col = mix(uLineColor, uRingColor, wave * 0.55);
        gl_FragColor = vec4(col, line * fade * uOpacity);
      }
    `,
    transparent: true,
    depthWrite: false,
  });
}
