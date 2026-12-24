const trim = (n, d) => n.toLocaleString('en-US', { maximumFractionDigits: d });

/** Short form for tiles and axes: $1.07M, 21.7%, 2,100 */
export function short(v, f = {}) {
  if (v === null || v === undefined) return '–';
  if (f.style === 'percent') return `${trim(v * 100, 1)}%`;
  const a = Math.abs(v);
  const [n, unit] = a >= 1e9 ? [a / 1e9, 'B'] : a >= 1e6 ? [a / 1e6, 'M'] : a >= 1e4 ? [a / 1e3, 'K'] : [a, ''];
  if (!unit && a < 0.005) return f.style === 'currency' ? `${f.symbol}0` : '0';
  return `${v < 0 ? '-' : ''}${f.style === 'currency' ? f.symbol : ''}${trim(n, unit === 'M' || unit === 'B' ? 2 : unit ? 1 : f.decimals || (a < 10 ? 2 : 0))}${unit}`;
}

/** Exact form for tooltips and tables. */
export function full(v, f = {}) {
  if (v === null || v === undefined) return '–';
  if (f.style === 'date') return period(v);
  if (f.style === 'percent') return `${trim(v * 100, 2)}%`;
  return `${v < 0 ? '-' : ''}${f.style === 'currency' ? f.symbol : ''}${trim(Math.abs(v), Math.max(2, f.decimals || 0))}`;
}

export function period(t) {
  if (typeof t !== 'string') return t;
  if (/^\d{4}-\d{2}$/.test(t)) return new Date(`${t}-15`).toLocaleDateString('en-US', { month: 'short', year: 'numeric' });
  if (/^\d{4}-\d{2}-\d{2}$/.test(t)) return new Date(`${t}T12:00`).toLocaleDateString('en-US', { day: 'numeric', month: 'short', year: 'numeric' });
  return t;
}

/** "18 row(s)" reads as "18 rows", "1 row(s)" as "1 row". */
export const plain = (text) => text.replace(/([\d,]+)((?: [\w-]+)+?)\(s\)/g, (_, n, words) => `${n}${words}${n === '1' ? '' : 's'}`).replaceAll('(s)', 's');
