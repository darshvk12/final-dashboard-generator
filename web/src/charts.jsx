import { lazy, Suspense, useId } from 'react';
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, LabelList, Pie, PieChart, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts';
import { colorOf, COLORS, cut, GRID, Legend } from './colors';
import { full, period, short } from './format';
import { CountUp, quiet, usePrinting } from './motion';

const More = lazy(() => import('./more'));
const tick = { fill: '#4c6259', fontSize: 12 };

const Box = ({ title, lines }) => (
  <div className="rounded-lg bg-night px-3 py-2 text-[13px] text-white shadow-sheet">
    {title && <p className="mb-1 font-semibold">{title}</p>}
    {lines.map((l) => <p key={l.name} className="flex items-center gap-2 text-lilac">{l.color && <span className="size-2.5 rounded-sm" style={{ background: l.color }} />}{l.name}<span className="ml-auto pl-4 font-semibold text-white tabular-nums">{l.value}</span></p>)}
  </div>
);
const tip = (render) => ({ active, payload, label }) => (active && payload?.length ? render(payload, label) : null);

const BASIC = ['line', 'stacked', 'donut', 'scatter', 'bar', 'histogram'];
export function Chart({ tile }) {
  usePrinting();
  const gid = useId();
  const { query: q, data } = tile;
  const rows = data?.rows || [];
  const m = data?.measures[0];
  if (q.chart === 'gauge' ? !data : !rows.length) return <p className="flex h-40 items-center justify-center text-sm text-soft">No data matches these filters.</p>;
  if (q.chart === 'table' || q.chart === 'matrix') return <DataTable tile={tile} />;
  if (!BASIC.includes(q.chart)) return <Suspense fallback={<div className="h-64" />}><More key={q.chart} tile={tile} /></Suspense>;
  const axis = (v) => short(v, m.format);

  if (q.chart === 'line') {
    return (
      <ResponsiveContainer width="100%" height={260}>
        <AreaChart data={rows} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
          <defs>{data.measures.map((x, i) => <linearGradient key={x.key} id={`${gid}${i}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={colorOf('', i)} stopOpacity={0.28} /><stop offset="1" stopColor={colorOf('', i)} stopOpacity={0.02} /></linearGradient>)}</defs>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis dataKey="label" tickFormatter={period} tick={tick} tickLine={false} axisLine={{ stroke: GRID }} minTickGap={40} />
          <YAxis tickFormatter={axis} tick={tick} tickLine={false} axisLine={false} width={62} />
          <Tooltip cursor={{ stroke: '#4c6259', strokeWidth: 1 }} content={tip((p, l) => <Box title={period(l)} lines={data.measures.map((x, i) => ({ name: x.name, color: colorOf('', i), value: full(p[i]?.value, x.format) }))} />)} />
          {data.target && <ReferenceLine y={data.target.value} ifOverflow="extendDomain" stroke="#0d201a" strokeDasharray="5 5" label={{ value: `Target ${axis(data.target.value)}`, position: 'insideTopRight', fill: '#0d201a', fontSize: 12, fontWeight: 600 }} />}
          {data.measures.map((x, i) => <Area key={x.key} dataKey={x.key} fill={`url(#${gid}${i})`} baseValue={0} stroke={colorOf('', i)} strokeWidth={2.5} strokeLinecap="round" strokeLinejoin="round" connectNulls dot={rows.length < 3 || rows.some((r) => r[x.key] === null) ? { r: 3, fill: colorOf('', i), fillOpacity: 1 } : false} activeDot={{ r: 5, stroke: '#fff', strokeWidth: 2 }} isAnimationActive={!quiet()} animationDuration={900} animationEasing="ease-out" />)}
        </AreaChart>
      </ResponsiveContainer>
    );
  }
  if (q.chart === 'stacked') {
    return (
      <>
        <Legend items={data.series.map((s) => s.name)} />
        <ResponsiveContainer width="100%" height={260}>
          <BarChart data={rows} margin={{ top: 6, right: 8, left: 0, bottom: 0 }} maxBarSize={24} stackOffset="sign">
            <CartesianGrid vertical={false} stroke={GRID} />
            <XAxis dataKey="label" tickFormatter={(v) => cut(period(v), 14)} tick={tick} tickLine={false} axisLine={{ stroke: GRID }} minTickGap={20} />
            <YAxis tickFormatter={axis} tick={tick} tickLine={false} axisLine={false} width={62} />
            <Tooltip cursor={{ fill: '#eef6f1' }} content={tip((p, l) => <Box title={period(l)} lines={[...p].reverse().map((x) => ({ name: x.name, color: x.color, value: full(x.value, m.format) }))} />)} />
            {data.series.map((s, i) => <Bar key={s.key} dataKey={s.key} name={s.name} stackId="a" fill={colorOf(s.name, i)} stroke="#fff" strokeWidth={1} isAnimationActive={!quiet()} animationDuration={900} animationEasing="ease-out" />)}
          </BarChart>
        </ResponsiveContainer>
      </>
    );
  }
  if (q.chart === 'donut') {
    const total = rows.reduce((s, r) => s + (r.m0 || 0), 0);
    return (
      <>
        <Legend items={rows.map((r) => r.label)} />
        <ResponsiveContainer width="100%" height={230}>
          <PieChart>
            <Pie data={rows} dataKey="m0" nameKey="label" innerRadius="58%" outerRadius="92%" stroke="#fff" strokeWidth={2} isAnimationActive={!quiet()} animationDuration={900} animationEasing="ease-out" startAngle={90} endAngle={-270}>{rows.map((r, i) => <Cell key={r.label} fill={colorOf(r.label, i)} />)}</Pie>
            <Tooltip content={tip((p) => <Box title={p[0].name} lines={[{ name: m.name, value: full(p[0].value, m.format) }, { name: 'Share', value: full(p[0].value / total, { style: 'percent' }) }]} />)} />
          </PieChart>
        </ResponsiveContainer>
      </>
    );
  }
  if (q.chart === 'scatter') {
    const y = data.measures[1];
    const names = data.measures.map((x) => x.name.replace(/^(Total|Average|Sum of|Mean) /, ''));
    return (
      <ResponsiveContainer width="100%" height={280}>
        <ScatterChart margin={{ top: 10, right: 16, left: 0, bottom: 18 }}>
          <CartesianGrid stroke={GRID} />
          <XAxis type="number" dataKey="m0" tickFormatter={axis} tick={tick} tickLine={false} axisLine={{ stroke: GRID }} label={{ value: names[0], position: 'insideBottom', offset: -10, ...tick }} />
          <YAxis type="number" dataKey="m1" tickFormatter={(v) => short(v, y.format)} tick={tick} tickLine={false} axisLine={false} width={62} />
          <Tooltip cursor={false} content={tip((p) => <Box lines={[{ name: names[0], value: full(p[0].payload.m0, m.format) }, { name: names[1], value: full(p[0].payload.m1, y.format) }]} />)} />
          <Scatter data={rows} fill={COLORS[0]} fillOpacity={0.55} isAnimationActive={!quiet()} animationDuration={900} animationEasing="ease-out" />
        </ScatterChart>
      </ResponsiveContainer>
    );
  }
  const upright = q.chart === 'histogram' || q.grain;
  if (upright) {
    return (
      <ResponsiveContainer width="100%" height={260}>
        <BarChart data={rows} margin={{ top: 10, right: 8, left: 0, bottom: 0 }} maxBarSize={24}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis dataKey="label" tickFormatter={(v) => (q.grain ? period(v) : short(Number(v.split(' to ')[0].replaceAll(',', ''))))} tick={tick} tickLine={false} axisLine={{ stroke: GRID }} minTickGap={24} />
          <YAxis tickFormatter={axis} tick={tick} tickLine={false} axisLine={false} width={62} />
          <Tooltip cursor={{ fill: '#eef6f1' }} content={tip((p, l) => <Box title={period(l)} lines={[{ name: m.name, value: full(p[0].value, m.format) }]} />)} />
          <Bar dataKey="m0" fill={COLORS[0]} radius={[4, 4, 0, 0]} isAnimationActive={!quiet()} animationDuration={900} animationEasing="ease-out" />
        </BarChart>
      </ResponsiveContainer>
    );
  }
  const labelWidth = Math.min(150, 16 + 7.2 * Math.max(...rows.map((r) => cut(r.label, 20).length)));
  return (
    <div className="relative flex-1 print:min-h-0!" style={{ minHeight: Math.max(120, rows.length * 34 + 12) }}><div className="absolute inset-0 print:static"><ResponsiveContainer width="100%" height="100%">
      <BarChart data={rows} layout="vertical" margin={{ top: 0, right: 64, left: 0, bottom: 0 }} maxBarSize={44} barCategoryGap="20%">
        <XAxis type="number" hide domain={([lo, hi]) => { const top = Math.max(0, hi); return [lo < 0 ? lo - (top - lo) * 0.18 : 0, top]; }} /* room for the label beside a negative bar */ />
        <YAxis type="category" dataKey="label" width={labelWidth} tickFormatter={(v) => cut(v, 20)} tick={{ ...tick, fontSize: 13 }} tickLine={false} axisLine={false} interval={0} />
        <Tooltip cursor={{ fill: '#eef6f1' }} content={tip((p, l) => <Box title={l} lines={[{ name: m.name, value: full(p[0].value, m.format) }]} />)} />
        <Bar dataKey="m0" fill={COLORS[0]} radius={[0, 4, 4, 0]} isAnimationActive={!quiet()} animationDuration={900} animationEasing="ease-out">
          <LabelList dataKey="m0" position="right" formatter={axis} style={{ fill: '#0d201a', fontSize: 12, fontWeight: 600 }} />
        </Bar>
      </BarChart>
    </ResponsiveContainer></div></div>
  );
}

export function DataTable({ tile }) {
  const { data, query: q } = tile;
  const f = data.measures[0]?.format;
  if (q.chart === 'gauge') return <p className="py-6">{data.measures[0].name}: <b>{full(data.target ? data.target.actual : data.value, f)}</b>{data.target && <> of a target of <b>{full(data.target.value, f)}</b></>}</p>;
  const spread = ['boxplot', 'violin', 'strip'].includes(q.chart);
  const cols = data.series ? data.series.map((s) => ({ ...s, format: f })) : spread ? [['n', 'Rows', {}], ['low', 'Lowest typical', f], ['q1', 'Lower quarter', f], ['median', 'Middle', f], ['q3', 'Upper quarter', f], ['high', 'Highest typical', f]].map(([key, name, format]) => ({ key, name, format })) : data.measures;
  const labelled = data.rows[0]?.label !== undefined;
  return (
    <div className="max-h-72 overflow-auto print:max-h-none" tabIndex={0}>
      <table className="w-full text-sm">
        <thead className="sticky top-0 bg-white"><tr>{labelled && <th className="py-2 pr-3 text-left font-semibold">{q.dimension || (q.grain && q.grain[0].toUpperCase() + q.grain.slice(1)) || (spread ? 'Group' : 'Range')}</th>}{cols.map((c) => <th key={c.key} className="py-2 pl-3 text-right font-semibold">{c.name}</th>)}</tr></thead>
        <tbody>{data.rows.map((r, i) => <tr key={i} className="border-t border-line">{labelled && <td className="py-1.5 pr-3">{period(r.label)}</td>}{cols.map((c) => <td key={c.key} className="py-1.5 pl-3 text-right tabular-nums">{full(r[c.key], c.format)}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

function Progress({ t, f, lead }) {
  const ok = t.actual !== null && (t.lower_is_better ? t.actual <= t.value : t.actual >= t.value);
  return (
    <div className="mt-2"><div className={`h-2 overflow-hidden rounded-full ${lead ? 'bg-white/25' : 'bg-tint'}`}><div className={`h-full rounded-full ${lead ? 'bg-white' : 'bg-brand'}`} style={{ width: `${Math.max(0, Math.min(1, t.share || 0)) * 100}%` }} /></div>
      <p className={`mt-1.5 text-[13px] ${lead ? 'text-mint' : 'text-soft'}`}><b className={lead ? 'text-white' : 'text-ink'}>{t.period ? `${short(t.actual, f)}, ` : ''}{full(t.share, { style: 'percent' }).replace(/\.\d+%/, '%')}</b> of {short(t.value, f)}{t.period ? ` for ${period(t.period)}` : ''}{ok ? ', reached' : ''}</p></div>
  );
}

export function Kpi({ tile, menu, lead }) {
  const gid = useId();
  const { data, title, error } = tile;
  const d = data?.delta;
  const move = d ? d.change ?? d.points : 0;
  const good = d && move !== 0 && (move > 0) !== d.lower_is_better;
  const vals = (data?.spark || []).map((s) => s.v).filter((v) => v !== null);
  // Tiny changes stay visually small: the scale always covers at least a fifth of the largest value.
  const [min, max] = [Math.min(...vals), Math.max(...vals)];
  const pad = Math.max(0, Math.max(Math.abs(min), Math.abs(max)) * 0.2 - (max - min)) / 2;
  const [lo, hi] = [min - pad, max + pad];
  const pts = vals.map((v, i) => `${(i / (vals.length - 1)) * 100},${hi === lo ? 20 : 34 - ((v - lo) / (hi - lo)) * 28}`).join(' ');
  const color = lead ? '#ffffff' : COLORS[0];
  return (
    <section className={`tile group relative flex min-h-40 flex-col overflow-hidden rounded-3xl p-4 pb-12 shadow-tile sm:p-5 sm:pb-14 ${lead ? 'on-deep bg-brand text-white [&_.icon-btn]:text-white [&_.icon-btn:hover]:bg-white/15' : 'bg-white ring-1 ring-line'}`} aria-label={title}>
      <div className="flex min-h-8 items-center justify-between"><h3 className={`text-sm font-semibold ${lead ? 'text-mint' : 'text-soft'}`}>{title}</h3>{menu}</div>
      {error ? <p className={`text-sm ${lead ? '' : 'text-bad'}`}>{error}</p> : <p className="big py-1 text-[1.75rem] whitespace-nowrap sm:text-4xl xl:text-[2rem] 2xl:text-4xl" title={full(data.value, data.measures[0].format)}><CountUp value={data.value} format={(v) => short(v, data.measures[0].format)} /></p>}
      {data?.target && <Progress t={data.target} f={data.measures[0].format} lead={lead} />}
      {d && <p className={`mt-1.5 text-[13px] ${lead ? 'text-mint' : 'text-soft'}`}><span className={`mr-1.5 inline-block rounded px-1.5 py-0.5 font-semibold whitespace-nowrap ${move === 0 ? 'bg-tint text-ink' : good ? 'bg-mint text-good' : 'bg-rose text-bad'}`}>{move > 0 ? '▲ ' : move < 0 ? '▼ ' : ''}{d.points !== undefined ? `${Math.abs(d.points).toFixed(1)} pts` : `${Math.abs(d.change * 100).toFixed(1)}%`}</span><span className="inline-block">{period(d.current)} vs {period(d.previous).split(' ')[0]}</span></p>}
      {vals.length > 2 && <svg viewBox="0 0 100 40" preserveAspectRatio="none" className="absolute inset-x-0 bottom-0 h-11 w-full" aria-hidden="true"><defs><linearGradient id={gid} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={color} stopOpacity=".35" /><stop offset="1" stopColor={color} stopOpacity="0" /></linearGradient></defs><polygon points={`0,40 ${pts} 100,40`} fill={`url(#${gid})`} /><polyline points={pts} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" /></svg>}
    </section>
  );
}

/** A dataset's first chart in miniature. */
export function Mini({ preview, className = '' }) {
  const gid = useId();
  const vals = (preview?.values || []).map((v) => v ?? 0);
  if (!vals.length) return <div className={className} />;
  const [lo, hi] = [Math.min(0, ...vals), Math.max(0, ...vals)];
  const y = (v) => 58 - ((v - lo) / (hi - lo || 1)) * 50;
  if (preview.chart === 'line' && vals.length > 1) {
    const pts = vals.map((v, i) => `${(i / (vals.length - 1)) * 200},${y(v)}`).join(' ');
    return <svg viewBox="0 0 200 60" preserveAspectRatio="none" className={className} aria-hidden="true"><defs><linearGradient id={gid} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={COLORS[0]} stopOpacity=".35" /><stop offset="1" stopColor={COLORS[0]} stopOpacity=".03" /></linearGradient></defs><polygon points={`0,60 ${pts} 200,60`} fill={`url(#${gid})`} /><polyline points={pts} fill="none" stroke={COLORS[0]} strokeWidth="2.5" strokeLinejoin="round" vectorEffect="non-scaling-stroke" /></svg>;
  }
  const w = 200 / Math.min(vals.length, 12);
  return <svg viewBox="0 0 200 60" preserveAspectRatio="none" className={className} aria-hidden="true">{vals.slice(0, 12).map((v, i) => <rect key={i} x={i * w + 2} width={w - 4} y={Math.min(y(v), y(0))} height={Math.max(1, Math.abs(y(v) - y(0)))} fill={COLORS[0]} />)}</svg>;
}
