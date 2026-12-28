(() => {
  'use strict';
  const { fillCss, clamp01, easingFn } = c2v.util;
  const CJK = /[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7af\uff00-\uffef\u3000-\u303f]/;
  const LONE = /^[\u3400-\u9fff]?[^\p{L}\p{N}]*$/u;
  const NOT_WORD = /[^\p{L}\p{N}]+/gu;
  const plainText = s => s.replace(NOT_WORD, '').toLowerCase();
  const measureCtx = document.createElement('canvas').getContext('2d');
  const popEase = easingFn('easeOutBack');
  const markEase = easingFn('easeOutCubic');
  const LEAVE = 0.3, LEAVE_STEP = 0.12;
  const fade = (c, a) => (a >= 1 ? c : `color-mix(in srgb, ${c} ${a * 100}%, transparent)`);

  const keyWords = (texts, keys) => {
    const plain = texts.map(plainText), ends = [];
    let n = 0;
    for (const x of plain) ends.push(n += x.length);
    const starts = plain.map((x, i) => ends[i] - x.length), joined = plain.join(''), out = texts.map(() => false);
    for (const key of String(keys || '').split(/[,，、;；\n]/).map(plainText)) {
      for (let at = key ? joined.indexOf(key) : -1; at >= 0; at = joined.indexOf(key, at + 1)) {
        const end = at + key.length;
        if (CJK.test(key) || starts.includes(at) && ends.includes(end)) plain.forEach((x, i) => { if (x && starts[i] < end && ends[i] > at) out[i] = true; });
      }
    }
    return out;
  };

  const paginate = (words, p, H, W) => {
    const fs = p.size * H;
    const measure = (text, k) => {
      measureCtx.font = `${p.weight} ${fs * k}px ${p.font}`;
      measureCtx.letterSpacing = `${p.letter_spacing * fs * k}px`;
      return measureCtx.measureText(text).width;
    };
    const maxW = p.max_width > 0 ? p.max_width * W : Infinity;
    const space = measure(' ', 1);
    const pages = [];
    let page = null, line = null;
    const glue = (a, b) => !(CJK.test(a.slice(-1)) && CJK.test(b[0]));
    const texts = words.map(w => (p.uppercase ? w.text.toUpperCase() : w.text));
    const keys = keyWords(texts, p.key_words);
    const widths = texts.map((text, i) => measure(text, keys[i] ? p.key_scale : 1));
    const together = i => {
      let chars = texts[i].length, wide = widths[i];
      for (let j = i + 1; j < words.length; j++) {
        const w = words[j];
        if (!w.keep || w.new_page || w.start - words[j - 1].end > p.page_gap) break;
        const sep = glue(texts[j - 1], texts[j]);
        chars += (sep ? 1 : 0) + texts[j].length;
        wide += (sep ? space : 0) + widths[j];
      }
      return (p.max_chars <= 0 || chars <= p.max_chars) && wide <= maxW ? [chars, wide] : [texts[i].length, widths[i]];
    };
    words.forEach((w, i) => {
      const text = texts[i], width = widths[i];
      const [chars, wide] = together(i);
      const prev = i ? words[i - 1] : null;
      const breakPage = !page || w.new_page || (prev && w.start - prev.end > p.page_gap);
      const sep = line && line.words.length ? glue(line.words[line.words.length - 1].text, text) : false;
      const fits = line && line.words.length &&
        (p.max_chars <= 0 || line.chars + (sep ? 1 : 0) + chars <= p.max_chars) &&
        line.width + (sep ? space : 0) + wide <= maxW;
      if (breakPage || !fits) {
        if (breakPage || page.lines.length >= p.max_lines) { page = { lines: [], words: [] }; pages.push(page); }
        line = { words: [], chars: 0, width: 0 };
        page.lines.push(line);
      }
      const item = { text, width, keep: !!w.keep, key: keys[i], start: w.start, end: w.end, sep: line.words.length ? glue(line.words[line.words.length - 1].text, text) : false };
      line.chars += (item.sep ? 1 : 0) + text.length;
      line.width += (item.sep ? space : 0) + width;
      line.words.push(item);
      page.words.push(item);
    });
    pages.forEach(pg => {
      const [a, b] = pg.lines.slice(-2);
      if (!b || b.words.length > 1 || !LONE.test(b.words[0].text)) return;
      const k = a.words.findLastIndex(w => !w.keep);
      if (k < 1) return;
      b.words[0].sep = glue(a.words.at(-1).text, b.words[0].text);
      a.words[k].sep = false;
      b.words.unshift(...a.words.splice(k));
    });
    pages.forEach(pg => { pg.start = pg.words[0].start; });
    pages.forEach((pg, k) => {
      const last = Math.max(...pg.words.map(x => x.end));
      pg.end = k + 1 < pages.length ? Math.min(last + p.linger, pages[k + 1].start) : last + p.linger;
      if (pg.end <= pg.start) pg.end = pg.start + 1e-3;
    });
    return pages;
  };

  const build = (el, page, p, H) => {
    const box = document.createElement('div');
    box.className = 'c2v-caption-page';
    page.spans = [];
    page.lines.forEach(line => {
      const ld = document.createElement('div');
      ld.style.whiteSpace = 'pre';
      line.words.forEach(w => {
        if (w.sep) ld.appendChild(document.createTextNode(' '));
        const s = document.createElement('span');
        s.style.display = 'inline-block';
        s.style.position = 'relative';
        if (w.key) s.style.fontSize = p.key_scale + 'em';
        s.textContent = w.text;
        const hl = document.createElement('span');
        hl.textContent = w.text;
        hl.style.cssText = 'position:absolute;left:0;top:0;text-shadow:none;pointer-events:none';
        hl.style.display = 'none';
        s.appendChild(hl);
        ld.appendChild(s);
        page.spans.push([s, hl, w]);
      });
      box.appendChild(ld);
    });
    el.replaceChildren(box);
    return box;
  };

  c2v.registerLayer('captions', {
    update(el, p, ctx) {
      const { W, H } = ctx;
      const key = JSON.stringify([p.words, p.font, p.size, p.weight, p.letter_spacing, p.uppercase, p.max_chars, p.max_width, p.max_lines, p.page_gap, p.linger, p.key_words, p.key_scale, W, H]);
      if (el._key !== key) { el._key = key; el._pages = paginate(Array.isArray(p.words) ? p.words : [], p, H, W); el._page = null; }
      const s = el.style;
      s.width = W + 'px';
      s.height = H + 'px';
      s.display = 'flex';
      s.flexDirection = 'column';
      s.alignItems = 'center';
      s.boxSizing = 'border-box';
      s.justifyContent = { top: 'flex-start', center: 'center', bottom: 'flex-end' }[p.position];
      s.paddingTop = p.position === 'top' ? p.margin * H + 'px' : '0';
      s.paddingBottom = p.position === 'bottom' ? p.margin * H + 'px' : '0';
      const t = ctx.t;
      const page = el._pages.find(pg => t >= pg.start && t < pg.end) || null;
      if (el._page !== page) { el._page = page; if (page) el._box = build(el, page, p, H); else { el.replaceChildren(); el._box = null; } }
      if (!page) return;
      const fs = p.size * H;
      const b = el._box.style;
      b.fontFamily = p.font;
      b.fontSize = fs + 'px';
      b.fontWeight = p.weight;
      b.lineHeight = p.line_height;
      b.letterSpacing = p.letter_spacing + 'em';
      b.textAlign = p.align;
      b.color = p.color;
      b.background = p.background ? fillCss(p.background) : '';
      b.padding = p.background ? `${p.padding * H}px ${p.padding * H * 1.6}px` : '0';
      b.borderRadius = p.radius * H + 'px';
      let current = -1;
      page.spans.forEach(([, , w], i) => { if (t >= w.start) current = i; });
      const n = page.spans.length;
      page.spans.forEach(([sp, hl, w], i) => {
        const st = sp.style;
        let ta = 1, ba = 1;
        if (p.leave === 'words') {
          const e = page.end - (n - 1 - i) * LEAVE_STEP, s0 = Math.min(Math.max(e - LEAVE, w.end), e);
          const f = t >= e ? 1 : clamp01((t - s0) / (e - s0));
          if (p.highlight === 'marker') { ta = 1 - clamp01(2 * f); ba = 1 - clamp01(2 * f - 1); } else ta = ba = 1 - f;
        }
        const strokeA = p.stroke_width > 0 ? `${p.stroke_width * H}px ${fade(p.stroke_color, ta)}` : '';
        st.webkitTextStroke = strokeA;
        st.paintOrder = strokeA ? 'stroke fill' : '';
        st.textShadow = p.shadow_color ? `0 ${p.shadow_blur * H * 0.3}px ${p.shadow_blur * H}px ${fade(p.shadow_color, ta)}` : '';
        const accent = w.key ? p.key_color : p.highlight_color;
        st.color = fade(w.key && p.highlight !== 'karaoke' ? p.key_color : p.color, ta);
        st.transform = '';
        st.margin = '';
        st.visibility = '';
        st.background = '';
        st.clipPath = '';
        hl.style.display = 'none';
        if (p.highlight === 'marker') {
          if (t < w.start) { st.visibility = 'hidden'; return; }
          const f = markEase(clamp01((t - w.start) / 0.2));
          const cols = Array.isArray(p.marker_colors) && p.marker_colors.length ? p.marker_colors : [p.highlight_color];
          const c = fade(cols[i % cols.length], ba);
          st.background = `linear-gradient(${c}, ${c}) 0 80% / ${f * 100}% 62% no-repeat`;
          st.clipPath = f >= 1 ? '' : `inset(-20% ${(1 - f) * 100}% -20% -5%)`;
        } else if (p.highlight === 'color' && i === current) st.color = fade(accent, ta);
        else if (p.highlight === 'pop' && i === current) {
          st.color = fade(accent, ta);
          const k = popEase(clamp01((t - w.start) / 0.12)), grow = p.pop_from + (p.pop_scale - p.pop_from) * k - 1;
          st.transform = `scale(${1 + grow})`;
          st.margin = `0 ${Math.max(0, grow * w.width / 2)}px`;
          st.transformOrigin = '50% 70%';
        } else if (p.highlight === 'karaoke' && t >= w.start) {
          const f = w.end > w.start ? clamp01((t - w.start) / (w.end - w.start)) : 1;
          const h = hl.style;
          h.display = '';
          h.color = fade(accent, ta);
          h.webkitTextStroke = strokeA;
          h.paintOrder = strokeA ? 'stroke fill' : '';
          h.clipPath = f >= 1 ? '' : `inset(-20% ${(1 - f) * 100}% -20% -5%)`;
        }
      });
    },
  });
})();
