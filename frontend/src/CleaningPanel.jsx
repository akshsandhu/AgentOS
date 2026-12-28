import React, { useState } from 'react';

function downloadCSV(text, filename) {

  const blob = new Blob(
    [text],
    { type: 'text/csv;charset=utf-8' }
  );

  const url = URL.createObjectURL(blob);

  const link = document.createElement('a');

  link.href = url;

  link.download = filename;

  document.body.appendChild(link);

  link.click();

  link.remove();

  setTimeout(
    () => URL.revokeObjectURL(url),
    1000
  );
}

function score(value) {

  return value == null
    ? 'N/A'
    : Number(value).toFixed(2) + '%';
}

export default function CleaningPanel({ jobId, profile }) {

  const [removeDuplicates, setRemoveDuplicates] = useState(true);

  const [required, setRequired] = useState([]);

  const [preview, setPreview] = useState(null);

  const [busy, setBusy] = useState(false);

  const [error, setError] = useState('');

  function changeRequired(name, checked) {

    setPreview(null);

    setRequired(prev =>
      checked
        ? [...prev, name]
        : prev.filter(item => item !== name)
    );
  }

  async function generatePreview() {

    if (!jobId || busy) return;

    setPreview(null);

    setError('');

    setBusy(true);

    try {

      const response = await fetch(

        '/api/jobs/' +
        encodeURIComponent(jobId) +
        '/clean-preview',

        {
          method: 'POST',

          headers: {
            'Content-Type': 'application/json'
          },

          body: JSON.stringify({
            source: profile.source,
            remove_exact_duplicates: removeDuplicates,
            required_columns: required
          })
        }

      );

      const data = await response.json();

      if (!response.ok) {

        throw new Error(

          typeof data.detail === 'string'

            ? data.detail

            : 'Cleaning preview failed.'

        );
      }

      setPreview(data);

    } catch (e) {

      setError(e.message);

    } finally {

      setBusy(false);

    }

  }

  if (!jobId) return null;

  if (profile.truncated || profile.malformed_rows > 0) {

    return (

      <div className="aq-card">

        <h3>Data cleaning</h3>

        <p className="notice">
          Cleaning requires a complete profile
          without malformed rows.
        </p>

      </div>

    );

  }

  const baseName = profile.source
    .replace(/[^a-z0-9_.-]+/gi, '_')
    .replace(/\.csv$/i, '')
    .slice(0, 100);

  const summary = preview?.summary;

  return (

    <div className="aq-card">

      <h3>Data cleaning</h3>

      <label className="aq-picker">

        <input
          type="checkbox"
          checked={removeDuplicates}
          disabled={busy}

          onChange={e => {

            setRemoveDuplicates(e.target.checked);

            setPreview(null);

          }}
        />

        Quarantine exact duplicates

      </label>

      <p className="aq-muted">

        Select required columns. Records containing blanks
        in any selected column will be quarantined.

      </p>

      <div className="aq-scroll">

        {(profile.fields || []).map(field => (

          <label
            className="aq-picker"
            key={field.name}
          >

            <input

              type="checkbox"

              checked={required.includes(field.name)}

              disabled={busy}

              onChange={e =>
                changeRequired(
                  field.name,
                  e.target.checked
                )
              }

            />

            {field.name}

          </label>

        ))}

      </div>

      <button

        className="run"

        disabled={busy}

        onClick={generatePreview}

      >

        {
          busy
            ? 'Preparing preview...'
            : 'Preview cleaning'
        }

      </button>

      {error && (
        <p className="error">{error}</p>
      )}

      {summary && (

        <>

          <h4>Cleaning preview</h4>

          <div className="aq-metrics">

            {[

              ['Original rows', summary.input_rows],

              ['Clean rows', summary.clean_rows],

              ['Quarantined rows', summary.quarantined_rows],

              [
                'Exact duplicates',
                summary.exact_duplicates_quarantined
              ],

              [
                'Missing required',
                summary.missing_required_quarantined
              ],

              [
                'Quality before',
                score(summary.quality_before)
              ],

              [
                'Quality after',
                score(summary.quality_after)
              ]

            ].map(([label, value]) => (

              <div className="aq-metric" key={label}>

                <span>{label}</span>

                <strong>{value}</strong>

              </div>

            ))}

          </div>

          <p className="notice">

            The original file is unchanged.

            No missing values are imputed and no
            statistical outliers are automatically removed.

            CSV values are preserved; import untrusted
            CSV data as text rather than opening it
            as spreadsheet formulas.

          </p>

          <div className="composer-footer">

            <button

              className="run"

              onClick={() =>
                downloadCSV(
                  preview.clean_csv,
                  baseName + '_cleaned.csv'
                )
              }

            >

              Download cleaned CSV

            </button>

            <button

              className="run"

              onClick={() =>
                downloadCSV(
                  preview.quarantine_csv,
                  baseName + '_quarantine.csv'
                )
              }

            >

              Download quarantine CSV

            </button>

          </div>

        </>

      )}

    </div>

  );
}