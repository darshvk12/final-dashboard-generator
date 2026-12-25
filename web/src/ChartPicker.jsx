import { ArrowLeft, Search } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from './api';
import { Chart, Kpi } from './charts';
import { Glyph } from './glyphs';
import { Loading, Modal } from './ui';

const TIME = ['ytd', 'prev_month', 'mom', 'prev_year', 'yoy'];
const GRAINS = [['day', 'Day'], ['week', 'Week'], ['month', 'Month'], ['quarter', 'Quarter'], ['year', 'Year']];

export function Gallery({ charts, suggested = [], picked = [], onPick, all = true }) {
  const [find, setFind] = useState('');
  const word = find.trim().toLowerCase();
  const list = charts.filter((c) => (all || !c.missing) && (!word || `${c.label} ${c.about} ${c.group}`.toLowerCase().includes(word)));
  const groups = [...(word || !suggested.length ? [] : [['Suggested for this dashboard', suggested.map((id) => charts.find((c) => c.id === id)).filter(Boolean)]]), ...[...new Set(list.map((c) => c.group))].map((g) => [g, list.filter((c) => c.group === g)])];
  return (
    <>
      <label className="relative mb-6 block"><span className="sr-only">Search chart types</span><Search size={17} className="absolute top-3.5 left-3.5 text-soft" aria-hidden="true" /><input className="field pl-10" value={find} onChange={(e) => setFind(e.target.value)} placeholder={`Search ${charts.length} chart types`} /></label>
      {groups.map(([name, items]) => (
        <section key={name} className="mb-7"><h3 className="mb-3 font-bold">{name}</h3>
          <ul className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-4">{items.map((c) => {
            const on = picked.includes(c.id);
            return <li key={c.id}><button type="button" disabled={!!c.missing} aria-pressed={picked.length ? on : undefined} onClick={() => onPick(c)} className={`flex h-full w-full flex-col rounded-xl p-3 text-left ring-1 transition ${on ? 'bg-tint ring-2 ring-brand' : 'bg-white ring-line enabled:hover:ring-2 enabled:hover:ring-brand'} disabled:cursor-not-allowed disabled:bg-wash`}>
              <Glyph kind={c.id} className={`mb-2.5 h-12 w-20 ${c.missing ? 'opacity-35 grayscale' : ''}`} /><span className="text-sm font-bold">{c.label}</span><span className="mt-0.5 text-[13px] leading-snug text-soft">{c.missing || c.about}</span></button></li>;
          })}</ul></section>
      ))}
      {!list.length && <p className="py-10 text-center text-soft">No chart type matches "{find}".</p>}
    </>
  );
}

const Select = ({ label, value, onChange, children }) => <label className="label">{label}<select className="field mt-1.5 font-normal" value={value ?? ''} onChange={(e) => onChange(e.target.value)}>{children}</select></label>;

/** Add a chart, or change one: pick the type, then what it shows, with a live preview. */
export default function ChartPicker({ d, tile, onSave, onClose }) {
  const [info, setInfo] = useState(null);
  const [q, setQ] = useState(tile?.query || null);
  const [title, setTitle] = useState(tile?.title || '');
  const [named, setNamed] = useState(false);
  const [shown, setShown] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const last = useRef(0);
  useEffect(() => { api(`/datasets/${d.id}/charts`).then(setInfo, (e) => setError(e.message)); }, [d.id]);
  const measures = useMemo(() => d.model.measures.filter((m) => !TIME.includes(m.kind)), [d]);
  const dims = d.model.fields.filter((f) => f.role === 'dimension' && f.distinct > 1).map((f) => f.name);
  const spec = info && q && info.charts.find((c) => c.id === q.chart);

  useEffect(() => {
    if (!q) return undefined;
    const mine = ++last.current;
    const t = setTimeout(() => api(`/datasets/${d.id}/query`, { method: 'POST', body: { query: q } }).then((r) => { if (mine === last.current) { setShown(r); setError(''); } }, (e) => { if (mine === last.current) { setShown(null); setError(e.message); } }), 200);
    return () => clearTimeout(t);
  }, [q, d.id]);

  /** Switch type, keeping what was already chosen wherever the new type can use it. */
  const choose = (c) => {
    const base = c.query; const next = { ...base };
    if (q) {
      const fits = q.measures.filter((id) => { const m = measures.find((x) => x.id === id); return m && (!['total', 'sum'].includes(c.needs) || m.additive) && (!c.rows || ['sum', 'avg'].includes(m.kind)); });
      if (c.measures[1]) next.measures = [...fits, ...base.measures.filter((m) => !fits.includes(m))].slice(0, Math.max(base.measures.length, c.measures[0]));
      if (base.dimension && q.dimension) next.dimension = q.dimension;
      if (base.grain && q.grain) next.grain = q.grain;
      if (c.series && q.series && q.series !== next.dimension) next.series = q.series;
      if (next.series && next.series === next.dimension) next.series = dims.find((x) => x !== next.dimension);
      next.sort = q.sort; next.target = q.target || base.target;
    }
    setShown(null); setQ(next);
  };
  const set = (o) => setQ({ ...q, ...o });
  const setMeasure = (i, v) => { const ms = [...q.measures]; if (v) ms[i] = v; else ms.splice(i, 1); set({ measures: [...new Set(ms)] }); };
  const group = (v) => { const time = GRAINS.some(([g]) => `time:${g}` === v); set(time ? { grain: v.slice(5), dimension: null } : { grain: null, dimension: v || null, series: q.series === v ? dims.find((x) => x !== v) || null : q.series }); };
  const save = async (e) => {
    e.preventDefault(); setBusy(true);
    try { await onSave({ id: tile?.id || crypto.randomUUID(), title: (named || (tile && title !== tile.title) ? title.trim() : tile && JSON.stringify(shown.query) === JSON.stringify(tile.query) ? tile.title : '') || shown.title, query: shown.query, wide: shown.wide }); onClose(); } catch (x) { setError(x.message); setBusy(false); }
  };

  const allowed = spec && measures.filter((m) => (!['total', 'sum'].includes(spec.needs) || m.additive) && (!spec.rows || ['sum', 'avg'].includes(m.kind)));
  const heading = tile ? 'Change this chart' : 'Add a chart';
  return (
    <Modal title={heading} onClose={onClose} wide>
      {!info ? (error ? <p role="alert" className="py-10 text-center text-bad">{error}</p> : <Loading />) : !q || !spec ? <Gallery charts={info.charts} suggested={info.suggested} onPick={choose} /> : (
        <form onSubmit={save} className="grid gap-6 md:grid-cols-[17rem_1fr]">
          <div className="space-y-4">
            <div className="flex items-center gap-3 rounded-xl bg-wash p-3"><Glyph kind={spec.id} className="h-10 w-16 shrink-0" /><div className="min-w-0"><p className="font-bold">{spec.label}</p><p className="text-[13px] leading-snug text-soft">{spec.about}</p></div></div>
            <button type="button" className="btn btn-sm" onClick={() => { setQ(null); setShown(null); setError(''); }}><ArrowLeft size={14} />Other chart types</button>
            {Array.from({ length: Math.min(spec.measures[1], Math.max(spec.measures[0], q.measures.length + 1)) }, (_, i) => (
              <Select key={i} label={spec.measures[1] === 1 ? 'Measure' : spec.id === 'bubble' ? ['Across', 'Up', 'Bubble size'][i] : spec.rows ? ['Across', 'Up'][i] : `Measure ${i + 1}`} value={q.measures[i]} onChange={(v) => setMeasure(i, v)}>
                {i >= spec.measures[0] && <option value="">None</option>}{allowed.map((m) => <option key={m.id} value={m.id} disabled={q.measures.includes(m.id) && q.measures[i] !== m.id}>{spec.rows ? m.name.replace(/^(Total|Average) /, '') : m.name}</option>)}</Select>))}
            {['dim', 'any', 'maybe'].includes(spec.x) && <Select label="Group by" value={q.grain ? `time:${q.grain}` : q.dimension} onChange={group}>{spec.x === 'maybe' && <option value="">All rows together</option>}<optgroup label="Columns">{dims.map((n) => <option key={n}>{n}</option>)}</optgroup>{spec.x === 'any' && d.model.date && <optgroup label="Time">{GRAINS.map(([v, l]) => <option key={v} value={`time:${v}`}>{l}</option>)}</optgroup>}</Select>}
            {spec.x === 'time' && !['yoy', 'calendar'].includes(spec.id) && <Select label="Time" value={q.grain} onChange={(v) => set({ grain: v })}>{GRAINS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}
            {spec.series && <Select label="Split by" value={q.series} onChange={(v) => set({ series: v })}>{dims.filter((n) => n !== q.dimension).map((n) => <option key={n}>{n}</option>)}</Select>}
            {q.dimension && !['map', 'gantt'].includes(spec.id) && <div className="grid grid-cols-2 gap-3">
              <Select label="Order" value={q.sort} onChange={(v) => set({ sort: v })}><option value="desc">Highest first</option><option value="asc">Lowest first</option></Select>
              <Select label="How many" value={q.top} onChange={(v) => set({ top: +v })}>{[...new Set([5, 10, 15, 20, 30, 50, q.top])].sort((a, b) => a - b).map((v) => <option key={v} value={v}>Up to {v}</option>)}</Select></div>}
            {(['kpi', 'gauge'].includes(spec.id) || (q.grain && ['line', 'area', 'step', 'column'].includes(spec.id))) && <Target q={q} set={set} date={!!d.model.date} grain={q.grain} />}
          </div>
          <div className="min-w-0">
            <label className="label">Title<input className="field mt-1.5 font-normal" value={named || (tile && title !== tile.title) ? title : shown?.title || title} onChange={(e) => { setNamed(true); setTitle(e.target.value); }} maxLength={120} /></label>
            <div className="mt-4 min-h-72 rounded-xl p-4 ring-1 ring-line">
              {error ? <p role="alert" className="py-20 text-center text-sm text-soft">{error}</p> : !shown ? <Loading>Drawing</Loading> : shown.query.chart === 'kpi' ? <div className="max-w-xs"><Kpi tile={shown} /></div> : <><Chart tile={shown} />{shown.data.note && <p className="mt-2 text-[13px] text-soft">{shown.data.note}</p>}</>}
            </div>
            <div className="mt-5 flex justify-end"><button className="btn btn-main h-11" disabled={!shown || !!error || busy}>{tile ? 'Save chart' : 'Add chart'}</button></div>
          </div>
        </form>
      )}
    </Modal>
  );
}

function Target({ q, set, date, grain }) {
  const t = q.target;
  const [text, setText] = useState(t?.value ?? '');
  const put = (value, per) => set({ target: +value > 0 ? { value: +value, per: grain || per } : null });
  return (
    <div className="grid grid-cols-2 gap-3">
      <label className="label">Target<input className="field mt-1.5 font-normal" type="number" min="0" step="any" value={text} placeholder="None" onChange={(e) => { setText(e.target.value); put(e.target.value, t?.per || 'all'); }} /></label>
      {date && !grain && <Select label="For" value={t?.per || 'all'} onChange={(v) => put(text, v)}><option value="all">All dates shown</option><option value="month">Each month</option><option value="year">Each year</option></Select>}
    </div>
  );
}
