(G, chromeOnly, clock) => {
  'use strict';
  const NUMBER = new Set(['en', 'en-US', 'en-GB', 'en-CA', 'en-AU', 'en-NZ', 'zh', 'zh-CN', 'ja', 'ja-JP', 'ko', 'ko-KR']);
  const SIGN = { USD: '$', EUR: '€', GBP: '£', JPY: '¥', CNY: 'CN¥', KRW: '₩' };
  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  const state = { locale: 'en-US' };
  const hide = (o, name, value) => Object.defineProperty(o, name, { value, writable: true, configurable: true, enumerable: false });
  const own = o => Object.keys(o).filter(k => o[k] !== undefined);

  const localeOf = (l, what) => {
    if (l === undefined) l = state.locale;
    if (Array.isArray(l)) l = l.length ? l[0] : state.locale;
    if (!NUMBER.has(l)) chromeOnly(`${what} for the locale ${l}`);
    return l;
  };
  const digitsOf = (o, name) => {
    const v = o[name];
    if (v === undefined) return undefined;
    if (!(+v >= 0 && +v <= 100)) throw new RangeError(`${name} value is out of range.`);
    return Math.floor(+v);
  };

  const round = (x, places) => {
    let [m, e] = String(x).split('e');
    let [a, b = ''] = m.split('.');
    e = +(e || 0);
    if (e > 0) { b = b.padEnd(e, '0'); a += b.slice(0, e); b = b.slice(e); }
    if (e < 0) { a = a.padStart(1 - e, '0'); b = a.slice(e) + b; a = a.slice(0, e); }
    a = a.replace(/^0+(?=\d)/, '');
    if (b.length <= places) return [a, b];
    const n = BigInt(a + b.slice(0, places)) + (b[places] >= '5' ? 1n : 0n), s = String(n).padStart(places + 1, '0');
    return places ? [s.slice(0, -places), s.slice(-places)] : [s, ''];
  };

  const numberFormat = (locales, o = {}) => {
    const l = localeOf(locales, 'number formatting'), style = o.style || 'decimal';
    const known = ['style', 'currency', 'minimumFractionDigits', 'maximumFractionDigits', 'useGrouping'];
    const odd = own(o).find(k => !known.includes(k) && !(k === 'notation' && o[k] === 'standard') && !(k === 'currencyDisplay' && o[k] === 'symbol'));
    if (odd) chromeOnly(`the number format option ${odd}`);
    if (!['decimal', 'percent', 'currency'].includes(style)) chromeOnly(`the number style ${style}`);
    if (o.useGrouping !== undefined && typeof o.useGrouping !== 'boolean') chromeOnly(`the number format option useGrouping ${o.useGrouping}`);
    let sign = '', base = [0, style === 'percent' ? 0 : 3];
    if (style === 'currency') {
      sign = SIGN[String(o.currency).toUpperCase()];
      if (!sign || (l !== 'en-US' && l !== 'en')) chromeOnly(`the currency ${o.currency} for the locale ${l}`);
      base = /^(JPY|KRW)$/i.test(o.currency) ? [0, 0] : [2, 2];
    }
    let lo = digitsOf(o, 'minimumFractionDigits'), hi = digitsOf(o, 'maximumFractionDigits');
    if (lo !== undefined && hi !== undefined && lo > hi) throw new RangeError('maximumFractionDigits value is out of range.');
    if (lo === undefined) lo = hi === undefined ? base[0] : Math.min(base[0], hi);
    if (hi === undefined) hi = Math.max(base[1], lo);
    return v => {
      if (typeof v === 'string') chromeOnly('formatting a string as a number');
      const big = typeof v === 'bigint', minus = big ? v < 0n : v < 0 || Object.is(v, -0);
      if (!big) v = +v;
      if (v !== v) return sign ? sign + 'NaN' : style === 'percent' ? 'NaN%' : 'NaN';
      let text;
      if (v === Infinity || v === -Infinity) text = '∞';
      else {
        let x = String(big ? (minus ? -v : v) : Math.abs(v));
        if (style === 'percent') x = x.includes('e') ? `${x.split('e')[0]}e${+x.split('e')[1] + 2}` : x + 'e2';
        let [a, b] = round(x, hi);
        b = b.replace(/0+$/, '').padEnd(lo, '0');
        if (o.useGrouping !== false) a = a.replace(/\B(?=(\d{3})+$)/g, ',');
        text = b ? `${a}.${b}` : a;
      }
      return (minus ? '-' : '') + sign + text + (style === 'percent' ? '%' : '');
    };
  };

  const dateFormat = (locales, o = {}) => {
    const l = localeOf(locales, 'date formatting'), keys = own(o);
    if (l !== 'en-US' && l !== 'en') chromeOnly(`date formatting for the locale ${l}`);
    const odd = keys.find(k => !{ weekday: ['long', 'short'], month: ['long', 'short'], day: ['numeric'], year: ['numeric'] }[k]?.includes(o[k]));
    if (odd) chromeOnly(`the date format option ${odd}: ${o[odd]}`);
    const has = keys.sort().join(' ');
    if (!['', 'month', 'day month', 'month year', 'day month year', 'day month weekday', 'day month weekday year', 'weekday', 'year'].includes(has)) chromeOnly(`the date format ${has}`);
    return d => {
      const y = d.getFullYear(), cut = (s, how) => (how === 'short' ? s.slice(0, 3) : s);
      if (y !== y) return 'Invalid Date';
      if (y < 1) chromeOnly('dates before the year 1');
      if (!has) return `${d.getMonth() + 1}/${d.getDate()}/${y}`;
      const parts = [];
      if (o.weekday) parts.push(cut(DAYS[d.getDay()], o.weekday));
      if (o.month) parts.push(cut(MONTHS[d.getMonth()], o.month) + (o.day ? ` ${d.getDate()}` : ''));
      if (!o.year) return parts.join(', ');
      return has === 'month year' ? `${parts[0]} ${y}` : [...parts, y].join(', ');
    };
  };

  hide(Number.prototype, 'toLocaleString', function (l, o) { return numberFormat(l, o)(Number(this)); });
  hide(BigInt.prototype, 'toLocaleString', function (l, o) { return numberFormat(l, o)(BigInt(this)); });
  class NumberFormat { constructor(l, o) { this.format = numberFormat(l, o); } }
  class DateTimeFormat {
    constructor(l, o) {
      const f = dateFormat(l, o);
      this.format = d => { d = d === undefined ? clock.date() : typeof d === 'number' ? new Date(d) : d; if (d.getTime() !== d.getTime()) throw new RangeError('Invalid time value'); return f(d); };
    }
  }
  for (const c of [NumberFormat, DateTimeFormat]) for (const k of ['formatToParts', 'formatRange', 'formatRangeToParts', 'resolvedOptions']) hide(c.prototype, k, () => chromeOnly(`Intl.${c.name}.${k}`));
  const make = C => new Proxy(C, { apply: (_, self, a) => new C(...a) });
  const Intl = { NumberFormat: make(NumberFormat), DateTimeFormat: make(DateTimeFormat) };
  hide(G, 'Intl', new Proxy(Intl, { get: (o, k) => (k in o || typeof k === 'symbol' ? o[k] : chromeOnly(`Intl.${k}`)) }));

  const D = Date.prototype;
  hide(D, 'toLocaleDateString', function (l, o) { return dateFormat(l, o)(this); });
  for (const k of ['toLocaleString', 'toLocaleTimeString', 'toString', 'toTimeString']) hide(D, k, function () { return this.getTime() !== this.getTime() ? 'Invalid Date' : chromeOnly(`Date.${k}`); });
  const DATE = /^[+-]?\d{4}(-\d\d(-\d\d(T\d\d:\d\d(:\d\d(\.\d{1,3})?)?(Z|[+-]\d\d:\d\d)?)?)?)?$/;
  const parsed = s => { if (!DATE.test(s)) chromeOnly(`reading the date "${String(s).slice(0, 40)}"`); return s; };
  const Real = Date, parse = Real.parse;
  const FakeDate = function (...a) {
    if (!new.target) return new Real(clock.now()).toString();
    if (a.length === 1 && typeof a[0] === 'string') parsed(a[0]);
    return Reflect.construct(Real, a.length ? a : [clock.now()], new.target === FakeDate ? Real : new.target);
  };
  FakeDate.prototype = D; FakeDate.UTC = Real.UTC; FakeDate.parse = s => parse(parsed(String(s))); FakeDate.now = clock.now;
  hide(FakeDate, 'name', 'Date');
  hide(D, 'constructor', FakeDate);
  hide(G, 'Date', FakeDate);
  clock.date = () => new Real(clock.now());

  hide(String.prototype, 'localeCompare', function (that, l, o) {
    const a = String(this), b = String(that), plain = /^[A-Za-z0-9 ]*$/;
    if (l !== undefined || !/^(en|zh|ja|ko)/.test(state.locale)) localeOf(l, 'sorting text');
    if (o !== undefined || !plain.test(a) || !plain.test(b)) chromeOnly('localeCompare of anything but plain letters and digits');
    const x = a.toLowerCase(), y = b.toLowerCase();
    if (x !== y) return x < y ? -1 : 1;
    for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] === x[i] ? -1 : 1;
    return 0;
  });
  for (const [k, f] of [['toLocaleUpperCase', 'toUpperCase'], ['toLocaleLowerCase', 'toLowerCase']]) hide(String.prototype, k, function (l) {
    if (l !== undefined || /^(tr|az|lt|el|hy)/.test(state.locale)) localeOf(l, k);
    return String(this)[f]();
  });

  const fail = v => { throw new Error(`Failed to execute 'structuredClone': ${typeof v === 'function' ? 'a function' : 'an object'} could not be cloned.`); };
  const clone = (v, seen) => {
    if (typeof v === 'function' || typeof v === 'symbol') fail(v);
    if (v === null || typeof v !== 'object') return v;
    if (seen.has(v)) return seen.get(v);
    const kind = Object.prototype.toString.call(v).slice(8, -1);
    let c;
    if (v instanceof Real) c = new Real(v.getTime());
    else if (v instanceof ArrayBuffer) c = v.slice(0);
    else if (ArrayBuffer.isView(v)) { const b = clone(v.buffer, seen); c = new v.constructor(b, v.byteOffset, kind === 'DataView' ? v.byteLength : v.length); }
    else if (v instanceof RegExp) c = new RegExp(v.source, v.flags);
    else if (v instanceof Boolean || v instanceof Number || v instanceof String) c = Object(v.valueOf());
    if (c) { seen.set(v, c); return c; }
    if (v instanceof Map) { c = new Map(); seen.set(v, c); for (const [a, b] of [...v]) c.set(clone(a, seen), clone(b, seen)); return c; }
    if (v instanceof Set) { c = new Set(); seen.set(v, c); for (const a of [...v]) c.add(clone(a, seen)); return c; }
    if (v instanceof Error || !['Object', 'Array'].includes(kind)) chromeOnly(`structuredClone of ${kind}`);
    c = Array.isArray(v) ? new Array(v.length) : {};
    seen.set(v, c);
    for (const k of Object.keys(v)) c[k] = clone(v[k], seen);
    return c;
  };
  hide(G, 'structuredClone', (v, o) => { if (o && o.transfer) chromeOnly('structuredClone with transfer'); return clone(v, new Map()); });
  return state;
}
