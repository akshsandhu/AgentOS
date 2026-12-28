import argparse
import csv
import hashlib
import json
import re
import statistics
import sys
import time
import traceback

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from evaluate_correction import (
    CASES,
    approve_code,
    verify
)


BACKEND = Path(__file__).resolve().parents[1]


def digest(code):

    return hashlib.sha256(
        code.encode("utf-8")
    ).hexdigest()


def candidate(code):

    return {
        "code": code,
        "code_hash": digest(code)
    }


def checked_preview(prepare_python, correction):

    if not isinstance(correction, dict):

        raise ValueError(
            "Invalid repair response."
        )

    raw = correction.get("code")

    if not isinstance(raw, str) or not raw.strip():

        raise ValueError(
            "Missing repaired code."
        )

    preview = prepare_python(raw)

    code = preview.get("code")

    code_hash = preview.get("code_hash")

    if not isinstance(code, str) or not code.strip():

        raise ValueError(
            "Missing executable preview."
        )

    if (
        not isinstance(code_hash, str)
        or digest(code) != code_hash
        or correction.get("code_hash") != code_hash
    ):

        raise ValueError(
            "Repaired code hash mismatch."
        )

    return {
        "code": code,
        "code_hash": code_hash
    }


def run_exact(execute_python, program):

    if digest(program["code"]) != program["code_hash"]:

        raise ValueError(
            "Execution code hash mismatch."
        )

    result = dict(
        execute_python(
            program["code"],
            approved=True
        )
    )

    result["code_hash"] = program["code_hash"]

    print(
        "Execution:",
        result.get("status"),
        "| exit:",
        result.get("exit_code")
    )

    print(
        str(result.get("output", ""))[:4000]
    )

    return result


def initial_state(case, original, execution):

    objective = (

        case["objective"]

        + " Preserve the function name and parameter interface. "

        "Preserve meaningful tests. "

        "The standalone program must exit successfully."
    )

    question = (

        "Repair the supplied synthetic Python program.\n"

        "REPAIR OBJECTIVE: "

        + objective
    )

    return question, {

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

        "code": (
            "```python\n"
            + original["code"]
            + "```"
        ),

        "report": "",

        "review": "",

        "review_history": [],

        "review_verdict": "unverified",

        "revision_count": 0,

        "revision_target": "",

        "execution": execution,

        "execution_repairs": []
    }


def evaluate_case(
    case,
    row,
    llm,
    repair_code,
    execute_python,
    prepare_python,
    max_repairs
):

    print("\n" + "=" * 72)

    print(
        case["id"],
        case["error"]
    )

    original = candidate(
        case["code"].rstrip() + "\n"
    )

    row["initial_candidate"] = original

    if not approve_code(
        "Fixed faulty program",
        original
    ):

        row["outcome"] = (
            "initial_approval_declined"
        )

        return

    execution = run_exact(
        execute_python,
        original
    )

    row["initial_execution"] = execution

    row["initial_executed"] = True

    row["initial_failure_detected"] = (

        execution.get("status") == "failed"

        and execution.get("exit_code") not in (
            None,
            0
        )

        and case["error"] in str(
            execution.get("output", "")
        )
    )

    if not row["initial_failure_detected"]:

        row["outcome"] = (
            "initial_failure_not_reproduced"
        )

        return

    question, result = initial_state(
        case,
        original,
        execution
    )

    previous = original

    for attempt in range(
        1,
        max_repairs + 1
    ):

        print(
            f"\nRepair {attempt}/{max_repairs}"
        )

        print(
            "The configured LLM receives "
            "the synthetic code and error."
        )

        if input(
            "Approve AI correction? [y/N]: "
        ).strip().lower() != "y":

            row["outcome"] = (
                "repair_approval_declined"
            )

            return

        record = {

            "attempt": attempt,

            "previous_code_hash": (
                previous["code_hash"]
            ),

            "helper_returned": False
        }

        row["repairs"].append(record)

        start = time.perf_counter()

        try:

            correction = repair_code(
                llm,
                question,
                result,
                execution
            )

            record["helper_returned"] = True

        finally:

            record["repair_seconds"] = round(
                time.perf_counter() - start,
                6
            )

        repaired = checked_preview(
            prepare_python,
            correction
        )

        record["candidate"] = repaired

        record["review"] = correction.get(
            "review"
        )

        if (
            repaired["code_hash"]
            == previous["code_hash"]
        ):

            row["outcome"] = "repair_unchanged"

            return

        print(
            "Reviewer:",
            (
                correction.get("review") or {}
            ).get("verdict")
        )

        if not approve_code(
            "Repaired program — fresh approval",
            repaired
        ):

            row["outcome"] = (
                "repaired_execution_declined"
            )

            return

        execution = run_exact(
            execute_python,
            repaired
        )

        record["execution"] = execution

        if (

            execution.get("status") == "success"

            and execution.get("exit_code") == 0

        ):

            verification = verify(
                case,
                repaired
            )

            row["verification"] = verification

            row["verified_repair"] = bool(
                verification["passed"]
            )

            if row["verified_repair"]:

                row["outcome"] = "verified_repair"

            elif verification["status"] == "declined":

                row["outcome"] = (
                    "verification_declined"
                )

            else:

                row["outcome"] = (
                    "functional_verification_failed"
                )

            return

        if execution.get("status") not in {

            "failed",
            "timeout",
            "output_limit"

        }:

            row["outcome"] = (
                "execution_not_eligible_for_repair"
            )

            return

        decision = correction.get("review") or {}

        result["code"] = correction["code"]

        result["execution"] = execution

        result["review_verdict"] = decision.get(
            "verdict",
            "unverified"
        )

        result["execution_repairs"].append({

            "repair_number": attempt,

            "previous_code_hash": (
                previous["code_hash"]
            ),

            "new_code_hash": (
                repaired["code_hash"]
            )
        })

        previous = repaired

    row["outcome"] = "repair_limit_reached"


def percent(a, b):

    return round(
        100 * a / b,
        2
    ) if b else None


def summary(rows, planned):

    executed = [
        r for r in rows
        if r["initial_executed"]
    ]

    detected = [
        r for r in rows
        if r["initial_failure_detected"]
    ]

    requested = [
        r for r in rows
        if r["repairs"]
    ]

    verified = [
        r for r in rows
        if r["verified_repair"]
    ]

    first = sum(
        len(r["repairs"]) == 1
        for r in verified
    )

    durations = [

        a["repair_seconds"]

        for r in rows

        for a in r["repairs"]

        if (
            a.get("helper_returned")
            and "repair_seconds" in a
        )
    ]

    return {

        "planned_cases": planned,

        "attempted_cases": len(rows),

        "initial_executions": len(executed),

        "expected_initial_failures_detected": len(
            detected
        ),

        "failure_detection_rate_percent": percent(
            len(detected),
            len(executed)
        ),

        "repair_requested_cases": len(
            requested
        ),

        "repair_helper_calls_completed": sum(

            a.get("helper_returned", False)

            for r in rows

            for a in r["repairs"]
        ),

        "verified_repairs": len(
            verified
        ),

        "first_attempt_verified_repairs": first,

        "verified_repair_rate_requested_percent": percent(
            len(verified),
            len(requested)
        ),

        "first_attempt_verified_rate_requested_percent": percent(
            first,
            len(requested)
        ),

        "verified_rate_all_planned_percent": percent(
            len(verified),
            planned
        ),

        "mean_repair_attempts": (

            round(
                statistics.mean(
                    len(r["repairs"])
                    for r in requested
                ),
                4
            )

            if requested

            else None
        ),

        "mean_completed_repair_seconds": (

            round(
                statistics.mean(durations),
                6
            )

            if durations

            else None
        ),

        "verified_functional_tests": sum(

            r.get(
                "verification",
                {}
            ).get(
                "test_count",
                0
            )

            for r in verified
        ),

        "benchmark_errors": sum(

            r["outcome"] == "repair_benchmark_error"

            for r in rows
        ),

        "rate_limit_errors": sum(

            r["outcome"] == "provider_rate_limited"

            for r in rows
        )
    }


def save(folder, report):

    report["summary"] = summary(
        report["cases"],
        report["planned_cases"]
    )

    (folder / "results.json").write_text(

        json.dumps(
            report,
            indent=2,
            ensure_ascii=False
        ),

        encoding="utf-8"
    )

    fields = [

        "case_id",

        "expected_error",

        "initial_executed",

        "initial_failure_detected",

        "repair_attempts",

        "verified_repair",

        "outcome",

        "error"
    ]

    with (folder / "results.csv").open(

        "w",

        newline="",

        encoding="utf-8-sig"

    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=fields
        )

        writer.writeheader()

        for row in report["cases"]:

            item = {

                k: row.get(k, "")

                for k in fields
            }

            item["repair_attempts"] = len(
                row["repairs"]
            )

            writer.writerow(item)


def error_details(exc):

    detail = type(exc).__name__

    status = re.search(

        r"\bHTTP\s+([1-5]\d{2})\b",

        str(exc),

        re.IGNORECASE
    )

    if status:

        detail += ": HTTP " + status.group(1)

    if isinstance(exc, KeyError) and exc.args:

        field = str(exc.args[0])

        if re.fullmatch(
            r"[A-Za-z_][A-Za-z0-9_]*",
            field
        ):

            detail += ": missing field " + field

    if isinstance(exc, ValueError) and str(exc) in {

        "Invalid repair response.",

        "Missing repaired code.",

        "Missing executable preview.",

        "Repaired code hash mismatch.",

        "Execution code hash mismatch."

    }:

        detail += ": " + str(exc)

    frames = traceback.extract_tb(
        exc.__traceback__
    )

    if frames:

        frame = frames[-1]

        detail += (

            f" ({Path(frame.filename).name}:"

            f"{frame.lineno}, {frame.name})"
        )

    return detail, bool(

        status

        and status.group(1) == "429"
    )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(

        "--consent-llm",

        action="store_true"
    )

    parser.add_argument(

        "--limit",

        type=int,

        choices=range(
            1,
            len(CASES) + 1
        ),

        default=len(CASES)
    )

    args = parser.parse_args()

    if not args.consent_llm:

        parser.error(
            "--consent-llm is required"
        )

    sys.path.insert(
        0,
        str(BACKEND)
    )

    from dotenv import load_dotenv

    load_dotenv(
        BACKEND / ".env"
    )

    from agentos.llm import LLM

    from agentos.executor import (
        execute_python,
        prepare_python
    )

    from agentos.repair import (
        repair_code,
        MAX_EXECUTION_REPAIRS
    )

    llm = LLM()

    if not llm.enabled:

        raise RuntimeError(
            "Configured LLM is unavailable."
        )

    folder = (

        BACKEND

        / "benchmarks"

        / "results"

        / (

            "repair_only_v2_"

            + datetime.now(
                timezone.utc
            ).strftime(
                "%Y%m%d_%H%M%S"
            )

            + "_"

            + uuid4().hex[:6]
        )
    )

    folder.mkdir(
        parents=True
    )

    report = {

        "created_utc": datetime.now(
            timezone.utc
        ).isoformat(),

        "model": str(
            getattr(
                llm,
                "model",
                "not recorded"
            )
        ),

        "scope": (
            "Controlled repair helper evaluation "
            "with fixed synthetic fixtures."
        ),

        "limitations": (
            "The benchmark invokes the existing repair "
            "helper directly, with CLI approval and "
            "Docker execution. HTTP approval enforcement "
            "was evaluated separately. Functional "
            "correctness is measured on fixed test inputs."
        ),

        "planned_cases": args.limit,

        "cases": []
    }

    print(

        "Configured model:",

        report["model"]
    )

    print(

        "Planned controlled cases:",

        args.limit
    )

    print(

        "Results directory:",

        folder
    )

    for case in CASES[:args.limit]:

        row = {

            "case_id": case["id"],

            "expected_error": case["error"],

            "initial_executed": False,

            "initial_failure_detected": False,

            "verified_repair": False,

            "outcome": "not_completed",

            "repairs": []
        }

        report["cases"].append(row)

        stop = False

        try:

            evaluate_case(

                case,

                row,

                llm,

                repair_code,

                execute_python,

                prepare_python,

                MAX_EXECUTION_REPAIRS
            )

        except (KeyboardInterrupt, EOFError):

            row["outcome"] = "interrupted"

            stop = True

        except Exception as exc:

            row["error"], limited = error_details(
                exc
            )

            row["outcome"] = (

                "provider_rate_limited"

                if limited

                else "repair_benchmark_error"
            )

            stop = True

        print(

            "Outcome:",

            row["outcome"],

            row.get("error", "")
        )

        save(
            folder,
            report
        )

        if stop:

            print(
                "Stopping this run to preserve "
                "results and avoid repeated errors."
            )

            break

    save(
        folder,
        report
    )

    print(
        "\n--- Controlled repair-only summary ---"
    )

    print(

        json.dumps(
            report["summary"],
            indent=2
        )
    )

    print(
        "JSON:",
        folder / "results.json"
    )

    print(
        "CSV:",
        folder / "results.csv"
    )


if __name__ == "__main__":

    main()