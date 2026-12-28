import argparse
import csv
import json
import math
import re
import statistics
import time

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx


BASE_URL = "http://127.0.0.1:8000"

CORPUS_VERSION = "agentos_synthetic_rag_v1"

K_VALUES = (1, 3, 5)


CORPUS = {

    "D01": (
        "Sales data quality policy\n"

        "Every order_id must be unique and the "
        "amount field must be populated. "

        "Exact duplicate transaction records go "
        "to quarantine, retaining the original record. "

        "A status of review requires manual investigation "
        "and is not proof of fraud."
    ),

    "D02": (
        "Daily ingestion operating procedure\n"

        "Identify incoming files using a file checksum "
        "to avoid reloading identical files. "

        "Late-arriving source files are processed "
        "using ingestion time, not the order date. "

        "Advance the ingestion watermark only after "
        "the entire batch commits successfully."
    ),

    "D03": (
        "Warehouse dimensional model\n"

        "The fact_sales table has a grain of one "
        "transaction line per row. "

        "It connects to dim_customer and dim_product "
        "using warehouse surrogate keys. "

        "Fact measures include quantity and sales amount."
    ),

    "D04": (
        "Customer dimension history\n"

        "Use slowly changing dimension type 2 for "
        "changes to customer region. "

        "Close the existing version by setting "
        "effective_to and is_current to false. "

        "Insert a new version with effective_from "
        "and is_current set to true. "

        "Earlier versions remain available for "
        "historical joins."
    ),

    "D05": (
        "Returns and refund procedure\n"

        "A buyer can submit a return request "
        "within 14 days of delivery. "

        "Refunds become eligible for approval "
        "only after an inspection verifies the returned item. "

        "Rejected or pending return requests must "
        "not be treated as approved refunds."
    ),

    "D06": (
        "Sales reporting KPI specification\n"

        "Net sales equals the sum of paid order "
        "amounts minus approved refund amounts. "

        "Exclude orders with pending or review status "
        "from the paid-sales numerator. "

        "Group monthly sales by the order_date field."
    ),

    "D07": (
        "Isolated code execution policy\n"

        "Code runs in a container with no external "
        "network access and no mounted host directories. "

        "The user must approve the exact executable "
        "code before running it. "

        "Every modification or automatic repair "
        "requires fresh approval. "

        "The execution timeout is ten seconds."
    ),

    "D08": (
        "Knowledge retrieval documentation\n"

        "The knowledge service indexes local "
        "document passages. "

        "Evidence records preserve the source "
        "filename and character offset. "

        "If retrieved evidence does not substantiate "
        "an answer, return insufficient evidence "
        "rather than inventing unsupported claims."
    )

}


QUESTIONS = [

    (
        "Q01",

        "Which transaction fields must be validated "
        "and how should repeated rows be handled?",

        ["D01"]
    ),

    (
        "Q02",

        "When is the ingestion watermark allowed "
        "to move forward, and how are late files handled?",

        ["D02"]
    ),

    (
        "Q03",

        "What is the fact table grain and which "
        "dimensions connect to it?",

        ["D03"]
    ),

    (
        "Q04",

        "How does the warehouse preserve a customer's "
        "previous region when it changes?",

        ["D04"]
    ),

    (
        "Q05",

        "How long can a buyer submit a return request "
        "and when may a refund be approved?",

        ["D05"]
    ),

    (
        "Q06",

        "How are net sales calculated and which "
        "order statuses are excluded?",

        ["D06"]
    ),

    (
        "Q07",

        "Which controls prevent code from accessing "
        "external resources and when must the "
        "user approve again?",

        ["D07"]
    ),

    (
        "Q08",

        "What should the answer say when the retrieved "
        "corpus does not support it and what citation "
        "metadata is recorded?",

        ["D08"]
    ),

    (
        "Q09",

        "When may the pipeline advance its watermark, "
        "and what should happen to exact duplicate "
        "orders detected during validation?",

        ["D02", "D01"]
    ),

    (
        "Q10",

        "What makes a refund eligible and how should "
        "approved refunds affect reported net sales?",

        ["D05", "D06"]
    )

]


def now():

    return datetime.now(
        timezone.utc
    ).isoformat()


def unique(items):

    return list(
        dict.fromkeys(items)
    )


def metrics_at_k(
    ranked,
    relevant,
    k
):

    top = unique(ranked)[:k]

    relevant = set(relevant)

    hits = len(
        set(top) & relevant
    )

    rr = next(

        (
            1 / rank

            for rank, doc in enumerate(top, 1)

            if doc in relevant
        ),

        0.0
    )

    return {

        "precision": hits / k,

        "recall": hits / len(relevant),

        "reciprocal_rank": rr,

        "hit": int(hits > 0)

    }


def lexical_rank(question):

    q = Counter(
        re.findall(
            r"[a-z0-9_]+",
            question.lower()
        )
    )

    scores = []

    for doc, content in CORPUS.items():

        terms = Counter(
            re.findall(
                r"[a-z0-9_]+",
                content.lower()
            )
        )

        overlap = sum(
            min(count, terms[word])

            for word, count in q.items()
        )

        score = overlap / math.sqrt(
            max(1, len(terms))
        )

        if score > 0:

            scores.append(
                (doc, score)
            )

    scores.sort(
        key=lambda x: (-x[1], x[0])
    )

    return [
        doc

        for doc, score in scores[
            :max(K_VALUES)
        ]
    ]


def response_json(response):

    response.raise_for_status()

    return response.json()


def create_corpus(client, folder):

    version_id = uuid4().hex[:10]

    documents = []

    for doc_id, content in CORPUS.items():

        name = (
            f"rag_eval_{version_id}_{doc_id}.md"
        )

        result = response_json(

            client.post(

                "/api/files",

                files={

                    "file": (
                        name,

                        content.encode("utf-8"),

                        "text/markdown"
                    )

                }

            )

        )

        documents.append({

            "doc_id": doc_id,

            "file_id": result["id"],

            "source": result["name"],

            "text": content

        })

        print(
            "Uploaded",
            doc_id,
            result["name"]
        )

    manifest = {

        "corpus_version": CORPUS_VERSION,

        "created_utc": now(),

        "documents": documents

    }

    path = folder / (
        f"rag_corpus_{version_id}.json"
    )

    path.write_text(

        json.dumps(
            manifest,
            indent=2
        ),

        encoding="utf-8"
    )

    print(
        "Corpus manifest:",
        path
    )

    return manifest


def load_corpus(
    client,
    manifest_path
):

    manifest = json.loads(

        Path(manifest_path).read_text(
            encoding="utf-8"
        )

    )

    if manifest.get(
        "corpus_version"
    ) != CORPUS_VERSION:

        raise ValueError(
            "Unexpected corpus version."
        )

    docs = manifest["documents"]

    if len(docs) != len(CORPUS) or {

        d["doc_id"]: d["text"]

        for d in docs

    } != CORPUS:

        raise ValueError(
            "Manifest corpus differs "
            "from the fixed benchmark."
        )

    available = {

        f["id"]: f["name"]

        for f in response_json(
            client.get("/api/files")
        )

    }

    for doc in docs:

        if available.get(
            doc["file_id"]
        ) != doc["source"]:

            raise ValueError(
                "A benchmark fixture is missing. "
                "Create a new corpus."
            )

    return manifest


def research_stage_seconds(events):

    starts = []

    ends = []

    for event in events or []:

        if event.get(
            "agent",
            ""
        ).lower() != "research":

            continue

        try:

            stamp = datetime.fromisoformat(

                event["at"].replace(
                    "Z",
                    "+00:00"
                )

            )

        except (
            KeyError,
            TypeError,
            ValueError,
            AttributeError
        ):

            continue

        status = event.get("status")

        if status == "running":

            starts.append(stamp)

        elif status in {
            "done",
            "completed",
            "success"
        }:

            ends.append(stamp)

    if not starts or not ends:

        return None

    try:

        seconds = (
            max(ends) - min(starts)
        ).total_seconds()

        return (
            round(seconds, 6)
            if seconds >= 0
            else None
        )

    except TypeError:

        return None


def rank_sources(
    evidence,
    source_map
):

    ranked = []

    for item in evidence:

        if not isinstance(
            item,
            dict
        ) or not isinstance(
            item.get("source"),
            str
        ):

            raise ValueError(
                "Evidence record has no source filename."
            )

        source = item["source"]

        ranked.append(

            source_map.get(
                source,
                "UNKNOWN:" + source
            )

        )

    return unique(ranked)


def run_agentos(
    client,
    objective,
    docs
):

    start = time.perf_counter()

    job = response_json(

        client.post(

            "/api/jobs",

            json={

                "question": objective,

                "file_ids": [
                    d["file_id"]
                    for d in docs
                ],

                "use_llm": False

            }

        )

    )

    jid = job["id"]

    deadline = time.monotonic() + 180

    while time.monotonic() < deadline:

        job = response_json(

            client.get(
                "/api/jobs/" + jid
            )

        )

        if job["status"] == "failed":

            raise RuntimeError(
                "Research workflow failed: " + jid
            )

        if job["status"] == "completed":

            result = job.get("result") or {}

            events = job.get("events") or []

            if any(

                e.get(
                    "agent",
                    ""
                ).lower() == "research"

                and

                e.get("status") == "skipped"

                for e in events

            ):

                raise RuntimeError(
                    "Research agent was skipped: "
                    + jid
                )

            evidence = result.get("evidence")

            if not isinstance(evidence, list):

                raise ValueError(
                    "Task does not contain "
                    "an evidence list."
                )

            source_map = {

                d["source"]: d["doc_id"]

                for d in docs

            }

            ranked = rank_sources(
                evidence,
                source_map
            )

            return {

                "status": "ok",

                "job_id": jid,

                "engine": job.get("engine"),

                "ranked": ranked,

                "raw_evidence_count": len(evidence),

                "evidence_sources": [
                    e["source"]
                    for e in evidence
                ],

                "workflow_elapsed_seconds":

                    round(
                        time.perf_counter() - start,
                        6
                    ),

                "research_stage_seconds":

                    research_stage_seconds(events)

            }

        time.sleep(0.25)

    raise TimeoutError(
        "Research workflow exceeded 180 seconds: "
        + jid
    )


def metric_rows(
    trial,
    question_id,
    method,
    result,
    relevant
):

    rows = []

    for k in K_VALUES:

        rows.append({

            "trial": trial,

            "question_id": question_id,

            "method": method,

            "status": result["status"],

            "k": k,

            **metrics_at_k(
                result["ranked"],
                relevant,
                k
            )

        })

    return rows


def mean_or_none(values):

    return (

        round(
            statistics.mean(values),
            6
        )

        if values

        else None

    )


def summarize(rows, details):

    summary = []

    for method in (
        "AgentOS",
        "Lexical"
    ):

        for k in K_VALUES:

            selected = [

                r for r in rows

                if r["method"] == method

                and r["k"] == k

            ]

            summary.append({

                "method": method,

                "k": k,

                "attempted": len(selected),

                "failed": sum(

                    r["status"] != "ok"

                    for r in selected

                ),

                "mean_precision": mean_or_none([

                    r["precision"]

                    for r in selected

                ]),

                "mean_recall": mean_or_none([

                    r["recall"]

                    for r in selected

                ]),

                "mrr": mean_or_none([

                    r["reciprocal_rank"]

                    for r in selected

                ]),

                "hit_rate": mean_or_none([

                    r["hit"]

                    for r in selected

                ])

            })

    successful = [

        item["agentos"]

        for item in details

        if item["agentos"]["status"] == "ok"

    ]

    latency = {

        "completed_agentos_queries":

            len(successful),

        "workflow_mean_seconds":

            mean_or_none([

                r["workflow_elapsed_seconds"]

                for r in successful

            ]),

        "research_stage_mean_seconds":

            mean_or_none([

                r["research_stage_seconds"]

                for r in successful

                if r["research_stage_seconds"] is not None

            ]),

        "research_stage_measurements":

            sum(

                r["research_stage_seconds"] is not None

                for r in successful

            )

    }

    return summary, latency


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(

        "--repeats",

        type=int,

        choices=(1, 2, 3),

        default=1

    )

    parser.add_argument(

        "--manifest",

        default=None

    )

    args = parser.parse_args()

    folder = (

        Path(__file__).resolve().parent

        / "results"

    )

    folder.mkdir(exist_ok=True)

    details = []

    rows = []

    with httpx.Client(

        base_url=BASE_URL,

        timeout=90

    ) as client:

        if args.manifest:

            manifest = load_corpus(

                client,

                args.manifest

            )

        else:

            manifest = create_corpus(

                client,

                folder

            )

        docs = manifest["documents"]

        for trial in range(
            1,
            args.repeats + 1
        ):

            print(

                f"\n--- Trial "

                f"{trial}/{args.repeats} ---"

            )

            for qid, question, relevant in QUESTIONS:

                objective = (

                    "Using the selected documents only, answer: "

                    + question

                )

                started = time.perf_counter()

                try:

                    agentos = run_agentos(

                        client,

                        objective,

                        docs

                    )

                except Exception as exc:

                    agentos = {

                        "status": "failed",

                        "ranked": [],

                        "error":

                            f"{type(exc).__name__}: {exc}"[:500],

                        "workflow_elapsed_seconds":

                            round(

                                time.perf_counter() - started,

                                6

                            ),

                        "research_stage_seconds": None

                    }

                baseline = {

                    "status": "ok",

                    "ranked": lexical_rank(objective)

                }

                details.append({

                    "trial": trial,

                    "question_id": qid,

                    "question": question,

                    "relevant_documents": relevant,

                    "agentos": agentos,

                    "lexical": baseline

                })

                rows.extend(

                    metric_rows(

                        trial,

                        qid,

                        "AgentOS",

                        agentos,

                        relevant

                    )

                )

                rows.extend(

                    metric_rows(

                        trial,

                        qid,

                        "Lexical",

                        baseline,

                        relevant

                    )

                )

                a3 = metrics_at_k(

                    agentos["ranked"],

                    relevant,

                    3

                )

                b3 = metrics_at_k(

                    baseline["ranked"],

                    relevant,

                    3

                )

                print(

                    f"{qid} | AgentOS {agentos['status']} "

                    f"R@3={a3['recall']:.2f} | "

                    f"Lexical R@3={b3['recall']:.2f} | "

                    f"AgentOS ranks: {agentos['ranked'][:5]}"

                )

                if agentos["status"] != "ok":

                    print(

                        "  " + agentos["error"]

                    )

    summary, latency = summarize(

        rows,

        details

    )

    stem = (

        "rag_eval_"

        + datetime.now(timezone.utc).strftime(

            "%Y%m%d_%H%M%S"

        )

        + "_"

        + uuid4().hex[:6]

    )

    json_path = folder / (

        stem + ".json"

    )

    csv_path = folder / (

        stem + ".csv"

    )

    report = {

        "created_utc": now(),

        "corpus": manifest,

        "repeats": args.repeats,

        "scope":

            "Synthetic document-level retrieval; "

            "no LLM generation evaluation.",

        "metric_notes": (

            "Deduplicate retrieved sources while "

            "preserving rank. Precision denominator "

            "is K even if fewer sources are returned. "

            "Failures contribute zero retrieval metrics. "

            "The same ten queries are repeated; trials "

            "are not independent questions. Research "

            "stage timing includes all research-stage "

            "work, not isolated FAISS lookup."

        ),

        "summary": summary,

        "latency": latency,

        "details": details

    }

    json_path.write_text(

        json.dumps(

            report,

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

                "question_id",

                "method",

                "status",

                "k",

                "precision",

                "recall",

                "reciprocal_rank",

                "hit"

            ]

        )

        writer.writeheader()

        writer.writerows(rows)

    print(

        "\n--- Retrieval summary "

        "(scores from 0 to 1) ---"

    )

    for r in summary:

        print(

            f"{r['method']:8} K={r['k']} "

            f"P={r['mean_precision']:.4f} "

            f"R={r['mean_recall']:.4f} "

            f"MRR={r['mrr']:.4f} "

            f"Hit={r['hit_rate']:.4f} "

            f"failures={r['failed']}"

        )

    print(

        "\nLatency:",

        json.dumps(

            latency,

            indent=2

        )

    )

    print("JSON:", json_path)

    print("CSV: ", csv_path)

    failed = sum(

        d["agentos"]["status"] != "ok"

        for d in details

    )

    raise SystemExit(

        1 if failed else 0

    )


if __name__ == "__main__":

    main()