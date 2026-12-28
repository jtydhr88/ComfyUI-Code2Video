(() => {
  'use strict';
  const BASE = new URL('.', document.currentScript.src).href;
  const byFamily = new Map();
  const code = new Map();
  let table = null;
  const ready = fetch(BASE + 'fonts.json').then(r => {
    if (!r.ok) throw new Error(`fonts.json: HTTP ${r.status}`);
    return r.json();
  }).then(j => {
    const quoted = list => list.map(f => `"${f}"`).join(', ');
    table = { generic: Object.fromEntries(Object.entries(j.generic).map(([k, list]) => [k, quoted(list)])), tail: quoted(j.fallback) };
    for (const f of j.fonts) {
      const faces = f.files.map(x => {
        const d = { weight: f.weight, style: 'normal' };
        if (x.unicode_range) d.unicodeRange = x.unicode_range;
        const face = new FontFace(f.family, `url("${BASE + x.file}")`, d);
        document.fonts.add(face);
        return face;
      });
      byFamily.set(f.family.toLowerCase(), Object.assign({}, f, { faces }));
    }
    return j.fonts;
  });

  const css = v => v.split(',').map(s => table.generic[s.trim().toLowerCase()] || s).join(',') + ', ' + table.tail;
  const families = css => String(css || '').split(',').map(s => s.trim().replace(/^["']|["']$/g, '').toLowerCase()).filter(Boolean);
  const collect = (v, out) => {
    if (Array.isArray(v)) v.forEach(x => collect(x, out));
    else if (v && typeof v === 'object') {
      if (typeof v.kind === 'string' && v.params && typeof v.params === 'object' && !('font' in v.params)) {
        const d = c2v.util.kindDefaults('layer', v.kind).font;
        if (typeof d === 'string') out.add(d);
      }
      if (v.markup === true && typeof v.text === 'string') for (const m of v.text.matchAll(/\sfont\s*=\s*(?:"([^"]*)"|'([^']*)')/g)) out.add(m[1] ?? m[2]);
      for (const k in v) {
        if (k === 'font' && typeof v[k] === 'string' && !v[k].includes('{{')) out.add(v[k]);
        else collect(v[k], out);
      }
    }
  };
  const fileFamily = (css, media) => {
    for (const raw of String(css || '').split(',')) {
      const n = raw.trim().replace(/^["']|["']$/g, '');
      if (typeof media[n] !== 'string' || byFamily.has(n.toLowerCase())) continue;
      const face = new FontFace(n, `url("${media[n]}")`);
      document.fonts.add(face);
      byFamily.set(n.toLowerCase(), { family: n, faces: [face] });
    }
  };
  const load = async list => {
    await ready;
    const faces = families(css(list)).flatMap(n => (byFamily.has(n) ? byFamily.get(n).faces : []));
    await Promise.all(faces.map(f => f.load()));
  };
  const preload = async (comp, media = {}) => {
    const used = new Set();
    collect(comp, used);
    await ready;
    used.forEach(css => fileFamily(css, media));
    await Promise.all([...used].map(load));
  };
  const forCode = async text => {
    await ready;
    const words = text.toLowerCase();
    const wanted = new Set(families(table.tail));
    for (const k in table.generic) if (new RegExp(`(^|[^\\w-])${k}([^\\w-]|$)`).test(words)) families(table.generic[k]).forEach(f => wanted.add(f));
    const files = [...byFamily.values()].filter(f => f.files && (wanted.has(f.family.toLowerCase()) || words.includes(f.family.toLowerCase())))
      .flatMap(f => f.files.map(x => ({ family: f.family, weight: f.weight, unicodeRange: x.unicode_range, file: x.file })));
    const faces = await Promise.all(files.map(async x => {
      if (!code.has(x.file)) code.set(x.file, fetch(BASE + x.file).then(r => r.arrayBuffer()));
      return { ...x, buffer: await code.get(x.file) };
    }));
    return { ...table, faces };
  };
  c2v.fonts = { ready, css, forCode, load, preload, list: () => [...byFamily.values()].map(f => f.family) };
})();
