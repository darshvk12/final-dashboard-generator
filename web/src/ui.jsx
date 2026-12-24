import { Check, Copy, X } from 'lucide-react';
import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { toast } from 'sonner';
import { api } from './api';

const UserContext = createContext(null);
export const useUser = () => useContext(UserContext);

export function UserProvider({ children }) {
  const [user, setUser] = useState(undefined); // undefined: still checking
  const refresh = useCallback(() => api('/auth/me').then(setUser, () => setUser(null)), []);
  useEffect(() => {
    refresh();
    const out = () => setUser(null);
    window.addEventListener('signed-out', out);
    return () => window.removeEventListener('signed-out', out);
  }, [refresh]);
  return <UserContext value={{ user, setUser, refresh }}>{children}</UserContext>;
}

export const Logo = ({ to = '/', onDeep }) => (
  <Link to={to} className={`flex items-center shrink-0 gap-2 whitespace-nowrap text-base sm:text-lg font-bold ${onDeep ? 'text-white' : ''}`}><img src="/icon.svg" alt="" className="size-7" />DashGen AI</Link>
);

export function useSignOut() {
  const { setUser } = useUser();
  return async () => { try { await api('/auth/logout', { method: 'POST' }); setUser(null); } catch (e) { toast.error(e.message); } };
}

export function Header({ floating }) {
  const { user } = useUser();
  const leave = useSignOut();
  return (
    <header className={`no-print ${floating ? 'pointer-events-none fixed inset-x-0 top-3 z-40 px-3 sm:top-5' : 'border-b border-line bg-white'}`}>
      <div className={floating ? 'pointer-events-auto mx-auto flex h-14 max-w-3xl items-center justify-between gap-4 rounded-full bg-white pr-2.5 pl-4 shadow-sheet' : 'wrap flex h-16 items-center justify-between gap-4'}>
        <Logo to={user ? '/datasets' : '/'} />
        <nav className="flex items-center gap-3 text-[13px] font-semibold sm:gap-6 sm:text-sm">
          {user ? <><Link className="hover:text-brand" to="/datasets">Datasets</Link><Link className={`hover:text-brand ${floating ? 'max-sm:hidden' : ''}`} to="/account">Account</Link><button className="mr-3 whitespace-nowrap text-soft hover:text-ink" onClick={leave}>Sign out</button></>
            : <><a className="hidden hover:text-brand sm:inline" href="/#pricing">Pricing</a><Link className="hover:text-brand" to="/login">Sign in</Link><Link className="btn btn-main h-9 px-4 text-[13px] sm:text-sm" to="/signup">Create account</Link></>}
        </nav>
      </div>
    </header>
  );
}

export const Footer = () => (
  <footer className="no-print border-t border-line bg-white"><nav aria-label="Legal" className="wrap flex gap-6 py-6 text-sm text-soft"><Link className="hover:text-ink" to="/terms">Terms</Link><Link className="hover:text-ink" to="/privacy">Privacy</Link></nav></footer>
);

export const Loading = ({ children = 'Loading' }) => (
  <div role="status" className="flex items-center justify-center gap-3 py-20 text-sm text-soft"><span className="size-5 animate-spin rounded-full border-2 border-line border-t-brand" />{children}</div>
);

export const Problem = ({ children, retry }) => (
  <div role="alert" className="my-10 rounded-lg border border-line p-6 text-center"><p>{children}</p>{retry && <button className="btn mt-4" onClick={retry}>Try again</button>}</div>
);

export function Modal({ title, onClose, children, wide }) {
  const ref = useRef(null);
  useEffect(() => { ref.current.showModal(); }, []);
  return (
    <dialog ref={ref} onClose={onClose} onClick={(e) => e.target === ref.current && ref.current.close()} aria-label={title}
      className={`m-auto ${wide ? 'w-[min(66rem,calc(100vw-1.5rem))]' : 'w-[min(32rem,calc(100vw-2rem))]'} rounded-xl p-0 text-ink shadow-sheet backdrop:bg-night/60`}>
      <div className={wide ? 'p-4 sm:p-6' : 'p-6'}>
        <div className="mb-5 flex items-start justify-between"><h2 className="text-lg font-bold">{title}</h2><button className="icon-btn -mt-1 -mr-2" onClick={() => ref.current.close()} aria-label="Close"><X size={18} /></button></div>
        {children}
      </div>
    </dialog>
  );
}

export function CopyButton({ text, label = 'Copy' }) {
  const [done, setDone] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1500); } catch { toast.error("Your browser blocked copying. Select the text and copy it yourself."); }
  };
  return <button className="btn btn-sm" onClick={copy}>{done ? <Check size={14} /> : <Copy size={14} />}{done ? 'Copied' : label}</button>;
}

const TOKENS = /('[^']*'\[[^\]]*\]|\[[^\]]*\]|"[^"]*"|\b[A-Z][A-Z0-9.]+\b(?=\s*\()|\b(?:VAR|RETURN|EVALUATE|DEFINE|MEASURE|ORDER BY|DESC|ASC)\b|\b\d[\d.]*\b)/g;
/** DAX with functions, columns and text values coloured. */
export const Dax = ({ text, dark }) => text.split(TOKENS).map((t, i) => {
  if (i % 2 === 0) return t;
  const kind = t[0] === "'" || t[0] === '[' ? 0 : t[0] === '"' || /^\d/.test(t) ? 1 : 2;
  return <span key={i} className={(dark ? ['text-marker', 'text-mint', 'text-lilac font-semibold'] : ['text-[#b52a08]', 'text-good', 'text-brand font-semibold'])[kind]}>{t}</span>;
});
export const Code = ({ children, dark }) => <pre className={`overflow-auto rounded-xl p-4 font-mono text-[13px] leading-relaxed ${dark ? 'bg-night text-white' : 'bg-wash'}`} tabIndex={0}><Dax text={String(children)} dark={dark} /></pre>;
