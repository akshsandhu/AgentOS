import './styles.css';
import ReportExports from './ReportExports.jsx';

import Profiles from './Profiles.jsx';
import SQLPanel from './SQLPanel.jsx';

import React, { useEffect, useState, useRef } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Activity,
  ArrowRight,
  Bot,
  CheckCircle2,
  ChevronRight,
  Circle,
  Code2,
  Database,
  FileText,
  FolderOpen,
  LayoutGrid,
  ListChecks,
  LoaderCircle,
  Plus,
  Search,
  ShieldCheck,
  Upload,
  X,
  AlertCircle,
  PanelLeft,
  Network
} from 'lucide-react';

import './styles.css';

const iconMap = {
  'Supervisor': Network,
  'Research': Search,
  'Data analyst': Database,
  'Coding': Code2,
  'Reviewer': ShieldCheck,
  'Report': FileText
};

const tabs = [
  'Report',
  'Evidence',
  'Data',
  'Code',
  'Review',
  'Plan'
];

const defaults = [
  'Supervisor',
  'Research',
  'Data analyst',
  'Coding',
  'Reviewer',
  'Report'
];

const example =
  'Analyse the uploaded sales dataset, identify missing values and duplicate rows, and recommend data quality checks using the policy document.';

async function api(path, options) {
  const res = await fetch('/api' + path, options);

  let data;

  try {
    data = await res.json();
  } catch {
    throw new Error(
      'Backend returned an unexpected response (HTTP ' +
      res.status +
      ').'
    );
  }

  if (!res.ok) {
    throw new Error(
      typeof data.detail === 'string'
        ? data.detail
        : 'Request failed. Check your inputs.'
    );
  }

  return data;
}

function TextReport({ content }) {

  return (
    <div className="report-text">

      {String(content || '').split('\n').map((line, i) => {

        if (line.startsWith('# ')) {
          return <h2 key={i}>{line.slice(2)}</h2>;
        }

        if (line.startsWith('## ')) {
          return <h3 key={i}>{line.slice(3)}</h3>;
        }

        if (/^#{3,6} /.test(line)) {
          return (
            <h3 key={i}>
              {line.replace(/^#{3,6} /, '')}
            </h3>
          );
        }

        if (/^[-*] /.test(line)) {
          return (
            <p className="bullet" key={i}>
              {line.slice(2)}
            </p>
          );
        }

        if (line.trim()) {
          return (
            <p key={i}>
              {line.replace(/\*\*/g, '')}
            </p>
          );
        }

        return null;

      })}

    </div>
  );
}



function ExecutionPanel({ job, onUpdated }) {

  const [preview, setPreview] = useState(null);
  const [approved, setApproved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const execution = job.result?.execution;

  const repairHistory =
    job.result?.execution_repairs || [];

  const canRepair =
    job.mode === 'LLM' &&
    execution &&
    ['failed', 'timeout', 'output_limit']
      .includes(execution.status) &&
    repairHistory.length < 2;

  async function prepare() {

    setBusy(true);
    setError('');
    setApproved(false);
    setPreview(null);

    try {

      const data = await api(
        '/jobs/' + job.id + '/execution-preview'
      );

      setPreview(data);

    } catch (e) {

      setError(e.message);

    } finally {

      setBusy(false);
    }
  }

  async function runCode() {

    if (!approved || !preview || busy) return;

    setApproved(false);
    setBusy(true);
    setError('');

    try {

      const updated = await api(
        '/jobs/' + job.id + '/execute',
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json'
          },
          body: JSON.stringify({
            approved: true,
            code_hash: preview.code_hash
          })
        }
      );

      onUpdated(updated);

      setPreview(null);

    } catch (e) {

      setError(e.message);

    } finally {

      setBusy(false);
    }
  }

  async function requestRepair() {

    if (!canRepair || busy) return;

    setBusy(true);
    setError('');
    setApproved(false);
    setPreview(null);

    try {

      const updated = await api(
        '/jobs/' + job.id + '/repair',
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json'
          },
          body: JSON.stringify({
            approved: true,
            code_hash: execution.code_hash
          })
        }
      );

      onUpdated(updated);

    } catch (e) {

      setError(e.message);

    } finally {

      setBusy(false);
    }
  }

  if (!job.result?.route?.includes('Coding')) {
    return null;
  }

  return (

    <section className="execution-panel">

      <h3>Docker Execution Agent</h3>

      <p className="notice">
        Review the exact Python code before execution.
      </p>

      <p>
        Execution repairs: {repairHistory.length} / 2
      </p>

      <button
        className="run"
        onClick={prepare}
        disabled={busy}
      >
        Preview executable code
      </button>

      {error && (
        <p className="error">{error}</p>
      )}

      {busy && (
        <p className="notice">
          Processing request...
        </p>
      )}

      {preview && (

        <div>

          <pre>{preview.code}</pre>

          <label className="mode-label">

            <input
              type="checkbox"
              checked={approved}
              disabled={busy}
              onChange={e =>
                setApproved(e.target.checked)
              }
            />

            I have reviewed and approve this exact code.

          </label>

          <button
            className="run"
            disabled={!approved || busy}
            onClick={runCode}
          >
            Execute approved code
          </button>

        </div>

      )}

      {execution && (

        <div className="execution-result">

          <h3>Execution result</h3>

          <p>Status: {execution.status}</p>

          <p>
            Exit code: {execution.exit_code ?? 'N/A'}
          </p>

          <p>
            Duration: {execution.duration_seconds ?? 'N/A'}s
          </p>

          <pre>{execution.output}</pre>

          <p>{execution.message}</p>

          {canRepair && (

            <>

              <p className="notice">
                Requesting correction sends the generated
                code and execution error to Gemini.
              </p>

              <button
                className="run"
                disabled={busy}
                onClick={requestRepair}
              >
                Request AI correction
              </button>

            </>

          )}

        </div>

      )}

      {repairHistory.length > 0 && (

        <div className="execution-result">

          <h3>Correction history</h3>

          {repairHistory.map((repair, i) => (

            <div key={i}>

              <h4>
                Repair {repair.repair_number}
              </h4>

              <p>
                Previous status:
                {' '}
                {repair.previous_execution.status}
              </p>

              <pre>
                {repair.previous_execution.output}
              </pre>

              <p>
                Review verdict: {repair.review_verdict}
              </p>

              <p>{repair.feedback}</p>

            </div>

          ))}

          {!execution && (

            <p className="notice">
              Corrected code is ready for review.
              Fresh approval is required before execution.
            </p>

          )}

        </div>

      )}

    </section>

  );
}


function App() {

  const [config, setConfig] = useState({
    engine: 'Connecting',
    stages: defaults,
    llm_available: false
  });

  const [files, setFiles] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [selected, setSelected] = useState([]);

  const [question, setQuestion] = useState('');
  const [useLLM, setUseLLM] = useState(false);
  const [job, setJob] = useState(null);

  const [tab, setTab] = useState('Report');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [sidebar, setSidebar] = useState(false);

  const runToken = useRef(0);
  const fileInput = useRef(null);

  const busy =
    job && ['queued', 'running'].includes(job.status);

  const activeJob = job?.id;

  const refresh = () =>
    Promise.all([
      api('/config'),
      api('/files'),
      api('/jobs')
    ])
      .then(([c, f, j]) => {

        setConfig(c);
        setFiles(f);
        setJobs(j);

      })
      .catch(e => setError(e.message));

  useEffect(() => {
    refresh();
  }, []);

  useEffect(() => {

    if (!activeJob || !busy) return;

    let stopped = false;
    let pending = false;

    const timer = setInterval(async () => {

      if (pending) return;

      pending = true;

      try {

        const data = await api('/jobs/' + activeJob);

        if (!stopped) {

          setJob(previous =>
            previous?.id === data.id
              ? data
              : previous
          );

          if (!['queued', 'running'].includes(data.status)) {

            setJobs(old =>
              old.map(j =>
                j.id === data.id
                  ? { ...j, status: data.status }
                  : j
              )
            );
          }
        }

      } catch (e) {

        if (!stopped) {
          setError(e.message);
        }

      } finally {

        pending = false;
      }

    }, 700);

    return () => {

      stopped = true;
      clearInterval(timer);
    };

  }, [activeJob, busy]);

  const toggle = id =>

    setSelected(s =>
      s.includes(id)
        ? s.filter(x => x !== id)
        : s.length < 10
          ? [...s, id]
          : s
    );

  async function upload(list) {

    setUploading(true);
    setError('');

    try {

      for (const f of Array.from(list)) {

        const form = new FormData();

        form.append('file', f);

        const added = await api('/files', {
          method: 'POST',
          body: form
        });

        setFiles(old => [added, ...old]);

        setSelected(s =>
          s.length < 10
            ? [...s, added.id]
            : s
        );
      }

    } catch (e) {

      setError(e.message);

    } finally {

      setUploading(false);

      if (fileInput.current) {
        fileInput.current.value = '';
      }
    }
  }

  async function submit(e) {

    e.preventDefault();

    if (
      question.trim().length < 3 ||
      loading ||
      busy
    ) return;

    setLoading(true);
    setError('');
    setTab('Report');

    const token = ++runToken.current;

    try {

      const data = await api('/jobs', {

        method: 'POST',

        headers: {
          'Content-Type': 'application/json'
        },

        body: JSON.stringify({
          question,
          file_ids: selected,
          use_llm: useLLM
        })

      });

      if (token === runToken.current) {

        setJob(data);
        setJobs(old => [data, ...old]);
      }

    } catch (e) {

      setError(e.message);

    } finally {

      setLoading(false);
    }
  }

  async function openJob(id) {

    const token = ++runToken.current;

    setError('');
    setSidebar(false);

    try {

      const d = await api('/jobs/' + id);

      if (token === runToken.current) {

        setJob(d);
        setQuestion(d.question);
        setTab('Report');
        setSelected(d.file_ids);

        setUseLLM(
          d.mode === 'LLM' &&
          config.llm_available
        );
      }

    } catch (e) {

      setError(e.message);
    }
  }

  function reset() {

    runToken.current++;

    setJob(null);
    setQuestion('');
    setTab('Report');
    setError('');
    setSelected([]);
    setSidebar(false);
  }

  const results = job?.result;

  const eventFor = agent =>

    job?.events
      ?.filter(ev => ev.agent === agent)
      .at(-1);

  const statusFor = agent => {

    const event = eventFor(agent);

    if (event) return event.status;

    if (
      job?.status === 'completed' &&
      Array.isArray(results?.route) &&
      agent !== 'Supervisor' &&
      !results.route.includes(agent)
    ) {
      return 'skipped';
    }

    return 'idle';
  };

  const done = config.stages.filter(
    a => statusFor(a) === 'done'
  ).length;

  const skipped = config.stages.filter(
    a => statusFor(a) === 'skipped'
  ).length;

  const progress = config.stages.length
    ? 100 * (done + skipped) / config.stages.length
    : 0;

  return (

    <div className="shell">

      <aside className={'sidebar ' + (sidebar ? 'open' : '')}>

        <div className="brand">

          <div className="brand-icon">
            <Network size={22} />
          </div>

          <div>
            AgentOS
            <small>AI workspace</small>
          </div>

        </div>

        <button
          className="new"
          onClick={reset}
        >
          <Plus size={18} />
          New task
        </button>

        <div className="side-label">
          Workspace
        </div>

        <button
          className="nav active"
          onClick={() => {

            document.getElementById('objective')
              .scrollIntoView({ behavior: 'smooth' });

            setSidebar(false);
          }}
        >
          <LayoutGrid size={17} />
          Tasks
          <span>{jobs.length}</span>
        </button>

        <button
          className="nav"
          onClick={() => {

            document.getElementById('resources')
              .scrollIntoView({ behavior: 'smooth' });

            setSidebar(false);
          }}
        >
          <FolderOpen size={17} />
          Local files
          <span>{files.length}</span>
        </button>

        <div className="side-label history-label">
          Recent tasks
        </div>

        <div className="history">

          {jobs.length ? (

            jobs.map(j => (

              <button
                key={j.id}
                className={
                  'history-item ' +
                  (j.id === activeJob ? 'selected' : '')
                }
                onClick={() => openJob(j.id)}
              >

                <span className={'status-dot ' + j.status} />

                <span>{j.question}</span>

              </button>

            ))

          ) : (

            <p className="muted">
              Your tasks will appear here.
            </p>

          )}

        </div>

        <div className="side-bottom">

          <div className="connection">

            <span className="status-dot completed" />

            {config.engine}

          </div>

          <p>
            {config.llm_available
              ? 'Model configured'
              : 'Local demo · No API key required'}
          </p>

        </div>

      </aside>


      <main>

        <header>

          <button
            className="mobile-menu"
            onClick={() => setSidebar(!sidebar)}
            aria-label="Toggle sidebar"
          >
            <PanelLeft size={20} />
          </button>

          <div className="breadcrumbs">

            Workspace

            <ChevronRight size={14} />

            <strong>Task console</strong>

          </div>

          <span className="local-label">

            <span className="status-dot completed" />

            Local workspace

          </span>

        </header>


        <div className="content">

          <div className="intro">

            <div>

              <h1>Task workspace</h1>

              <p>
                Plan, analyse and review your work
                with a coordinated agent team.
              </p>

            </div>

            <div className="agent-count">

              <Bot size={20} />

              <strong>6</strong>

              agents

            </div>

          </div>


          {error && (

            <div className="alert" role="alert">

              <AlertCircle size={18} />

              {error}

              <button
                onClick={() => setError('')}
                aria-label="Dismiss"
              >
                <X size={16} />
              </button>

            </div>

          )}


          <div className="workspace">

            <div className="primary">

              <section
                className="panel task-panel"
                id="objective"
              >

                <div className="panel-heading">

                  <div>

                    <h2>Objective</h2>

                    <p>
                      Describe the task you want the team
                      to complete.
                    </p>

                  </div>

                  <button
                    className="text-button"
                    onClick={() => setQuestion(example)}
                  >
                    Use example
                  </button>

                </div>


                <form onSubmit={submit}>

                  <textarea
                    aria-label="Task objective"
                    placeholder="Analyse a dataset, produce a report, or plan an implementation…"
                    value={question}
                    onChange={e => setQuestion(e.target.value)}
                    maxLength={4000}
                    rows={5}
                  />

                  <div className="composer-footer">

                    <label className="mode-label">

                      <input
                        type="checkbox"
                        checked={useLLM}
                        onChange={e =>
                          setUseLLM(e.target.checked)
                        }
                        disabled={!config.llm_available}
                      />

                      Use configured LLM

                    </label>

                    <button
                      className="run"
                      disabled={
                        loading ||
                        busy ||
                        question.trim().length < 3
                      }
                    >

                      {loading || busy ? (

                        <LoaderCircle
                          className="spin"
                          size={17}
                        />

                      ) : (

                        <ArrowRight size={17} />

                      )}

                      {busy
                        ? 'Running'
                        : loading
                          ? 'Starting'
                          : 'Run agents'}

                    </button>

                  </div>

                  {useLLM && (

                    <p className="notice">
                      The configured provider receives
                      your objective and selected evidence.
                      Use only approved data.
                    </p>

                  )}

                </form>

              </section>


              <section className="panel output">

                <div className="panel-heading">

                  <div>

                    <h2>Task output</h2>

                    <p>

                      {job
                        ? job.mode + ' mode · ' + job.engine
                        : 'Results from completed agent stages'}

                    </p>

                  </div>

                  {job && (

                    <span className={'state-pill ' + job.status}>

                      {job.status}

                    </span>

                  )}

                </div>
                {job?.status === 'completed' && (
  <ReportExports
    key={job.id}
    jobId={job.id}
  />
)}




                <nav
                  className="tabs"
                  aria-label="Output sections"
                >

                  {tabs.map(t => (

                    <button
                      key={t}
                      onClick={() => setTab(t)}
                      className={tab === t ? 'active' : ''}
                    >
                      {t}
                    </button>

                  ))}

                </nav>


                <div className="output-body">

                  {job?.status === 'failed' ? (

                    <div className="empty">

                      <AlertCircle />

                      <p>{job.error || 'Task failed'}</p>

                    </div>

                  ) : !results ? (

                    <div className="empty">

                      <div className="empty-icon">

                        {busy ? (

                          <LoaderCircle
                            className="spin"
                            size={28}
                          />

                        ) : (

                          <ListChecks size={28} />

                        )}

                      </div>

                      <h3>

                        {busy
                          ? 'Agents are working'
                          : 'Ready for your first task'}

                      </h3>

                      <p>

                        {busy
                          ? 'Watch the agent stages update in the activity panel.'
                          : 'Add an objective, choose relevant files, and run the workflow.'}

                      </p>

                    </div>

                  ) : tab === 'Report' ? (

                    <TextReport content={results.report} />

                  ) : tab === 'Plan' ? (

                    <TextReport content={results.plan} />

                  ) : tab === 'Review' ? (

                    <TextReport content={results.review} />

                  ) : tab === 'Code' ? (

                    <>

                      <p className="notice">
                        Review generated code before executing it.
                      </p>

                      <pre>
                        {results.code || 'No code proposal is available.'}
                      </pre>

                      {job.status === 'completed' && (

                        <ExecutionPanel
                          key={job.id}
                          job={job}
                          onUpdated={updated =>

                            setJob(previous =>
                              previous?.id === updated.id
                                ? updated
                                : previous
                            )

                          }
                        />

                      )}

                    </>

                  ) : tab === 'Data' ? (

                    <>
  <SQLPanel
    key={'sql-' + job.id}
    jobId={job.id}
  />

  <Profiles
    key={job.id}
    profiles={results.profiles || []}
    jobId={job.id}
  />
</>

                  ) : (

                    <>

                      <TextReport
                        content={results.research}
                      />

                      {results.evidence?.map((e, i) => (

                        <article
                          className="evidence"
                          key={i}
                        >

                          <h3>

                            <FileText size={16} />

                            {e.source}

                          </h3>

                          <small>

                            Character offset {e.offset}
                            {' · '}
                            Retrieval score {e.score}

                          </small>

                          <p>{e.excerpt}</p>

                        </article>

                      ))}

                    </>

                  )}

                </div>

              </section>

            </div>


            <div className="secondary">

              <section className="panel activity">

                <div className="panel-heading">

                  <div>

                    <h2>Agent activity</h2>

                    <p>
                      {done} completed · {skipped} skipped
                    </p>

                  </div>

                  <Activity size={20} />

                </div>


                <div className="progress">

                  <div
                    style={{
                      width: progress + '%'
                    }}
                  />

                </div>


                <div className="stage-list">

                  {config.stages.map(agent => {

                    const status = statusFor(agent);

                    const Icon = iconMap[agent] || Bot;

                    const label = {

                      done: 'Completed',
                      running: 'Working',
                      skipped: 'Skipped',
                      failed: 'Failed',
                      idle: 'Waiting'

                    }[status] || 'Waiting';

                    return (

                      <div
                        className={'stage ' + status}
                        key={agent}
                      >

                        <span className="stage-icon">

                          <Icon size={19} />

                        </span>

                        <div>

                          <strong>{agent}</strong>

                          <small>{label}</small>

                        </div>

                        {status === 'done' ? (

                          <CheckCircle2
                            className="success"
                            size={19}
                          />

                        ) : status === 'running' ? (

                          <LoaderCircle
                            className="spin running-color"
                            size={19}
                          />

                        ) : status === 'failed' ? (

                          <AlertCircle
                            className="error"
                            size={19}
                          />

                        ) : (

                          <Circle
                            size={16}
                            className="idle-icon"
                          />

                        )}

                      </div>

                    );

                  })}

                </div>

              </section>


              <section
                className="panel resources"
                id="resources"
              >

                <div className="panel-heading">

                  <div>

                    <h2>Knowledge &amp; data</h2>

                    <p>
                      {selected.length} selected for this task
                    </p>

                  </div>

                  <FolderOpen size={20} />

                </div>


                <button
                  className="upload"
                  disabled={uploading}
                  onClick={() => fileInput.current.click()}
                >

                  <Upload size={19} />

                  <span>

                    {uploading
                      ? 'Uploading…'
                      : 'Upload files'}

                    <small>
                      CSV, XLSX, TXT, MD, PDF · max 2 MiB each
                    </small>

                  </span>

                </button>


                <input
                  ref={fileInput}
                  hidden
                  type="file"
                  accept=".csv,.txt,.md,.pdf,.xlsx"
                  multiple
                  onChange={e =>
                    upload(e.target.files)
                  }
                />


                <div className="file-list">

                  {files.length ? (

                    files.map(f => (

                      <label
                        className="file"
                        key={f.id}
                      >

                        <FileText size={17} />

                        <span title={f.name}>

                          {f.name}

                          <small>

                            {Math.max(
                              1,
                              Math.round(f.bytes / 1024)
                            )} KB

                          </small>

                        </span>

                        <input
                          type="checkbox"
                          checked={selected.includes(f.id)}
                          onChange={() => toggle(f.id)}
                        />

                      </label>

                    ))

                  ) : (

                    <p className="muted">

                      Upload data or notes to ground
                      your task in local evidence.

                    </p>

                  )}

                </div>

              </section>

            </div>

          </div>

        </div>

      </main>

    </div>

  );
}

createRoot(
  document.getElementById('root')
).render(<App />);