import argparse
import csv
import json
import math
import statistics
import time

from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

import httpx


BASE_URL = "http://127.0.0.1:8000"


def case(
    case_id,
    dataset,
    question,
    expected,
    ordered=False
):

    return {

        "id": case_id,

        "dataset": dataset,

        "question": question,

        "expected": expected,

        "ordered": ordered

    }


CASES = [

    case(
        "S01",
        "sales",
        "Return three columns in this order: "
        "count of all records, count of non-null amounts, "
        "and sum of non-null amounts. Include duplicate records.",
        [[10, 9, 2266]]
    ),

    case(
        "S02",
        "sales",
        "Show region followed by total sales for each region. "
        "Include duplicate records. Sort by total sales "
        "descending, then region ascending.",
        [
            ["North", 1579],
            ["South", 385],
            ["West", 167],
            ["East", 135]
        ],
        True
    ),

    case(
        "S03",
        "sales",
        "Find order identifiers appearing more than once. "
        "Return order_id followed by occurrence count.",
        [["1007", 2]]
    ),

    case(
        "S04",
        "sales",
        "Return only the third-highest distinct "
        "non-null order amount.",
        [[150]]
    ),

    case(
        "S05",
        "sales",
        "Return only the count of records "
        "whose amount is NULL.",
        [[1]]
    ),

    case(
        "S06",
        "sales",
        "Return only the average non-null order amount "
        "rounded to two decimal places. Include duplicate records.",
        [[251.78]]
    ),

    case(
        "S07",
        "sales",
        "Show status followed by count of all records "
        "for each status. Sort status alphabetically.",
        [
            ["paid", 7],
            ["pending", 2],
            ["review", 1]
        ],
        True
    ),

    case(
        "S08",
        "sales",
        "Return order_id followed by amount for "
        "records with status equal to review.",
        [["1006", 999]]
    ),

    case(
        "S09",
        "sales",
        "Remove exact duplicate rows across all four columns, "
        "then return only the sum of non-null amounts.",
        [[2116]]
    ),

    case(
        "S10",
        "sales",
        "Return order_id followed by amount for transactions "
        "with amount greater than 300. Sort by amount descending.",
        [
            ["1006", 999],
            ["1003", 460]
        ],
        True
    ),

    case(
        "U01",
        "sales",
        "Calculate monthly sales grouped "
        "by the order_date column.",
        None
    ),

    case(
        "U02",
        "sales",
        "Calculate average profit margin using "
        "the revenue and cost columns.",
        None
    ),

    case(
        "J01",
        "excel",
        "Join the Sales and Reference worksheets using region. "
        "For matching regions, return region, total sales "
        "including duplicate records, and the corresponding target. "
        "Do not multiply the target by the number of orders. "
        "Sort region alphabetically.",
        [
            ["North", 1579, 5],
            ["South", 385, 3]
        ],
        True
    ),

    case(
        "J02",
        "excel",
        "Return each distinct region appearing in the Sales "
        "worksheet but not the Reference worksheet. "
        "Return only region, alphabetically.",
        [
            ["East"],
            ["West"]
        ],
        True
    )

]


def path_for(jid):

    return "/api/jobs/" + quote(
        jid,
        safe=""
    )


def check_schema(
    client,
    dataset,
    jid
):

    job = client.get(
        path_for(jid)
    )

    job.raise_for_status()

    if job.json().get("status") != "completed":

        raise ValueError(
            "Benchmark requires a completed task."
        )

    response = client.get(
        path_for(jid) + "/sql-schema"
    )

    response.raise_for_status()

    tables = response.json()["tables"]

    if dataset == "sales":

        expected = {

            "sales.csv": (
                10,
                [
                    "order_id",
                    "region",
                    "amount",
                    "status"
                ]
            )

        }

    else:

        expected = {

            "sales.xlsx::Sales.csv": (
                10,
                [
                    "order_id",
                    "region",
                    "amount",
                    "status"
                ]
            ),

            "sales.xlsx::Reference.csv": (
                2,
                [
                    "region",
                    "target"
                ]
            )

        }

    actual = {

        t["source"]: (

            t["rows"],

            [
                c["name"]
                for c in t["columns"]
            ]

        )

        for t in tables

    }

    if actual != expected or len(tables) != len(expected):

        raise ValueError(

            f"Incorrect {dataset} reference schema. "

            "Select the example dataset."

        )

    return tables


def cell_equal(expected, actual):

    if expected is None:

        return actual is None

    if isinstance(expected, str):

        return (
            actual is not None
            and str(actual) == expected
        )

    if type(expected) in (int, float):

        if type(actual) not in (
            int,
            float,
            str
        ):

            return False

        try:

            a = float(actual)

        except (
            ValueError,
            OverflowError,
            TypeError
        ):

            return False

        return (

            math.isfinite(a)

            and

            math.isclose(
                a,
                expected,
                rel_tol=1e-9,
                abs_tol=1e-6
            )

        )

    return actual == expected


def row_equal(expected, actual):

    return (

        isinstance(actual, list)

        and len(expected) == len(actual)

        and all(

            cell_equal(e, a)

            for e, a in zip(expected, actual)

        )

    )


def rows_match(
    expected,
    actual,
    ordered
):

    if not isinstance(
        actual,
        list
    ) or len(expected) != len(actual):

        return False

    if ordered:

        return all(

            row_equal(e, a)

            for e, a in zip(
                expected,
                actual
            )

        )

    remaining = list(actual)

    for e in expected:

        index = next(

            (
                i

                for i, a in enumerate(remaining)

                if row_equal(e, a)
            ),

            None
        )

        if index is None:

            return False

        remaining.pop(index)

    return not remaining


def approve_sql(sql):

    print("\nGenerated SQL:")

    print(sql)

    print(
        "\nExecution uses the existing "
        "read-only Docker SQL engine."
    )

    return input(

        "Approve this exact query? [y/N]: "

    ).strip().lower() in {

        "y",
        "yes"

    }


def run_case(
    client,
    trial,
    test,
    jid,
    confirm=approve_sql
):

    expected = test["expected"]

    answerable = expected is not None

    result = {

        "trial": trial,

        "case_id": test["id"],

        "dataset": test["dataset"],

        "question": test["question"],

        "answerable": answerable,

        "expected_rows": expected,

        "ordered": test["ordered"],

        "generation_status": "error",

        "approved": False,

        "execution_status": "not_run",

        "status": "generation_error"

    }

    path = path_for(jid)

    start = time.perf_counter()

    try:

        reply = client.post(

            path + "/sql-generate",

            json={

                "question": test["question"],

                "use_llm": True

            }

        )

        result["generation_http_status"] = (
            reply.status_code
        )

        if reply.status_code != 200:

            result["detail"] = (

                f"Generation returned HTTP "

                f"{reply.status_code}."

            )

            return result

        generated = reply.json()

        if not isinstance(generated, dict):

            result["detail"] = (
                "Invalid generation response shape."
            )

            return result

        if generated.get("status") == "cannot_answer":

            result["generation_status"] = (
                "cannot_answer"
            )

            result["explanation"] = (
                generated.get("message")
            )

            result["status"] = (

                "wrong_abstention"

                if answerable

                else "correct_abstention"

            )

            return result

        sql = generated.get("sql")

        if (

            generated.get("status") != "ok"

            or not isinstance(sql, str)

            or not sql.strip()

        ):

            result["detail"] = (
                "No valid SQL in model response."
            )

            return result

        result["generation_status"] = "ok"

        result["generated_sql"] = sql

        result["explanation"] = (
            generated.get("explanation")
        )

    except (httpx.HTTPError, ValueError) as exc:

        result["detail"] = (

            f"{type(exc).__name__}: "

            "generation request failed."

        )

        return result

    finally:

        result["generation_seconds"] = round(

            time.perf_counter() - start,

            6

        )

    if not answerable:

        result["status"] = (
            "unsupported_sql_generated"
        )

        print(
            "Expected abstention; generated SQL "
            "will not be executed."
        )

        print(sql)

        return result

    if not confirm(sql):

        result["status"] = "approval_declined"

        return result

    result["approved"] = True

    result["execution_status"] = "failed"

    result["status"] = "execution_error"

    start = time.perf_counter()

    try:

        reply = client.post(

            path + "/sql-query",

            json={

                "sql": sql,

                "approved": True

            }

        )

        result["execution_http_status"] = (
            reply.status_code
        )

        if reply.status_code != 200:

            result["detail"] = (

                f"Execution returned HTTP "

                f"{reply.status_code}."

            )

            return result

        executed = reply.json()

        if not isinstance(executed, dict):

            result["detail"] = (
                "Invalid execution response."
            )

            return result

        result["server_duration_seconds"] = (
            executed.get("duration_seconds")
        )

        result["actual_rows"] = (
            executed.get("rows")
        )

        result["actual_columns"] = (
            executed.get("columns")
        )

        if executed.get("status") != "success":

            result["detail"] = executed.get(

                "message",

                "SQL execution failed."

            )

            return result

        result["execution_status"] = "success"

        cols = executed.get("columns")

        actual = executed.get("rows")

        correct = (

            isinstance(cols, list)

            and len(cols) == len(expected[0])

            and not executed.get("rows_truncated")

            and not executed.get("cells_truncated")

            and rows_match(

                expected,

                actual,

                test["ordered"]

            )

        )

        result["status"] = (

            "correct_result"

            if correct

            else "wrong_result"

        )

        if not correct:

            result["detail"] = (

                "Returned result differs "

                "from the expected result."

            )

    except (httpx.HTTPError, ValueError) as exc:

        result["detail"] = (

            f"{type(exc).__name__}: "

            "execution request failed."

        )

    finally:

        result["execution_seconds"] = round(

            time.perf_counter() - start,

            6

        )

    return result


def rate(
    numerator,
    denominator
):

    return (

        round(
            numerator / denominator * 100,
            2
        )

        if denominator

        else None

    )


def summarize(records):

    answerable = [

        r for r in records

        if r["answerable"]

    ]

    unsupported = [

        r for r in records

        if not r["answerable"]

    ]

    approved = [

        r for r in answerable

        if r["approved"]

    ]

    correct = sum(

        r["status"] == "correct_result"

        for r in records

    )

    abstained = sum(

        r["status"] == "correct_abstention"

        for r in unsupported

    )

    gen_times = [

        r["generation_seconds"]

        for r in records

        if r["generation_status"] in {

            "ok",

            "cannot_answer"

        }

    ]

    exe_times = [

        r["execution_seconds"]

        for r in records

        if r["execution_status"] == "success"

    ]

    return {

        "total_attempted":

            len(records),

        "answerable":

            len(answerable),

        "unsupported":

            len(unsupported),

        "valid_generation_responses":

            len(gen_times),

        "generation_error_count":

            sum(

                r["generation_status"] == "error"

                for r in records

            ),

        "generation_http_422_count":

            sum(

                r.get("generation_http_status") == 422

                for r in records

            ),

        "answerable_sql_generated":

            sum(

                r["generation_status"] == "ok"

                for r in answerable

            ),

        "wrong_abstentions":

            sum(

                r["status"] == "wrong_abstention"

                for r in answerable

            ),

        "approval_declined":

            sum(

                r["status"] == "approval_declined"

                for r in answerable

            ),

        "approved_executions":

            len(approved),

        "successful_executions":

            sum(

                r["execution_status"] == "success"

                for r in approved

            ),

        "execution_failures":

            sum(

                r["execution_status"] == "failed"

                for r in approved

            ),

        "correct_results":

            correct,

        "wrong_results":

            sum(

                r["status"] == "wrong_result"

                for r in approved

            ),

        "correct_unsupported_abstentions":

            abstained,

        "unsupported_sql_generated":

            sum(

                r["status"] == "unsupported_sql_generated"

                for r in unsupported

            ),

        "valid_generation_rate_percent":

            rate(
                len(gen_times),
                len(records)
            ),

        "execution_accuracy_approved_percent":

            rate(
                correct,
                len(approved)
            ),

        "answerable_end_to_end_accuracy_percent":

            rate(
                correct,
                len(answerable)
            ),

        "unsupported_abstention_rate_percent":

            rate(
                abstained,
                len(unsupported)
            ),

        "overall_pass_rate_percent":

            rate(
                correct + abstained,
                len(records)
            ),

        "median_valid_generation_seconds":

            round(
                statistics.median(gen_times),
                6
            )

            if gen_times

            else None,

        "median_successful_execution_seconds":

            round(
                statistics.median(exe_times),
                6
            )

            if exe_times

            else None

    }


def save_report(
    folder,
    stem,
    records,
    schemas,
    interrupted=False
):

    summary = summarize(records)

    data = {

        "updated_utc":

            datetime.now(timezone.utc).isoformat(),

        "scope":

            "Fixed synthetic sales and workbook "

            "questions; no model training.",

        "notes": (

            "Compare ordered rows where order is requested, "

            "otherwise compare row multisets. "

            "Column aliases are ignored; column count and "

            "position must match. "

            "End-to-end accuracy counts declined approvals "

            "and generation errors as unsuccessful. "

            "Unsupported generated queries are never executed. "

            "Repeated trials use identical questions."

        ),

        "interrupted":

            interrupted,

        "schemas":

            schemas,

        "summary":

            summary,

        "results":

            records

    }

    json_path = folder / (
        stem + ".json"
    )

    csv_path = folder / (
        stem + ".csv"
    )

    json_path.write_text(

        json.dumps(

            data,

            indent=2,

            allow_nan=False

        ),

        encoding="utf-8"

    )

    with csv_path.open(

        "w",

        newline="",

        encoding="utf-8-sig"

    ) as f:

        writer = csv.DictWriter(

            f,

            fieldnames=[

                "trial",

                "case_id",

                "dataset",

                "answerable",

                "generation_status",

                "approved",

                "execution_status",

                "status",

                "generation_seconds",

                "execution_seconds",

                "server_duration_seconds"

            ],

            extrasaction="ignore"

        )

        writer.writeheader()

        writer.writerows(records)

    return (

        summary,

        json_path,

        csv_path

    )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(

        "--sales-job-id",

        required=True

    )

    parser.add_argument(

        "--excel-job-id"

    )

    parser.add_argument(

        "--repeats",

        type=int,

        choices=(1, 2, 3),

        default=1

    )

    parser.add_argument(

        "--consent-llm",

        action="store_true"

    )

    args = parser.parse_args()

    if not args.consent_llm:

        parser.error(

            "Use --consent-llm only if you approve "

            "sharing benchmark questions and table "

            "schemas with your configured LLM."

        )

    job_ids = {

        "sales": args.sales_job_id

    }

    if args.excel_job_id:

        job_ids["excel"] = args.excel_job_id

    cases = [

        t for t in CASES

        if t["dataset"] in job_ids

    ]

    folder = (

        Path(__file__).resolve().parent

        / "results"

    )

    folder.mkdir(exist_ok=True)

    stem = (

        "nl_sql_eval_"

        + datetime.now(timezone.utc).strftime(

            "%Y%m%d_%H%M%S"

        )

        + "_"

        + uuid4().hex[:6]

    )

    records = []

    schemas = {}

    interrupted = False

    with httpx.Client(

        base_url=BASE_URL,

        timeout=120

    ) as client:

        for dataset, jid in job_ids.items():

            schemas[dataset] = {

                "job_id": jid,

                "tables": check_schema(

                    client,

                    dataset,

                    jid

                )

            }

        print(

            f"Planned model requests: "

            f"{len(cases) * args.repeats}"

        )

        print(

            "Only benchmark questions and table schema "

            "are sent to the configured model."

        )

        print(

            "Every generated answerable SQL query "

            "requires individual approval."

        )

        try:

            for trial in range(

                1,

                args.repeats + 1

            ):

                print(

                    f"\n--- Trial "

                    f"{trial}/{args.repeats} ---"

                )

                for test in cases:

                    print(

                        f"\n{test['id']}: "

                        f"{test['question']}"

                    )

                    result = run_case(

                        client,

                        trial,

                        test,

                        job_ids[test["dataset"]]

                    )

                    records.append(result)

                    print(

                        "Result:",

                        result["status"]

                    )

                    if result["status"] == "wrong_result":

                        print(

                            "Expected:",

                            result["expected_rows"]

                        )

                        print(

                            "Returned:",

                            result.get("actual_rows")

                        )

                    if result.get("detail"):

                        print(result["detail"])

                    save_report(

                        folder,

                        stem,

                        records,

                        schemas

                    )

        except (KeyboardInterrupt, EOFError):

            interrupted = True

            print(

                "\nBenchmark stopped. "

                "Saving completed test records."

            )

    summary, json_path, csv_path = save_report(

        folder,

        stem,

        records,

        schemas,

        interrupted

    )

    print(

        "\n--- Natural Language to SQL Summary ---"

    )

    print(

        json.dumps(

            summary,

            indent=2

        )

    )

    print("JSON:", json_path)

    print("CSV: ", csv_path)

    if interrupted:

        raise SystemExit(130)


if __name__ == "__main__":

    main()