import { ArrowDown, ArrowUp, ChartColumn, Code2, Lightbulb, SlidersHorizontal, Table2, TrendingDown, TrendingUp, TriangleAlert, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { api } from './api';
import { Chart, DataTable, Kpi } from './charts';
import { plain } from './format';
import { Code, CopyButton, Loading, Problem } from './ui';

const LOOK = {
  good: [TrendingUp, 'bg-mint text-good', 'Good news'], bad: [TrendingDown, 'bg-rose text-bad', 'Needs attention'],
  warning: [TriangleAlert, 'bg-marker text-ink', 'Check this'], neutral: [Lightbulb, 'bg-tint text-brand', 'For information'],
};
function Mark({ tone, big }) {
  const [Icon, look, word] = LOOK[tone] || LOOK.neutral;
  return <span className={`flex shrink-0 items-center justify-center rounded-lg ${big && tone === 'neutral' ? 'bg-white text-brand' : look} ${big ? 'size-11' : 'size-8'}`} role="img" aria-label={word} title={word}><Icon size={big ? 22 : 16} /></span>;
}

export function Insights({ items, summary }) {
  const [all, setAll] = useState(false);
  if (!items.length) return null;
  const [first, ...rest] = items;
  return (
    <section className="mb-8 grid gap-4 xl:grid-cols-[3fr_2fr]" aria-label="Findings">
      <div className="on-deep cells flex flex-col justify-between rounded-3xl bg-deep p-6 text-white sm:p-10">
        <Mark tone={first.tone} big />
        <h2 className="big mt-10 text-4xl text-balance sm:text-6xl">{first.title}</h2>
        <p className="mt-5 max-w-xl text-lg text-lilac">{plain(first.detail)}</p>
        {summary && <p className="mt-5 border-t border-white/20 pt-5 text-sm">{summary}</p>}
      </div>
      {rest.length > 0 && <div className="panel rounded-3xl p-6 sm:p-8">
        <ul className="space-y-5">{(all ? rest : rest.slice(0, 3)).map((i) => <li key={i.title} className="flex gap-3.5"><Mark tone={i.tone} /><div><p className="font-semibold">{i.title}</p><p className="mt-0.5 text-sm text-soft">{plain(i.detail)}</p></div></li>)}</ul>
        {rest.length > 3 && <button className="link no-print mt-5 text-sm" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show ${rest.length - 3} more findings`}</button>}
      </div>}
    </section>
  );
}

export function Filters({ options, span, value, onChange }) {
  const set = (column, v) => { const values = { ...value.values }; if (v) values[column] = [v]; else delete values[column]; onChange({ ...value, values }); };
  const active = Object.keys(value.values).length || value.from || value.to;
  if (!options.length && !span) return null;
  return (
    <div className="no-print flex flex-wrap items-end gap-3" role="group" aria-label="Filters">
      {span && [['from', 'From'], ['to', 'To']].map(([k, l]) => <label key={k} className="flex flex-col text-[13px] text-soft">{l}<input type="date" className="field mt-1 w-38 text-ink" min={span.min} max={span.max} value={value[k] || ''} onChange={(e) => onChange({ ...value, [k]: e.target.value || null })} /></label>)}
      {options.map((o) => <label key={o.column} className="flex flex-col text-[13px] text-soft">{o.column}<select className="field mt-1 max-w-44 min-w-32 text-ink" value={value.values[o.column]?.[0] || ''} onChange={(e) => set(o.column, e.target.value)}><option value="">All</option>{o.values.map((v) => <option key={v}>{v}</option>)}</select></label>)}
      {active ? <button className="btn" onClick={() => onChange(NO_FILTERS)}>Clear filters</button> : null}
    </div>
  );
}
export const NO_FILTERS = { values: {}, from: null, to: null };

export function Tile({ tile, controls, showDax = true }) {
  const [view, setView] = useState('chart');
  const toggle = (v) => setView(view === v ? 'chart' : v);
  return (
    <section className={`tile group flex min-w-0 flex-col panel rounded-3xl p-4 sm:p-7 ${tile.wide ? 'lg:col-span-2 print:col-span-2' : ''}`} aria-label={tile.title}>
      <div className="mb-3 flex min-h-8 items-center gap-1"><h3 className="mr-auto min-w-0 text-lg font-bold">{tile.title}</h3>
        <span className="no-print flex shrink-0">{controls}
          {tile.data && <button className="icon-btn" aria-label={view === 'table' ? 'Show chart' : 'Show as table'} title={view === 'table' ? 'Show chart' : 'Show as table'} onClick={() => toggle('table')}>{view === 'table' ? <ChartColumn size={16} /> : <Table2 size={16} />}</button>}
          {showDax && <button className="icon-btn" aria-label={view === 'dax' ? 'Show chart' : 'Show DAX query'} title={view === 'dax' ? 'Show chart' : 'Show DAX query'} onClick={() => toggle('dax')}>{view === 'dax' ? <ChartColumn size={16} /> : <Code2 size={16} />}</button>}
        </span></div>
      {tile.why && <p className="-mt-2 mb-4 text-[13px] text-soft">{tile.why}</p>}
      {view === 'dax' ? <><Code>{tile.dax}</Code><div className="mt-3"><CopyButton text={tile.dax} label="Copy DAX" /></div></>
        : tile.error ? <p className="py-10 text-center text-sm text-soft">{tile.error}</p>
        : view === 'table' ? <DataTable tile={tile} /> : <Chart tile={tile} />}
      {tile.data?.note && view !== 'dax' && <p className="mt-2 text-[13px] text-soft">{tile.data.note}</p>}
    </section>
  );
}

export const keep = ({ id, title, query, wide, why }) => ({ id, title, query, wide, ...(why && { why }) });

export function Board({ path, version, filters, onTiles, onEdit, showDax = true }) {
  const [state, setState] = useState({});
  const [tries, setTries] = useState(0);
  const last = useRef(0);
  useEffect(() => {
    const mine = ++last.current;
    const t = setTimeout(() => api(path, { method: 'POST', body: { filters } }).then(
      (d) => mine === last.current && setState({ data: d }), (e) => mine === last.current && setState({ error: e.message })), 150);
    return () => clearTimeout(t);
  }, [path, version, filters, tries]);
  if (state.error) return <Problem retry={() => setTries(tries + 1)}>{state.error}</Problem>;
  if (!state.data) return <Loading />;
  const { tiles, rows, total_rows: total } = state.data;
  const save = (next) => { setState({ data: { ...state.data, tiles: next } }); onTiles(next.map(keep)); };
  const isKpi = (t) => t.query.chart === 'kpi';
  const move = (t, by) => {
    const peers = tiles.filter((x) => isKpi(x) === isKpi(t));
    const other = peers[peers.indexOf(t) + by];
    if (other) save(tiles.map((x) => (x === t ? other : x === other ? t : x)));
  };
  const controls = (t) => onTiles && (
    <span className="no-print flex opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100 pointer-coarse:opacity-100">
      {onEdit && <button className="icon-btn" aria-label={`Change ${t.title}`} title="Change chart" onClick={() => onEdit(keep(t))}><SlidersHorizontal size={16} /></button>}
      {!isKpi(t) && <><button className="icon-btn" aria-label={`Move ${t.title} up`} onClick={() => move(t, -1)}><ArrowUp size={16} /></button><button className="icon-btn" aria-label={`Move ${t.title} down`} onClick={() => move(t, 1)}><ArrowDown size={16} /></button></>}
      <button className="icon-btn" aria-label={`Remove ${t.title}`} title="Remove" onClick={() => save(tiles.filter((x) => x !== t))}><X size={16} /></button>
    </span>
  );
  // A narrow chart with nothing beside it takes the whole row.
  let half = false;
  const charts = tiles.filter((t) => !isKpi(t));
  const alone = new Set(charts.filter((t, i) => { if (t.wide) { half = false; return false; } half = !half; return half && (!charts[i + 1] || charts[i + 1].wide); }));
  return (
    <>
      {rows !== total && <p className="mb-4 w-fit rounded bg-marker px-2 py-1 text-sm font-semibold">Showing {rows.toLocaleString('en-US')} of {total.toLocaleString('en-US')} rows.</p>}
      <div className="mb-4 grid grid-cols-2 gap-4 max-lg:[&>*:last-child:nth-child(odd)]:col-span-2 lg:grid-cols-[repeat(auto-fit,minmax(12rem,1fr))]">{tiles.filter(isKpi).map((t, i) => <Kpi key={t.id} lead={!i} tile={t} menu={controls(t)} />)}</div>
      <div className="grid gap-4 lg:grid-cols-2 print:grid-cols-2">{charts.map((t) => <Tile key={t.id} tile={alone.has(t) ? { ...t, wide: true } : t} controls={controls(t)} showDax={showDax} />)}</div>
      {!tiles.length && <p className="panel p-10 text-center text-soft">This dashboard is empty. Add a chart, or rebuild it.</p>}
    </>
  );
}
