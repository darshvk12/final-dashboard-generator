/** A small drawing of each chart type, 48 by 30, for the picker. */
const G = 'var(--color-brand)'; const P = '#a8dfc6'; const Y = '#e5a50a'; const B = '#3f6fe0'; const K = '#0d201a';
const cols = (hs, c = G, w = 6, gap = 3, x = 3) => hs.map((h, i) => <rect key={`${x}${i}`} x={x + i * (w + gap)} y={28 - h} width={w} height={h} rx="1" fill={typeof c === 'function' ? c(i) : c} />);
const rows = (ws, c = G, h = 4, y = 3, gap = 3) => ws.map((w, i) => <rect key={`${y}${i}`} x="3" y={y + i * (h + gap)} width={w} height={h} rx="1" fill={c} />);
const ln = (d, c = G, w = 2, more) => <path key={d + c} d={d} fill="none" stroke={c} strokeWidth={w} strokeLinecap="round" strokeLinejoin="round" {...more} />;
const fill = (d, c = P, o = 1) => <path key={d} d={d} fill={c} opacity={o} />;
const dots = (list, c = G, r = 2) => list.map(([x, y, s]) => <circle key={`${x},${y}`} cx={x} cy={y} r={s || r} fill={c} opacity=".85" />);
const arc = (from, to, r, inner, c, cx = 24, cy = 15) => { const p = (a, q) => `${cx + q * Math.sin(a * 6.2832)} ${cy - q * Math.cos(a * 6.2832)}`; const big = to - from > 0.5 ? 1 : 0; return <path key={`${from}${r}${c}`} d={`M${p(from, r)}A${r} ${r} 0 ${big} 1 ${p(to, r)}L${p(to, inner)}A${inner} ${inner} 0 ${big} 0 ${p(from, inner)}Z`} fill={c} stroke="#fff" strokeWidth=".8" />; };
const cells = (n, m, c, s = 7, gap = 1) => Array.from({ length: n * m }, (_, i) => <rect key={i} x={3 + (i % n) * (s + gap)} y={2 + Math.floor(i / n) * (s + gap)} width={s} height={s} rx="1" fill={c(i)} />);
const heat = [P, G, '#d6f3e4', '#58b48d', '#003b2a'];

const DRAW = {
  kpi: <><text x="24" y="20" textAnchor="middle" fontSize="15" fontWeight="800" fill={G}>1.2M</text>{ln('M10 26h28', P)}</>,
  gauge: <>{arc(-0.3, 0.3, 14, 9, '#d6e5dd', 24, 19)}{arc(-0.3, 0.12, 14, 9, G, 24, 19)}</>,
  table: <>{ln('M3 5h42', K, 2)}{ln('M3 12h42M3 18h42M3 24h42', P, 2)}{ln('M18 3v24M32 3v24', '#fff', 2)}</>,
  matrix: <>{cells(5, 3, (i) => (i < 5 || i % 5 === 0 ? P : '#e3ede8'), 7.6, 1.2)}</>,
  bar: rows([42, 32, 24, 14]), column: cols([25, 18, 13, 9, 6]),
  grouped: <>{cols([22, 12, 17], G, 5, 10, 4)}{cols([14, 20, 9], Y, 5, 10, 10)}</>,
  stacked: <>{cols([12, 9, 14, 8], G, 8)}{[12, 9, 14, 8].map((h, i) => <rect key={i} x={3 + i * 11} y={28 - h - 9} width="8" height="8" fill={Y} />)}</>,
  stacked_bar: <>{rows([42, 34, 26, 18], Y)}{rows([24, 15, 17, 8])}</>,
  lollipop: <>{ln('M3 5h34M3 12h26M3 19h18M3 26h10', P)}{dots([[38, 5], [30, 12], [22, 19], [14, 26]], G, 3)}</>,
  bullet: <>{rows([42, 34, 38], P, 7, 3, 2)}{rows([32, 36, 22], G, 3, 5, 6)}</>,
  dumbbell: <>{ln('M10 6h24M16 15h22M8 24h16', '#b9cdc3', 3)}{dots([[10, 6], [16, 15], [8, 24]], G, 3)}{dots([[34, 6], [38, 15], [24, 24]], Y, 3)}</>,
  butterfly: <>{[16, 12, 8].map((w, i) => <g key={i}><rect x={23 - w} y={3 + i * 9} width={w} height="6" fill={G} rx="1" /><rect x="25" y={3 + i * 9} width={w + 4 - i * 3} height="6" fill={B} rx="1" /></g>)}</>,
  pareto: <>{cols([20, 11, 6, 4, 2])}{ln('M6 12L15 7L24 4.500L33 3L42 2.500', K)}</>,
  radar: <>{ln('M24 2L38 12L33 27H15L10 12Z', '#c5d8ce', 1)}{fill('M24 6L33 13L29 23L17 25L14 13Z', P)}{ln('M24 6L33 13L29 23L17 25L14 13Z')}</>,
  rose: <>{arc(0, 0.2, 14, 3, G)}{arc(0.2, 0.4, 11, 3, G)}{arc(0.4, 0.6, 9, 3, G)}{arc(0.6, 0.8, 7, 3, G)}{arc(0.8, 1, 5.5, 3, G)}</>,
  radial: <>{arc(0, 0.75, 14, 11, G)}{arc(0, 0.55, 10, 7, G)}{arc(0, 0.35, 6, 3, G)}</>,
  combo: <>{cols([14, 18, 11, 20, 16], P)}{ln('M6 15L15 9L24 13L33 5L42 8', B)}</>,
  line: ln('M3 23L13 15L22 19L33 8L45 5'), area: <>{fill('M3 23L13 15L22 19L33 8L45 5V28H3Z')}{ln('M3 23L13 15L22 19L33 8L45 5')}</>,
  step: ln('M3 24H12V17H22V20H32V9H45'), multiline: <>{ln('M3 22L15 14L30 17L45 6')}{ln('M3 14L15 20L30 10L45 14', Y)}{ln('M3 26L15 25L30 23L45 24', B)}</>,
  multiples: <>{[[2, 2], [26, 2], [2, 17], [26, 17]].map(([x, y], i) => ln(`M${x} ${y + 9}l6 -${3 + i}l6 3l7 -${5 - i}`, G, 1.6))}{ln('M2 13h20M26 13h20M2 28h20M26 28h20', '#c5d8ce', 1)}</>,
  stacked_area: <>{fill('M3 12L18 7L32 10L45 3V28H3Z', Y)}{fill('M3 20L18 16L32 19L45 13V28H3Z', G)}</>,
  area100: <>{fill('M3 2H45V28H3Z', Y)}{fill('M3 15L18 11L32 17L45 9V28H3Z', G)}</>,
  stream: <>{fill('M3 12C12 4 20 8 28 5S40 8 45 4V15C36 18 30 12 22 15S10 14 3 16Z', G)}{fill('M3 16C10 14 14 18 22 15S36 18 45 15V24C36 26 28 20 20 25S8 21 3 20Z', Y)}</>,
  bump: <>{ln('M3 5C14 5 14 15 24 15S34 5 45 5', G, 3)}{ln('M3 15C14 15 14 5 24 5S34 25 45 25', Y, 3)}{ln('M3 25C14 25 14 25 24 25S34 15 45 15', B, 3)}</>,
  slope: <>{ln('M9 22L39 6')}{ln('M9 10L39 19', '#ff6a3d')}{dots([[9, 22], [39, 6]])}{dots([[9, 10], [39, 19]], '#ff6a3d')}</>,
  cumulative: <>{fill('M3 27C18 25 28 16 45 3V28H3Z')}{ln('M3 27C18 25 28 16 45 3')}</>,
  yoy: <>{ln('M3 24L15 20L30 21L45 14', '#c3d2ca')}{ln('M3 18L15 15L30 17L45 9', '#8aa196')}{ln('M3 12L15 9L30 11L45 4', G, 2.6)}</>,
  forecast: <>{fill('M27 14L45 2V20Z', '#cfdaf8')}{ln('M3 23L12 17L19 19L27 14')}{ln('M27 14L45 10', B, 2, { strokeDasharray: '3 3' })}</>,
  waterfall: <>{[[3, 10, 18, K], [12, 5, 5, G], [21, 5, 9, '#ff6a3d'], [30, 8, 6, G], [39, 8, 20, K]].map(([x, y, h, c]) => <rect key={x} x={x} y={y} width="7" height={h} fill={c} rx="1" />)}</>,
  calendar: cells(10, 6, (i) => heat[(i * 7 + (i % 4)) % 5], 3.4, 0.9), candlestick: <>{ln('M8 6v18M18 3v17M28 8v18M38 3v15', K, 1)}{[[5, 10, 9, G], [15, 6, 9, '#ff6a3d'], [25, 12, 9, '#ff6a3d'], [35, 6, 8, G]].map(([x, y, h, c]) => <rect key={x} x={x} y={y} width="6" height={h} fill={c} />)}</>,
  gantt: <>{[[3, 18], [12, 20], [22, 14], [30, 15]].map(([x, w], i) => <rect key={x} x={x} y={2 + i * 7} width={w} height="5" rx="1.500" fill={i % 2 ? P : G} />)}</>,
  donut: <>{arc(0, 0.5, 14, 8, G)}{arc(0.5, 0.8, 14, 8, Y)}{arc(0.8, 1, 14, 8, B)}</>, pie: <>{arc(0, 0.5, 14, 0, G)}{arc(0.5, 0.8, 14, 0, Y)}{arc(0.8, 1, 14, 0, B)}</>,
  waffle: <g transform="translate(8 0)">{cells(6, 5, (i) => (i < 16 ? G : i < 25 ? Y : B), 4.4, 1)}</g>,
  treemap: <><rect x="3" y="2" width="22" height="26" fill="#003b2a" rx="1" /><rect x="26" y="2" width="19" height="14" fill={G} rx="1" /><rect x="26" y="17" width="10" height="11" fill="#58b48d" rx="1" /><rect x="37" y="17" width="8" height="11" fill={P} rx="1" /></>,
  sunburst: <>{arc(0, 0.5, 9, 3, G)}{arc(0.5, 1, 9, 3, Y)}{arc(0, 0.3, 14, 9.5, P)}{arc(0.3, 0.5, 14, 9.5, P)}{arc(0.5, 0.8, 14, 9.5, '#f3d78e')}{arc(0.8, 1, 14, 9.5, '#f3d78e')}</>,
  stacked100: [0, 1, 2, 3].map((i) => <g key={i}><rect x={3 + i * 11} y="2" width="8" height="26" fill={Y} /><rect x={3 + i * 11} y={[10, 15, 8, 18][i]} width="8" height={28 - [10, 15, 8, 18][i]} fill={G} /></g>),
  marimekko: <>{[[3, 18, 12], [22, 13, 8], [36, 9, 18]].map(([x, w, y]) => <g key={x}><rect x={x} y="2" width={w} height="26" fill={Y} /><rect x={x} y={y} width={w} height={28 - y} fill={G} /></g>)}</>,
  funnel: <>{fill('M4 2H44L38 9H10Z', G)}{fill('M11 10.500H37L32 17.500H16Z', '#58b48d')}{fill('M17 19H31L27 27H21Z', P)}</>,
  histogram: cols([4, 11, 22, 25, 15, 8, 3], G, 5.4, 0.6), density: <>{fill('M3 28C14 28 15 4 23 4S32 28 45 28Z')}{ln('M3 28C14 28 15 4 23 4S32 28 45 28')}</>,
  boxplot: <>{ln('M11 3v24M25 6v20M39 2v18', G, 1.500)}{[[6, 9, 10], [20, 12, 9], [34, 6, 8]].map(([x, y, h]) => <g key={x}><rect x={x} y={y} width="10" height={h} fill={P} stroke={G} strokeWidth="1.500" /><path d={`M${x} ${y + h / 2}h10`} stroke={G} strokeWidth="1.500" /></g>)}</>,
  violin: <>{fill('M13 2C13 9 5 12 5 17S13 23 13 28C13 23 21 22 21 17S13 9 13 2Z', G)}{fill('M34 2C34 7 28 8 28 12S34 22 34 28C34 22 40 16 40 12S34 7 34 2Z', '#58b48d')}</>,
  strip: <>{[10, 24, 38].map((x, k) => dots([[x - 3, 6 + k * 3], [x + 2, 10], [x - 1, 14 + k], [x + 3, 17], [x - 2, 20], [x + 1, 24 - k * 2]], G, 1.700))}</>,
  scatter: dots([[7, 23], [12, 18], [17, 21], [21, 13], [26, 16], [30, 9], [36, 11], [41, 5], [15, 25]]),
  hexbin: cells(6, 4, (i) => ['#e6f5ed', '#e6f5ed', '#e6f5ed', P, G, P, '#e6f5ed', P, G, '#003b2a', G, P, P, G, '#003b2a', G, P, '#e6f5ed', G, P, P, '#e6f5ed', '#e6f5ed', '#e6f5ed'][i], 6.4, 0.6),
  bubble: dots([[10, 20, 4], [21, 12, 7], [35, 18, 5], [39, 6, 3]]), correlation: cells(5, 4, (i) => [G, '#eceeed', '#f6a98f', P, '#eceeed'][(i * 3) % 5], 6.4, 0.8),
  parallel: <>{ln('M6 2v26M18 2v26M30 2v26M42 2v26', '#c5d8ce', 1)}{ln('M6 8L18 20L30 6L42 12')}{ln('M6 22L18 9L30 18L42 24', Y)}</>, heatmap: cells(5, 3, (i) => heat[(i * 4 + 1) % 5], 7.6, 1.2),
  sankey: <>{fill('M6 2C24 2 24 4 42 4V15C24 15 24 13 6 13Z', P)}{fill('M6 15C24 15 24 19 42 19V27C24 27 24 28 6 28Z', '#f3d78e')}{fill('M3 2h3v11h-3zM42 4h3v11h-3z', G)}{fill('M3 15h3v13h-3zM42 19h3v8h-3z', Y)}</>,
  chord: <>{arc(0, 0.3, 14, 11, G)}{arc(0.33, 0.62, 14, 11, Y)}{arc(0.65, 0.97, 14, 11, B)}{ln('M29 6Q24 15 32 21M16 8Q24 15 19 24', P, 3)}</>,
  network: <>{ln('M10 8L25 15L40 6M25 15L14 25M25 15L38 24', '#b9cdc3', 1.500)}{dots([[25, 15, 5], [10, 8, 3], [40, 6, 3], [14, 25, 3], [38, 24, 3]])}</>,
  tree: <>{ln('M6 15C16 15 14 6 24 6M6 15C16 15 14 24 24 24M24 6C34 6 32 3 42 3M24 6C34 6 32 11 42 11M24 24C34 24 32 19 42 19M24 24C34 24 32 27 42 27', '#b9cdc3', 1.500)}{dots([[6, 15], [24, 6], [24, 24], [42, 3], [42, 11], [42, 19], [42, 27]], G, 2.200)}</>,
  wordcloud: <><text x="24" y="17" textAnchor="middle" fontSize="13" fontWeight="800" fill={G}>word</text><text x="12" y="27" textAnchor="middle" fontSize="7" fontWeight="700" fill="#58b48d">cloud</text><text x="36" y="7" textAnchor="middle" fontSize="6" fill={K}>big</text><text x="34" y="27" fontSize="6" textAnchor="middle" fill={K}>small</text></>,
  map: <>{fill('M4 7L14 4L19 9L13 14L15 20L11 26L8 16Z', G)}{fill('M22 6L42 4L45 12L37 18L33 14L30 24L26 24L23 13Z', P)}</>,
  points: <>{fill('M4 7L14 4L19 9L13 14L15 20L11 26L8 16Z', '#d3e3db')}{fill('M22 6L42 4L45 12L37 18L33 14L30 24L26 24L23 13Z', '#d3e3db')}{dots([[11, 9], [26, 10], [37, 10], [28, 18], [11, 18]], G, 2.200)}</>,
};
export const Glyph = ({ kind, className = '' }) => <svg viewBox="0 0 48 30" className={className} aria-hidden="true">{DRAW[kind] || DRAW.bar}</svg>;
