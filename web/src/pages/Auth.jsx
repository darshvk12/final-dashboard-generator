import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api';
import Cells from '../Cells';
import { Logo, useUser } from '../ui';

// Storm, sheet, corrected, 3D chart, and back again.
const LOOP = [[0, 0], [3, 0], [5.5, 1], [7, 1], [10.5, 2], [11.5, 2], [14.5, 3], [19, 3], [23, 0]];
const loop = (t) => { const x = t % 23; const i = LOOP.findIndex(([at]) => at > x); const [a, b] = [LOOP[i - 1], LOOP[i]]; return a[1] + (b[1] - a[1]) * ((x - a[0]) / (b[0] - a[0])); };

const Page = ({ title, children }) => (
  <main className="grid min-h-screen lg:grid-cols-[2fr_3fr] max-lg:grid-rows-[11rem_1fr]">
    <div className="mx-auto flex w-full max-w-sm flex-col px-4 py-8"><Logo /><div className="my-auto enter py-10"><h1 className="big mb-8 text-5xl">{title}</h1>{children}</div></div>
    <div className="relative overflow-clip max-lg:order-first"><Cells where={loop} className="absolute inset-0" /></div>
  </main>
);

function useForm(path, done) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async (e, extra = {}) => {
    e.preventDefault();
    setError(''); setBusy(true);
    try { done(await api(path, { method: 'POST', body: { ...Object.fromEntries(new FormData(e.target)), ...extra } })); } catch (x) { setError(x.message); setBusy(false); }
  };
  return { submit, busy, note: error && <p role="alert" className="text-sm text-bad">{error}</p> };
}

const Field = ({ label, name, hint, ...p }) => <div><label className="label" htmlFor={name}>{label}</label><input className="field" id={name} name={name} required {...p} />{hint && <p className="mt-1 text-[13px] text-soft">{hint}</p>}</div>;

export function Login() {
  const { setUser } = useUser();
  const f = useForm('/auth/login', setUser);
  return (
    <Page title="Sign in">
      <form className="space-y-4" onSubmit={f.submit}>
        <Field label="Email" name="email" type="email" autoComplete="email" />
        <Field label="Password" name="password" type="password" autoComplete="current-password" />
        {f.note}<button className="btn btn-main h-11 w-full" disabled={f.busy}>Sign in</button>
      </form>
      <p className="mt-6 flex justify-between text-sm"><Link className="link" to="/signup">Create account</Link><Link className="link" to="/forgot">Forgot password</Link></p>
    </Page>
  );
}

export function SignUp() {
  const { setUser } = useUser();
  const f = useForm('/auth/signup', setUser);
  return (
    <Page title="Create your account">
      <form className="space-y-4" onSubmit={f.submit}>
        <Field label="Name" name="name" autoComplete="name" maxLength={100} />
        <Field label="Email" name="email" type="email" autoComplete="email" />
        <Field label="Password" name="password" type="password" autoComplete="new-password" minLength={8} hint="At least 8 characters" />
        {f.note}<button className="btn btn-main h-11 w-full" disabled={f.busy}>Create account</button>
        <p className="text-[13px] text-soft">By creating an account you agree to the <Link className="link" to="/terms">terms</Link>. The <Link className="link" to="/privacy">privacy policy</Link> explains how your data is used.</p>
      </form>
      <p className="mt-6 text-sm text-soft">Already have an account? <Link className="link" to="/login">Sign in</Link></p>
    </Page>
  );
}

export function Forgot() {
  const [sent, setSent] = useState(false);
  const f = useForm('/auth/forgot', () => setSent(true));
  return (
    <Page title="Reset your password">
      {sent ? <p>If that email has an account, a reset link is on its way. It works for one hour.</p>
        : <form className="space-y-4" onSubmit={f.submit}><Field label="Email" name="email" type="email" autoComplete="email" />{f.note}<button className="btn btn-main h-11 w-full" disabled={f.busy}>Send reset link</button></form>}
      <p className="mt-6 text-sm"><Link className="link" to="/login">Back to sign in</Link></p>
    </Page>
  );
}

export function Reset() {
  const { setUser } = useUser();
  const go = useNavigate();
  const [token] = useState(() => window.location.hash.slice(1));
  const f = useForm('/auth/reset', (u) => { setUser(u); go('/datasets', { replace: true }); });
  return (
    <Page title="Choose a new password">
      {token ? <form className="space-y-4" onSubmit={(e) => f.submit(e, { token })}><Field label="New password" name="password" type="password" autoComplete="new-password" minLength={8} hint="At least 8 characters" />{f.note}<button className="btn btn-main h-11 w-full" disabled={f.busy}>Save password</button></form>
        : <p>This link is incomplete. <Link className="link" to="/forgot">Request a new one</Link>.</p>}
    </Page>
  );
}
