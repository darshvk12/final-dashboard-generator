import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { toast } from 'sonner';
import { api } from '../api';
import { Modal, useUser } from '../ui';
import { Plans } from './Landing';

export default function Account() {
  const { user, setUser, refresh } = useUser();
  const [params, setParams] = useSearchParams();
  const [busy, setBusy] = useState(false);
  const [closing, setClosing] = useState(false);
  const [error, setError] = useState('');
  const paid = params.get('paid');
  useEffect(() => {
    if (!paid) return undefined;
    // The plan changes when Stripe confirms the payment, usually within seconds.
    let n = 0;
    const t = setInterval(() => { refresh(); if (++n >= 10) { clearInterval(t); setParams({}, { replace: true }); } }, 2000);
    return () => clearInterval(t);
  }, [paid, refresh, setParams]);
  const leave = async (path, body) => { setBusy(true); try { window.location.assign((await api(path, { method: 'POST', body })).url); } catch (e) { toast.error(e.message); setBusy(false); } };
  const pick = (plan) => (user.plan === 'free' ? leave('/billing/checkout', { plan }) : leave('/billing/portal'));
  const remove = async (e) => { e.preventDefault(); setError(''); try { await api('/auth/delete', { method: 'POST', body: { password: new FormData(e.target).get('password') } }); setUser(null); toast.success('Account deleted'); } catch (x) { setError(x.message); } };
  return (
    <>
      <div className="enter wrap pt-8 pb-8 sm:pt-10"><h1 className="big text-5xl sm:text-7xl">{user.name}</h1><p className="mt-3 text-soft">{user.email}</p></div>
      <div className="wrap space-y-16">
      <section className="panel rounded-3xl p-6 sm:p-8" aria-label="Usage">
        {paid && user.plan === 'free' && <p role="status" className="mb-6 rounded-lg bg-marker p-4 text-sm">Waiting for the payment to be confirmed. Your plan updates here on its own.</p>}
        <div className="grid gap-8 sm:grid-cols-2">{[['Datasets', user.usage.datasets, user.limits.datasets], ['Questions this month', user.usage.asks, user.limits.asks]].map(([l, used, of]) => <div key={l}><p className="text-sm text-soft">{l}</p><p className="mt-1"><span className="big text-5xl">{used.toLocaleString('en-US')}</span> <span className="text-soft">of {of.toLocaleString('en-US')}</span></p><div className="mt-3 h-2.5 overflow-hidden rounded-full bg-tint"><div className={`h-full rounded-full ${used >= of ? 'bg-bad' : 'bg-brand'}`} style={{ width: `${Math.min(100, (used / of) * 100)}%` }} /></div></div>)}</div>
      </section>
      <section><div className="mb-10 flex flex-wrap items-center justify-between gap-3"><h2 className="big text-4xl">Plan</h2>{user.has_billing && <button className="btn" disabled={busy} onClick={() => leave('/billing/portal')}>Manage billing</button>}</div><Plans current={user.plan} onPick={pick} busy={busy} /></section>
      <section><h2 className="text-xl font-bold">Delete account</h2><p className="mt-2 mb-4 text-sm text-soft">Deletes your account, files and dashboards for good.</p><button className="btn btn-danger" onClick={() => setClosing(true)}>Delete account</button></section>
      {closing && <Modal title="Delete your account?" onClose={() => { setClosing(false); setError(''); }}><form onSubmit={remove}><p className="mb-4 text-sm">All your datasets go with it, and this can't be undone.</p><label className="label">Password<input className="field mt-1.5 font-normal" type="password" name="password" autoComplete="current-password" required /></label>{error && <p role="alert" className="text-sm text-bad">{error}</p>}<div className="mt-5 flex justify-end"><button className="btn btn-danger">Delete account</button></div></form></Modal>}
      </div>
    </>
  );
}
