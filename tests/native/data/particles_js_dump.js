'use strict';
const fs = require('fs');
const path = require('path');
const root = path.resolve(__dirname, '../../..');
const rt = path.join(root, 'web', 'runtime');
const schema = JSON.parse(fs.readFileSync(path.join(rt, 'schema.json'), 'utf8'));
const presets = JSON.parse(fs.readFileSync(path.join(rt, 'presets.json'), 'utf8'));
const cases = JSON.parse(fs.readFileSync(path.join(__dirname, 'particles_cases.json'), 'utf8'));

const parseColor = s => {
  const m = /^#([0-9a-f]{3,8})$/i.exec(s);
  if (!m) return null;
  let h = m[1];
  if (h.length <= 4) h = [...h].map(c => c + c).join('');
  const n = [0, 2, 4, 6].map(i => (i < h.length ? parseInt(h.slice(i, i + 2), 16) : 255));
  return [n[0], n[1], n[2], n[3] / 255];
};
const kindDefaults = (family, name) => {
  const out = {};
  for (const p of schema.kinds[family][name].params) if (p.default != null) out[p.name] = p.default;
  return out;
};
global.c2v = {
  util: { parseColor, kindDefaults, presets, resolve: v => v, hasAnim: () => false, springStep: () => [0, 0] },
  registerAnim() {}, registerLayer() {},
};
for (const f of ['sources.js', 'particles.js']) eval(fs.readFileSync(path.join(rt, 'kinds', f), 'utf8'));

const out = cases.map(c => {
  const p = Object.assign(kindDefaults('layer', 'particles'), c.params);
  const ctx = { W: c.W, H: c.H, t: c.t, duration: c.duration, node: { layer: { params: c.params } }, scope: { values: {} } };
  return { name: c.name, rows: c2v.util.particlesAt(p, ctx) };
});
fs.writeFileSync(path.join(__dirname, 'particles_js.json'), JSON.stringify(out));
