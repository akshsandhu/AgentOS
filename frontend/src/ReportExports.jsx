import React, { useState } from 'react';


export default function ReportExports({ jobId }) {

  const [busy, setBusy] = useState('');

  const [error, setError] = useState('');

  const [message, setMessage] = useState('');


  async function download(kind) {

    if (busy) return;

    setBusy(kind);

    setError('');

    setMessage('');


    try {

      const response = await fetch(

        '/api/jobs/' +

        encodeURIComponent(jobId) +

        '/export/' +

        kind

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


      const blob = await response.blob();

      const url = URL.createObjectURL(blob);

      const a = document.createElement('a');


      a.href = url;

      a.download = 'agentos_report.' + kind;


      document.body.appendChild(a);

      a.click();

      a.remove();


      setTimeout(

        () => URL.revokeObjectURL(url),

        1000

      );


      setMessage(

        kind.toUpperCase() + ' download started.'

      );


    } catch (e) {

      setError(e.message);

    } finally {

      setBusy('');

    }
  }


  return (

    <section

      className="aq-card"

      style={{

        margin: '12px 16px',

        padding: 16

      }}

    >


      <h3>Export task report</h3>


      <p className="aq-muted">

        Saved reports, profiles, policy checks and
        evidence. Ad hoc SQL charts and cleaning
        previews are not included.

      </p>


      <div

        style={{

          display: 'flex',

          gap: 10,

          flexWrap: 'wrap',

          marginTop: 12

        }}

      >


        <button

          type="button"

          className="run"

          disabled={Boolean(busy)}

          onClick={() => download('pdf')}

        >

          {busy === 'pdf'

            ? 'Preparing PDF...'

            : 'Download PDF report'

          }

        </button>


        <button

          type="button"

          className="run"

          disabled={Boolean(busy)}

          onClick={() => download('xlsx')}

        >

          {busy === 'xlsx'

            ? 'Preparing Excel...'

            : 'Download Excel report'

          }

        </button>


      </div>


      {message && (

        <p

          role="status"

          style={{

            marginTop: 8

          }}

        >

          {message}

        </p>

      )}


      {error && (

        <p

          role="alert"

          style={{

            color: '#ff9ca8',

            marginTop: 8

          }}

        >

          {error}

        </p>

      )}


    </section>

  );

}