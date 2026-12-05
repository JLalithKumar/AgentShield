import { Shape } from 'three';

export function buildShieldShape(scale = 1) {
  const s = new Shape();
  const w = 0.88 * scale;
  const top = 1.12 * scale;
  const shoulder = 0.86 * scale;
  const waist = 0.16 * scale;
  const bottom = -1.16 * scale;

  s.moveTo(0, top);
  s.quadraticCurveTo(w * 0.56, top - 0.05 * scale, w, shoulder);
  s.quadraticCurveTo(w * 1.01, waist + 0.35 * scale, w * 0.94, waist);
  s.bezierCurveTo(w * 0.84, -0.52 * scale, w * 0.42, -0.96 * scale, 0, bottom);
  s.bezierCurveTo(-w * 0.42, -0.96 * scale, -w * 0.84, -0.52 * scale, -w * 0.94, waist);
  s.quadraticCurveTo(-w * 1.01, waist + 0.35 * scale, -w, shoulder);
  s.quadraticCurveTo(-w * 0.56, top - 0.05 * scale, 0, top);
  return s;
}
