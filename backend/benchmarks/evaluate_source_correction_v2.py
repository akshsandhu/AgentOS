import argparse
import json
import time

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx

import evaluate_correction as bench


BACKEND = Path(__file__).resolve().parents[1]


def source_job(client, case, row):

    objective = case["objective"]

    if case["id"] == "E05":

        objective += (
            " A valid integer string may contain leading "
            "or trailing whitespace and an optional plus "
            "or minus sign. Return an integer for valid "
            "integer strings and None for invalid strings "
            "or non-string inputs. Decimal strings must "
            "not be accepted as integers."
        )

    objective += (
        " Preserve the function name, parameter interface "
        "and meaningful tests. "
        "Any additional assertions must be consistent "
        "with the stated input and output requirements. "
        "The standalone program must exit successfully."
    )

    row["submitted_objective"] = objective
    row["benchmark_version"] = "exact_source_v2"

    result = bench.request_json(
        client,
        "POST",
        "/api/jobs/source-code",
        json={
            "objective": objective,
            "code": case["code"],
            "allow_repair": True
        }
    )

    jid = result["id"]

    row["job_id"] = jid

    metadata = (
        (result.get("result") or {})
        .get("source_submission") or {}
    )

    if (
        result.get("status") != "completed"
        or result.get("mode") != "LLM"
        or metadata.get("kind") != "user_provided"
        or metadata.get("llm_generation_used") is not False
    ):
        raise ValueError(
            "Unexpected source job metadata."
        )

    initial = bench.preview(
        client,
        jid
    )

    expected_code = (
        case["code"].rstrip("\n") + "\n"
    )

    row["initial_preview"] = initial

    if (
        initial["code"] != expected_code
        or metadata.get("code_hash") != initial["code_hash"]
    ):
        raise ValueError(
            "Exact source preservation failed."
        )

    row["initial_exact"] = True

    return jid, initial


def evaluate_case(client, case, row):

    print("\n" + "=" * 72)

    print(
        case["id"],
        case["error"]
    )

    jid, candidate = source_job(

        client,

        case,

        row
    )

    print(
        "Exact source preservation: PASS"
    )

    print(
        "Initial approval includes two "
        "negative approval-control probes."
    )

    if not bench.approve_code(

        "Fixed faulty source",

        candidate

    ):

        row["outcome"] = (
            "initial_approval_declined"
        )

        return

    if not bench.check_gate(

        client,

        jid,

        "execute",

        bench.payload(
            candidate,
            False
        ),

        400,

        "execute_without_approval",

        row

    ):

        row["outcome"] = "approval_gate_failed"

        return

    stale = (

        "0" * 64

        if candidate["code_hash"] != "0" * 64

        else "1" * 64
    )

    if not bench.check_gate(

        client,

        jid,

        "execute",

        {
            "approved": True,
            "code_hash": stale
        },

        409,

        "execute_stale_hash",

        row

    ):

        row["outcome"] = "approval_gate_failed"

        return

    execution = bench.run_candidate(

        client,

        jid,

        candidate
    )

    row["initial_execution"] = execution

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

    for attempt in range(
        1,
        bench.MAX_REPAIRS + 1
    ):

        print(
            f"\nRepair {attempt}/{bench.MAX_REPAIRS}"
        )

        print(
            "The configured LLM receives "
            "the synthetic source and failure output."
        )

        if input(
            "Approve AI correction? [y/N]: "
        ).strip().lower() != "y":

            row["outcome"] = (
                "repair_approval_declined"
            )

            return

        if bench.preview(
            client,
            jid
        ) != candidate:

            row["outcome"] = (
                "candidate_changed_before_repair"
            )

            return

        if not bench.check_gate(

            client,

            jid,

            "repair",

            bench.payload(
                candidate,
                False
            ),

            400,

            "repair_without_approval",

            row

        ):

            row["outcome"] = (
                "approval_gate_failed"
            )

            return

        record = {

            "attempt": attempt,

            "previous_code_hash": (
                candidate["code_hash"]
            )
        }

        row["repairs"].append(record)

        start = time.perf_counter()

        try:

            bench.request_json(

                client,

                "POST",

                f"/api/jobs/{jid}/repair",

                json=bench.payload(
                    candidate,
                    True
                )
            )

        finally:

            record["repair_api_seconds"] = round(

                time.perf_counter() - start,

                6
            )

        repaired = bench.preview(

            client,

            jid
        )

        record["candidate"] = repaired

        if (

            repaired["code_hash"]

            == candidate["code_hash"]

        ):

            row["outcome"] = "repair_unchanged"

            return

        if not bench.approve_code(

            "Repaired program — fresh approval",

            repaired

        ):

            row["outcome"] = (
                "repaired_execution_declined"
            )

            return

        execution = bench.run_candidate(

            client,

            jid,

            repaired
        )

        record["execution"] = execution

        candidate = repaired

        if (

            execution.get("status") == "success"

            and execution.get("exit_code") == 0

        ):

            verification = bench.verify(

                case,

                candidate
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
                "not_eligible_for_further_repair"
            )

            return

    row["outcome"] = "repair_limit_reached"


def preserve(folder, report):

    report["verified_functional_tests"] = sum(

        r.get(
            "verification",
            {}
        ).get(
            "test_count",
            0
        )

        for r in report["cases"]

        if r["verified_repair"]
    )

    bench.save(
        folder,
        report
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
            len(bench.CASES) + 1
        ),

        default=len(bench.CASES)
    )

    parser.add_argument(

        "--pause-seconds",

        type=int,

        choices=range(0, 61),

        default=10
    )

    args = parser.parse_args()

    if not args.consent_llm:

        parser.error(
            "--consent-llm is required"
        )

    folder = (

        BACKEND

        / "benchmarks"

        / "results"

        / (

            "source_correction_eval_"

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

        "scope": (

            "End-to-end HTTP source submission, "

            "execution, repair and independent verification."
        ),

        "limitations": (

            "Uses user-provided exact source rather than "

            "LLM initial generation. This is a separate "

            "workflow from the original generated-code benchmark."
        ),

        "planned_cases": args.limit,

        "cases": []
    }

    print(

        "Planned cases:",

        args.limit
    )

    print(

        "Results:",

        folder
    )

    with httpx.Client(

        base_url=bench.BASE_URL,

        timeout=300

    ) as client:

        for index, case in enumerate(

            bench.CASES[:args.limit]

        ):

            row = {

                "case_id": case["id"],

                "expected_error": case["error"],

                "outcome": "not_completed",

                "initial_exact": False,

                "initial_failure_detected": False,

                "verified_repair": False,

                "gates": [],

                "repairs": []
            }

            report["cases"].append(row)

            stop = False

            try:

                evaluate_case(

                    client,

                    case,

                    row
                )

            except (KeyboardInterrupt, EOFError):

                row["outcome"] = "interrupted"

                stop = True

            except httpx.HTTPStatusError as exc:

                row["outcome"] = "api_error"

                row["error"] = (

                    f"HTTP {exc.response.status_code}"
                )

                try:

                    detail = exc.response.json().get(
                        "detail"
                    )

                    if isinstance(detail, str):

                        row["error"] += (
                            ": " + detail[:300]
                        )

                except (ValueError, AttributeError):

                    pass

                stop = exc.response.status_code in {

                    401,

                    403,

                    404,

                    429,

                    503
                }

            except Exception as exc:

                row["outcome"] = "benchmark_error"

                row["error"] = type(exc).__name__

                if str(exc) in {

                    "Unexpected source job metadata.",

                    "Exact source preservation failed."

                }:

                    row["error"] += (
                        ": " + str(exc)
                    )

                stop = True

            print(

                "Outcome:",

                row["outcome"],

                row.get("error", "")
            )

            preserve(

                folder,

                report
            )

            if (

                row["outcome"] == "approval_gate_failed"

                or stop

            ):

                print(
                    "Stopping to preserve results "
                    "and avoid repeated errors."
                )

                break

            if index + 1 < args.limit:

                time.sleep(
                    args.pause_seconds
                )

    preserve(
        folder,
        report
    )

    print(
        "\n--- Exact-source end-to-end summary ---"
    )

    print(

        json.dumps(
            report["summary"],
            indent=2
        )
    )

    print(

        "Verified functional tests:",

        report["verified_functional_tests"]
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