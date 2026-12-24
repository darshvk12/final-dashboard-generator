import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { api } from '../api';
import { Board, Filters, Insights, NO_FILTERS } from '../Board';
import { Footer, Loading, Logo, Problem } from '../ui';

export default function Shared() {
  const { token } = useParams();
  const [d, setD] = useState(null);
  const [error, setError] = useState('');
  const [filters, setFilters] = useState(NO_FILTERS);
  useEffect(() => { api(`/shared/${token}`).then(setD, (e) => setError(e.message)); }, [token]);
  return (
    <><main className="min-h-[calc(100vh-4rem)] bg-wash pb-16">
      <div className="on-deep cells bg-deep text-white"><div className="wrap pt-6 pb-10"><Logo onDeep />{d && <h1 className="big mt-12 text-5xl sm:text-7xl">{d.name}</h1>}</div></div>
      {error ? <Problem>{error}</Problem> : !d ? <Loading /> : <div className="wrap pt-8"><Insights items={d.insights} summary={d.summary} /><div className="mb-6"><Filters options={d.filters} span={d.model.span} value={filters} onChange={setFilters} /></div><Board path={`/shared/${token}/dashboard`} version={0} filters={filters} showDax={false} /></div>}
    </main><Footer /></>
  );
}
