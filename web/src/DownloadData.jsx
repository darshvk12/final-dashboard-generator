import { FileSpreadsheet, FileText } from 'lucide-react';
import { useState } from 'react';
import { toast } from 'sonner';
import { download } from './api';
import { Modal } from './ui';

const KINDS = [['excel', 'cleaned.xlsx', 'Excel', 'Ready to filter and sort, with real numbers and dates.', FileSpreadsheet], ['csv', 'cleaned.csv', 'CSV', 'Opens in almost any program. Best for very large tables.', FileText]];

export default function DownloadData({ d, onClose }) {
  const [busy, setBusy] = useState('');
  const get = async (kind, name) => { setBusy(kind); try { await download(`/datasets/${d.id}/export/${kind}`, name); toast.success('Your cleaned data is downloaded'); onClose(); } catch (e) { toast.error(e.message); setBusy(''); } };
  return (
    <Modal title="Download your cleaned data" onClose={onClose}>
      <p className="text-sm text-soft">All {d.rows.toLocaleString('en-US')} rows and {d.columns} columns, after cleaning. Filters on the dashboard don't change it.</p>
      <div className="mt-5 grid gap-3 sm:grid-cols-2">{KINDS.map(([kind, name, title, note, Icon]) => (
        <button key={kind} type="button" disabled={!!busy} onClick={() => get(kind, name)} className="flex flex-col items-start rounded-2xl border border-line p-4 text-left transition-colors hover:border-brand hover:bg-wash disabled:opacity-60">
          <span className="flex size-10 items-center justify-center rounded-xl bg-mint text-good"><Icon size={19} /></span><span className="mt-3 block font-bold" aria-live="polite">{busy === kind ? 'Preparing your file' : title}</span><span className="mt-0.5 block text-sm text-soft">{note}</span>
        </button>))}</div>
    </Modal>
  );
}
