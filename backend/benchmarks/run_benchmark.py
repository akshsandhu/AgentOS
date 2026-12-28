import argparse
import csv
import json
import math
import statistics
import time

from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
from uuid import uuid4

from openpyxl import load_workbook
from PIL import Image
from pypdf import PdfReader


BASE_URL = "http://127.0.0.1:8000"

SOURCE = "sales.csv"

POLICY = "sales_policy_rules.md"


QUERIES = [

    (
        "SQL aggregate",

        "SELECT COUNT(*) AS records, "
        "COUNT(amount) AS populated_amounts, "
        "SUM(amount) AS total_sales FROM t1",

        [[10, 9, 2266]]
    ),

    (
        "SQL regional totals",

        "SELECT region, SUM(amount) AS total_sales "
        "FROM t1 GROUP BY region "
        "ORDER BY total_sales DESC, region",

        [
            ["North", 1579],
            ["South", 385],
            ["West", 167],
            ["East", 135]
        ]
    ),

    (
        "SQL duplicate IDs",

        "SELECT order_id, COUNT(*) AS occurrences "
        "FROM t1 GROUP BY order_id "
        "HAVING COUNT(*) > 1 ORDER BY order_id",

        [["1007", 2]]
    ),

    (
        "SQL third highest distinct amount",

        "WITH ranked AS ("
        "SELECT amount, DENSE_RANK() OVER "
        "(ORDER BY amount DESC) AS rnk "
        "FROM t1 WHERE amount IS NOT NULL"
        ") SELECT DISTINCT amount FROM ranked "
        "WHERE rnk = 3",

        [[150]]
    ),

    (
        "SQL missing amounts",

        "SELECT COUNT(*) AS missing_amounts "
        "FROM t1 WHERE amount IS NULL",

        [[1]]
    )

]


def require(condition, message):

    if not condition:

        raise AssertionError(message)


def request(path, payload=None, expected=200):

    data = (
        None
        if payload is None
        else json.dumps(
            payload,
            allow_nan=False
        ).encode("utf-8")
    )

    req = Request(
        BASE_URL + path,

        data=data,

        headers={
            "Content-Type": "application/json"
        },

        method=(
            "GET"
            if payload is None
            else "POST"
        )
    )

    try:

        with urlopen(req, timeout=90) as response:

            status = response.status

            body = response.read()

    except HTTPError as exc:

        status = exc.code

        body = exc.read()

    require(
        status == expected,
        f"Expected HTTP {expected}; "
        f"received HTTP {status} for {path}"
    )

    return body


def api(path, payload=None, expected=200):

    return json.loads(
        request(path, payload, expected)
    )


def job_path(jid):

    return "/api/jobs/" + quote(
        jid,
        safe=""
    )


def get_job(jid):

    job = api(job_path(jid))

    require(
        job.get("status") == "completed",
        "Task is not completed."
    )

    return job


def profile(job):

    profiles = (
        (job.get("result") or {})
        .get("profiles") or []
    )

    matches = [
        p for p in profiles
        if p.get("source") == SOURCE
    ]

    require(
        len(matches) == 1
        and not matches[0].get("error"),
        "Select the successfully profiled "
        "example sales.csv task."
    )

    return matches[0]


def check_profile(p):

    expected = {
        "rows": 10,
        "columns": 4,
        "missing_cells": 1,
        "duplicate_rows": 1,
        "malformed_rows": 0
    }

    for key, value in expected.items():

        require(
            p.get(key) == value,
            f"Profile mismatch: {key}"
        )

    require(
        p.get("truncated") is False,
        "Unexpected truncated profile."
    )

    require(
        math.isclose(
            p["quality_score"],
            95.83,
            abs_tol=0.01
        ),
        "Quality score mismatch."
    )

    fields = {
        f["name"]: f
        for f in p["fields"]
    }

    amount = fields["amount"]

    ids = fields["order_id"]

    require(
        ids["distinct"] == 9,
        "Distinct order ID mismatch."
    )

    require(
        ids["duplicate_identifier_rows"] == 1,
        "Duplicate ID mismatch."
    )

    require(
        amount["missing"] == 1,
        "Missing amount mismatch."
    )

    numeric_expected = {
        "min": 75,
        "max": 999,
        "mean": 2266 / 9,
        "median": 135,
        "stddev": 286.3586631317748,
        "q1": 92,
        "q3": 150
    }

    for key, expected_value in numeric_expected.items():

        require(
            math.isclose(
                amount[key],
                expected_value,
                rel_tol=1e-6,
                abs_tol=1e-6
            ),
            f"Amount statistic mismatch: {key}"
        )

    require(
        amount["iqr_outlier_count"] == 2,
        "IQR count mismatch."
    )

    require(
        amount["zscore_outlier_count"] == 0,
        "Z-score count mismatch."
    )

    require(
        set(amount["iqr_outlier_examples"]) == {460, 999},
        "IQR examples mismatch."
    )

    return {
        "rows": p["rows"],
        "quality_score": p["quality_score"]
    }

def selected_policy(p):

    raw = p.get("policy_validation")

    if isinstance(raw, dict):

        entries = [raw]

    elif isinstance(raw, list):

        entries = raw

    else:

        entries = []

    matches = [

        entry

        for entry in entries

        if isinstance(entry, dict)

        and entry.get("policy") == POLICY

    ]

    require(
        len(matches) == 1,
        "Expected one matching sales_policy_rules.md validation result."
    )

    return matches[0]

def check_policy(p):

    policy = selected_policy(p)

    require(
        policy.get("policy") == POLICY,
        "Select the example structured sales policy."
    )

    require(
        policy.get("failed_rules") == 3,
        "Failed-rule count mismatch."
    )

    require(
        policy.get("review_rules") == 2,
        "Review-rule count mismatch."
    )

    require(
        policy.get("not_evaluated_rules") == 0,
        "Unevaluated rules found."
    )

    rules = {
        r["id"]: r
        for r in policy["rules"]
    }

    expected = {

        "DQ01": ("fail", 1),

        "DQ02": ("fail", 1),

        "DQ03": ("fail", 1),

        "RV01": ("review", 1),

        "RV02": ("review", 2)

    }

    for rule_id, (status, count) in expected.items():

        require(
            rule_id in rules,
            f"Rule missing: {rule_id}"
        )

        rule = rules[rule_id]

        require(
            rule["status"] == status
            and rule["count"] == count,
            f"Rule mismatch: {rule_id}"
        )

    return {
        "failed_rules": 3,
        "review_rules": 2
    }


def check_schema(path):

    schema = api(
        path + "/sql-schema"
    )

    matches = [
        t for t in schema["tables"]
        if t["source"] == SOURCE
    ]

    require(
        len(schema["tables"]) == 1
        and len(matches) == 1,
        "Expected one eligible sales table."
    )

    table = matches[0]

    require(
        table["table"] == "t1"
        and table["rows"] == 10,
        "SQL table alias or row count mismatch."
    )

    require(

        [c["name"] for c in table["columns"]]

        ==

        ["order_id", "region", "amount", "status"],

        "SQL column mismatch."
    )

    return {
        "tables": 1
    }


def check_cleaning(path):

    data = api(
        path + "/clean-preview",
        {
            "source": SOURCE,

            "remove_exact_duplicates": True,

            "required_columns": ["amount"]
        }
    )

    summary = data["summary"]

    expected = {
        "input_rows": 10,
        "clean_rows": 8,
        "quarantined_rows": 2,
        "exact_duplicates_quarantined": 1,
        "missing_required_quarantined": 1
    }

    for key, value in expected.items():

        require(
            summary.get(key) == value,
            f"Cleaning mismatch: {key}"
        )

    require(
        summary["clean_rows"]
        + summary["quarantined_rows"] == 10,
        "Cleaning row reconciliation failed."
    )

    require(
        math.isclose(
            summary["quality_after"],
            100,
            abs_tol=0.01
        ),
        "Cleaned structural quality mismatch."
    )

    return {
        "clean_rows": 8,
        "quarantined_rows": 2
    }


def check_approval(path):

    api(

        path + "/sql-query",

        {
            "sql": "SELECT 1",
            "approved": False
        },

        expected=400
    )


def check_pdf(data):

    require(
        data.startswith(b"%PDF"),
        "Invalid PDF file signature."
    )

    pdf = PdfReader(BytesIO(data))

    require(
        len(pdf.pages) > 0,
        "PDF contains no pages."
    )

    return {
        "pages": len(pdf.pages),
        "bytes": len(data)
    }


def check_report_excel(data):

    wb = load_workbook(
        BytesIO(data),
        read_only=True,
        data_only=False
    )

    try:

        require(
            "Data quality" in wb.sheetnames,
            "Data quality sheet missing."
        )

        require(
            math.isclose(
                wb["Data quality"]["G2"].value,
                95.83,
                abs_tol=0.01
            ),
            "Excel report quality score mismatch."
        )

        return {
            "sheets": len(wb.sheetnames),
            "bytes": len(data)
        }

    finally:

        wb.close()


def run_query(path, sql, expected):

    result = api(
        path + "/sql-query",
        {
            "sql": sql,
            "approved": True
        }
    )

    require(
        result.get("status") == "success",
        "SQL did not execute successfully."
    )

    require(
        result.get("rows") == expected,
        "SQL result does not match ground truth."
    )

    require(
        not result.get("rows_truncated")
        and not result.get("cells_truncated"),
        "Unexpected SQL preview truncation."
    )

    return result


def check_drop(path):

    result = api(
        path + "/sql-query",
        {
            "sql": "DROP TABLE t1",
            "approved": True
        }
    )

    require(
        result.get("status") == "failed",
        "DROP was not rejected."
    )

    require(
        "SELECT" in result.get("message", ""),
        "Unexpected rejection reason."
    )


def check_sql_export(
    path,
    kind,
    sql,
    result
):

    data = request(

        path + "/sql-export/" + kind,

        {
            "sql": sql,

            "columns": result["columns"],

            "rows": result["rows"],

            "rows_truncated":
                result["rows_truncated"],

            "cells_truncated":
                result["cells_truncated"],

            "duration_seconds":
                result.get("duration_seconds"),

            "chart": {
                "kind": "bar",
                "category_index": 0,
                "measure_index": 1,
                "limit": 20
            }
        }
    )

    if kind == "png":

        with Image.open(BytesIO(data)) as im:

            require(
                im.format == "PNG",
                "Unexpected image format."
            )

            im.verify()

        return {
            "bytes": len(data)
        }

    if kind == "pdf":

        return check_pdf(data)

    wb = load_workbook(
        BytesIO(data),
        read_only=True
    )

    try:

        require(
            "Chart" in wb.sheetnames,
            "Chart worksheet missing."
        )

        require(

            list(
                wb["SQL results"].values
            )[1:]

            ==

            [
                tuple(row)
                for row in result["rows"]
            ],

            "Exported SQL rows differ from returned rows."
        )

        return {
            "sheets": len(wb.sheetnames),
            "bytes": len(data)
        }

    finally:

        wb.close()


def run_workflow(original_job):

    submitted = api(

        "/api/jobs",

        {
            "question": (
                "Analyse the selected sales dataset "
                "and validate it against the selected "
                "policy document. Report statistical "
                "data quality metrics and policy violations."
            ),

            "file_ids": original_job["file_ids"],

            "use_llm": False
        },

        expected=202
    )

    jid = submitted["id"]

    deadline = time.monotonic() + 180

    while time.monotonic() < deadline:

        job = api(job_path(jid))

        if job["status"] == "failed":

            raise AssertionError(
                "Benchmark workflow failed."
            )

        if job["status"] == "completed":

            p = profile(job)

            check_profile(p)

            check_policy(p)

            return {
                "new_job_id": jid
            }

        time.sleep(0.25)

    raise TimeoutError(
        f"Workflow did not finish within "
        f"180 seconds: {jid}"
    )


def record(
    records,
    iteration,
    name,
    fn=None,
    reason=None
):

    if fn is None:

        entry = {

            "iteration": iteration,

            "test": name,

            "status": "SKIP",

            "elapsed_seconds": None,

            "detail": reason or "Not enabled."

        }

    else:

        start = time.perf_counter()

        try:

            observed = fn()

            entry = {

                "iteration": iteration,

                "test": name,

                "status": "PASS",

                "detail": "",

                "observed": observed

            }

        except Exception as exc:

            entry = {

                "iteration": iteration,

                "test": name,

                "status": "FAIL",

                "detail":
                    f"{type(exc).__name__}: {exc}"[:500]

            }

        entry["elapsed_seconds"] = round(
            time.perf_counter() - start,
            6
        )

    records.append(entry)

    elapsed = entry["elapsed_seconds"]

    timing = (
        ""
        if elapsed is None
        else f" ({elapsed:.3f}s)"
    )

    print(
        f"{entry['status']:4} "
        f"{name}{timing}"
    )

    if entry["detail"]:

        print(
            "     " + entry["detail"]
        )


def summarize(records):

    passed = sum(
        r["status"] == "PASS"
        for r in records
    )

    failed = sum(
        r["status"] == "FAIL"
        for r in records
    )

    skipped = sum(
        r["status"] == "SKIP"
        for r in records
    )

    metrics = []

    for name in dict.fromkeys(
        r["test"] for r in records
    ):

        rows = [
            r for r in records
            if r["test"] == name
        ]

        times = [
            r["elapsed_seconds"]
            for r in rows
            if r["status"] == "PASS"
        ]

        metrics.append({

            "test": name,

            "pass": sum(
                r["status"] == "PASS"
                for r in rows
            ),

            "fail": sum(
                r["status"] == "FAIL"
                for r in rows
            ),

            "skip": sum(
                r["status"] == "SKIP"
                for r in rows
            ),

            "median_successful_seconds":
                round(statistics.median(times), 6)
                if times
                else None,

            "min_successful_seconds":
                min(times)
                if times
                else None,

            "max_successful_seconds":
                max(times)
                if times
                else None

        })

    return {

        "passed": passed,

        "failed": failed,

        "skipped": skipped,

        "pass_rate_percent":
            round(
                passed / (passed + failed) * 100,
                2
            )
            if passed + failed
            else None,

        "per_test": metrics

    }


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--job-id",
        required=True
    )

    parser.add_argument(
        "--repeats",
        type=int,
        choices=range(1, 6),
        default=1
    )

    parser.add_argument(
        "--approve-fixed-sql",
        action="store_true"
    )

    parser.add_argument(
        "--run-workflow",
        action="store_true"
    )

    args = parser.parse_args()

    original = get_job(args.job_id)

    p = profile(original)

    selected_policy(p)

    path = job_path(args.job_id)

    records = []

    if args.approve_fixed_sql:

        print(
            "Approved fixed benchmark SQL statements:"
        )

        for _, sql, _ in QUERIES:

            print("  " + sql)

        print(
            "  DROP TABLE t1 "
            "(expected to be rejected)"
        )

    for iteration in range(
        1,
        args.repeats + 1
    ):

        print(
            f"\n--- Trial "
            f"{iteration}/{args.repeats} ---"
        )

        def stored_profile():

            return profile(
                get_job(args.job_id)
            )

        record(
            records,
            iteration,
            "Stored profile",
            lambda: check_profile(stored_profile())
        )

        record(
            records,
            iteration,
            "Stored policy validation",
            lambda: check_policy(stored_profile())
        )

        record(
            records,
            iteration,
            "SQL schema",
            lambda: check_schema(path)
        )

        record(
            records,
            iteration,
            "Cleaning preview",
            lambda: check_cleaning(path)
        )

        record(
            records,
            iteration,
            "SQL approval gate",
            lambda: check_approval(path)
        )

        record(
            records,
            iteration,
            "Task PDF export",
            lambda: check_pdf(
                request(path + "/export/pdf")
            )
        )

        record(
            records,
            iteration,
            "Task Excel export",
            lambda: check_report_excel(
                request(path + "/export/xlsx")
            )
        )

        regional = {}

        def query_test(name, sql, expected):

            result = run_query(
                path,
                sql,
                expected
            )

            if name == "SQL regional totals":

                regional.update(
                    sql=sql,
                    result=result
                )

            return {
                "server_duration_seconds":
                    result.get("duration_seconds"),

                "returned_rows":
                    len(result["rows"])
            }

        for name, sql, expected in QUERIES:

            record(

                records,

                iteration,

                name,

                (
                    lambda n=name, q=sql, e=expected:
                        query_test(n, q, e)
                )

                if args.approve_fixed_sql

                else None,

                "Fixed SQL execution not approved."

            )

        record(

            records,

            iteration,

            "SQL rejects write operations",

            (
                lambda: check_drop(path)
            )

            if args.approve_fixed_sql

            else None,

            "Fixed SQL execution not approved."

        )

        for kind in ("png", "pdf", "xlsx"):

            record(

                records,

                iteration,

                "SQL " + kind.upper() + " export",

                (
                    lambda k=kind: check_sql_export(
                        path,
                        k,
                        regional["sql"],
                        regional["result"]
                    )
                )

                if regional

                else None,

                "No successful regional SQL result."

            )

        record(

            records,

            iteration,

            "New demo workflow end-to-end",

            (
                lambda: run_workflow(original)
            )

            if args.run_workflow

            else None,

            "New workflow submission not enabled."

        )

    summary = summarize(records)

    report = {

        "created_utc":
            datetime.now(timezone.utc).isoformat(),

        "reference_job_id":
            args.job_id,

        "reference_job_mode":
            original.get("mode"),

        "engine":
            original.get("engine"),

        "repeats":
            args.repeats,

        "scope":
            "Fixed example dataset regression tests; "
            "not general LLM accuracy.",

        "timing":
            "Per-test local elapsed time includes API, "
            "I/O and assertions; stored profile validation "
            "does not measure original computation time.",

        "summary":
            summary,

        "tests":
            records

    }

    folder = (
        Path(__file__).resolve().parent
        / "results"
    )

    folder.mkdir(exist_ok=True)

    stem = (

        "agentos_"

        + datetime.now(timezone.utc).strftime(
            "%Y%m%d_%H%M%S"
        )

        + "_"

        + uuid4().hex[:6]

    )

    json_file = folder / (stem + ".json")

    csv_file = folder / (stem + ".csv")

    json_file.write_text(

        json.dumps(
            report,
            indent=2,
            allow_nan=False
        ),

        encoding="utf-8"
    )

    with csv_file.open(
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as f:

        writer = csv.DictWriter(

            f,

            fieldnames=[
                "iteration",
                "test",
                "status",
                "elapsed_seconds"
            ],

            extrasaction="ignore"

        )

        writer.writeheader()

        writer.writerows(records)

    print("\n--- Summary ---")

    print(f"Passed: {summary['passed']}")

    print(f"Failed: {summary['failed']}")

    print(f"Skipped: {summary['skipped']}")

    print(
        "Executed-test pass rate: "
        f"{summary['pass_rate_percent']}%"
    )

    print("JSON:", json_file)

    print("CSV: ", csv_file)

    raise SystemExit(
        1 if summary["failed"] else 0
    )


if __name__ == "__main__":

    main()