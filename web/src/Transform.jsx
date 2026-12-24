import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { Dax } from './ui';

/* The product in one picture: a messy sheet is corrected, then its own cells slide together into the chart.
   The file and its results are checked against the real engine in server/tests/test_engine.py. */
const ROWS = [
  { date: ['25/01/2024', '25 Jan 2024'], region: ['North'], sales: ['$1,240.00', '1,240'], v: 1240, r: 'North' },
  { date: ['26/01/2024', '26 Jan 2024'], region: ['South'], sales: ['985.5'], v: 985.5, r: 'South' },
  { date: ['26/01/2024', '26 Jan 2024'], region: ['South'], sales: ['985.5'], gone: 'Repeated row' },
  { date: ['26/01/2024', '26 Jan 2024'], region: ['NORTH', 'North'], sales: ['$640', '640'], v: 640, r: 'North' },
  { date: ['28/01/2024', '28 Jan 2024'], region: ['West'], sales: ['$1,815.00', '1,815'], v: 1815, r: 'West' },
  { date: ['29/01/2024', '29 Jan 2024'], region: ['East'], sales: ['1,320'], v: 1320, r: 'East' },
  { date: ['31/01/2024', '31 Jan 2024'], region: ['SOUTH', 'South'], sales: ['760'], v: 760, r: 'South' },
  { date: ['Total'], region: [''], sales: ['$7,746.00'], gone: 'Total line' },
];
const BARS = [['North', 1880, '$1,880'], ['West', 1815, '$1,815'], ['South', 1745.5, '$1,745.50'], ['East', 1320, '$1,320']];
const STEPS = ['Your file', 'Cleaned', 'Dashboard', 'DAX'];
const HOLD = [1500, 3000, 3200];
const DAX = "Total Sales =\nSUM ( 'Data'[Sales] )";
const HEAD = 40;
const ROW = 40;

const media = (q) => () => window.matchMedia(q).matches;
const watch = (q) => (f) => { const m = window.matchMedia(q); m.addEventListener('change', f); return () => m.removeEventListener('change', f); };
const NARROW = '(max-width: 639px)';
const narrowNow = media(NARROW);
const narrowWatch = watch(NARROW);
const still = media('(prefers-reduced-motion: reduce)');

export default function Transform({ className = '' }) {
  const [quiet] = useState(still);
  const [step, setStep] = useState(quiet ? 2 : 0);
  const [auto, setAuto] = useState(!quiet);
  const [seen, setSeen] = useState(false);
  const [done, setDone] = useState(0); // rows corrected so far
  const box = useRef(null);
  const narrow = useSyncExternalStore(narrowWatch, narrowNow);

  useEffect(() => {
    const o = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setSeen(true); o.disconnect(); } }, { threshold: 0.35 });
    o.observe(box.current);
    return () => o.disconnect();
  }, []);
  useEffect(() => {
    if (!auto || !seen || step >= HOLD.length) return undefined;
    const t = setTimeout(() => setStep(step + 1), HOLD[step]);
    return () => clearTimeout(t);
  }, [auto, seen, step]);
  useEffect(() => {
    if (step !== 1 || quiet) { setDone(step ? ROWS.length : 0); return undefined; }
    setDone(0);
    const t = setInterval(() => setDone((n) => { if (n >= ROWS.length) clearInterval(t); return n + 1; }), 150);
    return () => clearInterval(t);
  }, [step, quiet]);

  const chart = step >= 2;
  const fixed = (i) => step > 1 || (step === 1 && done > i);
  // Chart geometry, in % of the width and px of the height.
  const [left, scale, top, gap, tall] = narrow ? [19, 58 / 1880, 10, 46, 32] : [12, 34 / 1880, 26, 80, 48];
  const place = ROWS.map((r, i) => {
    if (r.gone) return null;
    const bar = BARS.findIndex((b) => b[0] === r.r);
    const before = ROWS.slice(0, i).filter((x) => x.r === r.r).reduce((s, x) => s + x.v, 0);
    return { bar, x: left + before * scale, w: r.v * scale, y: top + bar * gap, lead: before === 0 };
  });
  const move = quiet ? '' : 'transition-all duration-700 ease-settle';
  const cell = (pair, ok) => (pair[1] && ok ? <><del className="was mr-1.5 hidden text-[13px] md:inline">{pair[0]}</del><ins className="now">{pair[1]}</ins></> : pair[0]);

  return (
    <div ref={box} className={`overflow-hidden rounded-2xl bg-white text-ink shadow-sheet ${className}`}>
      <div role="group" aria-label="See each step" className="grid grid-cols-4 bg-tint text-[13px] font-semibold sm:text-sm">
        {STEPS.map((s, i) => <button key={s} aria-pressed={step === i} onClick={() => { setAuto(false); setStep(i); }} className={`h-11 px-1 transition-colors focus-visible:-outline-offset-2 ${step === i ? 'rounded-t-lg bg-white text-brand' : 'text-soft hover:text-ink'}`}>{s}</button>)}
      </div>
      <p className="sr-only">Example: a sheet of eight sales rows with mixed formats, one repeated row and a total line becomes six clean rows, a chart of sales by region and a DAX measure. Total sales: $6,760.50.</p>
      <div aria-hidden="true" className="relative mx-4 mt-3 text-sm sm:mx-6" style={{ height: HEAD + ROW * ROWS.length }}>
        {['Date', 'Region', 'Sales'].map((h, i) => <span key={h} className={`absolute top-2.5 font-semibold ${move} ${chart ? 'opacity-0' : ''} ${i === 2 ? 'right-1' : ''}`} style={i < 2 ? { left: `${[0, 42][i]}%` } : undefined}>{h}</span>)}
        {ROWS.map((r, i) => <span key={i} className={`absolute inset-x-0 h-px bg-line ${move} ${chart ? 'opacity-0' : ''}`} style={{ top: HEAD + i * ROW }} />)}
        {step === 1 && done <= ROWS.length && <span className="absolute inset-x-0 h-10 bg-marker/45 transition-[top] duration-150" style={{ top: HEAD + Math.min(done, ROWS.length - 1) * ROW }} />}
        {ROWS.map((r, i) => {
          const p = place[i];
          const y = HEAD + i * ROW;
          const out = r.gone && fixed(i);
          const drop = out ? 'text-bad line-through decoration-bad/60' : '';
          return (
            <div key={i}>
              <span className={`absolute flex h-10 items-center whitespace-nowrap ${move} ${drop} ${chart ? 'opacity-0' : ''}`} style={{ top: y, left: 0 }}>{cell(r.date, fixed(i) && !r.gone)}</span>
              {out && !chart && <span className="absolute flex h-10 items-center text-[13px] font-semibold text-bad" style={{ top: y, left: narrow ? '58%' : '62%' }}>{narrow ? 'Removed' : `${r.gone} removed`}</span>}
              <span className={`absolute flex h-10 items-center whitespace-nowrap ${move} ${drop} ${chart && !p?.lead ? 'opacity-0' : ''} ${chart ? 'font-semibold' : ''}`}
                style={chart && p ? { top: p.y + tall / 2 - 20, left: 0 } : { top: y, left: '42%' }}>{chart ? r.r : cell(r.region, fixed(i))}</span>
              <span className={`absolute flex items-center justify-end overflow-hidden whitespace-nowrap ${move} ${drop} ${chart && !p ? 'opacity-0' : ''} ${chart && p ? 'rounded-md bg-brand ring-1 ring-white' : ''}`}
                style={{ transitionDelay: chart && !quiet ? `${i * 45}ms` : '0ms', ...(chart && p ? { left: `${p.x}%`, width: `${p.w}%`, top: p.y, height: tall } : { left: '64%', width: '36%', top: y, height: ROW }) }}>
                <span className={`${chart ? 'opacity-0' : ''} ${out && !chart ? 'pl-2' : ''} transition-opacity`}>{cell(r.sales, fixed(i))}</span></span>
            </div>
          );
        })}
        {BARS.map(([n, v, t], i) => <span key={n} className={`absolute flex items-center font-semibold ${move} ${chart ? '' : 'opacity-0'}`} style={{ left: `calc(${left + v * scale}% + 8px)`, top: top + i * gap, height: tall, transitionDelay: chart && !quiet ? '550ms' : '0ms' }}>{t}</span>)}
        <div className={`absolute ${move} ${step === 2 ? '' : 'pointer-events-none translate-y-3 opacity-0'} ${narrow ? 'inset-x-0 top-[212px]' : 'top-[26px] right-0 w-[32%]'}`}>
          <p className="text-soft">Total Sales</p><p className="text-3xl font-bold tracking-tight">$6,760.50</p>
          <p className="mt-4 text-soft">Best region</p><p className="text-lg font-bold">North, 28%</p>
          <p className="mt-4 hidden text-soft sm:block">Orders</p><p className="hidden text-lg font-bold sm:block">6</p>
        </div>
        <div className={`absolute ${move} ${step === 3 ? '' : 'pointer-events-none translate-y-3 opacity-0'} ${narrow ? 'inset-x-0 top-[206px]' : 'top-[26px] right-0 w-[36%]'}`}>
          <div className="overflow-hidden rounded-xl bg-night p-4 font-mono text-[13px] leading-relaxed text-white"><pre className="whitespace-pre-wrap"><Dax text={DAX} dark /></pre></div>
          <p className="mt-3 text-soft">In Power BI</p><p className="text-2xl font-bold tracking-tight">$6,760.50</p>
        </div>
      </div>
      <div className="flex min-h-15 flex-wrap items-center justify-between gap-x-4 border-t border-line px-4 py-3 text-sm sm:px-6" aria-hidden="true">
        <span className="text-soft">{step === 0 ? 'Added up as it is' : step === 1 ? 'Added up after cleaning' : 'Same total, every step'}</span>
        <span className={`rounded px-2 py-0.5 text-lg font-bold ${step === 0 ? 'bg-rose text-bad' : 'bg-marker'}`}>{step === 0 ? '$15,492.00' : '$6,760.50'}</span>
      </div>
    </div>
  );
}
