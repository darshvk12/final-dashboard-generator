import { Component, lazy, Suspense, useEffect, useState } from 'react';
import { BrowserRouter, Link, Navigate, NavLink, Outlet, Route, Routes, useLocation } from 'react-router-dom';
import { Toaster } from 'sonner';
import Landing from './pages/Landing';
import { Forgot, Login, Reset, SignUp } from './pages/Auth';
import { FilePlus2, LogOut, Table2, UserRound } from 'lucide-react';
import { api } from './api';
import { Header, Loading, Logo, UserProvider, useSignOut, useUser } from './ui';

const Datasets = lazy(() => import('./pages/Datasets'));
const Dataset = lazy(() => import('./pages/Dataset'));
const Start = lazy(() => import('./pages/Start'));
const Account = lazy(() => import('./pages/Account'));
const Terms = lazy(() => import('./pages/Legal').then((m) => ({ default: m.Terms })));
const Privacy = lazy(() => import('./pages/Legal').then((m) => ({ default: m.Privacy })));
const Shared = lazy(() => import('./pages/Shared'));

function Rail() {
  const { user } = useUser();
  const { pathname } = useLocation();
  const leave = useSignOut();
  const [files, setFiles] = useState([]);
  useEffect(() => { api('/datasets').then(setFiles, () => {}); }, [pathname, user.usage.datasets]);
  const share = Math.min(100, (user.usage.datasets / user.limits.datasets) * 100);
  const item = ({ isActive }) => `flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold transition-colors ${isActive ? 'bg-white text-ink' : 'text-lilac hover:bg-white/10 hover:text-white'}`;
  return (
    <>
      <aside className="no-print on-deep sticky top-0 hidden h-screen w-64 shrink-0 flex-col bg-deep p-4 text-white lg:flex">
        <div className="px-2 pt-2 pb-8"><Logo to="/datasets" onDeep /></div>
        <Link to="/datasets" className="btn btn-marker h-12 w-full"><FilePlus2 size={18} />New file</Link>
        <nav aria-label="Your datasets" className="mt-8 min-h-0 flex-1 overflow-y-auto [scrollbar-width:none]">
          {files.length > 0 && <p className="mb-2 px-3 text-[13px] text-lilac">Your files</p>}
          <ul className="space-y-1">{files.map((f) => <li key={f.id}><NavLink to={`/datasets/${f.id}`} className={item}><Table2 size={16} className="shrink-0" /><span className="truncate">{f.name}</span></NavLink></li>)}</ul>
        </nav>
        <div className="mt-4 border-t border-white/15 pt-4">
          <p className="flex justify-between px-3 text-[13px] text-lilac"><span>{user.limits.name} plan</span><span>{user.usage.datasets} of {user.limits.datasets} files</span></p>
          <div className="mx-3 mt-2 mb-4 h-1.5 overflow-hidden rounded-full bg-white/15"><div className="h-full rounded-full bg-fresh transition-[width] duration-700" style={{ width: `${share}%` }} /></div>
          <NavLink to="/account" className={item}><UserRound size={16} />Account</NavLink>
          <button className={`${item({})} w-full`} onClick={leave}><LogOut size={16} />Sign out</button>
        </div>
      </aside>
      <div className="lg:hidden"><Header /></div>
    </>
  );
}

function Private() {
  const { user } = useUser();
  const here = useLocation();
  if (user === undefined) return <Loading />;
  if (!user) return <Navigate to="/login" state={{ from: here.pathname }} replace />;
  return <div className="bg-wash lg:flex"><Rail /><main className="min-h-screen min-w-0 flex-1 pb-20"><Suspense fallback={<Loading />}><Outlet /></Suspense><p className="no-print wrap flex gap-6 pt-16 text-sm text-soft"><Link className="hover:text-ink" to="/terms">Terms</Link><Link className="hover:text-ink" to="/privacy">Privacy</Link></p></main></div>;
}

function Guest() {
  const { user } = useUser();
  const from = useLocation().state?.from;
  if (user === undefined) return <Loading />;
  return user ? <Navigate to={from || '/datasets'} replace /> : <Outlet />;
}

function ScrollTop() {
  const { pathname } = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  return null;
}

const Missing = () => <><Header /><main className="mx-auto max-w-xl px-4 py-24 text-center"><h1 className="big text-5xl">This page doesn't exist</h1><a className="btn mt-6" href="/">Go to the start page</a></main></>;

class Boundary extends Component {
  state = { failed: false };

  static getDerivedStateFromError() { return { failed: true }; }

  render() {
    if (!this.state.failed) return this.props.children;
    return <main className="mx-auto max-w-xl px-4 py-24 text-center"><h1 className="big text-5xl">This page stopped working</h1><p className="mt-3 text-soft">Your data is safe. Reload to carry on.</p><button className="btn btn-main mt-6" onClick={() => window.location.reload()}>Reload</button></main>;
  }
}

export default function App() {
  return (
    <Boundary><BrowserRouter>
      <UserProvider>
        <ScrollTop />
        <Toaster position="bottom-right" richColors closeButton />
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route element={<Guest />}><Route path="/login" element={<Login />} /><Route path="/signup" element={<SignUp />} /><Route path="/forgot" element={<Forgot />} /></Route>
          <Route path="/reset" element={<Reset />} />
          <Route path="/s/:token" element={<Suspense fallback={<Loading />}><Shared /></Suspense>} />
          <Route path="/terms" element={<Suspense fallback={<Loading />}><Terms /></Suspense>} />
          <Route path="/privacy" element={<Suspense fallback={<Loading />}><Privacy /></Suspense>} />
          <Route element={<Private />}><Route path="/datasets" element={<Datasets />} /><Route path="/datasets/:id" element={<Dataset />} /><Route path="/datasets/:id/start" element={<Start />} /><Route path="/account" element={<Account />} /></Route>
          <Route path="*" element={<Missing />} />
        </Routes>
      </UserProvider>
    </BrowserRouter></Boundary>
  );
}
