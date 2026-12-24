// Fixed order, validated for colour-blind separation. "Other" is always grey.
export const COLORS = ['#00875a', '#e5a50a', '#3f6fe0', '#ff6a3d', '#a94bd0', '#12a5b5'];
const OTHER = '#94a39c';
export const GRID = '#e3ede8';
export const colorOf = (name, i) => (name === 'Other' ? OTHER : COLORS[i % COLORS.length]);
export const cut = (s, n) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);

export const Legend = ({ items, colors }) => (
  <ul className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-soft">{items.map((n, i) => <li key={n} className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: colors?.[i] || colorOf(n, i) }} />{n}</li>)}</ul>
);
