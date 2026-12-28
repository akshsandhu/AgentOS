from collections import Counter

from fastapi import HTTPException
from pydantic import BaseModel, Field, StrictBool

from .spreadsheets import load_task_documents
from .sql_engine import run_sql


class SQLRequest(BaseModel):

    sql: str = Field(
        min_length=1,
        max_length=12000
    )

    approved: StrictBool = False


def get_job_tables(store, jid):

    job = store.get_job(jid)

    if not job:

        raise HTTPException(
            404,
            "Task not found."
        )

    if job["status"] != "completed":

        raise HTTPException(
            400,
            "Complete the analysis task first."
        )

    profiles = (
        (job.get("result") or {}).get("profiles") or []
    )

    if not profiles:

        raise HTTPException(
            400,
            "This task has no dataset profiles."
        )

    try:

        documents = load_task_documents(
            store,
            job["file_ids"]
        )

    except ValueError as exc:

        raise HTTPException(
            422,
            str(exc)
        ) from exc

    except (KeyError, OSError) as exc:

        raise HTTPException(
            404,
            "A selected source file could not be read."
        ) from exc

    datasets = [

        (meta["name"], text)

        for meta, text in documents

        if meta["name"].lower().endswith(".csv")

    ]

    source_counts = Counter(
        name for name, _ in datasets
    )

    profile_counts = Counter(
        p.get("source") for p in profiles
    )

    data_by_source = dict(datasets)

    tables = []

    schema = []

    skipped = []

    for profile in profiles:

        source = profile.get("source")

        if (
            not isinstance(source, str)
            or not source.lower().endswith(".csv")
        ):

            continue

        if profile.get("error"):

            skipped.append({

                "source": source,

                "reason": "Profiling failed."

            })

            continue

        if (
            profile.get("truncated")
            or profile.get("malformed_rows", 0) > 0
        ):

            skipped.append({

                "source": source,

                "reason": (
                    "Profile is truncated or "
                    "contains malformed records."
                )

            })

            continue

        if (
            source_counts[source] != 1
            or profile_counts[source] != 1
        ):

            skipped.append({

                "source": source,

                "reason": (
                    "Dataset source is missing "
                    "or ambiguous."
                )

            })

            continue

        table = f"t{len(tables) + 1}"

        tables.append({

            "source": source,

            "text": data_by_source[source]

        })

        schema.append({

            "table": table,

            "source": source,

            "rows": profile.get("rows"),

            "columns": [

                {

                    "name": field["name"],

                    "profile_type": field.get(
                        "type",
                        "unknown"
                    )

                }

                for field in profile.get(
                    "fields",
                    []
                )

            ]

        })

    if len(tables) > 10:

        raise HTTPException(

            400,

            "SQL supports at most 10 datasets. "
            "Create a task with fewer files or worksheets."

        )

    return tables, schema, skipped


def register_sql_routes(
    app,
    store,
    execution_lock
):

    @app.get("/api/jobs/{jid}/sql-schema")
    def sql_schema(jid: str):

        _, schema, skipped = get_job_tables(
            store,
            jid
        )

        return {

            "tables": schema,

            "skipped": skipped

        }

    @app.post("/api/jobs/{jid}/sql-query")
    def sql_query(
        jid: str,
        request: SQLRequest
    ):

        if request.approved is not True:

            raise HTTPException(

                400,

                "Explicit SQL execution approval is required."

            )

        if not execution_lock.acquire(blocking=False):

            raise HTTPException(

                409,

                "Another execution or repair is in progress."

            )

        try:

            tables, _, skipped = get_job_tables(
                store,
                jid
            )

            if not tables:

                raise HTTPException(

                    400,

                    "No complete datasets are available for SQL."

                )

            result = run_sql(

                request.sql,

                tables,

                approved=True

            )

            result["skipped"] = skipped

            return result

        finally:

            execution_lock.release()