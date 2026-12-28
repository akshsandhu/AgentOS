# AgentOS

### A Multi-Agent AI Workspace for Research, Data Analytics and Automated Code Correction

AgentOS is a research-oriented AI workspace that integrates multi-agent
orchestration, retrieval-augmented generation, statistical data analysis,
natural-language SQL, controlled Python execution and automated error correction
within a unified web application.

The project investigates whether specialized collaborative agents can improve
response completeness, evidence grounding and programming-task reliability
compared with a conventional single-agent approach.

## Core Features

- Dynamic multi-agent orchestration using LangGraph.
- Configurable LLM integration through an OpenAI-compatible API.
- Local document retrieval using sentence embeddings and FAISS.
- Persistent retrieval index caching.
- CSV and Excel dataset profiling.
- Missing-value and duplicate-record detection.
- Statistical analysis using Pandas and NumPy.
- IQR and Z-score anomaly detection.
- Structured data quality policy validation.
- Data cleaning previews and quarantined record downloads.
- Read-only DuckDB SQL execution.
- Natural-language-to-SQL generation.
- Multi-table SQL analysis.
- Interactive SQL result visualization.
- PDF and Excel report exports.
- Docker-based Python execution.
- SHA-256-based execution approval.
- Automated execution error correction.
- Independent functional verification.
- Exact-source Python submission through the backend API.

## System Architecture

```mermaid
flowchart TD
    U[User] --> UI[React Workspace]
    UI --> API[FastAPI Backend]
    API --> SUP[Supervisor]
    SUP --> R[Research Agent]
    SUP --> D[Data Analyst Agent]
    SUP --> C[Coding Agent]
    R --> RAG[Semantic Retrieval]
    RAG --> F[FAISS Index]
    D --> P[Pandas and NumPy]
    C --> V[Reviewer]
    R --> V
    D --> V
    V --> REP[Report Agent]
    V --> COR[Correction Agent]
    COR --> V
    REP --> UI
    API --> SQL[Read-only DuckDB Worker]
    API --> EX[Approved Python Execution]
    EX --> DOCKER[Docker Container]
    EX --> COR
    API --> DB[SQLite Job Store]
```

Agent execution is dynamically selected according to the task requirements
and available inputs. Agents that are not required can be skipped.

## Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React, Vite, JavaScript, CSS |
| Backend | Python, FastAPI, Uvicorn |
| Agent orchestration | LangGraph |
| LLM integration | Gemini through a configurable compatible API |
| Embeddings | Sentence Transformers |
| Retrieval | FAISS |
| Data analytics | Pandas, NumPy |
| SQL analytics | DuckDB |
| Persistent storage | SQLite |
| Execution environment | Docker |
| PDF processing | pypdf, ReportLab |
| Excel processing | openpyxl |
| Testing | Python unittest, benchmark scripts |

## Project Structure

```text
AgentOS/
├── backend/
│   ├── agentos/
│   │   ├── analytics.py
│   │   ├── cleaning.py
│   │   ├── executor.py
│   │   ├── llm.py
│   │   ├── main.py
│   │   ├── pdf_tools.py
│   │   ├── policy_validation.py
│   │   ├── rag.py
│   │   ├── repair.py
│   │   ├── report_exports.py
│   │   ├── routing.py
│   │   ├── source_jobs.py
│   │   ├── spreadsheets.py
│   │   ├── sql_api.py
│   │   ├── sql_assistant.py
│   │   ├── sql_engine.py
│   │   ├── sql_exports.py
│   │   ├── store.py
│   │   ├── verification.py
│   │   └── workflow.py
│   ├── benchmarks/
│   ├── sql_worker/
│   ├── tests/
│   ├── .env.example
│   ├── requirements.txt
│   └── requirements-lite.txt
├── examples/
├── frontend/
│   ├── src/
│   ├── package.json
│   ├── package-lock.json
│   └── vite.config.js
├── .gitignore
└── README.md
```

## Installation

### Prerequisites

The development environment used for experimental validation contained:

- Python 3.14.6
- Node.js 24.24.0
- npm 11.21.3
- Docker 29.10.2
- Windows with Docker Desktop and WSL2
- Git

Compatibility with other runtime versions has not been comprehensively tested.

### 1. Install backend dependencies

From the project root:

```powershell
cd backend

python -m venv .venv

.\.venv\Scripts\Activate.ps1

python -m pip install -r requirements.txt
```

The full requirements file is recommended for all project features.
The lightweight requirements file does not represent the complete application
dependency set.

### 2. Configure the optional LLM provider

```powershell
Copy-Item .env.example .env
```

Edit `.env` locally and configure:

```dotenv
AGENTOS_LLM_BASE_URL=
AGENTOS_LLM_API_KEY=
AGENTOS_LLM_MODEL=
```

A configured compatible LLM is required for AI-powered generation and
correction. Demo-mode functionality can be used without provider credentials.

Never commit `.env` to version control.

### 3. Prepare Docker

Start Docker Desktop and verify that its Linux engine is running:

```powershell
docker info --format "{{.OSType}}"
```

Pull the Python execution image:

```powershell
docker pull python:3.12-slim
```

Build the SQL worker:

```powershell
docker build -t agentos-sql:1 .\sql_worker
```

### 4. Install and build the frontend

```powershell
cd ..\frontend

npm.cmd ci

npm.cmd run build
```

The production frontend is generated inside the backend static directory.
Generated frontend assets are excluded from the source repository.

### 5. Start AgentOS

```powershell
cd ..\backend

python -m agentos
```

Open:

http://127.0.0.1:8000

Interactive API documentation:

http://127.0.0.1:8000/docs

### 6. Optional frontend development server

From a separate terminal in the frontend directory:

```powershell
npm.cmd run dev
```

Development URL:

http://127.0.0.1:5173

## Usage

### Research and document analysis

Upload supported documents and select them for a task.

Example objective:

> Summarize the selected research document and identify its methodology,
> findings and limitations using retrieved evidence.

### Data analysis

Upload the example `sales.csv` or `sales.xlsx`.

Example objective:

> Analyse the selected dataset and identify missing values, duplicates,
> descriptive statistics and statistical outliers.

### Data quality validation

Select a dataset and a structured data quality policy.

The application evaluates configured rules and identifies violations without
automatically modifying the original dataset.

### SQL analysis

Select an available dataset, inspect its schema and submit a read-only query.

For the supplied sales example:

```sql
SELECT
    region,
    SUM(amount) AS total_sales
FROM t1
GROUP BY region
ORDER BY total_sales DESC;
```

Queries require explicit execution approval.

### Automated code correction

AgentOS can generate Python programs or accept existing source code through
its exact-source submission API.

The execution workflow requires review and explicit approval before running
the program. Failed executions can be submitted for AI correction. Each
corrected program requires fresh approval.

## API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/config` | Application configuration |
| GET / POST | `/api/files` | File listing and upload |
| GET / POST | `/api/jobs` | Job listing and task submission |
| POST | `/api/jobs/source-code` | Exact source submission |
| GET | `/api/jobs/{jid}` | Task results |
| GET | `/api/jobs/{jid}/execution-preview` | Executable code and hash |
| POST | `/api/jobs/{jid}/execute` | Approved Python execution |
| POST | `/api/jobs/{jid}/repair` | Approved code correction |
| POST | `/api/jobs/{jid}/clean-preview` | Data cleaning preview |
| GET | `/api/jobs/{jid}/sql-schema` | Dataset schema |
| POST | `/api/jobs/{jid}/sql-query` | Read-only SQL execution |
| POST | `/api/jobs/{jid}/sql-generate` | Natural-language SQL generation |
| GET | `/api/jobs/{jid}/export/{kind}` | Task report export |
| POST | `/api/jobs/{jid}/sql-export/{kind}` | SQL result export |

Refer to the running OpenAPI documentation for authoritative request schemas
and supported methods.

## Experimental Evaluation

AgentOS was evaluated using controlled functional, retrieval, SQL,
multi-agent and code-correction experiments.

### Functional Testing

| Metric | Result |
|---|---:|
| Backend unit tests | 10/10 |
| Functional benchmark checks across three trials | 51/51 |
| Failed checks in final functional benchmark | 0 |

### Retrieval Evaluation

The retrieval experiment used eight synthetic documents, ten questions and
three repeated trials.

| Metric | AgentOS | Lexical baseline |
|---|---:|---:|
| Precision@1 | 100% | 80% |
| Recall@1 | 90% | 70% |
| Recall@3 | 100% | 90% |
| Mean reciprocal rank@3 | 1.00 | 0.85 |

### Natural-Language-to-SQL Evaluation

| Metric | Result |
|---|---:|
| Answerable SQL questions | 12 |
| Correct SQL results | 12/12 |
| Unsupported questions | 2 |
| Correct unsupported abstentions | 2/2 |
| Overall benchmark pass rate | 100% |

### Multi-Agent Comparative Evaluation

Eight questions were submitted to AgentOS and a single-agent baseline using
matched final retrieved evidence.

| Metric | AgentOS | Single-agent |
|---|---:|---:|
| Required fact coverage | 100% | 90.48% |
| Complete answer rate | 100% | 66.67% |
| Evidence support | 97.44% | 100% |
| Correct abstention | 100% | 100% |
| Fully correct and supported answers | 87.5% | 75% |
| Median elapsed time | 4.349 s | 0.867 s |

The response evaluation used AI-assisted rubric scoring. The latency
comparison measures the full AgentOS workflow against one baseline model call,
rather than equal computational workloads.

### Automated Code Correction

| Experiment | Verified success |
|---|---:|
| Original generated-code end-to-end benchmark | 3/8 — 37.5% |
| Controlled repair-only benchmark | 8/8 — 100% |
| Initial exact-source end-to-end benchmark | 6/8 — 75% |
| Revised exact-source end-to-end benchmark | 8/8 — 100% |

The original end-to-end experiment was affected by initial code-generation
mismatches and an API rate-limit failure. Exact-source submission was introduced
to remove the unnecessary generation dependency. The revised benchmark also
clarified an integer parsing requirement after observing a failure.

### Final Exact-Source Verification

| Metric | Result |
|---|---:|
| Exact source preservation | 8/8 |
| Expected error detection | 8/8 |
| First-attempt verified repairs | 8/8 |
| Functional verification tests | 35/35 |
| Approval-control checks | 24/24 |
| Mean repair API time | 57.028 seconds |

These results describe the tested fixtures and experimental conditions.
They do not establish universal accuracy or production reliability.

## Testing

From the backend directory:

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

Check dependency consistency:

```powershell
python -m pip check
```

Check Python syntax:

```powershell
python -m compileall -q agentos benchmarks tests
```

## Benchmark Scripts

| Script | Purpose |
|---|---|
| `run_benchmark.py` | Functional regression evaluation |
| `evaluate_rag.py` | Retrieval evaluation |
| `evaluate_nl_sql.py` | Natural-language SQL evaluation |
| `evaluate_agents.py` | Multi-agent comparison |
| `evaluate_correction.py` | Generated-code correction evaluation |
| `evaluate_repair_only.py` | Controlled repair evaluation |
| `evaluate_source_correction.py` | Exact-source workflow evaluation |
| `evaluate_source_correction_v2.py` | Revised exact-source evaluation |

Use each script's `--help` option for its configuration requirements. Some
benchmarks require prepared datasets, completed task IDs, a running backend,
Docker and explicit LLM consent.

## Security and Execution Controls

AgentOS implements:

- Explicit approval of executable Python and SQL.
- SHA-256 code-hash verification.
- Fresh approval after code modification.
- Docker-based execution isolation.
- Bounded execution repair attempts.
- Read-only SQL restrictions.
- Local credential configuration.
- Exclusion of private data and raw benchmark results from version control.

These controls reduce execution risks but are not a substitute for a
comprehensive security audit.

AgentOS is intended as a local research prototype. It should not be exposed
as an unauthenticated public execution service.

## Research Limitations

- LLM-generated responses may contain incorrect or unsupported information.
- Experimental datasets and test suites are limited in size.
- Model availability and provider rate limits affect execution reliability.
- Multi-agent workflows may introduce additional latency.
- Retrieved evidence does not guarantee complete factual grounding.
- Functional verification covers the supplied test cases only.
- Compatibility with alternative runtime versions requires further testing.
- Production deployment requires additional security and operational controls.

## Project Status

Research prototype implemented and evaluated on controlled benchmark tasks.

The project is designed to support further investigation into multi-agent
collaboration, grounded reasoning, data analytics and automated program repair.