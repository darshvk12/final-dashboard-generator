import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { flushSync } from 'react-dom';

let printing = false;
const onPrint = (tell) => { const on = () => { printing = true; flushSync(tell); }; const off = () => { printing = false; tell(); }; window.addEventListener('beforeprint', on); window.addEventListener('afterprint', off); return () => { window.removeEventListener('beforeprint', on); window.removeEventListener('afterprint', off); }; };
/** True while the page is being printed. Charts redraw without animation, so paper never catches one half-drawn. */
export const usePrinting = () => useSyncExternalStore(onPrint, () => printing);
export const quiet = () => printing || window.matchMedia('(prefers-reduced-motion: reduce)').matches;
export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));

/** Calls `fn(progress, element)` as the element scrolls: 0 when its top reaches `from` of the window, 1 when its bottom reaches `to`. */
export function useScroll(fn, from = 0, to = 1) {
  const ref = useRef(null);
  const call = useRef(fn);
  useEffect(() => { call.current = fn; });
  useEffect(() => {
    let raf = 0;
    const run = () => { raf = 0; const el = ref.current; if (!el) return; const r = el.getBoundingClientRect(); const h = window.innerHeight; const run2 = r.height + (from - to) * h; call.current(clamp((from * h - r.top) / Math.max(1, run2)), el); };
    const ask = () => { raf ||= requestAnimationFrame(run); };
    run();
    window.addEventListener('scroll', ask, { passive: true }); window.addEventListener('resize', ask);
    return () => { cancelAnimationFrame(raf); window.removeEventListener('scroll', ask); window.removeEventListener('resize', ask); };
  }, [from, to]);
  return ref;
}

/** Counts to a value, starting from the one before it. */
export function CountUp({ value, format }) {
  const [shown, setShown] = useState(() => (quiet() || typeof value !== 'number' ? value : 0));
  const at = useRef(typeof value === 'number' && !quiet() ? 0 : value);
  useEffect(() => {
    if (typeof value !== 'number' || quiet()) { at.current = value; setShown(value); return undefined; }
    const from = at.current || 0; const t0 = performance.now(); let raf;
    const step = (t) => { const k = clamp((t - t0) / 1100); const v = k === 1 ? value : from + (value - from) * (1 - (1 - k) ** 4); at.current = v; setShown(v); if (k < 1) raf = requestAnimationFrame(step); };
    raf = requestAnimationFrame(step);
    const end = setTimeout(() => { at.current = value; setShown(value); }, 1300); // also when the tab is in the background
    return () => { cancelAnimationFrame(raf); clearTimeout(end); };
  }, [value]);
  return format(shown);
}
