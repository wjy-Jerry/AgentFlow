import { useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Activity, ArrowDownToLine, ArrowRight, ArrowUpRight, BarChart3, BookOpen, Check, ChevronDown, CircleAlert,
  Clock3, Database, Fingerprint, GitBranch, Layers3, LockKeyhole, LogOut, Play, ShieldCheck, Table2, Terminal,
} from 'lucide-react';
import { api, streamEvents, type Catalog, type Job, type Me, type Result, type RunEvent } from './api';
import './style.css';

const pages = [
  { name: 'Workbench', icon: Layers3 }, { name: 'Run history', icon: Clock3 },
  { name: 'Data catalog', icon: Database }, { name: 'Approvals', icon: ShieldCheck }, { name: 'Monitoring', icon: Activity },
] as const;
type Page = typeof pages[number]['name'];
const terminal = ['completed', 'failed', 'cancelled'];
const pipeline = [
  ['Discover', 'classify', 'discover'], ['Link schema', 'link'], ['Draft SQL', 'draft', 'validate'],
  ['Review', 'review', 'clarify'], ['Query', 'query'], ['Deliver', 'analyze', 'verify'],
];
const formatDate = (value: string) => new Date(value).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
const display = (value: Result['rows'][number][number]) => value === null ? '—' : String(value);

function Brand() {
  return <a className="brand" href="/"><span className="brand-icon"><GitBranch size={20}/></span><span>AgentFlow<small>Data operations</small></span></a>;
}

function ResultView({ result }: { result: Result }) {
  const [view, setView] = useState<'chart' | 'table'>('chart');
  const [metric, setMetric] = useState(result.numeric[0] ?? 0);
  const displayedRows = result.rows.slice(0, 12);
  const dimension = result.columns.findIndex((_, index) => !result.numeric.includes(index));
  const labels = displayedRows.map(row => display(row[dimension] ?? null));
  const canChart = result.numeric.length > 0 && dimension >= 0 && labels.length > 0
    && new Set(labels).size === labels.length;
  const points = displayedRows.map((row, index) => {
    const value = row[metric] === null ? NaN : Number(row[metric]);
    return { index, label: labels[index], value };
  }).filter(point => Number.isFinite(point.value));
  const high = Math.max(0, ...points.map(point => point.value));
  const low = Math.min(0, ...points.map(point => point.value));
  const span = high - low || 1;
  function download() {
    const encode = (value: unknown) => {
      let text = String(value ?? '');
      if (typeof value === 'string' && /^[=+@\-\t\r]/.test(text)) text = "'" + text;
      return '"' + text.replaceAll('"', '""') + '"';
    };
    const csv = [result.columns, ...result.rows].map(row => row.map(encode).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'agentflow-result.csv';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <div className="card result-card">
    <div className="card-head"><div><h2>Query result</h2><span className="muted">{result.rows.length} {result.rows.length === 1 ? 'row' : 'rows'} · {result.elapsed_ms} ms {result.truncated && '· capped result'}</span></div>
      <button className="secondary" onClick={download}><ArrowDownToLine size={15}/> CSV</button></div>
    {canChart && <div className="result-tools"><div className="segmented">
      <button className={view === 'chart' ? 'selected' : ''} onClick={() => setView('chart')}><BarChart3 size={15}/> Chart</button>
      <button className={view === 'table' ? 'selected' : ''} onClick={() => setView('table')}><Table2 size={15}/> Table</button>
    </div>{view === 'chart' && <label className="metric-select">Metric <select value={metric} onChange={event => setMetric(Number(event.target.value))}>{result.numeric.map(index => <option key={index} value={index}>{result.columns[index]}</option>)}</select></label>}</div>}
    {canChart && view === 'chart' && !points.length ? <p className="footnote">No numeric values for this metric in the displayed rows.</p>
    : canChart && view === 'chart' ? <div className="chart" aria-label={'Bar chart of ' + result.columns[metric]}>
      {points.map(point => <div className="bar-column" key={point.index}>
        <div className="bar-track"><div className="axis" style={{ bottom: (-low / span * 100) + '%' }}/>
          <button aria-label={point.label + ': ' + point.value} className="bar"
            style={{ height: (Math.abs(point.value) / span * 100) + '%', bottom: ((Math.min(point.value, 0) - low) / span * 100) + '%' }}>
            <span>{point.label} · {new Intl.NumberFormat().format(point.value)}</span></button></div>
        <small title={point.label}>{point.label}</small></div>)}
    </div> : <div className="table-wrap"><table><thead><tr>{result.columns.map((name, index) => <th key={index}>{name}</th>)}</tr></thead>
      <tbody>{result.rows.map((row, index) => <tr key={index}>{row.map((value, column) => <td key={column}>{display(value)}</td>)}</tr>)}</tbody></table></div>}
    {canChart && view === 'chart' && result.rows.length > 12 && <p className="footnote">Showing the first 12 rows. Open Table to view all returned rows.</p>}
  </div>;
}

function App() {
  const [token, setToken] = useState(sessionStorage.getItem('af-session') || '');
  const [tokenInput, setTokenInput] = useState('');
  const [me, setMe] = useState<Me | null>(null);
  const [page, setPage] = useState<Page>('Workbench');
  const [question, setQuestion] = useState('');
  const [mode, setMode] = useState('guided');
  const [model, setModel] = useState('');
  const [connectionStatus, setConnectionStatus] = useState('');
  const [approval, setApproval] = useState(true);
  const [job, setJob] = useState<Job | null>(null);
  const [runId, setRunId] = useState('');
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [history, setHistory] = useState<Job[]>([]);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [quality, setQuality] = useState<Record<string, string | number>>({});
  const [metrics, setMetrics] = useState('');
  const [comparisons, setComparisons] = useState<{ suite: string; variant: string; model: string; correct: number; n: number; p95_s: number }[]>([]);
  const [edited, setEdited] = useState('');
  const [answer, setAnswer] = useState('');
  const [tab, setTab] = useState<'activity' | 'sql' | 'diagnostics'>('activity');
  const [error, setError] = useState('');
  const [connection, setConnection] = useState('');
  const [busy, setBusy] = useState(false);
  const request = useRef<{ body: string; key: string } | null>(null);

  const fail = useCallback((reason: unknown) => setError(reason instanceof Error ? reason.message : 'The request failed.'), []);
  const refreshHistory = useCallback(() => api<Job[]>(token, '/api/jobs').then(setHistory).catch(fail), [token, fail]);
  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    api<Me>(token, '/api/me', { signal: controller.signal }).then(profile => {
      setMe(profile);
      sessionStorage.setItem('af-session', token);
    }).catch(reason => {
      if (controller.signal.aborted) return;
      sessionStorage.removeItem('af-session');
      setToken('');
      fail(reason);
    });
    return () => controller.abort();
  }, [token, fail]);
  useEffect(() => {
    if (!me || !['Run history', 'Approvals'].includes(page)) return;
    void refreshHistory();
    const timer = window.setInterval(refreshHistory, 4000);
    return () => window.clearInterval(timer);
  }, [me, page, refreshHistory]);
  useEffect(() => {
    if (!me) return;
    if (page === 'Data catalog') {
      api<Catalog>(token, '/api/catalog').then(setCatalog).catch(fail);
      api<Record<string, string | number>>(token, '/api/catalog/quality').then(setQuality).catch(fail);
    }
    if (page === 'Monitoring') {
      api<{comparisons: typeof comparisons}>(token, '/api/evaluations').then(value => setComparisons(value.comparisons)).catch(fail);
      if (me.role === 'approver') api<string>(token, '/metrics').then(setMetrics).catch(fail);
    }
  }, [me, page, token, fail]);
  useEffect(() => {
    if (!runId || !token) return;
    const controller = new AbortController();
    let generation = 0;
    const refresh = () => {
      const current = ++generation;
      api<Job>(token, '/api/jobs/' + runId, { signal: controller.signal }).then(data => {
        if (!controller.signal.aborted && current === generation) setJob(data);
      }).catch(reason => { if (!controller.signal.aborted) fail(reason); });
    };
    refresh();
    void streamEvents(token, runId, controller.signal, event => {
      setEvents(items => items.some(item => item.id === event.id) ? items : [...items, event]);
      if (event.kind !== 'node') refresh();
    }, setConnection);
    return () => controller.abort();
  }, [runId, token, fail]);
  const pendingSql = job?.status === 'waiting' ? job.output?.sql : undefined;
  useEffect(() => { setEdited(pendingSql || ''); setAnswer(''); }, [pendingSql, job?.output?.interrupt_id]);

  function openRun(id: string, existing?: Job) {
    if (existing) {
      setQuestion(existing.question);
      setMode(existing.mode);
      setModel(existing.model_profile || '');
    }
    if (id !== runId) {
      setEvents([]); setConnection(''); setJob(null); setRunId(id); setTab('activity');
    }
    setPage('Workbench');
  }
  async function submit() {
    if (!question.trim() || busy) return;
    setBusy(true); setError('');
    const profile = model || me?.models?.[0]?.id;
    const body = JSON.stringify({ question: question.trim(), mode, require_approval: approval,
      ...(mode === 'model' && profile ? {model_profile: profile} : {}) });
    if (request.current?.body !== body) request.current = { body, key: crypto.randomUUID() };
    try {
      const data = await api<Job>(token, '/api/jobs', { method: 'POST', body, headers: { 'Idempotency-Key': request.current.key } });
      request.current = null;
      openRun(data.id);
    } catch (reason) { fail(reason); } finally { setBusy(false); }
  }
  async function act(action: 'approve' | 'reject' | 'answer' | 'cancel' | 'pause' | 'resume') {
    if (!job || busy) return;
    setBusy(true); setError('');
    try {
      if (action === 'cancel' || action === 'pause' || action === 'resume') {
        await api(token, '/api/jobs/' + job.id + '/' + action, { method: 'POST' });
      }
      else await api(token, '/api/jobs/' + job.id + '/decision', { method: 'POST', body: JSON.stringify({
        action, interrupt_id: job.output?.interrupt_id,
        ...(action === 'approve' && edited !== pendingSql ? { sql: edited } : {}),
        ...(action === 'answer' ? { answer } : {}),
      }) });
      setJob(await api<Job>(token, '/api/jobs/' + job.id));
    } catch (reason) { fail(reason); } finally { setBusy(false); }
  }
  function signout() {
    sessionStorage.removeItem('af-session');
    setToken(''); setMe(null); setTokenInput(''); setRunId(''); setJob(null);
    setPage('Workbench'); setEvents([]); setHistory([]); setCatalog(null); setQuality({});
    setMetrics(''); setError(''); setQuestion(''); setMode('guided'); setModel(''); setConnectionStatus(''); request.current = null;
  }
  if (!me) return <main className="login-page"><Brand/><form className="card login" onSubmit={event => {
    event.preventDefault(); setError(''); setToken(tokenInput.trim());
  }}>
    <div className="login-mark"><Fingerprint size={25}/></div><h1>Open your workspace</h1>
    <p>Connect with a workspace token to run analyses on your authorized PostgreSQL source.</p>
    <label htmlFor="token">Workspace token</label>
    <input id="token" type="password" value={tokenInput} onChange={event => setTokenInput(event.target.value)} required autoComplete="off"/>
    {error && <p role="alert" className="error">{error}</p>}
    <button className="primary" type="submit" disabled={!!token}>Connect <ArrowRight size={16}/></button>
  </form></main>;

  const sqlText = job?.output?.sql || [...events].reverse().find(event => event.payload.sql)?.payload.sql;
  const lastNode = [...events].reverse().find(event => event.kind === 'node')?.payload.node;
  const status = job?.status;
  const historyRows = page === 'Approvals' ? history.filter(item => item.status === 'waiting' && item.waiting_type !== 'paused') : history;
  return <div className="app">
    <aside className="rail"><Brand/><div className="rail-label">Workspace</div>
      <nav>{pages.map(({ name, icon: Icon }) => <button key={name} className={page === name ? 'active' : ''} onClick={() => {setPage(name); setError('');}}>
        <Icon size={17}/><span>{name}</span>{page === name && <span className="nav-dot"/>}</button>)}</nav>
      <div className="rail-bottom"><div className="environment"><span className="green-dot"/><div>{me.source}<small>{me.tenant} workspace</small></div></div>
        <button className="signout" onClick={signout}><LogOut size={16}/> Sign out</button></div>
    </aside>
    <div className="shell"><header className="topbar"><div><span>Workspace</span><span className="divider">/</span><strong>{page}</strong></div>
      <div className="top-status"><LockKeyhole size={14}/> Read-only <span className="avatar" title={me.user + ' · ' + me.role}>{me.user.slice(0, 2).toUpperCase()}</span></div></header>
    <main className="content">
      {error && <div className="error notice" role="alert"><CircleAlert size={17}/>{error}<button onClick={() => setError('')} aria-label="Dismiss error">×</button></div>}
      {page === 'Workbench' && <>
        <div className="heading"><div><h1>Analysis workbench</h1><p>Ask a business question and trace it from source data to results.</p></div><span className="source-chip"><Database size={15}/>{me.source}</span></div>
        <div className="layout">
          <div className="main-column">
            <section className="card composer">
              <div className="card-head"><div className="card-title"><span className="tile"><Terminal size={19}/></span><div><h2>New analysis</h2><p>{me.source}</p></div></div></div>
              <form onSubmit={event => { event.preventDefault(); void submit(); }}>
                <textarea aria-label="Business question" placeholder="What would you like to learn from your data?" value={question} onChange={event => setQuestion(event.target.value)} maxLength={1000} />
                <div className="form-controls"><div className="form-options"><label className="select-wrap"><select aria-label="Analysis mode" value={mode} onChange={event => setMode(event.target.value)}>
                  <option value="guided">Guided demo</option><option value="model" disabled={!me.model_enabled}>Model inference</option>
                </select><ChevronDown size={14}/></label>
                {mode === 'model' && !!me.models?.length && <label className="select-wrap"><select aria-label="Model profile" value={model || me.models[0].id} onChange={event => setModel(event.target.value)}>
                  {me.models.map(profile => <option key={profile.id} value={profile.id}>{profile.name}</option>)}
                </select><ChevronDown size={14}/></label>}<label className="check"><input type="checkbox" checked={me.role !== 'approver' || mode === 'model' || approval} disabled={me.role !== 'approver' || mode === 'model'} onChange={event => setApproval(event.target.checked)} /> Require review</label></div>
                <button className="primary" disabled={busy || !question.trim()} type="submit"><Play size={15}/> Run analysis</button></div>
              </form>
              <div className="prompts">{me.prompts.map(prompt => <button key={prompt} onClick={() => setQuestion(prompt)}><ArrowUpRight size={14}/>{prompt}</button>)}</div>
            </section>
            {status === 'waiting' && job?.output && job.output.type !== 'paused' && <section className="card review">
              <h2>{job.output.type === 'approval' ? 'Review SQL before execution' : 'Clarification needed'}</h2>
              {job.output.type === 'approval' ? <>
                <p>{job.output.metric}</p>
                {!!job.output.intent?.steps?.length && <details className="run-detail"><summary>Query plan</summary>
                  <ol>{job.output.intent.steps.map((step, index) => <li key={index}>{step}</li>)}</ol></details>}
                <textarea className="code-area" aria-label="SQL to approve" value={edited} readOnly={me.role !== 'approver'} onChange={event => setEdited(event.target.value)}/>
                {me.role === 'approver' ? <div className="actions"><button className="secondary" disabled={busy} onClick={() => void act('reject')}>Reject</button>
                  <button className="primary" disabled={busy || !edited.trim()} onClick={() => void act('approve')}><Check size={16}/> Approve & run</button></div>
                  : <p>An approver from this workspace can review the SQL.</p>}
              </> : <form onSubmit={event => {event.preventDefault(); void act('answer');}}><p>{job.output.question}</p><input aria-label="Clarification answer" value={answer} required maxLength={1000} onChange={event => setAnswer(event.target.value)}/>
                <div className="actions"><button className="primary" type="submit" disabled={busy || !answer.trim()}>Resume <ArrowRight size={16}/></button></div></form>}
            </section>}
            {job?.output?.result && <><ResultView key={job.id} result={job.output.result}/><section className="card report">
              <div className="card-title"><span className="tile"><BookOpen size={18}/></span><div><h2>Analysis report</h2><p>Run {job.id.slice(0, 8)}</p></div></div>
              <p>{job.output.report}</p><p className="muted">{job.output.metric}</p>
              <div className="report-meta">{job.output.verified && <span><ShieldCheck size={15}/> Result evidence verified</span>}<span>{job.mode === 'model' ? (job.output.tokens ?? 0) + ' reported tokens' : 'Guided mode'}</span>{job.output.result_fingerprint && <span title={job.output.result_fingerprint}>Evidence {job.output.result_fingerprint.slice(0, 12)}</span>}</div>
            </section></>}
            {job?.output?.message && <div className="card notice" role="status"><CircleAlert size={17}/>{job.output.message}</div>}
            {!job && <section className="card empty"><span className="tile"><BarChart3 size={22}/></span><h2>Analysis results</h2><p>Run a question to see PostgreSQL results, a chart and the report here.</p></section>}
          </div>
          <div className="side-column"><section className="card workflow"><div className="card-head"><div className="card-title"><span className="tile"><GitBranch size={18}/></span><div><h2>Workflow</h2><p>{job ? job.id.slice(0, 8) : 'Ready to run'}</p></div></div>{status && <span className={'status ' + status}>{job?.output?.type === 'paused' ? 'paused' : status}</span>}</div>
            <ol className="steps">{pipeline.map(([label, ...nodes], index) => {
              const done = nodes.some(node => events.some(event => event.payload.node === node));
              const pending = status === 'waiting' && job?.output?.type !== 'paused' && nodes.includes('review');
              return <li key={label} className={pending ? 'pending' : done ? 'done' : ''}><span>{done && !pending ? <Check size={14}/> : index + 1}</span><div>{label}<small>{pending ? 'Waiting for input' : done ? 'Complete' : 'Pending'}</small></div></li>;
            })}</ol>
            {(status === 'queued' || status === 'running') && <button className="secondary cancel" disabled={busy} onClick={() => void act('pause')}>Pause run</button>}
            {status === 'waiting' && job?.output?.type === 'paused' && <button className="primary cancel" disabled={busy} onClick={() => void act('resume')}>Resume run</button>}
            {job && status && !terminal.includes(status) && <button className="secondary cancel" disabled={busy} onClick={() => void act('cancel')}>Cancel run</button>}
          </section>
          <section className="card inspector"><div className="inspector-tabs"><button className={tab === 'activity' ? 'current' : ''} onClick={() => setTab('activity')}>Activity</button><button className={tab === 'sql' ? 'current' : ''} onClick={() => setTab('sql')}>SQL</button><button className={tab === 'diagnostics' ? 'current' : ''} onClick={() => setTab('diagnostics')}>Diagnostics</button></div>
            {connection && <p className="footnote" role="status">{connection}</p>}
            {tab === 'sql' ? <pre>{sqlText || 'SQL appears after the draft step.'}</pre> :
              tab === 'diagnostics' ? <div className="activity-list">
                {events.filter(event => event.payload.model_call || event.payload.feedback).map(event => <details key={event.id} className="run-detail">
                  <summary>{event.payload.model_call?.stage || event.payload.node}{event.payload.error_code ? ' · ' + event.payload.error_code : ''}</summary>
                  {event.payload.model_call && <small>{event.payload.model_call.model} · {event.payload.model_call.elapsed_ms ?? '—'} ms · {event.payload.model_call.total_tokens ?? '—'} tokens</small>}
                  {event.payload.feedback && <small>{event.payload.feedback}</small>}
                  {event.payload.candidates?.filter(candidate => candidate.sql).map((candidate, index) =>
                    <div key={index}><small>Attempt {candidate.attempt}, candidate {candidate.candidate} · {candidate.status}</small><pre>{candidate.sql}</pre></div>)}
                </details>)}
              </div> :
              <div className="activity-list">{events.length ? events.slice(-10).reverse().map(event => <div key={event.id}><span className="log-dot"/><div>{event.payload.node || event.kind}{event.payload.action ? ' · ' + event.payload.action : ''}{event.payload.error_code && ' · ' + event.payload.error_code}
                <small>{event.payload.tables?.join(', ') || new Date(event.created_at).toLocaleTimeString()}</small></div></div>) : <p>{lastNode || 'Run activity will appear here.'}</p>}</div>}
          </section></div>
        </div>
      </>}
      {['Run history', 'Approvals'].includes(page) && <><div className="heading"><div><h1>{page}</h1><p>{page === 'Approvals' ? 'Open a pending run to review SQL or answer a clarification.' : 'Open a previous run to inspect its results and event history.'}</p></div><button className="secondary" onClick={refreshHistory}>Refresh</button></div>
        <section className="card table-wrap"><table><thead><tr><th>Question</th><th>Status</th><th>Mode</th><th>Started</th><th>Run</th></tr></thead><tbody>
          {historyRows.map(item => <tr key={item.id}><td>{item.question}</td><td><span className={'status ' + item.status}>{item.status}</span></td><td>{item.mode}</td><td>{formatDate(item.created_at)}</td><td><button className="secondary" onClick={() => openRun(item.id, item)}>Open <ArrowRight size={14}/></button></td></tr>)}
          {!historyRows.length && <tr><td colSpan={5}>No runs to display.</td></tr>}
        </tbody></table></section></>}
      {page === 'Data catalog' && <><div className="heading"><div><h1>Data catalog</h1><p>Live schema metadata, business definitions, and data quality.</p>{connectionStatus && <p role="status">{connectionStatus}</p>}</div>
        <button className="secondary" onClick={() => {
          setConnectionStatus('');
          api<{dialect: string; version: string}>(token, '/api/catalog/validate', {method: 'POST'})
            .then(status => setConnectionStatus('Read-only ' + status.dialect + ' connection verified · ' + status.version)).catch(fail);
        }}>Test connection</button></div>
        {catalog && <div className="catalog-grid"><section className="card catalog"><h2>Tables · {catalog.schema}</h2>
          {catalog.tables.map(table => <details key={table.name}><summary><Table2 size={16}/>{table.name}<span>{table.columns.length} columns</span></summary><p>{table.description}</p>
            <div className="table-wrap"><table><thead><tr><th>Column</th><th>Type</th><th>Description</th></tr></thead><tbody>
              {table.columns.map(column => <tr key={column.name}><td>{column.name}</td><td>{column.type}{column.nullable ? ' · nullable' : ''}</td><td>{column.description || '—'}</td></tr>)}
            </tbody></table></div></details>)}</section>
          <div className="side-column"><section className="card catalog"><h2>Business metrics</h2>
            {Object.entries(catalog.metrics).map(([name, value]) => <div className="definition" key={name}><strong>{name.replaceAll('_', ' ')}</strong><p>{value}</p></div>)}</section>
            <section className="card catalog"><h2>Data quality</h2>{Object.entries(quality).map(([name, value]) => <div className="quality" key={name}><span>{name.replaceAll('_', ' ')}</span><strong>{value}</strong></div>)}</section>
            <section className="card catalog"><h2>Foreign keys</h2>{catalog.relationships.map(rel => <div className="definition" key={rel.definition}><strong>{rel.source} → {rel.target}</strong><p>{rel.definition}</p></div>)}</section>
          </div></div>}
      </>}
      {page === 'Monitoring' && <><div className="heading"><div><h1>Monitoring</h1><p>Persisted run counts and completed-run turnaround.</p></div>
        {me.role === 'approver' && <button className="secondary" onClick={() => api<string>(token, '/metrics').then(setMetrics).catch(fail)}>Refresh</button>}</div>
        {!!comparisons.length && <section className="card monitor"><h2>Frozen evaluation results</h2>
          <div className="table-wrap"><table><thead><tr><th>Suite</th><th>Variant</th><th>Model</th><th>Correct</th><th>P95</th></tr></thead>
            <tbody>{comparisons.map(row => <tr key={row.suite + row.variant + row.model}><td>{row.suite}</td><td>{row.variant}</td><td>{row.model}</td><td>{row.correct}/{row.n}</td><td>{row.p95_s} s</td></tr>)}</tbody></table></div>
        </section>}
        <section className="card monitor">{me.role === 'approver' ? <pre>{metrics || 'Waiting for metrics…'}</pre> : <p>Monitoring is available to workspace approvers.</p>}</section></>}
    </main></div>
  </div>;
}

createRoot(document.getElementById('root')!).render(<App/>);
