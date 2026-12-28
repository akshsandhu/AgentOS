import React, { useEffect, useState } from 'react';
import './sql.css';
import SQLCharts from './SQLCharts.jsx';

async function requestJSON(url, options = {}) {

  const response = await fetch(url, options);
  const data = await response.json();

  if (!response.ok) {
    throw new Error(
      typeof data.detail === 'string'
        ? data.detail
        : 'Request failed (' + response.status + ').'
    );
  }

  return data;
}


function downloadResults(result) {

  const quote = value =>
    '"' + String(value ?? '').replace(/"/g, '""') + '"';

  const csv = [
    result.columns,
    ...result.rows
  ]
    .map(row => row.map(quote).join(','))
    .join('\r\n');

  const url = URL.createObjectURL(
    new Blob([csv], {
      type: 'text/csv;charset=utf-8'
    })
  );

  const a = document.createElement('a');

  a.href = url;
  a.download = 'agentos_sql_results.csv';

  document.body.appendChild(a);

  a.click();
  a.remove();

  setTimeout(
    () => URL.revokeObjectURL(url),
    1000
  );
}


export default function SQLPanel({ jobId }) {

  const [schema, setSchema] = useState(null);

  const [question, setQuestion] = useState('');

  const [consent, setConsent] = useState(false);

  const [sql, setSQL] = useState(
    'SELECT *\nFROM t1\nLIMIT 20;'
  );

  const [approved, setApproved] = useState(false);

  const [busy, setBusy] = useState('');

  const [draft, setDraft] = useState(null);

  const [result, setResult] = useState(null);

  const [error, setError] = useState('');

  const base = '/api/jobs/' + encodeURIComponent(jobId);

  const available = Boolean(schema?.tables?.length);


  useEffect(() => {

    const controller = new AbortController();

    setSchema(null);
    setError('');

    requestJSON(
      base + '/sql-schema',
      {
        signal: controller.signal
      }
    )
      .then(setSchema)
      .catch(e => {

        if (e.name !== 'AbortError') {
          setError(e.message);
        }

      });

    return () => controller.abort();

  }, [base]);


  function changeSQL(value) {

    setSQL(value);

    setApproved(false);

    setResult(null);

    setDraft(null);

    setError('');
  }


  async function generateSQL() {

    if (
      busy ||
      !available ||
      !consent ||
      question.trim().length < 3
    ) {
      return;
    }

    setBusy('generate');
    setSQL('');

    setConsent(false);

    setApproved(false);

    setResult(null);

    setDraft(null);

    setError('');

    try {

      const data = await requestJSON(
        base + '/sql-generate',
        {
          method: 'POST',

          headers: {
            'Content-Type': 'application/json'
          },

          body: JSON.stringify({
            question: question.trim(),
            use_llm: true
          })
        }
      );

      if (data.status === 'cannot_answer') {

        setError(data.message);

        return;
      }

      if (
        data.status !== 'ok' ||
        typeof data.sql !== 'string'
      ) {
        throw new Error(
          'Unexpected SQL generation response.'
        );
      }

      setSQL(data.sql);

      setDraft(data);

    } catch (e) {

      setError(e.message);

    } finally {

      setBusy('');
    }
  }


  async function executeSQL() {

    if (
      busy ||
      !available ||
      !approved ||
      !sql.trim()
    ) {
      return;
    }

    setBusy('run');

    setApproved(false);

    setResult(null);

    setError('');

    try {

      const data = await requestJSON(
        base + '/sql-query',
        {
          method: 'POST',

          headers: {
            'Content-Type': 'application/json'
          },

          body: JSON.stringify({
            sql,
            approved: true
          })
        }
      );

      setResult(data);

    } catch (e) {

      setError(e.message);

    } finally {

      setBusy('');
    }
  }


  return (

    <section className="aq-card sql-panel">

      <h3>SQL workspace</h3>

      {!schema && !error && (
        <p className="aq-muted">
          Loading tables...
        </p>
      )}


      {schema && (

        <>

          <h4>Available tables</h4>

          {!available && (
            <p>
              No eligible SQL tables for this task.
            </p>
          )}

          {schema.tables.map(table => (

            <details
              className="sql-schema"
              key={table.table}
            >

              <summary>
                {table.table} — {table.source}
                {' '}({table.rows} rows)
              </summary>

              <ul>

                {table.columns.map(col => {

                  const actual = result?.tables
                    ?.find(t => t.table === table.table)
                    ?.columns
                    ?.find(c => c.name === col.name);

                  return (

                    <li key={col.name}>

                      {col.name} — {
                        actual?.type ||
                        col.profile_type ||
                        'unknown'
                      }

                    </li>
                  );
                })}

              </ul>

            </details>
          ))}

          {schema.skipped?.map((item, i) => (

            <p className="aq-warn" key={i}>

              Skipped {item.source}: {item.reason}

            </p>
          ))}

        </>
      )}


      {available && (

        <>

          <div className="sql-section">

            <h4>Ask your data</h4>

            <label htmlFor="sql-question">
              Natural-language question
            </label>

            <textarea
              id="sql-question"
              className="sql-question"
              value={question}
              maxLength={4000}
              placeholder="Which region has the highest total sales?"
              disabled={Boolean(busy)}
              onChange={e => {
                setQuestion(e.target.value);
                setConsent(false);
              }}
            />

            <label className="sql-check">

              <input
                type="checkbox"
                checked={consent}
                disabled={Boolean(busy)}
                onChange={e =>
                  setConsent(e.target.checked)
                }
              />

              Allow the configured LLM to receive
              my question and table schema.

            </label>

            <p className="aq-warn">

              Column names and source names are shared,
              but dataset rows are not. Only use approved
              metadata and questions.

            </p>

            <button
              type="button"
              className="sql-button"
              disabled={
                Boolean(busy) ||
                !consent ||
                question.trim().length < 3
              }
              onClick={generateSQL}
            >

              {busy === 'generate'
                ? 'Generating SQL...'
                : 'Generate SQL'
              }

            </button>

          </div>


          {draft && (

            <div className="sql-section">

              <h4>Generated query explanation</h4>

              <p>{draft.explanation}</p>

              {draft.assumptions?.length > 0 && (

                <ul>

                  {draft.assumptions.map((a, i) => (

                    <li key={i}>{a}</li>

                  ))}

                </ul>
              )}

              <p className="aq-warn">

                AI-generated SQL is not yet verified
                or executed.

              </p>

            </div>
          )}


          <label htmlFor="sql-editor">
            SQL query
          </label>

          <textarea
            id="sql-editor"
            className="sql-editor"
            value={sql}
            maxLength={12000}
            spellCheck={false}
            disabled={Boolean(busy)}
            onChange={e =>
              changeSQL(e.target.value)
            }
          />

          <label className="sql-check">

            <input
              type="checkbox"
              checked={approved}
              disabled={Boolean(busy)}
              onChange={e =>
                setApproved(e.target.checked)
              }
            />

            I approve execution of this exact SQL query.

          </label>

          <button
            type="button"
            className="sql-button"
            disabled={
              Boolean(busy) ||
              !approved ||
              !sql.trim()
            }
            onClick={executeSQL}
          >

            {busy === 'run'
              ? 'Running SQL...'
              : 'Run SQL'
            }

          </button>

        </>
      )}


      {error && (

        <p className="sql-error" role="alert">

          {error}

        </p>
      )}


      {result && (

        <div
          className="sql-section"
          aria-live="polite"
        >

          <h4>SQL execution result</h4>

          <p>Status: {result.status}</p>

          {result.duration_seconds != null && (

            <p>
              Duration: {result.duration_seconds}s
            </p>

          )}

          {result.status !== 'success' ? (

            <p className="sql-error">

              {result.message || 'Execution failed.'}

            </p>

          ) : (

            <>

              <p>
                Returned rows: {result.returned_rows}
              </p>

              {(
                result.rows_truncated ||
                result.cells_truncated
              ) && (

                <p className="aq-warn">

                  Results were truncated by the
                  preview limits.

                </p>

              )}

              <SQLCharts
  result={result}
  jobId={jobId}
  sql={sql}
/>

              <div className="sql-scroll">

                <table className="sql-table">

                  <thead>

                    <tr>

                      {result.columns.map((col, i) => (

                        <th key={i}>{col}</th>

                      ))}

                    </tr>

                  </thead>

                  <tbody>

                    {result.rows.map((row, i) => (

                      <tr key={i}>

                        {row.map((value, j) => (

                          <td key={j}>

                            {value == null
                              ? 'NULL'
                              : String(value)
                            }

                          </td>

                        ))}

                      </tr>

                    ))}

                  </tbody>

                </table>

              </div>


              <button
                type="button"
                className="sql-button"
                onClick={() =>
                  downloadResults(result)
                }
              >

                Download results CSV

              </button>

              <p className="aq-warn">

                This downloads the returned preview.
                Import untrusted CSV values as text.
                Successful execution does not guarantee
                the query answers your question.

              </p>

            </>
          )}

        </div>
      )}

    </section>
  );
}