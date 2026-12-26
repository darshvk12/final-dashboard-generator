import { ArrowRight, Check, Download, LayoutDashboard, Link2, MessageCircleQuestionMark, Plus, Printer, RotateCcw, Search, Sigma, SlidersHorizontal, SprayCan, Table2, TriangleAlert } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { toast } from 'sonner';
import { api, download } from '../api';
import DownloadData from '../DownloadData';
import { Board, Filters, Insights, keep, NO_FILTERS, Tile } from '../Board';
import ChartPicker from '../ChartPicker';
import { Kpi } from '../charts';
import { plain } from '../format';
import { CountUp } from '../motion';
import { Code, CopyButton, Loading, Modal, Problem, useUser } from '../ui';

const TABS = [['dashboard', 'Dashboard', LayoutDashboard], ['ask', 'Ask', MessageCircleQuestionMark], ['cleaning', 'Cleaning', SprayCan], ['rows', 'Data', Table2], ['dax', 'DAX', Sigma]];
const day = (t) => new Date(`${t.slice(0, 10)}T12:00`).toLocaleDateString('en-US', { day: 'numeric', month: 'long', year: 'numeric' });

const whole = (v) => Math.round(v).toLocaleString('en-US');

function Ask({ d, onPin }) {
  const { refresh } = useUser();
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [answers, setAnswers] = useState([]);
  const [error, setError] = useState('');
  const dim = d.model.fields.find((f) => f.role === 'dimension' && f.distinct > 1)?.name;
  const main = (d.model.measures.find((m) => m.format.style === 'currency') || d.model.measures[0]).name;
  const ideas = [dim && `${main} by ${dim}`, dim && `Which ${dim} has the lowest ${main}?`, d.model.date && `Monthly trend of ${main}`, d.model.date && dim && `${main} by ${dim} last year`].filter(Boolean);
  const ask = async (question) => {
    if (question.trim().length < 2 || busy) return;
    setBusy(true); setError('');
    try { const a = await api(`/datasets/${d.id}/ask`, { method: 'POST', body: { question } }); setAnswers((l) => [{ ...a, id: crypto.randomUUID(), question }, ...l]); setText(''); refresh(); } catch (e) { setError(e.message); }
    setBusy(false);
  };
  const filtered = (a) => Object.keys(a.filters.values).length || Object.keys(a.filters.exclude || {}).length || a.filters.where?.length || a.filters.groups?.length || a.filters.blank?.length || Object.keys(a.filters.all || {}).length || a.filters.date || a.filters.from || a.filters.to;
  return (
    <div className="mx-auto max-w-3xl">
      <h2 className="mb-5 text-center big mt-6 text-4xl sm:text-6xl">What do you want to know?</h2>
      <form className="panel flex gap-2 p-2 focus-within:ring-2 focus-within:ring-brand" onSubmit={(e) => { e.preventDefault(); ask(text); }}><input className="h-12 w-full min-w-0 bg-transparent px-3 text-lg outline-none" value={text} onChange={(e) => setText(e.target.value)} maxLength={300} aria-label="Your question" placeholder="Ask about this data" /><button className="btn btn-main h-12" disabled={busy}><Search size={17} />{busy ? 'Working' : 'Ask'}</button></form>
      {error && <p role="alert" className="mt-3 text-sm text-bad">{error}</p>}
      <div className="mt-4 flex flex-wrap justify-center gap-2">{ideas.map((i) => <button key={i} className="rounded-lg bg-tint px-3 py-2 text-left text-sm font-semibold text-brand transition-colors hover:bg-lilac" onClick={() => ask(i)}>{i}</button>)}</div>
      <div className="mt-10 space-y-10">{answers.map((a) => (
        <article key={a.id}>
          <h2 className="text-xl font-bold">{a.question}</h2>
          {a.answer && <p className="mt-1 text-lg">{a.answer}</p>}
          <p className="mt-1 mb-3 text-sm text-soft">{a.by_ai ? 'Read by AI as: ' : 'Read as: '}<mark className="rounded bg-marker px-1.5 py-0.5 text-ink">{a.understood_as}</mark></p>
          {a.query.chart === 'kpi' ? <div className="max-w-xs"><Kpi tile={a} /></div> : <Tile tile={{ ...a, wide: false }} />}
          {filtered(a) ? null : <button className="link mt-3 text-sm" onClick={() => onPin({ id: a.id, title: a.title, query: a.query, wide: a.wide })}>Add to dashboard</button>}
        </article>))}</div>
    </div>
  );
}

const Tick = ({ on, set, children }) => <label className="flex items-start gap-2.5 text-sm"><input type="checkbox" className="mt-0.5 size-4 accent-brand" checked={on} onChange={(e) => set(e.target.checked)} />{children}</label>;

function Step({ s }) {
  return (
    <li className="grid gap-x-6 gap-y-2 py-4 tile sm:grid-cols-[9rem_1fr]">
      <p className="font-bold break-words">{s.column || 'Whole file'}</p>
      <div className="min-w-0"><p className="text-sm text-soft">{plain(s.detail)}</p>
        {s.examples?.length > 0 && <ul className="mt-2.5 flex flex-wrap gap-x-5 gap-y-2 text-[13px]" aria-label="Examples">{s.examples.map(([was, now]) => <li key={was}><del className="was">{was}</del> <ins className="now ml-0.5">{now}</ins></li>)}</ul>}</div>
    </li>
  );
}

function Cleaning({ d, reload, onDownload }) {
  const r = d.report;
  const [o, setO] = useState(r.options);
  const [busy, setBusy] = useState(false);
  const changed = JSON.stringify(o) !== JSON.stringify(r.options);
  const run = async () => { setBusy(true); try { await api(`/datasets/${d.id}/clean`, { method: 'POST', body: o }); await reload(); toast.success('Cleaned again with your settings'); } catch (e) { toast.error(e.message); } setBusy(false); };
  const check = r.steps.filter((s) => s.level === 'warning');
  const rest = r.steps.filter((s) => s.level !== 'warning');
  return (
    <div className="grid gap-6 xl:grid-cols-[1fr_20rem]">
      <div className="space-y-6">
        <section className="panel flex flex-wrap items-center gap-x-6 gap-y-5 rounded-3xl p-6 sm:p-8" aria-label="Result">
          <p><span className="big block text-4xl sm:text-5xl"><CountUp value={r.rows_in} format={whole} /></span><span className="text-sm text-soft">rows came in</span></p>
          <ArrowRight className="text-brand" aria-hidden="true" />
          <p className="rounded-2xl bg-marker px-5 py-3"><span className="big block text-4xl sm:text-5xl"><CountUp value={d.fixes} format={whole} /></span><span className="text-sm">fixes made</span></p>
          <ArrowRight className="text-brand" aria-hidden="true" />
          <p><span className="big block text-4xl sm:text-5xl"><CountUp value={r.rows_out} format={whole} /></span><span className="text-sm text-soft">clean rows kept</span></p>
          <div className="min-w-44 flex-1 sm:ml-6"><p className="flex justify-between text-sm"><span className="text-soft">Cells with a value</span><b>{(r.completeness * 100).toFixed(1)}%</b></p><div className="mt-2 h-2.5 overflow-hidden rounded-full bg-tint"><div className="h-full rounded-full bg-brand" style={{ width: `${r.completeness * 100}%` }} /></div></div>
        </section>
        <section className="flex flex-wrap items-center justify-between gap-4 rounded-3xl bg-tint p-6 sm:px-8"><div><h2 className="text-lg font-bold">Take the cleaned data with you</h2><p className="mt-0.5 text-sm text-soft">Every row, with these fixes made. Excel or CSV.</p></div><button className="btn btn-main h-11" onClick={onDownload}><Download size={16} />Download data</button></section>
        {check.length > 0 && <section className="panel px-6 pt-6 pb-2 sm:px-8"><h2 className="flex items-center gap-2.5 text-lg font-bold"><span className="flex size-7 items-center justify-center rounded-lg bg-marker"><TriangleAlert size={15} /></span>Worth a look</h2><ul className="mt-2 divide-y divide-line">{check.map((s, i) => <Step key={i} s={s} />)}</ul></section>}
        {rest.length > 0 && <section className="panel px-6 pt-6 pb-2 sm:px-8"><h2 className="flex items-center gap-2.5 text-lg font-bold"><span className="flex size-7 items-center justify-center rounded-lg bg-mint text-good"><Check size={16} /></span>Taken care of</h2><ul className="mt-2 divide-y divide-line">{rest.map((s, i) => <Step key={i} s={s} />)}</ul></section>}
        {!r.steps.length && <p className="panel p-8 text-soft">Nothing needed fixing.</p>}
      </div>
      <aside className="panel h-fit space-y-4 p-6 lg:sticky lg:top-28">
        <h2 className="text-lg font-bold">Cleaning options</h2>
        <Tick on={o.remove_duplicates} set={(v) => setO({ ...o, remove_duplicates: v })}>Remove identical rows</Tick><Tick on={o.remove_totals} set={(v) => setO({ ...o, remove_totals: v })}>Remove total lines</Tick><Tick on={o.repair !== false} set={(v) => setO({ ...o, repair: v })}>Fix gaps and misspellings other rows prove</Tick><Tick on={!!o.merge_similar} set={(v) => setO({ ...o, merge_similar: v })}>Merge look-alike labels</Tick><Tick on={o.fill_text} set={(v) => setO({ ...o, fill_text: v })}>Label empty categories 'Unknown'</Tick>
        <label className="label">Empty numbers<select className="field mt-1.5 font-normal" value={o.fill_numbers} onChange={(e) => setO({ ...o, fill_numbers: e.target.value })}><option value="blank">Leave empty</option><option value="median">Fill with the median</option><option value="zero">Fill with 0</option></select></label>
        <label className="label">Date order<select className="field mt-1.5 font-normal" value={o.date_order} onChange={(e) => setO({ ...o, date_order: e.target.value })}><option value="auto">Detect</option><option value="dmy">Day first (31/12/2024)</option><option value="mdy">Month first (12/31/2024)</option></select></label>
        <button className="btn btn-main w-full" disabled={!changed || busy} onClick={run}>{busy ? 'Cleaning' : 'Clean again'}</button>
      </aside>
    </div>
  );
}

function Dax({ d, get }) {
  const { user } = useUser();
  const [info, setInfo] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => { api(`/datasets/${d.id}/dax`).then(setInfo, (e) => setError(e.message)); }, [d]);
  if (error) return <Problem>{error}</Problem>;
  if (!info) return <Loading />;
  return (
    <div className="space-y-10">
      <section className="flex flex-wrap items-center justify-between gap-6 rounded-3xl cells bg-night p-6 text-white shadow-tile sm:p-10 on-deep">
        <div className="max-w-2xl"><h2 className="big text-4xl sm:text-5xl">Take it to Power BI</h2><p className="mt-2 text-lilac">A ZIP with your cleaned data, {d.model.date ? 'a date table, ' : ''}{d.model.measures.length} measures and a report page. Open Dashboard.pbip in Power BI Desktop and follow the README to point it at the data file.</p></div>
        {user.limits.powerbi ? <button className="btn btn-marker h-11" onClick={() => get('powerbi', 'powerbi.zip')}><Download size={16} />Download project</button> : <Link className="btn btn-marker h-11" to="/account">Upgrade to export</Link>}
      </section>
      <section>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3"><h2 className="big text-4xl">Measures</h2><CopyButton text={info.script} label="Copy all as a script" /></div>
        <div className="grid gap-4 lg:grid-cols-2">{d.model.measures.map((m) => <div key={m.id} className="panel min-w-0 p-5"><div className="flex items-start justify-between gap-3"><h3 className="font-bold">{m.name}</h3><CopyButton text={`${m.name} =\n${m.dax}`} /></div><p className="mt-0.5 mb-2 text-sm text-soft">{m.description}</p><Code>{`${m.name} =\n${m.dax}`}</Code></div>)}</div>
      </section>
      {info.date_table && <section className="panel p-6 sm:p-8"><div className="mb-2 flex items-center justify-between"><h2 className="text-lg font-bold">Date table</h2><CopyButton text={info.date_table} /></div><p className="mb-3 text-sm text-soft">The year-to-date and comparison measures need this table, linked to {d.model.date}.</p><Code>{info.date_table}</Code></section>}
    </div>
  );
}

function Rows({ d, onDownload }) {
  const [page, setPage] = useState(0);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => { let on = true; api(`/datasets/${d.id}/rows?offset=${page * 50}&limit=50`).then((x) => on && setData(x), (e) => on && setError(e.message)); return () => { on = false; }; }, [d, page]);
  if (error) return <Problem>{error}</Problem>;
  if (!data) return <Loading />;
  const number = d.model.fields.map((f) => ['integer', 'number'].includes(f.type));
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3"><p className="text-sm text-soft">Rows {(page * 50 + 1).toLocaleString('en-US')} to {Math.min(data.total, page * 50 + 50).toLocaleString('en-US')} of {data.total.toLocaleString('en-US')}</p>
        <div className="flex gap-2"><button className="btn btn-sm" disabled={!page} onClick={() => setPage(page - 1)}>Previous</button><button className="btn btn-sm" disabled={(page + 1) * 50 >= data.total} onClick={() => setPage(page + 1)}>Next</button><button className="btn btn-sm" onClick={onDownload}><Download size={14} />Download data</button></div></div>
      <div className="panel max-h-[70vh] overflow-auto" tabIndex={0}><table className="w-full text-sm"><thead className="sticky top-0 bg-tint"><tr>{data.columns.map((c, i) => <th key={c} className={`px-3 py-2.5 font-semibold whitespace-nowrap ${number[i] ? 'text-right' : 'text-left'}`}>{c}</th>)}</tr></thead>
        <tbody>{data.rows.map((r, i) => <tr key={i} className="border-t border-line hover:bg-wash">{r.map((v, j) => <td key={j} className={`max-w-xs truncate px-3 py-2 ${number[j] ? 'text-right tabular-nums' : ''}`}>{v === null ? <span className="text-soft">empty</span> : String(v)}</td>)}</tr>)}</tbody></table></div>
    </>
  );
}

function Share({ d, setD, onClose }) {
  const { user } = useUser();
  const url = d.share_token && `${window.location.origin}/s/${d.share_token}`;
  const change = async (method) => { try { const r = await api(`/datasets/${d.id}/share`, { method }); setD({ ...d, share_token: r.share_token || null }); } catch (e) { toast.error(e.message); } };
  return (
    <Modal title="Share this dashboard" onClose={onClose}>
      {!user.limits.sharing ? <><p className="text-sm">Sharing links are part of the Pro plan.</p><Link className="btn btn-main mt-5" to="/account">See plans</Link></>
        : url ? <><p className="mb-3 text-sm">Anyone with this link can see the charts and findings, including the individual points on scatter charts. They can't open or download your data table.</p><input className="field" readOnly value={url} aria-label="Share link" onFocus={(e) => e.target.select()} /><div className="mt-5 flex justify-between"><button className="btn btn-danger" onClick={() => change('DELETE')}>Stop sharing</button><CopyButton text={url} label="Copy link" /></div></>
        : <><p className="text-sm">Create a private link. Anyone who has it can see the charts and findings, including the individual points on scatter charts, but can't open or download your data table. You can turn it off at any time.</p><button className="btn btn-main mt-5" onClick={() => change('POST')}>Create link</button></>}
    </Modal>
  );
}

/** What the dashboard was built for, with a way back to the questions. */
function Brief({ d }) {
  const g = d.report.goals;
  const notes = d.report.goal_notes || [];
  if (!g) return <div className="no-print mb-6 flex flex-wrap items-center justify-between gap-4 rounded-2xl bg-tint px-5 py-4"><p><b>This is the automatic dashboard.</b> Say what you need and it is rebuilt around that.</p><Link className="btn btn-main" to={`/datasets/${d.id}/start`}>Answer a few questions</Link></div>;
  return (
    <section className="no-print mb-6 rounded-2xl bg-tint px-5 py-4" aria-label="What this dashboard is for">
      <div className="flex flex-wrap items-center justify-between gap-4"><p className="max-w-3xl min-w-0 break-words"><b>Built for: </b>{g.problem || { track: 'keeping track', problems: 'finding a problem', report: 'reporting to others', plan: 'planning ahead', explore: 'looking around' }[g.use]}</p><Link className="btn" to={`/datasets/${d.id}/start`}><SlidersHorizontal size={15} />Change answers</Link></div>
      {notes.length > 0 && <ul className="mt-3 space-y-1 border-t border-lilac pt-3 text-sm text-soft">{notes.map((n) => <li key={n}>{n}</li>)}</ul>}
    </section>
  );
}

export default function Dataset() {
  const { id } = useParams();
  const [d, setD] = useState(null);
  const [error, setError] = useState('');
  const [tab, setTab] = useState('dashboard');
  const [filters, setFilters] = useState(NO_FILTERS);
  const [version, setVersion] = useState(0);
  const [open, setOpen] = useState('');
  const load = useCallback(async () => { setError(''); try { setD(await api(`/datasets/${id}`)); setFilters(NO_FILTERS); setVersion((v) => v + 1); } catch (e) { setError(e.message); } }, [id]);
  useEffect(() => { load(); }, [load]);
  if (error) return <Problem retry={load}>{error}</Problem>;
  if (!d) return <Loading />;

  const get = async (kind, name) => { try { await download(`/datasets/${id}/export/${kind}`, name); } catch (e) { toast.error(e.message); } };
  const save = async (tiles) => { try { await api(`/datasets/${id}`, { method: 'PATCH', body: { tiles } }); setD((x) => ({ ...x, charts: tiles.length })); } catch (e) { toast.error(e.message); setVersion((v) => v + 1); } };
  const add = async (tile) => {
    const now = (await api(`/datasets/${id}/dashboard`, { method: 'POST', body: {} })).tiles.map(keep);
    const old = now.some((t) => t.id === tile.id);
    const tiles = old ? now.map((t) => (t.id === tile.id ? tile : t)) : [...now, tile];
    await api(`/datasets/${id}`, { method: 'PATCH', body: { tiles } });
    setD((x) => ({ ...x, charts: tiles.length }));
    setVersion((v) => v + 1);
    toast.success(`${old ? 'Saved' : 'Added'} ${tile.title}`);
  };
  const pin = (t) => add(t).catch((e) => toast.error(e.message));
  const rebuild = async (automatic) => { try { await api(`/datasets/${id}/rebuild`, { method: 'POST', body: { automatic } }); await load(); toast.success('Rebuilt the dashboard'); } catch (e) { toast.error(e.message); } };

  const n = (v) => v.toLocaleString('en-US');
  const stat = { dashboard: `${n(d.charts)} charts`, ask: 'In plain words', cleaning: `${n(d.fixes)} fixes`, dax: `${d.model.measures.length} measures`, rows: `${n(d.rows)} rows` };

  return (
    <>
      <div className="wrap pt-8 sm:pt-10">
        <div className="flex flex-wrap items-end justify-between gap-5">
          <div className="enter min-w-0"><h1 className="big pb-1 text-5xl break-words sm:text-7xl">{d.name}</h1><p className="mt-3 text-soft">{d.model.span ? `${day(d.model.span.min)} to ${day(d.model.span.max)}` : `${d.columns} columns`}</p></div>
          <div className="no-print flex flex-wrap gap-2"><button className="btn h-11" onClick={() => setOpen('download')}><Download size={16} />Download data</button><button className="btn h-11" onClick={() => { const wait = tab === 'dashboard' ? 0 : 1800; setTab('dashboard'); setTimeout(() => window.print(), wait); }}><Printer size={16} />Print or PDF</button><button className="btn btn-main h-11" onClick={() => setOpen('share')}><Link2 size={16} />Share</button></div>
        </div>
      </div>
      <div className="no-print sticky top-0 z-30 mt-6 bg-wash/90 py-3 backdrop-blur">
        <div className="wrap overflow-x-auto [scrollbar-width:none]">
          <div role="tablist" aria-label="Dataset views" className="relative grid w-max min-w-full grid-cols-5 rounded-2xl bg-white p-1.5 shadow-tile ring-1 ring-line">
            <span aria-hidden="true" className="absolute inset-y-1.5 left-1.5 w-[calc((100%-.75rem)/5)] rounded-xl bg-deep transition-transform duration-500 ease-settle" style={{ transform: `translateX(${TABS.findIndex((t) => t[0] === tab) * 100}%)` }} />
            {TABS.map(([k, l, Icon]) => <button key={k} role="tab" aria-selected={tab === k} onClick={(e) => { setTab(k); e.currentTarget.scrollIntoView({ block: 'nearest', inline: 'center', behavior: 'smooth' }); }} className={`relative rounded-xl px-4 py-2.5 text-left whitespace-nowrap transition-colors duration-300 ${tab === k ? 'text-white' : 'hover:text-brand'}`}><span className="flex items-center gap-2 text-sm font-bold"><Icon size={16} className={tab === k ? 'text-fresh' : 'text-brand'} />{l}</span><span className={`block text-[13px] ${tab === k ? 'text-lilac' : 'text-soft'}`}>{stat[k]}</span></button>)}
          </div>
        </div>
      </div>
      <div key={tab} className="enter wrap pt-5">
      {tab === 'dashboard' && <>
        <Brief d={d} />
        <Insights items={d.insights} summary={d.summary} />
        <div className="no-print mb-6 flex flex-wrap items-end justify-between gap-4"><Filters options={d.filters} span={d.model.span} value={filters} onChange={setFilters} />
          <div className="ml-auto flex gap-2"><button className="btn" onClick={() => setOpen('rebuild')}><RotateCcw size={15} />Rebuild</button><button className="btn btn-main" onClick={() => setOpen('add')}><Plus size={16} />Add chart</button></div></div>
        <Board path={`/datasets/${id}/dashboard`} version={version} filters={filters} onTiles={save} onEdit={setOpen} />
      </>}
      {tab === 'ask' && <Ask d={d} onPin={pin} />}
      {tab === 'cleaning' && <Cleaning key={version} d={d} reload={load} onDownload={() => setOpen('download')} />}
      {tab === 'dax' && <Dax d={d} get={get} />}
      {tab === 'rows' && <Rows d={d} onDownload={() => setOpen('download')} />}
      </div>
      {(open === 'add' || open.query) && <ChartPicker d={d} tile={open.query ? open : null} onSave={add} onClose={() => setOpen('')} />}
      {open === 'download' && <DownloadData d={d} onClose={() => setOpen('')} />}
      {open === 'share' && <Share d={d} setD={setD} onClose={() => setOpen('')} />}
      {open === 'rebuild' && <Modal title="Rebuild the dashboard?" onClose={() => setOpen('')}><p className="text-sm">This replaces your current charts, including any you added, with {d.report.goals ? 'a new set built from your answers' : 'the automatic ones'}.</p><div className="mt-6 flex flex-wrap justify-end gap-3"><button className="btn" onClick={() => setOpen('')}>Keep mine</button>{d.report.goals && <button className="btn" onClick={() => { setOpen(''); rebuild(true); }}>Use the automatic one</button>}<button className="btn btn-main" onClick={() => { setOpen(''); rebuild(false); }}>Rebuild</button></div></Modal>}
    </>
  );
}
