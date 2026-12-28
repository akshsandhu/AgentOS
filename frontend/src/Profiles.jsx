import CleaningPanel from './CleaningPanel.jsx';
import React, { useState } from 'react';
import './analytics.css';

function format(value) {
  if (value == null || !Number.isFinite(Number(value))) {
    return 'N/A';
  }

  const n = Number(value);

  if (n !== 0 && (Math.abs(n) < 0.01 || Math.abs(n) >= 1e9)) {
    return n.toExponential(2);
  }

  return n.toLocaleString('en-IN', {
    maximumFractionDigits: 2
  });
}

function Metric({ label, value, tone = '' }) {
  return (
    <div className="aq-metric">
      <span>{label}</span>
      <strong className={tone}>{value}</strong>
    </div>
  );
}

function Bar({ label, value, tone = '' }) {

  const valid =
    value != null && Number.isFinite(Number(value));

  const percent = valid
    ? Math.max(0, Math.min(100, Number(value)))
    : 0;

  return (
    <div className="aq-bar">

      <div className="aq-bar-label">
        <span>{label}</span>

        <strong>
          {valid ? format(value) + '%' : 'N/A'}
        </strong>
      </div>

      <div
        className="aq-track"
        role="img"
        aria-label={
          label + ': ' +
          (valid ? format(value) + '%' : 'not available')
        }
      >
        <div
          className={'aq-fill ' + tone}
          style={{ width: percent + '%' }}
        />
      </div>

    </div>
  );
}



function PolicyChecks({ validations = [] }) {

  if (!validations.length) return null;

  return validations.map((v, i) => (

    <div className="aq-card" key={i}>

      <h3>Policy validation · {v.policy}</h3>

      {v.error ? (

        <p className="error">{v.error}</p>

      ) : (

        <>

          <div className="aq-metrics">

            <Metric
              label="Rows checked"
              value={format(v.rows_checked)}
            />

            <Metric
              label="Failed rules"
              value={format(v.failed_rules)}
            />

            <Metric
              label="Review rules"
              value={format(v.review_rules)}
            />

            <Metric
              label="Not evaluated"
              value={format(v.not_evaluated_rules)}
            />

          </div>

          {(v.truncated || v.malformed_rows > 0) && (

            <p className="notice">
              Partial coverage: truncated or malformed
              records are excluded.
            </p>

          )}

          <div className="table-wrap">

            <table>

              <thead>
                <tr>
                  <th>Rule</th>
                  <th>Column</th>
                  <th>Status</th>
                  <th>Count</th>
                  <th>Details</th>
                </tr>
              </thead>

              <tbody>

                {(v.rules || []).map(r => (

                  <tr key={r.id}>

                    <td>{r.id} · {r.type}</td>

                    <td>{r.column || 'Entire row'}</td>

                    <td className={
                      ['fail', 'review'].includes(r.status)
                        ? 'aq-warn'
                        : ''
                    }>
                      {r.status}
                    </td>

                    <td>{format(r.count)}</td>

                    <td>
                      {r.reason || (
                        r.record_examples?.length
                          ? 'Data records: ' +
                            r.record_examples.join(', ')
                          : r.value_examples?.length
                            ? 'Values: ' +
                              r.value_examples.map(format).join(', ')
                            : '—'
                      )}
                    </td>

                  </tr>

                ))}

              </tbody>

            </table>

          </div>

          <p className="aq-muted">
            Counts are per rule.
            Data record numbers exclude the header.
            Review flags require human investigation.
          </p>

        </>

      )}

    </div>

  ));

}







function ProfileCard({ profile: p, jobId }) {

  const fields = p.fields || [];

  const numeric = fields.filter(
    f => f.type === 'numeric'
  );

  const [column, setColumn] = useState('');

  const selected =
    numeric.find(f => f.name === column) ||
    numeric.find(f => !f.identifier_candidate) ||
    numeric[0];

  if (p.error) {
    return (
      <section className="aq-card">
        <h3>{p.source}</h3>
        <p className="error">{p.error}</p>
      </section>
    );
  }

  const advanced = p.profile_engine === 'pandas_numpy';

  const missing = p.missing_cells ??
    fields.reduce(
      (total, f) => total + (Number(f.missing) || 0),
      0
    );

  return (

    <section className="aq-dashboard">
      <PolicyChecks validations={p.policy_validation || []} />

      <CleaningPanel
       jobId={jobId}
       profile={p}
      />

      <div className="aq-heading">
        <h3>{p.source}</h3>

        <span>
          {advanced ? 'Pandas · NumPy' : 'Basic profile'}
        </span>
      </div>

      {p.truncated && (
        <p className="notice">
          Profile capped at 25,000 input records.
        </p>
      )}

      <div className="aq-metrics">

        <Metric
          label="Rows"
          value={format(p.rows)}
        />

        <Metric
          label="Columns"
          value={format(p.columns)}
        />

        <Metric
          label="Missing cells"
          value={format(missing)}
          tone={missing > 0 ? 'aq-warn' : ''}
        />

        <Metric
          label="Duplicate rows"
          value={format(p.duplicate_rows)}
          tone={p.duplicate_rows > 0 ? 'aq-warn' : ''}
        />

        <Metric
          label="Malformed rows"
          value={format(p.malformed_rows)}
          tone={p.malformed_rows > 0 ? 'aq-warn' : ''}
        />

        <Metric
          label="Quality score"
          value={
            p.quality_score == null
              ? 'N/A'
              : format(p.quality_score) + '%'
          }
        />

      </div>

      {p.quality_components && (

        <div className="aq-card">

          <h3>Data quality</h3>

          <Bar
            label="Completeness"
            value={p.quality_components.completeness}
          />

          <Bar
            label="Non-duplicate rows"
            value={p.quality_components.non_duplicate_rows}
          />

          <Bar
            label="Row format validity"
            value={p.quality_components.row_format_validity}
          />

        </div>

      )}

      <div className="aq-card">

        <h3>Missing values by column</h3>

        <div className="aq-scroll">

          {fields.map(f => (

            <Bar
              key={f.name}
              label={f.name + ' (' + format(f.missing) + ')'}
              value={
                f.missing_percent ??
                (p.rows ? 100 * f.missing / p.rows : null)
              }
              tone="aq-fill-warn"
            />

          ))}

        </div>

      </div>

      {selected && (

        <div className="aq-card">

          <div className="aq-heading">

            <h3>Numeric column statistics</h3>

            <label className="aq-picker">

              Column

              <select
                value={selected.name}
                onChange={e => setColumn(e.target.value)}
              >

                {numeric.map(f => (
                  <option key={f.name} value={f.name}>
                    {f.name}
                  </option>
                ))}

              </select>

            </label>

          </div>

          <div className="aq-metrics">

            {[
              ['Minimum', selected.min],
              ['Maximum', selected.max],
              ['Mean', selected.mean],
              ['Median', selected.median],
              ['Std. deviation', selected.stddev],
              ['First quartile (Q1)', selected.q1],
              ['Third quartile (Q3)', selected.q3]

            ].map(([label, value]) => (

              <Metric
                key={label}
                label={label}
                value={format(value)}
              />

            ))}

          </div>

          <h4>Anomaly detection</h4>

          {selected.identifier_candidate ? (

            <p className="aq-muted">
              Identifier candidates are excluded from
              anomaly detection.
            </p>

          ) : (

            <div className="aq-metrics">

              <Metric
                label="IQR outliers"
                value={format(selected.iqr_outlier_count)}
              />

              <Metric
                label="Z-score outliers"
                value={format(selected.zscore_outlier_count)}
              />

            </div>

          )}

          {!selected.identifier_candidate && (

            <>

              <p className="aq-muted">
                IQR examples:{' '}
                {
                  (selected.iqr_outlier_examples || [])
                    .map(format)
                    .join(', ') || 'None reported'
                }
              </p>

              <p className="aq-muted">
                Z-score examples:{' '}
                {
                  (selected.zscore_outlier_examples || [])
                    .map(format)
                    .join(', ') || 'None reported'
                }
              </p>

              <p className="notice">
                Outliers require business context.
                N/A means the check was not evaluated.
              </p>

            </>

          )}

        </div>

      )}

      <div className="aq-card">

        <h3>Column profile</h3>

        <div className="table-wrap">

          <table>

            <thead>
              <tr>
                <th>Column</th>
                <th>Type</th>
                <th>Missing</th>
                <th>Distinct</th>
                <th>Duplicate IDs</th>
                <th>Summary</th>
              </tr>
            </thead>

            <tbody>

              {fields.map(f => (

                <tr key={f.name}>

                  <td>{f.name}</td>

                  <td>
                    {f.type}
                    {f.identifier_candidate ? ' (ID)' : ''}
                  </td>

                  <td>{format(f.missing)}</td>

                  <td>{format(f.distinct)}</td>

                  <td>
                    {format(f.duplicate_identifier_rows)}
                  </td>

                  <td>
                    {
                      f.type === 'numeric'
                        ? 'Mean: ' + format(f.mean)
                        : (f.top_values || [])
                            .map(([v, n]) => v + ' (' + n + ')')
                            .join(', ')
                    }
                  </td>

                </tr>

              ))}

            </tbody>

          </table>

        </div>

      </div>

      <div className="aq-card">

        <h3>Pearson correlations</h3>

        {p.correlations?.length ? (

          <div className="table-wrap">

            <table>

              <thead>
                <tr>
                  <th>Column A</th>
                  <th>Column B</th>
                  <th>Coefficient</th>
                </tr>
              </thead>

              <tbody>

                {p.correlations.map((c, i) => (

                  <tr key={i}>
                    <td>{c.column_a}</td>
                    <td>{c.column_b}</td>
                    <td>{c.pearson_r}</td>
                  </tr>

                ))}

              </tbody>

            </table>

          </div>

        ) : (

          <p className="aq-muted">
            No eligible correlation pairs reported.
          </p>

        )}

      </div>

      {!!p.notes?.length && (

        <details className="aq-card">

          <summary>Methodology and limitations</summary>

          <ul>
            {p.notes.map((note, i) => (
              <li key={i}>{note}</li>
            ))}
          </ul>

        </details>

      )}

    </section>

  );
}

export default function Profiles({ profiles = [], jobId }) {

  if (!profiles.length) {

    return (
      <div className="empty compact">
        <p>No CSV profile for this task.</p>
      </div>
    );

  }

  return profiles.map((p, i) => (

    <ProfileCard
  key={p.source + ':' + i}
  profile={p}
  jobId={jobId}
  />

  ));

}