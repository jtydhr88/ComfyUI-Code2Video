(() => {
  'use strict';
  const formatNumber = (v, p) => {
    if (typeof v !== 'number' || !isFinite(v)) return '';
    const d = Math.max(0, Math.min(10, p.decimals | 0));
    let s;
    if (p.locale) {
      s = new Intl.NumberFormat(p.locale, { minimumFractionDigits: d, maximumFractionDigits: d }).format(v);
    } else {
      const fixed = Math.abs(v).toFixed(d);
      let [i, f] = fixed.split('.');
      if (p.separator) i = i.replace(/\B(?=(\d{3})+(?!\d))/g, p.separator);
      s = (v < 0 && Number(fixed) !== 0 ? '-' : '') + i + (f ? (p.decimal_mark ?? '.') + f : '');
    }
    return (p.prefix || '') + s + (p.suffix || '');
  };

  const measureCtx = document.createElement('canvas').getContext('2d');
  const measure = (text, font) => { measureCtx.font = font; return measureCtx.measureText(text).width; };

  c2v.numbers = { formatNumber, measureCtx, measure };
})();
