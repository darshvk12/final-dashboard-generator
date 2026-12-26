import { Check, ChevronDown } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { toast } from 'sonner';
import { api } from '../api';
import { Gallery } from '../ChartPicker';
import DownloadData from '../DownloadData';
import { short } from '../format';
import { Loading, Problem } from '../ui';

const USES = [['track', 'Keep track', 'Watch how things are going, again and again'], ['problems', 'Find a problem', 'Something is off and you want to know why'], ['report', 'Report to others', 'Show results to a manager, client or board'], ['plan', 'Plan ahead', 'Set targets, budgets or stock'], ['explore', 'Look around', 'See what is in the data']];
const SIZES = [['short', 'One glance', 'About 4 charts'], ['standard', 'Balanced', 'About 8 charts'], ['detailed', 'In depth', 'Up to 14 charts']];
const STYLES = [['simple', 'Anyone', 'Only charts everybody knows'], ['mixed', 'My team', 'Familiar charts, with richer ones where they help'], ['advanced', 'Analysts', 'Specialist charts welcome']];
const STEPS = ['Need', 'Questions', 'Figures', 'Look'];
const EMPTY = { problem: '', use: 'track', questions: [], measures: [], dimensions: [], charts: [], target: null, size: 'standard', style: 'mixed' };

const Choice = ({ on, onClick, title, note, multi }) => (
  <button type="button" role={multi ? 'checkbox' : 'radio'} aria-checked={on} onClick={onClick} className={`flex items-start gap-3 rounded-2xl p-4 text-left transition ${on ? 'bg-tint ring-2 ring-brand' : 'bg-white ring-1 ring-line hover:ring-2 hover:ring-brand'}`}>
    <span className={`mt-0.5 flex size-5 shrink-0 items-center justify-center ${multi ? 'rounded-md' : 'rounded-full'} ${on ? 'bg-brand text-white' : 'ring-1 ring-[#8aa196]'}`}>{on && <Check size={13} strokeWidth={3} />}</span>
    <span><span className="block font-bold">{title}</span>{note && <span className="block text-sm text-soft">{note}</span>}</span>
  </button>
);
const Chips = ({ items, picked, onPick, label }) => (
  <div role="group" aria-label={label} className="flex flex-wrap gap-2">{items.map(([v, l]) => { const at = picked.indexOf(v); return <button key={v} type="button" aria-pressed={at >= 0} onClick={() => onPick(v)} className={`flex min-h-10 items-center gap-2 rounded-xl px-4 text-sm font-semibold transition ${at >= 0 ? 'bg-brand text-white' : 'bg-white ring-1 ring-line hover:ring-2 hover:ring-brand'}`}>{at >= 0 && <span className="tabular-nums">{at + 1}</span>}{l}</button>; })}</div>
);
const flip = (list, v) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

/** Ask what the dashboard is for before drawing it. */
export default function Start() {
  const { id } = useParams();
  const go = useNavigate();
  const [d, setD] = useState(null);
  const [info, setInfo] = useState(null);
  const [error, setError] = useState('');
  const [step, setStep] = useState(0);
  const [g, setG] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [unread, setUnread] = useState([]);
  const [target, setTarget] = useState({ on: false, value: '', measure: '', per: 'all' });
  const [more, setMore] = useState(false);
  const [saving, setSaving] = useState(false);
  const read = useRef(null);
  const top = useRef(null);
  const load = () => { setError(''); Promise.all([api(`/datasets/${id}`), api(`/datasets/${id}/charts`)]).then(([a, b]) => {
    const old = a.report.goals;
    setD(a); setInfo(b);
    if (old) { setG(old); read.current = `${old.problem}|${old.use}`; if (old.target) setTarget({ on: true, value: old.target.value, measure: old.target.measure || '', per: old.target.per }); }
  }, (e) => setError(e.message)); };
  useEffect(load, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (error) return <Problem retry={load}>{error}</Problem>;
  if (!d || !info) return <Loading />;

  const set = (o) => setG((x) => ({ ...x, ...o }));
  const measures = info.measures.map((m) => [m, d.model.measures.find((x) => x.id === m)?.name]).filter((m) => m[1]);
  const names = Object.fromEntries(measures);
  const dims = info.dimensions.map((n) => [n, n]);
  const main = names[g.measures[0]] || measures[0][1];
  const by = dims[0]?.[0];
  const ideas = [by && `Which ${by} brings in the most ${main.replace(/^Total /, '')}, and which is falling behind?`, d.model.date && `How is ${main} changing each month, and where is it heading?`, by && measures[1] && `Compare ${main} and ${measures[1][1]} by ${by} for my manager.`].filter(Boolean);

  const move = (to) => { setStep(to); requestAnimationFrame(() => { top.current?.focus({ preventScroll: true }); window.scrollTo({ top: 0 }); }); };
  const next = async () => {
    // Read the description once, and use it to fill in the next two steps. Answers can all be changed there.
    const now = `${g.problem.trim()}|${g.use}`;
    if (step === 0 && read.current !== now) {
      setBusy(true);
      try {
        const found = g.problem.trim() ? await api(`/datasets/${id}/goals/read`, { method: 'POST', body: { problem: g.problem } }) : { questions: [], measures: [], dimensions: [], unread: [] };
        const usual = info.uses[g.use].filter((x) => info.questions.some((o) => o.id === x));
        set({ questions: [...new Set([...found.questions, ...(found.questions.length >= 3 ? [] : usual)])], measures: found.measures.slice(0, 4), dimensions: found.dimensions.slice(0, 4) });
        setUnread(found.unread); read.current = now;
      } catch (e) { toast.error(e.message); setBusy(false); return; }
      setBusy(false);
    }
    move(step + 1);
  };
  const build = async () => {
    setBusy(true);
    const value = +target.value;
    try { await api(`/datasets/${id}/goals`, { method: 'POST', body: { ...g, target: target.on && value > 0 ? { value, measure: target.measure || g.measures[0] || null, per: target.per } : null } }); go(`/datasets/${id}`); } catch (e) { toast.error(e.message); setBusy(false); }
  };
  const label = (i) => info.questions.find((x) => x.id === i)?.label;
  const goal = target.on && +target.value > 0 ? d.model.measures.find((m) => m.id === (target.measure || g.measures[0] || info.measures[0])) : null;

  const pages = [
    <div key="0" className="space-y-9">
      <div><label htmlFor="need" className="mb-2 block text-lg font-bold">What do you need this dashboard for?</label>
        <p id="need-tip" className="mb-3 text-soft">Say it as you would to a colleague: what you want to know, and why.</p>
        <textarea id="need" aria-describedby="need-tip" className="field h-36 resize-y py-3 text-base leading-relaxed" maxLength={1000} value={g.problem} onChange={(e) => set({ problem: e.target.value })} placeholder={ideas[0]} />
        <div className="mt-3 flex flex-wrap gap-2">{ideas.map((t) => <button key={t} type="button" className="rounded-lg bg-tint px-3 py-2 text-left text-sm font-semibold text-brand hover:bg-lilac" onClick={() => set({ problem: t })}>{t}</button>)}</div></div>
      <div role="radiogroup" aria-labelledby="use"><h2 id="use" className="mb-3 text-lg font-bold">What will you use it for?</h2><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{USES.map(([v, t, n]) => <Choice key={v} on={g.use === v} onClick={() => set({ use: v })} title={t} note={n} />)}</div></div>
    </div>,
    <div key="1"><h2 className="text-lg font-bold">Which questions should it answer?</h2><p className="mb-4 text-soft">{g.problem.trim() ? 'Ticked from what you wrote. Change anything.' : 'Ticked from how you will use it. Change anything.'}</p>
      {unread.length > 0 && <p className="mb-4 rounded-xl bg-rose px-4 py-3 text-sm">This file has no column for: {unread.map((u) => `"${u}"`).join(', ')}. Name a figure or group from your file if you meant one of those.</p>}
      <div role="group" aria-label="Questions" className="grid gap-3 sm:grid-cols-2">{info.questions.map((x) => <Choice key={x.id} multi on={g.questions.includes(x.id)} onClick={() => set({ questions: flip(g.questions, x.id) })} title={x.label} note={x.about} />)}</div></div>,
    <div key="2" className="space-y-9">
      <div><h2 className="text-lg font-bold">Which figures matter most?</h2><p className="mb-3 text-soft">Pick them in order. The first one leads the dashboard.</p><Chips label="Figures" items={measures} picked={g.measures} onPick={(v) => set({ measures: flip(g.measures, v).slice(0, 8) })} /></div>
      {dims.length > 0 && <div><h2 className="text-lg font-bold">What do you want to compare them by?</h2><p className="mb-3 text-soft">Leave this empty to let the data decide.</p><Chips label="Groups" items={dims} picked={g.dimensions} onPick={(v) => set({ dimensions: flip(g.dimensions, v).slice(0, 8) })} /></div>}
      <div><Choice multi on={target.on} onClick={() => setTarget({ ...target, on: !target.on, per: target.on || !d.model.date ? 'all' : 'year' })} title="I have a target to reach" note="Adds progress towards it" />
        {target.on && <div className="mt-4 grid gap-3 sm:grid-cols-3">
          <label className="label">Figure<select className="field mt-1.5 font-normal" value={target.measure || g.measures[0] || info.measures[0]} onChange={(e) => setTarget({ ...target, measure: e.target.value })}>{measures.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
          <label className="label">Target<input className="field mt-1.5 font-normal" type="number" min="0" step="any" value={target.value} onChange={(e) => setTarget({ ...target, value: e.target.value })} /></label>
          {d.model.date && <label className="label">For<select className="field mt-1.5 font-normal" value={target.per} onChange={(e) => setTarget({ ...target, per: e.target.value })}><option value="month">Each month</option><option value="year">Each year</option><option value="all">All dates shown</option></select></label>}
          {d.model.measures.find((m) => m.id === (target.measure || g.measures[0] || info.measures[0]))?.format.style === 'percent' && <p className="text-sm text-soft sm:col-span-3">Write a percentage as a fraction: 0.25 means 25%.</p>}</div>}</div>
    </div>,
    <div key="3" className="space-y-9">
      <div role="radiogroup" aria-labelledby="size"><h2 id="size" className="mb-3 text-lg font-bold">How much should it show?</h2><div className="grid gap-3 sm:grid-cols-3">{SIZES.map(([v, t, n]) => <Choice key={v} on={g.size === v} onClick={() => set({ size: v })} title={t} note={n} />)}</div></div>
      <div role="radiogroup" aria-labelledby="style"><h2 id="style" className="mb-3 text-lg font-bold">Who will read it?</h2><div className="grid gap-3 sm:grid-cols-3">{STYLES.map(([v, t, n]) => <Choice key={v} on={g.style === v} onClick={() => set({ style: v })} title={t} note={n} />)}</div></div>
      <div><button type="button" className="flex items-center gap-2 text-lg font-bold" aria-expanded={more} onClick={() => setMore(!more)}>Chart types you want to see{g.charts.length ? ` (${g.charts.length})` : ''}<ChevronDown size={18} className={`transition-transform ${more ? 'rotate-180' : ''}`} /></button><p className="text-soft">Optional. The charts are chosen for you from your answers.</p>
        {more && <div className="mt-4"><Gallery charts={info.charts.filter((c) => c.id !== 'kpi')} picked={g.charts.length ? g.charts : ['']} onPick={(c) => set({ charts: flip(g.charts, c.id).slice(0, 12) })} /></div>}</div>
      <div className="cells-light rounded-3xl bg-tint p-6"><h2 className="font-bold">What you'll get</h2>
        <p className="mt-1.5 max-w-2xl">{SIZES.find((s) => s[0] === g.size)[2]} led by {main}{g.dimensions.length ? `, compared by ${g.dimensions.join(', ')}` : ''}{goal ? `, with progress towards ${short(+target.value, goal.format)}` : ''}. {g.questions.length ? `It answers: ${g.questions.map(label).filter(Boolean).join(' ')}` : ''}</p></div>
    </div>,
  ];

  return (
    <div className="wrap max-w-5xl pt-8 pb-16 sm:pt-10">
      <h1 ref={top} tabIndex={-1} className="big pb-1 text-4xl break-words outline-none sm:text-6xl">{d.report.goals ? 'Change your answers' : 'What should it show?'}</h1>
      <p className="mt-3 text-soft">{d.name} is clean and ready. {step === 0 && !d.report.goals ? 'Four short steps, and the dashboard is built around your answers.' : ''}</p>
      <ol className="mt-8 grid grid-cols-4 gap-2" aria-label="Steps">{STEPS.map((s, i) => <li key={s}><button type="button" disabled={i > step} aria-current={i === step ? 'step' : undefined} onClick={() => move(i)} className="w-full text-left disabled:cursor-default"><span className="block h-1.5 overflow-hidden rounded-full bg-tint"><span className={`block h-full rounded-full bg-brand transition-transform duration-500 ease-settle origin-left ${i <= step ? '' : 'scale-x-0'}`} /></span><span className={`mt-2 block text-[13px] sm:text-sm ${i === step ? 'font-bold' : 'text-soft'}`}>{s}</span></button></li>)}</ol>
      <div key={step} className="enter mt-10">{pages[step]}</div>
      <div className="mt-10 flex flex-wrap items-center gap-3 border-t border-line pt-6">
        {step > 0 && <button className="btn h-12" onClick={() => move(step - 1)}>Back</button>}
        {step < 3 ? <button className="btn btn-main h-12 px-7" disabled={busy} onClick={next}>{busy ? 'Reading' : 'Continue'}</button> : <button className="btn btn-main h-12 px-7" disabled={busy} onClick={build}>{busy ? 'Building' : 'Build my dashboard'}</button>}
        <button className="link ml-auto text-sm" onClick={() => setSaving(true)}>Download the cleaned data</button>
        <button className="link text-sm" onClick={() => go(`/datasets/${id}`)}>{d.report.goals ? 'Cancel' : 'Skip and use the automatic dashboard'}</button>
      </div>
      {saving && <DownloadData d={d} onClose={() => setSaving(false)} />}
    </div>
  );
}
