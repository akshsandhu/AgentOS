from .sql_assistant import register_sql_assistant_routes
import os
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock

from fastapi import (
    BackgroundTasks,
    FastAPI,
    File,
    HTTPException,
    UploadFile
)

from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool

from .analytics import profile_csv as analytics_profile_csv
from .cleaning import clean_csv
from .executor import execute_python, prepare_python
from .llm import LLM
from .pdf_tools import extract_pdf_text
from .repair import MAX_EXECUTION_REPAIRS, repair_code
from .spreadsheets import load_task_documents, workbook_documents
from .store import Store
from .workflow import ENGINE, STAGES, execute
from .sql_api import register_sql_routes
from .report_exports import register_report_exports
from .sql_exports import register_sql_export_routes








try:
    from dotenv import load_dotenv

    load_dotenv()

except ImportError:
    pass


MAX_UPLOAD_BYTES = 2 * 1024 * 1024

SUPPORTED_EXTENSIONS = {
    ".csv",
    ".txt",
    ".md",
    ".pdf",
    ".xlsx"
}


def create_app(data_dir=None):

    store = Store(
        data_dir or os.getenv(
            "AGENTOS_DATA_DIR",
            "data"
        )
    )

    llm = LLM()

    execution_lock = Lock()

    @asynccontextmanager
    async def lifespan(app):

        store.recover()

        yield

    app = FastAPI(
        title="AgentOS",
        version="0.1.0",
        lifespan=lifespan
    )

    class Task(BaseModel):

        question: str = Field(
            min_length=3,
            max_length=4000
        )

        file_ids: list[str] = Field(
            default_factory=list,
            max_length=10
        )

        use_llm: bool = False

    class ExecutionRequest(BaseModel):

        approved: StrictBool = False

        code_hash: str = Field(
            min_length=64,
            max_length=64,
            pattern=r"^[a-f0-9]{64}$"
        )

    class CleaningRequest(BaseModel):

        source: str = Field(
            min_length=1,
            max_length=500
        )

        remove_exact_duplicates: StrictBool = True

        required_columns: list[str] = Field(
            default_factory=list,
            max_length=200
        )

    @app.get("/api/config")
    def config():

        return {
            "engine": ENGINE,
            "llm_available": llm.enabled,
            "stages": STAGES
        }

    @app.get("/api/files")
    def files():

        return store.list_files()

    @app.post("/api/files", status_code=201)
    async def upload(file: UploadFile = File(...)):

        name = file.filename or "upload"

        extension = Path(name).suffix.lower()

        if extension not in SUPPORTED_EXTENSIONS:

            raise HTTPException(
                status_code=400,
                detail=(
                    "Only CSV, TXT, MD, PDF and XLSX "
                    "files are supported."
                )
            )

        raw = await file.read(MAX_UPLOAD_BYTES + 1)

        if not raw or len(raw) > MAX_UPLOAD_BYTES:

            raise HTTPException(
                status_code=400,
                detail="File must be between 1 byte and 2 MiB."
            )

        if extension == ".xlsx":

            try:

                workbook_documents(
                    {"name": name},
                    raw
                )

            except ValueError as exc:

                raise HTTPException(
                    status_code=400,
                    detail=str(exc)
                ) from exc

        elif extension == ".pdf":

            try:

                extract_pdf_text(raw)

            except Exception as exc:

                raise HTTPException(
                    status_code=400,
                    detail=(
                        "PDF could not be processed. "
                        "Use an unlocked, text-based PDF "
                        "within the supported limits."
                    )
                ) from exc

        else:

            try:

                raw.decode("utf-8-sig")

            except UnicodeDecodeError as exc:

                raise HTTPException(
                    status_code=400,
                    detail="File must contain UTF-8 text."
                ) from exc

        return store.add_file(name, raw)

    @app.get("/api/jobs")
    def jobs():

        return store.recent_jobs()

    from .source_jobs import create_source_router
    app.include_router(create_source_router(store, llm))

    @app.post("/api/jobs", status_code=202)
    def submit(
        task: Task,
        background: BackgroundTasks
    ):

        question = task.question.strip()

        if len(question) < 3:

            raise HTTPException(
                status_code=400,
                detail="Enter an objective."
            )

        chosen = list(
            dict.fromkeys(task.file_ids)
        )

        if any(
            not store.get_file(fid)
            for fid in chosen
        ):

            raise HTTPException(
                status_code=404,
                detail="Selected file not found."
            )

        if task.use_llm and not llm.enabled:

            raise HTTPException(
                status_code=400,
                detail=(
                    "Configure the model in "
                    "backend/.env first."
                )
            )

        job = store.create_job(
            question,
            chosen,
            "LLM" if task.use_llm else "Demo",
            ENGINE
        )

        background.add_task(
            execute,
            store,
            job,
            llm
        )

        return job

    @app.get("/api/jobs/{jid}")
    def job_detail(jid: str):

        job = store.get_job(jid)

        if not job:

            raise HTTPException(
                status_code=404,
                detail="Task not found."
            )

        return job

    def execution_candidate(jid):

        job = store.get_job(jid)

        if not job:

            raise HTTPException(
                status_code=404,
                detail="Task not found."
            )

        if job["status"] != "completed":

            raise HTTPException(
                status_code=400,
                detail="The task must be completed first."
            )

        result = job.get("result") or {}

        if "Coding" not in (result.get("route") or []):

            raise HTTPException(
                status_code=400,
                detail="This task has no Coding Agent output."
            )

        try:

            preview = prepare_python(
                result.get("code") or ""
            )

        except ValueError as exc:

            raise HTTPException(
                status_code=400,
                detail=str(exc)
            ) from exc

        return job, preview

    @app.get("/api/jobs/{jid}/execution-preview")
    def execution_preview(jid: str):

        _, preview = execution_candidate(jid)

        return preview

    @app.post("/api/jobs/{jid}/execute")
    def run_approved_code(
        jid: str,
        request: ExecutionRequest
    ):

        if request.approved is not True:

            raise HTTPException(
                status_code=400,
                detail="Explicit approval is required."
            )

        if not execution_lock.acquire(blocking=False):

            raise HTTPException(
                status_code=409,
                detail=(
                    "Another execution or repair "
                    "is in progress."
                )
            )

        try:

            job, preview = execution_candidate(jid)

            if request.code_hash != preview["code_hash"]:

                raise HTTPException(
                    status_code=409,
                    detail=(
                        "The code has changed. "
                        "Review it again."
                    )
                )

            execution = execute_python(
                preview["code"],
                approved=True
            )

            execution["code_hash"] = preview["code_hash"]

            result = job["result"]

            result["execution"] = execution

            store.set_status(
                jid,
                "completed",
                result=result
            )

            return store.get_job(jid)

        finally:

            execution_lock.release()

    @app.post("/api/jobs/{jid}/repair")
    def repair_failed_execution(
        jid: str,
        request: ExecutionRequest
    ):

        if request.approved is not True:

            raise HTTPException(
                status_code=400,
                detail="Correction approval is required."
            )

        if not execution_lock.acquire(blocking=False):

            raise HTTPException(
                status_code=409,
                detail=(
                    "Another execution or repair "
                    "is in progress."
                )
            )

        try:

            job, preview = execution_candidate(jid)

            if job["mode"] != "LLM" or not llm.enabled:

                raise HTTPException(
                    status_code=400,
                    detail="A configured LLM is required."
                )

            result = job["result"]

            execution = result.get("execution")

            if not execution:

                raise HTTPException(
                    status_code=400,
                    detail="No previous execution result exists."
                )

            if execution.get("status") not in {
                "failed",
                "timeout",
                "output_limit"
            }:

                raise HTTPException(
                    status_code=400,
                    detail=(
                        "This execution is not "
                        "eligible for repair."
                    )
                )

            if (
                request.code_hash != preview["code_hash"]
                or execution.get("code_hash") != preview["code_hash"]
            ):

                raise HTTPException(
                    status_code=409,
                    detail="The executed code has changed."
                )

            history = list(
                result.get("execution_repairs") or []
            )

            if len(history) >= MAX_EXECUTION_REPAIRS:

                raise HTTPException(
                    status_code=400,
                    detail="Execution repair limit reached."
                )

            try:

                correction = repair_code(
                    llm,
                    job["question"],
                    result,
                    execution
                )

            except ValueError as exc:

                raise HTTPException(
                    status_code=422,
                    detail=str(exc)
                ) from exc

            except RuntimeError as exc:

                raise HTTPException(
                    status_code=503,
                    detail=(
                        "AI correction failed. "
                        "Check the model connection."
                    )
                ) from exc

            if correction["code_hash"] == preview["code_hash"]:

                raise HTTPException(
                    status_code=422,
                    detail="The model returned unchanged code."
                )

            decision = correction["review"]

            history.append({

                "repair_number": len(history) + 1,

                "previous_code_hash": preview["code_hash"],

                "previous_execution": execution,

                "new_code_hash": correction["code_hash"],

                "review_verdict": decision["verdict"],

                "feedback": decision["feedback"]

            })

            original_report = result.get(
                "original_report",
                result.get("report", "")
            )

            result["original_report"] = original_report

            result["code"] = correction["code"]

            result["execution_repairs"] = history

            result["execution"] = None

            result["review_verdict"] = decision["verdict"]

            review_text = (

                f"## Execution repair {len(history)}\n"

                f"Verdict: {decision['verdict']}\n\n"

                + "\n".join(
                    "- " + issue
                    for issue in decision["issues"]
                )

                + "\n\n"

                + decision["feedback"]

            )

            result["review"] = (

                (result.get("review") or "")

                + "\n\n"

                + review_text

            )

            result["report"] = (

                "# Execution repair update\n\n"

                f"Repair number: {len(history)}\n\n"

                f"Review verdict: {decision['verdict']}\n\n"

                "Corrected code is available in the Code tab. "

                "It requires fresh approval before execution.\n\n"

                "## Historical report before execution repair\n\n"

                + (original_report or "")

            )

            store.set_status(
                jid,
                "completed",
                result=result
            )

            return store.get_job(jid)

        finally:

            execution_lock.release()

    @app.post("/api/jobs/{jid}/clean-preview")
    def preview_cleaning(
        jid: str,
        request: CleaningRequest
    ):

        job = store.get_job(jid)

        if not job:

            raise HTTPException(
                status_code=404,
                detail="Task not found."
            )

        if job["status"] != "completed":

            raise HTTPException(
                status_code=400,
                detail="Complete the analysis task first."
            )

        result = job.get("result") or {}

        profiles = result.get("profiles") or []

        eligible = any(

            p.get("source") == request.source

            and not p.get("error")

            for p in profiles

        )

        if not eligible:

            raise HTTPException(
                status_code=400,
                detail=(
                    "The selected dataset has "
                    "no successful profile."
                )
            )

        try:

            documents = load_task_documents(
                store,
                job["file_ids"]
            )

            matches = [

                (meta, text)

                for meta, text in documents

                if meta["name"] == request.source

                and meta["name"].lower().endswith(".csv")

            ]

            if len(matches) != 1:

                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Dataset is missing or ambiguous. "
                        "Select a single matching source."
                    )
                )

            meta, text = matches[0]

            cleaned = clean_csv(

                name=meta["name"],

                text=text,

                remove_exact_duplicates=(
                    request.remove_exact_duplicates
                ),

                required_columns=request.required_columns

            )

            before = analytics_profile_csv(
                meta["name"],
                text
            )

            after = analytics_profile_csv(
                meta["name"],
                cleaned["clean_csv"]
            )

            cleaned["summary"]["quality_before"] = before.get(
                "quality_score"
            )

            cleaned["summary"]["quality_after"] = after.get(
                "quality_score"
            )

            return cleaned

        except ValueError as exc:

            raise HTTPException(
                status_code=422,
                detail=str(exc)
            ) from exc

        except (KeyError, OSError) as exc:

            raise HTTPException(
                status_code=404,
                detail="A selected source file could not be read."
            ) from exc



        
    register_sql_routes(app, store, execution_lock)

    register_sql_assistant_routes(app, store, llm)

    register_report_exports(app, store)

    register_sql_export_routes(app, store)

    app.mount(
        "/",
        StaticFiles(
            directory=Path(__file__).parent / "static",
            html=True
        ),
        name="dashboard"
    )

    return app