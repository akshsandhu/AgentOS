import React, {
  useEffect,
  useMemo,
  useRef,
  useState
} from 'react';

import './charts.css';
import SQLExportPanel from './SQLExportPanel.jsx';


const palette = [
  '#aa98f7',
  '#6edbb1',
  '#f2bb78',
  '#71b8ef',
  '#ed91c5',
  '#d4d47a',
  '#7b8bec',
  '#f39891',
  '#64c8c0',
  '#b9a7ce'
];


export function numericValue(value) {

  if (typeof value === 'number') {
    return Number.isFinite(value) ? value : null;
  }

  if (typeof value !== 'string') {
    return null;
  }

  const text = value.trim();

  if (
    !/^[+-]?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?$/.test(text)
  ) {
    return null;
  }

  const n = Number(text);

  return Number.isFinite(n) ? n : null;
}


function missing(value) {

  return (
    value == null ||
    (typeof value === 'string' && !value.trim())
  );
}


export function numericColumns(columns, rows) {

  return columns
    .map((name, index) => ({ name, index }))
    .filter(({ index }) => {

      const values = rows
        .map(row => row[index])
        .filter(value => !missing(value));

      return (
        values.length > 0 &&
        values.every(
          value => numericValue(value) !== null
        )
      );
    });
}


export function chartPoints(rows, xIndex, yIndex) {

  return rows.flatMap((row, index) => {

    const value = numericValue(row[yIndex]);

    if (value === null) {
      return [];
    }

    return [{
      label: xIndex < 0
        ? 'Row ' + (index + 1)
        : String(row[xIndex] ?? 'NULL'),

      value,

      row: index + 1,

      original: String(row[yIndex])
    }];
  });
}


const format = n => n.toLocaleString('en-IN', {
  maximumSignificantDigits: 7
});


function BarChart({ points }) {

  const scale = Math.max(
    ...points.map(p => Math.abs(p.value))
  ) || 1;

  const lo = Math.min(
    0,
    ...points.map(p => p.value / scale)
  );

  const hi = Math.max(
    0,
    ...points.map(p => p.value / scale)
  );

  const span = hi - lo || 1;

  return (

    <div className="viz-bars">

      {points.map(p => {

        const start = (
          Math.min(0, p.value / scale) - lo
        ) / span * 100;

        const width = Math.abs(
          p.value / scale
        ) / span * 100;

        return (

          <div
            className="viz-bar-row"
            key={p.row}
            title={p.label + ': ' + p.original}
          >

            <span className="viz-label">
              {p.label}
            </span>

            <div className="viz-track">

              <span
                className="viz-zero"
                style={{
                  left: (-lo / span * 100) + '%'
                }}
              />

              <span
                className="viz-fill"
                style={{
                  left: start + '%',

                  width: width + '%',

                  background: p.value < 0
                    ? '#f39891'
                    : '#aa98f7'
                }}
              />

            </div>

            <span className="viz-value">
              {format(p.value)}
            </span>

          </div>
        );
      })}

    </div>
  );
}


function LineChart({ points }) {

  const ref = useRef(null);

  useEffect(() => {

    const canvas = ref.current;

    if (!canvas) return;

    function draw() {

      const w = canvas.clientWidth;
      const h = canvas.clientHeight;

      if (w < 100 || h < 100) return;

      const ratio = Math.min(
        window.devicePixelRatio || 1,
        2
      );

      canvas.width = Math.round(w * ratio);
      canvas.height = Math.round(h * ratio);

      const ctx = canvas.getContext('2d');

      if (!ctx) return;

      ctx.scale(ratio, ratio);

      const left = Math.min(80, w / 4);
      const right = w - 20;
      const top = 18;
      const bottom = h - 40;

      const scale = Math.max(
        ...points.map(p => Math.abs(p.value))
      ) || 1;

      const min = Math.min(
        0,
        ...points.map(p => p.value / scale)
      );

      const max = Math.max(
        0,
        ...points.map(p => p.value / scale)
      );

      const span = max - min || 1;

      const x = i => points.length === 1
        ? (left + right) / 2
        : left + (right - left) * i /
          (points.length - 1);

      const y = v => bottom -
        (v / scale - min) / span *
        (bottom - top);

      ctx.font = '11px system-ui';
      ctx.strokeStyle = '#303342';
      ctx.fillStyle = '#a6a9b8';
      ctx.textAlign = 'right';

      for (let i = 0; i <= 4; i++) {

        const normalized =
          min + (max - min) * i / 4;

        const yy = max === min
          ? bottom
          : top + (bottom - top) * (1 - i / 4);

        ctx.beginPath();
        ctx.moveTo(left, yy);
        ctx.lineTo(right, yy);
        ctx.stroke();

        ctx.fillText(
          format(normalized * scale),
          left - 6,
          yy + 4,
          left - 8
        );

        if (max === min) break;
      }

      ctx.strokeStyle = '#aa98f7';
      ctx.lineWidth = 2;
      ctx.beginPath();

      points.forEach((p, i) => {

        if (i === 0) {
          ctx.moveTo(x(i), y(p.value));
        } else {
          ctx.lineTo(x(i), y(p.value));
        }

      });

      ctx.stroke();

      points.forEach((p, i) => {

        ctx.fillStyle = '#aa98f7';
        ctx.beginPath();

        ctx.arc(
          x(i),
          y(p.value),
          3.5,
          0,
          Math.PI * 2
        );

        ctx.fill();
      });

      ctx.fillStyle = '#a6a9b8';
      ctx.textAlign = 'center';

      const interval = Math.max(
        1,
        Math.ceil(
          points.length /
          Math.max(
            1,
            Math.floor((right - left) / 80)
          )
        )
      );

      points.forEach((p, i) => {

        if (
          i % interval === 0 ||
          i === points.length - 1
        ) {

          ctx.fillText(
            p.label.slice(0, 12),
            x(i),
            h - 12,
            75
          );
        }

      });
    }

    const observer = new ResizeObserver(draw);

    observer.observe(canvas);

    draw();

    return () => observer.disconnect();

  }, [points]);

  return (

    <canvas
      ref={ref}
      className="viz-canvas"
      role="img"
      aria-label="Line chart in SQL result row order. Exact values are in the chart data table."
    />

  );
}


function DonutChart({ points }) {

  if (points.some(p => p.value < 0)) {

    return (
      <p className="aq-warn">
        Pie charts require non-negative values.
        Choose a bar chart for signed values.
      </p>
    );
  }

  const max = Math.max(
    ...points.map(p => p.value)
  );

  if (max <= 0) {

    return (
      <p className="aq-warn">
        A pie chart requires at least one positive value.
      </p>
    );
  }

  const total = points.reduce(
    (sum, p) => sum + p.value / max,
    0
  );

  let position = 0;

  const segments = points.map((p, i) => {

    const percent =
      (p.value / max) / total * 100;

    const start = position;

    position += percent;

    return {

      ...p,

      percent,

      color: palette[i % palette.length],

      gradient:
        palette[i % palette.length] +
        ' ' + start + '% ' +
        Math.min(100, position) + '%'
    };
  });

  return (

    <div className="viz-donut-layout">

      <div
        className="viz-donut"
        role="img"
        aria-label="Share of charted values. Percentages are shown in the legend."
        style={{
          background:
            'conic-gradient(' +
            segments.map(s => s.gradient).join(',') +
            ')'
        }}
      >

        <div className="viz-donut-hole">
          Share<br />of values
        </div>

      </div>

      <div className="viz-legend">

        {segments.map(p => (

          <div
            className="viz-legend-row"
            key={p.row}
            title={p.original}
          >

            <span
              className="viz-swatch"
              style={{
                background: p.color
              }}
            />

            <span className="viz-label">
              {p.label}
            </span>

            <span className="viz-value">
              {p.percent.toFixed(1)}%
            </span>

          </div>
        ))}

      </div>

    </div>
  );
}


export default function SQLCharts({
  result,
  jobId,
  sql
}) {

  const columns = result.columns || [];

  const rows = result.rows || [];

  const measures = useMemo(
    () => numericColumns(columns, rows),
    [columns, rows]
  );

  const defaultMeasure = measures.find(
    c => !/(^id$|^id_|_id$)/i.test(c.name)
  ) || measures[0];

  const defaultDimension = columns.findIndex(
    (_, i) =>
      !measures.some(c => c.index === i)
  );

  const [measure, setMeasure] = useState(
    defaultMeasure?.index ?? -1
  );

  const [dimension, setDimension] = useState(
    defaultDimension
  );

  const [type, setType] = useState('bar');

  const [limit, setLimit] = useState(20);

  const validPoints = useMemo(
    () => chartPoints(rows, dimension, measure),
    [rows, dimension, measure]
  );

  const effectiveLimit = type === 'donut'
    ? Math.min(limit, 10)
    : limit;

  const points = useMemo(
    () => validPoints.slice(0, effectiveLimit),
    [validPoints, effectiveLimit]
  );


  if (!rows.length || !measures.length) {

    return (

      <section className="viz-panel">

        <h4>Data visualization</h4>

        <p className="aq-muted">
          A result with at least one numeric
          column is required.
        </p>
        <SQLExportPanel
  jobId={jobId}
  sql={sql}
  result={result}
/>

      </section>
    );
  }


  return (

    <section className="viz-panel">

      <h4>Data visualization</h4>

      <div className="viz-controls">

        <label>

          Chart type

          <select
            value={type}
            onChange={e =>
              setType(e.target.value)
            }
          >

            <option value="bar">
              Bar chart
            </option>

            <option value="line">
              Line chart
            </option>

            <option value="donut">
              Donut chart
            </option>

          </select>

        </label>


        <label>

          Category

          <select
            value={dimension}
            onChange={e =>
              setDimension(Number(e.target.value))
            }
          >

            <option value={-1}>
              Result row number
            </option>

            {columns.map((name, i) =>
              i === measure
                ? null
                : (
                  <option key={i} value={i}>
                    {name}
                  </option>
                )
            )}

          </select>

        </label>


        <label>

          Numeric measure

          <select
            value={measure}

            onChange={e => {

              const next = Number(e.target.value);

              setMeasure(next);

              if (next === dimension) {
                setDimension(-1);
              }

            }}
          >

            {measures.map(c => (

              <option
                key={c.index}
                value={c.index}
              >
                {c.name}
              </option>

            ))}

          </select>

        </label>


        <label>

          Row limit

          <select
            value={limit}
            onChange={e =>
              setLimit(Number(e.target.value))
            }
          >

            <option value={10}>10 rows</option>

            <option value={20}>20 rows</option>

            <option value={50}>50 rows</option>

          </select>

        </label>

      </div>


      <p className="aq-muted">

        Charting {points.length} of {rows.length}
        {' '}returned rows.

        {' '}{rows.length - validPoints.length}
        {' '}rows have missing or unsupported
        numeric values.

        {validPoints.length > points.length &&
          ' Only the first eligible rows are displayed.'}

      </p>


      {type === 'donut' && (

        <p className="aq-warn">
          Donut shares are calculated only from
          the displayed rows (maximum 10).
        </p>

      )}


      {(result.rows_truncated ||
        result.cells_truncated) && (

        <p className="aq-warn">
          The SQL result was truncated.
          Charts describe the returned preview,
          not the full dataset.
        </p>

      )}


      <h4>

        {columns[measure]} by {
          dimension < 0
            ? 'row number'
            : columns[dimension]
        }

      </h4>


      {points.length === 0 ? (

        <p>No valid chart points.</p>

      ) : (

        <>

          {type === 'bar' &&
            <BarChart points={points} />
          }

          {type === 'line' &&
            <LineChart points={points} />
          }

          {type === 'donut' &&
            <DonutChart points={points} />
          }


          <details className="viz-details">

            <summary>Chart data</summary>

            <table className="sql-table">

              <thead>

                <tr>
                  <th>Result row</th>
                  <th>Category</th>
                  <th>Value</th>
                </tr>

              </thead>

              <tbody>

                {points.map(p => (

                  <tr key={p.row}>

                    <td>{p.row}</td>

                    <td>{p.label}</td>

                    <td>{p.original}</td>

                  </tr>

                ))}

              </tbody>

            </table>

          </details>

        </>
      )}


      <p className="aq-muted">
        Charts preserve SQL result order and
        do not aggregate rows. Use GROUP BY
        or ORDER BY in SQL when needed.
        Plotting uses JavaScript numeric precision.
      </p>

      <SQLExportPanel
        jobId={jobId}
        sql={sql}
        result={result}
        chart={{
          kind: type,
          category_index: dimension,
          measure_index: measure,
          limit: limit
        }}
      />

    </section>
  );
}