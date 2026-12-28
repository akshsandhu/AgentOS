import json
import subprocess
import time
import uuid


SQL_IMAGE = "agentos-sql:1"

MAX_INPUT_BYTES = 8 * 1024 * 1024

TIMEOUT = 20


def run_sql(
    sql,
    tables,
    approved=False
):

    if approved is not True:

        return {

            "status": "not_approved",

            "message": (
                "Explicit SQL execution approval "
                "is required."
            )

        }

    if (
        not isinstance(sql, str)
        or not sql.strip()
        or len(sql) > 12000
    ):

        return {

            "status": "failed",

            "message": (
                "Enter a SQL query of "
                "1–12,000 characters."
            )

        }

    if (
        not isinstance(tables, list)
        or not 1 <= len(tables) <= 10
    ):

        return {

            "status": "failed",

            "message": "Select 1 to 10 datasets."

        }

    payload = json.dumps({

        "sql": sql,

        "tables": tables

    }, ensure_ascii=False).encode("utf-8")

    if len(payload) > MAX_INPUT_BYTES:

        return {

            "status": "failed",

            "message": (
                "Combined SQL input exceeds 8 MiB."
            )

        }

    container = (
        "agentos-sql-" + uuid.uuid4().hex
    )

    started = time.monotonic()

    command = [

        "docker",

        "run",

        "--rm",

        "-i",

        "--name", container,

        "--pull", "never",

        "--network", "none",

        "--read-only",

        "--memory", "512m",

        "--memory-swap", "512m",

        "--cpus", "1",

        "--pids-limit", "64",

        "--cap-drop", "ALL",

        "--security-opt", "no-new-privileges",

        "--user", "65534:65534",

        SQL_IMAGE

    ]

    try:

        process = subprocess.run(

            command,

            input=payload,

            stdout=subprocess.PIPE,

            stderr=subprocess.PIPE,

            timeout=TIMEOUT,

            check=False

        )

        if process.returncode != 0:

            return {

                "status": "failed",

                "message": (
                    "SQL container failed. Check Docker "
                    "Desktop, image and resource limits."
                ),

                "exit_code": process.returncode

            }

        if len(process.stdout) > 1024 * 1024 + 1:

            return {

                "status": "failed",

                "message": (
                    "SQL result exceeded the output limit."
                )

            }

        try:

            result = json.loads(
                process.stdout
            )

        except (ValueError, UnicodeError):

            return {

                "status": "failed",

                "message": (
                    "SQL worker returned an invalid response."
                )

            }

        if not isinstance(result, dict):

            return {

                "status": "failed",

                "message": (
                    "SQL worker returned an invalid response."
                )

            }

        result["duration_seconds"] = round(

            time.monotonic() - started,

            3

        )

        return result

    except subprocess.TimeoutExpired:

        return {

            "status": "timeout",

            "message": (
                "SQL execution exceeded 20 seconds."
            )

        }

    except OSError:

        return {

            "status": "unavailable",

            "message": (
                "Docker CLI could not be started."
            )

        }

    finally:

        try:

            subprocess.run(

                [
                    "docker",
                    "rm",
                    "-f",
                    container
                ],

                stdout=subprocess.DEVNULL,

                stderr=subprocess.DEVNULL,

                timeout=5,

                check=False

            )

        except (OSError, subprocess.TimeoutExpired):

            pass