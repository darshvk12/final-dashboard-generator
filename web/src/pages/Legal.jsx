import { useEffect, useState } from 'react';
import { api } from '../api';
import { Footer, Header } from '../ui';

const UPDATED = '24 December 2026'; // Change this whenever the text changes.

function Page({ title, children }) {
  const [site, setSite] = useState(null);
  useEffect(() => { api('/site').then(setSite, () => setSite({})); }, []);
  if (!site) return <Header />;
  const fill = (value, name) => value || <mark className="rounded bg-[#fff1cf] px-1 text-warn">[{name}]</mark>;
  const email = site.email ? <a className="link" href={`mailto:${site.email}`}>{site.email}</a> : fill('', 'your support email');
  return (
    <>
      <Header />
      <main className="mx-auto max-w-2xl px-4 py-12 sm:px-6">
        <h1 className="big text-5xl sm:text-6xl">{title}</h1>
        <p className="mt-2 text-sm text-soft">Last updated {UPDATED}</p>
        <div className="mt-8 space-y-4 leading-relaxed [&_h2]:pt-5 [&_h2]:text-lg [&_h2]:font-bold [&_ul]:list-disc [&_ul]:space-y-2 [&_ul]:pl-5">
          {children({ owner: fill(site.name, 'your business name'), email, country: fill(site.country, 'your country'), ai: site.ai, summary: site.ai_summary })}
        </div>
      </main>
      <Footer />
    </>
  );
}

export const Terms = () => (
  <Page title="Terms of service">{({ owner, email, country }) => <>
    <p>These terms are an agreement between you and {owner} ("we"), who runs DashGen AI. By creating an account you accept them. If you use DashGen for an organization, you confirm that you may accept them on its behalf.</p>
    <h2>Your account</h2>
    <p>You must be at least 18. Give a correct email address, keep your password private, and tell us if you think someone else has used your account. You are responsible for what happens under it.</p>
    <h2>Your data stays yours</h2>
    <p>You keep all rights to the files you upload and the dashboards made from them. You let us store and process them only to provide the service to you. You confirm that you have the right to upload them, including any personal data about other people.</p>
    <h2>Sharing links</h2>
    <p>Anyone who has a sharing link can open that dashboard until you turn the link off. You decide who gets it.</p>
    <h2>Fair use</h2>
    <p>Don't use DashGen to break the law, upload malware, reach other people's data, get around plan limits, or overload the service. Don't resell access without our written agreement.</p>
    <h2>Paid plans</h2>
    <ul>
      <li>Paid plans are charged monthly in advance through Stripe and renew until you cancel.</li>
      <li>You can cancel at any time under Manage billing. Your plan then runs to the end of the month you paid for.</li>
      <li>Payments already made are not refunded, except where the law gives you that right.</li>
      <li>We will tell you by email at least 30 days before a price increase affects you.</li>
      <li>Taxes may be added where they apply.</li>
    </ul>
    <h2>Check important results</h2>
    <p>Cleaning, findings, charts and DAX are produced automatically and can be wrong or miss something. The Cleaning tab lists what was changed. Check the results before you rely on them. They are not financial, legal or other professional advice.</p>
    <h2>Availability</h2>
    <p>We work to keep DashGen running, but we don't promise that it will always be available or free of errors. Keep your own copy of every file you upload. We may change or end features, and will give reasonable notice if we close the service.</p>
    <h2>Ending your account</h2>
    <p>You can delete your account at any time on the Account page. We may suspend or close an account that breaks these terms. Where we reasonably can, we will warn you first and let you download your data.</p>
    <h2>Liability</h2>
    <p>As far as the law allows, DashGen is provided as it is, we are not liable for lost profits, lost data or indirect losses, and our total liability is limited to what you paid us in the 12 months before the claim. Nothing here limits liability that the law doesn't allow us to limit, or your rights as a consumer.</p>
    <h2>Changes and law</h2>
    <p>If we make an important change to these terms, we will email you before it takes effect. The law of {country} applies, along with any consumer protection you have where you live.</p>
    <h2>Contact</h2>
    <p>{email}</p>
  </>}</Page>
);

export const Privacy = () => (
  <Page title="Privacy policy">{({ owner, email, ai, summary }) => <>
    <p>{owner} runs DashGen AI and is responsible for your account data. This page says what we keep, why, and what you can do about it. We don't sell your data, show ads, or use your files to train AI models.</p>
    <h2>What we keep</h2>
    <ul>
      <li><strong>Your account:</strong> name, email address, plan and a hashed form of your password, which we can't read.</li>
      <li><strong>Your files:</strong> the original upload, the cleaned copy, and the dashboards, findings and settings made from them, with the answers you give about what a dashboard is for.</li>
      <li><strong>Your usage:</strong> how many questions you ask each month. We don't save the questions themselves.</li>
      <li><strong>Payments:</strong> customer and subscription numbers from Stripe. Card details go straight to Stripe and never reach us.</li>
      <li><strong>Technical logs:</strong> IP address, time and page requested, used to keep the service secure and fix faults.</li>
    </ul>
    <h2>Why we use it</h2>
    <p>We use account data, files and payment records to provide the service you signed up for. We use logs because we have a legitimate interest in keeping it secure. We keep payment records where tax law requires it.</p>
    <h2>Files about other people</h2>
    <p>If a file you upload contains personal data, you decide why it is used and we process it only for you, to provide the service. Remove names and other details you don't need before you upload.</p>
    <h2>Who else receives data</h2>
    <ul>
      <li><strong>Our hosting, storage and email providers</strong>, to run the site, keep your account and files, and send password resets.</li>
      <li><strong>Stripe</strong>, if you buy a plan: your name, email and payment details.</li>
      {ai && <li><strong>Google (Gemini)</strong>, to read questions that our own system can't. Google receives your question, the column names and the date range.{summary && <> It also writes a short summary of each file you upload. For that, Google receives the dataset's name and the findings, which include totals and can include values from your file, such as a product or customer name.</>} We don't send the file or its rows.</li>}
      <li><strong>People you give a sharing link to</strong>, who see that dashboard.</li>
      <li><strong>Authorities</strong>, when the law requires it.</li>
    </ul>
    <p>Some of these providers may process data outside your country. Where the law asks for safeguards for that, we use them.</p>
    <h2>Cookies</h2>
    <p>We use one cookie. It keeps you signed in for up to 14 days and is needed for the site to work. There are no advertising or tracking cookies. Stripe sets its own cookies on its payment pages.</p>
    <h2>How long we keep it</h2>
    <p>Files stay until you delete the dataset or your account, and are then removed from the live service straight away. Copies in backups and logs are removed as those expire. Stripe keeps payment records for as long as the law requires.</p>
    <h2>Your choices</h2>
    <p>You can download your cleaned data, delete a dataset or delete your whole account yourself. You can also ask us for a copy of your data, a correction, or to stop using it in a certain way. Depending on where you live, you may also complain to your data protection authority.</p>
    <h2>Security</h2>
    <p>Passwords are hashed, sign-in cookies can't be read by page scripts, and each account can reach only its own files. No system is perfectly secure. If a breach affects your data, we will tell you as the law requires.</p>
    <h2>Children</h2>
    <p>DashGen is not for anyone under 18, and we don't knowingly keep their account data.</p>
    <h2>Changes and contact</h2>
    <p>We will email you before an important change to this policy. For any question or request, write to {email}.</p>
  </>}</Page>
);
