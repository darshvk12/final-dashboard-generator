import { Check, FileInput, Share2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import Cells from '../Cells';
import { clamp, useScroll } from '../motion';
import Transform from '../Transform';
import { Code, Footer, Header, useUser } from '../ui';

// Everything below is what the app really produces for the sample file (server/samples/sample_sales.csv).
const LOG = [['$560.81', '560.81', '1,277 amounts'], ['NORTH', 'North', '100 labels'], ['(empty)', 'Unknown', '86 gaps'], ['4,218 rows', '4,200 rows', '18 repeats']];
const ASKED = [
  { q: 'Which region sells the most?', read: 'Total Sales by Region', rows: [['North', 411.3, '$411.3K'], ['South', 267, '$267K'], ['East', 235, '$235K'], ['West', 158.2, '$158.2K']] },
  { q: 'Profit margin by category', read: 'Profit Margin % by Category', rows: [['Stationery', 56.9, '56.9%'], ['Home', 42.7, '42.7%'], ['Electronics', 33.9, '33.9%'], ['Furniture', 16.4, '16.4%']] },
  { q: 'Top 4 products by sales', read: 'Total Sales by Product, top 4', rows: [['Standing Desk', 426.8, '$426.8K'], ['Bookshelf', 200.7, '$200.7K'], ['Office Chair', 174.2, '$174.2K'], ['Monitor Arm', 92.6, '$92.6K']] },
];

export function Plans({ current, onPick, busy }) {
  const [info, setInfo] = useState(null);
  useEffect(() => { api('/billing/plans').then(setInfo, () => setInfo({ plans: [] })); }, []);
  if (!info) return <div className="h-96" />;
  return (
    <div className="grid items-stretch gap-4 lg:grid-cols-3 lg:gap-5">
      {info.plans.map((p) => {
        const star = p.id === 'pro';
        return (
          <section key={p.id} className={`flex flex-col rounded-3xl p-7 transition-transform duration-500 ease-settle hover:-translate-y-2 sm:p-8 ${star ? 'on-deep cells bg-deep text-white shadow-sheet' : 'bg-white ring-1 ring-line'}`}>
            <h3 className="text-xl font-bold">{p.name}</h3>
            <p className="mt-6"><span className="big text-7xl">{p.price}</span> <span className={`text-sm ${star ? 'text-lilac' : 'text-soft'}`}>per month</span></p>
            <ul className="my-8 space-y-3 text-[15px]">
              {[`${p.datasets} datasets of up to ${p.rows.toLocaleString('en-US')} rows`, `${p.asks.toLocaleString('en-US')} questions a month`, 'Cleaning, dashboards and DAX measures', p.powerbi && 'Power BI project export', p.sharing && 'Share dashboards by link'].filter(Boolean)
                .map((t) => <li key={t} className="flex gap-2.5"><Check size={19} className={`shrink-0 ${star ? 'text-fresh' : 'text-brand'}`} />{t}</li>)}
            </ul>
            <div className="mt-auto">
              {!onPick ? <Link className={`btn h-12 w-full ${star ? 'btn-marker' : ''}`} to="/signup">{p.id === 'free' ? 'Start free' : `Start with ${p.name}`}</Link>
                : current === p.id ? <p className={`flex h-12 items-center gap-2 text-sm font-semibold ${star ? 'text-fresh' : 'text-good'}`}><Check size={18} />Your current plan</p>
                : p.id !== 'free' && <button className={`btn h-12 w-full ${star ? 'btn-marker' : ''}`} disabled={busy || !info.enabled} onClick={() => onPick(p.id)}>{info.enabled ? `Switch to ${p.name}` : 'Payments not set up yet'}</button>}
            </div>
          </section>
        );
      })}
    </div>
  );
}

function Asked() {
  const [n, setN] = useState(0);
  const a = ASKED[n];
  const top = a.rows[0][1];
  return (
    <div className="rounded-3xl bg-white p-5 shadow-sheet sm:p-7">
      <div className="flex flex-wrap gap-2" role="group" aria-label="Example questions">{ASKED.map((x, i) => <button key={x.q} aria-pressed={i === n} onClick={() => setN(i)} className={`rounded-full px-4 py-2 text-left text-sm font-semibold transition-colors ${i === n ? 'bg-brand text-white' : 'bg-tint text-brand hover:bg-lilac'}`}>{x.q}</button>)}</div>
      <p className="mt-6 text-sm text-soft">Read as</p>
      <p className="text-xl font-bold">{a.read}</p>
      <div className="mt-5 space-y-3">{a.rows.map(([l, v, t], i) => <div key={i} className="grid grid-cols-[6.5rem_1fr] items-center gap-3 text-sm sm:grid-cols-[7.5rem_1fr]"><span>{l}</span><div className="flex items-center gap-2.5"><span className="h-10 rounded-lg bg-brand transition-[width] duration-1000 ease-settle" style={{ width: `${(v / top) * 74}%`, transitionDelay: `${i * 70}ms` }} /><span className="font-semibold tabular-nums">{t}</span></div></div>)}</div>
    </div>
  );
}

const wobble = (i) => ({ '--r': `${((i * 47) % 29) - 14}`, '--y': `${(((i * 31) % 19) - 9) / 55}` });
/** A line whose letters are out of place until the sheet is in order. */
const Loose = ({ text, from }) => text.split(' ').map((w, k, all) => {
  const start = from + all.slice(0, k).join(' ').length;
  return <span key={k} className="inline-block whitespace-nowrap">{[...w].map((c, i) => <span key={i} className="loose" style={wobble(start + i)}>{c}</span>)}{k < all.length - 1 ? '\u00a0' : ''}</span>;
});

// Where on the scroll each step of the scene starts and is reached; it rests in between so there is time to read.
const PATH = [[0.03, 0], [0.24, 1], [0.32, 1], [0.54, 2], [0.59, 2], [0.76, 3], [0.8, 3], [0.94, 4], [1, 4]];
const stepAt = (s) => { if (s <= PATH[0][0]) return 0; const i = PATH.findIndex(([at]) => s <= at); const [a, b] = [PATH[i - 1], PATH[i]]; return a[1] + (b[1] - a[1]) * ((s - a[0]) / (b[0] - a[0])); };
const show = (p, a, b, fade = 0.12) => clamp((p - a) / fade) * clamp((b - p) / fade);
const CATS = [['Furniture', '#004a33'], ['Electronics', '#ffd140'], ['Home', '#4070e0'], ['Stationery', '#ff6138']];

function Story({ start }) {
  const track = useRef(null);
  const at = useRef({});
  const keep = (k) => (el) => { at.current[k] = el; };
  const where = () => { const r = track.current?.getBoundingClientRect(); return r ? stepAt(clamp(-r.top / (r.height - window.innerHeight))) : 0; };
  const follow = ({ p, rect }) => {
    const e = at.current;
    if (!e.hero) return;
    const put = (el, on, lift = 40) => { el.style.opacity = on; el.style.transform = `translateY(${(1 - on) * lift}px)`; el.style.visibility = on < 0.02 ? 'hidden' : 'visible'; };
    e.hero.style.setProperty('--mess', clamp(1 - p / 0.42).toFixed(3));
    put(e.hero, clamp((0.72 - p) / 0.2), -80);
    put(e.sheet, show(p, 0.8, 1.12)); put(e.fix, show(p, 1.18, 2.12)); put(e.rise, show(p, 2.62, 3.14)); put(e.board, clamp((p - 3.72) / 0.25), 0);
    e.count.textContent = Math.round(1481 * clamp((p - 1.02) / 0.86)).toLocaleString('en-US');
    e.big.textContent = `$${(1.0715 * clamp((p - 3.55) / 0.42)).toFixed(2)}M`;
    if (rect) { e.axis.style.left = `${rect.l}px`; e.axis.style.width = `${rect.r - rect.l}px`; e.axis.style.top = `${rect.base}px`; }
  };
  return (
    <section ref={track} className="relative h-[560svh] lg:h-[680vh]" aria-label="How DashGen works">
      <div className="sticky top-0 h-svh overflow-clip">
        <Cells where={where} onFrame={follow} className="absolute inset-0" />
        <div ref={keep('hero')} className="wrap absolute inset-x-0 top-0 flex h-full flex-col justify-center pt-16">
          <h1 aria-label="Your spreadsheet is a mess." className="big text-[12.4vw] lg:text-[min(9.6vw,18vh)]"><span aria-hidden="true"><span className="block"><Loose text="Your" from={0} /></span><span className="block"><Loose text="spreadsheet" from={5} /></span><span className="block"><Loose text="is a mess." from={17} /></span></span></h1>
          <div className="picked mt-10 flex w-fit flex-wrap items-center gap-x-8 gap-y-4 p-5 sm:p-6"><p className="max-w-sm text-lg font-semibold">Drop it in. DashGen corrects it, charts it and writes the DAX for Power BI.</p>{start}</div>
          <p className="absolute bottom-6 rounded-full bg-ink px-4 py-2 text-sm font-semibold text-white max-sm:bottom-4 motion-safe:animate-[nudge_1.8s_ease-in-out_infinite]">Scroll to sort it out</p>
        </div>
        <div ref={keep('sheet')} className="picked invisible absolute bottom-[12%] left-[5%] max-w-[86vw] p-6 sm:p-9 lg:max-w-3xl"><h2 className="big text-[8.4vw] sm:text-6xl">Every value finds its cell</h2></div>
        <div ref={keep('fix')} className="picked invisible absolute right-[6%] bottom-[12%] max-w-[86vw] p-6 sm:p-9 lg:max-w-2xl">
          <h2 className="big text-[8.4vw] sm:text-6xl">Then the wrong ones get fixed</h2>
          <p className="mt-5 flex items-baseline gap-3 text-soft"><b ref={keep('count')} className="big min-w-[3.4ch] text-4xl text-brand tabular-nums">0</b> fixes in our sample file</p>
        </div>
        <div ref={keep('rise')} className="picked invisible absolute left-[5%] max-w-[86vw] max-lg:bottom-[12%] lg:top-[14%] p-6 sm:p-9 lg:max-w-2xl"><h2 className="big text-[8.4vw] sm:text-6xl">Rows stand up and become answers</h2><p className="mt-4 text-soft">Each block is a slice of real sales. Two years, four categories.</p></div>
        <div ref={keep('board')} className="invisible absolute inset-0">
          <div className="wrap flex flex-wrap items-end justify-between gap-x-10 gap-y-4 pt-[max(6rem,11vh)]">
            <h2 className="big max-w-xl text-[9vw] sm:text-6xl">Dashboard ready</h2>
            <dl className="flex gap-6 sm:gap-10">{[['Total Sales', <span key="s" ref={keep('big')}>$1.07M</span>], ['Profit Margin', '21.7%'], ['Orders', '2,100']].map(([k, v]) => <div key={k}><dt className="text-sm font-semibold text-soft">{k}</dt><dd className="big mt-1 text-2xl tabular-nums sm:text-4xl">{v}</dd></div>)}</dl>
          </div>
          <div ref={keep('axis')} className="absolute border-t-2 border-ink pt-3 text-sm font-semibold">
            <p className="flex justify-between"><span>Jan 2023</span><span className="max-sm:hidden">Total Sales by month and Category</span><span>Dec 2024</span></p>
            <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1">{CATS.map(([n, c]) => <li key={n} className="flex items-center gap-2"><span className="size-3" style={{ background: c }} />{n}</li>)}</ul>
          </div>
        </div>
      </div>
    </section>
  );
}

/** Words fill with ink as they are scrolled past. */
function Fill({ children, className }) {
  const ref = useScroll((s, el) => { const w = el.children; for (let i = 0; i < w.length; i++) w[i].style.opacity = 0.16 + 0.84 * clamp(s * (w.length + 2) - i, 0, 1); }, 0.85, 0.5);
  return <h2 ref={ref} className={className}>{children.split(' ').map((w, i) => <span key={i}>{w} </span>)}</h2>;
}

const SCENES = 'relative flex w-full shrink-0 flex-col justify-center overflow-clip px-4 py-20 sm:px-8 lg:h-svh lg:w-[88vw] lg:px-[6vw] lg:py-24';

function Strip() {
  const track = useRef(null);
  const ref = useScroll((s) => { const t = track.current; t.style.transform = window.innerWidth >= 1024 ? `translate3d(${-s * (t.scrollWidth - window.innerWidth)}px,0,0)` : ''; });
  // Keyboard users: bring the panel with the focused control into view.
  const focus = (e) => { if (window.innerWidth < 1024) return; const i = [...track.current.children].findIndex((c) => c.contains(e.target)); const r = ref.current.getBoundingClientRect(); if (e.target.matches(':focus-visible')) window.scrollTo({ top: window.scrollY + r.top + (i / 2) * (r.height - window.innerHeight) }); };
  return (
    <section ref={ref} className="lg:h-[340vh]" onFocus={focus}>
      <div className="lg:sticky lg:top-0 lg:h-svh lg:overflow-clip">
        <div ref={track} className="flex flex-col will-change-transform lg:w-max lg:flex-row">
          <div className={`${SCENES} bg-marker`}>
            <h2 className="big text-[11vw] lg:text-[6.4vw]">It shows its work</h2>
            <ul className="mt-10 lg:mt-[6vh]">{LOG.map(([a, b, t]) => <li key={a} className="grid grid-cols-[1fr_1fr] items-baseline gap-x-6 border-t-2 border-ink/20 py-3 sm:grid-cols-[1.2fr_1.2fr_.7fr] lg:py-[1.6vh]"><del className="big text-[6vw] text-ink/55 decoration-4 lg:text-[3.1vw]">{a}</del><ins className="big text-[6vw] no-underline lg:text-[3.1vw]">{b}</ins><span className="font-semibold max-sm:col-span-2">{t}</span></li>)}</ul>
            <p className="mt-6 max-w-xl text-lg font-semibold">Unusual values are pointed out, never altered. Empty numbers stay empty.</p>
          </div>
          <div className={`${SCENES} bg-fresh`}><div className="grid items-center gap-10 lg:grid-cols-2 lg:gap-[5vw]"><div><h2 className="big text-[11vw] lg:text-[5.4vw]">Ask it like a colleague</h2><p className="mt-6 max-w-md text-lg font-semibold">Type a question, get the chart. It tells you how it understood you. Keep the good answers.</p></div><Asked /></div></div>
          <div className={`${SCENES} on-deep cells bg-night text-white lg:w-screen`}>
            <div className="grid items-center gap-10 lg:grid-cols-2 lg:gap-[5vw]">
              <div><h2 className="big text-[11vw] lg:text-[5.4vw]">Take it all to Power BI</h2>
                <ul className="mt-8 max-w-lg space-y-4 text-lg"><li className="flex gap-3"><FileInput className="mt-1 shrink-0 text-marker" size={22} /><span><b>One project file</b> with cleaned data, a date table, measures and a report page</span></li><li className="flex gap-3"><Share2 className="mt-1 shrink-0 text-marker" size={22} /><span><b>Or just a link</b> that opens the live dashboard for anyone you choose</span></li></ul></div>
              <div className="space-y-4 [&_pre]:text-base [&_pre]:ring-1 [&_pre]:ring-white/20"><Code dark>{"Total Sales =\nSUM ( 'Data'[Sales] )"}</Code><Code dark>{'Profit Margin % =\nDIVIDE ( [Total Profit], [Total Sales] )'}</Code><Code dark>{"Order Count =\nDISTINCTCOUNTNOBLANK ( 'Data'[Order ID] )"}</Code></div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

function Closing({ start }) {
  const s = useRef(0);
  const ref = useScroll((x) => { s.current = x; }, 1, 1);
  return (
    <section ref={ref} className="relative flex min-h-svh items-center overflow-clip">
      <Cells where={() => s.current * 0.62} className="absolute inset-0" />
      <div className="wrap relative"><h2 className="big text-[13vw] lg:text-[9.6vw]">Your file<br />is next</h2><div className="mt-10">{start}</div></div>
    </section>
  );
}

export default function Landing() {
  const { user } = useUser();
  const start = <Link className="btn btn-ink h-14 px-8 text-base" to={user ? '/datasets' : '/signup'}>{user ? 'Open your datasets' : 'Upload your first file'}</Link>;
  return (
    <>
      <Header floating />
      <main>
        <Story start={start} />
        <section className="bg-white py-24 lg:py-40">
          <div className="wrap"><Fill className="big max-w-6xl text-[11vw] lg:text-[7vw]">Nothing changes behind your back.</Fill>
            <p className="mt-10 max-w-xl text-lg text-soft lg:text-xl">Eight rows, four problems. Added up as they are, they say $15,492. The truth is $6,760.50. Step through it yourself.</p>
            <Transform className="grow mx-auto mt-14 max-w-4xl" /></div>
        </section>
        <Strip />
        <section id="pricing" className="scroll-mt-10 bg-wash py-24 lg:py-36"><div className="wrap"><Fill className="big mb-16 text-[11vw] lg:text-[6vw]">Start free. Pay when you need more.</Fill><Plans /></div></section>
        <Closing start={start} />
      </main>
      <Footer />
    </>
  );
}
