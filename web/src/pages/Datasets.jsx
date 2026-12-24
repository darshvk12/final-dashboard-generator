import { Link2, Trash2, Upload } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { toast } from 'sonner';
import { api } from '../api';
import Cells from '../Cells';
import { Mini } from '../charts';
import { quiet } from '../motion';
import { Loading, Modal, Problem, useUser } from '../ui';

/** The file going through the machine. `result` arrives when the server is done; then the sheet turns into the chart. */
function Working({ name, result, onDone }) {
  const t0 = useRef(null); const done = useRef(null);
  const where = (t) => {
    t0.current ??= t;
    const x = t - t0.current;
    // Until the server answers it only gathers and scans, so it never claims to be finished early.
    const waiting = x < 1.6 ? x / 1.6 : 1 + 0.45 * (1 - Math.cos((x - 1.6) * 0.9));
    if (!result) return waiting;
    done.current ??= { t, p: waiting };
    const y = t - done.current.t;
    return y < 1.2 ? done.current.p + (2 - done.current.p) * Math.max(0, y / 1.2) : Math.min(4, 2 + (y - 1.2) * 0.95);
  };
  const leave = useRef(onDone);
  useEffect(() => { leave.current = onDone; });
  useEffect(() => { if (!result) return undefined; const id = setTimeout(() => leave.current(), quiet() ? 600 : 3900); return () => clearTimeout(id); }, [result]);
  useEffect(() => { document.body.style.overflow = 'hidden'; return () => { document.body.style.overflow = ''; }; }, []);
  return (
    <div className="fixed inset-0 z-50" role="status">
      <Cells where={where} className="absolute inset-0" />
      <div className="picked absolute bottom-[8%] left-[5%] max-w-[88vw] p-6 sm:p-8">
        <p className="big text-3xl sm:text-5xl">{result ? `${result.fixes.toLocaleString('en-US')} fixes made` : 'Sorting it out'}</p>
        <p className="mt-3 text-soft">{result ? `${result.name} is clean. Next, what do you need it for?` : `Correcting ${name}. Large files can take a minute.`}</p>
      </div>
    </div>
  );
}

export default function Datasets() {
  const { user, refresh } = useUser();
  const go = useNavigate();
  const input = useRef(null);
  const [list, setList] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const [result, setResult] = useState(null);
  const [over, setOver] = useState(false);
  const [removing, setRemoving] = useState(null);
  const load = useCallback(() => { setError(''); api('/datasets').then(setList, (e) => setError(e.message)); }, []);
  useEffect(load, [load]);

  const send = async (path, body, name) => {
    setResult(null); setBusy(name);
    try { setResult(await api(path, { method: 'POST', body })); } catch (e) { toast.error(e.message, { duration: 8000 }); setBusy(''); }
  };
  const pick = (file) => { if (!file || busy) return; const f = new FormData(); f.append('file', file); send('/datasets', f, file.name); };
  const remove = async () => {
    const d = removing;
    setRemoving(null);
    try { await api(`/datasets/${d.id}`, { method: 'DELETE' }); setList((l) => l.filter((x) => x.id !== d.id)); refresh(); toast.success(`Deleted ${d.name}`); } catch (e) { toast.error(e.message); }
  };

  const n = (v) => v.toLocaleString('en-US');
  const first = list?.length === 0;
  return (
    <>
      {busy && <Working name={busy} result={result} onDone={() => { refresh(); go(`/datasets/${result.id}/start`); }} />}
      <div className="wrap pt-6 sm:pt-8">
        <div onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOver(false); }} onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files[0]); }}
          className="relative flex min-h-[26rem] items-end overflow-clip rounded-3xl p-4 sm:min-h-[30rem] sm:p-8">
          {!busy && <Cells where={() => (over ? 1 : 0)} className="absolute inset-0" />}
          <div className="picked max-w-xl p-6 sm:p-8">
            <h1 className="big text-4xl sm:text-5xl">{over ? 'Let go' : first ? 'Start with a file' : 'Drop in a file'}</h1>
            <p className="mt-3 text-soft">CSV or Excel, up to {n(user.limits.rows)} rows. One table per file, with column headers.</p>
            <div className="mt-6 flex flex-wrap gap-3"><button className="btn btn-main h-12 px-6" onClick={() => input.current.click()}><Upload size={17} />Choose file</button><button className="btn h-12" onClick={() => send('/datasets/sample', undefined, 'the sample file')}>Use sample data</button></div>
            <input ref={input} type="file" accept=".csv,.tsv,.txt,.xlsx,.xlsm" className="hidden" aria-label="Choose file" onChange={(e) => { pick(e.target.files[0]); e.target.value = ''; }} />
          </div>
        </div>

        {error ? <Problem retry={load}>{error}</Problem> : !list ? <Loading /> : first ? (
          <ol className="mt-14 grid gap-8 md:grid-cols-3">{[['Your file is corrected', 'Dates, currencies, spelling, repeats and total lines. Each change is listed with what was there before.'], ['You say what you need', 'A few short questions, and the dashboard is built around your answers. Change anything you like.'], ['You take it further', 'Ask questions in plain words, copy the DAX, or share the result.']].map(([t, x], i) => <li key={t} className="flex gap-4"><span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-marker font-bold">{i + 1}</span><div><h2 className="text-lg font-bold">{t}</h2><p className="mt-1 text-soft">{x}</p></div></li>)}</ol>
        ) : (
          <><h2 className="big mt-14 mb-6 text-4xl">Your datasets</h2><ul className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
            {list.map((d, i) => (
              <li key={d.id} style={{ '--i': i }} className="enter panel group relative flex flex-col overflow-hidden rounded-3xl transition duration-500 ease-settle hover:-translate-y-1.5 hover:shadow-sheet">
                <div className="cells-light flex h-40 items-end bg-tint"><Mini preview={d.preview} className="h-32 w-full origin-bottom transition-transform duration-700 ease-settle group-hover:scale-y-110" /></div>
                <div className="flex flex-1 flex-col p-5">
                  <div className="flex items-start justify-between gap-2"><Link to={`/datasets/${d.id}`} className="min-w-0 text-lg font-bold after:absolute after:inset-0 group-hover:text-brand"><span className="block truncate">{d.name}</span></Link><button className="icon-btn relative z-10 -mt-0.5 -mr-1.5 shrink-0" aria-label={`Delete ${d.name}`} onClick={() => setRemoving(d)}><Trash2 size={17} /></button></div>
                  {d.headline && <p className="mt-1 text-sm">{d.headline}</p>}
                  <p className="mt-auto flex flex-wrap items-center gap-x-3 gap-y-1.5 pt-4 text-[13px] text-soft"><span>{n(d.rows)} rows</span><span>{d.charts} charts</span>{d.fixes > 0 && <span className="rounded bg-mint px-1.5 py-0.5 font-semibold text-good">{n(d.fixes)} fixes</span>}{d.shared && <span className="flex items-center gap-1"><Link2 size={13} />Shared</span>}</p>
                </div>
              </li>
            ))}
          </ul></>
        )}
      </div>
      {removing && <Modal title={`Delete ${removing.name}?`} onClose={() => setRemoving(null)}><p className="text-sm">The file, its cleaned data and its dashboard are deleted for good. Shared links stop working.</p><div className="mt-6 flex justify-end gap-3"><button className="btn" onClick={() => setRemoving(null)}>Keep it</button><button className="btn btn-danger" onClick={remove}>Delete dataset</button></div></Modal>}
    </>
  );
}
