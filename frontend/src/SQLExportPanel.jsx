import React, { useState } from 'react';


export default function SQLExportPanel({
  jobId,
  sql,
  result,
  chart = null
}) {

  const [busy, setBusy] = useState('');

  const [message, setMessage] = useState('');

  const [error, setError] = useState('');


  async function download(kind) {

    if (
      busy ||
      result?.status !== 'success'
    ) {
      return;
    }

    setBusy(kind);

    setMessage('');

    setError('');

    try {

      const response = await fetch(

        '/api/jobs/' +

        encodeURIComponent(jobId) +

        '/sql-export/' +

        kind,

        {
          method: 'POST',

          headers: {
            'Content-Type': 'application/json'
          },

          body: JSON.stringify({

            sql,

            columns: result.columns,

            rows: result.rows,

            rows_truncated: Boolean(
              result.rows_truncated
            ),

            cells_truncated: Boolean(
              result.cells_truncated
            ),

            duration_seconds:
              result.duration_seconds ?? null,

            chart

          })
        }

      );

      if (!response.ok) {

        const data = await response.json()
          .catch(() => ({}));

        throw new Error(

          typeof data.detail === 'string'

            ? data.detail

            : 'Export failed (' +
              response.status + ').'

        );
      }

      const url = URL.createObjectURL(
        await response.blob()
      );

      const a = document.createElement('a');

      a.href = url;

      a.download = 'agentos_sql.' + kind;

      document.body.appendChild(a);

      a.click();

      a.remove();

      setTimeout(
        () => URL.revokeObjectURL(url),
        1000
      );

      setMessage(
        kind.toUpperCase() +
        ' download started.'
      );

    } catch (e) {

      setError(e.message);

    } finally {

      setBusy('');

    }
  }


  return (

    <div className="sql-section">

      <h4>Export SQL analysis</h4>

      <p className="aq-muted">

        Downloads contain the current returned
        result preview. Charts use your selected
        settings. No query is re-executed.

      </p>

      <div style={{
        display: 'flex',
        gap: 10,
        flexWrap: 'wrap'
      }}>

        {[

          ['xlsx', 'Download Excel'],

          ['pdf', 'Download PDF'],

          ...(
            chart
              ? [['png', 'Download chart PNG']]
              : []
          )

        ].map(([kind, name]) => (

          <button

            key={kind}

            type="button"

            className="sql-button"

            disabled={Boolean(busy)}

            onClick={() => download(kind)}

          >

            {busy === kind
              ? 'Preparing...'
              : name
            }

          </button>

        ))}

      </div>

      {message && (

        <p role="status">

          {message}

        </p>

      )}

      {error && (

        <p
          className="sql-error"
          role="alert"
        >

          {error}

        </p>

      )}

    </div>

  );
}