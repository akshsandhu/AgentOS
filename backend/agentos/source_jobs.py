import hashlib

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .executor import prepare_python


class SourceCodeTask(BaseModel):

    objective: str = Field(
        min_length=3,
        max_length=8000
    )

    code: str = Field(
        min_length=1,
        max_length=16000
    )

    allow_repair: bool = False


def create_source_router(store, llm):

    router = APIRouter()

    @router.post(
        "/api/jobs/source-code",
        status_code=201
    )
    def submit_source(task: SourceCodeTask):

        objective = task.objective.strip()

        if len(objective) < 3:

            raise HTTPException(
                400,
                "Enter a repair objective."
            )

        if task.allow_repair and not llm.enabled:

            raise HTTPException(
                400,
                "Configure the LLM before enabling repair."
            )

        code = (

            task.code.replace("\r\n", "\n")

            .replace("\r", "\n")

            .rstrip("\n")

            + "\n"
        )

        if not code.strip():

            raise HTTPException(
                400,
                "Python source is empty."
            )

        markdown = (
            "```python\n"
            + code
            + "```"
        )

        source_hash = hashlib.sha256(
            code.encode("utf-8")
        ).hexdigest()

        try:

            preview = prepare_python(
                markdown
            )

        except ValueError as exc:

            raise HTTPException(

                422,

                "Source cannot be prepared for execution."

            ) from exc

        if (

            preview.get("code") != code

            or preview.get("code_hash") != source_hash

        ):

            raise HTTPException(

                422,

                "Source formatting cannot be preserved "
                "by the execution parser."
            )

        question = (

            "Debug user-provided Python source.\n"

            "REPAIR OBJECTIVE: "

            + objective
        )

        result = {

            "question": question,

            "route": [
                "Coding",
                "Reviewer",
                "Report"
            ],

            "plan": [objective],

            "research": "",

            "evidence": [],

            "profiles": [],

            "code": markdown,

            "review": "",

            "review_history": [],

            "review_verdict": "unverified",

            "revision_count": 0,

            "revision_target": "",

            "execution": None,

            "execution_repairs": [],

            "source_submission": {

                "kind": "user_provided",

                "code_hash": source_hash,

                "allow_repair": task.allow_repair,

                "llm_generation_used": False
            },

            "report": (

                "# User-provided Python source\n\n"

                "Executable source preserved without LLM generation. "

                "No code has been executed or reviewed. "

                "Execution and any subsequent AI repair "

                "require explicit approval."
            )
        }

        job = store.create_job(

            question,

            [],

            "LLM" if task.allow_repair else "Demo",

            "Direct source"
        )

        jid = job["id"]

        store.set_status(

            jid,

            "completed",

            result=result
        )

        store.event(

            jid,

            "System",

            "done",

            "Source stored without LLM generation or code execution."
        )

        store.event(

            jid,

            "Coding",

            "skipped",

            "User supplied the exact source."
        )

        store.event(

            jid,

            "Reviewer",

            "skipped",

            "Initial source not reviewed."
        )

        return store.get_job(jid)

    return router