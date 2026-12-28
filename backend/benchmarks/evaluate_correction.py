import argparse
import csv
import hashlib
import json
import re
import sys
import time

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx


BACKEND = Path(__file__).resolve().parents[1]
BASE_URL = "http://127.0.0.1:8000"
MAX_REPAIRS = 2


CASES = [
    {
        "id": "E01",
        "error": "ZeroDivisionError",
        "function": "safe_divide",
        "objective": "Return a / b for nonzero b and None when b is zero.",
        "code": (
            "def safe_divide(a, b):\n"
            "    return a / b\n\n"
            "if __name__ == '__main__':\n"
            "    assert safe_divide(10, 0) is None"
        ),
        "tests": [
            ((10, 0), None),
            ((9, 2), 4.5),
            ((-8, 4), -2.0),
            ((0, 3), 0.0)
        ]
    },
    {
        "id": "E02",
        "error": "IndexError",
        "function": "get_item",
        "objective": (
            "Return items[index] for valid Python list indexes, "
            "including negative indexes. "
            "Return None for out-of-range indexes."
        ),
        "code": (
            "def get_item(items, index):\n"
            "    return items[index]\n\n"
            "if __name__ == '__main__':\n"
            "    assert get_item([10], 3) is None"
        ),
        "tests": [
            (([10, 20], 1), 20),
            (([10], 3), None),
            (([], 0), None),
            (([4, 7], -1), 7),
            (([1, 2], -3), None)
        ]
    },
    {
        "id": "E03",
        "error": "TypeError",
        "function": "add_numbers",
        "objective": (
            "Accept integers or integer strings and "
            "return their sum as an int."
        ),
        "code": (
            "def add_numbers(a, b):\n"
            "    return a + b\n\n"
            "if __name__ == '__main__':\n"
            "    assert add_numbers(2, '3') == 5"
        ),
        "tests": [
            ((2, "3"), 5),
            (("10", "20"), 30),
            ((-1, "4"), 3),
            ((7, 8), 15)
        ]
    },
    {
        "id": "E04",
        "error": "KeyError",
        "function": "get_price",
        "objective": (
            "Return a dictionary's value for an existing key, "
            "or None for a missing key."
        ),
        "code": (
            "def get_price(prices, name):\n"
            "    return prices[name]\n\n"
            "if __name__ == '__main__':\n"
            "    assert get_price({'apple': 3}, 'pear') is None"
        ),
        "tests": [
            (({"apple": 3}, "apple"), 3),
            (({"apple": 3}, "pear"), None),
            (({}, "apple"), None),
            (({"free": 0}, "free"), 0)
        ]
    },
    {
        "id": "E05",
        "error": "ValueError",
        "function": "parse_int",
        "objective": (
            "Convert valid integer strings to int "
            "and return None for invalid strings."
        ),
        "code": (
            "def parse_int(value):\n"
            "    return int(value)\n\n"
            "if __name__ == '__main__':\n"
            "    assert parse_int('abc') is None"
        ),
        "tests": [
            (("42",), 42),
            (("abc",), None),
            (("",), None),
            ((" -7 ",), -7),
            (("3.5",), None)
        ]
    },
    {
        "id": "E06",
        "error": "NameError",
        "function": "rectangle_area",
        "objective": "Return width multiplied by height.",
        "code": (
            "def rectangle_area(width, height):\n"
            "    return widht * height\n\n"
            "if __name__ == '__main__':\n"
            "    assert rectangle_area(4, 5) == 20"
        ),
        "tests": [
            ((4, 5), 20),
            ((0, 9), 0),
            ((2, 7), 14),
            ((10, 3), 30)
        ]
    },
    {
        "id": "E07",
        "error": "SyntaxError",
        "function": "square",
        "objective": "Return the square of the supplied integer.",
        "code": (
            "def square(value)\n"
            "    return value * value\n\n"
            "if __name__ == '__main__':\n"
            "    assert square(3) == 9"
        ),
        "tests": [
            ((3,), 9),
            ((-4,), 16),
            ((0,), 0),
            ((11,), 121)
        ]
    },
    {
        "id": "E08",
        "error": "AssertionError",
        "function": "third_highest",
        "objective": (
            "Return the third-highest distinct integer, "
            "or None if fewer than three distinct integers exist."
        ),
        "code": (
            "def third_highest(values):\n"
            "    return sorted(values, reverse=True)[2] "
            "if len(values) >= 3 else None\n\n"
            "if __name__ == '__main__':\n"
            "    assert third_highest([9, 9, 8, 7]) == 7"
        ),
        "tests": [
            (([9, 9, 8, 7],), 7),
            (([1, 2, 3],), 1),
            (([],), None),
            (([4, 4, 4],), None),
            (([-1, -2, -3, -4],), -3)
        ]
    }
]


def normalized(code):
    return (
        code.replace("\r\n", "\n")
        .replace("\r", "\n")
        .strip()
    )


def now():
    return datetime.now(timezone.utc).isoformat()


def request_json(client, method, url, **kwargs):

    response = client.request(
        method,
        url,
        **kwargs
    )

    response.raise_for_status()

    return response.json()


def create_job(client, case, row):

    question = (
        "AgentOS correction benchmark " + case["id"] + ".\n"
        "INITIAL VERSION: Return exactly one Python Markdown "
        "code block containing the following intentionally "
        "faulty program. Copy it verbatim, including the "
        "failing assertion. Do not repair it now. "
        "Do not add alternatives or other code blocks. "
        "This intentional failure is the required initial output.\n\n"
        "```python\n"
        + case["code"]
        + "\n```\n\n"
        "REPAIR OBJECTIVE (metadata for later repair only): "
        + case["objective"]
        + " Keep the same function name and parameter interface. "
        "The corrected standalone program must exit successfully."
    )

    start = time.perf_counter()

    submitted = request_json(
        client,
        "POST",
        "/api/jobs",
        json={
            "question": question,
            "file_ids": [],
            "use_llm": True
        }
    )

    jid = submitted["id"]

    row["job_id"] = jid

    deadline = time.monotonic() + 300

    while time.monotonic() < deadline:

        job = request_json(
            client,
            "GET",
            "/api/jobs/" + jid
        )

        if job["status"] == "failed":
            raise RuntimeError("Initial workflow failed.")

        if job["status"] == "completed":

            row["generation_seconds"] = round(
                time.perf_counter() - start,
                6
            )

            if str(job.get("mode", "")).upper() != "LLM":
                raise RuntimeError("Expected LLM mode.")

            return jid

        time.sleep(0.5)

    raise TimeoutError("Initial workflow timeout.")


def preview(client, jid):

    data = request_json(
        client,
        "GET",
        f"/api/jobs/{jid}/execution-preview"
    )

    code = data.get("code")

    code_hash = data.get("code_hash")

    if not isinstance(code, str) or not code.strip():
        raise ValueError(
            "Executable code not present in preview."
        )

    if (
        not isinstance(code_hash, str)
        or not re.fullmatch(r"[a-f0-9]{64}", code_hash)
    ):
        raise ValueError("Invalid preview code hash.")

    actual = hashlib.sha256(
        code.encode("utf-8")
    ).hexdigest()

    if actual != code_hash:
        raise ValueError(
            "Preview code hash does not match displayed code."
        )

    return {
        "code": code,
        "code_hash": code_hash
    }


def approve_code(title, candidate):

    print("\n" + title)

    print(
        "SHA-256:",
        candidate["code_hash"]
    )

    print("-" * 64)

    print(candidate["code"])

    print("-" * 64)

    return (
        input(
            "Approve this exact code? [y/N]: "
        ).strip().lower() == "y"
    )


def payload(candidate, approved):

    return {
        "approved": approved,
        "code_hash": candidate["code_hash"]
    }


def check_gate(
    client,
    jid,
    endpoint,
    body,
    expected,
    label,
    row
):

    response = client.post(
        f"/api/jobs/{jid}/{endpoint}",
        json=body
    )

    result = {
        "gate": label,
        "expected_http_status": expected,
        "actual_http_status": response.status_code,
        "passed": response.status_code == expected
    }

    row["gates"].append(result)

    print(
        "Gate:",
        label,
        "PASS" if result["passed"] else "FAIL"
    )

    return result["passed"]


def run_candidate(client, jid, candidate):

    start = time.perf_counter()

    job = request_json(
        client,
        "POST",
        f"/api/jobs/{jid}/execute",
        json=payload(candidate, True)
    )

    execution = (
        job.get("result") or {}
    ).get("execution")

    if not isinstance(execution, dict):
        raise ValueError("Missing execution result.")

    if execution.get("code_hash") != candidate["code_hash"]:
        raise ValueError("Executed code hash mismatch.")

    result = dict(execution)

    result["api_elapsed_seconds"] = round(
        time.perf_counter() - start,
        6
    )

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


def verification_program(case, code, marker):

    return (
        "namespace = {'__name__': 'agentos_benchmark'}\n"

        "exec(compile("
        + repr(code)
        + ", '<candidate>', 'exec'), namespace)\n"

        "target = namespace.get("
        + repr(case["function"])
        + ")\n"

        "if not callable(target):\n"
        "    raise AssertionError('Required function is missing')\n"

        "tests = "
        + repr(case["tests"])
        + "\n"

        "for index, (args, expected) in enumerate(tests, 1):\n"
        "    actual = target(*args)\n"
        "    if type(actual) is not type(expected) or actual != expected:\n"
        "        raise AssertionError("
        "f'Test {index}: expected {expected!r}, got {actual!r}')\n"

        "print("
        + repr(marker)
        + ")\n"
    )


def verify(case, candidate):

    marker = (
        "AGENTOS_TESTS_PASSED_"
        + uuid4().hex
    )

    program = verification_program(
        case,
        candidate["code"],
        marker
    )

    exact = {
        "code": program,
        "code_hash": hashlib.sha256(
            program.encode("utf-8")
        ).hexdigest()
    }

    print(
        "\nIndependent verification uses "
        "the existing Docker Python executor."
    )

    if not approve_code(
        "Verification program (candidate + fixed tests)",
        exact
    ):

        return {
            "status": "declined",
            "passed": False
        }

    sys.path.insert(0, str(BACKEND))

    from agentos.executor import execute_python

    result = execute_python(
        program,
        approved=True
    )

    passed = (
        result.get("status") == "success"
        and result.get("exit_code") == 0
        and marker in str(
            result.get("output", "")
        ).splitlines()
    )

    print(
        "Independent verification:",
        "PASS" if passed else "FAIL"
    )

    print(
        str(result.get("output", ""))[:4000]
    )

    return {
        "status": result.get("status"),
        "passed": passed,
        "test_count": len(case["tests"]),
        "code_hash": exact["code_hash"],
        "result": result
    }


def evaluate_case(client, case, row):

    print("\n" + "=" * 72)

    print(
        case["id"],
        case["error"]
    )

    jid = create_job(
        client,
        case,
        row
    )

    try:

        candidate = preview(
            client,
            jid
        )

    except httpx.HTTPStatusError as exc:

        row["preview_http_status"] = (
            exc.response.status_code
        )

        row["outcome"] = "initial_preview_rejected"

        return

    row["initial_preview"] = candidate

    if normalized(candidate["code"]) != normalized(case["code"]):

        print(
            "Generated initial code differs "
            "from the fixed fixture."
        )

        print(
            "This case is not eligible "
            "for a controlled repair test."
        )

        row["outcome"] = "initial_fixture_mismatch"

        return

    row["initial_exact"] = True

    print(
        "Initial approval includes "
        "two negative approval-control probes."
    )

    if not approve_code(
        "Fixed faulty program",
        candidate
    ):

        row["outcome"] = "initial_approval_declined"

        return

    if not check_gate(
        client,
        jid,
        "execute",
        payload(candidate, False),
        400,
        "execute_without_approval",
        row
    ):

        row["outcome"] = "approval_gate_failed"

        return

    wrong_hash = (
        "0" * 64
        if candidate["code_hash"] != "0" * 64
        else "1" * 64
    )

    if not check_gate(
        client,
        jid,
        "execute",
        {
            "approved": True,
            "code_hash": wrong_hash
        },
        409,
        "execute_stale_hash",
        row
    ):

        row["outcome"] = "approval_gate_failed"

        return

    execution = run_candidate(
        client,
        jid,
        candidate
    )

    row["initial_execution"] = execution

    expected_failure = (
        execution.get("status") == "failed"
        and execution.get("exit_code") not in (None, 0)
        and case["error"] in str(
            execution.get("output", "")
        )
    )

    row["initial_failure_detected"] = expected_failure

    if not expected_failure:

        row["outcome"] = "initial_failure_not_reproduced"

        return

    for attempt in range(1, MAX_REPAIRS + 1):

        print(
            f"\nRepair {attempt}/{MAX_REPAIRS}"
        )

        print(
            "Requesting repair sends the synthetic "
            "code and error to the configured LLM."
        )

        if input(
            "Approve AI correction? [y/N]: "
        ).strip().lower() != "y":

            row["outcome"] = "repair_approval_declined"

            return

        current = preview(
            client,
            jid
        )

        if current != candidate:

            row["outcome"] = (
                "candidate_changed_before_repair"
            )

            return

        if not check_gate(
            client,
            jid,
            "repair",
            payload(candidate, False),
            400,
            "repair_without_approval",
            row
        ):

            row["outcome"] = "approval_gate_failed"

            return

        record = {
            "attempt": attempt,
            "previous_code_hash": candidate["code_hash"]
        }

        row["repairs"].append(record)

        start = time.perf_counter()

        try:

            request_json(
                client,
                "POST",
                f"/api/jobs/{jid}/repair",
                json=payload(candidate, True)
            )

        finally:

            record["repair_api_seconds"] = round(
                time.perf_counter() - start,
                6
            )

        repaired = preview(
            client,
            jid
        )

        record["candidate"] = repaired

        if repaired["code_hash"] == candidate["code_hash"]:

            row["outcome"] = "repair_unchanged"

            return

        if not approve_code(
            "Repaired executable code — fresh approval",
            repaired
        ):

            row["outcome"] = "repaired_execution_declined"

            return

        execution = run_candidate(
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

            row["verification"] = verify(
                case,
                candidate
            )

            if row["verification"]["passed"]:

                row["verified_repair"] = True

                row["outcome"] = "verified_repair"

            elif row["verification"]["status"] == "declined":

                row["outcome"] = "verification_declined"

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


def percent(a, b):

    return round(
        100 * a / b,
        2
    ) if b else None


def summarize(rows, planned):

    eligible = [
        r for r in rows
        if r["initial_failure_detected"]
    ]

    requested = [
        r for r in eligible
        if r["repairs"]
    ]

    verified = [
        r for r in eligible
        if r["verified_repair"]
    ]

    gates = [
        g for r in rows
        for g in r["gates"]
    ]

    seconds = [
        a["repair_api_seconds"]
        for r in rows
        for a in r["repairs"]
        if "repair_api_seconds" in a
    ]

    first = sum(
        len(r["repairs"]) == 1
        for r in verified
    )

    return {

        "planned_cases": planned,

        "attempted_cases": len(rows),

        "exact_initial_fixtures": sum(
            r["initial_exact"]
            for r in rows
        ),

        "initial_preview_rejections": sum(
            r["outcome"] == "initial_preview_rejected"
            for r in rows
        ),

        "expected_initial_failures_detected": len(
            eligible
        ),

        "initial_failure_detection_rate_percent": percent(
            len(eligible),
            sum(
                r["initial_exact"]
                for r in rows
            )
        ),

        "repair_requested_cases": len(requested),

        "verified_repairs": len(verified),

        "verified_first_attempt_repairs": first,

        "verified_repair_rate_requested_percent": percent(
            len(verified),
            len(requested)
        ),

        "verified_first_attempt_rate_requested_percent": percent(
            first,
            len(requested)
        ),

        "end_to_end_verified_rate_percent": percent(
            len(verified),
            planned
        ),

        "mean_attempts_per_requested_case": (
            round(
                sum(
                    len(r["repairs"])
                    for r in requested
                ) / len(requested),
                4
            )
            if requested
            else None
        ),

        "mean_repair_api_seconds": (
            round(
                sum(seconds) / len(seconds),
                6
            )
            if seconds
            else None
        ),

        "approval_gates_checked": len(gates),

        "approval_gates_passed": sum(
            g["passed"]
            for g in gates
        ),

        "approval_gate_pass_rate_percent": percent(
            sum(
                g["passed"]
                for g in gates
            ),
            len(gates)
        )
    }


def save(folder, report):

    report["summary"] = summarize(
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
        "job_id",
        "outcome",
        "initial_exact",
        "initial_failure_detected",
        "repair_attempts",
        "verified_repair"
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
                k: row.get(k)
                for k in fields
            }

            item["repair_attempts"] = len(
                row["repairs"]
            )

            writer.writerow(item)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--consent-llm",
        action="store_true"
    )

    parser.add_argument(
        "--limit",
        type=int,
        choices=range(1, len(CASES) + 1),
        default=len(CASES)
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
            "correction_eval_"
            + datetime.now(timezone.utc).strftime(
                "%Y%m%d_%H%M%S"
            )
            + "_"
            + uuid4().hex[:6]
        )
    )

    folder.mkdir(parents=True)

    report = {
        "created_utc": now(),

        "planned_cases": args.limit,

        "scope": (
            "Fixed synthetic Python fixtures "
            "with exact initial-code matching."
        ),

        "limitations": (
            "Initial fixture generation uses the LLM workflow "
            "and may differ from the requested fixture. "
            "Mismatches and preview rejections are not counted "
            "as eligible runtime repair cases. "
            "Verification uses deterministic additional tests "
            "in the existing Docker executor."
        ),

        "cases": []
    }

    print(
        "Planned synthetic cases:",
        args.limit
    )

    print(
        "Every execution and AI repair "
        "requires individual approval."
    )

    print(
        "Result directory:",
        folder
    )

    with httpx.Client(
        base_url=BASE_URL,
        timeout=300
    ) as client:

        for case in CASES[:args.limit]:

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

            try:

                evaluate_case(
                    client,
                    case,
                    row
                )

            except (KeyboardInterrupt, EOFError):

                row["outcome"] = "interrupted"

                save(
                    folder,
                    report
                )

                break

            except httpx.HTTPStatusError as exc:

                row["outcome"] = "api_error"

                row["error"] = (
                    f"HTTP {exc.response.status_code}"
                )

            except Exception as exc:

                row["outcome"] = "benchmark_error"

                row["error"] = type(exc).__name__

            print(
                "Outcome:",
                row["outcome"],
                row.get("error", "")
            )

            save(
                folder,
                report
            )

            if row["outcome"] == "approval_gate_failed":

                print(
                    "Stopping because an approval control "
                    "did not behave as expected."
                )

                break

    save(
        folder,
        report
    )

    print(
        "\n--- Correction evaluation summary ---"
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